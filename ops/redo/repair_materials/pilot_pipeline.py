"""Build and freeze the 12-set repair-materials pilot.

The CLI performs exclusion-list construction, deterministic candidate selection,
pinned-revision fetching, offline material assembly, zero-overlap validation, and
freezing. Article values and titles stay in the private output directory; the
machine-printed summary is count/hash-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable

try:
    from .exclusion import build_exclusion_list, canonical_title, load_excluded_titles
    from .fetcher import (
        WikiClient,
        collect_category_members,
        fetch_revision_html,
        is_redirect_or_disambig,
        revisions_at_t0_batch,
    )
    from .freezer import freeze_dataset
    from .generator import (
        ANSWER_KEY_VERSION,
        GENERATOR_ID,
        MANIFEST_SCHEMA,
        PageInput,
        build_materials,
        extract_football_career_claims,
        extract_infobox_claims,
        extract_prose_claims,
        sanitize_page_html,
        sha256_bytes,
    )
except ImportError:  # direct script execution
    from exclusion import build_exclusion_list, canonical_title, load_excluded_titles  # type: ignore
    from fetcher import (  # type: ignore
        WikiClient,
        collect_category_members,
        fetch_revision_html,
        is_redirect_or_disambig,
        revisions_at_t0_batch,
    )
    from freezer import freeze_dataset  # type: ignore
    from generator import (  # type: ignore
        ANSWER_KEY_VERSION,
        GENERATOR_ID,
        MANIFEST_SCHEMA,
        PageInput,
        build_materials,
        extract_football_career_claims,
        extract_infobox_claims,
        extract_prose_claims,
        sanitize_page_html,
        sha256_bytes,
    )

CLASS_CONFIG: dict[str, dict[str, Any]] = {
    "A": {
        "name": "table_multi_row football career statistics",
        "categories": [
            "Category:EFL League Two players",
            "Category:National League (English football) players",
            "Category:Scottish Professional Football League players",
        ],
        "extractor": "football",
    },
    "B": {
        "name": "infobox_single_value listed-company whitelist fields",
        "categories": [
            "Category:Companies listed on the New York Stock Exchange",
            "Category:Companies listed on the Nasdaq",
            "Category:Companies listed on the London Stock Exchange",
        ],
        "extractor": "company",
    },
    "C": {
        "name": "prose_sentence space missions and launch vehicles",
        "categories": [
            "Category:NASA space probes",
            "Category:Space launch vehicles of the United States",
            "Category:Space launch vehicles of Russia",
            "Category:Space launch vehicles of Europe",
            "Category:Space launch vehicles of China",
            "Category:Space launch vehicles of Japan",
        ],
        "extractor": "prose",
    },
}


SPACE_PROSE_RELATIONS = frozenset({
    "launched", "arrived", "entered orbit", "landed", "returned", "ended", "completed",
    "mass", "weight", "height", "altitude", "distance", "speed", "velocity",
    "inclination", "period", "duration", "crew",
})


def extract_space_prose_claims(html_text: str, entity: str) -> list[dict[str, Any]]:
    """C1 prose extractor: only the pre-specified space-mission/launch-vehicle relations."""
    out: list[dict[str, Any]] = []
    for claim in extract_prose_claims(html_text, entity):
        label = str(claim.get("label") or "")
        relation = re.sub(r"\s+\(prose\)(?:\s+\(\d+\))?$", "", label).lower()
        if relation in SPACE_PROSE_RELATIONS:
            out.append(claim)
    return out


SETS_PER_CLASS = 4
ARTICLES_PER_SET = 3
CLAIMS_PER_ARTICLE = 5
MAX_CANDIDATES_PER_CLASS = 160


def extractor_for_class(class_key: str) -> Callable[[str, str], list[dict[str, Any]]]:
    name = CLASS_CONFIG[class_key]["extractor"]
    if name == "football":
        return extract_football_career_claims
    if name == "company":
        return extract_infobox_claims
    if name == "prose":
        return extract_space_prose_claims
    raise ValueError(f"unknown extractor {name}")


def mechanical_title_ok(title: str, class_key: str) -> bool:
    low = title.lower()
    if "(disambiguation)" in low:
        return False
    if class_key in {"B", "C"} and (
        low.startswith("list of ")
        or low.startswith("comparison of ")
        or low.startswith("timeline of ")
        or low in {"rocket", "space probe", "launch vehicle", "space launch vehicle"}
    ):
        return False
    if class_key == "C" and (
        low.endswith(" rocket family")
        or low.endswith(" launch vehicles")
        or low.endswith(" program")
        or "rocket stage" in low
        or "rocket booster" in low
    ):
        return False
    return True


def _json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def evaluate_candidate(
    client: WikiClient,
    candidate: str,
    rev: dict[str, Any],
    class_key: str,
) -> tuple[dict[str, Any] | None, str]:
    title = canonical_title(str(rev.get("title") or candidate))
    raw_html, parse_digest = fetch_revision_html(client, int(rev["revid"]))
    if raw_html is None:
        return None, "parse_missing"
    if is_redirect_or_disambig(title, raw_html):
        return None, "redirect_or_disambiguation"
    clean = sanitize_page_html(raw_html, title)
    claims = extractor_for_class(class_key)(clean, title)
    if len(claims) < CLAIMS_PER_ARTICLE:
        return None, "insufficient_verifiable_claims"
    page = PageInput(
        title=title,
        html=raw_html,
        revid=int(rev["revid"]),
        timestamp=str(rev["timestamp"]),
    )
    return (
        {
            "input_title": canonical_title(candidate),
            "title": title,
            "page": page,
            "claims_available": len(claims),
            "revision_request_sha256": str(rev.get("request_sha256") or ""),
            "parse_request_sha256": parse_digest,
        },
        "qualified",
    )


def select_class_groups(
    client: WikiClient,
    class_key: str,
    pool: list[str],
    excluded_or_selected: set[str],
    t0: str,
) -> tuple[list[list[dict[str, Any]]], dict[str, Any]]:
    """Select consecutive qualifying shuffled candidates into mechanical groups."""
    reasons: Counter[str] = Counter()
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    candidate_rows: list[dict[str, Any]] = []
    examined = 0

    for candidate in pool:
        if len(groups) >= SETS_PER_CLASS:
            break
        if examined >= MAX_CANDIDATES_PER_CLASS:
            reasons["candidate_cap_reached"] += 1
            break
        canon = canonical_title(candidate)
        if canon in excluded_or_selected:
            reasons["excluded_or_already_selected"] += 1
            continue
        if not mechanical_title_ok(canon, class_key):
            reasons["mechanical_title_reject"] += 1
            continue
        examined += 1
        revs, hashes = revisions_at_t0_batch(client, [candidate], t0)
        rev = revs.get(canon)
        if rev is None:
            reasons["no_revision_at_t0"] += 1
            candidate_rows.append({"title": canon, "result": "no_revision_at_t0"})
            continue
        rev = dict(rev)
        rev["request_sha256"] = hashes.get(canon, "")
        try:
            qualified, result = evaluate_candidate(client, canon, rev, class_key)
        except Exception as exc:
            reasons["fetch_or_extract_error"] += 1
            candidate_rows.append({"title": canon, "result": "fetch_or_extract_error", "error_type": type(exc).__name__})
            continue
        reasons[result] += 1
        row: dict[str, Any] = {"title": canon, "result": result}
        if qualified is not None:
            row["canonical_title"] = qualified["title"]
            row["claims_available"] = qualified["claims_available"]
            row["revid"] = qualified["page"].revid
            row["timestamp"] = qualified["page"].timestamp
        candidate_rows.append(row)
        if qualified is None:
            continue
        current.append(qualified)
        if len(current) == ARTICLES_PER_SET:
            groups.append(current)
            current = []
            for item in groups[-1]:
                excluded_or_selected.add(canonical_title(item["title"]))
                excluded_or_selected.add(canonical_title(item["input_title"]))

    diagnostics = {
        "class": class_key,
        "examined_candidates": examined,
        "qualified_articles_used": sum(len(g) for g in groups),
        "sets_completed": len(groups),
        "elimination_counts": dict(sorted(reasons.items())),
        "candidate_rows": candidate_rows,
        "unused_qualifying_incomplete_group": len(current),
    }
    return groups, diagnostics


def build_combined_materials(
    grouped_pages: dict[str, list[list[dict[str, Any]]]],
    out_dir: Path,
    *,
    t0: str,
    seed: int,
    excluded_titles_sha256: str,
) -> dict[str, Any]:
    set_entries: list[dict[str, Any]] = []
    for class_key in ("A", "B", "C"):
        extractor = extractor_for_class(class_key)
        for idx, articles in enumerate(grouped_pages[class_key], start=1):
            set_name = f"set_{class_key}{idx:02d}"
            pages = [a["page"] for a in articles]
            built = build_materials(
                pages,
                out_dir,
                set_name=set_name,
                max_claims_per_page=CLAIMS_PER_ARTICLE,
                extractor=extractor,
            )
            entry = built["sets"][0]
            # Preserve API provenance at revision level: the response content itself
            # stays in the private cache keyed by these request digests.
            revisions = (entry.get("revisions") or [{}])[0]
            for fname, article in zip(entry.get("pages") or [], articles):
                rev = revisions.get(fname)
                if isinstance(rev, dict):
                    rev["revision_api_request_sha256"] = article.get("revision_request_sha256", "")
                    rev["parse_api_request_sha256"] = article.get("parse_request_sha256", "")
            entry["domain"] = CLASS_CONFIG[class_key]["name"]
            entry["material_class"] = class_key
            entry["articles_per_set"] = ARTICLES_PER_SET
            entry["claims_per_article"] = CLAIMS_PER_ARTICLE
            if len(entry["claims"]) != ARTICLES_PER_SET * CLAIMS_PER_ARTICLE:
                raise ValueError(f"{set_name} does not have exactly 15 claims")
            set_entries.append(entry)

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generator": GENERATOR_ID,
        "answer_key_version": ANSWER_KEY_VERSION,
        "n_sets": len(set_entries),
        "window": {"mode": "cycle0_only", "t0": t0},
        "selection": {
            "seed": seed,
            "class_order": ["A", "B", "C"],
            "sets_per_class": SETS_PER_CLASS,
            "articles_per_set": ARTICLES_PER_SET,
            "claims_per_article": CLAIMS_PER_ARTICLE,
            "excluded_titles_sha256": excluded_titles_sha256,
        },
        "sets": set_entries,
    }
    payload = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_bytes(payload)
    return manifest


def manifest_titles(manifest: dict[str, Any]) -> set[str]:
    titles: set[str] = set()
    for set_entry in manifest.get("sets", []):
        revisions = (set_entry.get("revisions") or [{}])[0]
        for rev in revisions.values():
            if isinstance(rev, dict) and rev.get("title"):
                titles.add(canonical_title(str(rev["title"])))
    return titles


def verify_zero_overlap(manifest: dict[str, Any], excluded_titles: set[str]) -> None:
    overlap = sorted(manifest_titles(manifest) & excluded_titles)
    if overlap:
        raise ValueError(f"new materials overlap exclusion list: {len(overlap)} titles")


def run_pipeline(args: argparse.Namespace) -> dict[str, Any]:
    private_root = Path(args.private_root)
    private_root.mkdir(parents=True, exist_ok=True)
    repo_root = Path(args.repo_root)
    d2_private = Path(args.d2_private)
    t0 = args.t0
    seed = int(args.seed)

    exclusion_summary = build_exclusion_list(repo_root, d2_private, private_root)
    excluded = load_excluded_titles(private_root / "excluded_titles.json")

    # Direct old-manifest exclusion layer. Not needed for the pilot because the
    # plan-derived list is complete, but kept as a fail-closed interface required
    # by the materials specification.
    for old_manifest in args.exclude_from or []:
        data = json.loads(Path(old_manifest).read_text(encoding="utf-8"))
        for set_entry in data.get("sets", []):
            revisions = set_entry.get("revisions") or []
            if isinstance(revisions, list):
                for cycle in revisions:
                    if isinstance(cycle, dict):
                        for rev in cycle.values():
                            if isinstance(rev, dict) and rev.get("title"):
                                excluded.add(canonical_title(str(rev["title"])))
            for claim in set_entry.get("claims", []):
                if isinstance(claim, dict) and claim.get("entity"):
                    excluded.add(canonical_title(str(claim["entity"])))

    client = WikiClient(private_root / "cache")
    grouped: dict[str, list[list[dict[str, Any]]]] = {"A": [], "B": [], "C": []}
    selection_diagnostics: dict[str, Any] = {}
    category_diagnostics: dict[str, Any] = {}
    selected_or_excluded = set(excluded)

    for class_key in ("A", "B", "C"):
        pool, catdiag = collect_category_members(
            client,
            list(CLASS_CONFIG[class_key]["categories"]),
            excluded,
            seed + {"A": 0, "B": 1, "C": 2}[class_key],
        )
        category_diagnostics[class_key] = catdiag
        groups, diag = select_class_groups(client, class_key, pool, selected_or_excluded, t0)
        if len(groups) != SETS_PER_CLASS:
            raise RuntimeError(f"class {class_key} produced {len(groups)} sets, expected {SETS_PER_CLASS}")
        grouped[class_key] = groups
        selection_diagnostics[class_key] = diag

    materials_dir = private_root / "materials"
    manifest = build_combined_materials(
        grouped,
        materials_dir,
        t0=t0,
        seed=seed,
        excluded_titles_sha256=exclusion_summary["excluded_titles_sha256"],
    )
    verify_zero_overlap(manifest, excluded)
    freeze_report = freeze_dataset(materials_dir)
    verify_zero_overlap(manifest, excluded)

    private_selection_report = {
        "schema": "vacant.repair.pilot_selection/1",
        "t0": t0,
        "seed": seed,
        "categories": category_diagnostics,
        "classes": selection_diagnostics,
    }
    _json_write(private_root / "selection_report.private.json", private_selection_report)

    class_distribution = {k: len(grouped[k]) for k in ("A", "B", "C")}
    claims_by_class: dict[str, int] = {}
    pages_by_class: dict[str, int] = {}
    structure_counts: dict[str, int] = {}
    for entry in manifest["sets"]:
        cls = entry["material_class"]
        claims_by_class[cls] = claims_by_class.get(cls, 0) + len(entry["claims"])
        pages_by_class[cls] = pages_by_class.get(cls, 0) + len(entry["pages"])
        for claim in entry["claims"]:
            st = str(claim.get("structure_type"))
            structure_counts[st] = structure_counts.get(st, 0) + 1

    public_summary = {
        "schema": "vacant.repair.pilot_build_summary/1",
        "t0": t0,
        "selection_seed": seed,
        "exclusion": {
            "excluded_count": exclusion_summary["excluded_count"],
            "source_manifest_count": exclusion_summary["source_manifest_count"],
            "excluded_titles_sha256": exclusion_summary["excluded_titles_sha256"],
        },
        "class_distribution": class_distribution,
        "pages_by_class": pages_by_class,
        "claims_by_class": claims_by_class,
        "structure_counts": dict(sorted(structure_counts.items())),
        "manifest_sha256": freeze_report["manifest_sha256"],
        "freeze": freeze_report,
        "network": {
            "api_domain": "en.wikipedia.org",
            "api_path": "/w/api.php",
            "network_requests": client.network_requests,
            "cache_hits": client.cache_hits,
        },
        "elimination_counts": {
            cls: selection_diagnostics[cls]["elimination_counts"] for cls in ("A", "B", "C")
        },
        "examined_candidates": {
            cls: selection_diagnostics[cls]["examined_candidates"] for cls in ("A", "B", "C")
        },
    }
    _json_write(private_root / "build_summary.json", public_summary)
    return public_summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo-root", type=Path, default=Path.cwd())
    ap.add_argument("--private-root", type=Path, required=True)
    ap.add_argument("--d2-private", type=Path, default=Path(os.environ.get("D2_PRIVATE", "")))
    ap.add_argument("--t0", required=True)
    ap.add_argument("--seed", type=int, default=20261129)
    ap.add_argument("--exclude-from", type=Path, action="append", default=[])
    args = ap.parse_args(argv)
    if not str(args.d2_private):
        print("D2_PRIVATE is not set", file=sys.stderr)
        return 2
    try:
        summary = run_pipeline(args)
    except Exception as exc:
        print(f"PILOT_BUILD_ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build the value-free audited exclusion list for repair pilot materials.

The canonical output is private because it contains article titles. Public summaries
contain only counts and SHA-256 digests.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Iterable

EXCLUSION_SCHEMA = "vacant.repair.exclusion_summary/1"
PLAN_GLOB = "ops/d2/plans/*.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_title(title: str) -> str:
    """Normalize as specified: underscores to spaces, trim, MediaWiki first-letter case."""
    out = str(title).replace("_", " ").strip()
    if not out:
        return out
    return out[0].upper() + out[1:]


def _walk_objects(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_objects(child)


def collect_plan_material_refs(repo_root: Path) -> dict[str, dict[str, Any]]:
    """Collect realrev material references from all D2 plan files.

    Returns a mapping keyed by the literal plan dir string. A directory referenced
    with conflicting manifest hashes is an error, never a guess.
    """
    refs: dict[str, dict[str, Any]] = {}
    conflicts: list[str] = []
    for plan_path in sorted(Path(repo_root).glob(PLAN_GLOB)):
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for obj in _walk_objects(plan):
            directory = obj.get("dir")
            sets = obj.get("sets")
            digest = obj.get("manifest_sha256")
            if not (isinstance(directory, str) and "realrev" in Path(directory).name):
                continue
            if not isinstance(sets, list) or not all(isinstance(s, str) for s in sets):
                continue
            if not isinstance(digest, str) or len(digest) != 64:
                continue
            entry = refs.setdefault(
                directory,
                {"dir": directory, "hashes": set(), "sets": set(), "plans": set()},
            )
            entry["hashes"].add(digest)
            entry["sets"].update(sets)
            entry["plans"].add(plan_path.name)
    for directory, entry in refs.items():
        if len(entry["hashes"]) != 1:
            conflicts.append(directory)
    if conflicts:
        raise ValueError("conflicting manifest hashes for referenced materials")
    return refs


def _titles_from_set(set_entry: dict[str, Any]) -> set[str]:
    titles: set[str] = set()
    revisions = set_entry.get("revisions")
    if isinstance(revisions, list):
        for cycle in revisions:
            if not isinstance(cycle, dict):
                continue
            for rev in cycle.values():
                if isinstance(rev, dict) and isinstance(rev.get("title"), str):
                    title = canonical_title(rev["title"])
                    if title:
                        titles.add(title)
    elif isinstance(revisions, dict):
        for rev in revisions.values():
            if isinstance(rev, dict) and isinstance(rev.get("title"), str):
                title = canonical_title(rev["title"])
                if title:
                    titles.add(title)

    claims = set_entry.get("claims")
    if isinstance(claims, list):
        for claim in claims:
            if isinstance(claim, dict) and isinstance(claim.get("entity"), str):
                title = canonical_title(claim["entity"])
                if title:
                    titles.add(title)
    return titles


def build_exclusion_list(
    repo_root: Path,
    d2_private: Path,
    out_dir: Path,
) -> dict[str, Any]:
    """Build private excluded_titles.json and return its value-free summary.

    Fail closed if any referenced manifest is missing, malformed, hash-mismatched,
    or lacks usable canonical title fields.
    """
    repo_root = Path(repo_root)
    d2_private = Path(d2_private)
    out_dir = Path(out_dir)
    refs = collect_plan_material_refs(repo_root)
    if not refs:
        raise ValueError("no realrev material references found in plan files")

    all_titles: set[str] = set()
    sources: list[dict[str, Any]] = []
    errors: list[str] = []

    for directory, ref in sorted(refs.items()):
        rel_name = Path(directory).name
        manifest_path = d2_private / rel_name / "manifest.json"
        expected_hash = sorted(ref["hashes"])[0]
        source: dict[str, Any] = {
            "manifest_key": hashlib.sha256(rel_name.encode("utf-8")).hexdigest()[:16],
            "expected_manifest_sha256": expected_hash,
            "used_sets": len(ref["sets"]),
            "titles": 0,
        }
        if not manifest_path.is_file():
            errors.append(f"missing manifest for {rel_name}")
            sources.append(source)
            continue
        raw = manifest_path.read_bytes()
        actual_hash = sha256_bytes(raw)
        source["actual_manifest_sha256"] = actual_hash
        if actual_hash != expected_hash:
            errors.append(f"manifest sha256 mismatch for {rel_name}")
            sources.append(source)
            continue
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            errors.append(f"manifest JSON invalid for {rel_name}: {exc}")
            sources.append(source)
            continue
        sets = manifest.get("sets")
        if not isinstance(sets, list):
            errors.append(f"manifest sets malformed for {rel_name}")
            sources.append(source)
            continue
        by_name = {s.get("set"): s for s in sets if isinstance(s, dict)}
        missing_sets = sorted(s for s in ref["sets"] if s not in by_name)
        if missing_sets:
            errors.append(f"manifest missing used sets for {rel_name}")
            sources.append(source)
            continue
        source_titles: set[str] = set()
        for set_name in sorted(ref["sets"]):
            got = _titles_from_set(by_name[set_name])
            if not got:
                errors.append(f"manifest set lacks title fields for {rel_name}:{set_name}")
            source_titles.update(got)
        source["titles"] = len(source_titles)
        all_titles.update(source_titles)
        sources.append(source)

    if errors:
        raise ValueError("; ".join(errors))

    ordered = sorted(all_titles)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(ordered, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    (out_dir / "excluded_titles.json").write_bytes(payload)
    digest = sha256_bytes(payload)
    summary = {
        "schema": EXCLUSION_SCHEMA,
        "excluded_count": len(ordered),
        "source_manifest_count": len(sources),
        "excluded_titles_sha256": digest,
        "sources": sources,
    }
    (out_dir / "excluded_titles.summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return summary


def load_excluded_titles(path: Path) -> set[str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
        raise ValueError("excluded_titles.json must be a JSON string list")
    return {canonical_title(x) for x in data}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo-root", type=Path, default=Path.cwd())
    ap.add_argument("--d2-private", type=Path, default=Path(os.environ.get("D2_PRIVATE", "")))
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if not str(args.d2_private):
        raise SystemExit("D2_PRIVATE is not set")
    summary = build_exclusion_list(args.repo_root, args.d2_private, args.out)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

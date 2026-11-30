#!/usr/bin/env python3
"""Post-hoc deterministic table extraction reference, rules v1.

This is a descriptive extraction pass only.  It is not a preregistered
comparison, performs no statistical test, and does not score extracted values.
This module deliberately never imports a scorer and never uses manifest answer
or truth fields.  Private input locations are supplied through ``D2_PRIVATE``;
no private path is hard-coded here.
"""
from __future__ import annotations

import argparse
import hashlib
import html.parser
import json
import os
import re
import sys
import urllib.parse
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA = "vacant.repair.posthoc_det_extract/1"
SUMMARY_SCHEMA = "vacant.repair.posthoc_det_extract_summary/1"
RULES_VERSION = "v1"
ANALYSIS_STATUS = (
    "post-hoc descriptive extraction reference; not a preregistered comparison; "
    "no statistical test; no scoring; no superiority or inferiority judgment"
)
POOL_FETCHED = "fetched"
POOL_SITE_FROZEN = "site_frozen"
POOL_ORDER = (POOL_FETCHED, POOL_SITE_FROZEN)
EXPECTED_CELLS = 156
FORMAL_ROOT_RE = re.compile(r"^repairformal_w0[1-8]_q9_(1003|1004)$")
CELL_RE = re.compile(r"^set_\d{2}$")
REP_RE = re.compile(r"^r[12]$")

REASON_PAGE_NOT_IN_POOL = "page_not_in_pool"
REASON_TABLE_PARSE_FAILED = "table_parse_failed"
REASON_AMBIGUOUS_MULTI_ROW = "ambiguous_multi_row"
REASON_OTHER = "other"
REASONS = (
    REASON_PAGE_NOT_IN_POOL,
    REASON_TABLE_PARSE_FAILED,
    REASON_AMBIGUOUS_MULTI_ROW,
    REASON_OTHER,
)

VOID_ELEMENTS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_ws(text: str) -> str:
    text = str(text or "").replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", text).strip()


def normalize_minus(text: str) -> str:
    return text.replace("−", "-")


def strip_incidental_text(text: str) -> str:
    """Remove reference/age artifacts before reading table-cell text."""
    out = normalize_minus(str(text or ""))
    out = re.sub(r"\s*[;；]\s*\d+\s+years?\s+ago\s*$", "", out, flags=re.I)
    out = re.sub(r"\s*\(\s*\d+\s+years?\s+ago\s*\)\s*", " ", out, flags=re.I)
    out = re.sub(r"\s*\(\s*aged\s+\d+\s*\)\s*", " ", out, flags=re.I)
    out = re.sub(r"\[\s*(?:\d+|[a-z])\s*\]", "", out, flags=re.I)
    return normalize_ws(out)


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    children: list["Node | str"]

    def iter(self, tag: str | None = None) -> Iterable["Node"]:
        if tag is None or self.tag == tag:
            yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.iter(tag)


class DOMParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("document", {}, [])
        self.stack: list[Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs}
        node = Node(t, ad, [])
        self.stack[-1].children.append(node)
        if t not in VOID_ELEMENTS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs}
        self.stack[-1].children.append(Node(t, ad, []))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == t:
                del self.stack[idx:]
                return

    def handle_data(self, data: str) -> None:
        if data:
            self.stack[-1].children.append(data)


def parse_html(html_text: str) -> Node:
    parser = DOMParser()
    parser.feed(html_text)
    parser.close()
    return parser.root


def class_tokens(node: Node) -> set[str]:
    return set(node.attrs.get("class", "").lower().split())


def is_artifact_node(node: Node) -> bool:
    cls = class_tokens(node)
    style = re.sub(r"\s+", "", node.attrs.get("style", "").lower())
    if node.tag in {"script", "style"}:
        return True
    if "display:none" in style:
        return True
    if "noprint" in cls or "forceagetoshow" in cls:
        return True
    if node.tag == "sup" and ("reference" in cls or "noprint" in cls):
        return True
    if node.tag == "img" and node.attrs.get("alt", "").strip().lower() in {"increase", "decrease"}:
        return True
    return False


def node_text(node: Node | str) -> str:
    parts: list[str] = []

    def rec(obj: Node | str) -> None:
        if isinstance(obj, str):
            parts.append(obj)
            return
        if is_artifact_node(obj):
            return
        if obj.tag in {"br", "p", "div", "li", "tr"}:
            parts.append(" ")
        for child in obj.children:
            rec(child)
        if obj.tag in {"br", "p", "div", "li", "tr", "td", "th"}:
            parts.append(" ")

    rec(node)
    return normalize_ws("".join(parts))


def row_cells(row: Node) -> list[Node]:
    return [c for c in row.children if isinstance(c, Node) and c.tag in {"th", "td"}]


def career_period_ok(text: str) -> bool:
    return bool(re.fullmatch(r"\d{4}(?:\s*[\u2013\u2014\-/]\s*(?:\d{2,4})?)?", text.strip()))


def career_team_label(text: str) -> str:
    team = normalize_ws(text)
    loan = False
    if team.startswith("→") or team.startswith("->"):
        loan = True
        team = team.lstrip("→->").strip()
    if re.search(r"\(\s*loan\s*\)", team, flags=re.I):
        loan = True
        team = re.sub(r"\s*\(\s*loan\s*\)", "", team, flags=re.I)
    team = normalize_ws(team)
    if loan and team:
        team = f"{team} (loan)"
    return team


@dataclass(frozen=True)
class CareerRow:
    label: str
    period: str
    team: str
    apps: int
    goals: int
    table_index: int
    row_index: int

    @property
    def value(self) -> str:
        return f"{self.apps} ({self.goals})"


@dataclass(frozen=True)
class CareerParse:
    rows: tuple[CareerRow, ...]
    has_career_table: bool
    parse_error: str | None = None


def career_rows_from_html(raw_html: str) -> CareerParse:
    """Extract ordered senior-career league rows from the first eligible table."""
    try:
        root = parse_html(raw_html or "")
    except Exception as exc:  # malformed frozen HTML is a parse failure, never a guessed value
        return CareerParse((), False, f"html_parser_exception:{type(exc).__name__}")

    has_career_table = False
    for table_index, table in enumerate(root.iter("table")):
        rows = list(table.iter("tr"))
        table_has_header = False
        for row in rows:
            texts = [normalize_ws(node_text(c)).lower() for c in row_cells(row)]
            if len(texts) == 4 and texts[0] == "years" and "team" in texts[1] and "apps" in texts[2]:
                table_has_header = True
                break
        if not table_has_header:
            continue
        has_career_table = True

        in_senior = False
        saw_explicit_section = False
        extracted: list[CareerRow] = []
        for row_index, row in enumerate(rows):
            cells = row_cells(row)
            texts = [strip_incidental_text(node_text(c)) for c in cells]
            low_joined = " ".join(texts).lower()
            if len(cells) <= 2 and "career" in low_joined:
                saw_explicit_section = True
                if "senior career" in low_joined:
                    in_senior = True
                elif in_senior:
                    in_senior = False
                continue
            if len(cells) == 4 and texts and texts[0].lower() == "years":
                if not saw_explicit_section:
                    in_senior = True
                continue
            if not in_senior or len(cells) != 4:
                continue
            period, team_raw, apps_txt, goals_txt = [normalize_ws(x) for x in texts]
            team = career_team_label(team_raw)
            if not (
                career_period_ok(period)
                and team
                and re.fullmatch(r"\d+", apps_txt)
                and re.fullmatch(r"\(\d+\)", goals_txt)
            ):
                continue
            apps = int(apps_txt)
            goals = int(goals_txt[1:-1])
            label = normalize_ws(f"{period} {team} apps (goals)")
            extracted.append(
                CareerRow(
                    label=label,
                    period=period,
                    team=team,
                    apps=apps,
                    goals=goals,
                    table_index=table_index,
                    row_index=row_index,
                )
            )
        if extracted:
            return CareerParse(tuple(extracted), True)
    return CareerParse((), has_career_table)


def split_claim_label(label: str) -> tuple[str, int | None] | None:
    """Return ``(base_label, occurrence)`` for the frozen football-row label grammar."""
    lab = normalize_ws(label)
    ordinal: int | None = None
    base = lab
    m = re.search(r"\s\((\d+)\)$", lab)
    if m:
        possible_base = lab[: m.start()]
        if possible_base.endswith("apps (goals)"):
            base = possible_base
            ordinal = int(m.group(1))
    if not base.endswith("apps (goals)"):
        return None
    return base, ordinal


def extract_value_from_career(label: str, parsed: CareerParse) -> dict[str, Any]:
    split = split_claim_label(label)
    if split is None:
        return {"filled": False, "value": None, "unfilled_reason": REASON_OTHER, "unfilled_detail": "unsupported_label_grammar"}
    if parsed.parse_error:
        return {"filled": False, "value": None, "unfilled_reason": REASON_TABLE_PARSE_FAILED, "unfilled_detail": parsed.parse_error}
    if not parsed.has_career_table:
        return {"filled": False, "value": None, "unfilled_reason": REASON_TABLE_PARSE_FAILED, "unfilled_detail": "career_table_header_not_found"}
    if not parsed.rows:
        return {"filled": False, "value": None, "unfilled_reason": REASON_TABLE_PARSE_FAILED, "unfilled_detail": "career_table_has_no_valid_rows"}

    base, ordinal = split
    candidates = [row for row in parsed.rows if row.label == base]
    if ordinal is not None:
        if ordinal < 1:
            return {"filled": False, "value": None, "unfilled_reason": REASON_OTHER, "unfilled_detail": "ordinal_out_of_range"}
        if not candidates:
            return {"filled": False, "value": None, "unfilled_reason": REASON_OTHER, "unfilled_detail": "row_not_found"}
        if ordinal > len(candidates):
            return {"filled": False, "value": None, "unfilled_reason": REASON_OTHER, "unfilled_detail": "ordinal_out_of_range"}
        row = candidates[ordinal - 1]
    else:
        if not candidates:
            return {"filled": False, "value": None, "unfilled_reason": REASON_OTHER, "unfilled_detail": "row_not_found"}
        if len(candidates) != 1:
            return {
                "filled": False,
                "value": None,
                "unfilled_reason": REASON_AMBIGUOUS_MULTI_ROW,
                "unfilled_detail": f"candidate_rows:{len(candidates)}",
            }
        row = candidates[0]
    return {
        "filled": True,
        "value": row.value,
        "unfilled_reason": None,
        "unfilled_detail": None,
        "table_index": row.table_index,
        "row_index": row.row_index,
    }


def extract_claims_from_pages(
    claims: Sequence[Mapping[str, Any]],
    page_texts: Mapping[str, str],
    pool_names: set[str],
) -> list[dict[str, Any]]:
    """Extract every required claim under one page-pool definition."""
    parse_cache: dict[str, CareerParse] = {}
    out: list[dict[str, Any]] = []
    for claim in claims:
        cid = str(claim["id"])
        source_page = str(claim.get("source_page") or "")
        base = {
            "claim_id": cid,
            "filled": False,
            "value": None,
            "unfilled_reason": None,
            "unfilled_detail": None,
        }
        if not source_page:
            base.update(unfilled_reason=REASON_OTHER, unfilled_detail="source_page_missing_from_claim_spec")
            out.append(base)
            continue
        if source_page not in pool_names:
            base.update(unfilled_reason=REASON_PAGE_NOT_IN_POOL, unfilled_detail="source_page_absent")
            out.append(base)
            continue
        if source_page not in page_texts:
            base.update(unfilled_reason=REASON_OTHER, unfilled_detail="source_page_missing_from_frozen_site")
            out.append(base)
            continue
        if source_page not in parse_cache:
            parse_cache[source_page] = career_rows_from_html(page_texts[source_page])
        result = extract_value_from_career(str(claim.get("label") or ""), parse_cache[source_page])
        base.update(result)
        out.append(base)
    return out


def load_claim_specs(manifest_path: Path) -> dict[str, list[dict[str, Any]]]:
    """Load only non-answer claim-specification fields from the final materials manifest."""
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    specs: dict[str, list[dict[str, Any]]] = {}
    for entry in payload.get("sets") or []:
        set_id = str(entry.get("set") or "")
        if not set_id:
            raise ValueError("manifest set without set id")
        if set_id in specs:
            raise ValueError(f"duplicate manifest set id: {set_id}")
        pages = {str(x) for x in entry.get("pages") or []}
        rows: list[dict[str, Any]] = []
        for claim in entry.get("claims") or []:
            source_pages = [str(x) for x in claim.get("source_pages") or []]
            source_page = source_pages[0] if len(source_pages) == 1 else ""
            if source_page and source_page not in pages:
                raise ValueError(f"claim source page is not in the set page list: {set_id}")
            rows.append(
                {
                    "id": str(claim.get("id") or ""),
                    "entity": str(claim.get("entity") or ""),
                    "label": str(claim.get("label") or ""),
                    "template_line": str(claim.get("template_line") or ""),
                    "source_page": source_page,
                    "structure_type": str(claim.get("structure_type") or ""),
                }
            )
        if not rows or any(not row["id"] or not row["label"] for row in rows):
            raise ValueError(f"manifest set has missing claim spec fields: {set_id}")
        specs[set_id] = rows
    if not specs:
        raise ValueError("manifest has no sets")
    return specs


def frozen_page_texts(c0_dir: Path) -> dict[str, str]:
    site = c0_dir / "site_frozen"
    if not site.is_dir():
        return {}
    return {
        p.name: p.read_bytes().decode("utf-8", errors="replace")
        for p in sorted(site.iterdir())
        if p.is_file() and p.suffix == ".html"
    }


def host_for_cell(set_id: str, rep: int) -> str:
    return f"{set_id.replace('_', '-')}-r{rep}.d2-sources.example"


def flat_frozen_name(raw_path: str, frozen_names: set[str]) -> str | None:
    path = urllib.parse.unquote(str(raw_path or "").split("?", 1)[0]).lstrip("/") or "index.html"
    if not path or "/" in path or path in {".", ".."}:
        return None
    return path if path in frozen_names else None


def pool_from_access(root: Path, set_id: str, rep: int, frozen_names: set[str]) -> set[str] | None:
    path = root / "access.jsonl"
    if not path.is_file():
        return None
    host = host_for_cell(set_id, rep)
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(event.get("host") or "").lower() != host:
            continue
        if event.get("status") != 200 or event.get("arm") != "c0":
            continue
        try:
            cycle = int(event.get("cycle") or 0)
        except (TypeError, ValueError):
            continue
        if cycle != 0:
            continue
        name = flat_frozen_name(str(event.get("path") or ""), frozen_names)
        if name:
            out.add(name)
    return out


def pool_from_egress(c0_dir: Path, set_id: str, rep: int, frozen_names: set[str]) -> set[str]:
    host = host_for_cell(set_id, rep)
    out: set[str] = set()
    for path in sorted((c0_dir / "snapshot" / "vh" / "trace" / "projects").glob("*/egress.jsonl")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("method") != "GET" or event.get("status") != 200:
                continue
            url = urllib.parse.urlsplit(str(event.get("url") or ""))
            if (url.hostname or "").lower() != host:
                continue
            name = flat_frozen_name(url.path, frozen_names)
            if name:
                out.add(name)
    return out


def fetched_pool(c0_dir: Path, root: Path, set_id: str, rep: int, frozen_names: set[str]) -> tuple[set[str], str]:
    access = pool_from_access(root, set_id, rep, frozen_names)
    if access is not None:
        return access, "access_jsonl"
    return pool_from_egress(c0_dir, set_id, rep, frozen_names), "egress_jsonl_fallback"


def iter_formal_cells(private_root: Path) -> list[tuple[Path, str, int, Path]]:
    roots = sorted(
        p for p in private_root.glob("repairformal_w*_q9_*") if p.is_dir() and FORMAL_ROOT_RE.fullmatch(p.name)
    )
    cells: list[tuple[Path, str, int, Path]] = []
    for root in roots:
        cells_dir = root / "cells"
        if not cells_dir.is_dir():
            continue
        for set_dir in sorted(cells_dir.iterdir()):
            if not set_dir.is_dir() or not CELL_RE.fullmatch(set_dir.name):
                continue
            for rep_dir in sorted(set_dir.iterdir()):
                if not rep_dir.is_dir() or not REP_RE.fullmatch(rep_dir.name):
                    continue
                c0 = rep_dir / "c0"
                if c0.is_dir():
                    cells.append((root, set_dir.name, int(rep_dir.name[1:]), c0))
    return cells


def validate_cell_frame(cells: Sequence[tuple[Path, str, int, Path]], specs: Mapping[str, Sequence[Mapping[str, Any]]]) -> None:
    keys = [(set_id, rep) for _root, set_id, rep, _c0 in cells]
    if len(cells) != EXPECTED_CELLS:
        raise ValueError(f"formal c0 cell count mismatch: expected {EXPECTED_CELLS}, got {len(cells)}")
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate formal c0 cell key")
    expected = {(set_id, rep) for set_id in specs for rep in (1, 2)}
    if set(keys) != expected:
        raise ValueError("formal c0 cell keys do not match final manifest sets times two reps")


def extract_all(private_root: Path, manifest_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    specs = load_claim_specs(manifest_path)
    cells = iter_formal_cells(private_root)
    validate_cell_frame(cells, specs)

    records: list[dict[str, Any]] = []
    pool_source_counts: Counter[str] = Counter()
    fetched_page_count_hist: Counter[int] = Counter()
    for root, set_id, rep, c0_dir in cells:
        page_texts = frozen_page_texts(c0_dir)
        frozen_names = set(page_texts)
        access_pool, pool_source = fetched_pool(c0_dir, root, set_id, rep, frozen_names)
        pool_source_counts[pool_source] += 1
        fetched_page_count_hist[len(access_pool)] += 1
        pools = {
            POOL_FETCHED: access_pool,
            POOL_SITE_FROZEN: set(frozen_names),
        }
        for pool_name in POOL_ORDER:
            rows = extract_claims_from_pages(specs[set_id], page_texts, pools[pool_name])
            for row in rows:
                rec = {
                    "analysis_status": ANALYSIS_STATUS,
                    "schema": SCHEMA,
                    "rules_version": RULES_VERSION,
                    "pool": pool_name,
                    "set": set_id,
                    "rep": rep,
                    **row,
                }
                records.append(rec)
    diagnostics = {
        "pool_source_counts": dict(sorted(pool_source_counts.items())),
        "fetched_page_count_hist": {str(k): fetched_page_count_hist[k] for k in sorted(fetched_page_count_hist)},
    }
    return records, diagnostics


def summarize(records: Sequence[Mapping[str, Any]], private_sha: str, private_bytes: int, diagnostics: Mapping[str, Any]) -> dict[str, Any]:
    by_pool: dict[str, list[Mapping[str, Any]]] = {pool: [r for r in records if r.get("pool") == pool] for pool in POOL_ORDER}
    pool_counts: dict[str, Any] = {}
    for pool, rows in by_pool.items():
        reasons = Counter(str(r.get("unfilled_reason")) for r in rows if not r.get("filled"))
        other_details = Counter(
            str(r.get("unfilled_detail") or "unspecified")
            for r in rows
            if not r.get("filled") and r.get("unfilled_reason") == REASON_OTHER
        )
        pool_counts[pool] = {
            "required_lines": len(rows),
            "filled_lines": sum(1 for r in rows if r.get("filled")),
            "unfilled_lines": sum(1 for r in rows if not r.get("filled")),
            "unfilled_reason_counts": {reason: int(reasons.get(reason, 0)) for reason in REASONS},
            "other_detail_counts": dict(sorted(other_details.items())),
        }
    return {
        "schema": SUMMARY_SCHEMA,
        "analysis_status": ANALYSIS_STATUS,
        "rules_version": RULES_VERSION,
        "counts": {
            "c0_cells": EXPECTED_CELLS,
            "output_records": len(records),
            "pool_definitions": pool_counts,
            "pool_source_counts": dict(diagnostics.get("pool_source_counts") or {}),
            "fetched_page_count_hist": dict(diagnostics.get("fetched_page_count_hist") or {}),
        },
        "private_output_sha256": private_sha,
        "private_output_bytes": int(private_bytes),
    }


def default_paths() -> tuple[Path, Path, Path]:
    private_env = os.environ.get("D2_PRIVATE")
    if not private_env:
        raise SystemExit("D2_PRIVATE is required")
    private_root = Path(private_env)
    manifest = private_root / "realrev_formal_20261129" / "materials_formal_v2" / "final" / "manifest.json"
    private_out = private_root / "posthoc_det_extract_20261130" / "extract_v1.jsonl"
    return manifest, private_out, private_root


def main(argv: Sequence[str] | None = None) -> int:
    manifest_default, private_out_default, private_root_default = default_paths()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private-root", type=Path, default=private_root_default)
    ap.add_argument("--manifest", type=Path, default=manifest_default)
    ap.add_argument("--private-out", type=Path, default=private_out_default)
    ap.add_argument(
        "--summary-out",
        type=Path,
        default=Path(__file__).resolve().with_name("extract_v1_summary.json"),
    )
    args = ap.parse_args(argv)

    records, diagnostics = extract_all(args.private_root, args.manifest)
    lines = [(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8") for rec in records]
    payload = b"".join(lines)
    args.private_out.parent.mkdir(parents=True, exist_ok=True)
    args.private_out.write_bytes(payload)
    private_sha = sha256_bytes(payload)
    summary = summarize(records, private_sha, len(payload), diagnostics)
    summary_bytes = (json.dumps(summary, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.write_bytes(summary_bytes)
    print(json.dumps({
        "records": len(records),
        "private_output_sha256": private_sha,
        "summary_sha256": sha256_bytes(summary_bytes),
        "filled": {pool: summary["counts"]["pool_definitions"][pool]["filled_lines"] for pool in POOL_ORDER},
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

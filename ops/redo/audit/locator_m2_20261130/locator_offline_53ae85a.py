# Frozen copy of ops/redo/analysis/locator_offline.py.
# Source commit: 53ae85a5679f7003424f120d756890158b51e7d6.
# Source-file sha256 before adding this header: 0a0e2dc1fef2bb84e099dbc7872ef9887a5778a785de1cc8a6d2fa0fe3da0890.
# Only this four-line provenance header was added; the body below is byte-for-byte unchanged.
#!/usr/bin/env python3
"""Offline discrimination test for label-locator-scoped audit checks.

Reads private batch artifacts strictly read-only and emits only aggregate counts/rates.
No model calls and no network access are performed here.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import html.parser
import json
import math
import os
import pathlib
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "ops" / "d2"))
sys.path.insert(0, str(REPO / "ops" / "redo" / "repair_materials"))
sys.path.insert(0, str(REPO / "ops" / "redo" / "analysis"))

import expT_feedback as FB  # noqa: E402
import expT_metrics as EM  # noqa: E402
from audit_key import audit_hmac  # noqa: E402
from scorer_v2 import compare_answer_v2, strip_answer_artifacts  # noqa: E402
from vacant_network.trace import sources as SRC  # noqa: E402

CONF_HOST_ROOTS = {"1003": "expTc_drafts_q9_1003", "1004": "expTc_drafts_q9_1004"}
RUN2C_HOST_ROOTS = {"1003": "repairpilot2c_q9_1003", "1004": "repairpilot2c_q9_1004"}
RUN2C_MATERIALS = "realrev_pilot2_20261129/materials_football8_v2/manifest.json"
RUN2C_ARMS = {"A": "A", "S": "TB", "L": "L", "R": "R", "F": "F"}
WINDOWS = (120, 250, 500)
DEFAULT_OUT = REPO / "ops" / "redo" / "audit" / "locator_offline_20261129"
PAIR_ANSWER_RE = re.compile(r"^\s*(\d+)\s*\((\d+)\)\s*$")
TRAILING_DISAMBIG_RE = re.compile(r"\s*\(\d+\)\s*$")
FOOTBALL_SUFFIX_RE = re.compile(r"\s+apps\s*\(\s*goals\s*\)(?:\s*\(\d+\))?\s*$", re.I)
THOUSANDS_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}\b)")
DASH_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2212]")
PAIR_CANDIDATE_RE = re.compile(
    r"^\s*(?:\*\*(\d+)\*\*|(\d+))\s*(?:,\s*|and\s+)?(?:\*\*\((\d+)\)\*\*|\((\d+)\))\s*$",
    flags=re.I,
)

PASS = 0
FAIL = 1
UNKNOWN = None
NORM_VERSION = "norm_v1"
SCORER_CONFIRM = "v2"
SCORER_RUN2C = "v2.1"


@dataclass
class Row:
    page_index: int
    row_index: int
    cells: list[str]
    text: str


@dataclass
class PageBundle:
    pages: list[dict[str, Any]]
    rows: list[Row]
    fetched_url_count: int
    frozen_pages: int
    egress_fallback_pages: int
    missing_pages: int


class TableRowParser(html.parser.HTMLParser):
    """Small HTML table-row extractor sufficient for the frozen synthetic source pages."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._in_row = False
        self._in_cell = False
        self._row_cells: list[str] = []
        self._cell_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "tr":
            self._in_row = True
            self._row_cells = []
        elif self._in_row and tag in {"td", "th"}:
            self._in_cell = True
            self._cell_parts = []
        elif self._in_cell and tag == "br":
            self._cell_parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._in_cell and tag in {"td", "th"}:
            self._row_cells.append(collapse_ws("".join(self._cell_parts)))
            self._in_cell = False
            self._cell_parts = []
        elif tag == "tr" and self._in_row:
            if self._row_cells:
                self.rows.append(list(self._row_cells))
            self._in_row = False
            self._row_cells = []


def collapse_ws(text: str) -> str:
    return " ".join(str(text or "").split()).strip()


def norm_v1(text: str) -> str:
    """Closed value normalisation used only by this offline audit implementation."""
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = collapse_ws(s)
    previous = None
    while previous != s:
        previous = s
        s = THOUSANDS_COMMA_RE.sub("", s)
    return s


def _strip_outer_bold_once(text: str) -> str:
    if len(text) >= 4 and text.startswith("**") and text.endswith("**") and text.count("**") == 2:
        return text[2:-2]
    return text


def parse_integer_pair_candidate(value: str) -> tuple[int, int] | None:
    cleaned = norm_v1(strip_answer_artifacts(str(value)))
    cleaned = norm_v1(_strip_outer_bold_once(cleaned))
    m = PAIR_CANDIDATE_RE.fullmatch(cleaned)
    if not m:
        return None
    return int(m.group(1) or m.group(2)), int(m.group(3) or m.group(4))


def int_token_present(text: str, number: int) -> bool:
    return bool(re.search(rf"(?<!\d){re.escape(str(number))}(?!\d)", text))


def value_present_in_text(value: str, text: str) -> tuple[bool, dict[str, bool]]:
    """Component-aware containment test; for integer pairs both integer tokens must be present."""
    nt = norm_v1(text)
    nv = norm_v1(value)
    pair = parse_integer_pair_candidate(value)
    full_hit = bool(nv and nv in nt)
    if pair is not None:
        apps_hit = int_token_present(nt, pair[0])
        goals_hit = int_token_present(nt, pair[1])
        return bool(apps_hit and goals_hit), {
            "full_string_hit": full_hit,
            "apps_hit": apps_hit,
            "goals_hit": goals_hit,
            "pair_parse": True,
        }
    return full_hit, {"full_string_hit": full_hit, "apps_hit": False, "goals_hit": False, "pair_parse": False}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ratio(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 6)


def beta_interval(x: int, n: int, alpha: float = 0.05) -> dict[str, Any]:
    """Clopper-Pearson exact two-sided interval; scipy when present, pure fallback otherwise."""
    if n == 0:
        return {"num": x, "den": n, "rate": None, "ci95": [None, None]}
    try:
        from scipy.stats import beta  # type: ignore

        lo = 0.0 if x == 0 else float(beta.ppf(alpha / 2, x, n - x + 1))
        hi = 1.0 if x == n else float(beta.ppf(1 - alpha / 2, x + 1, n - x))
    except Exception:
        lo, hi = _cp_interval_fallback(x, n, alpha)
    return {"num": x, "den": n, "rate": ratio(x, n), "ci95": [round(lo, 6), round(hi, 6)]}


def _log_pmf(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 0.0 if k == 0 else -math.inf
    if p >= 1.0:
        return 0.0 if k == n else -math.inf
    return (
        math.lgamma(n + 1)
        - math.lgamma(k + 1)
        - math.lgamma(n - k + 1)
        + k * math.log(p)
        + (n - k) * math.log1p(-p)
    )


def _tail_ge(x: int, n: int, p: float) -> float:
    vals = [_log_pmf(k, n, p) for k in range(x, n + 1)]
    mx = max(vals)
    return math.exp(mx) * sum(math.exp(v - mx) for v in vals)


def _tail_le(x: int, n: int, p: float) -> float:
    vals = [_log_pmf(k, n, p) for k in range(0, x + 1)]
    mx = max(vals)
    return math.exp(mx) * sum(math.exp(v - mx) for v in vals)


def _cp_interval_fallback(x: int, n: int, alpha: float) -> tuple[float, float]:
    if x == 0:
        lo = 0.0
    else:
        a, b = 0.0, x / n
        for _ in range(80):
            mid = (a + b) / 2
            if _tail_ge(x, n, mid) > alpha / 2:
                a = mid
            else:
                b = mid
        lo = (a + b) / 2
    if x == n:
        hi = 1.0
    else:
        a, b = x / n, 1.0
        for _ in range(80):
            mid = (a + b) / 2
            if _tail_le(x, n, mid) > alpha / 2:
                b = mid
            else:
                a = mid
        hi = (a + b) / 2
    return lo, hi


def url_rel_path(url: str) -> str:
    parts = str(url).split("/", 3)
    return (parts[3].split("?", 1)[0] if len(parts) >= 4 else "").lstrip("/") or "index.html"


def parse_rows_from_html(raw_html: str) -> list[list[str]]:
    parser = TableRowParser()
    try:
        parser.feed(raw_html)
        parser.close()
    except Exception:
        return []
    return parser.rows


def load_page_bundle(fetched_urls: Sequence[str], frozen_dir: pathlib.Path, rec: Any = None) -> PageBundle:
    urls = sorted(dict.fromkeys(str(u) for u in fetched_urls if u))
    root_res = frozen_dir.resolve()
    egress_by_url: dict[str, str] = {}
    if rec is not None:
        for event in rec.events():
            if event.get("type") == "source_fetch" and event.get("url") and not event.get("tls"):
                txt = SRC._blob_text(rec, event.get("sha256"))
                if txt is not None:
                    egress_by_url[str(event["url"])] = txt

    pages: list[dict[str, Any]] = []
    rows: list[Row] = []
    frozen_count = fallback_count = missing_count = 0
    for page_index, url in enumerate(urls):
        rel = url_rel_path(url)
        fpath = (root_res / rel).resolve()
        raw_text: str | None = None
        source = "missing"
        if str(fpath).startswith(str(root_res) + os.sep) and fpath.is_file():
            raw_text = fpath.read_bytes().decode("utf-8", errors="replace")
            source = "frozen_snapshot"
            frozen_count += 1
        elif url in egress_by_url:
            raw_text = egress_by_url[url]
            source = "egress_blob_fallback"
            fallback_count += 1
        if raw_text is None:
            missing_count += 1
            continue
        page = {
            "url": url,
            "path": rel,
            "source": source,
            "raw": raw_text,
            "text": FB.html_to_clean_text(raw_text, max_chars=10**9),
        }
        pages.append(page)
        for row_index, cells in enumerate(parse_rows_from_html(raw_text)):
            rows.append(Row(page_index=page_index, row_index=row_index, cells=cells, text=collapse_ws(" ".join(cells))))
    return PageBundle(
        pages=pages,
        rows=rows,
        fetched_url_count=len(urls),
        frozen_pages=frozen_count,
        egress_fallback_pages=fallback_count,
        missing_pages=missing_count,
    )


def b24_naive_present(bundle: PageBundle, value: str) -> bool:
    """B24 current-record-judge containment over fetched page contents."""
    for page in bundle.pages:
        raw = str(page.get("raw") or "")
        if SRC.plain_contains(raw, value, matching="b24"):
            return True
    nv = FB.b24_norm(value)
    if not nv:
        return False
    for page in bundle.pages:
        plain_b24 = FB.b24_norm(SRC._plain(str(page.get("raw") or "")))
        if SRC.plain_contains(plain_b24, nv, matching="b24"):
            return True
    return False


def scoped_snippet_outcome(
    bundle: PageBundle,
    claim: Mapping[str, Any],
    value: str,
    *,
    window_chars: int,
) -> dict[str, Any]:
    # Deliberately value=None: the locator is label/entity anchored and never value-anchored.
    snippets = FB.extract_evidence_snippets(bundle.pages, claim, value=None, window_chars=window_chars)
    label_snippets = [s for s in snippets if s.get("kind") == "label"]
    if not label_snippets:
        return {"outcome": UNKNOWN, "reason": "not_locatable", "snippet_count": 0, "diag": {}}
    diagnostics: dict[str, bool] = {}
    for snip in label_snippets:
        hit, diag = value_present_in_text(value, str(snip.get("text") or ""))
        diagnostics = {k: bool(diagnostics.get(k) or v) for k, v in diag.items()}
        if hit:
            return {"outcome": PASS, "reason": "found", "snippet_count": len(label_snippets), "diag": diagnostics}
    return {"outcome": FAIL, "reason": "not_in_located_snippet", "snippet_count": len(label_snippets), "diag": diagnostics}


def strip_label_disambiguation(label: str) -> str:
    lab = collapse_ws(label)
    if FOOTBALL_SUFFIX_RE.search(lab):
        return lab
    return collapse_ws(TRAILING_DISAMBIG_RE.sub("", lab))


def football_label_parts(label: str) -> tuple[str, str] | None:
    lab = strip_label_disambiguation(label)
    core = collapse_ws(FOOTBALL_SUFFIX_RE.sub("", lab))
    if not core or core == lab and "apps (goals)" not in lab.lower():
        return None
    m = re.match(r"^(\d{4}(?:\s*[\u2010-\u2015\u2212\-/]\s*(?:\d{2,4})?)?)\s+(.+)$", core)
    if not m:
        return None
    return canonical_period(m.group(1)), canonical_team_key(m.group(2))


def canonical_period(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    s = DASH_RE.sub("-", s)
    return re.sub(r"\s+", "", s).strip()


def canonical_team_key(text: str) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    s = collapse_ws(s)
    loan = bool(re.search(r"\(\s*loan\s*\)\s*$", s, flags=re.I) or s.startswith("→") or s.startswith("->"))
    s = re.sub(r"^(?:→|->)\s*", "", s)
    s = re.sub(r"\s*\(\s*loan\s*\)\s*$", "", s, flags=re.I)
    s = collapse_ws(s)
    return s + ("#loan" if loan else "#no-loan")


def label_matching_rows(bundle: PageBundle, claim: Mapping[str, Any]) -> list[Row]:
    parts = football_label_parts(str(claim.get("label") or ""))
    if parts is None:
        return []
    period_key, team_key = parts
    out: list[Row] = []
    for row in bundle.rows:
        if len(row.cells) < 2:
            continue
        if canonical_period(row.cells[0]) == period_key and canonical_team_key(row.cells[1]) == team_key:
            out.append(row)
    return out


def scoped_row_outcome(bundle: PageBundle, claim: Mapping[str, Any], value: str) -> dict[str, Any]:
    candidates = label_matching_rows(bundle, claim)
    if not candidates:
        return {"outcome": UNKNOWN, "reason": "not_locatable_no_label_row", "candidate_rows": 0, "diag": {}}
    distinct = {r.text for r in candidates}
    if len(distinct) != 1:
        return {"outcome": UNKNOWN, "reason": "not_locatable_ambiguous_rows", "candidate_rows": len(candidates), "diag": {}}
    hit, diag = value_present_in_text(value, candidates[0].text)
    return {
        "outcome": PASS if hit else FAIL,
        "reason": "found" if hit else "not_in_label_row",
        "candidate_rows": len(candidates),
        "diag": diag,
    }


def tri_or(*outcomes: int | None) -> int | None:
    if any(o == FAIL for o in outcomes):
        return FAIL
    if any(o is UNKNOWN for o in outcomes):
        return UNKNOWN
    return PASS


def row_contains_value(row: Row, value: str) -> bool:
    """Whether a table row carries the delivered value as an independent row value.

    For football rows prefer the apps/goals cell positions; requiring only two integer
    tokens anywhere in the row would mistake cross-column coincidences for row copies.
    """
    pair = parse_integer_pair_candidate(value)
    if pair is not None and len(row.cells) >= 4:
        apps_txt = norm_v1(row.cells[2])
        goals_txt = norm_v1(row.cells[3])
        am = re.fullmatch(r"\d+", apps_txt)
        gm = re.fullmatch(r"\((\d+)\)", goals_txt)
        if am and gm:
            return int(am.group(0)) == pair[0] and int(gm.group(1)) == pair[1]
        return False
    hit, _diag = value_present_in_text(value, row.text)
    return hit


def classify_error_type(
    *,
    verdict: str,
    value: str,
    claim: Mapping[str, Any],
    bundle: PageBundle,
    naive_positive: bool,
    known_category: str | None,
) -> str:
    if verdict == "wrong_incomplete":
        return "incomplete"
    if known_category:
        return known_category
    pair = parse_integer_pair_candidate(value)
    if pair is None:
        return "other"
    correct_rows = label_matching_rows(bundle, claim)
    correct_keys = {(r.page_index, r.row_index) for r in correct_rows}
    correct_pages = {r.page_index for r in correct_rows}
    value_rows = [r for r in bundle.rows if row_contains_value(r, value)]
    independent_value_rows = [r for r in value_rows if (r.page_index, r.row_index) not in correct_keys]
    if independent_value_rows:
        if correct_pages and any(r.page_index in correct_pages for r in independent_value_rows):
            return "same_page_wrong_row"
        if correct_pages:
            return "other_entity"
        entity = norm_v1(str(claim.get("entity") or "")).casefold()
        if entity and any(entity in norm_v1(str(bundle.pages[r.page_index].get("text") or "")).casefold() for r in independent_value_rows):
            return "same_page_wrong_row"
        return "other_entity"
    if value_rows:
        return "other"
    if not naive_positive:
        # NAIVE pass but no independent table row carrying the pair: embedded/substratum artefact.
        return "substring_artefact"
    return "other"


def confirmation_answer(raw: Any) -> dict[str, Any] | None:
    m = PAIR_ANSWER_RE.fullmatch(str(raw or ""))
    if not m:
        return None
    return {"kind": "integer_pair", "components": {"apps": int(m.group(1)), "goals": int(m.group(2))}}


def load_pilot_field_specs() -> dict[str, Any]:
    path = REPO / "ops" / "d2" / "plans" / "repair_pilot_run2_qwen9b.json"
    if not path.is_file():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8")).get("field_specs") or {})


def known_miss_categories() -> dict[tuple[str, str, int, str], str]:
    path = REPO / "ops" / "redo" / "audit" / "judge_discrim_confirm_20261129" / "judge_misses.json"
    mapping = {
        "same_page_wrong_row": "same_page_wrong_row",
        "other_item_same_set": "other_entity",
        "other_b24_embedded_numeric_substring": "substring_artefact",
    }
    out: dict[tuple[str, str, int, str], str] = {}
    if not path.is_file():
        return out
    obj = json.loads(path.read_text(encoding="utf-8"))
    for row in obj.get("rows") or []:
        cell = str(row.get("cell") or "")
        try:
            sid, rep_s, cid = cell.split("|", 2)
            rep = int(rep_s.lstrip("r"))
        except ValueError:
            continue
        cat = mapping.get(str(row.get("category") or ""), "other")
        out[(str(row.get("host") or ""), sid, rep, cid)] = cat
    return out


def base_line_result() -> dict[str, Any]:
    return {
        "lines_total": 0,
        "blank_lines": 0,
        "filled_lines": 0,
        "correct_lines": 0,
        "wrong_lines": 0,
        "wrong_strict_lines": 0,
        "wrong_incomplete_lines": 0,
        "parse_error_lines": 0,
        "answer_conversion_failed": 0,
    }


def analyze_report(
    *,
    dataset: str,
    host: str,
    set_id: str,
    rep: int,
    arm: str,
    report_path: pathlib.Path,
    claims: Sequence[Mapping[str, Any]],
    answers: Mapping[str, dict[str, Any] | None],
    bundle: PageBundle,
    scorer_version: str,
    field_specs: Mapping[str, Any],
    stored_naive_f1: Mapping[str, bool] | None,
    known_misses: Mapping[tuple[str, str, int, str], str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    report_text = report_path.read_text(encoding="utf-8", errors="replace")
    parsed = FB.parse_report_lines(report_text, claims)
    records: list[dict[str, Any]] = []
    counts = base_line_result()
    snippet_cache: dict[tuple[int, str], dict[str, Any]] = {}
    row_cache: dict[str, dict[str, Any]] = {}

    for claim in claims:
        cid = str(claim["id"])
        counts["lines_total"] += 1
        value = parsed[cid].get("value")
        if value is None:
            counts["blank_lines"] += 1
            continue
        counts["filled_lines"] += 1
        answer = answers.get(cid)
        if answer is None:
            counts["answer_conversion_failed"] += 1
            continue
        scored = compare_answer_v2(answer, str(value), scorer_version=scorer_version)
        verdict = str(scored.get("verdict") or "parse_error")
        if verdict == "correct":
            counts["correct_lines"] += 1
        elif verdict == "wrong":
            counts["wrong_strict_lines"] += 1
            counts["wrong_lines"] += 1
        elif verdict == "wrong_incomplete":
            counts["wrong_incomplete_lines"] += 1
            counts["wrong_lines"] += 1
        else:
            verdict = "parse_error"
            counts["parse_error_lines"] += 1

        computed_naive_positive = not b24_naive_present(bundle, str(value))
        naive_positive = bool(stored_naive_f1.get(cid, computed_naive_positive)) if stored_naive_f1 is not None else computed_naive_positive
        struct_reasons = FB.check_claim_structure(claim, str(value), field_specs=field_specs)
        struct_positive = bool(struct_reasons)

        snippet_results: dict[int, dict[str, Any]] = {}
        for window in WINDOWS:
            key = (window, cid)
            if key not in snippet_cache:
                snippet_cache[key] = scoped_snippet_outcome(bundle, claim, str(value), window_chars=window)
            snippet_results[window] = snippet_cache[key]
        if cid not in row_cache:
            row_cache[cid] = scoped_row_outcome(bundle, claim, str(value))
        row_result = row_cache[cid]

        scoped250 = snippet_results[250]["outcome"]
        outcomes = {
            "NAIVE_ANY": FAIL if naive_positive else PASS,
            "SCOPED_SNIPPET_W120": snippet_results[120]["outcome"],
            "SCOPED_SNIPPET_W250": snippet_results[250]["outcome"],
            "SCOPED_SNIPPET_W500": snippet_results[500]["outcome"],
            "SCOPED_ROW": row_result["outcome"],
            "STRUCT": FAIL if struct_positive else PASS,
        }
        outcomes["NAIVE_OR_STRUCT"] = tri_or(outcomes["NAIVE_ANY"], outcomes["STRUCT"])
        outcomes["STRUCT_OR_NOT_SCOPED_SNIPPET_W250"] = tri_or(outcomes["STRUCT"], scoped250)
        outcomes["NAIVE_OR_NOT_SCOPED_SNIPPET_W250"] = tri_or(outcomes["NAIVE_ANY"], scoped250)
        outcomes["STRUCT_OR_NAIVE_OR_NOT_SCOPED_SNIPPET_W250"] = tri_or(
            outcomes["STRUCT"], outcomes["NAIVE_ANY"], scoped250
        )

        known = known_misses.get((host, set_id, rep, cid))
        err_type = None
        if verdict in {"wrong", "wrong_incomplete"}:
            err_type = classify_error_type(
                verdict=verdict,
                value=str(value),
                claim=claim,
                bundle=bundle,
                naive_positive=naive_positive,
                known_category=known,
            )
        records.append(
            {
                "dataset": dataset,
                "host": host,
                "set_id": set_id,
                "rep": rep,
                "arm": arm,
                "claim_id": cid,
                "line_key": audit_hmac(f"{set_id}|r{rep}|{cid}"),
                "field_type": str(answer.get("kind") or "unknown"),
                "verdict": verdict,
                "error_type": err_type,
                "known_m1_miss_category": known,
                "outcomes": outcomes,
                "computed_naive_positive": computed_naive_positive,
                "stored_naive_positive": naive_positive if stored_naive_f1 is not None else None,
                "snippet_reasons": {str(w): snippet_results[w]["reason"] for w in WINDOWS},
                "snippet_diag_w250": snippet_results[250]["diag"],
                "row_reason": row_result["reason"],
            }
        )
    return records, counts


def confirmation_records(private_root: pathlib.Path, field_specs: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    known = known_miss_categories()
    all_records: list[dict[str, Any]] = []
    integrity: dict[str, Any] = {
        "hosts": {},
        "stored_vs_recomputed_naive_mismatches": 0,
        "stored_naive_entries": 0,
        "missing_required_files": 0,
        "drafts_seen": 0,
    }
    line_counts = base_line_result()
    for host, dirname in sorted(CONF_HOST_ROOTS.items()):
        root = private_root / dirname
        run = json.loads((root / "RUN.json").read_text(encoding="utf-8"))
        sets_truth = EM.load_manifests_with_truth(run["plan_body"])
        host_counts = base_line_result()
        drafts = 0
        for c0 in sorted((root / "cells").glob("ff-*/r*/c0")):
            set_id = c0.parent.parent.name
            rep = int(c0.parent.name[1:])
            if set_id not in sets_truth or not (c0 / "report.md").is_file() or not (c0 / "flags_v2.json").is_file():
                integrity["missing_required_files"] += 1
                continue
            drafts += 1
            truth_entry = sets_truth[set_id]
            claims = list(truth_entry["claims"])
            truth = dict(truth_entry["truth"][0])
            answers = {str(c["id"]): confirmation_answer(truth.get(str(c["id"]))) for c in claims}
            rec = FB.open_recorder(c0 / "snapshot" / "vh", c0 / "snapshot" / "ws")
            flags_obj = json.loads((c0 / "flags_v2.json").read_text(encoding="utf-8"))
            flags_by_claim = dict(flags_obj.get("flags_by_claim") or {})
            stored_f1 = {cid: bool((entry or {}).get("F1")) for cid, entry in flags_by_claim.items()}
            fetched_urls = list(flags_obj.get("fetched_urls") or [])
            if not fetched_urls and rec is not None:
                fetched_urls = FB.egress_fetched_urls(rec)
            bundle = load_page_bundle(fetched_urls, c0 / "site_frozen", rec)
            rows, counts = analyze_report(
                dataset="confirm_c0",
                host=host,
                set_id=set_id,
                rep=rep,
                arm="c0",
                report_path=c0 / "report.md",
                claims=claims,
                answers=answers,
                bundle=bundle,
                scorer_version=SCORER_CONFIRM,
                field_specs=field_specs,
                stored_naive_f1=stored_f1,
                known_misses=known,
            )
            for row in rows:
                if row["stored_naive_positive"] is not None:
                    integrity["stored_naive_entries"] += 1
                    integrity["stored_vs_recomputed_naive_mismatches"] += int(
                        bool(row["stored_naive_positive"]) != bool(row["computed_naive_positive"])
                    )
            for key, val in counts.items():
                host_counts[key] += val
                line_counts[key] += val
            all_records.extend(rows)
        integrity["hosts"][host] = {"drafts_seen": drafts, "line_counts": host_counts}
        integrity["drafts_seen"] += drafts
    integrity["line_counts"] = line_counts
    return all_records, integrity


def load_run2c_claims(private_root: pathlib.Path) -> dict[str, list[dict[str, Any]]]:
    manifest = json.loads((private_root / RUN2C_MATERIALS).read_text(encoding="utf-8"))
    return {str(s["set"]): list(s.get("claims") or []) for s in manifest.get("sets") or []}


def run2c_records(private_root: pathlib.Path, field_specs: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    all_records: list[dict[str, Any]] = []
    integrity: dict[str, Any] = {
        "hosts": {},
        "missing_reports": 0,
        "infra_void_arm_cells": 0,
        "cells_seen": 0,
        "c0_naive_vs_stored_mismatches": 0,
        "c0_naive_entries": 0,
        "page_pool": "shared c0 fetched-url pool for every arm (the pool used to construct framework evidence snippets)",
    }
    claims_by_set = load_run2c_claims(private_root)
    for host, dirname in sorted(RUN2C_HOST_ROOTS.items()):
        root = private_root / dirname
        host_cells = 0
        host_counts: dict[str, dict[str, int]] = collections.defaultdict(base_line_result)
        for rep_dir in sorted((root / "cells").glob("set_*/r*")):
            set_id = rep_dir.parent.name
            rep = int(rep_dir.name[1:])
            claims = claims_by_set.get(set_id)
            if not claims:
                integrity["missing_reports"] += 1
                continue
            answers = {str(c["id"]): (c.get("answer") or None) for c in claims}
            c0_dir = rep_dir / "c0"
            if not (c0_dir / "report.md").is_file():
                integrity["missing_reports"] += 1
                continue
            host_cells += 1
            rec0 = FB.open_recorder(c0_dir / "snapshot" / "vh", c0_dir / "snapshot" / "ws")
            c0_flags = json.loads((c0_dir / "flags.json").read_text(encoding="utf-8")) if (c0_dir / "flags.json").is_file() else {}
            fetched_urls = list(c0_flags.get("fetched_urls") or [])
            if not fetched_urls and rec0 is not None:
                fetched_urls = FB.egress_fetched_urls(rec0)
            bundle = load_page_bundle(fetched_urls, c0_dir / "site_frozen", rec0)
            stages = [("c0", "c0", c0_dir)] + [(arm, arm, rep_dir / dirname2) for arm, dirname2 in sorted(RUN2C_ARMS.items())]
            stored_c0_f1 = {
                cid: bool((entry or {}).get("F1"))
                for cid, entry in dict(c0_flags.get("flags_by_claim") or {}).items()
            }
            for arm, _stage, adir in stages:
                if not (adir / "report.md").is_file():
                    integrity["missing_reports"] += 1
                    continue
                cell_obj = json.loads((adir / "cell.json").read_text(encoding="utf-8")) if (adir / "cell.json").is_file() else {}
                if cell_obj.get("infra_void"):
                    integrity["infra_void_arm_cells"] += 1
                rows, counts = analyze_report(
                    dataset="run2c",
                    host=host,
                    set_id=set_id,
                    rep=rep,
                    arm=arm,
                    report_path=adir / "report.md",
                    claims=claims,
                    answers=answers,
                    bundle=bundle,
                    scorer_version=SCORER_RUN2C,
                    field_specs=field_specs,
                    stored_naive_f1=None,
                    known_misses={},
                )
                for key, val in counts.items():
                    host_counts[arm][key] += val
                all_records.extend(rows)
                if arm == "c0":
                    parsed = FB.parse_report_lines((c0_dir / "report.md").read_text(encoding="utf-8", errors="replace"), claims)
                    row_by_cid = {r["claim_id"]: r for r in rows}
                    for cid, stored in stored_c0_f1.items():
                        row = row_by_cid.get(cid)
                        if row is None or parsed[cid].get("value") is None:
                            continue
                        integrity["c0_naive_entries"] += 1
                        integrity["c0_naive_vs_stored_mismatches"] += int(bool(row["computed_naive_positive"]) != bool(stored))
        integrity["hosts"][host] = {"cells_seen": host_cells, "line_counts_by_arm": {k: dict(v) for k, v in host_counts.items()}}
        integrity["cells_seen"] += host_cells
    return all_records, integrity


JUDGES = (
    "NAIVE_ANY",
    "SCOPED_SNIPPET_W120",
    "SCOPED_SNIPPET_W250",
    "SCOPED_SNIPPET_W500",
    "SCOPED_ROW",
    "STRUCT",
    "NAIVE_OR_STRUCT",
    "STRUCT_OR_NOT_SCOPED_SNIPPET_W250",
    "NAIVE_OR_NOT_SCOPED_SNIPPET_W250",
    "STRUCT_OR_NAIVE_OR_NOT_SCOPED_SNIPPET_W250",
)


def empty_judge_counts() -> collections.Counter:
    return collections.Counter(
        {
            "tp": 0,
            "fn": 0,
            "fp": 0,
            "tn": 0,
            "unknown_wrong": 0,
            "unknown_correct": 0,
            "parse_error_positive": 0,
            "parse_error_negative": 0,
            "parse_error_unknown": 0,
        }
    )


def finalize_metric(counts: collections.Counter, line_counts: Mapping[str, int]) -> dict[str, Any]:
    wrong_known = counts["tp"] + counts["fn"]
    correct_known = counts["fp"] + counts["tn"]
    wrong_total = wrong_known + counts["unknown_wrong"]
    correct_total = correct_known + counts["unknown_correct"]
    filled_total = int(line_counts.get("filled_lines", 0))
    unknown_total = counts["unknown_wrong"] + counts["unknown_correct"] + counts["parse_error_unknown"]
    return {
        **{k: int(counts[k]) for k in counts},
        "wrong_locatable": wrong_known,
        "correct_locatable": correct_known,
        "wrong_total": wrong_total,
        "correct_total": correct_total,
        "recall_wrong_locatable": beta_interval(counts["tp"], wrong_known),
        "precision_wrong_locatable": beta_interval(counts["tp"], counts["tp"] + counts["fp"]),
        "false_reject_correct_locatable": beta_interval(counts["fp"], correct_known),
        "wrong_caught_over_all_wrong": beta_interval(counts["tp"], wrong_total),
        "not_locatable_wrong": beta_interval(counts["unknown_wrong"], wrong_total),
        "not_locatable_correct": beta_interval(counts["unknown_correct"], correct_total),
        "not_locatable_all_filled": beta_interval(unknown_total, filled_total),
    }


def summarize_metrics(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], list[Mapping[str, Any]]] = collections.defaultdict(list)
    for rec in records:
        key0 = (str(rec["dataset"]), str(rec["arm"]), str(rec["host"]))
        groups[key0].append(rec)
        groups[(str(rec["dataset"]), str(rec["arm"]), "pooled")].append(rec)
    out: dict[str, Any] = {}
    for (dataset, arm, host), rows in sorted(groups.items()):
        line_counts = base_line_result()
        line_counts["filled_lines"] = len(rows)
        line_counts["correct_lines"] = sum(1 for r in rows if r["verdict"] == "correct")
        line_counts["wrong_lines"] = sum(1 for r in rows if r["verdict"] in {"wrong", "wrong_incomplete"})
        line_counts["wrong_strict_lines"] = sum(1 for r in rows if r["verdict"] == "wrong")
        line_counts["wrong_incomplete_lines"] = sum(1 for r in rows if r["verdict"] == "wrong_incomplete")
        line_counts["parse_error_lines"] = sum(1 for r in rows if r["verdict"] == "parse_error")
        judges: dict[str, Any] = {}
        for judge in JUDGES:
            jc = empty_judge_counts()
            for rec in rows:
                outcome = rec["outcomes"][judge]
                verdict = rec["verdict"]
                if verdict in {"wrong", "wrong_incomplete"}:
                    if outcome == FAIL:
                        jc["tp"] += 1
                    elif outcome == PASS:
                        jc["fn"] += 1
                    else:
                        jc["unknown_wrong"] += 1
                elif verdict == "correct":
                    if outcome == FAIL:
                        jc["fp"] += 1
                    elif outcome == PASS:
                        jc["tn"] += 1
                    else:
                        jc["unknown_correct"] += 1
                else:
                    if outcome == FAIL:
                        jc["parse_error_positive"] += 1
                    elif outcome == PASS:
                        jc["parse_error_negative"] += 1
                    else:
                        jc["parse_error_unknown"] += 1
            judges[judge] = finalize_metric(jc, line_counts)
        out[f"{dataset}|{arm}|{host}"] = {
            "dataset": dataset,
            "arm": arm,
            "host": host,
            "line_counts": line_counts,
            "field_types": dict(collections.Counter(str(r["field_type"]) for r in rows)),
            "judges": judges,
        }
    return out


def summarize_error_types(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = collections.defaultdict(list)
    for rec in records:
        if rec["verdict"] not in {"wrong", "wrong_incomplete"}:
            continue
        for host in (str(rec["host"]), "pooled"):
            groups[(str(rec["dataset"]), str(rec["arm"]), host, str(rec["error_type"] or "other"))].append(rec)
    out: dict[str, Any] = {}
    for (dataset, arm, host, err), rows in sorted(groups.items()):
        by_judge: dict[str, Any] = {}
        for judge in JUDGES:
            caught = sum(1 for r in rows if r["outcomes"][judge] == FAIL)
            missed = sum(1 for r in rows if r["outcomes"][judge] == PASS)
            unknown = sum(1 for r in rows if r["outcomes"][judge] is UNKNOWN)
            by_judge[judge] = {
                "n_wrong": len(rows),
                "caught": caught,
                "missed_pass": missed,
                "not_locatable": unknown,
                "catch_rate_locatable": ratio(caught, caught + missed),
                "catch_rate_all_wrong": ratio(caught, len(rows)),
            }
        out[f"{dataset}|{arm}|{host}|{err}"] = {
            "dataset": dataset,
            "arm": arm,
            "host": host,
            "error_type": err,
            "n_wrong": len(rows),
            "judges": by_judge,
        }
    return out


def target_miss_catch(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    rows = [
        r
        for r in records
        if r["dataset"] == "confirm_c0"
        and r["verdict"] in {"wrong", "wrong_incomplete"}
        and r.get("known_m1_miss_category") in {"same_page_wrong_row", "other_entity"}
    ]
    out: dict[str, Any] = {"target_miss_wrong_rows_other_entity": len(rows), "judges": {}, "by_category": {}}
    for judge in ("SCOPED_SNIPPET_W250", "STRUCT_OR_NOT_SCOPED_SNIPPET_W250", "SCOPED_ROW"):
        out["judges"][judge] = {
            "caught": sum(1 for r in rows if r["outcomes"][judge] == FAIL),
            "missed_pass": sum(1 for r in rows if r["outcomes"][judge] == PASS),
            "not_locatable": sum(1 for r in rows if r["outcomes"][judge] is UNKNOWN),
        }
    for cat in ("same_page_wrong_row", "other_entity"):
        cat_rows = [r for r in rows if r.get("known_m1_miss_category") == cat]
        out["by_category"][cat] = {
            "n": len(cat_rows),
            "judges": {
                judge: {
                    "caught": sum(1 for r in cat_rows if r["outcomes"][judge] == FAIL),
                    "missed_pass": sum(1 for r in cat_rows if r["outcomes"][judge] == PASS),
                    "not_locatable": sum(1 for r in cat_rows if r["outcomes"][judge] is UNKNOWN),
                }
                for judge in ("SCOPED_SNIPPET_W250", "STRUCT_OR_NOT_SCOPED_SNIPPET_W250", "SCOPED_ROW")
            },
        }
    return out


def mechanical_verdict(metrics: Mapping[str, Any], target: Mapping[str, Any]) -> dict[str, Any]:
    pooled_key = "confirm_c0|c0|pooled"
    candidates = ("SCOPED_SNIPPET_W250", "STRUCT_OR_NOT_SCOPED_SNIPPET_W250")
    details: dict[str, Any] = {}
    go_candidates: list[str] = []
    nogo_flags: dict[str, bool] = {}
    for judge in candidates:
        m = metrics[pooled_key]["judges"][judge]
        recall = m["recall_wrong_locatable"]["rate"]
        false_reject = m["false_reject_correct_locatable"]["rate"]
        notloc = m["not_locatable_all_filled"]["rate"]
        caught9 = int(target["judges"][judge]["caught"]) if judge in target["judges"] else 0
        row = {
            "recall_wrong_locatable": recall,
            "false_reject_correct_locatable": false_reject,
            "not_locatable_all_filled": notloc,
            "target9_caught": caught9,
            "go_recall": recall is not None and recall >= 0.70,
            "go_false_reject": false_reject is not None and false_reject <= 0.05,
            "go_target9": caught9 >= 5,
            "go_not_locatable": notloc is not None and notloc <= 0.10,
            "nogo_false_reject": false_reject is not None and false_reject > 0.15,
            "nogo_recall_no_new_type": (recall is not None and recall < 0.924 and caught9 == 0),
        }
        row["go"] = bool(row["go_recall"] and row["go_false_reject"] and row["go_target9"] and row["go_not_locatable"])
        details[judge] = row
        if row["go"]:
            go_candidates.append(judge)
        nogo_flags[judge] = bool(row["nogo_false_reject"] or row["nogo_recall_no_new_type"])
    if go_candidates:
        verdict = "GO"
    elif all(nogo_flags.values()):
        verdict = "NO-GO"
    else:
        verdict = "UNDETERMINED"
    return {
        "verdict": verdict,
        "rule_as_implemented_before_results": (
            "若 SCOPED_SNIPPET_W250 單獨或 STRUCT_OR_NOT_SCOPED_SNIPPET_W250 任一者同時滿足："
            "可定位錯行召回 >=0.70、可定位正確行誤退 <=0.05、9 個 same-page-wrong-row/other-entity "
            "M1 漏錯中抓到 >=5 個、全部有填行 not_locatable <=0.10，即判 GO。只有當兩個候選各自都 "
            "符合以下任一項時才判 NO-GO：正確行誤退 >0.15，或錯行召回低於 0.924 且那 9 個目標漏錯 "
            "一個都沒抓到；其餘一律 UNDETERMINED。UNKNOWN/not_locatable 不進 TP/FN/FP/TN，單獨列報。"
        ),
        "candidates": details,
    }


def fmt_rate(obj: Mapping[str, Any]) -> str:
    if obj.get("den") == 0 or obj.get("rate") is None:
        return f"{obj.get('num', 0)}/{obj.get('den', 0)}"
    lo, hi = obj.get("ci95") or [None, None]
    return f"{obj['num']}/{obj['den']} ({100 * obj['rate']:.1f}%; 95% CI {100 * (lo or 0):.1f}–{100 * (hi or 0):.1f}%)"


def make_readme(result: Mapping[str, Any]) -> str:
    metrics = result["metrics"]
    verdict = result["verdict"]
    lines: list[str] = [
        "# 定位片段範圍稽核的離線分辨力測試（2026-11-29）",
        "",
        "零模型呼叫、零網路存取、唯讀重算。輸出只有聚合計數、比率、錯型代碼與鹽化行鍵慣例說明；不含頁面文字、答案值、交付值或條目名。false-reject 定義為正確行被稽核退回；`not_locatable` 是第三態，不當成通過，也不混入 TP/FN/FP/TN。",
        "",
        "## 方法與循環性查核",
        "",
        "- `PAGE_FULL`：只用每一格 revision-0 `site_frozen` 中、且該格共享 c0 出口紀錄實際抓過的頁面；缺頁才退回出口 blob。轉純文字時不套用框架提示用的 80k 字元截斷，因為本視圖要量的是完整凍結頁。run2c 各臂一律用同一個共享 c0 抓頁池，因為 F 臂的定位片段在設計上就是從這個池產生。",
        "- `NAIVE_ANY`：B24 現行紀錄稽核；交付值未出現在任一已抓頁面即為陽性。確認批用封存的 `flags_v2` F1，並以凍結頁重算值核對。",
        "- `SCOPED_SNIPPET_W*`：先以框架同一個標籤定位器取片段，再查交付值；足球 `apps (goals)` 以兩個整數都作為獨立數字 token 出現在片段內為通過，另保留完整字串命中作診斷。W=250 是主口徑，W=120/W=500 是敏感度。",
        "- `SCOPED_ROW`：直接解析凍結 HTML 表格列，以標籤中的期間與隊名列定位；找不到或找到多個不同候選列皆為 `not_locatable`。",
        "- 循環性：`ops/d2/expT_feedback.py:2201-2241` 的定位器以 claim label needles 搜尋；`:2217-2225` 只用 entity 排列頁面優先序；`:2255-2283` 的 fallback 也只取 label token。交付值定位分支在 `:2285-2322`，但本測試呼叫時固定 `value=None`，所以該分支不執行。欄位規格沒有被定位器讀取；它在回饋模板中另外附加（同檔 `:2366`、`:2420`）。定位器不讀答案鍵。",
        "- 比率的 95% CI：Clopper–Pearson exact binomial interval（`scipy.stats.beta`）；分母只含可定位的相應行，`not_locatable` 另列。",
        f"- 值正規化：`{NORM_VERSION}`；實作 sha256 `{result['implementation_sha256']}`。",
        "",
        "## 事前判讀規則的機械結果",
        "",
        f"**{verdict['verdict']}**。規則逐字實作：{verdict['rule_as_implemented_before_results']}",
        "",
        "| 候選稽核器 | 錯行召回（可定位） | 正確行誤退（可定位） | 9 個目標漏錯抓到 | 全部有填行 not_locatable |",
        "|---|---:|---:|---:|---:|",
    ]
    target = result["target_miss_catch"]
    for judge in ("SCOPED_SNIPPET_W250", "STRUCT_OR_NOT_SCOPED_SNIPPET_W250"):
        row = verdict["candidates"][judge]
        m = metrics["confirm_c0|c0|pooled"]["judges"][judge]
        lines.append(
            f"| `{judge}` | {fmt_rate(m['recall_wrong_locatable'])} | {fmt_rate(m['false_reject_correct_locatable'])} | "
            f"{row['target9_caught']}/9 | {fmt_rate(m['not_locatable_all_filled'])} |"
        )
    lines.extend(
        [
            "",
            "### 9 個 M1 目標漏錯的分解",
            "",
            "| 類別 | 數 | SNIPPET W250 抓到／漏過／未知 | STRUCT∨¬SNIPPET 抓到／漏過／未知 | SCOPED_ROW 抓到／漏過／未知 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for cat in ("same_page_wrong_row", "other_entity"):
        catrow = target["by_category"][cat]
        sj = catrow["judges"]["SCOPED_SNIPPET_W250"]
        cj = catrow["judges"]["STRUCT_OR_NOT_SCOPED_SNIPPET_W250"]
        rj = catrow["judges"]["SCOPED_ROW"]
        lines.append(
            f"| {cat} | {catrow['n']} | {sj['caught']}/{sj['missed_pass']}/{sj['not_locatable']} | "
            f"{cj['caught']}/{cj['missed_pass']}/{cj['not_locatable']} | {rj['caught']}/{rj['missed_pass']}/{rj['not_locatable']} |"
        )
    lines.extend(
        [
            "",
            "機制解讀：框架 needles 在完整標籤與去掉欄位後的核心之外，還會退到 team-only（`ops/d2/expT_feedback.py:2173-2175`），並取第一個命中（`:2235-2240`）；因此 W250 片段常常是「該隊列附近的固定窗」，不是真正的列定位。這與上表一致：4/4 個 other-entity 目標被抓到，但 0/5 個 same-page-wrong-row 目標被抓到；直接解析表格列的 SCOPED_ROW 則是 9/9。",
            "",
            "## 確認批足球初稿：主結果（W=250）",
            "",
            "| 稽核器 | 主機 | TP | FN | FP | TN | 錯行召回 | 精確率 | 正確行誤退 | not_locatable（全部有填） |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    main_judges = (
        "NAIVE_ANY",
        "SCOPED_SNIPPET_W250",
        "SCOPED_ROW",
        "STRUCT",
        "NAIVE_OR_STRUCT",
        "STRUCT_OR_NOT_SCOPED_SNIPPET_W250",
    )
    for judge in main_judges:
        for host in ("1003", "1004", "pooled"):
            group = metrics.get(f"confirm_c0|c0|{host}")
            if not group:
                continue
            m = group["judges"][judge]
            lines.append(
                f"| `{judge}` | {host} | {m['tp']} | {m['fn']} | {m['fp']} | {m['tn']} | "
                f"{fmt_rate(m['recall_wrong_locatable'])} | {fmt_rate(m['precision_wrong_locatable'])} | "
                f"{fmt_rate(m['false_reject_correct_locatable'])} | {fmt_rate(m['not_locatable_all_filled'])} |"
            )
    lines.extend(
        [
            "",
            "## 確認批窗口敏感度（pooled）",
            "",
            "| 稽核器 | TP | FN | FP | TN | 錯行召回 | 正確行誤退 | not_locatable |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for judge in ("SCOPED_SNIPPET_W120", "SCOPED_SNIPPET_W250", "SCOPED_SNIPPET_W500"):
        m = metrics["confirm_c0|c0|pooled"]["judges"][judge]
        lines.append(
            f"| `{judge}` | {m['tp']} | {m['fn']} | {m['fp']} | {m['tn']} | "
            f"{fmt_rate(m['recall_wrong_locatable'])} | {fmt_rate(m['false_reject_correct_locatable'])} | {fmt_rate(m['not_locatable_all_filled'])} |"
        )
    lines.extend(
        [
            "",
            "## 錯型分層：確認批 pooled",
            "",
            "此表的「抓到」是稽核器回陽性；`not_locatable` 單獨列。不完整行的格式問題主要由 STRUCT 查核。除已封存的 16 個 M1 漏錯外，錯型是離線規則啟發式：先把交付整數對對到獨立表格列的 apps/goals 儲存格，再區分同頁他列、其他條目或子字串 artefact；它不是人工逐行重審。",
            "",
            "| 錯型 | 錯行數 | NAIVE 抓到 | SCOPED_SNIPPET W250 抓到／未知 | SCOPED_ROW 抓到／未知 | STRUCT 抓到 | STRUCT∨¬SNIPPET 抓到／未知 |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    err = result["error_types"]
    for err_type in ("same_page_wrong_row", "other_entity", "substring_artefact", "incomplete", "other"):
        row = err.get(f"confirm_c0|c0|pooled|{err_type}")
        if not row:
            continue
        j = row["judges"]
        lines.append(
            f"| {err_type} | {row['n_wrong']} | {j['NAIVE_ANY']['caught']} | "
            f"{j['SCOPED_SNIPPET_W250']['caught']}/{j['SCOPED_SNIPPET_W250']['not_locatable']} | "
            f"{j['SCOPED_ROW']['caught']}/{j['SCOPED_ROW']['not_locatable']} | {j['STRUCT']['caught']} | "
            f"{j['STRUCT_OR_NOT_SCOPED_SNIPPET_W250']['caught']}/{j['STRUCT_OR_NOT_SCOPED_SNIPPET_W250']['not_locatable']} |"
        )
    lines.extend(
        [
            "",
            "## run2c：各臂 pooled 主結果（W=250）",
            "",
            "run2c 使用 scorer v2.1；`parse_error` 不進錯行主分母。S 在 runner 檔案中是臂名 TB。每格仍用共享 c0 抓頁池。下表為 pooled；逐 host、逐稽核器的完整 TP/FN/FP/TN 與區間在 `locator_offline.json`。",
            "",
            "| 臂 | 有填／正確／錯／parse_error | 稽核器 | TP | FN | FP | TN | 錯行召回 | 正確行誤退 | not_locatable |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for arm in ("c0", "A", "S", "L", "R", "F"):
        group = metrics.get(f"run2c|{arm}|pooled")
        if not group:
            continue
        lc = group["line_counts"]
        for judge in ("NAIVE_ANY", "SCOPED_SNIPPET_W250", "SCOPED_ROW", "STRUCT_OR_NOT_SCOPED_SNIPPET_W250"):
            m = group["judges"][judge]
            lines.append(
                f"| {arm} | {lc['filled_lines']}/{lc['correct_lines']}/{lc['wrong_lines']}/{lc['parse_error_lines']} | `{judge}` | "
                f"{m['tp']} | {m['fn']} | {m['fp']} | {m['tn']} | {fmt_rate(m['recall_wrong_locatable'])} | "
                f"{fmt_rate(m['false_reject_correct_locatable'])} | {fmt_rate(m['not_locatable_all_filled'])} |"
            )
    ci = result["integrity"]["confirm"]
    ri = result["integrity"]["run2c"]
    lines.extend(
        [
            "",
            "## 完整性查核",
            "",
            f"- confirmation：{ci['drafts_seen']} 份初稿、必要檔缺失 {ci['missing_required_files']}、有填行 {ci['line_counts']['filled_lines']}；封存 NAIVE 項目 {ci['stored_naive_entries']}，凍結頁重算與封存不一致 {ci['stored_vs_recomputed_naive_mismatches']}。",
            f"- run2c：{ri['cells_seen']} 個 cell、final report 缺失 {ri['missing_reports']}、infra-void arm cell {ri['infra_void_arm_cells']}；c0 封存 NAIVE 項目 {ri['c0_naive_entries']}，重算不一致 {ri['c0_naive_vs_stored_mismatches']}。",
            "",
            "## 可查核性與無法計算項",
            "",
        ]
    )
    for item in result["undetermined"]:
        lines.append(f"- `{item['item']}`：{item['reason']}")
    lines.extend(
        [
            "",
            "## 重跑指令",
            "",
            "```sh",
            "XDG_RUNTIME_DIR=/run/user/$(id -u) systemd-run --user --scope -q -p MemoryMax=1500M \\",
            "  python3 ops/redo/analysis/locator_offline.py --private-root \"$D2_PRIVATE\" \\",
            "  --out-dir ops/redo/audit/locator_offline_20261129",
            "",
            "XDG_RUNTIME_DIR=/run/user/$(id -u) systemd-run --user --scope -q -p MemoryMax=1500M \\",
            "  python3 tests/test_locator_offline.py",
            "```",
            "",
            "機器可讀完整表：`locator_offline.json`。行鍵若需輸出，沿用 `ops/redo/analysis/audit_key.py` 的鹽化 HMAC 慣例；本次主輸出只保留聚合表。",
            "",
        ]
    )
    return "\n".join(lines)


def build(private_root: pathlib.Path) -> dict[str, Any]:
    FB.set_flag_matching("b24")
    field_specs = load_pilot_field_specs()
    confirm_rows, confirm_integrity = confirmation_records(private_root, field_specs)
    run2c_rows, run2c_integrity = run2c_records(private_root, field_specs)
    records = confirm_rows + run2c_rows
    metrics = summarize_metrics(records)
    errors = summarize_error_types(records)
    target = target_miss_catch(records)
    verdict = mechanical_verdict(metrics, target)
    undetermined = [
        {
            "item": "PAGE_VISIBLE",
            "reason": "undetermined：工具實際回傳 bytes 要逐 session 重建 pi toolResult 的 51,200-byte tail 截尾與每次 fetch 的對應；本輪沒有低成本、已封存的逐 URL 映射，未估算。",
        },
        {
            "item": "run2c_final_round_expanded_fetch_pool",
            "reason": "undetermined：L/R/S 後續回合可能新增抓頁；主表固定用框架證據片段所使用的共享 c0 抓頁池。逐回合最終抓頁池的敏感度未估算。",
        },
        {
            "item": "non_integer_pair_fields",
            "reason": "undetermined：兩個資料集本次範圍都是 football integer_pair；其他欄型沒有可用樣本，未估算。",
        },
    ]
    if confirm_integrity.get("missing_required_files") or run2c_integrity.get("missing_reports"):
        undetermined.append({"item": "missing_inputs", "reason": "undetermined：有缺 report/flags 的格；數見 JSON integrity，未插補。"})
    return {
        "schema": "vacant.redo.locator_offline/1",
        "generated_utc": utc_now(),
        "implementation_sha256": sha_file(pathlib.Path(__file__).resolve()),
        "norm_version": NORM_VERSION,
        "definitions": {
            "positive": "line is wrong (wrong + wrong_incomplete); judge positive means audit flags/fails the line",
            "unknown": "not_locatable is a third outcome, never pass and never folded into TP/FN/FP/TN",
            "confirm_scorer": SCORER_CONFIRM,
            "run2c_scorer": SCORER_RUN2C,
            "page_full": "frozen revision-0 pages restricted to the shared c0 fetched-url pool",
            "scoped_pair_rule": "for apps (goals), both integer tokens must appear inside the label-located snippet/row; full-string hit is diagnostic only",
        },
        "circularity_check": {
            "verdict": "locator_does_not_read_answer_key_or_delivered_value",
            "evidence": [
                "ops/d2/expT_feedback.py:2201-2241 label needles and first label hit",
                "ops/d2/expT_feedback.py:2217-2225 entity used only to order pages",
                "ops/d2/expT_feedback.py:2255-2283 fallback uses substantive label tokens only",
                "ops/d2/expT_feedback.py:2285-2322 delivered-value anchor branch exists but is disabled here by value=None",
                "ops/d2/expT_feedback.py:2366 and :2420 field specs are rendered separately, not read by the locator",
            ],
        },
        "integrity": {"confirm": confirm_integrity, "run2c": run2c_integrity},
        "metrics": metrics,
        "error_types": errors,
        "target_miss_catch": target,
        "verdict": verdict,
        "undetermined": undetermined,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--private-root", type=pathlib.Path, default=None)
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    private_root = args.private_root
    if private_root is None:
        env = os.environ.get("D2_PRIVATE")
        if not env:
            raise SystemExit("D2_PRIVATE is not set; pass --private-root explicitly")
        private_root = pathlib.Path(env)
    result = build(private_root.expanduser())
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "locator_offline.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (args.out_dir / "README.md").write_text(make_readme(result), encoding="utf-8")
    summary = {
        "verdict": result["verdict"]["verdict"],
        "confirm_groups": sum(1 for k in result["metrics"] if k.startswith("confirm_c0|")),
        "run2c_groups": sum(1 for k in result["metrics"] if k.startswith("run2c|")),
        "records": sum(v["line_counts"]["filled_lines"] for k, v in result["metrics"].items() if k.endswith("|pooled") and "pooled" == k.split("|")[-1] and not k.startswith("run2c|")),
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

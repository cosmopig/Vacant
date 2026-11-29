#!/usr/bin/env python3
"""Offline locator-scoped discriminator audit.

Zero model calls and no network.  The public outputs contain only counts, rates,
group codes, field-type labels, detector outcomes, and HMAC row keys; they never
contain source-page text, answer values, candidate values, entity names, URLs, or
private paths.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import hmac
import html.parser
import json
import math
import pathlib
import re
import sys
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

REPO = pathlib.Path(__file__).resolve().parents[3]
for p in (REPO, REPO / "ops" / "d2", REPO / "ops" / "redo" / "repair_materials", REPO / "ops" / "redo" / "analysis"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import expT_feedback as FB  # noqa: E402
import expT_metrics as EM  # noqa: E402
from audit_key import audit_hmac  # noqa: E402
from scorer_v2 import compare_answer_v2  # noqa: E402
from vacant_network.trace import locate as L  # noqa: E402
from vacant_network.trace import sources as S  # noqa: E402

PAIR_RE = re.compile(r"^\s*(\d+)\s*\((\d+)\s*\)\s*$")
HOST_RE = re.compile(r"(?<!\d)(1003|1004)(?!\d)")
VERDICTS = ("correct", "wrong", "wrong_incomplete", "parse_error")
REFERENCE_ROW_OR_ENTRY_MISSES = {
    ("ff-s06", 4, "c04"),
    ("ff-s06", 4, "c05"),
    ("ff-s08", 2, "c06"),
    ("ff-s08", 2, "c09"),
    ("ff-s11", 3, "c11"),
    ("ff-s13", 5, "c13"),
    ("ff-s13", 5, "c14"),
    ("ff-s17", 1, "c08"),
    ("ff-s19", 4, "c11"),
}


def ratio(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 6)


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (Numerical Recipes)."""
    max_iter = 200
    eps = 3.0e-14
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def regularized_beta(x: float, a: float, b: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def beta_ppf(p: float, a: float, b: float) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2.0
        if regularized_beta(mid, a, b) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> dict[str, float | int | None]:
    """Exact two-sided Clopper–Pearson interval for k successes in n trials."""
    if n <= 0:
        return {"k": int(k), "n": int(n), "lower": None, "upper": None}
    k = int(k)
    lower = 0.0 if k == 0 else beta_ppf(alpha / 2.0, k, n - k + 1)
    upper = 1.0 if k == n else beta_ppf(1.0 - alpha / 2.0, k + 1, n - k)
    return {"k": k, "n": int(n), "lower": round(lower, 6), "upper": round(upper, 6)}


class TableRowParser(html.parser.HTMLParser):
    """Small stdlib-only table-row text extractor."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, Any]] = []
        self._in_tr = False
        self._in_cell = False
        self._skip_depth = 0
        self._cells: list[str] = []
        self._cell_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript"):
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "tr":
            self._in_tr = True
            self._cells = []
        elif self._in_tr and tag in ("td", "th"):
            self._in_cell = True
            self._cell_parts = []
        elif self._in_cell and tag == "br":
            self._cell_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "noscript") and self._skip_depth:
            self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag in ("td", "th") and self._in_cell:
            self._cells.append(" ".join("".join(self._cell_parts).split()))
            self._in_cell = False
            self._cell_parts = []
        elif tag == "tr" and self._in_tr:
            if any(self._cells):
                text = " ".join(x for x in self._cells if x)
                self.rows.append({"index": len(self.rows), "cells": list(self._cells), "text": " ".join(text.split())})
            self._in_tr = False
            self._cells = []
            self._in_cell = False
            self._cell_parts = []

    def handle_data(self, data: str) -> None:
        if not self._skip_depth and self._in_cell:
            self._cell_parts.append(data)


def parse_table_rows(raw_html: str) -> list[dict[str, Any]]:
    parser = TableRowParser()
    try:
        parser.feed(raw_html or "")
        parser.close()
    except Exception:  # noqa: BLE001 - malformed frozen HTML means not parseable, not a pass
        return []
    return parser.rows


def row_score(row_text: str, needles: Sequence[str]) -> int:
    low = row_text.lower()
    return sum(len(n) for n in needles if n and n.lower() in low)


def locate_table_row(raw_html: str, claim: Mapping[str, Any]) -> dict[str, Any] | None:
    """Locate one table row using only the claim label needles; ambiguous ties are not locatable."""
    rows = parse_table_rows(raw_html)
    if not rows:
        return None
    needles = FB._label_search_needles(str(claim.get("label") or ""))
    scored = [(row_score(str(r["text"]), needles), r) for r in rows]
    best = max((s for s, _r in scored), default=0)
    if best <= 0:
        return None
    winners = [r for s, r in scored if s == best]
    if len(winners) != 1:
        return None
    return winners[0]


def locate_row_across_pages(pages: Sequence[Mapping[str, Any]], claim: Mapping[str, Any]) -> dict[str, Any] | None:
    """Choose the single highest-scoring row across fetched pages; exact ties are not locatable."""
    needles = FB._label_search_needles(str(claim.get("label") or ""))
    candidates: list[tuple[int, int, dict[str, Any]]] = []
    for page_index, pg in enumerate(pages):
        for row in parse_table_rows(str(pg.get("raw_html") or "")):
            score = row_score(str(row.get("text") or ""), needles)
            if score > 0:
                candidates.append((score, page_index, row))
    if not candidates:
        return None
    best = max(score for score, _pi, _row in candidates)
    winners = [(pi, row) for score, pi, row in candidates if score == best]
    if len(winners) != 1:
        return None
    page_index, row = winners[0]
    return {**row, "page_index": page_index, "score": best}


def pair_ints(value: str) -> list[str]:
    return re.findall(r"\d+", value or "")


def is_integer_pair_claim(claim: Mapping[str, Any], answer: Mapping[str, Any] | None = None) -> bool:
    if answer and answer.get("kind") == "integer_pair":
        return True
    return "apps (goals)" in str(claim.get("label") or "").lower()


def numeric_token_present(text: str, integer_text: str) -> bool:
    return L.contains(text or "", str(int(integer_text)), matching="b24")


def scoped_value_present(claim: Mapping[str, Any], value: str, scope_text: str, answer: Mapping[str, Any] | None = None) -> bool:
    """Membership test inside one scoped text.

    Integer-pair fields require both candidate integers as independent numeric tokens;
    other values use the same literal/B24 comparison core as the record detector.
    """
    val = str(value or "").strip()
    if not val:
        return False
    if is_integer_pair_claim(claim, answer):
        ints = pair_ints(val)
        if len(ints) < 2:
            return False
        return all(numeric_token_present(scope_text, x) for x in ints[:2])
    return L.contains(scope_text or "", val, matching="b24")


def naive_any_present(pages: Sequence[Mapping[str, Any]], value: str) -> bool:
    """Current D3 membership test: literal first, then closed B24 normalization, over any fetched page."""
    val = str(value or "").strip()
    if not val:
        return False
    return any(S.plain_contains(str(p.get("raw_html") or ""), val, matching="b24") for p in pages)


def relpath_for_url(url: str) -> str:
    parts = str(url).split("/", 3)
    return (parts[3].split("?", 1)[0] if len(parts) >= 4 else "").lstrip("/") or "index.html"


def load_cell_pages(c0_dir: pathlib.Path, fetched_urls: Sequence[str]) -> list[dict[str, Any]]:
    """Load raw frozen HTML and the framework's plain text for exactly the fetched URLs.

    Frozen revision-0 files are primary.  The c0 snapshot's egress blobs are only a fallback
    for a fetched URL whose frozen path is absent, matching the runner's B24 fallback intent.
    """
    frozen_root = (c0_dir / "site_frozen").resolve()
    egress_raw: dict[str, str] = {}
    try:
        rec = FB.open_recorder(c0_dir / "snapshot" / "vh", c0_dir / "snapshot" / "ws")
        if rec is not None:
            for event in rec.events():
                if event.get("type") == "source_fetch" and event.get("url") and not event.get("tls"):
                    txt = S._blob_text(rec, event.get("sha256"))
                    if txt is not None:
                        egress_raw[str(event["url"])] = txt
    except Exception:  # noqa: BLE001 - missing or corrupt snapshot simply means no fallback pages
        egress_raw = {}

    pages: list[dict[str, Any]] = []
    for url in sorted(dict.fromkeys(str(u) for u in fetched_urls if u)):
        rel = relpath_for_url(url)
        fpath = (frozen_root / rel).resolve()
        raw: str | None = None
        source = "frozen_snapshot"
        if str(fpath).startswith(str(frozen_root) + pathlib.os.sep) and fpath.is_file():
            raw = fpath.read_bytes().decode("utf-8", errors="replace")
        elif url in egress_raw:
            raw = egress_raw[url]
            source = "egress_blob"
        if raw is None:
            continue
        pages.append({
            "url": url,
            "path": rel,
            "raw_html": raw,
            "text": FB.html_to_clean_text(raw),
            "source": source,
        })
    return pages


def structured_answer(claim: Mapping[str, Any], truth_value: Any) -> dict[str, Any] | None:
    ans = claim.get("answer")
    if isinstance(ans, Mapping) and ans.get("kind") and isinstance(ans.get("components"), Mapping):
        return {"kind": str(ans["kind"]), "components": dict(ans["components"])}
    m = PAIR_RE.fullmatch(str(truth_value or ""))
    if m:
        return {"kind": "integer_pair", "components": {"apps": int(m.group(1)), "goals": int(m.group(2))}}
    return None


def infer_host(root: pathlib.Path, plan: Mapping[str, Any]) -> str:
    m = HOST_RE.search(root.name)
    if m:
        return m.group(1)
    providers = plan.get("providers")
    if not isinstance(providers, list):
        providers = [plan.get("model") or {}]
    for p in providers:
        if isinstance(p, Mapping):
            for key in ("name", "provider", "model"):
                m = HOST_RE.search(str(p.get(key) or ""))
                if m:
                    return m.group(1)
    return "unknown"


def field_type(claim: Mapping[str, Any], answer: Mapping[str, Any] | None) -> str:
    if answer and answer.get("kind"):
        return str(answer["kind"])
    if "apps (goals)" in str(claim.get("label") or "").lower():
        return "integer_pair"
    return "unknown"


def detector_result(present: bool | None) -> str:
    if present is None:
        return "not_locatable"
    return "clear" if present else "flagged"


def evaluate_detectors(
    claim: Mapping[str, Any],
    value: str,
    pages: Sequence[Mapping[str, Any]],
    *,
    windows: Sequence[int],
    field_specs: Mapping[str, Any] | None,
    answer: Mapping[str, Any] | None,
) -> dict[str, str]:
    """Evaluate all detectors for one filled line; `None` membership becomes not_locatable."""
    out: dict[str, str] = {}
    naive = naive_any_present(pages, value)
    struct = bool(FB.check_claim_structure(claim, value, field_specs=field_specs))
    out["NAIVE_ANY"] = detector_result(naive)
    out["STRUCT_OR_NOT_NAIVE_ANY"] = "flagged" if (struct or not naive) else "clear"

    row = locate_row_across_pages(pages, claim)
    row_present: bool | None
    if row is None:
        row_present = None
    else:
        row_present = scoped_value_present(claim, value, str(row["text"]), answer)
    out["SCOPED_ROW"] = detector_result(row_present)
    out["STRUCT_OR_NOT_SCOPED_ROW"] = "flagged" if struct else detector_result(row_present)

    for w in windows:
        snippets = FB.extract_evidence_snippets(pages, claim, value=None, window_chars=int(w))
        label_snippets = [s for s in snippets if s.get("kind") == "label"]
        if not label_snippets:
            snip_present = None
        else:
            snip_present = any(scoped_value_present(claim, value, str(s.get("text") or ""), answer) for s in label_snippets)
        key = f"SCOPED_SNIPPET_W{int(w)}"
        out[key] = detector_result(snip_present)
        combo = f"STRUCT_OR_NOT_SCOPED_SNIPPET_W{int(w)}"
        out[combo] = "flagged" if struct else detector_result(snip_present)
    return out


def first_h1_text(raw_html: str) -> str:
    m = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", raw_html or "")
    if not m:
        return ""
    return " ".join(re.sub(r"<[^>]+>", " ", m.group(1)).split())


def standalone_in_page(claim: Mapping[str, Any], value: str, page: Mapping[str, Any], answer: Mapping[str, Any] | None) -> bool:
    """Complete-value presence for error typing: in one table row when rows exist, else in page plain text."""
    rows = parse_table_rows(str(page.get("raw_html") or ""))
    if rows:
        return any(scoped_value_present(claim, value, str(row.get("text") or ""), answer) for row in rows)
    return scoped_value_present(claim, value, str(page.get("text") or ""), answer)


def classify_error_type(
    claim: Mapping[str, Any],
    value: str,
    verdict: str,
    pages: Sequence[Mapping[str, Any]],
    answer: Mapping[str, Any] | None,
) -> str:
    """Mechanical wrong-line taxonomy; no page text or values are emitted."""
    if verdict == "wrong_incomplete":
        return "incomplete"
    if verdict not in ("wrong", "wrong_incomplete"):
        return "not_applicable"

    entity = str(claim.get("entity") or "").strip().lower()
    standalone_pages = [p for p in pages if standalone_in_page(claim, value, p, answer)]

    # Other entry: the candidate is standalone-present on a fetched page whose main h1 is not the claim entity;
    # when no h1 exists, require the entity text to be absent from the page plain text.
    for pg in standalone_pages:
        raw = str(pg.get("raw_html") or "")
        plain = str(pg.get("text") or "").lower()
        h1 = first_h1_text(raw).lower()
        if entity and ((h1 and entity not in h1) or (not h1 and entity not in plain)):
            return "other_entry"

    # Same-page wrong row: target row locates, while the complete candidate appears in a different row of that page.
    for pg in pages:
        rows = parse_table_rows(str(pg.get("raw_html") or ""))
        if not rows:
            continue
        target = locate_table_row(str(pg.get("raw_html") or ""), claim)
        if target is None:
            continue
        target_index = int(target["index"])
        for row in rows:
            if int(row["index"]) != target_index and scoped_value_present(claim, value, str(row["text"]), answer):
                return "same_page_wrong_row"

    # Substring coincidence: legacy B24 says present, but the value is not standalone-present on any fetched page.
    if naive_any_present(pages, value) and not standalone_pages:
        return "substring_coincidence"
    return "other"


def hmac_row_key(host: str, set_id: str, rep: int, claim_id: str, key_bytes: bytes | None = None) -> str:
    text = f"{host}|{set_id}|r{int(rep)}|{claim_id}"
    if key_bytes is None:
        return audit_hmac(text)
    return hmac.new(key_bytes, text.encode("utf-8"), hashlib.sha256).hexdigest()[:20]


def analyze_roots(
    roots: Sequence[pathlib.Path],
    *,
    windows: Sequence[int] = (120, 250, 500),
    scorer_version: str = "v2",
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    integrity: collections.Counter[str] = collections.Counter()
    input_hosts: list[dict[str, Any]] = []

    for root_index, root in enumerate(roots):
        root = pathlib.Path(root)
        run_path = root / "RUN.json"
        if not run_path.is_file():
            integrity["roots_missing_run_json"] += 1
            continue
        run = json.loads(run_path.read_text(encoding="utf-8"))
        plan = run.get("plan_body") or {}
        host = infer_host(root, plan)
        input_hosts.append({"root_index": root_index, "host": host})
        try:
            sets_truth = EM.load_manifests_with_truth(plan)
        except Exception:  # noqa: BLE001
            integrity["roots_manifest_unreadable"] += 1
            continue
        field_specs = dict(plan.get("field_specs") or {})

        for c0 in sorted((root / "cells").glob("*/r*/c0")):
            integrity["cells_seen"] += 1
            set_id = c0.parent.parent.name
            try:
                rep = int(c0.parent.name[1:])
            except ValueError:
                integrity["cells_bad_rep_name"] += 1
                continue
            if set_id not in sets_truth:
                integrity["cells_missing_manifest_set"] += 1
                continue
            done_path = c0 / "done.json"
            report_path = c0 / "report.md"
            flags_path = c0 / "flags_v2.json" if (c0 / "flags_v2.json").is_file() else c0 / "flags.json"
            if not (done_path.is_file() and report_path.is_file() and flags_path.is_file()):
                integrity["cells_missing_required_files"] += 1
                continue
            done = json.loads(done_path.read_text(encoding="utf-8"))
            if done.get("infra_void"):
                integrity["cells_infra_void"] += 1
                continue
            flags_obj = json.loads(flags_path.read_text(encoding="utf-8"))
            fetched_urls = flags_obj.get("fetched_urls") or done.get("fetched_urls") or []
            if not fetched_urls:
                integrity["cells_missing_fetched_urls"] += 1
            pages = load_cell_pages(c0, fetched_urls)
            if not pages:
                integrity["cells_without_loadable_fetched_pages"] += 1

            truth_entry = sets_truth[set_id]
            claims = list(truth_entry["claims"])
            truth = dict((truth_entry.get("truth") or [{}])[0] or {})
            report_text = report_path.read_text(encoding="utf-8", errors="replace")
            parsed = FB.parse_report_lines(report_text, claims)
            domain = str(truth_entry.get("domain") or "unknown")

            for claim in claims:
                cid = str(claim["id"])
                value = parsed.get(cid, {}).get("value")
                answer = structured_answer(claim, truth.get(cid))
                ftype = field_type(claim, answer)
                base = {
                    "root_index": root_index,
                    "host": host,
                    "set_id": set_id,
                    "rep": rep,
                    "claim_id": cid,
                    "dataset": domain,
                    "field_type": ftype,
                    "reference_miss_key": (set_id, rep, cid) in REFERENCE_ROW_OR_ENTRY_MISSES,
                }
                if value is None:
                    rows.append({**base, "line_status": "blank", "verdict": "blank", "detectors": {}, "error_type": "not_applicable"})
                    continue
                if answer is None:
                    rows.append({**base, "line_status": "unscorable", "verdict": "unscorable", "detectors": {}, "error_type": "not_applicable"})
                    integrity["unscorable_lines"] += 1
                    continue
                scored = compare_answer_v2(answer, str(value), scorer_version=scorer_version)
                verdict = str(scored.get("verdict") or "parse_error")
                if verdict not in VERDICTS:
                    verdict = "parse_error"
                detectors = evaluate_detectors(
                    claim,
                    str(value),
                    pages,
                    windows=windows,
                    field_specs=field_specs,
                    answer=answer,
                )
                error_type = classify_error_type(claim, str(value), verdict, pages, answer)
                rows.append({
                    **base,
                    "line_status": "filled",
                    "verdict": verdict,
                    "detectors": detectors,
                    "error_type": error_type,
                })

    return {
        "rows": rows,
        "integrity": dict(integrity),
        "input_hosts": input_hosts,
        "windows": [int(w) for w in windows],
        "scorer_version": scorer_version,
    }


def detector_names(windows: Sequence[int]) -> list[str]:
    names = ["NAIVE_ANY", "STRUCT_OR_NOT_NAIVE_ANY"]
    for w in windows:
        names.extend([f"SCOPED_SNIPPET_W{int(w)}", f"STRUCT_OR_NOT_SCOPED_SNIPPET_W{int(w)}"])
    names.extend(["SCOPED_ROW", "STRUCT_OR_NOT_SCOPED_ROW"])
    return names


def metric_row(group: Mapping[str, str], detector: str, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    tp = fn = fp = tn = 0
    notloc_wrong = notloc_correct = blank = parse_error = unscorable = 0
    wrong_total = correct_total = 0
    reference_found = reference_caught = 0
    for r in rows:
        verdict = r.get("verdict")
        if verdict == "blank":
            blank += 1
            continue
        if verdict == "parse_error":
            parse_error += 1
            continue
        if verdict == "unscorable":
            unscorable += 1
            continue
        positive = verdict in ("wrong", "wrong_incomplete")
        negative = verdict == "correct"
        if not (positive or negative):
            continue
        wrong_total += int(positive)
        correct_total += int(negative)
        if positive and r.get("reference_miss_key"):
            reference_found += 1
        state = (r.get("detectors") or {}).get(detector)
        if state == "not_locatable" or state is None:
            notloc_wrong += int(positive)
            notloc_correct += int(negative)
            continue
        flagged = state == "flagged"
        if positive:
            if r.get("reference_miss_key"):
                reference_caught += int(flagged)
            if flagged:
                tp += 1
            else:
                fn += 1
        else:
            if flagged:
                fp += 1
            else:
                tn += 1
    evaluable_wrong = tp + fn
    evaluable_correct = fp + tn
    locatable_total = evaluable_wrong + evaluable_correct
    all_binary = wrong_total + correct_total
    out = {
        **group,
        "detector": detector,
        "TP": tp,
        "FN": fn,
        "FP": fp,
        "TN": tn,
        "wrong_lines": wrong_total,
        "correct_lines": correct_total,
        "recall": ratio(tp, evaluable_wrong),
        "precision": ratio(tp, tp + fp),
        "correct_false_block_rate": ratio(fp, evaluable_correct),
        "not_locatable_wrong": notloc_wrong,
        "not_locatable_correct": notloc_correct,
        "not_locatable_rate": ratio(notloc_wrong + notloc_correct, all_binary),
        "blank_lines_excluded": blank,
        "parse_error_lines_excluded": parse_error,
        "unscorable_lines_excluded": unscorable,
        "recall_ci95": clopper_pearson(tp, evaluable_wrong),
        "precision_ci95": clopper_pearson(tp, tp + fp),
        "correct_false_block_ci95": clopper_pearson(fp, evaluable_correct),
        "not_locatable_ci95": clopper_pearson(notloc_wrong + notloc_correct, all_binary),
        "reference_miss_found": reference_found,
        "reference_miss_caught": reference_caught,
        "evaluable_lines": locatable_total,
    }
    return out


def summarize(rows: Sequence[Mapping[str, Any]], windows: Sequence[int]) -> list[dict[str, Any]]:
    specs: list[dict[str, str]] = [{"scope": "overall", "host": "all", "dataset": "all", "set_id": "all", "field_type": "all"}]
    for host in sorted({str(r["host"]) for r in rows}):
        specs.append({"scope": "host", "host": host, "dataset": "all", "set_id": "all", "field_type": "all"})
    for dataset in sorted({str(r["dataset"]) for r in rows}):
        specs.append({"scope": "dataset", "host": "all", "dataset": dataset, "set_id": "all", "field_type": "all"})
    for host, dataset in sorted({(str(r["host"]), str(r["dataset"])) for r in rows}):
        specs.append({"scope": "host_dataset", "host": host, "dataset": dataset, "set_id": "all", "field_type": "all"})
    for set_id in sorted({str(r["set_id"]) for r in rows}):
        specs.append({"scope": "set", "host": "all", "dataset": "all", "set_id": set_id, "field_type": "all"})
    for host, set_id in sorted({(str(r["host"]), str(r["set_id"])) for r in rows}):
        specs.append({"scope": "host_set", "host": host, "dataset": "all", "set_id": set_id, "field_type": "all"})
    for ftype in sorted({str(r["field_type"]) for r in rows}):
        specs.append({"scope": "field_type", "host": "all", "dataset": "all", "set_id": "all", "field_type": ftype})

    out: list[dict[str, Any]] = []
    for spec in specs:
        selected = [
            r for r in rows
            if (spec["host"] == "all" or r["host"] == spec["host"])
            and (spec["dataset"] == "all" or r["dataset"] == spec["dataset"])
            and (spec["set_id"] == "all" or r["set_id"] == spec["set_id"])
            and (spec["field_type"] == "all" or r["field_type"] == spec["field_type"])
        ]
        if not selected:
            continue
        for det in detector_names(windows):
            out.append(metric_row(spec, det, selected))
    return out


def error_type_table(rows: Sequence[Mapping[str, Any]], windows: Sequence[int]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    wrong_rows = [r for r in rows if r.get("verdict") in ("wrong", "wrong_incomplete")]
    hosts = ["all"] + sorted({str(r["host"]) for r in wrong_rows})
    error_types = ["same_page_wrong_row", "other_entry", "substring_coincidence", "incomplete", "other"]
    for host in hosts:
        host_rows = wrong_rows if host == "all" else [r for r in wrong_rows if r["host"] == host]
        for etype in error_types:
            selected = [r for r in host_rows if r.get("error_type") == etype]
            for det in detector_names(windows):
                flagged = sum(1 for r in selected if (r.get("detectors") or {}).get(det) == "flagged")
                clear = sum(1 for r in selected if (r.get("detectors") or {}).get(det) == "clear")
                notloc = sum(1 for r in selected if (r.get("detectors") or {}).get(det) in (None, "not_locatable"))
                out.append({
                    "host": host,
                    "error_type": etype,
                    "detector": det,
                    "wrong_rows": len(selected),
                    "flagged": flagged,
                    "clear": clear,
                    "not_locatable": notloc,
                    "caught_rate": ratio(flagged, len(selected)),
                })
    return out


def interpret_go_no_go(summary: Sequence[Mapping[str, Any]], rows: Sequence[Mapping[str, Any]], windows: Sequence[int]) -> dict[str, Any]:
    """Mechanical pre-registered interpretation for football rows on host 1004 when present."""
    football_hosts = sorted({str(r["host"]) for r in rows if r.get("dataset") == "football"})
    if not football_hosts:
        return {"status": "NO_DATA", "reason": "no football rows in input roots"}
    host = "1004" if "1004" in football_hosts else football_hosts[0]
    primary_rows = [r for r in rows if r.get("dataset") == "football" and r.get("host") == host]
    if not primary_rows:
        return {"status": "NO_DATA", "reason": "no football rows on selected primary host", "host": host}

    candidates = []
    w = 250 if 250 in [int(x) for x in windows] else int(list(windows)[0])
    for det in (f"SCOPED_SNIPPET_W{w}", f"STRUCT_OR_NOT_SCOPED_SNIPPET_W{w}"):
        m = next((x for x in summary if x["scope"] == "host_dataset" and x["host"] == host and x["dataset"] == "football" and x["detector"] == det), None)
        if m is None:
            continue
        baseline_det = "STRUCT_OR_NOT_NAIVE_ANY"
        new_catches = sum(
            1 for r in primary_rows
            if r.get("verdict") in ("wrong", "wrong_incomplete")
            and (r.get("detectors") or {}).get(det) == "flagged"
            and (r.get("detectors") or {}).get(baseline_det) != "flagged"
        )
        go = bool(
            (m["recall"] is not None and m["recall"] >= 0.70)
            and (m["correct_false_block_rate"] is not None and m["correct_false_block_rate"] <= 0.05)
            and (m["not_locatable_rate"] is not None and m["not_locatable_rate"] <= 0.10)
            and int(m["reference_miss_caught"]) >= 5
        )
        no_go = bool(
            (m["correct_false_block_rate"] is not None and m["correct_false_block_rate"] > 0.15)
            or ((m["recall"] is not None and m["recall"] < 0.924) and new_catches == 0)
        )
        status = "GO" if go else ("NO-GO" if no_go else "UNDETERMINED")
        candidates.append({
            "detector": det,
            "status": status,
            "host": host,
            "recall": m["recall"],
            "correct_false_block_rate": m["correct_false_block_rate"],
            "not_locatable_rate": m["not_locatable_rate"],
            "reference_miss_caught": m["reference_miss_caught"],
            "reference_miss_found": m["reference_miss_found"],
            "new_wrong_catches_vs_STRUCT_OR_NOT_NAIVE_ANY": new_catches,
        })
    if not candidates:
        return {"status": "NO_DATA", "reason": "no summary rows for selected host/dataset", "host": host}
    status = "GO" if any(c["status"] == "GO" for c in candidates) else ("NO-GO" if all(c["status"] == "NO-GO" for c in candidates) else "UNDETERMINED")
    return {"status": status, "host": host, "window": w, "candidates": candidates}


def public_rows(rows: Sequence[Mapping[str, Any]], *, key_bytes: bytes | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows:
        detectors = {k: v for k, v in sorted((r.get("detectors") or {}).items())}
        out.append({
            "row_key_hmac": hmac_row_key(str(r["host"]), str(r["set_id"]), int(r["rep"]), str(r["claim_id"]), key_bytes),
            "host": r["host"],
            "set_id": r["set_id"],
            "rep": r["rep"],
            "dataset": r["dataset"],
            "field_type": r["field_type"],
            "verdict": r["verdict"],
            "error_type": r["error_type"],
            "detectors": detectors,
        })
    return out


def write_outputs(
    result: dict[str, Any],
    out_dir: pathlib.Path,
    *,
    key_bytes: bytes | None = None,
) -> dict[str, Any]:
    rows = result["rows"]
    windows = result["windows"]
    summary = summarize(rows, windows)
    etable = error_type_table(rows, windows)
    interpretation = interpret_go_no_go(summary, rows, windows)
    generated = {
        "schema": "vacant.redo.locator_offline/1",
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "inputs": {
            "root_count": len(result.get("input_hosts") or []),
            "hosts": result.get("input_hosts") or [],
            "windows": windows,
            "scorer_version": result.get("scorer_version"),
        },
        "privacy": "counts/rates/group codes/field types/HMAC row keys only; no page text, answer values, candidate values, entity names, URLs, or private paths",
        "integrity": result.get("integrity") or {},
        "summary": summary,
        "error_type_by_detector": etable,
        "interpretation": interpretation,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "locator_offline.json").write_text(json.dumps(generated, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    with (out_dir / "summary.csv").open("w", encoding="utf-8", newline="") as fh:
        fields = [
            "scope", "host", "dataset", "set_id", "field_type", "detector", "TP", "FN", "FP", "TN",
            "wrong_lines", "correct_lines", "recall", "precision", "correct_false_block_rate",
            "not_locatable_wrong", "not_locatable_correct", "not_locatable_rate",
            "blank_lines_excluded", "parse_error_lines_excluded", "unscorable_lines_excluded",
            "reference_miss_found", "reference_miss_caught", "evaluable_lines",
        ]
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in summary:
            writer.writerow(row)

    with (out_dir / "error_types.csv").open("w", encoding="utf-8", newline="") as fh:
        fields = ["host", "error_type", "detector", "wrong_rows", "flagged", "clear", "not_locatable", "caught_rate"]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(etable)

    with (out_dir / "rows.jsonl").open("w", encoding="utf-8") as fh:
        for row in public_rows(rows, key_bytes=key_bytes):
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    (out_dir / "interpretation.txt").write_text(
        f"{interpretation.get('status')}\n",
        encoding="utf-8",
    )
    return generated


def parse_windows(text: str) -> list[int]:
    out: list[int] = []
    for part in str(text).split(","):
        if not part.strip():
            continue
        val = int(part)
        if val <= 0:
            raise ValueError("window sizes must be positive")
        out.append(val)
    if not out:
        raise ValueError("at least one window size is required")
    return sorted(dict.fromkeys(out))


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Offline locator-scoped discriminator audit (no model calls, no network).")
    ap.add_argument("--root", action="append", required=True, type=pathlib.Path, help="completed Experiment T root; repeatable")
    ap.add_argument("--out", required=True, type=pathlib.Path, help="output directory")
    ap.add_argument("--windows", default="120,250,500", help="comma-separated snippet windows; 250 is primary")
    ap.add_argument("--scorer-version", choices=("v2", "v2.1"), default="v2")
    args = ap.parse_args(argv)

    try:
        windows = parse_windows(args.windows)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    result = analyze_roots(args.root, windows=windows, scorer_version=args.scorer_version)
    generated = write_outputs(result, args.out)
    print(f"wrote {args.out}")
    print(f"interpretation: {generated['interpretation'].get('status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

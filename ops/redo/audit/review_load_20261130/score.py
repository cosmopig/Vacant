#!/usr/bin/env python3
"""Score frozen review-load rules v1 against hidden cell outcomes.

This is a post-hoc descriptive analysis only.  It is not a preregistered
comparison, performs no statistical test, and must not be read as evidence that
recorded signals can replace human review.  Repo outputs contain aggregate
counts, ratios, and hashes only: no task text, answers, code, grader details, or
private paths.  The module is offline and does not call a model or the network.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import sys
import threading
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

ROW_SCHEMA = "vacant.redo.review_load.score_row/1"
SUMMARY_SCHEMA = "vacant.redo.review_load.score_summary/1"
RULES_VERSION = "v1"
EXPECTED_SIGNALS_SHA256 = "152590fbf76cd3b5b163787748524782999a00abb78035f156a16a3e0ba8310f"
ANALYSIS_STATUS = (
    "post-hoc descriptive analysis only; not a preregistered comparison; "
    "no statistical test; no claim that recorded signals can replace human review"
)
ANALYSIS_STATUS_ZH = "事後描述性分析，非預註冊比較；不做檢定；不下「可取代人工」的結論"
GAP_NOTE_ZH = "本資料這幾批「輸入沒完全追到」與 post_missing 兩種缺口訊號都是 0，所以 R3 與 R2 相同。"
DELIVERY_SPLIT_DEFINITION_ZH = (
    "錯誤交付拆分：cell.json 的 accepted 為 true 且 pass 不為真＝交出了但錯的；"
    "accepted 不為 true 且 pass 不為真＝沒交出的（驗收沒過、被拒交或逾時都歸在此類）。"
)


def _load_frozen_signals_module():
    path = pathlib.Path(__file__).with_name("signals.py")
    spec = importlib.util.spec_from_file_location("review_load_signals_v1_frozen_for_score", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load frozen signals.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SIG = _load_frozen_signals_module()
RULE_NAMES = [name for name, _desc, _fn in SIG.RULES]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    return sha256_bytes(path.read_bytes())


def ratio(num: int, den: int) -> float | None:
    return (num / den) if den else None


def write_json(path: pathlib.Path, obj: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_jsonl(path: pathlib.Path, rows: Iterable[Mapping[str, Any]]) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}.{threading.get_ident()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    data = tmp.read_bytes()
    os.replace(tmp, path)
    return len(data), sha256_bytes(data)


def read_json(path: pathlib.Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_signal_rows(path: pathlib.Path, expected_sha256: str | None) -> list[dict[str, Any]]:
    if expected_sha256 is not None:
        actual = sha256_file(path)
        if actual != expected_sha256:
            raise ValueError("signals_v1.jsonl sha256 mismatch; refusing to score an unfrozen input")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("schema") != SIG.SCHEMA:
                raise ValueError(f"signals row {line_number}: unexpected schema")
            if row.get("rules_version") != RULES_VERSION:
                raise ValueError(f"signals row {line_number}: unexpected rules version")
            if row.get("arm") != "P":
                raise ValueError(f"signals row {line_number}: unexpected arm")
            if not isinstance(row.get("signals"), Mapping):
                raise ValueError(f"signals row {line_number}: missing signals object")
            rows.append(row)
    if not rows:
        raise ValueError("signals input has no rows")
    return rows


def batch_payload_root(redo_runs_root: pathlib.Path, colab_root: pathlib.Path, batch: str) -> pathlib.Path:
    matches = [root / batch for root in (redo_runs_root, colab_root) if (root / batch).is_dir()]
    if len(matches) != 1:
        raise ValueError(f"batch root not found exactly once: {batch}")
    batch_dir = matches[0]
    if (batch_dir / "cells").is_dir():
        return batch_dir
    if (batch_dir / "run" / "cells").is_dir():
        return batch_dir / "run"
    raise ValueError(f"batch has no extracted cells payload: {batch}")


def load_hidden_cell(payload_root: pathlib.Path, row: Mapping[str, Any]) -> dict[str, Any]:
    path = payload_root / "cells" / str(row["task"]) / str(row["rep"]) / "P" / "cell.json"
    try:
        cell = read_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"missing or unreadable cell.json for batch {row['batch']}") from exc
    if not isinstance(cell, dict):
        raise ValueError(f"cell.json is not an object for batch {row['batch']}")
    if cell.get("task") != row.get("task") or cell.get("arm") != "P":
        raise ValueError(f"cell identity mismatch for batch {row['batch']}")
    rep_text = str(row.get("rep"))
    if rep_text.startswith("r") and rep_text[1:].isdigit() and cell.get("rep") != int(rep_text[1:]):
        raise ValueError(f"cell rep mismatch for batch {row['batch']}")
    return cell


def score_rows(
    signal_rows: Sequence[Mapping[str, Any]],
    redo_runs_root: pathlib.Path,
    colab_root: pathlib.Path,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    payload_cache: dict[str, pathlib.Path] = {}
    for row in signal_rows:
        key = (str(row["batch"]), str(row["task"]), str(row["rep"]))
        if key in seen:
            raise ValueError("duplicate signal row key")
        seen.add(key)
        batch = str(row["batch"])
        if batch not in payload_cache:
            payload_cache[batch] = batch_payload_root(redo_runs_root, colab_root, batch)
        cell = load_hidden_cell(payload_cache[batch], row)
        infra_void = bool(cell.get("infra_void"))
        hidden_pass = cell.get("pass")
        accepted = cell.get("accepted")
        error = (not infra_void) and hidden_pass is not True
        if not error:
            error_kind = None
        elif accepted is True:
            error_kind = "delivered_wrong"
        else:
            error_kind = "not_delivered"
        rules = SIG.evaluate_rules(row["signals"])
        out.append(
            {
                "schema": ROW_SCHEMA,
                "analysis_status": ANALYSIS_STATUS,
                "rules_version": RULES_VERSION,
                "batch": batch,
                "task": row["task"],
                "rep": row["rep"],
                "arm": "P",
                "outer_attempt": row.get("outer_attempt"),
                "hidden": {
                    "pass": hidden_pass if isinstance(hidden_pass, bool) else None,
                    "pass_is_true": hidden_pass is True,
                    "accepted_is_true": accepted is True,
                    "infra_void": infra_void,
                },
                "error": bool(error),
                "error_kind": error_kind,
                "rules": rules,
            }
        )
    return out


def summarize_rule(rows: Sequence[Mapping[str, Any]], rule: str) -> dict[str, int | float | None]:
    deliveries = len(rows)
    errors = sum(1 for row in rows if row["error"])
    flagged = [row for row in rows if row["rules"].get(rule)]
    review_count = len(flagged)
    covered = sum(1 for row in flagged if row["error"])
    missed_rows = [row for row in rows if row["error"] and not row["rules"].get(rule)]
    unflagged_count = deliveries - review_count
    return {
        "review_count": review_count,
        "review_ratio": ratio(review_count, deliveries),
        "error_coverage_count": covered,
        "error_coverage_ratio": ratio(covered, errors),
        "missed_error_count": len(missed_rows),
        "missed_error_delivered_wrong_count": sum(1 for row in missed_rows if row["error_kind"] == "delivered_wrong"),
        "missed_error_not_delivered_count": sum(1 for row in missed_rows if row["error_kind"] == "not_delivered"),
        "flagged_error_count": covered,
        "flagged_error_ratio": ratio(covered, review_count),
        "unflagged_count": unflagged_count,
        "unflagged_error_count": len(missed_rows),
        "unflagged_error_ratio": ratio(len(missed_rows), unflagged_count),
    }


def summarize_group(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    errors = sum(1 for row in rows if row["error"])
    return {
        "deliveries": len(rows),
        "errors": errors,
        "error_ratio": ratio(errors, len(rows)),
        "error_delivered_wrong_count": sum(1 for row in rows if row["error_kind"] == "delivered_wrong"),
        "error_not_delivered_count": sum(1 for row in rows if row["error_kind"] == "not_delivered"),
        "rules": {rule: summarize_rule(rows, rule) for rule in RULE_NAMES},
    }


def _rules_match(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    for rule in RULE_NAMES:
        ra = a.get(rule)
        rb = b.get(rule)
        if not isinstance(ra, Mapping) or not isinstance(rb, Mapping):
            return False
        if ra.get("review_count") != rb.get("review_count"):
            return False
        x, y = ra.get("review_ratio"), rb.get("review_ratio")
        if (x is None) != (y is None):
            return False
        if x is not None and abs(float(x) - float(y)) > 1e-12:
            return False
    return True


def crosscheck_first_stage(summary: Mapping[str, Any], first_stage_path: pathlib.Path) -> dict[str, Any]:
    first = read_json(first_stage_path)
    mismatches: list[str] = []
    first_batches = first.get("batches") if isinstance(first.get("batches"), Mapping) else {}
    for batch, data in summary["batches"].items():
        old = first_batches.get(batch)
        if not isinstance(old, Mapping):
            mismatches.append(f"{batch}: missing first-stage batch")
            continue
        if old.get("deliveries") != data["deliveries"]:
            mismatches.append(f"{batch}: delivery count")
        if not _rules_match(data["rules"], old.get("rules") if isinstance(old.get("rules"), Mapping) else {}):
            mismatches.append(f"{batch}: review counts or ratios")
    old_overall = first.get("overall") if isinstance(first.get("overall"), Mapping) else {}
    if old_overall.get("deliveries") != summary["overall"]["deliveries"]:
        mismatches.append("overall: delivery count")
    if not _rules_match(summary["overall"]["rules"], old_overall.get("rules") if isinstance(old_overall.get("rules"), Mapping) else {}):
        mismatches.append("overall: review counts or ratios")
    if mismatches:
        raise ValueError("first-stage review-load crosscheck failed: " + "; ".join(mismatches))
    return {"checked": True, "mismatches": 0}


def build_summary(
    rows: Sequence[Mapping[str, Any]],
    signal_rows: Sequence[Mapping[str, Any]],
    signals_sha256: str,
    private_bytes: int,
    private_sha256: str,
    first_stage_crosscheck: Mapping[str, Any],
) -> dict[str, Any]:
    if len(rows) != len(signal_rows):
        raise ValueError("score rows and signal rows are not aligned")
    included = [row for row in rows if not row["hidden"]["infra_void"]]
    infra_excluded = len(rows) - len(included)
    batches: dict[str, Any] = {}
    for batch in sorted({str(row["batch"]) for row in rows}):
        all_batch_rows = [row for row in rows if row["batch"] == batch]
        batch_rows = [row for row in all_batch_rows if not row["hidden"]["infra_void"]]
        batches[batch] = {
            **summarize_group(batch_rows),
            "infra_void_excluded": sum(1 for row in all_batch_rows if row["hidden"]["infra_void"]),
        }
    scored_pairs = [
        (score_row, signal_row)
        for score_row, signal_row in zip(rows, signal_rows)
        if not score_row["hidden"]["infra_void"]
    ]
    gap_counts = {
        signal_name: sum(1 for _score_row, signal_row in scored_pairs if signal_row["signals"].get(signal_name))
        for signal_name in ("gap_inputs_not_traced", "gap_post_missing")
    }
    return {
        "schema": SUMMARY_SCHEMA,
        "analysis_status": ANALYSIS_STATUS,
        "analysis_status_zh": ANALYSIS_STATUS_ZH,
        "rules_version": RULES_VERSION,
        "input": {
            "signals_v1_sha256": signals_sha256,
            "signal_rows": len(rows),
        },
        "denominator": {
            "unit": "terminal P-arm delivery rows joined to cell.json",
            "infra_void_excluded": infra_excluded,
            "scored_deliveries": len(included),
        },
        "hidden_scoring": {
            "definition": "cell.json pass; pass is not true counts as an erroneous delivery",
            "infra_void_true_excluded_from_denominator": True,
        },
        "delivery_split_definition_zh": DELIVERY_SPLIT_DEFINITION_ZH,
        "gap_note_zh": GAP_NOTE_ZH,
        "gap_signal_counts": gap_counts,
        "r3_equals_r2_because_gap_signals_zero": all(v == 0 for v in gap_counts.values()),
        "overall": summarize_group(included),
        "batches": batches,
        "first_stage_crosscheck": dict(first_stage_crosscheck),
        "private_score_rows_bytes": private_bytes,
        "private_score_rows_sha256": private_sha256,
    }


def fmt_ratio(value: Any) -> str:
    return "null" if value is None else f"{float(value):.4f}"


def rule_table_rows(group: Mapping[str, Any]) -> list[str]:
    n = int(group["deliveries"])
    errors = int(group["errors"])
    lines = []
    for rule in RULE_NAMES:
        r = group["rules"][rule]
        lines.append(
            "| `{rule}` | {rc}/{n} | {rr} | {ec}/{errors} | {er} | {miss}（{md}/{mn}） | {fr} | {ur} |".format(
                rule=rule,
                rc=r["review_count"],
                n=n,
                rr=fmt_ratio(r["review_ratio"]),
                ec=r["error_coverage_count"],
                errors=errors,
                er=fmt_ratio(r["error_coverage_ratio"]),
                miss=r["missed_error_count"],
                md=r["missed_error_delivered_wrong_count"],
                mn=r["missed_error_not_delivered_count"],
                fr=fmt_ratio(r["flagged_error_ratio"]),
                ur=fmt_ratio(r["unflagged_error_ratio"]),
            )
        )
    return lines


def render_markdown(summary: Mapping[str, Any]) -> str:
    lines = [
        "# 人工檢查量規則 v1：錯誤交付涵蓋評分",
        "",
        ANALYSIS_STATUS_ZH + "。",
        "",
        GAP_NOTE_ZH,
        "",
        "本檔只含計數與比例；不含題目、答案、程式碼、驗收失敗文字、grader 細節或私有路徑。",
        "",
        "## 分母與定義",
        "",
        "- 分析單位沿用第一段：終態、非 infra-void 的 P 臂交付；逐批 join 各批次自己的 `cell.json`。",
        "- 隱藏評分：`cell.json` 的 `pass`；`pass` 不為真即錯誤交付。`infra_void` 為真的格不進分母，照實列數。",
        "- " + DELIVERY_SPLIT_DEFINITION_ZH,
        "- 「需要看」的份數與比例由凍結訊號重算，並與第一段摘要核對一致。",
        "- 漏掉的錯誤交付括號內是拆分：（交出了但錯的／沒交出的）。",
        "",
        f"- 逐筆訊號列數：{summary['input']['signal_rows']}；scoring 分母：{summary['denominator']['scored_deliveries']}；因 `infra_void` 排除：{summary['denominator']['infra_void_excluded']}。",
        "",
        "## 整體",
        "",
        f"錯誤交付總數：{summary['overall']['errors']}；其中交出了但錯的 {summary['overall']['error_delivered_wrong_count']}，沒交出的 {summary['overall']['error_not_delivered_count']}。",
        "",
        "| 規則 | 需要看 | 需要看比例 | 錯誤涵蓋 | 涵蓋比例 | 漏掉的錯誤（交出錯／沒交出） | 被標出中錯誤比例 | 直接收下中錯誤比例 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *rule_table_rows(summary["overall"]),
        "",
        "## 逐批次",
    ]
    for batch in sorted(summary["batches"]):
        group = summary["batches"][batch]
        lines.extend(
            [
                "",
                f"### `{batch}`",
                "",
                f"分母 {group['deliveries']}；infra_void 排除 {group['infra_void_excluded']}；錯誤交付 {group['errors']}（交出了但錯的 {group['error_delivered_wrong_count']}／沒交出的 {group['error_not_delivered_count']}）。",
                "",
                "| 規則 | 需要看 | 需要看比例 | 錯誤涵蓋 | 涵蓋比例 | 漏掉的錯誤（交出錯／沒交出） | 被標出中錯誤比例 | 直接收下中錯誤比例 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
                *rule_table_rows(group),
            ]
        )
    lines.extend(
        [
            "",
            "## 私有逐筆評分表",
            "",
            f"逐筆評分表只放私有區；本檔記錄其 SHA-256：`{summary['private_score_rows_sha256']}`，bytes={summary['private_score_rows_bytes']}。",
            "",
        ]
    )
    return "\n".join(lines)


def score_inputs(
    signals_path: pathlib.Path,
    redo_runs_root: pathlib.Path,
    colab_root: pathlib.Path,
    private_out: pathlib.Path,
    summary_out: pathlib.Path,
    markdown_out: pathlib.Path,
    *,
    expected_signals_sha256: str | None = EXPECTED_SIGNALS_SHA256,
    first_stage_summary: pathlib.Path | None = None,
) -> dict[str, Any]:
    signals_sha256 = sha256_file(signals_path)
    signal_rows = load_signal_rows(signals_path, expected_signals_sha256)
    rows = score_rows(signal_rows, redo_runs_root, colab_root)
    private_bytes, private_sha256 = write_jsonl(private_out, rows)
    crosscheck: Mapping[str, Any] = {"checked": False, "mismatches": None}
    # Build once before checking so the check compares exactly the numbers being emitted.
    provisional = build_summary(rows, signal_rows, signals_sha256, private_bytes, private_sha256, crosscheck)
    if first_stage_summary is not None:
        crosscheck = crosscheck_first_stage(provisional, first_stage_summary)
    summary = build_summary(rows, signal_rows, signals_sha256, private_bytes, private_sha256, crosscheck)
    write_json(summary_out, summary)
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.write_text(render_markdown(summary), encoding="utf-8")
    return summary


def print_report(summary: Mapping[str, Any]) -> None:
    print(ANALYSIS_STATUS_ZH)
    print(GAP_NOTE_ZH)
    overall = summary["overall"]
    print(f"overall deliveries={overall['deliveries']} errors={overall['errors']} delivered_wrong={overall['error_delivered_wrong_count']} not_delivered={overall['error_not_delivered_count']}")
    print("rule review_ratio error_coverage missed(delivered_wrong/not_delivered) flagged_error_ratio unflagged_error_ratio")
    for rule in RULE_NAMES:
        r = overall["rules"][rule]
        print(
            f"{rule} {fmt_ratio(r['review_ratio'])} "
            f"{fmt_ratio(r['error_coverage_ratio'])} "
            f"{r['missed_error_count']}({r['missed_error_delivered_wrong_count']}/{r['missed_error_not_delivered_count']}) "
            f"{fmt_ratio(r['flagged_error_ratio'])} {fmt_ratio(r['unflagged_error_ratio'])}"
        )
    print(f"private_score_rows_sha256={summary['private_score_rows_sha256']}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signals", required=True, type=pathlib.Path, help="private signals_v1.jsonl")
    parser.add_argument("--redo-runs", required=True, type=pathlib.Path, help="local archived redo_runs root")
    parser.add_argument("--colab-runs", required=True, type=pathlib.Path, help="local archived redo_runs_colab root")
    parser.add_argument("--private-out", required=True, type=pathlib.Path, help="private score-row JSONL output path (outside git)")
    parser.add_argument("--summary-out", required=True, type=pathlib.Path, help="repository summary JSON output path")
    parser.add_argument("--markdown-out", required=True, type=pathlib.Path, help="repository Markdown output path")
    parser.add_argument("--signals-summary", type=pathlib.Path, help="first-stage repository summary used only to crosscheck review counts")
    parser.add_argument("--expected-signals-sha256", default=EXPECTED_SIGNALS_SHA256, help="required sha256 of signals_v1.jsonl; use the actual fixture hash in synthetic tests")
    args = parser.parse_args(argv)
    summary = score_inputs(
        args.signals,
        args.redo_runs,
        args.colab_runs,
        args.private_out,
        args.summary_out,
        args.markdown_out,
        expected_signals_sha256=args.expected_signals_sha256,
        first_stage_summary=args.signals_summary,
    )
    print_report(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())

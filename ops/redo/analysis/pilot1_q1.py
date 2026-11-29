#!/usr/bin/env python3
"""第一批局部修復 pilot 的 c0 判定器供給審計（離線、唯讀、無值輸出）。

讀入私有教材答案鍵與兩個第一批 run root，重解析每份 c0 report.md，
用 repair_materials.validity.compare_answer 的新評分規格逐行判定。
輸出只含計數、抽象代號（類|組|r）與布林/比率；不寫答案值、模型填入值、
條目名、私有實際路徑或 session 識別子。
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
from datetime import datetime, timezone
from typing import Any

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "ops" / "d2"))
sys.path.insert(0, str(REPO / "ops" / "redo" / "repair_materials"))

import expT_feedback  # noqa: E402
from validity import compare_answer  # noqa: E402

HOST_ROOTS = {
    "1003": "repairpilot_q9_1003",
    "1004": "repairpilot_q9_1004",
}
MATERIALS_MANIFEST = "repairmat_pilot_20261129/materials/manifest.json"
DEFAULT_OUT = REPO / "ops" / "redo" / "audit" / "repair_pilot_run1_20261129"
CONTEXT_ERROR = "Context size has been exceeded"

COUNT_KEYS = [
    "lines_total",
    "blank_lines",
    "missing_lines",
    "filled_lines",
    "correct_filled_lines",
    "wrong_filled_lines",
    "parse_error_filled_lines",
    "noncorrect_filled_lines",
    "judge_flagged_lines_total",
    "judge_flagged_blank_lines",
    "judge_flagged_correct_filled_lines",
    "judge_flagged_wrong_filled_lines",
    "judge_flagged_parse_error_filled_lines",
    "judge_flagged_noncorrect_filled_lines",
    "truncation_events_bytes",
]

STATUS_ORDER = ("all_blank", "partial_blank", "filled")
STATUS_ZH = {"all_blank": "全部行空白", "partial_blank": "部分空白", "filled": "有填"}


def ratio(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 4)


def ratio_text(num: int, den: int) -> str:
    if den == 0:
        return f"{num}/0"
    return f"{num}/{den} ({100.0 * num / den:.1f}%)"


def status_for(filled: int, total: int) -> str:
    if filled == 0:
        return "all_blank"
    if filled == total:
        return "filled"
    return "partial_blank"


def empty_counts() -> dict[str, int]:
    return {k: 0 for k in COUNT_KEYS}


def empty_aggregate() -> dict[str, Any]:
    out: dict[str, Any] = empty_counts()
    out.update(
        {
            "drafts_total": 0,
            "drafts_with_any_filled_lines": 0,
            "context_size_exceeded_drafts": 0,
            "blank_status_counts": {k: 0 for k in STATUS_ORDER},
        }
    )
    return out


def add_counts(dst: dict[str, Any], src: dict[str, Any]) -> None:
    for key in COUNT_KEYS:
        dst[key] += int(src.get(key) or 0)
    dst["drafts_total"] += 1
    dst["drafts_with_any_filled_lines"] += 1 if src["filled_lines"] else 0
    dst["context_size_exceeded_drafts"] += 1 if src["context_size_exceeded"] else 0
    dst["blank_status_counts"][src["blank_status"]] += 1


def finalize_aggregate(agg: dict[str, Any]) -> dict[str, Any]:
    out = dict(agg)
    out["blank_status_counts"] = dict(agg["blank_status_counts"])
    out["judge_wrong_recall"] = ratio(
        agg["judge_flagged_wrong_filled_lines"], agg["wrong_filled_lines"]
    )
    out["judge_noncorrect_recall"] = ratio(
        agg["judge_flagged_noncorrect_filled_lines"], agg["noncorrect_filled_lines"]
    )
    out["judge_correct_false_flag_rate"] = ratio(
        agg["judge_flagged_correct_filled_lines"], agg["correct_filled_lines"]
    )
    out["judge_blank_flag_rate"] = ratio(
        agg["judge_flagged_blank_lines"], agg["blank_lines"]
    )
    return out


def session_stats(session_dir: pathlib.Path) -> dict[str, int | bool]:
    truncation_events = 0
    context_lines = 0
    jsonl_files = 0
    malformed_lines = 0
    for path in sorted(session_dir.glob("*.jsonl")):
        jsonl_files += 1
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if CONTEXT_ERROR in line:
                    context_lines += 1
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    malformed_lines += 1
                    continue
                msg = obj.get("message") if isinstance(obj, dict) else None
                if not isinstance(msg, dict) or msg.get("role") != "toolResult":
                    continue
                details = msg.get("details") if isinstance(msg.get("details"), dict) else {}
                truncation = details.get("truncation") if isinstance(details.get("truncation"), dict) else {}
                if truncation.get("truncatedBy") == "bytes":
                    truncation_events += 1
    return {
        "truncation_events_bytes": truncation_events,
        "context_size_exceeded": context_lines > 0,
        "context_size_exceeded_lines": context_lines,
        "session_jsonl_files": jsonl_files,
        "session_malformed_lines": malformed_lines,
    }


def load_claims(manifest_path: pathlib.Path) -> dict[str, list[dict[str, Any]]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    out: dict[str, list[dict[str, Any]]] = {}
    for set_entry in manifest.get("sets", []):
        set_id = str(set_entry.get("set") or "")
        claims = list(set_entry.get("claims") or [])
        if not re.fullmatch(r"set_[ABC]\d{2}", set_id):
            raise ValueError(f"unexpected set id shape: {set_id!r}")
        if len(claims) != 15:
            raise ValueError(f"{set_id}: expected 15 claims, got {len(claims)}")
        out[set_id] = claims
    if len(out) != 12:
        raise ValueError(f"expected 12 sets, got {len(out)}")
    return out


def audit_cell(
    *,
    host: str,
    rep_dir: pathlib.Path,
    claims: list[dict[str, Any]],
) -> dict[str, Any]:
    set_id = rep_dir.parent.name
    m = re.fullmatch(r"set_([ABC])(\d{2})", set_id)
    if not m:
        raise ValueError(f"unexpected set directory: {set_id}")
    category, group = m.group(1), m.group(2)
    rep = rep_dir.name
    if not re.fullmatch(r"r\d+", rep):
        raise ValueError(f"unexpected rep directory: {rep}")

    c0 = rep_dir / "c0"
    report_path = c0 / "report.md"
    flags_path = c0 / "flags.json"
    done_path = c0 / "done.json"
    for path in (report_path, flags_path, done_path):
        if not path.is_file():
            raise FileNotFoundError(f"missing required c0 file: {path.name} in {set_id}/{rep}")

    report_text = report_path.read_text(encoding="utf-8", errors="replace")
    parsed = expT_feedback.parse_report_lines(report_text, claims)
    flags_obj = json.loads(flags_path.read_text(encoding="utf-8"))
    done_obj = json.loads(done_path.read_text(encoding="utf-8"))
    flags_ids = [str(x) for x in (flags_obj.get("flagged_ids") or [])]
    done_ids = [str(x) for x in (done_obj.get("flagged_ids") or [])]
    valid_ids = {str(claim["id"]) for claim in claims}
    unknown_ids = sorted(set(flags_ids) - valid_ids)
    if unknown_ids or len(flags_ids) != len(set(flags_ids)):
        raise ValueError(f"invalid flagged_ids in {set_id}/{rep}")
    flagged = set(flags_ids)

    counts = empty_counts()
    verdict_counts: dict[str, int] = {"correct": 0, "wrong": 0, "parse_error": 0}
    for claim in claims:
        cid = str(claim["id"])
        info = parsed[cid]
        value = info.get("value")
        is_flagged = cid in flagged
        counts["lines_total"] += 1
        counts["judge_flagged_lines_total"] += 1 if is_flagged else 0
        if value is None:
            counts["blank_lines"] += 1
            counts["missing_lines"] += 0 if info.get("present") else 1
            counts["judge_flagged_blank_lines"] += 1 if is_flagged else 0
            continue

        counts["filled_lines"] += 1
        result = compare_answer(claim.get("answer") or {}, str(value))
        verdict = str(result.get("verdict") or "parse_error")
        if verdict not in verdict_counts:
            verdict = "parse_error"
        verdict_counts[verdict] += 1
        if verdict == "correct":
            counts["correct_filled_lines"] += 1
            counts["judge_flagged_correct_filled_lines"] += 1 if is_flagged else 0
        elif verdict == "wrong":
            counts["wrong_filled_lines"] += 1
            counts["judge_flagged_wrong_filled_lines"] += 1 if is_flagged else 0
        else:
            counts["parse_error_filled_lines"] += 1
            counts["judge_flagged_parse_error_filled_lines"] += 1 if is_flagged else 0

    counts["noncorrect_filled_lines"] = counts["wrong_filled_lines"] + counts["parse_error_filled_lines"]
    counts["judge_flagged_noncorrect_filled_lines"] = (
        counts["judge_flagged_wrong_filled_lines"] + counts["judge_flagged_parse_error_filled_lines"]
    )

    sess = session_stats(c0 / "run" / "sessions")
    counts["truncation_events_bytes"] = int(sess["truncation_events_bytes"])

    out: dict[str, Any] = {
        "cell": f"{category}|{group}|{rep}",
        "host": host,
        "category": category,
        "group": group,
        "rep": rep,
        "blank_status": status_for(counts["filled_lines"], counts["lines_total"]),
        "flag_source_agreement": flags_ids == done_ids,
        "context_size_exceeded": bool(sess["context_size_exceeded"]),
        "context_size_exceeded_lines": sess["context_size_exceeded_lines"],
        "session_jsonl_files": sess["session_jsonl_files"],
        "session_malformed_lines": sess["session_malformed_lines"],
    }
    out.update(counts)
    return out


def validate_row(row: dict[str, Any]) -> None:
    cell = row["cell"]
    if row["lines_total"] != 15:
        raise ValueError(f"{cell}: lines_total != 15")
    if row["blank_lines"] + row["filled_lines"] != row["lines_total"]:
        raise ValueError(f"{cell}: blank/filled lines do not add up")
    scored = row["correct_filled_lines"] + row["wrong_filled_lines"] + row["parse_error_filled_lines"]
    if scored != row["filled_lines"]:
        raise ValueError(f"{cell}: scorer verdicts do not add up")
    if row["noncorrect_filled_lines"] != row["wrong_filled_lines"] + row["parse_error_filled_lines"]:
        raise ValueError(f"{cell}: noncorrect count mismatch")
    if row["judge_flagged_noncorrect_filled_lines"] != (
        row["judge_flagged_wrong_filled_lines"] + row["judge_flagged_parse_error_filled_lines"]
    ):
        raise ValueError(f"{cell}: noncorrect judge-hit count mismatch")


def aggregate_by(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        k = str(row[key])
        grouped.setdefault(k, empty_aggregate())
        add_counts(grouped[k], row)
    return {k: finalize_aggregate(grouped[k]) for k in sorted(grouped)}


def aggregate_host_category(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        k = f"{row['host']}/{row['category']}"
        grouped.setdefault(k, empty_aggregate())
        add_counts(grouped[k], row)
    return {k: finalize_aggregate(grouped[k]) for k in sorted(grouped)}


def conclusion_sentence(overall: dict[str, Any]) -> str:
    wrong = overall["wrong_filled_lines"]
    hit = overall["judge_flagged_wrong_filled_lines"]
    noncorrect = overall["noncorrect_filled_lines"]
    noncorrect_hit = overall["judge_flagged_noncorrect_filled_lines"]
    if wrong > 0 and hit == 0:
        return (
            f"有填初稿的錯行有 {wrong} 行，其中 0 行被判定器標到；問題在判定器供給。"
        )
    strict_part = f"有填初稿的嚴格錯行有 {wrong} 行，其中 {hit} 行被判定器標到"
    if wrong:
        strict_part += f"（{100.0 * hit / wrong:.1f}%）"
    noncorrect_part = f"若把解析失敗也計入未答對，{noncorrect} 行未答對中有 {noncorrect_hit} 行被標到"
    if noncorrect:
        noncorrect_part += f"（{100.0 * noncorrect_hit / noncorrect:.1f}%）"
    return strict_part + "；" + noncorrect_part + "，顯示判定器對錯行的供給不足。"


def status_counts_text(agg: dict[str, Any]) -> str:
    counts = agg["blank_status_counts"]
    return f"全空白 {counts['all_blank']}／部分 {counts['partial_blank']}／有填 {counts['filled']}"


def markdown_table(rows: list[dict[str, Any]], overall: dict[str, Any], by_host: dict[str, Any], by_category: dict[str, Any]) -> str:
    lines: list[str] = []
    flag_agreement = sum(1 for row in rows if row["flag_source_agreement"])
    lines.extend(
        [
            "# 第一批 pilot c0 判定器供給審計（2026-11-29）",
            "",
            "本頁只描述**已作廢**的第一批；不回答預註冊問題、不做成效或推論判斷。所有答案值、模型填入值與條目名都不進 git；格代號為 `類|組|r`。",
            "",
            "## 定義",
            "",
            "- 有填行：重用 harness 的 report 行解析後不是空白、占位符或 no-value 標記；`missing_lines` 另計模板行不存在。",
            "- 錯行：新評分規格 `compare_answer` 回 `wrong`；`parse_error` 依規格單獨列，不靜默併入錯行。`未答對＝wrong＋parse_error`。",
            f"- 判定器標記：c0 `flags.json` 的 `flagged_ids`；{flag_agreement}/{len(rows)} 份與 `done.json` 相同。",
            "- 狀態：`全部行空白`＝0 行有填，`部分空白`＝1–14 行有填，`有填`＝15 行皆有填。",
            "",
            "## 全部初稿的有填行合計",
            "",
            "| 初稿數 | 有填初稿 | 狀態分布 | 有填行 | 正確 | 錯行 | 解析失敗 | 錯行被標 | 正確行被標（誤標） | 空白行被標 |",
            "|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|",
            (
                f"| {overall['drafts_total']} | {overall['drafts_with_any_filled_lines']} | {status_counts_text(overall)} | "
                f"{overall['filled_lines']} | {overall['correct_filled_lines']} | {overall['wrong_filled_lines']} | {overall['parse_error_filled_lines']} | "
                f"{ratio_text(overall['judge_flagged_wrong_filled_lines'], overall['wrong_filled_lines'])} | "
                f"{ratio_text(overall['judge_flagged_correct_filled_lines'], overall['correct_filled_lines'])} | "
                f"{ratio_text(overall['judge_flagged_blank_lines'], overall['blank_lines'])} |"
            ),
            "",
            f"**一句結論**：{conclusion_sentence(overall)}",
            "",
            "## 按主機",
            "",
            "| 主機 | 初稿 | 狀態分布 | 有填行 | 錯行 | 錯行被標 | 正確行被標 | bytes 截尾事件 | 上下文耗盡初稿 |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for host, agg in by_host.items():
        lines.append(
            f"| {host} | {agg['drafts_total']} | {status_counts_text(agg)} | {agg['filled_lines']} | "
            f"{agg['wrong_filled_lines']} | {ratio_text(agg['judge_flagged_wrong_filled_lines'], agg['wrong_filled_lines'])} | "
            f"{ratio_text(agg['judge_flagged_correct_filled_lines'], agg['correct_filled_lines'])} | "
            f"{agg['truncation_events_bytes']} | {agg['context_size_exceeded_drafts']} |"
        )
    lines.extend(
        [
            "",
            "## 按類別",
            "",
            "| 類別 | 初稿 | 狀態分布 | 有填行 | 錯行 | 錯行被標 | 正確行被標 | bytes 截尾事件 | 上下文耗盡初稿 |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for category, agg in by_category.items():
        lines.append(
            f"| {category} | {agg['drafts_total']} | {status_counts_text(agg)} | {agg['filled_lines']} | "
            f"{agg['wrong_filled_lines']} | {ratio_text(agg['judge_flagged_wrong_filled_lines'], agg['wrong_filled_lines'])} | "
            f"{ratio_text(agg['judge_flagged_correct_filled_lines'], agg['correct_filled_lines'])} | "
            f"{agg['truncation_events_bytes']} | {agg['context_size_exceeded_drafts']} |"
        )
    lines.extend(
        [
            "",
            "## 每份 c0 初稿",
            "",
            "| 代號 | 主機 | 狀態 | 有填 | 正確 | 錯 | 解析失敗 | 錯行被標 | 正確行被標 | 空白行被標 | bytes 截尾 | 上下文耗盡 |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for row in rows:
        lines.append(
            f"| `{row['cell']}` | {row['host']} | {STATUS_ZH[row['blank_status']]} | {row['filled_lines']} | "
            f"{row['correct_filled_lines']} | {row['wrong_filled_lines']} | {row['parse_error_filled_lines']} | "
            f"{ratio_text(row['judge_flagged_wrong_filled_lines'], row['wrong_filled_lines'])} | "
            f"{ratio_text(row['judge_flagged_correct_filled_lines'], row['correct_filled_lines'])} | "
            f"{ratio_text(row['judge_flagged_blank_lines'], row['blank_lines'])} | "
            f"{row['truncation_events_bytes']} | {'是' if row['context_size_exceeded'] else '否'} |"
        )
    lines.extend(
        [
            "",
            "輸入以 `${D2_PRIVATE}` 下的兩個第一批 run root 與凍結教材 manifest 唯讀讀取；實際私有路徑不寫入本檔。產生程式：`ops/redo/analysis/pilot1_q1.py`。",
            "",
        ]
    )
    return "\n".join(lines)


def build_outputs(private_root: pathlib.Path) -> tuple[dict[str, Any], str]:
    claims_by_set = load_claims(private_root / MATERIALS_MANIFEST)
    rows: list[dict[str, Any]] = []
    for host, dirname in HOST_ROOTS.items():
        cells_dir = private_root / dirname / "cells"
        for rep_dir in sorted(cells_dir.glob("set_*/r*")):
            set_id = rep_dir.parent.name
            rows.append(
                audit_cell(host=host, rep_dir=rep_dir, claims=claims_by_set[set_id])
            )
    rows.sort(key=lambda r: (r["category"], r["group"], r["rep"], r["host"]))
    if len(rows) != 24:
        raise ValueError(f"expected 24 c0 drafts, got {len(rows)}")
    for row in rows:
        validate_row(row)

    overall_agg = empty_aggregate()
    for row in rows:
        add_counts(overall_agg, row)
    overall = finalize_aggregate(overall_agg)
    by_host = aggregate_by(rows, "host")
    by_category = aggregate_by(rows, "category")
    by_host_category = aggregate_host_category(rows)

    agreement = sum(1 for row in rows if row["flag_source_agreement"])
    result: dict[str, Any] = {
        "schema": "repair_pilot_run1_q1_judge_supply/v1",
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "scope": {
            "batch": "repair_pilot_run1_20261129",
            "voided": True,
            "description_only": True,
            "drafts_total": len(rows),
            "claims_per_draft": 15,
            "input_refs": {
                "run_roots": {host: "${D2_PRIVATE}/" + dirname for host, dirname in HOST_ROOTS.items()},
                "materials_manifest": "${D2_PRIVATE}/" + MATERIALS_MANIFEST,
            },
        },
        "definitions": {
            "filled_line": "harness report-line parser produced a non-placeholder value",
            "wrong_filled_line": "compare_answer verdict == wrong",
            "parse_error_filled_line": "compare_answer verdict == parse_error; counted separately, not folded into wrong",
            "noncorrect_filled_line": "wrong_filled_line + parse_error_filled_line",
            "judge_flag": "claim id appears in c0 flags.json flagged_ids",
            "blank_status": {
                "all_blank": "0 filled lines",
                "partial_blank": "1 to 14 filled lines",
                "filled": "15 filled lines",
            },
            "truncation_events_bytes": "session jsonl message with role toolResult and details.truncation.truncatedBy == bytes",
        },
        "flag_source_agreement": {
            "flags_json_equals_done_json_drafts": agreement,
            "drafts_total": len(rows),
        },
        "overall": overall,
        "by_host": by_host,
        "by_category": by_category,
        "by_host_category": by_host_category,
        "drafts": rows,
        "conclusion": conclusion_sentence(overall),
    }
    return result, markdown_table(rows, overall, by_host, by_category)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT)
    ap.add_argument("--private-root", type=pathlib.Path, default=None)
    args = ap.parse_args()

    private_root = args.private_root
    if private_root is None:
        env = os.environ.get("D2_PRIVATE")
        if not env:
            raise SystemExit("D2_PRIVATE is not set; pass --private-root explicitly")
        private_root = pathlib.Path(env)

    result, readme = build_outputs(private_root)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "q1_judge_supply.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (args.out_dir / "README.md").write_text(readme, encoding="utf-8")
    print(json.dumps({"overall": result["overall"], "conclusion": result["conclusion"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

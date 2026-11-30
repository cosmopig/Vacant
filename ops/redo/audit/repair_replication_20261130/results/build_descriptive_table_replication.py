#!/usr/bin/env python3
"""Render the replication-batch descriptive table from the frozen analysis JSON.

Copy of ``ops/redo/audit/repair_formal_20261129/results/build_descriptive_table.py``
with calculation logic unchanged.  Line-level differences from the formal-batch
version are limited to:

* this docstring and the batch/schema/title wording (formal -> replication);
* input validation of the replication roots directory and materials manifest,
  supplied at runtime through environment variables so no private path is in git;
  validation checks hashes, root names/counts, manifest group count, and the c0
  report line counts already recorded in ``C0_SHAPE_REVIEW`` — it does not feed
  any estimate, score, rate, or statistical calculation;
* the hardcoded per-arm cell denominator 156 -> 160;
* the hardcoded c0 no-fetch count/heading 4 -> 1;
* ``C0_SHAPE_REVIEW`` replaced with the replication batch's one manually reviewed
  no-fetch c0 cell;
* rounded A/F token means in one narrative sentence replaced with replication
  values, without copying the formal batch's decision-check agreement claim;
* one output sentence documenting that the roots/manifest validation is only a
  fail-closed provenance check.

The arithmetic and control-flow statements that compute arm counts, host tables,
token means/ratios, and transition ratios are byte-for-byte the same as in the
formal-batch source.  E5 machine-readable fields are copied from
``formal_analysis.json`` in the same way; only the hardcoded batch-specific count
in the narrative reason changed from 4 to 1.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
INPUT = HERE / "formal_analysis.json"
OUT_MD = HERE / "DESCRIPTIVE_TABLE.md"
OUT_JSON = HERE / "descriptive_table.json"
ARMS = ("A", "S", "L", "R", "F")
SCORERS = ("v2.1", "v2")

C0_SHAPE_REVIEW = [
    {
        "set": "set_66",
        "rep": 2,
        "report_lines_total": 24,
        "bullet_rows": 20,
        "rows_still_blank_placeholder": 20,
        "rows_with_filled_value": 0,
        "page_acquisition_shape": "未取頁：完成送出的工具呼叫只有一次 read，且因 ENOENT 失敗；沒有完成的 bash/curl/wget，也沒有讀本地 index 或頁面 HTML；記錄在下一個工具呼叫生成中途結束（rc=-15）。",
        "report_shape_note": "未寫入；report.md 保持模板形狀，20 個列出行全是空白占位。",
    },
]


def fmt_num(x: float, digits: int = 6) -> str:
    return f"{x:.{digits}f}"


def fmt_signed(x: float, digits: int = 4) -> str:
    return f"{x:+.{digits}f}"


def fmt_ratio(obj: dict[str, Any]) -> str:
    if obj["rate"] is None:
        return f"{obj['num']}/{obj['den']}（n/a）"
    return f"{obj['num']}/{obj['den']}（{obj['rate']:.6f}）"


def fmt_diff_counts(counts: dict[str, float]) -> str:
    def key(item: tuple[str, int]) -> float:
        return float(item[0])

    parts = []
    for raw, count in sorted(counts.items(), key=key):
        val = float(raw)
        label = f"{val:+g}" if val else "0"
        parts.append(f"{label}:{count}")
    return "、".join(parts)


def validate_replication_inputs(data: dict[str, Any]) -> None:
    """Fail closed unless the replication roots and manifest match the frozen JSON.

    This provenance check intentionally emits no paths or material contents.  It
    does not calculate any table value.
    """
    roots_env = os.environ.get("VACANT_REPLICATION_ROOTS_DIR")
    manifest_env = os.environ.get("VACANT_REPLICATION_MANIFEST")
    if not roots_env or not manifest_env:
        raise RuntimeError("set VACANT_REPLICATION_ROOTS_DIR and VACANT_REPLICATION_MANIFEST")
    roots_dir = Path(roots_env).expanduser()
    manifest_path = Path(manifest_env).expanduser()
    if not roots_dir.is_dir() or not manifest_path.is_file():
        raise RuntimeError("replication roots directory or manifest is missing")

    expected_roots = sorted(row["root_name"] for row in data["inputs"]["roots"])
    actual_roots = sorted(p.name for p in roots_dir.iterdir() if p.is_dir())
    if actual_roots != expected_roots:
        raise RuntimeError("replication root names do not match formal_analysis.json inputs")

    manifest_bytes = manifest_path.read_bytes()
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    if manifest_sha != data["inputs"]["manifest_sha256"]:
        raise RuntimeError("replication manifest sha256 does not match formal_analysis.json inputs")
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    if manifest.get("n_sets") != data["manifest_n_groups"] or len(manifest.get("sets", [])) != data["manifest_n_groups"]:
        raise RuntimeError("replication manifest group count does not match formal_analysis.json")

    scoring_rows = data["scorer_analyses"]["v2.1"]["cell_scoring_summary"]
    for review in C0_SHAPE_REVIEW:
        matches = [
            row for row in scoring_rows
            if row["set"] == review["set"] and row["rep"] == review["rep"]
        ]
        if len(matches) != 1:
            raise RuntimeError("c0 shape review cell is not unique in formal_analysis.json")
        report = (
            roots_dir
            / matches[0]["root_name"]
            / "cells"
            / review["set"]
            / f"r{review['rep']}"
            / "c0"
            / "report.md"
        )
        if not report.is_file():
            raise RuntimeError("c0 shape review report.md is missing")
        lines = report.read_text(encoding="utf-8", errors="replace").splitlines()
        bullet_rows = [line for line in lines if line.startswith("- ")]
        observed = {
            "report_lines_total": len(lines),
            "bullet_rows": len(bullet_rows),
            "rows_still_blank_placeholder": sum("____" in line for line in bullet_rows),
            "rows_with_filled_value": sum("____" not in line for line in bullet_rows),
        }
        expected = {key: review[key] for key in observed}
        if observed != expected:
            raise RuntimeError("c0 shape review report line counts do not match C0_SHAPE_REVIEW")


def main() -> None:
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    input_sha = hashlib.sha256(INPUT.read_bytes()).hexdigest()
    validate_replication_inputs(data)
    primary = data["scorer_analyses"]["v2.1"]
    analyses = data["scorer_analyses"]

    arm_full_correct: dict[str, dict[str, Any]] = {}
    for scorer in SCORERS:
        rows = analyses[scorer]["cell_scoring_summary"]
        arm_full_correct[scorer] = {
            "cells_per_arm": len(rows),
            "counts": {
                arm: sum(1 for row in rows if row["arms"][arm]["full_correct"])
                for arm in ARMS
            },
        }

    token_stats: dict[str, Any] = {}
    rows = primary["cell_scoring_summary"]
    means: dict[str, float] = {}
    cell_counts: dict[str, int] = {}
    missing_tokens: dict[str, int] = {}
    void_counts: dict[str, int] = {}
    for arm in ARMS:
        vals = []
        missing = 0
        voids = 0
        for row in rows:
            cell = row["arms"][arm]
            if cell["infra_void"]:
                voids += 1
            val = cell["used_tokens_total"]
            if val is None:
                missing += 1
            else:
                vals.append(val)
        means[arm] = sum(vals) / len(vals)
        cell_counts[arm] = len(vals)
        missing_tokens[arm] = missing
        void_counts[arm] = voids
    for comp, denominator_arm in (("L/S", "S"), ("L/R", "R")):
        token_stats[comp] = {
            "mean_tokens_L": means["L"],
            "mean_tokens_denominator_arm": means[denominator_arm],
            "denominator_arm": denominator_arm,
            "ratio": means["L"] / means[denominator_arm],
            "cells_L": cell_counts["L"],
            "cells_denominator_arm": cell_counts[denominator_arm],
            "infra_void_cells_L": void_counts["L"],
            "infra_void_cells_denominator_arm": void_counts[denominator_arm],
            "missing_used_tokens_L": missing_tokens["L"],
            "missing_used_tokens_denominator_arm": missing_tokens[denominator_arm],
        }
    token_stats["A/F_reference_means"] = {
        "comparison_kind": "means_only_no_ratio",
        "first_arm": "A",
        "second_arm": "F",
        "mean_tokens_first_arm": means["A"],
        "mean_tokens_second_arm": means["F"],
        "ratio": None,
        "cells_first_arm": cell_counts["A"],
        "cells_second_arm": cell_counts["F"],
        "infra_void_cells_first_arm": void_counts["A"],
        "infra_void_cells_second_arm": void_counts["F"],
        "missing_used_tokens_first_arm": missing_tokens["A"],
        "missing_used_tokens_second_arm": missing_tokens["F"],
    }
    token_stats["L-A_mean_difference"] = {
        "comparison_kind": "mean_difference_descriptive",
        "first_arm": "L",
        "second_arm": "A",
        "mean_tokens_first_arm": means["L"],
        "mean_tokens_second_arm": means["A"],
        "difference_first_minus_second": means["L"] - means["A"],
        "cells_first_arm": cell_counts["L"],
        "cells_second_arm": cell_counts["A"],
        "infra_void_cells_first_arm": void_counts["L"],
        "infra_void_cells_second_arm": void_counts["A"],
        "missing_used_tokens_first_arm": missing_tokens["L"],
        "missing_used_tokens_second_arm": missing_tokens["A"],
    }

    host_tables: dict[str, Any] = {}
    for comp in ("L-S", "L-R"):
        host_tables[comp] = primary["main_comparisons"][comp]["host_stratified_descriptive"]

    transitions = {
        arm: {
            "broad_W_to_C_count": primary["transitions"][arm]["transition_counts"]["W_to_C"],
            "strict_wrong_to_correct": primary["transitions"][arm]["strict_wrong_to_correct"],
            "format_completion_to_correct": primary["transitions"][arm]["format_completion_to_correct"],
            "cells_used": primary["transitions"][arm]["cells_used"],
        }
        for arm in ("L", "R")
    }

    e5_cost = primary["e_rules"]["E5"]["cost_leg"]
    e5_accuracy = primary["e_rules"]["E5"]["accuracy_leg"]
    e5 = {
        "accuracy_leg": e5_accuracy,
        "cost_leg": {
            "paired_cells": e5_cost["paired_cells"],
            "cost_computable_cells": e5_cost["cost_computable_cells"],
            "cost_missing_cells": e5_cost["cost_missing_cells"],
            "group_mean_ratios_used": e5_cost["group_mean_ratios_used"],
            "point_estimate": None,
            "point_estimate_note": "formal_analysis.json 未輸出成本腿比值點估計；本表不重算。",
            "bootstrap_95": e5_cost["bootstrap_95"],
            "evaluable": e5_cost["evaluable"],
            "upper_at_most_1": e5_cost["upper_at_most_1"],
            "formula": e5_cost["formula"],
            "unit": e5_cost["unit"],
        },
        "missing_cost_cells_shape_only": primary["e_rules"]["E5"]["missing_cost_cells"],
        "both_legs_hold": primary["e_rules"]["E5"]["both_legs_hold"],
        "not_evaluable_reason": "成本資料不完整：1 格缺少 c0_fetch_tokens（原因欄位均為 no_source_host_fetch_tool_call）；依凍結條文不得插補，成本腿報不可評。",
    }

    out: dict[str, Any] = {
        "schema": "vacant.redo.repair_replication_descriptive_table/1",
        "source": {
            "formal_analysis_json_sha256": input_sha,
            "formal_analysis_generated_utc": data["generated_utc"],
            "analysis_program_sha256": data["analysis_program_sha256"],
            "manifest_n_groups": data["manifest_n_groups"],
        },
        "scope_notes": [
            "本表只重排 formal_analysis.json 已輸出的欄位；整份全對數與 token 均值／比值由 formal_analysis.json 的 cell_scoring_summary 逐格加總。",
            "v2.1 是主評分版本，v2 只並列；本表不做新檢定、不做插補、不重新評分。",
            "c0 形狀節是人工閱讀 1 份 c0 的 agent 事件流與 report.md 後的形狀記錄；只列行數與工具行為類型，不含候選值、答案、實體名、頁名或路徑。",
        ],
        "arm_full_correct": arm_full_correct,
        "host_stratified_descriptive_v2_1": host_tables,
        "token_means_v2_1": token_stats,
        "transitions_v2_1": transitions,
        "e5_cost_leg_v2_1": e5,
        "c0_shape_review": C0_SHAPE_REVIEW,
    }

    lines: list[str] = []
    lines.append("# 本地修復獨立複製批描述表（凍結分析輸出重排）")
    lines.append("")
    lines.append("- 來源：`formal_analysis.json`（generated_utc `%s`；analysis program sha256 `%s`）。" % (data["generated_utc"], data["analysis_program_sha256"]))
    lines.append("- 製表規則：只重排已輸出的欄位；整份全對數與 token 均值／比值**由 formal_analysis.json 的 cell_scoring_summary 逐格加總**。不做新檢定、不插補、不重新評分。")
    lines.append("- 複製批 roots 與教材 manifest 在製表執行時做 sha256、root 名稱／數量、組數與 c0 行數核對；核對只用於 fail-closed，不進任何估計，私有路徑不寫入輸出。")
    lines.append("- 主評分版本：v2.1；v2 只並列。S 的實作目錄名是 TB。")
    lines.append("")
    lines.append("## 1. 五臂整份全對數／160")
    lines.append("")
    lines.append("| 臂 | v2.1 整份全對 | v2 整份全對（並列） |")
    lines.append("|---|---:|---:|")
    for arm in ARMS:
        lines.append(
            f"| {arm} | {arm_full_correct['v2.1']['counts'][arm]}/160 | {arm_full_correct['v2']['counts'][arm]}/160 |"
        )
    lines.append("")
    lines.append("## 2. 按主機分層的組差（只描述，不檢定）")
    lines.append("")
    for comp, title in (("L-S", "L−S"), ("L-R", "L−R")):
        lines.append(f"### {title}")
        lines.append("")
        lines.append("| 主機 | 組數 | 點估計（每組整份全對數差） | 組差計數 |")
        lines.append("|---|---:|---:|---|")
        for host in sorted(host_tables[comp]):
            h = host_tables[comp][host]
            lines.append(
                f"| {host} | {h['n_groups']} | {fmt_signed(h['point_estimate_descriptive'])} | {fmt_diff_counts(h['diff_counts'])} |"
            )
        lines.append("")
    lines.append("v2 與 v2.1 的此分層表相同。")
    lines.append("")
    lines.append("## 3. token 均值比與補充均值（used_tokens_total）")
    lines.append("")
    lines.append("分母格數：表內每個臂都是 160 格；`used_tokens_total` 缺失 0 格、infra-void 0 格，因此沒有作廢格需要剔除。非基礎設施缺失／部分報告依凍結分母規則仍保留。A／F 補充列只並列兩個均值、不算比值；L−A 補充列是兩個逐格均值的差，只描述、不檢定。A／F 均值取整後分別為 942,055／47,702；表內保留兩位小數。")
    lines.append("")
    lines.append("| 項目 | 第一臂 mean_tokens | 第二臂 mean_tokens | 比值／差值 |")
    lines.append("|---|---:|---:|---:|")
    for comp in ("L/S", "L/R"):
        t = token_stats[comp]
        lines.append(
            f"| {comp} | {fmt_num(t['mean_tokens_L'], 2)} | {fmt_num(t['mean_tokens_denominator_arm'], 2)} | {fmt_num(t['ratio'])} |"
        )
    t = token_stats["A/F_reference_means"]
    lines.append(
        f"| A／F（只列均值） | {fmt_num(t['mean_tokens_first_arm'], 2)} | {fmt_num(t['mean_tokens_second_arm'], 2)} | — |"
    )
    t = token_stats["L-A_mean_difference"]
    lines.append(
        f"| L−A（均值差） | {fmt_num(t['mean_tokens_first_arm'], 2)} | {fmt_num(t['mean_tokens_second_arm'], 2)} | {fmt_signed(t['difference_first_minus_second'], 2)} |"
    )
    lines.append("")
    lines.append("## 4. 修復行數：改對錯值 vs 格式補齊（v2.1 transitions）")
    lines.append("")
    lines.append("`transition_counts` 的廣義 W 已把有填非 correct 合在一起（`wrong`、`wrong_incomplete`、`parse_error`），所以廣義 W→C 只有行數；可拆粒度照 formal_analysis 已有的 `strict_wrong_to_correct` 與 `format_completion_to_correct` 列出，不重算。")
    lines.append("")
    lines.append("| 臂 | 廣義 W→C 行數（合併） | 改對錯值：strict wrong→correct | 格式補齊：wrong_incomplete＋parse_error→correct |")
    lines.append("|---|---:|---:|---:|")
    for arm in ("L", "R"):
        tr = transitions[arm]
        lines.append(
            f"| {arm} | {tr['broad_W_to_C_count']} | {fmt_ratio(tr['strict_wrong_to_correct'])} | {fmt_ratio(tr['format_completion_to_correct'])} |"
        )
    lines.append("")
    lines.append("## 5. E5 成本腿")
    lines.append("")
    lines.append(f"- 可配對 cells：{e5_cost['paired_cells']}；成本可算 cells：{e5_cost['cost_computable_cells']}；成本缺失 cells：{e5_cost['cost_missing_cells']}；用於組均值比值的組數：{e5_cost['group_mean_ratios_used']}。")
    lines.append("- 比值點估計：formal_analysis.json 未輸出；本表不重算。")
    lines.append(f"- 95% bootstrap 區間（照抄）：[{e5_cost['bootstrap_95']['lower']}, {e5_cost['bootstrap_95']['upper']}]。")
    lines.append(f"- 條文判定：**不可評估**（`evaluable=false`、`upper_at_most_1=null`）。原因：1 格缺少 `c0_fetch_tokens`（原因欄位均為 `no_source_host_fetch_tool_call`）；凍結條文規定成本資料不完整時該腿報「不可評」，不得插補。")
    lines.append(f"- 準確腿照抄：F 整份全對 {e5_accuracy['f_full_correct_count']}、L 整份全對 {e5_accuracy['l_full_correct_count']}、`holds={str(e5_accuracy['holds']).lower()}`；兩腿同時成立：`{str(primary['e_rules']['E5']['both_legs_hold']).lower()}`。")
    lines.append("")
    lines.append("## 6. 1 格無抓頁工具呼叫的 c0 形狀")
    lines.append("")
    lines.append("人工閱讀這 1 份 c0 的 agent 事件流與 report.md；以下只寫形狀與行數，不寫候選值、答案、實體名、頁名或路徑。行數中的「列出行」指 `- ` 開頭的行；「空白占位」指該行仍含 `____`。")
    lines.append("")
    lines.append("| 格 | report.md 形狀 | 頁面取得形狀 |")
    lines.append("|---|---|---|")
    for row in C0_SHAPE_REVIEW:
        shape = (
            f"總行數 {row['report_lines_total']}；列出行 {row['bullet_rows']}；"
            f"空白占位 {row['rows_still_blank_placeholder']}；有填值 {row['rows_with_filled_value']}。"
            f"{row['report_shape_note']}"
        )
        lines.append(f"| {row['set']} r{row['rep']} | {shape} | {row['page_acquisition_shape']} |")
    lines.append("")
    lines.append("## 7. 本表不做的事")
    lines.append("")
    lines.append("- 不重新評分、不重跑 formal_analysis、不補算 formal_analysis.json 沒有輸出的估計量。")
    lines.append("- 不把描述性分層、token 比或 E5 成本腿解讀成額外檢定。")
    lines.append("")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT_MD}")
    print(f"wrote {OUT_JSON}")


if __name__ == "__main__":
    main()

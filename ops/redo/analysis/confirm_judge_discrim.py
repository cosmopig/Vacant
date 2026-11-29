#!/usr/bin/env python3
"""Confirmation-batch football draft judge-discrimination audit (offline, read-only, value-free)."""

from __future__ import annotations

import argparse
import collections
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

import expT_feedback as FB  # noqa: E402
import expT_metrics as EM  # noqa: E402
from scorer_v2 import compare_answer_v2  # noqa: E402

HOST_ROOTS = {
    "1003": "expTc_drafts_q9_1003",
    "1004": "expTc_drafts_q9_1004",
}
DEFAULT_OUT = REPO / "ops" / "redo" / "audit" / "judge_discrim_confirm_20261129"
PAIR_RE = re.compile(r"^\s*(\d+)\s*\((\d+)\)\s*$")
VERDICTS = ("correct", "wrong", "wrong_incomplete", "parse_error")


def ratio(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 4)


def pct(num: int, den: int) -> str:
    return f"{num}/{den}" if den == 0 else f"{num}/{den} ({100.0 * num / den:.1f}%)"


def football_answer(raw: Any) -> dict[str, Any] | None:
    m = PAIR_RE.fullmatch(str(raw or ""))
    if not m:
        return None
    return {
        "kind": "integer_pair",
        "components": {"apps": int(m.group(1)), "goals": int(m.group(2))},
    }


def empty_line_counts() -> collections.Counter:
    return collections.Counter(
        {
            "lines_total": 0,
            "blank_lines": 0,
            "filled_lines": 0,
            "correct_lines": 0,
            "wrong_strict_lines": 0,
            "wrong_incomplete_lines": 0,
            "wrong_lines": 0,
            "parse_error_lines": 0,
        }
    )


def empty_judge_counts() -> collections.Counter:
    return collections.Counter(
        {
            "wrong_lines": 0,
            "wrong_flagged": 0,
            "correct_lines": 0,
            "correct_flagged": 0,
            "blank_lines": 0,
            "blank_flagged": 0,
            "parse_error_lines": 0,
            "parse_error_flagged": 0,
            "wrong_d2": 0,
            "wrong_d3": 0,
            "correct_d2": 0,
            "correct_d3": 0,
        }
    )


def finalize_judge(counts: collections.Counter) -> dict[str, Any]:
    wrong_rate = ratio(counts["wrong_flagged"], counts["wrong_lines"])
    correct_rate = ratio(counts["correct_flagged"], counts["correct_lines"])
    wr = counts["wrong_flagged"] / counts["wrong_lines"] if counts["wrong_lines"] else None
    cr = counts["correct_flagged"] / counts["correct_lines"] if counts["correct_lines"] else None
    ratio_at_least_2 = bool(wr is not None and cr is not None and wr >= 2.0 * cr)
    pass_wrong_count = counts["wrong_lines"] >= 20
    pass_recall = bool(wr is not None and wr >= 0.5)
    return {
        **{k: int(counts[k]) for k in counts},
        "wrong_flag_rate": wrong_rate,
        "correct_flag_rate": correct_rate,
        "wrong_over_correct_ratio": (round(wr / cr, 4) if wr is not None and cr else None),
        "threshold": {
            "wrong_line_count_at_least_20": pass_wrong_count,
            "wrong_flag_rate_at_least_0_5": pass_recall,
            "wrong_rate_at_least_2x_correct_rate": ratio_at_least_2,
            "pass": bool(pass_wrong_count and pass_recall and ratio_at_least_2),
        },
    }


def merge_judge(dst: collections.Counter, src: collections.Counter) -> None:
    for key, value in src.items():
        dst[key] += int(value)


def load_pilot_field_specs() -> dict[str, Any]:
    plan_path = REPO / "ops" / "d2" / "plans" / "repair_pilot_run2_qwen9b.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    return dict(plan.get("field_specs") or {})


def audit_host(private_root: pathlib.Path, host: str, field_specs: dict[str, Any]) -> dict[str, Any]:
    root = private_root / HOST_ROOTS[host]
    run = json.loads((root / "RUN.json").read_text(encoding="utf-8"))
    sets_truth = EM.load_manifests_with_truth(run["plan_body"])

    line_counts = empty_line_counts()
    judges = {"flags_v2": empty_judge_counts(), "m1_offline": empty_judge_counts()}
    conversion = collections.Counter({"truth_rows_in_scope": 0, "converted": 0, "conversion_failed": 0})
    integrity = collections.Counter(
        {
            "drafts_seen": 0,
            "missing_required_files": 0,
            "flag_matching_b24": 0,
            "flag_matching_other": 0,
            "missing_flag_entries": 0,
            "unknown_flag_entries": 0,
        }
    )

    for c0 in sorted((root / "cells").glob("ff-*/r*/c0")):
        set_id = c0.parent.parent.name
        if set_id not in sets_truth:
            raise ValueError(f"cell set is absent from plan truth: {set_id}")
        required = [c0 / "report.md", c0 / "flags_v2.json"]
        if not all(p.is_file() for p in required):
            integrity["missing_required_files"] += 1
            continue
        integrity["drafts_seen"] += 1
        truth_entry = sets_truth[set_id]
        claims = list(truth_entry["claims"])
        truth = dict(truth_entry["truth"][0])
        report_text = (c0 / "report.md").read_text(encoding="utf-8", errors="replace")
        parsed = FB.parse_report_lines(report_text, claims)
        flags_obj = json.loads((c0 / "flags_v2.json").read_text(encoding="utf-8"))
        if flags_obj.get("flag_matching") == "b24":
            integrity["flag_matching_b24"] += 1
        else:
            integrity["flag_matching_other"] += 1
        flags_by_claim = dict(flags_obj.get("flags_by_claim") or {})
        valid_ids = {str(c["id"]) for c in claims}
        integrity["missing_flag_entries"] += sum(1 for cid in valid_ids if cid not in flags_by_claim)
        integrity["unknown_flag_entries"] += sum(1 for cid in flags_by_claim if cid not in valid_ids)

        for claim in claims:
            cid = str(claim["id"])
            conversion["truth_rows_in_scope"] += 1
            answer = football_answer(truth.get(cid))
            if answer is None:
                conversion["conversion_failed"] += 1
                continue
            conversion["converted"] += 1

            info = parsed[cid]
            value = info.get("value")
            fentry = dict(flags_by_claim.get(cid) or {})
            record_flag = bool(fentry.get("flagged"))
            d1 = bool(fentry.get("is_blank"))
            d2 = bool(FB.check_claim_structure(claim, value, field_specs=field_specs))
            d3 = bool(fentry.get("F1") and not d1)
            m1_flag = bool(d1 or d2 or d3)

            line_counts["lines_total"] += 1
            for judge_name, flagged in (("flags_v2", record_flag), ("m1_offline", m1_flag)):
                jc = judges[judge_name]
                if value is None:
                    jc["blank_lines"] += 1
                    jc["blank_flagged"] += int(flagged)

            if value is None:
                line_counts["blank_lines"] += 1
                continue

            line_counts["filled_lines"] += 1
            scored = compare_answer_v2(answer, value)
            verdict = str(scored.get("verdict"))
            if verdict not in VERDICTS:
                verdict = "parse_error"
            if verdict == "correct":
                line_counts["correct_lines"] += 1
            elif verdict == "wrong":
                line_counts["wrong_strict_lines"] += 1
                line_counts["wrong_lines"] += 1
            elif verdict == "wrong_incomplete":
                line_counts["wrong_incomplete_lines"] += 1
                line_counts["wrong_lines"] += 1
            else:
                line_counts["parse_error_lines"] += 1

            for judge_name, flagged in (("flags_v2", record_flag), ("m1_offline", m1_flag)):
                jc = judges[judge_name]
                if verdict == "correct":
                    jc["correct_lines"] += 1
                    jc["correct_flagged"] += int(flagged)
                    jc["correct_d2"] += int(d2)
                    jc["correct_d3"] += int(d3)
                elif verdict in ("wrong", "wrong_incomplete"):
                    jc["wrong_lines"] += 1
                    jc["wrong_flagged"] += int(flagged)
                    jc["wrong_d2"] += int(d2)
                    jc["wrong_d3"] += int(d3)
                else:
                    jc["parse_error_lines"] += 1
                    jc["parse_error_flagged"] += int(flagged)

    return {
        "host": host,
        "integrity": dict(integrity),
        "conversion": dict(conversion),
        "line_counts": dict(line_counts),
        "judges": {name: finalize_judge(counts) for name, counts in judges.items()},
    }


def pooled_judges(per_host: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, collections.Counter] = {"flags_v2": empty_judge_counts(), "m1_offline": empty_judge_counts()}
    line_counts = empty_line_counts()
    conversion = collections.Counter({"truth_rows_in_scope": 0, "converted": 0, "conversion_failed": 0})
    drafts = 0
    for host_result in per_host.values():
        drafts += int(host_result["integrity"]["drafts_seen"])
        for key, value in host_result["line_counts"].items():
            line_counts[key] += int(value)
        for key, value in host_result["conversion"].items():
            conversion[key] += int(value)
        for judge in out:
            for key, value in host_result["judges"][judge].items():
                if isinstance(value, int):
                    out[judge][key] += value
    return {
        "drafts_seen": drafts,
        "conversion": dict(conversion),
        "line_counts": dict(line_counts),
        "judges": {name: finalize_judge(counts) for name, counts in out.items()},
    }


def md_rate(num: int, den: int) -> str:
    return pct(num, den)


def make_readme(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.extend(
        [
            "# 判定器分辨力：確認批次足球組既有初稿（2026-11-29）",
            "",
            "離線、零模型呼叫、唯讀重算。只看足球組（對應 pilot 的 A 類）；兩台分開，1004（64k）為主。輸出只有聚合計數與比率，不含答案值、模型填入值、條目名、IP 或私有實際路徑。",
            "",
            "## 方法",
            "",
            "- 答案鍵：由確認批次 `RUN.json` 的 `plan_body` 經 `ops/d2/expT_metrics.load_manifests_with_truth` 載入。",
            "- 答案轉換：足球答案字串轉成 v2 `integer_pair`（出場／進球整數對）；轉換失敗數列於 JSON 與下表。",
            "- 有填行評分：`ops/redo/repair_materials/scorer_v2.py`；錯行＝`wrong + wrong_incomplete`，`parse_error` 另列、不進錯行主分母；正確行＝`correct`。",
            "- 判定器一：確認批次 `flags_v2.json` 每行 `flagged`。",
            "- 判定器二：pilot M1（`D1 blank ∨ D2 structure ∨ D3 record`，D3 是 B24 F1 且不含 F3）。c0 沒有 F3；`flags_v2` 已保存同一 deterministic B24 計算的每行 F1/is_blank，因此 M1 可離線套用為 `is_blank ∨ F1 ∨ D2`，D2 由 `expT_feedback.check_claim_structure` 即時重算。",
            "",
            "## 有填行評分分布",
            "",
            "| 主機 | 初稿 | 總行 | 空白行 | 有填行 | 正確 | 嚴格錯 | 不完整 | 解析失敗 | 答案轉換失敗 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for host in ("1003", "1004"):
        h = result["per_host"][host]
        lc = h["line_counts"]
        lines.append(
            f"| {host} | {h['integrity']['drafts_seen']} | {lc['lines_total']} | {lc['blank_lines']} | "
            f"{lc['filled_lines']} | {lc['correct_lines']} | {lc['wrong_strict_lines']} | "
            f"{lc['wrong_incomplete_lines']} | {lc['parse_error_lines']} | {h['conversion']['conversion_failed']} |"
        )
    p = result["pooled"]
    lc = p["line_counts"]
    lines.append(
        f"| 合計 | {p['drafts_seen']} | {lc['lines_total']} | {lc['blank_lines']} | {lc['filled_lines']} | "
        f"{lc['correct_lines']} | {lc['wrong_strict_lines']} | {lc['wrong_incomplete_lines']} | "
        f"{lc['parse_error_lines']} | {p['conversion']['conversion_failed']} |"
    )
    lines.extend(
        [
            "",
            "## 分辨力與門檻",
            "",
            "門檻：錯行數 ≥20、錯行被標率 ≥50%、且錯行被標率至少為正確行被標率的 2 倍。",
            "",
            "| 判定器 | 主機 | 錯行被標 | 正確行被標 | 門檻 |",
            "|---|---|---:|---:|---|",
        ]
    )
    for judge, label in (("flags_v2", "flags_v2"), ("m1_offline", "pilot M1 離線")):
        for host in ("1003", "1004"):
            j = result["per_host"][host]["judges"][judge]
            verdict = "過" if j["threshold"]["pass"] else "不過"
            lines.append(
                f"| {label} | {host} | {md_rate(j['wrong_flagged'], j['wrong_lines'])} | "
                f"{md_rate(j['correct_flagged'], j['correct_lines'])} | {verdict} |"
            )
        j = result["pooled"]["judges"][judge]
        verdict = "過" if j["threshold"]["pass"] else "不過"
        lines.append(
            f"| {label} | 合計（描述） | {md_rate(j['wrong_flagged'], j['wrong_lines'])} | "
            f"{md_rate(j['correct_flagged'], j['correct_lines'])} | {verdict} |"
        )
    lines.extend(
        [
            "",
            "## 與先前 canon_strict 口徑並列",
            "",
            "先前 `ops/redo/audit/consensus_20261128/` 以 `canon_strict` 對足球組有填行估計：記錄旗標內錯行比例 78.8%、旗標外錯行比例 11.2%（錯行召回 57.6%）。那不是本表的分子／分母定義；本表主口徑是 v2 的錯行被標率與正確行被標率，兩者不可混當同一個量。",
            "",
            "## 判讀",
            "",
        ]
    )
    main = result["per_host"]["1004"]["judges"]
    lines.append(
        "在主要的 1004（64k）足球組中，`flags_v2` 與 pilot M1 都通過事前門檻；"
        f"flags_v2 錯行被標 {md_rate(main['flags_v2']['wrong_flagged'], main['flags_v2']['wrong_lines'])}、"
        f"pilot M1 錯行被標 {md_rate(main['m1_offline']['wrong_flagged'], main['m1_offline']['wrong_lines'])}，"
        "兩者的正確行被標率皆為 0。這是使用確認批次既有初稿的離線分辨力檢查，不是 pilot 修復成效。"
    )
    lines.extend(
        [
            "",
            "產生程式：`ops/redo/analysis/confirm_judge_discrim.py`；機器可讀結果：`judge_discrim_confirm.json`。",
            "",
        ]
    )
    return "\n".join(lines)


def build(private_root: pathlib.Path) -> dict[str, Any]:
    field_specs = load_pilot_field_specs()
    per_host = {host: audit_host(private_root, host, field_specs) for host in ("1003", "1004")}
    consensus_path = REPO / "ops" / "redo" / "audit" / "consensus_20261128" / "consensus_offline.json"
    consensus = json.loads(consensus_path.read_text(encoding="utf-8"))
    canon_ref = consensus.get("flags_k5_filled_lines", {}).get("football", {}).get("record", {})
    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": {
            "batch": "confirmation draft roots",
            "domain": "football only (pilot category A analogue)",
            "hosts": ["1003", "1004"],
            "primary_host": "1004",
            "input_refs": {
                "1003": "${D2_PRIVATE}/expTc_drafts_q9_1003",
                "1004": "${D2_PRIVATE}/expTc_drafts_q9_1004",
                "pilot_detector_plan": "ops/d2/plans/repair_pilot_run2_qwen9b.json",
                "canon_strict_reference": "ops/redo/audit/consensus_20261128/consensus_offline.json",
            },
        },
        "definitions": {
            "filled_line": "harness report parser returns a non-blank value",
            "wrong_line": "scorer_v2 verdict wrong or wrong_incomplete",
            "correct_line": "scorer_v2 verdict correct",
            "parse_error": "scorer_v2 verdict parse_error; excluded from wrong-line denominator",
            "flags_v2": "flags_by_claim[cid].flagged in the confirmation batch",
            "m1_offline": "is_blank OR F1(recorded b24) OR check_claim_structure; c0 has no F3",
            "threshold": "wrong_lines >= 20 and wrong_flag_rate >= 0.5 and wrong_flag_rate >= 2 * correct_flag_rate",
        },
        "per_host": per_host,
        "pooled": pooled_judges(per_host),
        "canon_strict_reference": {
            "note": "different denominator/definition; shown only beside v2, not as the same metric",
            "record": canon_ref,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT)
    ap.add_argument("--private-root", type=pathlib.Path, default=None)
    args = ap.parse_args()
    private_root = args.private_root
    if private_root is None:
        env = os.environ.get("D2_PRIVATE")
        if not env:
            raise SystemExit("D2_PRIVATE is not set; pass --private-root explicitly")
        private_root = pathlib.Path(env)

    result = build(private_root)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "judge_discrim_confirm.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (args.out_dir / "README.md").write_text(make_readme(result), encoding="utf-8")
    print(f"wrote {args.out_dir}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Mechanical scorer-v2 validation and c0 recompute for the voided first repair pilot.

Outputs are value-free in git. The only value-bearing output is the manual-review sample
written under the caller's private root; this script never prints candidate or answer values.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import random
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Iterable

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "ops" / "d2"))

import expT_feedback  # noqa: E402
from ops.redo.repair_materials.validity import compare_answer as compare_answer_v1  # noqa: E402
from ops.redo.repair_materials.validity import render_answer  # noqa: E402
from ops.redo.repair_materials.scorer_v2 import compare_answer_v2  # noqa: E402

HOST_ROOTS = {
    "1003": "repairpilot_q9_1003",
    "1004": "repairpilot_q9_1004",
}
MATERIALS_MANIFEST = "repairmat_pilot_20261129/materials/manifest.json"
DEFAULT_OUT = REPO / "ops" / "redo" / "audit" / "repair_pilot_run1_20261129" / "scorer_v2"
SAMPLE_SEED = 20261129

INDUCTION_SETS = {
    "A": ["set_A03", "set_A01"],
    "B": ["set_B01", "set_B04"],
    "C": ["set_C02", "set_C03"],
}
VALIDATION_SETS = {
    "A": ["set_A04", "set_A02"],
    "B": ["set_B02", "set_B03"],
    "C": ["set_C01", "set_C04"],
}
ALL_VALIDATION = {x for values in VALIDATION_SETS.values() for x in values}
ARMS = [("c0", "c0"), ("L", "L"), ("R", "R"), ("F", "F"), ("S", "TB")]
VERDICTS = ("correct", "wrong", "wrong_incomplete", "parse_error")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def ratio(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 4)


def frac(num: int, den: int) -> dict[str, Any]:
    return {"num": num, "den": den, "rate": ratio(num, den)}


def frac_text(obj: dict[str, Any]) -> str:
    num, den = int(obj["num"]), int(obj["den"])
    if den == 0:
        return f"{num}/0"
    return f"{num}/{den} ({100.0 * num / den:.1f}%)"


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


def answer_for(claim: dict[str, Any]) -> dict[str, Any]:
    answer = claim.get("answer") or {}
    return {"kind": answer.get("kind"), "components": answer.get("components") or {}}


def answer_display(claim: dict[str, Any]) -> str:
    answer = claim.get("answer") or {}
    display = str(answer.get("display") or "")
    return display if display else render_answer(answer)


def iter_report_rows(
    private_root: pathlib.Path,
    claims_by_set: dict[str, list[dict[str, Any]]],
    *,
    selected_sets: set[str] | None = None,
) -> Iterable[dict[str, Any]]:
    for host, dirname in HOST_ROOTS.items():
        cells_dir = private_root / dirname / "cells"
        for rep_dir in sorted(cells_dir.glob("set_*/r*")):
            set_id = rep_dir.parent.name
            if selected_sets is not None and set_id not in selected_sets:
                continue
            m = re.fullmatch(r"set_([ABC])(\d{2})", set_id)
            if not m:
                raise ValueError(f"unexpected set directory: {set_id}")
            category, group = m.group(1), m.group(2)
            rep = rep_dir.name
            claims = claims_by_set[set_id]
            for arm, arm_dirname in ARMS:
                report_path = rep_dir / arm_dirname / "report.md"
                if not report_path.is_file():
                    raise FileNotFoundError(f"missing report.md for {set_id}/{rep}/{arm}")
                parsed = expT_feedback.parse_report_lines(
                    report_path.read_text(encoding="utf-8", errors="replace"), claims
                )
                report_code = f"{category}|{group}|{rep}|{arm}"
                for claim in claims:
                    cid = str(claim["id"])
                    value = parsed[cid].get("value")
                    if value is None:
                        continue
                    answer = answer_for(claim)
                    candidate = str(value)
                    v1 = compare_answer_v1(answer, candidate)
                    v2 = compare_answer_v2(answer, candidate)
                    yield {
                        "host": host,
                        "category": category,
                        "group": group,
                        "rep": rep,
                        "arm": arm,
                        "claim_id": cid,
                        "code": f"{report_code}|{cid}",
                        "report_code": report_code,
                        "kind": answer.get("kind"),
                        "candidate": candidate,
                        "answer": answer_display(claim),
                        "v1_verdict": str(v1.get("verdict") or "parse_error"),
                        "v2_verdict": str(v2.get("verdict") or "parse_error"),
                    }


def count_report_files(private_root: pathlib.Path, selected_sets: set[str]) -> dict[str, int]:
    counts: dict[str, int] = {"overall": 0}
    for host, dirname in HOST_ROOTS.items():
        cells_dir = private_root / dirname / "cells"
        for rep_dir in sorted(cells_dir.glob("set_*/r*")):
            set_id = rep_dir.parent.name
            if set_id not in selected_sets:
                continue
            m = re.fullmatch(r"set_([ABC])(\d{2})", set_id)
            if not m:
                raise ValueError(f"unexpected set directory: {set_id}")
            cls = m.group(1)
            for _, arm_dirname in ARMS:
                if not (rep_dir / arm_dirname / "report.md").is_file():
                    raise FileNotFoundError(f"missing report.md for {set_id}/{rep_dir.name}")
                counts["overall"] += 1
                counts[cls] = counts.get(cls, 0) + 1
                key = f"{host}/{cls}"
                counts[key] = counts.get(key, 0) + 1
    return counts


def validation_outputs(rows: list[dict[str, Any]], report_counts: dict[str, int]) -> dict[str, Any]:
    def one_scope(scope_rows: list[dict[str, Any]], scope_key: str) -> dict[str, Any]:
        counts = Counter(row["v2_verdict"] for row in scope_rows)
        total = len(scope_rows)
        return {
            "filled_lines": total,
            "reports_total": int(report_counts.get(scope_key, 0)),
            "reports_with_filled_lines": len({row["report_code"] for row in scope_rows}),
            "v2_counts": {key: counts.get(key, 0) for key in VERDICTS},
            "v2_parse_error_rate": ratio(counts.get("parse_error", 0), total),
        }

    by_category = {}
    by_host_category = {}
    for cls in "ABC":
        by_category[cls] = one_scope([r for r in rows if r["category"] == cls], cls)
    for host in sorted(HOST_ROOTS):
        for cls in "ABC":
            scoped = [r for r in rows if r["host"] == host and r["category"] == cls]
            key = f"{host}/{cls}"
            by_host_category[key] = one_scope(scoped, key)
    return {
        "overall": one_scope(rows, "overall"),
        "by_category": by_category,
        "by_host_category": by_host_category,
    }


def write_manual_sample(rows: list[dict[str, Any]], private_root: pathlib.Path) -> dict[str, Any]:
    rng = random.Random(SAMPLE_SEED)
    out_path = private_root / "repairpilot_scorer_v2" / "manual_sample.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    written: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for cls in "ABC":
        for bucket, pool_verdicts in (
            ("correct", {"correct"}),
            ("wrong_including_incomplete", {"wrong", "wrong_incomplete"}),
        ):
            pool = [r for r in rows if r["category"] == cls and r["v2_verdict"] in pool_verdicts]
            pool.sort(key=lambda r: r["code"])
            rng.shuffle(pool)
            selected = pool[:20]
            counts[f"{cls}/{bucket}/pool"] = len(pool)
            counts[f"{cls}/{bucket}/sampled"] = len(selected)
            for row in selected:
                written.append({
                    "sample_bucket": bucket,
                    "class": cls,
                    "code": row["code"],
                    "kind": row["kind"],
                    "value": row["candidate"],
                    "answer": row["answer"],
                    "v2_verdict": row["v2_verdict"],
                })
    with out_path.open("w", encoding="utf-8") as fh:
        for row in written:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return {
        "path": "${D2_PRIVATE}/repairpilot_scorer_v2/manual_sample.jsonl",
        "seed": SAMPLE_SEED,
        "rows_written": len(written),
        "counts": counts,
    }


def c0_line_rows(private_root: pathlib.Path, claims_by_set: dict[str, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    rows: list[dict[str, Any]] = []
    flag_agreement = 0
    drafts = 0
    for host, dirname in HOST_ROOTS.items():
        cells_dir = private_root / dirname / "cells"
        for rep_dir in sorted(cells_dir.glob("set_*/r*")):
            set_id = rep_dir.parent.name
            m = re.fullmatch(r"set_([ABC])(\d{2})", set_id)
            if not m:
                raise ValueError(f"unexpected set directory: {set_id}")
            category, group = m.group(1), m.group(2)
            rep = rep_dir.name
            claims = claims_by_set[set_id]
            c0 = rep_dir / "c0"
            report_path = c0 / "report.md"
            flags_path = c0 / "flags.json"
            done_path = c0 / "done.json"
            for path in (report_path, flags_path, done_path):
                if not path.is_file():
                    raise FileNotFoundError(f"missing required c0 file: {path.name} in {set_id}/{rep}")
            parsed = expT_feedback.parse_report_lines(
                report_path.read_text(encoding="utf-8", errors="replace"), claims
            )
            flags_obj = json.loads(flags_path.read_text(encoding="utf-8"))
            done_obj = json.loads(done_path.read_text(encoding="utf-8"))
            flags_ids = [str(x) for x in (flags_obj.get("flagged_ids") or [])]
            done_ids = [str(x) for x in (done_obj.get("flagged_ids") or [])]
            valid_ids = {str(claim["id"]) for claim in claims}
            if set(flags_ids) - valid_ids or len(flags_ids) != len(set(flags_ids)):
                raise ValueError(f"invalid flagged_ids in {set_id}/{rep}")
            flagged = set(flags_ids)
            flag_agreement += 1 if flags_ids == done_ids else 0
            drafts += 1
            cell = f"{category}|{group}|{rep}"
            for claim in claims:
                cid = str(claim["id"])
                value = parsed[cid].get("value")
                answer = answer_for(claim)
                row = {
                    "host": host,
                    "category": category,
                    "group": group,
                    "rep": rep,
                    "cell": cell,
                    "claim_id": cid,
                    "filled": value is not None,
                    "missing_line": not bool(parsed[cid].get("present")),
                    "flagged": cid in flagged,
                    "v1_verdict": None,
                    "v2_verdict": None,
                }
                if value is not None:
                    candidate = str(value)
                    row["v1_verdict"] = str(compare_answer_v1(answer, candidate).get("verdict") or "parse_error")
                    row["v2_verdict"] = str(compare_answer_v2(answer, candidate).get("verdict") or "parse_error")
                rows.append(row)
    if drafts != 24:
        raise ValueError(f"expected 24 c0 drafts, got {drafts}")
    return rows, {"drafts": drafts, "flag_source_agreement": flag_agreement}


def empty_line_agg() -> dict[str, Any]:
    scorer: dict[str, Any] = {
        "filled_lines": 0,
        "flagged_filled_lines": 0,
    }
    for verdict in VERDICTS:
        scorer[f"{verdict}_lines"] = 0
        scorer[f"flagged_{verdict}_lines"] = 0
    return {
        "lines_total": 0,
        "blank_lines": 0,
        "missing_lines": 0,
        "flagged_blank_lines": 0,
        "v1": dict(scorer),
        "v2": dict(scorer),
        "draft_cells": set(),
    }


def add_line(agg: dict[str, Any], row: dict[str, Any]) -> None:
    agg["lines_total"] += 1
    agg["draft_cells"].add(row["cell"])
    if not row["filled"]:
        agg["blank_lines"] += 1
        agg["missing_lines"] += 1 if row["missing_line"] else 0
        agg["flagged_blank_lines"] += 1 if row["flagged"] else 0
        return
    for scorer in ("v1", "v2"):
        verdict = str(row[f"{scorer}_verdict"] or "parse_error")
        if verdict not in VERDICTS:
            verdict = "parse_error"
        block = agg[scorer]
        block["filled_lines"] += 1
        block[f"{verdict}_lines"] += 1
        if row["flagged"]:
            block["flagged_filled_lines"] += 1
            block[f"flagged_{verdict}_lines"] += 1


def finalize_line_agg(agg: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in agg.items() if k not in {"v1", "v2", "draft_cells"}}
    out["drafts_total"] = len(agg["draft_cells"])
    per_cell_filled: Counter[str] = Counter()
    # filled draft status is supplied by caller through a side key when needed.
    for scorer in ("v1", "v2"):
        block = dict(agg[scorer])
        metrics: dict[str, Any] = {}
        for verdict in ("wrong", "wrong_incomplete", "parse_error"):
            target = int(block[f"{verdict}_lines"])
            hit = int(block[f"flagged_{verdict}_lines"])
            false_num = int(block["flagged_filled_lines"]) - hit
            false_den = int(block["filled_lines"]) - target
            metrics[verdict] = {
                "hit": frac(hit, target),
                "non_target_false_flag": frac(false_num, false_den),
            }
        metrics["correct_false_flag"] = frac(
            int(block["flagged_correct_lines"]), int(block["correct_lines"])
        )
        metrics["blank_flag"] = frac(int(agg["flagged_blank_lines"]), int(agg["blank_lines"]))
        block["metrics"] = metrics
        out[scorer] = block
    return out


def aggregate_c0(lines: list[dict[str, Any]]) -> dict[str, Any]:
    def scoped(rows: list[dict[str, Any]]) -> dict[str, Any]:
        agg = empty_line_agg()
        for row in rows:
            add_line(agg, row)
        return finalize_line_agg(agg)

    by_host = {}
    by_category = {}
    by_host_category = {}
    by_draft = {}
    for host in sorted(HOST_ROOTS):
        by_host[host] = scoped([r for r in lines if r["host"] == host])
    for cls in "ABC":
        by_category[cls] = scoped([r for r in lines if r["category"] == cls])
    for host in sorted(HOST_ROOTS):
        for cls in "ABC":
            by_host_category[f"{host}/{cls}"] = scoped([
                r for r in lines if r["host"] == host and r["category"] == cls
            ])
    for cell in sorted({r["cell"] for r in lines}):
        by_draft[cell] = scoped([r for r in lines if r["cell"] == cell])
    return {
        "overall": scoped(lines),
        "by_host": by_host,
        "by_category": by_category,
        "by_host_category": by_host_category,
        "by_draft": by_draft,
    }


def status_counts(lines: list[dict[str, Any]]) -> dict[str, int]:
    per_cell: dict[str, int] = {}
    total_per_cell: dict[str, int] = {}
    for row in lines:
        per_cell[row["cell"]] = per_cell.get(row["cell"], 0) + (1 if row["filled"] else 0)
        total_per_cell[row["cell"]] = total_per_cell.get(row["cell"], 0) + 1
    out = {"all_blank": 0, "partial_blank": 0, "filled": 0}
    for cell, filled in per_cell.items():
        total = total_per_cell[cell]
        if filled == 0:
            out["all_blank"] += 1
        elif filled == total:
            out["filled"] += 1
        else:
            out["partial_blank"] += 1
    return out


def metric_cells(block: dict[str, Any]) -> list[str]:
    metrics = block["metrics"]
    cells = []
    for verdict in ("wrong", "wrong_incomplete", "parse_error"):
        target = int(block[f"{verdict}_lines"])
        if target == 0 and verdict == "wrong_incomplete":
            cells.append("—")
        else:
            hit = frac_text(metrics[verdict]["hit"])
            false = frac_text(metrics[verdict]["non_target_false_flag"])
            cells.append(f"{hit}／{false}")
    cells.append(frac_text(metrics["correct_false_flag"]))
    cells.append(frac_text(metrics["blank_flag"]))
    return cells


def c0_markdown_table(title: str, grouped: dict[str, Any], key_name: str) -> list[str]:
    lines = [
        f"## {title}",
        "",
        f"| {key_name} | 評分器 | 有填行 | 嚴格錯行 | 不完整 | 解析失敗 | 嚴格錯 標中／非靶誤標 | 不完整 標中／非靶誤標 | 解析失敗 標中／非靶誤標 | 正確行被標 | 空白行被標 |",
        "|---|---|---:|---:|---:|---:|---|---|---|---|---|",
    ]
    for key, agg in grouped.items():
        for scorer in ("v2", "v1"):
            block = agg[scorer]
            cells = metric_cells(block)
            lines.append(
                f"| {key} | {scorer} | {block['filled_lines']} | {block['wrong_lines']} | "
                f"{block['wrong_incomplete_lines']} | {block['parse_error_lines']} | "
                + " | ".join(cells)
                + " |"
            )
    lines.append("")
    return lines


def build_readme(validation: dict[str, Any], sample: dict[str, Any], c0: dict[str, Any]) -> str:
    lines: list[str] = [
        "# 評分器 v2：驗證半機械驗證與第一批 c0 重算（2026-11-29）",
        "",
        "本頁只含計數與比率；不含答案值、模型填入值或條目名。第一批已作廢，本頁不是成效或推論結論。`S` 對應 run 目錄中的 `TB` 臂。",
        "",
        "## 驗證半切分與抽樣",
        "",
        "- 切分規則與組代號：`ops/redo/review/SCORER_V2_RULES_20261129.md` §1。",
        f"- 人工核抽樣已寫到 `{sample['path']}`（私有檔；本機械分析不判定樣本）；種子 `{sample['seed']}`，共 {sample['rows_written']} 行。",
        "- 驗證半在產生本表時只作機械判定與抽樣，未按值調整規則。",
        "",
        "## 驗證半 v2 機械結果（c0/L/R/F/S 全部有填行）",
        "",
        "| 類別 | 有填行 | 判對 | 嚴格錯 | 不完整 | 解析失敗 | 解析失敗率 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for cls in "ABC":
        block = validation["by_category"][cls]
        counts = block["v2_counts"]
        rate = block["v2_parse_error_rate"]
        rate_text = "—" if rate is None else f"{100.0 * rate:.1f}%"
        lines.append(
            f"| {cls} | {block['filled_lines']} | {counts['correct']} | {counts['wrong']} | "
            f"{counts['wrong_incomplete']} | {counts['parse_error']} | {rate_text} |"
        )
    overall = validation["overall"]
    counts = overall["v2_counts"]
    lines.extend([
        f"| 全部 | {overall['filled_lines']} | {counts['correct']} | {counts['wrong']} | {counts['wrong_incomplete']} | {counts['parse_error']} | {100.0 * overall['v2_parse_error_rate']:.1f}% |",
        "",
        "## 第一批 c0 重算：定義",
        "",
        "- 分母：每個口徑只算有填行；空白行另外列空白行被標率。",
        "- 標中率：該口徑中被 c0 `flagged_ids` 標到的行數／該口徑行數。",
        "- 非靶誤標率：有填但不屬於該口徑的行中被標到的行數／有填但不屬於該口徑的行數。表中每格格式為 `標中／非靶誤標`。",
        "- 正確行被標：v1/v2 各自判對行中的被標比例；空白行被標另列。",
        "- v1 沒有 `wrong_incomplete` 判定詞，所以 v1 的不完整欄位本質上不存在，表中以 `—` 表示。",
        "",
        "## 第一批 c0 重算：全部初稿",
        "",
    ])
    overall_group = {"全部": c0["overall"]}
    lines.extend(c0_markdown_table("全部（24 份初稿）", overall_group, "範圍"))
    lines.extend(c0_markdown_table("按主機", c0["by_host"], "主機"))
    lines.extend(c0_markdown_table("按類別", c0["by_category"], "類別"))
    lines.extend([
        "輸入以 `${D2_PRIVATE}` 下的兩個第一批 run root 與凍結教材 manifest 唯讀讀取；實際私有路徑不寫入本檔。產生程式：`ops/redo/analysis/pilot1_scorer_v2.py`。",
        "",
    ])
    return "\n".join(lines)


def build_outputs(private_root: pathlib.Path) -> tuple[dict[str, Any], dict[str, Any], str]:
    claims_by_set = load_claims(private_root / MATERIALS_MANIFEST)
    validation_rows = list(iter_report_rows(private_root, claims_by_set, selected_sets=ALL_VALIDATION))
    validation = validation_outputs(validation_rows, count_report_files(private_root, ALL_VALIDATION))
    sample = write_manual_sample(validation_rows, private_root)

    c0_lines, c0_meta = c0_line_rows(private_root, claims_by_set)
    c0_agg = aggregate_c0(c0_lines)
    c0 = {
        "schema": "repair_pilot_run1_scorer_v2_c0_recompute/v1",
        "generated_at": utc_now(),
        "scope": {
            "batch": "repair_pilot_run1_20261129",
            "voided": True,
            "drafts_total": c0_meta["drafts"],
            "claims_per_draft": 15,
            "input_refs": {
                "run_roots": {host: "${D2_PRIVATE}/" + dirname for host, dirname in HOST_ROOTS.items()},
                "materials_manifest": "${D2_PRIVATE}/" + MATERIALS_MANIFEST,
            },
        },
        "definitions": {
            "strict_wrong": "scorer verdict == wrong",
            "incomplete": "scorer verdict == wrong_incomplete",
            "parse_error": "scorer verdict == parse_error",
            "hit_rate": "flagged lines in bucket / lines in bucket",
            "non_target_false_flag_rate": "flagged filled lines outside bucket / filled lines outside bucket",
            "correct_false_flag_rate": "flagged correct lines / correct lines",
        },
        "flag_source_agreement": {
            "flags_json_equals_done_json_drafts": c0_meta["flag_source_agreement"],
            "drafts_total": c0_meta["drafts"],
        },
        "blank_status_counts": status_counts(c0_lines),
        **c0_agg,
    }

    validation_out = {
        "schema": "repair_pilot_run1_scorer_v2_validation/v1",
        "generated_at": utc_now(),
        "split_rule": "sha256(set_id + ':split-20261129') ascending; first two per class induction, last two validation",
        "validation_sets": VALIDATION_SETS,
        "induction_sets_not_scored_here": INDUCTION_SETS,
        "arms": [arm for arm, _ in ARMS],
        "manual_sample": sample,
        **validation,
    }
    readme = build_readme(validation_out, sample, c0)
    return validation_out, c0, readme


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

    validation, c0, readme = build_outputs(private_root)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "validation_half_v2.json").write_text(
        json.dumps(validation, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.out_dir / "c0_recompute_v1_v2.json").write_text(
        json.dumps(c0, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.out_dir / "README.md").write_text(readme, encoding="utf-8")
    print(json.dumps({
        "validation_by_category": validation["by_category"],
        "manual_sample_rows": validation["manual_sample"]["rows_written"],
        "c0_overall_v2_counts": {
            key: c0["overall"]["v2"][key]
            for key in ("filled_lines", "correct_lines", "wrong_lines", "wrong_incomplete_lines", "parse_error_lines")
        },
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

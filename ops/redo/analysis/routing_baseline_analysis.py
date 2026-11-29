#!/usr/bin/env python3
"""三模型單跑基線＋兩階段離線批次升級的事前寫死分析（草稿，未凍結）。

對應預註冊：``decisions/prereg/PREREG_DRAFT_20261130_ROUTING_BASELINE.md``。

本程式只讀執行完的 run root（每個模型 × 每台主機一個），不呼叫任何模型、
不輸出答案值、條目名、主機名以外的部署資訊（主機只以 1003／1004 代號出現）。

輸入（每個 root 名稱必須是 ``routebase_<m09|m12|m27>_<1003|1004>``）：

* ``<root>/cells/<set>/r<1|2>/c0/done.json``、``c0/report.md``、
  ``c0/run/sessions/*.jsonl``（原樣初稿，A 臂等同 c0、不做修復回合）
* ``<root>/cells/<set>/r<1|2>/A/cell.json``、``A/done.json``
* ``--switch-timing``：換模型量測 JSON（見 ``load_switch_timing``）

主指標：每組兩份初稿中整份全對的份數 x ∈ {0,1,2}（評分器 v2.1）。
分析單位是組。統計常數與重抽／置換串流沿用
``ops/redo/analysis/formal_analysis.py``（bootstrap 2,000 次 seed 20261129；
符號翻轉置換 10,000 次 seed 20261130；加一校正）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "ops" / "d2") not in sys.path:
    sys.path.insert(0, str(REPO / "ops" / "d2"))

import expT_feedback as FB  # noqa: E402
from ops.redo.analysis import formal_analysis as FA  # noqa: E402

SCHEMA = "vacant.routing_baseline.analysis.v1"
PRIMARY_SCORER = "v2.1"
SENSITIVITY_SCORER = "v2"
REPS = (1, 2)
MODEL_TAGS = ("m09", "m12", "m27")
HOSTS = ("1003", "1004")
PRIMARY_PAIR = ("m09", "m27")
SECONDARY_PAIRS = (("m09", "m12"), ("m12", "m27"))
ROOT_RE = re.compile(r"^routebase_(m09|m12|m27)_(1003|1004)$")
CONTEXT_ERROR = "Context size has been exceeded"
UNCAUGHT_ERROR_RE = re.compile(r"\bERROR\b")
LINE_STATES = ("correct", "wrong", "wrong_incomplete", "parse_error", "blank")
FDET_REASONS = ("blank_line", "timeout", "context_exhausted", "structure_check_failed", "parse_error")

MIN_VALID_GROUPS = 40
DIFF_LOWER_MIN = -0.1
RATIO_POINT_MAX = 0.80
RATIO_UPPER_MAX = 0.90
LARGE_SMALL_POINT_MIN = 0.2
LARGE_SMALL_P_MAX = 0.05
DIRECT_RATIO_LOWER_MIN = 0.85
DIRECT_DIFF_UPPER_MAX = -0.1

DECISION_CONFIRM = "兩階段批次值得做確認批"
DECISION_DIRECT = "直接用較大模型"
DECISION_UNDECIDED = "未定"
DECISION_VOID = "作廢（harness 錯誤）"


def ratio(num: int, den: int) -> dict[str, Any]:
    """比率一律附分子分母；分母 0 時值為 None（無法計算），不補 0。"""
    return {"numerator": int(num), "denominator": int(den), "value": (num / den) if den else None}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --------------------------------------------------------------------------- 每格量測


def session_stats(lines: Iterable[str]) -> dict[str, Any]:
    """單一 session JSONL 的停止原因、輪數、截尾、上下文耗盡與模型／工具時間。

    模型時間＝每則 assistant 訊息時間戳減去前一則 user／toolResult 訊息時間戳之和；
    工具時間＝每則 toolResult 訊息時間戳減去前一則 assistant 訊息時間戳之和。
    時間戳缺或不可解析時兩者皆為 None（無法計算），不補 0。
    """
    turns = 0
    truncation = 0
    context_lines = 0
    malformed = 0
    stop_reason: str | None = None
    model_s = 0.0
    tool_s = 0.0
    timing_ok = True
    prev_role: str | None = None
    prev_ts: float | None = None
    for line in lines:
        if CONTEXT_ERROR in line:
            context_lines += 1
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            malformed += 1
            continue
        if not isinstance(obj, dict) or obj.get("type") != "message":
            continue
        msg = obj.get("message")
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        ts = _parse_ts(obj.get("timestamp"))
        if ts is None:
            timing_ok = False
        if role == "assistant":
            turns += 1
            stop_reason = str(msg.get("stopReason")) if msg.get("stopReason") is not None else None
            if prev_role in ("user", "toolResult") and prev_ts is not None and ts is not None:
                model_s += max(0.0, ts - prev_ts)
        elif role == "toolResult":
            details = msg.get("details") if isinstance(msg.get("details"), dict) else {}
            trunc = details.get("truncation") if isinstance(details.get("truncation"), dict) else {}
            if trunc.get("truncatedBy") == "bytes":
                truncation += 1
            if prev_role == "assistant" and prev_ts is not None and ts is not None:
                tool_s += max(0.0, ts - prev_ts)
        if role in ("user", "assistant", "toolResult"):
            prev_role, prev_ts = role, ts
    return {
        "turns": turns,
        "stop_reason": stop_reason,
        "truncation_events_bytes": truncation,
        "context_exhausted": context_lines > 0,
        "context_error_lines": context_lines,
        "malformed_lines": malformed,
        "model_s": round(model_s, 3) if timing_ok else None,
        "tool_s": round(tool_s, 3) if timing_ok else None,
    }


def _parse_ts(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) / 1000.0 if value > 1e11 else float(value)
    if isinstance(value, str) and value:
        from datetime import datetime

        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def structure_failures(rows: Mapping[str, Mapping[str, Any]], claims: Sequence[Mapping[str, Any]]) -> list[str]:
    """不看答案的結構檢查（``expT_feedback.check_claim_structure``，即既有 D2）。"""
    failed = []
    for claim in claims:
        cid = str(claim["id"])
        row = rows[cid]
        if row["filled"] and FB.check_claim_structure(claim, row.get("_value")):
            failed.append(cid)
    return failed


def fdet_reasons(cell: Mapping[str, Any]) -> list[str]:
    """F_det：事前寫死的五條，任一成立即觸發；只用不含答案的欄位。"""
    reasons = []
    if cell["line_counts"]["blank"] > 0:
        reasons.append("blank_line")
    if cell["timeout"]:
        reasons.append("timeout")
    if cell["context_exhausted"]:
        reasons.append("context_exhausted")
    if cell["structure_failed_lines"] > 0:
        reasons.append("structure_check_failed")
    if cell["line_counts"]["parse_error"] > 0:
        reasons.append("parse_error")
    return reasons


def build_cell(
    *,
    c0_done: Mapping[str, Any],
    a_cell: Mapping[str, Any],
    a_done: Mapping[str, Any],
    report_text: str,
    claims: Sequence[Mapping[str, Any]],
    session: Mapping[str, Any] | None,
    session_files: int,
) -> dict[str, Any]:
    """由一格的原始文件組出量測欄位。缺的量寫 None（無法計算），不補 0。"""
    infra = bool(c0_done.get("infra_void") or a_cell.get("infra_void") or a_done.get("infra_void"))
    primary = FA.score_report_text(report_text, claims, PRIMARY_SCORER)
    sens = FA.score_report_text(report_text, claims, SENSITIVITY_SCORER)
    usage = c0_done.get("usage") if isinstance(c0_done.get("usage"), dict) else None
    wall = c0_done.get("wall_s")
    sess = dict(session) if session is not None and session_files == 1 else None
    cell: dict[str, Any] = {
        "infra_void": infra,
        "full_correct": bool(primary["full_correct"]),
        "full_correct_v2": bool(sens["full_correct"]),
        "line_counts": dict(primary["counts"]),
        "missing_lines": int(primary["missing_lines"]),
        "lines_total": int(primary["lines_total"]),
        "structure_failed_lines": len(structure_failures(primary["rows"], claims)),
        "timeout": str(c0_done.get("rc")) == "timeout",
        "rc": c0_done.get("rc"),
        "stop_reason": a_cell.get("stop_reason"),
        "session_stop_reason": sess["stop_reason"] if sess else None,
        "rounds_run": a_cell.get("rounds_run"),
        "turns": sess["turns"] if sess else None,
        "context_exhausted": bool(sess["context_exhausted"]) if sess else False,
        "context_field_present": sess is not None,
        "truncation_events_bytes": sess["truncation_events_bytes"] if sess else None,
        "session_jsonl_files": session_files,
        "input_tokens": _int_or_none(usage, "input"),
        "output_tokens": _int_or_none(usage, "output"),
        "total_tokens": FB.usage_total_tokens(usage) if usage else None,
        "wall_s": float(wall) if isinstance(wall, (int, float)) and not isinstance(wall, bool) else None,
        "model_s": sess["model_s"] if sess else None,
        "tool_s": sess["tool_s"] if sess else None,
        "model_id": c0_done.get("model"),
    }
    cell["fdet_reasons"] = fdet_reasons(cell)
    cell["fdet"] = bool(cell["fdet_reasons"])
    return cell


def _int_or_none(obj: Mapping[str, Any] | None, key: str) -> int | None:
    if not obj:
        return None
    val = obj.get(key)
    return int(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None


# --------------------------------------------------------------------------- 讀檔


def _read_json(path: Path, label: str, errors: list[str]) -> dict[str, Any]:
    if not path.is_file():
        errors.append(f"missing_{label}")
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        errors.append(f"malformed_{label}")
        return {}
    if not isinstance(obj, dict):
        errors.append(f"nonobject_{label}")
        return {}
    return obj


def load_cell_dir(rep_dir: Path, claims: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    c0 = rep_dir / "c0"
    c0_done = _read_json(c0 / "done.json", "c0_done_json", errors)
    a_cell = _read_json(rep_dir / "A" / "cell.json", "A_cell_json", errors)
    a_done = _read_json(rep_dir / "A" / "done.json", "A_done_json", errors)
    infra = bool(c0_done.get("infra_void") or a_cell.get("infra_void") or a_done.get("infra_void"))
    report = c0 / "report.md"
    if not report.is_file() and not infra and not errors:
        errors.append("missing_c0_report_md")
    if not infra and not errors and not isinstance(c0_done.get("wall_s"), (int, float)):
        errors.append("missing_c0_wall_s")
    text = report.read_text(encoding="utf-8", errors="replace") if report.is_file() else ""
    files = sorted((c0 / "run" / "sessions").glob("*.jsonl")) if (c0 / "run" / "sessions").is_dir() else []
    session = None
    if len(files) == 1:
        session = session_stats(files[0].read_text(encoding="utf-8", errors="replace").splitlines())
    cell = build_cell(
        c0_done=c0_done, a_cell=a_cell, a_done=a_done, report_text=text,
        claims=claims, session=session, session_files=len(files),
    )
    return cell, errors


def scan_roots(roots: Sequence[Path], sets: Sequence[str], claims_by_set: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    """harness 錯誤一律 fail-closed：缺格、重複格、同組跨主機、root 名稱不符、runner.log 有 ERROR。"""
    errors: list[str] = []
    located: dict[tuple[str, str, int], tuple[str, Path]] = {}
    seen_roots: set[tuple[str, str]] = set()
    model_ids: dict[str, set[str]] = {t: set() for t in MODEL_TAGS}
    for root in roots:
        root = Path(root)
        m = ROOT_RE.fullmatch(root.name)
        if not m:
            errors.append("root_name_shape_error")
            continue
        tag, host = m.group(1), m.group(2)
        if (tag, host) in seen_roots:
            errors.append("duplicate_root")
            continue
        seen_roots.add((tag, host))
        if not (root / "cells").is_dir():
            errors.append("missing_cells_directory")
            continue
        log = root / "runner.log"
        if log.is_file() and UNCAUGHT_ERROR_RE.search(log.read_text(encoding="utf-8", errors="replace")):
            errors.append("uncaught_harness_exception_in_runner_log")
        for rep_dir in sorted((root / "cells").glob("*/r*")):
            rm = re.fullmatch(r"r(\d+)", rep_dir.name)
            if not rm or not rep_dir.is_dir():
                continue
            set_id, rep = rep_dir.parent.name, int(rm.group(1))
            if set_id not in claims_by_set or rep not in REPS:
                errors.append("unexpected_cell")
                continue
            key = (tag, set_id, rep)
            if key in located:
                errors.append("duplicate_cell_across_roots")
                continue
            located[key] = (host, rep_dir)
    cells: dict[tuple[str, str, int], dict[str, Any]] = {}
    group_host: dict[str, str] = {}
    for set_id in sets:
        for tag in MODEL_TAGS:
            for rep in REPS:
                key = (tag, set_id, rep)
                if key not in located:
                    errors.append("missing_assigned_cell")
                    continue
                host, rep_dir = located[key]
                if group_host.setdefault(set_id, host) != host:
                    errors.append("group_split_across_hosts")
                cell, cell_errors = load_cell_dir(rep_dir, claims_by_set[set_id])
                errors.extend(cell_errors)
                cell["host"] = host
                if cell.get("model_id"):
                    model_ids[tag].add(str(cell["model_id"]))
                cells[key] = cell
    for tag, ids in model_ids.items():
        if len(ids) > 1:
            errors.append(f"model_id_inconsistent_{tag}")
    return {"cells": cells, "group_host": group_host, "harness_errors": sorted(errors),
            "error_counts": dict(sorted(Counter(errors).items()))}


def load_switch_timing(obj: Mapping[str, Any]) -> dict[tuple[str, str], float]:
    """換模型量測：``{"switches": [{"host": "1003", "to_model": "m12", "unload_s": .., "load_s": ..,
    "first_long_request_s": ..}, ...]}``。S＝三項之和。任一項為 null 視為該筆缺（走「S 缺→未定」）；非數值、負值、未知主機或重複就丟 ValueError。"""
    out: dict[tuple[str, str], float] = {}
    seen: set[tuple[str, str]] = set()
    for item in obj.get("switches") or []:
        host, to = str(item.get("host")), str(item.get("to_model"))
        if host not in HOSTS or to not in ("m12", "m27"):
            raise ValueError("switch timing has unknown host or to_model")
        if (host, to) in seen:
            raise ValueError("duplicate switch timing")
        seen.add((host, to))
        parts = [item.get(k) for k in ("unload_s", "load_s", "first_long_request_s")]
        if not all(p is None or (isinstance(p, (int, float)) and not isinstance(p, bool) and p >= 0) for p in parts):
            raise ValueError("switch timing component invalid")
        if any(p is None for p in parts):
            continue  # 量測缺項＝該切換的 S 缺：analyze 判「未定」，不補值
        out[(host, to)] = float(sum(parts))
    return out


# --------------------------------------------------------------------------- 組與衍生量


def valid_groups(cells: Mapping[tuple[str, str, int], Mapping[str, Any]], sets: Sequence[str], tags: Sequence[str]) -> tuple[list[str], dict[str, list[str]]]:
    """有效組＝相關模型的 2 份初稿全部存在且非 infra void。作廢格不補 0、不插補。"""
    valid, excluded = [], {}
    for set_id in sets:
        reasons = []
        for tag in tags:
            for rep in REPS:
                c = cells.get((tag, set_id, rep))
                if c is None:
                    reasons.append(f"{tag}_r{rep}_missing")
                elif c["infra_void"]:
                    reasons.append(f"{tag}_r{rep}_infra_void")
                elif c.get("wall_s") is None:
                    reasons.append(f"{tag}_r{rep}_wall_missing")
        if reasons:
            excluded[set_id] = reasons
        else:
            valid.append(set_id)
    return valid, excluded


def model_summary(cells: Mapping[tuple[str, str, int], Mapping[str, Any]], tag: str, groups: Sequence[str]) -> dict[str, Any]:
    drafts = [cells[(tag, g, r)] for g in groups for r in REPS]
    n = len(drafts)
    line_counts: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    stop: Counter[str] = Counter()
    for d in drafts:
        line_counts.update(d["line_counts"])
        reasons.update(d["fdet_reasons"])
        stop[str(d.get("stop_reason"))] += 1
    lines_total = sum(d["lines_total"] for d in drafts)

    def total(key: str) -> dict[str, Any]:
        vals = [d.get(key) for d in drafts]
        known = [float(v) for v in vals if v is not None]
        return {"sum": round(sum(known), 3) if known else None, "known_drafts": len(known), "drafts": n}

    return {
        "drafts": n,
        "full_correct": ratio(sum(d["full_correct"] for d in drafts), n),
        "failure_rate": ratio(sum(not d["full_correct"] for d in drafts), n),
        "full_correct_v2_sensitivity": ratio(sum(d["full_correct_v2"] for d in drafts), n),
        "fdet": ratio(sum(d["fdet"] for d in drafts), n),
        "fdet_reason_counts": {k: ratio(reasons.get(k, 0), n) for k in FDET_REASONS},
        "line_states": {k: ratio(line_counts.get(k, 0), lines_total) for k in LINE_STATES},
        "missing_lines": ratio(sum(d["missing_lines"] for d in drafts), lines_total),
        "stop_reason_counts": dict(sorted(stop.items())),
        "context_exhausted": ratio(sum(d["context_exhausted"] for d in drafts), n),
        "context_field_present": ratio(sum(d["context_field_present"] for d in drafts), n),
        "truncation_events_bytes": total("truncation_events_bytes"),
        "turns": total("turns"),
        "input_tokens": total("input_tokens"),
        "output_tokens": total("output_tokens"),
        "wall_s": total("wall_s"),
        "model_s": total("model_s"),
        "tool_s": total("tool_s"),
    }


def pair_rows(cells: Mapping[tuple[str, str, int], Mapping[str, Any]], groups: Sequence[str], small: str, large: str, group_host: Mapping[str, str]) -> list[dict[str, Any]]:
    """每組的兩階段反事實：小模型觸發 F_det 的初稿改用同組同 rep 的大模型結果。"""
    rows = []
    for g in groups:
        x_s = x_b = x_two = esc = 0
        w_s = w_b = w_two = 0.0
        cond_n = cond_hit = false_pass = untriggered = 0
        for r in REPS:
            s, b = cells[(small, g, r)], cells[(large, g, r)]
            x_s += int(s["full_correct"])
            x_b += int(b["full_correct"])
            w_s += float(s["wall_s"])
            w_b += float(b["wall_s"])
            if s["fdet"]:
                esc += 1
                cond_n += 1
                cond_hit += int(b["full_correct"])
                x_two += int(b["full_correct"])
                w_two += float(s["wall_s"]) + float(b["wall_s"])
            else:
                untriggered += 1
                x_two += int(s["full_correct"])
                w_two += float(s["wall_s"])
                if not s["full_correct"] and b["full_correct"]:
                    false_pass += 1
        rows.append({
            "group": g, "host": group_host.get(g), "x_small": x_s, "x_large": x_b, "x_two_stage": x_two,
            "escalated": esc, "wall_small": w_s, "wall_large": w_b, "wall_two_stage": w_two,
            "cond_n": cond_n, "cond_large_full": cond_hit, "false_pass": false_pass, "untriggered": untriggered,
        })
    return rows


def _switch_cost(rows: Sequence[Mapping[str, Any]], switch_s: Mapping[str, float]) -> float:
    """每台主機只要有任一份升級，就加一次該主機換到大模型的實測 S。"""
    hosts = {row["host"] for row in rows if row["escalated"] > 0}
    return float(sum(switch_s[h] for h in sorted(hosts)))


def wall_ratio(rows: Sequence[Mapping[str, Any]], switch_s: Mapping[str, float]) -> float | None:
    den = sum(r["wall_large"] for r in rows)
    if den <= 0:
        return None
    return (sum(r["wall_two_stage"] for r in rows) + _switch_cost(rows, switch_s)) / den


def wall_ratio_ci(rows: Sequence[Mapping[str, Any]], switch_s: Mapping[str, float]) -> dict[str, Any]:
    reps = []
    for idx in FA.bootstrap_indices(len(rows)):
        val = wall_ratio([rows[i] for i in idx], switch_s)
        if val is None:
            return {"lower": None, "upper": None, "note": "無法計算：重抽樣本中大模型牆鐘總和為 0"}
        reps.append(val)
    reps.sort()
    return {"replicates": FA.BOOTSTRAP_REPLICATES, "seed": FA.BOOTSTRAP_SEED,
            "method": "group-level percentile bootstrap of ratio of sums (two-stage + switch S) / direct-large",
            "lower": FA._percentile(reps, 0.025), "upper": FA._percentile(reps, 0.975)}


def break_even(rows: Sequence[Mapping[str, Any]], switch_s: Mapping[str, float], target: float = 1.0) -> dict[str, Any]:
    """e*：兩階段牆鐘／直接大模型牆鐘＝target 時的升級率。
    假設升級份的大模型牆鐘等於大模型每份平均牆鐘；S 以兩台都換模型計。"""
    d = 2 * len(rows)
    w_s = sum(r["wall_small"] for r in rows) / d if d else 0.0
    w_b = sum(r["wall_large"] for r in rows) / d if d else 0.0
    if w_b <= 0:
        return {"value": None, "note": "無法計算：大模型每份平均牆鐘為 0 或無資料"}
    s_total = float(sum(switch_s.values()))
    val = target - w_s / w_b - s_total / (d * w_b)
    return {"value": val, "target_ratio": target, "mean_wall_small_per_draft": w_s,
            "mean_wall_large_per_draft": w_b, "switch_s_total": s_total, "drafts": d,
            "note": "e*≤0 表示任何升級率下兩階段都不比直接大模型省牆鐘" if val <= 0 else ""}


def pair_stats(rows: Sequence[Mapping[str, Any]], switch_s: Mapping[str, float]) -> dict[str, Any]:
    n = len(rows)
    d = 2 * n
    if n == 0:
        return {"groups": 0, "note": "無法計算：沒有有效組"}
    diff_two = [r["x_two_stage"] - r["x_large"] for r in rows]
    diff_ls = [r["x_large"] - r["x_small"] for r in rows]
    return {
        "groups": n,
        "escalation_rate_e": ratio(sum(r["escalated"] for r in rows), d),
        "p_large_full_given_small_fdet": ratio(sum(r["cond_large_full"] for r in rows), sum(r["cond_n"] for r in rows)),
        "false_pass_over_all_drafts": ratio(sum(r["false_pass"] for r in rows), d),
        "false_pass_over_untriggered_drafts": ratio(sum(r["false_pass"] for r in rows), sum(r["untriggered"] for r in rows)),
        "expected_full_correct_two_stage": ratio(sum(r["x_two_stage"] for r in rows), d),
        "expected_full_correct_direct_large": ratio(sum(r["x_large"] for r in rows), d),
        "expected_full_correct_small": ratio(sum(r["x_small"] for r in rows), d),
        "two_stage_minus_large_per_group": {"mean": FA.mean(diff_two), "ci95": FA.bootstrap_mean_ci(diff_two)},
        "large_minus_small_per_group": {"mean": FA.mean(diff_ls), "ci95": FA.bootstrap_mean_ci(diff_ls),
                                        "permutation": FA.sign_flip_pvalue(diff_ls)},
        "wall_s": {"two_stage_sum": sum(r["wall_two_stage"] for r in rows), "switch_cost_s": _switch_cost(rows, switch_s),
                   "direct_large_sum": sum(r["wall_large"] for r in rows), "small_sum": sum(r["wall_small"] for r in rows)},
        "wall_ratio": {"point": wall_ratio(rows, switch_s), "ci95": wall_ratio_ci(rows, switch_s)},
        "break_even_e_star": break_even(rows, switch_s, 1.0),
        "e_at_ratio_0_80": break_even(rows, switch_s, RATIO_POINT_MAX),
    }


# --------------------------------------------------------------------------- 判讀


def decide(stats: Mapping[str, Any] | None, n_valid: int, *, harness_errors: Sequence[str] = (), switch_missing: bool = False) -> dict[str, Any]:
    """事前寫死的三選一。兩條判準同時成立（僅病態重抽才可能）時判「未定」並記原因。"""
    if harness_errors:
        return {"decision": DECISION_VOID, "reasons": sorted(set(harness_errors)), "checks": {}}
    if n_valid < MIN_VALID_GROUPS:
        return {"decision": DECISION_UNDECIDED, "reasons": [f"有效組數 {n_valid} 少於 {MIN_VALID_GROUPS}"], "checks": {}}
    if switch_missing or stats is None:
        return {"decision": DECISION_UNDECIDED, "reasons": ["換模型時間 S 缺：牆鐘比無法計算"], "checks": {}}
    dt = stats["two_stage_minus_large_per_group"]
    ls = stats["large_minus_small_per_group"]
    wr = stats["wall_ratio"]
    vals = [dt["ci95"]["lower"], dt["ci95"]["upper"], wr["point"], wr["ci95"]["lower"], wr["ci95"]["upper"],
            ls["mean"], ls["permutation"]["p"]]
    if any(v is None for v in vals):
        return {"decision": DECISION_UNDECIDED, "reasons": ["必要統計量無法計算"], "checks": {}}
    checks = {
        "diff_lower_ge_-0.1": dt["ci95"]["lower"] >= DIFF_LOWER_MIN,
        "ratio_point_le_0.80": wr["point"] <= RATIO_POINT_MAX,
        "ratio_upper_lt_0.90": wr["ci95"]["upper"] < RATIO_UPPER_MAX,
        "large_minus_small_point_ge_0.2": ls["mean"] >= LARGE_SMALL_POINT_MIN,
        "large_minus_small_p_lt_0.05": ls["permutation"]["p"] < LARGE_SMALL_P_MAX,
        "ratio_lower_ge_0.85": wr["ci95"]["lower"] >= DIRECT_RATIO_LOWER_MIN,
        "diff_upper_lt_-0.1": dt["ci95"]["upper"] < DIRECT_DIFF_UPPER_MAX,
    }
    confirm = all(checks[k] for k in ("diff_lower_ge_-0.1", "ratio_point_le_0.80", "ratio_upper_lt_0.90",
                                      "large_minus_small_point_ge_0.2", "large_minus_small_p_lt_0.05"))
    direct = checks["ratio_lower_ge_0.85"] or checks["diff_upper_lt_-0.1"]
    if confirm and direct:
        return {"decision": DECISION_UNDECIDED, "reasons": ["兩條判準同時成立（判準衝突）"], "checks": checks}
    if confirm:
        return {"decision": DECISION_CONFIRM, "reasons": [], "checks": checks}
    if direct:
        return {"decision": DECISION_DIRECT, "reasons": [], "checks": checks}
    return {"decision": DECISION_UNDECIDED, "reasons": ["未達任一事前判準"], "checks": checks}


def conclusion_sentence(decision: Mapping[str, Any], stats: Mapping[str, Any] | None, n_valid: int, pair: Sequence[str]) -> str:
    small, large = pair
    if decision["decision"] == DECISION_VOID:
        return f"本批有 harness 錯誤（{', '.join(decision['reasons'])}）：{DECISION_VOID}，不做判讀。"
    if not decision["checks"] or stats is None:
        return f"有效組數 {n_valid}；{'；'.join(decision['reasons'])}：{DECISION_UNDECIDED}。"
    dt, ls, wr = stats["two_stage_minus_large_per_group"], stats["large_minus_small_per_group"], stats["wall_ratio"]
    e = stats["escalation_rate_e"]
    return (
        f"在本批 N={n_valid} 組、每組 2 份初稿下，兩階段（{small}→{large}，升級 {e['numerator']}/{e['denominator']} 份）"
        f"對直接用 {large} 的每組整份全對差為 {dt['mean']:+.3f}／組（95% 區間 [{dt['ci95']['lower']:+.3f}, {dt['ci95']['upper']:+.3f}]），"
        f"牆鐘比 {wr['point']:.3f}（95% 區間 [{wr['ci95']['lower']:.3f}, {wr['ci95']['upper']:.3f}]），"
        f"{large} 對 {small} 的整份全對差 {ls['mean']:+.3f}／組（置換 p={ls['permutation']['p']:.4f}）："
        f"{decision['decision']}" + (f"（{'；'.join(decision['reasons'])}）" if decision["reasons"] else "") + "。"
    )


def analyze(scanned: Mapping[str, Any], sets: Sequence[str], switch_s: Mapping[tuple[str, str], float] | None) -> dict[str, Any]:
    cells = scanned["cells"]
    errors = list(scanned["harness_errors"])
    all_valid, all_excluded = valid_groups(cells, sets, MODEL_TAGS)
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "primary_scorer": PRIMARY_SCORER,
        "sensitivity_scorer": SENSITIVITY_SCORER,
        "groups_planned": len(sets),
        "harness_errors": errors,
        "error_counts": scanned.get("error_counts", {}),
        "valid_groups_all_models": len(all_valid),
        "excluded_groups": {"count": len(all_excluded), "reasons": dict(sorted(all_excluded.items()))},
        "per_model": {} if errors else {t: model_summary(cells, t, all_valid) for t in MODEL_TAGS},
        "pairs": {},
    }
    for pair in (PRIMARY_PAIR, *SECONDARY_PAIRS):
        small, large = pair
        name = f"{small}->{large}"
        if errors:
            result["pairs"][name] = {"note": "harness 錯誤：不計算"}
            continue
        groups, excluded = valid_groups(cells, sets, pair)
        rows = pair_rows(cells, groups, small, large, scanned["group_host"])
        sw = None
        if switch_s is not None:
            try:
                sw = {h: switch_s[(h, large)] for h in HOSTS}
            except KeyError:
                sw = None
        stats = pair_stats(rows, sw) if (sw is not None and rows) else None
        result["pairs"][name] = {"groups": len(groups), "excluded_groups": len(excluded), "stats": stats,
                                 "note": "" if stats else "無法計算：換模型時間 S 缺或沒有有效組"}
    primary = result["pairs"].get(f"{PRIMARY_PAIR[0]}->{PRIMARY_PAIR[1]}", {})
    n_primary = int(primary.get("groups") or 0)
    dec = decide(primary.get("stats"), n_primary, harness_errors=errors,
                 switch_missing=primary.get("stats") is None)
    result["decision"] = dec
    result["decision_scope"] = "只對事前指定的主比較 m09->m27 判讀；其餘配對只做描述"
    result["conclusion"] = conclusion_sentence(dec, primary.get("stats"), n_primary, PRIMARY_PAIR)
    if len(sets) and len(all_excluded) / len(sets) > 0.10:
        result["conclusion"] += f" 注意：作廢或缺資料的組占 {len(all_excluded)}/{len(sets)}，超過 10%。"
    return result


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--roots", type=Path, nargs="+", required=True)
    ap.add_argument("--switch-timing", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    sets, claims_by_set, _ = FA.load_manifest(args.manifest)
    scanned = scan_roots(args.roots, sets, claims_by_set)
    switch = None
    if args.switch_timing:
        switch = load_switch_timing(json.loads(args.switch_timing.read_text(encoding="utf-8")))
    result = analyze(scanned, sets, switch)
    result["inputs"] = {"manifest_sha256": sha256_file(args.manifest),
                        "analysis_sha256": sha256_file(Path(__file__)),
                        "roots": sorted(Path(r).name for r in args.roots)}
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(result["conclusion"])
    return 0 if not result["harness_errors"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

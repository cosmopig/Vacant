#!/usr/bin/env python3
"""方向 C 寫程式題基線：照 PREREG_20261129 §6–§8 的離線分析。

只讀已取回的 run 目錄；公開輸出只放計數、比例、區間、p 與固定句。
逐格明細由呼叫者指定私有輸出目錄，公開 JSON 只記它的 sha256。
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import importlib.util
import json
import math
import pathlib
import random
import statistics
import sys
from datetime import datetime, timezone
from typing import Any, Callable

BOOTSTRAP_REPLICATES = 2000
BOOTSTRAP_SEED = 20261129
PERMUTATION_REPLICATES = 20000
PERMUTATION_SEED = 20261129
ALPHA = 0.05

REQUIRED_SENTENCES = [
    "27B 的 P 因預算降級未跑",
    "12B 因實測速度超出預算未跑",
]


def canonical_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: pathlib.Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mean(xs: list[float]) -> float | None:
    return statistics.fmean(xs) if xs else None



# ── 統計原語（次數與種子是 §7.2 凍結值） ─────────────────────────────────

def mcnemar_exact(b: int, c: int) -> float:
    """精確雙尾 McNemar：n=b+c、k=min(b,c)、p=min(1, 2*P(X<=k))。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / 2.0 ** n)


def percentile(sorted_values: list[float], q: float) -> float:
    """線性插值百分位；bootstrap 95% 用。"""
    if not sorted_values:
        raise ValueError("percentile of empty sequence")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = (len(sorted_values) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_values[lo])
    frac = pos - lo
    return float(sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac)


_BOOTSTRAP_INDEX_CACHE: dict[int, list[list[int]]] = {}
_PERMUTATION_SIGN_CACHE: dict[int, list[list[int]]] = {}


def bootstrap_indices(n: int) -> list[list[int]]:
    if n <= 0:
        raise ValueError("bootstrap sample size must be positive")
    if n not in _BOOTSTRAP_INDEX_CACHE:
        rng = random.Random(BOOTSTRAP_SEED)
        _BOOTSTRAP_INDEX_CACHE[n] = [[rng.randrange(n) for _ in range(n)] for _ in range(BOOTSTRAP_REPLICATES)]
    return _BOOTSTRAP_INDEX_CACHE[n]


def permutation_signs(n: int) -> list[list[int]]:
    if n <= 0:
        raise ValueError("permutation sample size must be positive")
    if n not in _PERMUTATION_SIGN_CACHE:
        rng = random.Random(PERMUTATION_SEED)
        _PERMUTATION_SIGN_CACHE[n] = [
            [1 if rng.randrange(2) == 0 else -1 for _ in range(n)]
            for _ in range(PERMUTATION_REPLICATES)
        ]
    return _PERMUTATION_SIGN_CACHE[n]


def bootstrap_mean_ci(values: list[float]) -> dict[str, Any]:
    """題層級 paired percentile bootstrap；輸入單位就是輸出單位。"""
    vals = [float(x) for x in values]
    n = len(vals)
    reps = []
    for indices in bootstrap_indices(n):
        reps.append(sum(vals[i] for i in indices) / n)
    reps.sort()
    return {
        "lower": percentile(reps, 0.025),
        "upper": percentile(reps, 0.975),
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": BOOTSTRAP_SEED,
        "method": "task-level paired percentile bootstrap; linear interpolation",
    }


def sign_flip_pvalue(differences: list[float]) -> dict[str, Any]:
    """題內隨機交換兩邊標籤的雙尾 sign-flip；inclusive ties＋Monte Carlo +1。"""
    diffs = [float(x) for x in differences]
    n = len(diffs)
    observed = sum(diffs) / n
    threshold = abs(observed) - 1e-12
    extreme = 0
    for signs in permutation_signs(n):
        stat = sum(s * d for s, d in zip(signs, diffs)) / n
        if abs(stat) >= threshold:
            extreme += 1
    return {
        "p": (extreme + 1) / (PERMUTATION_REPLICATES + 1),
        "replicates": PERMUTATION_REPLICATES,
        "seed": PERMUTATION_SEED,
        "method": "two-sided task-level sign-flip permutation; inclusive ties; Monte Carlo plus-one correction",
    }


def wilson_ci(k: int, n: int) -> dict[str, float]:
    if n <= 0:
        raise ValueError("Wilson denominator must be positive")
    z = 1.959963984540054
    phat = k / n
    den = 1.0 + z * z / n
    center = (phat + z * z / (2 * n)) / den
    half = z * math.sqrt((phat * (1 - phat) + z * z / (4 * n)) / n) / den
    return {"lower": center - half, "upper": center + half, "point": phat}


def rounded(x: float | None, digits: int = 6) -> float | None:
    return None if x is None else round(float(x), digits)



# ── run 目錄與 restart result 讀取 ───────────────────────────────────────

def _is_num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def completed(rec: dict[str, Any]) -> bool:
    return bool(rec.get("present")) and not bool(rec.get("infra_void"))


def missing_record(task: str, rep: int, arm: str) -> dict[str, Any]:
    return {
        "task": task, "rep": rep, "arm": arm, "present": False, "missing": True,
        "infra_void": True, "pass": False, "accepted": False, "accepted_but_wrong": False,
        "grader_kind": None, "agent_wall_s": None, "wall_s": None, "context_overflow": False,
        "n_attempts": 0, "cell_dir": None,
    }


def augment_cell(cell: dict[str, Any], cell_json: pathlib.Path) -> dict[str, Any]:
    out = dict(cell)
    out["present"] = True
    out["missing"] = False
    out["infra_void"] = bool(cell.get("infra_void"))
    out["pass"] = bool(cell.get("pass"))
    out["accepted"] = bool(cell.get("accepted"))
    out["accepted_but_wrong"] = out["accepted"] and not out["pass"]
    out["cell_dir"] = str(cell_json.parent)
    final_errors = []
    for attempt in cell.get("attempts") or []:
        if not isinstance(attempt, dict):
            continue
        usage = attempt.get("usage")
        if isinstance(usage, dict) and usage.get("final_error"):
            final_errors.append(str(usage.get("final_error")))
    out["context_overflow"] = any("context length exceeded" in x.lower() for x in final_errors)
    return out


def load_batch(run_root: pathlib.Path) -> dict[str, Any]:
    run = read_json(run_root / "RUN.json")
    plan = run["plan"]
    tasks = list(plan["tasks"])
    reps = int(plan["reps"])
    arms = list(plan["arms"])
    cells: dict[tuple[str, int, str], dict[str, Any]] = {}
    for path in sorted((run_root / "cells").glob("*/r*/*/cell.json")):
        cell = augment_cell(read_json(path), path)
        key = (str(cell["task"]), int(cell["rep"]), str(cell["arm"]))
        cells[key] = cell
    grid: dict[tuple[str, int, str], dict[str, Any]] = {}
    for task in tasks:
        for rep in range(1, reps + 1):
            for arm in arms:
                grid[(task, rep, arm)] = cells.get((task, rep, arm), missing_record(task, rep, arm))
    extra = sorted(k for k in cells if k not in grid)
    return {
        "run_root": run_root,
        "run": run,
        "plan": plan,
        "plan_sha256": run.get("plan_sha256"),
        "plan_id": plan.get("id"),
        "tasks": tasks,
        "reps": reps,
        "arms": arms,
        "cells": grid,
        "extra_cells": extra,
    }


def restart_info(cell_dir: pathlib.Path) -> dict[str, Any]:
    """§7.1／§6 後端條款共用的 restart result 讀取；不合格一律 UNKNOWN。"""
    matches = sorted(glob.glob(str(cell_dir / "attempt_*" / "logs" / "vacant-work" / "restart-*" / "result.json")))
    base = {
        "status": "unknown", "why": None, "trigger": None, "first_accept": None,
        "first_wall_s": None, "inner_attempts": None, "hit600_n": 0,
        "timed_out_denominator": 0, "result_path": None,
    }
    if len(matches) != 1:
        base["why"] = "restart result 缺失" if not matches else f"restart result 多份（{len(matches)}）"
        return base
    result_path = pathlib.Path(matches[0])
    base["result_path"] = str(result_path)
    try:
        result = read_json(result_path)
    except (OSError, ValueError):
        base["why"] = "restart result JSON 不可解析"
        return base
    attempts = result.get("attempts") if isinstance(result, dict) else None
    if not isinstance(attempts, list) or not attempts:
        base["why"] = "restart result 的 attempts 缺失或為空"
        return base
    nums = [a.get("attempt") if isinstance(a, dict) else None for a in attempts]
    if nums != list(range(1, len(attempts) + 1)):
        base["why"] = f"attempt 編號不是從 1 開始的連續序列：{nums}"
        return base
    first = attempts[0]
    accept = first.get("accept")
    if type(accept) is not bool:
        base["why"] = "第一次內層嘗試的 accept 缺失、null 或不是 JSON 布林"
        return base
    hit = den = 0
    for attempt in attempts:
        timed_out = attempt.get("timed_out") if isinstance(attempt, dict) else None
        if type(timed_out) is bool:
            den += 1
            limit = attempt.get("time_limit_s")
            if timed_out and _is_num(limit) and float(limit) == 600.0:
                hit += 1
    wall = first.get("wall_s")
    base.update({
        "status": "known",
        "trigger": accept is False,
        "first_accept": accept,
        "first_wall_s": float(wall) if _is_num(wall) else None,
        "inner_attempts": len(attempts),
        "hit600_n": hit,
        "timed_out_denominator": den,
    })
    return base


def trigger_map(batch: dict[str, Any]) -> dict[tuple[str, int], dict[str, Any]]:
    out = {}
    for task in batch["tasks"]:
        for rep in range(1, batch["reps"] + 1):
            rec = batch["cells"][(task, rep, "P")]
            if rec["present"]:
                out[(task, rep)] = restart_info(pathlib.Path(rec["cell_dir"]))
            else:
                out[(task, rep)] = {
                    "status": "unknown", "why": "P cell missing", "trigger": None,
                    "first_accept": None, "first_wall_s": None, "inner_attempts": None,
                    "hit600_n": 0, "timed_out_denominator": 0, "result_path": None,
                }
    return out


def p_model_call_summary(run_root: pathlib.Path) -> dict[str, Any]:
    """沿用 ops/redo/analysis/p_model_calls.py 的補算規則；不可得時報 UNKNOWN。"""
    try:
        module_path = pathlib.Path(__file__).resolve().parents[1] / "analysis" / "p_model_calls.py"
        spec = importlib.util.spec_from_file_location("cbase_p_model_calls", module_path)
        if spec is None or spec.loader is None:
            raise ImportError("cannot load p_model_calls.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.summarize(str(run_root), "P")
    except Exception as exc:  # 補算器失敗不能污染主分析
        return {"status": "unknown", "why": f"p_model_calls unavailable: {type(exc).__name__}"}



# ── §6：每個模型各自的 P 對 A ───────────────────────────────────────────

def analysis_one(batch: dict[str, Any], triggers: dict[tuple[str, int], dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """回傳（公開摘要, 私有逐對明細）。這裡只做實際有 P 臂的批次。"""
    tasks, reps = batch["tasks"], batch["reps"]
    rows: list[dict[str, Any]] = []
    missing_pairs = void_pairs = scored_pairs = 0
    both = b = c = neither = 0
    context_pair_count = 0
    sens = {"both": 0, "b": 0, "c": 0, "neither": 0, "pairs": 0}

    for task in tasks:
        for rep in range(1, reps + 1):
            a = batch["cells"][(task, rep, "A")]
            p = batch["cells"][(task, rep, "P")]
            reason = None
            if a["missing"] or p["missing"]:
                missing_pairs += 1
                reason = "missing"
            elif a["infra_void"] or p["infra_void"]:
                void_pairs += 1
                reason = "infra_void"
            else:
                scored_pairs += 1
                if a["pass"] and p["pass"]:
                    both += 1
                elif a["pass"]:
                    b += 1
                elif p["pass"]:
                    c += 1
                else:
                    neither += 1
                if not (a["context_overflow"] or p["context_overflow"]):
                    sens["pairs"] += 1
                    if a["pass"] and p["pass"]:
                        sens["both"] += 1
                    elif a["pass"]:
                        sens["b"] += 1
                    elif p["pass"]:
                        sens["c"] += 1
                    else:
                        sens["neither"] += 1
                else:
                    context_pair_count += 1
            rows.append({
                "task": task, "rep": rep, "excluded_reason": reason,
                "a_pass": a["pass"] if completed(a) else None,
                "p_pass": p["pass"] if completed(p) else None,
                "a_infra_void": a["infra_void"], "p_infra_void": p["infra_void"],
                "a_missing": a["missing"], "p_missing": p["missing"],
                "a_context_overflow": a["context_overflow"], "p_context_overflow": p["context_overflow"],
            })

    def arm_summary(arm: str) -> dict[str, Any]:
        recs = [batch["cells"][(t, r, arm)] for t in tasks for r in range(1, reps + 1)]
        present = [x for x in recs if x["present"]]
        ok = [x for x in present if not x["infra_void"]]
        return {
            "cells_planned": len(recs),
            "cells_present": len(present),
            "cells_scored": len(ok),
            "infra_void": len(present) - len(ok),
            "missing": len(recs) - len(present),
            "pass": sum(1 for x in ok if x["pass"]),
            "pass_rate": rounded(sum(1 for x in ok if x["pass"]) / len(ok)) if ok else None,
            "accepted_but_wrong": sum(1 for x in ok if x["accepted_but_wrong"]),
            "context_overflow_cells": sum(1 for x in ok if x["context_overflow"]),
        }

    a_sum = arm_summary("A")
    p_sum = arm_summary("P")
    grader_kinds = sorted({
        x.get("grader_kind") for x in batch["cells"].values()
        if x["present"] and not x["infra_void"] and x.get("grader_kind")
    })

    restart_rows = list(triggers.values())
    known_restart = [x for x in restart_rows if x["status"] == "known"]
    hit_n = sum(x["hit600_n"] for x in known_restart)
    hit_den = sum(x["timed_out_denominator"] for x in known_restart)
    hit_ratio = hit_n / hit_den if hit_den else None
    inner_attempts = [float(x["inner_attempts"]) for x in known_restart if x["inner_attempts"] is not None]
    calls = p_model_call_summary(batch["run_root"])

    p_exact = mcnemar_exact(b, c)
    accepted_wrong_total = a_sum["accepted_but_wrong"] + p_sum["accepted_but_wrong"]
    if missing_pairs:
        state = "INCOMPLETE"
    elif len(grader_kinds) > 1:
        state = "MIXED_GRADER"
    elif c > b and p_exact < ALPHA and accepted_wrong_total == 0:
        state = "EFFECTIVE"
    elif b > c and p_exact < ALPHA:
        state = "CONTRADICTS"
    else:
        state = "UNRESOLVED"

    backend_slow = hit_ratio is not None and hit_ratio > 0.5
    conclusion = None
    if state == "EFFECTIVE":
        conclusion = "在這 60 題、這個模型、這個 Colab/vLLM 後端、同樣 1800 秒上限下，P 交出通過成果比 A 多。"
    if backend_slow and conclusion:
        conclusion += "後端過慢、多數嘗試撞時限。"

    public = {
        "status": "analyzed",
        "plan_id": batch["plan_id"],
        "plan_sha256": batch["plan_sha256"],
        "reps": reps,
        "pairs_planned": len(tasks) * reps,
        "pairs_missing": missing_pairs,
        "pairs_infra_void": void_pairs,
        "pairs_scored": scored_pairs,
        "A": a_sum,
        "P": p_sum,
        "both_pass": both,
        "neither_pass": neither,
        "b_only_A_pass": b,
        "c_only_P_pass": c,
        "mcnemar_exact_two_sided_p": rounded(p_exact),
        "alpha": ALPHA,
        "state": state,
        "grader_kinds": grader_kinds,
        "accepted_but_wrong_total": accepted_wrong_total,
        "p_inner": {
            "known_restart_records": len(known_restart),
            "unknown_restart_records": len(restart_rows) - len(known_restart),
            "mean_inner_attempts": rounded(mean(inner_attempts)),
            "hit600_n": hit_n,
            "hit600_denominator": hit_den,
            "hit600_ratio": rounded(hit_ratio),
            "backend_slow_over_half": backend_slow,
            "model_calls": {
                "known_cells": calls.get("known"),
                "unknown_cells": calls.get("unknown"),
                "mean_calls": calls.get("mean_calls"),
                "mean_attempts": calls.get("mean_attempts"),
                "status": calls.get("status", "summarized"),
            },
        },
        "context_overflow_sensitivity": {
            "excluded_pairs_with_either_arm_context_overflow": context_pair_count,
            "pairs": sens["pairs"],
            "b_only_A_pass": sens["b"],
            "c_only_P_pass": sens["c"],
            "mcnemar_exact_two_sided_p": rounded(mcnemar_exact(sens["b"], sens["c"])),
            "descriptive_only": True,
        },
        "conclusion": conclusion,
    }
    return public, rows


def not_run_model(reason: str) -> dict[str, Any]:
    return {"status": "not_run", "label": "未跑", "reason": reason}



# ── §7：離線兩階段路由的逐格反事實 ──────────────────────────────────────

def cell_at(batch: dict[str, Any], task: str, rep: int, arm: str) -> dict[str, Any]:
    return batch["cells"].get((task, rep, arm), missing_record(task, rep, arm))


def _completion_reason(rec: dict[str, Any]) -> str:
    if rec["missing"]:
        return "missing"
    if rec["infra_void"]:
        return "infra_void"
    return "completed"


def routing_rows(small: dict[str, Any], large: dict[str, Any],
                 triggers: dict[tuple[str, int], dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """組出 small-P trigger、two-stage、small-A、large-A 的逐 (task,rep) 來源。"""
    rows: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    for task in small["tasks"]:
        for rep in range(1, small["reps"] + 1):
            sa = cell_at(small, task, rep, "A")
            sp = cell_at(small, task, rep, "P")
            la = cell_at(large, task, rep, "A")
            ti = triggers.get((task, rep), {
                "status": "unknown", "why": "trigger record absent", "trigger": None,
                "first_accept": None, "first_wall_s": None, "inner_attempts": None,
            })
            trigger_known = ti.get("status") == "known" and type(ti.get("trigger")) is bool
            trigger = ti.get("trigger") if trigger_known else None
            sp_ok = completed(sp)
            la_ok = completed(la)
            two_valid = sp_ok and trigger_known and (trigger is False or la_ok)
            if not sp_ok:
                two_reason = "small P " + _completion_reason(sp)
            elif not trigger_known:
                two_reason = "trigger UNKNOWN: " + str(ti.get("why"))
            elif trigger is True and not la_ok:
                two_reason = "large A " + _completion_reason(la)
            else:
                two_reason = "completed"

            first_wall = ti.get("first_wall_s")
            large_wall = la.get("agent_wall_s") if la_ok else None
            two_wall = None
            if two_valid and _is_num(first_wall):
                two_wall = float(first_wall)
                if trigger is True:
                    if _is_num(large_wall):
                        two_wall += float(large_wall)
                    else:
                        two_wall = None

            if trigger_known and ti.get("first_accept") is True and sp_ok and not sp["pass"]:
                anomalies.append({
                    "task": task, "rep": rep,
                    "kind": "first_accept_true_but_final_pass_false",
                })
            rows.append({
                "task": task, "rep": rep,
                "small_a_valid": completed(sa), "small_a_pass": sa["pass"] if completed(sa) else None,
                "small_a_reason": _completion_reason(sa),
                "small_p_valid": sp_ok, "small_p_pass": sp["pass"] if sp_ok else None,
                "small_p_reason": _completion_reason(sp),
                "large_a_valid": la_ok, "large_a_pass": la["pass"] if la_ok else None,
                "large_a_reason": _completion_reason(la),
                "large_a_wall_s": float(large_wall) if _is_num(large_wall) else None,
                "trigger": trigger, "trigger_status": ti.get("status"), "trigger_why": ti.get("why"),
                "first_inner_wall_s": float(first_wall) if _is_num(first_wall) else None,
                "inner_attempts": ti.get("inner_attempts"),
                "two_stage_valid": two_valid, "two_stage_reason": two_reason,
                "two_stage_pass": (sp["pass"] if trigger is False else la["pass"]) if two_valid else None,
                "two_stage_wall_s": two_wall,
            })
    return rows, anomalies


def contrast_tasks(rows: list[dict[str, Any]], x_side: str, y_side: str) -> dict[str, Any]:
    """題層級對比；x_side/y_side 是 row 欄位前綴，差是 x−y（百分點）。"""
    by_task: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_task.setdefault(row["task"], []).append(row)
    task_stats = []
    excluded = []
    for task in sorted(by_task):
        group = sorted(by_task[task], key=lambda z: z["rep"])
        common = [r for r in group if r[f"{x_side}_valid"] and r[f"{y_side}_valid"]]
        if not common:
            reasons = []
            for r in group:
                reasons.append(f"r{r['rep']}:{x_side}={r[f'{x_side}_reason']},{y_side}={r[f'{y_side}_reason']}")
            excluded.append({"task": task, "reason": "; ".join(reasons)})
            continue
        xprop = sum(1 for r in common if r[f"{x_side}_pass"]) / len(common)
        yprop = sum(1 for r in common if r[f"{y_side}_pass"]) / len(common)
        task_stats.append({
            "task": task,
            "common_reps": [r["rep"] for r in common],
            "common_rep_count": len(common),
            "x_pass_n": sum(1 for r in common if r[f"{x_side}_pass"]),
            "y_pass_n": sum(1 for r in common if r[f"{y_side}_pass"]),
            "x_pass_proportion": xprop,
            "y_pass_proportion": yprop,
            "diff_pp": (xprop - yprop) * 100.0,
        })
    diffs = [x["diff_pp"] for x in task_stats]
    if not diffs:
        return {
            "n_valid_tasks": 0, "point_diff_pp": None, "bootstrap95": None,
            "per_task_common_rep_counts": {}, "common_rep_count_histogram": {},
            "excluded_tasks": excluded, "task_stats": [],
        }
    boot = bootstrap_mean_ci(diffs)
    hist: dict[str, int] = {}
    for x in task_stats:
        hist[str(x["common_rep_count"])] = hist.get(str(x["common_rep_count"]), 0) + 1
    return {
        "n_valid_tasks": len(task_stats),
        "point_diff_pp": sum(diffs) / len(diffs),
        "bootstrap95": boot,
        "per_task_common_rep_counts": {x["task"]: x["common_rep_count"] for x in task_stats},
        "common_rep_count_histogram": dict(sorted(hist.items())),
        "excluded_tasks": excluded,
        "task_stats": task_stats,
    }



def one_side_pass_summary(rows: list[dict[str, Any]], side: str) -> dict[str, Any]:
    """單邊每題平均通過比例（不是差）；只用該邊所需來源可判定的 rep。"""
    by_task: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_task.setdefault(row["task"], []).append(row)
    props = []
    rep_hist: dict[str, int] = {}
    excluded = []
    for task in sorted(by_task):
        group = sorted(by_task[task], key=lambda z: z["rep"])
        use = [r for r in group if r[f"{side}_valid"]]
        if not use:
            excluded.append({"task": task, "reason": f"{side} 無完成 rep"})
            continue
        props.append(sum(1 for r in use if r[f"{side}_pass"]) / len(use))
        rep_hist[str(len(use))] = rep_hist.get(str(len(use)), 0) + 1
    return {
        "n_tasks": len(props),
        "mean_task_pass_proportion": (sum(props) / len(props)) if props else None,
        "mean_task_pass_percent": rounded((sum(props) / len(props)) * 100.0) if props else None,
        "rep_count_histogram": dict(sorted(rep_hist.items())),
        "excluded_tasks": excluded,
    }


def wall_ratio(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """§7.2(6)：agent wall，先加總再相除；題群集 bootstrap 也是 ratio of sums。"""
    by_task: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_task.setdefault(row["task"], []).append(row)
    task_sums = []
    excluded = []
    for task in sorted(by_task):
        group = sorted(by_task[task], key=lambda z: z["rep"])
        use = [
            r for r in group
            if r["two_stage_valid"] and r["large_a_valid"]
            and _is_num(r["two_stage_wall_s"]) and _is_num(r["large_a_wall_s"])
        ]
        if not use:
            excluded.append({"task": task, "reason": "無同時具備 two-stage wall 與 direct-large-A wall 的共同 rep"})
            continue
        task_sums.append({
            "task": task,
            "common_reps": [r["rep"] for r in use],
            "common_rep_count": len(use),
            "two_stage_wall_sum_s": sum(float(r["two_stage_wall_s"]) for r in use),
            "direct_large_wall_sum_s": sum(float(r["large_a_wall_s"]) for r in use),
        })
    if not task_sums:
        return {"n_valid_tasks": 0, "point_ratio": None, "bootstrap95": None, "excluded_tasks": excluded, "task_sums": []}
    num = sum(x["two_stage_wall_sum_s"] for x in task_sums)
    den = sum(x["direct_large_wall_sum_s"] for x in task_sums)
    ratios = []
    n = len(task_sums)
    for indices in bootstrap_indices(n):
        bn = sum(task_sums[i]["two_stage_wall_sum_s"] for i in indices)
        bd = sum(task_sums[i]["direct_large_wall_sum_s"] for i in indices)
        ratios.append(bn / bd)
    ratios.sort()
    return {
        "n_valid_tasks": n,
        "point_ratio": num / den,
        "bootstrap95": {
            "lower": percentile(ratios, 0.025),
            "upper": percentile(ratios, 0.975),
            "replicates": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
            "method": "task-cluster paired bootstrap; ratio of sums within each resample",
        },
        "two_stage_agent_wall_sum_s": num,
        "direct_large_agent_wall_sum_s": den,
        "per_task_common_rep_counts": {x["task"]: x["common_rep_count"] for x in task_sums},
        "excluded_tasks": excluded,
        "task_sums": task_sums,
    }


def public_contrast(obj: dict[str, Any]) -> dict[str, Any]:
    boot = obj.get("bootstrap95")
    return {
        "n_valid_tasks": obj["n_valid_tasks"],
        "point_diff_pp": rounded(obj.get("point_diff_pp")),
        "bootstrap95": None if boot is None else {
            "lower": rounded(boot["lower"]),
            "upper": rounded(boot["upper"]),
            "replicates": boot["replicates"],
            "seed": boot["seed"],
            "method": boot["method"],
        },
        "per_task_common_rep_counts": obj.get("per_task_common_rep_counts", {}),
        "common_rep_count_histogram": obj.get("common_rep_count_histogram", {}),
        "excluded_tasks": obj.get("excluded_tasks", []),
    }


def interpret_route(two_vs_large: dict[str, Any], large_vs_small: dict[str, Any],
                    wall: dict[str, Any], permutation: dict[str, Any], backend_slow: bool) -> dict[str, Any]:
    ns = [two_vs_large["n_valid_tasks"], large_vs_small["n_valid_tasks"], wall["n_valid_tasks"]]
    too_few = any((x or 0) < 40 for x in ns)
    dl = large_vs_small.get("point_diff_pp")
    dl_p = permutation.get("p")
    ts_boot = (two_vs_large.get("bootstrap95") or {})
    ratio = wall.get("point_ratio")
    wall_boot = (wall.get("bootstrap95") or {})
    worth = (
        dl is not None and dl >= 10.0 and dl_p is not None and dl_p < 0.05
        and ts_boot.get("lower") is not None and ts_boot["lower"] >= -5.0
        and ratio is not None and ratio <= 0.80
        and wall_boot.get("upper") is not None and wall_boot["upper"] < 0.90
    )
    direct = (
        (wall_boot.get("lower") is not None and wall_boot["lower"] >= 0.85)
        or (ts_boot.get("upper") is not None and ts_boot["upper"] < -5.0)
    )
    if backend_slow:
        decision = "UNDECIDED_BACKEND_SLOW"
        reason = "小模型 P 臂內層嘗試實際撞 600 秒比例 >50%，依 §6 條款不進路由三選一判讀"
        sentence = "未定。"
    elif too_few:
        decision = "UNDECIDED_TOO_FEW_VALID_TASKS"
        reason = "三項判門涉及的對比中任一有效題數 < 40"
        sentence = "未定。"
    elif worth:
        decision = "WORTH_CONFIRMATION"
        reason = None
        sentence = "在這 60 題、這些 Colab/vLLM 後端與 1800 秒上限下，E4B→27B 的離線兩階段估算達到事前百分點與牆鐘門檻；值得用一個真正執行路由的批次確認。"
    elif direct:
        decision = "USE_LARGER_DIRECTLY"
        reason = None
        sentence = "在這個離線反事實設計下，E4B→27B 沒有達到兩階段值得確認的事前門檻，且證據指向直接用較大模型；這不是路由一般無效的結論。"
    else:
        decision = "UNDECIDED"
        reason = None
        sentence = "未定。"
    return {
        "decision": decision,
        "reason": reason,
        "fixed_sentence": sentence,
        "valid_task_counts_used_for_decision": {
            "two_stage_minus_direct_large_A": two_vs_large["n_valid_tasks"],
            "large_A_minus_small_A": large_vs_small["n_valid_tasks"],
            "wall_ratio": wall["n_valid_tasks"],
        },
        "legs": {
            "large_minus_small_point_ge_10pp_and_p_lt_0_05": bool(
                dl is not None and dl >= 10.0 and dl_p is not None and dl_p < 0.05),
            "two_minus_direct_lower_ge_minus5pp": bool(
                ts_boot.get("lower") is not None and ts_boot["lower"] >= -5.0),
            "wall_point_le_0_80_and_upper_lt_0_90": bool(
                ratio is not None and ratio <= 0.80 and wall_boot.get("upper") is not None and wall_boot["upper"] < 0.90),
            "direct_wall_lower_ge_0_85": bool(wall_boot.get("lower") is not None and wall_boot["lower"] >= 0.85),
            "direct_two_minus_large_upper_lt_minus5pp": bool(ts_boot.get("upper") is not None and ts_boot["upper"] < -5.0),
        },
    }



def analyze_route(small: dict[str, Any], large: dict[str, Any],
                  triggers: dict[tuple[str, int], dict[str, Any]], backend_slow: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    rows, anomalies = routing_rows(small, large, triggers)

    two_vs_large_i = contrast_tasks(rows, "two_stage", "large_a")
    large_vs_small_i = contrast_tasks(rows, "large_a", "small_a")
    smallp_minus_two_i = contrast_tasks(rows, "small_p", "two_stage")
    wall_i = wall_ratio(rows)
    two_pass = one_side_pass_summary(rows, "two_stage")

    permutation = sign_flip_pvalue([x["diff_pp"] for x in large_vs_small_i["task_stats"]]) if large_vs_small_i["task_stats"] else None
    decision = interpret_route(two_vs_large_i, large_vs_small_i, wall_i, permutation or {}, backend_slow)

    trig_rows = [r for r in rows if r["small_p_valid"] and r["trigger_status"] == "known"]
    trig_true = sum(1 for r in trig_rows if r["trigger"] is True)
    trig_ci = wilson_ci(trig_true, len(trig_rows)) if trig_rows else None
    upgrade_rows = [r for r in rows if r["two_stage_valid"]]
    upgrade_true = sum(1 for r in upgrade_rows if r["trigger"] is True)
    upgrade_ci = wilson_ci(upgrade_true, len(upgrade_rows)) if upgrade_rows else None
    unknown_trigger_rows = [
        {"task": r["task"], "rep": r["rep"], "why": r["trigger_why"]}
        for r in rows if r["small_p_valid"] and r["trigger_status"] != "known"
    ]

    wall_boot = wall_i.get("bootstrap95")
    public = {
        "status": "analyzed",
        "route": "E4B→27B",
        "common_rep_rule": "E4B 是 reps 2、27B 是 reps 3；每題只用兩邊都有完成格的共同 rep",
        "trigger": {
            "determinate_cells": len(trig_rows),
            "true_cells": trig_true,
            "rate": rounded(trig_ci["point"]) if trig_ci else None,
            "wilson95": None if trig_ci is None else {
                "lower": rounded(trig_ci["lower"]), "upper": rounded(trig_ci["upper"]),
            },
            "unknown_cells": len(unknown_trigger_rows),
        },
        "upgrade": {
            "eligible_two_stage_cells": len(upgrade_rows),
            "trigger_true_cells": upgrade_true,
            "rate": rounded(upgrade_ci["point"]) if upgrade_ci else None,
            "wilson95": None if upgrade_ci is None else {
                "lower": rounded(upgrade_ci["lower"]), "upper": rounded(upgrade_ci["upper"]),
            },
        },
        "two_stage_mean_task_pass_percent": two_pass["mean_task_pass_percent"],
        "two_stage_pass_tasks": two_pass["n_tasks"],
        "two_stage_minus_direct_large_A": public_contrast(two_vs_large_i),
        "large_A_minus_small_A": public_contrast(large_vs_small_i),
        "large_A_minus_small_A_permutation": None if permutation is None else {
            "p": rounded(permutation["p"], 8),
            "replicates": permutation["replicates"],
            "seed": permutation["seed"],
            "method": permutation["method"],
        },
        "small_P_minus_two_stage_descriptive": public_contrast(smallp_minus_two_i),
        "wall_ratio": {
            "n_valid_tasks": wall_i["n_valid_tasks"],
            "point_ratio": rounded(wall_i.get("point_ratio")),
            "bootstrap95": None if wall_boot is None else {
                "lower": rounded(wall_boot["lower"]),
                "upper": rounded(wall_boot["upper"]),
                "replicates": wall_boot["replicates"],
                "seed": wall_boot["seed"],
                "method": wall_boot["method"],
            },
            "two_stage_agent_wall_sum_s": rounded(wall_i.get("two_stage_agent_wall_sum_s"), 3),
            "direct_large_agent_wall_sum_s": rounded(wall_i.get("direct_large_agent_wall_sum_s"), 3),
            "per_task_common_rep_counts": wall_i.get("per_task_common_rep_counts", {}),
            "excluded_tasks": wall_i.get("excluded_tasks", []),
        },
        "consistency_anomalies_first_accept_true_final_fail": len(anomalies),
        "interpretation": decision,
    }
    private = {
        "rows": rows,
        "consistency_anomalies": anomalies,
        "unknown_trigger_cells": unknown_trigger_rows,
        "task_stats": {
            "two_stage_minus_direct_large_A": two_vs_large_i["task_stats"],
            "large_A_minus_small_A": large_vs_small_i["task_stats"],
            "small_P_minus_two_stage": smallp_minus_two_i["task_stats"],
            "wall_ratio": wall_i.get("task_sums", []),
        },
        "one_side_exclusions": {
            "two_stage_pass": two_pass["excluded_tasks"],
        },
    }
    return public, private


def not_run_route(route: str) -> dict[str, Any]:
    return {"status": "not_run", "route": route, "label": "未跑", "reason": "12B 因實測速度超出預算未跑"}



# ── 輸出 ─────────────────────────────────────────────────────────────────

def fmt(x: Any, digits: int = 3) -> str:
    if x is None:
        return "NA"
    if isinstance(x, float):
        return f"{x:.{digits}f}"
    return str(x)


def fmt_ci(boot: dict[str, Any] | None, digits: int = 3) -> str:
    if not boot:
        return "NA"
    return f"[{fmt(boot.get('lower'), digits)}, {fmt(boot.get('upper'), digits)}]"


def render_md(analysis: dict[str, Any]) -> str:
    one = analysis["analysis_one"]
    e = one["E4B"]
    r = analysis["analysis_two"]["routes"]["E4B→27B"]
    lines = [
        "# 方向 C 寫程式題基線分析（2026-12-01）",
        "",
        "必要句：27B 的 P 因預算降級未跑。",
        "必要句：12B 因實測速度超出預算未跑。",
        "",
        "## 分析一：每個模型各自的 P 對 A",
        "",
        "| 模型 | A 通過率 | P 通過率 | b | c | exact McNemar p | state | 驗收放行卻錯 |",
        "|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    if e["status"] == "analyzed":
        lines.append(
            f"| E4B | {fmt(e['A']['pass_rate'])} | {fmt(e['P']['pass_rate'])} | {e['b_only_A_pass']} | "
            f"{e['c_only_P_pass']} | {fmt(e['mcnemar_exact_two_sided_p'], 6)} | {e['state']} | {e['accepted_but_wrong_total']} |"
        )
    lines += [
        "| 27B | — | 未跑 | 未跑 | 未跑 | 未跑 | 未跑 | — |",
        "| 12B | 未跑 | 未跑 | 未跑 | 未跑 | 未跑 | 未跑 | 未跑 |",
        "",
        f"E4B 對數：planned {e['pairs_planned']}、scored {e['pairs_scored']}、missing {e['pairs_missing']}、infra_void {e['pairs_infra_void']}；"
        f"P 內層平均嘗試 {fmt(e['p_inner']['mean_inner_attempts'])}、模型呼叫 mean {fmt(e['p_inner']['model_calls'].get('mean_calls'))}。"
        f"撞 600 秒 {e['p_inner']['hit600_n']}/{e['p_inner']['hit600_denominator']}＝{fmt(e['p_inner']['hit600_ratio'])}；"
        f"restart UNKNOWN {e['p_inner']['unknown_restart_records']} 格。",
    ]
    if e.get("conclusion"):
        lines.append(f"E4B 結論句：{e['conclusion']}")
    lines += [
        "",
        "27B 的 P 欄與 McNemar：未跑。12B 全部欄位：未跑。",
        "",
        "## 分析二：離線兩階段路由",
        "",
        "E4B→12B：未跑。12B→27B：未跑。以下只有 E4B→27B。",
        "",
    ]
    if r["status"] == "analyzed":
        c3 = r["two_stage_minus_direct_large_A"]
        c4 = r["large_A_minus_small_A"]
        c5 = r["small_P_minus_two_stage_descriptive"]
        w = r["wall_ratio"]
        lines += [
            f"1. trigger rate：{r['trigger']['true_cells']}/{r['trigger']['determinate_cells']}＝{fmt(r['trigger']['rate'])}，"
            f"Wilson 95% {fmt_ci(r['trigger']['wilson95'])}；upgrade rate：{r['upgrade']['trigger_true_cells']}/{r['upgrade']['eligible_two_stage_cells']}＝{fmt(r['upgrade']['rate'])}，"
            f"Wilson 95% {fmt_ci(r['upgrade']['wilson95'])}。trigger UNKNOWN {r['trigger']['unknown_cells']} 格。",
            f"2. 兩階段每題平均通過比例：{fmt(r['two_stage_mean_task_pass_percent'])}%（有效題 {r['two_stage_pass_tasks']}）。",
            f"3. 兩階段 − 直接大模型原生 A：{fmt(c3['point_diff_pp'])} pp，bootstrap 95% {fmt_ci(c3['bootstrap95'])}；有效題 {c3['n_valid_tasks']}。",
            f"4. 大模型原生 A − 小模型原生 A：{fmt(c4['point_diff_pp'])} pp，bootstrap 95% {fmt_ci(c4['bootstrap95'])}；"
            f"置換 p＝{fmt((r['large_A_minus_small_A_permutation'] or {}).get('p'), 8)}；有效題 {c4['n_valid_tasks']}。",
            f"5. 小模型自己重開 P − 兩階段（只描述）：{fmt(c5['point_diff_pp'])} pp，bootstrap 95% {fmt_ci(c5['bootstrap95'])}；有效題 {c5['n_valid_tasks']}。",
            f"6. 牆鐘比（two-stage ÷ direct-large-A，agent wall，ratio of sums）：{fmt(w['point_ratio'])}，"
            f"bootstrap 95% {fmt_ci(w['bootstrap95'])}；wall sums {fmt(w['two_stage_agent_wall_sum_s'], 1)}s / {fmt(w['direct_large_agent_wall_sum_s'], 1)}s；有效題 {w['n_valid_tasks']}。",
            "",
            f"§8 判讀：{r['interpretation']['decision']}。{r['interpretation']['fixed_sentence']}",
        ]
        if r["interpretation"].get("reason"):
            lines.append(f"判讀限制：{r['interpretation']['reason']}。")
    lines += [
        "",
        "區間與檢定：題層級 paired percentile bootstrap 2000 次、seed 20261129；題層級 sign-flip 置換雙尾 20000 次、seed 20261129。",
        f"逐格明細 sha256：`{analysis['artifacts']['private_cell_details_sha256']}`（明細本身不進 repo）。",
        "",
    ]
    return "\n".join(lines)


def collect_private_cells(batch: dict[str, Any], label: str) -> list[dict[str, Any]]:
    rows = []
    for (task, rep, arm), rec in sorted(batch["cells"].items()):
        rows.append({
            "model": label, "task": task, "rep": rep, "arm": arm,
            "present": rec["present"], "missing": rec["missing"], "infra_void": rec["infra_void"],
            "pass": rec["pass"] if rec["present"] else None,
            "accepted": rec["accepted"] if rec["present"] else None,
            "accepted_but_wrong": rec["accepted_but_wrong"] if rec["present"] else None,
            "grader_kind": rec.get("grader_kind"),
            "agent_wall_s": rec.get("agent_wall_s"),
            "context_overflow": rec.get("context_overflow"),
            "n_attempts": rec.get("n_attempts"),
        })
    return rows


def run_analysis(e4b_run: pathlib.Path, q27b_run: pathlib.Path,
                 out_dir: pathlib.Path, private_out_dir: pathlib.Path) -> dict[str, Any]:
    e4b = load_batch(e4b_run)
    q27b = load_batch(q27b_run)
    triggers = trigger_map(e4b)
    e4b_one, pair_rows = analysis_one(e4b, triggers)
    route, route_private = analyze_route(e4b, q27b, triggers, e4b_one["p_inner"]["backend_slow_over_half"])

    trigger_details = {
        f"{task}/r{rep}": info for (task, rep), info in sorted(triggers.items())
    }
    private_detail = {
        "schema": "vacant.c-baseline.private-cell-detail/1",
        "generated": utc_now(),
        "note": "逐格明細；只放私有區。公開輸出只記本檔 sha256。",
        "analysis_one_pair_rows": pair_rows,
        "trigger_details": trigger_details,
        "route_detail": route_private,
        "cells": collect_private_cells(e4b, "E4B") + collect_private_cells(q27b, "27B"),
    }
    private_out_dir.mkdir(parents=True, exist_ok=True)
    private_text = json.dumps(private_detail, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    private_path = private_out_dir / "cell_details.json"
    private_path.write_text(private_text, encoding="utf-8")
    private_sha = sha256_bytes(private_text.encode("utf-8"))
    (private_out_dir / "cell_details.json.sha256").write_text(f"{private_sha}  cell_details.json\n", encoding="utf-8")

    analysis = {
        "schema": "vacant.c-baseline.analysis/1",
        "generated": utc_now(),
        "prereg": "PREREG_20261129_C_CODE_BASELINE_COLAB.md §6–§8",
        "required_sentences": REQUIRED_SENTENCES,
        "inputs": {
            "E4B": {"plan_id": e4b["plan_id"], "plan_sha256": e4b["plan_sha256"], "reps": e4b["reps"]},
            "27B": {"plan_id": q27b["plan_id"], "plan_sha256": q27b["plan_sha256"], "reps": q27b["reps"], "arms": q27b["arms"]},
            "12B": {"status": "not_run", "reason": "12B 因實測速度超出預算未跑"},
        },
        "analysis_one": {
            "E4B": e4b_one,
            "27B": not_run_model("27B 的 P 因預算降級未跑"),
            "12B": not_run_model("12B 因實測速度超出預算未跑"),
        },
        "analysis_two": {
            "routes": {
                "E4B→12B": not_run_route("E4B→12B"),
                "E4B→27B": route,
                "12B→27B": not_run_route("12B→27B"),
            },
        },
        "methods": {
            "mcnemar": "exact two-sided; alpha 0.05",
            "bootstrap": "task-level paired percentile bootstrap; 2000 resamples; seed 20261129",
            "permutation": "task-level sign-flip permutation; two-sided; 20000 permutations; seed 20261129",
            "wall": "agent-generation wall only; ratio of sums; harness acceptance/copy overhead excluded",
        },
        "artifacts": {
            "private_cell_details_sha256": private_sha,
        },
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "analysis.json", analysis)
    (out_dir / "ANALYSIS.md").write_text(render_md(analysis), encoding="utf-8")
    return analysis


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Analyze direction-C coding baseline outputs under the frozen preregistration rules.")
    ap.add_argument("--e4b-run", type=pathlib.Path, required=True, help="retrieved E4B r2 run directory")
    ap.add_argument("--q27b-run", type=pathlib.Path, required=True, help="retrieved 27B A-only run directory")
    ap.add_argument("--out-dir", type=pathlib.Path, required=True, help="public audit output directory")
    ap.add_argument("--private-out-dir", type=pathlib.Path, required=True, help="private per-cell detail output directory")
    args = ap.parse_args(argv)
    analysis = run_analysis(args.e4b_run, args.q27b_run, args.out_dir, args.private_out_dir)
    e = analysis["analysis_one"]["E4B"]
    r = analysis["analysis_two"]["routes"]["E4B→27B"]
    print(f"wrote {args.out_dir / 'analysis.json'}")
    print(f"wrote {args.out_dir / 'ANALYSIS.md'}")
    print(f"E4B b={e['b_only_A_pass']} c={e['c_only_P_pass']} p={e['mcnemar_exact_two_sided_p']} state={e['state']}")
    print(f"E4B→27B decision={r['interpretation']['decision']}: {r['interpretation']['fixed_sentence']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""方向 C1：確定性觸發的兩階段批次升級，離線估算（2026-11-29）。

這支在架構裡承重什麼
────────────────────
只讀 repo 內已提交的歸檔資料，回答「先讓小模型做、只有在不看答案就能機械判定的失敗
（可見測試沒過）時，才整批改交大模型從頭重做」，在寫程式題上的正確交付與成本。
**不呼叫任何模型、不連網、不 import 既有分析腳本**（只用標準函式庫）。

資料
  (a) runs/g_r529_*（gemma-4-12b，小）× runs/g_r532_*（qwen3.8-27b，大），三臂 OFF／CONFORM／HMIX；
      以 (題組, task_id) 逐題對齊，共有四個題組 716 題。補充：lcb2 的小模型來自
      runs/g_r460_harness_lcb2_*（R460，同顆 12B，非思考），只放在補充欄，不進主合併。
  (b) ops/redo/results/e4b_hardpy26_REPORT.json（gemma-4-E4B）與 hardpy26_colab_REPORT.json
      （gemma-4-12b），同 26 題 × 5 次，只有每題通過次數，沒有逐次配對。

正確＝`accepted ∧ meets_demand`（與 R529／R532 analyzer 同口徑；OFF 臂 accepted 恆真）。
觸發＝小模型 OFF 的 `visible_ok` 為假（不看隱藏測試即可判定）。
推論模式（思考／非思考）由 calls.jsonl 的 reasoning_tokens 推斷，逐塊判定，不讀主機名。

用法：
    python3 ops/redo/audit/routing_offline_20261129/analyze.py            # 寫 results.json
    python3 ops/redo/audit/routing_offline_20261129/analyze.py --stdout   # 只印
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))

SEED = 20261129
B = 2000
SET_OF_TAG = {"hep": "humanevalplus", "lcb3m": "lcb3_medium", "lcb3h": "lcb3_hard",
              "mbpp": "evalplus", "lcb2": "lcb2"}
MAIN_SETS = ["lcb3_medium", "lcb3_hard", "humanevalplus", "evalplus"]


# ───────────────────────── 載入 ─────────────────────────

def _set_of_block(block: str) -> str:
    for tag, name in SET_OF_TAG.items():
        if f"_{tag}_" in block:
            return name
    raise ValueError(f"認不出題組：{block}")


def _inference_mode(n_ok: int, n_reason: int) -> str:
    if n_ok == 0:
        return "unknown"
    if n_reason == 0:
        return "non_thinking"
    return "thinking" if n_reason * 2 >= n_ok else "mixed"


def load_blocks(pattern: str, root: str = ROOT) -> dict:
    """回傳 {(set, task_id): {arm: {...}}}；每列帶 calls／tokens／latency_s／mode。"""
    out: dict = {}
    dirs = sorted(d for d in glob.glob(os.path.join(root, "runs", pattern)) if os.path.isdir(d))
    if not dirs:
        raise FileNotFoundError(pattern)
    for d in dirs:
        block = os.path.basename(d)
        bset = _set_of_block(block)
        tok: dict = {}
        lat: dict = {}
        n_ok = n_reason = 0
        with open(os.path.join(d, "calls.jsonl"), encoding="utf-8") as fh:
            for line in fh:
                c = json.loads(line)
                if c.get("role") != "gen":
                    continue
                meta = c.get("meta") or {}
                key = (meta.get("arm"), meta.get("task_id"))
                usage = c.get("usage") or {}
                tok[key] = tok.get(key, 0) + int(usage.get("total_tokens", 0) or 0)
                lat[key] = lat.get(key, 0) + int(c.get("latency_ms") or 0)
                if c.get("ok"):
                    n_ok += 1
                    det = usage.get("completion_tokens_details") or {}
                    if int(det.get("reasoning_tokens", 0) or 0) > 0:
                        n_reason += 1
        mode = _inference_mode(n_ok, n_reason)
        with open(os.path.join(d, "rows.jsonl"), encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                k = (bset, r["task_id"])
                arm = r["arm"]
                slot = out.setdefault(k, {})
                if arm in slot:
                    raise ValueError(f"重複列：{block} {arm} {r['task_id']}")
                slot[arm] = {
                    "correct": bool(r["accepted"]) and bool(r["meets_demand"]),
                    "visible_ok": bool(r["visible_ok"]),
                    "calls": int(r["calls_used"]),
                    "tokens": tok.get((arm, r["task_id"]), 0),
                    "latency_s": lat.get((arm, r["task_id"]), 0) / 1000.0,
                    "mode": mode,
                    "block": block,
                }
    return out


def align(small: dict, big: dict, sets: list) -> list:
    """逐題對齊；回傳 list of dict（每題一筆），只收兩邊都有 OFF 與 CONFORM 的題。"""
    rows = []
    for k in sorted(set(small) & set(big)):
        if k[0] not in sets:
            continue
        s, g = small[k], big[k]
        if not all(a in s for a in ("OFF", "CONFORM")) or not all(a in g for a in ("OFF", "CONFORM")):
            raise ValueError(f"缺臂：{k}")
        rows.append({"set": k[0], "task_id": k[1], "s_off": s["OFF"], "s_conf": s["CONFORM"],
                     "b_off": g["OFF"], "b_conf": g["CONFORM"], "s_mode": s["OFF"]["mode"],
                     "b_mode": g["OFF"]["mode"]})
    return rows


# ───────────────────────── 策略與指標 ─────────────────────────

def strategies(r: dict) -> dict:
    """單題在各策略下的 (correct, calls, tokens, latency_s)。"""
    s, b = r["s_off"], r["b_off"]
    trig = not s["visible_ok"]
    two = b if trig else s

    def cost(*xs):
        return (sum(x["calls"] for x in xs), sum(x["tokens"] for x in xs),
                sum(x["latency_s"] for x in xs))

    return {
        "small_off": (s["correct"],) + cost(s),
        "big_off": (b["correct"],) + cost(b),
        "small_conform": (r["s_conf"]["correct"],) + cost(r["s_conf"]),
        "big_conform": (r["b_conf"]["correct"],) + cost(r["b_conf"]),
        "two_stage": (two["correct"],) + (cost(s, b) if trig else cost(s)),
        "oracle_either_off": (s["correct"] or b["correct"],) + cost(s, b),
    }


STRATS = ["small_off", "small_conform", "big_off", "big_conform", "two_stage", "oracle_either_off"]


def metrics(rows: list) -> dict:
    """點估計（全部是計數或平均，分母寫明）。"""
    n = len(rows)
    m: dict = {"n": n}
    agg = {k: [0, 0, 0, 0.0] for k in STRATS}
    sts = [strategies(r) for r in rows]
    for st in sts:
        for k in STRATS:
            c, calls, tok, lat = st[k]
            a = agg[k]
            a[0] += int(c)
            a[1] += calls
            a[2] += tok
            a[3] += lat
    for k in STRATS:
        c, calls, tok, lat = agg[k]
        m[k] = {"correct_n": c, "rate": c / n if n else None,
                "calls_per_task": calls / n if n else None,
                "tokens_per_task": tok / n if n else None,
                "latency_s_per_task": lat / n if n else None}
    trig = [r for r in rows if not r["s_off"]["visible_ok"]]
    m["two_stage_detail"] = {
        "triggered_n": len(trig),
        "escalation_rate_e": len(trig) / n if n else None,
        "big_correct_given_triggered_n": sum(r["b_off"]["correct"] for r in trig),
        "p_big_correct_given_triggered": (sum(r["b_off"]["correct"] for r in trig) / len(trig)) if trig else None,
        "false_release_small_wrong_big_right_n": sum(
            r["s_off"]["visible_ok"] and not r["s_off"]["correct"] and r["b_off"]["correct"] for r in rows),
        "false_release_any_small_wrong_n": sum(
            r["s_off"]["visible_ok"] and not r["s_off"]["correct"] for r in rows),
        "triggered_but_small_correct_n": sum(r["s_off"]["correct"] for r in trig),
    }
    t = {"ss": 0, "sw": 0, "ws": 0, "ww": 0}
    for r in rows:
        t[("s" if r["s_off"]["correct"] else "w") + ("s" if r["b_off"]["correct"] else "w")] += 1
    m["table_2x2_off"] = {"small_right_big_right": t["ss"], "small_right_big_wrong": t["sw"],
                          "small_wrong_big_right": t["ws"], "small_wrong_big_wrong": t["ww"]}
    m["paired"] = {}
    for a, bk in (("big_off", "small_off"), ("two_stage", "big_off"), ("two_stage", "small_conform"),
                  ("two_stage", "small_off"), ("small_conform", "big_off")):
        bb = cc = 0
        for st in sts:
            x, y = st[a][0], st[bk][0]
            bb += int(x and not y)
            cc += int(y and not x)
        m["paired"][f"{a}_minus_{bk}"] = {"only_first_n": bb, "only_second_n": cc,
                                         "delta_pp": 100.0 * (bb - cc) / n if n else None}
    return m


SCALARS = (
    [f"{k}.rate" for k in STRATS]
    + [f"{k}.calls_per_task" for k in STRATS]
    + [f"{k}.tokens_per_task" for k in STRATS]
    + ["two_stage_detail.escalation_rate_e", "two_stage_detail.p_big_correct_given_triggered",
       "two_stage_detail.false_release_small_wrong_big_right_n"]
    + ["paired.big_off_minus_small_off.delta_pp", "paired.two_stage_minus_big_off.delta_pp",
       "paired.two_stage_minus_small_conform.delta_pp", "paired.two_stage_minus_small_off.delta_pp",
       "paired.small_conform_minus_big_off.delta_pp"]
)


def _get(m: dict, path: str):
    for p in path.split("."):
        m = m[p]
    return m


def percentile(xs: list, q: float) -> float:
    xs = sorted(xs)
    if not xs:
        raise ValueError("空")
    pos = q * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def bootstrap(rows: list, b: int = B, seed: int = SEED, strata_key: str = "set") -> dict:
    """以題為單位的重抽 95% 百分位區間；依題組分層（每組抽回原題數）。比值分母為 0 的重抽略過並計數。"""
    rng = random.Random(seed)
    groups: dict = {}
    for r in rows:
        groups.setdefault(r[strata_key], []).append(r)
    keys = sorted(groups)
    draws: dict = {s: [] for s in SCALARS}
    for _ in range(b):
        sample = []
        for k in keys:
            g = groups[k]
            sample.extend(g[rng.randrange(len(g))] for _ in range(len(g)))
        m = metrics(sample)
        for s in SCALARS:
            v = _get(m, s)
            if v is not None:
                draws[s].append(v)
    out = {}
    for s in SCALARS:
        d = draws[s]
        out[s] = {"lo": percentile(d, 0.025), "hi": percentile(d, 0.975), "b_valid": len(d)} if d else None
    return out


# ───────────────────────── 損益兩平 ─────────────────────────

def break_even_e(t_small: float, t_big: float, s_switch: float) -> float | None:
    """兩階段每題成本 T_small + e·(S + T_big) 等於直接大模型 T_big 時的 e*。

    e < e* 時兩階段較省；分母 ≤ 0 時無定義（回 None）。
    """
    den = s_switch + t_big
    if den <= 0:
        return None
    return (t_big - t_small) / den


# ───────────────────────── (b) hardpy26 次數界限 ─────────────────────────

def count_bounds(s: int, g: int, k: int) -> dict:
    """小模型 k 次中過 s 次、大模型 k 次中過 g 次；小模型沒過的那幾次改交大模型。

    沒有逐次配對 ⇒ 用任意配對下的 Fréchet 界：下界 max(s, g)、上界 min(k, s+g)。
    另給「同題內各次獨立同分布」假設下的期望 s + (k−s)·g/k（假設無法用這份資料檢驗）。
    """
    if not (0 <= s <= k and 0 <= g <= k):
        raise ValueError((s, g, k))
    return {"lower": max(s, g), "upper": min(k, s + g), "indep_expect": s + (k - s) * g / k}


def hardpy26(root: str = ROOT, b: int = B, seed: int = SEED) -> dict:
    small = json.load(open(os.path.join(root, "ops/redo/results/e4b_hardpy26_REPORT.json"), encoding="utf-8"))
    big = json.load(open(os.path.join(root, "ops/redo/results/hardpy26_colab_REPORT.json"), encoding="utf-8"))
    tasks = sorted(set(small["per_task"]) & set(big["per_task"]))
    if len(tasks) != len(small["per_task"]) or len(tasks) != len(big["per_task"]):
        raise ValueError("兩份報告的題目集合不同")
    per = []
    for t in tasks:
        a, c = small["per_task"][t], big["per_task"][t]
        if a["pairs"] != c["pairs"]:
            raise ValueError(t)
        k = a["pairs"]
        bd = count_bounds(a["ctrl"], c["ctrl"], k)
        per.append({"task": t, "k": k, "small_native": a["ctrl"], "small_vacant_do": a["treat"],
                    "big_native": c["ctrl"], "big_vacant_do": c["treat"], **bd})
    cells = sum(p["k"] for p in per)

    def tot(key):
        return sum(p[key] for p in per)

    rng = random.Random(seed)
    boot = []
    for _ in range(b):
        smp = [per[rng.randrange(len(per))] for _ in per]
        boot.append(sum(p["indep_expect"] for p in smp) / sum(p["k"] for p in smp))
    sa, ba = small["per_arm"]["A"], big["per_arm"]["A"]
    return {
        "source": {"small": "ops/redo/results/e4b_hardpy26_REPORT.json",
                   "big": "ops/redo/results/hardpy26_colab_REPORT.json",
                   "small_plan": small.get("plan_id"), "big_plan": big.get("plan_id"),
                   "small_state": small.get("state"), "big_state": big.get("state")},
        "cells": cells, "tasks": len(per),
        "small_native_pass": tot("small_native"), "big_native_pass": tot("big_native"),
        "small_vacant_do_pass": tot("small_vacant_do"), "big_vacant_do_pass": tot("big_vacant_do"),
        "escalation_cells": cells - tot("small_native"),
        "escalation_rate_e": (cells - tot("small_native")) / cells,
        "two_stage_pass_lower": tot("lower"), "two_stage_pass_upper": tot("upper"),
        "two_stage_pass_indep_expect": tot("indep_expect"),
        "two_stage_indep_rate_task_boot95": [percentile(boot, 0.025), percentile(boot, 0.975)],
        "signal_check": {"small": small.get("signal"), "big": big.get("signal")},
        "cost_reported": {
            "small_native_mean_model_calls": sa.get("mean_model_calls"),
            "big_native_mean_model_calls": ba.get("mean_model_calls"),
            "small_native_mean_agent_wall_s": sa.get("mean_agent_wall_s"),
            "big_native_mean_agent_wall_s": ba.get("mean_agent_wall_s"),
            "small_native_timeouts": sa.get("timeouts"), "big_native_timeouts": ba.get("timeouts"),
            "two_stage_cost": "無法計算：報告只有每臂平均，沒有每題／每次的呼叫數與牆鐘，"
                              "算不出「被觸發的那幾次」大模型的條件成本；兩台後端的併發數也不同。",
        },
        "per_task": per,
    }


# ───────────────────────── 主流程 ─────────────────────────

def crosscheck_tokens(small: dict, big: dict, root: str = ROOT) -> dict:
    """自己從 calls.jsonl 加總的 token，對既有結果檔的 OFF／CONFORM 總數。"""
    r529 = json.load(open(os.path.join(root, "ops/gain/replay/r529/r529_analyze.json"), encoding="utf-8"))
    r532 = json.load(open(os.path.join(root, "ops/gain/r532/results_r532.json"), encoding="utf-8"))
    out = {}
    for arm in ("OFF", "CONFORM"):
        mine_s = sum(v[arm]["tokens"] for k, v in small.items() if arm in v)
        mine_b = sum(v[arm]["tokens"] for k, v in big.items() if arm in v)
        ref_s = r529["tokens_pooled"][arm]["tokens_incl_void"]
        ref_b = r532["tokens_pooled"][arm]["tokens_total"]
        out[arm] = {"r529_mine": mine_s, "r529_file": ref_s, "r529_match": mine_s == ref_s,
                    "r532_mine": mine_b, "r532_file": ref_b, "r532_match": mine_b == ref_b}
    return out


def scope_result(rows: list, b: int, seed: int) -> dict:
    m = metrics(rows)
    m["ci95"] = bootstrap(rows, b=b, seed=seed)
    modes = sorted({(r["s_mode"], r["b_mode"]) for r in rows})
    m["inference_modes_small_big"] = [list(x) for x in modes]
    be = {}
    trig = [r for r in rows if not r["s_off"]["visible_ok"]]
    for unit, key in (("calls", "calls_per_task"), ("tokens", "tokens_per_task"),
                      ("latency_s", "latency_s_per_task")):
        ts, tb = m["small_off"][key], m["big_off"][key]
        tb_trig = sum(r["b_off"][unit] for r in trig) / len(trig) if trig else None
        # e* 的分母原式假設「被觸發的題」大模型成本＝全體平均；這裡另給用觸發題條件平均的版本。
        e_cond = None
        if tb_trig:
            e_cond = (tb - ts) / tb_trig
        be[unit] = {"T_small": ts, "T_big": tb, "T_big_given_triggered": tb_trig, "S_assumed": 0.0,
                    "e_star": break_even_e(ts, tb, 0.0),
                    "e_star_conditional_T_big": e_cond,
                    "e_observed": m["two_stage_detail"]["escalation_rate_e"]}
    m["break_even_demo"] = be
    return m


def run(root: str = ROOT, b: int = B, seed: int = SEED) -> dict:
    small = load_blocks("g_r529_*", root)
    big = load_blocks("g_r532_*", root)
    small_lcb2 = load_blocks("g_r460_harness_lcb2_*", root)
    rows = align(small, big, MAIN_SETS)
    rows_lcb2 = align(small_lcb2, big, ["lcb2"])
    res: dict = {
        "schema": "vacant.routing_offline/1",
        "seed": seed, "bootstrap_B": b,
        "definitions": {
            "correct": "accepted ∧ meets_demand（隱藏測試）",
            "trigger": "小模型 OFF 的 visible_ok 為假",
            "two_stage": "觸發的題改用大模型 OFF 的結果與成本（小模型成本照算）；未觸發沿用小模型 OFF",
            "false_release": "小模型 visible_ok 為真但其實錯、而大模型 OFF 是對的",
            "oracle_either_off": "兩者任一對就算對；需要看答案，不可實作，只當天花板",
            "tokens": "calls.jsonl 的 usage.total_tokens（prompt＋completion，含 reasoning），role=gen",
            "latency_s": "calls.jsonl 的 latency_ms 加總（每次模型呼叫的回應時間，含失敗重試）；不是牆鐘",
            "ci": "以題為單位重抽（依題組分層）的 95% 百分位區間",
        },
        "models": {"small": "gemma-4-12b-it-qat（R529；R460 補 lcb2）", "big": "qwen/qwen3.8-27b Q4_K_M 非思考（R532）"},
        "crosscheck_tokens": crosscheck_tokens(small, big, root),
        "alignment": {"main_sets": MAIN_SETS, "n_aligned": len(rows),
                      "n_small": len([k for k in small if k[0] in MAIN_SETS]),
                      "n_big_in_main_sets": len([k for k in big if k[0] in MAIN_SETS]),
                      "lcb2_supplementary_n": len(rows_lcb2)},
        "scopes": {},
    }
    for s in MAIN_SETS:
        res["scopes"][s] = scope_result([r for r in rows if r["set"] == s], b, seed)
    res["scopes"]["pooled_716"] = scope_result(rows, b, seed)
    for mode in ("thinking", "non_thinking"):
        sub = [r for r in rows if r["s_mode"] == mode]
        if sub:
            res["scopes"][f"pooled_716_small_{mode}"] = scope_result(sub, b, seed)
    res["scopes"]["lcb2_supplementary_r460"] = scope_result(rows_lcb2, b, seed)
    res["scopes"]["pooled_836_incl_r460_lcb2"] = scope_result(rows + rows_lcb2, b, seed)
    p836 = res["scopes"]["pooled_836_incl_r460_lcb2"]
    res["known_numbers_check"] = {
        "big_off_836": f"{p836['big_off']['correct_n']}/{p836['n']}",
        "small_off_836_r529_plus_r460_lcb2": f"{p836['small_off']['correct_n']}/{p836['n']}",
        "note": "交辦裡的 27B 74.8%／12B 75.2% 是 836 題口徑，12B 的 lcb2 來自 R460，不是 R529。",
    }
    res["hardpy26"] = hardpy26(root, b, seed)
    return res


def _pct(x, n):
    return f"{x}/{n}（{100.0 * x / n:.1f}%）"


def _ci(c, scale=100.0, nd=1):
    return f"[{c['lo'] * scale:.{nd}f}, {c['hi'] * scale:.{nd}f}]" if c else "無法計算"


LABEL = {"small_off": "全部小模型單次（OFF）", "small_conform": "小模型同模型重抽（CONFORM）",
         "big_off": "全部直接大模型單次（OFF）", "big_conform": "大模型重抽（CONFORM，參考）",
         "two_stage": "兩階段升級（小 OFF → 觸發 → 大 OFF）",
         "oracle_either_off": "看答案的天花板（不可實作）"}


def render_markdown(res: dict) -> str:
    """從 results.json 產生 README 用的表格（避免手抄數字）。"""
    out = []
    sc = res["scopes"]
    out.append("### 2×2（小模型 OFF × 大模型 OFF，以題計）\n")
    out.append("| 範圍 | n | 小對大對 | 小對大錯 | 小錯大對 | 小錯大錯 | 小 OFF | 大 OFF | 大−小（pp，95% 區間） | 小模型推論模式 |")
    out.append("|---|---:|---:|---:|---:|---:|---:|---:|---|---|")
    for k, m in sc.items():
        t = m["table_2x2_off"]
        n = m["n"]
        p = m["paired"]["big_off_minus_small_off"]
        modes = "、".join(sorted({a for a, _ in m["inference_modes_small_big"]}))
        out.append(f"| {k} | {n} | {t['small_right_big_right']} | {t['small_right_big_wrong']} | "
                   f"{t['small_wrong_big_right']} | {t['small_wrong_big_wrong']} | "
                   f"{_pct(m['small_off']['correct_n'], n)} | {_pct(m['big_off']['correct_n'], n)} | "
                   f"{p['delta_pp']:+.1f} {_ci(m['ci95']['paired.big_off_minus_small_off.delta_pp'], 1.0)} | {modes} |")
    for k, m in sc.items():
        n = m["n"]
        ci = m["ci95"]
        d = m["two_stage_detail"]
        out.append(f"\n### {k}（n＝{n}）\n")
        out.append("| 策略 | 正確交付 | 95% 區間（%） | 呼叫／題 | token／題 | 呼叫延遲加總 秒／題 |")
        out.append("|---|---:|---|---:|---:|---:|")
        for s in STRATS:
            x = m[s]
            out.append(f"| {LABEL[s]} | {_pct(x['correct_n'], n)} | {_ci(ci[s + '.rate'])} | "
                       f"{x['calls_per_task']:.3f} | {x['tokens_per_task']:.0f} | {x['latency_s_per_task']:.1f} |")
        pb = d["p_big_correct_given_triggered"]
        out.append("")
        out.append(f"- 升級率 e＝{_pct(d['triggered_n'], n)}，95% 區間 {_ci(ci['two_stage_detail.escalation_rate_e'])}")
        out.append(f"- P(大模型對｜被觸發)＝{d['big_correct_given_triggered_n']}/{d['triggered_n']}"
                   + (f"（{100 * pb:.1f}%），95% 區間 {_ci(ci['two_stage_detail.p_big_correct_given_triggered'])}" if pb is not None else "（無法計算：無觸發）"))
        fr = ci["two_stage_detail.false_release_small_wrong_big_right_n"]
        out.append(f"- 假放行（小模型過可見測試但錯、大模型對）＝{d['false_release_small_wrong_big_right_n']} 題，"
                   f"95% 區間 {_ci(fr, 1.0, 0)}；小模型過可見測試但錯（不論大模型）＝{d['false_release_any_small_wrong_n']} 題；"
                   f"被觸發但小模型其實對＝{d['triggered_but_small_correct_n']} 題")
        for key, lab in (("two_stage_minus_big_off", "兩階段 − 直接大模型"),
                         ("two_stage_minus_small_conform", "兩階段 − 小模型重抽"),
                         ("two_stage_minus_small_off", "兩階段 − 全部小模型")):
            p = m["paired"][key]
            out.append(f"- {lab}：{p['delta_pp']:+.1f} pp，95% 區間 {_ci(ci['paired.' + key + '.delta_pp'], 1.0)}"
                       f"（只有前者對 {p['only_first_n']} 題、只有後者對 {p['only_second_n']} 題）")
        be = m["break_even_demo"]
        out.append("- 損益兩平示範（S＝0；括號內為改用被觸發題的大模型條件平均成本當分母）：" + "；".join(
            (f"{u} e*＝{v['e_star']:.3f}" if v["e_star"] is not None else f"{u} e*＝無定義")
            + (f"（{v['e_star_conditional_T_big']:.3f}；觸發題大模型 {v['T_big_given_triggered']:.1f} 對全體 {v['T_big']:.1f}）"
               if v.get("e_star_conditional_T_big") is not None else "（無法計算）")
            for u, v in be.items()))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdout", action="store_true")
    ap.add_argument("--b", type=int, default=B)
    ap.add_argument("--out", default=os.path.join(HERE, "results.json"))
    ap.add_argument("--markdown", action="store_true", help="讀既有 results.json 印 README 表格，不重算")
    a = ap.parse_args(argv)
    if a.markdown:
        with open(a.out, encoding="utf-8") as fh:
            print(render_markdown(json.load(fh)))
        return 0
    res = run(b=a.b)
    txt = json.dumps(res, ensure_ascii=False, indent=1, sort_keys=False)
    if a.stdout:
        print(txt)
    else:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(txt + "\n")
        print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

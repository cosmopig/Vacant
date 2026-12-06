#!/usr/bin/env python3
"""confirm5：照預註冊的 void 定義改正後的計法（跑前補充 05；**看過凍結結果之後才寫的**）。

  python3 ops/redo/analysis/confirm5_void_corrected.py --root 1003=<root> --root 1004=<root> \
      --bank <bank dir> --out <json>

為什麼有這支（獨立查證，2026-12-06）：`redo.py` 的 `INFRA_RE_DEFAULT` 含 `ENOTFOUND`，又用 `re.I` 比對 agent 輸出的尾端。
P 臂跑滿 3 次都沒過時，vacant 不寫回工作區（工作區沒變），尾端必定有 `ModuleNotFoundError: No module named 'solution'`，
被當成連線錯誤 ⇒ 那一次「真的跑了、有模型呼叫」的 vacant do 被判成 void，harness 再整次重跑最多 4 次。
預註冊與 redo.py 自己的 void 定義是「模型呼叫 0 次，或連線類錯誤」，這些都不符。

改正（P 只算第一次 vacant do）：
- 一個 void 目錄算「誤判」：該次 `usage.calls > 0`，而且尾端與 final_error 都沒有**真的**連線標記
  （下面的 STRICT_RE：大小寫敏感、有字邊界）。
- 一對裡 P 的第一個 attempt 是誤判 void ⇒ 那一次就是 P 的結果：工作區沒變 ⇒ 交出的是原始樣板 ⇒ 隱藏與可見都記成沒過。
  後面 harness 的重跑一律不算。
- 原本整對 infra void、而 P 的 void 全是誤判的對，改正後納入（A 那一臂本來就有結果）。
- 真的 void（calls＝0 或真的連線標記）照原規則。
同時報敏感度：(a) 保留 harness 重跑的結果、只把整對 infra void 的 P 記成沒過；(b) 受影響的對整對拿掉。
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import re
import statistics
from collections import Counter

_spec = importlib.util.spec_from_file_location(
    "c5a", os.path.join(os.path.dirname(os.path.abspath(__file__)), "confirm5_analysis.py"))
ca = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ca)
_spec2 = importlib.util.spec_from_file_location(
    "pmc", os.path.join(os.path.dirname(os.path.abspath(__file__)), "p_model_calls.py"))
pmc = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(pmc)

STRICT_RE = re.compile(r"\b(?:ECONNREFUSED|ECONNRESET|ENOTFOUND|EAI_AGAIN)\b|fetch failed|socket hang up|"
                       r"Connection error|connection refused|Premature close|"
                       r"\b50[234]\b[^\n]{0,40}(?:Bad Gateway|Service Unavailable|Gateway Timeout)")


def void_dirs(cdir):
    out = []
    for d in sorted(glob.glob(os.path.join(cdir, "void_*_attempt_*")),
                    key=lambda p: int(os.path.basename(p).split("_")[1])):
        try:
            a = json.load(open(os.path.join(d, "attempt.json")))
        except (OSError, ValueError):
            a = {}
        try:
            tail = open(os.path.join(d, "agent.log"), "rb").read()[-20000:].decode("utf-8", "replace")
        except OSError:
            tail = ""
        usage = a.get("usage") or {}
        calls = usage.get("calls")
        if calls is None:                          # P 的 usage 是 none：數這次 vacant do 的內層 pi 紀錄
            logs = glob.glob(os.path.join(d, "logs", "vacant-work", "restart-*", "attempt_*", "logs", "agent_stdout.log"))
            calls = sum(pmc.count_log(lf)[0] for lf in logs) if logs else 0
        strict = bool(STRICT_RE.search(tail) or STRICT_RE.search(str(usage.get("final_error") or "")))
        mis = bool(calls and calls > 0 and not strict and a.get("void") == "infra_marker")
        out.append({"dir": os.path.basename(d), "void": a.get("void"), "calls": calls, "strict_marker": strict,
                    "misclassified": mis, "wall_s": a.get("wall_s"),
                    "module_not_found": "ModuleNotFoundError" in tail})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", required=True)
    ap.add_argument("--bank", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    pairs, affected, voidlog = [], [], []
    for spec in a.root:
        host, root = spec.split("=", 1)
        cells = ca.load_root(host, root)
        for (t, r, arm), A in cells.items():
            if arm != "A":
                continue
            P = cells.get((t, r, "P"))
            if P is None:
                continue
            av, pv = void_dirs(A["_dir"]), void_dirs(P["_dir"])
            for x in av:
                voidlog.append({"host": host, "task": t, "arm": "A", **x})
            for x in pv:
                voidlog.append({"host": host, "task": t, "arm": "P", **x})
            genuine_A = [x for x in av if not x["misclassified"]]
            if A.get("infra_void") and genuine_A:
                continue                            # A 那一臂真的 void：照原規則整對不計
            first_mis = bool(pv) and pv[0]["misclassified"] and pv[0]["dir"].endswith("attempt_1")
            frozen_P_hidden = bool(P.get("pass")) if not P.get("infra_void") else None
            frozen_P_vis = bool(P.get("accepted")) if not P.get("infra_void") else None
            if first_mis:
                p_hidden, p_vis = False, False
                affected.append({"host": host, "task": t, "n_void_dirs": len(pv),
                                 "frozen_infra_void": bool(P.get("infra_void")),
                                 "frozen_P_hidden": frozen_P_hidden, "A_hidden": bool(A["pass"])})
            elif P.get("infra_void"):
                continue                            # P 真的 void（非誤判）：照原規則整對不計
            else:
                p_hidden, p_vis = bool(P["pass"]), bool(P["accepted"])
            calls_P_total = (pmc.cell_calls(P["_dir"]).get("calls") or 0) + sum((x["calls"] or 0) for x in pv)
            # P 第一次 vacant do 的內層嘗試數與第一次內層嘗試的隱藏結果（受影響的對取 void_1 那一次）
            if first_mis:
                vd = os.path.join(P["_dir"], pv[0]["dir"])
                res = sorted(glob.glob(os.path.join(vd, "logs", "vacant-work", "restart-*", "result.json")))
                rj = json.load(open(res[-1])) if res else None
                rd = os.path.dirname(res[-1]) if res else None
            else:
                rj, rd = ca.p_inner(P["_dir"])
            inner = len([x for x in (rj or {}).get("attempts", []) if isinstance(x, dict)]) if rj else None
            pf = ca.grade_first_attempt(a.bank, t, rd) if rd else None
            pairs.append({"host": host, "task": t, "A_hidden": bool(A["pass"]), "A_visible": bool(A["accepted"]),
                          "P_hidden": p_hidden, "P_visible": p_vis, "affected": first_mis,
                          "frozen_P_hidden": frozen_P_hidden, "frozen_P_visible": frozen_P_vis,
                          "P_calls_incl_void": calls_P_total, "P_void_dirs": len(pv),
                          "P_inner_attempts": inner, "P_first_hidden": bool(pf), "P_first_known": pf is not None,
                          "A_calls": ((A.get("attempts") or [{}])[0].get("usage") or {}).get("calls")})

    def mc(ps, ka="A_hidden", kp="P_hidden"):
        b = sum(1 for p in ps if p[ka] and not p[kp]); c = sum(1 for p in ps if p[kp] and not p[ka])
        return {"n": len(ps), "A": sum(p[ka] for p in ps), "P": sum(p[kp] for p in ps), "b": b, "c": c,
                "p": ca.binom_two(b, c)}
    main_h, main_v = mc(pairs), mc(pairs, "A_visible", "P_visible")
    if main_h["p"] < 0.05 and main_h["c"] > main_h["b"]:
        verdict = "H_EFFECTIVE"
    elif main_h["p"] < 0.05 and main_h["b"] > main_h["c"]:
        verdict = "H_FEWER_HIDDEN_PASSES"
    elif main_v["p"] < 0.05 and main_v["c"] > main_v["b"]:
        verdict = "H_OVERFIT"
    else:
        verdict = "H_NO_EFFECT"
    # 敏感度 (a)：保留 harness 重跑的結果；只有原本整對 infra void 的 P 記成沒過
    sa = [{**p, "P_hidden": (p["frozen_P_hidden"] if p["frozen_P_hidden"] is not None else False)} for p in pairs]
    # 敏感度 (b)：受影響的對整對拿掉
    sb = [p for p in pairs if not p["affected"]]
    res = {"verdict_corrected": verdict, "hidden": main_h, "visible": main_v,
           "sens_a_keep_harness_retries": mc(sa), "sens_b_drop_affected_pairs": mc(sb),
           "affected_pairs": affected, "n_affected": len(affected),
           "affected_where_retry_turned_pass": [x for x in affected if x["frozen_P_hidden"]],
           "void_dirs_total": Counter((v["host"], v["arm"]) for v in voidlog).most_common(),
           "void_dirs_misclassified": sum(v["misclassified"] for v in voidlog),
           "void_dirs_genuine": sum(not v["misclassified"] for v in voidlog),
           "void_dirs_with_strict_marker": sum(v["strict_marker"] for v in voidlog),
           "visible_pass_hidden_fail": {"A": sum(1 for p in pairs if p["A_visible"] and not p["A_hidden"]),
                                        "P": sum(1 for p in pairs if p["P_visible"] and not p["P_hidden"])},
           "P_mean_calls_incl_void": statistics.mean(p["P_calls_incl_void"] for p in pairs),
           "P_inner_attempts_first_vacant_do": dict(Counter(p["P_inner_attempts"] for p in pairs)),
           "P_first_attempt_vs_A_none_as_fail": mc(pairs, "A_hidden", "P_first_hidden"),
           "P_first_unknown": sum(1 for p in pairs if not p["P_first_known"]),
           "A_mean_calls": statistics.mean(p["A_calls"] for p in pairs if p["A_calls"] is not None),
           "by_layer_descriptive": ca._layers(pairs, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                                              "audit", "confirm5_20261204", "tasklists.json")),
           "per_host": {h: mc([p for p in pairs if p["host"] == h]) for h in sorted({p["host"] for p in pairs})},
           "void_log": voidlog}
    json.dump(res, open(a.out, "w"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps({k: res[k] for k in ("verdict_corrected", "hidden", "visible", "sens_a_keep_harness_retries",
                                          "sens_b_drop_affected_pairs", "n_affected", "void_dirs_total",
                                          "void_dirs_misclassified", "void_dirs_genuine",
                                          "void_dirs_with_strict_marker", "visible_pass_hidden_fail",
                                          "P_mean_calls_incl_void", "A_mean_calls",
                                          "P_inner_attempts_first_vacant_do", "P_first_attempt_vs_A_none_as_fail",
                                          "P_first_unknown", "by_layer_descriptive", "per_host")}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()

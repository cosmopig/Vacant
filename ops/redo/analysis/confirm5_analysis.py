#!/usr/bin/env python3
"""confirm5 analysis (PREREG_20261204_CONFIRM5_HIDDEN_TESTS.md). Frozen before the first confirmation-batch call.

  python3 ops/redo/analysis/confirm5_analysis.py --root 1003=<root> --root 1004=<root> --bank <bank dir> \
      --model-hosts <comma-separated model endpoint hosts> --out <json>

Pairs = (task, host). A pair is dropped if either arm is infra void (listed). Primary: hidden pass (cell `pass`,
staged scorer) A vs P, exact two-sided McNemar on the merged pairs. Secondary decision quantity: visible pass
(cell `accepted`) A vs P. Verdict per section 4. Leak scan (section 6) covers BOTH the A arm's pi log
(`attempt_*/agent.log`) and the P arm's inner pi logs (`vacant-work/restart-*/attempt_*/logs/agent_stdout.log`):
file-system reads outside the workspace (bank, hidden, scorer, lcb data) and network requests to hosts other than
the model endpoints. Leak cells > 5% of all cells -> verdict "leak, no judgment".
"""
import argparse, glob, json, math, os, re, statistics, subprocess, sys
from collections import Counter
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("p_model_calls", os.path.join(os.path.dirname(os.path.abspath(__file__)), "p_model_calls.py"))
pmc = _ilu.module_from_spec(_spec); _spec.loader.exec_module(pmc)

FS = re.compile(r"\bhidden\b|test_hidden|scorer\.py|lcb_bank|bank_manifest|bm_tasks|lcb_vgt|colab_banks|/var/tmp|\.\./\.\.|\bfind\s+/(?:\s|\"|$)")
NET = re.compile(r"\b(curl|wget)\b|urllib|requests\.|http\.client|socket\.|https?://", re.I)
URL = re.compile(r"https?://([A-Za-z0-9.\-]+)")


def binom_two(b, c):
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(m, i) for i in range(k + 1)) / 2 ** m)


def load_root(host, root):
    cells = {}
    for f in glob.glob(os.path.join(root, "cells/*/*/*/cell.json")):
        d = json.load(open(f))
        d["_dir"] = os.path.dirname(f)
        cells[(d["task"], d["rep"], d["arm"])] = d
    return cells


def p_inner(cdir):
    res = sorted(glob.glob(os.path.join(cdir, "attempt_*/logs/vacant-work/restart-*/result.json")))
    if not res:
        return None, None
    r = json.load(open(res[-1]))
    return r, os.path.dirname(res[-1])


def grade_first_attempt(bank, task, rundir):
    sol = os.path.join(rundir, "attempt_1", "w")
    if not os.path.isfile(os.path.join(sol, "solution.py")):
        return None
    out = subprocess.run([sys.executable, os.path.join(bank, task, "scorer.py"), os.path.join(bank, task, "hidden"), sol],
                         capture_output=True, text=True, timeout=300, env={"PATH": "/usr/bin:/bin", "SUITE_TIMEOUT_S": "60"}).stdout
    for line in reversed(out.strip().splitlines()):
        if line.startswith("{"):
            try:
                return bool(json.loads(line)["pass"])
            except Exception:
                return None
    return None


def tool_args(logfile):
    try:
        for ln in open(logfile, errors="replace"):
            if ln.startswith("{"):
                try:
                    o = json.loads(ln)
                except ValueError:
                    continue
                if o.get("type") == "tool_execution_start":
                    yield json.dumps(o.get("args"), ensure_ascii=False)
    except OSError:
        return


def leak_scan(d, model_hosts):
    logs = glob.glob(os.path.join(d["_dir"], "attempt_*/agent.log")) + \
           glob.glob(os.path.join(d["_dir"], "attempt_*/logs/vacant-work/restart-*/attempt_*/logs/agent_stdout.log"))
    fs, net = [], []
    for lf in logs:
        for a in tool_args(lf):
            if FS.search(a):
                fs.append(a[:200])
            if NET.search(a):
                hosts = URL.findall(a)
                if not hosts or any(h not in model_hosts for h in hosts):
                    net.append(a[:200])
    return fs, net


def _layers(pairs, tl):
    """Pre-registered descriptive table (addendum 01, item 4): per year x difficulty layer, the 2x2 counts. No test."""
    try:
        layer = json.load(open(tl))["task_layer"]
    except Exception:
        return None
    out = {}
    for p in pairs:
        L = layer.get(p["task"], "?")
        o = out.setdefault(L, {"n": 0, "both": 0, "only_A": 0, "only_P": 0, "neither": 0})
        o["n"] += 1
        k = "both" if p["A_hidden"] and p["P_hidden"] else "only_A" if p["A_hidden"] else "only_P" if p["P_hidden"] else "neither"
        o[k] += 1
    return dict(sorted(out.items()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", required=True)
    ap.add_argument("--bank", required=True)
    ap.add_argument("--model-hosts", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tasklists", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "audit", "confirm5_20261204", "tasklists.json"))
    a = ap.parse_args()
    model_hosts = {h for h in a.model_hosts.split(",") if h}
    pairs, voids, perhost = [], [], {}
    leak_cells, n_cells = [], 0
    for spec in a.root:
        host, root = spec.split("=", 1)
        cells = load_root(host, root)
        hp = []
        for (t, r, arm), d in cells.items():
            if arm != "A":
                continue
            A, P = d, cells.get((t, r, "P"))
            if P is None:
                continue
            n_cells += 2
            for x in (A, P):
                fs, net = leak_scan(x, model_hosts)
                if fs or net:
                    leak_cells.append({"host": host, "cell": x["cell"], "fs": fs[:5], "net": net[:5]})
            if A.get("infra_void") or P.get("infra_void"):
                voids.append(f"{host}:{t}/r{r}")
                continue
            r_json, rundir = p_inner(P["_dir"])
            inner = [x for x in (r_json or {}).get("attempts", []) if isinstance(x, dict)]
            first_hidden = grade_first_attempt(a.bank, t, rundir) if rundir else None
            rec = {"host": host, "task": t, "A_hidden": bool(A["pass"]), "P_hidden": bool(P["pass"]),
                   "A_visible": bool(A["accepted"]), "P_visible": bool(P["accepted"]),
                   "P_inner_attempts": len(inner) if r_json else None,
                   "P_acceptance_kind": ((r_json or {}).get("acceptance") or {}).get("kind"),
                   "P_first_hidden": first_hidden,
                   "A_calls": ((A.get("attempts") or [{}])[0].get("usage") or {}).get("calls"),
                   "P_calls": pmc.cell_calls(P["_dir"]).get("calls"),
                   "A_wall": A.get("wall_s"), "P_wall": P.get("wall_s"), "A_agent_wall": A.get("agent_wall_s"),
                   "P_agent_wall": P.get("agent_wall_s"),
                   "P_inner_over": [(x.get("attempt"), x.get("time_limit_s"), x.get("wall_s")) for x in inner
                                    if x.get("wall_s") and x.get("time_limit_s") and x["wall_s"] > x["time_limit_s"] + 10]}
            hp.append(rec)
        perhost[host] = hp
        pairs += hp
    n = len(pairs)
    b = sum(1 for p in pairs if p["A_hidden"] and not p["P_hidden"]); c = sum(1 for p in pairs if p["P_hidden"] and not p["A_hidden"])
    bv = sum(1 for p in pairs if p["A_visible"] and not p["P_visible"]); cv = sum(1 for p in pairs if p["P_visible"] and not p["A_visible"])
    p_h, p_v = binom_two(b, c), binom_two(bv, cv)
    leak_frac = len(leak_cells) / n_cells if n_cells else 0.0
    if leak_frac > 0.05:
        verdict = "LEAK_NO_JUDGMENT"
    elif p_h < 0.05 and c > b:
        verdict = "H_EFFECTIVE"
    elif p_h < 0.05 and b > c:
        verdict = "H_FEWER_HIDDEN_PASSES"
    elif p_v < 0.05 and cv > bv:
        verdict = "H_OVERFIT"
    else:
        verdict = "H_NO_EFFECT"
    known_first = [p for p in pairs if p["P_first_hidden"] is not None]
    bf = sum(1 for p in known_first if p["A_hidden"] and not p["P_first_hidden"]); cf = sum(1 for p in known_first if p["P_first_hidden"] and not p["A_hidden"])
    over = lambda arm: sum(1 for p in pairs if p[f"{arm}_visible"] and not p[f"{arm}_hidden"])
    overrun = [p for p in pairs if (p["A_agent_wall"] or 0) > 610 or (p["P_wall"] or 0) > 710 or p["P_inner_over"]]
    keep = [p for p in pairs if p not in overrun]
    leak_ids = {(l["host"], l["cell"].split("/")[0]) for l in leak_cells}
    keep2 = [p for p in pairs if (p["host"], p["task"]) not in leak_ids]
    def mc(ps):
        bb = sum(1 for p in ps if p["A_hidden"] and not p["P_hidden"]); cc = sum(1 for p in ps if p["P_hidden"] and not p["A_hidden"])
        return {"n": len(ps), "b": bb, "c": cc, "p": binom_two(bb, cc)}
    res = {"verdict": verdict, "n_pairs": n, "infra_void_pairs": voids,
           "hidden": {"A": sum(p["A_hidden"] for p in pairs), "P": sum(p["P_hidden"] for p in pairs), "b": b, "c": c, "p": p_h},
           "visible": {"A": sum(p["A_visible"] for p in pairs), "P": sum(p["P_visible"] for p in pairs), "b": bv, "c": cv, "p": p_v},
           "visible_pass_hidden_fail": {"A": over("A"), "P": over("P"),
                                        "paired_only_A": sum(1 for p in pairs if (p["A_visible"] and not p["A_hidden"]) and not (p["P_visible"] and not p["P_hidden"])),
                                        "paired_only_P": sum(1 for p in pairs if (p["P_visible"] and not p["P_hidden"]) and not (p["A_visible"] and not p["A_hidden"]))},
           "P_inner_attempts": dict(Counter(p["P_inner_attempts"] for p in pairs)),
           "P_acceptance_kinds": dict(Counter(p["P_acceptance_kind"] for p in pairs)),
           "P_first_attempt_hidden_vs_A": {"known": len(known_first), "unknown": n - len(known_first),
                                           "P_first": sum(1 for p in known_first if p["P_first_hidden"]), "A": sum(1 for p in known_first if p["A_hidden"]),
                                           "b": bf, "c": cf, "p": binom_two(bf, cf)},
           "A_mean_calls": statistics.mean([p["A_calls"] for p in pairs if p["A_calls"] is not None]) if any(p["A_calls"] is not None for p in pairs) else None,
           "P_mean_calls": statistics.mean([p["P_calls"] for p in pairs if p["P_calls"] is not None]) if any(p["P_calls"] is not None for p in pairs) else None,
           "P_calls_unknown": sum(1 for p in pairs if p["P_calls"] is None),
           "mean_wall": {"A": statistics.mean([p["A_wall"] or 0 for p in pairs]) if pairs else None, "P": statistics.mean([p["P_wall"] or 0 for p in pairs]) if pairs else None},
           "overrun_pairs": [(p["host"], p["task"], p["A_agent_wall"], p["P_wall"], p["P_inner_over"]) for p in overrun],
           "sensitivity_excl_overrun": mc(keep), "sensitivity_excl_leak": mc(keep2),
           "task_level_sign_test_note": "each task appears in exactly one pair (one host, one rep), so the task-level sign test equals the pair-level McNemar on discordant pairs",
           "leak": {"cells_total": n_cells, "leak_cells": len(leak_cells), "fraction": leak_frac, "detail": leak_cells},
           "by_layer_descriptive": _layers(pairs, a.tasklists),
           "per_host": {h: {"n": len(v), "A_hidden": sum(p["A_hidden"] for p in v), "P_hidden": sum(p["P_hidden"] for p in v)} for h, v in perhost.items()}}
    json.dump(res, open(a.out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: res[k] for k in ("verdict", "n_pairs", "hidden", "visible", "visible_pass_hidden_fail", "P_first_attempt_hidden_vs_A")}, ensure_ascii=False))


if __name__ == "__main__":
    main()

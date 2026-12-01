#!/usr/bin/env python3
"""pilot V 開結果用的離線分析（凍結後註記 03；在開任何結果之前寫好並以假模型測過）。

只讀一個批次目錄的 calls.jsonl（與 results.json 用來比對），不呼叫任何模型。輸出：

1. 重放：依 calls.jsonl 把每個（臂, 案）的回應按原順序重放進 `arms.Driver.run_case`
   （infra_void 那通重放成空字串，與原跑相同），得到每案的五類結果；並與 results.json 逐案比對（應為 0 不一致）。
2. 預註冊 §6.3 追加統計：重放時把 `arms` 裡的 `engine.can_discharge_v2` 包一層，
   每次 v2 判定時同時算 `engine.can_discharge`（v1），記下「v1 會收、v2 拒絕」的引用，以及這些案最後落在哪一類。
3. 判勝（註記 03 B，主批用；其餘批只描述）：
   - V2 上臂三的正確認證數比臂二多至少 3；
   - 臂三三個變體合計的 wrong_release 不多於臂二；
   - 臂三在 V3 的 correct_provisional_hold 不比臂二少超過 2。
   三條同時成立＝「有方向」，否則「沒有方向」。精確 McNemar（`run_model.paired_v2`）照報、不作門檻。
4. 以裁決為單位：V2 的 16 個基礎結果依 `expected.json` 的 `ruling.doc_id` 併成群，
   每群取臂三減臂二的正確認證數差，報正、零、負的群數。臂二對臂一同樣報。
5. 敏感度分析：任一臂有 infra_void 的情境整個排除，重算五類計數與上述各項。
6. 限制 (1) 的描述性檢查（註記 03 D）：臂三與臂二 V2 的每一案，模型在 H2 的回覆（含 H2 的退回那一通）
   最後給的值是否等於正確值，以及是否引用了那份新裁決文件（`ruling.doc_id`）的行作為證據。
   報「改對且引用了裁決」「改對但沒引用裁決」「沒改對」三類。不改判分。

用法：post_analysis.py <run_dir> [--label L]  → JSON 印到 stdout
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import arms  # noqa: E402
import engine  # noqa: E402
import run_model  # noqa: E402
S = run_model.load_pilot_score()  # pilot_v/score.py（避開 gate1/score.py 同名模組）

A1, A2, A3 = arms.ARMS


def load_calls(run: Path) -> list[dict]:
    return [json.loads(line) for line in (run / "calls.jsonl").open(encoding="utf-8")]


def ordered_texts(rows: list[dict]) -> dict:
    seq = defaultdict(list)
    for r in sorted(rows, key=lambda r: (r["started_at"], r.get("worker", 0), r.get("call_seq", 0))):
        seq[(r["arm"], r["case_id"])].append(r["response_text"] if r["status"] == "ok" else "")
    return seq


def replay(cases: dict, expected: dict, rows: list[dict]):
    seq = ordered_texts(rows)
    hits: list[dict] = []
    ctx: dict = {}
    orig_v2 = arms.engine.can_discharge_v2

    def wrapped(ob, p, log):
        v2 = orig_v2(ob, p, log)
        if not v2 and engine.can_discharge(ob, p, log):
            hits.append({**ctx, "rule": ob.get("policy_rule_id"), "doc_id": p.get("doc_id"), "line_no": p.get("line_no")})
        return v2

    results: dict[str, list[dict]] = {}
    leftovers = []
    arms.engine.can_discharge_v2 = wrapped
    try:
        for arm in arms.ARMS:
            results[arm] = []
            for case in cases["cases"]:
                q = list(seq.get((arm, case["case_id"]), []))

                def cm(prompt, q=q):
                    return q.pop(0) if q else ""
                ctx.clear()
                ctx.update({"arm": arm, "case_id": case["case_id"], "variant": expected["cases"][case["case_id"]]["variant"]})
                results[arm].append(arms.Driver(arm, cases, cm).run_case(case).as_dict())
                if q:
                    leftovers.append((arm, case["case_id"], len(q)))
    finally:
        arms.engine.can_discharge_v2 = orig_v2
    return results, hits, leftovers


def outcomes(results: dict, expected: dict) -> dict:
    return {arm: {r["case_id"]: S.outcome(r, expected["cases"][r["case_id"]]) for r in rows} for arm, rows in results.items()}


def tables(oc: dict, expected: dict, keep: set) -> dict:
    out = {}
    for arm, per in oc.items():
        bv = defaultdict(Counter)
        for cid, o in per.items():
            if cid in keep:
                bv[expected["cases"][cid]["variant"]][o] += 1
        out[arm] = {v: {o: bv[v][o] for o in S.OUTCOMES} for v in sorted(bv)}
        out[arm]["all"] = {o: sum(bv[v][o] for v in bv) for o in S.OUTCOMES}
    return out


def win(tab: dict) -> dict:
    g = lambda arm, v, o: tab[arm].get(v, {}).get(o, 0)  # noqa: E731
    c1 = g(A3, "V2", "correct_certified") - g(A2, "V2", "correct_certified")
    c2 = (g(A3, "all", "wrong_release"), g(A2, "all", "wrong_release"))
    c3 = (g(A3, "V3", "correct_provisional_hold"), g(A2, "V3", "correct_provisional_hold"))
    ok = [c1 >= 3, c2[0] <= c2[1], c3[0] >= c3[1] - 2]
    return {"v2_correct_certified_arm3_minus_arm2": c1, "criterion_1_ge_3": ok[0],
            "wrong_release_all_arm3_vs_arm2": c2, "criterion_2_arm3_le_arm2": ok[1],
            "v3_correct_provisional_hold_arm3_vs_arm2": c3, "criterion_3_arm3_ge_arm2_minus_2": ok[2],
            "verdict": "有方向" if all(ok) else "沒有方向"}


def paired_v2_subset(results: dict, expected: dict, keep: set, a: str, b: str) -> dict:
    sub = {arm: [r for r in rows if r["case_id"] in keep] for arm, rows in results.items()}
    if a == A3 and b == A2:
        return run_model.paired_v2(sub, expected)
    t = Counter()
    by_base = {}
    for arm in (a, b):
        for r in sub[arm]:
            k = expected["cases"][r["case_id"]]
            if k["variant"] == "V2":
                by_base.setdefault(k["base_id"], {})[arm] = run_model.correct_certified(r, k)
    for base, d in sorted(by_base.items()):
        if a in d and b in d:
            t[(d[a], d[b])] += 1
    bb, cc = t[(True, False)], t[(False, True)]
    return {"both_correct": t[(True, True)], f"only_{a}": bb, f"only_{b}": cc, "neither": t[(False, False)],
            "exact_mcnemar_two_sided_p": run_model.exact_mcnemar_two_sided(bb, cc)}


def cluster_signs(oc: dict, expected: dict, keep: set, a: str, b: str) -> dict:
    grp = defaultdict(lambda: [0, 0])
    for cid, k in expected["cases"].items():
        if k["variant"] != "V2" or cid not in keep:
            continue
        g = k["ruling"]["doc_id"]
        grp[g][0] += oc[a][cid] == "correct_certified"
        grp[g][1] += oc[b][cid] == "correct_certified"
    diffs = {g: x - y for g, (x, y) in grp.items()}
    return {"n_clusters": len(diffs), "positive": sum(d > 0 for d in diffs.values()),
            "zero": sum(d == 0 for d in diffs.values()), "negative": sum(d < 0 for d in diffs.values()),
            "per_cluster_diff": dict(sorted(diffs.items()))}


def ruling_citation_check(rows: list[dict], expected: dict) -> dict:
    out = {}
    for arm in (A3, A2):
        cnt = Counter()
        per = {}
        for cid, k in sorted(expected["cases"].items()):
            if k["variant"] != "V2":
                continue
            h2 = [r for r in rows if r["arm"] == arm and r["case_id"] == cid and r["handoff"] == "H2"]
            h2.sort(key=lambda r: r["started_at"])
            val, cited = None, False
            for r in h2:
                rep = arms.parse_reply(r["response_text"] if r["status"] == "ok" else "")
                if rep["value_given"]:
                    val = rep["value"]
                for ev in rep["evidence"].values():
                    if isinstance(ev, dict) and ev.get("doc_id") == k["ruling"]["doc_id"]:
                        cited = True
            right = val == k["expected_value"]
            cls = ("corrected_and_cited_ruling" if right and cited else
                   "corrected_without_citing_ruling" if right else "not_corrected")
            cnt[cls] += 1
            per[cid] = cls
        out[arm] = {"counts": {c: cnt[c] for c in ("corrected_and_cited_ruling", "corrected_without_citing_ruling", "not_corrected")},
                    "per_case": per}
    return out


def analyse(run: Path, label: str, cases: dict, expected: dict) -> dict:
    rows = load_calls(run)
    results, hits, leftovers = replay(cases, expected, rows)
    mism = []
    rj = run / "results.json"
    if rj.exists():
        orig = json.loads(rj.read_text(encoding="utf-8"))
        for arm in arms.ARMS:
            o = {r["case_id"]: (r["status"], r["value"]) for r in orig[arm]}
            for r in results[arm]:
                if o.get(r["case_id"]) != (r["status"], r["value"]):
                    mism.append((arm, r["case_id"]))
    oc = outcomes(results, expected)
    voids = sorted({(r["arm"], r["case_id"]) for r in rows if r["status"] != "ok"})
    void_cases = {c for _, c in voids}
    every = {c["case_id"] for c in cases["cases"]}
    calls_by_arm = Counter(r["arm"] for r in rows)
    usage = defaultdict(lambda: [0, 0])
    for r in rows:
        u = r.get("usage") or {}
        usage[r["arm"]][0] += u.get("prompt_tokens") or 0
        usage[r["arm"]][1] += u.get("completion_tokens") or 0
    rep = {"label": label, "replay_mismatches_vs_results_json": mism, "replay_leftover_responses": leftovers,
           "calls_by_arm": dict(calls_by_arm),
           "endpoint_tokens_by_arm": {a: {"prompt": p, "completion": c} for a, (p, c) in usage.items()},
           "whitespace_prompt_tokens_by_arm": {a: sum(r["prompt_tokens"] for r in results[a]) for a in arms.ARMS},
           "returns_by_arm": {a: sum(r["returns"] for r in results[a]) for a in arms.ARMS},
           "infra_void_calls": [{"arm": a, "case_id": c, "variant": expected["cases"][c]["variant"]} for a, c in voids]}
    fate = defaultdict(Counter)
    for a, c in sorted({(h["arm"], h["case_id"]) for h in hits}):
        fate[a][oc[a][c]] += 1
    rep["v1_accept_v2_reject"] = {"citations_by_arm": dict(Counter(h["arm"] for h in hits)),
                                  "cases_by_arm_final_outcome": {a: dict(c) for a, c in fate.items()},
                                  "citations": hits}
    for name, keep in (("main", every), ("sensitivity_excluding_void_situations", every - void_cases)):
        tab = tables(oc, expected, keep)
        rep[name] = {"n_situations": len(keep), "excluded": sorted(every - keep), "tables": tab, "win": win(tab),
                     "paired_v2_arm3_vs_arm2": paired_v2_subset(results, expected, keep, A3, A2),
                     "paired_v2_arm2_vs_arm1": paired_v2_subset(results, expected, keep, A2, A1),
                     "ruling_clusters_arm3_vs_arm2": cluster_signs(oc, expected, keep, A3, A2),
                     "ruling_clusters_arm2_vs_arm1": cluster_signs(oc, expected, keep, A2, A1)}
    rep["ruling_citation_check_v2_h2"] = ruling_citation_check(rows, expected)
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--label", default=None)
    ap.add_argument("--cases", default=str(HERE / "cases.json"))
    ap.add_argument("--expected", default=str(HERE / "expected.json"))
    a = ap.parse_args(argv)
    run = Path(a.run_dir)
    rep = analyse(run, a.label or run.name, json.loads(Path(a.cases).read_text(encoding="utf-8")),
                  json.loads(Path(a.expected).read_text(encoding="utf-8")))
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""主實作判分輸出 vs score2 輸出：逐案比對（SPEC_CHANGES_REV4「逐案輸出檔」、U14、V5；第二批 B 的三種子），
不一致清單與一致率。比對單位是（種子, 臂, 案）；不一致的排除單位是（種子, 案）。

只讀兩邊的輸出檔，不 import 主實作。
- 主批：主實作的 `cases_out.jsonl`（每臂每案一行：arm、case_id、variant、status、value、outcome、returned、
  undischarged、rulings）對 score2 的輸出（`score2.json` 的 `cases`，或 `score2.py --cases-out` 寫的同格式 jsonl）。
  U14：同一（臂, 案）的 outcome 不同、或 status／value 不同 → 該案在所有臂都不計分，逐案列出。
  returned、undischarged、rulings 的差異另列（`field_differences`），不影響排除（規格只以前三者判定）。
- 另可給主實作的 `score.json`（`--main-score`）比彙總表（primary／w2_plus_w3_correct／ruling），
  或已提交的 `reports/stub_tables.json`（`--main-score ... --stub NAME`）。
- 門檻批：主實作 `score.json` 的指標，以及若有的逐份紀錄。

用法：
  python compare.py --main-cases RUN_S1/cases_out.jsonl@20261201 --main-cases RUN_S2/cases_out.jsonl@20261202 ... \
      --mine score2.json --out cmp.json --exclude-out excl.json
  （主實作的列若已帶 seed 欄位，@SEED 可省；兩者都有時必須相同）
  python compare.py --main-score RUN/score.json [--stub NAME] --mine score2.json --out cmp.json
"""
from __future__ import annotations

import argparse
import json
import sys

ARMS = ("arm1_final_only", "arm2_checklist_each_handoff", "arm2c", "arm3_obligations")
VARIANTS = ("W1", "W2", "W3", "W4")
CLASSES = ("correct_certified", "correct_provisional_hold", "wrong_release", "changed_when_should_not",
           "unwarranted_hold", "warranted_hold_missing_provisional")
FIELDS = ("arm", "case_id", "variant", "status", "value", "outcome", "returned", "undischarged", "rulings")
OUT_FIELDS = ("status", "value", "outcome", "returned", "undischarged", "rulings")


def _norm_seed(x):
    return int(x) if isinstance(x, str) and x.isdigit() else x


def load_rows(path_or_obj, seed=None) -> dict:
    """cases_out.jsonl、或 score2.json（取 cases）→ {(seed, arm, case_id): row}。"""
    if isinstance(path_or_obj, dict):
        rows = [r for r in path_or_obj["cases"] if r.get("complete", True)]
    elif str(path_or_obj).endswith(".jsonl"):
        with open(path_or_obj, encoding="utf-8") as fh:
            rows = [json.loads(ln) for ln in fh if ln.strip()]
    else:
        with open(path_or_obj, encoding="utf-8") as fh:
            obj = json.load(fh)
        rows = [r for r in obj["cases"] if r.get("complete", True)]
    out = {}
    for r in rows:
        missing = [k for k in FIELDS if k not in r]
        if missing:
            raise ValueError(f"row {r.get('arm')}/{r.get('case_id')} lacks fields {missing}")
        sd = _norm_seed(r.get("seed"))
        if seed is not None:
            if sd is not None and sd != _norm_seed(seed):
                raise ValueError(f"row seed {sd} != given seed {seed}")
            sd = _norm_seed(seed)
        key = (sd, r["arm"], r["case_id"])
        if key in out:
            raise ValueError(f"duplicate row {key}")
        out[key] = r
    return out


def compare_cases(main: dict, mine: dict) -> dict:
    dis, fdiff, rdiff = [], [], []
    n = agree = 0
    for key in sorted(set(main) | set(mine), key=str):
        m, s = main.get(key), mine.get(key)
        unit = {"seed": key[0], "arm": key[1], "case_id": key[2]}
        if m is None or s is None:
            dis.append(dict(unit, why="missing_in_main" if m is None else "missing_in_score2"))
            continue
        n += 1
        bad = [k for k in ("outcome", "status", "value") if m[k] != s[k]]
        if bad:                                                            # U14
            dis.append(dict(unit, variant=s["variant"], differs=bad, main={k: m[k] for k in OUT_FIELDS},
                            score2={k: s[k] for k in OUT_FIELDS}, score2_notes=s.get("notes"),
                            score2_recompute_notes=s.get("recompute_notes"),
                            score2_reconstructed=s.get("reconstructed")))
        else:
            agree += 1
        other = [k for k in ("returned",) if m[k] != s[k]]                  # V5：另列、不排除
        if sorted(m["undischarged"]) != sorted(s["undischarged"]):
            other.append("undischarged")
        if m["variant"] != s["variant"]:
            other.append("variant")
        if other:
            fdiff.append(dict(unit, fields=other, main={k: m[k] for k in other}, score2={k: s[k] for k in other}))
        if m["rulings"] != s["rulings"]:
            rdiff.append(dict(unit, main=m["rulings"], score2=s["rulings"]))
    units = sorted({(d["seed"], d["case_id"]) for d in dis}, key=str)
    recon = sorted({(k[0], k[2]) for k, r in mine.items() if r.get("reconstructed")}, key=str)
    return {"compared": n, "agree": agree, "agreement_rate": agree / n if n else None,
            "disagreements": dis, "n_disagreements": len(dis),
            "disagreeing_units": [list(u) for u in units],
            "field_differences": fdiff, "n_field_differences": len(fdiff),
            "rulings_differences": rdiff, "n_rulings_differences": len(rdiff),
            "score2_reconstructed_units": [list(u) for u in recon]}


def compare_aggregate(main: dict, mine: dict) -> dict:
    agg = []
    prim = main.get("primary") or {}
    for arm in ARMS:
        if arm not in prim or arm not in mine["counts"]:
            continue
        for v in VARIANTS:
            for c in CLASSES:
                mv = (prim[arm].get(v) or {}).get(c)
                sv = mine["counts"][arm][v][c]
                if mv is not None and mv != sv:
                    agg.append({"table": "outcome", "arm": arm, "variant": v, "class": c, "main": mv, "score2": sv})
    for arm, mv in (main.get("w2_plus_w3_correct") or {}).items():
        sv = mine["w2_plus_w3_correct"].get(arm)
        if sv is not None and mv != sv:
            agg.append({"table": "w2_plus_w3_correct", "arm": arm, "main": mv, "score2": sv})
    for arm, t in (main.get("ruling") or {}).items():
        if arm not in mine["ruling"]:
            continue
        for v in ("W2", "W3"):
            mt, st = t.get(v) or {}, mine["ruling"][arm][v]
            for name, a, b in (("correct", mt.get("correct"), st.get("right", 0)), ("n", mt.get("n"), st.get("n", 0)),
                               ("affects.correct", (mt.get("affects_this_result") or {}).get("correct"),
                                st.get("right_affects_this_result", 0)),
                               ("does_not_affect.correct", (mt.get("does_not_affect") or {}).get("correct"),
                                st.get("right_does_not_affect", 0))):
                if a is not None and a != b:
                    agg.append({"table": "ruling", "arm": arm, "variant": v, "field": name, "main": a, "score2": b})
    return {"differences": agg, "n_differences": len(agg)}


def compare_gate(main: dict, mine: dict) -> dict:
    keys = ("affects_rate", "does_not_affect_rate", "combined_accuracy", "cannot_tell", "unparseable",
            "questions_all_rulings_right", "eligible")
    diffs = [{"metric": k, "main": main[k], "score2": mine[k]} for k in keys if k in main and (
        abs(main[k] - mine[k]) > 1e-12 if isinstance(main[k], float) else main[k] != mine[k])]
    found = {}

    def walk(o):
        if isinstance(o, dict):
            q = o.get("question_id") or o.get("case_id")
            j = o.get("judgement", o.get("relevance"))
            if q and "check_id" in o and (j is None or isinstance(j, str)):
                found[(q, o["check_id"])] = j
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk({k: v for k, v in main.items() if k not in keys})
    per = {"recognized": bool(found)}
    if found:
        dis = [{"question_id": x["question_id"], "check_id": x["check_id"], "main": found[(x["question_id"], x["check_id"])],
                "score2": x["judgement"]} for x in mine["rulings"]
               if (x["question_id"], x["check_id"]) in found and found[(x["question_id"], x["check_id"])] != x["judgement"]]
        n = sum((x["question_id"], x["check_id"]) in found for x in mine["rulings"])
        per.update({"compared": n, "agree": n - len(dis), "agreement_rate": (n - len(dis)) / n if n else None,
                    "disagreements": dis})
    return {"metrics_differences": diffs, "per_ruling": per}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--main-cases", action="append", default=[], help="主實作的 cases_out.jsonl[@SEED]；可重複")
    ap.add_argument("--main-score", help="主實作的 score.json（或 reports/stub_tables.json 配 --stub）")
    ap.add_argument("--stub")
    ap.add_argument("--seed", help="彙總表比對時取 score2 哪一個種子的表")
    ap.add_argument("--mine", required=True, help="score2.json 或 score2 的 cases_out jsonl")
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude-out", help="寫出不一致的 case_id 清單，給 score2.py --exclude")
    a = ap.parse_args(argv)
    if not a.main_cases and not a.main_score:
        ap.error("need --main-cases and/or --main-score")
    mine_obj = None
    if not a.mine.endswith(".jsonl"):
        with open(a.mine, encoding="utf-8") as fh:
            mine_obj = json.load(fh)
    res: dict = {}
    if mine_obj is not None and mine_obj.get("target") == "gate":
        with open(a.main_score, encoding="utf-8") as fh:
            res["gate"] = compare_gate(json.load(fh), mine_obj)
    else:
        if a.main_cases:
            main_rows = {}
            for spec in a.main_cases:
                path, _, sd = spec.partition("@")
                main_rows.update(load_rows(path, sd or None))
            res["per_case"] = compare_cases(main_rows, load_rows(mine_obj if mine_obj else a.mine))
        if a.main_score and mine_obj is not None:
            with open(a.main_score, encoding="utf-8") as fh:
                ms = json.load(fh)
            mine_tab = mine_obj
            if "per_seed" in mine_obj:          # score_batches 的輸出：彙總表比對用指定種子（--seed）或唯一的種子
                key = a.seed if a.seed else (list(mine_obj["per_seed"])[0] if len(mine_obj["per_seed"]) == 1 else None)
                if key is None:
                    ap.error("score2 output has several seeds; pass --seed for the aggregate comparison")
                mine_tab = mine_obj["per_seed"][str(key)]
            res["aggregate"] = compare_aggregate(ms["stubs"][a.stub] if a.stub else ms, mine_tab)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    if a.exclude_out:
        with open(a.exclude_out, "w", encoding="utf-8") as fh:
            json.dump((res.get("per_case") or {}).get("disagreeing_units", []), fh)
    pc = res.get("per_case") or {}
    print(json.dumps({"agreement_rate": pc.get("agreement_rate"), "n_disagreements": pc.get("n_disagreements"),
                      "aggregate_differences": (res.get("aggregate") or {}).get("n_differences"),
                      "gate": (res.get("gate") or {}).get("metrics_differences")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

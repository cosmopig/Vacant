"""主實作判分輸出 vs score2 輸出：逐案、逐份比對，列出不一致清單與一致率（PREREG_PILOT_W_DRAFT.md §6）。

只讀兩邊的輸出檔，不 import 主實作。主實作的逐案格式在寫這支時沒有樣本（repo 裡只有彙總的
reports/stub_tables.json），所以逐案記錄用寬鬆的辨識：任何同時帶 `case_id` 與結果類別欄位
（outcome／class／category／result_class）的物件；臂取自物件的 `arm` 欄位，或它所在的上層鍵名。
認不出來時照實輸出 `per_case.recognized = false`，不猜。

用法：
  python compare.py --main MAIN_score.json --mine score2.json [--stub NAME] --out cmp.json [--exclude-out excl.json]
  （--stub：主實作檔是 reports/stub_tables.json 時，指定比哪一個假模型）
"""
from __future__ import annotations

import argparse
import json
import sys

ARMS = ("arm1_final_only", "arm2_checklist_each_handoff", "arm2c", "arm3_obligations")
VARIANTS = ("W1", "W2", "W3", "W4")
CLASSES = ("correct_certified", "correct_provisional_hold", "wrong_release", "changed_when_should_not",
           "unwarranted_hold", "warranted_hold_missing_provisional")
OUTCOME_KEYS = ("outcome", "class", "category", "result_class")
STATUS_KEYS = ("status", "released_status", "release_status")
VALUE_KEYS = ("value", "released_value", "release_value")


def _walk(o, arm=None, out=None):
    out = [] if out is None else out
    if isinstance(o, dict):
        here_arm = o.get("arm") if isinstance(o.get("arm"), str) else arm
        if "case_id" in o and any(k in o and isinstance(o[k], str) for k in OUTCOME_KEYS):
            out.append((here_arm, o))
        for k, v in o.items():
            _walk(v, k if k in ARMS or k == "gate_ability" else here_arm, out)
    elif isinstance(o, list):
        for v in o:
            _walk(v, arm, out)
    return out


def _first(d: dict, keys):
    for k in keys:
        if k in d:
            return d[k]
    return None


def main_cases(main: dict) -> dict:
    recs = {}
    for arm, o in _walk(main.get("results", main)):
        if arm is None:
            continue
        recs[(arm, o["case_id"])] = {"outcome": _first(o, OUTCOME_KEYS), "status": _first(o, STATUS_KEYS),
                                     "value": _first(o, VALUE_KEYS)}
    return recs


def compare_arms(main: dict, mine: dict) -> dict:
    out = {"per_case": {}, "aggregate": {}}
    mc = main_cases(main)
    my = {(r["arm"], r["case_id"]): r for r in mine["cases"] if r.get("complete")}
    if mc:
        dis = []
        n = agree = 0
        for key, r in sorted(my.items()):
            m = mc.get(key)
            if m is None:
                dis.append({"arm": key[0], "case_id": key[1], "main": None, "score2": r["outcome"],
                            "why": "missing_in_main"})
                continue
            n += 1
            same = m["outcome"] == r["outcome"]
            if same and m["status"] is not None and m["status"] != r["status"]:
                same = False
            if same:
                agree += 1
            else:
                dis.append({"arm": key[0], "case_id": key[1], "variant": r["variant"], "kind": r["kind"],
                            "main": m, "score2": {"outcome": r["outcome"], "status": r["status"],
                                                  "value": r["value"]},
                            "score2_pending_checks": r["pending_checks"],
                            "score2_affecting_rulings": r["affecting_rulings"],
                            "score2_recompute_notes": r["recompute_notes"],
                            "score2_parse": [p["parse"] for p in r["parse"]]})
        extra = sorted(k for k in mc if k not in my)
        out["per_case"] = {"recognized": True, "compared": n, "agree": agree,
                           "agreement_rate": agree / n if n else None, "disagreements": dis,
                           "only_in_main": [list(k) for k in extra],
                           "disagreeing_case_ids": sorted({d["case_id"] for d in dis})}
    else:
        out["per_case"] = {"recognized": False,
                           "note": "主實作檔裡找不到同時帶 case_id 與 outcome/class/category 的逐案記錄；只做彙總比對"}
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
            pairs = [("correct", mt.get("correct"), st.get("right", 0)), ("n", mt.get("n"), st.get("n", 0)),
                     ("cannot_tell", mt.get("cannot_tell"), st.get("cannot_tell", 0)),
                     ("no_valid_judgement", mt.get("no_valid_judgement"), st.get("no_valid_judgement", 0)),
                     ("affects.correct", (mt.get("affects_this_result") or {}).get("correct"),
                      st.get("right_affects_this_result", 0)),
                     ("does_not_affect.correct", (mt.get("does_not_affect") or {}).get("correct"),
                      st.get("right_does_not_affect", 0))]
            for name, a, b in pairs:
                if a is not None and a != b:
                    agg.append({"table": "ruling", "arm": arm, "variant": v, "field": name, "main": a, "score2": b})
    out["aggregate"] = {"differences": agg, "n_differences": len(agg)}
    return out


def compare_gate(main: dict, mine: dict) -> dict:
    keys = ("affects_rate", "does_not_affect_rate", "combined_accuracy", "cannot_tell", "unparseable",
            "questions_all_rulings_right", "eligible")
    diffs = []
    for k in keys:
        if k in main and (main[k] != mine[k] if not isinstance(main[k], float)
                          else abs(main[k] - mine[k]) > 1e-12):
            diffs.append({"metric": k, "main": main[k], "score2": mine[k]})
    # 逐份：任何帶 check_id 與 (question_id 或 case_id) 與 judgement/relevance 的物件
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
        dis = []
        n = agree = 0
        for x in mine["rulings"]:
            key = (x["question_id"], x["check_id"])
            if key not in found:
                continue
            n += 1
            if found[key] == x["judgement"]:
                agree += 1
            else:
                dis.append({"question_id": key[0], "check_id": key[1], "main": found[key], "score2": x["judgement"]})
        per.update({"compared": n, "agree": agree, "agreement_rate": agree / n if n else None, "disagreements": dis})
    return {"metrics_differences": diffs, "per_ruling": per}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--main", required=True)
    ap.add_argument("--mine", required=True)
    ap.add_argument("--stub")
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude-out", help="寫出不一致的 case_id 清單，給 score2.py --exclude")
    a = ap.parse_args(argv)
    with open(a.main, encoding="utf-8") as fh:
        main_obj = json.load(fh)
    with open(a.mine, encoding="utf-8") as fh:
        mine = json.load(fh)
    if a.stub:
        main_obj = main_obj["stubs"][a.stub]
    res = compare_gate(main_obj, mine) if mine.get("target") == "gate" else compare_arms(main_obj, mine)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    if a.exclude_out and mine.get("target") != "gate":
        with open(a.exclude_out, "w", encoding="utf-8") as fh:
            json.dump(res["per_case"].get("disagreeing_case_ids", []), fh)
    pc = res.get("per_case") or res.get("per_ruling") or {}
    print(json.dumps({"agreement_rate": pc.get("agreement_rate"), "recognized": pc.get("recognized"),
                      "aggregate_differences": (res.get("aggregate") or {}).get("n_differences"),
                      "metrics_differences": res.get("metrics_differences")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

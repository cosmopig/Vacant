"""Ability gate: can the model judge a ruling's effect when the evidence is already found?

One call per question with an injectable call_model(prompt) -> str (the same contract as pw_arms;
pw_run_model.py supplies the real-endpoint one). Writes calls.jsonl (the main batch's call-record
fields) and score.json.

A question's judgement: unparseable if the reply has no valid relevance for every check;
cannot_tell if any check is cannot_tell; otherwise affects_this_result / does_not_affect when every
check agrees, mixed if they do not. W2 is correct iff affects_this_result, W3 iff does_not_affect.

eligible (fixed before any run) = combined accuracy >= 0.70 and W2 >= 0.50 and W3 >= 0.50.

No model is called by this file. Usage (stubs only):
  python pilot_w/gate_ability/run_gate.py --stub oracle --out-dir DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import string
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PW = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(PW))
sys.path.insert(0, PW)

import pw_arms  # noqa: E402
import pw_checker  # noqa: E402

ARM = "gate_ability"
RULE = {"combined_min": 0.70, "per_variant_min": 0.50}
STUBS = ("oracle", "always_affects", "always_does_not_affect", "always_cannot_tell")
WANT = {"W2": "affects_this_result", "W3": "does_not_affect"}


def load(name: str) -> dict:
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return json.load(fh)


def render(q: dict) -> str:
    """No timestamps: in pw_build every W2 draft is the evening report and every W3 draft the
    morning one, so a publication time would answer the question without reading the ruling."""
    with open(os.path.join(HERE, "prompt.txt"), encoding="utf-8") as fh:
        t = string.Template(fh.read())
    d = q["draft"]
    rulings = []
    for r in q["rulings"]:
        rulings.append(f"=== jury communique {r['doc_id']} ===")
        rulings += [f"{x['line_no']:>3}| {x['text']}" for x in r["lines"]]
    return t.substitute(
        question_id=q["question_id"], race_name=q["race_name"], stage_no=q["stage_no"], bib=q["bib"],
        rider_name=q["rider_name"], source_doc_id=d["source_doc_id"],
        draft=pw_arms.fmt_value(d["value"]),
        result_lines="\n".join(f"{x['line_no']:>3}| {x['text']}" for x in q["result_lines"]),
        rulings="\n".join(rulings), checks="\n".join(f"- {r['check_id']}" for r in q["rulings"]))


def judge(q: dict, text: str) -> tuple[str, dict]:
    ev = pw_arms.parse_reply(text) or {}
    rel = {}
    for r in q["rulings"]:
        item = ev.get(r["check_id"])
        v = item.get("relevance") if isinstance(item, dict) else None
        rel[r["check_id"]] = v if v in pw_checker.RELEVANCE else None
    vals = set(rel.values())
    if None in vals:
        return "unparseable", rel
    if "cannot_tell" in vals:
        return "cannot_tell", rel
    return (vals.pop() if len(vals) == 1 else "mixed"), rel


def run(cases: dict, call_model) -> tuple[list[dict], list[dict]]:
    answers, calls = [], []
    for q in cases["questions"]:
        prompt = render(q)
        calls.append({"arm": ARM, "case_id": q["question_id"], "handoff": "gate", "call": "gate",
                      "prompt_chars": len(prompt), "prompt_bytes": len(prompt.encode("utf-8")),
                      "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest()})
        j, rel = judge(q, call_model(prompt))
        answers.append({"question_id": q["question_id"], "judgement": j, "relevance": rel})
    return answers, calls


def score(answers: list[dict], expected: dict) -> dict:
    keys = expected["questions"]
    n = {v: sum(1 for k in keys.values() if k["variant"] == v) for v in WANT}
    ok = {v: sum(1 for a in answers if keys[a["question_id"]]["variant"] == v and a["judgement"] == WANT[v])
          for v in WANT}
    w2, w3 = ok["W2"] / n["W2"], ok["W3"] / n["W3"]
    comb = (ok["W2"] + ok["W3"]) / (n["W2"] + n["W3"])
    return {"n": n, "correct": ok,
            "w2_affects_rate": w2, "w3_does_not_affect_rate": w3, "combined_accuracy": comb,
            "cannot_tell": sum(1 for a in answers if a["judgement"] == "cannot_tell"),
            "unparseable": sum(1 for a in answers if a["judgement"] == "unparseable"),
            "mixed": sum(1 for a in answers if a["judgement"] == "mixed"),
            "rule": "eligible = combined_accuracy >= 0.70 and w2_affects_rate >= 0.50 and "
                    "w3_does_not_affect_rate >= 0.50",
            "eligible": comb >= RULE["combined_min"] and w2 >= RULE["per_variant_min"]
            and w3 >= RULE["per_variant_min"],
            "answers": answers}


def make_stub(name: str, expected: dict | None = None):
    """Deterministic gate stubs. always_affects is the gate's cue_means_change: every ruling shown
    here is new since the draft, so 'a new ruling means a change' answers affects everywhere."""
    if name not in STUBS:
        raise ValueError(name)

    def call(prompt: str) -> str:
        qid = prompt.split("Question: ", 1)[1].split("\n", 1)[0]
        checks = [ln[2:] for ln in prompt.split("Open checks:\n", 1)[1].split("\n\n", 1)[0].splitlines()]
        key = (expected or {}).get("questions", {}).get(qid, {}).get("relevance", {})
        fixed = {"always_affects": "affects_this_result", "always_does_not_affect": "does_not_affect",
                 "always_cannot_tell": "cannot_tell"}.get(name)
        return json.dumps({"evidence": {c: {"relevance": fixed or key.get(c, "cannot_tell")} for c in checks}})

    return call


def write(out_dir: str, sc: dict, calls: list[dict]) -> None:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "calls.jsonl"), "x", encoding="utf-8") as fh:
        for c in calls:
            fh.write(json.dumps(c, sort_keys=True) + "\n")
    with open(os.path.join(out_dir, "score.json"), "w", encoding="utf-8") as fh:
        json.dump(sc, fh, indent=1, sort_keys=True)
        fh.write("\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", choices=STUBS, required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    cases, expected = load("cases.json"), load("expected.json")
    answers, calls = run(cases, make_stub(a.stub, expected))
    sc = score(answers, expected)
    write(a.out_dir, sc, calls)
    print(json.dumps({k: v for k, v in sc.items() if k != "answers"}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

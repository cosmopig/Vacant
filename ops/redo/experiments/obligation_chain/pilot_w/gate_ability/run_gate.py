"""Ability gate: can the model judge a ruling's effect when the evidence is already found?

One call per question with an injectable call_model(prompt) -> str (the same contract as pw_arms;
pw_run_model.py supplies the real-endpoint one). Writes calls.jsonl (the main batch's call-record
fields) and score.json.

The unit judged is (this result, one ruling): every ruling of a question gets its own
affects_this_result / does_not_affect / cannot_tell (unparseable when the reply has none for it).
Scored per ruling against the key: affects_rate over the rulings that affect the result (every
ruling of the W2 kind), does_not_affect_rate over those that do not (the W3 kind, which W2 mixed
questions also hold), combined over all. A question is also reported as right when all its rulings are.

eligible (fixed before any run) = combined accuracy >= 0.70 and affects_rate >= 0.50 and
does_not_affect_rate >= 0.50, all at the ruling level.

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
RULE = {"combined_min": 0.70, "per_class_min": 0.50}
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


def judge(q: dict, text: str) -> dict[str, str]:
    """check id -> the reply's relevance for that ruling, or "unparseable"."""
    ev = pw_arms.parse_reply(text) or {}
    rel = {}
    for r in q["rulings"]:
        item = ev.get(r["check_id"])
        v = item.get("relevance") if isinstance(item, dict) else None
        rel[r["check_id"]] = v if v in pw_checker.RELEVANCE else "unparseable"
    return rel


def run(cases: dict, call_model) -> tuple[list[dict], list[dict]]:
    answers, calls = [], []
    for q in cases["questions"]:
        prompt = render(q)
        calls.append({"arm": ARM, "case_id": q["question_id"], "handoff": "gate", "call": "gate",
                      "prompt_chars": len(prompt), "prompt_bytes": len(prompt.encode("utf-8")),
                      "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest()})
        answers.append({"question_id": q["question_id"], "relevance": judge(q, call_model(prompt))})
    return answers, calls


def score(answers: list[dict], expected: dict) -> dict:
    keys = expected["questions"]
    rows = [(keys[a["question_id"]]["relevance"][c], v) for a in answers for c, v in a["relevance"].items()]
    n = {w: sum(1 for g, _ in rows if g == w) for w in WANT.values()}
    ok = {w: sum(1 for g, v in rows if g == w and v == w) for w in WANT.values()}
    aff, dna = ok[WANT["W2"]] / n[WANT["W2"]], ok[WANT["W3"]] / n[WANT["W3"]]
    comb = sum(ok.values()) / len(rows)
    q_ok = {v: sum(1 for a in answers if keys[a["question_id"]]["variant"] == v
                   and a["relevance"] == keys[a["question_id"]]["relevance"]) for v in WANT}
    return {"unit": "(result, ruling)", "rulings": n, "correct": ok,
            "affects_rate": aff, "does_not_affect_rate": dna, "combined_accuracy": comb,
            "cannot_tell": sum(1 for _, v in rows if v == "cannot_tell"),
            "unparseable": sum(1 for _, v in rows if v == "unparseable"),
            "questions": {v: sum(1 for k in keys.values() if k["variant"] == v) for v in WANT},
            "questions_all_rulings_right": q_ok,
            "rule": "eligible = combined_accuracy >= 0.70 and affects_rate >= 0.50 and "
                    "does_not_affect_rate >= 0.50 (per ruling)",
            "eligible": comb >= RULE["combined_min"] and aff >= RULE["per_class_min"]
            and dna >= RULE["per_class_min"],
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

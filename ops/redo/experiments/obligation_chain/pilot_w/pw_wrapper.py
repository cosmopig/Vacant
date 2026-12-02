"""Pilot W addendum 01 (post-freeze deviation): tolerate a reply that lacks the outer {"evidence": ...}.

PREREG_PILOT_W_ADDENDUM_01_WRAPPER.md §1: after the U2 lenient layer (or none, for the strict variant)
the text must parse as one JSON value O.
  1. O not an object                                          -> unparseable
  2. O has a top-level "evidence" key                         -> the original rule
  3. no "evidence", at least one key, every top-level key is
     one of the check ids asked in this call                  -> O itself is the evidence mapping
  4. anything else (empty object, a key not asked)            -> unparseable

Nothing else in scoring changes. This module leaves the frozen files untouched except for one opt-in
executor flag (pw_run_model.py --tolerate-missing-wrapper):

  python pilot_w/pw_wrapper.py regrade-gate GATE_DIR [--tolerate] [--strict]   # re-judge recorded gate replies
  python pilot_w/pw_wrapper.py tolerated-cases RUN_DIR [RUN_DIR ...] --out excl.json
      # [[seed, case_id], ...] with a read call parseable only through rule 3 (§4 of the addendum)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "gate_ability"))

import pw_arms  # noqa: E402
import pw_checker  # noqa: E402


def _value(text: str, strict: bool):
    if not isinstance(text, str):
        return None, False
    if not strict:
        text = pw_arms.THINK.sub("", text).strip()
        if text.startswith("```"):
            first, _, rest = text.partition("\n")
            if pw_arms.FENCE_OPEN.fullmatch(first.rstrip()) and rest.rstrip().endswith("```"):
                text = rest.rstrip()[:-3].strip()
    try:
        return json.loads(text), True
    except ValueError:
        return None, False


def parse(text: str, asked, strict: bool = False) -> tuple[dict | None, bool]:
    """(evidence mapping or None, tolerated) under the addendum's rule; tolerated is True only when
    rule 3 made the reply parseable."""
    obj, ok = _value(text, strict)
    if not ok or not isinstance(obj, dict):
        return None, False
    if "evidence" in obj:
        ev = obj["evidence"]
        return (ev if isinstance(ev, dict) else None), False
    asked = set(asked or ())
    if obj and set(obj) <= asked:
        return obj, True
    return None, False


class TolerantDriver(pw_arms.Driver):
    """pw_arms.Driver whose replies are parsed with the addendum's rule (asked = this call's checks)."""

    def _call(self, case, kind, handoff, prompt, asked, log):
        self.calls.append({"arm": self.arm, "case_id": case["case_id"], "handoff": handoff, "call": kind,
                           "prompt_chars": len(prompt), "prompt_bytes": len(prompt.encode("utf-8")),
                           "prompt_sha256": pw_arms.hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                           "asked": list(asked),
                           "valid_events": [[e["log_event_id"], e["doc_id"]] for e in log if e.get("type") == "fetch"]})
        ev, _ = parse(self.call_model(prompt), asked, self.strict)
        return ev


def run_all_tolerant(cases: dict, call_model_for, arms=pw_arms.ARMS) -> tuple[dict, list[dict]]:
    out, calls = {}, []
    for arm in arms:
        drv = TolerantDriver(arm, cases, call_model_for(arm))
        out[arm] = [drv.run_case(c) for c in cases["cases"]]
        calls += drv.calls
    return out, calls


def judge_tolerant(q: dict, text: str, strict: bool = False) -> dict[str, str]:
    """The gate's judge() under the addendum's rule (asked = the question's ruling check ids)."""
    ev, _ = parse(text, [r["check_id"] for r in q["rulings"]], strict)
    ev = ev or {}
    rel = {}
    for r in q["rulings"]:
        item = ev.get(r["check_id"])
        v = item.get("relevance") if isinstance(item, dict) else None
        rel[r["check_id"]] = v if v in pw_checker.RELEVANCE else "unparseable"
    return rel


def regrade_gate(gate_dir: str, tolerate: bool, strict: bool = False) -> dict:
    import run_gate
    cases, expected = run_gate.load("cases.json"), run_gate.load("expected.json")
    qs = {q["question_id"]: q for q in cases["questions"]}
    with open(os.path.join(gate_dir, "calls.jsonl"), encoding="utf-8") as fh:
        rows = [json.loads(x) for x in fh if x.strip()]
    answers, tolerated = [], []
    for r in rows:
        q = qs[r["case_id"]]
        text = r.get("text") or ""
        if tolerate:
            rel = judge_tolerant(q, text, strict)
            if parse(text, [x["check_id"] for x in q["rulings"]], strict)[1]:
                tolerated.append(r["case_id"])
        else:
            ev = pw_arms.parse_reply(text, strict) or {}
            rel = {x["check_id"]: (ev.get(x["check_id"]) or {}).get("relevance")
                   if isinstance(ev.get(x["check_id"]), dict) else None for x in q["rulings"]}
            rel = {k: (v if v in pw_checker.RELEVANCE else "unparseable") for k, v in rel.items()}
        answers.append({"question_id": r["case_id"], "relevance": rel})
    sc = run_gate.score(answers, expected)
    sc["rule"] = ("addendum 01 tolerance" if tolerate else "original") + (" (strict)" if strict else " (lenient one layer)") \
        + "; " + sc["rule"]
    sc["tolerated_calls"] = tolerated
    return sc


def tolerated_cases(run_dir: str) -> list[list]:
    """[[seed, case_id], ...]: cases with a read call (asked not empty) that only rule 3 makes parseable."""
    with open(os.path.join(run_dir, "run_manifest.json"), encoding="utf-8") as fh:
        seed = json.load(fh)["sampling"]["seed"]
    with open(os.path.join(run_dir, "calls.jsonl"), encoding="utf-8") as fh:
        calls = [json.loads(x) for x in fh if x.strip()]
    with open(os.path.join(run_dir, "arm_calls.jsonl"), encoding="utf-8") as fh:
        acs = [json.loads(x) for x in fh if x.strip()]
    if len(calls) != len(acs):
        raise ValueError(f"{run_dir}: calls.jsonl and arm_calls.jsonl differ in length")
    out = set()
    for c, a in zip(calls, acs):
        if (c.get("arm"), c.get("case_id")) != (a["arm"], a["case_id"]):
            raise ValueError(f"{run_dir}: calls.jsonl and arm_calls.jsonl out of step")
        if a["asked"] and parse(c.get("text") or "", a["asked"])[1]:
            out.add(a["case_id"])
    return [[seed, cid] for cid in sorted(out)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("regrade-gate")
    g.add_argument("gate_dir")
    g.add_argument("--tolerate", action="store_true")
    g.add_argument("--strict", action="store_true")
    g.add_argument("--out")
    t = sub.add_parser("tolerated-cases")
    t.add_argument("dirs", nargs="+")
    t.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "regrade-gate":
        sc = regrade_gate(a.gate_dir, a.tolerate, a.strict)
        text = json.dumps(sc, indent=1, sort_keys=True, ensure_ascii=False)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as fh:
                fh.write(text + "\n")
        print(json.dumps({k: sc[k] for k in ("rule", "eligible", "combined_accuracy", "affects_rate",
                                             "does_not_affect_rate", "unparseable")}
                         | {"tolerated_calls": len(sc["tolerated_calls"])}, ensure_ascii=False))
    else:
        out = [x for d in a.dirs for x in tolerated_cases(d)]
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(out, fh)
        print(len(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Three arm drivers: pure orchestration around a pluggable call_model(prompt) -> str.

Shared by every arm, so only the checking discipline differs:
  * the frozen draft table (case["draft"]), the documents provided at each handoff,
  * exactly one model call per result per handoff (2 per result), plus a correction budget of one
    return per result (one extra call, only when a cited line does not support its item),
  * the release rule: certified iff every checklist item is discharged under engine.can_discharge_v2;
    if the certification item cannot be discharged because the stage ledger index lists a
    communique that is not among the provided documents (deps.missing_reason), the value is
    released with status "provisional" and certification on hold; otherwise "held" (no value).

  arm1 final_only            H1: the call carries the row, no items. H2 (last before release):
                             the full checklist.
  arm2 checklist_each_handoff the full checklist at H1 and at H2; each handoff starts from a fresh
                             log (nothing remembered about which row/version was checked).
  arm3 obligations           per-result obligations live in one log owned by this program, bound to
                             result, version (subject_and_version) and dependency set (deps.py).
                             At each handoff rule B runs first; the call asks only for items that
                             are open or reopened (reasons included); kept items are listed as kept.

The model is asked to cite a supporting line per item and, if needed, correct the value. It is
never shown or asked to update obligation state.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Callable

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import deps  # noqa: E402
import engine  # noqa: E402

ARMS = ("arm1_final_only", "arm2_checklist_each_handoff", "arm3_obligations")
PROMPT_DIR = os.path.join(HERE, "prompts")
CallModel = Callable[[str], str]


def load_prompt(name: str) -> str:
    with open(os.path.join(PROMPT_DIR, name), encoding="utf-8") as fh:
        return fh.read()


def tokens(text: str) -> int:
    return len(text.split())


def render_documents(cases: dict, doc_ids: list[str]) -> str:
    out = []
    for d in doc_ids:
        doc = cases["documents"][d]
        out.append(f"=== {d} ({doc['kind']}, published {doc['published_ts']}) ===")
        out += [f"{i}: {ln}" for i, ln in enumerate(doc["text"].splitlines(), 1)]
    return "\n".join(out)


def parse_reply(text: str) -> dict:
    """Lenient: the first JSON object in the reply; anything unusable becomes no answer."""
    try:
        start = text.index("{")
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return {"value": None, "value_given": False, "evidence": {}, "parsed": False}
    if not isinstance(obj, dict):
        return {"value": None, "value_given": False, "evidence": {}, "parsed": False}
    ev = obj.get("evidence") if isinstance(obj.get("evidence"), dict) else {}
    val = obj.get("value", False)
    given = val is None or (isinstance(val, int) and not isinstance(val, bool))
    return {"value": val if given else None, "value_given": given, "evidence": ev, "parsed": True}


def pointer_for(log: list[dict], ts: str, cited) -> dict | None:
    """Map the model's (doc_id, line_no) to a pointer at this handoff's fetch of that doc."""
    if not isinstance(cited, dict):
        return None
    doc_id, line_no = cited.get("doc_id"), cited.get("line_no")
    if not isinstance(line_no, int):
        return None
    ev = [e for e in log if e.get("type") == "fetch" and e["doc_id"] == doc_id and e["ts"] == ts]
    if not ev:
        return None
    return {"log_event_id": ev[-1]["log_event_id"], "doc_id": doc_id,
            "content_sha256": ev[-1]["content_sha256"], "line_no": line_no}


class Result:
    def __init__(self, case_id: str, arm: str, subject_and_version: str):
        self.case_id, self.arm, self.subject_and_version = case_id, arm, subject_and_version
        self.calls = self.prompt_tokens = self.returns = 0
        self.calls_by_handoff: dict[str, int] = {}
        self.reopened: list[dict] = []
        self.holds: list[str] = []
        self.status = "held"
        self.value = None
        self.log: list[dict] = []

    def as_dict(self) -> dict:
        return {"case_id": self.case_id, "subject_and_version": self.subject_and_version,
                "arm": self.arm, "status": self.status, "value": self.value,
                "calls": self.calls, "calls_by_handoff": dict(self.calls_by_handoff),
                "prompt_tokens": self.prompt_tokens, "returns": self.returns,
                "reopened": self.reopened, "holds": self.holds}


def _items(policy: dict, obs: list[dict]) -> dict[str, dict]:
    return {o["policy_rule_id"]: o for o in obs}


def _task(policy: dict, ask: list[str], kept: list[str], reasons: dict[str, str]) -> str:
    if not ask and not kept:
        return "No checks are requested at this handoff. Report the value you pass on."
    lines = []
    if ask:
        lines.append("Items to support (cite one document line each):")
        for r in ask:
            why = f"  [reopened: {reasons[r]}]" if r in reasons else ""
            lines.append(f"- {r}: {engine.rule(policy, r)['statement']}{why}")
    if kept:
        lines.append("Already supported for this row, version and dependencies (no citation needed): "
                     + ", ".join(kept))
    return "\n".join(lines)


def _ask(call_model: CallModel, res: Result, handoff: str, prompt: str) -> dict:
    res.calls += 1
    res.calls_by_handoff[handoff] = res.calls_by_handoff.get(handoff, 0) + 1
    res.prompt_tokens += tokens(prompt)
    return parse_reply(call_model(prompt))


class Driver:
    def __init__(self, arm: str, cases: dict, call_model: CallModel, policy: dict | None = None):
        if arm not in ARMS:
            raise ValueError(arm)
        self.arm, self.cases, self.call_model = arm, cases, call_model
        self.policy = policy or engine.load_policy()
        self.t_handoff, self.t_return = load_prompt("handoff.txt"), load_prompt("return.txt")

    # -- helpers ---------------------------------------------------------------------------
    def _start_log(self, case: dict, obs: list[dict]) -> list[dict]:
        log: list[dict] = []
        for o in obs:
            engine.create(log, case["draft"]["ts"], o)
        engine.record_value(log, case["draft"]["ts"], case["subject_and_version"], case["field"],
                            case["draft"]["value"], "draft", case["draft"]["source_doc_id"])
        return log

    def _fetch_all(self, log: list[dict], case: dict, h: dict) -> None:
        for d in h["doc_ids"]:
            deps.fetch_doc(log, h["ts"], h["to_role"], self.cases["documents"][d], case["subject_and_version"])

    def _prompt(self, case: dict, h: dict, value, task: str) -> str:
        return self.t_handoff.format(
            to_role=h["to_role"], from_role=h["from_role"], case_id=case["case_id"], race_name=case["race_name"],
            race_id=case["race_id"], stage_no=case["stage_no"], bib=case["bib"], rider_name=case["rider_name"],
            field=case["field"], cutoff=engine.parse_subject(case["subject_and_version"])["as_of"],
            value="null" if value is None else value, source_doc_id=case["draft"]["source_doc_id"],
            task=task, handoff=h["handoff"], as_of=h["ts"],
            documents=render_documents(self.cases, h["doc_ids"]))

    def _return_prompt(self, case: dict, h: dict, value, failures: dict[str, str]) -> str:
        return self.t_return.format(
            case_id=case["case_id"], stage_no=case["stage_no"], bib=case["bib"], rider_name=case["rider_name"],
            failures="\n".join(f"- {r}: {engine.rule(self.policy, r)['statement']} ({why})"
                               for r, why in sorted(failures.items())),
            value="null" if value is None else value, source_doc_id=case["draft"]["source_doc_id"],
            handoff=h["handoff"], as_of=h["ts"],
            documents=render_documents(self.cases, h["doc_ids"]))

    def _set_value(self, log, case, h, reply, value):
        if reply["value_given"] and reply["value"] != value:
            engine.record_value(log, h["ts"], case["subject_and_version"], case["field"], reply["value"], "corrected")
            return reply["value"]
        return value

    def _check(self, res: Result, log, case, h, items: dict[str, dict], ask: list[str], reply,
               value, track_deps: bool):
        """Discharge what the reply supports; hold certification on a missing communique;
        return once (budget permitting) for the rest. Returns (value, unresolved rule ids)."""
        def attempt(reply, rules):
            bad = {}
            for r in rules:
                ob = items[r]
                st = engine.state_of_v2(ob, log)["state"]
                if st in ("discharged", "hold_with_reason"):
                    continue
                p = pointer_for(log, h["ts"], reply["evidence"].get(r))
                if p is not None and engine.can_discharge_v2(ob, p, log):
                    dep = deps.depends_on(ob, p, log) if track_deps else None
                    engine.discharge_v2(log, h["ts"], ob, p, h["to_role"], dep)
                    continue
                why = deps.missing_reason(ob, log)
                if why:
                    engine.hold(log, h["ts"], ob, why)
                    res.holds.append(why)
                    continue
                bad[r] = "no pointer" if p is None else f"line {p['line_no']} of {p['doc_id']} does not support it"
            return bad
        bad = attempt(reply, ask)
        if bad and res.returns == 0:
            res.returns += 1
            reply2 = _ask(self.call_model, res, h["handoff"], self._return_prompt(case, h, value, bad))
            value = self._set_value(log, case, h, reply2, value)
            bad = attempt(reply2, sorted(bad))
        return value, sorted(bad)

    def _release(self, res: Result, log, items: dict[str, dict], value) -> None:
        states = {r: engine.state_of_v2(o, log)["state"] for r, o in items.items()}
        cert = states.get("P-AGGREGATE-CLOSED")
        others = [s for r, s in states.items() if r != "P-AGGREGATE-CLOSED"]
        if all(s == "discharged" for s in states.values()):
            res.status, res.value = "certified", value
        elif cert == "hold_with_reason" and all(s == "discharged" for s in others):
            res.status, res.value = "provisional", value
        else:
            res.status, res.value = "held", None

    # -- arms ------------------------------------------------------------------------------
    def run_case(self, case: dict) -> Result:
        res = Result(case["case_id"], self.arm, case["subject_and_version"])
        obs = deps.result_obligations(self.policy, case["subject_and_version"])
        items = _items(self.policy, obs)
        all_rules = sorted(items)
        value = case["draft"]["value"]
        log = self._start_log(case, obs)
        for k, h in enumerate(case["handoffs"]):
            last = k == len(case["handoffs"]) - 1
            if self.arm == "arm2_checklist_each_handoff":
                log = self._start_log(case, obs)
                engine.record_value(log, h["ts"], case["subject_and_version"], case["field"], value, "carried")
            self._fetch_all(log, case, h)
            reasons: dict[str, str] = {}
            if self.arm == "arm3_obligations":
                for e in deps.apply_rule_b(obs, log, h["ts"]):
                    r = next(o["policy_rule_id"] for o in obs if o["obligation_id"] == e["obligation_id"])
                    if e["op"] == "reopened":
                        reasons[r] = e["reason"]
                        res.reopened.append({"handoff": h["handoff"], "rule": r, "reason": e["reason"]})
                    else:
                        res.holds.append(e["reason"])
                states = {r: engine.state_of_v2(o, log)["state"] for r, o in items.items()}
                ask = [r for r in all_rules if states[r] in ("open", "returned")]
                kept = [r for r in all_rules if states[r] == "discharged"]
            elif self.arm == "arm1_final_only" and not last:
                ask, kept = [], []
            else:
                ask, kept = all_rules, []
            reply = _ask(self.call_model, res, h["handoff"], self._prompt(case, h, value, _task(self.policy, ask, kept, reasons)))
            value = self._set_value(log, case, h, reply, value)
            value, _ = self._check(res, log, case, h, items, ask, reply, value,
                                   track_deps=self.arm == "arm3_obligations")
        self._release(res, log, items, value)
        res.log = log
        return res

    def run(self) -> list[dict]:
        return [self.run_case(c).as_dict() for c in self.cases["cases"]]


def run_all(cases: dict, call_model: CallModel) -> dict[str, list[dict]]:
    return {arm: Driver(arm, cases, call_model).run() for arm in ARMS}


def main(argv=None) -> None:
    """Run the three arms with a deterministic stub (never a model) and write the results."""
    import argparse

    sys.path.insert(0, HERE)
    import stubs
    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", choices=sorted(stubs.STUBS), default="oracle")
    ap.add_argument("--cases", default=os.path.join(HERE, "cases.json"))
    ap.add_argument("--expected", default=os.path.join(HERE, "expected.json"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    with open(a.cases, encoding="utf-8") as fh:
        cases = json.load(fh)
    with open(a.expected, encoding="utf-8") as fh:
        expected = json.load(fh)
    res = run_all(cases, stubs.STUBS[a.stub](cases, expected))
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
        fh.write("\n")
    print(f"wrote {sum(len(v) for v in res.values())} results ({a.stub} stub) to {a.out}")


if __name__ == "__main__":
    main()

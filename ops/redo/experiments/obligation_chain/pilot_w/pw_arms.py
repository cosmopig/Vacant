"""Pilot-W arms: pure orchestration around an injectable call_model(prompt) -> str.

All four arms see the same frozen draft and the same documents, make exactly one model call per
result per handoff and at most one return call per result (after the last handoff, only when the
program cannot certify). The model only cites pointers and judges relevance; the released value is
pw_checker.recompute(...) of what it cited, or the draft as provisional.

  arm1_final_only              H1: no checks asked. H2: the generic checklist.
  arm2_checklist_each_handoff  generic checklist at each handoff; a fresh log each handoff (no memory).
  arm2c                        arm2 plus, at H2, the attention notice
                               "new ledger entries since last handoff: <doc ids>". No per-result state.
  arm3_obligations             one log for the result across handoffs. Obligations discharged at H1 stay
                               discharged unless a dependency version changed (deps.change_reason); a
                               reopened or new obligation carries the same notice line as its reason.
                               Ledger-entry obligations are listed by doc id.

Program-side certification rule (same for every arm, applied to the log the release is read from):
every required obligation discharged by supports_v3, no ledger entry judged cannot_tell, and
recompute() defined. Required = the three per-result rules + W-RULING-ACCOUNTED for each communique
the latest stage index lists that is not older than the draft source (a listed communique that is
not provided can never be discharged, so the result stays provisional).
"""
from __future__ import annotations

import hashlib
import json
import re
import os
import string
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import deps  # noqa: E402
import engine  # noqa: E402
import pw_checker as checker  # noqa: E402

ARMS = ("arm1_final_only", "arm2_checklist_each_handoff", "arm2c", "arm3_obligations")
PROMPTS = os.path.join(HERE, "prompts")
NOTICE = "new ledger entries since last handoff: {ids}"
GENERIC = {
    "P-IDENTITY-BIB": "confirm the rider's identity by bib on a document that pairs bib and name",
    "P-STATUS-AS-OF-CUTOFF": "cite the ledger index line for this bib as of this handoff",
    "P-AGGREGATE-CLOSED": "cite the ledger index line for this stage as of this handoff",
}
RULING_GENERIC = ("W-RULING-ACCOUNTED@<doc id>: for each jury communique of this stage published after "
                  "{ts}, cite its Decision line and judge whether it changes this rider's place or status")


def _template(name: str) -> string.Template:
    with open(os.path.join(PROMPTS, name), encoding="utf-8") as fh:
        return string.Template(fh.read())


def fmt_value(v: dict) -> str:
    if v["status"] != "classified":
        return f"status {v['status']}"
    return f"status classified, position {v['position']}"


def render_documents(log: list[dict], start: int = 0) -> str:
    """The documents fetched from log position start on (this handoff's fetches)."""
    out = []
    for e in log[start:]:
        if e.get("type") != "fetch":
            continue
        out.append(f"=== document {e['doc_id']} | kind {e['doc_kind']} | log_event_id {e['log_event_id']} "
                   f"| content_sha256 {e['content_sha256']} ===")
        out += [f"{x['line_no']:>3}| {x['text']}" for x in e["excerpt"]]
    return "\n".join(out)


THINK = re.compile(r"<think>.*?</think>", re.I | re.S)
FENCE_OPEN = re.compile(r"```(?:json)?[ \t]*", re.I)


def parse_reply(text: str, strict: bool = False) -> dict | None:
    """The reply's "evidence" mapping, or None if the reply is unparseable (SPEC_CHANGES_REV4.md U2).

    Lenient (main analysis): drop every <think>...</think> block, strip, peel one ``` / ```json
    fence; what is left must be exactly one JSON object with an "evidence" object. Strict
    (sensitivity analysis): the raw text itself must be that object."""
    if not isinstance(text, str):
        return None
    if not strict:
        text = THINK.sub("", text).strip()
        if text.startswith("```"):
            first, _, rest = text.partition("\n")
            if FENCE_OPEN.fullmatch(first.rstrip()) and rest.rstrip().endswith("```"):
                text = rest.rstrip()[:-3].strip()
    try:
        obj = json.loads(text)
    except ValueError:
        return None
    ev = obj.get("evidence") if isinstance(obj, dict) else None
    return ev if isinstance(ev, dict) else None


def as_pointer(item) -> tuple[dict | None, str | None]:
    if not isinstance(item, dict):
        return None, None
    p = {k: item.get(k) for k in engine.POINTER_FIELDS}
    rel = item.get("relevance")
    return (p if engine.is_pointer(p) else None), (rel if rel in checker.RELEVANCE else None)


class Driver:
    def __init__(self, arm: str, cases: dict, call_model, policy: dict | None = None, strict: bool = False):
        if arm not in ARMS:
            raise ValueError(arm)
        self.arm, self.cases, self.call_model, self.strict = arm, cases, call_model, strict
        self.policy = policy or checker.load_policy()
        self.docs = cases["documents"]
        self.calls: list[dict] = []
        self.t_handoff, self.t_return = _template("handoff.txt"), _template("return.txt")

    # -- program side --------------------------------------------------------------
    def _open_log(self, case: dict, h: dict, log: list[dict]) -> None:
        d = case["draft"]
        if engine.draft_value(case["subject_and_version"], log) is None:
            engine.record_value(log, d["ts"], case["subject_and_version"], "position", d["value"]["position"],
                                "draft", d["source_doc_id"])
        for did in h["doc_ids"]:
            deps.fetch_doc(log, h["ts"], h["from_role"], self.docs[did], case["subject_and_version"])

    def required(self, case: dict, log: list[dict], created: dict) -> list[dict]:
        subj = case["subject_and_version"]
        obs = checker.base_obligations(self.policy, subj)
        idx = checker.latest_index(subj, log)
        fetched = engine.fetched_doc_ids(log, "jury_communique")
        for d in sorted(idx.get("entries", {}) if idx else {}):
            if d not in fetched or self.docs[d]["published_ts"] > case["draft"]["ts"]:
                obs.append(checker.ruling_obligation(self.policy, subj, d))
        for ob in obs:
            if ob["obligation_id"] not in created:
                engine.create(log, log[-1]["ts"], ob)
                created[ob["obligation_id"]] = ob
        return obs

    def _new_entries(self, case: dict, hi: int) -> list[str]:
        if hi == 0:
            return []
        prev = set(case["handoffs"][hi - 1]["doc_ids"])
        return sorted(d for d in case["handoffs"][hi]["doc_ids"]
                      if d not in prev and self.docs[d]["kind"] == "jury_communique")

    def _apply(self, reply: dict | None, obs: list[dict], log: list[dict], ts: str, role: str) -> None:
        if not reply:
            return
        for ob in obs:
            p, rel = as_pointer(reply.get(ob["policy_rule_id"]))
            if p is None or engine.state_of_v2(ob, log)["state"] not in ("open", "returned"):
                continue
            if checker.ruling_doc(ob) is not None and rel not in checker.DISCHARGING:
                continue  # revision 4 (U5): cannot_tell / missing relevance leaves the check open
            if checker.can_discharge_v3(ob, p, log):
                checker.discharge_v3(log, ts, ob, p, role, rel, checker.depends_on_w(ob, p, log))

    def _call(self, case: dict, kind: str, handoff: str, prompt: str, asked: list[str], log: list[dict]) -> dict | None:
        """One model call; returns the parsed evidence mapping. The record carries the asked check ids
        and the fetch events a pointer may cite (SPEC_CHANGES_REV4.md U3)."""
        self.calls.append({"arm": self.arm, "case_id": case["case_id"], "handoff": handoff, "call": kind,
                           "prompt_chars": len(prompt), "prompt_bytes": len(prompt.encode("utf-8")),
                           "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                           "asked": list(asked),
                           "valid_events": [[e["log_event_id"], e["doc_id"]] for e in log if e.get("type") == "fetch"]})
        return parse_reply(self.call_model(prompt), self.strict)

    def _fields(self, case: dict, h: dict, role: str, log: list[dict], start: int) -> dict:
        d = case["draft"]
        return {"role": role, "from_role": h["from_role"], "to_role": h["to_role"], "case_id": case["case_id"],
                "handoff": h["handoff"], "ts": h["ts"], "race_name": case["race_name"], "stage_no": case["stage_no"],
                "bib": case["bib"], "rider_name": case["rider_name"], "source_doc_id": d["source_doc_id"],
                "source_ts": d["ts"], "draft": fmt_value(d["value"]), "documents": render_documents(log, start)}

    def _checks_text(self, case: dict, obs: list[dict], log: list[dict], hi: int, notice: str | None) -> str:
        if self.arm == "arm1_final_only" and hi < len(case["handoffs"]) - 1:
            return "(none at this handoff; pass the result on)"
        if self.arm != "arm3_obligations":
            return "\n".join([f"- {k}: {v}" for k, v in GENERIC.items()]
                             + ["- " + RULING_GENERIC.format(ts=case["draft"]["ts"])])
        lines = []
        for ob in obs:
            st = engine.state_of_v2(ob, log)["state"]
            if st not in ("open", "returned"):
                continue
            d = checker.ruling_doc(ob)
            what = (f"cite the Decision line of {d} and judge whether it changes this rider's place or status" if d
                    else GENERIC[ob["policy_rule_id"]])
            reopened = [e for e in log if e.get("type") == "obligation" and e["obligation_id"] == ob["obligation_id"]
                        and e["op"] == "reopened"]
            why = " (reopened: " + notice + ")" if reopened and notice else (
                " (new: " + notice + ")" if d and notice else "")
            lines.append(f"- {ob['policy_rule_id']}: {what}{why}")
        kept = sum(1 for ob in obs if engine.state_of_v2(ob, log)["state"] == "discharged")
        lines.append(f"({kept} obligation(s) of this result stay discharged from earlier handoffs)")
        return "\n".join(lines)

    # -- one result ------------------------------------------------------------------
    def run_case(self, case: dict) -> dict:
        log: list[dict] = []
        created: dict = {}
        obs: list[dict] = []
        hs = case["handoffs"]
        for hi, h in enumerate(hs):
            if self.arm != "arm3_obligations":
                log, created = [], {}
            start = len(log)
            self._open_log(case, h, log)
            obs = self.required(case, log, created)
            new = self._new_entries(case, hi)
            notice = NOTICE.format(ids=", ".join(new) if new else "none") if hi > 0 else None
            if self.arm == "arm3_obligations" and hi > 0:
                for ob in obs:
                    if deps.change_reason(ob, log):
                        engine.reopen(log, h["ts"], ob, notice)
            shown = notice if self.arm in ("arm2c", "arm3_obligations") else None
            f = self._fields(case, h, h["to_role"], log, start)
            f["notice"] = shown or ""
            f["checks"] = self._checks_text(case, obs, log, hi, shown)
            silent = self.arm == "arm1_final_only" and hi < len(hs) - 1
            asked = [] if silent else [ob["policy_rule_id"] for ob in obs
                                       if engine.state_of_v2(ob, log)["state"] in ("open", "returned")]
            reply = self._call(case, "handoff", h["handoff"], self.t_handoff.substitute(f), asked, log)
            if not silent:
                self._apply(reply, obs, log, h["ts"], h["to_role"])
        h = hs[-1]
        returned = False
        unmet = [ob for ob in obs if engine.state_of_v2(ob, log)["state"] != "discharged"]
        if unmet:
            returned = True
            for ob in unmet:
                st = engine.state_of_v2(ob, log)["state"]
                if st == "open":
                    engine._event(log, h["ts"], type="obligation", obligation_id=ob["obligation_id"], op="returned",
                                  from_role=h["to_role"], to_role=h["from_role"], evidence=None,
                                  reason="no valid pointer")
            f = self._fields(case, h, h["from_role"], log, start)
            f["checks"] = "\n".join(f"- {ob['policy_rule_id']}" for ob in unmet)
            reply = self._call(case, "return", h["handoff"], self.t_return.substitute(f),
                               [ob["policy_rule_id"] for ob in unmet], log)
            self._apply(reply, obs, log, h["ts"], h["from_role"])
        return {"case_id": case["case_id"], "arm": self.arm, "returned": returned, **self.release(case, obs, log)}

    def release(self, case: dict, obs: list[dict], log: list[dict]) -> dict:
        d = case["draft"]
        undischarged = [ob["policy_rule_id"] for ob in obs if engine.state_of_v2(ob, log)["state"] != "discharged"]
        rel = {checker.ruling_doc(ob): checker.last_relevance(ob, log) for ob in obs
               if checker.ruling_doc(ob) and engine.state_of_v2(ob, log)["state"] == "discharged"}
        rulings = {checker.ruling_doc(ob): rel.get(checker.ruling_doc(ob)) for ob in obs if checker.ruling_doc(ob)}
        result = {"bib": case["bib"], "rider_name": case["rider_name"], "value": d["value"],
                  "source_doc_id": d["source_doc_id"]}
        value = None
        if not undischarged:
            value = checker.recompute(result, sorted(x for x, r in rel.items() if r == "affects_this_result"),
                                      self.docs)
        if value is None:
            return {"status": "provisional", "value": d["value"], "undischarged": undischarged, "relevance": rel,
                    "rulings": rulings}
        return {"status": "certified", "value": value, "undischarged": [], "relevance": rel, "rulings": rulings}


def run_all(cases: dict, call_model_for, arms=ARMS, strict: bool = False) -> tuple[dict, list[dict]]:
    """call_model_for(arm) -> call_model. Returns ({arm: [result...]}, call records)."""
    out, calls = {}, []
    for arm in arms:
        drv = Driver(arm, cases, call_model_for(arm), strict=strict)
        out[arm] = [drv.run_case(c) for c in cases["cases"]]
        calls += drv.calls
    return out, calls

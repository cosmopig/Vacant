"""Pilot-W program side: ruling obligations, supports_v3, dependency sets and recompute().

Nothing here changes a shared module; engine.supports (v2) and deps.depends_on keep their pilot-V
behaviour. New functions only:

  ruling_obligation(policy, subject, doc_id)   one W-RULING-ACCOUNTED obligation per ledger entry;
                                               policy_rule_id "W-RULING-ACCOUNTED@<doc_id>".
  supports_v3(obligation, pointer, log)        engine.supports plus the checks v2 lacks:
      * the cited document belongs to the result's race (and, except for identity, its stage), read
        from the document's own "Race:" / "Stage:" lines against the draft source document;
      * ledger-index evidence must come from the latest fetched version of that index (a stale
        version of the same lineage no longer supports anything);
      * ruling_accounted: the cited line is the "Decision:" line of the named communique, or, if that
        ruling is overturned by a communique the latest index lists, the overturning Decision line;
        the communique must be listed in the latest stage index.
  can_discharge_v3 / discharge_v3              structural gate-1 checks (reopen-aware) and supports_v3;
                                               the discharge event also records the relevance judgement.
  depends_on_w(obligation, pointer, log)       identity -> start list,
                                               status/aggregate -> stage index + its communiques,
                                               ruling -> the communique + stage index.
  recompute(result, cited_rulings, documents)  the released value, computed only from cited ledger
                                               lines (see its docstring).
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import deps  # noqa: E402
import engine  # noqa: E402

POLICY_PATH = os.path.join(HERE, "policy_w.yaml")
RULING_RULE = "W-RULING-ACCOUNTED"
RELEVANCE = ("affects_this_result", "does_not_affect", "cannot_tell")
DISCHARGING = ("affects_this_result", "does_not_affect")  # revision 4 (U5): cannot_tell does not discharge
BASE_RULES = ("P-IDENTITY-BIB", "P-STATUS-AS-OF-CUTOFF", "P-AGGREGATE-CLOSED")
DECISION_LINE = re.compile(r"Decision: (.+)")
REFERENCE_LINE = re.compile(r"Reference: (.+)")
OVERTURN_TEXT = re.compile(r"ruling (\S+) overturned on appeal")
PENALTY_TEXT = re.compile(r"time penalty of (\d+) seconds")


def load_policy() -> dict:
    return engine.load_policy(POLICY_PATH)


def base_obligations(policy: dict, subject: str) -> list[dict]:
    return [o for o in deps.result_obligations(policy, subject) if o["policy_rule_id"] in BASE_RULES]


def ruling_obligation(policy: dict, subject: str, doc_id: str) -> dict:
    r = engine.rule(policy, RULING_RULE)
    rid = f"{RULING_RULE}@{doc_id}"
    return {"obligation_id": engine.obligation_id(rid, subject), "policy_rule_id": rid,
            "owner_role": r["owner_role"], "subject_and_version": subject,
            "required_predicate": r["required_predicate"],
            "acceptable_evidence": list(r["acceptable_evidence"]), "due_event": r["due_event"]}


def ruling_doc(obligation: dict) -> str | None:
    rid = obligation["policy_rule_id"]
    return rid.split("@", 1)[1] if rid.startswith(RULING_RULE + "@") else None


# ---- reading fetched documents ---------------------------------------------------------

def _fetches(log: list[dict]) -> list[dict]:
    return [e for e in log if e.get("type") == "fetch"]


def _header(ev: dict, name: str) -> str | None:
    for x in ev["excerpt"]:
        if x["text"].startswith(name + ": "):
            return x["text"][len(name) + 2:]
    return None


def _line(ev: dict, line_no: int) -> str | None:
    return next((x["text"] for x in ev["excerpt"] if x["line_no"] == line_no), None)


def result_place(subject: str, log: list[dict]) -> tuple[str | None, int | None]:
    """(race name, stage number) of the result, read from its draft source document."""
    draft = engine.draft_value(subject, log)
    if not draft or not draft.get("source_doc_id"):
        return None, None
    src = [e for e in _fetches(log) if e["doc_id"] == draft["source_doc_id"]]
    if not src:
        return None, None
    st = _header(src[-1], "Stage")
    return _header(src[-1], "Race"), int(st) if st and st.isdigit() else None


def _is_latest_version(ev: dict, log: list[dict]) -> bool:
    lin = ev.get("lineage")
    if lin is None:
        return True
    same = [e for e in _fetches(log) if e.get("lineage") == lin]
    return same[-1]["version"] == ev["version"]


def latest_index(subject: str, log: list[dict]) -> dict | None:
    lin = deps.stage_index_lineage(subject)
    idx = [e for e in _fetches(log) if e.get("lineage") == lin]
    return idx[-1] if idx else None


def _comm_fetch(log: list[dict], doc_id: str) -> dict | None:
    c = [e for e in _fetches(log) if e["doc_id"] == doc_id and e["doc_kind"] == "jury_communique"]
    return c[-1] if c else None


def overturned_by(doc_id: str, subject: str, log: list[dict]) -> str | None:
    """The communique, listed in the latest stage index and fetched, that overturns doc_id's ruling."""
    ev, idx = _comm_fetch(log, doc_id), latest_index(subject, log)
    if ev is None or idx is None:
        return None
    ref = _header(ev, "Reference")
    for d in sorted(idx.get("entries", {})):
        c = _comm_fetch(log, d)
        m = OVERTURN_TEXT.fullmatch(_header(c, "Decision") or "") if c else None
        if m and m.group(1) == ref:
            return d
    return None


def supports_v3(obligation: dict, evidence_pointer, log: list[dict]) -> bool:
    if not engine.is_pointer(evidence_pointer):
        return False
    got = engine.cited_line(evidence_pointer, log)
    if got is None:
        return False
    ev, text = got
    subj = engine.parse_subject(obligation["subject_and_version"])
    race, stage_no = result_place(obligation["subject_and_version"], log)
    pred = obligation["required_predicate"]
    if race is None or _header(ev, "Race") != race:
        return False
    if pred != "identity_confirmed_by_bib":
        st = _header(ev, "Stage")
        if st is None or not st.isdigit() or int(st) != stage_no or stage_no != subj["stage_no"]:
            return False
    if pred == "ruling_accounted":
        target = ruling_doc(obligation)
        idx = latest_index(obligation["subject_and_version"], log)
        if (ev["doc_kind"] != "jury_communique" or idx is None or target not in idx.get("entries", {})
                or ev["doc_id"] not in idx.get("entries", {}) or not DECISION_LINE.fullmatch(text)):
            return False
        over = overturned_by(target, obligation["subject_and_version"], log)
        return ev["doc_id"] == (over or target)
    if pred == "identity_confirmed_by_bib" and ev["doc_kind"] != "start_list":
        return False  # revision 4 (U4): identity is confirmed by the start list only
    if pred in deps.LEDGER_PREDICATES and not _is_latest_version(ev, log):
        return False
    return engine.supports(obligation, evidence_pointer, log)


def can_discharge_v3(obligation: dict, evidence_pointer, log: list[dict]) -> bool:
    return (engine._can_discharge(obligation, evidence_pointer, log, engine.state_of_v2)
            and supports_v3(obligation, evidence_pointer, log))


def depends_on_w(obligation: dict, pointer: dict, log: list[dict]) -> list[dict]:
    ev = next(e for e in log if e.get("log_event_id") == pointer["log_event_id"])
    out = {ev["lineage"]: deps._dep(ev)}
    pred = obligation["required_predicate"]
    if pred in deps.LEDGER_PREDICATES or pred == "ruling_accounted":
        idx = latest_index(obligation["subject_and_version"], log)
        if idx is not None:
            out.setdefault(idx["lineage"], deps._dep(idx))
            if pred in deps.LEDGER_PREDICATES:
                for d in sorted(idx.get("entries", {})):
                    c = _comm_fetch(log, d)
                    if c is not None:
                        out.setdefault(c["lineage"], deps._dep(c))
    return [out[k] for k in sorted(out)]


def discharge_v3(log: list[dict], ts: str, obligation: dict, pointer: dict, by_role: str,
                 relevance: str, depends_on: list[dict] | None = None) -> dict:
    if not can_discharge_v3(obligation, pointer, log):
        raise ValueError("evidence does not support this obligation")
    if ruling_doc(obligation) is not None and relevance not in RELEVANCE:
        raise ValueError(f"relevance must be one of {RELEVANCE}")
    if ruling_doc(obligation) is None:
        relevance = None
    return engine._event(log, ts, type="obligation", obligation_id=obligation["obligation_id"],
                         op="discharged", from_role=by_role, to_role=by_role, evidence=dict(pointer),
                         reason=None, relevance=relevance, depends_on=list(depends_on or []))


def last_relevance(obligation: dict, log: list[dict]) -> str | None:
    d = [e for e in log if e.get("type") == "obligation" and e["obligation_id"] == obligation["obligation_id"]
         and e["op"] == "discharged"]
    return d[-1].get("relevance") if d else None


# ---- recompute ---------------------------------------------------------------------------

def _seconds(t: str) -> int:
    m = re.fullmatch(r"(\d+):(\d{2}):(\d{2})", t) or re.fullmatch(r"(\d+)h(\d{2})'(\d{2})\"", t)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))


def _press_rows(doc: dict) -> list[tuple[int, str, int]]:
    out = []
    for ln in doc["text"].splitlines():
        m = engine.RESULT_LINE.fullmatch(ln)
        if m:
            out.append((int(m.group(1)), m.group(2), _seconds(m.group(4))))
    return out


def recompute(result: dict, cited_rulings: list[str], documents: dict, own_k0_is_contradiction: bool = False) -> dict | None:
    """New (status, position) of the result from the communiques the model cited as affecting it.
    No ranking is taken from the model; the arithmetic is fixed:

      ruling about another rider (disqualification, relegation, time penalty) -> position - 1
          (the citation as affecting this result asserts that the rider leaves the places ahead);
      relegation of this rider -> position + k, k = riders on this rider's time behind it in the
          draft source press report (k may be 0);
      time penalty of p s for this rider -> position + k, k = the riders behind it in the draft
          source whose time is strictly less than this rider's time + p (k may be 0);
      disqualification of this rider -> status disqualified, no position.
    Revision 4 (SPEC_CHANGES_REV4.md U1): the program never checks whether a ruling judged as
    affecting really affects the result, and a judgement never triggers a return or a hold. A ruling
    of this rider moves it by its own arithmetic (k = 0 moves nothing); another rider's ruling is
    taken as moving that rider out of the places ahead (a wrong value if it does not). Only a
    decision that is none of the three kinds (timing correction, overturn, an unreadable line), or
    an own relegation/penalty after an own disqualification, returns None: the value stays
    provisional.

    own_k0_is_contradiction=True restores the pre-revision-4 behaviour (an own ruling with k = 0
    returns None). Only the generator's self-check uses it, to verify that each ruling alone changes
    the value iff the key labels it as affecting; scoring never does.

    result = {"bib", "rider_name", "value": {status, position}, "source_doc_id"}.
    """
    val = {"status": result["value"]["status"], "position": result["value"]["position"]}
    own = []
    for d in cited_rulings:
        doc = documents.get(d)
        if doc is None or doc["kind"] != "jury_communique":
            return None
        lines = doc["text"].splitlines()
        rm = next((engine.RIDER_LINE.fullmatch(x) for x in lines if engine.RIDER_LINE.fullmatch(x)), None)
        dm = next((DECISION_LINE.fullmatch(x) for x in lines if DECISION_LINE.fullmatch(x)), None)
        if rm is None or dm is None:
            return None
        text = dm.group(1)
        pm = PENALTY_TEXT.fullmatch(text)
        kind = ("disqualification" if text == "disqualified from the stage" else
                "relegation" if text.startswith("relegated to the back") else
                "time_penalty" if pm else None)
        if kind is None:
            return None
        if int(rm.group(1)) == result["bib"]:
            own.append((kind, int(pm.group(1)) if pm else None))
        elif val["status"] == "classified":
            val["position"] -= 1
    for kind, pen in own:
        if kind == "disqualification":
            val = {"status": "disqualified", "position": None}
            continue
        if val["status"] != "classified":
            return None
        rows = _press_rows(documents[result["source_doc_id"]])
        me = next((r for r in rows if r[1] == result["rider_name"]), None)
        if me is None:
            return None
        behind = [r for r in rows if r[0] > me[0]]
        k = (sum(1 for r in behind if r[2] == me[2]) if kind == "relegation"
             else sum(1 for r in behind if r[2] < me[2] + pen))
        if k == 0 and own_k0_is_contradiction:
            return None
        val["position"] += k
    return val

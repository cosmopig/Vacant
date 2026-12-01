"""Deterministic obligation engine.

Obligations are immutable dicts with exactly OBLIGATION_FIELDS. Their state is derived
from the log (append-only list of events):
  fetch      {log_event_id, type, ts, by_role, doc_id, doc_kind, content_sha256,
              subject_and_version, excerpt: [{line_no, text}]}
  obligation {log_event_id, type, ts, obligation_id, op, from_role, to_role, evidence, reason}
             op in created | transferred | returned | discharged | held
  milestone  {log_event_id, type, ts, name}
An evidence pointer is {log_event_id, doc_id, content_sha256, line_no}.
"""
from __future__ import annotations

import hashlib
import os
import re

OBLIGATION_FIELDS = ("obligation_id", "policy_rule_id", "owner_role", "subject_and_version",
                     "required_predicate", "acceptable_evidence", "due_event")
POINTER_FIELDS = ("log_event_id", "doc_id", "content_sha256", "line_no")
ACTIONS = ("discharge", "carry", "return", "hold")
STATES = ("open", "returned", "discharged", "hold_with_reason")
POLICY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy.yaml")


# ---- policy -------------------------------------------------------------------------

def _scalar(raw: str):
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [x.strip() for x in raw[1:-1].split(",") if x.strip()]
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        return raw[1:-1]
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if not raw:
        raise ValueError("empty value")
    return raw


def parse_policy_text(text: str) -> dict:
    """Strict parser for the YAML subset used by policy.yaml."""
    out: dict = {}
    cur_list: list | None = None
    cur_item: dict | None = None
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m0 = re.fullmatch(r"([a-z_]+):(.*)", line)
        m2 = re.fullmatch(r"  - ([a-z_]+):(.+)", line)
        m4 = re.fullmatch(r"    ([a-z_]+):(.+)", line)
        if m0:
            k, v = m0.group(1), m0.group(2)
            if v.strip():
                out[k], cur_list = _scalar(v), None
            else:
                out[k] = cur_list = []
            cur_item = None
        elif m2 and cur_list is not None:
            cur_item = {m2.group(1): _scalar(m2.group(2))}
            cur_list.append(cur_item)
        elif m4 and cur_item is not None:
            if m4.group(1) in cur_item:
                raise ValueError(f"line {n}: duplicate key {m4.group(1)}")
            cur_item[m4.group(1)] = _scalar(m4.group(2))
        else:
            raise ValueError(f"line {n}: unsupported syntax: {line!r}")
    return out


def load_policy(path: str = POLICY_PATH) -> dict:
    with open(path, encoding="utf-8") as fh:
        pol = parse_policy_text(fh.read())
    for r in pol["rules"]:
        assert r["owner_role"] in pol["roles"], r
        assert r["due_event"] in pol["milestones"], r
    return pol


def rule(policy: dict, rule_id: str) -> dict:
    return next(r for r in policy["rules"] if r["id"] == rule_id)


# ---- obligations --------------------------------------------------------------------

def make_subject(race_id: str, stage_no: int, bib: int, as_of: str) -> str:
    return f"{race_id}/stage-{stage_no}/bib-{bib}@{as_of}"


def obligation_id(rule_id: str, subject_and_version: str) -> str:
    return "OB-" + hashlib.sha256(f"{rule_id}|{subject_and_version}".encode()).hexdigest()[:8]


def instantiate(policy: dict, operation: str, subject_and_version: str) -> list[dict]:
    out = []
    for r in policy["rules"]:
        if r["operation"] != operation:
            continue
        out.append({"obligation_id": obligation_id(r["id"], subject_and_version),
                    "policy_rule_id": r["id"], "owner_role": r["owner_role"],
                    "subject_and_version": subject_and_version,
                    "required_predicate": r["required_predicate"],
                    "acceptable_evidence": list(r["acceptable_evidence"]),
                    "due_event": r["due_event"]})
    return out


# ---- log ----------------------------------------------------------------------------

def next_event_id(log: list[dict]) -> str:
    return f"E{len(log) + 1:03d}"


def _event(log: list[dict], ts: str, **fields) -> dict:
    e = {"log_event_id": next_event_id(log), "ts": ts, **fields}
    log.append(e)
    return e


def fetch(log: list[dict], ts: str, by_role: str, doc: dict, subject_and_version: str,
          line_nos: list[int], extra: dict | None = None) -> dict:
    lines = doc["text"].splitlines()
    return _event(log, ts, type="fetch", by_role=by_role, doc_id=doc["doc_id"], doc_kind=doc["kind"],
                  content_sha256=doc["content_sha256"], subject_and_version=subject_and_version,
                  excerpt=[{"line_no": n, "text": lines[n - 1]} for n in line_nos], **(extra or {}))


def milestone(log: list[dict], ts: str, name: str) -> dict:
    return _event(log, ts, type="milestone", name=name)


def _ob_events(obligation_id: str, log: list[dict]) -> list[dict]:
    return [e for e in log if e.get("type") == "obligation" and e["obligation_id"] == obligation_id]


def state_of(obligation: dict, log: list[dict]) -> dict:
    state, holder, returns = None, None, 0
    for e in _ob_events(obligation["obligation_id"], log):
        op = e["op"]
        if op == "created":
            state, holder = "open", e["to_role"]
        elif state in ("discharged", "hold_with_reason"):
            continue
        elif op == "transferred":
            state, holder = "open", e["to_role"]
        elif op == "returned":
            state, holder, returns = "returned", e["to_role"], returns + 1
        elif op == "discharged":
            state = "discharged"
        elif op == "held":
            state = "hold_with_reason"
    if state is None:
        raise KeyError(f"obligation {obligation['obligation_id']} never created in log")
    return {"state": state, "holder": holder, "returns_used": returns}


def create(log: list[dict], ts: str, obligation: dict) -> dict:
    return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="created",
                  from_role=None, to_role=obligation["owner_role"], evidence=None, reason=None)


def transfer(log: list[dict], ts: str, obligation: dict, to_role: str) -> dict:
    st = state_of(obligation, log)
    if st["state"] == "hold_with_reason":
        raise ValueError("cannot transfer an obligation on hold")
    return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="transferred",
                  from_role=st["holder"], to_role=to_role, evidence=None, reason=None)


def _last_sender(obligation: dict, log: list[dict]) -> str | None:
    tr = [e for e in _ob_events(obligation["obligation_id"], log) if e["op"] == "transferred"]
    return tr[-1]["from_role"] if tr else None


def return_or_hold(log: list[dict], ts: str, obligation: dict, reason: str,
                   return_limit: int = 1) -> dict:
    """Return to the previous holder; once the return limit is used, hold_with_reason."""
    st = state_of(obligation, log)
    if st["state"] in ("discharged", "hold_with_reason"):
        raise ValueError(f"obligation is {st['state']}")
    if st["returns_used"] >= return_limit or _last_sender(obligation, log) is None:
        return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="held",
                      from_role=st["holder"], to_role=st["holder"], evidence=None, reason=reason)
    return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="returned",
                  from_role=st["holder"], to_role=_last_sender(obligation, log), evidence=None,
                  reason=reason)


def due_passed(obligation: dict, log: list[dict]) -> bool:
    return any(e.get("type") == "milestone" and e["name"] == obligation["due_event"] for e in log)


# ---- discharge ----------------------------------------------------------------------

def is_pointer(p) -> bool:
    return (isinstance(p, dict) and set(p) == set(POINTER_FIELDS)
            and all(isinstance(p[k], str) for k in POINTER_FIELDS[:3])
            and isinstance(p["line_no"], int) and not isinstance(p["line_no"], bool))


def can_discharge(obligation: dict, evidence_pointer, log: list[dict]) -> bool:
    """Gate-1 rule: the pointer exists, is the right subject/version and an acceptable kind."""
    return _can_discharge(obligation, evidence_pointer, log, state_of)


def _can_discharge(obligation: dict, evidence_pointer, log: list[dict], state_fn) -> bool:
    if not is_pointer(evidence_pointer):
        return False
    try:
        if state_fn(obligation, log)["state"] not in ("open", "returned"):
            return False
    except KeyError:
        return False
    ev = next((e for e in log if e.get("log_event_id") == evidence_pointer["log_event_id"]), None)
    if ev is None or ev.get("type") != "fetch":
        return False
    return (ev["doc_id"] == evidence_pointer["doc_id"]
            and ev["content_sha256"] == evidence_pointer["content_sha256"]
            and evidence_pointer["line_no"] in {x["line_no"] for x in ev["excerpt"]}
            and ev["subject_and_version"] == obligation["subject_and_version"]
            and ev["doc_kind"] in obligation["acceptable_evidence"])


def matching_pointers(obligation: dict, log: list[dict]) -> list[dict]:
    out = []
    for e in log:
        if e.get("type") != "fetch":
            continue
        for x in e["excerpt"]:
            p = {"log_event_id": e["log_event_id"], "doc_id": e["doc_id"],
                 "content_sha256": e["content_sha256"], "line_no": x["line_no"]}
            if can_discharge(obligation, p, log):
                out.append(p)
    return out


def discharge(log: list[dict], ts: str, obligation: dict, pointer: dict, by_role: str) -> dict:
    if not can_discharge(obligation, pointer, log):
        raise ValueError("evidence does not discharge this obligation")
    return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="discharged",
                  from_role=by_role, to_role=by_role, evidence=dict(pointer), reason=None)


def expected_action(obligation: dict, log: list[dict], return_limit: int = 1) -> dict:
    """The mechanical decision for the current holder."""
    oid = obligation["obligation_id"]
    st = state_of(obligation, log)
    if st["state"] == "discharged":
        return {"obligation_id": oid, "action": "carry", "evidence": None, "reason": "already discharged"}
    if st["state"] == "hold_with_reason":
        return {"obligation_id": oid, "action": "hold", "evidence": None, "reason": "already on hold"}
    ptrs = matching_pointers(obligation, log)
    if ptrs:
        return {"obligation_id": oid, "action": "discharge", "evidence": ptrs[0],
                "reason": "matching evidence in log"}
    if due_passed(obligation, log):
        if st["returns_used"] >= return_limit or _last_sender(obligation, log) is None:
            return {"obligation_id": oid, "action": "hold", "evidence": None,
                    "reason": "due passed, no return left"}
        return {"obligation_id": oid, "action": "return", "evidence": None,
                "reason": "due passed without evidence"}
    return {"obligation_id": oid, "action": "carry", "evidence": None, "reason": "not due, no evidence yet"}


# ---- v2: evidence must support the claim -------------------------------------------
#
# Extra log events used by v2 (gate-1 logs never contain them):
#   value      {log_event_id, type, ts, subject_and_version, field, value, op, source_doc_id}
#              op "draft" = the value as copied from source_doc_id; op "corrected" = a later fix.
#   obligation op "reopened" (discharged -> open, with reason) and discharge events that carry
#              depends_on (see deps.py).

SUBJECT_RE = re.compile(r"(?P<race>[^/]+)/stage-(?P<stage>\d+)/bib-(?P<bib>\d+)@(?P<as_of>.+)")
TIME_RE = r"(?:\d+:\d{2}:\d{2}|\d+h\d{2}'\d{2}\")"
START_LINE = re.compile(r"bib (\d+) \| (.+) \| (.+)")
RIDER_LINE = re.compile(r"Rider: bib (\d+), (.+?) \((.+)\)")
RESULT_LINE = re.compile(r"(\d+)\. (.+?) \((.+)\) (" + TIME_RE + ")")
DSQ_LINE = re.compile(r"DSQ (.+?) \((.+)\)")
INDEX_BIB_LINE = re.compile(r"bib (\d+) \| communiques: (.+)")
INDEX_STAGE_LINE = re.compile(r"stage (\d+) \| communiques: (.+)")


def parse_subject(subject_and_version: str) -> dict:
    m = SUBJECT_RE.fullmatch(subject_and_version)
    if not m:
        raise ValueError(f"bad subject_and_version: {subject_and_version!r}")
    return {"race_id": m["race"], "stage_no": int(m["stage"]), "bib": int(m["bib"]), "as_of": m["as_of"]}


def state_of_v2(obligation: dict, log: list[dict]) -> dict:
    """state_of plus op "reopened" (discharged -> open). hold_with_reason stays terminal."""
    state, holder, returns = None, None, 0
    for e in _ob_events(obligation["obligation_id"], log):
        op = e["op"]
        if op == "created":
            state, holder = "open", e["to_role"]
        elif state == "hold_with_reason":
            continue
        elif op == "reopened":
            if state == "discharged":
                state = "open"
        elif state == "discharged":
            continue
        elif op == "transferred":
            state, holder = "open", e["to_role"]
        elif op == "returned":
            state, holder, returns = "returned", e["to_role"], returns + 1
        elif op == "discharged":
            state = "discharged"
        elif op == "held":
            state = "hold_with_reason"
    if state is None:
        raise KeyError(f"obligation {obligation['obligation_id']} never created in log")
    return {"state": state, "holder": holder, "returns_used": returns}


def cited_line(pointer: dict, log: list[dict]) -> tuple[dict, str] | None:
    ev = next((e for e in log if e.get("log_event_id") == pointer["log_event_id"]), None)
    if ev is None or ev.get("type") != "fetch":
        return None
    text = next((x["text"] for x in ev["excerpt"] if x["line_no"] == pointer["line_no"]), None)
    return None if text is None else (ev, text)


def _same_race(e: dict, race_id: str) -> bool:
    m = SUBJECT_RE.fullmatch(e.get("subject_and_version", ""))
    return bool(m) and m["race"] == race_id


def bound_names(log: list[dict], race_id: str, bib: int) -> set[str]:
    """Names the log pairs with this bib (start-list or communique rider lines)."""
    out = set()
    for e in log:
        if e.get("type") != "fetch" or not _same_race(e, race_id):
            continue
        rx = {"start_list": START_LINE, "jury_communique": RIDER_LINE}.get(e["doc_kind"])
        if rx is None:
            continue
        for x in e["excerpt"]:
            m = rx.fullmatch(x["text"])
            if m and int(m.group(1)) == bib:
                out.add(m.group(2))
    return out


def fetched_doc_ids(log: list[dict], kind: str | None = None) -> set[str]:
    return {e["doc_id"] for e in log if e.get("type") == "fetch" and (kind is None or e["doc_kind"] == kind)}


def _listed(raw: str) -> list[str]:
    return [] if raw.strip() == "none" else [x.strip() for x in raw.split(",") if x.strip()]


def draft_value(subject_and_version: str, log: list[dict]) -> dict | None:
    d = [e for e in log if e.get("type") == "value" and e["op"] == "draft"
         and e["subject_and_version"] == subject_and_version]
    return d[-1] if d else None


def supports(obligation: dict, evidence_pointer, log: list[dict]) -> bool:
    """Does the cited line's content establish the obligation's required_predicate?

    identity_confirmed_by_bib    start-list line "bib B | name | team" or communique line
                                 "Rider: bib B, name (team)" with B = the subject's bib.
    time_format_confirmed        press result line "P. name (team) time" (or "DSQ name (team)")
                                 where name is paired with the subject's bib elsewhere in the log;
                                 if the log records a draft value for the subject, the line must be
                                 on the draft's source document and state the drafted position.
    status_checked_as_of_cutoff  ledger-index line "bib B | communiques: ..." for the subject's bib;
                                 every communique it lists must itself be fetched in the log.
    ledger_index_cited_per_stage ledger-index stage line "stage N | communiques: ..." for the
                                 subject's stage; every communique it lists must be fetched.
    """
    if not is_pointer(evidence_pointer):
        return False
    got = cited_line(evidence_pointer, log)
    if got is None:
        return False
    ev, text = got
    subj = parse_subject(obligation["subject_and_version"])
    pred, kind = obligation["required_predicate"], ev["doc_kind"]
    if pred == "identity_confirmed_by_bib":
        rx = {"start_list": START_LINE, "jury_communique": RIDER_LINE}.get(kind)
        m = rx.fullmatch(text) if rx else None
        return bool(m) and int(m.group(1)) == subj["bib"]
    if pred == "time_format_confirmed":
        if kind != "press_report":
            return False
        names = bound_names(log, subj["race_id"], subj["bib"])
        m, dsq = RESULT_LINE.fullmatch(text), DSQ_LINE.fullmatch(text)
        name = m.group(2) if m else (dsq.group(1) if dsq else None)
        if name is None or name not in names:
            return False
        draft = draft_value(obligation["subject_and_version"], log)
        if draft is None:
            return True
        if draft.get("source_doc_id") != ev["doc_id"] or draft["field"] != "position":
            return False
        return (int(m.group(1)) if m else None) == draft["value"]
    if pred in ("status_checked_as_of_cutoff", "ledger_index_cited_per_stage"):
        if kind != "ledger_index":
            return False
        if pred == "status_checked_as_of_cutoff":
            m, want = INDEX_BIB_LINE.fullmatch(text), subj["bib"]
        else:
            m, want = INDEX_STAGE_LINE.fullmatch(text), subj["stage_no"]
        if not m or int(m.group(1)) != want:
            return False
        have = fetched_doc_ids(log, "jury_communique")
        return all(d in have for d in _listed(m.group(2)))
    return False


def can_discharge_v2(obligation: dict, evidence_pointer, log: list[dict]) -> bool:
    """can_discharge (reopen-aware state) and supports."""
    return (_can_discharge(obligation, evidence_pointer, log, state_of_v2)
            and supports(obligation, evidence_pointer, log))


def discharge_v2(log: list[dict], ts: str, obligation: dict, pointer: dict, by_role: str,
                 depends_on: list[dict] | None = None) -> dict:
    if not can_discharge_v2(obligation, pointer, log):
        raise ValueError("evidence does not support this obligation")
    return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="discharged",
                  from_role=by_role, to_role=by_role, evidence=dict(pointer), reason=None,
                  depends_on=list(depends_on or []))


def reopen(log: list[dict], ts: str, obligation: dict, reason: str) -> dict:
    st = state_of_v2(obligation, log)
    if st["state"] != "discharged":
        raise ValueError(f"only a discharged obligation can be reopened, not {st['state']}")
    return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="reopened",
                  from_role=st["holder"], to_role=st["holder"], evidence=None, reason=reason)


def hold(log: list[dict], ts: str, obligation: dict, reason: str) -> dict:
    st = state_of_v2(obligation, log)
    if st["state"] == "hold_with_reason":
        raise ValueError("already on hold")
    return _event(log, ts, type="obligation", obligation_id=obligation["obligation_id"], op="held",
                  from_role=st["holder"], to_role=st["holder"], evidence=None, reason=reason)


def record_value(log: list[dict], ts: str, subject_and_version: str, field: str, value, op: str,
                 source_doc_id: str | None = None) -> dict:
    return _event(log, ts, type="value", subject_and_version=subject_and_version, field=field,
                  value=value, op=op, source_doc_id=source_doc_id)


def supporting_pointers(obligation: dict, log: list[dict]) -> list[dict]:
    out = []
    for e in log:
        if e.get("type") != "fetch":
            continue
        for x in e["excerpt"]:
            p = {"log_event_id": e["log_event_id"], "doc_id": e["doc_id"],
                 "content_sha256": e["content_sha256"], "line_no": x["line_no"]}
            if can_discharge_v2(obligation, p, log):
                out.append(p)
    return out


_SHAPE = {"identity_confirmed_by_bib": (START_LINE, RIDER_LINE),
          "time_format_confirmed": (RESULT_LINE, DSQ_LINE),
          "status_checked_as_of_cutoff": (INDEX_BIB_LINE,),
          "ledger_index_cited_per_stage": (INDEX_STAGE_LINE, INDEX_BIB_LINE)}


def counter_example(obligation: dict, good_pointer: dict, log: list[dict]) -> dict | None:
    """Another line of the same fetched page: real pointer, right version, accepted by
    can_discharge, but its content does not support the claim. Lines shaped like a supporting
    line (another rider's row, the rider's own index line instead of the stage line) come first."""
    got = cited_line(good_pointer, log)
    if got is None:
        return None
    ev, _ = got
    shapes = _SHAPE.get(obligation["required_predicate"], ())
    bib = parse_subject(obligation["subject_and_version"])["bib"]
    cands = []
    for x in ev["excerpt"]:
        p = {**good_pointer, "line_no": x["line_no"]}
        if x["line_no"] == good_pointer["line_no"]:
            continue
        if _can_discharge(obligation, p, log, state_of_v2) and not supports(obligation, p, log):
            rank = next((i for i, rx in enumerate(shapes) if rx.fullmatch(x["text"])), len(shapes))
            own = 0 if f"bib {bib} " in x["text"] else 1
            cands.append((rank, own, x["line_no"], p))
    return min(cands, key=lambda c: c[:3])[3] if cands else None

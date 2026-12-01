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
          line_nos: list[int]) -> dict:
    lines = doc["text"].splitlines()
    return _event(log, ts, type="fetch", by_role=by_role, doc_id=doc["doc_id"], doc_kind=doc["kind"],
                  content_sha256=doc["content_sha256"], subject_and_version=subject_and_version,
                  excerpt=[{"line_no": n, "text": lines[n - 1]} for n in line_nos])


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
    if not is_pointer(evidence_pointer):
        return False
    try:
        if state_of(obligation, log)["state"] not in ("open", "returned"):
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

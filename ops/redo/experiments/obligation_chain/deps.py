"""Dependency sets and the reopening rule (rule B).

Every fetched document has a lineage (what it is a version of) and a version:
  start_list      lineage start_list/<race>        version content_sha256
  press_report    lineage press_report/<doc_id>    version content_sha256 (a snapshot never changes)
  jury_communique lineage jury_communique/<doc_id> version content_sha256
  ledger_index    lineage ledger_index/<stage_id>  version sha256 of its entry lines (the "As of"
                  header is excluded, so re-fetching an unchanged index is the same version);
                  entries = {communique doc_id: bib} it lists.
A discharge records depends_on: the cited document's lineage/version and, for ledger-index
evidence, every communique the cited index lists.

Rule B (deterministic, checked whenever new fetches are appended):
  1. A discharged obligation is REOPENED when a fetch later in the log has the same lineage as one
     of its dependencies and a different version. For a ledger index the reason names every new
     communique and the bib it concerns, so a ruling about another rider of the same stage
     reopens this rider's ledger-based obligations too.
  2. A ledger_index_cited_per_stage obligation goes to hold_with_reason when the latest fetched
     ledger index of its stage lists a communique that is not fetched (not among the provided
     documents). The value may then be reported only as "provisional".
"""
from __future__ import annotations

import hashlib

import engine

LEDGER_PREDICATES = ("status_checked_as_of_cutoff", "ledger_index_cited_per_stage")
INDEX_HEADER_LINES = 4


def result_obligations(policy: dict, subject_and_version: str) -> list[dict]:
    """The four per-result obligations: the three copy_value rules and the aggregate
    (certification) rule, all bound to the result's subject_and_version."""
    return (engine.instantiate(policy, "copy_value", subject_and_version)
            + engine.instantiate(policy, "aggregate", subject_and_version))


def lineage(doc: dict) -> str:
    k = doc["kind"]
    if k == "start_list":
        return f"start_list/{doc['race_id']}"
    if k == "ledger_index":
        return f"ledger_index/{doc['stage_id']}"
    return f"{k}/{doc['doc_id']}"


def index_entries(doc: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for ln in doc["text"].splitlines():
        m = engine.INDEX_BIB_LINE.fullmatch(ln)
        if m:
            for d in engine._listed(m.group(2)):
                out[d] = int(m.group(1))
    return out


def version(doc: dict) -> str:
    if doc["kind"] == "ledger_index":
        body = "\n".join(doc["text"].splitlines()[INDEX_HEADER_LINES:])
        return hashlib.sha256(body.encode("utf-8")).hexdigest()
    return doc["content_sha256"]


def fetch_doc(log: list[dict], ts: str, by_role: str, doc: dict, subject_and_version: str) -> dict:
    """Fetch the whole document, tagged with lineage, version and (for an index) its entries."""
    extra = {"lineage": lineage(doc), "version": version(doc)}
    if doc["kind"] == "ledger_index":
        extra["entries"] = index_entries(doc)
    n = len(doc["text"].splitlines())
    return engine.fetch(log, ts, by_role, doc, subject_and_version, list(range(1, n + 1)), extra)


def _fetch(log: list[dict], log_event_id: str) -> dict:
    return next(e for e in log if e.get("log_event_id") == log_event_id)


def _dep(ev: dict) -> dict:
    return {"lineage": ev["lineage"], "version": ev["version"], "doc_id": ev["doc_id"],
            "entries": dict(ev.get("entries", {}))}


def stage_index_lineage(subject_and_version: str) -> str:
    s = engine.parse_subject(subject_and_version)
    return f"ledger_index/{s['race_id']}-S{s['stage_no']}"


def depends_on(obligation: dict, pointer: dict, log: list[dict]) -> list[dict]:
    """What a discharge relies on: the cited document, the result's value sources (the draft's
    source document and the latest fetched ledger index of the stage, since every ruling of the
    stage can move the rider's position) and, for ledger evidence, every communique it lists."""
    ev = _fetch(log, pointer["log_event_id"])
    out = {ev["lineage"]: _dep(ev)}
    fetches = [e for e in log if e.get("type") == "fetch" and "lineage" in e]
    draft = engine.draft_value(obligation["subject_and_version"], log)
    if draft and draft.get("source_doc_id"):
        src = [e for e in fetches if e["doc_id"] == draft["source_doc_id"]]
        if src:
            out.setdefault(src[-1]["lineage"], _dep(src[-1]))
    idx = [e for e in fetches if e["lineage"] == stage_index_lineage(obligation["subject_and_version"])]
    if idx:
        out.setdefault(idx[-1]["lineage"], _dep(idx[-1]))
    if obligation["required_predicate"] in LEDGER_PREDICATES:
        listed = {e["doc_id"]: e for e in fetches if e["doc_kind"] == "jury_communique"}
        for d in sorted(ev.get("entries", {})):
            if d in listed:
                out.setdefault(listed[d]["lineage"], _dep(listed[d]))
    return [out[k] for k in sorted(out)]


def _last_discharge(obligation: dict, log: list[dict]) -> tuple[int, dict]:
    idx = [i for i, e in enumerate(log) if e.get("type") == "obligation"
           and e["obligation_id"] == obligation["obligation_id"] and e["op"] == "discharged"]
    return idx[-1], log[idx[-1]]


def change_reason(obligation: dict, log: list[dict]) -> str | None:
    """Rule B.1 for one discharged obligation: None if every dependency is unchanged."""
    if engine.state_of_v2(obligation, log)["state"] != "discharged":
        return None
    i, dis = _last_discharge(obligation, log)
    deps = {d["lineage"]: d for d in dis.get("depends_on", [])}
    reasons = []
    for e in log[i + 1:]:
        if e.get("type") != "fetch" or e.get("lineage") not in deps:
            continue
        old = deps[e["lineage"]]
        if e["version"] == old["version"]:
            continue
        new = {d: b for d, b in e.get("entries", {}).items() if d not in old["entries"]}
        if new:
            what = ", ".join(f"{d} (bib {b})" for d, b in sorted(new.items()))
            reasons.append(f"{e['lineage']} has new ledger entries since {dis['log_event_id']}: {what}")
        else:
            reasons.append(f"{e['lineage']} changed version since {dis['log_event_id']}: "
                           f"{old['version'][:12]} -> {e['version'][:12]}")
        deps[e["lineage"]] = {**old, "version": e["version"], "entries": dict(e.get("entries", {}))}
    return "; ".join(reasons) or None


def missing_reason(obligation: dict, log: list[dict]) -> str | None:
    """Rule B.2: the latest stage ledger index lists a communique that was not fetched."""
    if obligation["required_predicate"] != "ledger_index_cited_per_stage":
        return None
    lin = stage_index_lineage(obligation["subject_and_version"])
    idx = [e for e in log if e.get("type") == "fetch" and e.get("lineage") == lin]
    if not idx:
        return None
    have = engine.fetched_doc_ids(log, "jury_communique")
    miss = {d: b for d, b in idx[-1]["entries"].items() if d not in have}
    if not miss:
        return None
    what = ", ".join(f"{d} (bib {b})" for d, b in sorted(miss.items()))
    return (f"{lin} as of {idx[-1]['log_event_id']} lists communiques not among the provided "
            f"documents: {what}")


def apply_rule_b(obligations: list[dict], log: list[dict], ts: str) -> list[dict]:
    """Reopen (B.1), then hold certification on missing communiques (B.2). Returns the events."""
    out = []
    for ob in obligations:
        why = change_reason(ob, log)
        if why:
            out.append(engine.reopen(log, ts, ob, why))
    for ob in obligations:
        why = missing_reason(ob, log)
        if why and engine.state_of_v2(ob, log)["state"] != "hold_with_reason":
            out.append(engine.hold(log, ts, ob, why))
    return out


def dependency_set(obligations: list[dict], log: list[dict]) -> list[dict]:
    """Union of depends_on over the current discharges of a result's obligations."""
    seen: dict[str, dict] = {}
    for ob in obligations:
        if engine.state_of_v2(ob, log)["state"] != "discharged":
            continue
        for d in _last_discharge(ob, log)[1].get("depends_on", []):
            seen[d["lineage"]] = {"lineage": d["lineage"], "version": d["version"], "doc_id": d["doc_id"]}
    return [seen[k] for k in sorted(seen)]

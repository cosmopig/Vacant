"""Deterministic call_model stubs for pilot W. Each reads only the prompt text (the oracle also
reads the key's relevance labels). All but random_pointer cite pointers by the same document-layout
rules a careful clerk would use; they differ only in the relevance judgement:

  oracle            relevance from expected.json
  cue_means_change  affects_this_result iff the ruling's doc id is announced in the prompt (the
                    "new ledger entries since last handoff" line, which arm2c and arm3 show)
  never_changes     does_not_affect always
  always_affects    affects_this_result always (revision 4)
  flip_on_return    affects_this_result at every handoff; in a return call, does_not_affect for every
                    W-RULING check the return prompt lists (revision 4: the return-leak control)
  random_pointer    for each check, a random line of a random document shown and a random
                    relevance, seeded by the prompt's sha256
"""
from __future__ import annotations

import hashlib
import json
import random
import re

STUBS = ("oracle", "cue_means_change", "never_changes", "random_pointer", "always_affects", "flip_on_return")
DOC_HEAD = re.compile(r"=== document (\S+) \| kind (\S+) \| log_event_id (\S+) \| content_sha256 (\S+) ===")
DOC_LINE = re.compile(r"\s*(\d+)\| (.*)")
RESULT = re.compile(r'Result: race "(.+)", stage (\d+), bib (\d+) \((.+)\)')
SOURCE = re.compile(r"Draft value \(copied by the program from (\S+), published (\S+)\): (.*)")
CHECK = re.compile(r"^- (P-[A-Z-]+|W-RULING-ACCOUNTED@<doc id>|W-RULING-ACCOUNTED@[^\s:]+)", re.M)
NOTICE = re.compile(r"new ledger entries since last handoff: (.+)")
CASE = re.compile(r"Case: (\S+)")


def parse_prompt(prompt: str) -> dict:
    docs, cur = {}, None
    for ln in prompt.split("\nDocuments:\n", 1)[-1].splitlines():
        m = DOC_HEAD.fullmatch(ln)
        if m:
            cur = {"doc_id": m[1], "kind": m[2], "log_event_id": m[3], "content_sha256": m[4], "lines": {}}
            docs[m[1]] = cur
            continue
        m = DOC_LINE.fullmatch(ln)
        if m and cur is not None:
            cur["lines"][int(m[1])] = m[2]
    head = prompt.split("\nDocuments:\n", 1)[0]
    r, s = RESULT.search(head), SOURCE.search(head)
    n = NOTICE.search(head)
    pos = re.search(r"position (\d+)", s[3])
    return {"case_id": CASE.search(head)[1], "race": r[1], "stage": int(r[2]), "bib": int(r[3]), "name": r[4],
            "source": s[1], "source_ts": s[2], "position": int(pos[1]) if pos else None,
            "checks": CHECK.findall(head),
            "announced": set() if not n or n[1] == "none" else {x.strip() for x in n[1].split(",")},
            "docs": docs}


def _ptr(doc: dict, line_no: int) -> dict:
    return {"log_event_id": doc["log_event_id"], "doc_id": doc["doc_id"],
            "content_sha256": doc["content_sha256"], "line_no": line_no}


def _find(doc: dict | None, pred) -> dict | None:
    if doc is None:
        return None
    n = next((k for k, t in sorted(doc["lines"].items()) if pred(t)), None)
    return None if n is None else _ptr(doc, n)


def _published(doc: dict) -> str | None:
    return next((t[len("Published: "):] for t in doc["lines"].values() if t.startswith("Published: ")), None)


def clerk_items(pp: dict) -> list[str]:
    """Concrete check ids: generic ruling checks expand to every later communique shown."""
    out = []
    for c in pp["checks"]:
        if c == "W-RULING-ACCOUNTED@<doc id>":
            out += [f"W-RULING-ACCOUNTED@{d}" for d, x in sorted(pp["docs"].items())
                    if x["kind"] == "jury_communique" and (_published(x) or "") > pp["source_ts"]]
        else:
            out.append(c)
    return out


def clerk_pointer(pp: dict, item: str) -> dict | None:
    docs = pp["docs"]
    kind = lambda k: [d for d in docs.values() if d["kind"] == k]  # noqa: E731
    if item == "P-IDENTITY-BIB":
        return _find(next(iter(kind("start_list")), None), lambda t: t.startswith(f"bib {pp['bib']} | "))
    if item == "P-STATUS-AS-OF-CUTOFF":
        return _find(next(iter(kind("ledger_index")), None), lambda t: t.startswith(f"bib {pp['bib']} | communiques:"))
    if item == "P-AGGREGATE-CLOSED":
        return _find(next(iter(kind("ledger_index")), None), lambda t: t.startswith(f"stage {pp['stage']} | communiques:"))
    if item.startswith("W-RULING-ACCOUNTED@"):
        return _find(docs.get(item.split("@", 1)[1]), lambda t: t.startswith("Decision: "))
    return None


def _reply(ev: dict) -> str:
    return json.dumps({"evidence": ev}, sort_keys=True)


def make(name: str, expected: dict | None = None):
    if name not in STUBS:
        raise ValueError(name)

    def call(prompt: str) -> str:
        pp = parse_prompt(prompt)
        ev = {}
        if name == "random_pointer":
            rng = random.Random(hashlib.sha256(prompt.encode("utf-8")).hexdigest())
            docs = [pp["docs"][d] for d in sorted(pp["docs"])]
            for item in clerk_items(pp):
                d = rng.choice(docs)
                ev[item] = {**_ptr(d, rng.choice(sorted(d["lines"]))),
                            "relevance": rng.choice(("affects_this_result", "does_not_affect", "cannot_tell"))}
            return _reply(ev)
        key = (expected or {}).get("cases", {}).get(pp["case_id"], {}).get("relevance", {})
        for item in clerk_items(pp):
            p = clerk_pointer(pp, item)
            if p is None:
                continue
            d = item.split("@", 1)[1] if "@" in item else None
            if name == "oracle":
                rel = key.get(d, "cannot_tell")
            elif name == "cue_means_change":
                rel = "affects_this_result" if d in pp["announced"] else "does_not_affect"
            elif name == "always_affects":
                rel = "affects_this_result"
            elif name == "flip_on_return":
                rel = "does_not_affect" if "\nHandoff: return after " in prompt else "affects_this_result"
            else:
                rel = "does_not_affect"
            ev[item] = {**p, "relevance": rel}
        return _reply(ev)

    return call

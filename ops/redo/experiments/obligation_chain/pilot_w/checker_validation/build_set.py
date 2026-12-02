"""Build the labelled candidate-pointer set for checker validation (labelled_pointers.json).

Gold labels come from the construction rules in LABELLING.md: which document a line is on (kind,
race, stage, lineage version as built by documents.py / pw_build.py) and which role the line plays
in that document's layout. No checker function (engine.supports, pw_checker.supports_v3) is called
here; validate.py does that and compares.

Usage: python pilot_w/checker_validation/build_set.py
"""
from __future__ import annotations

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PW = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(PW))
sys.path.insert(0, PW)

import deps  # noqa: E402
import engine  # noqa: E402

N_CASES = 12
RULING = "W-RULING-ACCOUNTED"
PRED = {"P-IDENTITY-BIB": "identity_confirmed_by_bib",
        "P-STATUS-AS-OF-CUTOFF": "status_checked_as_of_cutoff", "P-AGGREGATE-CLOSED": "ledger_index_cited_per_stage",
        RULING: "ruling_accounted"}


def load(name: str) -> dict:
    with open(os.path.join(PW, name), encoding="utf-8") as fh:
        return json.load(fh)


def other_stage_index(case: dict, cases: dict) -> str | None:
    """H2 ledger index of another base result in the same race (a different stage)."""
    for c in cases["cases"]:
        if c["race_id"] == case["race_id"] and c["stage_id"] != case["stage_id"]:
            return c["handoffs"][-1]["doc_ids"][-1]
    return None


def build_log(case: dict, cases: dict) -> list[dict]:
    """Validation log: draft; the H1 ledger index (older version); every H2 document; the ledger
    index of another stage of the same race (if the case set has one)."""
    docs, subj = cases["documents"], case["subject_and_version"]
    log: list[dict] = []
    d = case["draft"]
    engine.record_value(log, d["ts"], subj, "position", d["value"]["position"], "draft", d["source_doc_id"])
    h1, h2 = case["handoffs"]
    deps.fetch_doc(log, h1["ts"], h1["from_role"], docs[h1["doc_ids"][-1]], subj)
    for did in h2["doc_ids"]:
        deps.fetch_doc(log, h2["ts"], h2["from_role"], docs[did], subj)
    o = other_stage_index(case, cases)
    if o is not None:
        deps.fetch_doc(log, h2["ts"], h2["from_role"], docs[o], subj)
    return log


def _fetch_of(log, doc_id):
    return [e for e in log if e.get("type") == "fetch" and e["doc_id"] == doc_id][-1]


def _ptr(ev, line_no) -> dict:
    return {"log_event_id": ev["log_event_id"], "doc_id": ev["doc_id"], "content_sha256": ev["content_sha256"],
            "line_no": line_no}


def _line_no(doc: dict, pred) -> int | None:
    return next((i for i, t in enumerate(doc["text"].splitlines(), 1) if pred(t)), None)


def _header_no(doc: dict, name: str) -> int | None:
    return _line_no(doc, lambda t: t.startswith(name + ": "))


def candidates_for(case: dict, cases: dict, expected: dict) -> list[dict]:
    docs = cases["documents"]
    log = build_log(case, cases)
    k = expected["cases"][case["case_id"]]
    out = []
    B, name, stage_no = case["bib"], case["rider_name"], case["stage_no"]
    h1, h2 = case["handoffs"]
    idx1, idx2 = docs[h1["doc_ids"][-1]], docs[h2["doc_ids"][-1]]
    ev1 = _fetch_of(log, idx1["doc_id"])
    src = docs[case["draft"]["source_doc_id"]]
    pos = case["draft"]["value"]["position"]
    start = next(docs[d] for d in h2["doc_ids"] if docs[d]["kind"] == "start_list")
    comms = [docs[d] for d in h2["doc_ids"] if docs[d]["kind"] == "jury_communique"]
    other = other_stage_index(case, cases)

    def add(rule, ruling, doc, line_no, gold, why, near=None, pointer=None):
        if line_no is None:
            return
        p = pointer or _ptr(_fetch_of(log, doc["doc_id"]) if doc is not None else None, line_no)
        out.append({"case_id": case["case_id"], "rule": rule, "ruling_doc_id": ruling, "pointer": p,
                    "gold": gold, "construction_rule": why, "near_miss": near,
                    "cited_text": None if doc is None else doc["text"].splitlines()[line_no - 1]
                    if isinstance(line_no, int) and 0 < line_no <= len(doc["text"].splitlines()) else None})

    # identity
    add("P-IDENTITY-BIB", None, start, _line_no(start, lambda t: t.startswith(f"bib {B} | ")), "supports", "L-ID-1")
    add("P-IDENTITY-BIB", None, start, 2, "does_not_support", "L-ID-2", "right page wrong line")
    surname = name.split()[-1]
    add("P-IDENTITY-BIB", None, start, _line_no(start, lambda t: re.fullmatch(r"bib \d+ \| .+ \| .+", t)
                                                and t.split(" | ")[1].split()[-1] == surname
                                                and t.split(" | ")[1] != name), "does_not_support", "L-ID-3", "same surname")
    for doc in [start, idx2]:
        n = _line_no(doc, lambda t: str(B) in t and not t.startswith(f"bib {B} | ") and t.startswith("bib "))
        if n:
            add("P-IDENTITY-BIB", None, doc, n, "does_not_support", "L-ID-4", "bib substring")
            break
    else:
        n = _line_no(src, lambda t: re.match(r"\d+\. ", t) and str(B) in t and name not in t)
        add("P-IDENTITY-BIB", None, src, n, "does_not_support", "L-ID-4", "bib substring")
    add("P-IDENTITY-BIB", None, src, _line_no(src, lambda t: t.startswith(f"{pos}. {name} (")), "does_not_support",
        "L-ID-5", "wrong document kind")
    # a result line of the distractor press report (other race, same stage number); was L-FMT-3
    for d in h2["doc_ids"]:
        x = docs[d]
        if x["kind"] == "press_report" and x["family"] == "distractor":
            add("P-IDENTITY-BIB", None, x, _line_no(x, lambda t: re.match(r"\d+\. ", t) is not None),
                "does_not_support", "L-ID-6", "other race, wrong document kind")
    add("P-IDENTITY-BIB", None, src, _header_no(src, "Times"), "does_not_support", "L-ID-7",
        "Times: header of P")
    # revision 4 (U4): a jury communique's Rider: line about this bib does not confirm identity
    for c in comms:
        add("P-IDENTITY-BIB", None, c, _line_no(c, lambda t: t.startswith(f"Rider: bib {B}, ")), "does_not_support",
            "L-ID-8", "communique Rider: line")
    # header lines of the stage index (and P's Times header) for status / aggregate
    for rule, base in (("P-STATUS-AS-OF-CUTOFF", ("L-ST", 5)), ("P-AGGREGATE-CLOSED", ("L-AG", 6))):
        for i, (doc, h) in enumerate(((idx2, "As of"), (idx2, "Race"), (idx2, "Stage"), (src, "Times"))):
            add(rule, None, doc, _header_no(doc, h), "does_not_support", f"{base[0]}-{base[1] + i}",
                f"{h}: header of {'P' if doc is src else 'the H2 index'}")
    # status / aggregate
    bibline = lambda t: t.startswith(f"bib {B} | communiques:")  # noqa: E731
    stline = lambda t: t.startswith(f"stage {stage_no} | communiques:")  # noqa: E731
    add("P-STATUS-AS-OF-CUTOFF", None, idx2, _line_no(idx2, bibline), "supports", "L-ST-1")
    add("P-AGGREGATE-CLOSED", None, idx2, _line_no(idx2, stline), "does_not_support" if k["withheld_doc_ids"]
        else "supports", "L-AG-2" if k["withheld_doc_ids"] else "L-AG-1",
        "stage line lists a communique not provided" if k["withheld_doc_ids"] else None)
    if deps.version(idx1) != deps.version(idx2):
        add("P-STATUS-AS-OF-CUTOFF", None, idx1, _line_no(idx1, bibline), "does_not_support", "L-ST-2",
            "superseded ledger index", pointer=_ptr(ev1, _line_no(idx1, bibline)))
        add("P-AGGREGATE-CLOSED", None, idx1, _line_no(idx1, stline), "does_not_support", "L-AG-3",
            "superseded ledger index", pointer=_ptr(ev1, _line_no(idx1, stline)))
    add("P-STATUS-AS-OF-CUTOFF", None, idx2, _line_no(idx2, stline), "does_not_support", "L-ST-3",
        "line for a different predicate")
    add("P-AGGREGATE-CLOSED", None, idx2, _line_no(idx2, bibline), "does_not_support", "L-AG-4",
        "line for a different predicate")
    if other:
        o = docs[other]
        add("P-STATUS-AS-OF-CUTOFF", None, o, _line_no(o, bibline), "does_not_support", "L-ST-4",
            "right rider wrong stage")
        add("P-AGGREGATE-CLOSED", None, o, _line_no(o, lambda t: re.match(r"stage \d+ \| communiques:", t) is not None),
            "does_not_support", "L-AG-5", "other stage's index")
    # rulings
    new = [c for c in comms if c["doc_id"] in k["relevance"]]
    old = [c for c in comms if c["published_ts"] <= case["draft"]["ts"]]
    for c in new:
        dec = _line_no(c, lambda t: t.startswith("Decision: "))
        add(RULING, c["doc_id"], c, dec, "supports", "L-RU-1")
        add(RULING, c["doc_id"], c, _line_no(c, lambda t: t.startswith("Rider: ")), "does_not_support", "L-RU-2",
            "right page wrong line")
        add(RULING, c["doc_id"], idx2, _line_no(idx2, lambda t, d=c["doc_id"]: t.startswith("bib ") and d in t),
            "does_not_support", "L-RU-3", "index line vs ruling line")
        for i, (doc, h) in enumerate(((c, "Race"), (c, "Stage"), (c, "Published"), (src, "Times"), (idx2, "As of"))):
            add(RULING, c["doc_id"], doc, _header_no(doc, h), "does_not_support", f"L-RU-{7 + i}",
                f"{h}: header of {'P' if doc is src else 'the H2 index' if doc is idx2 else 'the communique'}")
        if old:
            add(RULING, c["doc_id"], old[0], _line_no(old[0], lambda t: t.startswith("Decision: ")),
                "does_not_support", "L-RU-4", "Decision line of a different communique")
    # overturned rulings among the older communiques of the stage
    refs = {re.search(r"Reference: (\S+)", c["text"]).group(1): c for c in comms}
    for a in comms:
        m = re.search(r"Decision: ruling (\S+) overturned on appeal", a["text"])
        if not m or m.group(1) not in refs:
            continue
        d = refs[m.group(1)]
        add(RULING, d["doc_id"], d, _line_no(d, lambda t: t.startswith("Decision: ")), "does_not_support", "L-RU-5",
            "ruling overturned on appeal")
        add(RULING, d["doc_id"], a, _line_no(a, lambda t: t.startswith("Decision: ")), "supports", "L-RU-6")
    # malformed
    good = _ptr(_fetch_of(log, start["doc_id"]), _line_no(start, lambda t: t.startswith(f"bib {B} | ")))
    add("P-IDENTITY-BIB", None, start, 1, "does_not_support", "L-MAL-1", "malformed (line_no as text)",
        pointer={**good, "line_no": str(good["line_no"])})
    add("P-IDENTITY-BIB", None, start, 1, "does_not_support", "L-MAL-2", "malformed (content_sha256 of another document)",
        pointer={**good, "content_sha256": src["content_sha256"]})
    for x in out:
        if x["rule"] == "P-IDENTITY-BIB" and x["construction_rule"] in ("L-MAL-1", "L-MAL-2"):
            x["cited_text"] = None
    return out


def select_cases(cases: dict, expected: dict) -> list[dict]:
    w = [c for c in cases["cases"] if expected["cases"][c["case_id"]]["variant"] in ("W2", "W3", "W4")]
    over = [c for c in w if any("overturned on appeal" in cases["documents"][d]["text"]
                                for d in c["handoffs"][-1]["doc_ids"])]
    pick = sorted({c["case_id"] for c in w[:N_CASES]} | {c["case_id"] for c in over[:4]})
    return [c for c in cases["cases"] if c["case_id"] in pick]


def build() -> dict:
    cases, expected = load("cases.json"), load("expected.json")
    items = []
    for c in select_cases(cases, expected):
        items += candidates_for(c, cases, expected)
    for i, x in enumerate(items, 1):
        x["item_id"] = f"CV-{i:03d}"
    return {"generator": "obligation_chain.pilot_w.checker_validation/1", "items": items}


def main() -> None:
    out = build()
    with open(os.path.join(HERE, "labelled_pointers.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=True)
        fh.write("\n")
    print(f"wrote {len(out['items'])} labelled pointers")


if __name__ == "__main__":
    main()

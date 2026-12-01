"""Build the ability-gate batch: gate_ability/cases.json and expected.json.

pw_build.build with another seed (20261202) and the same rules, keeping only W2 and W3 (20 each).
No stage of the main batch is used (pw_build.build(exclude_stage_ids=...)); the builder asserts
that no stage, (race name, stage number) or ruling communique (doc id or content) is shared.
The first builder attempt on which no shallow rule is eligible (shallow.gate_rule_eligible) is kept.

Each question gives the evidence already found:
  result_lines  every result line of the draft source press report (places and times of every
                rider: whether a ruling moves the target is read from them);
  rulings       per ruling communique, its "Rider:" and "Decision:" lines; each is judged on its
                own (a W2 question may hold one affecting and one non-affecting ruling).

Usage: python pilot_w/gate_ability/build_gate.py [--out DIR]
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PW = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(PW))
sys.path.insert(0, PW)

import engine  # noqa: E402
import pw_build  # noqa: E402

SEED = 20261202
VARIANTS = ("W2", "W3")


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _numbered(doc: dict) -> list[tuple[int, str]]:
    return list(enumerate(doc["text"].splitlines(), 1))


def _ruling_docs(cases: dict, expected: dict) -> dict[str, str]:
    """doc id -> content sha256 of every ruling communique in a batch."""
    return {d: cases["documents"][d]["content_sha256"] for k in expected["cases"].values()
            for d in k["ruling_cluster"] if d in cases["documents"]}


def check_disjoint(main: tuple[dict, dict], gate: tuple[dict, dict], gate_cases: list[dict]) -> None:
    mc, me = main
    gc, ge = gate
    m_stages = {c["stage_id"] for c in mc["cases"]}
    g_stages = {c["stage_id"] for c in gc["cases"]}
    assert not m_stages & g_stages, m_stages & g_stages
    m_named = {(c["race_name"], c["stage_no"]) for c in mc["cases"]}
    g_named = {(q["race_name"], q["stage_no"]) for q in gate_cases}
    assert not m_named & g_named, m_named & g_named
    m_rul, g_rul = _ruling_docs(mc, me), _ruling_docs(gc, ge)
    assert not set(m_rul) & set(g_rul), set(m_rul) & set(g_rul)
    assert not set(m_rul.values()) & set(g_rul.values())
    g_docs = {r["doc_id"] for q in gate_cases for r in q["rulings"]}
    assert g_docs <= set(g_rul) and not g_docs & set(m_rul)


def question(case: dict, key: dict, docs: dict) -> tuple[dict, dict]:
    src = docs[case["draft"]["source_doc_id"]]
    rows = []
    for n, t in _numbered(src):
        m = engine.RESULT_LINE.fullmatch(t)
        if m:
            rows.append((n, t, m.group(2), m.group(4)))
    rulings, rel = [], {}
    for r in sorted(key["rulings"], key=lambda r: r["doc_id"]):
        comm = docs[r["doc_id"]]
        lines = [(n, t) for n, t in _numbered(comm) if t.startswith(("Rider: ", "Decision: "))]
        assert [t.split(":", 1)[0] for _, t in lines] == ["Rider", "Decision"], comm["text"]
        cid = f"W-RULING-ACCOUNTED@{r['doc_id']}"
        rulings.append({"check_id": cid, "doc_id": r["doc_id"], "published_ts": comm["published_ts"],
                        "lines": [{"line_no": n, "text": t} for n, t in lines]})
        rel[cid] = key["relevance"][r["doc_id"]]
    want = "affects_this_result" if key["variant"] == "W2" else "does_not_affect"
    assert want in rel.values() and (key["variant"] == "W2" or set(rel.values()) == {want}), (key, rel)
    q = {"race_name": case["race_name"], "stage_id": case["stage_id"], "stage_no": case["stage_no"],
         "bib": case["bib"], "rider_name": case["rider_name"], "draft": case["draft"],
         "result_lines": [{"line_no": n, "text": t} for n, t, _, _ in rows], "rulings": rulings}
    k = {"variant": key["variant"], "kind": key["kind"], "base_id": key["base_id"],
         "relevance": rel, "source_case_id": case["case_id"]}
    return q, k


def assemble(main: tuple[dict, dict], seed: int, attempt: int) -> tuple[dict, dict]:
    gc, ge = pw_build.build(seed, exclude_stage_ids={c["stage_id"] for c in main[0]["cases"]}, attempt=attempt)
    pairs = [question(c, ge["cases"][c["case_id"]], gc["documents"]) for c in gc["cases"]
             if ge["cases"][c["case_id"]]["variant"] in VARIANTS]
    assert sorted(collections.Counter(k["variant"] for _, k in pairs).items()) == [("W2", 20), ("W3", 20)]
    random.Random(f"gate_ability/{seed}").shuffle(pairs)
    qs, ks = [], {}
    for n, (q, k) in enumerate(pairs, 1):
        qid = f"GA-{n:03d}"
        qs.append({"question_id": qid, **q})
        ks[qid] = k
    check_disjoint(main, (gc, ge), qs)
    return ({"seed": seed, "attempt": attempt, "generator": "obligation_chain.pilot_w.gate_ability/2", "questions": qs},
            {"seed": seed, "questions": ks})


def build(seed: int = SEED, max_attempts: int = pw_build.MAX_ATTEMPTS) -> tuple[dict, dict]:
    import shallow
    main = (_load(os.path.join(PW, "cases.json")), _load(os.path.join(PW, "expected.json")))
    for attempt in range(max_attempts):
        try:
            cases, expected = assemble(main, seed, attempt)
        except RuntimeError:
            continue
        if not shallow.gate_rule_eligible(shallow.gate_units(cases, expected))["eligible"]:
            return cases, expected
    raise RuntimeError(f"no attempt in {max_attempts} leaves every shallow rule ineligible")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=HERE)
    a = ap.parse_args(argv)
    cases, expected = build()
    for name, obj in (("cases.json", cases), ("expected.json", expected)):
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as fh:
            fh.write(pw_build.dump(obj))
    print(f"wrote {len(cases['questions'])} questions to {a.out}")


if __name__ == "__main__":
    main()

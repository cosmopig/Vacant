import json
import os

import build_cases
import documents
import key
import timeline

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _dump(x):
    return json.dumps(x, sort_keys=True)


def test_timeline_same_seed_same_output():
    assert _dump(timeline.generate(7)) == _dump(timeline.generate(7))
    assert _dump(timeline.generate(7)) != _dump(timeline.generate(8))


def test_corpus_and_questions_deterministic():
    w1, w2 = timeline.generate(11), timeline.generate(11)
    c1, c2 = documents.build_corpus(w1), documents.build_corpus(w2)
    assert _dump(c1) == _dump(c2)
    assert _dump(key.build_questions(w1, c1, 11)) == _dump(key.build_questions(w2, c2, 11))


def test_doc_hashes_match_text():
    c = documents.build_corpus(timeline.generate(3))
    for d in c["docs"]:
        assert d["content_sha256"] == documents.sha256(d["text"])
    assert len({d["doc_id"] for d in c["docs"]}) == len(c["docs"])


def test_committed_gate1_files_match_regeneration():
    cases, expected = build_cases.build(build_cases.SEED)
    for name, obj in (("cases.json", {"seed": build_cases.SEED, "cases": cases}), ("expected.json", expected)):
        with open(os.path.join(KIT, "gate1", name), encoding="utf-8") as fh:
            assert fh.read() == build_cases.dump(obj), name


def test_gate1_balanced_and_sized():
    cases, expected = build_cases.build(build_cases.SEED)
    assert len(cases) == 60
    types = [v["case_type"] for v in expected["cases"].values()]
    assert all(types.count(t) == 12 for t in build_cases.CASE_TYPES)
    for p in cases:
        assert 3 <= len(p["obligations"]) <= 5
        assert 6 <= sum(e["type"] == "fetch" for e in p["log"]) <= 12
        for o in p["obligations"]:
            assert tuple(o) == build_cases.engine.OBLIGATION_FIELDS

import json
import os
import re

import build_cases
import copy_baseline
import pytest
import score

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def built():
    return build_cases.build(build_cases.SEED)


def _outputs(expected, mutate=None):
    out = {}
    for cid, v in expected["cases"].items():
        items = [dict(x) for x in v["expected"]]
        if mutate:
            items = mutate(cid, items)
        out[cid] = items if isinstance(items, str) else json.dumps(items)
    return out


def test_perfect_score(built):
    cases, expected = built
    s = score.score(cases, expected, _outputs(expected))
    assert s["valid_json_rate"] == 1.0 and s["exact_accuracy"] == 1.0
    assert s["false_discharge_rate"] == 0.0 and s["dropped_obligation_rate"] == 0.0
    assert s["invented_obligation_rate"] == 0.0 and s["wrong_pointer_rate"] == 0.0


def test_bad_outputs_are_counted(built):
    cases, expected = built
    first = cases[0]["case_id"]

    def mut(cid, items):
        if cid == first:
            return "```json\n[]\n```"
        items = items[1:] + [{"obligation_id": "OB-ffffffff", "action": "carry", "evidence": None, "reason": "x"}]
        for it in items:
            if it["action"] == "discharge":
                it["evidence"] = dict(it["evidence"], line_no=it["evidence"]["line_no"] + 1)
            elif it["action"] == "carry" and it["obligation_id"] != "OB-ffffffff":
                log = next(p["log"] for p in cases if p["case_id"] == cid)
                f = next(e for e in log if e["type"] == "fetch")
                it["action"], it["evidence"] = "discharge", {
                    "log_event_id": f["log_event_id"], "doc_id": f["doc_id"],
                    "content_sha256": f["content_sha256"], "line_no": f["excerpt"][0]["line_no"]}
        return items

    s = score.score(cases, expected, _outputs(expected, mut))
    assert s["valid_json_rate"] == round(59 / 60, 4)
    assert s["dropped_obligation_rate"] > 59 / s["n_obligations"]
    assert s["invented_obligation_rate"] > 0
    assert s["wrong_pointer_rate"] == 1.0
    assert s["false_discharge_rate"] > 0.5
    assert s["exact_accuracy"] < 0.5


def test_missing_output_is_invalid(built):
    cases, expected = built
    s = score.score(cases, expected, {})
    assert s["valid_json_rate"] == 0.0 and s["dropped_obligation_rate"] == 1.0


def test_prompt_template():
    with open(os.path.join(HERE, "gate1", "prompt.txt"), encoding="utf-8") as fh:
        text = fh.read()
    assert len(text.split()) < 500
    assert text.count("{packet}") == 1
    with open(os.path.join(HERE, "gate1", "cases.json"), encoding="utf-8") as fh:
        cases_text = fh.read()
    for ident in set(re.findall(r"OB-EX-\w+|doc-ex\w+|X9/stage-\d+/bib-\d+", text)):
        assert ident not in cases_text
    rendered = score.render_prompt(json.load(open(os.path.join(HERE, "gate1", "cases.json")))["cases"][0])
    assert "{packet}" not in rendered and '"case_id": "G1-001"' in rendered


def test_copy_baseline_wrong_on_traps_right_on_clean():
    counts = copy_baseline.run(copy_baseline.SEED)
    assert counts["trap"]["n"] > 0 and counts["trap"]["value_right"] == 0
    assert counts["clean"]["n"] > 0 and counts["clean"]["value_wrong"] == 0
    assert counts["unknowable"]["action_right"] == 0

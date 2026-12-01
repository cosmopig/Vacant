"""policy.yaml must be generic: no rider, team, race or stage identifiers."""
import os
import re

import engine
import timeline

TEXT = open(engine.POLICY_PATH, encoding="utf-8").read()
LOW = TEXT.lower()


def test_no_generated_identifiers():
    for seed in (20261201, 1, 2, 3):
        for race in timeline.generate(seed)["races"]:
            names = [race["name"], race["race_id"]] + [t["name"] for t in race["teams"]]
            for r in race["riders"]:
                names += [r["name"], r["rider_id"], *r["name"].split(" ")]
            names += [s["stage_id"] for s in race["stages"]]
            for n in names:
                assert not re.search(r"\b" + re.escape(n.lower()) + r"\b", LOW), n


def test_no_numeric_entity_references():
    assert not re.search(r"bib[\s_-]*\d", LOW)
    assert not re.search(r"stage[\s_-]*\d", LOW)
    assert not re.search(r"\b(r\d{2}|s\d)\b", LOW)
    assert not re.search(r"\b(trap|clean|unknowable)\b", LOW)


def test_no_invented_name_fragments():
    for frag in timeline.SUR_A + timeline.TEAM_A + timeline.PLACE_A:
        assert frag.lower() not in LOW, frag


def test_policy_file_location():
    assert os.path.basename(engine.POLICY_PATH) == "policy.yaml"

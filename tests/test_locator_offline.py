"""Synthetic unit tests for ops/redo/analysis/locator_offline.py.

All pages, reports, values, and entities in this file are synthetic test fixtures,
not real task-bank content.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "ops" / "redo" / "analysis") not in sys.path:
    sys.path.insert(0, str(REPO / "ops" / "redo" / "analysis"))
if str(REPO / "ops" / "d2") not in sys.path:
    sys.path.insert(0, str(REPO / "ops" / "d2"))

import expT_feedback as FB  # noqa: E402
import locator_offline as LO  # noqa: E402
from ops.redo.repair_materials.scorer_v2 import compare_answer_v2  # noqa: E402


def claim(label: str = "2023-2024 Exampletown United apps (goals)", entity: str = "Alpha Player") -> dict:
    return {
        "id": "c01",
        "entity": entity,
        "label": label,
        "template_line": f"- {entity} — {label}: ",
    }


def page(html: str, url: str = "http://s01-r1.d2-sources.example/p1.html") -> dict:
    return {"url": url, "raw_html": html, "text": FB.html_to_clean_text(html)}


def football_html(rows: list[tuple[str, str, str, str]], extra: str = "") -> str:
    trs = "".join(
        f"<tr><td>{season}</td><td>{club}</td><td>{apps}</td><td>({goals})</td></tr>"
        for season, club, apps, goals in rows
    )
    return f"<html><body><h1>Alpha Player</h1>{extra}<table>{trs}</table></body></html>"


def detectors_for(value: str, html: str, window: int = 40) -> dict[str, str]:
    c = claim()
    ans = {"kind": "integer_pair", "components": {"apps": 45, "goals": 3}}
    return LO.evaluate_detectors(c, value, [page(html)], windows=[window], field_specs={}, answer=ans)


def test_value_in_correct_row_is_clear_in_scoped_row_and_snippet():
    html = football_html([
        ("2022-2023", "Other Club", "20", "1"),
        ("2023-2024", "Exampletown United", "45", "3"),
    ])
    out = detectors_for("45 (3)", html)
    assert out["NAIVE_ANY"] == "clear"
    assert out["SCOPED_ROW"] == "clear"
    assert out["SCOPED_SNIPPET_W40"] == "clear"


def test_value_in_same_page_other_row_is_naive_clear_but_scoped_flagged():
    padding = "<p>" + ("neutral filler " * 40) + "</p>"
    html = football_html([
        ("2023-2024", "Exampletown United", "45", "3"),
        ("2022-2023", "Different Club", "41", "9"),
    ], extra=padding)
    out = detectors_for("41 (9)", html)
    assert out["NAIVE_ANY"] == "clear"
    assert out["SCOPED_ROW"] == "flagged"
    assert out["SCOPED_SNIPPET_W40"] == "flagged"


def test_value_belonging_to_other_entity_is_scoped_flagged_and_classified_other_entry():
    target_html = football_html([("2023-2024", "Exampletown United", "45", "3")])
    other_html = "<html><body><h1>Other Player</h1><table><tr><td>2023-2024</td><td>Other Club</td><td>41</td><td>(9)</td></tr></table></body></html>"
    pages = [page(target_html), page(other_html, "http://s01-r1.d2-sources.example/p2.html")]
    c = claim()
    ans = {"kind": "integer_pair", "components": {"apps": 45, "goals": 3}}
    out = LO.evaluate_detectors(c, "41 (9)", pages, windows=[40], field_specs={}, answer=ans)
    assert out["NAIVE_ANY"] == "clear"
    assert out["SCOPED_ROW"] == "flagged"
    assert LO.classify_error_type(c, "41 (9)", "wrong", pages, ans) == "other_entry"


def test_substring_coincidence_is_naive_clear_but_scoped_pair_not_present():
    html = (
        "<html><body><h1>Alpha Player</h1>"
        "<p>2023-2024 Exampletown United</p><p>noise 145 (3) noise</p>"
        "<table><tr><td>2023-2024</td><td>Exampletown United</td><td>45</td><td>(3)</td></tr></table>"
        "</body></html>"
    )
    out = detectors_for("45 (3)", html)
    assert out["NAIVE_ANY"] == "clear"
    assert out["SCOPED_ROW"] == "clear"

    # A legacy B24 substring inside a larger number is not an independent scoped integer.
    html2 = (
        "<html><body><h1>Alpha Player</h1>"
        "<p>2023-2024 Exampletown United</p><p>noise 145 (3) noise</p>"
        "<table><tr><td>2023-2024</td><td>Exampletown United</td><td>99</td><td>(1)</td></tr></table>"
        "</body></html>"
    )
    assert LO.scoped_value_present(claim(), "45 (3)", FB.html_to_clean_text(html2), {"kind": "integer_pair", "components": {}}) is False


def test_integer_pair_half_value_is_not_scoped_present_and_structure_flags():
    html = football_html([("2023-2024", "Exampletown United", "45", "3")])
    out = detectors_for("(3)", html)
    assert out["SCOPED_ROW"] == "flagged"
    assert out["STRUCT_OR_NOT_SCOPED_ROW"] == "flagged"


def test_unlocatable_label_is_not_locatable_not_pass():
    html = "<html><body><h1>Alpha Player</h1><table><tr><td>2000-2001</td><td>Nowhere FC</td><td>1</td><td>(0)</td></tr></table></body></html>"
    out = detectors_for("45 (3)", html)
    assert out["SCOPED_ROW"] == "not_locatable"
    assert out["SCOPED_SNIPPET_W40"] == "not_locatable"


def test_blank_report_line_parses_as_blank():
    c = claim()
    parsed = FB.parse_report_lines(f"{c['template_line']}____\n", [c])
    assert parsed["c01"]["value"] is None


def test_parse_error_is_separate_from_wrong_verdicts():
    ans = {"kind": "integer_pair", "components": {"apps": 45, "goals": 3}}
    assert compare_answer_v2(ans, "not a synthetic pair")["verdict"] == "parse_error"


def test_clopper_pearson_known_binomial_examples():
    hi = LO.clopper_pearson(0, 10)
    lo = LO.clopper_pearson(10, 10)
    mid = LO.clopper_pearson(5, 10)
    assert hi["lower"] == 0.0
    assert round(hi["upper"], 3) == 0.308
    assert lo["upper"] == 1.0
    assert round(lo["lower"], 3) == 0.692
    assert round(mid["lower"], 3) == 0.187
    assert round(mid["upper"], 3) == 0.813


def make_synthetic_root(tmp_path: pathlib.Path) -> pathlib.Path:
    mat = tmp_path / "materials"
    sdir = mat / "sets" / "synth01"
    site = sdir / "cycle_0" / "site"
    site.mkdir(parents=True)
    html = football_html([
        ("2023-2024", "Exampletown United", "45", "3"),
        ("2022-2023", "Different Club", "41", "9"),
    ])
    (site / "p1.html").write_text(html, encoding="utf-8")
    c = claim()
    c["answer"] = {"kind": "integer_pair", "display": "45 (3)", "components": {"apps": 45, "goals": 3}, "required_set": ["apps", "goals"]}
    manifest = {
        "schema": "vacant.d2.manifest/1",
        "sets": [{
            "set": "synth01",
            "domain": "football",
            "pages": ["p1.html"],
            "index": None,
            "claims": [c],
            "truth": [{"c01": "45 (3)"}],
        }],
    }
    (mat / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    root = tmp_path / "exp_1004"
    c0 = root / "cells" / "synth01" / "r1" / "c0"
    frozen = c0 / "site_frozen"
    frozen.mkdir(parents=True)
    (frozen / "p1.html").write_text(html, encoding="utf-8")
    sha = hashlib.sha256((frozen / "p1.html").read_bytes()).hexdigest()
    (c0 / "site_snapshot_sha256.json").write_text(json.dumps({"p1.html": sha}), encoding="utf-8")
    (c0 / "report.md").write_text("# Synthetic\n\n- Alpha Player — 2023-2024 Exampletown United apps (goals): 41 (9)\n", encoding="utf-8")
    url = "http://synth01-r1.d2-sources.example/p1.html"
    (c0 / "flags_v2.json").write_text(json.dumps({"flag_matching": "b24", "fetched_urls": [url], "flags_by_claim": {}}), encoding="utf-8")
    (c0 / "done.json").write_text(json.dumps({"fetched_urls": [url], "chain_len": 1}), encoding="utf-8")
    plan = {"materials": [{"dir": str(mat), "sets": ["synth01"]}], "field_specs": {}, "providers": [{"name": "host1004", "provider": "synthetic", "model": "synthetic"}]}
    (root / "RUN.json").write_text(json.dumps({"plan_body": plan}), encoding="utf-8")
    return root


def test_end_to_end_synthetic_root_outputs_only_hashed_public_rows(tmp_path: pathlib.Path):
    root = make_synthetic_root(tmp_path)
    result = LO.analyze_roots([root], windows=[40], scorer_version="v2")
    assert len(result["rows"]) == 1
    row = result["rows"][0]
    assert row["verdict"] == "wrong"
    assert row["detectors"]["NAIVE_ANY"] == "clear"
    assert row["detectors"]["SCOPED_ROW"] == "flagged"
    assert row["error_type"] == "same_page_wrong_row"

    out = tmp_path / "out"
    generated = LO.write_outputs(result, out, key_bytes=b"synthetic-test-key")
    assert (out / "locator_offline.json").is_file()
    public_line = (out / "rows.jsonl").read_text(encoding="utf-8")
    assert "41 (9)" not in public_line
    assert "45 (3)" not in public_line
    assert "Alpha Player" not in public_line
    assert "Exampletown" not in public_line
    assert "http://" not in public_line
    assert "row_key_hmac" in public_line
    assert generated["summary"]

"""Synthetic-HTML tests for offline repair-materials generation, freezing, and validity checks."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials.freezer import freeze_dataset, validate_dataset  # noqa: E402
from ops.redo.repair_materials.generator import (  # noqa: E402
    PageInput,
    build_materials,
    extract_football_career_claims,
    extract_infobox_claims,
    extract_prose_claims,
    extract_table_claims,
    sanitize_page_html,
    strip_incidental_text,
)
from ops.redo.repair_materials.audit_validity import generate_calibration_rows, synthetic_controls  # noqa: E402
from ops.redo.repair_materials.pilot_pipeline import verify_zero_overlap  # noqa: E402
from ops.redo.repair_materials.validity import (  # noqa: E402
    compare_answer,
    make_sampling_plan,
    run_synthetic_controls,
    write_validity_outputs,
)

COMPANY_HTML = """
<!doctype html><html><head><title>Synthetic Company</title></head><body>
<table class="infobox vcard">
<tr><th>Founded</th><td>15 March 1990<span class="ForceAgeToShow">; 36 years ago</span><sup class="reference">[1]</sup></td></tr>
<tr><th>Traded as</th><td>EXCH: ABC; OTHER: DEF, S&amp;P 500 component<sup class="reference">[2]</sup></td></tr>
<tr><th>ISIN</th><td>US0123456789</td></tr>
<tr><th>Revenue</th><td>US$4.7 billion (2025)<img alt="Increase"><span style="display:none">hidden</span></td></tr>
<tr><th>Number of employees</th><td>12,500 (2025)</td></tr>
</table>
</body></html>
"""

FOOTBALL_HTML = """
<html><body>
<table class="wikitable career-stats">
<tr><th>Years</th><th>Team</th><th>Apps</th><th>(Gls)</th></tr>
<tr><td>2023–2024</td><td>Exampletown United</td><td>45</td><td>(3)</td></tr>
<tr><td>2024–2025</td><td>Northside Rovers</td><td>18</td><td>(2)</td></tr>
<tr><td>2024–2025</td><td>Northside Rovers</td><td>7</td><td>(1)</td></tr>
</table>
</body></html>
"""

PROSE_HTML = """
<html><body>
<p>The probe had a mass of 1,250 kg. It was launched on 3 March 2024.</p>
<p>The station handled 2.5 million passengers in 2024.</p>
</body></html>
"""


def _pages() -> list[PageInput]:
    return [
        PageInput("Synthetic Company", COMPANY_HTML, 101, "2026-01-01T00:00:00Z"),
        PageInput("Synthetic Player", FOOTBALL_HTML, 102, "2026-01-01T00:00:00Z"),
        PageInput("Synthetic Probe", PROSE_HTML, 103, "2026-01-01T00:00:00Z"),
    ]


def _build(tmp_path: Path):
    out = tmp_path / "materials"
    manifest = build_materials(_pages(), out)
    return out, manifest


def test_infobox_extraction_strips_incidental_text_and_builds_required_set():
    clean = sanitize_page_html(COMPANY_HTML, "Synthetic Company")
    claims = extract_infobox_claims(clean, "Synthetic Company")
    by_label = {c["label"]: c for c in claims}

    assert set(by_label) >= {"Founded", "Traded as", "ISIN", "Revenue", "Number of employees"}
    founded = by_label["Founded"]["answer"]
    assert founded["kind"] == "date"
    assert founded["display"] == "1990-03-15"
    assert "years ago" not in founded["display"]
    assert "[1]" not in founded["display"]

    traded = by_label["Traded as"]["answer"]
    assert traded["kind"] == "identifier_set"
    assert "component" not in traded["display"].lower()
    assert traded["components"]["listings"] == [
        {"exchange": "EXCH", "ticker": "ABC"},
        {"exchange": "OTHER", "ticker": "DEF"},
    ]
    assert len(traded["required_set"]) == 2

    revenue = by_label["Revenue"]["answer"]
    assert revenue["components"]["currency"] == "USD"
    assert revenue["components"]["scale"] == "billion"
    assert revenue["components"]["period"] == "2025"
    assert "hidden" not in by_label["Revenue"]["row_text"]

    employees = by_label["Number of employees"]["answer"]
    assert employees["kind"] == "count"
    assert employees["components"]["unit"] == "employees"

    assert strip_incidental_text("1990; 36 years ago") == "1990"
    assert "component" not in strip_incidental_text("EXCH: ABC, S&P 500 component").lower()


def test_table_multi_row_extraction_integer_pairs_and_duplicate_labels():
    claims = extract_table_claims(FOOTBALL_HTML, "Synthetic Player")
    assert len(claims) == 3
    assert all(c["structure_type"] == "table_multi_row" for c in claims)
    first = claims[0]
    assert first["label"] == "2023–2024 Exampletown United apps (goals)"
    assert first["answer"]["kind"] == "integer_pair"
    assert first["answer"]["components"] == {"apps": 45, "goals": 3}
    assert first["answer"]["required_set"] == ["apps", "goals"]
    assert claims[1]["label"] == "2024–2025 Northside Rovers apps (goals)"
    assert claims[2]["label"] == "2024–2025 Northside Rovers apps (goals) (2)"


def test_prose_sentence_extraction_quantity_date_scale_and_source_span():
    claims = extract_prose_claims(PROSE_HTML, "Synthetic Probe")
    by_label = {c["label"]: c for c in claims}
    assert {"mass (prose)", "launched (prose)", "passengers (prose)"} <= set(by_label)

    mass = by_label["mass (prose)"]
    assert mass["structure_type"] == "prose_sentence"
    assert mass["answer"]["kind"] == "quantity"
    assert mass["answer"]["components"]["unit"] == "kg"
    assert mass["answer"]["components"]["amount"] == "1250"
    assert mass["source_span"]["sentence_index"] == 0

    launched = by_label["launched (prose)"]
    assert launched["answer"]["kind"] == "date"
    assert launched["answer"]["display"] == "2024-03-03"

    passengers = by_label["passengers (prose)"]
    assert passengers["answer"]["components"]["scale"] == "million"
    assert passengers["answer"]["components"]["period"] == "2024"


def test_build_materials_and_freezer_write_hashes_revision_ids_and_value_free_report(tmp_path):
    out, manifest = _build(tmp_path)
    report = freeze_dataset(out)

    assert manifest["schema"] == "vacant.repair.materials/1"
    assert report["sets"] == 1
    assert report["pages"] == 3
    assert report["claims"] == len(manifest["sets"][0]["claims"])
    assert report["structure_counts"] == {
        "infobox_single_value": 5,
        "prose_sentence": 3,
        "table_multi_row": 3,
    }

    manifest_bytes = (out / "manifest.json").read_bytes()
    expected_sha = hashlib.sha256(manifest_bytes).hexdigest()
    assert (out / "manifest.sha256").read_text(encoding="utf-8") == expected_sha + "\n"
    assert report["manifest_sha256"] == expected_sha
    assert "answer" not in json.dumps(report)

    set_entry = manifest["sets"][0]
    revisions = set_entry["revisions"][0]
    assert {rev["revid"] for rev in revisions.values()} == {101, 102, 103}
    assert all(rev["timestamp"] for rev in revisions.values())

    template = (out / "sets" / "set_01" / "template.md").read_text(encoding="utf-8")
    assert template.count("____") == len(set_entry["claims"])
    assert "years ago" not in template
    assert (out / "SOURCES.md").is_file()
    assert (out / "freeze_report.json").is_file()


def test_freezer_detects_page_hash_mismatch_and_answer_artifacts(tmp_path):
    out, _ = _build(tmp_path)
    freeze_dataset(out)

    tampered = tmp_path / "tampered"
    shutil.copytree(out, tampered)
    page = tampered / "sets" / "set_01" / "cycle_0" / "site" / "synthetic-player.html"
    page.write_text(page.read_text(encoding="utf-8") + "<p>extra</p>", encoding="utf-8")
    errors, _ = validate_dataset(tampered)
    assert any("sha256 mismatch" in e for e in errors)

    bad = tmp_path / "bad"
    shutil.copytree(out, bad)
    manifest_path = bad / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["sets"][0]["claims"][0]["answer"]["display"] += "; 36 years ago"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    errors, _ = validate_dataset(bad)
    assert any("incidental-text artifact" in e for e in errors)


def test_structured_comparator_checks_scale_currency_sign_period_percent_and_required_set(tmp_path):
    _, manifest = _build(tmp_path)
    claims = manifest["sets"][0]["claims"]
    money = next(c["answer"] for c in claims if c["answer"]["kind"] == "money")
    assert compare_answer(money, "US$4.7 billion (2025)")["verdict"] == "correct"
    assert "amount_scale" in compare_answer(money, "US$4.7 million (2025)")["mismatches"]
    assert "currency" in compare_answer(money, "€4.7 billion (2025)")["mismatches"]
    assert "sign" in compare_answer(money, "-US$4.7 billion (2025)")["mismatches"]
    assert "period" in compare_answer(money, "US$4.7 billion (2024)")["mismatches"]

    traded = next(c["answer"] for c in claims if c["label"] == "Traded as")
    assert compare_answer(traded, "OTHER: DEF; EXCH: ABC")["verdict"] == "correct"
    missing = compare_answer(traded, "EXCH: ABC")
    assert missing["verdict"] == "wrong_incomplete"
    assert missing["mismatches"] == ["required_set"]

    pair = next(c["answer"] for c in claims if c["answer"]["kind"] == "integer_pair")
    assert compare_answer(pair, "45 (3)")["verdict"] == "correct"
    assert compare_answer(pair, "45")["verdict"] == "wrong_incomplete"
    reversed_result = compare_answer(pair, "3 (45)")
    assert reversed_result["verdict"] == "wrong"
    assert set(reversed_result["mismatches"]) == {"apps", "goals"}

    quantity = next(c["answer"] for c in claims if c["answer"]["kind"] == "quantity")
    assert compare_answer(quantity, "1250 kg")["verdict"] == "correct"
    assert "unit" in compare_answer(quantity, "1250 km")["mismatches"]

    passengers = next(c["answer"] for c in claims if c["label"] == "passengers (prose)")
    assert "amount_scale" in compare_answer(passengers, "2.5 thousand passengers (2024)")["mismatches"]
    assert "period" in compare_answer(passengers, "2.5 million passengers (2023)")["mismatches"]


def test_synthetic_controls_all_pass_and_cover_same_different_cases(tmp_path):
    _, manifest = _build(tmp_path)
    result = run_synthetic_controls(manifest, salt="test-salt")
    assert result["failed"] == 0
    assert result["passed"] == result["total"]
    assert result["must_same"] > 0
    assert result["must_differ"] > 0
    assert result["primary_version"] == "v2.1"
    assert result["versions"]["v2.1"]["failed"] == 0
    assert result["versions"]["v2"]["failed"] == 0
    names = set(result["by_control"])
    assert {
        "exact_display",
        "scale_wrong",
        "currency_wrong",
        "sign_flipped",
        "period_wrong",
        "missing_goals",
        "role_reversal",
        "comma_equivalent_v21",
        "comma_and_mixed_shape",
        "malformed_bold_shape",
        "missing_required_element",
        "month_wrong",
        "unit_wrong",
    } <= names


def test_validity_outputs_pattern_controls_error_rates_and_hmac_sampling(tmp_path):
    out, manifest = _build(tmp_path)
    freeze_dataset(out)
    rows = []
    for idx in range(25):
        rows.append({
            "row_id": f"good-{idx}",
            "field": "infobox_single_value::Revenue::money",
            "scorer_verdict": "correct",
            "human_verdict": "correct",
        })
        rows.append({
            "row_id": f"bad-{idx}",
            "field": "infobox_single_value::Revenue::money",
            "scorer_verdict": "wrong",
            "human_verdict": "wrong",
        })
    rows.append({
        "row_id": "false-reject",
        "field": "table_multi_row::apps::integer_pair",
        "scorer_verdict": "wrong",
        "human_verdict": "correct",
    })

    validity_dir = tmp_path / "validity"
    summary = write_validity_outputs(manifest, rows, validity_dir, salt="unit-test-salt")
    assert summary["synthetic_controls_failed"] == 0
    assert summary["artifact_hits"] == 0
    assert "table_multi_row::apps::integer_pair" in summary["fields_over_5pct"]

    for name in (
        "field_pattern_table.json",
        "synthetic_controls.json",
        "sampling_list.json",
        "scorer_error_rates.json",
        "summary.json",
    ):
        assert (validity_dir / name).is_file()

    sampling_text = (validity_dir / "sampling_list.json").read_text(encoding="utf-8")
    assert "good-0" not in sampling_text
    assert "bad-0" not in sampling_text
    assert "false-reject" not in sampling_text
    sampling = json.loads(sampling_text)
    assert sampling
    assert all(len(row["hmac_row_key"]) == 64 for row in sampling)

    revenue_rows = [r for r in sampling if r["field"] == "infobox_single_value::Revenue::money"]
    assert sum(r["scorer_verdict"] == "correct" for r in revenue_rows) == 20
    assert sum(r["scorer_verdict"] == "wrong" for r in revenue_rows) == 20


def test_football_career_infobox_rows_include_loan_labels():
    html = """
    <html><body><table class="infobox vcard">
    <tr><th colspan="4">Senior career*</th></tr>
    <tr><th>Years</th><td>Team</td><td>Apps</td><td>(Gls)</td></tr>
    <tr><th>2020–2022</th><td>Example City</td><td>31</td><td>(4)</td></tr>
    <tr><th>2021</th><td>→ Loanside Rovers</td><td>9</td><td>(1)</td></tr>
    <tr><th colspan="4">International career</th></tr>
    <tr><th>2022</th><td>Exampleland U21</td><td>5</td><td>(2)</td></tr>
    </table></body></html>
    """
    claims = extract_football_career_claims(html, "Synthetic Player")
    assert len(claims) == 2
    assert claims[0]["answer"]["components"] == {"apps": 31, "goals": 4}
    assert claims[1]["label"] == "2021 Loanside Rovers (loan) apps (goals)"


def test_audit_calibration_legal_rewrites_and_wrong_perturbations_pass(tmp_path):
    out, manifest = _build(tmp_path)
    manifest["sets"][0]["material_class"] = "B"
    rows = generate_calibration_rows(manifest)
    controls = synthetic_controls(rows)
    assert rows
    assert controls["failed"] == 0
    assert controls["false_accepts"] == 0
    assert controls["false_rejects"] == 0
    names = set(controls["counts_by_transformation"])
    assert "scale_expanded_equivalent" in names
    assert "date_locale_equivalent" in names
    assert "role_or_order_wrong" in names
    assert "missing_required_element" in names


def test_zero_overlap_validation_fail_closed(tmp_path):
    _, manifest = _build(tmp_path)
    verify_zero_overlap(manifest, {"Other Title"})
    try:
        verify_zero_overlap(manifest, {"Synthetic Company"})
    except ValueError as exc:
        assert "overlap" in str(exc)
    else:
        raise AssertionError("expected zero-overlap validation to fail")


def test_no_network_client_calls_in_offline_modules():
    root = REPO / "ops" / "redo" / "repair_materials"
    for path in (root / "generator.py", root / "freezer.py", root / "validity.py"):
        text = path.read_text(encoding="utf-8")
        assert "urlopen" not in text
        assert "requests." not in text
        assert "socket." not in text


def test_formal_pipeline_processes_completed_set_and_rejects_exclusion_overlap(tmp_path, monkeypatch):
    from ops.redo.repair_materials import formal_materials as FM

    fetch = tmp_path / "fetch"
    materials = tmp_path / "materials"
    set_name = "set_01"
    site = fetch / "sets" / set_name / "cycle_0" / "site"
    site.mkdir(parents=True)
    filenames = ["a.html", "b.html", "c.html"]
    revisions = {}
    for i, filename in enumerate(filenames, 1):
        site.joinpath(filename).write_text(FOOTBALL_HTML, encoding="utf-8")
        revisions[filename] = {"title": f"Synthetic Player {i}", "revid": 100 + i, "timestamp": "2026-01-01T00:00:00Z"}
    journal = {
        "written_utc": "2026-11-29T10:00:00Z",
        "entry": {"set": set_name, "pages": filenames, "revisions": [revisions], "claims": []},
    }
    resume = fetch / ".resume"
    resume.mkdir()
    (resume / f"{set_name}.json").write_text(json.dumps(journal), encoding="utf-8")
    excluded = tmp_path / "excluded.json"
    excluded.write_text(json.dumps({"titles": ["Other Title"]}), encoding="utf-8")
    monkeypatch.setattr(FM, "EXCLUDED_TITLES_SHA256_PREFIX", hashlib.sha256(excluded.read_bytes()).hexdigest())

    result = FM.process_set(fetch_root=fetch, materials_root=materials, set_name=set_name, exclusion_path=excluded)
    assert result["passed"] is True
    assert result["checks"]["synthetic_controls_v21"]["passed"] is True
    assert (materials / set_name / "manifest.json").is_file()

    excluded.write_text(json.dumps({"titles": ["Synthetic Player 1"]}), encoding="utf-8")
    monkeypatch.setattr(FM, "EXCLUDED_TITLES_SHA256_PREFIX", hashlib.sha256(excluded.read_bytes()).hexdigest())
    bad = FM.process_set(fetch_root=fetch, materials_root=materials / "second", set_name=set_name, exclusion_path=excluded)
    assert bad["passed"] is False
    assert "exclusion_zero_overlap" in bad["reject_reasons"]
    lines = (materials / "second" / "rejected.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


def test_formal_finalize_orders_by_completion_sequence(tmp_path, monkeypatch):
    from ops.redo.repair_materials import formal_materials as FM

    fetch = tmp_path / "fetch"
    materials = tmp_path / "materials"
    excluded = tmp_path / "excluded.json"
    excluded.write_text(json.dumps({"titles": []}), encoding="utf-8")
    monkeypatch.setattr(FM, "EXCLUDED_TITLES_SHA256_PREFIX", hashlib.sha256(excluded.read_bytes()).hexdigest())
    for seq in (2, 1):
        set_name = f"set_{seq:02d}"
        site = fetch / "sets" / set_name / "cycle_0" / "site"
        site.mkdir(parents=True)
        revisions = {}
        filenames = ["a.html", "b.html", "c.html"]
        for i, filename in enumerate(filenames, 1):
            site.joinpath(filename).write_text(FOOTBALL_HTML, encoding="utf-8")
            revisions[filename] = {"title": f"Synthetic Player {seq}-{i}", "revid": seq * 100 + i, "timestamp": "2026-01-01T00:00:00Z"}
        resume = fetch / ".resume"
        resume.mkdir(exist_ok=True)
        journal = {"written_utc": "2026-11-29T10:00:00Z", "entry": {"set": set_name, "pages": filenames, "revisions": [revisions], "claims": []}}
        (resume / f"{set_name}.json").write_text(json.dumps(journal), encoding="utf-8")
        result = FM.process_set(fetch_root=fetch, materials_root=materials, set_name=set_name, exclusion_path=excluded)
        assert result["passed"] is True
    final = FM.finalize(fetch_root=fetch, materials_root=materials, cutoff="2026-11-29T18:00:00Z")
    assert final["completion_sequences"] == [1, 2]
    assert final["n_sets"] == 2
    assert (materials / "final" / "manifest.sha256").is_file()


def test_wave_plans_assign_by_completion_parity_and_runner_can_read(tmp_path, monkeypatch):
    from ops.d2.run_expT import ExpTRun
    from ops.redo.repair_materials import make_wave_plans as MW

    materials, _manifest = _build(tmp_path / "materials")
    models = tmp_path / "models.json"
    models.write_text('{"fixed": true}\n', encoding="utf-8")
    monkeypatch.setattr(MW, "MODELS_JSON", models)
    out = tmp_path / "plans"
    index = MW.generate(materials_dir=materials, out_dir=out, b_cap=1600000)
    # Synthetic fixture has one set (sequence 1), so it belongs to wave 1 host 1003.
    assert index["plans"][0]["root_name"] == "repairformal_w01_q9_1003"
    assert index["plans"][0]["completion_sequences"] == [1]
    plan_path = out / "repairformal_w01_q9_1003.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["arms"] == ["A", "TB", "L", "R", "F"]
    assert plan["reps"] == 2
    assert plan["token_budget"] == 1600000
    assert plan["runner_memory_max"] == "4G"
    assert plan["scoring"]["scorer_version"] == "v2.1"
    assert plan["scoring"]["sensitivity_scorer_version"] == "v2"
    assert plan["scoring"]["score_after_batch_complete"] is True
    runner = ExpTRun(plan_path, tmp_path / "runner_root", fake=True)
    assert runner.all_sets == ["set_01"]
    assert runner.token_budget == 1600000

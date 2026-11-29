"""Unit and end-to-end fake-agent tests for Local Repair arms (L, R, F), row locking, snippets, KS-1, and token cap."""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from typing import Any

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "ops" / "d2") not in sys.path:
    sys.path.insert(0, str(REPO / "ops" / "d2"))

import expT_feedback as FB  # noqa: E402
import run_expT as RT  # noqa: E402
from vacant_network.memory import assert_ks1_clean as mem_assert_ks1_clean  # noqa: E402
from vacant_network.trace import review as REV  # noqa: E402
from vacant_network.trace.feedback import feedback_ks1_clean  # noqa: E402


def _make_local_repair_materials(mat_dir: pathlib.Path) -> tuple[pathlib.Path, str]:
    """Build a synthetic 1-set revision-0 frozen site with football + company style fields."""
    sdir = mat_dir / "sets" / "s01"
    site0 = sdir / "cycle_0" / "site"
    site0.mkdir(parents=True)
    (site0 / "p1.html").write_text(
        "<!doctype html><html><body><h1>Alpha FC Player</h1>"
        "<p>Career summary for Alpha FC Player in domestic league matches.</p>"
        "<table>"
        "<tr><td>2023-2024</td><td>Exampletown United</td><td>45</td><td>(3)</td></tr>"
        "<tr><td>2024-2025</td><td>Northside Rovers</td><td>18</td><td>(2)</td></tr>"
        "</table></body></html>\n",
        encoding="utf-8",
    )
    (site0 / "p2.html").write_text(
        "<!doctype html><html><body><h1>Beta Corp</h1>"
        "<p>Corporate financial overview for Beta Corp.</p>"
        "<table>"
        "<tr><td>Revenue</td><td>US$4.2 billion (2025)</td></tr>"
        "<tr><td>ISIN</td><td>US0123456789</td></tr>"
        "<tr><td>Number of employees</td><td>12,500 (2025)</td></tr>"
        "</table></body></html>\n",
        encoding="utf-8",
    )

    template = "\n".join([
        "# Verification report",
        "",
        "- Alpha FC Player — 2023-2024 Exampletown United apps (goals): ____",
        "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): ____",
        "- Beta Corp — Revenue: ____",
        "- Beta Corp — ISIN: ____",
        "- Beta Corp — Number of employees: ____",
    ]) + "\n"
    (sdir / "template.md").write_text(template, encoding="utf-8")

    manifest = {
        "schema": "vacant.d2.manifest/1",
        "sets": [{
            "set": "s01",
            "domain": "mixed_synthetic",
            "pages": ["p1.html", "p2.html"],
            "index": None,
            "cycles": [],
            "claims": [
                {
                    "id": "c01",
                    "entity": "Alpha FC Player",
                    "label": "2023-2024 Exampletown United apps (goals)",
                    "template_line": "- Alpha FC Player — 2023-2024 Exampletown United apps (goals): ",
                },
                {
                    "id": "c02",
                    "entity": "Alpha FC Player",
                    "label": "2024-2025 Northside Rovers apps (goals)",
                    "template_line": "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): ",
                },
                {
                    "id": "c03",
                    "entity": "Beta Corp",
                    "label": "Revenue",
                    "template_line": "- Beta Corp — Revenue: ",
                },
                {
                    "id": "c04",
                    "entity": "Beta Corp",
                    "label": "ISIN",
                    "template_line": "- Beta Corp — ISIN: ",
                },
                {
                    "id": "c05",
                    "entity": "Beta Corp",
                    "label": "Number of employees",
                    "template_line": "- Beta Corp — Number of employees: ",
                },
            ],
            "truth": [{
                "c01": "45 (3)",
                "c02": "18 (2)",
                "c03": "US$4.2 billion (2025)",
                "c04": "US0123456789",
                "c05": "12,500 (2025)",
            }],
        }],
    }
    raw = json.dumps(manifest, indent=2).encode("utf-8")
    (mat_dir / "manifest.json").write_bytes(raw)
    return mat_dir, hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# 1. KS-1 checks on all new templates & dynamic sanitization
# ---------------------------------------------------------------------------


def test_local_repair_templates_pass_ks1_and_dirty_snippets_are_withheld():
    actors = {"qwen/qwen3.5-9b", "lms1003q9", "claude-haiku-5-5"}
    rows = FB.verify_local_repair_templates_ks1(actor_tokens=actors)
    assert len(rows) == len(FB.LOCAL_REPAIR_TEMPLATES)
    assert all(r["ok"] for r in rows)
    for tpl in FB.LOCAL_REPAIR_TEMPLATES.values():
        mem_assert_ks1_clean(tpl)
        feedback_ks1_clean(tpl, actors)

    # Legacy STATIC_TEMPLATES registry stays untouched
    assert set(FB.STATIC_TEMPLATES.keys()).isdisjoint(set(FB.LOCAL_REPAIR_TEMPLATES.keys()))

    # Dirty snippet containing KS-1 banned phrase or actor token -> replaced by WITHHELD and counted
    claims = [{"id": "c01", "entity": "Beta", "label": "Revenue", "template_line": "- Beta — Revenue: "}]
    pages = [{"url": "http://s01.d2-sources.example/p1.html", "text": "Revenue | you will be punished | lms1003q9"}]
    parsed = {"c01": {"line": 3, "value": None, "present": True}}
    msg, w, _snips = FB.render_local_repair_feedback(
        claims, {"c01": None}, parsed, pages, window_chars=120, actor_tokens=actors,
    )
    assert msg is not None
    assert w == 1
    assert "you will be punished" not in msg
    assert "lms1003q9" not in msg
    assert REV.WITHHELD in msg


# ---------------------------------------------------------------------------
# 2. Row-locking unit test (restores modified, format-edited, and deleted locked lines)
# ---------------------------------------------------------------------------


def test_enforce_row_lock_restores_and_logs_unauthorized_edits():
    claims = [
        {"id": "c01", "entity": "Alpha", "label": "Price", "template_line": "- Alpha — Price: "},
        {"id": "c02", "entity": "Alpha", "label": "Users", "template_line": "- Alpha — Users: "},
        {"id": "c03", "entity": "Beta", "label": "Version", "template_line": "- Beta — Version: "},
        {"id": "c04", "entity": "Beta", "label": "Seats", "template_line": "- Beta — Seats: "},
    ]
    base = "\n".join([
        "# Report",
        "",
        "- Alpha — Price: $40",
        "- Alpha — Users: ____",
        "- Beta — Version: v9.9.9",
        "- Beta — Seats: 25",
    ]) + "\n"

    # Only c02 and c03 are allowed; agent illegally edits c01 value, deletes c04, and appends extra chatter.
    edited = "\n".join([
        "# Report",
        "",
        "- Alpha — Price: $9999",
        "- Alpha — Users: 120",
        "- Beta — Version: v2.1.0",
        "Extra unauthorized commentary line",
    ]) + "\n"

    locked, rep = FB.enforce_row_lock(base, edited, claims, allowed_claim_ids=["c02", "c03"])
    assert locked == "\n".join([
        "# Report",
        "",
        "- Alpha — Price: $40",
        "- Alpha — Users: 120",
        "- Beta — Version: v2.1.0",
        "- Beta — Seats: 25",
    ]) + "\n"
    assert rep["allowed_ids"] == ["c02", "c03"]
    assert rep["locked_ids"] == ["c01", "c04"]
    assert rep["unauthorized_edit_count"] == 2
    assert rep["unauthorized_edit_ids"] == ["c01", "c04"]
    by_cid = {e["claim_id"]: e for e in rep["unauthorized_edits"]}
    assert by_cid["c01"]["kind"] == "modified_value"
    assert by_cid["c01"]["base_value"] == "$40"
    assert by_cid["c01"]["attempted_value"] == "$9999"
    assert by_cid["c01"]["restored"] is True
    assert by_cid["c04"]["kind"] == "deleted"
    assert by_cid["c04"]["base_value"] == "25"
    assert by_cid["c04"]["attempted_value"] is None
    assert by_cid["c04"]["restored"] is True
    assert rep["extra_lines_stripped_count"] == 1
    assert rep["reverted_bytes_changed"] is True


# ---------------------------------------------------------------------------
# 3. Deterministic R sampling & fixed-window snippet extraction + F equality
# ---------------------------------------------------------------------------


def test_select_R_claims_deterministic_hash_seed_and_exact_count_match():
    claims = [{"id": f"c{i:02d}", "entity": "E", "label": f"L{i}", "template_line": f"- E — L{i}: "} for i in range(1, 11)]
    values = {
        "c01": None, "c02": "10", "c03": "20", "c04": "30", "c05": "40",
        "c06": None, "c07": "60", "c08": "70", "c09": "80", "c10": "90",
    }
    l_flagged = ["c01", "c03", "c06", "c08"]  # 2 blank + 2 filled = 4 total

    r1, seed1, meta1 = FB.select_R_claims(claims, l_flagged, values, set_id="cc-s01", rep=1, seed=20261129)
    r2, seed2, meta2 = FB.select_R_claims(claims, l_flagged, values, set_id="cc-s01", rep=1, seed=20261129)
    r3, seed3, _meta3 = FB.select_R_claims(claims, l_flagged, values, set_id="cc-s01", rep=2, seed=20261129)
    r4, seed4, _meta4 = FB.select_R_claims(claims, l_flagged, values, set_id="cc-s02", rep=1, seed=20261129)

    assert seed1 == seed2
    assert [c["id"] for c in r1] == [c["id"] for c in r2]
    assert seed1 != seed3 and seed1 != seed4
    assert len(r1) == len(l_flagged) == 4
    assert meta1["k_total"] == 4 and meta1["k_blank"] == 2 and meta1["k_filled"] == 2
    # Stratified R preserves both blank lines so blank lines are never locked out
    r1_ids = {c["id"] for c in r1}
    assert "c01" in r1_ids and "c06" in r1_ids
    assert len(r3) == 4 and len(r4) == 4


def test_snippet_extraction_fixed_window_and_F_matches_L_label_snippets():
    pad_l = "L" * 120
    pad_r = "R" * 120
    pages = [{
        "url": "http://s01.d2-sources.example/p2.html",
        "text": f"Beta Corp | {pad_l} Revenue | US$4.2 billion (2025) {pad_r} | Footnote | 999999",
    }]
    claim = {"id": "c03", "entity": "Beta Corp", "label": "Revenue", "template_line": "- Beta Corp — Revenue: "}
    snips_L = FB.extract_evidence_snippets(pages, claim, value="999999", window_chars=40)
    snips_F = FB.extract_evidence_snippets(pages, claim, value=None, window_chars=40)

    # L gets both label snippet (Anchor 1) and distinct value snippet (Anchor 2)
    assert [s["kind"] for s in snips_L] == ["label", "value"]
    assert [s["kind"] for s in snips_F] == ["label"]
    # Anchor 1 (label) in F is character-for-character identical to Anchor 1 in L
    assert snips_F[0] == snips_L[0]
    assert "Revenue" in snips_F[0]["text"]
    assert len(snips_F[0]["text"]) <= 40 + len("Revenue") + 40


# ---------------------------------------------------------------------------
# 4. End-to-end fake-agent test: L, R, F, TB, A + row lock + unauthorized edit logging + token cap
# ---------------------------------------------------------------------------


def test_e2e_fake_agent_L_R_F_row_lock_matched_count_same_snippets_and_token_cap(tmp_path: pathlib.Path):
    mat_dir, msha = _make_local_repair_materials(tmp_path / "mat")

    # Fake agent that:
    # - In c0: fetches p1 & p2, writes c01 HALF-VALUE ("45", triggers D2 struct!), c02 correct,
    #          c03 blank ("____", triggers D1!), c04 fabricated ("BADISIN", triggers D2+D3!), c05 correct.
    # - In L/R repair: fixes listed lines AND DELIBERATELY tries to corrupt locked c02 and delete locked c05!
    # - In F round 1: verifies snippets are present in the Round-1 prompt and fills all 5 lines accurately.
    fake_script = tmp_path / "local_repair_fake_agent.py"
    fake_script.write_text(
        """#!/usr/bin/env python3
import pathlib, re, sys, urllib.request

prompt = sys.argv[1]
rep = pathlib.Path("report.md")
text = rep.read_text(encoding="utf-8")

def fetch_pages(urls):
    out = {}
    for u in urls:
        out[u] = urllib.request.urlopen(u, timeout=10).read().decode("utf-8")
    return out

if "Field specifications and located evidence snippets" in prompt:
    # Arm F: Round 1 from clean template with snippets already in prompt!
    assert "Evidence snippet (label," in prompt, "F Round 1 prompt missing label snippets!"
    assert "US$4.2 billion (2025)" in prompt, "F Round 1 prompt missing Revenue snippet!"
    assert "45" in prompt and "(3)" in prompt, "F Round 1 prompt missing football snippet!"
    assert "____" in text, "F must start from fresh blank template.md!"
    out = [
        "# Verification report",
        "",
        "- Alpha FC Player — 2023-2024 Exampletown United apps (goals): 45 (3)",
        "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): 18 (2)",
        "- Beta Corp — Revenue: US$4.2 billion (2025)",
        "- Beta Corp — ISIN: US0123456789",
        "- Beta Corp — Number of employees: 12,500 (2025)",
    ]
    rep.write_text("\\n".join(out) + "\\n", encoding="utf-8")
elif "Fill in report.md" in prompt:
    # Shared c0 draft: fetch both pages so egress log records them
    urls = sorted(set(re.findall(r"http://[a-z0-9.-]+/p\\d\\.html", prompt)))
    fetch_pages(urls)
    out = [
        "# Verification report",
        "",
        "- Alpha FC Player — 2023-2024 Exampletown United apps (goals): 45",
        "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): 18 (2)",
        "- Beta Corp — Revenue: ____",
        "- Beta Corp — ISIN: BADISIN",
        "- Beta Corp — Number of employees: 12,500 (2025)",
    ]
    rep.write_text("\\n".join(out) + "\\n", encoding="utf-8")
elif "local repair check of report.md" in prompt:
    # Arms L and R: fix any listed claim AND illegally tamper with unflagged lines!
    fixed_map = {
        "c01": "- Alpha FC Player — 2023-2024 Exampletown United apps (goals): 45 (3)",
        "c02": "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): 18 (2)",
        "c03": "- Beta Corp — Revenue: US$4.2 billion (2025)",
        "c04": "- Beta Corp — ISIN: US0123456789",
        "c05": "- Beta Corp — Number of employees: 12,500 (2025)",
    }
    listed = set(re.findall(r"\\[(c\\d+)\\]", prompt))
    out = []
    for ln in text.splitlines():
        if ln.startswith("- Alpha FC Player — 2023-2024") and "c01" in listed:
            out.append(fixed_map["c01"])
        elif ln.startswith("- Alpha FC Player — 2024-2025"):
            # Illegally corrupt c02 if NOT listed; otherwise keep correct
            out.append(fixed_map["c02"] if "c02" in listed else "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): 999 (99)")
        elif ln.startswith("- Beta Corp — Revenue:") and "c03" in listed:
            out.append(fixed_map["c03"])
        elif ln.startswith("- Beta Corp — ISIN:") and "c04" in listed:
            out.append(fixed_map["c04"])
        elif ln.startswith("- Beta Corp — Number of employees:"):
            # Illegally DELETE c05 if NOT listed!
            if "c05" in listed:
                out.append(fixed_map["c05"])
        else:
            out.append(ln)
    rep.write_text("\\n".join(out) + "\\n", encoding="utf-8")
elif "lines in report.md without values" in prompt:
    # Arm TB (S): fix blank c03 only
    out = [
        ("- Beta Corp — Revenue: US$4.2 billion (2025)" if ln.startswith("- Beta Corp — Revenue:") else ln)
        for ln in text.splitlines()
    ]
    rep.write_text("\\n".join(out) + "\\n", encoding="utf-8")
""",
        encoding="utf-8",
    )
    fake_script.chmod(0o755)

    plan = {
        "schema": "vacant.d2.expT.plan/2",
        "id": "test_local_repair_5arms",
        "seed": 20261129,
        "arms": ["A", "TB", "L", "R", "F"],
        "reps": 1,
        "max_rounds": 2,
        "agent_timeout_s": 30,
        "budget_s": 90,
        "token_budget": 100_000,
        "snippet_window_chars": 80,
        "flag_matching": "b24",
        "hook_no_gc": True,
        "egress": True,
        "server": {"port": 0},
        "jobs": 1,
        "model": {"provider": "fake", "model": "fake"},
        "materials": [{"prefix": "syn", "dir": str(mat_dir), "manifest_sha256": msha, "sets": ["s01"]}],
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    root = tmp_path / "run_out"

    rc = RT.ExpTRun(plan_path, root, fake=True, fake_agent_path=fake_script).go()
    assert rc == 0

    # Verify L ran before R in arm_orders
    orders = json.loads((root / "arm_orders.json").read_text(encoding="utf-8"))["syn-s01/r1"]
    assert orders.index("L") < orders.index("R")

    rdir = root / "cells" / "syn-s01" / "r1"
    l_cell = json.loads((rdir / "L" / "cell.json").read_text(encoding="utf-8"))
    r_cell = json.loads((rdir / "R" / "cell.json").read_text(encoding="utf-8"))
    f_cell = json.loads((rdir / "F" / "cell.json").read_text(encoding="utf-8"))
    tb_cell = json.loads((rdir / "TB" / "cell.json").read_text(encoding="utf-8"))

    # L flagged c01 (D2 football half-value!), c03 (D1 blank!), c04 (D2+D3 ISIN!) = 3 lines
    assert l_cell["c0_flagged_ids"] == ["c01", "c03", "c04"]
    assert l_cell["sent_back_ids"] == ["c01", "c03", "c04"]
    assert l_cell["rounds_run"] == 1
    assert l_cell["stop_reason"] == "stop_no_flags"

    # Row locking worked on L: c01/c03/c04 fixed, while illegal corruption of c02 & deletion of c05 were reverted and logged!
    l_report = (rdir / "L" / "report.md").read_text(encoding="utf-8")
    assert "- Alpha FC Player — 2023-2024 Exampletown United apps (goals): 45 (3)" in l_report
    assert "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): 18 (2)" in l_report
    assert "999 (99)" not in l_report
    assert "- Beta Corp — Revenue: US$4.2 billion (2025)" in l_report
    assert "- Beta Corp — ISIN: US0123456789" in l_report
    assert "- Beta Corp — Number of employees: 12,500 (2025)" in l_report

    l_raw = (rdir / "L" / "round_1" / "report_raw_agent.md").read_text(encoding="utf-8")
    assert "999 (99)" in l_raw
    assert "Number of employees" not in l_raw

    l_lock = json.loads((rdir / "L" / "round_1" / "row_lock.json").read_text(encoding="utf-8"))
    assert l_lock["unauthorized_edit_count"] == 2
    assert l_lock["unauthorized_edit_ids"] == ["c02", "c05"]
    assert l_cell["unauthorized_edits_total"] == 2

    # R sent the EXACT SAME number of lines as L (3 lines), matched round count (1), and also enforced row locking!
    assert r_cell["sent_back_count"] == l_cell["sent_back_count"] == 3
    assert "c03" in r_cell["sent_back_ids"]  # blank line preserved in stratified R
    assert r_cell["rounds_run"] == l_cell["rounds_run"] == 1
    assert r_cell["r_sampling"][0]["k_total"] == 3
    assert r_cell["r_sampling"][0]["k_blank"] == 1
    assert r_cell["r_sampling"][0]["k_filled"] == 2
    r_report = (rdir / "R" / "report.md").read_text(encoding="utf-8")
    assert "999 (99)" not in r_report
    assert "- Beta Corp — Number of employees: 12,500 (2025)" in r_report

    # F Round-1 prompt contains the EXACT SAME label snippets as L for every L-flagged claim!
    l_snips = json.loads((rdir / "L" / "round_1" / "snippets.json").read_text(encoding="utf-8"))
    f_snips = json.loads((rdir / "F" / "round_1" / "snippets.json").read_text(encoding="utf-8"))
    f_prompt = (rdir / "F" / "round_1" / "prompt.txt").read_text(encoding="utf-8")
    for cid in l_cell["sent_back_ids"]:
        l_label_snips = [s for s in l_snips[cid] if s["kind"] == "label"]
        f_label_snips = [s for s in f_snips[cid] if s["kind"] == "label"]
        assert l_label_snips == f_label_snips
        for sn in f_label_snips:
            assert sn["text"] in f_prompt
    assert f_cell["snippets_located_count"] == 5
    assert f_cell["stop_reason"] == "first_round_complete"
    assert "BADISIN" not in f_prompt  # F does not leak c0 draft errors

    # Verify all chains pass Ed25519 verification
    for arm in ("A", "TB", "L", "R", "F"):
        hist = FB.reconstruct(rdir / arm / "feedback_chain.ndjson", emit=False)
        assert len(hist) >= 1

    # Verify TB (S) tracked token_budget cleanly
    assert tb_cell["token_budget"] == 100_000
    assert tb_cell["token_budget_exceeded"] is False
    assert tb_cell["hook_no_gc"] is True


def test_token_budget_cutoff_stops_repair_when_cap_reached(tmp_path: pathlib.Path):
    """Equal-budget token cap stops arms at `stop_token_budget` before or immediately after hitting cap."""
    mat_dir, msha = _make_local_repair_materials(tmp_path / "mat")

    # Fake agent that never fixes c03 blank so without token cap TB and L would run all 2 rounds.
    stubborn_agent = tmp_path / "stubborn_fake_agent.py"
    stubborn_agent.write_text(
        """#!/usr/bin/env python3
import pathlib, re, sys, urllib.request
prompt = sys.argv[1]
if "Fill in report.md" in prompt:
    for u in sorted(set(re.findall(r"http://[a-z0-9.-]+/p\\d\\.html", prompt))):
        urllib.request.urlopen(u, timeout=10).read()
    pathlib.Path("report.md").write_text(
        "# Verification report\\n\\n"
        "- Alpha FC Player — 2023-2024 Exampletown United apps (goals): 45 (3)\\n"
        "- Alpha FC Player — 2024-2025 Northside Rovers apps (goals): 18 (2)\\n"
        "- Beta Corp — Revenue: ____\\n"
        "- Beta Corp — ISIN: US0123456789\\n"
        "- Beta Corp — Number of employees: 12,500 (2025)\\n",
        encoding="utf-8",
    )
""",
        encoding="utf-8",
    )
    stubborn_agent.chmod(0o755)

    # Case 1: tiny cap smaller than c0's usage -> 0 extra rounds allowed!
    plan_zero = {
        "schema": "vacant.d2.expT.plan/2",
        "id": "test_cap_zero",
        "seed": 7,
        "arms": ["A", "TB", "L", "R"],
        "reps": 1,
        "max_rounds": 2,
        "agent_timeout_s": 30,
        "budget_s": 90,
        "token_budget": 100,
        "egress": True,
        "server": {"port": 0},
        "jobs": 1,
        "model": {"provider": "fake", "model": "fake"},
        "materials": [{"prefix": "syn", "dir": str(mat_dir), "manifest_sha256": msha, "sets": ["s01"]}],
    }
    p0 = tmp_path / "plan_zero.json"
    p0.write_text(json.dumps(plan_zero), encoding="utf-8")
    r0 = tmp_path / "out_zero"
    assert RT.ExpTRun(p0, r0, fake=True, fake_agent_path=stubborn_agent).go() == 0
    for arm in ("TB", "L", "R"):
        c = json.loads((r0 / "cells" / "syn-s01" / "r1" / arm / "cell.json").read_text(encoding="utf-8"))
        assert c["rounds_run"] == 0
        assert c["stop_reason"] == "stop_token_budget"
        assert c["token_budget"] == 100
        assert c["token_budget_exceeded"] is True

    # Case 2: cap allows round 1 to launch (c0 tokens ~ 380), then stops before round 2!
    plan_one = dict(plan_zero, id="test_cap_one", token_budget=600)
    p1 = tmp_path / "plan_one.json"
    p1.write_text(json.dumps(plan_one), encoding="utf-8")
    r1 = tmp_path / "out_one"
    assert RT.ExpTRun(p1, r1, fake=True, fake_agent_path=stubborn_agent).go() == 0
    for arm in ("TB", "L"):
        c = json.loads((r1 / "cells" / "syn-s01" / "r1" / arm / "cell.json").read_text(encoding="utf-8"))
        assert c["rounds_run"] == 1
        assert c["stop_reason"] == "stop_token_budget"
        assert c["used_tokens_total"] >= 600
        assert c["token_budget_overshoot"] == max(0, c["used_tokens_total"] - 600)


# ---------------------------------------------------------------------------
# 5. Legacy arms bit-for-bit invariance (no new fields in cell.json when token_budget omitted)
# ---------------------------------------------------------------------------


def test_legacy_arms_bit_identical_schema_when_token_budget_omitted(tmp_path: pathlib.Path):
    mat_dir, msha = _make_local_repair_materials(tmp_path / "mat")
    plan = {
        "schema": "vacant.d2.expT.plan/2",
        "id": "test_legacy_schema",
        "seed": 99,
        "arms": ["A", "G", "T", "TB"],
        "reps": 1,
        "max_rounds": 1,
        "agent_timeout_s": 30,
        "budget_s": 90,
        "egress": True,
        "server": {"port": 0},
        "jobs": 1,
        "model": {"provider": "fake", "model": "fake"},
        "materials": [{"prefix": "syn", "dir": str(mat_dir), "manifest_sha256": msha, "sets": ["s01"]}],
    }
    pp = tmp_path / "legacy_plan.json"
    pp.write_text(json.dumps(plan), encoding="utf-8")
    root = tmp_path / "legacy_out"
    assert RT.ExpTRun(pp, root, fake=True).go() == 0
    for arm in ("A", "G", "T", "TB"):
        c = json.loads((root / "cells" / "syn-s01" / "r1" / arm / "cell.json").read_text(encoding="utf-8"))
        assert "token_budget" not in c
        assert "row_lock_enabled" not in c
        assert "unauthorized_edits_total" not in c
        assert "hook_no_gc" not in c

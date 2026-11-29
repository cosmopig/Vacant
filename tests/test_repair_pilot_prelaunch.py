"""Pre-launch regression tests for the local-repair pilot fixes.

These tests pin the answer-free agent-facing field-spec boundary, the canonical netns
source-host transform, and the equal-budget overshoot report shape.  The pilot-manifest
test reads the frozen private materials when D2_PRIVATE is available; it hard-codes no
answer values, item names, host addresses, or private paths.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "ops" / "d2") not in sys.path:
    sys.path.insert(0, str(REPO / "ops" / "d2"))

import expT_feedback as FB  # noqa: E402
import expT_metrics as EM  # noqa: E402
import run_expT as RT  # noqa: E402


def _specs_by_claim(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    cur: str | None = None
    for line in text.splitlines():
        if "[" in line and "]" in line:
            mid = line.split("[", 1)[1].split("]", 1)[0]
            if mid.startswith("c"):
                cur = mid
        if line.startswith("  Field specification: ") and cur:
            out[cur] = line[len("  Field specification: "):]
    return out


def test_netns_source_host_single_transform():
    assert RT.source_host_for("set_A01", 1) == "set-a01-r1.d2-sources.example"
    class _HostOnly:
        host_for = RT.ExpTRun.host_for
    assert _HostOnly().host_for("set_A01", 1) == RT.source_host_for("set_A01", 1)


def test_format_field_spec_ignores_answer_derived_claim_spec_synthetic():
    sentinel = {
        "sign": "NEGATIVE_SENTINEL",
        "scale": "QUINTILLION_SENTINEL",
        "currency": "XTS_SENTINEL",
        "precision": "17 Sentinels",
        "period": "2099 Sentinel period",
        "required_set": ["listing:SENTINEL_EXCHANGE:SENTINEL_TICKER", "isin:ZZ0000000000"],
    }
    claim = {
        "id": "c01",
        "entity": "Synthetic Co",
        "label": "Revenue",
        "template_line": "- Synthetic Co — Revenue: ",
        "field_spec": {
            **sentinel,
            "entity": "Synthetic Co",
            "relation": "Revenue",
            "structure_type": "infobox",
            "unit": "money",
            "percent": "forbidden",
        },
    }
    safe_text = "Monetary amount including currency, scale word, and period if stated."
    spec = FB.format_field_spec(claim, field_specs={"Revenue": safe_text})
    assert spec == safe_text
    for val in sentinel.values():
        if isinstance(val, str):
            assert val not in spec
    for item in sentinel["required_set"]:
        assert item not in spec

    msg, _w, _snips = FB.render_local_repair_feedback(
        [claim], {"c01": None}, {"c01": {"line": 3, "value": None}}, [],
        field_specs={"Revenue": safe_text}, actor_tokens=set(),
    )
    assert msg is not None
    assert safe_text in msg
    for val in sentinel.values():
        if isinstance(val, str):
            assert val not in msg
    for item in sentinel["required_set"]:
        assert item not in msg

    # Even a mapping-valued plan spec renders only abstract description/format keys.
    mapped = FB.format_field_spec(
        {"id": "c02", "label": "Custom", "template_line": "- X — Custom: "},
        field_specs={"Custom": {"description": "Abstract format only.", **sentinel}},
    )
    assert mapped == "Abstract format only."


def test_lrf_field_specs_byte_identical_and_s_a_do_not_receive_specs():
    claims = [
        {"id": "c01", "entity": "E", "label": "Revenue", "template_line": "- E — Revenue: "},
        {"id": "c02", "entity": "E", "label": "ISIN", "template_line": "- E — ISIN: "},
    ]
    specs = {"Revenue": "money spec", "ISIN": "identifier spec"}
    parsed = {"c01": {"line": 3, "value": None}, "c02": {"line": 4, "value": None}}
    vals = {"c01": None, "c02": None}
    msg_l, _, _ = FB.render_local_repair_feedback(claims, vals, parsed, [], field_specs=specs)
    msg_r, _, _ = FB.render_local_repair_feedback(claims, vals, parsed, [], field_specs=specs)
    msg_f, _, _ = FB.render_F_first_round_prompt("Fill in report.md", claims, [], field_specs=specs)
    assert msg_l and msg_r and msg_f
    sl, sr, sf = _specs_by_claim(msg_l), _specs_by_claim(msg_r), _specs_by_claim(msg_f)
    assert sl == sr
    assert all(sl[cid] == sf[cid] for cid in sl)

    flagged = [{"claim_id": "c01", "label": "Revenue", "line": 3}]
    msg_s, _ = FB.render_TB_feedback(flagged)
    assert msg_s is not None and "Field specification:" not in msg_s
    assert FB.render_arm_feedback("A") == (None, 0)


def test_pilot_manifest_sets_meta_has_no_scorer_only_field_spec_or_answer_tokens():
    if not os.environ.get("D2_PRIVATE"):
        pytest.skip("D2_PRIVATE not set")
    plan = json.loads((REPO / "ops/d2/plans/repair_pilot_qwen9b.json").read_text(encoding="utf-8"))
    sets_meta, _shas, _oracle = RT.load_materials_specs(plan)
    assert sets_meta
    assert all("field_spec" not in c for meta in sets_meta.values() for c in meta["claims"])

    mat_dir = pathlib.Path(os.path.expandvars(os.path.expanduser(str(plan["materials"][0]["dir"]))))
    manifest = json.loads((mat_dir / "manifest.json").read_text(encoding="utf-8"))
    answer_derived_required = []
    scalar_keys = ("sign", "scale", "currency", "precision", "period")
    scalar_values = []
    for s in manifest["sets"]:
        for c in s["claims"]:
            fs = c.get("field_spec") or {}
            answer_derived_required.extend(str(x) for x in fs.get("required_set") or [] if ":" in str(x))
            scalar_values.extend(str(fs[k]) for k in scalar_keys if fs.get(k) not in (None, "", "n/a"))
    assert answer_derived_required  # guard: the pilot manifest really exercises the leak case

    spec_lines = []
    for meta in sets_meta.values():
        for c in meta["claims"]:
            spec_lines.append(FB.format_field_spec(c, field_specs=plan.get("field_specs")))
    spec_blob = "\n".join(spec_lines)
    for token in answer_derived_required:
        assert token not in spec_blob
    for key in scalar_keys:
        assert f"{key}=" not in spec_blob
        assert f'"'+key+'"' not in spec_blob


def _metric_cell(**kw):
    base = {
        "set": "s", "rep": 1, "arm": "L", "infra_void": False, "n_claims": 1,
        "correct_before": 0, "correct_after": 1, "filled_before": 0, "filled_after": 1,
        "blank_before": 1, "c0_filled_correct_after": 0, "correct_prop_before": 0.0,
        "correct_prop_after": 1.0, "filled_precision_after": 1.0, "c0_filled_correct_prop": None,
        "all_correct_before": False, "all_correct_after": True, "err_before": {}, "err_after": {},
        "harm_c2w_or_d": 0, "harm_c2w": 0, "harm_c2d": 0, "harm_b2w": 0, "harm_total": 0,
        "sent_back_total": 0, "sent_back_fixed": 0, "sent_back_errors": 0, "sent_back_errors_fixed": 0,
        "rounds_run": 1, "feedback_sent_count": 1, "withheld_total": 0, "stop_reason": "stop_no_flags",
        "tokens_total": 1100, "extra_tokens_total": 100, "tokens_in": 900, "tokens_out": 200,
        "calls_total": 1, "extra_calls_total": 1, "wall_s_total": 1.0, "extra_wall_s": 1.0,
        "lines": [], "chain_ok": None,
    }
    base.update(kw)
    return base


def test_equal_budget_summary_marks_mean_overshoot_over_ten_percent():
    over = _metric_cell(token_budget=1000, used_tokens_total=1200, token_budget_overshoot=200, provider="p1")
    under = _metric_cell(set="s2", token_budget=1000, used_tokens_total=1000, token_budget_overshoot=0, provider="p1")
    out = EM.summarize_arm([over, under])
    tb = out["token_budget"]
    assert tb["overshoot_fraction_mean"] == pytest.approx(0.10)
    assert tb["budget_unequal_mean_overshoot_gt_10pct"] is False
    assert tb["used_tokens_per_cell"][0]["used_tokens_total"] == 1200
    assert tb["used_tokens_per_cell"][0]["overshoot_tokens"] == 200

    really_over = _metric_cell(token_budget=1000, used_tokens_total=1300, token_budget_overshoot=300)
    tb2 = EM.summarize_arm([really_over, under])["token_budget"]
    assert tb2["budget_unequal_mean_overshoot_gt_10pct"] is True

    legacy = _metric_cell()
    assert "token_budget" not in EM.summarize_arm([legacy])

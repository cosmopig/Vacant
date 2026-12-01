"""post_analysis.py（凍結後註記 03 的 B／C／D）只用假模型的呼叫紀錄測：重放與 results.json 一致、
v1 收 v2 拒的引用數得出、裁決群數＝10、引用裁決檢查三類合計＝16、判勝邏輯正確。"""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_pilotv_runner as t  # noqa: E402
import test_pilotv_parallel as tp  # noqa: E402

PV = t.PV
sys.path.insert(0, str(PV))
import post_analysis as pa  # noqa: E402
import run_model  # noqa: E402
import run_model_parallel  # noqa: E402
import stubs  # noqa: E402


@pytest.mark.parametrize("name,parallel", [("oracle", False), ("wrong_line_once", False), ("draft_echo", True)])
def test_post_analysis_on_stub_runs(tmp_path, name, parallel):
    with t.fake_endpoint(tp.stub_responder(name)) as server:
        if parallel:
            assert run_model_parallel.main(tp.argv(server, tmp_path) + ["--workers", "3"]) == 0
        else:
            assert run_model.main(tp.argv(server, tmp_path)) == 0
    rep = pa.analyse(tmp_path, name, t.CASES, t.EXPECTED)
    assert rep["replay_mismatches_vs_results_json"] == []
    assert rep["replay_leftover_responses"] == []
    m = rep["main"]
    assert m["n_situations"] == 48 and m["excluded"] == []
    assert m["ruling_clusters_arm3_vs_arm2"]["n_clusters"] == 10
    for arm in ("arm3_obligations", "arm2_checklist_each_handoff"):
        assert sum(rep["ruling_citation_check_v2_h2"][arm]["counts"].values()) == 16
    score = json.loads((tmp_path / "score.json").read_text())
    for arm, per in score["per_arm"].items():
        assert m["tables"][arm]["all"] == per["outcomes"]
    pv2 = json.loads((tmp_path / "paired_v2.json").read_text())
    for k in ("both_correct", "only_arm3_correct", "only_arm2_correct", "both_wrong", "mcnemar_exact_two_sided_p"):
        assert m["paired_v2_arm3_vs_arm2"][k] == pv2[k]
    if name == "wrong_line_once":
        assert sum(rep["v1_accept_v2_reject"]["citations_by_arm"].values()) > 0


def test_win_rule():
    def tab(a3v2, a2v2, wr3, wr2, h3, h2):
        mk = lambda cc, wr, h: {"V2": {"correct_certified": cc}, "V3": {"correct_provisional_hold": h}, "all": {"wrong_release": wr}}  # noqa: E731
        return {pa.A3: mk(a3v2, wr3, h3), pa.A2: mk(a2v2, wr2, h2)}
    assert pa.win(tab(10, 7, 1, 1, 14, 16))["verdict"] == "有方向"
    assert pa.win(tab(9, 7, 1, 1, 14, 16))["verdict"] == "沒有方向"
    assert pa.win(tab(10, 7, 2, 1, 14, 16))["verdict"] == "沒有方向"
    assert pa.win(tab(10, 7, 1, 1, 13, 16))["verdict"] == "沒有方向"


def test_sensitivity_excludes_void_situations(tmp_path):
    def flaky(payload, count):
        prompt = payload["messages"][0]["content"]
        if "PV-008" in prompt:
            return 500, {"error": "boom"}
        return tp.stub_responder("oracle")(payload, count)
    with t.fake_endpoint(flaky) as server:
        assert run_model.main(tp.argv(server, tmp_path)) == 0
    rep = pa.analyse(tmp_path, "flaky", t.CASES, t.EXPECTED)
    assert rep["replay_mismatches_vs_results_json"] == []
    assert any(v["case_id"] == "PV-008" for v in rep["infra_void_calls"])
    s = rep["sensitivity_excluding_void_situations"]
    assert "PV-008" in s["excluded"] and s["n_situations"] == 47
    # PV-008 是它那份裁決（doc-f6907887ceeb）唯一的 V2 案，排除後剩 9 群
    assert s["ruling_clusters_arm3_vs_arm2"]["n_clusters"] == 9

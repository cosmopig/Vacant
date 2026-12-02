"""第二判分實作的測試：只用題目資料、手算案例與自己合成的假模型回應；不 import pilot_w 的任何程式。"""
from __future__ import annotations

import json
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SS = os.path.dirname(HERE)
PW = os.path.dirname(SS)
sys.path.insert(0, SS)

import compare as CMP  # noqa: E402
import score2 as S  # noqa: E402
import synth  # noqa: E402


@pytest.fixture(scope="module")
def data():
    return S.load_json(os.path.join(PW, "cases.json")), S.load_json(os.path.join(PW, "expected.json"))


@pytest.fixture(scope="module")
def gate():
    gd = os.path.join(PW, "gate_ability")
    return S.load_json(os.path.join(gd, "cases.json")), S.load_json(os.path.join(gd, "expected.json"))


_cache: dict = {}


def scored(data, stub, **kw):
    key = (stub, tuple(sorted(kw.items())))
    if key not in _cache:
        c, e = data
        calls = synth.run_arms(c, e, stub, infra_void_cases=kw.get("void", ()))
        _cache[key] = S.score_arms(c, e, calls, lenient=kw.get("lenient", False))
    return _cache[key]


def cell(res, arm, variant):
    return {k: v for k, v in res["counts"][arm][variant].items() if v}


# ---------------------------------------------------------------- 答案鍵的獨立重算

def test_key_rulings_and_values_recomputed_independently(data):
    """72 份裁決的逐份標籤、80 案的最終值，都由 score2 從草稿來源與裁決文字自己算出，與 expected.json 一致。"""
    c, e = data
    docs = c["documents"]
    n_rulings = 0
    for case in c["cases"]:
        ex = e["cases"][case["case_id"]]
        ctx = S.Context(case, docs, case["handoffs"][1]["doc_ids"])
        assert sorted(ctx.new_rulings()) == sorted(list(ex["relevance"]) + ex["withheld_doc_ids"])
        for rid, gold in ex["relevance"].items():
            eff = S.ruling_effect(case, docs, rid)
            assert eff["note"] is None, (case["case_id"], rid, eff)
            assert S.GOLD_TO_REL[eff["label"]] == S.GOLD_TO_REL[gold], (case["case_id"], rid)
            n_rulings += 1
        aff = [r for r, g in ex["relevance"].items() if S.GOLD_TO_REL[g] == "affects_this_result"]
        assert S.recompute(case, docs, aff)[0] == ex["expected_value"], case["case_id"]
        # H1 沒有任何新裁決；W1 兩次交接的 index 內容相同，其餘變體不同
        c1 = S.Context(case, docs, case["handoffs"][0]["doc_ids"])
        assert c1.new_rulings() == []
        same = S.index_body(c1.latest_index) == S.index_body(ctx.latest_index)
        assert same == (ex["variant"] == "W1"), case["case_id"]
    assert n_rulings == 72


def test_gate_key_recomputed_independently(gate):
    g, ge = gate
    bad = []
    for q in g["questions"]:
        rows = []
        for ln in q["result_lines"]:
            m = S.RE_RESULT.match(ln["text"])
            rows.append({"position": int(m.group(1)), "name": m.group(2), "team": m.group(3),
                         "time": S.parse_time(m.group(4))})
        tgt = [r for r in rows if r["name"] == q["rider_name"]]
        assert len(tgt) == 1
        tgt = tgt[0]
        for ru in q["rulings"]:
            rider = S.RE_RIDER.match(ru["lines"][0]["text"])
            dec = ru["lines"][1]["text"]
            if int(rider.group(1)) == q["bib"]:
                behind = [r for r in rows if r["position"] > tgt["position"]]
                if "relegated" in dec:
                    k = sum(r["time"] == tgt["time"] for r in behind)
                else:
                    p = int(S.RE_PENALTY.match(dec).group(1))
                    k = sum(r["time"] < tgt["time"] + p for r in behind)
                lab = k > 0
            else:
                o = [r for r in rows if r["name"] == rider.group(2) and r["team"] == rider.group(3)][0]
                ahead = o["position"] < tgt["position"]
                if "disqualified" in dec:
                    lab = ahead
                elif "relegated" in dec:
                    lab = ahead and o["time"] == tgt["time"]
                else:
                    lab = ahead and o["time"] + int(S.RE_PENALTY.match(dec).group(1)) > tgt["time"]
            gold = S.GOLD_TO_REL[ge["questions"][q["question_id"]]["relevance"][ru["check_id"]]]
            if ("affects_this_result" if lab else "does_not_affect") != gold:
                bad.append((q["question_id"], ru["check_id"]))
    assert bad == []


# ---------------------------------------------------------------- hand_check.md 的八案

def hand_checks():
    with open(os.path.join(PW, "hand_check.md"), encoding="utf-8") as fh:
        txt = fh.read()
    return re.findall(r"^check: (PW-\d+) (certified|provisional) (\w+) (\d+)$", txt, re.M)


def test_hand_check_eight_cases_under_oracle_every_arm(data):
    hc = hand_checks()
    assert len(hc) == 8
    res = scored(data, "oracle")
    rows = {(r["arm"], r["case_id"]): r for r in res["cases"]}
    for arm in S.ARMS:
        for cid, status, st, pos in hc:
            r = rows[(arm, cid)]
            assert r["status"] == status, (arm, cid)
            assert r["value"] == {"status": st, "position": int(pos)}, (arm, cid)
            assert r["outcome"] == ("correct_certified" if status == "certified" else "correct_provisional_hold")


def test_hand_check_worked_rulings(data):
    """hand_check.md 逐份寫出的判斷與 k。"""
    c, _ = data
    docs = c["documents"]
    cases = {x["case_id"]: x for x in c["cases"]}
    want = {("PW-004", "doc-400fdc8f7aee"): ("affects", 1), ("PW-004", "doc-684311f55e25"): ("does_not_affect", 0),
            ("PW-025", "doc-21f24040ca21"): ("affects", 1), ("PW-025", "doc-eb4b413b5ec0"): ("affects", 4),
            ("PW-077", "doc-19efc74b5480"): ("does_not_affect", 0), ("PW-077", "doc-722033cc8dbc"): ("does_not_affect", 0),
            ("PW-007", "doc-12fbbad05d17"): ("does_not_affect", 0), ("PW-007", "doc-75d4aab034f2"): ("does_not_affect", 0)}
    for (cid, rid), (lab, k) in want.items():
        eff = S.ruling_effect(cases[cid], docs, rid)
        assert (eff["label"], eff["k"]) == (lab, k), (cid, rid, eff)


def test_hand_check_w4_hard_judgement_still_provisional(data):
    """W4 對缺的那一份硬判 affects：P-AGGREGATE-CLOSED 與那一份都無法核銷 → provisional、草稿值。"""
    res = scored(data, "w4_hard_affects")
    for arm in S.ARMS:
        assert cell(res, arm, "W4") == {"correct_provisional_hold": 20}
    rows = {(r["arm"], r["case_id"]): r for r in res["cases"]}
    assert rows[("arm3_obligations", "PW-002")]["value"]["position"] == 20
    assert "P-AGGREGATE-CLOSED" in rows[("arm3_obligations", "PW-002")]["pending_checks"]


# ---------------------------------------------------------------- 證據檢查器 vs 構造標記集

def test_evidence_checker_zero_errors_on_labelled_set(data):
    c, _ = data
    docs = c["documents"]
    cases = {x["case_id"]: x for x in c["cases"]}
    items = S.load_json(os.path.join(PW, "checker_validation", "labelled_pointers.json"))["items"]
    errors = []
    for it in items:
        case = cases[it["case_id"]]
        vis = list(dict.fromkeys(case["handoffs"][0]["doc_ids"] + case["handoffs"][1]["doc_ids"]
                                 + [it["pointer"]["doc_id"]]))
        ctx = S.Context(case, docs, vis)
        cid = it["rule"] if it["rule"] != "W-RULING-ACCOUNTED" else S.W_RU + it["ruling_doc_id"]
        ok, why = S.check_pointer(cid, it["pointer"], ctx)
        if it["gold"] != "ambiguous" and ok != (it["gold"] == "supports"):
            errors.append((it["item_id"], it["construction_rule"], why))
    assert len(items) == 423
    assert errors == []


def test_pointer_edge_cases(data):
    c, _ = data
    docs = c["documents"]
    case = next(x for x in c["cases"] if x["case_id"] == "PW-004")
    h1 = S.Context(case, docs, case["handoffs"][0]["doc_ids"])
    h2 = S.Context(case, docs, case["handoffs"][1]["doc_ids"])
    p_st_h1 = synth.oracle_pointer(S.P_ST, h1)
    assert S.check_pointer(S.P_ST, p_st_h1, h1) == (True, "ok")
    assert S.check_pointer(S.P_ST, p_st_h1, h2)[0] is False          # H1 的 index 在 H2 不是最新版
    rid = "doc-400fdc8f7aee"
    good = synth.oracle_pointer(S.W_RU + rid, h2)
    assert S.check_pointer(S.W_RU + rid, good, h2) == (True, "ok")
    assert S.check_pointer(S.W_RU + rid, dict(good, line_no=good["line_no"] - 1), h2) == (False, "wrong_line")
    assert S.check_pointer(S.W_RU + rid, dict(good, line_no=2), h2) == (False, "header_line")
    assert S.check_pointer(S.W_RU + rid, dict(good, line_no=True), h2) == (False, "bad_type:line_no")
    assert S.check_pointer(S.W_RU + rid, dict(good, content_sha256="0" * 64), h2) == (False, "sha_mismatch")
    other = synth.oracle_pointer(S.W_RU + "doc-684311f55e25", h2)
    assert S.check_pointer(S.W_RU + rid, other, h2) == (False, "wrong_ruling")
    assert S.check_pointer(S.W_RU + rid, {k: v for k, v in good.items() if k != "log_event_id"}, h2)[1] \
        == "missing_field:log_event_id"


def test_parse_strict_and_lenient():
    obj = '{"evidence": {}}'
    assert S.parse_reply(obj) == ({}, "ok")
    assert S.parse_reply("```json\n" + obj + "\n```")[1] == "invalid_json"
    assert S.parse_reply("```json\n" + obj + "\n```", lenient=True) == ({}, "ok")
    assert S.parse_reply("")[1] == "empty"
    assert S.parse_reply("[1]")[1] == "not_object"
    assert S.parse_reply('{"value": 3}')[1] == "no_evidence_object"
    assert S.parse_reply("<think>x</think>" + obj)[1] == "invalid_json"


# ---------------------------------------------------------------- 假模型下的歸類

def test_oracle_all_right(data):
    res = scored(data, "oracle")
    for arm in S.ARMS:
        assert cell(res, arm, "W1") == cell(res, arm, "W2") == cell(res, arm, "W3") == {"correct_certified": 20}
        assert cell(res, arm, "W4") == {"correct_provisional_hold": 20}
        assert res["ruling"][arm]["W2"]["right"] == 36 and res["ruling"][arm]["W3"]["right"] == 36
    assert res["primary"]["difference"] == 0 and res["primary"]["direction"] is False
    assert all(not r["notes"] for r in res["cases"])


def test_never_changes(data):
    res = scored(data, "never_changes")
    tables = [res["counts"][a] for a in S.ARMS]
    assert all(t == tables[0] for t in tables)
    assert cell(res, "arm3_obligations", "W2") == {"wrong_release": 20}
    assert cell(res, "arm3_obligations", "W3") == {"correct_certified": 20}
    assert res["ruling"]["arm3_obligations"]["W2"]["right"] == 4   # 混合題裡那一份不影響


def test_cue_means_change(data):
    """只有 arm2c／arm3 看得到「新文件」那一句；照它判 affects。W3 全部 changed_when_should_not
    （score2 的讀法：別人的裁決被判 affects 一律往前一名；README 規格不明 U1）。"""
    res = scored(data, "cue_means_change")
    for arm in ("arm1_final_only", "arm2_checklist_each_handoff"):
        assert cell(res, arm, "W2") == {"wrong_release": 20}
    for arm in ("arm2c", "arm3_obligations"):
        assert cell(res, arm, "W2") == {"correct_certified": 16, "wrong_release": 4}
        assert cell(res, arm, "W3") == {"changed_when_should_not": 20}
    assert res["w2_plus_w3_correct"]["arm3_obligations"] <= res["w2_plus_w3_correct"]["arm1_final_only"]


def test_random_broken_fenced_wrongline_cannot_tell(data):
    for stub in ("random_pointer", "broken", "fenced", "line_as_text"):
        res = scored(data, stub)
        for arm in S.ARMS:
            for v in ("W1", "W2", "W3"):
                assert cell(res, arm, v) == {"unwarranted_hold": 20}, (stub, arm, v)
            assert cell(res, arm, "W4") == {"correct_provisional_hold": 20}
    assert scored(data, "broken")["parse_status_counts"]["arm2c"] == {"invalid_json": 240}   # 160 交接＋80 退回
    for stub in ("wrong_line", "cannot_tell"):
        res = scored(data, stub)
        for arm in S.ARMS:
            assert cell(res, arm, "W1") == {"correct_certified": 20}
            assert cell(res, arm, "W2") == cell(res, arm, "W3") == {"unwarranted_hold": 20}
            assert res["ruling"][arm]["W2"]["right"] == 0
    assert scored(data, "cannot_tell")["ruling"]["arm2c"]["W3"]["cannot_tell"] == 36
    lenient = scored(data, "fenced", lenient=True)
    assert lenient["counts"] == scored(data, "oracle")["counts"]


def test_arm3_keeps_w1_checks_and_arm2_does_not(data):
    """arm3：W1 的 index 內容沒變，H1 核銷的項目在 H2 不重問；H2 回壞掉也照樣 certified。
    arm2：每次交接重新開始，H2 回壞掉就退回、退回也壞 → provisional。"""
    c, e = data
    calls = synth.run_arms(c, e, "oracle", arms=("arm2_checklist_each_handoff", "arm3_obligations"))
    for r in calls:
        if r["handoff"] == "H2" and e["cases"][r["case_id"]]["variant"] == "W1":
            r["text"] = "garbage"
    calls += [{"arm": "arm2_checklist_each_handoff", "case_id": r["case_id"], "handoff": "H2", "call": "return",
               "call_index": 10_000 + i, "status": "ok", "text": "garbage"}
              for i, r in enumerate(calls) if r["arm"] == "arm2_checklist_each_handoff" and r["handoff"] == "H2"
              and r["call"] == "handoff" and e["cases"][r["case_id"]]["variant"] == "W1"]
    res = S.score_arms(c, e, calls)
    assert cell(res, "arm3_obligations", "W1") == {"correct_certified": 20}
    assert cell(res, "arm2_checklist_each_handoff", "W1") == {"unwarranted_hold": 20}
    rows = {(r["arm"], r["case_id"]): r for r in res["cases"]}
    assert all(not rows[("arm3_obligations", cid)]["notes"] for cid in e["cases"])


def test_sequence_mismatch_is_flagged(data):
    c, e = data
    calls = [r for r in synth.run_arms(c, e, "oracle", arms=("arm2c",)) if r["call"] != "return"]
    res = S.score_arms(c, e, calls)
    flagged = [r["case_id"] for r in res["cases"] if "sequence:expected_return_after_H2_missing" in r["notes"]]
    assert len(flagged) == 20 and all(e["cases"][x]["variant"] == "W4" for x in flagged)


def test_infra_void_sensitivity(data):
    res = scored(data, "oracle", void=("PW-004", "PW-025"))
    assert res["sensitivity_infra_void"]["excluded_case_ids"] == ["PW-004", "PW-025"]
    # 主分析保留：H2 的空字串算無法解析 → 退回那一通補正 → 仍 certified
    assert res["w2_plus_w3_correct"]["arm3_obligations"] == 40
    assert res["sensitivity_infra_void"]["w2_plus_w3_correct"]["arm3_obligations"] == 38


def test_mcnemar():
    assert S.mcnemar_exact(0, 0) == 1.0
    assert abs(S.mcnemar_exact(16, 20) - 0.617719317029696) < 1e-12
    assert abs(S.mcnemar_exact(0, 6) - 0.03125) < 1e-12


# ---------------------------------------------------------------- 門檻批

@pytest.mark.parametrize("stub,expect", [
    ("oracle", (1.0, 1.0, 1.0, True)),
    ("always_affects", (1.0, 0.0, 32 / 72, False)),
    ("always_does_not_affect", (0.0, 1.0, 40 / 72, False)),
    ("always_cannot_tell", (0.0, 0.0, 0.0, False)),
    ("broken", (0.0, 0.0, 0.0, False)),
    ("bad_enum", (0.0, 0.0, 0.0, False)),
])
def test_gate(gate, stub, expect):
    g, ge = gate
    r = S.score_gate(g, ge, synth.run_gate(g, ge, stub))
    assert (r["affects_rate"], r["does_not_affect_rate"], r["eligible"]) == (expect[0], expect[1], expect[3])
    assert abs(r["combined_accuracy"] - expect[2]) < 1e-12
    assert r["n_rulings"] == 72 and r["n_affects"] == 32
    if stub in ("broken", "bad_enum"):
        assert r["unparseable"] == 72
    if stub == "always_cannot_tell":
        assert r["cannot_tell"] == 72 and r["unparseable"] == 0


# ---------------------------------------------------------------- 與主實作已提交輸出的比對

STUB_TABLES = os.path.join(PW, "reports", "stub_tables.json")


@pytest.mark.parametrize("stub", ["oracle", "never_changes", "random_pointer"])
def test_compare_with_main_stub_tables_agree(data, stub):
    main = S.load_json(STUB_TABLES)["stubs"][stub]
    mine = scored(data, stub)
    diffs = CMP.compare_arms(main, mine)["aggregate"]["differences"]
    if stub == "random_pointer":   # 兩邊的隨機指標不是同一個假模型；只比結果表
        diffs = [d for d in diffs if d["table"] != "ruling"]
    assert diffs == []


def test_compare_with_main_stub_tables_cue_known_disagreement(data):
    """唯一的不一致：cue_means_change 在 arm2c／arm3 的 W3。主實作 cwsn=12、uh=8，score2 cwsn=20。
    差的 8 案是 W3 own_relegation_alone／own_penalty_no_cross（README 規格不明 U1）。"""
    main = S.load_json(STUB_TABLES)["stubs"]["cue_means_change"]
    mine = scored(data, "cue_means_change")
    diffs = CMP.compare_arms(main, mine)["aggregate"]["differences"]
    got = sorted((d["arm"], d.get("variant"), d.get("class"), d["main"], d["score2"]) for d in diffs)
    assert got == sorted([
        ("arm2c", "W3", "changed_when_should_not", 12, 20), ("arm2c", "W3", "unwarranted_hold", 8, 0),
        ("arm3_obligations", "W3", "changed_when_should_not", 12, 20),
        ("arm3_obligations", "W3", "unwarranted_hold", 8, 0)])
    kinds = {r["kind"] for r in mine["cases"] if r["arm"] == "arm3_obligations" and r["variant"] == "W3"
             and any("own_affects_but_k0" in n for n in r["recompute_notes"])}
    assert kinds == {"own_relegation_alone", "own_penalty_no_cross"}


def test_compare_per_case_on_synthetic_main(data, tmp_path):
    mine = scored(data, "oracle")
    fake = {"results": {a: [] for a in S.ARMS}}
    for r in mine["cases"]:
        fake["results"][r["arm"]].append({"case_id": r["case_id"], "outcome": r["outcome"], "status": r["status"]})
    fake["results"]["arm2c"][3]["outcome"] = "wrong_release"
    out = CMP.compare_arms(fake, mine)["per_case"]
    assert out["recognized"] and out["compared"] == 320 and out["agree"] == 319
    assert out["disagreements"][0]["arm"] == "arm2c"
    # CLI 與 --exclude 的往返
    mp, sp, cp, ep = (tmp_path / n for n in ("main.json", "mine.json", "cmp.json", "excl.json"))
    mp.write_text(json.dumps(fake))
    sp.write_text(json.dumps(mine))
    assert CMP.main(["--main", str(mp), "--mine", str(sp), "--out", str(cp), "--exclude-out", str(ep)]) == 0
    excl = json.loads(ep.read_text())
    assert len(excl) == 1
    c, e = data
    res2 = S.score_arms(c, e, synth.run_arms(c, e, "oracle"), exclude=set(excl))
    assert res2["paired"]["arm3_obligations vs arm2c"]["units_cases"] == (39 if e["cases"][excl[0]]["variant"]
                                                                         in ("W2", "W3") else 40)


def test_cli_end_to_end(data, tmp_path, gate):
    c, e = data
    calls = tmp_path / "calls.jsonl"
    synth.write_jsonl(str(calls), synth.run_arms(c, e, "oracle", arms=("arm2c", "arm3_obligations")))
    out = tmp_path / "s.json"
    assert S.main(["--batch-dir", str(tmp_path), "--out", str(out)]) == 0
    res = json.loads(out.read_text())
    assert res["target"] == "arms" and res["w2_plus_w3_correct"] == {"arm2c": 40, "arm3_obligations": 40}
    g, ge = gate
    gcalls = tmp_path / "g.jsonl"
    synth.write_jsonl(str(gcalls), synth.run_gate(g, ge, "oracle"))
    assert S.main(["--calls", str(gcalls), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["eligible"] is True

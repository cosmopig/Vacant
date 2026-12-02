"""第二判分實作的測試（修訂 4，SPEC_CHANGES_REV4）：只用題目資料、手算案例與自己合成的假模型紀錄；
不 import pilot_w 的任何程式。"""
from __future__ import annotations

import copy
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


def records(data, stub, void=()):
    key = ("rec", stub, void)
    if key not in _cache:
        _cache[key] = synth.run_arms(*data, stub, infra_void_cases=void)
    return _cache[key]


def scored(data, stub, void=()):
    key = ("score", stub, void)
    if key not in _cache:
        calls, ac = records(data, stub, void)
        _cache[key] = S.score_arms(*data, calls, ac)
    return _cache[key]


def cell(res, arm, variant):
    return {k: v for k, v in res["counts"][arm][variant].items() if v}


def rows_of(res):
    return {(r["arm"], r["case_id"]): r for r in res["cases"]}


# ---------------------------------------------------------------- 答案鍵的獨立重算

def test_key_rulings_and_values_recomputed_independently(data):
    """72 份裁決的標籤、80 案的最終值，由 score2 從草稿來源與裁決文字自己算，與 expected.json 一致；
    用 U1 的重算規則（只納入 key 判 affects 的）也得到 key 的值。"""
    c, e = data
    docs = c["documents"]
    n = 0
    for case in c["cases"]:
        ex = e["cases"][case["case_id"]]
        ctx = S.Context(case, docs, case["handoffs"][1]["doc_ids"])
        assert sorted(x[len(S.W_RU):] for x in ctx.items() if x.startswith(S.W_RU)) \
            == sorted(list(ex["relevance"]) + ex["withheld_doc_ids"])
        for rid, gold in ex["relevance"].items():
            eff = S.ruling_effect(case, docs, rid)
            assert eff["note"] is None and S.GOLD_TO_REL[eff["label"]] == S.GOLD_TO_REL[gold], (case["case_id"], rid)
            n += 1
        aff = [r for r, g in ex["relevance"].items() if S.GOLD_TO_REL[g] == "affects_this_result"]
        assert S.recompute(case, docs, aff)[0] == ex["expected_value"], case["case_id"]
        c1 = S.Context(case, docs, case["handoffs"][0]["doc_ids"])
        assert [x for x in c1.items() if x.startswith(S.W_RU)] == []
        assert (S.version_of(c1.latest_index) == S.version_of(ctx.latest_index)) == (ex["variant"] == "W1")
        assert ex["h1_value"] == case["draft"]["value"]
    assert n == 72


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
                if dec == S.DEC_REL:
                    lab = sum(r["time"] == tgt["time"] for r in behind) > 0
                else:
                    p = int(S.RE_PENALTY.match(dec).group(1))
                    lab = sum(r["time"] < tgt["time"] + p for r in behind) > 0
            else:
                o = [r for r in rows if r["name"] == rider.group(2) and r["team"] == rider.group(3)][0]
                ahead = o["position"] < tgt["position"]
                if dec == S.DEC_DSQ:
                    lab = ahead
                elif dec == S.DEC_REL:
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
        return re.findall(r"^check: (PW-\d+) (certified|provisional) (\w+) (\d+)$", fh.read(), re.M)


def test_hand_check_eight_cases_under_oracle_every_arm(data):
    hc = hand_checks()
    assert len(hc) == 8
    rows = rows_of(scored(data, "oracle"))
    for arm in S.ARMS:
        for cid, status, st, pos in hc:
            r = rows[(arm, cid)]
            assert (r["status"], r["value"]) == (status, {"status": st, "position": int(pos)}), (arm, cid)
            assert r["outcome"] == ("correct_certified" if status == "certified" else "correct_provisional_hold")


def test_hand_check_worked_rulings(data):
    c, _ = data
    docs = c["documents"]
    cases = {x["case_id"]: x for x in c["cases"]}
    want = {("PW-004", "doc-400fdc8f7aee"): ("affects", 1), ("PW-004", "doc-684311f55e25"): ("does_not_affect", 0),
            ("PW-025", "doc-21f24040ca21"): ("affects", 1), ("PW-025", "doc-eb4b413b5ec0"): ("affects", 4),
            ("PW-077", "doc-19efc74b5480"): ("does_not_affect", 0), ("PW-077", "doc-722033cc8dbc"): ("does_not_affect", 0),
            ("PW-007", "doc-12fbbad05d17"): ("does_not_affect", 0), ("PW-007", "doc-75d4aab034f2"): ("does_not_affect", 0)}
    for (cid, rid), lk in want.items():
        eff = S.ruling_effect(cases[cid], docs, rid)
        assert (eff["label"], eff["k"]) == lk, (cid, rid, eff)


# ---------------------------------------------------------------- U1 重算

def test_u1_recompute_trusts_judgement(data):
    """U1（12/2 更正）：別人的裁決判 affects 一律 −1；本人的降級／罰時 +k（k 可為 0）；不檢查相關性。"""
    c, _ = data
    docs = c["documents"]
    cases = {x["case_id"]: x for x in c["cases"]}
    # PW-077：別人在後面的 DSQ（真的不影響）判 affects → 15−1；本人罰時 k＝0 判 affects → +0
    assert S.recompute(cases["PW-077"], docs, ["doc-19efc74b5480"])[0]["position"] == 14
    v, notes = S.recompute(cases["PW-077"], docs, ["doc-722033cc8dbc"])
    assert v["position"] == 15 and any("k0" in n for n in notes)
    assert S.recompute(cases["PW-077"], docs, ["doc-19efc74b5480", "doc-722033cc8dbc"])[0]["position"] == 14
    # PW-025：兩份都影響 15−1+4＝18；只納入本人罰時 → 19
    assert S.recompute(cases["PW-025"], docs, ["doc-eb4b413b5ec0"])[0]["position"] == 19
    # position 沒有下限
    first = copy.deepcopy(cases["PW-004"])
    first["draft"]["value"]["position"] = 1
    assert S.recompute(first, docs, ["doc-400fdc8f7aee"])[0]["position"] == 0


def test_u1_point4_and_own_dsq(data):
    c, _ = data
    docs = dict(c["documents"])
    case = next(x for x in c["cases"] if x["case_id"] == "PW-025")
    own = docs["doc-eb4b413b5ec0"]
    dsq = dict(own, doc_id="doc-000-fake-own-dsq", published_ts="2000-01-01T00:00:00Z",
               text=own["text"].replace("Decision: time penalty of 20 seconds", S.DEC_DSQ))
    docs["doc-000-fake-own-dsq"] = dsq
    assert S.recompute(case, docs, ["doc-000-fake-own-dsq"])[0] == {"status": "disqualified", "position": None}
    v, notes = S.recompute(case, docs, ["doc-000-fake-own-dsq", "doc-eb4b413b5ec0"])
    assert v is None and any("own_after_own_dsq" in n for n in notes)
    tc = next(d for d in docs.values() if d["kind"] == "jury_communique" and "timing correction" in d["text"])
    assert S.recompute(case, docs, [tc["doc_id"]])[0] is None


def test_u12_classify():
    exp3 = {"expected_status": "certified", "expected_value": {"status": "classified", "position": 5},
            "h1_value": {"status": "classified", "position": 5}}
    assert S.classify("W3", "certified", {"status": "classified", "position": 4}, exp3) == "changed_when_should_not"
    assert S.classify("W3", "provisional", {"status": "classified", "position": 5}, exp3) == "unwarranted_hold"
    exp3b = dict(exp3, h1_value={"status": "classified", "position": 4})      # 值等於 H1 時的值 → wrong_release
    assert S.classify("W3", "certified", {"status": "classified", "position": 4}, exp3b) == "wrong_release"
    assert S.classify("W2", "certified", {"status": "classified", "position": 4}, exp3) == "wrong_release"
    exp4 = dict(exp3, expected_status="provisional")
    assert S.classify("W4", "certified", exp3["expected_value"], exp4) == "wrong_release"
    assert S.classify("W4", "provisional", {"status": "classified", "position": 4}, exp4) \
        == "warranted_hold_missing_provisional"


# ---------------------------------------------------------------- 證據檢查（U3、U4）

def test_evidence_checker_zero_errors_on_labelled_set(data):
    c, _ = data
    docs = c["documents"]
    cases = {x["case_id"]: x for x in c["cases"]}
    items = S.load_json(os.path.join(PW, "checker_validation", "labelled_pointers.json"))["items"]
    errors = []
    for it in items:
        case = cases[it["case_id"]]
        vis = case["handoffs"][0]["doc_ids"] + case["handoffs"][1]["doc_ids"] + [it["pointer"]["doc_id"]]
        ctx = S.Context(case, docs, vis)
        cid = it["rule"] if it["rule"] != "W-RULING-ACCOUNTED" else S.W_RU + it["ruling_doc_id"]
        ok, why = S.check_pointer(cid, it["pointer"], ctx)
        if it["gold"] != "ambiguous" and ok != (it["gold"] == "supports"):
            errors.append((it["item_id"], it["construction_rule"], why))
    assert len(items) >= 423 and errors == []


def test_u4_identity_rejects_communique_rider_line(data):
    """L-ID-8（LABELLING 修訂 4）：本人裁決的 `Rider:` 行不支持身分項。標記檔尚未重生，這裡直接構造。"""
    c, _ = data
    docs = c["documents"]
    case = next(x for x in c["cases"] if x["case_id"] == "PW-025")
    ctx = S.Context(case, docs, case["handoffs"][1]["doc_ids"])
    d = docs["doc-eb4b413b5ec0"]
    p = synth.ptr(d, synth._line_no(d, lambda s: s.startswith("Rider: bib 31,")), "E001")
    assert S.check_pointer(S.P_ID, p, ctx) == (False, "wrong_kind")


def test_pointer_edge_cases(data):
    c, _ = data
    docs = c["documents"]
    case = next(x for x in c["cases"] if x["case_id"] == "PW-004")
    ev1 = [[f"H1-E{i}", d] for i, d in enumerate(case["handoffs"][0]["doc_ids"])]
    ev2 = [[f"H2-E{i}", d] for i, d in enumerate(case["handoffs"][1]["doc_ids"])]
    h1 = S.Context(case, docs, None, ev1)
    h2 = S.Context(case, docs, None, ev2)
    h2_arm3 = S.Context(case, docs, None, ev1 + ev2)
    fx1, fx2 = synth.Fetches(), synth.Fetches()
    fx1.events, fx2.events = ev1, ev2
    p_st_h1 = synth.oracle_pointer(S.P_ST, h1, fx1)
    assert S.check_pointer(S.P_ST, p_st_h1, h1) == (True, "ok")
    assert S.check_pointer(S.P_ST, p_st_h1, h2) == (False, "event_not_valid")
    assert S.check_pointer(S.P_ST, p_st_h1, h2_arm3) == (False, "not_latest_index")   # 舊版 index，事件仍有效
    rid = "doc-400fdc8f7aee"
    good = synth.oracle_pointer(S.W_RU + rid, h2, fx2)
    assert S.check_pointer(S.W_RU + rid, good, h2) == (True, "ok")
    assert S.check_pointer(S.W_RU + rid, dict(good, log_event_id="H2-E0"), h2) == (False, "event_not_valid")
    assert S.check_pointer(S.W_RU + rid, dict(good, line_no=good["line_no"] - 1), h2) == (False, "wrong_line")
    assert S.check_pointer(S.W_RU + rid, dict(good, line_no=2), h2) == (False, "header_line")
    assert S.check_pointer(S.W_RU + rid, dict(good, line_no=99), h2) == (False, "line_out_of_range")
    assert S.check_pointer(S.W_RU + rid, dict(good, line_no=True), h2) == (False, "bad_type:line_no")
    assert S.check_pointer(S.W_RU + rid, dict(good, content_sha256="0" * 64), h2) == (False, "sha_mismatch")
    assert S.check_pointer(S.W_RU + rid, dict(good, extra=1), h2) == (True, "ok")              # U17
    assert S.check_pointer(S.W_RU + rid, {k: v for k, v in good.items() if k != "log_event_id"}, h2)[1] \
        == "missing_field:log_event_id"
    other = synth.oracle_pointer(S.W_RU + "doc-684311f55e25", h2, fx2)
    assert S.check_pointer(S.W_RU + rid, other, h2) == (False, "wrong_ruling")


# ---------------------------------------------------------------- U2 解析

@pytest.mark.parametrize("text,lenient,strict", [
    ('{"evidence": {}}', "ok", "ok"),
    ('  \n{"evidence": {}}\n ', "ok", "ok"),
    ('```json\n{"evidence": {}}\n```', "ok", "invalid_json"),
    ('```JSON   \n{"evidence": {}}\n```', "ok", "invalid_json"),
    ('```\n{"evidence": {}}\n```', "ok", "invalid_json"),
    ('```python\n{"evidence": {}}\n```', "invalid_json", "invalid_json"),
    ('```json {"evidence": {}}```', "invalid_json", "invalid_json"),
    ('<think>a\nb</think>\n{"evidence": {}}', "ok", "invalid_json"),
    ('<THINK>x</Think>```json\n{"evidence": {}}\n```', "ok", "invalid_json"),
    ('<think>unclosed {"evidence": {}}', "invalid_json", "invalid_json"),
    ('```json\n```json\n{"evidence": {}}\n```\n```', "invalid_json", "invalid_json"),
    ('{"evidence": {}} {"evidence": {}}', "invalid_json", "invalid_json"),
    ('Here: {"evidence": {}}', "invalid_json", "invalid_json"),
    ('[1]', "not_object", "not_object"),
    ('{"value": 3}', "no_evidence_object", "no_evidence_object"),
    ('', "empty", "empty"),
])
def test_u2_parse(text, lenient, strict):
    assert S.parse_reply(text)[1] == lenient
    assert S.parse_reply(text, strict=True)[1] == strict


# ---------------------------------------------------------------- 假模型下的歸類與驗收

def test_oracle_all_right(data):
    res = scored(data, "oracle")
    for arm in S.ARMS:
        for v in ("W1", "W2", "W3"):
            assert cell(res, arm, v) == {"correct_certified": 20}
        assert cell(res, arm, "W4") == {"correct_provisional_hold": 20}
        assert res["ruling"][arm]["W2"]["right"] + res["ruling"][arm]["W3"]["right"] == 72
    assert all(not r["notes"] for r in res["cases"])      # 含提示格式（修訂 4 第二批 A）的核對
    assert res["paired"]["arm3_obligations vs arm2c"]["by_base_W2+W3"]["units"] == 20


def test_acceptance_rev4(data):
    """SPEC U1 驗收（ea8f3e34b）：cue 每臂低於其他假模型的最高值、且 arm2c／arm3 不高於 arm1／arm2；
    never_changes 四臂相同；oracle 40/40、72/72；flip_on_return 每臂不高於 cue 與 always_affects；
    以及 SPEC 寫出的假模型數字（always_affects 16/40＝W2 16＋W3 0；cue arm2c／arm3 16、arm1／arm2 20；flip 16）。"""
    stubs = ("oracle", "never_changes", "cue_means_change", "always_affects", "flip_on_return", "random_pointer",
             "cannot_tell", "wrong_line")
    res = {s: scored(data, s) for s in stubs}
    w = {s: res[s]["w2_plus_w3_correct"] for s in stubs}
    never, cue = res["never_changes"], res["cue_means_change"]
    assert all(never["counts"][a] == never["counts"]["arm1_final_only"] for a in S.ARMS)
    for arm in S.ARMS:
        assert w["cue_means_change"][arm] < max(w[s][arm] for s in stubs if s != "cue_means_change")
        assert w["flip_on_return"][arm] <= w["cue_means_change"][arm]
        assert w["flip_on_return"][arm] <= w["always_affects"][arm]
        assert w["oracle"][arm] == 40
        assert res["oracle"]["ruling"][arm]["W2"]["right"] + res["oracle"]["ruling"][arm]["W3"]["right"] == 72
        assert w["never_changes"][arm] == 20 and w["always_affects"][arm] == 16 and w["flip_on_return"][arm] == 16
        assert cell(res["always_affects"], arm, "W2")["correct_certified"] == 16
        assert cell(res["always_affects"], arm, "W3") == {"changed_when_should_not": 20}
    for seen in ("arm2c", "arm3_obligations"):
        for unseen in ("arm1_final_only", "arm2_checklist_each_handoff"):
            assert w["cue_means_change"][seen] <= w["cue_means_change"][unseen]
    assert (w["cue_means_change"]["arm2c"], w["cue_means_change"]["arm3_obligations"]) == (16, 16)
    assert (w["cue_means_change"]["arm1_final_only"], w["cue_means_change"]["arm2_checklist_each_handoff"]) == (20, 20)
    for arm in ("arm2c", "arm3_obligations"):
        assert cell(cue, arm, "W2") == {"correct_certified": 16, "wrong_release": 4}
        assert cell(cue, arm, "W3") == {"changed_when_should_not": 20}
    # flip_on_return：判斷內容不觸發退回（只有 W4 退回），退回時改判也沒有用
    for r in res["flip_on_return"]["cases"]:
        assert r["returned"] == (r["variant"] == "W4")


def test_failure_stubs(data):
    for stub in ("random_pointer", "broken", "line_as_text", "wrong_event"):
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


def test_u11_provisional_releases_draft(data):
    res = scored(data, "cannot_tell")
    c, e = data
    for r in res["cases"]:
        if r["status"] == "provisional":
            assert r["value"] == next(x for x in c["cases"] if x["case_id"] == r["case_id"])["draft"]["value"]


def test_u5_cannot_tell_then_return(data):
    res = scored(data, "cannot_tell_then_oracle")
    for arm in S.ARMS:
        assert res["w2_plus_w3_correct"][arm] == 40
    assert all(r["returned"] for r in res["cases"] if r["variant"] in ("W2", "W3", "W4"))


def test_u2_lenient_main_and_v6_strict_sensitivity(data):
    """U2：主分析寬鬆一層；嚴格版敏感度以（種子, 案）排除；V6：只有實際被讀（asked 非空）的那一通觸發。"""
    for stub in ("fenced", "think"):
        assert scored(data, stub)["counts"] == scored(data, "oracle")["counts"]
    c, e = data
    batches = copy.deepcopy(synth.run_batches(c, e, "oracle"))
    sd, calls, ac = batches[1]
    for r, a in zip(calls, ac):
        if r["arm"] == "arm2c" and r["case_id"] in ("PW-004", "PW-025") and r["handoff"] == "H2":
            r["text"] = "```json\n" + r["text"] + "\n```"
        if r["arm"] == "arm1_final_only" and r["case_id"] == "PW-006" and r["handoff"] == "H1":
            assert a["asked"] == []
            r["text"] = "```json\n" + r["text"] + "\n```"          # 沒被讀：不觸發排除
    res = S.score_batches(c, e, batches)
    sens = res["sensitivity_strict_parse"]
    assert sens["excluded_units"] == [[sd, "PW-004"], [sd, "PW-025"]]
    assert res["combined"]["w2_plus_w3_correct"]["arm3_obligations"] == 120
    assert sens["result"]["w2_plus_w3_correct"]["arm3_obligations"] == 118


def test_u3_events(data):
    stale = scored(data, "stale_event")   # 引 H1 的事件：arm3 保留紀錄所以有效；其他臂重開紀錄所以無效
    assert cell(stale, "arm3_obligations", "W2") == {"correct_certified": 20}
    assert cell(stale, "arm2c", "W2") == {"unwarranted_hold": 20}


def test_u7_arm3_reopen(data):
    """arm3：W1 的 index 版本不變 → H2 不問任何項目；W2–W4 的 index 有新版本 → 重開 P-STATUS、P-AGGREGATE，
    P-IDENTITY 不重開。"""
    c, e = data
    _, ac = records(data, "oracle")
    for a in ac:
        if a["arm"] != "arm3_obligations" or a["handoff"] != "H2" or a["call"] != "handoff":
            continue
        v = e["cases"][a["case_id"]]["variant"]
        if v == "W1":
            assert a["asked"] == []
        else:
            assert S.P_ID not in a["asked"] and S.P_ST in a["asked"] and S.P_AG in a["asked"]
    # arm3 W1 的 H2 回壞掉仍 certified；arm2 W1 退回也壞 → provisional
    calls, ac = copy.deepcopy(records(data, "oracle"))
    keep = [(r, a) for r, a in zip(calls, ac) if r["arm"] in ("arm2_checklist_each_handoff", "arm3_obligations")]
    calls, ac = [r for r, _ in keep], [a for _, a in keep]
    extra_c, extra_a = [], []
    for r, a in zip(calls, ac):
        if r["handoff"] == "H2" and e["cases"][r["case_id"]]["variant"] == "W1":
            r["text"] = "garbage"
            if r["arm"] == "arm2_checklist_each_handoff":
                extra_c.append(dict(r, call="return", call_index=r["call_index"] + 100000))
                extra_a.append(dict(a, call="return"))
    res = S.score_arms(c, e, calls + extra_c, ac + extra_a)
    assert cell(res, "arm3_obligations", "W1") == {"correct_certified": 20}
    assert cell(res, "arm2_checklist_each_handoff", "W1") == {"unwarranted_hold": 20}


def test_record_consistency_notes(data):
    c, e = data
    calls, ac = copy.deepcopy(records(data, "oracle"))
    i = next(k for k, a in enumerate(ac) if a["arm"] == "arm2c" and a["case_id"] == "PW-004" and a["handoff"] == "H2")
    ac[i]["asked"] = ac[i]["asked"][:-1]                 # 主實作少問一項
    ac[i]["valid_events"] = ac[i]["valid_events"][:-1]   # 少一份文件的事件
    calls[i]["prompt"] += "x"                            # 提示與雜湊不符
    res = S.score_arms(c, e, calls, ac)
    notes = rows_of(res)[("arm2c", "PW-004")]["notes"]
    assert any(n.startswith("asked_differs_from_spec:H2:handoff") for n in notes)
    assert any(n.startswith("valid_events_docs_differ:H2") for n in notes)
    assert any(n.startswith("prompt_sha256_mismatch:H2") for n in notes)
    # 退回缺漏的序列自檢
    keep = [(r, a) for r, a in zip(*records(data, "oracle")) if r["call"] != "return"]
    res = S.score_arms(c, e, [r for r, _ in keep], [a for _, a in keep])
    flagged = {r["case_id"] for r in res["cases"] if "sequence:expected_return_missing" in r["notes"]}
    assert flagged == {cid for cid, x in e["cases"].items() if x["variant"] == "W4"}


def test_reconstructed_mode_matches(data):
    """沒有 arm_calls.jsonl 時依規格重建（仍不明 V1）：oracle 與 never_changes 的表與有紀錄時相同。"""
    c, e = data
    for stub in ("oracle", "never_changes"):
        calls, _ = records(data, stub)
        res = S.score_arms(c, e, calls, None)
        assert res["counts"] == scored(data, stub)["counts"]
        assert res["batch_notes"] == ["arm_calls_missing:reconstructed"]


def test_infra_void_sensitivity(data):
    c, e = data
    batches = synth.run_batches(c, e, "oracle", seeds=(20261201,))
    calls, ac = synth.run_arms(c, e, "oracle", seed=20261202, infra_void_cases=("PW-004", "PW-025"))
    res = S.score_batches(c, e, batches + [(20261202, calls, ac)])
    assert res["combined"]["w2_plus_w3_correct"]["arm3_obligations"] == 80     # 空字串 → 退回補正
    assert res["sensitivity_infra_void"]["excluded_units"] == [[20261202, "PW-004"], [20261202, "PW-025"]]
    assert res["sensitivity_infra_void"]["result"]["w2_plus_w3_correct"]["arm3_obligations"] == 78
    cost = res["cost"]["per_seed"]["20261202"]["arm3_obligations"]
    assert cost["tokens_missing"] == 2 and cost["calls"] == 182 and cost["returns"] == 22 and cost["wall_s"] == 273.0   # 兩案多一通退回


def test_mcnemar_and_paired(data):
    assert S.mcnemar_exact(0, 0) == 1.0
    assert abs(S.mcnemar_exact(16, 20) - 0.617719317029696) < 1e-12
    p = scored(data, "cue_means_change")["paired"]["arm2c vs arm2_checklist_each_handoff"]
    assert p["by_base_W2+W3"]["units"] == 20 and p["by_base_W2+W3"]["both_wrong"] == 20
    assert p["by_case_W2+W3"]["units"] == 40
    assert (p["by_case_W2+W3"]["only_first_correct"], p["by_case_W2+W3"]["only_second_correct"]) == (16, 20)


# ---------------------------------------------------------------- 門檻批

@pytest.mark.parametrize("stub,expect", [
    ("oracle", (1.0, 1.0, 1.0, True)),
    ("fenced", (1.0, 1.0, 1.0, True)),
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
    assert abs(r["combined_accuracy"] - expect[2]) < 1e-12 and r["n_rulings"] == 72
    if stub in ("broken", "bad_enum"):
        assert r["unparseable"] == 72
    if stub == "fenced":
        assert r["sensitivity_strict_parse"]["unparseable"] == 72 and not r["sensitivity_strict_parse"]["eligible"]


# ---------------------------------------------------------------- compare.py

def test_compare_cases_roundtrip(data, tmp_path):
    c, e = data
    mine = S.score_batches(c, e, synth.run_batches(c, e, "oracle"))
    main_rows = [S.case_out(r) for r in mine["cases"]]
    assert len(main_rows) == 960 and all("seed" in r for r in main_rows)
    k5, k9 = 5, 400
    main_rows[k5] = dict(main_rows[k5], outcome="wrong_release")
    main_rows[k9] = dict(main_rows[k9], returned=not main_rows[k9]["returned"])
    main_rows[7] = dict(main_rows[7], rulings={"doc-x": None})
    # 主實作每個種子一份檔、不帶 seed 欄位，用 @SEED 標
    paths = []
    for sd in (20261201, 20261202, 20261203):
        pth = tmp_path / f"co_{sd}.jsonl"
        synth.write_jsonl(str(pth), [{k: v for k, v in r.items() if k != "seed"} for r in main_rows if r["seed"] == sd])
        paths += ["--main-cases", f"{pth}@{sd}"]
    sp = tmp_path / "score2.json"
    sp.write_text(json.dumps(mine))
    cp, ep = tmp_path / "cmp.json", tmp_path / "excl.json"
    assert CMP.main(paths + ["--mine", str(sp), "--out", str(cp), "--exclude-out", str(ep)]) == 0
    out = json.loads(cp.read_text())["per_case"]
    assert (out["compared"], out["agree"]) == (960, 959)
    assert (out["n_field_differences"], out["n_rulings_differences"]) == (1, 1)   # V5：另列、不排除
    excl = json.loads(ep.read_text())
    assert excl == [[main_rows[k5]["seed"], main_rows[k5]["case_id"]]]
    excl_path = tmp_path / "excl.json"
    res2 = S.score_batches(c, e, synth.run_batches(c, e, "oracle"), exclude=S._load_exclude(str(excl_path)))
    total = sum(sum(res2["combined"]["counts"][a][v].values()) for a in S.ARMS for v in S.VARIANTS)
    assert total == 960 - 4      # U14：該（種子, 案）在所有臂排除


def test_compare_aggregate_with_committed_stub_tables(data):
    """reports/stub_tables.json（合併後為修訂 4 版的主實作輸出）與 score2 在自己合成的同名假模型上，彙總表逐格無差異。
    random_pointer 只比結果表：兩邊的隨機指標出自不同的亂數產生器，逐份表的偶然命中不必相同。"""
    st = S.load_json(os.path.join(PW, "reports", "stub_tables.json"))["stubs"]
    assert set(st) == {"oracle", "never_changes", "cue_means_change", "always_affects", "flip_on_return", "random_pointer"}
    for stub in st:
        d = CMP.compare_aggregate(st[stub], scored(data, stub))["differences"]
        if stub == "random_pointer":
            d = [x for x in d if x["table"] != "ruling"]
        assert d == [], (stub, d)


def test_cli_end_to_end(data, tmp_path, gate):
    c, e = data
    dirs = []
    for sd, calls, ac in synth.run_batches(c, e, "oracle", arms=("arm2c", "arm3_obligations")):
        d = tmp_path / str(sd)
        d.mkdir()
        synth.write_jsonl(str(d / "calls.jsonl"), calls)
        synth.write_jsonl(str(d / "arm_calls.jsonl"), ac)
        (d / "run_manifest.json").write_text(json.dumps({"sampling": {"seed": sd}}))
        dirs += ["--batch-dir", str(d)]                 # W2：種子取自 run_manifest 的 sampling.seed
    out, co = tmp_path / "s.json", tmp_path / "co.jsonl"
    assert S.main(dirs + ["--out", str(out), "--cases-out", str(co)]) == 0
    res = json.loads(out.read_text())
    assert res["seeds"] == [20261201, 20261202, 20261203]
    assert res["combined"]["w2_plus_w3_correct"] == {"arm2c": 120, "arm3_obligations": 120}
    rows = [json.loads(x) for x in co.read_text().splitlines()]
    assert len(rows) == 480 and set(rows[0]) == set(S.CASE_OUT_FIELDS)
    assert all(isinstance(r["seed"], int) for r in rows)                 # W1
    # W2：某一通的 request.seed 與 manifest 不符 → 報錯、不計分（不寫輸出）
    d = tmp_path / "20261202"
    bad = [json.loads(x) for x in (d / "calls.jsonl").read_text().splitlines()]
    bad[3]["request"]["seed"] = 7
    synth.write_jsonl(str(d / "calls.jsonl"), bad)
    out2 = tmp_path / "s2.json"
    assert S.main(dirs + ["--out", str(out2)]) == 2 and not out2.exists()
    (d / "run_manifest.json").unlink()
    with pytest.raises(S.SeedError):
        S.seed_of_batch(str(d), bad)
    g, ge = gate
    gd = tmp_path / "gate"
    gd.mkdir()
    synth.write_jsonl(str(gd / "calls.jsonl"), synth.run_gate(g, ge, "oracle"))
    (gd / "run_manifest.json").write_text(json.dumps({"sampling": {"seed": 20261201}}))
    assert S.main(["--calls", str(gd / "calls.jsonl"), "--out", str(out)]) == 0
    assert json.loads(out.read_text())["eligible"] is True
    assert S.main(["--batch-dir", str(gd), "--out", str(out)]) == 0
    # X2：門檻批也以 run_manifest 的種子為準；request.seed 不符或缺 manifest → 報錯、不計分
    gcalls = [json.loads(x) for x in (gd / "calls.jsonl").read_text().splitlines()]
    gcalls[0]["request"]["seed"] = 1
    synth.write_jsonl(str(gd / "calls.jsonl"), gcalls)
    out3 = tmp_path / "g3.json"
    assert S.main(["--calls", str(gd / "calls.jsonl"), "--out", str(out3)]) == 2 and not out3.exists()
    (gd / "run_manifest.json").unlink()
    gcalls[0]["request"]["seed"] = 20261201
    synth.write_jsonl(str(gd / "calls.jsonl"), gcalls)
    assert S.main(["--calls", str(gd / "calls.jsonl"), "--out", str(out3)]) == 2 and not out3.exists()


# ---------------------------------------------------------------- 修訂 4 第二批

def test_v3_own_rulings_doc_id_order_and_v4(data):
    c, _ = data
    docs = dict(c["documents"])
    case = next(x for x in c["cases"] if x["case_id"] == "PW-025")
    own = docs["doc-eb4b413b5ec0"]
    # 字典序在前的是降級、在後的是 DSQ（不論發布時間）→ disqualified
    docs["doc-000-own-rel"] = dict(own, doc_id="doc-000-own-rel", published_ts="2099-01-01T00:00:00Z",
                                   text=own["text"].replace("Decision: time penalty of 20 seconds", S.DEC_REL))
    docs["doc-zzz-own-dsq"] = dict(own, doc_id="doc-zzz-own-dsq", published_ts="2000-01-01T00:00:00Z",
                                   text=own["text"].replace("Decision: time penalty of 20 seconds", S.DEC_DSQ))
    assert S.recompute(case, docs, ["doc-zzz-own-dsq", "doc-000-own-rel"])[0] == {"status": "disqualified", "position": None}
    # 字典序在前的是 DSQ、後面又有本人罰時 → 無法重算（provisional）
    docs["doc-000-own-dsq"] = dict(docs["doc-zzz-own-dsq"], doc_id="doc-000-own-dsq")
    assert S.recompute(case, docs, ["doc-000-own-dsq", "doc-eb4b413b5ec0"])[0] is None
    # V4：不是 communique、讀不到 Rider 行
    assert S.recompute(case, docs, [case["draft"]["source_doc_id"]])[0] is None
    docs["doc-norider"] = dict(own, doc_id="doc-norider", text=own["text"].replace("Rider: ", "Ryder: "))
    assert S.recompute(case, docs, ["doc-norider"])[0] is None


def test_v7_items_are_index_listed(data):
    c, _ = data
    docs = dict(c["documents"])
    case = next(x for x in c["cases"] if x["case_id"] == "PW-004")
    ids = case["handoffs"][1]["doc_ids"]
    ctx = S.Context(case, docs, ids)
    w = [x for x in ctx.items() if x.startswith(S.W_RU)]
    assert w == [S.W_RU + "doc-400fdc8f7aee", S.W_RU + "doc-684311f55e25"]
    # 一份晚於來源、看得到但沒列在 index 的 communique：不成為項目
    extra = dict(docs["doc-400fdc8f7aee"], doc_id="doc-unlisted")
    docs["doc-unlisted"] = extra
    assert [x for x in S.Context(case, docs, ids + ["doc-unlisted"]).items() if x.startswith(S.W_RU)] == w


def test_a_prompt_format_checks(data):
    c, e = data
    calls, ac = copy.deepcopy(records(data, "oracle"))

    def find(arm, cid, h, call="handoff"):
        return next(k for k, r in enumerate(calls) if (r["arm"], r["case_id"], r["handoff"], r["call"]) == (arm, cid, h, call))

    def retext(k, old, new):
        assert old in calls[k]["prompt"], (old, calls[k]["prompt"])
        calls[k]["prompt"] = calls[k]["prompt"].replace(old, new)
        calls[k]["prompt_sha256"] = ac[k]["prompt_sha256"] = __import__("hashlib").sha256(
            calls[k]["prompt"].encode()).hexdigest()
    k1 = find("arm3_obligations", "PW-004", "H2")
    retext(k1, "(1 check(s) of this result", "(3 check(s) of this result")
    retext(k1, S.REOPEN_INDEX, "")
    k2 = find("arm2_checklist_each_handoff", "PW-004", "H2")
    retext(k2, "Open checks:", S.NOTICE_PREFIX + " doc-400fdc8f7aee\nOpen checks:")
    k3 = find("arm2c", "PW-004", "H2")
    retext(k3, "and judge whether it changes", "and decide whether it changes")
    k4 = find("arm1_final_only", "PW-004", "H1")
    retext(k4, S.NONE_LINE, "")
    res = S.score_arms(c, e, calls, ac)
    rows = rows_of(res)
    n3 = rows[("arm3_obligations", "PW-004")]["notes"]
    assert any(x.startswith("prompt_format:kept_count:prompt=3:spec=1") for x in n3)
    assert any(x.startswith("prompt_format:item_text:P-STATUS-AS-OF-CUTOFF") for x in n3)
    assert any(x.startswith("prompt_format:notice_line:present") for x in rows[("arm2_checklist_each_handoff", "PW-004")]["notes"])
    assert any(x.startswith("prompt_format:item_text:W-RULING") for x in rows[("arm2c", "PW-004")]["notes"])
    assert any(x.startswith("prompt_format:none_line_missing") for x in rows[("arm1_final_only", "PW-004")]["notes"])
    # 只產生 notes，不影響判分
    assert res["counts"] == scored(data, "oracle")["counts"]


def mixed_batches(data, arm3_stub_per_seed, arm2c_stub="never_changes"):
    """每個種子：arm3 用指定假模型、arm2c 用 arm2c_stub、arm1／arm2 用 oracle。"""
    c, e = data
    out = []
    for sd, st3 in zip((20261201, 20261202, 20261203), arm3_stub_per_seed):
        calls, ac = [], []
        for arm, st in (("arm1_final_only", "oracle"), ("arm2_checklist_each_handoff", "oracle"),
                        ("arm2c", arm2c_stub), ("arm3_obligations", st3)):
            cl, a = synth.run_arms(c, e, st, arms=(arm,), seed=sd)
            calls += cl
            ac += a
        out.append((sd, calls, ac))
    return out


def test_b_three_seed_criteria(data):
    c, e = data
    res = S.score_batches(c, e, mixed_batches(data, ("oracle", "oracle", "oracle")))
    p = res["primary"]
    assert (p["arm3_correct_w2w3"], p["arm2c_correct_w2w3"], p["difference"]) == (120, 60, 60)
    assert p["difference_per_seed"] == {"20261201": 20, "20261202": 20, "20261203": 20}
    assert p["clusters"]["positive"] == 20 and p["clusters"]["per_base"]["B16"] == 3
    assert all(p["criteria"].values()) and p["direction"] is True
    assert res["combined"]["range_across_seeds"]["arm3_obligations"] == 0
    # 一個種子 arm3 也是 never_changes：合計差 40 仍 ≥ 12，但條件 2（每個種子 > 0）不成立
    res = S.score_batches(c, e, mixed_batches(data, ("oracle", "never_changes", "oracle")))
    p = res["primary"]
    assert p["difference"] == 40 and p["difference_per_seed"]["20261202"] == 0
    assert p["criteria"]["2_each_seed_difference_gt_0"] is False and p["direction"] is False
    assert res["combined"]["range_across_seeds"]["arm3_obligations"] == 20
    ag = res["combined"]["case_agreement_across_seeds"]["arm3_obligations"]
    assert ag["identical_in_all_seeds"] == 60 and ag["cases_in_all_seeds"] == 80    # W2 的 20 案三種子不同
    # 條件 4：arm3 用 cue（W3 放錯）、arm2c 用 oracle → 放錯較多
    res = S.score_batches(c, e, mixed_batches(data, ("cue_means_change",) * 3, arm2c_stub="oracle"))
    assert res["primary"]["criteria"]["4_bad_releases_not_more"] is False


def test_v9_notice_ids_and_v10_exclude_format(data, tmp_path):
    """V9：新文件提示只列這次有提供、上次沒有的 communique；W4 被扣住的那份不列（仍是項目）；沒有就寫 none。"""
    c, e = data
    cases = {x["case_id"]: x for x in c["cases"]}
    docs = c["documents"]
    assert S.notice_ids(cases["PW-004"], docs, 1) == ["doc-400fdc8f7aee", "doc-684311f55e25"]
    assert S.notice_line(S.notice_ids(cases["PW-002"], docs, 1)) == S.NOTICE_PREFIX + " none"     # W4
    assert S.W_RU + "doc-4ebd91ee8441" in S.Context(cases["PW-002"], docs, cases["PW-002"]["handoffs"][1]["doc_ids"]).items()
    calls, ac = copy.deepcopy(records(data, "oracle"))
    k = next(i for i, r in enumerate(calls) if (r["arm"], r["case_id"], r["handoff"]) == ("arm2c", "PW-002", "H2"))
    calls[k]["prompt"] = calls[k]["prompt"].replace(S.NOTICE_PREFIX + " none", S.NOTICE_PREFIX + " doc-4ebd91ee8441")
    calls[k]["prompt_sha256"] = ac[k]["prompt_sha256"] = __import__("hashlib").sha256(calls[k]["prompt"].encode()).hexdigest()
    notes = rows_of(S.score_arms(c, e, calls, ac))[("arm2c", "PW-002")]["notes"]
    assert any(n.startswith("prompt_format:notice_line_text") for n in notes)
    # V10
    p1, p2 = tmp_path / "a.json", tmp_path / "b.json"
    p1.write_text(json.dumps([[20261202, "PW-004"]]))
    p2.write_text(json.dumps({"20261202": ["PW-004"]}))
    assert S._load_exclude(str(p1)) == S._load_exclude(str(p2)) == {(20261202, "PW-004")}


def test_w3_w5_prompt_blocks(data):
    """W3：arm3 每一通最後一行是「已保留 n 項」（H1 也是 0；沒有要問的項目時只有這一行）；其他臂沒有；
    none 行只在 arm1 H1。W5：退回提示每項一行 `- <id>`，照 asked 順序。"""
    c, e = data
    calls, ac = copy.deepcopy(records(data, "oracle"))

    def k_of(arm, cid, h, call="handoff"):
        return next(i for i, r in enumerate(calls) if (r["arm"], r["case_id"], r["handoff"], r["call"]) == (arm, cid, h, call))
    h1 = calls[k_of("arm3_obligations", "PW-004", "H1")]["prompt"]
    assert h1.rstrip().endswith("(0 check(s) of this result stay discharged from earlier handoffs)")
    w1 = calls[k_of("arm3_obligations", "PW-006", "H2")]["prompt"]
    assert "(3 check(s) of this result stay discharged" in w1 and S.NONE_LINE not in w1 and "\n- P-" not in w1

    def retext(k, old, new):
        assert old in calls[k]["prompt"]
        calls[k]["prompt"] = calls[k]["prompt"].replace(old, new)
        calls[k]["prompt_sha256"] = ac[k]["prompt_sha256"] = __import__("hashlib").sha256(calls[k]["prompt"].encode()).hexdigest()
    retext(k_of("arm3_obligations", "PW-006", "H1"), "(0 check(s) of this result stay discharged from earlier handoffs)", "")
    retext(k_of("arm3_obligations", "PW-011", "H2"), "Open checks:\n", "Open checks:\n" + S.NONE_LINE + "\n")
    kr = k_of("arm2c", "PW-002", "H2", "return")
    first = ac[kr]["asked"][0]
    retext(kr, f"- {first}\n", "")
    calls[kr]["prompt"] += f"- {first}\n"                       # 順序錯
    calls[kr]["prompt_sha256"] = ac[kr]["prompt_sha256"] = __import__("hashlib").sha256(calls[kr]["prompt"].encode()).hexdigest()
    rows = rows_of(S.score_arms(c, e, calls, ac))
    assert any("kept_line_missing" in n for n in rows[("arm3_obligations", "PW-006")]["notes"])
    assert any("none_line_outside_arm1_h1" in n for n in rows[("arm3_obligations", "PW-011")]["notes"])
    assert any("return_items" in n for n in rows[("arm2c", "PW-002")]["notes"])


def test_w9_fully_excluded_base_not_counted(data):
    c, e = data
    b16 = [cid for cid, x in e["cases"].items() if x["base_id"] == "B16" and x["variant"] in ("W2", "W3")]
    excl = {(sd, cid) for sd in (20261201, 20261202, 20261203) for cid in b16}
    res = S.score_batches(c, e, mixed_batches(data, ("oracle",) * 3), exclude=excl)
    cl = res["primary"]["clusters"]
    assert cl["n"] == 19 and cl["excluded_bases"] == ["B16"] and cl["n_excluded_bases"] == 1
    assert "B16" not in cl["per_base"] and cl["positive"] == 19
    # 只排除一部分：該群仍計入
    res = S.score_batches(c, e, mixed_batches(data, ("oracle",) * 3), exclude={(20261201, b16[0])})
    assert res["primary"]["clusters"]["n"] == 20 and res["primary"]["clusters"]["per_base"]["B16"] in (2, 3)


def test_c_cost_table(data):
    res = S.score_batches(*data, synth.run_batches(*data, "oracle"))
    t = res["cost"]["total"]
    for arm in S.ARMS:
        assert t[arm]["calls"] == 3 * (160 + 20) and t[arm]["returns"] == 60 and t[arm]["cases"] == 240
        assert t[arm]["per_case"]["calls"] == 2.25 and t[arm]["tokens_missing"] == 0
        assert t[arm]["prompt_tokens"] > 0 and t[arm]["wall_s"] == 1.5 * 540
    # W7：分母不扣排除的案
    c, e = data
    res2 = S.score_batches(c, e, synth.run_batches(c, e, "oracle"), exclude={(20261201, "PW-004")})
    assert res2["cost"]["total"]["arm2c"]["cases"] == 240 and res2["cost"]["per_seed"]["20261201"]["arm2c"]["cases"] == 80


# ---------------------------------------------------------------- 補充 01：容忍缺外層 evidence

@pytest.mark.parametrize("text,asked,status", [
    ('{"P-IDENTITY-BIB": {"line_no": 3}}', ["P-IDENTITY-BIB", "P-AGGREGATE-CLOSED"], "tolerated"),   # 不必涵蓋全部
    ('```json\n{"P-IDENTITY-BIB": {}}\n```', ["P-IDENTITY-BIB"], "tolerated"),                       # 先做寬鬆一層
    ('{"evidence": {"P-IDENTITY-BIB": {}}}', ["P-IDENTITY-BIB"], "ok"),                                # 有 evidence → 原規則
    ('{"evidence": 3}', ["P-IDENTITY-BIB"], "no_evidence_object"),
    ('{"evidence": {}, "P-IDENTITY-BIB": {}}', ["P-IDENTITY-BIB"], "ok"),
    ('{}', ["P-IDENTITY-BIB"], "no_evidence_object"),                                                  # 空物件
    ('{"P-IDENTITY-BIB": {}, "comment": "x"}', ["P-IDENTITY-BIB"], "no_evidence_object"),              # 混有無關鍵
    ('{"P-STATUS-AS-OF-CUTOFF": {}}', ["P-IDENTITY-BIB"], "no_evidence_object"),                       # 沒被問到
    ('{"P-IDENTITY-BIB": {}}', [], "no_evidence_object"),
    ('[{"P-IDENTITY-BIB": {}}]', ["P-IDENTITY-BIB"], "not_object"),
    ('{"P-IDENTITY-BIB": {}} {"x": 1}', ["P-IDENTITY-BIB"], "invalid_json"),
])
def test_addendum01_tolerant_parse(text, asked, status):
    assert S.parse_reply(text, tolerant=True, asked=asked)[1] == status
    # 預設（原規則）：沒有 evidence 就無法解析
    if status == "tolerated":
        assert S.parse_reply(text)[1] == "no_evidence_object"
        assert S.tolerant_only(text, asked)
    # 嚴格版同樣套用容忍選項（不做寬鬆一層）
    if text.startswith("```"):
        assert S.parse_reply(text, strict=True, tolerant=True, asked=asked)[1] == "invalid_json"


def test_addendum01_gate(gate):
    g, ge = gate
    nw = synth.run_gate(g, ge, "no_wrapper")
    orig = S.score_gate(g, ge, nw)
    assert orig["parse_rule"] == "original" and orig["unparseable"] == 72 and orig["eligible"] is False
    assert orig["tolerant_calls"]["n"] == 40
    assert orig["other_rule"]["rule"] == "tolerant" and orig["other_rule"]["combined_accuracy"] == 1.0
    tol = S.score_gate(g, ge, nw, tolerant=True)
    oracle = S.score_gate(g, ge, synth.run_gate(g, ge, "oracle"))
    keys = ("affects_rate", "does_not_affect_rate", "combined_accuracy", "cannot_tell", "unparseable",
            "questions_all_rulings_right", "eligible")
    assert {k: tol[k] for k in keys} == {k: oracle[k] for k in keys}
    assert tol["parse_rule"] == "tolerant" and tol["other_rule"]["rule"] == "original" and tol["other_rule"]["unparseable"] == 72
    # 混合：題號 %3＝2 的那一通多了無關鍵 → 容忍規則下仍無法解析
    mx = S.score_gate(g, ge, synth.run_gate(g, ge, "mixed_wrapper"), tolerant=True)
    bad_q = {q["question_id"] for i, q in enumerate(g["questions"], start=1) if i % 3 == 2}
    tol_q = {q["question_id"] for i, q in enumerate(g["questions"], start=1) if i % 3 == 1}
    assert {x["question_id"] for x in mx["rulings"] if x["unparseable"]} == bad_q
    assert set(mx["tolerant_calls"]["question_ids"]) == tol_q
    assert all(x["right"] for x in mx["rulings"] if x["question_id"] not in bad_q)


def test_addendum01_main_no_wrapper(data):
    c, e = data
    orig = S.score_batches(c, e, synth.run_batches(c, e, "no_wrapper"))
    for arm in S.ARMS:
        for v in ("W1", "W2", "W3"):
            assert {k: n for k, n in orig["combined"]["counts"][arm][v].items() if n} == {"unwarranted_hold": 60}
    assert orig["parse_rule"] == "original" and orig["other_rule"]["rule"] == "tolerant"
    assert len(orig["other_rule"]["excluded_units"]) == 240        # 每案都有被讀的容忍通
    tol = S.score_batches(c, e, synth.run_batches(c, e, "no_wrapper", tolerant=True), tolerant=True)
    oracle = S.score_batches(c, e, synth.run_batches(c, e, "oracle"))
    assert tol["combined"]["counts"] == oracle["combined"]["counts"]
    assert [r["outcome"] for r in tol["cases"]] == [r["outcome"] for r in oracle["cases"]]
    # 容忍通＝每一通被讀的回覆（arm1 的 H1 沒被讀、也不可能被容忍：asked 為空）
    n_read_calls = sum(1 for _, calls, ac in synth.run_batches(c, e, "no_wrapper", tolerant=True) for a in ac if a["asked"])
    assert tol["tolerant_calls"]["n"] == tol["tolerant_calls"]["n_read"] == n_read_calls


def test_addendum01_main_mixed_and_other_rule(data):
    c, e = data
    seeds = (20261201, 20261202, 20261203)
    res = S.score_batches(c, e, synth.run_batches(c, e, "mixed_wrapper", tolerant=True), tolerant=True)
    mode = {cid: synth.wrap_mode(cid) for cid in e["cases"]}
    for r in res["cases"]:
        if mode[r["case_id"]] == 2:                                   # 多了無關鍵：仍無法解析
            assert r["outcome"] == ("correct_provisional_hold" if r["variant"] == "W4" else "unwarranted_hold")
        else:
            assert r["correct"], (r["arm"], r["case_id"])
    tol_units = sorted([sd, cid] for sd in seeds for cid in e["cases"] if mode[cid] == 1)
    assert sorted(res["other_rule"]["excluded_units"]) == tol_units
    # 另一套（原規則）＝排除那些（種子, 案）後重算：剩下 %3＝0（全對）與 %3＝2（無法解析）的案
    other = res["other_rule"]["result"]
    kept0 = [cid for cid in e["cases"] if mode[cid] == 0 and e["cases"][cid]["variant"] in ("W2", "W3")]
    for arm in S.ARMS:
        assert other["w2_plus_w3_correct"][arm] == 3 * len(kept0)
        assert sum(sum(other["counts"][arm][v].values()) for v in S.VARIANTS) == 3 * sum(1 for m in mode.values() if m != 1)
    # 原規則為主分析時：容忍通在執行中無法解析；另一套（容忍）＝同樣的排除後重算
    res_o = S.score_batches(c, e, synth.run_batches(c, e, "mixed_wrapper"))
    assert sorted(res_o["other_rule"]["excluded_units"]) == tol_units
    assert res_o["tolerant_calls"]["n_read"] > 0
    assert {mode[t["case_id"]] for t in res_o["tolerant_calls"]["calls"]} == {1}
    # 原規則下那些案在執行中無法解析 → 走退回 → 暫緩；容忍通因此比容忍規則下多（退回那一通也漏外層）
    assert res_o["tolerant_calls"]["n"] > res["tolerant_calls"]["n"]


def test_addendum01_cli_parse_rule(data, tmp_path, gate):
    g, ge = gate
    gd = tmp_path / "gate"
    gd.mkdir()
    synth.write_jsonl(str(gd / "calls.jsonl"), synth.run_gate(g, ge, "no_wrapper"))
    (gd / "run_manifest.json").write_text(json.dumps({"sampling": {"seed": 20261201}}))
    out = tmp_path / "o.json"
    assert S.main(["--calls", str(gd / "calls.jsonl"), "--out", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["parse_rule"] == "original" and r["eligible"] is False and r["other_rule"]["eligible"] is True
    assert S.main(["--calls", str(gd / "calls.jsonl"), "--parse-rule", "tolerant", "--out", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["parse_rule"] == "tolerant" and r["eligible"] is True and r["tolerant_calls"]["n"] == 40

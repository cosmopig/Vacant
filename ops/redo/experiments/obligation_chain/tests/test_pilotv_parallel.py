"""run_model_parallel.py 必須和 run_model.py（一通接一通）在決定性回應下產生逐位元相同的 results／score，
呼叫的提示集合也相同；只是呼叫的時間順序不同。"""
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_pilotv_runner as t  # noqa: E402

PV = t.PV
sys.path.insert(0, str(PV))
import run_model  # noqa: E402
import run_model_parallel  # noqa: E402
import stubs  # noqa: E402


def stub_responder(name):
    fn = stubs.STUBS[name](t.CASES, t.EXPECTED)

    def respond(payload, count):
        text = fn(payload["messages"][0]["content"])
        n = len(payload["messages"][0]["content"].split())
        return 200, {"model": payload["model"],
                     "choices": [{"index": 0, "message": {"role": "assistant", "content": text}}],
                     "usage": {"prompt_tokens": n, "completion_tokens": len(text.split()), "total_tokens": n + len(text.split())}}
    return respond


def argv(server, out):
    return ["--base-url", t.base_url(server), "--model", "fake-model", "--out-dir", str(out),
            "--cases", str(PV / "cases.json"), "--expected", str(PV / "expected.json"), "--disable-thinking"]


@pytest.mark.parametrize("name", sorted(stubs.STUBS))
def test_parallel_matches_serial(tmp_path, name):
    with t.fake_endpoint(stub_responder(name)) as server:
        assert run_model.main(argv(server, tmp_path / "serial")) == 0
        assert run_model_parallel.main(argv(server, tmp_path / "par") + ["--workers", "4"]) == 0
    for f in ("results.json", "score.json", "paired_v2.json"):
        a = json.loads((tmp_path / "serial" / f).read_text())
        b = json.loads((tmp_path / "par" / f).read_text())
        assert a == b, f
    rows_a = t.read_jsonl(tmp_path / "serial" / "calls.jsonl")
    rows_b = t.read_jsonl(tmp_path / "par" / "calls.jsonl")
    assert Counter((r["arm"], r["case_id"], r["prompt_sha256"]) for r in rows_a) == \
        Counter((r["arm"], r["case_id"], r["prompt_sha256"]) for r in rows_b)
    assert sorted(r["global_order"] for r in rows_b) == list(range(1, len(rows_b) + 1))
    assert len({r["worker"] for r in rows_b}) > 1
    an_a = json.loads((tmp_path / "serial" / "analysis.json").read_text())
    an_b = json.loads((tmp_path / "par" / "analysis.json").read_text())
    for k in an_a:
        if k not in ("calls_and_tokens",):
            assert an_a[k] == an_b[k], k
    m = json.loads((tmp_path / "par" / "run_manifest.json").read_text())
    assert m["workers"] == 4

import contextlib
import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[1]
PV = KIT / "pilot_v"
sys.path.insert(0, str(PV))

import arms  # noqa: E402
import run_model  # noqa: E402
import stubs  # noqa: E402

CASES = json.loads((PV / "cases.json").read_text(encoding="utf-8"))
EXPECTED = json.loads((PV / "expected.json").read_text(encoding="utf-8"))


@contextlib.contextmanager
def fake_endpoint(respond):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _send(self, status, value):
            body = json.dumps(value).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/v1/models":
                self._send(404, {"error": "not found"})
                return
            self._send(200, {"object": "list", "data": [{"id": "fake-model", "object": "model"}]})

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                self._send(404, {"error": "not found"})
                return
            length = int(self.headers["Content-Length"])
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            self.server.posts.append(payload)
            status, value = respond(payload, len(self.server.posts))
            self._send(status, value)

    server = ThreadingHTTPServer(("localhost", 0), Handler)
    server.posts = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def base_url(server):
    return f"http://localhost:{server.server_port}/v1"


def subset_cases(*variants):
    chosen = []
    for variant in variants:
        chosen.append(next(cid for cid, key in EXPECTED["cases"].items() if key["variant"] == variant))
    rows = [c for c in CASES["cases"] if c["case_id"] in chosen]
    return {**CASES, "cases": rows}


def write_subset(tmp_path, *variants):
    path = tmp_path / "cases_subset.json"
    path.write_text(json.dumps(subset_cases(*variants), ensure_ascii=False), encoding="utf-8")
    return path


def oracle_responder(cases_doc):
    oracle = stubs.oracle(cases_doc, EXPECTED)

    def respond(payload, count):
        text = oracle(payload["messages"][0]["content"])
        prompt_tokens = len(payload["messages"][0]["content"].split())
        completion_tokens = len(text.split())
        return 200, {
            "id": "chatcmpl-fake",
            "object": "chat.completion",
            "model": payload["model"],
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }
    return respond


def run_once(server, out_dir, cases_path):
    argv = [
        "--base-url", base_url(server),
        "--model", "fake-model",
        "--out-dir", str(out_dir),
        "--cases", str(cases_path),
        "--expected", str(PV / "expected.json"),
        "--disable-thinking",
    ]
    assert run_model.main(argv) == 0


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_runner_archives_calls_results_scores_and_analysis(tmp_path):
    cases_path = write_subset(tmp_path, "V1", "V2", "V3")
    cases_doc = subset_cases("V1", "V2", "V3")
    with fake_endpoint(oracle_responder(cases_doc)) as server:
        run_once(server, tmp_path / "out", cases_path)
        assert len(server.posts) == 18

    out = tmp_path / "out"
    rows = read_jsonl(out / "calls.jsonl")
    assert len(rows) == 18
    required = {
        "call_seq", "arm", "case_id", "handoff", "prompt_sha256", "request_parameters",
        "response_json", "response_text", "usage", "wall_clock_seconds", "timestamp",
    }
    assert required <= set(rows[0])
    assert sorted({r["arm"] for r in rows}) == sorted(arms.ARMS)
    assert {r["handoff"] for r in rows} == {"H1", "H2"}
    first = rows[0]
    prompt = first["request_parameters"]["messages"][0]["content"]
    assert first["prompt_sha256"] == hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    assert len(first["request_parameters"]["messages"]) == 1
    assert first["request_parameters"]["messages"][0]["role"] == "user"
    assert first["request_parameters"]["temperature"] == 0.8
    assert first["request_parameters"]["top_p"] == 0.95
    assert first["request_parameters"]["top_k"] == 40
    assert first["request_parameters"]["min_p"] == 0.05
    assert first["request_parameters"]["repeat_penalty"] == 1.1
    assert first["request_parameters"]["seed"] == 20261201
    assert first["request_parameters"]["max_tokens"] == 8192
    assert first["request_parameters"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert "api_key" not in first["request_parameters"] and "authorization" not in first["request_parameters"]
    assert first["response_text"] == first["response_json"]["choices"][0]["message"]["content"]
    assert first["usage"]["total_tokens"] == first["usage"]["prompt_tokens"] + first["usage"]["completion_tokens"]
    assert first["wall_clock_seconds"] >= 0 and first["timestamp"] and first["transport_attempts"] == [{"attempt": 1, "ok": True}]

    results = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert set(results) == set(arms.ARMS)
    assert all(len(rows_) == 3 for rows_ in results.values())
    score_doc = json.loads((out / "score.json").read_text(encoding="utf-8"))
    assert score_doc["per_arm"]["arm3_obligations"]["model_calls"] == 6

    pair = json.loads((out / "paired_v2.json").read_text(encoding="utf-8"))
    assert pair["n_paired_bases"] == 1
    assert pair["both_correct"] == 1 and pair["only_arm3_correct"] == pair["only_arm2_correct"] == 0
    assert pair["mcnemar_exact_two_sided_p"] == 1.0
    assert pair["rows"][0]["base_id"] in {k["base_id"] for k in EXPECTED["cases"].values()}

    analysis = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    for arm in arms.ARMS:
        assert analysis["calls_and_tokens_by_arm"][arm]["model_calls"] == 6
        assert analysis["calls_and_tokens_by_arm"][arm]["endpoint_usage"]["usage_missing_calls"] == 0
        assert analysis["wrong_release_counts_by_arm"][arm] == 0
        assert analysis["v3_reasonable_hold_rates"][arm]["reasonable_hold_rate"] == 1.0
    v1_extra = analysis["v1_extra_rechecks_vs_arm1"]
    assert v1_extra["arm2_checklist_each_handoff"]["extra_items_vs_arm1"] == 4
    assert v1_extra["arm2_checklist_each_handoff"]["by_handoff"] == {
        "H1": {"extra_items": 4, "signed_item_difference": 4},
        "H2": {"extra_items": 0, "signed_item_difference": 0},
    }
    assert v1_extra["arm3_obligations"]["extra_items_vs_arm1"] == 4
    assert v1_extra["arm3_obligations"]["by_handoff"]["H2"]["signed_item_difference"] == -4
    assert analysis["counter_examples"]["driver_execution"] == "not_run_by_any_arm"
    assert analysis["counter_examples"]["arm2_checklist_each_handoff"]["ran"] is False
    assert analysis["counter_examples"]["arm3_obligations"]["ran"] is False
    assert analysis["counter_examples"]["engine_level_report"]["agree_with_key"] == 16

    manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["endpoint_reported_model_id"] == "fake-model"
    assert manifest["parameters"]["seed"] == 20261201
    assert manifest["input_sha256"]["cases.json"] == hashlib.sha256(cases_path.read_bytes()).hexdigest()
    assert manifest["input_sha256"]["expected.json"] == hashlib.sha256((PV / "expected.json").read_bytes()).hexdigest()
    assert manifest["input_sha256"]["arms.py"] == hashlib.sha256((PV / "arms.py").read_bytes()).hexdigest()
    assert manifest["input_sha256"]["score.py"] == hashlib.sha256((PV / "score.py").read_bytes()).hexdigest()
    assert manifest["call_status_counts"] == {"ok": 18, "infra_void": 0}


def test_runner_retries_transport_5xx_then_succeeds(tmp_path):
    cases_path = write_subset(tmp_path, "V1")
    cases_doc = subset_cases("V1")
    oracle = oracle_responder(cases_doc)

    def flaky(payload, count):
        if count == 1:
            return 500, {"error": "temporary"}
        return oracle(payload, count)

    with fake_endpoint(flaky) as server:
        run_once(server, tmp_path / "out", cases_path)
        assert len(server.posts) == 7

    first = read_jsonl(tmp_path / "out" / "calls.jsonl")[0]
    assert first["status"] == "ok"
    assert len(first["transport_attempts"]) == 2
    assert first["transport_attempts"][0]["ok"] is False
    assert first["transport_attempts"][0]["http_status"] == 500
    assert first["transport_attempts"][1] == {"attempt": 2, "ok": True}


def test_runner_marks_infra_void_and_continues_after_four_retries(tmp_path):
    cases_path = write_subset(tmp_path, "V1")

    def always_broken(payload, count):
        return 500, {"error": "down"}

    with fake_endpoint(always_broken) as server:
        run_once(server, tmp_path / "out", cases_path)
        assert len(server.posts) == 9 * 5

    rows = read_jsonl(tmp_path / "out" / "calls.jsonl")
    assert len(rows) == 9
    assert {row["status"] for row in rows} == {"infra_void"}
    assert all(len(row["transport_attempts"]) == 5 for row in rows)
    assert all(row["response_json"] is None and row["response_text"] == "" for row in rows)
    assert all(row["error"]["http_status"] == 500 for row in rows)
    results = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    assert set(results) == set(arms.ARMS)
    manifest = json.loads((tmp_path / "out" / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["call_status_counts"] == {"ok": 0, "infra_void": 9}


def test_exact_mcnemar_and_paired_v2_discordant_counts():
    assert run_model.exact_mcnemar_two_sided(0, 0) == 1.0
    assert run_model.exact_mcnemar_two_sided(5, 0) == pytest.approx(0.0625)
    assert run_model.exact_mcnemar_two_sided(2, 0) == pytest.approx(0.5)
    expected = {"cases": {}}
    for i in range(1, 4):
        expected["cases"][f"C{i}"] = {"variant": "V2", "base_id": f"B{i}", "expected_value": 5}
    results = {
        "arm3_obligations": [
            {"case_id": "C1", "status": "certified", "value": 5},
            {"case_id": "C2", "status": "certified", "value": 5},
            {"case_id": "C3", "status": "certified", "value": 5},
        ],
        "arm2_checklist_each_handoff": [
            {"case_id": "C1", "status": "certified", "value": 5},
            {"case_id": "C2", "status": "certified", "value": 6},
            {"case_id": "C3", "status": "held", "value": None},
        ],
    }
    pair = run_model.paired_v2(results, expected)
    assert pair["both_correct"] == 1
    assert pair["only_arm3_correct"] == 2
    assert pair["only_arm2_correct"] == 0
    assert pair["both_wrong"] == 0
    assert pair["mcnemar_exact_two_sided_p"] == pytest.approx(0.5)
    assert [r["base_id"] for r in pair["rows"]] == ["B1", "B2", "B3"]

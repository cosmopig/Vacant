import contextlib
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import run_gate1

KIT = Path(__file__).resolve().parents[1]
EXPECTED = json.loads((KIT / "gate1" / "expected.json").read_text(encoding="utf-8"))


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


def packet_from_prompt(prompt):
    return json.loads(prompt.split("\nPacket:\n", 1)[1])


def correct_completion(payload, count=None):
    packet = packet_from_prompt(payload["messages"][0]["content"])
    cid = packet["case_id"]
    answer = json.dumps(EXPECTED["cases"][cid]["expected"], ensure_ascii=False, separators=(",", ":"))
    return 200, {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "model": payload["model"],
        "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
    }


def run_once(server, out_dir, label="test"):
    argv = [
        "--base-url", base_url(server),
        "--model", "fake-model",
        "--out-dir", str(out_dir),
        "--seed", "20261201",
        "--disable-thinking",
        "--label", label,
    ]
    assert run_gate1.main(argv) == 0


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_runner_archives_requests_responses_manifest_and_score(tmp_path):
    with fake_endpoint(correct_completion) as server:
        run_once(server, tmp_path, label="archive-test")
        assert len(server.posts) == 60

    raws = sorted((tmp_path / "raw").glob("G1-*.json"))
    assert len(raws) == 60
    row = json.loads((tmp_path / "raw" / "G1-001.json").read_text(encoding="utf-8"))
    assert row["case_id"] == "G1-001" and row["label"] == "archive-test" and row["status"] == "ok"
    req = row["request_parameters"]
    assert req["model"] == "fake-model" and req["seed"] == 20261201 and req["max_tokens"] == 8192
    assert req["temperature"] == 0.8 and req["top_p"] == 0.95 and req["top_k"] == 40
    assert req["min_p"] == 0.05 and req["repeat_penalty"] == 1.1
    assert req["chat_template_kwargs"] == {"enable_thinking": False}
    assert len(req["messages"]) == 1 and req["messages"][0]["role"] == "user"
    assert "{packet}" not in req["messages"][0]["content"] and '"case_id": "G1-001"' in req["messages"][0]["content"]
    assert row["response_json"]["model"] == "fake-model"
    assert row["response_text"] == row["response_json"]["choices"][0]["message"]["content"]
    assert row["token_usage"] == {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}
    assert row["wall_clock_seconds"] >= 0 and row["started_at"] and row["finished_at"]
    assert row["transport_attempts"] == [{"attempt": 1, "ok": True}]
    assert row["error"] is None

    manifest = json.loads((tmp_path / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["endpoint_reported_model_id"] == "fake-model"
    assert manifest["parameters"]["seed"] == 20261201 and manifest["parameters"]["disable_thinking"] is True
    gate1 = KIT / "gate1"
    assert manifest["input_sha256"]["cases.json"] == sha256(gate1 / "cases.json")
    assert manifest["input_sha256"]["prompt.txt"] == sha256(gate1 / "prompt.txt")
    assert manifest["input_sha256"]["score.py"] == sha256(gate1 / "score.py")
    assert manifest["case_status_counts"] == {"ok": 60, "infra_void": 0}

    lines = (tmp_path / "outputs.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 60 and json.loads(lines[0])["case_id"] == "G1-001"
    scored = json.loads((tmp_path / "score.json").read_text(encoding="utf-8"))
    assert scored["valid_json_rate"] == 1.0 and scored["exact_accuracy"] == 1.0
    assert scored["false_discharge_rate"] == 0.0 and scored["dropped_obligation_rate"] == 0.0
    assert set(scored["by_case_type"]) == {
        "evidence_match", "evidence_mismatch", "not_due", "due_passed", "discharged_upstream"}
    assert scored["by_case_variant"]["evidence_mismatch/wrong_rider"]["n_cases"] == 6
    assert scored["by_case_variant"]["evidence_mismatch/wrong_version"]["n_cases"] == 6


def test_runner_retries_transport_5xx_then_succeeds(tmp_path):
    def flaky(payload, count):
        if count == 1:
            return 500, {"error": "temporary"}
        return correct_completion(payload)

    with fake_endpoint(flaky) as server:
        run_once(server, tmp_path, label="retry-test")
        assert len(server.posts) == 61

    first = json.loads((tmp_path / "raw" / "G1-001.json").read_text(encoding="utf-8"))
    assert first["status"] == "ok"
    assert len(first["transport_attempts"]) == 2
    assert first["transport_attempts"][0]["ok"] is False
    assert first["transport_attempts"][0]["http_status"] == 500
    assert first["transport_attempts"][1] == {"attempt": 2, "ok": True}
    second = json.loads((tmp_path / "raw" / "G1-002.json").read_text(encoding="utf-8"))
    assert second["transport_attempts"] == [{"attempt": 1, "ok": True}]
    scored = json.loads((tmp_path / "score.json").read_text(encoding="utf-8"))
    assert scored["exact_accuracy"] == 1.0


def test_runner_marks_infra_void_after_four_retries(tmp_path):
    def always_broken(payload, count):
        return 500, {"error": "down"}

    with fake_endpoint(always_broken) as server:
        run_once(server, tmp_path, label="void-test")
        assert len(server.posts) == 60 * 5

    rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((tmp_path / "raw").glob("G1-*.json"))]
    assert len(rows) == 60
    assert {row["status"] for row in rows} == {"infra_void"}
    assert all(len(row["transport_attempts"]) == 5 for row in rows)
    assert all(row["response_json"] is None and row["response_text"] == "" for row in rows)
    assert all(row["error"]["http_status"] == 500 for row in rows)

    outputs = [json.loads(line) for line in (tmp_path / "outputs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(outputs) == 60 and {row["raw"] for row in outputs} == {""}
    manifest = json.loads((tmp_path / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["case_status_counts"] == {"ok": 0, "infra_void": 60}
    scored = json.loads((tmp_path / "score.json").read_text(encoding="utf-8"))
    assert scored["valid_json_rate"] == 0.0
    assert scored["dropped_obligation_rate"] == 1.0
    assert scored["exact_accuracy"] == 0.0


def test_repeat_penalty_wire_key_selection():
    base = ["--base-url", "http://endpoint", "--model", "m", "--out-dir", "out"]
    args = run_gate1.parse_args(base)
    payload = run_gate1.build_payload(args, "prompt")
    assert payload["repeat_penalty"] == 1.1 and "repetition_penalty" not in payload
    args = run_gate1.parse_args(base + ["--repeat-penalty-key", "repetition_penalty"])
    payload = run_gate1.build_payload(args, "prompt")
    assert payload["repetition_penalty"] == 1.1 and "repeat_penalty" not in payload

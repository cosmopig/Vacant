"""pilot W real-endpoint executor, probe and measure, against a local fake OpenAI endpoint only."""
from __future__ import annotations

import http.server
import json
import os
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PW = os.path.join(os.path.dirname(HERE), "pilot_w")
for p in (PW, os.path.join(PW, "gate_ability"), os.path.dirname(PW)):
    if p not in sys.path:
        sys.path.insert(0, p)

import measure_max_gen  # noqa: E402
import probe_params  # noqa: E402
import pw_arms  # noqa: E402
import pw_run_model  # noqa: E402
import pw_stubs  # noqa: E402
import run_gate  # noqa: E402

SAMPLING = {"temperature": 0.0, "top_p": 0.9, "top_k": 20, "min_p": 0.05, "repeat_penalty": 1.1, "seed": 7, "max_tokens": 512,
            "disable_thinking": True}
CLI = ["--model", "fake-model", "--temperature", "0", "--top-p", "0.9", "--top-k", "20", "--min-p", "0.05",
       "--repeat-penalty", "1.1", "--seed", "7", "--max-tokens", "512", "--disable-thinking"]


def _load(name):
    with open(os.path.join(PW, name), encoding="utf-8") as fh:
        return json.load(fh)


class Fake:
    """Programmable fake: fail(n, status) fails the next n chat calls; reject is a key refused with 400;
    delay_s sleeps before answering; answer(prompt, body) -> (text, finish_reason)."""

    def __init__(self):
        self.bodies, self.fail_n, self.fail_status, self.reject, self.delay_s = [], 0, 503, None, 0.0
        self.answer = lambda prompt, body: ("ok " + str(body.get("temperature")), "stop")
        self.models = ["fake-model"]
        self.raw = None
        self.cap = True
        self.error_body = None


@pytest.fixture
def fake():
    st = Fake()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            raw = json.dumps(obj).encode()
            try:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if self.path == "/v1/redirect":
                self.send_response(307)
                self.send_header("Location", "http://127.0.0.2:9/elsewhere")
                self.end_headers()
            elif self.path == "/v1/models":
                self._send(200, {"object": "list", "data": [{"id": m} for m in st.models]})
            else:
                self._send(404, {"error": "no"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            st.bodies.append({"body": body, "auth": self.headers.get("Authorization")})
            if st.delay_s:
                time.sleep(st.delay_s)
            if st.fail_n:
                st.fail_n -= 1
                return self._send(st.fail_status, {"error": "busy"})
            if st.reject and st.reject in body:
                return self._send(st.fail_status if st.error_body else 400, st.error_body or {
                    "error": {"message": f"Unrecognized request argument supplied: {st.reject}"}})
            if st.raw is not None:
                return self._send(200, st.raw)
            prompt = body["messages"][0]["content"]
            text, fin = st.answer(prompt, body)
            n = min(len(text.split()), body["max_tokens"]) if st.cap else len(text.split())
            self._send(200, {"id": "x", "object": "chat.completion", "model": body["model"],
                             "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                          "finish_reason": fin}],
                             "usage": {"prompt_tokens": len(prompt.split()), "completion_tokens": n,
                                       "total_tokens": len(prompt.split()) + n}})

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    st.url = f"http://127.0.0.1:{srv.server_address[1]}"
    yield st
    srv.shutdown()
    srv.server_close()


def client(fake, tmp_path, timeout_s=5.0, **kw):
    return pw_run_model.Client(fake.url, "fake-model", {**SAMPLING, **kw}, str(tmp_path / "calls.jsonl"),
                               timeout_s, sleep=lambda s: None)


def records(tmp_path, name="calls.jsonl"):
    return [json.loads(x) for x in (tmp_path / name).read_text().splitlines()]


def test_every_request_states_every_sampling_key(fake, tmp_path):
    c = client(fake, tmp_path)
    for i in range(3):
        assert c.call("hello", {"arm": "a", "case_id": f"c{i}", "handoff": "h", "call": "handoff"})[0] == "ok 0.0"
    for b in fake.bodies:
        body = b["body"]
        for k in pw_run_model.SAMPLING:
            assert body[k] == SAMPLING[k], k
        assert body["repeat_penalty"] == 1.1
        assert body["chat_template_kwargs"] == {"enable_thinking": False}
        assert body["reasoning_effort"] == "none"  # revision 4: what LM Studio honours
        assert body["model"] == "fake-model" and body["messages"][0]["content"] == "hello"
    r = records(tmp_path)
    assert [x["call_index"] for x in r] == [1, 2, 3]
    for x in r:
        assert x["status"] == "ok" and x["finish_reason"] == "stop" and x["usage"]["completion_tokens"] == 2
        assert x["request"]["top_k"] == 20 and "messages" not in x["request"]
        assert x["response"]["choices"][0]["message"]["content"] == x["text"] == "ok 0.0"
        assert x["prompt_sha256"] == pw_run_model.hashlib.sha256(b"hello").hexdigest()
        assert x["started_at"] <= x["ended_at"] and x["wall_s"] >= 0
        assert x["attempts"] == [{"attempt": 1, "http_status": 200, "error": None, "wall_s": x["attempts"][0]["wall_s"]}]
    assert client(fake, tmp_path, disable_thinking=False).params()["chat_template_kwargs"] == {"enable_thinking": True}
    assert "reasoning_effort" not in client(fake, tmp_path, disable_thinking=False).params()
    with pytest.raises(ValueError):
        client(fake, tmp_path, top_k=None)


def test_api_key_is_sent_but_never_logged(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("PW_FAKE_KEY", "sk-test-not-a-real-key")
    c = pw_run_model.Client(fake.url + "/v1", "fake-model", SAMPLING, str(tmp_path / "calls.jsonl"), 5.0,
                            "PW_FAKE_KEY")
    c.call("hi", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert fake.bodies[0]["auth"] == "Bearer sk-test-not-a-real-key"
    assert "sk-test" not in (tmp_path / "calls.jsonl").read_text()


def test_rejected_key_is_marked_and_resent_once_without_it(fake, tmp_path):
    fake.reject = "top_k"
    text, rec = client(fake, tmp_path).call("hi", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert text == "ok 0.0" and rec["status"] == "ok"
    assert len(fake.bodies) == 2 and "top_k" in fake.bodies[0]["body"] and "top_k" not in fake.bodies[1]["body"]
    other = {k: v for k, v in fake.bodies[0]["body"].items() if k != "top_k"}
    assert fake.bodies[1]["body"] == other
    r = records(tmp_path)[0]
    assert r["rejected_keys"] == ["top_k"] and r["rejections"][0]["http_status"] == 400
    assert "top_k" in r["request"] and "top_k" not in r["request_resent"]
    assert [a["http_status"] for a in r["attempts"]] == [400, 200]


def test_other_http_errors_are_not_retried_and_void(fake, tmp_path):
    fake.fail_n, fake.fail_status = 1, 401
    text, rec = client(fake, tmp_path).call("hi", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert text == "" and rec["status"] == "infra_void" and rec["error"] == "http_401" and len(fake.bodies) == 1


def test_transport_retries_then_ok(fake, tmp_path):
    fake.fail_n = 2
    text, rec = client(fake, tmp_path).call("hi", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert text == "ok 0.0" and rec["status"] == "ok"
    assert [a["http_status"] for a in rec["attempts"]] == [503, 503, 200]


def test_transport_failure_after_four_retries_is_infra_void_and_batch_goes_on(fake, tmp_path):
    fake.fail_n = 5
    c = client(fake, tmp_path)
    text, rec = c.call("one", {"arm": "a", "case_id": "c1", "handoff": "h", "call": "handoff"})
    assert text == "" and rec["status"] == "infra_void" and rec["error"] == "http_503"
    assert [a["http_status"] for a in rec["attempts"]] == [503] * 5
    text2, rec2 = c.call("two", {"arm": "a", "case_id": "c2", "handoff": "h", "call": "handoff"})
    assert text2 == "ok 0.0" and rec2["status"] == "ok"
    assert [x["status"] for x in records(tmp_path)] == ["infra_void", "ok"]


def test_connection_refused_is_recorded_as_error_class(tmp_path):
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    c = pw_run_model.Client(f"http://127.0.0.1:{port}", "m", SAMPLING, str(tmp_path / "calls.jsonl"), 2.0,
                            sleep=lambda s: None)
    text, rec = c.call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert text == "" and rec["status"] == "infra_void" and len(rec["attempts"]) == 5
    assert all(a["http_status"] is None and a["error"] for a in rec["attempts"])


def test_timeout_is_recorded(fake, tmp_path):
    fake.delay_s = 0.6
    text, rec = client(fake, tmp_path, timeout_s=0.2).call("x", {"arm": "a", "case_id": "c", "handoff": "h",
                                                                 "call": "handoff"})
    assert text == "" and rec["status"] == "infra_void" and rec["error"] == "timeout"
    assert [a["error"] for a in rec["attempts"]] == ["timeout"] * 5
    assert records(tmp_path)[0]["error"] == "timeout"


def test_finish_reason_length_and_completion_tokens_are_written(fake, tmp_path):
    fake.answer = lambda p, b: (" ".join(["w"] * b["max_tokens"]), "length")
    client(fake, tmp_path, max_tokens=16).call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    r = records(tmp_path)[0]
    assert r["finish_reason"] == "length" and r["usage"]["completion_tokens"] == 16


def _oracle_answer():
    gate_exp = run_gate.load("expected.json")
    gate = run_gate.make_stub("oracle", gate_exp)
    main = pw_stubs.make("oracle", _load("expected.json"))
    return lambda prompt, body: ((gate if "\nQuestion: GA-" in prompt else main)(prompt), "stop")


def test_gate_runs_through_the_executor_and_writes_score(fake, tmp_path):
    fake.answer = _oracle_answer()
    out = tmp_path / "gate"
    pw_run_model.main(["--target", "gate", "--base-url", fake.url, "--out-dir", str(out), "--timeout-s", "5",
                       "--parallel", "1", "--context-length", "8192", *CLI])
    sc = json.loads((out / "score.json").read_text())
    assert sc["eligible"] is True and sc["combined_accuracy"] == 1
    calls = records(out)
    assert len(calls) == 40 and len(fake.bodies) == 40
    assert {c["case_id"] for c in calls} == set(run_gate.load("expected.json")["questions"])
    assert {c["arm"] for c in calls} == {"gate_ability"} and {c["call"] for c in calls} == {"gate"}
    man = json.loads((out / "run_manifest.json").read_text())
    assert man["endpoint_model_ids"] == ["fake-model"] and man["calls"] == 40
    assert man["manual"] == {"lmstudio_version": None, "engine_version": None, "context_length": 8192, "parallel": 1}
    assert set(man["files_sha256"]) == {"cases.json", "expected.json", "prompt.txt"}
    assert man["request_template"]["repeat_penalty"] == 1.1 and man["started_at"] <= man["ended_at"]


def test_four_arms_run_through_the_executor_and_write_score(fake, tmp_path):
    fake.answer = _oracle_answer()
    out = tmp_path / "arms"
    pw_run_model.main(["--target", "arms", "--base-url", fake.url, "--out-dir", str(out), "--timeout-s", "5", *CLI])
    sc = json.loads((out / "score.json").read_text())
    assert set(sc["primary"]) == set(pw_arms.ARMS)
    for arm in pw_arms.ARMS:
        assert sc["primary"][arm]["correct"]["W2"] + sc["primary"][arm]["correct"]["W3"] == 40
    calls = records(out)
    assert len(calls) == len(fake.bodies) and {c["arm"] for c in calls} == set(pw_arms.ARMS)
    assert all(c["status"] == "ok" and c["case_id"] for c in calls)
    assert {c["call"] for c in calls} <= {"handoff", "return"}
    man = json.loads((out / "run_manifest.json").read_text())
    assert {"cases.json", "expected.json", "policy_w.yaml", "prompts/handoff.txt", "prompts/return.txt"} == set(
        man["files_sha256"])
    # revision 4 (U3 and per-case output): prompt text, asked checks, citable events, one line per arm x case
    import hashlib
    assert all(hashlib.sha256(c["prompt"].encode("utf-8")).hexdigest() == c["prompt_sha256"] for c in calls)
    ac = [json.loads(x) for x in (out / "arm_calls.jsonl").read_text().splitlines()]
    assert [(a["arm"], a["case_id"], a["call"], a["prompt_sha256"]) for a in ac] == [
        (c["arm"], c["case_id"], c["call"], c["prompt_sha256"]) for c in calls]
    assert all(set(a) == {"arm", "case_id", "handoff", "call", "prompt_sha256", "asked", "valid_events"} for a in ac)
    assert any(a["asked"] == [] for a in ac if a["arm"] == "arm1_final_only")
    co = [json.loads(x) for x in (out / "cases_out.jsonl").read_text().splitlines()]
    assert len(co) == 4 * 80 and {o["outcome"] for o in co} <= {"correct_certified", "correct_provisional_hold"}
    assert all(o["seed"] == 7 for o in co)
    assert all(set(o) == {"arm", "case_id", "variant", "seed", "status", "value", "outcome", "returned", "undischarged",
                          "rulings"} for o in co)


def test_probe_structure_on_fake_endpoint(fake, tmp_path):
    def answer(prompt, body):
        if body["max_tokens"] == 16:
            return " ".join(["w"] * 16), "length"
        return f"t={body['temperature']} k={body['top_k']} s={body['seed']}", "stop"
    fake.answer = answer
    probe_params.main(["--base-url", fake.url, "--out-dir", str(tmp_path), "--timeout-s", "5", *CLI])
    rep = json.loads((tmp_path / "params_probe.json").read_text())
    ch = rep["checks"]
    want = {"same_seed_same_text", "temperature_0_vs_1_2", "top_k_1_vs_40", "max_tokens_16", "thinking_disabled",
            "model_id"}
    assert want <= set(ch)
    for k in want:
        assert ch[k]["result"] in ("生效", "未生效", "無法確認")
    assert all(ch[k]["result"] == "生效" for k in want)
    assert ch["max_tokens_16"]["finish_reason"] == "length" and ch["model_id"]["endpoint_model_ids"] == ["fake-model"]
    assert len(records(tmp_path, "probe_calls.jsonl")) == 8


def test_probe_reports_not_honoured_and_unsure(fake, tmp_path):
    fake.answer = lambda p, b: ("<think>hm</think> same text", "stop")
    fake.models = ["other"]
    probe_params.main(["--base-url", fake.url, "--out-dir", str(tmp_path), "--timeout-s", "5", *CLI])
    ch = json.loads((tmp_path / "params_probe.json").read_text())["checks"]
    assert ch["temperature_0_vs_1_2"]["result"] == ch["top_k_1_vs_40"]["result"] == "未生效"
    assert ch["thinking_disabled"]["result"] == "未生效" and "<think>" in ch["thinking_disabled"]["markers_found"]
    assert ch["model_id"]["result"] == "未生效"
    assert ch["max_tokens_16"]["result"] == "無法確認"


def test_measure_structure_on_fake_endpoint(fake, tmp_path):
    fake.delay_s = 0.05
    fake.answer = lambda p, b: (" ".join(["w"] * 300), "stop")
    measure_max_gen.main(["--base-url", fake.url, "--out-dir", str(tmp_path), "--timeout-s", "5", "--repeats", "2",
                          *[x for x in CLI if x not in ("--max-tokens", "512")]])
    rep = json.loads((tmp_path / "max_gen.json").read_text())
    assert fake.bodies[0]["body"]["max_tokens"] == 8192 and len(rep["calls"]) == 2
    assert rep["longest_wall_s"] >= 0.05 and rep["recommended_timeout_s"] == -(-rep["longest_wall_s"] * 2 // 1)
    assert isinstance(rep["recommended_timeout_s"], int) and rep["tok_per_s_at_longest"] > 0
    assert rep["calls"][0]["completion_tokens"] == 300 and rep["endpoint_model_ids"] == ["fake-model"]


def test_redirects_are_not_followed(fake, tmp_path):
    c = client(fake, tmp_path)
    st, _, err = c._http("GET", "/v1/redirect")
    assert st == 307 and err is None


@pytest.mark.parametrize("raw", [[], {"choices": []}, {"choices": [{"message": {"content": None}}]}, {"x": 1}])
def test_200_without_a_text_completion_is_infra_void(fake, tmp_path, raw):
    fake.raw = raw
    text, rec = client(fake, tmp_path).call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert text == "" and rec["status"] == "infra_void" and rec["error"] == "invalid_response"
    assert rec["finish_reason"] is None and rec["usage"] is None


def test_every_5xx_is_retried(fake, tmp_path):
    fake.fail_n, fake.fail_status = 1, 507
    text, rec = client(fake, tmp_path).call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert text == "ok 0.0" and [a["http_status"] for a in rec["attempts"]] == [507, 200]


def test_422_that_echoes_the_request_names_the_rejected_key_by_loc(fake, tmp_path):
    fake.reject, fake.fail_status = "top_k", 422
    fake.error_body = {"detail": [{"loc": ["body", "top_k"], "msg": "extra fields not permitted",
                                   "input": {"top_k": 20, "chat_template_kwargs": {"enable_thinking": False}}}]}
    text, rec = client(fake, tmp_path).call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert rec["rejected_keys"] == ["top_k"] and text == "ok 0.0"
    assert "chat_template_kwargs" in fake.bodies[1]["body"]


def test_400_that_names_the_key_only_in_error_param_is_resent(fake, tmp_path):
    fake.reject, fake.fail_status = "top_k", 400
    fake.error_body = {"error": {"message": "Unrecognized request argument supplied", "param": "top_k",
                                 "type": "invalid_request_error"}}
    text, rec = client(fake, tmp_path).call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert rec["rejected_keys"] == ["top_k"] and text == "ok 0.0" and "top_k" not in fake.bodies[1]["body"]


def test_error_param_with_a_message_naming_another_key_is_not_guessed(fake, tmp_path):
    fake.reject, fake.fail_status = "top_k", 400
    fake.error_body = {"error": {"message": "top_k cannot be used together with seed", "param": "top_k"}}
    text, rec = client(fake, tmp_path).call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert rec["rejected_keys"] == [] and rec["status"] == "infra_void" and len(fake.bodies) == 1


def test_ambiguous_rejection_is_not_guessed(fake, tmp_path):
    fake.reject, fake.fail_status = "top_k", 400
    fake.error_body = {"error": {"message": "top_k and seed are not supported together"}}
    text, rec = client(fake, tmp_path).call("x", {"arm": "a", "case_id": "c", "handoff": "h", "call": "handoff"})
    assert rec["rejected_keys"] == [] and rec["status"] == "infra_void" and len(fake.bodies) == 1


def test_out_dir_with_a_call_log_is_refused(fake, tmp_path):
    (tmp_path / "calls.jsonl").write_text("{}\n")
    with pytest.raises(FileExistsError):
        pw_run_model.main(["--target", "gate", "--base-url", fake.url, "--out-dir", str(tmp_path), "--timeout-s", "5",
                           *CLI])
    (tmp_path / "probe_calls.jsonl").write_text("{}\n")
    with pytest.raises(FileExistsError):
        probe_params.main(["--base-url", fake.url, "--out-dir", str(tmp_path), "--timeout-s", "5", *CLI])


def test_probe_counts_a_rejected_key_as_not_honoured(fake, tmp_path):
    fake.reject = "seed"
    probe_params.main(["--base-url", fake.url, "--out-dir", str(tmp_path), "--timeout-s", "5", *CLI])
    ch = json.loads((tmp_path / "params_probe.json").read_text())["checks"]
    assert ch["same_seed_same_text"]["result"] == "未生效" and ch["same_seed_same_text"]["rejected_keys"] == ["seed"]
    assert "seed" in ch["rejected_keys"]


def test_probe_length_stop_beyond_16_tokens_is_not_honoured(fake, tmp_path):
    fake.answer = lambda p, b: (" ".join(["w"] * 40), "length")
    fake.cap = False
    probe_params.main(["--base-url", fake.url, "--out-dir", str(tmp_path), "--timeout-s", "5",
                       *[x if x != "512" else "64" for x in CLI]])
    ch = json.loads((tmp_path / "params_probe.json").read_text())["checks"]
    assert ch["max_tokens_16"]["result"] == "未生效"

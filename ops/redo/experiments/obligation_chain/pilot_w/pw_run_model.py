"""Real-endpoint executor for pilot W: an OpenAI-compatible /v1/chat/completions client that
supplies call_model(prompt) -> str to pw_arms and to gate_ability/run_gate.py (one shared client).

Not run in this repository: tests use a local fake endpoint only.

Rules (fixed before any run):
  - one call after another, never in parallel;
  - every request states every sampling key: temperature, top_p, top_k, min_p, repeat_penalty, seed,
    max_tokens, and chat_template_kwargs {"enable_thinking": not --disable-thinking};
  - if the endpoint rejects a key (HTTP 400/422 whose body names a sent key), that is logged and
    the request is sent once more with the same remaining parameters; nothing else is dropped;
  - transport errors (connection errors, timeouts, broken bodies, HTTP 408/429/5xx) are retried at
    most 4 times; after that, or on any other HTTP error (redirects included: they are not
    followed), or on a 200 without a text completion, the call is recorded as infra_void and
    returns ""; the batch goes on;
  - every call is appended to calls.jsonl with the prompt sha256, the request parameters (no key),
    the full response JSON and text, usage, finish_reason, wall clock, start/end timestamps and
    every attempt.

Usage (from ops/redo/experiments/obligation_chain/):
  python pilot_w/pw_run_model.py --target gate|arms --base-url URL --model ID --out-dir DIR
         --timeout-s S --temperature T --top-p P --top-k K --min-p M --repeat-penalty R --seed N
         --max-tokens M [--disable-thinking] [--api-key-env NAME] [--arms ...]
         [--lmstudio-version V --engine-version V --context-length N --parallel N]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "gate_ability"))

SAMPLING = ("temperature", "top_p", "top_k", "min_p", "repeat_penalty", "seed", "max_tokens")
MAX_RETRIES = 4
RETRY_STATUS = {408, 429}  # and every 5xx
CASE = re.compile(r"^(?:Case|Question): (\S+)$", re.M)
HANDOFF = re.compile(r"^Handoff: (?:return after )?(\S+) at ", re.M)
MANUAL = ("lmstudio_version", "engine_version", "context_length", "parallel")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an HTTP error here: following it could carry the bearer key to another origin."""

    def redirect_request(self, *a, **kw):
        return None


def _err_class(e: BaseException) -> str:
    return "timeout" if isinstance(e, (TimeoutError, socket.timeout)) else type(e).__name__


def retryable(status: int | None) -> bool:
    return status is not None and (status in RETRY_STATUS or 500 <= status < 600)


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class Client:
    """Sequential chat-completions client. sampling = {temperature, top_p, top_k, repeat_penalty,
    seed, max_tokens, disable_thinking}; all are required."""

    def __init__(self, base_url: str, model: str, sampling: dict, log_path: str, timeout_s: float,
                 api_key_env: str | None = None, sleep=time.sleep, backoff_s: float = 2.0):
        missing = [k for k in SAMPLING + ("disable_thinking",) if sampling.get(k) is None]
        if missing:
            raise ValueError(f"sampling parameters must all be given: {missing}")
        self.base = base_url.rstrip("/")
        if self.base.endswith("/v1"):
            self.base = self.base[:-3]
        self.model, self.sampling, self.log_path, self.timeout_s = model, dict(sampling), log_path, timeout_s
        self.api_key = os.environ.get(api_key_env) if api_key_env else None
        self.sleep, self.backoff_s = sleep, backoff_s
        self.n = 0
        self._opener = urllib.request.build_opener(_NoRedirect)
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)

    # -- HTTP -------------------------------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _http(self, method: str, path: str, body: dict | None = None) -> tuple[int | None, bytes, str | None]:
        """(HTTP status or None, body bytes, transport error class or None)."""
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=self._headers())
        try:
            with self._opener.open(req, timeout=self.timeout_s) as r:
                return r.status, r.read(), None
        except urllib.error.HTTPError as e:
            try:
                return e.code, e.read(), None
            except (OSError, http.client.HTTPException) as e2:
                return e.code, b"", _err_class(e2)
        except urllib.error.URLError as e:
            return None, b"", _err_class(e.reason) if isinstance(e.reason, BaseException) else "URLError"
        except (OSError, http.client.HTTPException) as e:
            return None, b"", _err_class(e)

    def model_ids(self) -> list[str] | None:
        st, raw, _ = self._http("GET", "/v1/models")
        if st != 200:
            return None
        try:
            return [m.get("id") for m in json.loads(raw).get("data", [])]
        except (ValueError, AttributeError):
            return None

    # -- one call ---------------------------------------------------------------------------
    def params(self, overrides: dict | None = None) -> dict:
        s = {**self.sampling, **(overrides or {})}
        p = {"model": self.model, "stream": False}
        p.update({k: s[k] for k in SAMPLING})
        p["chat_template_kwargs"] = {"enable_thinking": not s["disable_thinking"]}
        if s["disable_thinking"]:
            # revision 4: LM Studio ignores chat_template_kwargs for Qwen3.5 and honours reasoning_effort "none"
            # (measured on 1003, 2026-12-02: reasoning_content 838 chars -> 0); both keys are sent.
            p["reasoning_effort"] = "none"
        return p

    def _rejected_key(self, status: int | None, raw: bytes, sent: dict) -> str | None:
        if status not in (400, 422):
            return None
        """The one sent sampling key the error is about, or None when that is not unambiguous. Only the
        error's own fields are read (pydantic-style "loc", OpenAI-style "param", and message strings), never an
        echoed request."""
        cand = [k for k in sent if k not in ("model", "messages", "stream")]
        texts, locs, params = [], set(), set()

        def walk(o):
            if isinstance(o, dict):
                if isinstance(o.get("loc"), list):
                    locs.update(x for x in o["loc"] if x in cand)
                if o.get("param") in cand:  # OpenAI-style error.param; the message may name others
                    params.add(o["param"])
                texts.extend(o[k] for k in ("message", "msg", "error", "detail") if isinstance(o.get(k), str))
                for v in o.values():
                    if isinstance(v, list) or (isinstance(v, dict) and v is not o.get("input")):
                        walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)

        try:
            walk(json.loads(raw))
        except ValueError:
            texts.append(raw.decode("utf-8", "replace"))
        found = locs or params | {k for k in cand for t in texts if re.search(rf"\b{re.escape(k)}\b", t)}
        return found.pop() if len(found) == 1 else None

    def _send(self, body: dict, attempts: list[dict]) -> tuple[int | None, bytes, str | None]:
        for i in range(MAX_RETRIES + 1):
            t0 = time.monotonic()
            st, raw, err = self._http("POST", "/v1/chat/completions", body)
            attempts.append({"attempt": len(attempts) + 1, "http_status": st, "error": err,
                             "wall_s": round(time.monotonic() - t0, 3)})
            if err is None and not retryable(st):
                return st, raw, None
            if i < MAX_RETRIES:
                self.sleep(self.backoff_s * (2 ** i))
        return st, raw, err or f"http_{st}"

    def call(self, prompt: str, meta: dict, overrides: dict | None = None) -> tuple[str, dict]:
        self.n += 1
        params = self.params(overrides)
        rec = {**meta, "call_index": self.n, "prompt": prompt,
               "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
               "prompt_chars": len(prompt), "prompt_bytes": len(prompt.encode("utf-8")),
               "endpoint": "/v1/chat/completions", "request": params, "rejected_keys": [], "rejections": [],
               "attempts": [], "started_at": now()}
        t0 = time.monotonic()
        body = {**params, "messages": [{"role": "user", "content": prompt}]}
        st, raw, err = self._send(body, rec["attempts"])
        k = None if err else self._rejected_key(st, raw, params)
        if k is not None:
            rec["rejected_keys"].append(k)
            rec["rejections"].append({"key": k, "http_status": st, "body": raw.decode("utf-8", "replace")[:2000]})
            params = {x: v for x, v in params.items() if x != k}
            rec["request_resent"] = params
            st, raw, err = self._send({**params, "messages": body["messages"]}, rec["attempts"])
        rec["wall_s"] = round(time.monotonic() - t0, 3)
        rec["ended_at"] = now()
        resp = None
        if err is None and st == 200:
            try:
                resp = json.loads(raw)
            except ValueError:
                err = "invalid_json"
        elif err is None:
            err = f"http_{st}"
        text, ch = "", None
        if resp is not None:
            chs = resp.get("choices") if isinstance(resp, dict) else None
            ch = chs[0] if isinstance(chs, list) and chs and isinstance(chs[0], dict) else None
            content = (ch.get("message") or {}).get("content") if ch and isinstance(ch.get("message"), dict) else None
            if isinstance(content, str):
                text = content
            else:
                err = "invalid_response"
        ok = err is None
        rec["finish_reason"] = ch.get("finish_reason") if ok else None
        rec["usage"] = resp.get("usage") if ok else None
        if resp is None:
            rec["error_body"] = raw.decode("utf-8", "replace")[:2000] if raw else None
        rec["status"] = "ok" if ok else "infra_void"
        rec["error"] = err
        rec["response"] = resp
        rec["text"] = text
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
        return text, rec

    def call_model_for(self, arm: str):
        """call_model(prompt) -> str for one arm (or the gate). Case and handoff are read from the
        prompt's own "Case:"/"Question:" and "Handoff:" lines."""
        def call_model(prompt: str) -> str:
            c, h = CASE.search(prompt), HANDOFF.search(prompt)
            kind = "gate" if arm == "gate_ability" else (
                "return" if "\nHandoff: return after " in prompt else "handoff")
            meta = {"arm": arm, "case_id": c[1] if c else None, "handoff": h[1] if h else kind, "call": kind}
            return self.call(prompt, meta)[0]
        return call_model


def fresh_log(path: str) -> str:
    """Refuse to append to another run's call log."""
    if os.path.exists(path):
        raise FileExistsError(f"{path} exists; use a new --out-dir")
    return path


def sampling_from(a) -> dict:
    return {"temperature": a.temperature, "top_p": a.top_p, "top_k": a.top_k, "min_p": a.min_p,
            "repeat_penalty": a.repeat_penalty,
            "seed": a.seed, "max_tokens": a.max_tokens, "disable_thinking": bool(a.disable_thinking)}


def add_endpoint_args(ap: argparse.ArgumentParser, max_tokens_default=None) -> None:
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--timeout-s", type=float, required=True)
    ap.add_argument("--api-key-env", default=None)
    ap.add_argument("--temperature", type=float, required=True)
    ap.add_argument("--top-p", type=float, required=True)
    ap.add_argument("--top-k", type=int, required=True)
    ap.add_argument("--min-p", type=float, required=True)  # revision 4: the prereg's min_p is sent too
    ap.add_argument("--repeat-penalty", type=float, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--max-tokens", type=int, required=max_tokens_default is None, default=max_tokens_default)
    ap.add_argument("--disable-thinking", action="store_true")
    ap.add_argument("--lmstudio-version", default=None)
    ap.add_argument("--engine-version", default=None)
    ap.add_argument("--context-length", type=int, default=None)
    ap.add_argument("--parallel", type=int, default=None)
    ap.add_argument("--tolerate-missing-wrapper", action="store_true",
                    help="addendum 01 (post-freeze): accept a reply without the outer evidence key")


def manifest(a, client: Client, target: str, files: dict, started: str, ended: str, model_ids) -> dict:
    return {"target": target, "base_url": client.base, "model": a.model, "timeout_s": a.timeout_s,
            "api_key_env": a.api_key_env, "sampling": sampling_from(a), "request_template": client.params(),
            "endpoint_model_ids": model_ids, "files_sha256": {k: sha256_file(v) for k, v in files.items()},
            "started_at": started, "ended_at": ended, "calls": client.n,
            "manual": {k: getattr(a, k) for k in MANUAL},
            "tolerate_missing_wrapper": bool(getattr(a, "tolerate_missing_wrapper", False))}


def _dump(path: str, obj) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")


def write_arm_outputs(out_dir: str, res: dict, calls: list[dict], expected: dict, seed: int) -> None:
    """arm_calls.jsonl (one line per main-batch call, same order as calls.jsonl) and cases_out.jsonl
    (one line per arm x case); formats in SPEC_CHANGES_REV4.md (U3, per-case output)."""
    import pw_score
    keys = ("arm", "case_id", "handoff", "call", "prompt_sha256", "asked", "valid_events")
    with open(os.path.join(out_dir, "arm_calls.jsonl"), "w", encoding="utf-8") as fh:
        for c in calls:
            fh.write(json.dumps({k: c[k] for k in keys}, sort_keys=True, ensure_ascii=False) + "\n")
    with open(os.path.join(out_dir, "cases_out.jsonl"), "w", encoding="utf-8") as fh:
        for arm, rows in res.items():
            for r in rows:
                k = expected["cases"][r["case_id"]]
                fh.write(json.dumps({"arm": arm, "case_id": r["case_id"], "variant": k["variant"], "seed": seed,
                                     "status": r["status"], "value": r["value"],
                                     "outcome": pw_score.outcome(r, k), "returned": r["returned"],
                                     "undischarged": r["undischarged"], "rulings": r["rulings"]},
                                    sort_keys=True, ensure_ascii=False) + "\n")


def run_target(a, sleep=time.sleep) -> dict:
    """Runs the gate or the arms against the endpoint; returns the score written to the out dir."""
    import pw_arms
    import pw_score
    import run_gate
    os.makedirs(a.out_dir, exist_ok=True)
    client = Client(a.base_url, a.model, sampling_from(a), fresh_log(os.path.join(a.out_dir, "calls.jsonl")), a.timeout_s,
                    a.api_key_env, sleep=sleep)
    started, model_ids = now(), client.model_ids()
    if a.target == "gate":
        ga = os.path.join(HERE, "gate_ability")
        files = {n: os.path.join(ga, n) for n in ("cases.json", "expected.json", "prompt.txt")}
        cases, expected = run_gate.load("cases.json"), run_gate.load("expected.json")
        if getattr(a, "tolerate_missing_wrapper", False):  # addendum 01 (post-freeze), opt-in
            import pw_wrapper
            cm = client.call_model_for(run_gate.ARM)
            answers = [{"question_id": q["question_id"], "relevance": pw_wrapper.judge_tolerant(q, cm(run_gate.render(q)))}
                       for q in cases["questions"]]
        else:
            answers, _ = run_gate.run(cases, client.call_model_for(run_gate.ARM))
        sc = run_gate.score(answers, expected)
    else:
        files = {n: os.path.join(HERE, n) for n in ("cases.json", "expected.json", "policy_w.yaml",
                                                     "prompts/handoff.txt", "prompts/return.txt")}
        with open(files["cases.json"], encoding="utf-8") as fh:
            cases = json.load(fh)
        with open(files["expected.json"], encoding="utf-8") as fh:
            expected = json.load(fh)
        if getattr(a, "tolerate_missing_wrapper", False):  # addendum 01 (post-freeze), opt-in
            import pw_wrapper
            res, calls = pw_wrapper.run_all_tolerant(cases, client.call_model_for, arms=tuple(a.arms))
        else:
            res, calls = pw_arms.run_all(cases, client.call_model_for, arms=tuple(a.arms))
        sc = {"results": res, **pw_score.score(res, expected, calls)}
        write_arm_outputs(a.out_dir, res, calls, expected, a.seed)
    _dump(os.path.join(a.out_dir, "score.json"), sc)
    _dump(os.path.join(a.out_dir, "run_manifest.json"), manifest(a, client, a.target, files, started, now(), model_ids))
    return sc


def main(argv=None) -> int:
    import pw_arms
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=("gate", "arms"), required=True)
    ap.add_argument("--arms", nargs="+", default=list(pw_arms.ARMS), choices=pw_arms.ARMS)
    add_endpoint_args(ap)
    a = ap.parse_args(argv)
    sc = run_target(a)
    print(json.dumps({k: v for k, v in sc.items() if k in ("eligible", "combined_accuracy", "primary")},
                     sort_keys=True)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

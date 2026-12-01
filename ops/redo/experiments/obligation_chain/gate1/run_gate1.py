"""Run gate-1 cases against an OpenAI-compatible chat endpoint and score the outputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import score

HERE = Path(__file__).resolve().parent
HTTP_TIMEOUT_S = 120
MAX_TRANSPORT_RETRIES = 4


class EndpointError(Exception):
    def __init__(self, message: str, status: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status = status
        self.body = body

    @property
    def retryable(self) -> bool:
        return self.status is None or self.status >= 500


class TransportFailure(Exception):
    def __init__(self, attempts: list[dict]):
        super().__init__(attempts[-1]["error"] if attempts else "transport failure")
        self.attempts = attempts


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path):
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def json_request(method: str, url: str, payload: dict | None = None):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise EndpointError(f"HTTP {exc.code}", status=exc.code, body=body) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise EndpointError(f"{type(exc).__name__}: {exc}") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise EndpointError(f"invalid JSON in HTTP response: {exc}") from exc


def call_with_retries(method: str, url: str, payload: dict | None = None):
    attempts = []
    max_attempts = MAX_TRANSPORT_RETRIES + 1
    for n in range(1, max_attempts + 1):
        try:
            response = json_request(method, url, payload)
            attempts.append({"attempt": n, "ok": True})
            return response, attempts
        except EndpointError as exc:
            row = {"attempt": n, "ok": False, "error": str(exc), "http_status": exc.status}
            if exc.body is not None:
                row["response_body"] = exc.body
            attempts.append(row)
            if not exc.retryable or n == max_attempts:
                raise TransportFailure(attempts) from exc
    raise AssertionError("unreachable")


def build_payload(args: argparse.Namespace, prompt: str) -> dict:
    payload = {
        "model": args.model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": args.temperature,
        "top_p": args.top_p,
        "top_k": args.top_k,
        "min_p": args.min_p,
        "max_tokens": args.max_tokens,
    }
    penalty_keys = ("repeat_penalty", "repetition_penalty") if args.repeat_penalty_key == "both" else (args.repeat_penalty_key,)
    for key in penalty_keys:
        payload[key] = args.repeat_penalty
    if args.seed is not None:
        payload["seed"] = args.seed
    if args.disable_thinking:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    return payload


def response_text(response) -> str:
    if not isinstance(response, dict):
        return ""
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return ""
    message = choices[0].get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


def endpoint_model_id(models_response, requested: str) -> str | None:
    ids = []
    if isinstance(models_response, dict) and isinstance(models_response.get("data"), list):
        for row in models_response["data"]:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                ids.append(row["id"])
    if requested in ids:
        return requested
    return ids[0] if ids else None


def score_subset(cases: list[dict], expected: dict, outputs: dict[str, str], predicate) -> dict:
    subset = [p for p in cases if predicate(expected["cases"][p["case_id"]])]
    return score.score(subset, expected, outputs)


def run(args: argparse.Namespace) -> dict:
    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    base_url = args.base_url.rstrip("/")
    models_url = base_url + "/models"
    chat_url = base_url + "/chat/completions"

    started_at = utc_now()
    try:
        models_response, model_attempts = call_with_retries("GET", models_url)
    except TransportFailure as exc:
        raise RuntimeError(f"GET /models failed after {len(exc.attempts)} attempt(s): {exc}") from exc

    cases_doc = load_json(HERE / "cases.json")
    cases = cases_doc["cases"]
    outputs: dict[str, str] = {}
    status_counts = {"ok": 0, "infra_void": 0}

    for packet in cases:
        cid = packet["case_id"]
        prompt = score.render_prompt(packet)
        payload = build_payload(args, prompt)
        case_started = utc_now()
        clock_started = time.perf_counter()
        try:
            response, attempts = call_with_retries("POST", chat_url, payload)
            text = response_text(response)
            usage = response.get("usage") if isinstance(response, dict) else None
            status = "ok"
            error = None
        except TransportFailure as exc:
            response = None
            text = ""
            usage = None
            attempts = exc.attempts
            status = "infra_void"
            error = dict(attempts[-1]) if attempts else {"error": "transport failure"}
        elapsed = time.perf_counter() - clock_started
        case_finished = utc_now()
        status_counts[status] += 1
        outputs[cid] = text
        write_json(raw_dir / f"{cid}.json", {
            "case_id": cid,
            "label": args.label,
            "status": status,
            "request_parameters": payload,
            "response_json": response,
            "response_text": text,
            "token_usage": usage,
            "wall_clock_seconds": round(elapsed, 6),
            "started_at": case_started,
            "finished_at": case_finished,
            "transport_attempts": attempts,
            "error": error,
        })

    finished_at = utc_now()
    outputs_path = out_dir / "outputs.jsonl"
    with outputs_path.open("w", encoding="utf-8") as fh:
        for packet in cases:
            fh.write(json.dumps({"case_id": packet["case_id"], "raw": outputs[packet["case_id"]]},
                                ensure_ascii=False) + "\n")

    write_json(out_dir / "run_manifest.json", {
        "label": args.label,
        "parameters": {
            "base_url": args.base_url,
            "model": args.model,
            "out_dir": args.out_dir,
            "temperature": args.temperature,
            "top_p": args.top_p,
            "top_k": args.top_k,
            "min_p": args.min_p,
            "repeat_penalty": args.repeat_penalty,
            "repeat_penalty_key": args.repeat_penalty_key,
            "seed": args.seed,
            "max_tokens": args.max_tokens,
            "disable_thinking": args.disable_thinking,
            "label": args.label,
            "http_timeout_seconds": HTTP_TIMEOUT_S,
            "max_transport_retries": MAX_TRANSPORT_RETRIES,
        },
        "input_sha256": {
            "cases.json": sha256_file(HERE / "cases.json"),
            "prompt.txt": sha256_file(HERE / "prompt.txt"),
            "score.py": sha256_file(HERE / "score.py"),
            "run_gate1.py": sha256_file(HERE / "run_gate1.py"),
        },
        "endpoint_reported_model_id": endpoint_model_id(models_response, args.model),
        "endpoint_models_response": models_response,
        "endpoint_models_transport_attempts": model_attempts,
        "started_at": started_at,
        "finished_at": finished_at,
        "n_cases": len(cases),
        "case_status_counts": status_counts,
    })

    cmd = [sys.executable, str(HERE / "score.py"), "--outputs", str(outputs_path)]
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"score.py failed with exit {proc.returncode}: {proc.stderr.strip()}")
    overall = json.loads(proc.stdout)
    expected = load_json(HERE / "expected.json")
    case_types = sorted({v["case_type"] for v in expected["cases"].values()})
    variants = sorted({(v["case_type"], v.get("variant", "-")) for v in expected["cases"].values()})
    score_doc = dict(overall)
    score_doc["by_case_type"] = {
        t: score_subset(cases, expected, outputs, lambda v, t=t: v["case_type"] == t)
        for t in case_types
    }
    score_doc["by_case_variant"] = {
        f"{t}/{v}": score_subset(cases, expected, outputs,
                                 lambda row, t=t, v=v: row["case_type"] == t and row.get("variant", "-") == v)
        for t, v in variants
    }
    score_doc["artifacts"] = {"outputs_jsonl": "outputs.jsonl", "raw_dir": "raw"}
    score_doc["scored_at"] = utc_now()
    write_json(out_dir / "score.json", score_doc)
    return score_doc


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--temperature", type=float, default=0.8)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--top-k", type=int, default=40)
    ap.add_argument("--min-p", type=float, default=0.05)
    ap.add_argument("--repeat-penalty", type=float, default=1.1)
    ap.add_argument("--repeat-penalty-key", choices=("repeat_penalty", "repetition_penalty", "both"),
                    default="repeat_penalty")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--disable-thinking", action="store_true")
    ap.add_argument("--label", default="gate1")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    run(parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

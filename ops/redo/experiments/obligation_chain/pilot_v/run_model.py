"""Run pilot V's three arms against an OpenAI-compatible chat endpoint.

The runner only orchestrates calls and writes evidence. It does not change the arm drivers,
the cases, the key, or the scoring code. Python standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path.insert(0, str(HERE))

import arms  # noqa: E402

HTTP_TIMEOUT_S = 120
MAX_TRANSPORT_RETRIES = 4
CASE_RE = re.compile(r"\bcase\s+((?:PV|CX)-\d+)\b")
HANDOFF_RE = re.compile(r"Documents \(handoff (H\d)")
ITEM_RE = re.compile(r"^- (P-[A-Z0-9-]+):", re.M)
COUNTEREXAMPLE_NOTE = (
    "arms.Driver.run() iterates cases['cases'] only; cases['counter_examples'] are never "
    "passed to any arm. No arm-specific model run of the counter-examples exists in this "
    "driver. The report below is therefore the engine-level predicate report from score.py, "
    "not an arm2/arm3 model comparison."
)


def load_pilot_score():
    """Load pilot_v/score.py even when gate1/score.py is earlier on sys.path."""
    spec = importlib.util.spec_from_file_location("pilot_v_score", HERE / "score.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_json(path: Path):
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, value, indent: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=indent)
        fh.write("\n")


def json_request(method: str, url: str, payload: dict | None = None, api_key: str | None = None):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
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


def call_with_retries(method: str, url: str, payload: dict | None = None, api_key: str | None = None):
    attempts = []
    max_attempts = MAX_TRANSPORT_RETRIES + 1
    for n in range(1, max_attempts + 1):
        try:
            response = json_request(method, url, payload, api_key=api_key)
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
        "repeat_penalty": args.repeat_penalty,
        "max_tokens": args.max_tokens,
    }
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


def parse_prompt_metadata(prompt: str) -> tuple[str | None, str | None, str]:
    case = CASE_RE.search(prompt)
    handoff = HANDOFF_RE.search(prompt)
    kind = "return" if prompt.startswith("Your previous answer") else "handoff"
    return (case.group(1) if case else None, handoff.group(1) if handoff else None, kind)


class CallRecorder:
    """A call_model factory that appends one evidence row per logical model call."""

    def __init__(self, args: argparse.Namespace, out_dir: Path, api_key: str | None):
        self.args = args
        self.chat_url = args.base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.path = out_dir / "calls.jsonl"
        self.fh = self.path.open("w", encoding="utf-8")
        self.rows: list[dict] = []
        self.seq = 0

    def close(self) -> None:
        self.fh.close()

    def for_arm(self, arm: str):
        def call_model(prompt: str) -> str:
            return self.record_call(arm, prompt)
        return call_model

    def record_call(self, arm: str, prompt: str) -> str:
        self.seq += 1
        seq = self.seq
        case_id, handoff, prompt_kind = parse_prompt_metadata(prompt)
        payload = build_payload(self.args, prompt)
        started_at = utc_now()
        clock_started = time.perf_counter()
        try:
            response, attempts = call_with_retries("POST", self.chat_url, payload, api_key=self.api_key)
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
        finished_at = utc_now()
        row = {
            "call_seq": seq,
            "arm": arm,
            "case_id": case_id,
            "handoff": handoff if handoff is not None else f"seq:{seq}",
            "handoff_missing": handoff is None,
            "prompt_kind": prompt_kind,
            "prompt_sha256": sha256_text(prompt),
            "asked_items": sorted(set(ITEM_RE.findall(prompt))),
            "status": status,
            "request_parameters": payload,
            "response_json": response,
            "response_text": text,
            "usage": usage,
            "wall_clock_seconds": round(elapsed, 6),
            "timestamp": finished_at,
            "started_at": started_at,
            "finished_at": finished_at,
            "transport_attempts": attempts,
            "error": error,
        }
        self.fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.fh.flush()
        self.rows.append(row)
        return text


def exact_mcnemar_two_sided(b: int, c: int) -> float:
    """Exact two-sided McNemar p-value from discordant counts b and c."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(b, c) + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def correct_certified(result: dict, key: dict) -> bool:
    return result["status"] == "certified" and result["value"] == key["expected_value"]


def paired_v2(results: dict[str, list[dict]], expected: dict) -> dict:
    """Pair arm3 against arm2 on V2 by shared base_id, then exact McNemar."""
    by_base: dict[str, dict[str, dict]] = {}
    for arm in ("arm3_obligations", "arm2_checklist_each_handoff"):
        by_base[arm] = {}
        for row in results.get(arm, []):
            key = expected["cases"][row["case_id"]]
            if key["variant"] != "V2":
                continue
            by_base[arm][key["base_id"]] = {
                "case_id": row["case_id"],
                "correct_certified": correct_certified(row, key),
                "status": row["status"],
                "value": row["value"],
            }
    a3, a2 = by_base["arm3_obligations"], by_base["arm2_checklist_each_handoff"]
    rows = []
    counts = {"both_correct": 0, "only_arm3_correct": 0, "only_arm2_correct": 0, "both_wrong": 0}
    for base in sorted(set(a3) | set(a2)):
        c3 = a3.get(base, {}).get("correct_certified", False)
        c2 = a2.get(base, {}).get("correct_certified", False)
        if c3 and c2:
            cell = "both_correct"
        elif c3:
            cell = "only_arm3_correct"
        elif c2:
            cell = "only_arm2_correct"
        else:
            cell = "both_wrong"
        counts[cell] += 1
        rows.append({
            "base_id": base,
            "arm3": a3.get(base),
            "arm2": a2.get(base),
            "cell": cell,
        })
    b, c = counts["only_arm3_correct"], counts["only_arm2_correct"]
    return {
        "definition": "V2 correct certification, paired by expected.json base_id; arm3 vs arm2",
        "n_paired_bases": len(rows),
        **counts,
        "discordant_arm3_correct": b,
        "discordant_arm2_correct": c,
        "mcnemar_exact_two_sided_p": exact_mcnemar_two_sided(b, c),
        "rows": rows,
    }


def usage_totals(rows: list[dict]) -> dict:
    totals: dict[str, float] = {}
    missing = 0
    for row in rows:
        usage = row.get("usage")
        if not isinstance(usage, dict):
            missing += 1
            continue
        for key, value in usage.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                totals[key] = totals.get(key, 0) + value
    return {"totals": totals, "usage_missing_calls": missing}


def v1_extra_rechecks(call_rows: list[dict], expected: dict) -> dict:
    """Count extra asked items over arm1 in V1 initial handoff prompts.

    Return prompts are excluded. A negative difference (asking fewer items) is reported as the
    signed difference but contributes zero to the positive 'extra' count.
    """
    v1_cases = {cid for cid, key in expected["cases"].items() if key["variant"] == "V1"}
    counts: dict[tuple[str, str, str], int] = {}
    for row in call_rows:
        if row.get("case_id") not in v1_cases or row.get("prompt_kind") != "handoff":
            continue
        handoff = row["handoff"] if not row.get("handoff_missing") else "unknown"
        key = (row["arm"], row["case_id"], handoff)
        counts[key] = counts.get(key, 0) + len(row.get("asked_items", []))
    out = {}
    for arm in ("arm2_checklist_each_handoff", "arm3_obligations"):
        total_extra = total_signed = 0
        by_handoff: dict[str, dict[str, int]] = {}
        for cid in sorted(v1_cases):
            handoffs = sorted({h for a, c, h in counts if c == cid and a in (arm, "arm1_final_only")})
            for h in handoffs:
                mine = counts.get((arm, cid, h), 0)
                base = counts.get(("arm1_final_only", cid, h), 0)
                diff = mine - base
                total_extra += max(0, diff)
                total_signed += diff
                slot = by_handoff.setdefault(h, {"extra_items": 0, "signed_item_difference": 0})
                slot["extra_items"] += max(0, diff)
                slot["signed_item_difference"] += diff
        out[arm] = {
            "extra_items_vs_arm1": total_extra,
            "signed_item_difference_vs_arm1": total_signed,
            "by_handoff": by_handoff,
            "counting_rule": "initial handoff prompts only; positive difference in asked item bullets",
        }
    return out


def v3_hold_rates(score_report: dict, results: dict[str, list[dict]], expected: dict) -> dict:
    out = {}
    for arm, rows in results.items():
        v3 = [r for r in rows if expected["cases"][r["case_id"]]["variant"] == "V3"]
        counts = score_report["per_arm"][arm]["by_variant"].get("V3", {})
        reasonable = counts.get("correct_provisional_hold", 0) + counts.get("warranted_hold_missing_provisional", 0)
        n = len(v3)
        out[arm] = {
            "n_v3_cases": n,
            "reasonable_hold_count": reasonable,
            "reasonable_hold_rate": reasonable / n if n else None,
            "correct_provisional_hold_count": counts.get("correct_provisional_hold", 0),
            "correct_provisional_hold_rate": counts.get("correct_provisional_hold", 0) / n if n else None,
            "definition": "reasonable hold = not certified on V3 (correct provisional or warranted hold missing provisional)",
        }
    return out


def counterexample_analysis(score_report: dict) -> dict:
    not_run = {"ran": False, "reason": COUNTEREXAMPLE_NOTE}
    return {
        "driver_execution": "not_run_by_any_arm",
        "note": COUNTEREXAMPLE_NOTE,
        "arm2_checklist_each_handoff": dict(not_run),
        "arm3_obligations": dict(not_run),
        "engine_level_report": score_report.get("counter_examples"),
    }


def build_analysis(results, cases, expected, score_report, call_rows) -> dict:
    per_arm_calls_tokens = {}
    for arm, rows in results.items():
        arm_call_rows = [r for r in call_rows if r["arm"] == arm]
        per_arm_calls_tokens[arm] = {
            "model_calls": sum(r["calls"] for r in rows),
            "driver_prompt_tokens_whitespace": sum(r["prompt_tokens"] for r in rows),
            "endpoint_usage": usage_totals(arm_call_rows),
            "returns": sum(r["returns"] for r in rows),
            "infra_void_calls": sum(r["status"] == "infra_void" for r in arm_call_rows),
        }
    return {
        "outcome_counts_by_arm_and_variant": {
            arm: score_report["per_arm"][arm]["by_variant"] for arm in sorted(score_report["per_arm"])
        },
        "calls_and_tokens_by_arm": per_arm_calls_tokens,
        "v1_extra_rechecks_vs_arm1": v1_extra_rechecks(call_rows, expected),
        "v3_reasonable_hold_rates": v3_hold_rates(score_report, results, expected),
        "wrong_release_counts_by_arm": {
            arm: score_report["per_arm"][arm]["outcomes"].get("wrong_release", 0)
            for arm in sorted(score_report["per_arm"])
        },
        "wrong_release_counts_by_arm_and_variant": {
            arm: {
                variant: counts.get("wrong_release", 0)
                for variant, counts in score_report["per_arm"][arm]["by_variant"].items()
            }
            for arm in sorted(score_report["per_arm"])
        },
        "counter_examples": counterexample_analysis(score_report),
    }


def parameter_dict(args: argparse.Namespace) -> dict:
    return {
        "base_url": args.base_url,
        "model": args.model,
        "out_dir": args.out_dir,
        "cases": args.cases,
        "expected": args.expected,
        "temperature": args.temperature,
        "top_p": args.top_p,
        "top_k": args.top_k,
        "min_p": args.min_p,
        "repeat_penalty": args.repeat_penalty,
        "seed": args.seed,
        "max_tokens": args.max_tokens,
        "disable_thinking": args.disable_thinking,
        "api_key_env": args.api_key_env,
        "http_timeout_seconds": HTTP_TIMEOUT_S,
        "max_transport_retries": MAX_TRANSPORT_RETRIES,
    }


def input_hashes(cases_path: Path, expected_path: Path) -> dict:
    return {
        "cases.json": sha256_file(cases_path),
        "expected.json": sha256_file(expected_path),
        "arms.py": sha256_file(HERE / "arms.py"),
        "score.py": sha256_file(HERE / "score.py"),
        "prompts/handoff.txt": sha256_file(HERE / "prompts" / "handoff.txt"),
        "prompts/return.txt": sha256_file(HERE / "prompts" / "return.txt"),
        "engine.py": sha256_file(KIT / "engine.py"),
        "deps.py": sha256_file(KIT / "deps.py"),
        "policy.yaml": sha256_file(KIT / "policy.yaml"),
        "run_model.py": sha256_file(HERE / "run_model.py"),
    }


def run(args: argparse.Namespace) -> dict:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base_url = args.base_url.rstrip("/")
    api_key = os.environ.get(args.api_key_env) if args.api_key_env else None
    started_at = utc_now()
    try:
        models_response, model_attempts = call_with_retries("GET", base_url + "/models", api_key=api_key)
    except TransportFailure as exc:
        raise RuntimeError(f"GET /models failed after {len(exc.attempts)} attempt(s): {exc}") from exc

    cases_path = Path(args.cases)
    expected_path = Path(args.expected)
    cases = load_json(cases_path)
    expected = load_json(expected_path)
    pilot_score = load_pilot_score()

    recorder = CallRecorder(args, out_dir, api_key)
    results: dict[str, list[dict]] = {}
    try:
        for arm in arms.ARMS:
            results[arm] = arms.Driver(arm, cases, recorder.for_arm(arm)).run()
    finally:
        recorder.close()

    write_json(out_dir / "results.json", results, indent=1)
    score_report = pilot_score.score(results, cases, expected)
    write_json(out_dir / "score.json", score_report)

    pair_report = paired_v2(results, expected)
    write_json(out_dir / "paired_v2.json", pair_report)
    analysis = build_analysis(results, cases, expected, score_report, recorder.rows)
    analysis["paired_v2"] = pair_report
    write_json(out_dir / "analysis.json", analysis)

    finished_at = utc_now()
    write_json(out_dir / "run_manifest.json", {
        "parameters": parameter_dict(args),
        "input_sha256": input_hashes(cases_path, expected_path),
        "endpoint_reported_model_id": endpoint_model_id(models_response, args.model),
        "endpoint_models_response": models_response,
        "endpoint_models_transport_attempts": model_attempts,
        "call_metadata_method": (
            "arm is supplied by the per-arm closure; case_id, handoff and prompt_kind are parsed "
            "from the fixed prompt text because Driver's CallModel passes only the prompt; call_seq "
            "is always recorded and is used in the handoff field if no handoff marker is present"
        ),
        "started_at": started_at,
        "finished_at": finished_at,
        "arm_order": list(arms.ARMS),
        "n_cases": len(cases["cases"]),
        "call_status_counts": {
            "ok": sum(r["status"] == "ok" for r in recorder.rows),
            "infra_void": sum(r["status"] == "infra_void" for r in recorder.rows),
        },
        "artifacts": {
            "calls_jsonl": "calls.jsonl",
            "results_json": "results.json",
            "score_json": "score.json",
            "paired_v2_json": "paired_v2.json",
            "analysis_json": "analysis.json",
        },
    })
    return {"results": results, "score": score_report, "paired_v2": pair_report, "analysis": analysis}


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out-dir", "--out", dest="out_dir", required=True)
    ap.add_argument("--cases", default=str(HERE / "cases.json"))
    ap.add_argument("--expected", default=str(HERE / "expected.json"))
    ap.add_argument("--temperature", type=float, default=0.8)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--top-k", type=int, default=40)
    ap.add_argument("--min-p", type=float, default=0.05)
    ap.add_argument("--repeat-penalty", type=float, default=1.1)
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--disable-thinking", action="store_true")
    ap.add_argument("--api-key-env", help="environment variable containing an optional bearer token; the value is never logged")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    run(parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

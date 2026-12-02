"""Pilot W addendum 02 (descriptive only): run the frozen gate batch against an API model.

Same 40 questions and the same prompt as gate_ability/ (run_gate.render); writes calls.jsonl and
run_manifest.json in the executor's format so that pw_wrapper.regrade_gate, second_scorer/score2.py and
gate_error_table.py score it unchanged. Keys are read from a file path given on the command line and sent
only in the request header; they are never written anywhere.

  python pilot_w/gate_api_descriptive.py gputw  --key-file F --out-dir D   # gemma-4-26b-a4b, OpenAI-compatible
  python pilot_w/gate_api_descriptive.py haiku  --key-file F --out-dir D   # claude-haiku-5-5 via the Anthropic SDK

Request parameters (written to run_manifest.json and to every call's "request"):
  gputw: model gemma-4-26b-a4b, temperature 0.8, top_p 0.95, seed 20261201, max_tokens 8192,
         chat_template_kwargs.enable_thinking=false (only keys the endpoint accepts; a rejected key is
         recorded and the run stops rather than silently dropping it)
  haiku: model claude-haiku-5-5, max_tokens 8192, thinking disabled; no temperature/top_p/top_k (the model
         rejects non-default sampling values) and no seed (not an API parameter)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "gate_ability"))
sys.path.insert(0, HERE)

import run_gate  # noqa: E402

SEED = 20261201
GPUTW = {"model": "gemma-4-26b-a4b", "temperature": 0.8, "top_p": 0.95, "seed": SEED, "max_tokens": 8192,
         "chat_template_kwargs": {"enable_thinking": False}}
HAIKU = {"model": "claude-haiku-5-5", "max_tokens": 8192, "thinking": {"type": "disabled"}}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def call_gputw(key: str, prompt: str) -> tuple[dict, str, str | None, dict | None]:
    body = dict(GPUTW, messages=[{"role": "user", "content": prompt}])
    req = urllib.request.Request("https://models.gputw.ai/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                resp = json.load(r)
            m = resp["choices"][0]["message"]
            return resp, m.get("content") or "", None, resp.get("usage")
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:1000]
            if e.code in (400, 422):
                return {"error_body": msg}, "", f"http_{e.code}", None
            if attempt == 4:
                return {"error_body": msg}, "", f"http_{e.code}", None
        except Exception as e:  # noqa: BLE001
            if attempt == 4:
                return {"error_body": str(e)[:500]}, "", type(e).__name__, None
        time.sleep(5 * (attempt + 1))


def call_haiku(client, prompt: str):
    import anthropic
    try:
        msg = client.messages.create(messages=[{"role": "user", "content": prompt}], **HAIKU)
    except anthropic.APIStatusError as e:
        return {"error_body": str(e.message)[:1000]}, "", f"http_{e.status_code}", None
    except anthropic.APIConnectionError as e:
        return {"error_body": str(e)[:500]}, "", "connection", None
    d = msg.to_dict()
    if msg.stop_reason == "refusal":
        return d, "", "refusal", d.get("usage")
    text = "".join(b.text for b in msg.content if b.type == "text")
    return d, text, None, d.get("usage")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("provider", choices=("gputw", "haiku"))
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--limit", type=int, default=0, help="first N questions only (0 = all 40)")
    a = ap.parse_args(argv)
    key = open(a.key_file, encoding="utf-8").read().strip()
    os.makedirs(a.out_dir, exist_ok=False)
    cases = run_gate.load("cases.json")
    params = GPUTW if a.provider == "gputw" else HAIKU
    client = None
    if a.provider == "haiku":
        import anthropic
        client = anthropic.Anthropic(api_key=key, max_retries=4)
    started = now()
    qs = cases["questions"][: a.limit or None]
    with open(os.path.join(a.out_dir, "calls.jsonl"), "w", encoding="utf-8") as fh:
        for i, q in enumerate(qs, 1):
            prompt = run_gate.render(q)
            t0 = time.monotonic()
            resp, text, err, usage = call_gputw(key, prompt) if a.provider == "gputw" else call_haiku(client, prompt)
            rec = {"arm": "gate_ability", "case_id": q["question_id"], "handoff": "gate", "call": "gate", "call_index": i,
                   "prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                   "request": dict(params) | ({"seed": None} if a.provider == "haiku" else {}),
                   "response": resp, "text": text, "usage": usage, "status": "ok" if err is None else "infra_void",
                   "error": err, "wall_s": round(time.monotonic() - t0, 3), "started_at": now()}
            fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            fh.flush()
            if err and err.startswith("http_4") and err != "http_429":
                print(json.dumps({"stopped_at": i, "error": err}))
                break
    man = {"target": "gate", "provider": a.provider, "model": params["model"],
           "sampling": {"seed": SEED if a.provider == "gputw" else None}, "request_template": params,
           "files_sha256": {n: hashlib.sha256(open(os.path.join(HERE, "gate_ability", n), "rb").read()).hexdigest()
                            for n in ("cases.json", "expected.json", "prompt.txt")},
           "started_at": started, "ended_at": now(), "calls": len(qs), "addendum": "PREREG_PILOT_W_ADDENDUM_02_API_GATE.md"}
    with open(os.path.join(a.out_dir, "run_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    print(json.dumps({"out_dir": a.out_dir, "calls": len(qs)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

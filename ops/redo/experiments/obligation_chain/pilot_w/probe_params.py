"""Before freezing a run: does the endpoint honour the sampling parameters we send?

Not run in this repository (tests use a local fake endpoint). The prompts have nothing to do
with the pilot W questions. Writes <out-dir>/params_probe.json and <out-dir>/probe_calls.jsonl.

Each check ends 生效 (honoured), 未生效 (not honoured) or 無法確認 (cannot tell):
  same_seed_same_text   two calls, same seed and parameters: identical text = 生效
  temperature_0_vs_1_2  identical text = 未生效
  top_k_1_vs_40         at temperature 1.0; identical text = 未生效
  max_tokens_16         finish_reason=length = 生效; finished with more than 16 completion tokens = 未生效
  thinking_disabled     enable_thinking=false; no thinking marker in the reply = 生效
  model_id              --model among /v1/models ids = 生效
A check whose key the endpoint rejected is 未生效; otherwise any failed call (infra_void) makes
its check 無法確認; max_tokens_16 with more than 16 completion tokens is 未生效 even at length. Identical text at different settings can
also be chance; a short open prompt makes that unlikely, it does not rule it out.

Usage: python pilot_w/probe_params.py --base-url URL --model ID --out-dir DIR --timeout-s S
       --temperature T --top-p P --top-k K --repeat-penalty R --seed N --max-tokens M [--disable-thinking]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pw_run_model  # noqa: E402

OPEN_PROMPT = "Write four sentences about a lighthouse keeper who collects buttons. Be inventive."
LONG_PROMPT = "Count from 1 to 200 in English words, one number per line."
THINK_MARKERS = ("<think>", "</think>", "<thinking>", "</thinking>", "<|channel|>analysis", "[THINK]")
OK, NOT, UNSURE = "生效", "未生效", "無法確認"


def _void(*recs) -> bool:
    return any(r["status"] != "ok" for r in recs)


def _rejected(keys, *recs) -> list[str]:
    return sorted({k for r in recs for k in r["rejected_keys"] if k in keys})


def _differs(a, b, honoured_if_same: bool, keys) -> dict:
    if _rejected(keys, a, b):
        return {"result": NOT, "rejected_keys": _rejected(keys, a, b), "texts_identical": None,
                "calls": [a["call_index"], b["call_index"]]}
    if _void(a, b):
        res = UNSURE
    else:
        same = a["text"] == b["text"]
        res = OK if same == honoured_if_same else NOT
    return {"result": res, "texts_identical": None if _void(a, b) else a["text"] == b["text"],
            "calls": [a["call_index"], b["call_index"]]}


def thinking_markers(rec: dict) -> list[str]:
    msg = (((rec.get("response") or {}).get("choices") or [{}])[0].get("message") or {})
    found = [m for m in THINK_MARKERS if m in (rec["text"] or "")]
    for k in ("reasoning_content", "reasoning"):
        if msg.get(k):
            found.append(f"message.{k}")
    return found


def probe(client: pw_run_model.Client, model: str) -> dict:
    def call(tag, prompt, **ov):
        return client.call(prompt, {"arm": "probe", "case_id": tag, "handoff": tag, "call": "probe"}, ov)[1]

    out = {}
    a, b = call("seed_a", OPEN_PROMPT), call("seed_b", OPEN_PROMPT)
    out["same_seed_same_text"] = _differs(a, b, honoured_if_same=True, keys=("seed",))
    t0, t1 = call("temp_0", OPEN_PROMPT, temperature=0.0), call("temp_1_2", OPEN_PROMPT, temperature=1.2)
    out["temperature_0_vs_1_2"] = _differs(t0, t1, honoured_if_same=False, keys=("temperature",))
    k1 = call("top_k_1", OPEN_PROMPT, temperature=1.0, top_k=1)
    k40 = call("top_k_40", OPEN_PROMPT, temperature=1.0, top_k=40)
    out["top_k_1_vs_40"] = _differs(k1, k40, honoured_if_same=False, keys=("top_k",))
    m = call("max_tokens_16", LONG_PROMPT, max_tokens=16)
    ct = (m.get("usage") or {}).get("completion_tokens")
    if _rejected(("max_tokens",), m):
        res = NOT
    elif _void(m):
        res = UNSURE
    elif isinstance(ct, int) and ct > 16:
        res = NOT
    elif m["finish_reason"] == "length":
        res = OK
    else:
        res = UNSURE
    out["max_tokens_16"] = {"result": res, "finish_reason": m["finish_reason"], "completion_tokens": ct,
                            "calls": [m["call_index"]]}
    th = call("thinking_off", OPEN_PROMPT, disable_thinking=True)
    marks = None if _void(th) else thinking_markers(th)
    out["thinking_disabled"] = {"result": NOT if _rejected(("chat_template_kwargs",), th) else (
                                    UNSURE if marks is None else (NOT if marks else OK)),
                                "markers_found": marks, "calls": [th["call_index"]]}
    ids = client.model_ids()
    out["model_id"] = {"result": UNSURE if ids is None else (OK if model in ids else NOT),
                       "endpoint_model_ids": ids, "requested": model,
                       "response_model_fields": sorted({(r.get("response") or {}).get("model") or ""
                                                        for r in (a, b, t0, t1, k1, k40, m, th)} - {""})}
    out["rejected_keys"] = sorted({k for r in (a, b, t0, t1, k1, k40, m, th) for k in r["rejected_keys"]})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    pw_run_model.add_endpoint_args(ap)
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    client = pw_run_model.Client(a.base_url, a.model, pw_run_model.sampling_from(a),
                                 pw_run_model.fresh_log(os.path.join(a.out_dir, "probe_calls.jsonl")), a.timeout_s, a.api_key_env)
    started = pw_run_model.now()
    res = probe(client, a.model)
    rep = {"started_at": started, "ended_at": pw_run_model.now(), "base_url": client.base, "model": a.model,
           "sampling": pw_run_model.sampling_from(a), "checks": res,
           "manual": {k: getattr(a, k) for k in pw_run_model.MANUAL}}
    with open(os.path.join(a.out_dir, "params_probe.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    print(json.dumps({k: v["result"] for k, v in res.items() if isinstance(v, dict)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

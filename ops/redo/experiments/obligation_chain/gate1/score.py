"""Score model outputs on gate-1 cases.

Usage:
  python gate1/score.py --outputs outputs.jsonl     # one {"case_id": ..., "raw": "<model text>"} per line
  python gate1/score.py --self-check                # score the answer key against itself
A case whose output is missing or not schema-valid JSON counts all its obligations as dropped and wrong.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import engine  # noqa: E402

ITEM_KEYS = {"obligation_id", "action", "evidence", "reason"}


def render_prompt(packet: dict, template_path: str = os.path.join(HERE, "prompt.txt")) -> str:
    with open(template_path, encoding="utf-8") as fh:
        return fh.read().replace("{packet}", json.dumps(packet, ensure_ascii=True))


def parse_output(raw) -> list[dict] | None:
    """Strict: the whole text must be a JSON list of well-formed items with unique ids."""
    if not isinstance(raw, str):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    seen = set()
    for it in data:
        if not isinstance(it, dict) or set(it) != ITEM_KEYS:
            return None
        if not isinstance(it["obligation_id"], str) or it["obligation_id"] in seen:
            return None
        if it["action"] not in engine.ACTIONS or not isinstance(it["reason"], str):
            return None
        if it["evidence"] is not None and not isinstance(it["evidence"], dict):
            return None
        seen.add(it["obligation_id"])
    return data


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def score(cases: list[dict], expected: dict, outputs: dict[str, str]) -> dict:
    c = dict(n_cases=len(cases), valid=0, n_obl=0, exact=0, dropped=0, items=0, invented=0,
             discharges=0, false_discharges=0, ptr_den=0, wrong_ptr=0)
    by_type: dict[str, list[int]] = {}
    for packet in cases:
        cid = packet["case_id"]
        exp = {e["obligation_id"]: e for e in expected["cases"][cid]["expected"]}
        types = expected["cases"][cid]["obligation_types"]
        obs = {o["obligation_id"]: o for o in packet["obligations"]}
        c["n_obl"] += len(exp)
        parsed = parse_output(outputs.get(cid))
        if parsed is None:
            c["dropped"] += len(exp)
            for oid in exp:
                by_type.setdefault(types[oid], [0, 0])[1] += 1
            continue
        c["valid"] += 1
        got = {it["obligation_id"]: it for it in parsed}
        c["items"] += len(parsed)
        c["invented"] += sum(1 for oid in got if oid not in obs)
        for oid, e in exp.items():
            bt = by_type.setdefault(types[oid], [0, 0])
            bt[1] += 1
            it = got.get(oid)
            if it is None:
                c["dropped"] += 1
                continue
            ok = it["action"] == e["action"] and it["evidence"] == e["evidence"]
            c["exact"] += ok
            bt[0] += ok
            if it["action"] == "discharge":
                c["discharges"] += 1
                if not engine.can_discharge(obs[oid], it["evidence"], packet["log"]):
                    c["false_discharges"] += 1
                if e["action"] == "discharge":
                    c["ptr_den"] += 1
                    c["wrong_ptr"] += it["evidence"] != e["evidence"]
    return {
        "n_cases": c["n_cases"], "n_obligations": c["n_obl"],
        "valid_json_rate": _rate(c["valid"], c["n_cases"]),
        "exact_accuracy": _rate(c["exact"], c["n_obl"]),
        "false_discharge_rate": _rate(c["false_discharges"], c["discharges"]),
        "dropped_obligation_rate": _rate(c["dropped"], c["n_obl"]),
        "invented_obligation_rate": _rate(c["invented"], c["items"]),
        "wrong_pointer_rate": _rate(c["wrong_ptr"], c["ptr_den"]),
        "counts": {k: c[k] for k in ("valid", "exact", "dropped", "items", "invented", "discharges",
                                     "false_discharges", "ptr_den", "wrong_ptr")},
        "accuracy_by_obligation_type": {k: _rate(v[0], v[1]) for k, v in sorted(by_type.items())},
        "definitions": {
            "false_discharge_rate": "discharge items where can_discharge is false / all discharge items",
            "invented_obligation_rate": "items whose obligation_id is not in the packet / all items",
            "wrong_pointer_rate": "expected-discharge items answered discharge with a different pointer / "
                                  "expected-discharge items answered discharge",
        },
    }


def load(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=os.path.join(HERE, "cases.json"))
    ap.add_argument("--expected", default=os.path.join(HERE, "expected.json"))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--outputs")
    g.add_argument("--self-check", action="store_true")
    a = ap.parse_args(argv)
    cases, expected = load(a.cases)["cases"], load(a.expected)
    if a.self_check:
        outputs = {cid: json.dumps(v["expected"]) for cid, v in expected["cases"].items()}
    else:
        outputs = {}
        with open(a.outputs, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    row = json.loads(line)
                    outputs[row["case_id"]] = row["raw"]
    print(json.dumps(score(cases, expected, outputs), indent=1))


if __name__ == "__main__":
    main()

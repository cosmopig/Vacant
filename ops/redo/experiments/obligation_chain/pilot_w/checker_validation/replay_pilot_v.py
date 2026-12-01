"""Offline replay of the recorded pilot-V batches: which model-proposed pointers did the old lenient
check (engine.can_discharge, gate 1) accept that the strict check (engine.can_discharge_v2) rejected,
and why (mechanical classification).

Reads pilot_v/runs/20261201/*/calls.jsonl.gz and pilot_v/cases.json only (never expected.json).
Each (arm, case) is replayed through pilot_v's own arms.Driver with the recorded responses in their
original order (a non-ok call replays as ""), exactly as pilot_v/post_analysis.py does. pilot_v is
imported, not modified.

Reasons (first that applies):
  malformed                           pointer not well formed or the cited line is not in the fetch
  wrong_document_kind                 the document kind cannot carry the predicate under v2
  line_supports_different_predicate   the line has the shape another predicate needs
  right_document_wrong_line           right kind, but the line has no predicate shape (header etc.)
  wrong_subject                       right shape, other bib / rider / stage / race
  other_strict_condition              right shape and subject; v2 failed on draft source / drafted
                                      position / unfetched listed communique (detail recorded)

Outputs (default pilot_w/checker_validation/replay/): replay_counts.json, replay_counts.md and
replay_sample.jsonl (60 items, seeded, full context, for later human labelling; labels already
filled in are kept on a rerun, and the run stops rather than drop one).
Usage: python pilot_w/checker_validation/replay_pilot_v.py [--runs DIR] [--out DIR] [--seed N]
"""
from __future__ import annotations

import argparse
import glob
import gzip
import importlib.util
import json
import os
import random
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(os.path.dirname(HERE))
PV = os.path.join(KIT, "pilot_v")
sys.path.insert(0, KIT)

import engine  # noqa: E402

REASONS = ("malformed", "wrong_document_kind", "line_supports_different_predicate", "right_document_wrong_line",
           "wrong_subject", "other_strict_condition")
SHAPES = {"identity_confirmed_by_bib": (engine.START_LINE, engine.RIDER_LINE),
          "time_format_confirmed": (engine.RESULT_LINE, engine.DSQ_LINE),
          "status_checked_as_of_cutoff": (engine.INDEX_BIB_LINE,),
          "ledger_index_cited_per_stage": (engine.INDEX_STAGE_LINE,)}
KINDS = {"identity_confirmed_by_bib": ("start_list", "jury_communique"), "time_format_confirmed": ("press_report",),
         "status_checked_as_of_cutoff": ("ledger_index",), "ledger_index_cited_per_stage": ("ledger_index",)}
SAMPLE_N = 60
SEED = 20261202


def load_pilot_v_arms():
    if PV not in sys.path:
        sys.path.append(PV)
    spec = importlib.util.spec_from_file_location("pilot_v_arms_replay", os.path.join(PV, "arms.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_rows(path: str) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh if ln.strip()]


def ordered(rows: list[dict]) -> dict:
    seq = defaultdict(list)
    for r in sorted(rows, key=lambda r: (r["started_at"], r.get("worker", 0), r.get("call_seq", 0))):
        seq[(r["arm"], r["case_id"])].append(r["response_text"] if r["status"] == "ok" else "")
    return seq


def _matches(pred: str, text: str) -> bool:
    return any(rx.fullmatch(text) for rx in SHAPES[pred])


def classify(ob: dict, p, log: list[dict]) -> tuple[str, str]:
    pred = ob["required_predicate"]
    if not engine.is_pointer(p):
        return "malformed", "pointer fields"
    got = engine.cited_line(p, log)
    if got is None:
        return "malformed", "line not in fetch"
    ev, text = got
    subj = engine.parse_subject(ob["subject_and_version"])
    if ev["doc_kind"] not in KINDS.get(pred, ()):
        return "wrong_document_kind", ev["doc_kind"]
    if not _matches(pred, text):
        other = [q for q in SHAPES if q != pred and _matches(q, text)]
        return ("line_supports_different_predicate", other[0]) if other else ("right_document_wrong_line", "no shape")
    if pred == "identity_confirmed_by_bib":
        m = next(rx.fullmatch(text) for rx in SHAPES[pred] if rx.fullmatch(text))
        return ("wrong_subject", "bib") if int(m.group(1)) != subj["bib"] else ("other_strict_condition", "identity")
    if pred == "time_format_confirmed":
        m, dsq = engine.RESULT_LINE.fullmatch(text), engine.DSQ_LINE.fullmatch(text)
        name = m.group(2) if m else dsq.group(1)
        if name not in engine.bound_names(log, subj["race_id"], subj["bib"]):
            return "wrong_subject", "name not paired with bib"
        draft = engine.draft_value(ob["subject_and_version"], log)
        if draft and draft.get("source_doc_id") != ev["doc_id"]:
            return "other_strict_condition", "not the draft's source document"
        return "other_strict_condition", "position differs from the draft"
    m = SHAPES[pred][0].fullmatch(text)
    want = subj["bib"] if pred == "status_checked_as_of_cutoff" else subj["stage_no"]
    if int(m.group(1)) != want:
        return "wrong_subject", "bib" if pred == "status_checked_as_of_cutoff" else "stage"
    return "other_strict_condition", "listed communique not fetched"


def replay_batch(arms, cases: dict, rows: list[dict], batch: str) -> tuple[list[dict], dict]:
    seq = ordered(rows)
    hits: list[dict] = []
    ctx: dict = {}
    orig = arms.engine.can_discharge_v2
    results = {}

    def wrapped(ob, p, log):
        v2 = orig(ob, p, log)
        if not v2 and engine.can_discharge(ob, p, log):
            reason, detail = classify(ob, p, log)
            got = engine.cited_line(p, log)
            ev = got[0] if got else None
            hits.append({**ctx, "rule": ob["policy_rule_id"], "predicate": ob["required_predicate"],
                         "subject_and_version": ob["subject_and_version"], "pointer": dict(p),
                         "reason": reason, "detail": detail, "cited_text": got[1] if got else None,
                         "doc_kind": ev["doc_kind"] if ev else None,
                         "doc_head": [x["text"] for x in ev["excerpt"][:5]] if ev else None,
                         "draft": (engine.draft_value(ob["subject_and_version"], log) or {}).get("value")})
        return v2

    arms.engine.can_discharge_v2 = wrapped
    try:
        for arm in arms.ARMS:
            for case in cases["cases"]:
                q = list(seq.get((arm, case["case_id"]), []))
                n = [0]

                def cm(prompt, q=q, n=n):
                    n[0] += 1
                    ctx["call_no"] = n[0]
                    ctx["response_text"] = q[0] if q else ""
                    return q.pop(0) if q else ""
                ctx.clear()
                ctx.update({"batch": batch, "arm": arm, "case_id": case["case_id"]})
                r = arms.Driver(arm, cases, cm).run_case(case).as_dict()
                results[(arm, case["case_id"])] = (r["status"], r["value"])
    finally:
        arms.engine.can_discharge_v2 = orig
    return hits, results


def recorded_results(run_dir: str) -> dict | None:
    p = os.path.join(run_dir, "results.json.gz")
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        res = json.load(fh)
    return {(arm, r["case_id"]): (r["status"], r["value"]) for arm, rows in res.items() for r in rows}


def run(runs: str) -> dict:
    arms = load_pilot_v_arms()
    with open(os.path.join(PV, "cases.json"), encoding="utf-8") as fh:
        cases = json.load(fh)
    out = {"batches": {}, "hits": []}
    for path in sorted(glob.glob(os.path.join(runs, "*", "calls.jsonl.gz"))):
        batch = os.path.basename(os.path.dirname(path))
        hits, res = replay_batch(arms, cases, load_rows(path), batch)
        rec = recorded_results(os.path.dirname(path))
        mism = None if rec is None else sum(1 for k, v in res.items() if k in rec and rec[k] != v)
        c = Counter(h["reason"] for h in hits)
        out["batches"][batch] = {"pointers": len(hits), "by_reason": {r: c[r] for r in REASONS},
                                 "by_rule": dict(sorted(Counter(h["rule"] for h in hits).items())),
                                 "replay_mismatches_vs_results": mism}
        out["hits"] += hits
    return out


def sample(hits: list[dict], n: int = SAMPLE_N, seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    idx = sorted(rng.sample(range(len(hits)), min(n, len(hits))))
    return [{"sample_id": f"RP-{i + 1:02d}", "human_label": None, **hits[j]} for i, j in enumerate(idx)]


def keep_labels(rows: list[dict], path: str) -> list[dict]:
    """Carry human labels over from an existing sample file; refuse to drop one."""
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as fh:
        old = [json.loads(ln) for ln in fh if ln.strip()]
    labelled = {o["sample_id"]: o for o in old if o.get("human_label") is not None}
    new = {r["sample_id"]: r for r in rows}
    for sid, o in labelled.items():
        r = new.get(sid)
        if r is None or {k: v for k, v in o.items() if k != "human_label"} != {k: v for k, v in r.items()
                                                                               if k != "human_label"}:
            raise SystemExit(f"{path}: labelled item {sid} would change; move the file away first")
        r["human_label"] = o["human_label"]
    return rows


def markdown(out: dict) -> str:
    lines = ["# Replay of pilot-V pointers: lenient accepted, strict rejected", "",
             "| batch | " + " | ".join(REASONS) + " | total | replay mismatches |",
             "|---|" + "---|" * (len(REASONS) + 2)]
    for b, r in out["batches"].items():
        lines.append(f"| {b} | " + " | ".join(str(r["by_reason"][x]) for x in REASONS)
                     + f" | {r['pointers']} | {r['replay_mismatches_vs_results']} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=os.path.join(PV, "runs", "20261201"))
    ap.add_argument("--out", default=os.path.join(HERE, "replay"))
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    out = run(a.runs)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "replay_counts.json"), "w", encoding="utf-8") as fh:
        json.dump(out["batches"], fh, indent=1, sort_keys=True)
        fh.write("\n")
    with open(os.path.join(a.out, "replay_counts.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown(out))
    path = os.path.join(a.out, "replay_sample.jsonl")
    rows = keep_labels(sample(out["hits"], seed=a.seed), path)
    with open(path, "w", encoding="utf-8") as fh:
        for s in rows:
            fh.write(json.dumps(s, sort_keys=True, ensure_ascii=True) + "\n")
    print(markdown(out))


if __name__ == "__main__":
    main()

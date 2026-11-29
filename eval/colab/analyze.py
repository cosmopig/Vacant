"""Read one project's Vacant trace (run with the Python that has vacant installed, HOME = the agent's
HOME). Prints JSON: the send-back funnel, and a copy of the project as it was just before the first
send-back (so the oracle can be scored on the counterfactual "without the send-back")."""
from __future__ import annotations

import json
import os
import pathlib
import sys


def main(proj: str, snap_dir: str) -> dict:
    from vacant_network.trace.blame import Trace
    from vacant_network.trace.recorder import Recorder, trace_home
    proj_p = pathlib.Path(proj).resolve()
    chain = None
    root = trace_home() / "projects"
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        c = d / "chain.ndjson"
        if not c.is_file():
            continue
        try:
            first = json.loads(c.open().readline())
        except ValueError:
            continue
        ws = (first.get("payload") or first).get("workspace")
        if ws and pathlib.Path(ws).resolve() == proj_p:
            chain = c
    if chain is None:
        return {"trace": "missing"}
    ev = []
    for line in chain.open():
        try:
            ev.append(json.loads(line))
        except ValueError:          # a torn last line after the run was killed
            pass
    kind = [e.get("type") or e.get("kind") for e in ev]
    pay = [e.get("payload") or e for e in ev]
    reviews = [(i, p) for i, (k, p) in enumerate(zip(kind, pay)) if k == "review"]
    first_cont = next((i for i, p in reviews if p.get("action") == "continue"), None)
    # only the findings actually sent back in each round (a round's `findings` also lists note-only ones)
    sent = [f for _, p in reviews if p.get("action") == "continue" for f in p.get("findings") or []
            if not p.get("sent") or f.get("finding_id") in p["sent"]]
    last = reviews[-1][1] if reviews else {}
    out = {
        "trace": "ok",
        "reviews": [p.get("action") for _, p in reviews],
        "sent_back": first_cont is not None,
        "rounds": sum(1 for _, p in reviews if p.get("action") == "continue"),
        "sent_kinds": sorted({f.get("kind") for f in sent}),
        "sent_brief": [{k: f.get(k) for k in ("kind", "path", "value", "line", "cmd", "outside", "empty", "sub")
                        if f.get(k) is not None} for f in sent][:6],
        "engaged_steps": (sum(1 for k in kind[first_cont + 1:] if k == "step") if first_cont is not None else 0),
        "check_cleared": first_cont is not None and last.get("action") == "allow" and not last.get("left_open"),
        "final_left_open": len(last.get("left_open") or []),
        "final_findings": sorted({f.get("kind") for f in last.get("findings") or []}),
        "error_stop": any(p.get("last_turn_error") or p.get("error_stop") for _, p in reviews),
        "steps": kind.count("step"),
        "pre_snapshot": None,
    }
    if first_cont is not None:
        rec = Recorder(proj_p)
        tr = Trace(rec)
        seq_cut = int(ev[first_cont].get("seq", first_cont)) if isinstance(ev[first_cont], dict) else first_cont
        # the workspace after the last recorded change (a step or an unrecorded change) before the send-back
        before = [t for t in tr.transitions if t.seq < seq_cut and t.after]
        # no change recorded before the send-back: the project still is as it started
        idx = before[-1].after if before else getattr(tr, "initial", None)
        if idx is None:
            return out
        snap = pathlib.Path(snap_dir)
        snap.mkdir(parents=True, exist_ok=True)
        n = 0
        for path in tr.index(idx):
            t = tr.file_text(idx, path)
            if t is None:
                continue
            f = snap / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(t)
            n += 1
        out["pre_snapshot"] = str(snap)
        out["pre_snapshot_files"] = n
    return out


if __name__ == "__main__":
    try:
        print(json.dumps(main(sys.argv[1], sys.argv[2])))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"trace": "error", "error": f"{type(e).__name__}: {e}"[:300]}))
        sys.exit(0)

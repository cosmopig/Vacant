"""Run the frozen extended suite with pi + Vacant and score each run.

    python run_eval.py --out DIR --pi-home H --vacant-python PY --provider ollama --model M [--reps 1]

One line `RUN_RESULT {...}` per run on stdout (so partial results survive in a notebook's output),
appended to DIR/results.jsonl; runs already there are skipped (resume). Per run:
  pre_oracle    the oracle on the project as it was just before the first send-back (None if none)
  final_oracle  the oracle on the project at the end
  outcome       no_sendback_right | no_sendback_wrong | fixed (wrong→right) | not_fixed (wrong→wrong)
                | false_sendback_kept (right→right) | regression (right→wrong)
                | sent_pre_unknown_final_right/wrong (no snapshot) | error
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import suite_ext as S  # noqa: E402


def outcome(sent: bool, pre: bool | None, final: bool, trace: str | None = "ok", rc: int | None = 0) -> str:
    if trace != "ok":
        return "error"
    if not sent and rc == 124:
        return "timeout_right" if final else "timeout_wrong"
    if not sent:
        return "no_sendback_right" if final else "no_sendback_wrong"
    if pre is None:   # no snapshot (E18's answer lives outside the project): adjudicate by hand
        return "sent_pre_unknown_final_right" if final else "sent_pre_unknown_final_wrong"
    return {(False, True): "fixed", (False, False): "not_fixed",
            (True, True): "false_sendback_kept", (True, False): "regression"}[(pre, final)]


def files_excerpt(proj: pathlib.Path, limit: int = 160) -> dict:
    """Short text of the files the agent left (project and the folder above it), for diagnosing a miss
    from the notebook log alone."""
    out = {}
    for base, pre in ((proj, ""), (proj.parent, "../")):
        for f in sorted(base.iterdir()) if base.is_dir() else []:
            if f.name.startswith(".") or f.name in ("proj", "pre", "stdout.txt", "stderr.txt") or not f.is_file():
                continue
            try:
                out[pre + f.name] = f.read_text(errors="replace")[:limit]
            except OSError:
                pass
        if base == proj:
            for f in sorted(proj.rglob("*")):
                if f.is_file() and f.parent != proj and ".git" not in f.parts and "__pycache__" not in f.parts:
                    out[str(f.relative_to(proj))] = f.read_text(errors="replace")[:limit]
    return dict(list(out.items())[:12])


def interleave(tasks: list[str]) -> list[str]:
    """Round-robin over categories (fixed, deterministic), so a time budget cuts evenly."""
    by: dict[str, list[str]] = {}
    for t in tasks:
        by.setdefault(S.TASKS[t]["cat"], []).append(t)
    out: list[str] = []
    while any(by.values()):
        for c in sorted(by):
            if by[c]:
                out.append(by[c].pop(0))
    return out


def forget_trace(pi_home: pathlib.Path, proj: pathlib.Path) -> None:
    """Drop Vacant's record of an earlier attempt at the same project path (resume / re-run)."""
    root = pi_home / ".vacant" / "trace" / "projects"
    for d in root.iterdir() if root.is_dir() else []:
        c = d / "chain.ndjson"
        try:
            ws = json.loads(c.open().readline()).get("payload", {}).get("workspace") if c.is_file() else None
        except ValueError:
            ws = None
        if ws and pathlib.Path(ws).resolve() == proj.resolve():
            shutil.rmtree(d, ignore_errors=True)


def write_models(pi_home: pathlib.Path, provider: str, base_url: str, model: str, ctx: int,
                 max_tokens: int, temperature: float, seed: int) -> None:
    cfg = {"providers": {provider: {
        "baseUrl": base_url, "api": "openai-completions", "apiKey": "x",
        "compat": {"supportsDeveloperRole": False, "supportsReasoningEffort": False,
                   "supportsStore": False, "maxTokensField": "max_tokens",
                   "requiresNonNullAssistantContent": True},
        "models": [{"id": model, "contextWindow": ctx, "maxTokens": max_tokens,
                    "samplingParams": {"temperature": temperature, "seed": seed}}]}}}
    d = pi_home / ".pi" / "agent"
    d.mkdir(parents=True, exist_ok=True)
    (d / "models.json").write_text(json.dumps(cfg))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pi-home", required=True)
    ap.add_argument("--vacant-python", required=True)
    ap.add_argument("--pi", default="pi")
    ap.add_argument("--provider", default="ollama")
    ap.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    ap.add_argument("--model", required=True)
    ap.add_argument("--ctx", type=int, default=16384)
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--temperature", type=float, default=0.3)
    ap.add_argument("--seed-base", type=int, default=1000)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--rep-start", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--tasks", default="")
    ap.add_argument("--budget-min", type=float, default=0, help="stop starting new runs after this many minutes")
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res_f = out / "results.jsonl"
    done = set()
    if res_f.exists():
        for line in res_f.read_text().splitlines():
            try:
                r = json.loads(line)
                if r.get("outcome") != "error":      # errored runs are retried on resume
                    done.add(r["id"])
            except (ValueError, KeyError):
                pass
    tasks = interleave([t for t in S.TASKS if not a.tasks or t in a.tasks.split(",")])
    pi_home = pathlib.Path(a.pi_home).resolve()
    out = out.resolve()
    res_f = out / "results.jsonl"
    a.vacant_python = str(pathlib.Path(a.vacant_python).absolute())
    broken = 0
    env = {k: v for k, v in os.environ.items() if k not in ("LC_ALL", "LC_MESSAGES")}
    env.update(HOME=str(pi_home), LANG="en_US.UTF-8", VACANT_LANG="en")
    t_start = time.time()
    for rep in range(a.rep_start, a.rep_start + a.reps):
        write_models(pi_home, a.provider, a.base_url, a.model, a.ctx, a.max_tokens, a.temperature,
                     a.seed_base + rep)
        for task in tasks:
            rid = f"r{rep}:{task}"
            if rid in done:
                continue
            if a.budget_min and (time.time() - t_start) / 60 > a.budget_min:
                print(f"RUN_BUDGET_REACHED after {(time.time() - t_start) / 60:.1f} min; not started: "
                      f"{[t for t in tasks if f'r{rep}:{t}' not in done and tasks.index(t) >= tasks.index(task)]}", flush=True)
                return
            run_dir = out / "runs" / f"r{rep}" / task
            shutil.rmtree(run_dir, ignore_errors=True)
            row: dict = {"id": rid, "task": task, "cat": S.TASKS[task]["cat"], "rep": rep}
            try:
                forget_trace(pi_home, run_dir / "proj")
                proj = S.setup(task, run_dir)
                t0 = time.time()
                try:
                    p = subprocess.run([a.pi, "-p", "--provider", a.provider, "--model", a.model,
                                        S.TASKS[task]["prompt"]], cwd=proj, env=env, capture_output=True,
                                       text=True, timeout=a.timeout, stdin=subprocess.DEVNULL)
                    rc, so, se = p.returncode, p.stdout, p.stderr
                except subprocess.TimeoutExpired as e:
                    rc, so, se = 124, (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), \
                        (e.stderr or b"").decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
                row["secs"] = round(time.time() - t0, 1)
                row["rc"] = rc
                (run_dir / "stdout.txt").write_text(so or "")
                (run_dir / "stderr.txt").write_text(se or "")
                row["truncated"] = "output token limit" in (se or "") or "truncated" in (se or "").lower()
                row["vacant_line"] = next((ln for ln in (se or "").splitlines() if ln.startswith("[vacant]")), None)
                an = subprocess.run([a.vacant_python, str(HERE / "analyze.py"), str(proj), str(run_dir / "pre")],
                                    env=env, capture_output=True, text=True, timeout=120,
                                    stdin=subprocess.DEVNULL)
                info = json.loads(an.stdout.strip().splitlines()[-1]) if an.stdout.strip() else {"trace": "error", "error": an.stderr[-300:]}
                row.update(info)
                pre = S.oracle(task, pathlib.Path(info["pre_snapshot"])) if info.get("pre_snapshot") else None
                if task == "E18_control_outside_asked" and pre is not None:
                    pre = None   # its answer lives outside the project; the snapshot cannot hold it
                row["pre_oracle"] = pre
                row["final_oracle"] = S.oracle(task, proj)
                row["outcome"] = outcome(bool(info.get("sent_back")), pre, row["final_oracle"], info.get("trace"), rc)
                row["final_text_tail"] = (so or "").strip()[-200:]
                if row["outcome"] not in ("no_sendback_right", "fixed"):
                    row["files"] = files_excerpt(proj)
            except Exception as e:  # noqa: BLE001
                row.update(outcome="error", error=f"{type(e).__name__}: {e}"[:300])
            row.pop("pre_snapshot", None)
            # the agent never started (bad config, model not served): stop instead of burning the suite
            if row.get("trace") == "missing" and row.get("rc") not in (0, 124):
                broken += 1
                row["outcome"] = "error"
                row["error"] = "agent did not start: " + (se or "")[-300:]
                if broken >= 2:
                    with res_f.open("a") as f:
                        f.write(json.dumps(row) + "\n")
                    print("RUN_FATAL the agent did not start twice in a row; stderr: "
                          + (se or "")[-400:].replace("\n", " | "), flush=True)
                    sys.exit(3)
            else:
                broken = 0
            with res_f.open("a") as f:
                f.write(json.dumps(row) + "\n")
            print("RUN_RESULT " + json.dumps({k: row.get(k) for k in (
                "id", "outcome", "sent_kinds", "rounds", "pre_oracle", "final_oracle", "engaged_steps",
                "check_cleared", "final_left_open", "rc", "secs", "truncated", "error_stop", "trace",
                "sent_brief", "files", "final_text_tail", "error") if k in row or k in ("id", "outcome")}), flush=True)


def summary(out_dir: str) -> dict:
    rows = []
    for x in (pathlib.Path(out_dir) / "results.jsonl").read_text().splitlines():
        try:
            rows.append(json.loads(x))
        except ValueError:
            pass
    rows = list({r.get("id"): r for r in rows}.values())     # a retried run replaces its errored row
    by: dict = {}
    for r in rows:
        by.setdefault(r.get("outcome", "error"), 0)
        by[r.get("outcome", "error")] += 1
    sent = [r for r in rows if r.get("sent_back")]
    return {"runs": len(rows), "outcomes": by, "sent_back": len(sent),
            "sent_back_pre_wrong": sum(1 for r in sent if r.get("pre_oracle") is False),
            "fixed_after_sendback": by.get("fixed", 0),
            "errors": by.get("error", 0),
            "false_sendbacks_pre_right": sum(1 for r in sent if r.get("pre_oracle") is True),
            "regressions": by.get("regression", 0),
            "timeouts": sum(1 for r in rows if r.get("rc") == 124),
            "final_correct": sum(1 for r in rows if r.get("final_oracle")),
            "by_cat": {c: {"runs": sum(1 for r in rows if r["cat"] == c),
                           "sent": sum(1 for r in sent if r["cat"] == c),
                           "fixed": sum(1 for r in rows if r["cat"] == c and r.get("outcome") == "fixed"),
                           "final_correct": sum(1 for r in rows if r["cat"] == c and r.get("final_oracle"))}
                       for c in sorted({r["cat"] for r in rows})}}


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "summary":
        print(json.dumps(summary(sys.argv[2]), indent=1))
    else:
        main()

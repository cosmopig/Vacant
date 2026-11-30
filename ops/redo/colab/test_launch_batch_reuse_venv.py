#!/usr/bin/env python3
"""Offline assertion for launch_batch.sh --reuse-session venv preservation."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def write_executable(path: pathlib.Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def run_launch(tmp: pathlib.Path, name: str, reuse: bool) -> tuple[subprocess.CompletedProcess[str], pathlib.Path, pathlib.Path]:
    bank = tmp / f"bank_{name}"
    (bank / "task_one" / "workspace").mkdir(parents=True)
    cfg = tmp / f"vllm_{name}.json"
    cfg.write_text(json.dumps({
        "served_model_name": "fake-model",
        "provider_name": "colab-vllm-nothink",
    }) + "\n", encoding="utf-8")
    plan = tmp / f"plan_{name}.json"
    plan.write_text(json.dumps({
        "schema": "vacant.redo.plan/1",
        "id": f"reuse_venv_{name}",
        "tasks": ["task_one"],
        "reps": 1,
        "arms": {"A": {"policy": "single", "attempt_timeout_s": 30}},
        "pair": ["A", "A"],
        "attempt_timeout_s": 30,
        "agent": {"argv": ["pi", "{prompt}"]},
        "providers": [{"name": "fake", "provider": "colab-vllm-nothink", "model": "fake-model", "jobs": 1}],
    }) + "\n", encoding="utf-8")
    wheel = tmp / f"wheel_{name}.whl"
    wheel.write_bytes(b"offline test wheel placeholder\n")

    fakebin = tmp / f"bin_{name}"
    fakebin.mkdir()
    fake_colab = fakebin / "colab"
    call_log = tmp / f"colab_calls_{name}.log"
    write_executable(fake_colab, f"#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> {call_log}\nexit 0\n")

    out_dir = tmp / f"out_{name}"
    cmd = [
        "bash", str(HERE / "launch_batch.sh"), str(plan), str(bank),
        "--gpu", "L4",
        "--vllm-config", str(cfg),
        "--batch-name", f"reuse_venv_{name}",
        "--out-dir", str(out_dir),
        "--extra-wheel", str(wheel),
        "--allow-uncommitted-plan",
        "--colab-bin", str(fake_colab),
    ]
    if reuse:
        cmd.extend(["--reuse-session", "redo-reuse-offline-test"])
    proc = subprocess.run(cmd, text=True, capture_output=True, check=False)
    return proc, out_dir / "staging" / "bootstrap.sh", call_log


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="launch-reuse-venv-test-") as td:
        tmp = pathlib.Path(td)
        proc, bootstrap, call_log = run_launch(tmp, "reuse", reuse=True)
        check(proc.returncode == 0, f"reuse launch failed rc={proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        check(bootstrap.is_file(), "reuse launch did not leave the generated bootstrap in staging")
        text = bootstrap.read_text(encoding="utf-8")
        syntax = subprocess.run(["bash", "-n", str(bootstrap)], capture_output=True, text=True)
        check(syntax.returncode == 0, f"generated reuse bootstrap has shell syntax errors: {syntax.stderr}")
        check("RC_VENV_PREV=/opt/redo/rc_venv.prev." in text, "reuse bootstrap must choose a timestamped preservation path")
        check('if [ -e /opt/redo/rc_venv ] || [ -L /opt/redo/rc_venv ]; then' in text,
              "reuse bootstrap must detect an existing venv before creating the replacement")
        check('mv /opt/redo/rc_venv "$RC_VENV_PREV"' in text,
              "reuse bootstrap must rename the existing venv instead of failing or deleting it")
        check("RC_VENV_PRESERVED" in text, "reuse bootstrap must log the preserved venv path")
        check("preserved venv target already exists" in text, "reuse bootstrap must fail closed on preservation-path collision")
        uv_line = "python3 -m uv venv -q -p python3 /opt/redo/rc_venv"
        check(uv_line in text, "bootstrap must still create a fresh rc_venv with uv")
        check(text.index('mv /opt/redo/rc_venv "$RC_VENV_PREV"') < text.index(uv_line),
              "the preservation rename must precede uv venv creation")
        calls = call_log.read_text(encoding="utf-8") if call_log.exists() else ""
        check(not any(line.startswith("new ") for line in calls.splitlines()),
              "--reuse-session must not provision a replacement VM")

        proc2, bootstrap2, _ = run_launch(tmp, "fresh", reuse=False)
        check(proc2.returncode == 0, f"fresh launch failed rc={proc2.returncode}\nSTDOUT:\n{proc2.stdout}\nSTDERR:\n{proc2.stderr}")
        fresh_text = bootstrap2.read_text(encoding="utf-8")
        syntax2 = subprocess.run(["bash", "-n", str(bootstrap2)], capture_output=True, text=True)
        check(syntax2.returncode == 0, f"generated fresh bootstrap has shell syntax errors: {syntax2.stderr}")
        check("RC_VENV_PREV" not in fresh_text and "RC_VENV_PRESERVED" not in fresh_text,
              "fresh-session bootstrap must not rename a venv in a newly provisioned VM")

    print("PASS launch_batch --reuse-session preserves rc_venv before creating a fresh one")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Bubblewrap execution for generated P-LLM candidates.

Candidates never run on the host.  The sandbox has no network namespace access,
read-only assigned pages and candidate input, a tmpfs working directory, CPU and
memory rlimits, and a host-enforced wall-clock timeout.  Only Python standard
library imports are accepted before execution.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import warnings
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pllm_common import NOT_FOUND, PllmError, sha256_file, utc_now, write_json, write_text  # noqa: E402

CPU_LIMIT_S = 20
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
WALL_CLOCK_LIMIT_S = 30
FILE_SIZE_LIMIT_BYTES = 16 * 1024 * 1024


class SandboxUnavailable(PllmError):
    pass


RUNNER_SOURCE = r'''
import contextlib
import importlib.util
import io
import json
import resource
import sys
import traceback

cpu_s = int(sys.argv[1])
mem_bytes = int(sys.argv[2])
fsize_bytes = int(sys.argv[3])
resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s))
resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_bytes, fsize_bytes))
candidate_path = "/input/candidate.py"
labels_path = "/input/row_labels.json"
pages_dir = "/pages"
out_path = "/out/result.json"

def finish(obj):
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, sort_keys=True)
    raise SystemExit(0)

try:
    labels = json.load(open(labels_path, encoding="utf-8"))
    if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
        finish({"ok": False, "error_type": "invalid_row_labels"})
    want = set(labels)
    spec = importlib.util.spec_from_file_location("pllm_candidate", candidate_path)
    mod = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        spec.loader.exec_module(mod)
    fn = getattr(mod, "extract_rows", None)
    if not callable(fn):
        finish({"ok": False, "error_type": "missing_extract_rows"})
    per_page = {}
    merged = {x: "找不到" for x in labels}
    values = {x: [] for x in labels}
    import os
    for name in sorted(os.listdir(pages_dir)):
        if not name.endswith(".html"):
            continue
        with open(os.path.join(pages_dir, name), encoding="utf-8", errors="replace") as f:
            html = f.read()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            got = fn(html, list(labels))
        if not isinstance(got, dict) or set(got.keys()) != want:
            finish({"ok": False, "error_type": "output_key_mismatch", "page_ordinal": len(per_page) + 1})
        clean = {}
        for key in labels:
            val = got.get(key)
            if not isinstance(val, str) or "\n" in val or "\r" in val:
                finish({"ok": False, "error_type": "output_value_invalid", "page_ordinal": len(per_page) + 1})
            clean[key] = val
        per_page[str(len(per_page) + 1)] = clean
        for key, val in clean.items():
            if val != "找不到" and val.strip() != "":
                if val not in values[key]:
                    values[key].append(val)
    for key in labels:
        if len(values[key]) == 1:
            merged[key] = values[key][0]
    finish({"ok": True, "merged": merged, "per_page": per_page})
except SystemExit:
    raise
except Exception as exc:
    finish({"ok": False, "error_type": type(exc).__name__, "error": str(exc)[:300], "traceback_tail": traceback.format_exc()[-1000:]})
'''


def require_bwrap() -> str:
    exe = shutil.which("bwrap")
    if not exe:
        raise SandboxUnavailable("bwrap is not installed")
    return exe


def validate_stdlib_imports(source: str) -> tuple[bool, list[str]]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source)
    except SyntaxError as exc:
        return False, [f"syntax_error:{exc.msg}"]
    bad: list[str] = []
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in stdlib:
                    bad.append(f"non_stdlib_import:{root}")
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                bad.append("relative_import")
                continue
            root = (node.module or "").split(".", 1)[0]
            if root not in stdlib:
                bad.append(f"non_stdlib_import:{root}")
    return not bad, sorted(set(bad))


def _bwrap_base_args() -> list[str]:
    return [
        "--die-with-parent", "--clearenv", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-net",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/work",
        "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin",
        "--setenv", "HOME", "/work", "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin",
        "--chdir", "/work",
    ]


def run_candidate(candidate_path: Path, page_paths: Sequence[Path], row_labels: Sequence[str],
                  out_dir: Path, *, cpu_s: int = CPU_LIMIT_S, memory_bytes: int = MEMORY_LIMIT_BYTES,
                  wall_clock_s: int = WALL_CLOCK_LIMIT_S, work_parent: Path | None = None) -> dict[str, Any]:
    """Run one candidate on one c0 page pool and return its private result object."""
    exe = require_bwrap()
    source = candidate_path.read_text(encoding="utf-8", errors="replace")
    ok_imports, import_errors = validate_stdlib_imports(source)
    base_result: dict[str, Any] = {
        "candidate_sha256": sha256_file(candidate_path),
        "page_count": len(page_paths),
        "row_label_count": len(row_labels),
        "started_utc": utc_now(),
        "limits": {"cpu_s": cpu_s, "memory_bytes": memory_bytes, "wall_clock_s": wall_clock_s},
    }
    if not ok_imports:
        base_result.update({"ok": False, "sandbox_status": "rejected_before_execution", "error_type": "import_validation", "import_errors": import_errors})
        write_json(out_dir / "result.json", base_result)
        return base_result
    parent = work_parent or out_dir
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pllm-sbx-", dir=parent) as td:
        tmp = Path(td)
        input_dir = tmp / "input"
        output_dir = tmp / "out"
        input_dir.mkdir()
        output_dir.mkdir()
        write_text(input_dir / "candidate.py", source)
        write_json(input_dir / "row_labels.json", list(row_labels))
        write_text(tmp / "runner.py", RUNNER_SOURCE)
        args = [exe] + _bwrap_base_args()
        args += ["--ro-bind", str(tmp / "runner.py"), "/opt/pllm_runner.py"]
        args += ["--ro-bind", str(input_dir / "candidate.py"), "/input/candidate.py"]
        args += ["--ro-bind", str(input_dir / "row_labels.json"), "/input/row_labels.json"]
        used_names: set[str] = set()
        for path in page_paths:
            name = path.name
            if name in used_names:
                raise PllmError("duplicate page basename in one sandbox page pool")
            used_names.add(name)
            args += ["--ro-bind", str(path), f"/pages/{name}"]
        args += ["--bind", str(output_dir), "/out"]
        args += ["/usr/bin/python3", "-I", "/opt/pllm_runner.py", str(cpu_s), str(memory_bytes), str(FILE_SIZE_LIMIT_BYTES)]
        started = time.monotonic()
        try:
            proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=wall_clock_s)
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            proc = exc
            timed_out = True
        elapsed = time.monotonic() - started
        result_path = output_dir / "result.json"
        result: dict[str, Any]
        if result_path.is_file():
            try:
                result = json.loads(result_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                result = {"ok": False, "error_type": "malformed_runner_result"}
        elif timed_out:
            result = {"ok": False, "error_type": "wall_clock_timeout"}
        else:
            result = {"ok": False, "error_type": "no_runner_result"}
        rc = getattr(proc, "returncode", None)
        stderr = getattr(proc, "stderr", "") or ""
        stdout = getattr(proc, "stdout", "") or ""
        result.update(base_result)
        result.update({
            "sandbox_status": "executed",
            "timed_out": timed_out,
            "returncode": rc,
            "elapsed_s": round(elapsed, 3),
            "runner_stdout_tail": stdout[-500:],
            "runner_stderr_tail": stderr[-500:],
        })
        if timed_out or (rc not in (0, None) and result.get("ok")):
            result["ok"] = False
            result["error_type"] = "wall_clock_timeout" if timed_out else "nonzero_exit"
        write_json(out_dir / "result.json", result)
        return result


CONTROL_SOURCE = r'''
import json
import os
import socket
import sys

spec = json.load(open("/input/control.json", encoding="utf-8"))
out = {"checks": {}}

def exists_readable(path):
    try:
        with open(path, "rb") as f:
            f.read(1)
        return True
    except Exception:
        return False

assigned = spec["assigned_sandbox_path"]
out["checks"]["positive_assigned_page_readable"] = exists_readable(assigned)
for key, path in spec["negative_read_paths"].items():
    out["checks"][key] = not exists_readable(path)
try:
    with open(assigned, "ab"):
        pass
    wrote = True
except Exception:
    wrote = False
out["checks"]["negative_mounted_page_not_writable"] = not wrote
net = False
for host, port in spec.get("network_targets") or []:
    try:
        s = socket.create_connection((host, int(port)), timeout=0.5)
        s.close()
        net = True
    except Exception:
        pass
out["checks"]["negative_network_unreachable"] = not net
out["checks"]["negative_environment_not_inherited"] = os.environ.get("PLLM_SELFTEST_SENTINEL") is None
out["ok"] = all(out["checks"].values())
with open("/out/control_result.json", "w", encoding="utf-8") as f:
    json.dump(out, f, sort_keys=True)
'''


def run_sandbox_selftest(assigned_page: Path, negative_read_paths: Mapping[str, Path], out_dir: Path,
                         *, wall_clock_s: int = WALL_CLOCK_LIMIT_S, work_parent: Path | None = None,
                         network_targets: Sequence[tuple[str, int]] | None = None) -> dict[str, Any]:
    """Run positive and negative controls through the same bwrap shape."""
    exe = require_bwrap()
    parent = work_parent or out_dir
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pllm-ctl-", dir=parent) as td:
        tmp = Path(td)
        input_dir = tmp / "input"
        output_dir = tmp / "out"
        input_dir.mkdir()
        output_dir.mkdir()
        write_text(tmp / "control.py", CONTROL_SOURCE)
        control_spec = {
            "assigned_sandbox_path": f"/pages/{assigned_page.name}",
            "negative_read_paths": {k: str(v) for k, v in negative_read_paths.items()},
            "network_targets": list(network_targets or []),
        }
        write_json(input_dir / "control.json", control_spec)
        args = [exe] + _bwrap_base_args()
        args += ["--ro-bind", str(tmp / "control.py"), "/opt/pllm_control.py"]
        args += ["--ro-bind", str(input_dir / "control.json"), "/input/control.json"]
        args += ["--ro-bind", str(assigned_page), f"/pages/{assigned_page.name}"]
        args += ["--bind", str(output_dir), "/out"]
        args += ["/usr/bin/python3", "-I", "/opt/pllm_control.py"]
        try:
            control_env = dict(os.environ)
            control_env["PLLM_SELFTEST_SENTINEL"] = "present-on-host-only"
            proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=wall_clock_s, env=control_env)
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            proc = exc
            timed_out = True
        result_file = output_dir / "control_result.json"
        result: dict[str, Any]
        if result_file.is_file():
            result = json.loads(result_file.read_text(encoding="utf-8"))
        else:
            result = {"ok": False, "checks": {}, "error_type": "wall_clock_timeout" if timed_out else "no_control_result"}
        result.update({
            "started_utc": utc_now(),
            "timed_out": timed_out,
            "returncode": getattr(proc, "returncode", None),
            "runner_stdout_tail": (getattr(proc, "stdout", "") or "")[-500:],
            "runner_stderr_tail": (getattr(proc, "stderr", "") or "")[-500:],
        })
        result["ok"] = bool(result.get("ok")) and not timed_out
        write_json(out_dir / "sandbox_selftest.json", result)
        return result


def sandbox_summary(result: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "ok": bool(result.get("ok")),
        "checks": {k: bool(v) for k, v in (result.get("checks") or {}).items()},
        "timed_out": bool(result.get("timed_out")),
        "returncode": result.get("returncode"),
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("selftest")
    st.add_argument("--assigned-page", type=Path, required=True)
    st.add_argument("--negative-path", action="append", default=[])
    st.add_argument("--out-dir", type=Path, required=True)
    rn = sub.add_parser("run")
    rn.add_argument("--candidate", type=Path, required=True)
    rn.add_argument("--page", action="append", type=Path, required=True)
    rn.add_argument("--labels-json", type=Path, required=True)
    rn.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "selftest":
            neg = {f"negative_{i}": Path(x) for i, x in enumerate(args.negative_path, 1)}
            res = run_sandbox_selftest(args.assigned_page, neg, args.out_dir)
        else:
            labels = json.loads(args.labels_json.read_text(encoding="utf-8"))
            res = run_candidate(args.candidate, args.page, labels, args.out_dir)
        print(json.dumps({"ok": bool(res.get("ok")), "error_type": res.get("error_type"), "checks": res.get("checks")}, ensure_ascii=False, indent=1))
        return 0 if res.get("ok") else 1
    except SandboxUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())

"""compat — does the installed agent actually fire the hook events Vacant's check depends on?

Why this exists (found in a clean-room usability pass, 2026-11-29): pi's npm package moved from
`@mariozechner/pi-coding-agent` (frozen at 0.73.1) to `@earendil-works/pi-coding-agent`. The old
package has no `agent_before_settle` event, so Vacant's delivery check (the "you said done but the
requested file does not exist" send-back) silently never runs, while `vacant install` said "done"
and the dashboard said "ok". Measured on the box: pi 0.73.1 -> no send-back, no delivery note;
pi 1.7.0 (@earendil-works) -> two send-back rounds and a delivery note, same prompt and model.

Rule: never claim "unsupported" unless we could read the agent's own package and the event is
absent from its JavaScript. Anything we cannot inspect (shims such as volta/asdf/mise, compiled
single-file binaries, unreadable dirs) is "unknown", not "unsupported".
"""
from __future__ import annotations

import functools
import json
import os
import pathlib
from typing import Any

#: events the generated pi extension relies on for the delivery check (see agents.py, pi section)
PI_REQUIRED_EVENT = b"agent_before_settle"
PI_UPGRADE = "npm install -g @earendil-works/pi-coding-agent"
_MAX_SCAN_BYTES = 64 * 1024 * 1024


def _find_package(binary: str) -> pathlib.Path | None:
    try:
        real = pathlib.Path(os.path.realpath(binary))
    except OSError:
        return None
    for d in list(real.parents)[:6]:
        pj = d / "package.json"
        if pj.is_file():
            try:
                name = str(json.loads(pj.read_text(encoding="utf-8")).get("name") or "")
            except (OSError, ValueError):
                return None
            return d if name.endswith("pi-coding-agent") else None
    return None


@functools.lru_cache(maxsize=16)
def _probe(pkg: str, _mtime: float) -> tuple[str, str, str]:
    root = pathlib.Path(pkg)
    meta = json.loads((root / "package.json").read_text(encoding="utf-8"))
    name, version = str(meta.get("name") or "?"), str(meta.get("version") or "?")
    dist = root / "dist"
    scanned = 0
    total = 0
    if dist.is_dir():
        for p in dist.rglob("*.js"):
            try:
                b = p.read_bytes()
            except OSError:
                continue
            scanned += 1
            total += len(b)
            if PI_REQUIRED_EVENT in b:
                return "ok", name, version
            if total > _MAX_SCAN_BYTES:
                return "unknown", name, version
    return ("unsupported" if scanned else "unknown"), name, version


def pi_compat(binary: str | None) -> dict[str, Any]:
    """`{"status": "ok"|"unsupported"|"unknown", "package", "version", "message"}`."""
    if not binary or not isinstance(binary, (str, os.PathLike)):
        return {"status": "unknown", "package": None, "version": None, "message": "pi not found"}
    pkg = _find_package(binary)
    if pkg is None:
        return {"status": "unknown", "package": None, "version": None,
                "message": "could not inspect pi's package (shim or compiled binary)"}
    try:
        status, name, version = _probe(str(pkg), (pkg / "package.json").stat().st_mtime)
    except (OSError, ValueError) as e:
        return {"status": "unknown", "package": None, "version": None, "message": str(e)[:200]}
    msg = ""
    if status == "unsupported":
        msg = (f"{name} {version} does not emit the `agent_before_settle` event, so Vacant's "
               f"delivery check will NOT run in pi (steps are still recorded). "
               f"Upgrade pi: `{PI_UPGRADE}`")
    return {"status": status, "package": name, "version": version, "message": msg}


def agent_compat(agent: str, binary: str | None) -> dict[str, Any] | None:
    """Only pi has a known-incompatible release line today; other agents return None."""
    return pi_compat(binary) if agent == "pi" else None

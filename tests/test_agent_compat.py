"""pi 相容性偵測（2026-11-29 clean-room 可用性稽核）：舊的 @mariozechner/pi-coding-agent（停在 0.73.1）
沒有 `agent_before_settle`，交件檢查永遠不會跑，但 install 說 done、dashboard 說 ok。

規則：讀得到 pi 自己的套件、且 JS 裡沒有那個事件 ⇒ unsupported；讀不到 ⇒ unknown（絕不誤報）。
"""
import json
import os
import pathlib

import pytest

from vacant_network.adapters import cli as acli
from vacant_network.adapters import compat


def _fake_pi(root: pathlib.Path, name: str, version: str, js: str) -> pathlib.Path:
    pkg = root / "lib" / "node_modules" / name
    (pkg / "dist" / "core").mkdir(parents=True)
    (pkg / "package.json").write_text(json.dumps({"name": name, "version": version}))
    (pkg / "dist" / "cli.js").write_text("#!/usr/bin/env node\nconsole.log('pi')\n")
    (pkg / "dist" / "core" / "agent-session.js").write_text(js)
    (pkg / "dist" / "core" / "agent-session.js").chmod(0o644)
    bindir = root / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    os.symlink(pkg / "dist" / "cli.js", bindir / "pi")
    (pkg / "dist" / "cli.js").chmod(0o755)
    return bindir / "pi"


def test_old_pi_package_without_the_settle_event_is_unsupported(tmp_path):
    pi = _fake_pi(tmp_path, "@mariozechner/pi-coding-agent", "0.73.1", "emit('agent_end')")
    r = compat.pi_compat(str(pi))
    assert r["status"] == "unsupported"
    assert r["version"] == "0.73.1"
    assert compat.PI_UPGRADE in r["message"]


def test_current_pi_package_with_the_settle_event_is_ok(tmp_path):
    pi = _fake_pi(tmp_path, "@earendil-works/pi-coding-agent", "1.7.0",
                  "await this.emit('agent_before_settle', ev)")
    assert compat.pi_compat(str(pi))["status"] == "ok"


def test_uninspectable_pi_is_unknown_never_unsupported(tmp_path):
    shim = tmp_path / "shim" / "pi"            # e.g. volta / asdf / a compiled single binary
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\nexec real-pi \"$@\"\n")
    assert compat.pi_compat(str(shim))["status"] == "unknown"
    assert compat.pi_compat(None)["status"] == "unknown"
    assert compat.agent_compat("claude", "/usr/bin/claude") is None


def test_install_warns_loudly_and_does_not_just_say_done_on_an_old_pi(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VACANT_HOME", str(tmp_path / "vh"))
    for k in ("PI_CODING_AGENT_DIR", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(k, raising=False)
    pi = _fake_pi(tmp_path / "npm", "@mariozechner/pi-coding-agent", "0.73.1", "emit('agent_end')")
    monkeypatch.setenv("PATH", f"{pi.parent}{os.pathsep}{os.environ.get('PATH', '')}")
    assert acli.main(["install", "--agents", "pi"]) == 0
    out = capsys.readouterr()
    assert "WARNING pi:" in out.err and "agent_before_settle" in out.err
    assert "[vacant install] done." not in out.out
    assert "delivery check cannot run on: pi" in out.out
    st = acli.status()["pi"]
    assert st["compat"]["status"] == "unsupported"
    from vacant_network.statusboard import install_status
    row = [a for a in install_status()["agents"] if a["name"] == "pi"][0]
    assert row["health"] == "unsupported_version"

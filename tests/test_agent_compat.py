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
    assert "the delivery check cannot run on: pi" in out.out
    st = acli.status()["pi"]
    assert st["compat"]["status"] == "unsupported"
    from vacant_network.statusboard import install_status
    row = [a for a in install_status()["agents"] if a["name"] == "pi"][0]
    assert row["health"] == "unsupported_version"


def test_top_level_help_lists_the_current_journey_and_version_works(capsys):
    from vacant_network import __version__
    from vacant_network.cli import main
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    for cmd in ("install", "dashboard", "uninstall", "contract", "check", "submit", "release", "do",
                "demo gate", "trace show"):
        assert f"  {cmd}" in out
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"vacant-network {__version__}"


def test_top_level_help_has_no_banned_terms():
    from tests.test_cleanroom_blockers import _scan
    from vacant_network.cli import _TOP_HELP
    assert _scan(_TOP_HELP, "vacant --help") == []


def test_release_with_a_file_path_explains_what_artifact_means(tmp_path, monkeypatch, capsys):
    from vacant_network.intake.cli import main
    monkeypatch.chdir(tmp_path)
    (tmp_path / "report.md").write_text("x")
    assert main(["release", "--artifact", "report.md"]) == 2
    err = capsys.readouterr().err
    assert "is a file path" in err and "vacant submit" in err


def test_nested_dist_package_json_does_not_hide_pi(tmp_path):
    pi = _fake_pi(tmp_path, "@mariozechner/pi-coding-agent", "0.73.1", "emit('agent_end')")
    (pathlib.Path(os.path.realpath(pi)).parent / "package.json").write_text('{"type": "module"}')
    assert compat.pi_compat(str(pi))["status"] == "unsupported"
    assert "npm uninstall -g @mariozechner/pi-coding-agent" in compat.pi_compat(str(pi))["message"]


def test_unreadable_js_means_unknown_not_unsupported(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    pi = _fake_pi(tmp_path, "@mariozechner/pi-coding-agent", "0.73.2", "emit('agent_end')")
    js = pathlib.Path(os.path.realpath(pi)).parent / "core" / "agent-session.js"
    js.chmod(0)
    try:
        assert compat.pi_compat(str(pi))["status"] == "unknown"
    finally:
        js.chmod(0o644)


def test_empty_or_huge_artifact_values_get_the_plain_error(tmp_path, monkeypatch, capsys):
    from vacant_network.intake.cli import main
    monkeypatch.chdir(tmp_path)
    assert main(["release", "--artifact", ""]) == 2
    assert main(["release", "--artifact", "x" * 5000]) == 2
    assert "not an artifact id" in capsys.readouterr().err


def test_help_subcommand_routes_to_that_commands_help(capsys):
    from vacant_network.cli import main
    with pytest.raises(SystemExit) as e:
        main(["help", "install"])
    assert e.value.code == 0
    assert "--agents" in capsys.readouterr().out


def test_adapters_reports_missing_hook_python_and_last_check(tmp_path, monkeypatch, capsys):
    import time
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VACANT_HOME", str(tmp_path / "vh"))
    for k in ("PI_CODING_AGENT_DIR", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(k, raising=False)
    assert acli.main(["install", "--agents", "pi", "--force"]) == 0
    ext = home / ".pi" / "agent" / "extensions" / "vacant.ts"
    st = acli.status()["pi"]
    assert st["hook_python"]["exists"] is True and st["last_check"] is None
    ev = tmp_path / "vh" / "intake" / "hooks" / "events.jsonl"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps({"ts": time.time() - 120, "agent": "pi", "event": "stop", "kind": "stop"}) + "\n")
    ext.write_text(ext.read_text().replace(st["hook_python"]["path"], "/nonexistent/venv/bin/python"))
    capsys.readouterr()
    acli.main(["adapters"])
    out = capsys.readouterr().out
    assert "last delivery check: 2 min ago" in out
    assert "hook python: MISSING (/nonexistent/venv/bin/python)" in out
    assert "run `vacant install` again" in out

"""`vacant uninstall` 的可執行防呆（2026-12-04 隔離測試的七條發現）。

每一條先在 0.9.2 的程式上紅，修好之後綠。全部在假 HOME（tmp_path）底下跑：
不裝 systemd／launchd 服務（possess 用 skip_service），不跑 agent，不碰網路。
"""
from __future__ import annotations

import io
import json
import pathlib
import contextlib

import pytest

from vacant_network.adapters import cli as ACLI
from vacant_network.adapters import install as INS
from vacant_network.vrun import possess


PORT = 18790


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    for v in ("VACANT_HOME", "VACANT_POSSESS_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME",
              "PI_CODING_AGENT_DIR", "XDG_CONFIG_HOME", "OPENCODE_CONFIG_CONTENT",
              "VACANT_POSSESS_CODEX_SANDBOX"):
        monkeypatch.delenv(v, raising=False)
    # possess.uninstall 會掃 gateshim 的 per-run 目錄；測試裡不碰這台機器上真的那些
    from vacant_network.vrun import gateshim
    monkeypatch.setattr(gateshim, "sweep_cfg_dirs", lambda **_: {"skipped": "test"})
    return h


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = ACLI.main(argv)
    return rc, out.getvalue(), err.getvalue()


def possess_install(h: pathlib.Path, agents, **kw):
    kw.setdefault("skip_path", True)
    return possess.install(home=h, port=PORT, agents=agents, probe_shell=False,
                           skip_service=True, startable_probe=False,
                           gate_reach_probe=False, **kw)


def seed(h: pathlib.Path) -> dict[str, bytes]:
    files = {
        ".claude/settings.json": json.dumps({"model": "sonnet"}, indent=2).encode() + b"\n",
        ".codex/config.toml": b'model = "gpt-5"\n\n[projects."/tmp/x"]\ntrust_level = "trusted"\n',
        ".bashrc": b"# mine\nexport FOO=1\n",
    }
    for rel, data in files.items():
        p = h / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return files


def vacant_traces(h: pathlib.Path) -> list[str]:
    """四個 agent 的設定檔與 shell rc 裡還留著的 Vacant 痕跡。"""
    hits = []
    for rel in (".claude/settings.json", ".codex/config.toml", ".config/opencode/opencode.json",
                ".pi/agent/models.json", ".bashrc", ".profile", ".zshrc"):
        p = h / rel
        if p.is_file():
            t = p.read_text(encoding="utf-8")
            for needle in (INS.MARKER, possess.BEGIN_MARK, f"127.0.0.1:{PORT}"):
                if needle in t:
                    hits.append(f"{rel}: {needle}")
    return hits


# ── 1. --observe-model 之後 uninstall 把掛鉤還原回來 ─────────────────

def test_1_observe_model_uninstall_leaves_no_hooks(home):
    seed(home)
    rc, _, _ = run(["install", "--force", "--agents", "claude,codex"])
    assert rc == 0
    possess_install(home, ["claude", "codex"])          # = `--observe-model` 的第二步
    rc, out, err = run(["uninstall"])
    assert vacant_traces(home) == [], (out, err)
    assert rc == 0, (out, err)


def test_1_reverse_order_possess_first_then_adapters(home):
    seed(home)
    possess_install(home, ["claude", "codex"])
    assert run(["install", "--force", "--agents", "claude,codex"])[0] == 0
    rc, out, err = run(["uninstall"])
    assert vacant_traces(home) == [], (out, err)
    assert rc == 0, (out, err)


def test_1_final_check_fails_when_hooks_remain(home):
    """清單已經空了、設定檔裡卻還有帶標記的掛鉤 ⇒ 不可以回報成功。"""
    p = home / ".claude" / "settings.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": f"python -m vacant_network hook claude stop  # {INS.MARKER}"}]}]}}))
    rc, out, err = run(["uninstall"])
    assert rc != 0
    assert "settings.json" in (out + err)


# ── 2. possess 裝完之後使用者改了設定檔 ⇒ 改動不可以被整檔蓋掉 ─────────

def test_2_user_edits_after_possess_install_survive_uninstall(home):
    seed(home)
    possess_install(home, ["claude", "codex"], skip_path=False)
    s = home / ".claude" / "settings.json"
    d = json.loads(s.read_text())
    d["permissions"] = {"allow": ["Bash(ls)"]}
    s.write_text(json.dumps(d, indent=2) + "\n")
    c = home / ".codex" / "config.toml"
    c.write_text(c.read_text() + '\n[profiles.mine]\nmodel = "o5"\n')
    b = home / ".bashrc"
    b.write_text(b.read_text() + "alias ll='ls -l'\n")
    rc, out, err = run(["uninstall"])
    assert json.loads(s.read_text()).get("permissions") == {"allow": ["Bash(ls)"]}
    assert "[profiles.mine]" in c.read_text()
    assert "alias ll='ls -l'" in b.read_text()
    assert vacant_traces(home) == [], (out, err)
    assert 'model = "gpt-5"' in c.read_text()
    assert rc == 0, (out, err)


def test_2_unchanged_files_still_restore_byte_for_byte(home):
    before = seed(home)
    possess_install(home, ["claude", "codex"], skip_path=False)
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    for rel, data in before.items():
        assert (home / rel).read_bytes() == data, rel


def test_2_unrevertable_edit_is_kept_and_exit_is_nonzero(home):
    """hermes 的設定是行導向改寫、原本那幾行被拿掉了；使用者之後又改過 ⇒ 不敢合併：
    檔案原樣留著（不蓋備份），結束碼非零，告訴人備份在哪。"""
    p = home / ".hermes" / "config.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("model:\n  default: hermes-4\n  provider: openrouter\n")
    possess_install(home, ["hermes"])
    p.write_text(p.read_text() + "tools:\n  enabled: true\n")
    edited = p.read_text()
    rc, out, err = run(["uninstall"])
    assert p.read_text() == edited
    assert rc != 0
    assert "config.yaml" in (out + err)


# ── 3. 只 pip uninstall：文件與安裝訊息都要先講 `vacant uninstall` ─────

DOC_SENTENCES = {
    "README.md": "移除套件之前先跑 `vacant uninstall`",
    "README.en.md": "Run `vacant uninstall` before removing the package",
    "CHANGELOG.md": "Run `vacant uninstall` before removing the package",
    "docs/KNOWN_LIMITS_0.9.2.md": "Run `vacant uninstall` before removing the package",
}


@pytest.mark.parametrize("rel", sorted(DOC_SENTENCES))
def test_3_docs_say_uninstall_before_removing_package(rel):
    root = pathlib.Path(__file__).resolve().parents[1]
    assert DOC_SENTENCES[rel] in (root / rel).read_text(encoding="utf-8")


def test_3_install_message_says_uninstall_before_pip(home):
    seed(home)
    rc, out, _ = run(["install", "--force", "--agents", "claude"])
    assert rc == 0
    assert "before `pip uninstall`" in out


# ── 4. ~/.vacant 不刪；訊息要照實寫；--purge ────────────────────────

def test_4_install_message_does_not_claim_uninstall_removes_everything(home):
    seed(home)
    _, out, _ = run(["install", "--force", "--agents", "claude"])
    assert "remove everything with `vacant uninstall`" not in out


def test_4_uninstall_says_what_stays(home):
    seed(home)
    run(["install", "--force", "--agents", "claude"])
    (home / ".vacant" / "keys").mkdir(parents=True)
    rc, out, err = run(["uninstall"])
    assert rc == 0
    assert "--purge" in out and str(home / ".vacant") in out


def test_4_purge_lists_then_removes_vacant_home(home):
    seed(home)
    run(["install", "--force", "--agents", "claude"])
    (home / ".vacant" / "intake" / "keys").mkdir(parents=True)          # 金鑰真正的位置
    (home / ".vacant" / "intake" / "keys" / "k.pem").write_text("secret")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert "intake" in out
    assert not (home / ".vacant").exists()


def test_4_purge_without_yes_only_lists(home, monkeypatch):
    seed(home)
    run(["install", "--force", "--agents", "claude"])
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    rc, out, err = run(["uninstall", "--purge"])
    assert (home / ".vacant").exists()
    assert rc != 0


# ── 5. 空目錄殘留 ───────────────────────────────────────────────────

def _dirs(h: pathlib.Path) -> set[str]:
    return {str(p.relative_to(h)) for p in h.rglob("*") if p.is_dir()
            and not str(p.relative_to(h)).startswith(".vacant")}


def test_5_no_empty_dirs_left_behind(home):
    (home / ".bashrc").write_text("# mine\n")
    before = _dirs(home)
    rc, _, _ = run(["install", "--force", "--skill"])
    assert rc == 0
    possess_install(home, ["claude", "codex"], skip_path=False)
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    assert _dirs(home) - before == set()


# ── 6. 被改過的 vacant.js 不可以變成沒人追蹤的掛鉤 ─────────────────────

def test_6_modified_plugin_stays_tracked_and_exit_nonzero(home):
    rc, _, _ = run(["install", "--force", "--agents", "opencode"])
    assert rc == 0
    js = home / ".config" / "opencode" / "plugin" / "vacant.js"
    js.write_text(js.read_text() + "\n// my tweak\n")
    rc, out, err = run(["uninstall"])
    assert rc != 0
    assert js.is_file()
    assert INS.Manifest().ops("opencode"), "the modified plugin was dropped from the manifest"
    rc, out, err = run(["uninstall", "--remove-modified"])
    assert rc == 0, (out, err)
    assert not js.exists()


# ── 7. 雜項 ─────────────────────────────────────────────────────────

def test_7_uninstall_when_never_installed_creates_nothing(home):
    rc, _, _ = run(["uninstall"])
    assert rc == 0
    assert not (home / ".vacant").exists()


def test_7_unknown_agent_name_is_an_error(home):
    rc, _, err = run(["uninstall", "--agents", "bogus"])
    assert rc == 2
    assert "bogus" in err


def test_7_systemd_unit_removal_reloads_daemon(home, monkeypatch):
    possess_install(home, ["claude"])
    sp = possess.state_home(home) / "state.json"
    st = json.loads(sp.read_text())
    st["service"] = {"backend": "systemd", "changes": []}
    sp.write_text(json.dumps(st))
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""

    monkeypatch.setattr(possess.subprocess, "run", lambda argv, **kw: calls.append(list(argv)) or R())
    monkeypatch.setattr(possess.shutil, "which", lambda n: "/usr/bin/" + n)
    possess.uninstall(home=home)
    assert ["systemctl", "--user", "daemon-reload"] in calls


@pytest.mark.parametrize("rel", ["README.md", "README.en.md"])
def test_7_readme_does_not_say_plain_install_adds_a_skill(rel):
    root = pathlib.Path(__file__).resolve().parents[1]
    for line in (root / rel).read_text(encoding="utf-8").splitlines():
        if line.startswith("vacant install ") and "#" in line and "--skill" not in line:
            assert "技能" not in line and "skill" not in line, line


# ── 3b. 只移除套件之後：掛鉤印一行固定訊息、結束碼照舊非零（vacant-hope 2026-12-04 決定，不做靜默）──

import os
import subprocess
import sys

from vacant_network.adapters import agents as A

GONE_MSG = "Vacant 已移除但掛鉤還在"


def _fake_python(tmp_path, body: str) -> pathlib.Path:
    p = tmp_path / "fakebin" / "python3"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("#!/bin/sh\n" + body + "\n")
    p.chmod(0o755)
    return p


def _hook_cmd(monkeypatch, python: pathlib.Path, pkg: pathlib.Path, agent="claude", event="stop") -> str:
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setattr(A, "_package_dir", lambda: str(pkg), raising=False)
    return A.hook_command(agent, event)


def _sh(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", cmd], input="{}", capture_output=True, text=True, timeout=30,
                          env={"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"]})


def test_3b_pip_uninstalled_module_missing_prints_fixed_message(home, tmp_path, monkeypatch):
    py = _fake_python(tmp_path, 'echo "No module named vacant_network" >&2; exit 1')
    cmd = _hook_cmd(monkeypatch, py, tmp_path / "gone")
    r = _sh(cmd)
    assert r.returncode != 0
    assert GONE_MSG in r.stderr and "vacant uninstall" in r.stderr and INS.MARKER in r.stderr
    assert str(home / ".claude" / "settings.json") in r.stderr


def test_3b_pipx_uninstalled_python_missing_prints_fixed_message(home, tmp_path, monkeypatch):
    cmd = _hook_cmd(monkeypatch, tmp_path / "venv" / "bin" / "python3", tmp_path / "gone",
                    agent="codex", event="Stop")
    r = _sh(cmd)
    assert r.returncode != 0
    assert GONE_MSG in r.stderr
    assert str(home / ".codex" / "config.toml") in r.stderr


def test_3b_installed_hook_runs_unchanged_and_keeps_exit_code(home, tmp_path, monkeypatch):
    """裝著的時候：照舊 exec 同一個 argv，結束碼原樣傳回（Claude 的 2＝擋下，不可以被包裝吃掉）。"""
    py = _fake_python(tmp_path, 'echo "ARGS $*"; exit 2')
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    cmd = _hook_cmd(monkeypatch, py, pkg)
    r = _sh(cmd)
    assert r.returncode == 2
    assert "ARGS -m vacant_network hook claude stop" in r.stdout
    assert GONE_MSG not in r.stderr
    assert cmd.rstrip().endswith(f"# {INS.MARKER}")


def test_3b_hooks_installed_by_092_format_are_removed_by_new_uninstall(home, monkeypatch):
    """0.9.2 已經裝出去的掛鉤（沒有包裝的舊格式）：新版 `vacant uninstall` 照樣拆得掉。"""
    import shlex
    seed(home)

    def old_hook_command(agent, event):          # 0.9.2 的 hook_command，逐字
        return shlex.join([sys.executable, "-m", "vacant_network", "hook", agent, event]) + f"  # {INS.MARKER}"

    monkeypatch.setattr(A, "hook_command", old_hook_command)
    assert run(["install", "--force", "--agents", "claude,codex"])[0] == 0
    assert "if [" not in (home / ".claude" / "settings.json").read_text()
    monkeypatch.undo()                           # 換回新版程式，但 HOME 等也被還原 ⇒ 重新設定
    monkeypatch.setenv("HOME", str(home))
    for v in ("VACANT_HOME", "VACANT_POSSESS_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(v, raising=False)
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    assert vacant_traces(home) == []


# ── 第二輪（獨立查證 2026-12-04 指出的缺口）──────────────────────────

def test_r2_purge_refuses_when_vacant_home_is_home(home, monkeypatch):
    seed(home)
    monkeypatch.setenv("VACANT_HOME", str(home))
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    # 第三輪設計：只刪 Vacant 建的頂層項目 ⇒ 家目錄本身與使用者的檔一律留著
    assert rc == 0, (out, err)
    assert (home / ".bashrc").read_text() == "# mine\nexport FOO=1\n"
    assert (home / ".codex" / "config.toml").is_file()
    assert home.is_dir() and not (home / "adapters").exists()
    assert ".bashrc" in out                                    # 列在留下的項目裡


def test_r2_purge_refuses_symlinked_data_dir_without_traceback(home, tmp_path, monkeypatch):
    real = tmp_path / "realdata"
    real.mkdir()
    (home / ".vacant").symlink_to(real)
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0
    assert "Traceback" not in err
    assert "symbolic link" in err
    assert real.is_dir() and (real / "adapters" / "install.json").is_file()


def test_r2_purge_with_agents_is_refused_before_doing_anything(home):
    seed(home)
    assert run(["install", "--force", "--agents", "claude,codex"])[0] == 0
    rc, out, err = run(["uninstall", "--agents", "claude", "--purge", "--yes"])
    assert rc == 2
    assert INS.Manifest().ops("claude") and INS.Manifest().ops("codex")
    assert INS.MARKER in (home / ".claude" / "settings.json").read_text()


def test_r2_purge_refused_while_possess_state_remains(home):
    p = home / ".hermes" / "config.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("model:\n  default: hermes-4\n")
    possess_install(home, ["hermes"])
    p.write_text(p.read_text() + "tools:\n  enabled: true\n")      # 合併不了 ⇒ possess 拆不乾淨
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0
    assert (possess.state_home(home) / "state.json").is_file()


def test_r2_purge_also_handles_possess_home_outside_data_dir(home, tmp_path, monkeypatch):
    ph = tmp_path / "possess_elsewhere"
    monkeypatch.setenv("VACANT_POSSESS_HOME", str(ph))
    seed(home)
    possess_install(home, ["claude"])
    assert ph.is_dir()
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert str(ph) in out
    assert not ph.exists()


def test_r2_codex_marked_value_changed_by_user_is_not_reverted(home):
    seed(home)
    possess_install(home, ["codex"])
    c = home / ".codex" / "config.toml"
    t = c.read_text().replace('model_provider = "vacant"', 'model_provider = "azure"', 1)
    assert 'model_provider = "azure"' in t
    c.write_text(t)
    rc, out, err = run(["uninstall"])
    assert 'model_provider = "azure"' in c.read_text()
    assert rc != 0
    assert "original bytes restored" not in out


def test_r2_user_line_inside_possess_block_is_not_dropped(home):
    seed(home)
    possess_install(home, ["claude"], skip_path=False)
    b = home / ".bashrc"
    t = b.read_text().replace(possess.END_MARK, "export MINE=1\n" + possess.END_MARK, 1)
    b.write_text(t)
    rc, out, err = run(["uninstall"])
    assert "export MINE=1" in b.read_text()
    assert rc != 0
    assert "original bytes restored" not in out


def test_r2_endpoint_match_checks_the_port_boundary(home):
    seed(home)
    possess_install(home, ["claude"])
    s = home / ".claude" / "settings.json"
    d = json.loads(s.read_text())
    d["env"]["MY_OTHER_URL"] = f"http://127.0.0.1:{PORT}1/v1"      # 別的埠，前綴剛好一樣
    s.write_text(json.dumps(d, indent=2) + "\n")
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    after = json.loads(s.read_text())
    assert after["env"]["MY_OTHER_URL"] == f"http://127.0.0.1:{PORT}1/v1"
    assert "ANTHROPIC_BASE_URL" not in after.get("env", {})


def test_r2_old_manifest_without_created_dirs_still_uninstalls(home):
    """0.9.2 的清單沒有 created_dirs：照樣拆得掉（空目錄會留下，CHANGELOG 有寫）。"""
    seed(home)
    assert run(["install", "--force", "--agents", "claude,opencode"])[0] == 0
    mp = INS.state_root() / "install.json"
    data = json.loads(mp.read_text())
    for a in data["agents"].values():
        for op in a["ops"]:
            op.pop("created_dirs", None)
    mp.write_text(json.dumps(data))
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    assert vacant_traces(home) == []
    assert not (home / ".config" / "opencode" / "plugin" / "vacant.js").exists()


def test_r2_remove_modified_keeps_a_copy_of_the_edited_file(home):
    assert run(["install", "--force", "--agents", "opencode"])[0] == 0
    js = home / ".config" / "opencode" / "plugin" / "vacant.js"
    edited = js.read_text() + "\n// my tweak 42\n"
    js.write_text(edited)
    rc, out, err = run(["uninstall", "--remove-modified"])
    assert rc == 0, (out, err)
    copies = [p for p in (INS.state_root() / "backups").glob("vacant.js.*.bak")]
    assert any(p.read_text() == edited for p in copies), copies


def test_r2_hook_passes_stdin_through(home, tmp_path, monkeypatch):
    py = _fake_python(tmp_path, "cat; exit 0")
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    cmd = _hook_cmd(monkeypatch, py, pkg)
    r = subprocess.run(["sh", "-c", cmd], input='{"hook_event_name":"Stop","x":1}', capture_output=True,
                       text=True, timeout=30, env={"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"]})
    assert r.returncode == 0
    assert '"x":1' in r.stdout


@pytest.mark.parametrize("weird", ["sp ace", "q'uote", 'dq"x', "dollar$HOME", "semi;colon", "back`tick`"])
def test_r2_hook_survives_weird_paths(home, tmp_path, monkeypatch, weird):
    d = tmp_path / weird
    py = d / "bin" / "python3"
    py.parent.mkdir(parents=True)
    py.write_text('#!/bin/sh\necho "RAN $1 $2"\nexit 3\n')
    py.chmod(0o755)
    pkg = d / "pkg dir"
    pkg.mkdir()
    cmd = _hook_cmd(monkeypatch, py, pkg)
    r = _sh(cmd)
    assert r.returncode == 3 and "RAN -m vacant_network" in r.stdout, (r.stdout, r.stderr)
    import shutil as _sh_
    _sh_.rmtree(pkg)
    py.unlink()
    r = _sh(cmd)
    assert r.returncode == 1 and GONE_MSG in r.stderr, (r.stdout, r.stderr)


def test_r2_package_present_but_python_gone_prints_fixed_message(home, tmp_path, monkeypatch):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    cmd = _hook_cmd(monkeypatch, tmp_path / "nopython" / "python3", pkg)
    r = _sh(cmd)
    assert r.returncode == 1
    assert GONE_MSG in r.stderr
    assert "not found" not in r.stderr


def test_r2_changelog_and_limits_mention_posix_shell_and_old_empty_dirs():
    root = pathlib.Path(__file__).resolve().parents[1]
    ch = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    kl = (root / "docs" / "KNOWN_LIMITS_0.9.2.md").read_text(encoding="utf-8")
    assert "POSIX shell" in ch and "POSIX shell" in kl
    assert "installed by 0.9.2 keep their empty directories" in ch
    assert "trailing newline" in kl


# ── 第三輪：--purge 只刪 Vacant 自己建立的項目（查證 2026-12-04 第二輪）──────────

def test_r3_purge_with_vacant_home_in_a_project_keeps_user_files(home, monkeypatch):
    proj = home / "proj"
    (proj / "notes").mkdir(parents=True)
    (proj / "main.py").write_text("print('mine')\n")
    (proj / "notes" / "todo.txt").write_text("keep me\n")
    monkeypatch.setenv("VACANT_HOME", str(proj))
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert (proj / "main.py").read_text() == "print('mine')\n"
    assert (proj / "notes" / "todo.txt").read_text() == "keep me\n"
    assert not (proj / "adapters").exists()
    assert "main.py" in out and "notes" in out          # 列在「留下的非 Vacant 項目」


def test_r3_possess_home_never_used_is_not_touched(home, monkeypatch):
    local = home / ".local"
    (local / "bin").mkdir(parents=True)
    (local / "bin" / "tool").write_text("#!/bin/sh\n")
    monkeypatch.setenv("VACANT_POSSESS_HOME", str(local))
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert (local / "bin" / "tool").read_text() == "#!/bin/sh\n"
    assert str(local) not in out.split("kept")[0]       # 沒被列成刪除目標


def test_r3_possess_home_preexisting_only_vacant_items_removed(home, monkeypatch):
    local = home / ".local"
    (local / "bin").mkdir(parents=True)
    (local / "bin" / "tool").write_text("#!/bin/sh\n")
    monkeypatch.setenv("VACANT_POSSESS_HOME", str(local))
    seed(home)
    possess_install(home, ["claude"])
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert (local / "bin" / "tool").read_text() == "#!/bin/sh\n"
    assert local.is_dir()
    assert not (local / "uninstall_report.json").exists()
    assert not (local / ".vacant-created.json").exists()


def test_r3_possess_only_install_can_purge(home):
    seed(home)
    possess_install(home, ["claude"])
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert not (home / ".vacant").exists()


def test_r3_unknown_items_in_default_data_dir_are_kept_and_listed(home):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    (home / ".vacant" / "mynotes.txt").write_text("mine\n")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert (home / ".vacant" / "mynotes.txt").read_text() == "mine\n"
    assert not (home / ".vacant" / "adapters").exists()
    assert "mynotes.txt" in out


def test_r3_old_default_dir_without_record_and_only_092_names_is_purged(home):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    root = home / ".vacant"
    for f in (".vacant-created.json", ".vacant-data-dir"):
        (root / f).unlink(missing_ok=True)
    (root / "trace" / "objects").mkdir(parents=True)
    (root / "growth.jsonl").write_text("{}\n")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert not (root / "trace").exists() and not (root / "growth.jsonl").exists()
    assert not (root / "adapters").exists()


def test_r3_old_data_dir_without_record_with_foreign_item_is_not_purged(home):
    """第五輪（決策方 12/4）收緊：沒有紀錄的預設資料夾，內容必須**只有** 0.9.x 名冊名稱才照名冊刪。
    （第三輪這一條原本是「foo.txt 留著、名冊項目照刪」；改成整批不刪、只列出。）"""
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    root = home / ".vacant"
    (root / ".vacant-created.json").unlink()
    (root / "trace").mkdir()
    (root / "foo.txt").write_text("not vacant\n")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0 and NO_RECORD_MSG in err
    assert str(root / "foo.txt") in err                         # 說出是哪個外來項目造成的
    assert (root / "foo.txt").read_text() == "not vacant\n"
    assert (root / "trace").is_dir() and (root / "adapters").is_dir()


def test_r3_unremovable_target_refuses_whole_batch(home):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    locked = home / ".vacant" / "trace" / "locked"
    locked.mkdir(parents=True)
    (locked / "x").write_text("x")
    locked.chmod(0o500)
    try:
        rc, out, err = run(["uninstall", "--purge", "--yes"])
        assert rc != 0
        assert "Traceback" not in err
        assert str(locked) in err
        assert (home / ".vacant" / "adapters").exists()          # 整批拒絕：什麼都沒刪
        assert (home / ".vacant" / ".vacant-created.json").exists()
    finally:
        locked.chmod(0o700)


def test_r3_partial_failure_continues_and_keeps_the_record(home, monkeypatch):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    (home / ".vacant" / "trace").mkdir()
    (home / ".vacant" / "growth.jsonl").write_text("{}\n")
    real = ACLI._rm_entry

    def flaky(p):
        if p.name == "trace":
            raise PermissionError(13, "Permission denied", str(p))
        return real(p)
    monkeypatch.setattr(ACLI, "_rm_entry", flaky)
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0
    assert "Traceback" not in err
    assert "trace" in err
    assert not (home / ".vacant" / "growth.jsonl").exists()      # 其他照刪
    assert (home / ".vacant" / ".vacant-created.json").exists()  # 紀錄最後才刪 ⇒ 可以重跑


def test_r3_block_lines_compare_ignoring_trailing_space_cr_and_indent(home):
    seed(home)
    possess_install(home, ["claude"], skip_path=False)
    b = home / ".bashrc"
    lines = b.read_text().split("\n")
    inside, out_lines = False, []
    for ln in lines:
        if possess.BEGIN_MARK in ln:
            inside = True
        elif possess.END_MARK in ln:
            inside = False
        elif inside and ln.strip():
            ln = "    " + ln.strip() + "  \r"
        out_lines.append(ln)
    b.write_text("\n".join(out_lines))
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    assert possess.BEGIN_MARK not in b.read_text()
    assert "export FOO=1" in b.read_text()


def test_r3_user_newline_style_is_kept_when_restoring(home):
    seed(home)
    possess_install(home, ["claude"], skip_path=False)
    b = home / ".bashrc"
    b.write_bytes(b.read_bytes().replace(b"\n", b"\r\n"))
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    assert b.read_bytes() == b"# mine\r\nexport FOO=1\r\n"


def test_r3_bashrc_with_guard_keeps_trailing_newline(home):
    (home / ".bashrc").write_text("# mine\ncase $- in\n    *i*) ;;\n      *) return;;\nesac\nexport A=1\n")
    possess_install(home, ["claude"], skip_path=False)
    assert (home / ".bashrc").read_text().endswith("export A=1\n")


def test_r3_docs_say_what_purge_leaves_and_newline_fix():
    root = pathlib.Path(__file__).resolve().parents[1]
    ch = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    kl = (root / "docs" / "KNOWN_LIMITS_0.9.2.md").read_text(encoding="utf-8")
    assert "leaves everything it did not create" in ch
    assert "fixed after 0.9.2" in kl and "trailing newline" in kl


# ── 第四輪：沒有紀錄檔的退路、紀錄損毀、possess 的兩條既有刪除路徑（查證 2026-12-04 第三輪）──

NO_RECORD_MSG = "沒有 Vacant 的安裝紀錄"


def test_r4_092_install_at_home_without_record_is_not_purged(home, monkeypatch):
    monkeypatch.setenv("VACANT_HOME", str(home))
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    (home / ".vacant-created.json").unlink()                   # = 0.9.2 裝的（沒有紀錄）
    for d in ("trace", "intake", "quarantine"):
        (home / d).mkdir()
        (home / d / "f").write_text(d)
    (home / "growth.jsonl").write_text("{}\n")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0
    assert NO_RECORD_MSG in err and str(home / "trace") in err
    for d in ("trace", "intake", "quarantine"):
        assert (home / d / "f").read_text() == d
    assert (home / "growth.jsonl").is_file()


def test_r4_never_installed_custom_dir_is_not_purged(home, monkeypatch):
    proj = home / "proj"
    for d in ("trace", "intake"):
        (proj / d).mkdir(parents=True)
        (proj / d / "mine.txt").write_text("mine")
    monkeypatch.setenv("VACANT_HOME", str(proj))
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0
    assert NO_RECORD_MSG in err
    assert (proj / "trace" / "mine.txt").read_text() == "mine"
    assert (proj / "intake" / "mine.txt").read_text() == "mine"


def test_r4_default_dir_without_install_json_is_not_purged(home):
    (home / ".vacant" / "trace").mkdir(parents=True)
    (home / ".vacant" / "trace" / "x").write_text("x")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0 and NO_RECORD_MSG in err
    assert (home / ".vacant" / "trace" / "x").is_file()


@pytest.mark.parametrize("body", ["{not json", '{"schema":1,"root_created":true,"preexisting":"main.py","created":[]}',
                                  '{"schema":1,"root_created":true,"preexisting":[],"created":[1,2]}', "[]"])
def test_r4_corrupted_record_refuses(home, body):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    (home / ".vacant" / "mine.txt").write_text("mine")
    (home / ".vacant" / ".vacant-created.json").write_text(body)
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0
    assert ".vacant-created.json" in err and "Traceback" not in err
    assert (home / ".vacant" / "adapters").exists() and (home / ".vacant" / "mine.txt").exists()


def test_r4_explicit_vacant_home_equal_to_default_counts_as_default(home, monkeypatch):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    (home / ".vacant" / ".vacant-created.json").unlink()        # 0.9.x 的預設資料夾
    monkeypatch.setenv("VACANT_HOME", str(home / ".vacant") + "/")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert not (home / ".vacant").exists()


@pytest.mark.parametrize("cmd", [["install", "--force", "--agents", "claude"], ["uninstall", "--purge", "--yes"]])
def test_r4_relative_vacant_home_is_refused(home, tmp_path, monkeypatch, cmd):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VACANT_HOME", "rel/vh")
    rc, out, err = run(cmd)
    assert rc == 2
    assert "VACANT_HOME" in err and "absolute" in err


def test_r4_unreadable_data_dir_gives_a_clear_message(home):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    run(["uninstall"])
    root = home / ".vacant"
    root.chmod(0o300)
    try:
        rc, out, err = run(["uninstall", "--purge", "--yes"])
        assert rc != 0 and "Traceback" not in err
        assert str(root) in err
    finally:
        root.chmod(0o700)


def test_r4_upgraded_default_dir_is_removed_when_emptied(home):
    old = home / ".vacant" / "adapters"
    old.mkdir(parents=True)
    (old / "install.json").write_text('{"agents": {}}')
    (home / ".vacant" / "trace").mkdir()
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert not (home / ".vacant").exists()


def test_r4_vacant_home_is_home_with_default_possess_location_cleans_it(home, monkeypatch):
    monkeypatch.setenv("VACANT_HOME", str(home))
    seed(home)
    possess_install(home, ["claude"])
    assert (home / ".vacant" / "possess").is_dir()
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert not (home / ".vacant").exists()
    assert (home / ".bashrc").is_file()


def test_r4_shim_never_overwrites_a_symlinked_or_foreign_executable(home, monkeypatch):
    local = home / ".local"
    real = local / "share" / "claude" / "versions" / "9.9"
    real.parent.mkdir(parents=True)
    real.write_text("REAL CLAUDE\n")
    (local / "bin").mkdir(parents=True)
    (local / "bin" / "claude").symlink_to(real)
    (local / "bin" / "codex").write_text("REAL CODEX\n")
    monkeypatch.setenv("VACANT_POSSESS_HOME", str(local))
    seed(home)
    st = possess_install(home, ["claude", "codex"])
    assert real.read_text() == "REAL CLAUDE\n"
    assert (local / "bin" / "codex").read_text() == "REAL CODEX\n"
    assert any("claude" in w for w in st.get("warnings", []))
    run(["uninstall"])
    assert (local / "bin" / "claude").is_symlink() and real.read_text() == "REAL CLAUDE\n"
    assert (local / "bin" / "codex").read_text() == "REAL CODEX\n"


def test_r4_possess_uninstall_keeps_users_own_backups_dir_content(home, monkeypatch):
    local = home / ".local"
    (local / "backups").mkdir(parents=True)
    (local / "backups" / "mine.txt").write_text("mine")
    monkeypatch.setenv("VACANT_POSSESS_HOME", str(local))
    seed(home)
    possess_install(home, ["claude"])
    vbaks = [p for p in (local / "backups").iterdir() if p.name != "mine.txt"]
    assert vbaks
    rc, out, err = run(["uninstall"])
    assert rc == 0, (out, err)
    assert (local / "backups" / "mine.txt").read_text() == "mine"
    assert not any(p.exists() for p in vbaks)


def test_r4_invalid_possess_state_does_not_stop_adapters_uninstall(home):
    seed(home)
    assert run(["install", "--force", "--agents", "claude"])[0] == 0
    sp = possess.state_home(home) / "state.json"
    sp.parent.mkdir(parents=True)
    sp.write_text("{broken")
    rc, out, err = run(["uninstall"])
    assert rc != 0 and "Traceback" not in err
    assert "state.json" in (out + err)
    assert INS.MARKER not in (home / ".claude" / "settings.json").read_text()


def test_r4_possess_state_not_written_by_vacant_is_not_followed(home):
    precious = home / "precious.txt"
    precious.write_text("keep")
    sp = possess.state_home(home) / "state.json"
    sp.parent.mkdir(parents=True)
    sp.write_text(json.dumps({"files": [{"path": str(precious), "action": "create", "before_sha256": None,
                                         "after_sha256": "x", "backup": None}]}))
    rc, out, err = run(["uninstall"])
    assert precious.read_text() == "keep"
    assert rc != 0 and "state.json" in (out + err)


def test_r4_known_limits_list_the_three_possess_issues():
    root = pathlib.Path(__file__).resolve().parents[1]
    kl = (root / "docs" / "KNOWN_LIMITS_0.9.2.md").read_text(encoding="utf-8")
    for phrase in ("overwrites the real executable", "deletes the whole `backups/`", "invalid `state.json`"):
        assert phrase in kl, phrase


# ── 第五輪：0.9.2 只做 possess 的資料夾、0.9.2 覆寫過執行檔的損害版面、相對 VACANT_POSSESS_HOME ──

def _drop_records(home):
    for p in (home / ".vacant" / ".vacant-created.json", home / ".vacant" / "possess" / ".vacant-created.json"):
        p.unlink(missing_ok=True)


def test_r5_092_possess_only_default_dir_can_be_purged(home):
    seed(home)
    possess_install(home, ["claude"])
    _drop_records(home)                                  # = 0.9.2 的 possess-only 版面（沒有紀錄檔、沒有 adapters）
    assert not (home / ".vacant" / "adapters").exists()
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc == 0, (out, err)
    assert not (home / ".vacant").exists()


def test_r5_092_possess_dir_with_foreign_items_is_not_purged(home):
    seed(home)
    possess_install(home, ["claude"])
    _drop_records(home)
    (home / ".vacant" / "possess" / "mine.txt").write_text("mine")
    rc, out, err = run(["uninstall", "--purge", "--yes"])
    assert rc != 0 and NO_RECORD_MSG in err
    assert (home / ".vacant" / "possess" / "mine.txt").read_text() == "mine"


def _old_install_shims(state, agents, python):
    """0.9.2 的 install_shims（逐字的行為：write_text 會跟著符號連結寫）。"""
    shim_dir = state / "bin"
    shim_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for a in agents:
        p = shim_dir / a
        p.write_text(possess.SHIM_TEMPLATE.format(
            shim_dir=possess._sh_quote(str(shim_dir)), python=possess._sh_quote(sys.executable),
            pypath=possess._sh_quote(possess.package_path()), agent=a), encoding="utf-8")
        p.chmod(0o755)
        made.append(str(p))
    return shim_dir, made, []


def test_r5_092_overwritten_executable_is_reported_and_cannot_recurse(home, monkeypatch):
    local = home / ".local"
    real = local / "share" / "claude" / "versions" / "9.9"
    real.parent.mkdir(parents=True)
    real.write_text("REAL CLAUDE\n")
    (local / "bin").mkdir(parents=True)
    (local / "bin" / "claude").symlink_to(real)
    monkeypatch.setenv("VACANT_POSSESS_HOME", str(local))
    seed(home)
    monkeypatch.setattr(possess, "install_shims", _old_install_shims)
    possess_install(home, ["claude"])
    assert "VACANT_POSSESS_SHIM_DIR=" in real.read_text()          # 0.9.2 的損害已經發生
    monkeypatch.undo()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VACANT_POSSESS_HOME", str(local))
    from vacant_network.vrun import gateshim
    monkeypatch.setattr(gateshim, "sweep_cfg_dirs", lambda **_: {"skipped": "test"})
    rc, out, err = run(["uninstall"])
    assert rc != 0
    assert "重新安裝" in (out + err) and "claude" in (out + err)
    r = subprocess.run([str(local / "bin" / "claude"), "--version"], capture_output=True, text=True, timeout=20,
                       env={"PATH": f"{local / 'bin'}:/usr/bin:/bin", "HOME": str(home)})
    assert r.returncode != 0
    assert "重新安裝" in r.stderr
    assert "VACANT_POSSESS_SHIM_DIR=" not in real.read_text()


def test_r5_gateshim_does_not_pick_a_vacant_shim_as_the_real_binary(home, tmp_path, monkeypatch):
    from vacant_network.vrun import gateshim
    d = tmp_path / "otherbin"
    d.mkdir()
    fake = d / "claude"
    fake.write_text(possess.SHIM_TEMPLATE.format(shim_dir="'/x'", python="'/usr/bin/python3'", pypath="'/x'",
                                                 agent="claude"))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{d}:/usr/bin:/bin")
    monkeypatch.delenv("VACANT_POSSESS_REAL_BIN", raising=False)
    assert gateshim.real_binary("claude", "/somewhere/else") != str(fake)


def test_r5_gateshim_stops_runaway_nesting(home):
    r = subprocess.run([sys.executable, "-m", "vacant_network.vrun.gateshim", "claude", "--version"],
                       capture_output=True, text=True, timeout=60,
                       env={**os.environ, "HOME": str(home), "VACANT_GATESHIM_DEPTH": "8"})
    assert r.returncode == 1
    assert "VACANT_GATESHIM_DEPTH" in r.stderr


@pytest.mark.parametrize("cmd", [["uninstall"], ["install", "--force", "--agents", "claude", "--observe-model"]])
def test_r5_relative_possess_home_is_refused(home, tmp_path, monkeypatch, cmd):
    monkeypatch.chdir(tmp_path)                 # 萬一沒擋住，也只會落在 tmp 裡（不落在 repo）
    monkeypatch.setenv("VACANT_POSSESS_HOME", "rel/ph")
    rc, out, err = run(cmd)
    assert rc == 2
    assert "VACANT_POSSESS_HOME" in err and "absolute" in err


def test_r5_known_limits_has_recovery_steps_and_todo_lists_cosmetics():
    root = pathlib.Path(__file__).resolve().parents[1]
    kl = (root / "docs" / "KNOWN_LIMITS_0.9.2.md").read_text(encoding="utf-8")
    assert "reinstall that agent" in kl
    todo = (root / "docs" / "TODO_0.9.3.md").read_text(encoding="utf-8")
    assert "uninstall / purge follow-ups (2026-12-04)" in todo


# ── 第六輪：認 shim 只讀檔頭（大執行檔不可整個讀進記憶體）────────────────

def test_r6_is_our_shim_reads_only_the_header_of_a_large_file(tmp_path, monkeypatch):
    big = tmp_path / "claude-native"
    with open(big, "wb") as f:
        f.write(b"#!/bin/sh\n# not a shim\n")
        f.seek(50 * 1024 * 1024)                      # 50 MB 的 sparse 檔
        f.write(b"VACANT_POSSESS_SHIM_DIR=\n")         # 標記在檔尾：整個讀才會看到
    big.chmod(0o755)

    def no_full_read(self, *a, **k):
        raise AssertionError(f"read the whole file: {self}")
    monkeypatch.setattr(pathlib.Path, "read_text", no_full_read)
    monkeypatch.setattr(pathlib.Path, "read_bytes", no_full_read)
    reads = []
    real_read = os.read

    def counting_read(fd, n):
        reads.append(n)
        return real_read(fd, n)
    monkeypatch.setattr(possess.os, "read", counting_read)
    assert possess._is_our_shim(big) is False
    assert sum(reads) <= 64 * 1024


def test_r6_is_our_shim_still_recognises_a_real_shim(tmp_path):
    p = tmp_path / "claude"
    p.write_text(possess.SHIM_TEMPLATE.format(shim_dir="'/x/bin'", python="'/usr/bin/python3'",
                                              pypath="'/x'", agent="claude"))
    assert possess._is_our_shim(p) is True
    (tmp_path / "link").symlink_to(p)
    assert possess._is_our_shim(tmp_path / "link") is False
    assert possess._is_our_shim(tmp_path / "missing") is False
    assert possess._is_our_shim(tmp_path) is False

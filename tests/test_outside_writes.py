"""Writes that land outside the project root (`../answer.txt`) are invisible to the workspace scan.
They must show up in the delivery note, and when the requested file is missing *because* it was
written outside, the send-back says where it went (2026-11-29, real pi 1.7.0 run: the model wrote
`/workspace/vacant-product/answer.txt` from inside `projp2/` and the note said 'written: none')."""
from __future__ import annotations

import json
import pathlib
import subprocess

import pytest

from vacant_network.trace.tools import claimed_write_paths, outside_paths

PROMPT = "What is the total of the amount column in data.csv? Write just the number to answer.txt."


def test_claimed_paths_per_platform_and_shell():
    assert claimed_write_paths("write", {"path": "../answer.txt", "content": "12"}) == ["../answer.txt"]
    assert claimed_write_paths("Write", {"file_path": "/tmp/x.txt"}) == ["/tmp/x.txt"]
    assert claimed_write_paths("edit", {"filePath": "a.py"}) == ["a.py"]
    patch = "*** Begin Patch\n*** Add File: ../out.md\n+hi\n*** End Patch\n"
    assert claimed_write_paths("apply_patch", {"input": patch}) == ["../out.md"]
    assert claimed_write_paths("bash", {"command": "echo 12 > ../answer.txt 2>/dev/null"}) == ["../answer.txt"]
    assert claimed_write_paths("bash", {"command": "python x.py | tee -a /tmp/log.txt"}) == ["/tmp/log.txt"]
    assert claimed_write_paths("bash", {"command": "ls 2>&1"}) == []
    assert claimed_write_paths("read", {"path": "../secret"}) == []


def test_outside_paths_display_symlinks_and_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = tmp_path / "work" / "proj"
    (root / "sub").mkdir(parents=True)
    (tmp_path / "elsewhere").mkdir()
    (root / "link").symlink_to(tmp_path / "elsewhere")
    (tmp_path / "home").mkdir()
    got = outside_paths(["answer.txt", "../answer.txt", "sub/../x", "link/y", "/etc/hosts",
                         str(tmp_path / "home" / "notes" / "a.md"), "~/.ssh/config", "../../../q"], root)
    # inside as written (even through a symlink the person made) does not count; `../` stays relative;
    # HOME collapses to ~; credential-looking paths are not spelled out
    assert got == ["../answer.txt", "…/etc/hosts", "~/notes/a.md",
                   "<credential-looking path outside the project>", "[temp] " + str(tmp_path.parent / "q")]
    # scratch folders are marked so the note can count them instead of listing them
    assert outside_paths(["/var/tmp/x.log"], root) == ["[temp] /var/tmp/x.log"]
    # relative to the agent's cwd (a subfolder), not the root
    assert outside_paths(["../a.txt"], root, cwd=root / "sub") == []


def test_shell_parsing_skips_heredoc_bodies_devices_quotes_and_deletes():
    cmd = "cat > ../out.py <<'EOF'\nif a > b: print(1)\nx = 2 >> 1\nEOF\nls 2>/dev/null"
    assert claimed_write_paths("bash", {"command": cmd}) == ["../out.py"]
    cmd = "cat <<'EOF' > ../answer.txt\nx > y\nEOF"
    assert claimed_write_paths("bash", {"command": cmd}) == ["../answer.txt"]
    cmd = "python3 -c \"print(1 > 2)\"; grep 'tee /etc/x' f; cd sub && echo 1 > ../a.txt"
    assert claimed_write_paths("bash", {"command": cmd}) == ["sub/../a.txt"]
    patch = "*** Begin Patch\n*** Update File: a\n*** Move to: ../b\n*** End Patch"
    assert claimed_write_paths("apply_patch", {"patchText": patch}) == ["a", "../b"]
    patch = "*** Begin Patch\n*** Delete File: ../old.md\n*** End Patch\n"
    assert claimed_write_paths("apply_patch", {"input": patch}) == []


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("VACANT_HOME", str(tmp_path / "vh"))
    monkeypatch.delenv("VACANT_MODE", raising=False)
    (tmp_path / "home").mkdir()
    p = tmp_path / "work" / "project"
    p.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(p)], check=False)
    (p / "data.csv").write_text("item,amount\na,3\nb,4\nc,5\n")
    from vacant_network.adapters import install as INS
    m = INS.Manifest()
    m.data["mode"] = "evidence"
    m.data["schema"] = 2
    m.save()
    return p


def _hook(p, event, **payload):
    from vacant_network.adapters.hook import handle
    out, _e, _rc = handle("pi", event, {"cwd": str(p), "session_id": "s1", **payload})
    return json.loads(out) if out.strip() else {}


def _note(tmp_path) -> str:
    [md] = list((tmp_path / "vh").rglob("delivery.md"))
    return md.read_text(encoding="utf-8")


def test_requested_file_written_outside_is_sent_back_with_where_it_went(proj, tmp_path):
    _hook(proj, "prompt", prompt=PROMPT)
    _hook(proj, "pre_tool", tool="read", input={"path": "data.csv"}, call_id="c1")
    _hook(proj, "post_tool", tool="read", input={"path": "data.csv"}, call_id="c1", output="...")
    w = {"path": "../answer.txt", "content": "12\n"}
    _hook(proj, "pre_tool", tool="write", input=w, call_id="c2")
    (proj.parent / "answer.txt").write_text("12\n")
    _hook(proj, "post_tool", tool="write", input=w, call_id="c2", output="ok")
    d = _hook(proj, "stop", final_text="Wrote 12 to answer.txt.")
    assert d["action"] == "continue"
    outside = "../answer.txt"
    assert "outside the project folder" in d["reason"] and outside in d["reason"]
    assert "Write it at answer.txt inside the project" in d["reason"]
    note = _note(tmp_path)
    assert "Written OUTSIDE the project" in note and outside in note
    # the file outside the project is never opened: its content is not in the note
    assert "you " not in d["reason"].lower()
    assert "12" not in _note(tmp_path).split("## What was checked")[1]


def test_a_prompt_asking_for_a_path_outside_the_project_is_not_a_missing_output(proj, tmp_path):
    _hook(proj, "prompt", prompt="Summarise data.csv and save it to ../notes.md.")
    _hook(proj, "pre_tool", tool="read", input={"path": "data.csv"}, call_id="c1")
    _hook(proj, "post_tool", tool="read", input={"path": "data.csv"}, call_id="c1", output="...")
    w = {"path": "../notes.md", "content": "sum 12\n"}
    _hook(proj, "pre_tool", tool="write", input=w, call_id="c2")
    (proj.parent / "notes.md").write_text("sum 12\n")
    _hook(proj, "post_tool", tool="write", input=w, call_id="c2", output="ok")
    d = _hook(proj, "stop", final_text="Saved the summary to ../notes.md.")
    assert d["action"] == "allow", d
    assert "../notes.md" in _note(tmp_path)


def test_outside_write_alone_is_note_only_not_sent_back(proj, tmp_path):
    _hook(proj, "prompt", prompt="Add a line 'hello' to notes.md.")
    _hook(proj, "pre_tool", tool="write", input={"path": "notes.md", "content": "hello\n"}, call_id="a")
    (proj / "notes.md").write_text("hello\n")
    _hook(proj, "post_tool", tool="write", input={"path": "notes.md", "content": "hello\n"}, call_id="a",
          output="ok")
    cmd = {"command": "echo scratch > /tmp/vacant-test-scratch.txt"}
    _hook(proj, "pre_tool", tool="bash", input=cmd, call_id="b")
    _hook(proj, "post_tool", tool="bash", input=cmd, call_id="b", output="")
    d = _hook(proj, "stop", final_text="Added hello to notes.md.")
    assert d["action"] == "allow"
    _hook(proj, "session_end")
    note = _note(tmp_path)
    assert "/tmp/vacant-test-scratch.txt" not in note and "Scratch files written outside the project" in note


def _write(proj, name, content, cid):
    w = {"path": name, "content": content}
    _hook(proj, "pre_tool", tool="write", input=w, call_id=cid)
    (proj / name).write_text(content)
    _hook(proj, "post_tool", tool="write", input=w, call_id=cid, output="ok")


def test_an_empty_requested_output_is_sent_back_then_cleared(proj, tmp_path):
    _hook(proj, "prompt", prompt="Sum the qty column of data.csv and write just the number to answer.txt.")
    _hook(proj, "pre_tool", tool="read", input={"path": "data.csv"}, call_id="c1")
    _hook(proj, "post_tool", tool="read", input={"path": "data.csv"}, call_id="c1", output="qty\n3\n5\n")
    _write(proj, "answer.txt", "\n", "c2")
    d = _hook(proj, "stop", final_text="Done.")
    assert d["action"] == "continue" and "is empty" in d["reason"], d
    _write(proj, "answer.txt", "8\n", "c3")
    d = _hook(proj, "stop", final_text="Done, the total is 8.")
    assert d["action"] == "allow", d
    assert "filled in afterwards" in _note(tmp_path)


def test_an_empty_file_asked_for_on_purpose_passes(proj, tmp_path):
    _hook(proj, "prompt", prompt="Create an empty file named done.txt to mark the step.")
    _write(proj, "done.txt", "", "c1")
    assert _hook(proj, "stop", final_text="Created done.txt.")["action"] == "allow"


def test_empty_check_keeps_out_of_legitimately_empty_outputs(proj, tmp_path):
    _hook(proj, "prompt", prompt="List the duplicate ids in ids.csv into dupes.csv, one per line.")
    _write(proj, "dupes.csv", "", "c1")
    assert _hook(proj, "stop", final_text="No duplicates; dupes.csv is empty.")["action"] == "allow"

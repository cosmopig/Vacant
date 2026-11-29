"""`vacant demo` — the zero-config send-back, in a few seconds, with no agent, model or network.

A scripted agent goes through the SAME hook entry point the installed pi extension calls
(`vacant_network.adapters.hook.handle("pi", ...)`), in a throwaway project with a throwaway
VACANT_HOME and HOME, so nothing touches your real agents or ~/.vacant. Only the agent and its
model are scripted; the recording, the delivery check and the delivery note are the real ones.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile

from .i18n import t

PROMPT = "What is the total of the amount column in data.csv? Write just the number to answer.txt."
CSV = "item,amount\na,3\nb,4\nc,5\n"


def _rule(title: str) -> None:
    print("\n" + "─" * 68 + f"\n{title}\n" + "─" * 68)


def run(keep: bool = False) -> int:
    base = pathlib.Path(tempfile.mkdtemp(prefix="vacant-demo-"))
    saved = {k: os.environ.get(k) for k in ("HOME", "VACANT_HOME", "VACANT_MODE")}
    try:
        (base / "home").mkdir()
        proj = base / "project"
        proj.mkdir()
        os.environ["HOME"] = str(base / "home")
        os.environ["VACANT_HOME"] = str(base / "vacant")
        os.environ.pop("VACANT_MODE", None)
        if shutil.which("git"):
            subprocess.run(["git", "init", "-q", str(proj)], check=False)
        (proj / "data.csv").write_text(CSV)
        from .adapters import install as INS
        from .adapters.hook import handle
        m = INS.Manifest()
        m.data["mode"] = "evidence"
        m.data["schema"] = 2
        m.save()

        def hook(event: str, **payload) -> dict:
            out, _err, _rc = handle("pi", event, {"cwd": str(proj), "session_id": "demo", **payload})
            return json.loads(out) if out.strip() else {}

        print(t("\nvacant demo — what `vacant install` adds to your agent, in a few seconds.\n"
                "No agent, model, API key or network: the agent is scripted, the check is the real one.",
                "\nvacant demo — `vacant install` 之後你的 agent 多了什麼，幾秒看完。\n"
                "不需要 agent、模型、API key 或網路：agent 是腳本，檢查是真的。"))
        print(t(f"\nThe request : {PROMPT}", f"\n要求　：{PROMPT}"))
        _rule(t("[1] The agent reads data.csv, then says it is done — without writing answer.txt",
                "[1] agent 讀了 data.csv，接著說做完了——但沒有寫 answer.txt"))
        hook("prompt", prompt=PROMPT)
        hook("pre_tool", tool="read", input={"path": "data.csv"}, call_id="c1")
        hook("post_tool", tool="read", input={"path": "data.csv"}, call_id="c1", output=CSV)
        said = "The total of the amount column is 12."
        print(t(f'  agent: "{said}"', f'  agent：「{said}」'))
        d = hook("stop", final_text=said)
        sent_back = d.get("action") == "continue"
        _rule(t("[2] Vacant checks the record at \"done\" and sends it back, in the same session",
                "[2] Vacant 在「做完了」那一刻查紀錄，在同一個對話裡退回"))
        if not sent_back:
            print(t("  (unexpected: nothing was sent back — please report this)",
                    "  （不應該發生：沒有退回——請回報）"))
            return 1
        for ln in str(d.get("reason") or "").splitlines():
            if ln.startswith("- "):
                print(t("  Vacant → agent: ", "  Vacant → agent：") + ln[2:])
        print(t("  (only near-certain problems are sent back; it never judges whether 12 is right)",
                "  （只退回幾乎確定的問題；它不判斷 12 對不對）"))
        _rule(t("[3] The agent writes answer.txt; the next \"done\" passes", "[3] agent 寫了 answer.txt；下一次「做完了」就放行"))
        hook("pre_tool", tool="write", input={"path": "answer.txt", "content": "12\n"}, call_id="c2")
        (proj / "answer.txt").write_text("12\n")
        hook("post_tool", tool="write", input={"path": "answer.txt", "content": "12\n"}, call_id="c2",
             output="ok")
        d2 = hook("stop", final_text="Done: answer.txt contains 12.")
        hook("session_end")
        print(t("  check: " + ("passed" if d2.get("action") == "allow" else str(d2.get("action"))),
                "  檢查：" + ("放行" if d2.get("action") == "allow" else str(d2.get("action")))))
        notes = list((base / "vacant").rglob("delivery.md"))
        if notes:
            _rule(t("[4] The delivery note, for you (never sent to the model)",
                    "[4] 交件說明，給你看（不會送給模型）"))
            body = notes[0].read_text(encoding="utf-8")
            prev_blank = False
            for ln in body.splitlines():
                if ln.startswith(("Project:", "Session:", "Turn ended:")):
                    continue
                if not ln.strip():
                    if not prev_blank:
                        print("")
                    prev_blank = True
                    continue
                prev_blank = False
                print("  " + ln)
        print(t("\nOn your machine:\n"
                "  vacant install          add this to pi / Claude Code / OpenCode / Codex (undo: vacant uninstall)\n"
                "  <use your agent>        nothing else changes; a problem-free turn is untouched\n"
                "  vacant dashboard --open see every recorded step, send-back and delivery note\n",
                "\n在你的電腦上：\n"
                "  vacant install          把這個加進 pi / Claude Code / OpenCode / Codex（復原：vacant uninstall）\n"
                "  <照常用你的 agent>      其他什麼都不變；沒問題的回合完全不受影響\n"
                "  vacant dashboard --open 看每一步紀錄、每次退回與交件說明\n"))
        if keep:
            print(t(f"(demo files kept in {base})", f"（示範檔案保留在 {base}）"))
        return 0
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if not keep:
            shutil.rmtree(base, ignore_errors=True)

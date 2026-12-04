"""adapters 的命令列——`vacant do|hook|install|uninstall|adapters`。

這支在架構裡承重什麼：把 `agents.py` 的四份翻譯表與 `run.py` 的行程層接成使用者打得到的指令。

    vacant do pi "寫一份比較報告"            # 隔離工作區裡跑 pi -p，結束後交進收件口
    vacant do claude --prompt-file task.md
    vacant do --cmd 'mytool --task {prompt}' --prompt "…"   # 任何 CLI
    vacant install                           # 找得到的 agent 各裝一份掛鉤（可逆；技能要 --skill）
    vacant uninstall                         # 只移除我們那幾條，使用者自己的改動保留
    vacant adapters                          # 哪些 agent 在、裝了什麼、現在還在不在

⚠ `vacant install` 在 2026-09-24 之前是 `possess`（把模型通道接到常駐 proxy）。
那條路仍然在：`vacant possess install`，或 `vacant install --observe-model`（兩者都裝）。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import signal
import sys

from ..intake import contract as C
from ..intake import flow
from . import agents as A
from . import install as INS
from .hookpolicy import feedback_text

EXIT = {"accept": 0, "reject": 40, "hold": 41, "escalate": 42, "void": 43}


def _home() -> pathlib.Path:
    return pathlib.Path.home()


def _trigger_auto_gc(agent: str) -> None:
    """在 `vacant do` 結束後觸發既有背景 auto-gc（單例鎖＋1 小時頻率限制＋時間預算，fail-open）。"""
    import os
    if os.environ.get("VACANT_HOOK_NO_GC"):
        return
    try:
        from .hook import _spawn_auto_gc
        _spawn_auto_gc(agent, "do")
    except Exception:  # noqa: BLE001 — fail-open：自動清理失敗不得影響交件或退出碼
        pass


def cmd_do(args) -> int:
    cpath = pathlib.Path(args.contract) if args.contract else C.find(pathlib.Path.cwd())
    if cpath is None:
        return _do_restart(args)
    task = flow.open_task(cpath)
    if args.prompt_file:
        prompt = pathlib.Path(args.prompt_file).read_text(encoding="utf-8")
    else:
        prompt = args.prompt or ""
    if not prompt:
        print("vacant do: give the task with --prompt or --prompt-file", file=sys.stderr)
        return 2
    if args.cmd:
        import shlex
        build = A.generic_build(shlex.split(args.cmd))
        agent = "generic"
    else:
        if args.agent == "auto":
            # 非文字的機會通道（DECISION_20260924_ACCOUNTABLE_TRACE §4.7）：依這類任務的紀錄挑；
            # 次數不夠就輪流探索，不拿小樣本做決定
            from ..trace import actors as TA
            have = [n for n, b in A.detect().items() if b]
            if not have:
                print("vacant do: --agent auto found none of the four agents on PATH",
                      file=sys.stderr)
                return 2
            pick = TA.pick_agent(TA.ActorBook(), TA.family_of(task.contract), have)
            print(f"[vacant do] auto → {pick['agent']} ({pick['why']})", file=sys.stderr)
            args.agent = pick["agent"]
        if args.agent not in A.AGENTS:
            print(f"vacant do: unknown agent {args.agent!r} (known: {', '.join(A.AGENTS)}; "
                  f"or use --cmd)", file=sys.stderr)
            return 2
        spec = A.AGENTS[args.agent]
        agent = spec.name
        if not A.which(spec.binaries):
            print(f"vacant do: {args.agent} is not installed or not on PATH (looked for: "
                  f"{', '.join(spec.binaries)}); nothing was run, project unchanged", file=sys.stderr)
            return EXIT["void"]

        def build(p, ws, _spec=spec):
            return _spec.build(p, ws, hooks=not args.no_hooks, extra=args.extra)
    res = __import__("vacant_network.adapters.run", fromlist=["do"]).do(
        task, agent=agent, build=build, prompt=prompt, in_place=args.in_place,
        timeout_s=args.timeout, attempts=args.attempts, sandbox=args.sandbox,
        feedback=lambda r: feedback_text(r, task.contract), feedback_mode=args.feedback_mode)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    else:
        oc = res.get("outcome") or ("void" if res.get("void") else "?")
        print(f"[vacant do] {agent}: {oc.upper()} after {len(res.get('attempts', []))} "
              f"attempt(s); workspace {res.get('workspace')}")
        for a in res.get("attempts", []):
            esc = a.get("workspace_escape")
            print(f"  a{a['attempt']}: agent rc={a.get('rc')} timed_out={a.get('timed_out')} "
                  f"→ {a.get('outcome')}" + ("  ⚠ wrote outside the workspace" if esc else ""))
        for r in res.get("results", []):
            if r["status"] != "PASS":
                print(f"  {r['claim_id']}: {r['status']} — {r['detail'][:200]}")
        tr = res.get("trace") or {}
        if tr.get("summary"):
            print("  " + str(tr["summary"]).replace("\n", "\n  "))
        elif tr.get("report") and oc != "accept":
            print(f"  open issues: {tr['report']}")
        if oc == "accept":
            print("  next: `vacant release` (nothing has been published yet)")
    _trigger_auto_gc(agent)
    if res.get("void"):
        return EXIT["void"]
    return EXIT.get(str(res.get("outcome")), 2)


#: `vacant` 指令本身（行程入口）才設 True：見 _do_restart 的 finally。
KEEP_SIGNAL_GUARD_UNTIL_EXIT = False


def _do_restart(args) -> int:
    """沒有契約：零設定重開模式（`restart.py`；政策＝ops/redo 的 R3）。

    預設不掛 Vacant 的每步掛鉤：這一層的檢查是專案自己的測試＋重開，同一個工作階段裡的退回
    在原生 agent 上沒有量到差別（e001／e002／e016），兩個疊在一起只會讓量到的數字分不清來源。
    """
    from . import restart as RS
    if args.prompt_file:
        prompt = pathlib.Path(args.prompt_file).read_text(encoding="utf-8")
    else:
        prompt = args.prompt or ""
    if not prompt:
        print("vacant do: give the task with --prompt or --prompt-file", file=sys.stderr)
        return 2
    if args.cmd:
        import shlex
        argv0 = (shlex.split(args.cmd) or [""])[0]
        import shutil as _sh
        if not argv0 or not (_sh.which(argv0) or (pathlib.Path(argv0).is_file() and "/" in argv0)):
            print(f"vacant do: command not found: {argv0!r} (from --cmd); nothing was run, project unchanged",
                  file=sys.stderr)
            return EXIT["void"]
        gb = A.generic_build(shlex.split(args.cmd))

        def build(p, ws):
            return gb(p, ws, hooks=False, extra=args.extra)
        agent = "generic"
    else:
        if args.agent not in A.AGENTS:
            print(f"vacant do: unknown agent {args.agent!r} (known: {', '.join(A.AGENTS)}; "
                  f"or use --cmd)", file=sys.stderr)
            return 2
        spec = A.AGENTS[args.agent]
        agent = spec.name
        if not A.which(spec.binaries):
            print(f"vacant do: {args.agent} is not installed or not on PATH (looked for: "
                  f"{', '.join(spec.binaries)}); nothing was run, project unchanged", file=sys.stderr)
            return EXIT["void"]

        def build(p, ws, _spec=spec):
            return _spec.build(p, ws, hooks=bool(args.hooks), extra=args.extra)
    # rc6：run() 結束（含它的寫回臨界區）到 summary 印完、結束碼決定之間，Ctrl-C／SIGTERM 一律只記下、不打斷——
    # 否則會被 main() 的總攔截接住，印出不知道專案狀態的訊息、蓋掉真正的交件摘要。run() 執行中會換上自己的處理器
    # （寫回前中斷＝乾淨收尾、寫回中延後），結束時還原成這裡的「只記下」處理器，所以兩段之間沒有空窗。
    from . import restart as RS
    pending = RS.OUTSIDE_RUN_SIGNALS  # run() 開始時看這份：處理器還沒裝上時收到的訊號＝一開始就被中斷
    pending.clear()

    def _record(signum, _frame):
        try:
            pending.append(signal.Signals(signum).name)
        except ValueError:
            pending.append(f"SIG{signum}")

    saved = {}
    for _sig in (signal.SIGINT, signal.SIGTERM):
        try:
            saved[_sig] = signal.signal(_sig, _record)
        except (ValueError, OSError):
            pass
    try:
        return _run_restart_and_report(args, build, prompt, agent, pending)
    finally:
        # 當成指令執行時（`vacant do`，由 vacant_network.cli.main 設旗標）不還原：結束碼已定，之後到行程結束前
        # 再按 Ctrl-C 只記下、不改結束碼（否則 sys.exit 途中的 KeyboardInterrupt 會把結束碼變成 -2）。
        # 在同一個行程裡被當函式呼叫（測試、程式庫）就照常還原。
        if KEEP_SIGNAL_GUARD_UNTIL_EXIT:
            saved = {}
        for _sig, _h in saved.items():
            try:
                signal.signal(_sig, _h)
            except (ValueError, OSError):
                pass


def _run_restart_and_report(args, build, prompt, agent, pending: list[str]) -> int:
    from . import restart as RS
    if pending:  # 還沒開始跑就收到中斷：什麼都沒做
        print(f"[vacant] interrupted ({pending[0]}) before the run started; nothing was run, project unchanged.",
              file=sys.stderr)
        return 130
    extra_kw = {}
    if getattr(args, "policy", "restart") != "restart":
        extra_kw["policy"] = args.policy
    res = RS.run(pathlib.Path.cwd(), build, prompt, max_attempts=args.attempts or 3,
                 attempt_timeout_s=args.attempt_timeout, budget_s=args.timeout,
                 check=getattr(args, "check", None),
                 protect=getattr(args, "protect", None) or None,
                 agent=agent,
                 log=lambda m: print(f"[vacant do] {agent}: {m}", flush=True),
                 stream=bool(getattr(args, "stream", False)),
                 **extra_kw)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    else:
        print(RS.summary(res))
    if res.get("interrupted"):
        return 130
    if pending and not res.get("interrupt_deferred"):
        # 這裡的 pending 只會是 run() 回傳之後收到的（之前的在 run() 開始時已被當成中斷處理並清掉）
        print(f"  {pending[0]} arrived after the result was written; nothing was interrupted (the outcome above is final).",
              flush=True)
    _trigger_auto_gc(agent)
    if (res.get("baseline_error") or res.get("agent_error")
            or res.get("node_modules_changed") or res.get("project_not_writable")
            or res.get("unreadable_paths")
            or res.get("write_back_conflicts")):
        return EXIT["void"]
    return EXIT["reject"] if res["accepted"] is False else 0


def _default_data_root() -> pathlib.Path:
    return pathlib.Path.home() / ".vacant"


def _data_root_is_default() -> bool:
    """`VACANT_HOME` 沒設、或解析後就是 `~/.vacant`（明確設成預設位置也算預設）。"""
    root = INS.state_root().parent
    try:
        return root.resolve() == _default_data_root().resolve()
    except OSError:
        return False


def _relative_env_home() -> str | None:
    return _relative_vacant_home() or _relative_possess_home()


def _relative_possess_home() -> str | None:
    """`VACANT_POSSESS_HOME` 是相對路徑 ⇒ 錯誤訊息（shim 目錄會被放進 PATH；PATH 裡的相對路徑讓
    「在哪個目錄執行」決定跑到哪一支程式）。"""
    import os
    v = os.environ.get("VACANT_POSSESS_HOME")
    if v and not os.path.isabs(os.path.expanduser(v)):
        return (f"VACANT_POSSESS_HOME={v!r} is a relative path; its bin/ would be put on PATH as a relative "
                f"directory. Set it to an absolute path (nothing was changed)")
    return None


def _relative_vacant_home() -> str | None:
    """`VACANT_HOME` 是相對路徑 ⇒ 回錯誤訊息。相對路徑在不同目錄下指到不同地方，install 與 purge
    會各做各的（2026-12-04 第三輪查證）。"""
    import os
    v = os.environ.get("VACANT_HOME")
    if v and not os.path.isabs(os.path.expanduser(v)):
        return (f"VACANT_HOME={v!r} is a relative path; it points somewhere different in every directory. "
                f"Set it to an absolute path (nothing was changed)")
    return None


def cmd_install(args) -> int:
    from .. import createdrec as CR
    bad_vh = _relative_env_home()
    if bad_vh:
        print(f"vacant install: {bad_vh}", file=sys.stderr)
        return 2
    names = args.agents.split(",") if args.agents else list(A.AGENTS)
    # `--purge` 的依據：在寫任何東西之前記下資料夾原本有什麼、Vacant 建了什麼（createdrec）
    CR.note(INS.state_root().parent, ["adapters"],
            assume_ours=CR.KNOWN_DATA if _data_root_is_default() else ())
    m = INS.Manifest()
    home = _home()
    found = A.detect()
    rc = 0
    skipped: list[str] = []
    done: list[str] = []
    for n in names:
        if n not in A.AGENTS:
            print(f"  {n}: unknown agent", file=sys.stderr)
            rc = 2
            continue
        if not found.get(n) and not args.force:
            skipped.append(n)             # 一行講完（使用者只有一個 agent 時，不要三行雜訊）
            continue
        try:
            ops = A.AGENTS[n].install(m, home, skill=bool(getattr(args, "skill", False)))
        except (OSError, ValueError) as e:
            print(f"  {n}: FAILED — {e}", file=sys.stderr)
            rc = 1
            continue
        print(f"  {n}: {A.AGENTS[n].hook_install_note} — {', '.join(op['path'] for op in ops)}")
        done.append(n)
    if skipped:
        print(f"  not found on this machine: {', '.join(skipped)} (skipped; `vacant install "
              f"--force` writes their config anyway)")
    # 零設定（產品原則）：裝了就有作用；人自己改過 mode 就不動它；明確傳 --mode 才改
    m.data.setdefault("mode", "evidence")
    if getattr(args, "mode", None):
        m.data["mode"] = args.mode
    # 回合預算提醒預設關（v3.6）；人明確說要才開、說不要才關，沒說就不動上一次的選擇
    if getattr(args, "budget_reminder", None) is not None:
        m.data["budget_reminder"] = bool(args.budget_reminder)
    elif m.data.get("budget_reminder") is True:
        print("  budget reminder: on (kept from a previous install; `vacant install --no-budget-reminder` "
              "turns it off)")
    m.data["schema"] = 2
    m.save()

    if args.observe_model:
        from ..vrun import possess
        print("  + observe-model: running `vacant possess install` (model-traffic proxy)")
        rc = rc or possess.main(["install"])
    if not done and not rc:
        print("[vacant install] no supported agent found (pi, Claude Code, OpenCode, Codex). "
              "Install one, then run `vacant install` again.")
        return 1
    print(f"[vacant install] done. Open your agent as usual; each task is checked against its own "
          f"recorded steps before it is handed back. Data: {INS.state_root().parent}.")
    print("  To remove Vacant: run `vacant uninstall` before `pip uninstall` / `pipx uninstall` "
          "(otherwise the hooks stay in your agents' config and fail on every event). "
          "`vacant uninstall --purge` also deletes the data directory above.")
    print("  See what Vacant recorded and checked: `vacant dashboard --open` (local, read-only).")
    hint = _path_hint()
    if hint:
        print(hint)
    return rc


def _path_hint() -> str | None:
    """`vacant` 這支指令所在的目錄不在 PATH 上（pip --user、pipx 還沒 ensurepath）⇒ 印出補救那一行。"""
    import os
    import shutil
    here = pathlib.Path(sys.argv[0]).resolve().parent if sys.argv and sys.argv[0] else None
    if here is None or not (here / "vacant").exists() or shutil.which("vacant"):
        return None
    if str(here) in os.environ.get("PATH", "").split(os.pathsep):
        return None
    return (f"[vacant] note: {here} is not on your PATH, so the `vacant` command may not be found "
            f"in a new terminal. Add it with: export PATH=\"{here}:$PATH\"")


def leftover_traces(home: pathlib.Path | None = None) -> list[str]:
    """解除安裝之後還留在使用者設定裡的 Vacant 痕跡（`vacant install` 的標記、possess 的區塊）。
    清單說「拆完了」不算數，量到的才算（2026-12-04：清單空了、掛鉤還在、結束碼 0）。"""
    from ..vrun import possess
    h = home or _home()
    cand = [A.claude_dir(h) / "settings.json", A.codex_home(h) / "config.toml",
            A.opencode_dir(h) / "plugin" / "vacant.js", A.pi_dir(h) / "extensions" / "vacant.ts"]
    cand += [h / spec.config_file for spec in possess.AGENTS.values()]
    cand += [pathlib.Path(rc.replace("~", str(h))) for rc in possess.RC_FILES]
    cand.append(h / possess.SYSTEMD_ENV_FILE)
    out, seen = [], set()
    for p in cand:
        if p in seen or not p.is_file():
            continue
        seen.add(p)
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        marks = [m for m in (INS.MARKER, possess.BEGIN_MARK) if m in t]
        if marks:
            out.append(f"{p} ({', '.join(marks)})")
    return out


def _rm_entry(p: pathlib.Path) -> None:
    """刪一個頂層項目。符號連結只刪連結本身，不跟過去。"""
    import shutil
    if p.is_symlink() or not p.is_dir():
        p.unlink()
    else:
        shutil.rmtree(p)


def _unremovable(p: pathlib.Path) -> list[str]:
    """刪 `p` 之前先看刪不刪得掉：父目錄要可寫；目錄底下每一層都要可讀、可寫、可進入。"""
    import os
    bad = []
    if not os.access(p.parent, os.W_OK | os.X_OK):
        bad.append(f"{p.parent} (cannot remove entries from it)")
    if p.is_dir() and not p.is_symlink():
        for d, dirs, _files in os.walk(p, onerror=lambda e: bad.append(f"{e.filename} ({e.strerror})")):
            if not os.access(d, os.R_OK | os.W_OK | os.X_OK):
                bad.append(f"{d} (not writable)")
                dirs[:] = []
    return bad


def _looks_like_09x_default(d: pathlib.Path, CR) -> bool:
    """沒有紀錄檔的預設 `~/.vacant` 能不能當成 0.9.x 建的、照名冊刪：內容只有 0.9.x 名冊名稱，
    而且至少有一個 0.9.x 的安裝痕跡——`adapters/install.json`，或 `possess/` 裡有 `state.json`／
    `uninstall_report.json` 且 `possess/` 只含 possess 名冊名稱（只用過 `vacant possess install` 的人）。"""
    import os
    try:
        names = set(os.listdir(d))
        if not names <= set(CR.KNOWN_DATA):
            return False
        if (d / "adapters" / "install.json").is_file():
            return True
        ps = d / "possess"
        if ps.is_dir() and not ps.is_symlink():
            inner = set(os.listdir(ps))
            return bool(inner & {"state.json", "uninstall_report.json"}) and inner <= set(CR.KNOWN_POSSESS_092)
    except OSError:
        return False
    return False


def _purge(args) -> int:
    """`--purge`：**只刪 Vacant 自己記錄建立的項目**（`createdrec`），其他一律不碰。

    要處理的資料夾：Vacant 的資料夾（`VACANT_HOME` 或 `~/.vacant`）；`~/.vacant`（不是資料夾本身時，
    裡面可能有 possess 預設位置的紀錄）；自訂的 `VACANT_POSSESS_HOME`。每個資料夾：
    - 有紀錄 ⇒ 刪（紀錄裡 Vacant 建的＋名冊）－原本就有的；
    - 沒有紀錄 ⇒ 只有預設 `~/.vacant`＋0.9.x 的 `adapters/install.json` 才照名冊；Vacant 的資料夾沒有紀錄
      ⇒ 整批拒絕、只列出；其他資料夾沒有紀錄 ⇒ 不碰、列成留下；
    - 紀錄壞了、資料夾讀不到 ⇒ 整批拒絕。
    刪之前逐項檢查刪不刪得掉，有一項不行就整批不刪；刪的途中出錯照樣刪其他的、最後列出失敗、
    紀錄檔留著讓人重跑。資料夾本身只在 Vacant 建的、刪完是空的時候才 `rmdir`。"""
    from .. import createdrec as CR
    from ..vrun import possess
    import os
    home = pathlib.Path.home()
    root = INS.state_root().parent
    default = _default_data_root()
    cands: list[tuple[pathlib.Path, tuple[str, ...], str]] = [(root, CR.KNOWN_DATA, "data")]
    if not _data_root_is_default() and (default.exists() or default.is_symlink()):
        cands.append((default, CR.KNOWN_DATA, "default"))
    if os.environ.get("VACANT_POSSESS_HOME"):
        cands.append((possess.state_home(home), CR.KNOWN_POSSESS_092, "possess"))
    seen: list[pathlib.Path] = []
    plans: list[tuple[pathlib.Path, list[str], list[str], bool]] = []
    keep_record: set[pathlib.Path] = set()
    refusals: list[str] = []
    notes: list[str] = []
    for d, known, kind in cands:
        if not (d.exists() or d.is_symlink()):
            continue
        if d.is_symlink():
            (refusals if kind == "data" else notes).append(
                f"{d} is a symbolic link; it is not followed" if kind == "data"
                else f"  kept (symbolic link, not followed): {d}")
            continue
        rd = d.resolve()
        if rd in seen:
            continue
        seen.append(rd)
        fallback_ok = (kind in ("data", "default") and rd == default.resolve()
                       and _looks_like_09x_default(d, CR))
        try:
            rm, keep, rc_ = CR.targets(d, known, default_root=(rd == default.resolve()),
                                       fallback_ok=fallback_ok)
        except CR.RecordError as e:
            refusals.append(f"{e}; not guessing what Vacant created there")
            continue
        except CR.NoRecord as e:
            if not e.args[0]:
                continue                      # 沒有紀錄、也沒有任何像 Vacant 的項目：這裡沒有東西要處理
            if kind == "data":
                listed = [str(d / n) for n in e.args[0]]
                if len(e.args) > 1 and e.args[1]:
                    listed.append("(not a Vacant name, which is why this directory is not treated as a 0.9.x "
                                  "Vacant directory: " + ", ".join(str(d / n) for n in e.args[1]) + ")")
                refusals.append("沒有 Vacant 的安裝紀錄，為避免刪到你的檔不動；確認後可手動刪除這些路徑 "
                                f"(no Vacant install record in {d}; nothing is deleted there so that none of "
                                f"your files are; after checking, you can delete these paths by hand):\n      "
                                + "\n      ".join(listed))
            else:
                notes.append(f"  kept (not recorded as created by Vacant): {d}")
            continue
        partial = False
        if kind == "default":
            # 不是資料夾本身的 `~/.vacant`：只處理 possess 預設位置留下的那一項；其他名冊項目不屬於這次
            partial = any(n != "possess" for n in rm)
            rm = [n for n in rm if n == "possess"]
        plans.append((d, rm, keep, rc_ and not partial))
        if partial:
            keep_record.add(d)
    if refusals:
        print("  --purge refused (nothing was deleted):\n" + "\n".join(f"    {r}" for r in refusals),
              file=sys.stderr)
        return 1
    bad = sorted({b for d, rm, _, _ in plans for n in rm for b in _unremovable(d / n)})
    if bad:
        print("  --purge refused: these cannot be removed with your permissions (nothing was deleted):\n"
              + "\n".join(f"    {b}" for b in bad), file=sys.stderr)
        return 1
    if not any(rm for _, rm, _, _ in plans) and not any(rc_ for _, _, _, rc_ in plans):
        print("  --purge: nothing Vacant created is left to delete")
        for n in notes:
            print(n)
        return 0
    for d, rm, keep, rc_ in plans:
        if rm:
            print(f"  --purge will delete from {d}:\n" + "\n".join(_purge_list_names(d, rm)))
        if keep:
            print(f"  kept (not created by Vacant) in {d}: {', '.join(keep)}")
    for n in notes:
        print(n)
    ok = bool(getattr(args, "yes", False))
    if not ok and sys.stdin is not None and sys.stdin.isatty():
        ok = input("  type 'yes' to delete it: ").strip() == "yes"
    if not ok:
        print("  not deleted (rerun with `--purge --yes`)", file=sys.stderr)
        return 1
    failed: list[str] = []
    for d, rm, keep, rc_ in plans:
        mine = []
        for n in rm:
            if not (d / n).exists() and not (d / n).is_symlink():
                continue                   # 另一個資料夾的處理已經把它刪掉了
            try:
                _rm_entry(d / n)
            except OSError as e:
                mine.append(f"{d / n}: {e.strerror or e}")
        failed += mine
        if mine or not d.is_dir():
            continue                       # 紀錄檔留著：修好之後重跑 `--purge` 還知道哪些是 Vacant 的
        try:
            if d not in keep_record:
                (d / CR.RECORD).unlink(missing_ok=True)
            if rc_ and not any(d.iterdir()):
                d.rmdir()
                print(f"  removed the empty directory {d} (Vacant created it)")
        except OSError as e:
            failed.append(f"{d}: {e.strerror or e}")
    if failed:
        print("  --purge could not delete:\n" + "\n".join(f"    {f}" for f in failed)
              + "\n  fix the permissions and run `vacant uninstall --purge` again", file=sys.stderr)
        return 1
    print("  --purge done")
    return 0


def _purge_list_names(d: pathlib.Path, names: list[str]) -> list[str]:
    rows = []
    for n in names:
        p = d / n
        try:
            size = sum(f.stat().st_size for f in ([p] if not p.is_dir() else p.rglob("*")) if f.is_file())
        except OSError:
            size = -1
        rows.append(f"    {p}  ({size} bytes)")
    return rows


def cmd_uninstall(args) -> int:
    from ..vrun import possess
    bad_vh = _relative_env_home()
    if bad_vh:
        print(f"vacant uninstall: {bad_vh}", file=sys.stderr)
        return 2
    if getattr(args, "purge", False) and args.agents:
        print("vacant uninstall: --purge removes all of Vacant's data, so it cannot be combined with "
              "--agents (nothing was changed)", file=sys.stderr)
        return 2
    if args.agents:
        names = [n for n in args.agents.split(",") if n]
        bad = [n for n in names if n not in A.AGENTS]
        if bad:
            print(f"vacant uninstall: unknown agent(s): {', '.join(bad)} (known: {', '.join(A.AGENTS)})",
                  file=sys.stderr)
            return 2
    m = INS.Manifest()
    had_manifest = m.path.is_file()
    names = names if args.agents else list(m.data["agents"])
    rc = 0
    # 0.8.0 的 `vacant install`（以及 `--observe-model`）裝的是模型通道常駐代理；整體解除安裝時一起拆。
    # ⚠ 先拆它、再拆 `vacant install` 的掛鉤（2026-12-04）：`--observe-model` 是先裝掛鉤、後裝 possess，
    #   possess 的備份裡因此含有掛鉤；倒過來拆時，possess 整檔還原把剛拆掉的掛鉤寫回去。
    #   （possess 對安裝後被改過的檔現在也只做鍵層級還原，順序不再是唯一的防線。）
    if (possess.state_home(pathlib.Path.home()) / "state.json").is_file():
        if args.agents:
            print("[vacant] the model-channel install (`vacant possess`) is still present; "
                  "remove it with `vacant possess uninstall`", file=sys.stderr)
        else:
            print("  + model-channel install found: running `vacant possess uninstall`")
            rc = possess.main(["uninstall"])
    errors = 0
    for n in names:
        for r in INS.uninstall(m, n, remove_modified=bool(getattr(args, "remove_modified", False))):
            errors += r["result"].startswith(("error:", "kept:"))
            print(f"  {n}: {r['op']:<10} {r['path']}: {r['result']}")
    if not args.agents and not m.data.get("agents"):
        # 整個拆掉＝回到預設：之前 `--budget-reminder` 的選擇不留給下一次安裝（v3.6.1，對抗審查）
        m.data.pop("budget_reminder", None)
    if had_manifest or m.data.get("agents"):   # 從沒裝過就不要替人建一份清單
        m.save()
    if errors:
        print(f"[vacant] {errors} step(s) could not be undone; they are still recorded — fix "
              f"the file (or use `--remove-modified` for files you edited) and run "
              f"`vacant uninstall` again", file=sys.stderr)
        rc = 1
    if not args.agents:
        left = leftover_traces()
        if left:
            print("[vacant] uninstall is NOT complete: Vacant's hooks/blocks are still in:\n"
                  + "\n".join(f"  {x}" for x in left)
                  + "\n  remove those entries by hand (look for `vacant-intake` / `vacant possess`), "
                    "then run `vacant uninstall` again", file=sys.stderr)
            rc = rc or 1
    root = INS.state_root().parent
    if getattr(args, "purge", False):
        still = list(m.data.get("agents") or {})
        why = []
        if still:
            why.append(f"hooks are still recorded for: {', '.join(still)}")
        if (possess.state_home(pathlib.Path.home()) / "state.json").exists():
            why.append(f"the model-channel install is still recorded "
                       f"({possess.state_home(pathlib.Path.home()) / 'state.json'})")
        if rc != 0 and not why:
            why.append("the uninstall above reported problems")
        if why:
            print("  --purge refused (nothing was deleted): " + "; ".join(why)
                  + ". The install record and backups are what let `vacant uninstall` finish; "
                    "fix that first, then run `vacant uninstall --purge` again", file=sys.stderr)
            return rc or 1
        return _purge(args)
    if rc == 0 and root.is_dir() and any(root.iterdir()):
        print(f"  kept: {root} (signing keys, step records with transcript copies, hook events, backups "
              f"of your original config). `vacant uninstall --purge` deletes it.")
    return rc


def status() -> dict[str, dict]:
    m = INS.Manifest()
    out = {}
    found = A.detect()
    for n in A.AGENTS:
        ops = m.ops(n)
        checks = []
        for op in ops:
            p = pathlib.Path(op["path"])
            if op["op"] == "file":
                if not p.exists():
                    state = "missing"
                else:
                    import hashlib
                    state = ("present" if hashlib.sha256(p.read_bytes()).hexdigest() == op["sha256"]
                             else "modified")
            elif op["op"] == "json_hooks":
                try:
                    txt = p.read_text(encoding="utf-8") if p.exists() else ""
                    state = "present" if INS.MARKER in txt else "missing"
                except OSError:
                    state = "unreadable"
            else:
                state = ("present" if p.exists() and INS.BLOCK_END in p.read_text(encoding="utf-8")
                         else "missing")
            checks.append({"op": op["op"], "path": str(p), "state": state})
        out[n] = {"binary": found.get(n), "installed": bool(ops), "config": checks}
    return out


def cmd_adapters(args) -> int:
    st = status()
    if args.json:
        print(json.dumps(st, indent=2))
        return 0
    for n, s in st.items():
        states = [c["state"] for c in s["config"]]
        summary = ("not installed" if not s["installed"] else
                   "configured" if all(x == "present" for x in states) else
                   "DRIFTED: " + ", ".join(f"{c['path']} {c['state']}" for c in s["config"]
                                           if c["state"] != "present"))
        print(f"  {n:<9} binary={s['binary'] or '-':<40} {summary}")
    print("  ('configured' means the files are in place; whether a hook fires is only known "
          "from its events in ~/.vacant/intake/hooks/events.jsonl)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="vacant")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("do", help="run an agent headless in an isolated workspace, then submit "
                                 "its work to the intake",
                      epilog="Summary markers: + added, ~ modified, - deleted; N/M = passed/total tests; "
                             "exit codes: 0 accepted/unchecked, 40 acceptance failed, 43 void/conflict, 130 interrupted.")
    p.add_argument("agent", nargs="?", default="",
                   help=f"one of {', '.join(A.AGENTS)}, or `auto` (pick by this task family's "
                        f"record; explores until each has enough runs)")
    p.add_argument("--cmd", help="any CLI instead: a template with {prompt} / {workspace}")
    p.add_argument("--prompt")
    p.add_argument("--prompt-file")
    p.add_argument("--contract")
    p.add_argument("--in-place", action="store_true",
                   help="work in the project itself instead of an isolated copy")
    p.add_argument("--attempts", type=int, help="override contract.attempts.max")
    p.add_argument("--timeout", type=float, default=1800.0)
    p.add_argument("--no-hooks", action="store_true",
                   help="do not add Vacant's per-run hooks (process + workspace only)")
    p.add_argument("--sandbox", default="auto")
    p.add_argument("--feedback-mode", choices=("localized", "generic", "none"),
                   default="localized",
                   help="what the next attempt is told: the traced findings (default), the "
                        "generic check summary, or nothing (a fresh re-draw)")
    p.add_argument("--attempt-timeout", type=float, default=600.0,
                   help="without a contract: seconds per attempt (total stays under --timeout)")
    p.add_argument("--check",
                   help="without a contract: shell command used as acceptance (exit 0 = accept)")
    p.add_argument("--protect", action="append", default=[], metavar="PATH_OR_GLOB",
                   help="without a contract: file, directory, or glob to restore before acceptance "
                        "and never write back (repeatable)")
    p.add_argument("--hooks", action="store_true",
                   help="without a contract: also add Vacant's per-step hooks (off by default)")
    p.add_argument("--policy", choices=("restart", "controller"), default="restart",
                   help="without a contract: retry policy — restart (default, fresh workspace) "
                        "or controller (evidence-based keep/repair/restore/restart)")
    p.add_argument("--stream", action="store_true",
                   help="without a contract: stream agent stdout/stderr directly to the terminal while running (off by default)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_do, extra=[])

    p = sp.add_parser("install", help="add Vacant's hooks to each agent's own config")
    p.add_argument("--agents", help="comma list (default: all four)")
    p.add_argument("--force", action="store_true", help="write config even if the binary is "
                                                         "not found")
    p.add_argument("--observe-model", action="store_true",
                   help="also install the optional model-traffic proxy (`vacant possess`)")
    p.add_argument("--skill", action="store_true",
                   help="also add Vacant's skill file (it becomes part of the agent's prompt)")
    from . import mode as _mode
    p.add_argument("--mode", choices=list(_mode.MODES), default=None,
                   help="feedback level after install (default evidence): block keeps sending the "
                        "work back until the requested file exists")
    p.add_argument("--budget-reminder", action=argparse.BooleanOptionalAction, default=None,
                   help="remind the agent to write the requested file when its stated turn budget is "
                        "nearly used up (off by default: in the preregistered local batch, more of the "
                        "extra answers it produced were wrong than right)")
    p.set_defaults(func=cmd_install)

    p = sp.add_parser("uninstall", help="remove only what `vacant install` added")
    p.add_argument("--agents")
    p.add_argument("--remove-modified", action="store_true",
                   help="also delete Vacant's files you edited after install (a copy is kept under backups/)")
    p.add_argument("--purge", action="store_true",
                   help="after a clean uninstall, list and delete the data directory (~/.vacant: keys, "
                        "records, events, backups)")
    p.add_argument("--yes", action="store_true", help="with --purge: do not ask")
    p.set_defaults(func=cmd_uninstall)

    p = sp.add_parser("adapters", help="which agents exist and whether Vacant's config is still "
                                       "in place")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_adapters)
    return ap


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw[:1] == ["hook"]:
        from .hook import main as hook_main
        return hook_main(raw[1:])
    extra: list[str] = []
    if "--" in raw:  # `vacant do pi --prompt … -- --model x`：`--` 之後原樣交給 agent
        i = raw.index("--")
        raw, extra = raw[:i], raw[i + 1:]
    args = build_parser().parse_args(raw)
    args.extra = extra
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        # 這裡不知道專案的狀態（install／uninstall／hook／有契約的 do 都會落到這裡），只說已中斷
        print("[vacant] interrupted.", file=sys.stderr)
        return 130
    except C.ContractError as e:
        print("vacant: contract problems:\n" + "\n".join(f"  - {p}" for p in e.problems),
              file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"vacant: {e}", file=sys.stderr)
        return 2

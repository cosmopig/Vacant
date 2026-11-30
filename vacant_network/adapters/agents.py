"""agents — 四個 agent 各自的**翻譯表**：怎麼找、怎麼 headless 跑、掛鉤裝在哪、技能放哪。

這支在架構裡承重什麼：`adapters/__init__.py` 說共通的是什麼；這裡寫**不共通的那一小撮**。
判斷（`hookpolicy.py`）與收件（`intake/`）都不在這裡——這裡只有格式與路徑。

每一格的證據等級寫在旁邊（技能那一欄：放對位置是 [DOC]；**有沒有真的被列給模型**看
`ops/intake/evidence_20260924/SUMMARY.md` 的「skill listed」欄——那才是量到的）：
- [RUN] ＝ 2026-09-24 在本機用真 binary ＋ 假模型（`ops/intake/mock_model.py`）跑過；
- [DOC] ＝ 官方文件；[SRC] ＝ 讀過 agent 原始碼／型別宣告；[REPO] ＝ 本 repo 既有實測紀錄。

| agent | headless | 每一跑加掛鉤（不動使用者設定） | 常駐安裝（`vacant install`） | 技能 |
|---|---|---|---|---|
| Claude Code | `claude -p … --output-format json` [RUN] | `--settings <檔>`（**只認最後一個**；帶 `disableAllHooks:false`，旗標層勝過專案／本機層）[RUN] | `$CLAUDE_CONFIG_DIR`（預設 `~/.claude`）`/settings.json` 的 `hooks.<Event>[]` 附加帶標記項目 [DOC] | `…/skills/vacant/SKILL.md` [DOC] |
| Codex | `codex exec --json -C <ws> -s workspace-write --skip-git-repo-check …` [RUN] | `-c hooks.<Event>=…`＋`-c hooks.state=…`（信任雜湊自己算）[RUN] | `~/.codex/config.toml` 尾端附加帶標記的掛鉤＋信任區塊 [RUN] | `~/.codex/skills/vacant/SKILL.md` [DOC] |
| OpenCode | `opencode run --format json --dir <絕對路徑> …` [RUN] | `OPENCODE_CONFIG_CONTENT` 併入 `plugin:["file://…/vacant.js"]`（深合併；**不用** `OPENCODE_CONFIG_DIR`）[RUN] | `~/.config/opencode/plugin/vacant.js` [RUN] | `~/.config/opencode/skill/vacant/SKILL.md` [DOC] |
| pi | `pi -p --mode json …` [RUN] | `-e <extension.ts>`／`--skill <dir>` [RUN: `pi --help`] | `~/.pi/agent/extensions/vacant.ts`（自動載入）[RUN] | `~/.pi/agent/skills/vacant/SKILL.md` [DOC] |

⚠ 常駐安裝（`settings.json`）**沒有** `disableAllHooks:false` 守衛：在 `bypassPermissions`
模式下，agent 寫一份 `.claude/settings.local.json {"disableAllHooks":true}` 就能讓互動工作階段
的掛鉤全部停火（agent-claude 對照 T2_tamper_plain）。每一跑的 `--settings` 有那道守衛。
（`ConfigChange` 掛鉤擋得下那次修改——量過，**但這裡沒有實作**。）

⚠ **`--bare`（Claude Code）會關掉所有掛鉤，含 `--settings` 帶進去的**（agent-claude 對照 §2.4）。
`vacant do claude` 拒絕 `--bare`；互動使用者自己打 `--bare` 就是沒有掛鉤——那一次仍然要
經過收件口才能進目的端，只是少了交件前的回饋。
"""
from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import shutil
import sys
import tempfile
from importlib import resources
from typing import Any, Callable

from . import install as INS
from .run import Launch

MARK = INS.MARKER


def hook_argv(agent: str, event: str) -> list[str]:
    """掛鉤要執行的指令。用 `sys.executable -m` ⇒ 不依賴 PATH 上的 `vacant`
    （PyPI 另一個 `vacant` 套件會蓋掉那支指令，README 開頭那一節）。"""
    return [sys.executable, "-m", "vacant_network", "hook", agent, event]


def hook_command(agent: str, event: str) -> str:
    import shlex
    return shlex.join(hook_argv(agent, event)) + f"  # {MARK}"


def skill_text() -> str:
    return resources.files("vacant_network.adapters").joinpath("assets/SKILL.md").read_text(
        encoding="utf-8")


def which(names: tuple[str, ...]) -> str | None:
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def _marked(p: pathlib.Path) -> bool:
    try:
        return p.is_file() and MARK in p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def persistent_hook_file(agent: str, home: pathlib.Path | None = None) -> pathlib.Path | None:
    """`vacant install` 裝過的常駐掛鉤檔（還在、還帶標記）⇒ 回它的路徑，否則 `None`。

    每一跑的注入要先看這個：常駐的那份會**自己載入**，再注入一份 ⇒ 同一個事件跑兩次
    （pi 兩個不同檔、OpenCode 兩個外掛、Codex 兩個設定層都是加法的）——
    停止檢查跑兩遍、回饋送兩則、輪數一次算兩輪。
    """
    h = home or pathlib.Path.home()
    cand = {"claude": claude_dir(h) / "settings.json",
            "pi": pi_dir(h) / "extensions" / "vacant.ts",
            "opencode": opencode_dir(h) / "plugin" / "vacant.js",
            "codex": codex_home(h) / "config.toml"}.get(agent)
    return cand if cand is not None and _marked(cand) else None


# ── Claude Code ───────────────────────────────────────────────────────

def claude_dir(home: pathlib.Path) -> pathlib.Path:
    """Claude Code 讀 `$CLAUDE_CONFIG_DIR`，沒設才是 `~/.claude`（agent-claude 對照 §2.1）。"""
    x = os.environ.get("CLAUDE_CONFIG_DIR")
    return pathlib.Path(x).expanduser() if x else home / ".claude"


def claude_hooks_doc(*, include_session_end: bool = True) -> dict[str, Any]:
    def entry(ev: str, matcher: str | None, timeout: int) -> dict[str, Any]:
        e: dict[str, Any] = {"hooks": [{"type": "command", "command": hook_command("claude", ev),
                                        "timeout": timeout}]}
        if matcher:
            e["matcher"] = matcher
        return e
    # PostToolUse／PostToolUseFailure／SubagentStop：可究責追緝的病歷（trace/capture.py）——
    # 每一步寫了什麼、輸出是什麼、子 agent 的逐字稿（DECISION_20260924_ACCOUNTABLE_TRACE）
    hooks = {"PreToolUse": [entry("PreToolUse", "*", 30)],
             "PostToolUse": [entry("PostToolUse", "*", 30)],
             "PostToolUseFailure": [entry("PostToolUseFailure", "*", 30)],
             "SubagentStart": [entry("SubagentStart", None, 30)],
             "SubagentStop": [entry("SubagentStop", None, 30)],
             "UserPromptSubmit": [entry("UserPromptSubmit", None, 30)],
             "Stop": [entry("Stop", None, 600)]}
    if include_session_end:
        hooks["SessionEnd"] = [entry("SessionEnd", None, 10)]
    return hooks


def _claude_user_disabled_hooks() -> bool:
    try:
        doc = json.loads((claude_dir(pathlib.Path.home()) / "settings.json").read_text())
        return isinstance(doc, dict) and doc.get("disableAllHooks") is True
    except (OSError, ValueError):
        return False


def claude_run_settings(*, with_hooks: bool = True,
                        force_enable: bool = True) -> dict[str, Any]:
    """每一跑的 `--settings`：掛鉤＋明示 `disableAllHooks:false`（旗標層勝過專案／本機層，
    agent 在工作中改 `.claude/settings.local.json` 關掉掛鉤的那一招因此無效——
    agent-claude 對照 `T2_tamper_explicitfalse`）。常駐安裝還在時只帶守衛、不帶掛鉤
    （掛鉤由使用者層那一份提供，不重複）。"""
    doc: dict[str, Any] = {"disableAllHooks": False} if force_enable else {}
    if with_hooks:
        # SessionEnd 也要：追緝在那一刻封存逐字稿、收尾病歷（交件由 `VACANT_HOOK_NO_SUBMIT` 擋掉，
        # `vacant do` 自己交）
        doc["hooks"] = claude_hooks_doc(include_session_end=True)
    return doc


def claude_build(prompt: str, ws: pathlib.Path, *, hooks: bool = True,
                 extra: list[str] | None = None) -> Launch:
    if extra and "--bare" in extra:
        raise ValueError("--bare disables every hook (including Vacant's); refusing")
    argv = [which(("claude",)) or "claude", "-p", prompt, "--output-format", "json",
            "--permission-mode", "acceptEdits", "--allowedTools", "Bash"]
    cleanup: Callable[[], None] | None = None
    if hooks:
        # 使用者自己在 settings.json 設了 `disableAllHooks: true` ⇒ 尊重它（不替他把
        # 他自己的掛鉤重新打開）；代價是這一跑沒有 Vacant 的掛鉤，收件口照樣把關。
        user_off = _claude_user_disabled_hooks()
        fd, path = tempfile.mkstemp(prefix="vacant-claude-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(claude_run_settings(
                with_hooks=persistent_hook_file("claude") is None and not user_off,
                force_enable=not user_off), f)
        argv += ["--settings", path]

        def cleanup(p: str = path) -> None:
            if os.path.exists(p):
                os.unlink(p)
    note = "claude -p"
    if hooks and _claude_user_disabled_hooks():
        note += " (hooks NOT injected: the user's settings.json sets disableAllHooks)"
    return Launch(argv=argv + list(extra or []),
                  env={"VACANT_HOOK_NO_SUBMIT": "1"}, note=note, cleanup=cleanup)


def claude_install(m: INS.Manifest, home: pathlib.Path, *, skill: bool = False) -> list[dict[str, Any]]:
    d = claude_dir(home)
    ops = [INS.add_json_hooks(m, "claude", d / "settings.json", claude_hooks_doc())]
    if skill:
        ops.append(INS.put_file(m, "claude", d / "skills" / "vacant" / "SKILL.md", skill_text()))
    return ops


# ── pi ────────────────────────────────────────────────────────────────

#: pi extension：把 pi 的事件轉給 `vacant hook pi …`，讀回 `{"action","reason"}`。
#: 事件名與回傳型別讀自 pi 0.87.1 的 `dist/core/extensions/types.d.ts` [SRC]：
#:   `tool_call` → `{block, reason}`；`agent_before_settle` → `{entries, continue}`
#:   （一次延續；`custom_message` 草稿會成為下一則訊息）；`session_shutdown`；
#:   `turn_end` → 同樣的 `{entries}`（草稿搭下一通本來就要送出的請求；零設定 v3 的回合預算提醒）。
#:   ⚠ pi 把**最後一個**處理器回的 `entries` 當結果（pi 0.87.1 `runner.js` emitBoundary），所以回傳時要接在
#:   `event.entries`（前面的擴充已經加的草稿）後面，不能只回自己的——否則會把別的擴充的訊息蓋掉。
PI_EXTENSION = r"""// Vacant (vacant-intake) — generated by `vacant install`; remove with `vacant uninstall`.
// Forwards pi events to `vacant hook pi <event>` and applies the decision it prints.
import { spawn } from "node:child_process";

const ARGV = %(argv)s;
const TIMEOUT = { prompt: 30000, pre_tool: 30000, post_tool: 30000, stop: %(timeout_ms)d, session_end: 30000,
                  turn_check: 20000 };

// Zero-config v3: a turn budget the agent was told about (e.g. "a hard budget of 15 model turns" in its
// system prompt). Only the system prompt counts: a budget nobody enforces is not read from the person's
// words. The LAST such sentence wins: a harness appends its cap after the project's own instructions
// (AGENTS.md and the like, which pi also puts into the system prompt). TURNS counts every model turn in
// this process, the same way a turn cap counts them — except the synthetic turn pi runs right after an
// abort (it sends nothing to the model). ABORTED: this request was cut off (a cap, or the person's Esc).
// LAST_FINAL: the last model turn was a final answer (no tool calls). A cap that aborts in its own
// turn_end handler stops pi before agent_before_settle even then, so the agent said it was done and
// the delivery check never ran; the session end runs it afterwards, for the person only (v3.2).
const BUDGET_RE = %(budget_re)s;
let BUDGET = null;
let TURNS = 0;
let ABORTED = false;
let LAST_FINAL = false;
let LAST_TEXT = "";
let LAST_STOP = null;   // how the last real turn ended (pi's stopReason): "error" ⇒ the check runs after a model error
// Model usage accumulator (in-memory, O(1) per turn_end, never blocks; signed into chain at stop/session_end).
let USAGE = { calls: 0, input: 0, output: 0, cacheRead: 0, cacheWrite: 0,
              hasTokens: false, hasCacheRead: false, hasCacheWrite: false, missingTokens: false,
              models: new Set() };

function addUsage(msg, ctx) {
  try {
    USAGE.calls += 1;
    const m = (msg && msg.model) || mid(ctx);
    if (m) USAGE.models.add(String(m));
    const u = msg && msg.usage;
    const num = (v) => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.trunc(v) : null);
    if (u && typeof u === "object") {
      const iv = num(u.input ?? u.input_tokens ?? u.inputTokens);
      const ov = num(u.output ?? u.output_tokens ?? u.outputTokens);
      if (iv !== null && ov !== null) {
        USAGE.input += iv;
        USAGE.output += ov;
        USAGE.hasTokens = true;
        const cr = num(u.cacheRead ?? u.cache_read_tokens ?? u.cache_read_input_tokens);
        const cw = num(u.cacheWrite ?? u.cache_write_tokens ?? u.cache_creation_input_tokens);
        if (cr !== null) { USAGE.cacheRead += cr; USAGE.hasCacheRead = true; }
        if (cw !== null) { USAGE.cacheWrite += cw; USAGE.hasCacheWrite = true; }
        return;
      }
    }
    USAGE.missingTokens = true;
  } catch (e) {}
}

function usageSnapshot() {
  if (USAGE.calls <= 0) return undefined;
  const out = {
    source: "pi_hook",
    calls: USAGE.calls,
    input_tokens: USAGE.hasTokens ? USAGE.input : null,
    output_tokens: USAGE.hasTokens ? USAGE.output : null,
    complete: USAGE.hasTokens && !USAGE.missingTokens,
    models_claimed: [...USAGE.models].sort(),
  };
  if (USAGE.hasCacheRead) out.cache_read_tokens = USAGE.cacheRead;
  if (USAGE.hasCacheWrite) out.cache_write_tokens = USAGE.cacheWrite;
  if (!out.complete) out.note = "some or all pi turn_end events lacked token usage";
  return out;
}

function readBudget(text) {
  try {
    let n = NaN;
    for (const m of String(text || "").matchAll(new RegExp(BUDGET_RE.source, "gi"))) n = Number(m[1]);
    return Number.isFinite(n) && n >= 4 ? n : null;
  } catch (e) { return null; }
}

// Asynchronous on purpose: a stop check can take minutes, and spawnSync would freeze
// pi's TUI and streaming for that long. Every handler below is awaited by pi.
function ask(event, payload, ms) {
  return new Promise((resolve) => {
    let out = "";
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); } };
    try {
      const child = spawn(ARGV[0], [...ARGV.slice(1), event], { stdio: ["pipe", "pipe", "ignore"] });
      const timer = setTimeout(() => { try { child.kill("SIGKILL"); } catch (e) {} finish({ action: "allow" }); },
                               ms || TIMEOUT[event] || 30000);
      child.stdout.on("data", (b) => { out += b; });
      child.on("error", () => { clearTimeout(timer); finish({ action: "allow" }); });
      child.on("close", () => {
        clearTimeout(timer);
        try {
          const line = out.trim().split("\n").pop() || "";
          finish(line ? JSON.parse(line) : { action: "allow" });
        } catch (e) { finish({ action: "allow" }); }   // a broken hook must not kill the agent
      });
      child.stdin.end(JSON.stringify(payload || {}));
    } catch (e) {
      finish({ action: "allow" });
    }
  });
}

function sid(ctx) {
  try { return ctx.sessionManager.getSessionId(); } catch (e) { return undefined; }
}

function mid(ctx) {   // the model pi says it is using (a claim, not an observation)
  try { return ctx.model ? `${ctx.model.provider}/${ctx.model.id}` : undefined; } catch (e) { return undefined; }
}

// The agent's last message of this turn (Vacant checks claims such as "tests pass" against the record).
function finalText(event) {
  try {
    const ms = (event && event.context && event.context.llmMessages) || [];
    for (let i = ms.length - 1; i >= 0; i--) {
      const m = ms[i];
      if (!m || m.role !== "assistant") continue;
      const t = typeof m.content === "string" ? m.content : text(m.content);
      if (t && t.trim()) return t.slice(0, 20000);
    }
  } catch (e) {}
  return undefined;
}

function text(content) {
  try { return (content || []).filter((c) => c && c.type === "text").map((c) => c.text).join("\n"); }
  catch (e) { return undefined; }
}

// pi has no built-in sub-agents: extensions (like the shipped `subagent` example) start another
// pi process. This process leaves one fixed mark in its environment (its root session, its pid,
// its project); a pi started from it accepts the mark only if that pid is still alive, is one of
// its own ancestors, and works in the same project. Then it reports itself as a sub-agent of that
// session: its turn end is not the task's end and its exit does not end the session. Which call
// started it is worked out by Vacant from the task text, not from the mark.
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import * as nodePath from "node:path";

const MARK = "VACANT_PI_PARENT";
const SELF = "VACANT_PI_SELF";

function parentOf(pid) {
  try {   // Linux
    const m = /\nPPid:\s*(\d+)/.exec(readFileSync(`/proc/${pid}/status`, "utf8"));
    if (m) return Number(m[1]);
  } catch (e) {}
  try {   // macOS and others
    return Number(execFileSync("ps", ["-o", "ppid=", "-p", String(pid)], { encoding: "utf8" }).trim());
  } catch (e) { return 0; }
}

function isAncestor(pid) {
  let p = process.ppid;
  for (let i = 0; i < 64 && p > 1; i++) {
    if (p === pid) return true;
    p = parentOf(p);
  }
  return false;
}

function inside(child, parent) {
  const c = nodePath.resolve(child), p = nodePath.resolve(parent);
  return c === p || c.startsWith(p + nodePath.sep);
}

function loadParent() {
  try {   // an extension reload in this same process keeps what it was
    const s = JSON.parse(process.env[SELF] || "null");
    if (s && s.pid === process.pid) return s.parent || null;
  } catch (e) {}
  let m = null;
  try { m = JSON.parse(process.env[MARK] || "null"); } catch (e) { m = null; }
  const ok = m && typeof m.pid === "number" && m.pid !== process.pid && m.session &&
             isAncestor(m.pid) && m.cwd && inside(process.cwd(), m.cwd);
  const parent = ok ? { session: m.session, parent_agent: m.agent } : null;
  process.env[SELF] = JSON.stringify({ pid: process.pid, parent });
  return parent;
}

const PARENT = loadParent();
let CHILD_STARTED = false;

function mark(ctx) {   // what a pi started from this process will read
  const me = sid(ctx);
  if (!me) return;
  process.env[MARK] = JSON.stringify({
    session: PARENT ? PARENT.session : me, pid: process.pid, cwd: process.cwd(),
    agent: PARENT ? me : undefined });
}

function who(ctx) {
  const base = { cwd: ctx.cwd, session_id: sid(ctx) };
  if (!PARENT || PARENT.session === base.session_id) return base;
  return { ...base, parent_session_id: PARENT.session, parent_agent_id: PARENT.parent_agent };
}

export default function (pi) {
  // Accountable trace: the task message (is a wrong value in the answer something the task gave?).
  pi.on("before_agent_start", async (event, ctx) => {
    mark(ctx);
    ABORTED = false;
    LAST_FINAL = false;
    LAST_TEXT = "";
    LAST_STOP = null;
    if (BUDGET === null) BUDGET = readBudget(event && event.systemPrompt);
    const w = who(ctx);
    if (w.parent_session_id && !CHILD_STARTED) {
      CHILD_STARTED = true;
      await ask("subagent_start", { ...w, task: (event && event.prompt) || undefined });
    }
    await ask("prompt", { ...w, prompt: event && event.prompt });
    return undefined;
  });
  // A request typed while the agent is still running (queued as a steer / follow-up) never reaches
  // before_agent_start; record it too, so it is the person's and starts a fresh feedback budget.
  // Idle input is left to before_agent_start (recording it here too would count it twice).
  pi.on("input", async (event, ctx) => {
    if (!event || !event.streamingBehavior || event.source === "extension") return undefined;
    await ask("prompt", { ...who(ctx), prompt: event.text || "" });
    return undefined;
  });
  pi.on("tool_call", async (event, ctx) => {
    mark(ctx);
    const d = await ask("pre_tool", { ...who(ctx), tool: event.toolName, input: event.input || {},
                                      call_id: event.toolCallId, model: mid(ctx) });
    if (d.action === "deny") return { block: true, reason: d.reason };
    return undefined;
  });
  // Accountable trace: what each step returned (the step's writes are Vacant's own diff).
  pi.on("tool_result", async (event, ctx) => {
    await ask("post_tool", { ...who(ctx), tool: event.toolName, input: event.input || {},
                             call_id: event.toolCallId, output: text(event.content),
                             is_error: !!event.isError, model: mid(ctx) });
    return undefined;
  });
  // Zero-config v3: near the end of a stated turn budget, if a file the request asks for does not exist
  // yet, one short reminder rides the request that goes out next anyway (no extra model request; never on
  // the capped turn itself, which is already aborted). Without a stated budget nothing is sent here.
  pi.on("turn_end", async (event, ctx) => {
    const synthetic = ABORTED && event && event.message && event.message.stopReason === "error";
    if (!synthetic) {
      TURNS += 1;
      const m = (event && event.message) || {};
      addUsage(m, ctx);
      LAST_STOP = m.stopReason || null;
      LAST_FINAL = !((event && event.toolResults) || []).length && m.stopReason === "stop";
      LAST_TEXT = LAST_FINAL ? String((typeof m.content === "string" ? m.content : text(m.content)) || "")
                               .slice(0, 20000) : "";
    }
    if (ctx.signal && ctx.signal.aborted) ABORTED = true;
    try {
      if (BUDGET === null && ctx.getSystemPrompt) BUDGET = readBudget(ctx.getSystemPrompt());
    } catch (e) {}
    if (BUDGET === null || who(ctx).parent_session_id) return undefined;
    const left = BUDGET - TURNS;
    if (left < 1 || left > 2) return undefined;
    if (ctx.signal && ctx.signal.aborted) return undefined;
    if (!event || !(event.toolResults || []).length) return undefined;   // a final answer goes to the stop check
    const d = await ask("turn_check", { ...who(ctx), turn: TURNS, budget: BUDGET });
    if (d.action === "continue" && d.reason) {
      return { entries: [...((event && event.entries) || []),
                         { type: "custom_message", customType: "vacant-budget", content: d.reason, display: true }] };
    }
    return undefined;
  });
  pi.on("agent_before_settle", async (event, ctx) => {
    if (who(ctx).parent_session_id) return undefined;   // a sub-agent's turn end is not the task's end
    const d = await ask("stop", { ...who(ctx), final_text: finalText(event), turn: TURNS, budget: BUDGET,
                                  last_stop: LAST_STOP || undefined, model_usage: usageSnapshot() });
    if (d.action === "continue" && d.reason) {
      return { entries: [...((event && event.entries) || []),
                         { type: "custom_message", customType: "vacant-check", content: d.reason, display: true }],
               continue: true };
    }
    // The delivery note is for the person, never for the model; print mode (-p) has no UI and
    // gets nothing on screen (scripts read pi's output), the note stays in Vacant's data folder.
    try { if (d.note && ctx.hasUI && ctx.ui) ctx.ui.notify(d.note, "info"); } catch (e) {}
    return undefined;
  });
  pi.on("session_shutdown", async (event, ctx) => {
    // reason: quit | reload | new | resume | fork — only `quit` ends the work
    const w = who(ctx);
    // said done, then stopped (a cap's abort, or exactly the stated budget used up) before the check
    // could run. Over the stated budget means nobody enforces it (v3.1), so only TURNS === BUDGET counts.
    const late = !w.parent_session_id && LAST_FINAL && (ABORTED || (BUDGET !== null && TURNS === BUDGET));
    // the check after the end (v3.2/v3.3) gets the same time limit as the Stop check, not session_end's 30 s
    await ask(w.parent_session_id ? "subagent_stop" : "session_end",
              { ...w, reason: (event && event.reason) || undefined, turn: TURNS, budget: BUDGET,
                aborted: ABORTED, final_answer: LAST_FINAL,
                final_text: late ? LAST_TEXT || undefined : undefined,
                report: w.parent_session_id && LAST_TEXT ? LAST_TEXT : undefined,
                model_usage: usageSnapshot() },
              !w.parent_session_id && (late || ABORTED) ? TIMEOUT.stop : undefined);
  });
}
"""

#: 回合預算的樣子（JS 的 `BUDGET_RE` 由這一份產生；`trace/budget.py` 用同一份）。只認「上限／預算……數字＋（模型的）回合」，
#: 例：「You have a hard budget of 15 model turns」「at most 20 turns」；「at most 6 steps」「up to 5 iterations」不算
#: （v3.1：專案說明裡常有「計畫最多 6 步」這種話，pi 也會把它放進系統提示——2026-09-26 審查）。取**最後一個**。
BUDGET_RE_SRC = (r"\b(?:budget|limit|maximum|max|at most|no more than|up to)\b[^.\n]{0,40}?\b(\d{1,4})\s+"
                 r"(?:model\s+|agent\s+|llm\s+)?turns\b")


def pi_extension_text(timeout_ms: int = 600_000) -> str:
    return PI_EXTENSION % {"argv": json.dumps(hook_argv("pi", "")[:-1]),
                           "timeout_ms": timeout_ms,
                           "budget_re": "/" + BUDGET_RE_SRC.replace("/", r"\/") + "/i"}


def pi_build(prompt: str, ws: pathlib.Path, *, hooks: bool = True,
             extra: list[str] | None = None) -> Launch:
    argv = [which(("pi",)) or "pi", "-p", "--mode", "json"]
    cleanup: Callable[[], None] | None = None
    if hooks and (installed := persistent_hook_file("pi")) is not None:
        # 同一個檔再給一次 `-e`：pi 以正規路徑去重（只載一次）[agent-pi 對照 RUN]，
        # 使用者關掉自動探索時仍然載得到。
        argv += ["-e", str(installed)]
    elif hooks:
        d = pathlib.Path(tempfile.mkdtemp(prefix="vacant-pi-"))
        (d / "vacant.ts").write_text(pi_extension_text(), encoding="utf-8")
        argv += ["-e", str(d / "vacant.ts")]

        def cleanup(p: pathlib.Path = d) -> None:
            shutil.rmtree(p, ignore_errors=True)
    return Launch(argv=argv + list(extra or []) + [prompt],
                  env={"VACANT_HOOK_NO_SUBMIT": "1", "PI_SKIP_VERSION_CHECK": "1"},
                  note="pi -p", cleanup=cleanup)


def pi_dir(home: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(os.environ.get("PI_CODING_AGENT_DIR") or (home / ".pi" / "agent"))


def pi_install(m: INS.Manifest, home: pathlib.Path, *, skill: bool = False) -> list[dict[str, Any]]:
    d = pi_dir(home)
    ops = [INS.put_file(m, "pi", d / "extensions" / "vacant.ts", pi_extension_text())]
    if skill:
        ops.append(INS.put_file(m, "pi", d / "skills" / "vacant" / "SKILL.md", skill_text()))
    return ops


# ── OpenCode ──────────────────────────────────────────────────────────

#: OpenCode 外掛（`tool.execute.before` 丟例外 ＝ 拒絕 [REPO: AGENT_HOOKS_MEASURED; RUN]）。
#: ⚠ OpenCode 1.18 的外掛 API **沒有任何能讓一回合繼續的掛鉤**（binary 裡的掛鉤名只有
#:   `tool.execute.before/after`、`command.execute.before`、`experimental.chat.*.transform`、
#:   `permission.ask`——後者在 1.18.32 宣告了但**從來不觸發**——與通知型的 `event`），
#:   而 `opencode run` 在第一個 `session.idle` 就結束（v1.18.31 `run.ts:793-797`）。所以：
#:   - 互動 TUI：idle 時沒過 ⇒ 用 SDK client 把回饋當下一則訊息送回（有輪數上限；2026-09-25 在真的 TUI 裡
#:     量過：模型收到、改好、accept——`ops/accountability/e2e_tui.py`）。這則訊息在 OpenCode 的畫面上
#:     是一則使用者訊息（模型也把它當使用者訊息收到）；病歷認得出它是 Vacant 的回饋，不記成人說的；
#:   - `opencode run`：**沒有交件前的回饋**（2026-09-24 端到端實測：模型沒看到回饋）；
#:   - 工作階段結束：`event` 在 `run` 裡是 fire-and-forget（約 40 ms 後行程就結束），
#:     **`dispose()` 會被 await** ⇒ 交件放在 `dispose`，用 `globalThis` 旗標防重入
#:     （外掛在同一個行程裡可能被初始化不只一次）[agent-opencode 對照 §4]。
#:   - `session.idle` 也會替子 agent 的 session 觸發，而且比父 session 早 ⇒ 用
#:     `session.created` 的 `info.parentID` 記下子 session，idle 時略過。
#:   - 使用者訊息：`chat.message`（SDK 型別裡有；2026-09-25 在 1.18.32 的 TUI 裡量到它對人打的每一則、也對外掛
#:     用 `session.prompt` 送回的回饋觸發）⇒ 送 `prompt`：病歷記得到任務文字，人的新要求重新算回饋輪數
#:     （回饋那幾則帶著回饋開頭，`hook._person_prompt` 不算）。
#: OpenCode 2.x（npm `@opencode/cli`，2.0.24 的載入器）只收「default export 是帶 `id` 與 `setup`／`effect`
#: 函式的物件」，裸函式會被拒（`Plugin must export a default definition…`）——那裡 Vacant 會**安靜地沒有作用**。
#: ⇒ 一個 default 物件 `{ id, server, setup }`：1.18.x 讀 `server`（舊實作，行為不變）；2.x 呼叫 `setup`
#:   （`ctx.tool.hook("execute.before/after")`、`ctx.session.hook("prompt")`、`ctx.event.subscribe`、
#:   `ctx.session.prompt({sessionID, text})`、`ctx.location.directory`；回傳的清理函式取代 `dispose`）。
#:   1.18.35 兩個都會呼叫，`setup` 拿到的是沒有 tool／session／event／location 的預覽 ctx ⇒ 直接返回，不重複掛。
#:   2.x 那一側的簽名來自 `@opencode/plugin@2.0.24` 的型別與 2.0.24 執行檔裡的載入器；2026-10-07 用假模型
#:   （OpenAI 相容的本機假伺服器、假掛鉤腳本）在真的 2.0.24 與 1.18.35 上跑過：載入、prompt、工具前後、
#:   `execute.before` 丟例外＝拒絕、交件前檢查帶 `final_text`、回饋送回且第二輪會跑。**沒有用真模型、沒有在 TUI 裡量**。
#:   2.0.24 一回合的結束是 `session.execution.succeeded`（不把 `session.idle`、別的客戶端開的 `session.created` 交給外掛）。
#:   ⚠ 2.x 的外掛跑在背景服務（`serve --service`）裡：環境變數只在那個服務**由這一跑啟動**時才帶得進去。
#: 同一處修掉三個缺陷：回饋送出前先把 session 移出 busy（1.x 優先用 `promptAsync`）——否則回饋那一回合的 idle
#: 被吞掉、第二輪不會跑；stop 帶最後一則助理訊息當 `final_text`（拿不到就不帶，不丟例外）；
#: 每個根 session 各自收到 `session_end`（以前只有這個行程看到的第一個）。
OPENCODE_PLUGIN = r"""// Vacant (vacant-intake) — generated by `vacant install`; remove with `vacant uninstall`.
import { spawn } from "node:child_process";

const ARGV = %(argv)s;
const TIMEOUT = { prompt: 30000, pre_tool: 30000, post_tool: 30000, stop: %(timeout_ms)d, session_end: 30000 };

function ask(event, payload, ms) {
  return new Promise((resolve) => {
    let out = "";
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); } };
    try {
      const child = spawn(ARGV[0], [...ARGV.slice(1), event], { stdio: ["pipe", "pipe", "ignore"] });
      const timer = setTimeout(() => { try { child.kill("SIGKILL"); } catch (e) {} finish({ action: "allow" }); },
                               ms || TIMEOUT[event] || 30000);
      child.stdout.on("data", (b) => { out += b; });
      child.on("error", () => { clearTimeout(timer); finish({ action: "allow" }); });
      child.on("close", () => {
        clearTimeout(timer);
        try {
          const line = out.trim().split("\n").pop() || "";
          finish(line ? JSON.parse(line) : { action: "allow" });
        } catch (e) { finish({ action: "allow" }); }   // a broken hook must not kill the agent
      });
      child.stdin.end(JSON.stringify(payload || {}));
    } catch (e) {
      finish({ action: "allow" });
    }
  });
}

// `opencode run` ends at the first idle: feedback could never be delivered there, so the
// stop check would only add latency. The session-end submission still runs.
// `vacant do` says so with VACANT_OPENCODE_NONINTERACTIVE; argv is only a fallback — in OpenCode 2.x
// the plugin runs in a separate `serve` process whose argv says nothing about `run`.
const NI_ENV = (typeof process !== "undefined" && process.env && process.env.VACANT_OPENCODE_NONINTERACTIVE) || "";
const NONINTERACTIVE = NI_ENV !== "" ? NI_ENV === "1"
  : (process.argv.includes("run") && !process.argv.includes("-i") && !process.argv.includes("--interactive"));

const g = globalThis;
g.__vacantChildSessions = g.__vacantChildSessions || new Map();   // child session id -> parent id
g.__vacantStopBusy = g.__vacantStopBusy || new Set();   // one stop check per session at a time
g.__vacantArgs = g.__vacantArgs || new Map();           // callID -> args (for the post_tool record)
g.__vacantRoots = g.__vacantRoots || new Set();         // every root session seen (each gets its session_end)
g.__vacantEndedSessions = g.__vacantEndedSessions || new Set();
g.__vacantLastText = g.__vacantLastText || new Map();   // session id -> { msg, parts } (2.x events)
g.__vacantUsage = g.__vacantUsage || new Map();         // session id -> usage snapshot (best-effort)

function noteRoot(sessionID) {
  if (sessionID && !g.__vacantChildSessions.has(sessionID)) g.__vacantRoots.add(sessionID);
}

function noteChild(sessionID, parentID) {
  if (!sessionID || !parentID) return;
  g.__vacantChildSessions.set(sessionID, parentID);
  g.__vacantRoots.delete(sessionID);   // a step seen before its session.created was not a root
}

// Who is acting: a child session is a sub-agent; the trace keys the work by the root session.
function who(sessionID) {
  const parent = g.__vacantChildSessions.get(sessionID);
  if (!parent) {
    noteRoot(sessionID);
    return { session_id: sessionID };
  }
  let root = parent;
  for (let i = 0; i < 16 && g.__vacantChildSessions.has(root); i++) root = g.__vacantChildSessions.get(root);
  return { session_id: sessionID, parent_session_id: parent, root_session_id: root };
}

// Session end: one submission per root session (not only the first one this process saw).
async function endAll(directory) {
  for (const cid of g.__vacantChildSessions.keys()) {
    g.__vacantStoppedChildren = g.__vacantStoppedChildren || new Set();
    if (g.__vacantStoppedChildren.has(cid)) continue;
    g.__vacantStoppedChildren.add(cid);
    await ask("subagent_stop", { cwd: directory, ...who(cid), reason: "session_end" });
  }
  const roots = [...g.__vacantRoots].filter((id) => !g.__vacantEndedSessions.has(id));
  if (roots.length === 0) {
    if (g.__vacantEnded) return;
    g.__vacantEnded = true;
    await ask("session_end", { cwd: directory, session_id: undefined });
    return;
  }
  g.__vacantEnded = true;
  for (const id of roots) {
    g.__vacantEndedSessions.add(id);
    g.__vacantLastText.delete(id);
    const mu = g.__vacantUsage.get(id);
    g.__vacantUsage.delete(id);
    await ask("session_end", { cwd: directory, session_id: id, ...(mu ? { model_usage: mu } : {}) });
  }
}

function withTimeout(p, ms) {
  let timer;
  const t = new Promise((resolve) => { timer = setTimeout(() => resolve(undefined), ms); });
  return Promise.race([p, t]).finally(() => clearTimeout(timer));
}

function usageFromMessagesV1(list) {
  try {
    let calls = 0, input = 0, output = 0, cacheRead = 0, cacheWrite = 0;
    let hasTokens = false, hasCR = false, hasCW = false, missing = false;
    const models = new Set();
    const num = (v) => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.trunc(v) : null);
    for (const m of list || []) {
      if (!m || !m.info || m.info.role !== "assistant") continue;
      calls += 1;
      const mid = m.info.modelID || m.info.model;
      const pid = m.info.providerID;
      if (mid) models.add(pid && !String(mid).includes("/") ? `${pid}/${mid}` : String(mid));
      const t = m.info.tokens || m.info.usage;
      if (t && typeof t === "object") {
        const iv = num(t.input ?? t.input_tokens);
        const ov = num(t.output ?? t.output_tokens);
        if (iv !== null && ov !== null) {
          input += iv; output += ov; hasTokens = true;
          const c = t.cache || {};
          const cr = num(c.read ?? t.cacheRead ?? t.cache_read_tokens);
          const cw = num(c.write ?? t.cacheWrite ?? t.cache_write_tokens);
          if (cr !== null) { cacheRead += cr; hasCR = true; }
          if (cw !== null) { cacheWrite += cw; hasCW = true; }
          continue;
        }
      }
      missing = true;
    }
    if (calls <= 0) return undefined;
    const out = {
      source: "opencode_hook", calls,
      input_tokens: hasTokens ? input : null, output_tokens: hasTokens ? output : null,
      complete: hasTokens && !missing, models_claimed: [...models].sort(),
    };
    if (hasCR) out.cache_read_tokens = cacheRead;
    if (hasCW) out.cache_write_tokens = cacheWrite;
    if (!out.complete) out.note = "some or all OpenCode assistant messages lacked token counts";
    return out;
  } catch (e) { return undefined; }
}

// The last assistant message of a session (1.x SDK), best-effort: never throws.
async function lastTextV1(client, id) {
  try {
    if (!client || !client.session || typeof client.session.messages !== "function") return undefined;
    const res = await withTimeout(client.session.messages({ path: { id } }), 5000);
    const list = (res && (res.data || res)) || [];
    if (!Array.isArray(list)) return undefined;
    const mu = usageFromMessagesV1(list);
    if (mu) g.__vacantUsage.set(id, mu);
    for (let i = list.length - 1; i >= 0; i--) {
      const m = list[i] || {};
      if (!m.info || m.info.role !== "assistant") continue;
      const text = (m.parts || []).filter((p) => p && p.type === "text" && !p.synthetic)
                                  .map((p) => p.text || "").join("\n");
      return text.trim() ? text : undefined;
    }
  } catch (e) { /* no final text: the test-claim check just does not run */ }
  return undefined;
}

// Stop check at idle. The id leaves the busy set BEFORE feedback is sent: the idle that ends the
// feedback turn must get its own check (otherwise the second round never runs).
async function stopCheck(id, directory, finalText, send, toast) {
  if (!id || g.__vacantChildSessions.has(id) || g.__vacantStopBusy.has(id)) return;
  g.__vacantStopBusy.add(id);
  let d = { action: "allow" };
  try {
    const text = await finalText();
    const mu = g.__vacantUsage.get(id);
    d = await ask("stop", { cwd: directory, session_id: id, ...(text ? { final_text: text } : {}),
                            ...(mu ? { model_usage: mu } : {}) });
    // the note is for the PERSON (a toast), never for the model; best-effort, never throws
    if (d && d.note && typeof toast === "function") { try { await toast(String(d.note)); } catch (e) {} }
  } catch (e) {
    d = { action: "allow" };
  } finally {
    g.__vacantStopBusy.delete(id);
  }
  if (d && d.action === "continue" && d.reason) {
    try { await send(d.reason); } catch (e) { /* the session has moved on */ }
  }
}

async function reopenChildIfStopped(id, directory, task) {
  if (!id || !g.__vacantChildSessions.has(id)) return;
  if (g.__vacantStoppedChildren && g.__vacantStoppedChildren.has(id)) {
    g.__vacantStoppedChildren.delete(id);
    await ask("subagent_start", { cwd: directory, ...who(id), reason: "resumed", ...(task ? { task } : {}) });
  }
}

// OpenCode 1.x: `server` receives { client, directory } and returns the hook map.
async function server({ client, directory }) {
  if (g.__vacantApi === "v2") return {};   // the 2.x setup already hooked this process
  g.__vacantApi = "v1";
  return {
    "tool.execute.before": async (input, output) => {
      await reopenChildIfStopped(input && input.sessionID, directory);
      const args = (output && output.args) || {};
      if (input && input.callID) g.__vacantArgs.set(input.callID, args);
      const d = await ask("pre_tool", { tool: input && input.tool, input: args,
                                  call_id: input && input.callID, cwd: directory,
                                  ...who(input && input.sessionID) });
      if (d.action === "deny") {
        if (input && input.callID) g.__vacantArgs.delete(input.callID);
        throw new Error(d.reason || "blocked by Vacant");
      }
    },
    // Accountable trace: the task message; a new request from the person also starts a fresh
    // feedback budget. Fires for every user message — Vacant's own feedback sent back with
    // session.prompt too; the hook tells those apart (they carry the feedback header).
    "chat.message": async (input, output) => {
      const parts = (output && output.parts) || [];
      const text = parts.filter((p) => p && p.type === "text" && !p.synthetic)
                        .map((p) => p.text || "").join("\n");
      if (!text.trim()) return;
      await reopenChildIfStopped(input && input.sessionID, directory, text);
      await ask("prompt", { prompt: text, cwd: directory, ...who(input && input.sessionID) });
    },
    // Accountable trace: what each step returned (the step's writes are Vacant's own diff).
    "tool.execute.after": async (input, output) => {
      const id = input && input.callID;
      const args = (id && g.__vacantArgs.get(id)) || (input && input.args) || {};
      if (id) g.__vacantArgs.delete(id);
      await ask("post_tool", { tool: input && input.tool, input: args, call_id: id,
                               output: output && output.output, cwd: directory,
                               ...who(input && input.sessionID) });
    },
    event: async ({ event }) => {
      if (!event) return;
      const props = event.properties || {};
      if (event.type === "session.created" && props.info && props.info.parentID) {
        noteChild(props.info.id, props.info.parentID);
        await ask("subagent_start", { cwd: directory, ...who(props.info.id) });
      } else if (event.type === "session.created" && props.info) {
        noteRoot(props.info.id);
      } else if (event.type === "session.deleted" && props.info && g.__vacantChildSessions.has(props.info.id)) {
        g.__vacantStoppedChildren = g.__vacantStoppedChildren || new Set();
        if (!g.__vacantStoppedChildren.has(props.info.id)) {
          g.__vacantStoppedChildren.add(props.info.id);
          await ask("subagent_stop", { cwd: directory, ...who(props.info.id), reason: "deleted" });
        }
      }
      if (event.type === "session.idle" && g.__vacantChildSessions.has(props.sessionID)) {
        g.__vacantStoppedChildren = g.__vacantStoppedChildren || new Set();
        if (!g.__vacantStoppedChildren.has(props.sessionID)) {
          g.__vacantStoppedChildren.add(props.sessionID);
          const ft = await lastTextV1(client, props.sessionID);
          await ask("subagent_stop", { cwd: directory, ...who(props.sessionID), reason: "idle",
                                       ...(ft ? { report: ft } : {}) });
        }
      }
      if (event.type === "session.idle" && !NONINTERACTIVE) {
        const id = props.sessionID;
        await stopCheck(id, directory, () => lastTextV1(client, id), async (text) => {
          if (!client || !client.session) return;
          const body = { path: { id }, body: { parts: [{ type: "text", text }] } };
          // promptAsync returns at once; the blocking prompt is only the fallback for older SDKs.
          if (typeof client.session.promptAsync === "function") await client.session.promptAsync(body);
          else await client.session.prompt(body);
        }, async (note) => {
          // 1.x TUI toast (only exists when a TUI is attached); otherwise the note stays in delivery.md
          const t = client && client.tui;
          if (t && typeof t.showToast === "function") {
            await withTimeout(t.showToast({ body: { message: note.slice(0, 500), variant: "info" } }), 3000);
          }
        });
      }
    },
    dispose: async () => { await endAll(directory); },
  };
}

function toolOutputV2(input) {
  try {
    if (!input) return undefined;
    if (input.status === "error") {
      const e = input.error || {};
      return typeof e === "string" ? e : (e.message || JSON.stringify(e));
    }
    const r = input.result || {};
    if (typeof r.content === "string") return r.content;
    if (Array.isArray(r.content)) {
      const t = r.content.map((c) => (typeof c === "string" ? c : (c && c.type === "text" ? c.text || "" : "")))
                         .filter((s) => s).join("\n");
      if (t) return t;
    }
    if (r.output !== undefined) return typeof r.output === "string" ? r.output : JSON.stringify(r.output);
  } catch (e) { /* the record keeps the call without its output */ }
  return undefined;
}

// OpenCode 2.x: `setup` receives the plugin context and returns a cleanup function.
// 1.18.x also calls setup, with a preview context that lacks these domains — the hooks are
// already in place through `server` there, so a preview context does nothing.
async function setup(ctx) {
  if (!ctx?.tool || !ctx?.session || !ctx?.event || !ctx?.location) return;
  if (g.__vacantApi === "v1") return;
  g.__vacantApi = "v2";
  const directory = ctx.location.directory;
  const regs = [];
  const hook = async (domain, name, fn) => {
    try { regs.push(await domain.hook(name, fn)); } catch (e) { /* this hook is unavailable */ }
  };
  // 2.0.24 does not hand plugins `session.created` for a session another client opened, so a
  // sub-agent is recognised by asking for the session once (best-effort, never throws).
  // The in-flight promise is stored per id and every caller awaits it: two concurrent first calls of a
  // new child session must not see it as a root while session.get is still pending.
  const known = new Map();
  const learn = (id) => {
    if (!id || g.__vacantChildSessions.has(id)) return Promise.resolve();
    if (known.has(id)) return known.get(id);
    const p = (async () => {
      try {
        const info = await withTimeout(ctx.session.get({ sessionID: id }), 3000);
        if (info && info.parentID) noteChild(id, info.parentID);
      } catch (e) { /* unknown: treated as a root session */ }
    })();
    known.set(id, p);
    return p;
  };
  // 2.x has no documented toast API: try the shapes a context might offer, best-effort, never throw.
  const toast = async (note) => {
    const msg = note.slice(0, 500);
    // [owner, method name]: called as a method so a class-based API keeps its `this`
    const cands = [[ctx.ui, "toast"], [ctx.ui, "showToast"], [ctx.toast, "show"], [ctx, "toast"], [ctx, "notify"]];
    for (const [o, k] of cands) {
      if (o && typeof o[k] === "function") { await withTimeout(Promise.resolve(o[k]({ message: msg, variant: "info" })), 3000); return; }
    }
  };
  await hook(ctx.tool, "execute.before", async (input) => {
    await learn(input && input.sessionID);
    const d = await ask("pre_tool", { tool: input && input.tool, input: (input && input.input) || {},
                                      call_id: input && input.id, cwd: directory,
                                      ...who(input && input.sessionID) });
    if (d.action === "deny") throw new Error(d.reason || "blocked by Vacant");
  });
  await hook(ctx.tool, "execute.after", async (input) => {
    await learn(input && input.sessionID);
    await ask("post_tool", { tool: input && input.tool, input: (input && input.input) || {},
                             call_id: input && input.id, output: toolOutputV2(input), cwd: directory,
                             ...who(input && input.sessionID) });
  });
  // The task message (and Vacant's own feedback, which the hook tells apart by its header).
  await hook(ctx.session, "prompt", async (input) => {
    const text = (input && input.prompt && input.prompt.text) || "";
    // a new user request starts a new turn: the last turn's text must not be sent as its final_text
    if (input && input.sessionID) g.__vacantLastText.delete(input.sessionID);
    if (!text.trim()) return;
    await learn(input && input.sessionID);
    await ask("prompt", { prompt: text, cwd: directory, ...who(input && input.sessionID) });
  });
  const ac = new AbortController();
  const onEvent = (ev) => {
    if (!ev) return;
    const data = ev.data || {};
    if (ev.type === "session.created") {
      if (data.parentID) noteChild(data.sessionID, data.parentID);
      else noteRoot(data.sessionID);
    } else if (ev.type === "session.text.ended" && data.sessionID) {
      const cur = g.__vacantLastText.get(data.sessionID);
      const parts = cur && cur.msg === data.assistantMessageID ? cur.parts : [];
      parts.push(data.text || "");
      g.__vacantLastText.set(data.sessionID, { msg: data.assistantMessageID, parts });
    } else if (ev.type === "session.execution.succeeded" && !NONINTERACTIVE) {
      // The end of a turn. 2.0.24 does not deliver `session.idle` to plugins (measured); a turn
      // that failed or was interrupted gets no check.
      const id = data.sessionID;
      const atEnd = g.__vacantLastText.get(id);
      // not awaited: a long check must not hold up the events of other sessions
      learn(id).then(() => stopCheck(id, directory, async () => {
        const cur = g.__vacantLastText.get(id);
        g.__vacantLastText.delete(id);   // consumed: a later tool-only turn has no text of its own
        const text = cur ? cur.parts.join("\n") : "";
        return text.trim() ? text : undefined;
      }, async (text) => { await ctx.session.prompt({ sessionID: id, text }); }, toast)).catch(() => {})
        // a sub-agent session is skipped by stopCheck and never consumes its text: drop it here
        // (only if no newer turn has replaced it meanwhile)
        .finally(() => { if (atEnd && g.__vacantLastText.get(id) === atEnd) g.__vacantLastText.delete(id); });
    }
  };
  (async () => {
    try {
      for await (const ev of ctx.event.subscribe({ signal: ac.signal })) {
        try { onEvent(ev); } catch (e) { /* one bad event must not end the loop */ }
      }
    } catch (e) { /* the stream closed */ }
  })();
  return async () => {
    ac.abort();
    for (const r of regs) { try { await r.dispose(); } catch (e) {} }
    await endAll(directory);
  };
}

// One default export that both loaders accept: 1.18.x reads `server` (and `id` for a file plugin),
// 2.x requires `id` plus `setup` (an object, not a bare function).
export default { id: "vacant", server, setup };
"""


def opencode_plugin_text(timeout_ms: int = 600_000) -> str:
    return OPENCODE_PLUGIN % {"argv": json.dumps(hook_argv("opencode", "")[:-1]),
                              "timeout_ms": timeout_ms}


def opencode_build(prompt: str, ws: pathlib.Path, *, hooks: bool = True,
                   extra: list[str] | None = None) -> Launch:
    # `--dir` 一定給絕對路徑：相對的 `--dir` 會接在（可能過期的）PWD 後面。
    argv = [which(("opencode",)) or "opencode", "run", "--format", "json",
            "--dir", str(pathlib.Path(ws).resolve())]
    # 外掛在 2.x 跑在另一個 `serve` 行程裡，看 argv 認不出 `run` ⇒ 明講這一跑沒有交件前回饋可送。
    env = {"VACANT_HOOK_NO_SUBMIT": "1", "VACANT_OPENCODE_NONINTERACTIVE": "1"}
    cleanup: Callable[[], None] | None = None
    note = "opencode run"
    merged = opencode_merge_content(os.environ.get("OPENCODE_CONFIG_CONTENT"), "file:///x")
    if hooks and persistent_hook_file("opencode") is not None:
        note += " (hooks: the installed global plugin)"
    elif hooks and merged is None:
        # 使用者自己的 `OPENCODE_CONFIG_CONTENT` 解析不了（例如 JSONC 註解）：
        # 寧可這一跑沒有掛鉤，也不要把使用者的設定換掉。收件口照樣把關。
        note += " (hooks NOT injected: OPENCODE_CONFIG_CONTENT is not plain JSON)"
    elif hooks:
        d = pathlib.Path(tempfile.mkdtemp(prefix="vacant-opencode-"))
        (d / "vacant.js").write_text(opencode_plugin_text(), encoding="utf-8")
        # 加法式注入：`OPENCODE_CONFIG_CONTENT` 是深合併的一層（config.ts:482-490），
        # `plugin` 陣列會去重合併；**併進**使用者原本的值，不覆寫。
        # ⚠ 不用 `OPENCODE_CONFIG_DIR`：它同時改掉全域 AGENTS.md 的讀取位置
        #   （`core/global.ts:64`），使用者的全域規則會從提示裡消失（agent-opencode 對照 §0-3）。
        env["OPENCODE_CONFIG_CONTENT"] = opencode_merge_content(
            os.environ.get("OPENCODE_CONFIG_CONTENT"), (d / "vacant.js").as_uri()) or ""

        def cleanup(p: pathlib.Path = d) -> None:
            shutil.rmtree(p, ignore_errors=True)
    return Launch(argv=argv + list(extra or []) + [prompt], env=env, note=note,
                  cleanup=cleanup)


def opencode_merge_content(existing: str | None, plugin_uri: str) -> str | None:
    """把外掛併進使用者的 `OPENCODE_CONFIG_CONTENT`；解析不了 ⇒ `None`（不注入、不覆寫）。"""
    try:
        doc = json.loads(existing) if existing and existing.strip() else {}
    except ValueError:
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("plugin", []), list):
        return None
    plugins = list(doc.get("plugin") or [])
    if plugin_uri not in plugins:
        plugins.append(plugin_uri)
    doc["plugin"] = plugins
    return json.dumps(doc, ensure_ascii=False)


def opencode_dir(home: pathlib.Path) -> pathlib.Path:
    x = os.environ.get("XDG_CONFIG_HOME")
    return (pathlib.Path(x) if x else home / ".config") / "opencode"


def opencode_install(m: INS.Manifest, home: pathlib.Path, *, skill: bool = False) -> list[dict[str, Any]]:
    d = opencode_dir(home)
    ops = [INS.put_file(m, "opencode", d / "plugin" / "vacant.js", opencode_plugin_text())]
    if skill:
        ops.append(INS.put_file(m, "opencode", d / "skill" / "vacant" / "SKILL.md", skill_text()))
    return ops


# ── Codex ─────────────────────────────────────────────────────────────
#
# Codex 的掛鉤要「受信任」才會跑，而且**不受信任時靜默略過**（agent-codex 對照 §3.3）。
# 信任＝`hooks.state."<來源路徑>:<事件>:<群組>:<處理器>".trusted_hash`，雜湊是對
# `{"event_name", "hooks":[handler], "matcher"?}` 的 canonical JSON 取 sha256——
# 2026-09-24 對照 `codex app-server hooks/list` 的 currentHash 逐位元重現過 [SRC+RUN]。
# ⇒ 每一跑可以用 `-c hooks.*` 加掛鉤、用 `-c hooks.state=…` 同時給信任，不寫任何使用者檔案。
# 常駐安裝：在使用者 `config.toml` 尾端附加一個有頭尾標記的區塊（掛鉤＋信任），
# `vacant uninstall` 整段移除（使用者沒改過就逐位元還原）。

CODEX_SESSION_SRC = "/<session-flags>/config.toml"
#: SessionEnd 在 Codex 被夾在 1–3 秒（`normalize_command_hook`），而且只是建議性的。
CODEX_TIMEOUTS = {"UserPromptSubmit": 30, "PreToolUse": 30, "PostToolUse": 30,
                  "SubagentStart": 30, "SubagentStop": 30, "Stop": 600, "SessionEnd": 3}
_CODEX_SNAKE = {"UserPromptSubmit": "user_prompt_submit",
                "PreToolUse": "pre_tool_use", "PostToolUse": "post_tool_use",
                "SubagentStart": "subagent_start", "SubagentStop": "subagent_stop",
                "Stop": "stop", "SessionEnd": "session_end"}
#: 每一跑與常駐安裝都掛的事件（UserPromptSubmit／PostToolUse／SubagentStop／SessionEnd 是追緝的
#: 任務訊息、病歷與逐字稿封存；
#: `-c` 加的掛鉤也到得了子 agent [capture-codex §0-5 RUN]）
CODEX_EVENTS = ("UserPromptSubmit", "PreToolUse", "PostToolUse", "SubagentStart",
                "SubagentStop", "Stop", "SessionEnd")


def codex_handler(event: str) -> dict[str, Any]:
    return {"type": "command", "command": hook_command("codex", event),
            "timeout": CODEX_TIMEOUTS[event], "async": False}


def codex_hook_hash(event: str, handler: dict[str, Any], matcher: str | None = None) -> str:
    import hashlib
    ident: dict[str, Any] = {"event_name": _CODEX_SNAKE[event], "hooks": [handler]}
    if matcher is not None:
        ident["matcher"] = matcher
    s = json.dumps(ident, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(s.encode()).hexdigest()


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def codex_run_overrides(events: tuple[str, ...] = CODEX_EVENTS) -> list[str]:
    args = ["--enable", "hooks", "--disable", "unbounded_connection_retries"]
    state = []
    for ev in events:
        h = codex_handler(ev)
        handler_toml = (f'{{type="command",command={_toml_str(h["command"])},'
                        f'timeout={h["timeout"]},async=false}}')
        args += ["-c", f"hooks.{ev}=[{{hooks=[{handler_toml}]}}]"]
        key = f"{CODEX_SESSION_SRC}:{_CODEX_SNAKE[ev]}:0:0"
        state.append(f'{_toml_str(key)}={{trusted_hash={_toml_str(codex_hook_hash(ev, h))},'
                     f'enabled=true}}')
    args += ["-c", "hooks.state={" + ",".join(state) + "}"]
    return args


def codex_build(prompt: str, ws: pathlib.Path, *, hooks: bool = True,
                extra: list[str] | None = None) -> Launch:
    # 沙箱用 `workspace-write`（exec 的預設其實是 read-only，連工作區都寫不進去）；
    # **不**像舊 gateshim 那樣開 `danger-full-access`——別把別人的圍牆拆掉再量
    # （COMPLETE_MEDIATION §0.1）。`--disable unbounded_connection_retries`：上游死掉時
    # 預設是無限重連（agent-codex 對照 fact 12），launcher 的逾時之外再加一道。
    # 先宣告這個工作區的信任層級：不宣告的話 Codex 每一次 exec 都會自己在使用者的
    # `config.toml` 附加一條 `[projects."<ws>"] trust_level="trusted"`——`vacant do` 每一跑
    # 都是新目錄，使用者的設定檔就一跑長一條（2026-09-24 實測；帶這個 `-c` 就不寫）。
    wsa = str(pathlib.Path(ws).resolve())
    argv = [which(("codex",)) or "codex", "exec", "--json", "--skip-git-repo-check",
            "-C", wsa, "-s", "workspace-write",
            "-c", f"projects={{{_toml_str(wsa)}={{trust_level=\"trusted\"}}}}"]
    note = "codex exec"
    if hooks and persistent_hook_file("codex") is not None:
        # 使用者層已經有我們的掛鉤＋信任：再從 `-c` 加一份 ⇒ 兩個設定層各跑一次。
        argv += ["--enable", "hooks", "--disable", "unbounded_connection_retries"]
        note += " (hooks: the installed config.toml block)"
    elif hooks:
        argv += codex_run_overrides()
    else:
        argv += ["--disable", "unbounded_connection_retries"]
    return Launch(argv=argv + list(extra or []) + [prompt],
                  env={"VACANT_HOOK_NO_SUBMIT": "1"}, note=note)


def codex_home(home: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(os.environ.get("CODEX_HOME") or (home / ".codex"))


def codex_config_block(cfg_path: pathlib.Path, existing: dict[str, Any]) -> str:
    """附加在使用者 `config.toml` 尾端的區塊：三個掛鉤＋它們的信任項目。

    信任鍵裡的群組索引＝使用者自己在同一個檔裡已經有幾組同事件的掛鉤（我們附加在後面）。
    ⚠ 不用 profile：`profile = "vacant"` 在 0.156.1 是**遺留鍵，Codex 直接拒絕啟動**
    （2026-09-24 端到端實測，rc=1）——一個會讓 agent 起不來的安裝比沒裝更糟。
    ⚠ 不設 `[features] hooks`：0.156.1 預設就是 true（`codex features list`），而且使用者
    若已有 `[features]` 表，再附加一個會讓整份檔不合法。
    """
    lines: list[str] = []
    hooks_existing = existing.get("hooks") if isinstance(existing.get("hooks"), dict) else {}
    for ev in CODEX_EVENTS:
        h = codex_handler(ev)
        lines += [f"[[hooks.{ev}]]", f"[[hooks.{ev}.hooks]]", 'type = "command"',
                  f"command = {_toml_str(h['command'])}", f"timeout = {h['timeout']}",
                  "async = false", ""]
    # Codex 用**沒有解析符號連結**的 `$CODEX_HOME/config.toml` 當信任鍵的來源路徑；
    # `~/.codex` 是個連結（dotfiles）時，只寫解析後的那個 ⇒ 三個掛鉤都「不受信任」、
    # 被安靜略過（2026-09-24 對抗審查用 `codex app-server hooks/list` 重現）。兩種拼法都寫。
    spellings = [cfg_path]
    if cfg_path.resolve() != cfg_path:
        spellings.append(cfg_path.resolve())
    for ev in CODEX_EVENTS:
        gi = len(hooks_existing.get(ev) or []) if isinstance(hooks_existing, dict) else 0
        for sp in spellings:
            key = f"{sp}:{_CODEX_SNAKE[ev]}:{gi}:0"
            lines += [f"[hooks.state.{_toml_str(key)}]",
                      f"trusted_hash = {_toml_str(codex_hook_hash(ev, codex_handler(ev)))}",
                      "enabled = true", ""]
    return "\n".join(lines)


def codex_install(m: INS.Manifest, home: pathlib.Path, *, skill: bool = False) -> list[dict[str, Any]]:
    import tomllib
    d = codex_home(home)
    cfg = d / "config.toml"
    cur = tomllib.loads(INS.strip_block(cfg.read_text(encoding="utf-8"))) if cfg.is_file() else {}
    ops = [INS.add_toml_block(m, "codex", cfg,
                              codex_config_block(pathlib.Path(os.path.abspath(cfg)), cur))]
    if skill:
        ops.append(INS.put_file(m, "codex", d / "skills" / "vacant" / "SKILL.md", skill_text()))
    return ops


# ── registry ──────────────────────────────────────────────────────────

@dataclasses.dataclass(frozen=True)
class AgentSpec:
    name: str
    binaries: tuple[str, ...]
    build: Callable[..., Launch]
    install: Callable[..., list[dict[str, Any]]]   # (manifest, home, *, skill=False)
    hook_install_note: str


AGENTS: dict[str, AgentSpec] = {
    "claude": AgentSpec("claude", ("claude",), claude_build, claude_install,
                        "hooks in ~/.claude/settings.json"),
    "codex": AgentSpec("codex", ("codex",), codex_build, codex_install,
                       "trusted hooks appended to config.toml"),
    "opencode": AgentSpec("opencode", ("opencode",), opencode_build, opencode_install,
                          "global plugin"),
    "pi": AgentSpec("pi", ("pi",), pi_build, pi_install, "global extension"),
}


def detect() -> dict[str, str | None]:
    return {n: which(s.binaries) for n, s in AGENTS.items()}


def generic_build(template: list[str]) -> Callable[..., Launch]:
    """任何 CLI：`vacant do --cmd 'mytool --task {prompt}'`。沒有掛鉤，只有行程＋工作區。"""
    def build(prompt: str, ws: pathlib.Path, *, hooks: bool = True,
              extra: list[str] | None = None) -> Launch:
        argv = [a.replace("{prompt}", prompt).replace("{workspace}", str(ws)) for a in template]
        return Launch(argv=argv + list(extra or []), note="generic")
    return build

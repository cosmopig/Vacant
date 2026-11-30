"""capture — **四個 agent 的原生掛鉤 → 病歷**：誰（行動者）、哪一步（步驟 id）、輸出、逐字稿。

這支在架構裡承重什麼（`decisions/DECISION_20260924_ACCOUNTABLE_TRACE.md` §三、§4.8 K1/K6/K12）：

`adapters/hook.py` 每收到一個掛鉤事件就叫 `observe()`。這裡只做翻譯，記錄本身在 `recorder.py`：

| 平台 | 步驟 id | 行動者（子 agent） | 模型 | 失敗 |
|---|---|---|---|---|
| Claude Code | `tool_use_id` | `agent_id`／`agent_type`（只在子 agent 裡出現） | 掛鉤沒有；工作階段結束時從逐字稿補（`claimed`） | `PostToolUseFailure.error` |
| Codex | `tool_use_id`（＝Responses `call_id`） | `agent_id`／`agent_type`；`session_id` 是根工作階段 | 掛鉤帶**要求的** slug（`claimed`） | 沒有失敗事件（apply_patch 失敗不發 PostToolUse ⇒ `post_missing`） |
| OpenCode | 外掛送 `callID` | 子 session（外掛以 `session.created.parentID` 記下） | — | `output` 內容 |
| pi | 外掛送 `toolCallId` | pi 沒有內建子 agent | 外掛送 `ctx.model.id`（`claimed`） | `isError` |

量測底稿：`ops/accountability/capture/`（[RUN]＝真 binary＋假模型實跑）。

**什麼時候記**：專案有契約（`vacant.toml`）⇒ 記在契約所在的專案根；否則只在
`VACANT_TRACE=1` 時記在 `cwd`。`VACANT_TRACE=0` 一律不記。家目錄與 `/` 不記（一掃就是整台機器）。

## 誠實邊界（改碼請保留）

1. 這支在掛鉤行程裡跑，**任何例外都由呼叫端吞掉並記錯**（`hook.py` 誠實邊界 1）——
   記不到的那一段，下一次 `pre` 會把改動記成缺口，而不是讓 agent 停擺。
2. 逐字稿是 agent 自己寫的檔（Claude 在 `~/.claude/projects/`、Codex 的 rollout）：
   工作階段結束時把它**封存**（雜湊＋內容進版本庫＋簽進鏈），之後的竄改可察覺；
   封存之前的竄改看不出來。從逐字稿讀出的模型 id 一律標 `claimed`。
3. 一則使用者訊息是誰說的（`classify`）只看掛鉤送來的內容：人貼上一段形狀完全一樣的信封、一字不差地
   打出 agent 排過的提示（沒開追緝時比的是 `$VACANT_HOME/intake/hooks/scheduled_*.json` 裡的雜湊）、
   或在 agent 排過 `/loop` 記號的工作階段裡貼上帶著那一種標題行的一段，都會被當成不是人說的；
   agent 在殼層裡自己呼叫 `vacant hook` 偽造一則「人打的」，這裡看不出來（字串層的擋在 `hookpolicy`）。偽造的那一則最多成為**它自己那個工作階段**的任務訊息——
   `*`／`do:<run>` 這兩種工作階段鍵掛鉤記不出來（`reserved_session`）。
4. `vacant do` 開出來的工作階段靠環境變數 `VACANT_DO_RUN` 認（掛鉤行程從 agent 繼承）：agent 沒把環境傳給
   掛鉤行程 ⇒ `run.do` 記的那一筆任務訊息對它不算數（它自己的提示掛鉤記的那一則照樣算），重試提示整段記成
   人說的——接在後面、`run.do` 記過的回饋原文照樣在追緝時逐字拿掉（`blame.Trace.prompt_text`），改寫過的拿不掉。
   偽造掛鉤時自己帶上這個環境變數，也能把一個工作階段標成那一跑的（同第 3 條，這裡看不出來）。
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import pathlib
import re
import time
from typing import Any

from . import recorder as R

#: 原生事件名 → 這支認得的動作（沒列的不記）
ACTIONS = {
    "UserPromptSubmit": "prompt", "prompt": "prompt",
    "PreToolUse": "pre", "PostToolUse": "post", "PostToolUseFailure": "post",
    "SubagentStop": "subagent_stop", "SubagentStart": "subagent_start",
    "Stop": "stop", "SessionEnd": "session_end",
    "pre_tool": "pre", "post_tool": "post", "stop": "stop", "session_end": "session_end",
    "subagent_start": "subagent_start", "subagent_stop": "subagent_stop", "turn_end": "turn_end",
}
MAX_TRANSCRIPT = 64 * 1024 * 1024
#: Stop 掛鉤裡讀逐字稿算 model_usage 的大小上限（不阻塞／拖慢回合結束掛鉤）
MAX_USAGE_STOP_BYTES = 16 * 1024 * 1024
#: 家目錄底下四個 agent 的設定目錄（`_traceable` 不把它們當工作區）
AGENT_CONFIG_DIRS = (".pi", ".claude", ".codex", ".config/opencode")


def workspace_for(cwd: str | None, contract: Any = None) -> pathlib.Path | None:
    """病歷記在哪個專案。有契約 ⇒ 契約的專案；`VACANT_TRACE=1` ⇒ cwd（舊行為）；
    裝過 Vacant（零設定，`adapters.mode`）⇒ cwd 往上找到的專案根。都不是 ⇒ 不記。"""
    ws = _candidate(cwd, contract)
    return ws if ws is not None and _traceable(ws) else None


def untraceable_cwd(cwd: str | None) -> pathlib.Path | None:
    """零設定（沒有契約）會記這個 cwd、但它太大或不該記（`_traceable` 拒絕）⇒ 回那個被拒絕的路徑；
    其餘（會記、或本來就不記：`VACANT_TRACE=0`、沒裝）⇒ None。給 Stop 告訴人「這一跑沒查」用
    （2026-10 事件：pi 在 `/` 開，49 個步驟一步都沒記、放行、人沒被告知）。"""
    ws = _candidate(cwd, None)
    return ws if ws is not None and not _traceable(ws) else None


def _candidate(cwd: str | None, contract: Any) -> pathlib.Path | None:
    flag = os.environ.get("VACANT_TRACE", "").strip()
    if flag == "0":
        return None
    if contract is not None:
        return pathlib.Path(contract.base_dir).resolve()
    if flag == "1" and cwd:
        return pathlib.Path(cwd).resolve()
    if cwd and zero_config_on():
        ws = project_root(cwd)
        if not _traceable(ws):      # 上層的 git（例如 /tmp 或整個家目錄的 dotfiles repo）太大：退回 cwd
            ws = pathlib.Path(cwd).resolve()
        return ws
    return None


def zero_config_on() -> bool:
    from ..adapters.mode import current_mode
    return current_mode() != "off"


def project_root(cwd: str) -> pathlib.Path:
    """cwd 往上找最近的 git 根（`.git` 是目錄或檔都算）；不越過家目錄與 `/`；找不到就是 cwd 本身。
    只做 stat，不開子行程。"""
    start = pathlib.Path(cwd).resolve()
    home = pathlib.Path.home().resolve()
    p = start
    while True:
        if p == home or p == pathlib.Path(p.anchor):
            return start
        if (p / ".git").exists():
            return p
        if p.parent == p:
            return start
        p = p.parent


def _config_dirs(home: pathlib.Path) -> tuple[list[pathlib.Path], list[pathlib.Path]]:
    """回 `(固定的, 被環境變數搬走的)`。固定＝家目錄底下的四個預設設定目錄（它們的上層只有 `~`，本來就不追）；
    搬走＝`CLAUDE_CONFIG_DIR`、`CODEX_HOME`、`PI_CODING_AGENT_DIR`、`$XDG_CONFIG_HOME/opencode`。
    ⚠ 搬走的那幾個**只拒絕它本身和它底下、不拒絕上層**：專案可以把自己的設定目錄放在專案裡
    （`proj/.pi-agent`），拒絕上層會讓整個專案變成追不到。⚠ 相對路徑的值（`CODEX_HOME=.`）是相對於
    掛鉤行程的 cwd，不是 agent 的——解析出來不可靠，一律不當成設定目錄（否則會把專案本身或它的上層擋掉）。
    評測（Harbor）把 `PI_CODING_AGENT_DIR` 設在 `/tmp/harbor-pi-agent`，cwd 是題目的 `/app`，不受影響。"""
    fixed = [(home / cd).resolve() for cd in AGENT_CONFIG_DIRS]
    moved: list[pathlib.Path] = []
    for var, sub in (("CLAUDE_CONFIG_DIR", ""), ("CODEX_HOME", ""), ("PI_CODING_AGENT_DIR", ""),
                     ("XDG_CONFIG_HOME", "opencode")):
        v = os.environ.get(var, "").strip()
        if not v:
            continue
        try:
            raw = pathlib.Path(v).expanduser()
            if not raw.is_absolute():
                continue
            moved.append((raw / sub).resolve())
        except (OSError, RuntimeError):
            pass
    return fixed, moved


def _traceable(ws: pathlib.Path) -> bool:
    """`/`、家目錄或它的上層（一掃就是整台機器）、Vacant 自己的狀態目錄（或它的上下層）都不追
    （2026-09-24 審查 recorder#11：原本只比「相等」，契約放在家目錄就把整個家目錄掃進去）。"""
    from ..intake.statepaths import state_dir, work_dir
    home = pathlib.Path.home().resolve()
    if ws == pathlib.Path(ws.anchor) or ws == home or ws in home.parents:
        return False
    # agent 自己的設定目錄（工作階段紀錄、金鑰、模型設定）不是專案：固定的：它本身、它底下、它的上層都不追；搬走的：只有它本身和它底下
    fixed, moved = _config_dirs(home)
    for d in fixed:
        if ws == d or d in ws.parents or ws in d.parents:
            return False
    for d in moved:                  # 搬走的：只拒絕它本身和它底下，不拒絕上層（上層可能就是專案）
        if ws == d or d in ws.parents:
            return False
    sd = state_dir().resolve()
    if ws == sd or sd in ws.parents or ws in sd.parents:
        return False
    # `vacant do` 的工作區都在工作區根底下：根本身和它的上層不追，根底下的每一個工作區照追
    # （把整個根當成狀態目錄曾經讓 `vacant do` 一步都沒記——R536 的追緝回饋少了「第幾步」）
    wd = work_dir().resolve()
    if ws == wd or ws in wd.parents:
        return False
    return True


_TASK_NOTE = re.compile(r"<tool-use-id>([^<]+)</tool-use-id>")
#: Codex 把掛鉤送回的文字包在 `<hook_prompt …>` 裡
_HOOK_WRAPPER = re.compile(r"^\s*</?hook_prompt\b[^>]*>")
_HOOK_WRAPPER_END = re.compile(r"</hook_prompt>\s*$")
#: Claude Code 2.1.281 的 binary 裡**別的行動者**的信封（別的工作階段、隊友、外面的事件）：
#: 標籤 → 那個信封一定帶的屬性。binary 組出來的形狀是 `<標籤 屬性="…" …>` 開頭、後面有 `</標籤>`
#: （teammate：`<teammate-message teammate_id="…"[ color=…][ summary=…]>\n…\n</teammate-message>`；
#: cross-session：`<cross-session-message from="…"[ from-name=…]…>\n…\n</cross-session-message>`；
#: 事件：`<event[ nonce=…] kind="…" at="…">…</event>`；`<wake reason="external-event" current-time="…">…</wake>`）。
#: 只認這個形狀、只認 Claude：人貼上的 `<event type="close" total="4321"/>` 不是信封（2026-09-25 審查 #10）
_ENVELOPE_ATTR = {"teammate-message": "teammate_id", "cross-session-message": "from",
                  "event": "kind", "wake": "reason"}
_ENVELOPE_OPEN = re.compile(r'<(teammate-message|cross-session-message|event|wake)'
                            r'((?:[ \t]+[A-Za-z][A-Za-z0-9_-]*="[^"\n]*")+)[ \t]*>')
#: binary 在信封前面有時加一行（只加在這幾種信封前面）：別的工作階段的訊息前的說明、
#: 一批事件前的 `<system>authentic event nonces for this delivery: …</system>`
_ENVELOPE_LEADS = {"Another Claude session sent a message": ("teammate-message",
                                                            "cross-session-message"),
                   "A peer session sent a message": ("teammate-message", "cross-session-message"),
                   "<system>authentic event nonces for this delivery: ": ("event",)}
#: agent 自己排的提示（到時候以一則使用者訊息回來，掛鉤的內容和人打的一模一樣）
SCHEDULER_TOOLS = frozenset({"CronCreate", "ScheduleWakeup"})
#: `/loop` 的排程提示是一個記號，Claude Code 在觸發時換成一段固定開頭的指示（binary 2.1.281：
#: 自動循環第一次是「# Autonomous loop check」的前言＋`---`＋tick，之後只有 tick；loop.md 那一種是
#: 「# /loop tick — …」起頭）。記號 → 觸發時那一則裡的標題行（整行相等／這個開頭）
_LOOP_AUTONOMOUS = ("# Autonomous loop check", "# Autonomous loop tick",
                    "# Autonomous loop tick (dynamic pacing)")
LOOP_SENTINELS: dict[str, tuple[tuple[str, ...], str | None]] = {
    "<<autonomous-loop>>": (_LOOP_AUTONOMOUS, None),
    "<<autonomous-loop-dynamic>>": (_LOOP_AUTONOMOUS, None),
    "<<loop.md>>": ((), "# /loop tick — "),
    "<<loop.md-dynamic>>": ((), "# /loop tick — "),
}
#: Claude Code 的 UserPromptSubmit `source`（binary 裡的欄位說明；目前還不送）——只有這兩種是人
_PERSON_SOURCES = frozenset({"user", "sdk"})
#: `vacant do` 那一跑的 id：`adapters/run.do` 設在 agent 的環境裡，掛鉤行程從 agent 繼承
DO_RUN_ENV = "VACANT_DO_RUN"


def reserved_session(session: str) -> bool:
    """只有 Vacant 自己記的提示用得到的工作階段鍵：`*`＝這個工作區裡的任何工作階段（舊病歷裡 `vacant do`
    的記法）、`do:<run>`＝那一跑開出來的工作階段。掛鉤送來的 `session_id` 不可以是這兩種
    （2026-09-25 審查 C1：偽造一則 `session_id="*"` 的「人打的」就成了每個工作階段的任務訊息）。"""
    return session == "*" or session.startswith("do:")


def _session(v: Any) -> str:
    s = str(v or "unknown")
    return "hook:" + s if reserved_session(s) else s


def _unwrap(text: str) -> str:
    """去掉 Codex 的 `<hook_prompt …>` 包裝與前後空白（比對「是不是同一段文字」用）。"""
    t = _HOOK_WRAPPER.sub("", text, count=1)
    return _HOOK_WRAPPER_END.sub("", t).strip()


def _claude_envelope(t: str) -> str | None:
    """`t` 是 Claude Code 送進來的別的行動者的信封 ⇒ 標籤名；不是 ⇒ None。
    要：（可有可無的那一行說明）＋開頭標籤帶著那個信封一定有的屬性＋後面有對應的結束標籤。"""
    allowed: tuple[str, ...] | None = None
    first, nl, rest = t.partition("\n")
    for lead, tags in _ENVELOPE_LEADS.items():
        if nl and first.startswith(lead):
            t, allowed = rest.lstrip("\n"), tags
            break
    m = _ENVELOPE_OPEN.match(t)
    if m is None:
        return None
    tag = m.group(1)
    if allowed is not None and tag not in allowed:
        return None
    if not re.search(r'(?:^|[ \t])' + re.escape(_ENVELOPE_ATTR[tag]) + r'="', m.group(2)):
        return None
    return tag if f"</{tag}>" in t[m.end():] else None


_TASK_ID = re.compile(r"<task-id>([^<]+)</task-id>")
_ATTR_RE = re.compile(r'([a-zA-Z0-9_-]+)="([^"]*)"')


def _extract_message_parties(
    agent: str,
    payload: dict[str, Any],
    text: str,
    src: str,
    tid: str | None,
    actor: R.Actor,
    spawned_by: str | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """從拿得到的 agent 之間訊息抽出寄件方／收件方（拿不到就回 None，不猜）。"""
    recipient = actor.to_json()
    t = _HOOK_WRAPPER.sub("", text).lstrip()
    if src == "subagent_result":
        m_id = _TASK_ID.search(t)
        task_id = m_id.group(1).strip() if m_id else None
        sender: dict[str, Any] = {"role": "subagent", "source": "task_notification"}
        if task_id:
            sender["agent"] = task_id
        if tid:
            sender["tool_use_id"] = tid
        return sender, recipient
    if src == "other_actor" and agent == "claude":
        tag = _claude_envelope(t)
        if tag is not None:
            head_end = t.find(">")
            head = t[:head_end + 1] if head_end != -1 else t[:200]
            attrs = dict(_ATTR_RE.findall(head))
            if tag == "teammate-message":
                sender = {"role": "teammate", "envelope": tag, "source": "claude_envelope"}
                if attrs.get("teammate_id"):
                    sender["id"] = attrs["teammate_id"]
                return sender, recipient
            if tag == "cross-session-message":
                sender = {"role": "peer_session", "envelope": tag, "source": "claude_envelope"}
                if attrs.get("from"):
                    sender["id"] = attrs["from"]
                if attrs.get("from-name"):
                    sender["name"] = attrs["from-name"]
                return sender, recipient
            if tag == "event":
                sender = {"role": "external_event", "envelope": tag, "source": "claude_envelope"}
                if attrs.get("kind"):
                    sender["kind"] = attrs["kind"]
                return sender, recipient
            if tag == "wake":
                sender = {"role": "external_event", "envelope": tag, "source": "claude_envelope"}
                if attrs.get("reason"):
                    sender["reason"] = attrs["reason"]
                return sender, recipient
        return {"role": "other_actor", "source": "claude_envelope"}, recipient
    if src == "parent_agent":
        sender = {
            "role": "parent",
            "platform": actor.platform,
            "session": _s(payload.get("parent_session_id")) or actor.session,
            "source": "hook_payload",
        }
        if payload.get("parent_agent_id"):
            sender["agent"] = str(payload["parent_agent_id"])
        if spawned_by:
            sender["spawned_by"] = spawned_by
        return sender, recipient
    return None, None


def prompt_source(agent: str, payload: dict[str, Any], text: str) -> tuple[str, str | None]:
    """這則「使用者訊息」其實是誰說的（2026-09-24 審查 blame#5、integration#0）：
    Claude 把背景子 agent 的結果以 `<task-notification>` 送回；Codex 子 agent 的
    UserPromptSubmit 是父 agent 給它的任務說明；Vacant 自己的回饋（2026-09-25）；
    Claude 送進來的別的行動者的話（隊友、別的工作階段、外面的事件）＝`other_actor`：
    不是人的新要求，但**是**值的來源——agent 抄了隊友給的數字，不是 agent 自己的錯（2026-09-25 審查 C0）。
    只認 Claude 的真形狀（審查 #10）；另外三個 agent 沒有這些信封，長得像的一則照樣是人打的。
    ⚠ 人打的訊息裡剛好貼了回饋的開頭，也會被當成 Vacant 的回饋（不當來源、不重新算輪數）；
    人貼上一段形狀完全一樣的信封（有那個屬性、有結束標籤），也會被當成別的行動者的話。
    ⚠ `<wake>` 裡由人觸發的那一則（綁定的討論串裡人的話）也記成別的行動者的話：是來源，但不重新算輪數。"""
    t = _HOOK_WRAPPER.sub("", text).lstrip()
    from .feedback import VACANT_HEADERS
    if t.startswith(VACANT_HEADERS):
        # Vacant 自己的回饋被當成使用者訊息送回來（OpenCode 的外掛用 `session.prompt` 送）：不是人說的，
        # 也不是任何值的來源（裡面引了繳付物的錯值與應有的值；當成「任務說的」就等於替 agent 洗掉錯）。
        # 只認**開頭**：人打的一則裡引了一段回饋，仍然是人說的（2026-09-25 審查 loop#3）
        return "vacant_feedback", None
    if agent == "claude" and _claude_envelope(t) is not None:
        return "other_actor", None       # 別的工作階段／隊友／事件送進來的話，不是人打的
    if t.startswith("<task-notification>"):
        m = _TASK_NOTE.search(t)
        return "subagent_result", (m.group(1).strip() if m else None)
    parent = payload.get("parent_session_id")
    if payload.get("agent_id") or (parent and parent != payload.get("session_id")):
        return "parent_agent", None
    return "user", None


def _loop_fire_of(sentinel: str, body: str) -> bool:
    """`body` 是 `/loop` 記號 `sentinel` 觸發時 Claude Code 換上的那一段：有一**整行**就是那一種的標題
    （第一次觸發前面多一段前言；標題寫在一行的中間不算）。"""
    heads, prefix = LOOP_SENTINELS[sentinel]
    for line in body.split("\n"):
        line = line.rstrip()
        if line in heads or (prefix is not None and line.startswith(prefix)):
            return True
    return False


def _scheduled_matches(sched: str, body: str) -> bool:
    """排程時寫下的提示 `sched` 觸發時是不是就是 `body`：**相等**（去掉包裝與前後空白），不是「包含」——
    人的一則較長的訊息裡剛好有排程的那句話，仍然是人的（2026-09-25 審查 #6）。`/loop` 的記號在觸發時被換成
    固定開頭的指示（審查 #7）：記號只認它自己那一種的標題行。"""
    s = _unwrap(sched)
    if not s:
        return False
    if s in LOOP_SENTINELS:
        return _loop_fire_of(s, body)
    return s == body


def classify(agent: str, payload: dict[str, Any], text: str, cwd: str | None,
             contract: Any = None) -> tuple[str, str | None, str]:
    """`classify_prompt` 的完整版：多回一段**要記進病歷的文字**（`vacant do` 的重試提示只記任務那一段）。"""
    src, tid = prompt_source(agent, payload, text)
    if src != "user":
        return src, tid, text
    declared = payload.get("source")
    if isinstance(declared, str) and declared and declared not in _PERSON_SOURCES:
        return "machine", None, text
    body = _unwrap(text)
    sid = str(payload.get("session_id") or "")
    if scheduled_outside_trace(agent, sid, body):
        return "scheduled_by_agent", None, text
    ws = workspace_for(cwd, contract)
    if ws is None:
        return src, tid, text
    rec = R.Recorder(ws)
    events = rec.events()
    session = actor_of(agent, payload).session
    for e in events:
        if e.get("type") != "step" or e.get("tool") not in SCHEDULER_TOOLS or e.get("denied") \
                or e.get("error"):
            continue                     # 被擋下、失敗的排程不會觸發
        if sid and str((e.get("actor") or {}).get("session") or "") != session:
            continue
        try:
            inp = json.loads(rec.blobs.get(e["input_blob"]).decode("utf-8", "replace"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        sched = str((inp or {}).get("prompt") or "") if isinstance(inp, dict) else ""
        if _scheduled_matches(sched, body):
            return "scheduled_by_agent", str(e.get("step") or "") or None, text
    bodies = [body]
    if agent == "opencode":
        bodies.append(opencode_run_unquote(body))
    task = _vacant_do_task(rec, events, bodies)
    if task is not None:
        return "vacant do", None, task
    return src, tid, text


def opencode_run_unquote(body: str) -> str:
    """`opencode run` 把含空白的引數包成 `"…"`、裡面的 `"` 換成 `\\"` 再交給 session（opencode 1.x 的
    `run`：`args.map(a => a.includes(" ") ? '"' + a.replace(/"/g, '\\\\"') + '"' : a).join(" ")`）⇒
    外掛的 `chat.message` 看到的是包過的那一段。還原；不是這個形狀就原樣回傳。"""
    if len(body) > 1 and body[0] == body[-1] == '"':
        return body[1:-1].replace('\\"', '"')
    return body


def classify_prompt(agent: str, payload: dict[str, Any], text: str, cwd: str | None,
                    contract: Any = None) -> tuple[str, str | None]:
    """`prompt_source` 再加上要看病歷才分得出來的：agent 自己排的提示（CronCreate／ScheduleWakeup 在這個
    工作階段裡記過同一段文字，或 `/loop` 的記號；病歷沒開時看 `scheduled_outside_trace`）、平台送的 `source`
    說不是人、`vacant do` 交給 agent 的任務（重試時後面接著 Vacant 的回饋）。病歷記的來源與「人的新要求重新算
    輪數」都用這一份（2026-09-25 審查 loop#5：真的 Claude Code 在排程觸發時送的 UserPromptSubmit 和人打的一模一樣）。"""
    src, tid, _text = classify(agent, payload, text, cwd, contract)
    return src, tid


def _vacant_do_task(rec: R.Recorder, events: list[dict[str, Any]],
                    bodies: list[str]) -> str | None:
    """這一則是 `vacant do` 交給 agent 的提示 ⇒ 任務那一段（`run.do` 記的原文）；不是 ⇒ None。

    `run.do` 的重試提示＝任務 P＋`\\n\\n`＋Vacant 的回饋。agent 自己的提示掛鉤把它整段當成一則使用者訊息送來，
    整段記成「人說的」，回饋裡引的錯值就變成「任務自己說的」——agent 再寫一次同一個錯值，追緝就替它洗掉了
    （2026-09-25 審查 #0/#1/#5/#13/#23）。只認**這一跑**（`VACANT_DO_RUN`）記過的 P，後面只接得了這一跑記過的
    回饋原文、或以回饋開頭起頭的一段。"""
    run = os.environ.get(DO_RUN_ENV, "").strip()
    if not run:
        return None
    scope = f"do:{run}"
    tasks: list[str] = []
    fbs: set[str] = set()
    for e in events:
        if e.get("type") != "prompt" or str(e.get("session")) != scope:
            continue
        try:
            txt = rec.blobs.get(e["text_blob"]).decode("utf-8", "replace")
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if e.get("source") == "vacant do":
            tasks.append(txt)
        elif e.get("source") == "vacant_feedback":
            fbs.add(txt.strip())
    from .feedback import VACANT_HEADERS
    for body in bodies:
        for task in tasks:
            p = task.strip()
            if not p or not body.startswith(p):
                continue
            rest = body[len(p):]
            if not rest.strip():
                return task
            if not rest.startswith("\n"):
                continue
            rest = rest.strip()
            if rest in fbs or rest.startswith(VACANT_HEADERS):
                return task
    return None


# ── agent 自己排的提示：病歷沒開也要記得（2026-09-25 審查 C5）──────────────────
# 輪數上限在沒開追緝的專案裡照樣有效；那裡看不到 CronCreate／ScheduleWakeup 那一步，agent 排給自己的
# 提示就又能把輪數歸零。這裡只記雜湊（`hook.py` 誠實邊界 2），每個工作階段一個小檔。
MAX_SCHEDULED = 256


def _scheduled_file(agent: str, session_id: str) -> pathlib.Path:
    from ..intake.statepaths import state_dir
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", f"{agent}_{session_id or 'nosession'}")[:160]
    return state_dir() / "intake" / "hooks" / f"scheduled_{sid}.json"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_scheduled(p: pathlib.Path) -> list[str]:
    try:
        have = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(x) for x in have] if isinstance(have, list) else []


def remember_scheduled(agent: str, payload: dict[str, Any]) -> bool:
    """CronCreate／ScheduleWakeup 的掛鉤事件：記下它排的提示（雜湊）。回傳有沒有記。"""
    from ..atomic import atomic_write_text, file_lock
    tool, inp = _tool_and_input(agent, payload)
    if tool not in SCHEDULER_TOOLS or not isinstance(inp, dict):
        return False
    text = _unwrap(str(inp.get("prompt") or ""))
    if not text:
        return False
    p = _scheduled_file(agent, str(payload.get("session_id") or ""))
    h = _sha(text)
    with file_lock(p.with_name(p.name + ".lock")):
        have = _read_scheduled(p)
        if h not in have:
            atomic_write_text(p, json.dumps((have + [h])[-MAX_SCHEDULED:]))
    return True


def scheduled_outside_trace(agent: str, session_id: str, body: str) -> bool:
    """這個工作階段裡 agent 排過的提示（`remember_scheduled` 記的）觸發時就是 `body`（和病歷裡的比法一樣：
    相等；`/loop` 的記號認它自己那一種的標題行）。"""
    have = set(_read_scheduled(_scheduled_file(agent, session_id)))
    if not have or not body:
        return False
    if _sha(body) in have:
        return True
    return any(_sha(s) in have and _loop_fire_of(s, body) for s in LOOP_SENTINELS)


def actor_of(agent: str, payload: dict[str, Any]) -> R.Actor:
    sid = _session(payload.get("session_id"))
    if agent in ("claude", "codex"):
        return R.Actor(agent, sid, agent=_s(payload.get("agent_id")),
                       agent_type=_s(payload.get("agent_type")),
                       model=_s(payload.get("model")))
    if agent == "opencode":
        parent = _s(payload.get("parent_session_id"))
        if parent:          # 子 session ＝ 子 agent；工作階段鍵用根 session
            return R.Actor(agent, _session(payload.get("root_session_id") or parent),
                           agent=sid, agent_type=_s(payload.get("agent")) or "subagent",
                           model=_s(payload.get("model")))
        return R.Actor(agent, sid, model=_s(payload.get("model")))
    parent = _s(payload.get("parent_session_id"))
    if agent == "pi" and parent and _session(parent) != sid:
        # 另一個 pi 行程，從父 agent 的行程開出來（Vacant 的 pi 擴充帶過來的標記）：子 agent；
        # 工作階段鍵用最上層那個 session。代理人類型由 `link_child` 從叫它的那個呼叫補上
        return R.Actor(agent, _session(parent), agent=sid, agent_type="subagent",
                       model=_s(payload.get("model")))
    return R.Actor(agent, sid, model=_s(payload.get("model")))


def _s(v: Any) -> str | None:
    return str(v) if v not in (None, "") else None


def step_id(agent: str, payload: dict[str, Any], tool: str | None, tool_input: Any) -> str:
    for k in ("tool_use_id", "call_id", "callID", "toolCallId"):
        v = payload.get(k)
        if v:
            return str(v)
    # 沒有平台給的 id：同一個工具＋同一份輸入在 pre 與 post 算出同一個 id（重複呼叫會撞在一起，
    # 那兩步就合成一步——比錯配成別人的步驟好）
    raw = json.dumps([payload.get("session_id"), payload.get("agent_id"), tool, tool_input],
                     sort_keys=True, ensure_ascii=False, default=str)
    return "h:" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def _tool_and_input(agent: str, payload: dict[str, Any]) -> tuple[str, Any]:
    if agent in ("claude", "codex"):
        return str(payload.get("tool_name") or "?"), payload.get("tool_input") or {}
    return (str(payload.get("tool") or "?"),
            payload.get("input") or payload.get("args") or {})


def _output_and_error(agent: str, event: str, payload: dict[str, Any]) -> tuple[Any, str | None]:
    if agent == "claude":
        if event == "PostToolUseFailure":
            return None, str(payload.get("error") or "tool failed")
        return payload.get("tool_response"), None
    if agent == "codex":
        return payload.get("tool_response"), None
    out = payload.get("output")
    err = payload.get("error")
    if payload.get("is_error") and not err:
        err = "tool reported an error"
    return out, (str(err) if err else None)


def observe(agent: str, event: str, payload: dict[str, Any], *, cwd: str | None,
            contract: Any = None, decision: Any = None) -> dict[str, Any] | None:
    """把一個掛鉤事件記進病歷。回傳記下的東西（沒記回 None）。"""
    action = ACTIONS.get(event) or ACTIONS.get(str(payload.get("hook_event_name") or ""))
    if action is None:
        return None
    ws = workspace_for(cwd, contract)
    if ws is None:
        return None
    rec = R.Recorder(ws)
    rec.scan_deadline_s = R.HOOK_SCAN_S      # 在掛鉤裡：掃描有時限（第一次看改到背景）
    rec.step_start_spawn_watcher = os.environ.get("VACANT_STEP_START_WATCHER", "1") != "0"
    actor = actor_of(agent, payload)
    run = os.environ.get(DO_RUN_ENV, "").strip()
    if run:
        # `vacant do` 開出來的工作階段：那一跑的任務訊息（`do:<run>`）只對這些工作階段算數
        rec.tag_do_run(actor, run)
    link: dict[str, Any] = {}
    if agent == "pi" and actor.agent:
        task: str | None = None
        if action == "prompt" and payload.get("prompt"):
            task = str(payload.get("prompt"))
        elif action == "subagent_start" and (payload.get("task") or payload.get("prompt")):
            task = str(payload.get("task") or payload.get("prompt"))
        link = rec.link_child(actor, _s(payload.get("parent_agent_id")), task)
        if link.get("agent_type"):
            actor = dataclasses.replace(actor, agent_type=str(link["agent_type"]))
    t0 = time.perf_counter()
    out: Any = None
    if action in ("pre", "post"):
        tool, tool_input = _tool_and_input(agent, payload)
        step = step_id(agent, payload, tool, tool_input)
        if action == "pre" and decision is not None and getattr(decision, "action", "") == "deny":
            out = rec.denied(step, actor, tool, tool_input, getattr(decision, "reason", ""))
        elif action == "pre":
            out = rec.pre(step, actor, tool, tool_input)
        else:
            output, error = _output_and_error(agent, event, payload)
            out = rec.post(step, actor, tool, tool_input, output, error=error)
    elif action == "prompt":
        text = payload.get("prompt")
        if text:
            # `vacant do` 的重試提示只記任務那一段（接在後面的回饋不是任何值的來源）
            src, tid, keep = classify(agent, payload, str(text), cwd, contract)
            sender, recipient = _extract_message_parties(
                agent, payload, str(text), src, tid, actor, link.get("spawned_by"),
            )
            out = rec.prompt(keep, session=actor.session, source=src, tool_use_id=tid,
                             agent=actor.agent if src == "parent_agent" else None,
                             spawned_by=link.get("spawned_by"),
                             sender=sender, recipient=recipient)
    elif action == "stop":
        out = rec.settle(actor, "turn_end")      # 已經在裁決之前收過一次（hook.handle）；冪等
        record_model_usage(rec, actor, agent, payload, scope="turn")
    elif action == "turn_end":
        out = record_model_usage(rec, actor, agent, payload, scope="turn")
    elif action == "subagent_start":
        sb_payload = _s(payload.get("tool_use_id") or payload.get("spawned_by"))
        sb = sb_payload or _s(link.get("spawned_by"))
        srcs: dict[str, str] = {}
        if sb_payload:
            srcs["spawned_by"] = "hook_payload"
        elif sb:
            srcs["spawned_by"] = "link_child"
        task_txt = _s(payload.get("task") or payload.get("prompt"))
        out = rec.subagent(
            actor,
            phase="start",
            reason=_s(payload.get("reason")),
            task=task_txt,
            spawned_by=sb,
            parent_session_id=_s(payload.get("parent_session_id")),
            parent_agent_id=_s(payload.get("parent_agent_id")),
            sources=srcs,
        )
    elif action == "subagent_stop":
        sb_payload = _s(payload.get("tool_use_id") or payload.get("spawned_by"))
        sb = sb_payload or _s(link.get("spawned_by"))
        srcs = {}
        if sb_payload:
            srcs["spawned_by"] = "hook_payload"
        elif sb:
            srcs["spawned_by"] = "link_child"
        reason_txt = _s(payload.get("reason") or payload.get("stop_reason"))
        report_txt = _s(payload.get("last_assistant_message")
                        or payload.get("final_text")
                        or payload.get("report"))
        sub_ev = rec.subagent(
            actor,
            phase="stop",
            reason=reason_txt,
            report=report_txt,
            spawned_by=sb,
            parent_session_id=_s(payload.get("parent_session_id")),
            parent_agent_id=_s(payload.get("parent_agent_id")),
            sources=srcs,
        )
        path = payload.get("agent_transcript_path")
        tx_ev, tdata, trunc = _seal_transcript_with_bytes(rec, actor, agent, path, role="subagent") if path else (None, None, False)
        record_model_usage(rec, actor, agent, payload, scope="subagent",
                           transcript_data=tdata, transcript_truncated=trunc)
        out = tx_ev or sub_ev
    elif action == "session_end":
        tp = payload.get("transcript_path")
        tdata: bytes | None = None
        trunc = False
        if tp:
            _, tdata, trunc = _seal_transcript_with_bytes(rec, actor, agent, tp, role="session")
        # 在 session_closed 之前簽進 model_usage，維持 session_closed 為工作階段尾筆事件
        record_model_usage(rec, actor, agent, payload, scope="session",
                           transcript_data=tdata, transcript_truncated=trunc)
        reason = _s(payload.get("reason"))
        out = rec.close(actor, reason)
        from ..adapters.hookpolicy import NON_TERMINAL_END_REASONS
        if reason not in NON_TERMINAL_END_REASONS:
            _outcome(rec, actor, contract)
    _perf(rec, agent, event, time.perf_counter() - t0)
    return out if isinstance(out, dict) else {"n": len(out)} if isinstance(out, list) else None


def _outcome(rec: R.Recorder, actor: R.Actor, contract: Any) -> None:
    """工作階段結束：最後一次回合邊界的檢查結果記成主 agent 這一跑的結果（信譽 adoption 維）。
    這個工作階段沒有檢查過（沒有契約、沒有 Stop）⇒ 不記。

    回合邊界的檢查是 `flow.check`（暫存帳本、空的簽章者清單）：**看不到人工審查**。所以只有
    `accept`／有必要主張 FAIL 的 `reject` 進 adoption；hold／escalate 照記一筆（帶 `outcome`）
    但不算（`actors.adoption_of`；架構文件 §10 第 16 列）。"""
    if contract is None or os.environ.get("VACANT_HOOK_NO_SUBMIT"):
        # `vacant do` 自己在行程結束後記這一跑（只記一次；2026-09-24 審查 consequences#1）
        return
    try:
        st = json.loads((rec.dir / "feedback_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    # 只用**這個**工作階段自己的檢查結果；沒檢查過的工作階段不記（審查 consequences#2）
    skey = f"{actor.platform}:{actor.session}"
    mine = (st.get("outcomes") or {}).get(skey)
    if not mine:
        return
    from . import actors as A
    ads = st.get("adoptions") or {}
    # 舊版狀態檔沒有 `adoptions`：只憑裁決字串判（hold／escalate ⇒ 不記）
    adoption = ads[skey] if skey in ads else A.adoption_of({"outcome": mine})
    model = actor.model or rec.session_info(actor.platform, actor.session).get("model")
    main = {"platform": actor.platform, "session": actor.session, "model": model}
    A.record_run(rec, session_key=skey, actor=main, outcome=mine, adoption=adoption,
                 contract=contract, session=actor.session)


def _perf(rec: R.Recorder, agent: str, event: str, secs: float) -> None:
    """掛鉤花了多久（未簽章的量測紀錄；端到端證據拿它算 p95）。"""
    try:
        p = rec.dir / "perf.jsonl"
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "agent": agent, "event": event,
                                "ms": round(secs * 1000, 2)}) + "\n")
    except OSError:
        pass


# ── 逐字稿 ────────────────────────────────────────────────────────────

def models_from_transcript(agent: str, data: bytes) -> dict[str, str]:
    """步驟 id → 逐字稿**自稱**的模型。Claude：assistant 訊息的 `message.model` 與其中的
    `tool_use.id`；Codex rollout：最近一個 `turn_context.model` 與 `function_call.call_id`。"""
    out: dict[str, str] = {}
    current = None
    for line in data.decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if agent == "claude" and d.get("type") == "assistant":
            msg = d.get("message") or {}
            model = msg.get("model")
            for c in msg.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("id") and model:
                    out[str(c["id"])] = str(model)
        elif agent == "codex":
            raw_pl = d.get("payload")
            pl: dict[str, Any] = raw_pl if isinstance(raw_pl, dict) else {}
            if d.get("type") == "turn_context" and pl.get("model"):
                current = str(pl["model"])
            if d.get("type") == "response_item" and current:
                cid = pl.get("call_id")
                if cid and pl.get("type") in ("function_call", "custom_tool_call",
                                               "local_shell_call"):
                    out[str(cid)] = current
    return out


def _seal_transcript_with_bytes(rec: R.Recorder, actor: R.Actor, agent: str, path: Any, *,
                                role: str) -> tuple[dict[str, Any] | None, bytes | None, bool]:
    """封存逐字稿並回傳 `(事件, 原始位元組或None, 是否因超過上限略過讀檔)`，避免 `model_usage` 重讀一次。"""
    p = pathlib.Path(str(path)).expanduser()
    truncated = False
    try:
        size = p.stat().st_size
        if size > MAX_TRANSCRIPT:
            data = None
            truncated = True
        else:
            data = p.read_bytes()
    except OSError as e:
        with rec._lock():
            ev = rec._append("coverage", {"actor": actor.to_json(), "role": role,
                                          "missing": "transcript", "path": str(p),
                                          "error": str(e)[:200]})
        return ev, None, False
    payload: dict[str, Any] = {"actor": actor.to_json(), "role": role, "path": str(p),
                               "size": size, "observed_by": "agent_claim"}
    if data is not None:
        payload["sha256"] = rec.blobs.put_bytes(data)
        models = models_from_transcript(agent, data)
        payload["models_claimed"] = models
    with rec._lock():
        ev = rec._append("transcript", payload)
    return ev, data, truncated


def seal_transcript(rec: R.Recorder, actor: R.Actor, agent: str, path: Any, *,
                    role: str) -> dict[str, Any] | None:
    ev, _data, _trunc = _seal_transcript_with_bytes(rec, actor, agent, path, role=role)
    return ev


# ── 模型呼叫數與 token 用量（2026-11-26 強化：入簽章鏈，非僅留未簽章逐字稿）────────────

def _nonneg_int(v: Any) -> int | None:
    """嚴格非負整數（踢掉 bool，避免 `isinstance(True, int)` 混進計數）。"""
    if isinstance(v, bool) or not isinstance(v, int):
        return None
    return v if v >= 0 else None


def _pick_int(d: dict[str, Any], *keys: str) -> int | None:
    for k in keys:
        v = _nonneg_int(d.get(k))
        if v is not None:
            return v
    return None


def usage_from_transcript(agent: str, data: bytes) -> dict[str, Any] | None:
    """從逐字稿原始位元組抽出模型呼叫數、token 用量與自稱模型 id（純函式、best-effort）。

    誠實邊界：逐字稿由 agent 自己寫出，這裡抽出的模型 id、呼叫數與 token 數皆屬
    `observed_by="agent_claim"`（自稱），不是網路代理獨立量測。缺欄位、畸形行或無
    token 事件時 `complete=False` 並寫明 `note`，絕不補 0 偽裝完整。"""
    text = data.decode("utf-8", "replace")
    malformed = 0

    if agent == "claude":
        # Claude Code 逐字稿：同一個串流回應可能拆成多行、共用 message.id；
        # 按 id 取最後一筆避免重複計數；無 id 時每行算一次呼叫。
        by_id: dict[str, dict[str, Any]] = {}
        anon: list[dict[str, Any]] = []
        for raw_ln in text.splitlines():
            if not raw_ln.strip():
                continue
            try:
                d = json.loads(raw_ln)
            except ValueError:
                malformed += 1
                continue
            if not isinstance(d, dict) or d.get("type") != "assistant":
                continue
            msg = d.get("message")
            if not isinstance(msg, dict):
                continue
            mid = msg.get("id")
            if isinstance(mid, str) and mid:
                by_id[mid] = msg
            else:
                anon.append(msg)
        msgs = list(by_id.values()) + anon
        if not msgs and malformed == 0:
            return None
        calls = len(msgs)
        in_tok = 0
        out_tok = 0
        cr_tok = 0
        cw_tok = 0
        has_cr = False
        has_cw = False
        missing_usage = 0
        models: set[str] = set()
        for m in msgs:
            if isinstance(m.get("model"), str) and m["model"]:
                models.add(m["model"])
            u = m.get("usage")
            if not isinstance(u, dict):
                missing_usage += 1
                continue
            i_v = _pick_int(u, "input_tokens", "input")
            o_v = _pick_int(u, "output_tokens", "output")
            if i_v is None or o_v is None:
                missing_usage += 1
                continue
            in_tok += i_v
            out_tok += o_v
            cr = _pick_int(u, "cache_read_input_tokens", "cache_read_tokens", "cacheRead")
            cw = _pick_int(u, "cache_creation_input_tokens", "cache_write_tokens", "cacheWrite")
            if cr is not None:
                cr_tok += cr
                has_cr = True
            if cw is not None:
                cw_tok += cw
                has_cw = True
        have_any_tokens = (calls - missing_usage) > 0
        notes: list[str] = []
        if malformed:
            notes.append(f"{malformed} malformed JSONL line(s)")
        if missing_usage:
            notes.append(f"{missing_usage}/{calls} assistant message(s) lacked token usage")
        complete = bool(calls > 0 and missing_usage == 0 and malformed == 0)
        res: dict[str, Any] = {
            "source": "claude_transcript",
            "observed_by": "agent_claim",
            "complete": complete,
            "calls": calls,
            "input_tokens": in_tok if have_any_tokens else None,
            "output_tokens": out_tok if have_any_tokens else None,
            "models_claimed": sorted(models),
        }
        if has_cr:
            res["cache_read_tokens"] = cr_tok
        if has_cw:
            res["cache_write_tokens"] = cw_tok
        if notes:
            res["note"] = "; ".join(notes)
        return res

    if agent == "codex":
        models: set[str] = set()
        # 1) Codex rollout JSONL: turn_context + event_msg(token_count)
        # 2) codex exec --json: turn.completed(usage)
        token_calls = 0
        last_total_snap: tuple[Any, ...] | None = None
        last_total_usage: dict[str, Any] | None = None
        exec_calls = 0
        exec_in = 0
        exec_out = 0
        exec_cr = 0
        exec_has_cr = False
        exec_missing = 0
        resp_items = 0
        for raw_ln in text.splitlines():
            if not raw_ln.strip():
                continue
            try:
                d = json.loads(raw_ln)
            except ValueError:
                malformed += 1
                continue
            if not isinstance(d, dict):
                continue
            dt = d.get("type")
            pl = d.get("payload") if isinstance(d.get("payload"), dict) else {}
            if dt == "turn_context" and isinstance(pl.get("model"), str) and pl["model"]:
                models.add(pl["model"])
            elif isinstance(d.get("model"), str) and d["model"]:
                models.add(d["model"])
            if dt == "event_msg" and pl.get("type") == "token_count":
                info = pl.get("info")
                if isinstance(info, dict):
                    tu = info.get("total_token_usage")
                    if isinstance(tu, dict):
                        snap = (tu.get("input_tokens"), tu.get("output_tokens"),
                                tu.get("cached_input_tokens"), tu.get("total_tokens"))
                        if snap != last_total_snap:
                            token_calls += 1
                            last_total_snap = snap
                            last_total_usage = tu
            elif dt == "turn.completed":
                exec_calls += 1
                u = d.get("usage")
                if isinstance(u, dict):
                    iv = _pick_int(u, "input_tokens", "input")
                    ov = _pick_int(u, "output_tokens", "output")
                    if iv is not None and ov is not None:
                        exec_in += iv
                        exec_out += ov
                        cv = _pick_int(u, "cached_input_tokens", "cache_read_tokens")
                        if cv is not None:
                            exec_cr += cv
                            exec_has_cr = True
                    else:
                        exec_missing += 1
                else:
                    exec_missing += 1
            elif dt == "response_item" and pl.get("type") in (
                "message", "function_call", "custom_tool_call", "local_shell_call"
            ):
                if pl.get("type") != "message" or pl.get("role") == "assistant":
                    resp_items += 1

        if last_total_usage is not None:
            iv = _pick_int(last_total_usage, "input_tokens")
            ov = _pick_int(last_total_usage, "output_tokens")
            cv = _pick_int(last_total_usage, "cached_input_tokens")
            tv = _pick_int(last_total_usage, "total_tokens")
            notes = [f"{malformed} malformed JSONL line(s)"] if malformed else []
            complete = bool(token_calls > 0 and iv is not None and ov is not None and malformed == 0)
            res = {
                "source": "codex_transcript",
                "observed_by": "agent_claim",
                "complete": complete,
                "calls": token_calls,
                "input_tokens": iv,
                "output_tokens": ov,
                "models_claimed": sorted(models),
            }
            if cv is not None:
                res["cache_read_tokens"] = cv
            if tv is not None:
                res["total_tokens"] = tv
            if notes:
                res["note"] = "; ".join(notes)
            return res
        if exec_calls > 0:
            have_any = (exec_calls - exec_missing) > 0
            notes = []
            if malformed:
                notes.append(f"{malformed} malformed JSONL line(s)")
            if exec_missing:
                notes.append(f"{exec_missing}/{exec_calls} turn.completed event(s) lacked token usage")
            res = {
                "source": "codex_transcript",
                "observed_by": "agent_claim",
                "complete": bool(exec_missing == 0 and malformed == 0),
                "calls": exec_calls,
                "input_tokens": exec_in if have_any else None,
                "output_tokens": exec_out if have_any else None,
                "models_claimed": sorted(models),
            }
            if exec_has_cr:
                res["cache_read_tokens"] = exec_cr
            if notes:
                res["note"] = "; ".join(notes)
            return res
        if resp_items > 0 or models:
            return {
                "source": "codex_transcript",
                "observed_by": "agent_claim",
                "complete": False,
                "calls": resp_items if resp_items > 0 else None,
                "input_tokens": None,
                "output_tokens": None,
                "models_claimed": sorted(models),
                "note": "no token_count events in rollout",
            }
        return None

    if agent == "pi":
        calls = 0
        in_tok = 0
        out_tok = 0
        cr_tok = 0
        cw_tok = 0
        has_cr = False
        has_cw = False
        missing = 0
        models = set()
        for raw_ln in text.splitlines():
            if not raw_ln.strip():
                continue
            try:
                d = json.loads(raw_ln)
            except ValueError:
                malformed += 1
                continue
            if not isinstance(d, dict) or d.get("type") != "message":
                continue
            m = d.get("message")
            if not isinstance(m, dict) or m.get("role") != "assistant":
                continue
            calls += 1
            prov = m.get("provider")
            mid = m.get("model")
            if isinstance(mid, str) and mid:
                models.add(f"{prov}/{mid}" if isinstance(prov, str) and prov and "/" not in mid else mid)
            u = m.get("usage")
            if not isinstance(u, dict):
                missing += 1
                continue
            iv = _pick_int(u, "input", "input_tokens", "inputTokens")
            ov = _pick_int(u, "output", "output_tokens", "outputTokens")
            if iv is None or ov is None:
                missing += 1
                continue
            in_tok += iv
            out_tok += ov
            cr = _pick_int(u, "cacheRead", "cache_read_tokens", "cache_read_input_tokens")
            cw = _pick_int(u, "cacheWrite", "cache_write_tokens", "cache_creation_input_tokens")
            if cr is not None:
                cr_tok += cr
                has_cr = True
            if cw is not None:
                cw_tok += cw
                has_cw = True
        if calls == 0:
            return None
        have_any = (calls - missing) > 0
        notes = []
        if malformed:
            notes.append(f"{malformed} malformed JSONL line(s)")
        if missing:
            notes.append(f"{missing}/{calls} assistant message(s) lacked token usage")
        res = {
            "source": "pi_transcript",
            "observed_by": "agent_claim",
            "complete": bool(missing == 0 and malformed == 0),
            "calls": calls,
            "input_tokens": in_tok if have_any else None,
            "output_tokens": out_tok if have_any else None,
            "models_claimed": sorted(models),
        }
        if has_cr:
            res["cache_read_tokens"] = cr_tok
        if has_cw:
            res["cache_write_tokens"] = cw_tok
        if notes:
            res["note"] = "; ".join(notes)
        return res

    return None


def usage_from_payload(agent: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """從原生掛鉤 payload 直接抽出模型呼叫數與 token 用量（pi／OpenCode 擴充或直接帶 `usage`）。"""
    mu = payload.get("model_usage")
    if isinstance(mu, dict):
        calls = _pick_int(mu, "calls", "turns", "model_calls")
        in_tok = _pick_int(mu, "input_tokens", "input", "inputTokens")
        out_tok = _pick_int(mu, "output_tokens", "output", "outputTokens")
        cr_tok = _pick_int(mu, "cache_read_tokens", "cacheRead", "cache_read_input_tokens")
        cw_tok = _pick_int(mu, "cache_write_tokens", "cacheWrite", "cache_creation_input_tokens")
        tot_tok = _pick_int(mu, "total_tokens", "totalTokens", "total")
        raw_models = mu.get("models_claimed") or mu.get("models")
        models: set[str] = set()
        if isinstance(raw_models, list):
            models.update(str(x) for x in raw_models if isinstance(x, str) and x)
        if isinstance(mu.get("model"), str) and mu["model"]:
            models.add(mu["model"])
        if isinstance(payload.get("model"), str) and payload["model"]:
            models.add(payload["model"])
        if calls is None and in_tok is None and out_tok is None and not models:
            return None
        declared_complete = mu.get("complete")
        have_tokens = in_tok is not None and out_tok is not None
        complete = bool(declared_complete) if isinstance(declared_complete, bool) else bool(
            calls is not None and calls > 0 and have_tokens)
        if not have_tokens:
            complete = False
        res: dict[str, Any] = {
            "source": str(mu.get("source") or f"{agent}_hook"),
            "observed_by": "agent_claim",
            "complete": complete,
            "calls": calls,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "models_claimed": sorted(models),
        }
        if cr_tok is not None:
            res["cache_read_tokens"] = cr_tok
        if cw_tok is not None:
            res["cache_write_tokens"] = cw_tok
        if tot_tok is not None:
            res["total_tokens"] = tot_tok
        note = mu.get("note")
        if isinstance(note, str) and note:
            res["note"] = note[:300]
        elif not complete and not have_tokens:
            res["note"] = "hook payload lacked token counts"
        return res

    # 直接帶單回合 usage（例如 pi turn_end 的 event.message.usage 或 payload.usage）
    msg = payload.get("message") if isinstance(payload.get("message"), dict) else {}
    u = payload.get("usage") if isinstance(payload.get("usage"), dict) else (
        msg.get("usage") if isinstance(msg.get("usage"), dict) else None
    )
    if isinstance(u, dict):
        in_tok = _pick_int(u, "input_tokens", "input", "inputTokens")
        out_tok = _pick_int(u, "output_tokens", "output", "outputTokens")
        cr_tok = _pick_int(u, "cache_read_tokens", "cacheRead", "cache_read_input_tokens",
                           "cached_input_tokens")
        cw_tok = _pick_int(u, "cache_write_tokens", "cacheWrite", "cache_creation_input_tokens")
        tot_tok = _pick_int(u, "total_tokens", "totalTokens", "total")
        calls = _pick_int(payload, "calls", "turn")
        if calls is None:
            calls = 1
        models = set()
        for mval in (msg.get("model"), payload.get("model")):
            if isinstance(mval, str) and mval:
                models.add(mval)
        have_tokens = in_tok is not None and out_tok is not None
        res = {
            "source": f"{agent}_hook",
            "observed_by": "agent_claim",
            "complete": bool(calls > 0 and have_tokens),
            "calls": calls,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "models_claimed": sorted(models),
        }
        if cr_tok is not None:
            res["cache_read_tokens"] = cr_tok
        if cw_tok is not None:
            res["cache_write_tokens"] = cw_tok
        if tot_tok is not None:
            res["total_tokens"] = tot_tok
        if not have_tokens:
            res["note"] = "usage object lacked input/output token counts"
        return res

    # pi 舊版擴充（只帶 turn 計數、沒帶 usage）：標 complete=False，仍將呼叫數上鏈
    turn_n = _nonneg_int(payload.get("turn"))
    if turn_n is not None and turn_n > 0:
        models = {str(payload["model"])} if isinstance(payload.get("model"), str) and payload["model"] else set()
        return {
            "source": f"{agent}_hook",
            "observed_by": "agent_claim",
            "complete": False,
            "calls": turn_n,
            "input_tokens": None,
            "output_tokens": None,
            "models_claimed": sorted(models),
            "note": "hook reported turn count without token usage",
        }
    return None


def record_model_usage(
    rec: R.Recorder,
    actor: R.Actor,
    agent: str,
    payload: dict[str, Any],
    *,
    scope: str,
    transcript_data: bytes | None = None,
    transcript_truncated: bool = False,
) -> dict[str, Any] | None:
    """將模型呼叫數與 token 用量（自稱）簽進鏈（`model_usage` 事件）。

    best-effort、永不拋例外、不阻塞掛鉤（Stop 讀逐字稿受 `MAX_USAGE_STOP_BYTES` 上限約束）。
    若掛鉤與逐字稿都無任何用量／呼叫資訊，回傳 None（不寫空事件污染鏈）。"""
    try:
        info: dict[str, Any] | None = None
        if transcript_data is not None:
            info = usage_from_transcript(agent, transcript_data)
        elif transcript_truncated:
            info = {
                "source": f"{agent}_transcript",
                "observed_by": "agent_claim",
                "complete": False,
                "calls": None,
                "input_tokens": None,
                "output_tokens": None,
                "models_claimed": [],
                "note": f"transcript exceeded {MAX_TRANSCRIPT} bytes; counts not extracted",
            }
        if info is None:
            info = usage_from_payload(agent, payload)
        if info is None and scope == "turn":
            tp = payload.get("transcript_path")
            if tp:
                p = pathlib.Path(str(tp)).expanduser()
                try:
                    sz = p.stat().st_size
                    if sz <= MAX_USAGE_STOP_BYTES:
                        info = usage_from_transcript(agent, p.read_bytes())
                    else:
                        info = {
                            "source": f"{agent}_transcript",
                            "observed_by": "agent_claim",
                            "complete": False,
                            "calls": None,
                            "input_tokens": None,
                            "output_tokens": None,
                            "models_claimed": [],
                            "note": f"transcript exceeded {MAX_USAGE_STOP_BYTES} bytes during stop hook",
                        }
                except OSError:
                    info = None
        if info is None:
            return None
        # 若 actor 本身帶模型 id 且清單裡還沒有，補進去
        if actor.model and actor.model not in info.get("models_claimed", []):
            info["models_claimed"] = sorted(set(info.get("models_claimed") or []) | {actor.model})
        ev_payload: dict[str, Any] = {
            "actor": actor.to_json(),
            "scope": scope,
            **info,
        }
        with rec._lock():
            book = rec._tail()
            last = book.entries[-1] if book.entries else None
            if last is not None and last.type == "model_usage" and isinstance(last.payload, dict):
                same_keys = ("actor", "scope", "source", "calls", "input_tokens", "output_tokens",
                             "cache_read_tokens", "cache_write_tokens", "complete", "models_claimed")
                if all(last.payload.get(k) == ev_payload.get(k) for k in same_keys):
                    return dict(last.payload)
            return rec._append("model_usage", ev_payload)
    except Exception:  # noqa: BLE001 — best-effort：絕不阻塞或弄死掛鉤
        return None

"""零設定的回合結束：agent 說做完 → 證據檢查（子行程、有時限）→ 退回或放行 → 交件說明。

這支在架構裡承重什麼：產品原則「裝一次、照常用，成果比沒裝好」（CLAUDE.md〈產品原則〉；
`decisions/DECISION_20260925_ZERO_CONFIG_DESIGN.md` §二、§四、§五）。沒有契約的專案，
`adapters/hook.handle` 在 Stop 走這裡，不走 `hookpolicy.decide_stop`（那條要契約）。

1. **病歷先驗**：只驗上次驗過之後新增的那一段（`Recorder.verify_since`）。驗不過 ⇒ 舊鏈改名留著、
   從新的一段開始，這一次**不退回**，交件說明講一次。
2. **證據檢查**（`trace/evidence.py`）在子行程裡跑，時限 `CHECK_TIMEOUT_S`；超時或任何錯誤 ⇒ 放行，
   錯誤記在掛鉤的錯誤紀錄，畫面最多一行 `DID_NOT_RUN`。
3. **退回的回合數**：人的一個要求之內最多 `ZERO_MAX_ROUNDS` 回合；「點名的檔沒打開」只退回
   `UNREAD_MAX_ROUNDS` 回合。人打新要求重新算（`hookpolicy.new_request`，鍵＝`scope(ws)`）；
   掛鉤沒收到人的提示時，看到回合起點變了也重新算。
4. **解決看現況**：每一次都在現在的工作區與紀錄上重跑，發現不在了就是解決了。值還在原位、那一行標了
   假設 ⇒ 記成「揭露了、沒修」，不算修好。
5. **只剩最後一回合**（v3，agent 的系統提示寫了回合上限、擴充數到只剩 1 回合）：只退回「要求的檔不存在」——
   一回合裡只來得及把檔寫出來；其他發現照樣寫進交件說明。沒有寫明上限時行為和字句都和之前一樣。
6. **還沒說做完就結束**（v3，`ended`）：回合上限、Esc、關掉——交件前檢查沒跑到的那一跑也寫一份交件說明給人
   （哪個要求的檔不在、提醒過幾次），不送任何東西給模型。
7. **交件說明**寫在 `$VACANT_HOME/trace/projects/<專案>/delivery.{md,json}`：不寫進工作區、不送給模型。
   畫面上最多 6 行（Claude `systemMessage`、pi 有介面時的 `ui.notify`）；這一回合沒有寫出任何檔 ⇒ 不顯示。

誠實邊界：
1. 退回只根據紀錄：紀錄裡看不到的讀取（殼層指令執行中讀的檔）會讓「沒打開」「找不到出處」偏向多報，
   所以只在高確定度的四類上退回（`evidence.py` 誠實邊界 1–3）。退回不是說答案錯了。
2. 子行程超時會被砍掉；那一次什麼都沒查（不是「查過沒問題」），交件說明寫的是「沒跑」。
3. 驗病歷的記號存在病歷旁邊、沒有簽章，只省時間不是證據（`Recorder.verify_since`）。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from types import SimpleNamespace
from typing import Any

from . import capture
from .recorder import Recorder

ZERO_MAX_ROUNDS = 2
UNREAD_MAX_ROUNDS = 1
TEST_FAILED_MAX_ROUNDS = 1
CHECK_TIMEOUT_S = 330
STATE_FILE = "zero_state.json"
NOTE_MAX_LINES = 6
DID_NOT_RUN = "Vacant check did not run (error recorded)."
NOTE_FOOTER = "This note lists what the record shows; it does not say whether the answer is right."


def scope(ws: str | pathlib.Path) -> SimpleNamespace:
    """回饋輪數的鍵（`hookpolicy._rounds_file` 讀 `.path`）：沒有契約時用專案根目錄。"""
    return SimpleNamespace(path=f"ws:{pathlib.Path(ws).resolve()}")


# ── state ────────────────────────────────────────────────────────────
def _load_state(rec: Recorder) -> dict[str, Any]:
    try:
        st = json.loads((rec.dir / STATE_FILE).read_text(encoding="utf-8"))
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(rec: Recorder, st: dict[str, Any]) -> None:
    from ..atomic import atomic_write_text
    rec.dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(rec.dir / STATE_FILE, json.dumps(st, ensure_ascii=False))


def _rounds_used(session_id: str | None, zc: Any) -> int:
    from ..adapters.hookpolicy import _rounds_file
    try:
        return int(json.loads(_rounds_file(session_id, zc).read_text()).get("n", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


# ── the child process ────────────────────────────────────────────────
def check(req: dict[str, Any]) -> dict[str, Any]:
    """子行程裡跑的那一段：驗病歷（增量）→ 證據檢查。只讀病歷與工作區，只寫病歷目錄裡的狀態。"""
    from .evidence import evidence_for
    rec = Recorder(req["ws"])
    if not rec.chain_path.is_file():
        return {"ran": False, "why": "no record for this project yet"}
    st = _load_state(rec)
    ok, why, mark = rec.verify_since(st.get("verified"))
    if not ok:
        moved = rec.set_aside(why)
        st["verified"] = None
        st.setdefault("set_aside", []).append({"at": time.time(), "why": why, "file": moved,
                                               "told": False})
        _save_state(rec, st)
        return {"ran": False, "broken": why, "set_aside": moved}
    st["verified"] = mark
    _save_state(rec, st)
    today = _dt.date.fromisoformat(req["today"]) if req.get("today") else None
    res = evidence_for(rec, platform=req["platform"], session=req["session"],
                       final_text=req.get("final_text"), today=today)
    return {"ran": True, "result": res}


def _run_child(req: dict[str, Any]) -> dict[str, Any]:
    p = subprocess.run([sys.executable, "-m", "vacant_network.trace.zerostop", "check"],
                       input=json.dumps(req), capture_output=True, text=True,
                       timeout=CHECK_TIMEOUT_S, start_new_session=True)
    if p.returncode != 0:
        raise RuntimeError(f"check exited {p.returncode}: {p.stderr.strip()[-400:]}")
    lines = [x for x in p.stdout.splitlines() if x.strip()]
    if not lines:
        raise RuntimeError("check printed nothing")
    return json.loads(lines[-1])


# ── the decision ─────────────────────────────────────────────────────
def _compact(f: dict[str, Any]) -> dict[str, Any]:
    # `error`/`test_hint`（2026-10-22 才進 failed_step finding）必須保留：chain 是審計紀錄，
    # 送給 agent 的反饋內容（錯誤行＋測試提示）丢了，審查者就看不到模型當時拿到什麼線索。
    out = {k: f.get(k) for k in ("finding_id", "kind", "path", "line", "value", "sub", "step",
                                  "quote", "cmd", "asked", "detail", "error", "test_hint")
           if f.get(k) is not None}
    if isinstance(out.get("error"), str) and len(out["error"]) > 400:
        out["error"] = out["error"][:400]   # s.error 可能是多行長文；test_hint 在上游已限 240
    return out


def stop(agent: str, session_id: str | None, cwd: str | None, final_text: str | None, *,
         mode: str, runner: Any = None, turns_left: int | None = None,
         budget: int | None = None, error_stop: bool = False) -> tuple[str, str, dict[str, Any]]:
    """回 `(action, reason, record)`；`action` 只會是 `allow` 或 `continue`。
    任何錯誤 ⇒ `allow`（失敗一律放行），`record["user_message"]` 最多一行。
    `error_stop`：這一回合是模型錯誤結束的（pi 的迴圈在錯誤時也會停），不是 agent 說做完——檢查照跑，
    說明裡寫明（v3.3；2026-09-26 研究：第 70 題解碼錯誤之後被退回缺檔、接著寫了沒有根據的答案）；**v3.7 起不退回**（`pushable_for`）。"""
    ws = capture.workspace_for(cwd, None)
    if ws is None:
        return "allow", "", untraceable(agent, session_id, cwd, mode)
    rec = Recorder(ws)
    if not rec.chain_path.is_file():
        return "allow", "", {"zero": {"ran": False, "why": "nothing recorded"}}
    session = str(session_id or "unknown")
    req = {"ws": str(ws), "platform": agent, "session": session,
           "final_text": (final_text or "")[:20000] or None}
    try:
        out = (runner or _run_child)(req)
    except subprocess.TimeoutExpired:
        return "allow", "", {"zero": {"ran": False, "error": f"timed out after {CHECK_TIMEOUT_S} s"},
                             "user_message": DID_NOT_RUN}
    except Exception as e:  # noqa: BLE001 — 失敗一律放行
        return "allow", "", {"zero": {"ran": False, "error": f"{type(e).__name__}: {e}"[:400]},
                             "user_message": DID_NOT_RUN}
    try:
        return _decide(rec, agent, session_id, session, out, mode, turns_left=turns_left,
                       budget=budget, error_stop=error_stop)
    except Exception as e:  # noqa: BLE001
        return "allow", "", {"zero": {"ran": False, "error": f"{type(e).__name__}: {e}"[:400]},
                             "user_message": DID_NOT_RUN}


UNTRACEABLE_FILE = "untraceable_told.json"
UNTRACEABLE_KEEP = 200
#: 只有這些 agent 的 Stop 會可靠地把 systemMessage 畫給人，才可以記「說過了」
TOLD_DEDUPE_AGENTS = ("claude", "codex")


def untraceable(agent: str, session_id: str | None, cwd: str | None, mode: str, *,
                render: bool = True) -> dict[str, Any]:
    """cwd 太大或不該記（`/`、家目錄或它的上層、agent 的設定目錄、Vacant 自己的目錄）：一步都沒記，
    所以這一跑**沒有查**——不是「查過沒問題」。事件紀錄寫 `zero.ran=false, why=untraceable_cwd`；
    `evidence` 模式下給人一行說明（只給人、不送模型；每個工作階段只說一次，記在 Vacant 的狀態目錄）。
    那個目錄照樣不掃（掃整個家目錄不安全也太慢）。任何錯誤 ⇒ 只回紀錄欄位。
    `render=False`（工作階段結束 `session_end`）：那個事件**不會被畫給人看**（Claude 的 systemMessage 只在 Stop 出；
    pi 的 note 只跟 stop 的決定走），所以不說、**也不記成「說過了」**——否則之後的 Stop 會是沉默的。
    沒有 session_id ⇒ 不去重、每次都說（用 `unknown` 當鍵會讓第一個沒帶 id 的工作階段以外的全部沉默）。
    只有 claude 與 codex 去重（兩者都把 Stop 的 systemMessage 畫給人）；pi（note 只在有介面時畫）與
    opencode（外掛從不顯示 note）**不去重、每次 Stop 都說**——否則「說過了」會被用掉卻沒有人看到。
    ⚠ 即使如此，沒有介面的 pi（`-p`）人仍可能看不到，這是已知邊界。"""
    where = capture.untraceable_cwd(cwd)
    if where is None:
        return {}
    record: dict[str, Any] = {"zero": {"ran": False, "why": "untraceable_cwd"}}
    if mode not in ("evidence", "block") or not render:
        return record
    try:
        if session_id and agent in TOLD_DEDUPE_AGENTS:
            from ..atomic import atomic_write_text
            from ..intake.statepaths import state_dir
            p = state_dir() / "trace" / UNTRACEABLE_FILE
            key = f"{agent}:{session_id}"
            try:
                told = json.loads(p.read_text(encoding="utf-8"))
                told = [str(x) for x in told] if isinstance(told, list) else []
            except (OSError, ValueError):
                told = []
            if key in told:
                return record
            p.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(p, json.dumps((told + [key])[-UNTRACEABLE_KEEP:]))
    except Exception:  # noqa: BLE001 — 記不住說過沒有：寧可多說一次，不可以不說
        pass
    record["user_message"] = (
        f"Vacant did not check this work: the agent ran in {where}, which is too broad to record "
        "(home folder, filesystem root, or a settings folder). "
        "Open the agent inside a project folder to get the check.")
    return record


def failed_step_review_on() -> bool:
    """failed_step(test_failed) 的交件前退回開沒開（預設開）。`VACANT_FAILED_STEP_REVIEW=0` ⇒ 關：
    這類發現不退回 agent（chain 的 `findings`、交件說明的 left_open、觀察模式與其餘行為都不變）。
    預設未設時決定與之前**位元組級相同**（invariant：無問題時與沒裝 Vacant 的路徑一致）；
    讀取環境出錯一律回預設（fail-open，絕不擋任何一跑）。e016 C-nf 消融臂用它。"""
    try:
        return os.environ.get("VACANT_FAILED_STEP_REVIEW", "").strip().lower() != "0"
    except Exception:  # noqa: BLE001 — 失敗一律回預設
        return True


def pushable_for(findings: list[dict[str, Any]], used: int, error_stop: bool) -> list[dict[str, Any]]:
    """這一次檢查要退回給 agent 的發現（其餘只進交件說明）。純函式：離線重播（`ops/eval/colab_replay/`）用同一份。
    - 「點名的檔沒打開」只退一回合（`UNREAD_MAX_ROUNDS`）。
    - 「測試失敗」同對話內最多只退一回合（`TEST_FAILED_MAX_ROUNDS`），避免 12B 模型在同一對話內無效死循環；
      `VACANT_FAILED_STEP_REVIEW=0` 時這類發現完全不退回（e016 C-nf 消融臂；見 `failed_step_review_on`）。
    - **v3.7：模型錯誤結束的回合一律不退回**（只寫給人）。那不是 agent 說做完，是模型那一側壞掉；u274 的缺檔退回 31 跑裡
      16 跑是這樣觸發的，之後 0 對、13 跑撞時限沒交、3 跑交錯（`decisions/conclusions/CONCLUSION_20260928_NOCAP_UNSEEN_U274.md`）。"""
    if error_stop:
        return []
    out = []
    for f in findings:
        k = f.get("kind")
        # 通用任務（方向 A）：`copy_of_task`（把題目當答案）＋ 2026-09-25 新增三項
        # （skeleton 模板骨架／stale_output 舊檔當成果／copy_of_input 照抄輸入素材）
        # ＋ 2026-10-25 `copy_of_inline`（把貼在題目裡的數據原樣抄回當成果）
        # ＋ 2026-10-26 `claimed_run`（稱已執行某命令但記錄查無，「跑過沒」）
        # ＋ 2026-10-27 `unfetched`（任務點到 URL 要抓取但記錄查無、也沒老實說連不上，「抓過沒」）
        # ＋ 2026-10-28 `claimed_write`（稱已寫入某檔但記錄查無、該檔也不存在，「寫過沒」）
        # ——都只進交件說明，不退回（docs/UNIVERSAL_TASKS.md §2）。
        # 要改成可退回，先過 tests/test_noncode_samples.py 的零誤報門檻。
        if k in ("copy_of_task", "skeleton", "stale_output", "copy_of_input", "copy_of_inline",
                "claimed_run", "unfetched", "claimed_write"):
            continue
        if k == "unread" and used >= UNREAD_MAX_ROUNDS:
            continue
        if k == "failed_step" and f.get("sub") == "test_failed":
            if not failed_step_review_on() or used >= TEST_FAILED_MAX_ROUNDS:
                continue
        out.append(f)
    return out


def _decide(rec: Recorder, agent: str, session_id: str | None, session: str,
            out: dict[str, Any], mode: str, *, turns_left: int | None = None,
            budget: int | None = None, error_stop: bool = False) -> tuple[str, str, dict[str, Any]]:
    from ..adapters.hookpolicy import _bump_round, _rounds_file
    from . import review
    from .stopcheck import _actor_tokens
    zc = scope(rec.workspace)
    key = f"{agent}:{session}"
    st = _load_state(rec)
    if not out.get("ran"):
        if out.get("broken"):
            note = _write_note(rec, key, None, st.get("sessions", {}).get(key) or {}, mode,
                               broken=out)
            _told(rec)
            return "allow", "", {"zero": {"ran": False, "broken": out.get("broken")},
                                 "user_message": note}
        return "allow", "", {"zero": {"ran": False, "why": out.get("why")}}
    res = out["result"]
    sess = dict((st.get("sessions") or {}).get(key) or {})
    if sess.get("request") != res.get("window_start"):
        # 新的要求（掛鉤沒收到人的提示時也認得出來）：之前的回合與開著的發現不帶過來
        sess = {"request": res.get("window_start"), "rounds": [], "open": []}
        _rounds_file(session_id, zc).unlink(missing_ok=True)
    used = _rounds_used(session_id, zc)
    findings = res.get("findings") or []
    pushable = pushable_for(findings, used, error_stop)
    last_turn = turns_left is not None and turns_left <= 1
    if last_turn:   # 只剩一回合：只來得及把要求的檔寫出來（其他的照樣進說明）
        pushable = [f for f in pushable if f["kind"] == "missing_output"]
    now_ids = {f["finding_id"] for f in findings}
    was_open = [f for r in sess.get("rounds") or [] for f in r.get("findings") or []]
    resolved = sorted({f["finding_id"] for f in was_open} - now_ids)
    event: dict[str, Any] = {"mode": mode, "session": key, "window_start": res.get("window_start"),
                             "deliverables": res.get("deliverables"),
                             "findings": [_compact(f) for f in findings][:30],
                             "resolved": resolved, **({"last_turn_error": True} if error_stop else {})}
    if res.get("checks") is not None:
        event["checks"] = res["checks"]
    if res.get("checks_summary") is not None:
        event["checks_summary"] = res["checks_summary"]
    how = [ERROR_STOP_LINE] if error_stop else None
    # block（e014 §3，DABStep missing_output 的 blocking level）：要求的檔存在之前 session 不得結束
    # ——missing_output 不受回合上限；其他發現維持 evidence 預算（block 只放寬缺檔，不放寬全部）。
    # mode == "evidence" 時 send 就是 pushable、條件與之前完全相同（行為字節不變）。
    if mode == "block":
        within = used < ZERO_MAX_ROUNDS
        send = [f for f in pushable if f.get("kind") == "missing_output"]
        if within:
            send += [f for f in pushable if f.get("kind") != "missing_output"]
        do_continue = bool(send)
    else:
        send = pushable
        do_continue = mode == "evidence" and bool(pushable) and used < ZERO_MAX_ROUNDS
    if do_continue:
        n = _bump_round(session_id, zc)
        # 「還剩幾回合」這一句屬於回合預算提醒（v3.6.1：提醒預設關時不送；只剩一回合只退回缺檔的收窄照舊）
        from ..adapters.mode import budget_reminder_on
        text, withheld = review.render(send, actor_tokens=_actor_tokens(rec),
                                       previous_open=set(sess.get("open") or []),
                                       budget_note=review.turns_left_note(turns_left, budget)
                                       if last_turn and budget_reminder_on() else "")
        sess.setdefault("rounds", []).append({"round": n, "findings":
                                              [_compact(f) for f in send]})
        sess["open"] = sorted(f["finding_id"] for f in send)
        _put_session(rec, key, sess)
        event.update(action="continue", round=n, sent=[f["finding_id"] for f in send],
                     withheld=withheld, **({"turns_left": turns_left, "budget": budget}
                                           if last_turn else {}))
        dref: dict[str, Any] = {}
        _write_note(rec, key, res, sess, mode, in_progress=True, context=how,
                    delivery_ref_out=dref)
        if dref:
            event["delivery"] = dref
        rec.append("review", event)
        return "continue", text, {"zero": {"ran": True, "round": n, "sent": len(send),
                                           "withheld": withheld}}
    if not findings:
        _rounds_file(session_id, zc).unlink(missing_ok=True)
    elif any(f.get("sub") == "test_failed" for f in findings):
        # 測試失敗且不再退回時，若最後一次測試比先前檢查點退步（且無後續未測修改），自動回滾到最高分檢查點
        from .evidence import Evidence
        ev_best = Evidence(rec, platform=agent, session=session)
        ev_best.maybe_restore_best_checkpoint()
    sess["open"] = []
    _put_session(rec, key, sess)
    # 還在的都寫進說明（含回合用完之後才不再退回的「沒打開」）；觀察模式另外列
    left = findings if mode in ("evidence", "block") else []
    event.update(action="allow", rounds_used=used, left_open=[f["finding_id"] for f in left])
    dref_allow: dict[str, Any] = {}
    note = _write_note(rec, key, res, sess, mode, left_open=left, rounds_used=used, context=how,
                       delivery_ref_out=dref_allow)
    if dref_allow:
        event["delivery"] = dref_allow
    rec.append("review", event)
    record: dict[str, Any] = {"zero": {"ran": True, "rounds_used": used,
                                       "left_open": len(left)}}
    if note and res.get("deliverables"):
        record["user_message"] = note
    return "allow", "", record


def _put_session(rec: Recorder, key: str, sess: dict[str, Any]) -> None:
    st = _load_state(rec)
    st.setdefault("sessions", {})[key] = sess
    _save_state(rec, st)


def _told(rec: Recorder) -> None:
    st = _load_state(rec)
    for x in st.get("set_aside") or []:
        x["told"] = True
    _save_state(rec, st)


# ── the delivery note ────────────────────────────────────────────────
def _value_state(rec: Recorder, f: dict[str, Any]) -> str:
    """一個曾經退回的「沒有出處的值」現在怎樣了：changed／disclosed／confirmed。"""
    from .evidence import ASSUMPTION_WORDS, EXEMPT_HEADINGS
    try:
        lines = (rec.workspace / str(f.get("path"))).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return "changed"
    val = str(f.get("value") or "")
    under: set[int] = set()          # `Unverified`／`Assumptions` 這類標題底下的行
    level: int | None = None
    for i, ln in enumerate(lines, 1):
        h = re.match(r"^\s{0,3}(#{1,6})\s", ln)
        if h:
            if level is not None and len(h.group(1)) <= level:
                level = None
            if EXEMPT_HEADINGS.match(ln):
                level = len(h.group(1))
        if level is not None:
            under.add(i)
    hits = [i for i, ln in enumerate(lines, 1) if val and val in ln]
    if not hits:
        return "changed"
    if any(i in under or ASSUMPTION_WORDS.search(lines[i - 1]) for i in hits):
        return "disclosed"
    return "confirmed"


def _say(f: dict[str, Any]) -> str:
    k = f.get("kind")
    if k == "unsourced":
        where = f"{f.get('path')} line {f.get('line')}" if f.get("line") else str(f.get("path"))
        return f'{where}: "{f.get("value")}" had no source in the record'
    if k == "unread":
        return f"{f.get('path')} (named in the request) had not been opened"
    if k == "missing_output":
        return f"{f.get('path')} (asked for in the request) did not exist"
    if k == "invalid_output":
        return f"{f.get('path')} had an invalid or incomplete output ({f.get('detail') or f.get('sub')})"
    if k == "copy_of_task":
        return f"{f.get('path')} reads like a copy of the task itself ({f.get('detail') or 'nearly identical to the prompt'})"
    if k == "skeleton":
        return f"{f.get('path')} reads like an unfilled template ({f.get('detail') or 'mostly placeholder lines'})"
    if k == "stale_output":
        return (f"{f.get('path')} existed before this session and was never modified, "
                f"yet the final message claims it was produced")
    if k == "copy_of_input":
        return (f"{f.get('path')} is verbatim identical to the input material "
                f"{f.get('input') or '?'} ({f.get('detail') or 'copied, not worked on'})")
    if k == "copy_of_inline":
        return (f"{f.get('path')} is a verbatim block from the task text while the task asked for a reworking "
                f"({f.get('detail') or 'copied the pasted text instead of working on it'})")
    if k == "claimed_run":
        return (f"the final message claims it ran `{f.get('cmd_token')}` "
                f"but no such command appears in the record")
    if k == "unfetched":
        return (f"the task asked to obtain a source at {f.get('url')} "
                f"but the record shows no fetch of it (unverified)")
    if k == "claimed_write":
        return (f"the final message claims it wrote `{f.get('path')}` "
                f"but the record shows no such write and the file does not exist (unverified)")
    if k == "test_claim":
        return f'the final message said "{f.get("quote")}" without a matching test run'
    if k == "failed_step":
        return f"step {f.get('step')} ({f.get('cmd')}) had failed"
    return str(k)


def _write_note(rec: Recorder, key: str, res: dict[str, Any] | None, sess: dict[str, Any],
                mode: str, *, in_progress: bool = False, left_open: list[dict[str, Any]] | None = None,
                rounds_used: int = 0, broken: dict[str, Any] | None = None,
                after_end: str | None = None, context: list[str] | None = None,
                extra_unverified: list[str] | None = None,
                delivery_ref_out: dict[str, Any] | None = None) -> str:
    """寫 delivery.md／.json；回畫面上的短訊息（最多 `NOTE_MAX_LINES` 行）。
    `after_end`：這一跑已經結束、檢查是事後補跑的（v3.2）——那一句放在最前面，還在的發現寫成「事後查到、沒有退回」。"""
    md = rec.dir / "delivery.md"
    stamp = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    out = ["# Vacant delivery note", "", f"Project: {rec.workspace}", f"Session: {key}",
           f"Turn ended: {stamp}" + (" (sent back for another pass)" if in_progress else ""), ""]
    if after_end:
        out += ["## Checked after the run ended", "", f"- {after_end}", ""]
    if context:
        out += ["## How this turn ended", "", *[f"- {x}" for x in context], ""]
    screen: list[str] = [after_end] if after_end else []
    data: dict[str, Any] = {"project": str(rec.workspace), "session": key, "at": stamp,
                            "mode": mode, "in_progress": in_progress,
                            **({"checked_after_end": True} if after_end else {})}
    if broken:
        why = str(broken.get("broken"))
        out += ["## Not checked", "",
                f"- The record of this project did not verify ({why}). It was set aside as "
                f"{broken.get('set_aside')} and a new one was started. This turn was not reviewed.",
                "", NOTE_FOOTER, ""]
        data["broken"] = broken
        ref = _write(md, "\n".join(out), data, blobs=rec.blobs)
        if delivery_ref_out is not None:
            delivery_ref_out.update(ref)
        return (f"Vacant: the record of this project did not verify and was set aside; this turn "
                f"was not reviewed. Note: {md}")
    assert res is not None
    v = res.get("values") or {}
    delivs = res.get("deliverables") or []
    named = res.get("materials_named") or []
    observed = set(res.get("observed") or [])
    in_request = set(res.get("given_in_request") or [])
    opened = [x for x in named if x in observed and x not in in_request]
    given_named = [x for x in named if x in in_request]
    not_opened = [x for x in named if x not in observed]
    out += ["## What was checked", ""]
    wu = _window_writes_unknown(rec, key, res.get("window_start"))
    if delivs:
        line = "- Files written in this turn: " + ", ".join(delivs[:20])
        if wu:
            line += " — possibly not all (the workspace was not fully observed: " + wu + ")"
    elif wu:
        line = ("- Files written in this turn: not known (the workspace was not fully observed: "
                + wu + ")")
    else:
        line = "- Files written in this turn: none"
    out.append(line)
    if wu:
        data["writes_unknown"] = wu
    checked = int(v.get("checked") or 0)
    if checked:
        out.append(f"- Values in the lines written this turn: {checked} checked — "
                   f"{v.get('traced', 0)} found in what the task read or ran, "
                   f"{v.get('derived', 0)} computable from tables it read, "
                   f"{v.get('exempt', 0)} given in the request, dated today, or marked as "
                   f"assumptions, {v.get('not_typed', 0)} written by a script it ran")
    if named:
        out.append(f"- Files named in the request: {len(named)} — opened: "
                   f"{', '.join(opened) or 'none'}" +
                   (f"; content already in the request: {', '.join(given_named)}" if given_named else "") +
                   (f"; not opened: {', '.join(not_opened)}" if not_opened else ""))
    in_dirs = res.get("materials_in_dirs") or []
    dir_opened = [x for x in in_dirs if x in observed and x not in in_request]
    dir_given = [x for x in in_dirs if x in in_request]
    if in_dirs:
        out.append(f"- Files in the folders named in the request: {len(in_dirs)} — opened: "
                   f"{', '.join(dir_opened[:20]) or 'none'}" +
                   (f"; content already in the request: {', '.join(dir_given[:20])}" if dir_given else ""))
    out.append("- Final message: " + ("checked for test and build claims"
                                      if res.get("final_text_seen") else "not available"))
    fixed: list[str] = []
    disclosed: list[str] = []
    now = {f["finding_id"] for f in res.get("findings") or []}
    for r in sess.get("rounds") or []:
        for f in r.get("findings") or []:
            if f["finding_id"] in now:
                continue
            if f.get("kind") == "unsourced":
                s = _value_state(rec, f)
                if s == "disclosed":
                    disclosed.append(f"round {r['round']}: {_say(f)}; it is still there, marked "
                                     f"as an assumption")
                    continue
                how = ("the value was changed" if s == "changed"
                       else "the value was checked against what was read")
            elif f.get("kind") == "unread":
                how = "it was opened afterwards"
            elif f.get("kind") == "missing_output":
                how = "it was written afterwards"
            else:
                how = "the record now matches"
            fixed.append(f"round {r['round']}: {_say(f)}; {how}")
    if fixed:
        out += ["", "## Redone before delivery", ""] + [f"- {x}" for x in fixed]
    nudge_turns, reminded, writes_unknown = _reminded_writes(rec, key, res.get("window_start"))
    if nudge_turns:
        one = len(delivs) == 1 and not checked
        ts = [str(t) for t in nudge_turns]
        out += ["", "## Budget reminders", "",
                "- " + (f"A budget reminder was sent after turn {ts[0]}" if len(ts) == 1 else
                        f"Budget reminders were sent after turns {', '.join(ts)}") +
                " (a requested file did not exist yet)." +
                ("" if reminded or writes_unknown else
                 " Nothing was written after " + ("it." if len(ts) == 1 else "them.")) +
                (" What was written after " + ("it" if len(ts) == 1 else "them") + " is not fully known "
                 "(the workspace was not fully observed)." if writes_unknown else "")]
        for path, k, t in reminded:
            out.append(f"- {path}: written at step {k}, after the budget reminder sent after turn {t}. "
                       "The reminder asked for the current best answer; this note does not say whether "
                       "it is right." + (" Vacant checked no value in it against the record." if one else ""))
    unverified: list[str] = []
    for x in (v.get("not_traced_note_only") or [])[:20]:
        unverified.append(f"{x}: not found in the record (the request named no data, so it was "
                          f"not sent back)")
    unread_dir = res.get("unread_dir") or []
    if unread_dir:
        unverified.append("Given files never opened: " + ", ".join(unread_dir[:20]))
    unverified += disclosed
    unverified += list(extra_unverified or [])
    # 事後的檢查：這個要求裡已經退回過的那一條，寫「第幾輪退回過、結束時還在」，不寫「沒有退回」（v3.4）
    sent_round = {f["finding_id"]: r["round"] for r in sess.get("rounds") or []
                  for f in r.get("findings") or [] if f.get("finding_id")}
    for f in left_open or []:
        if after_end and f.get("finding_id") in sent_round:
            unverified.append(f"Sent back in round {sent_round[f['finding_id']]}; still there when the "
                              f"run ended: {_say(f)}")
        elif after_end:
            unverified.append(f"Found after the run ended (not sent back): {_say(f)}")
        elif context and ERROR_STOP_LINE in context:
            unverified.append(f"Found after the model error (not sent back): {_say(f)}")
        else:
            unverified.append(f"Still open after {rounds_used} round(s): {_say(f)}")
    if mode == "observe":
        for f in res.get("findings") or []:
            unverified.append(f"Observed (not sent back, observe mode): {_say(f)}")
    if unverified:
        out += ["", "## Not verified", ""] + [f"- {x}" for x in unverified]
    st = _load_state(rec)
    untold = [x for x in st.get("set_aside") or [] if not x.get("told")]
    if untold:
        out += ["", f"Earlier record set aside because it did not verify: {untold[-1].get('file')} "
                    f"({untold[-1].get('why')})"]
    out += ["", NOTE_FOOTER, ""]
    data.update(written_after_reminder=[{"path": p_, "step": k, "after_turn": t} for p_, k, t in reminded])
    data.update(checked=v, deliverables=delivs, named=named, opened=opened,
                given_in_request=given_named, not_opened=not_opened, in_dirs=in_dirs,
                dir_opened=dir_opened, dir_given_in_request=dir_given,
                fixed=fixed, unverified=unverified,
                findings=res.get("findings") or [])
    if res.get("checks") is not None:
        data["checks"] = res["checks"]
    if res.get("checks_summary") is not None:
        data["checks_summary"] = res["checks_summary"]
    ref = _write(md, "\n".join(out), data, blobs=rec.blobs)
    if delivery_ref_out is not None:
        delivery_ref_out.update(ref)
    if untold:
        _told(rec)
    if in_progress:
        return ""
    given, given_opened = len(named) + len(in_dirs), len(opened) + len(dir_opened)
    pasted = len(given_named) + len(dir_given)
    screen.append(f"Vacant checked this turn: {checked} value(s)" +
                  (f", {given_opened}/{given} given file(s) opened" if given else "") +
                  (f", {pasted} already in the request" if pasted else "") + ".")
    if fixed:
        screen.append(f"Redone before delivery: {len(fixed)} point(s).")
    if reminded:
        screen.append("Written after a budget reminder: " + ", ".join(p_ for p_, _k, _t in reminded) + ".")
    n_unv = len(v.get("not_traced_note_only") or []) + len(disclosed)
    if n_unv or unread_dir:
        parts = []
        if n_unv:
            parts.append(f"{n_unv} value(s) without a source in the record")
        if unread_dir:
            parts.append(f"{len(unread_dir)} given file(s) not opened")
        screen.append("Not verified: " + "; ".join(parts) + ".")
    if left_open:
        screen.append(f"Open when the run ended: {len(left_open)} point(s)." if after_end
                      else f"Found after the model error (not sent back): {len(left_open)} point(s)."
                      if context and ERROR_STOP_LINE in context
                      else f"Still open after {rounds_used} round(s): {len(left_open)} point(s).")
    screen.append(f"Note: {md}")
    return "\n".join(screen[:NOTE_MAX_LINES])


ERROR_STOP_LINE = ("The agent's last turn ended on a model error, not on a claim of being done; "
                   "the delivery check ran at that point and sent nothing back to the agent (v3.7).")


def _window_writes_unknown(rec: Recorder, key: str, window_start: Any) -> str | None:
    """這個窗口內有寫入「不知道」的步驟（或有無人解釋的改動）⇒ 第一個原因；否則 `None`。
    （round 42 dogfood：觀察被關掉時交件說明把 `Files written in this turn` 寫成 `none` 當事實——
    「沒測到」不可以寫成「沒有」：H-10 自洽不等於真。）"""
    try:
        start = int(window_start)
    except (TypeError, ValueError):
        start = -1
    sid = key.split(":", 1)[1] if ":" in key else key
    reasons: list[str] = []
    for e in rec.events():
        if int(e.get("seq") or 0) <= start:
            continue
        if e.get("type") == "unrecorded_change":
            r = "there are changes that no step recorded"
        elif e.get("type") == "step" and str((e.get("actor") or {}).get("session")) == sid \
                and e.get("writes_unknown"):
            r = str(e["writes_unknown"])
        else:
            continue
        if r not in reasons:
            reasons.append(r)
    return reasons[0] if reasons else None


def _reminded_writes(rec: Recorder, key: str, window_start: Any
                     ) -> tuple[list[Any], list[tuple[str, int, Any]], bool]:
    """這個要求裡的回合預算提醒：(提醒是在第幾回合之後的清單, 提醒之後才寫的檔)。檔＝(路徑, 第幾步〔病歷的步驟編號，
    和其他說明行同一套〕, 前一個提醒是在第幾回合之後)。一個檔寫過好幾次只算最後一次；最後一次在第一個提醒之前 ⇒ 不算（v3.3）。"""
    try:
        start = int(window_start)
    except (TypeError, ValueError):
        start = -1
    sid = key.split(":", 1)[1] if ":" in key else key
    evs = [e for e in rec.events() if int(e.get("seq") or 0) > start]
    nudges = [e for e in evs if e.get("type") == "nudge" and e.get("session") == key]
    if not nudges:
        return [], [], False
    steps = [e for e in evs if e.get("type") == "step" and
             str((e.get("actor") or {}).get("session")) == sid]
    first = int(nudges[0].get("seq") or 0)
    unknown = any(e.get("writes_unknown") for e in steps if int(e.get("seq") or 0) > first) or \
        any(e.get("type") == "unrecorded_change" for e in evs if int(e.get("seq") or 0) > first)
    last: dict[str, tuple[int, int]] = {}
    for k, e in enumerate(steps, 1):
        for w in e.get("writes") or []:
            p = str(w.get("path") if isinstance(w, dict) else w)
            if isinstance(w, dict) and w.get("after") is None and "after" in w:
                last.pop(p, None)          # 刪掉的不是「寫了」；之前寫過又刪掉＝現在沒有（v3.4）
                continue
            if isinstance(w, dict) and "after" in w and w.get("before") == w.get("after"):
                continue                   # 內容沒變（只改權限）
            last[p] = (int(e.get("n") or k), int(e.get("seq") or 0))
    out = []
    for p, (k, seq) in sorted(last.items(), key=lambda x: x[1][0]):
        before = [n for n in nudges if int(n.get("seq") or 0) < seq]
        if before:
            out.append((p, k, before[-1].get("turn")))
    return [n.get("turn") for n in nudges], out, unknown


def _write(md: pathlib.Path, text: str, data: dict[str, Any],
           *, blobs: Any = None) -> dict[str, Any]:
    from ..atomic import atomic_write_text
    md.parent.mkdir(parents=True, exist_ok=True)
    json_text = json.dumps(data, ensure_ascii=False, indent=1, default=str)
    atomic_write_text(md, text)
    atomic_write_text(md.with_suffix(".json"), json_text)
    md_b = text.encode("utf-8")
    js_b = json_text.encode("utf-8")
    ref: dict[str, Any] = {"file": md.name, "md_bytes": len(md_b), "json_bytes": len(js_b)}
    if blobs is not None:
        ref["md_blob"] = blobs.put_bytes(md_b)
        ref["json_blob"] = blobs.put_bytes(js_b)
    return ref


# ── ended before the agent said it was done (v3) ────────────────────
def ended(agent: str, session_id: str | None, cwd: str | None, *, mode: str,
          turn: Any = None, budget: Any = None, final_answer: bool = False,
          final_text: str | None = None, runner: Any = None, aborted: bool = False) -> dict[str, Any]:
    """這一跑被中止（pi 回報：回合上限或人按 Esc）、而且這個要求最後沒有一次放行的交件前檢查：
    寫交件說明給人（只寫檔：工作階段結束時已經沒有畫面可以顯示）。不送任何東西給模型。任何錯誤都不擋。
    最後一次檢查是「退回」（只剩一回合時退回缺檔、接著被上限切斷）也寫（v3.1）。
    `final_answer`：最後一回合是最終答案（agent 說了做完），只是檢查沒跑到——這裡補跑同一個檢查，
    結果照一般的交件說明寫給人，**不說**「還沒說做完」（v3.2；2026-09-26 審查：正式批次 C2 的 7 份說明裡 2 份是這種）。"""
    from .budget import missing_outputs
    from .evidence import Evidence
    ws = capture.workspace_for(cwd, None)
    if ws is None:
        return untraceable(agent, session_id, cwd, mode, render=False)
    rec = Recorder(ws)
    if not rec.chain_path.is_file():
        return {}
    session = str(session_id or "unknown")
    key = f"{agent}:{session}"
    ev = Evidence(rec, platform=agent, session=session)
    start, texts, steps = ev.window()
    if not steps:
        return {"ended": {"why": "no steps in this request"}}
    evs = [e for e in rec.events() if e.get("session") == key and int(e.get("seq") or 0) > start]
    reviews = [e for e in evs if e.get("type") == "review"]
    if any(e.get("type") == "ended" for e in evs) or (reviews and reviews[-1].get("action") != "continue"):
        return {"ended": {"why": "the delivery check let it through (or the note exists)"}}

    # 任務被強行切斷時（ended），若最後一次測試比先前檢查點退步（且無後續未測修改），自動回滾至最高分檢查點
    ev.maybe_restore_best_checkpoint(steps)

    nudges = [e for e in evs if e.get("type") == "nudge"]
    asked = ev.asked_outputs(texts, steps[0].pre_index or ev.tr.initial)   # v3.7：含說明檔裡寫的交付物
    _s2, missing = missing_outputs(rec, agent, session)
    miss = {rel for rel, _ in missing}
    try:
        turn_i, budget_i = int(turn), int(budget)
        # 剛好用完寫明的上限才說「在上限處停掉」；用超過＝沒有人在執行那個上限（v3.1 的規則；v3.4）
        at_cap = turn_i == budget_i
    except (TypeError, ValueError):
        turn_i = budget_i = None  # type: ignore[assignment]
        at_cap = False
    # v3.3：被切斷的那一跑也事後補跑同一個檢查（只寫給人）；v3.2 只補「最後一回合說了做完」的那一種
    sent_back = bool(reviews)          # 這個要求裡最後一次檢查是退回（放行的已經在上面 return 了）
    if final_answer and sent_back:
        said = ("The delivery check had sent it back; the agent then said it was done again" +
                (f" on the last of the stated {budget_i} model turns" if at_cap and budget_i else "") +
                ", and the run stopped before the check could look again.")
    elif final_answer:
        said = ("The agent said it was done on the last of the stated "
                f"{budget_i} model turns; the run stopped there, before the delivery check could send "
                "anything back." if at_cap and budget_i else
                "The agent said it was done, and the run was stopped before the delivery check could "
                "send anything back.")
    else:
        said = ("Ended before the agent said it was done" +
                (f", after the stated {budget_i} model turns" if at_cap else "") +
                ("; the last delivery check had sent it back." if reviews else
                 "; no delivery check ran before that."))
    said += " The check ran afterwards, for you only (nothing was sent to the agent)."
    done, error = _check_after_end(rec, agent, session_id, key, start, mode, final_text, turn_i,
                                   budget_i, nudges, sorted(miss), runner, said=said,
                                   final_answer=final_answer)
    if done is not None:
        return done
    head = ("The agent said it was done, but the delivery check did not run."
            if final_answer else
            "Ended before the agent said it was done" +
            (f", after the stated {budget_i} model turns" if at_cap else "") +
            ("; the last delivery check had sent it back." if reviews else "; no delivery check ran."))
    lines = [head]
    turns = [str(e.get("turn")) for e in nudges]
    reminded = ("" if not turns else f" A budget reminder was sent after turn {turns[0]}." if len(turns) == 1
                else f" Budget reminders were sent after turns {', '.join(turns)}.")
    for rel, raw in asked:
        lines.append(f"{raw}: " + ("does not exist." if rel in miss else
                                   "exists; its content was not checked.") + reminded)
    stamp = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    md = rec.dir / "delivery.md"
    out = ["# Vacant delivery note", "", f"Project: {rec.workspace}", f"Session: {key}",
           f"Ended: {stamp}", "", "## Stopped before delivery", "", *[f"- {x}" for x in lines],
           "", NOTE_FOOTER, ""]
    data = {"project": str(rec.workspace), "session": key, "at": stamp, "mode": mode,
            "ended_before_delivery": True, "turn": turn_i, "budget": budget_i,
            "requested": [r for r, _ in asked], "missing": sorted(miss),
            "nudged_turns": [e.get("turn") for e in nudges]}
    dref_end = _write(md, "\n".join(out), data, blobs=rec.blobs)
    # 一跑只記一筆 ended（事後檢查失敗的原因也在這一筆裡；v3.4：原本會記兩筆、評測的份數算成兩倍）
    rec.append("ended", {"session": key, "window_start": start, "turn": turn_i, "budget": budget_i,
                         "missing": sorted(miss), "nudges": len(nudges),
                         "final_answer": final_answer, "checked": False,
                         "delivery": dref_end,
                         **({"error": error} if error else {})})
    screen = [head] + lines[1:3] + [f"Note: {md}"]
    return {"ended": {"missing": len(miss), "nudges": len(nudges)},
            "user_message": "\n".join(screen[:NOTE_MAX_LINES])}


def _check_after_end(rec: Recorder, agent: str, session_id: str | None, key: str,
                     start: int, mode: str, final_text: str | None, turn: int | None,
                     budget: int | None, nudges: list[dict[str, Any]], missing: list[str],
                     runner: Any, *, said: str, final_answer: bool
                     ) -> tuple[dict[str, Any] | None, str | None]:
    """這一跑已經結束（說了做完但檢查沒跑到〔v3.2〕，或被切斷〔v3.3〕）：補跑交件前檢查
    （同一個檢查、同一個子行程與時限），只寫給人。回 (結果, 錯誤)；檢查跑不起來 ⇒ (None, 原因或 None)，
    由呼叫端寫短說明與**唯一的**一筆 ended。"""
    session = key.split(":", 1)[1] if ":" in key else key
    req = {"ws": str(rec.workspace), "platform": agent, "session": session,
           "final_text": (final_text or "")[:20000] or None}
    try:
        out = (runner or _run_child)(req)
    except Exception as e:  # noqa: BLE001 — 失敗一律不擋
        return None, f"{type(e).__name__}: {e}"[:300]
    if not out.get("ran"):
        return None, str(out.get("broken") or out.get("why") or "")[:300] or None
    res = dict(out["result"])
    # 紀錄沒看到被寫、磁碟上卻在的要求的檔（等不到 post 的步驟、看不全的工作區）：不說「不存在」（v3.4）
    on_disk = [f for f in res.get("findings") or [] if f.get("kind") == "missing_output"
               and os.path.exists(rec.workspace / str(f.get("path")))]
    if on_disk:
        res["findings"] = [f for f in res["findings"] if f not in on_disk]
        if isinstance(res.get("checks"), list):
            rem_miss = sum(1 for f in res["findings"] if f.get("kind") == "missing_output")
            updated_checks: list[dict[str, Any]] = []
            for c in res["checks"]:
                if isinstance(c, dict) and c.get("name") == "missing_output":
                    updated_checks.append({"name": "missing_output", "status": "fail", "failed": rem_miss}
                                          if rem_miss else {"name": "missing_output", "status": "pass"})
                else:
                    updated_checks.append(c)
            res["checks"] = updated_checks
            cp = sum(1 for c in updated_checks if isinstance(c, dict) and c.get("status") == "pass")
            res["checks_summary"] = {"total": len(updated_checks), "passed": cp,
                                     "failed": len(updated_checks) - cp}
    st = _load_state(rec)
    sess = dict((st.get("sessions") or {}).get(key) or {})
    if sess.get("request") != res.get("window_start"):
        sess = {"request": res.get("window_start"), "rounds": [], "open": []}
    findings = res.get("findings") or []
    extra = [f"{f.get('path')} exists on disk, but no recorded step wrote it; its content was not checked"
             for f in on_disk]
    dref_after: dict[str, Any] = {}
    note = _write_note(rec, key, res, sess, mode,
                       left_open=findings if mode in ("evidence", "block") else [],
                       rounds_used=_rounds_used(session_id, scope(rec.workspace)), after_end=said,
                       extra_unverified=extra, delivery_ref_out=dref_after)
    end_ev: dict[str, Any] = {"session": key, "window_start": start, "turn": turn, "budget": budget,
                              "missing": missing, "nudges": len(nudges), "final_answer": final_answer,
                              "checked": True, "findings": [_compact(f) for f in findings][:30]}
    if res.get("checks") is not None:
        end_ev["checks"] = res["checks"]
    if res.get("checks_summary") is not None:
        end_ev["checks_summary"] = res["checks_summary"]
    if dref_after:
        end_ev["delivery"] = dref_after
    rec.append("ended", end_ev)
    return {"ended": {"final_answer": final_answer, "checked": True, "findings": len(findings),
                      "nudges": len(nudges)},
            "user_message": note}, None


def final_text_of(payload: dict[str, Any]) -> str | None:
    """agent 這一回合最後的訊息：pi 的擴充送 `final_text`；Claude Code 與 Codex 的 Stop 送
    `last_assistant_message`（2026-09-25 查過兩者的掛鉤結構）。拿不到 ⇒ None（測試說法就不查）。"""
    for k in ("final_text", "last_assistant_message"):
        t = payload.get(k)
        if isinstance(t, str) and t.strip():
            return t
    return None


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args != ["check"]:
        print("usage: python -m vacant_network.trace.zerostop check  (JSON request on stdin)",
              file=sys.stderr)
        return 2
    req = json.loads(sys.stdin.read() or "{}")
    print(json.dumps(check(req), ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

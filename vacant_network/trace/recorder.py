"""recorder — **病歷**：每一次工具呼叫一筆簽章事件，誰、做了什麼、讀了什麼、寫了什麼。

這支在架構裡承重什麼（`ops/accountability/LOOP.md` §二-1；論文 4.2「事件鏈」、3.1.3 Bovens
「說明義務」）：

掛鉤在工具呼叫**之前**與**之後**各叫一次這支（四個 agent 的原生事件由 `adapters/hook.py`
翻譯成 `pre()`／`post()`）：

    pre(step)   掃工作區；若和上一次看到的不同、而中間沒有任何一步 ⇒ 記「沒有紀錄的改動」
    post(step)  再掃一次；差異 ＝ 這一步寫了什麼。連同行動者、工具、輸入、讀到的內容、輸出
                一起簽進鏈。輸出與每個看到的檔案版本都存進內容定址的版本庫，追緝時可以重建。

**一個專案一條鏈**（不是一個工作階段一條）：子 agent 在自己的 session 裡寫的檔案，
和主 agent 寫的在同一個工作區——若以 session 分開，子 agent 的寫入在主 agent 那條鏈上就會
被誤記成「沒有紀錄的改動」。鏈上每一筆帶自己的 `session` 與 `actor`。

## 誠實邊界（改碼請保留）

1. **自己記自己的結構弱點**（Figuera 2026；論文 4.2.2）：掛鉤是 agent 平台叫的，agent 拆得掉
   （論文 4.6.3 實測）。所以本檔另外用 Vacant **自己看到的**工作區差異對帳：沒有任何一步解釋得了的
   改動記成 `unrecorded_change`——**究責缺口，不歸給任何人**。完備性要外部錨定才能更強。
2. 同時進行的兩步（平行工具呼叫）之間的寫入分不清是誰的：記成 `concurrent_with`，
   追緝把它標成「多人之一」，不硬選一個。工具呼叫進行中、掛鉤外面發生的改動（使用者自己的編輯、
   背景行程）也會算進那一步——`post` 之後才寫檔的背景行程則會在下一次看的時候變成缺口。
   `pre` 之後一直沒等到 `post` 的步驟（Codex 的 apply_patch 失敗與長跑行程不發 PostToolUse）
   在回合結束、工作階段結束或開了 `STALE_S` 秒之後收尾，標 `post_missing`。
3. 讀取的判定是**宣告式**的（工具輸入裡的路徑、網址、指令輸出本身）；殼層指令在執行中讀了哪些檔，
   掛鉤看不到（要系統呼叫追蹤才看得到，這裡沒有）。
"""
from __future__ import annotations

import dataclasses
import gzip
import hashlib
import json
import os
import pathlib
import time
import zlib
from typing import Any

from ..atomic import atomic_write_text, file_lock
from ..canonical import canonical_bytes
from ..intake import keys as _keys
from ..intake.statepaths import state_dir, state_dirs
from ..logbook import MAX_PAYLOAD_BYTES, LogEntry, Logbook, _signed_bytes
from . import workspace as W
from .tools import tool_kind

TRACE_SCHEMA = "vacant-trace/1"
EVENT_TYPES = frozenset({"trace_genesis", "session_seen", "step", "unrecorded_change",
                         "transcript", "session_closed", "finding", "flag", "coverage",
                         "consequence", "prompt", "review", "nudge", "ended",
                         "checkpoint_restore", "volume_seal", "volume_reclaimed",
                         "objects_evicted", "restart_receipt", "source_check",
                         "source_snapshot", "source_guard", "source_fetch", "model_usage",
                         "subagent", "step_start"})
#: 分卷封印預設門檻（DECISION_20261103_STEPCHAIN_SEALING.md Phase A）
DEFAULT_VOLUME_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_VOLUME_MAX_ENTRIES = 2000
MAX_OUTPUT_BLOB = 2 * 1024 * 1024
#: 一個步驟開著超過這麼久還沒等到 `post`，就當它不會來了（和 Stop 掛鉤的上限同一個數量級）
STALE_S = 900.0
#: 掛鉤裡的一次掃描最多這麼久（掛鉤有 30 秒上限；被 agent 砍掉＝靜默略過＝更大的缺口）。
#: 第一次看就超過 ⇒ 改在背景看（`baseline`）；之後的增量掃描還超過 ⇒ 這個專案不再逐步掃描
HOOK_SCAN_S = 8.0
#: 子 agent 開始之後這麼久沒有結束的消息 ⇒ 當成已經結束（驗收不可以因為漏掉一個事件就永遠不跑）
SUBAGENT_MAX_S = 3600.0
#: 主 agent 的回合結束最多**連續**延後幾次（背景子 agent 還在做）；到了就照常驗收
MAX_DEFERRALS = 3
#: 背景的第一次完整觀察最多等這麼久；過了還沒寫回來 ⇒ 當它失敗了，這個專案不再逐步掃描
BASELINE_WAIT_S = 600.0
# 增量掃描超時之後，自動在背景試 `rescan` 救回的最多次數（每次＝背景完整讀一次工作區）。
# 預算用完 ⇒ 維持停用；手動 `vacant trace rescan` 照舊可用，成功並重置預算。
AUTO_RESCAN_MAX = 5
#: 檔案數到這裡以上，工作區狀態存成對上一份完整索引的差異（見 `_index_blob`）
DELTA_MIN_FILES = 1000
#: 事件裡直接列出的清單上限；超過的整份存進版本庫，事件帶它的 sha256（鏈上每筆有 64KB 上限）
INLINE_LIST = 64
_LIST_KEYS = ("writes", "reads", "changes")
#: 失敗步的錯誤預覽多長：留在簽名條目裡（不是 blob），gc 之後還在；夠看到「為什麼」，
#: 不夠塞進每一步的簽名裡浪費空間。
ERROR_PREVIEW_LIMIT = 160


def error_preview(output: Any, limit: int = ERROR_PREVIEW_LIMIT) -> str | None:
    """失敗步的錯誤預覽：輸出最後一非空行（空白正規化、截到 limit）。

    平台回報的 `error` 常常只有一句 `tool reported an error`（pi 只報 `is_error`），
    真正的文字在輸出 blob 裡；blob 會被 gc 掉，條目不會。取最後一行是因為錯誤
    文字（例外、`Error:`、`FAILED`）慣常落在輸出結尾——和 evidence 層取法一致。"""
    if not isinstance(output, str):
        return None
    for ln in reversed(output.strip().splitlines()):
        ln = " ".join(ln.split())
        if ln:
            return ln[:limit]
    return None


def _fit(payload: dict[str, Any], blobs: W.Blobs) -> dict[str, Any]:
    """長清單移進版本庫，事件只留前 `INLINE_LIST` 筆＋全份的 sha256＋總數——不截斷資訊，
    只是換個地方放（全份仍被鏈上的 sha256 綁住）。"""
    out = dict(payload)
    for k in _LIST_KEYS:
        v = out.get(k)
        if isinstance(v, list) and len(v) > INLINE_LIST:
            out[k] = v[:INLINE_LIST]
            out[k + "_blob"] = blobs.put_bytes(json.dumps(v, ensure_ascii=False).encode())
            out["n_" + k] = len(v)
    if len(canonical_bytes(out)) > MAX_PAYLOAD_BYTES - 1024:
        blob = blobs.put_bytes(json.dumps(out, ensure_ascii=False, default=str).encode())
        out = {k: out[k] for k in ("step", "n", "actor", "tool", "observed_at") if k in out}
        out["payload_blob"] = blob
    return out


def trace_home() -> pathlib.Path:
    return state_dir() / "trace"


def project_key(root: str | os.PathLike) -> str:
    return hashlib.sha256(os.fsencode(pathlib.Path(root).resolve())).hexdigest()[:16]


@dataclasses.dataclass(frozen=True)
class Actor:
    """誰做的。`agent` 為 None ＝ 使用者直接對話的那個主 agent；子 agent 帶它的 id 與類型。
    `model` 可能在掛鉤當下還不知道（Claude 的模型寫在逐字稿裡），由 `transcript` 事件補上。"""
    platform: str
    session: str
    agent: str | None = None
    agent_type: str | None = None
    model: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {k: v for k, v in dataclasses.asdict(self).items() if v is not None}

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Actor":
        return cls(platform=str(d.get("platform")), session=str(d.get("session")),
                   agent=d.get("agent"), agent_type=d.get("agent_type"), model=d.get("model"))

    def label(self) -> str:
        who = f"{self.platform}:{self.agent_type or 'main'}"
        return who + (f"#{self.agent[:8]}" if self.agent else "") + \
            (f"@{self.model}" if self.model else "")


@dataclasses.dataclass
class Read:
    """這一步讀到的東西。`kind`：file（工作區或外面的檔）／url／command_output／agent_reply／
    tool_output。`blob`：讀到的內容存在版本庫裡的 sha256（追緝拿它比對錯的值從哪裡來）。"""
    kind: str
    ref: str
    blob: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {k: v for k, v in dataclasses.asdict(self).items() if v is not None}


def _ctx(actor: dict[str, Any]) -> tuple[str, str, str]:
    return (str(actor.get("platform")), str(actor.get("session")), str(actor.get("agent") or ""))


def _session_key(actor: dict[str, Any]) -> str:
    return f"{actor.get('platform')}:{actor.get('session')}"


def _same_task(template: str, task: str) -> bool:
    """委派呼叫裡寫的任務 vs 子 agent 收到的任務（pi 的範例會加上 `Task: `；串接模式的
    `{previous}` 會被換成上一步的輸出）。"""
    got = task.strip()
    if got.startswith("Task:"):
        got = got[len("Task:"):].strip()
    want = template.strip()
    if not want:
        return False
    if "{previous}" not in want:
        return want == got
    pos = 0
    for part in want.split("{previous}"):
        part = part.strip()
        if not part:
            continue
        i = got.find(part, pos)
        if i < 0:
            return False
        pos = i + len(part)
    return True


def _task_in(inp: Any, task: str) -> tuple[bool, str | None]:
    """`(這個呼叫的輸入裡有沒有這個任務, 它指定的代理人)`。"""
    if not isinstance(inp, dict):
        return False, None
    if isinstance(inp.get("task"), str) and _same_task(inp["task"], task):
        return True, inp.get("agent") if isinstance(inp.get("agent"), str) else None
    for k in ("tasks", "chain"):
        for e in inp.get(k) or []:
            if isinstance(e, dict) and isinstance(e.get("task"), str) \
                    and _same_task(e["task"], task):
                return True, e.get("agent") if isinstance(e.get("agent"), str) else None
    body = task.strip()
    body = body[len("Task:"):].strip() if body.startswith("Task:") else body
    for v in inp.values():                     # 例如殼層指令 `pi -p '<任務>'`
        if isinstance(v, str) and len(body) >= 16 and body in v:
            return True, None
    return False, None


def _explains_own_writes(pend: dict[str, Any]) -> bool:
    """這個還在跑的步驟之後能不能用自己的前後差異解釋它寫了什麼：開始時有看到工作區、
    而且還沒被界住。開始時沒看到（背景還在看第一眼）的步驟永遠解釋不了——它不可以擋住缺口
    （2026-09-24 大專案審查 #2）。"""
    return bool(pend.get("pre_index")) and not pend.get("bound_index")


class MixedSignerRefused(RuntimeError):
    """病歷鏈已存在、但它的簽章者不是本機這把金（例如還原了舊狀態目錄、本機金已丟）。

    用另一把金寫進去＝混簽章鏈：`verify` 以 genesis 的簽者驗全鏈，整條就不可驗了。
    拒的是**寫入**（保持單簽章鏈 intact）；掛鉤路徑捕獲此例外後照舊放行（fail-open，誠實邊界 1）。
    """


def _volume_num(name: str) -> int | None:
    """從卷檔名取出卷號（`chain-NNNNNN.ndjson` 或 `chain-NNNNNN.ndjson.gz`）；畸形回 None。

    活動卷 `chain.ndjson` 沒有 `chain-` 前綴⇒不是分卷（Phase B：活動卷永不封印、永不壓縮）。"""
    if not name.startswith("chain-"):
        return None
    for suffix in (".ndjson.gz", ".ndjson"):
        if name.endswith(suffix):
            stem = name[len("chain-"):-len(suffix)]
            return int(stem) if stem.isdigit() else None
    return None


def _volume_bytes(p: pathlib.Path) -> bytes:
    """讀一個封印卷全量：`.gz` 解 gzip（Phase B L2 冷壓縮；seal payload 的 `sha256_prefix`
    是**未壓縮**流的哈希，gunzip 後照舊驗＝零語義變化）；明文照讀。
    讀不出（損壞的 .gz 等）上拋 OSError/EOFError——由呼叫端裁定：`verify()` 報 BROKEN 族、
    `_book()`／`_tail()` 降級為空讀（讀路徑永不崩潰）。"""
    if p.name.endswith(".gz"):
        with gzip.open(p, "rb") as f:
            return f.read()
    return p.read_bytes()


def compact_sealed_volume(vol_path: str | os.PathLike) -> tuple[bool, str]:
    """Phase B（L2 冷壓縮，DECISION_20261103_STEPCHAIN_SEALING.md §9）：把一個**已封印**卷 gzip。

    `chain-NNNNNN.ndjson` → `chain-NNNNNN.ndjson.gz`。best-effort、fail-open（C5 精神）：
    任何失敗⇒原檔原封、回原因、不上拋。寫 temp→gunzip 回讀逐位元組對源→`os.replace`→刪原檔。
    seal payload 的 `sha256_prefix` 是**未壓縮**流的哈希⇒驗章端 gunzip 後照舊驗＝零語義變化。
    活動卷（`chain.ndjson`）永不壓縮；已存在的 `.gz` 永不覆蓋（保守）。
    回 `(ok, detail)`。"""
    tmp: pathlib.Path | None = None
    try:
        vol_path = pathlib.Path(vol_path)
        if _volume_num(vol_path.name) is None or not vol_path.name.endswith(".ndjson"):
            return False, f"refused: not a sealed volume (got {vol_path.name!r})"
        final = vol_path.with_name(vol_path.name + ".gz")
        if final.exists():
            return False, f"refused: {final.name} already exists"
        src = vol_path.read_bytes()
        tmp = vol_path.with_name(f".{vol_path.name}.gz.tmp")
        with open(tmp, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
            f.write(src)
        with gzip.open(tmp, "rb") as f:
            if f.read() != src:
                raise ValueError("gunzip roundtrip mismatch")
        os.replace(tmp, final)
        tmp = None
        os.unlink(vol_path)
        return True, f"{vol_path.name} -> {final.name}"
    except Exception as e:  # fail-open：壓縮失敗留原檔，絕不擋寫入
        try:
            if tmp is not None and tmp.is_file():
                tmp.unlink()
        except OSError:
            pass
        return False, f"{type(e).__name__}: {e}"


#: 進行中工具的 `step_start` 簽章事件門檻（秒）：0＝每步都寫；>0＝只對超過 N 秒仍在跑的工具寫；<0＝關閉。
#: 依 10,000 筆實測，每步都寫 `step_start` 體積增幅遠超過 +30%／步，故預設為 3.0 秒。
STEP_START_DELAY_S: float = 3.0


def _default_step_start_delay() -> float:
    raw = os.environ.get("VACANT_STEP_START_DELAY_S", "").strip()
    if not raw:
        return STEP_START_DELAY_S
    try:
        return float(raw)
    except ValueError:
        return STEP_START_DELAY_S


class Recorder:
    """一個專案（工作區根目錄）的追緝紀錄。所有方法都是行程安全的（檔案鎖）。"""

    def __init__(self, workspace: str | os.PathLike, root: pathlib.Path | None = None):
        self.workspace = pathlib.Path(workspace).resolve()
        self.home = root or trace_home()
        self.dir = self.home / "projects" / project_key(self.workspace)
        self.blobs = W.Blobs(self.home / "objects")
        self.chain_path = self.dir / "chain.ndjson"
        self.state_path = self.dir / "state.json"
        self.skip = set(state_dirs())
        self.defer_streak_first = False
        #: 在掛鉤裡用時由 `capture.py` 設成 `HOOK_SCAN_S`；命令列與 `vacant do` 不設（沒有上限）
        self.scan_deadline_s: float | None = None
        self._idx_cache: dict[str, W.Index] = {}
        self.volume_max_bytes: int = DEFAULT_VOLUME_MAX_BYTES
        self.volume_max_entries: int | None = DEFAULT_VOLUME_MAX_ENTRIES
        # Phase B（L2 冷壓縮）：封印當下對新封印卷 best-effort gzip（fail-open）；可關（測試顯式
        # 壓縮路徑／營運回退）；既有明文卷永不強遷（C2 向後相容）。
        self.compact_on_seal = True
        # 活動卷行數＝分卷**觸發器**（完整性是 verify 的職責）。程內隨寫遞增；只在「未知，
        # 或檔案大小已變（他程寫入／_repair_tail 截斷／set_aside 移卷）」時全量數一次。
        # 否則每次 append 都付 O(檔大小) 計數（C6 封印開/關對照的唯一熱點，round 1015）。
        self._vol_line_count: int | None = None
        self._vol_size: int | None = None
        #: 進行中工具 `step_start` 事件延遲秒數（0＝每步立即寫；>0＝超過 N 秒仍在跑才寫；<0＝停用）
        self.step_start_delay_s: float = _default_step_start_delay()
        #: 是否在 `pre()` 自動喚起單一背景監看行程以寫入延遲 `step_start`（掛鉤路徑開啟）
        self.step_start_spawn_watcher: bool = False

    def _sealed_volume_paths(self) -> list[pathlib.Path]:
        """按卷號排序列舉封印卷：明文與 `.gz`（Phase B L2）都算。

        同一卷號明文與 `.gz` 共存時**取明文**（保守：壓縮失敗會留明文＋殘 `.gz`，
        取明文使 verify 不受半殘狀態影響；`.gz` 只在明文已移除後才被讀）。"""
        if not self.dir.is_dir():
            return []
        best: dict[int, pathlib.Path] = {}
        for p in self.dir.iterdir():
            if not p.is_file():
                continue
            num = _volume_num(p.name)
            if num is None:
                continue
            cur = best.get(num)
            if cur is not None and p.name.endswith(".gz") and not cur.name.endswith(".gz"):
                continue    # 已有明文：取明文
            best[num] = p
        return [best[k] for k in sorted(best)]

    # ── state ────────────────────────────────────────────────────────
    def _state(self) -> dict[str, Any]:
        if self.state_path.is_file():
            try:
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        return {"workspace": str(self.workspace), "last_index": None, "pending": {},
                "sessions": {}, "n_steps": 0}

    def _save(self, st: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.state_path, json.dumps(st, ensure_ascii=False))

    def _lock(self, timeout: float = 30.0):
        for d in (self.home, self.dir):
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.home, 0o700)    # 病歷與版本庫裡有工作區的內容與任務訊息
        except OSError:
            pass
        return file_lock(self.dir / "lock", timeout=timeout)

    def _tail(self) -> Logbook:
        """只讀創世與最後一筆（接鏈只需要這兩筆；整條讀進來每一步都是 O(n)）。
        分卷時：創世取自卷 1（或單一活動卷）首行；最後一筆取自當前活動卷（或最後一卷）尾行。"""
        vols = self._sealed_volume_paths()
        first_file = vols[0] if vols else self.chain_path
        if not first_file.is_file():
            return Logbook()
        try:
            if first_file.name.endswith(".gz"):
                with gzip.open(first_file, "rb") as f:
                    first = f.readline()
            else:
                with first_file.open("rb") as f:
                    first = f.readline()
            if not first.strip():
                return Logbook()
        except (OSError, EOFError, zlib.error):
            return Logbook()

        last_file = self.chain_path if self.chain_path.is_file() else (vols[-1] if vols else None)
        if not last_file or not last_file.is_file():
            return Logbook()

        try:
            if last_file.name.endswith(".gz"):
                raw = _volume_bytes(last_file)
                lines = [x for x in raw.split(b"\n") if x.strip()]
            else:
                with last_file.open("rb") as f:
                    f.seek(0, os.SEEK_END)
                    end = f.tell()
                    back = min(end, 1 << 16)
                    while True:
                        f.seek(end - back)
                        lines = f.read(back).rstrip(b"\n").split(b"\n")
                        if len(lines) > 1 or back == end:
                            break
                        back = min(end, back * 4)
            if not lines:
                return Logbook()
            entries = [LogEntry.from_json(json.loads(first))]
            last = LogEntry.from_json(json.loads(lines[-1]))
            if last.seq != entries[0].seq:
                entries.append(last)
            return Logbook(entries)
        except (OSError, EOFError, zlib.error, json.JSONDecodeError, ValueError, KeyError):
            book, _ = self._book()
            return book

    def _repair_tail(self) -> dict[str, Any] | None:
        """寫到一半被砍（當機、磁碟滿）留下的半行：搬到旁邊的檔、截掉，之後照常接鏈——
        否則之後每一次追加都失敗、整個專案從此沒有紀錄（2026-09-24 審查 recorder#6）。"""
        if not self.chain_path.is_file():
            return None
        data = self.chain_path.read_bytes()
        if not data or data.endswith(b"\n"):
            return None
        cut = data.rfind(b"\n") + 1
        saved = self.dir / f"chain.torn.{int(time.time() * 1000)}"
        saved.write_bytes(data[cut:])
        with self.chain_path.open("r+b") as f:
            f.truncate(cut)
        self._vol_line_count = None
        self._vol_size = None
        return {"torn_tail_bytes": len(data) - cut, "saved_as": saved.name}

    def _append(self, etype: str, payload: dict[str, Any]) -> dict[str, Any]:
        if etype not in EVENT_TYPES:
            raise ValueError(f"unknown trace event {etype!r}")
        repaired = self._repair_tail()
        book = self._tail()
        if not book.entries:
            # 第一次簽：本機的簽章者要在收件端清單上，`vacant trace verify` 才驗得過（recorder#3）
            _keys.ensure_local()
        ident = _keys.load_or_create("verifier")
        if book.entries:
            # 鏈已存在：簽章者若是另一把金，寫進去＝混簽章鏈、整條不可驗（2026-11-01 第 826 輪發現）⇒ 拒寫，
            # 鏈保持 intact。genesis 沒有 signer 欄（舊版病歷）⇒ 判定不出來＝UNKNOWN，不擋寫入（fail-open）。
            gen_signer = (book.entries[0].payload or {}).get("signer")
            if gen_signer and str(gen_signer) != _keys.pub_hex(ident):
                raise MixedSignerRefused(
                    f"trace chain {self.chain_path} was signed by a different key "
                    f"({str(gen_signer)[:16]}\u2026); refusing to append with this machine's key "
                    f"({_keys.pub_hex(ident)[:16]}\u2026) \u2014 appending would make the whole chain "
                    f"unverifiable. The chain is left intact: restore the original key or use a fresh state dir.")
        ts = int(time.time() * 1000)
        new: list[LogEntry] = []

        # ── 封印檢查（DECISION_20261103 §3.1 分卷封印 Phase A）───────────────
        if self.chain_path.is_file() and book.entries:
            should_seal = False
            try:
                sz = self.chain_path.stat().st_size
                if sz >= self.volume_max_bytes:
                    should_seal = True
                elif self.volume_max_entries is not None:
                    if self._vol_line_count is not None and self._vol_size == sz:
                        line_count = self._vol_line_count
                    else:
                        with self.chain_path.open("rb") as f:
                            line_count = sum(1 for ln in f if ln.strip())
                        self._vol_line_count, self._vol_size = line_count, sz
                    if line_count >= self.volume_max_entries:
                        should_seal = True
            except OSError:
                should_seal = False

            if should_seal:
                raw_bytes = self.chain_path.read_bytes()
                vol_lines = [x for x in raw_bytes.split(b"\n") if x.strip()]
                if vol_lines:
                    vols = self._sealed_volume_paths()
                    # 卷號＝max(既有卷號)+1，絕不用 len(卷數)+1：卷號出現缺口（Phase C 預算回收、
                    # 整卷遺失後必然發生）時 len+1 會與既有卷號碰撞，os.replace 直接覆蓋已封印卷＝
                    # 資料毀損（round 891 審查 B1；tests/test_stepchain_sealing.py B1 測試為證）。
                    _nums = [n for n in (_volume_num(p.name) for p in vols) if n is not None]
                    next_vol_num = (max(_nums) if _nums else 0) + 1
                    sealed_name = f"chain-{next_vol_num:06d}.ndjson"
                    vol_entries = [LogEntry.from_json(json.loads(x)) for x in vol_lines]
                    first_e, last_e = vol_entries[0], vol_entries[-1]
                    sha_prefix = hashlib.sha256(raw_bytes).hexdigest()
                    seal_payload = {
                        "schema": TRACE_SCHEMA,
                        "sealed_file": sealed_name,
                        "sha256_prefix": sha_prefix,
                        "first_seq": first_e.seq,
                        "last_seq": last_e.seq,
                        "entry_count": len(vol_entries) + 1,
                        "last_entry_hash": last_e.hash(),
                        "sealed_at_ms": ts,
                    }
                    seal_e = book.append("volume_seal", seal_payload, ident, ts_ms=ts)
                    with self.chain_path.open("ab") as f:
                        f.write(canonical_bytes(seal_e.to_json()) + b"\n")
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(self.chain_path, self.dir / sealed_name)
                    self._vol_line_count = None    # 新卷開始：舊行數／舊大小不再適用
                    self._vol_size = None
                    # Phase B（L2 冷壓縮）：對剛封印的卷 best-effort gzip（fail-open：失敗⇒留明文卷、
                    # 原因記上鏈、不擋寫入）。sha256_prefix 是未壓縮流的哈希⇒gunzip 後照舊驗＝零語義變化。
                    # 存量不強遷：只壓新封印卷；既有明文卷照讀（C2 向後相容）。
                    book = Logbook([book.entries[0], seal_e])
                    if self.compact_on_seal:
                        compact_ok, compact_detail = compact_sealed_volume(self.dir / sealed_name)
                        if not compact_ok:
                            cov_e = book.append("coverage", {"schema": TRACE_SCHEMA, "volume_compress": sealed_name,
                                                             "ok": False, "reason": compact_detail}, ident, ts_ms=ts)
                            new.append(cov_e)

        if not book.entries:
            ws_str = str(self.workspace)
            if any(0xD800 <= ord(ch) <= 0xDFFF for ch in ws_str):
                ws_str = os.fsencode(ws_str).decode("utf-8", errors="backslashreplace")
            new.append(book.append("trace_genesis",
                                   {"schema": TRACE_SCHEMA, "workspace": ws_str,
                                    "signer": _keys.pub_hex(ident)}, ident, ts_ms=ts))
        if repaired:
            new.append(book.append("coverage", {"schema": TRACE_SCHEMA, **repaired}, ident,
                                   ts_ms=ts))
        e = book.append(etype, {"schema": TRACE_SCHEMA, **_fit(payload, self.blobs)}, ident,
                        ts_ms=ts)
        new.append(e)
        self.dir.mkdir(parents=True, exist_ok=True)
        written = 0
        with self.chain_path.open("ab") as f:
            for x in new:
                b = canonical_bytes(x.to_json()) + b"\n"
                f.write(b)
                written += len(b)
            f.flush()
            os.fsync(f.fileno())
        if self._vol_line_count is not None:
            self._vol_line_count += len(new)
            self._vol_size += written
        # 鏈頭另外記一份：鏈被從尾巴截短時 verify 看得出來（recorder#4；收件端帳本另有一份）
        atomic_write_text(self.dir / "head.json", json.dumps({"seq": e.seq, "hash": e.hash()}))
        return {"seq": e.seq, "hash": e.hash()}

    def _index_blob(self, idx: W.Index, st: dict[str, Any] | None = None) -> str:
        """存一個工作區狀態。大專案存成對「關鍵幀」（上一份完整索引）的差異：每一步都存一份
        完整索引，4 萬個檔的專案每個有寫檔的步驟要多 4.9 MB。差異檔用 sha256 指向關鍵幀，
        兩者都是內容定址 ⇒ 還原出來的狀態和存完整索引一樣被雜湊綁住。"""
        key = (st or {}).get("index_key")
        base = self._try_load(key) if key else None
        data = None
        if base is not None and len(base) >= DELTA_MIN_FILES:
            put = {p: e.to_json() for p, e in idx.items() if base.get(p) != e}
            gone = sorted(p for p in base if p not in idx)
            if not put and not gone:
                return str(key)                       # 和關鍵幀一樣：同一個狀態、同一個 sha256
            if len(put) + len(gone) <= max(64, len(base) // 10):
                data = json.dumps({"": {"base": key, "del": gone}, **dict(sorted(put.items()))},
                                  separators=(",", ":"), ensure_ascii=False).encode()
        full = data is None
        # 索引要落盤（fsync）：狀態檔與鏈會指向它，當機後留下空檔＝之後每一次掛鉤都讀不回來（審查 #6）
        sha = self.blobs.put_bytes(data if data is not None else W.dump(idx), durable=True)
        if full and st is not None:
            st["index_key"] = sha                     # 這一份是完整的：之後的差異對它算
        self._idx_cache[sha] = idx
        return sha

    def _try_load(self, sha: str) -> W.Index | None:
        try:
            return self.load_index(sha)
        except (OSError, ValueError):
            return None

    def load_index(self, sha: str) -> W.Index:
        """索引是內容定址、不可變的：同一個行程裡讀過就不再讀（`post` 會讀兩次同一份）。
        回傳的字典不可以改。差異檔（`""` 鍵帶著關鍵幀的 sha256）還原成完整狀態。"""
        idx = self._idx_cache.get(sha)
        if idx is None:
            raw = json.loads(self.blobs.get(sha))
            meta = raw.pop("", None)
            if isinstance(meta, dict):
                base = self.load_index(str(meta["base"]))
                gone = set(meta.get("del") or [])
                idx = {p: e for p, e in base.items() if p not in gone}
                idx.update({str(p): W.Entry.from_json(v) for p, v in raw.items()})
            else:
                idx = {str(p): W.Entry.from_json(v) for p, v in raw.items()}
            self._idx_cache[sha] = idx
        return idx

    def _scan(self, prev: W.Index | None,
              st: dict[str, Any] | None = None) -> W.Index | None:
        """掃一次；`None`＝這一次沒看（掃描關了、第一次看改到背景、超時）。"""
        if st is not None and st.get("scan_disabled"):
            return None
        deadline = time.monotonic() + self.scan_deadline_s \
            if (self.scan_deadline_s and st is not None) else None
        # `prev` 是這個紀錄器帶著同一個版本庫掃出來的 ⇒ 它的版本都在庫裡，不逐檔確認；
        # 若中間跑過 `vacant gc`（`compacted=True`），第一次重掃時確認並補齊。
        was_compacted = bool(st.pop("compacted", False)) if st is not None else False
        try:
            return W.scan(self.workspace, prev, skip=self.skip, blobs=self.blobs,
                          deadline=deadline, prev_stored=not was_compacted)
        except W.ScanTimeout as e:
            if st is None:
                raise
            if prev is None:
                self._defer_baseline(st, str(e))
            else:
                if was_compacted:
                    # 超時的是 `vacant gc` 之後的第一次重核對（重存大量版本），不是增量 diff 本身慢。
                    # 原因要寫出真正的起因（`compacted` 只有 gc 會設）：否則使用者會以為自己的
                    # repo 掃得慢，而真正的出路是 `vacant trace rescan`（無時限的完整重看）。
                    self._disable_scan(st,
                                       f"the first scan after `vacant gc` passed {self.scan_deadline_s:.0f}s")
                else:
                    self._disable_scan(st, f"an incremental scan passed {self.scan_deadline_s:.0f}s")
                self._maybe_auto_rescan(st)   # 照樣停用（誠實），但自動在背景試救回
            return None
        except ValueError as e:                      # 檔案數上限
            if st is None:
                raise
            self._disable_scan(st, str(e))
            return None

    def _observe(self, st: dict[str, Any]
                 ) -> tuple[W.Index | None, W.Index | None, str | None]:
        """`(上一次看到的, 現在, 現在的索引 sha)`。這一次沒看 ⇒ `現在＝None`、sha＝上一次的
        （掃描關掉之後連舊索引都不讀：大專案每一次掛鉤曾經因此多花半秒）。"""
        last = st.get("last_index")
        if st.get("scan_disabled"):
            return None, None, last
        if not last and st.get("baseline_pending"):
            # 背景還在看第一次：這段時間的掛鉤不再各自花掉整個時限去重掃（否則每一步多 8 秒）
            if time.time() - float(st["baseline_pending"]) < BASELINE_WAIT_S:
                st["unobserved_before_baseline"] = True
                return None, None, None
            self._disable_scan(st, f"the background first look did not finish in "
                                   f"{BASELINE_WAIT_S:.0f}s")
            return None, None, None
        try:
            prev = self.load_index(last) if last else None
        except (OSError, ValueError) as e:
            # 上一次看到的狀態讀不回來（版本庫被改過或壞了）：之後的差異都沒有根據。
            # 不可以讓每一次掛鉤都在這裡炸掉（審查 #6），也不可以假裝從頭看起——關掉、照實記下
            self._disable_scan(st, f"the last recorded view of the workspace is unreadable "
                                   f"({type(e).__name__})")
            return None, None, last
        idx = self._scan(prev, st)
        if idx is None:
            return prev, None, last
        return prev, idx, self._index_blob(idx, st)

    def _retain_versions(self, changes: list[W.Change]) -> None:
        """Store-on-change：改動被觀測的那一刻，存下改動檔案的 **after** 版本
        （從工作區讀回並逐位元組驗 sha 才落盤）——工作區是現況的唯一真相，
        版本庫是歷史。未改動的檔案從不存（掃描不拷貝）。第一次改動之前的
        before 版本在改動被觀測時已被覆蓋或刪除，無從補存——讀取端
        （`file_text`／`materialize`）回退「工作區＋驗 sha」，取不回來就誠實
        回 None／列進 missing（UNKNOWN），不崩、不假 PASS。這取代 round 72 的
        「保留 before 版本」——那是一個 repo 重存到 771MB 的根源（2026-10-28
        Axis 2）。外部（工作區外）內容由掃描展開符號連結時存（有界），不在此。
        best-effort：存檔失敗不阻擋記下這一步。"""
        for c in changes:
            if not c.after or ":" in c.after:
                continue
            p = self.workspace / c.path
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                if W._sha_file(p) != c.after:
                    continue
                self.blobs.put_bytes(p.read_bytes(), durable=True)
            except OSError:
                continue

    def _gap_retain(self, prev: W.Index | None, idx: W.Index | None) -> list[dict[str, Any]]:
        """缺口＝上次看到到現在之間的改動；同時把這些改動的 after 版本存入
        版本庫（store-on-change，見 `_retain_versions`）。"""
        if prev is None or idx is None:
            return []
        changes = W.diff(prev, idx)
        self._retain_versions(changes)
        return [c.to_json() for c in changes]

    def _gap_since(self, st: dict[str, Any], prev: W.Index | None, idx: W.Index | None,
                   idx_sha: str | None, observed_at: str) -> None:
        """上一次看到之後到現在的改動記成缺口，並把「上一次看到」往前推（同一批改動不再被算一次）。"""
        if prev is None or idx is None:
            return
        gap = self._gap_retain(prev, idx)
        if gap:
            self._append("unrecorded_change", {"changes": gap, "n": len(gap),
                                               "before_index": st["last_index"],
                                               "after_index": idx_sha,
                                               "observed_at": observed_at})
        st["last_index"] = idx_sha

    def _disable_scan(self, st: dict[str, Any], why: str) -> None:
        st["scan_disabled"] = why
        self._append("coverage", {"scan_disabled": why})

    def _defer_baseline(self, st: dict[str, Any], why: str) -> None:
        """第一次看就超過掛鉤的時限：在背景把整個工作區看一次（不拿鎖地掃，最後才進鎖寫入）。
        在它完成之前的步驟都記成「沒觀察到」。"""
        st["unobserved_before_baseline"] = True
        st["baseline_pending"] = time.time()
        self._append("coverage", {"baseline_deferred": why})
        import subprocess
        import sys
        try:
            subprocess.Popen([sys.executable, "-m", "vacant_network.trace.recorder", "baseline",
                              str(self.workspace)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            pass

    def _maybe_auto_rescan(self, st: dict[str, Any]) -> None:
        """增量掃描超時、觀察被停用之後：自動在背景試一次救回（`rescan`，無時限的重看）。

        和手動 `vacant trace rescan` 是同一份程式：救回成功 ⇒ 逐步觀察自動恢復；
        救不回／當機／工作區太大 ⇒ 維持停用——最壞情況就是這個機制存在之前的行為。
        記次數（每次＝背景完整讀一次工作區）；`AUTO_RESCAN_MAX` 用完就不再自動試，
        手動 `vacant trace rescan` 照舊可用。"""
        import subprocess
        import sys
        a = st.get("auto_rescan")
        if not (isinstance(a, dict) and isinstance(a.get("n"), int)):
            a = {"n": 0}
        if a["n"] >= AUTO_RESCAN_MAX:
            return
        a["n"] += 1
        a["ts"] = time.time()
        st["auto_rescan"] = a
        self._save(st)
        try:
            subprocess.Popen([sys.executable, "-m", "vacant_network.trace.recorder", "rescan",
                              str(self.workspace)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            pass

    def baseline(self, refresh: bool = False) -> dict[str, Any]:
        """把整個工作區看一次（沒有時限、不拿鎖地掃）。預設：已經有人看過了就不動。

        `refresh=True`（`vacant trace rescan`）：重新完整看一次——刷新
        `last_index`、清掉「掃描停用」（round 142+ store-on-change：不再重存所有版本，
        內容落盤改為 copy-on-change，讀端缺版本時回工作區驗 sha）。這是大專案在 `vacant gc` 之後增量掃描超時、被
        `_disable_scan` 永久關掉之後的救回出口。失敗時不破壞既有狀態：寧可照實說
        「救不回」，也不清空已觀測到的。"""
        t0 = time.monotonic()
        try:
            idx: W.Index | None = W.scan(self.workspace, None, skip=self.skip, blobs=self.blobs)
            too_big = None
        except ValueError as e:                      # 檔案數上限：背景也看不完
            idx, too_big = None, str(e)
        secs = time.monotonic() - t0
        with self._lock():
            st = self._state()
            if too_big is not None or idx is None:
                st.pop("baseline_pending", None)
                if refresh:
                    # 救不回就別破壞既有狀態（last_index 還在、blame 還能追舊版本）
                    self._save(st)
                    return {"rescanned": False, "error": too_big or "no index"}
                if not st.get("last_index") and not st.get("scan_disabled"):
                    self._disable_scan(st, too_big or "no index")
                self._save(st)
                return {"disabled": st.get("scan_disabled")}
            if (st.get("last_index") or st.get("scan_disabled")) and not refresh:
                st.pop("baseline_pending", None)
                self._save(st)
                return {"skipped": "already observed"}
            was_disabled = bool(st.get("scan_disabled"))
            after_unobserved = bool(st.get("unobserved_before_baseline"))
            sha = self._index_blob(idx, st)
            st["last_index"] = sha
            st.pop("baseline_pending", None)
            st.pop("compacted", None)                 # 這份剛完整重存過：下一步增量走快路徑
            if refresh:
                st.pop("scan_disabled", None)
                st.pop("auto_rescan", None)                  # 救回成功：自動救回的預算重置
                st.pop("unobserved_before_baseline", None)
                info = {"rescanned": True, "was_disabled": was_disabled,
                        "files": len(idx), "seconds": round(secs, 1), "index": sha,
                        "after_unobserved": after_unobserved}
                self._append("coverage", {"rescanned": info})
            else:
                info = {"files": len(idx), "seconds": round(secs, 1), "index": sha,
                        "after_unobserved": after_unobserved}
                self._append("coverage", {"baseline": info})
            self._save(st)
            return info

    def rescan(self) -> dict[str, Any]:
        """重新完整觀察一次：救回被永久關掉的逐步觀察（`vacant trace rescan`）。

        和背景的第一次觀察（`baseline`）不同：這裡的工作區**已經看過**（或看過之後被關），
        目的是重存所有版本、刷新索引、把「掃描停用」翻回去。成功回 `{rescanned: True, ...}`；
        工作區太大救不回時回 `{rescanned: False, error}`，且不破壞既有狀態。"""
        return self.baseline(refresh=True)

    def _ensure_session(self, st: dict[str, Any], actor: Actor) -> None:
        key = f"{actor.platform}:{actor.session}"
        if key not in st["sessions"]:
            st["sessions"][key] = {"first_seen": time.time(), "closed": False}
            self._append("session_seen", {"actor": actor.to_json()})
        if actor.model and not actor.agent:
            # 主 agent 自稱的模型（掛鉤不是每個事件都帶）：工作階段結束記結果時用同一格
            st["sessions"][key]["model"] = actor.model
        st["last_session"] = key

    def tag_do_run(self, actor: Actor, run: str) -> dict[str, Any] | None:
        """這個工作階段是 `vacant do` 的那一跑（`run`）開出來的：那一跑記的任務訊息（`session="do:<run>"`）
        只對這些工作階段算數（2026-09-25 審查 C4：`--in-place` 的任務訊息曾經對專案裡之後每一個無關的工作階段
        都算數）。每個工作階段只記一次（鏈上一筆 `session_seen`，帶 `do_run`）。"""
        key = f"{actor.platform}:{actor.session}"
        if run in ((self._state().get("do_runs") or {}).get(key) or []):
            return None                                # 常見的情形：不拿鎖
        with self._lock():
            st = self._state()
            runs = st.setdefault("do_runs", {})
            if run in (runs.get(key) or []):
                return None
            runs.setdefault(key, []).append(run)
            out = self._append("session_seen", {"actor": {"platform": actor.platform,
                                                          "session": actor.session},
                                                "do_run": run})
            self._save(st)
            return out

    def session_info(self, platform: str, session: str) -> dict[str, Any]:
        return dict(self._state()["sessions"].get(f"{platform}:{session}") or {})

    def last_platform(self) -> str | None:
        key = self._state().get("last_session")
        return str(key).split(":", 1)[0] if key else None

    # ── the two hook points ──────────────────────────────────────────
    def pre(self, step: str, actor: Actor, tool: str, tool_input: Any) -> dict[str, Any]:
        """工具呼叫之前。回傳這一步的暫存紀錄（測試與除錯用）。"""
        with self._lock():
            st = self._state()
            self._ensure_session(st, actor)
            self._finish_open(st, "stale", older_than=STALE_S)
            prev, idx, idx_sha = self._observe(st)
            gap = []
            blocking = [k for k, v in st["pending"].items() if _explains_own_writes(v)]
            if prev is not None and idx is not None and not blocking:
                # 上一次看到之後、而且這段時間沒有任何一步在進行 ⇒ 誰改的沒有紀錄。
                # 已經有界的孤兒步驟（同一個行動者後來又開始了下一步）不算「在進行」——否則它會
                # 一直擋住缺口，兩步之間的改動就此消失（審查 recorder#1）。平行的平台上這會把
                # 還在跑的那一步的寫入記成缺口：寧可「沒人解釋」，不可錯怪。
                gap = self._gap_retain(prev, idx)
            if gap:
                self._append("unrecorded_change", {"changes": gap, "n": len(gap),
                                                   "before_index": st["last_index"],
                                                   "after_index": idx_sha,
                                                   "observed_at": "pre_tool",
                                                   "next_actor": actor.to_json()})
            inp = json.dumps(tool_input, ensure_ascii=False, sort_keys=True, default=str)
            me = _ctx(actor.to_json())
            # 等子 agent 的那個父呼叫（Agent／Task／spawn／wait）不算「同時在寫」：它的寫入就是
            # 子 agent 的步驟，那些另外有紀錄（2026-09-24 審查 blame#8）
            busy = [k for k, v in st["pending"].items() if tool_kind(v.get("tool")) != "agent"]
            pend = {"step": step, "actor": actor.to_json(), "tool": tool,
                    "input_blob": self.blobs.put_bytes(inp.encode()),
                    "pre_index": idx_sha if idx is not None else None, "t0": time.time(),
                    "concurrent_with": sorted(busy)}
            for k, other in st["pending"].items():
                if k in busy and tool_kind(tool) != "agent":
                    other.setdefault("concurrent_with", []).append(step)
                if _ctx(other.get("actor") or {}) == me and not other.get("bound_index") \
                        and idx is not None:
                    # 同一個行動者開始了下一步：若它永遠等不到 post，它的寫入最多到這裡為止
                    other["bound_index"] = idx_sha
            st["pending"][step] = pend
            st["last_index"] = idx_sha
            if self.step_start_delay_s == 0.0:
                self._emit_step_start_locked(step, pend, delay_s=0.0)
            elif self.step_start_delay_s > 0.0:
                self._emit_overdue_locked(st, now=float(pend["t0"]), delay_s=self.step_start_delay_s)
            self._save(st)
        if self.step_start_delay_s > 0.0 and self.step_start_spawn_watcher:
            self._ensure_step_start_watcher()
        return pend

    def _emit_step_start_locked(self, step: str, pend: dict[str, Any], *,
                                delay_s: float) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "step": step,
            "actor": pend.get("actor") or {},
            "tool": pend.get("tool") or "?",
            "input_blob": pend.get("input_blob"),
            "started_ms": int(float(pend.get("t0", time.time())) * 1000),
            "observed_by": "agent_hook",
        }
        if delay_s > 0.0:
            payload["delay_s"] = round(delay_s, 3)
        ref = self._append("step_start", payload)
        pend["step_start_emitted"] = True
        return {**payload, **ref}

    def _emit_overdue_locked(self, st: dict[str, Any], *, now: float,
                             delay_s: float) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for s_id, p in sorted((st.get("pending") or {}).items()):
            if p.get("step_start_emitted"):
                continue
            if now - float(p.get("t0", now)) >= delay_s:
                out.append(self._emit_step_start_locked(s_id, p, delay_s=delay_s))
        return out

    def emit_overdue_step_starts(self, *, now: float | None = None,
                                 delay_s: float | None = None) -> list[dict[str, Any]]:
        """把所有仍在執行且超過門檻秒數的 pending 工具寫入簽章 `step_start` 事件。"""
        threshold = self.step_start_delay_s if delay_s is None else delay_s
        if threshold < 0.0:
            return []
        t_now = time.time() if now is None else now
        with self._lock():
            st = self._state()
            out = self._emit_overdue_locked(st, now=t_now, delay_s=threshold)
            if out:
                self._save(st)
            return out

    def _ensure_step_start_watcher(self) -> None:
        """若本專案尚無延遲 `step_start` 監看行程，背景喚起一支（空轉數秒自動退出）。"""
        import fcntl
        import subprocess
        import sys
        self.dir.mkdir(parents=True, exist_ok=True)
        lock_path = self.dir / "step_start_watch.lock"
        try:
            with open(lock_path, "a+") as f:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except OSError:
            return
        try:
            subprocess.Popen(
                [sys.executable, "-m", "vacant_network.trace.recorder",
                 "step_start_watch", str(self.workspace), str(self.step_start_delay_s)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            pass

    def _watch_step_starts(self, delay_s: float, *, poll_s: float = 0.5,
                           idle_exit_s: float = 5.0) -> int:
        import fcntl
        self.dir.mkdir(parents=True, exist_ok=True)
        lock_path = self.dir / "step_start_watch.lock"
        with open(lock_path, "a+") as f:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            idle_since: float | None = None
            while self.dir.is_dir():
                self.emit_overdue_step_starts(delay_s=delay_s)
                st = self._state()
                has_unemitted = any(
                    isinstance(p, dict) and not p.get("step_start_emitted")
                    for p in (st.get("pending") or {}).values()
                )
                if has_unemitted:
                    idle_since = None
                else:
                    if idle_since is None:
                        idle_since = time.monotonic()
                    elif time.monotonic() - idle_since >= idle_exit_s:
                        break
                time.sleep(poll_s)
        return 0

    def post(self, step: str, actor: Actor, tool: str, tool_input: Any, output: Any,
             *, error: str | None = None, reads: list[Read] | None = None) -> dict[str, Any]:
        """工具呼叫之後：這一步寫了什麼＝前後差異。沒有對應的 `pre` 也記（標 `pre_missing`，
        差異以上一次看到的工作區為準，可能混進兩步之間的改動）；連上一次都沒有的標
        `baseline_missing`，寫入記成空（不知道 ≠ 沒寫）。"""
        with self._lock():
            st = self._state()
            self._ensure_session(st, actor)
            pend = st["pending"].pop(step, None)
            prev, idx, idx_sha = self._observe(st)
            if pend and not pend.get("pre_index"):
                # 開始時沒看到（背景還在看第一眼），結束時看得到：上一次看到之後的改動可能是它寫的、
                # 也可能不是——記成缺口，不可以就此消失（否則下一個碰這個檔的人會背；審查 #1）
                self._gap_since(st, prev, idx, idx_sha, "post_tool_unobserved_start")
            base_sha = pend["pre_index"] if pend else st.get("last_index")
            # 從來沒看過這個工作區（第一個事件就是 post）⇒ 沒有「之前」可比，寫了什麼不知道；
            # 不可以把整個既有工作區算成這一步寫的。這一次沒看 ⇒ 也是不知道
            changes = W.diff(self.load_index(base_sha), idx) \
                if base_sha and idx is not None else []
            if changes:
                self._retain_versions(changes)
            delegated: list[str] = []
            if pend and tool_kind(tool) == "agent":
                # 子 agent 自己的步驟已經記下它們的寫入；父呼叫只留沒有任何子步驟解釋的那些
                covered = set(pend.get("covered") or [])
                delegated = sorted(c.path for c in changes if c.path in covered)
                changes = [c for c in changes if c.path not in covered]
            else:
                for other in st["pending"].values():
                    if tool_kind(other.get("tool")) == "agent":
                        other["covered"] = sorted(set(other.get("covered") or [])
                                                  | {c.path for c in changes})
            out_blob = None
            if output is not None:
                data = output if isinstance(output, bytes) else (
                    output if isinstance(output, str)
                    else json.dumps(output, ensure_ascii=False, default=str)).encode()
                out_blob = self.blobs.put_bytes(data[:MAX_OUTPUT_BLOB])
            inp = json.dumps(tool_input, ensure_ascii=False, sort_keys=True, default=str)
            st["n_steps"] = int(st.get("n_steps", 0)) + 1
            payload = {
                "step": step, "n": st["n_steps"], "actor": actor.to_json(), "tool": tool,
                "input_blob": pend["input_blob"] if pend else self.blobs.put_bytes(inp.encode()),
                "reads": [r.to_json() for r in (reads or [])],
                "writes": [c.to_json() for c in changes],
                "output_blob": out_blob, "error": (error or "")[:500] or None,
                "error_preview": (error_preview(output) if error else None),
                "pre_index": base_sha, "post_index": idx_sha if idx is not None else None,
                "concurrent_with": (pend or {}).get("concurrent_with") or [],
                "pre_missing": pend is None, "baseline_missing": base_sha is None,
                "observed_by": "agent_hook",       # 工具名／輸入／輸出；writes 是 vacant_scan
                "wall_ms": int((time.time() - pend["t0"]) * 1000) if pend else None}
            if delegated:
                payload["delegated"] = delegated
            if tool_kind(tool) == "agent":
                spawned_agents: list[str] = []
                for ag in (pend or {}).get("spawned_agents") or []:
                    if isinstance(ag, str) and ag and ag not in spawned_agents:
                        spawned_agents.append(ag)
                out_obj: Any = output
                if isinstance(out_obj, str) and out_obj.lstrip().startswith("{"):
                    try:
                        out_obj = json.loads(out_obj)
                    except ValueError:
                        out_obj = None
                if isinstance(out_obj, dict):
                    for ak in ("agentId", "agent_id"):
                        av = out_obj.get(ak)
                        if isinstance(av, str) and av and av not in spawned_agents:
                            spawned_agents.append(av)
                if len(spawned_agents) == 1:
                    payload["spawned_agent"] = spawned_agents[0]
                elif len(spawned_agents) > 1:
                    payload["spawned_agents"] = spawned_agents
            if idx is None or not base_sha:
                payload["writes_unknown"] = st.get("scan_disabled") or "the workspace was not " \
                    "observed around this step"
            ref = self._append("step", payload)
            st["last_index"] = idx_sha
            self._save(st)
            return {**payload, **ref}

    def denied(self, step: str, actor: Actor, tool: str, tool_input: Any,
               reason: str) -> dict[str, Any]:
        """Vacant 在工具執行前拒絕了這一步：記下「它試過」，不掃工作區（工具沒有執行）。
        拒絕要立刻回給 agent：鎖等不到 3 秒就不記了（掛鉤的逾時也是 30 秒；integration#8）。"""
        with self._lock(timeout=3.0):
            st = self._state()
            self._ensure_session(st, actor)
            inp = json.dumps(tool_input, ensure_ascii=False, sort_keys=True, default=str)
            st["n_steps"] = int(st.get("n_steps", 0)) + 1
            payload = {"step": step, "n": st["n_steps"], "actor": actor.to_json(), "tool": tool,
                       "input_blob": self.blobs.put_bytes(inp.encode()), "writes": [],
                       "denied": reason[:500], "observed_by": "agent_hook"}
            ref = self._append("step", payload)
            self._save(st)
            return {**payload, **ref}

    def _finish_open(self, st: dict[str, Any], why: str, *,
                     older_than: float | None = None,
                     session: str | None = None,
                     agent: str | None = None) -> list[dict[str, Any]]:
        """`pre` 之後一直沒等到 `post` 的步驟（Codex：apply_patch 失敗、長跑行程；工作階段被砍）。
        寫入以「它的 pre 到同一個行動者的下一步 pre」估（沒有下一步就到現在），標 `post_missing`
        ——追緝只能當候選，不能當定論。`session`＝只收那個工作階段的（另一個工作階段的 Stop 不可以
        收掉別人正在跑的步驟：2026-09-24 審查 recorder#7）。"""
        now = time.time()
        done = []
        for step in sorted(st["pending"]):
            pend = st["pending"][step]
            if older_than is not None and now - float(pend.get("t0", now)) < older_than:
                continue
            if session is not None and _session_key(pend.get("actor") or {}) != session:
                continue
            if agent is not None and str((pend.get("actor") or {}).get("agent") or "") != agent:
                continue
            done.append(step)
        if not done:
            return []
        prev, idx, idx_sha = self._observe(st)
        if any(not st["pending"][s].get("pre_index") for s in done):
            self._gap_since(st, prev, idx, idx_sha, "open_step_unobserved_start")
        out = []
        for step in done:
            pend = st["pending"].pop(step)
            st["n_steps"] = int(st.get("n_steps", 0)) + 1
            end_sha = pend.get("bound_index") or (idx_sha if idx is not None else None)
            changes = W.diff(self.load_index(pend["pre_index"]), self.load_index(end_sha)) \
                if pend.get("pre_index") and end_sha else []
            if changes:
                self._retain_versions(changes)
            payload = {"step": step, "n": st["n_steps"], "actor": pend["actor"],
                       "tool": pend["tool"], "input_blob": pend["input_blob"],
                       "writes": [c.to_json() for c in changes], "output_blob": None,
                       "error": None, "pre_index": pend["pre_index"], "post_index": end_sha,
                       "concurrent_with": sorted(
                           set(int(x) if str(x).isdigit() else x for x in (pend.get("concurrent_with") or []))
                           | {int(s) if str(s).isdigit() else s for s in done if s != step},
                           key=lambda x: (0, int(x)) if isinstance(x, int) else (1, str(x))
                       ),
                       "pre_missing": False, "post_missing": why,
                       "observed_by": "vacant_scan"}
            if not (pend.get("pre_index") and end_sha):
                payload["writes_unknown"] = "the workspace was not observed around this step"
            out.append({**payload, **self._append("step", payload)})
        if idx is not None and any(x["post_index"] == idx_sha for x in out):
            # 至少一步的寫入算到了「現在」：上次看到的狀態前進到現在（否則同一批改動會再被記成缺口）。
            # 全部都有界（同一個行動者後來又開始了下一步）⇒ 不前進：界之後沒人解釋的改動，
            # 下一次看的時候照樣是缺口（2026-09-24 審查 recorder#1 的驗證）
            st["last_index"] = idx_sha
        return out

    def checkpoint(self, observed_at: str = "check") -> str:
        """追緝之前再看一次工作區：上次看到之後、沒有任何步驟在進行時的改動記成缺口。
        回傳現在這個狀態的索引 sha256。"""
        with self._lock():
            st = self._state()
            prev, idx, idx_sha = self._observe(st)
            if prev is not None and idx is not None and \
                    not any(v.get("pre_index") for v in st["pending"].values()):
                gap = self._gap_retain(prev, idx)
                if gap:
                    self._append("unrecorded_change", {"changes": gap, "n": len(gap),
                                                       "before_index": st["last_index"],
                                                       "after_index": idx_sha,
                                                       "observed_at": observed_at})
            st["last_index"] = idx_sha
            self._save(st)
            return idx_sha or ""

    def prompt(self, text: str, *, session: str = "*", source: str = "user",
               tool_use_id: str | None = None, agent: str | None = None,
               spawned_by: str | None = None,
               sender: dict[str, Any] | None = None,
               recipient: dict[str, Any] | None = None) -> dict[str, Any]:
        """任務訊息（使用者的話、`vacant do` 送出的提示）：追緝判斷「這個值是不是任務自己給的」。
        內容只進本機版本庫，鏈上是 sha256。`session="*"`＝這個工作區裡的任何工作階段（舊病歷裡
        `vacant do` 的記法；追緝只對 `source="vacant do"` 認它）；`session="do:<run>"`＝`vacant do` 那一跑
        開出來的工作階段（`tag_do_run`）。掛鉤記的提示用不到這兩種鍵（`capture.reserved_session`）。
        `source`：`user`／`vacant do`＝任務給的；`subagent_result`＝平台把子 agent 的結果當成一則
        使用者訊息送回（Claude 的 `<task-notification>`）；`parent_agent`＝子 agent 收到的任務說明；
        `other_actor`＝別的行動者的話（隊友、別的工作階段、外面的事件）；`vacant_feedback`＝Vacant 自己的回饋
        （`vacant do` 接在重試提示後面的那一段也記成這個）。"""
        payload: dict[str, Any] = {"session": session, "source": source,
                                   "text_blob": self.blobs.put_bytes(text.encode())}
        if tool_use_id:
            payload["tool_use_id"] = tool_use_id
        if agent:
            payload["agent"] = agent                 # 這是哪一個子 agent 收到的任務說明
        if spawned_by:
            payload["spawned_by"] = spawned_by       # 叫它出來的那一步（父 agent 的工具呼叫）
        if sender:
            payload["sender"] = sender               # 寄件方（子 agent 回報、隊友訊息、父 agent 派工）
        if recipient:
            payload["recipient"] = recipient         # 收件方
        with self._lock():
            book = self._tail()
            last = book.entries[-1] if book.entries else None
            if last is not None and last.type == "prompt" and isinstance(last.payload, dict) \
                    and all(last.payload.get(k) == payload.get(k)
                            for k in ("session", "source", "text_blob", "agent")):
                # 同一則訊息被兩個入口各報一次、中間什麼都沒發生（pi：跑著的時候打的那一則先經過
                # `input`，run 剛好結束時又經過 `before_agent_start`；2026-09-25 真 pi 實測）：記一次
                return dict(last.payload)
            return self._append("prompt", payload)

    def subagent(self, actor: Actor, *, phase: str,
                 reason: str | None = None,
                 task: str | None = None,
                 report: str | None = None,
                 spawned_by: str | None = None,
                 parent_session_id: str | None = None,
                 parent_agent_id: str | None = None,
                 sources: dict[str, str] | None = None) -> dict[str, Any]:
        """子 agent 生命週期上鏈（start／stop），並同步更新 `state.json["subagents"]`。
        收到的任務文字與回報文字存進物件庫，鏈上只留 sha256 與位元組長度；拿不到的欄位留 None 並在
        `sources` 標明來源或 `unavailable`（不猜）。"""
        if not actor.agent or phase not in ("start", "stop"):
            return {}
        src_map: dict[str, str] = dict(sources or {})
        src_map.setdefault("agent_type", "hook_payload" if actor.agent_type else "unavailable")
        src_map.setdefault("reason", "hook_payload" if reason else "unavailable")
        src_map.setdefault("parent_session_id", "hook_payload" if parent_session_id else "unavailable")

        task_blob: str | None = None
        task_bytes: int | None = None
        if isinstance(task, str) and task:
            tb = task.encode("utf-8")[:MAX_OUTPUT_BLOB]
            task_blob = self.blobs.put_bytes(tb)
            task_bytes = len(tb)
            src_map.setdefault("task", "hook_payload")
        else:
            src_map.setdefault("task", "unavailable")

        report_blob: str | None = None
        report_bytes: int | None = None
        if isinstance(report, str) and report:
            rb = report.encode("utf-8")[:MAX_OUTPUT_BLOB]
            report_blob = self.blobs.put_bytes(rb)
            report_bytes = len(rb)
            src_map.setdefault("report", "hook_payload")
        else:
            src_map.setdefault("report", "unavailable")

        with self._lock():
            st = self._state()
            self._ensure_session(st, actor)
            subs = st.setdefault("subagents", {})
            links = st.setdefault("children", {})
            key = f"{actor.platform}:{actor.session}:{actor.agent}"
            root = f"{actor.platform}:{actor.session}"

            if spawned_by:
                src_map.setdefault("spawned_by", "hook_payload")
            else:
                prev_link = links.get(key) or {}
                if prev_link.get("spawned_by"):
                    spawned_by = str(prev_link["spawned_by"])
                    src_map.setdefault("spawned_by", str(prev_link.get("source") or "link_child"))
                elif phase == "start" and reason != "resumed" and actor.platform != "pi":
                    cands: list[str] = []
                    for step, pend in sorted((st.get("pending") or {}).items()):
                        a = pend.get("actor") or {}
                        if _session_key(a) != root:
                            continue
                        if str(a.get("agent") or "") == str(actor.agent):
                            continue
                        if parent_agent_id and str(a.get("agent") or "") != str(parent_agent_id):
                            continue
                        if tool_kind(pend.get("tool")) != "agent":
                            continue
                        if pend.get("spawned_agents"):
                            continue
                        cands.append(step)
                    if len(cands) == 1:
                        spawned_by = cands[0]
                        src_map["spawned_by"] = "single_pending_agent_call"
                    elif len(cands) > 1:
                        src_map["spawned_by"] = "ambiguous"
                    else:
                        src_map.setdefault("spawned_by", "unavailable")
                else:
                    src_map.setdefault("spawned_by", "unavailable")

            if spawned_by:
                links[key] = {"spawned_by": spawned_by, "agent_type": actor.agent_type,
                              "source": src_map.get("spawned_by")}
                pend_step = (st.get("pending") or {}).get(spawned_by)
                if isinstance(pend_step, dict):
                    sa = pend_step.setdefault("spawned_agents", [])
                    if actor.agent not in sa:
                        sa.append(actor.agent)

            subs[key] = {"running": (phase == "start"), "t": time.time(),
                         **({"spawned_by": spawned_by} if spawned_by else {})}
            payload: dict[str, Any] = {
                "phase": phase,
                "actor": actor.to_json(),
                "agent_id": actor.agent,
                "agent_type": actor.agent_type,
                "reason": (reason[:500] if reason else None),
                "task_blob": task_blob,
                "task_bytes": task_bytes,
                "report_blob": report_blob,
                "report_bytes": report_bytes,
                "spawned_by": spawned_by,
                "parent_session_id": parent_session_id,
                "parent_agent_id": parent_agent_id,
                "observed_by": "agent_hook",
                "sources": src_map,
            }
            ref = self._append("subagent", payload)
            self._save(st)
            return {**payload, **ref}

    def subagent_state(self, actor: Actor, *, running: bool) -> dict[str, Any]:
        """子 agent 開始／結束（Claude／Codex 的 SubagentStart／SubagentStop）。只記在狀態裡：
        用來判斷「主 agent 的回合結束時，還有沒有它叫出來的子 agent 在做事」。"""
        if not actor.agent:
            return {}
        with self._lock():
            st = self._state()
            subs = st.setdefault("subagents", {})
            key = f"{actor.platform}:{actor.session}:{actor.agent}"
            subs[key] = {"running": running, "t": time.time()}
            self._save(st)
            return dict(subs[key])

    def running_subagents(self, session_key: str, *, max_age: float = SUBAGENT_MAX_S
                          ) -> list[str]:
        """這個工作階段裡開始了、還沒結束的子 agent（超過 `max_age` 沒消息的當成已經結束：
        漏掉一個 SubagentStop 不可以讓驗收永遠不跑）。"""
        now = time.time()
        subs = self._state().get("subagents") or {}
        return sorted(k for k, v in subs.items()
                      if k.startswith(session_key + ":") and v.get("running")
                      and now - min(float(v.get("t", 0)), now) < max_age)

    def should_defer(self, session_key: str) -> bool:
        """主 agent 的回合結束要不要先不驗收：有子 agent 在做，而且**連續**延後還沒到上限。
        不設上限的話，每一回合都先叫一個背景子 agent 的主 agent 就永遠不被驗（2026-09-24 審查 defer#3）。
        真的驗了（沒子 agent、或到了上限）就把連續次數歸零。"""
        running = self.running_subagents(session_key)
        with self._lock():
            st = self._state()
            cnt = st.setdefault("deferrals", {})
            n = int(cnt.get(session_key, 0))
            defer = bool(running) and n < MAX_DEFERRALS
            cnt[session_key] = n + 1 if defer else 0
            #: 這一次延後是不是這一串連續延後的第一次（給人的提示一串只說一次）
            self.defer_streak_first = bool(defer and n == 0)
            self._save(st)
            return defer

    def link_child(self, actor: Actor, parent_agent: str | None,
                   task: str | None = None) -> dict[str, Any]:
        """另開行程的子 agent（pi）是哪一個工具呼叫叫出來的：拿它收到的任務文字去對父 agent
        **還在跑**的呼叫的輸入。對到恰好一個 ⇒ 那一步、以及它指定的代理人；對不到或對到好幾個 ⇒
        不猜（2026-09-24 子 agent 審查 #3、#4）。結果記在狀態裡，同一個子 agent 之後的事件沿用。"""
        with self._lock():
            st = self._state()
            links = st.setdefault("children", {})
            key = f"{actor.platform}:{actor.session}:{actor.agent}"
            if key in links or task is None:
                return dict(links.get(key) or {})
            root = f"{actor.platform}:{actor.session}"
            hits: list[tuple[str, str | None]] = []
            for step, pend in sorted(st["pending"].items()):
                a = pend.get("actor") or {}
                if _session_key(a) != root or str(a.get("agent") or "") != str(parent_agent or ""):
                    continue
                try:
                    inp = json.loads(self.blobs.get(pend["input_blob"]))
                except (OSError, ValueError):
                    continue
                ok, typ = _task_in(inp, task)
                if ok:
                    hits.append((step, typ))
            info: dict[str, Any] = {"spawned_by": None, "agent_type": None}
            if len(hits) == 1:
                info = {"spawned_by": hits[0][0], "agent_type": hits[0][1], "source": "link_child"}
                pend_step = (st.get("pending") or {}).get(hits[0][0])
                if isinstance(pend_step, dict) and actor.agent:
                    sa = pend_step.setdefault("spawned_agents", [])
                    if actor.agent not in sa:
                        sa.append(actor.agent)
            elif hits:
                info["candidates"] = [h[0] for h in hits]
            links[key] = info
            self._save(st)
            return dict(info)

    def append(self, etype: str, payload: dict[str, Any]) -> dict[str, Any]:
        """追緝結論、人的標記：同一條鏈、同一把鎖。"""
        with self._lock():
            return self._append(etype, payload)

    def settle(self, actor: Actor, why: str = "turn_end") -> list[dict[str, Any]]:
        """回合結束：**這個行動者**還開著的步驟不會再有 `post` 了（背景行程另計，誠實邊界 2）。
        只收它自己的：主 agent 的回合結束時，背景子 agent 可能正在一步的中間（審查 defer#4）。"""
        with self._lock():
            st = self._state()
            out = self._finish_open(st, why, session=f"{actor.platform}:{actor.session}",
                                    agent=actor.agent or "")
            self._save(st)
            return out

    def close(self, actor: Actor, reason: str | None = None) -> dict[str, Any]:
        """工作階段結束：最後再看一次，沒被任何一步解釋的改動記成缺口。"""
        with self._lock():
            st = self._state()
            key = f"{actor.platform}:{actor.session}"
            open_steps = sorted(k for k, v in st["pending"].items()
                                if _session_key(v.get("actor") or {}) == key)
            self._finish_open(st, "session_end", session=key)
            # 工作階段結束：它的子 agent 不會活得比它久（沒送 SubagentStop 的也一樣；審查 defer#1）
            for k in list((st.get("subagents") or {})):
                if k.startswith(key + ":"):
                    st["subagents"][k]["running"] = False
            (st.get("deferrals") or {}).pop(key, None)
            prev, idx, idx_sha = self._observe(st)
            gap = self._gap_retain(prev, idx) \
                if prev is not None and idx is not None and \
                not any(v.get("pre_index") for v in st["pending"].values()) else []
            if gap:
                self._append("unrecorded_change", {"changes": gap, "n": len(gap),
                                                   "before_index": st["last_index"],
                                                   "after_index": idx_sha,
                                                   "observed_at": "session_end"})
            st["sessions"].setdefault(key, {})["closed"] = True
            ref = self._append("session_closed", {"actor": actor.to_json(), "reason": reason,
                                                  "final_index": idx_sha,
                                                  "open_steps": open_steps})
            st["last_index"] = idx_sha
            self._save(st)
            return ref

    # ── reading back ─────────────────────────────────────────────────
    def _book(self) -> tuple[Logbook, int]:
        """整條鏈（跨所有已封印卷與活動卷）；尾巴那半行（寫到一半被砍）不算，回傳它的位元組數。"""
        vols = self._sealed_volume_paths()
        all_files = list(vols)
        if self.chain_path.is_file():
            all_files.append(self.chain_path)
        if not all_files:
            return Logbook(), 0

        entries: list[LogEntry] = []
        last_torn = 0
        for idx, p in enumerate(all_files):
            try:
                data = _volume_bytes(p) if p.is_file() else b""
            except (OSError, EOFError, zlib.error):
                # 讀不出的卷（損壞 .gz 等）在此跳過——權威裁定是 verify() 的逐卷封印檢查
                # （會報 BROKEN 族）；讀路徑（events 等）不因它崩潰。
                data = b""
            torn = 0
            if data and not data.endswith(b"\n"):
                cut = data.rfind(b"\n") + 1
                torn, data = len(data) - cut, data[:cut]
                if idx == len(all_files) - 1:
                    last_torn = torn
            for x in data.split(b"\n"):
                if x.strip():
                    try:
                        entries.append(LogEntry.from_json(json.loads(x)))
                    except Exception:
                        pass
        return Logbook(entries), last_torn

    def _read_head(self) -> dict[str, Any] | None:
        try:
            h = json.loads((self.dir / "head.json").read_text(encoding="utf-8"))
            return h if isinstance(h, dict) else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def _head_ahead(head: dict[str, Any] | None, last: LogEntry) -> bool:
        """head「對不上尾巴」：seq 較新、或同 seq 不同 hash；`seq` 畸形也算對不上
        （fail-closed：head.json 是完整性檢查的一部分，不能因讀不懂而跳過）。"""
        if not head:
            return False
        seq = head.get("seq")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
            return True
        return seq > last.seq or (seq == last.seq and head.get("hash") != last.hash())

    def _consistent_snapshot(self) -> tuple[Logbook, int, dict[str, Any] | None]:
        """鏈＋`head.json` 一次讀齊。寫入端整段持鎖「鏈→head」（`_append`），但這條讀路徑不持鎖：
        若「讀鏈」與「讀 head」之間剛好插進一筆，head 會「領先尾巴」——不是截短。重讀最多兩次
        確認：在寫的追加會在重讀後對上（2026-10-24 dogfood 在實專案抓到 `trace verify` 先 BROKEN
        再 OK）；真截短／換尾每次重讀都對不上 ⇒ 交給呼叫端報 BROKEN。"""
        book, torn = self._book()
        head = self._read_head()
        for _ in range(2):
            if not book.entries or not self._head_ahead(head, book.entries[-1]):
                break
            book, torn = self._book()
            head = self._read_head()
        return book, torn, head

    def events(self) -> list[dict[str, Any]]:
        vols = self._sealed_volume_paths()
        if not vols and not self.chain_path.is_file():
            return []
        return [{"seq": e.seq, "type": e.type, "ts_ms": e.ts_ms, "hash": e.hash(),
                 **(e.payload or {})} for e in self._book()[0].entries]

    def verify(self, trust: _keys.Trust | None = None,
               anchor: dict[str, Any] | None = None) -> tuple[bool, str]:
        """簽章鏈＋未簽章的 `head.json`＋（有給的話）**收件端簽過的帳本**裡的鏈頭錨點。
        支援多卷封印鏈（DECISION_20261103 Phase A）：驗每卷 seal 行、長度與前綴雜湊；
        缺失卷裁定 UNKNOWN（非 True、非崩潰）。"""
        from ..identity import PublicIdentity
        vols = self._sealed_volume_paths()
        if not vols and not self.chain_path.is_file():
            return False, "no trace"

        # 1) 分卷連續性與封印驗證
        for idx, vp in enumerate(vols, start=1):
            expected_name = f"chain-{idx:06d}.ndjson"
            if vp.name not in (expected_name, expected_name + ".gz"):
                return False, f"UNKNOWN: volume sequence broken (expected {expected_name}[.gz], got {vp.name}; missing volume)"
            try:
                raw = _volume_bytes(vp)
            except (OSError, EOFError, zlib.error) as e:
                # 損壞的 .gz 是**内容**失敗（BROKEN 族），不是缺卷（UNKNOWN）（C3／B-T2）
                # 注意：zlib.error 不是 OSError 的子類（round 893 實測：翻位元組觸發
                # “invalid distance”時它單獨上拋），必須顯式捕獲。
                return False, f"sealed volume {vp.name} is corrupted (unreadable: {type(e).__name__})"
            lines = [x for x in raw.split(b"\n") if x.strip()]
            if not lines:
                return False, f"sealed volume {vp.name} is empty"
            try:
                seal_obj = json.loads(lines[-1])
                seal_e = LogEntry.from_json(seal_obj)
            except Exception:
                return False, f"sealed volume {vp.name} tail is malformed"
            if seal_e.type != "volume_seal":
                return False, f"sealed volume {vp.name} does not end with volume_seal"
            pl = seal_e.payload or {}
            cut = raw.rfind(b"\n", 0, len(raw) - 1)
            prefix_bytes = raw[:cut + 1] if cut >= 0 else b""
            if hashlib.sha256(prefix_bytes).hexdigest() != pl.get("sha256_prefix"):
                return False, f"sealed volume {vp.name} sha256_prefix mismatch (tampered or truncated)"
            if pl.get("entry_count") != len(lines):
                return False, f"sealed volume {vp.name} entry_count mismatch"
            if len(lines) >= 2:
                try:
                    prev_obj = json.loads(lines[-2])
                    prev_e = LogEntry.from_json(prev_obj)
                    if pl.get("last_entry_hash") != prev_e.hash():
                        return False, f"sealed volume {vp.name} last_entry_hash mismatch"
                except Exception:
                    return False, f"sealed volume {vp.name} prior entry malformed"

        book, torn, head = self._consistent_snapshot()
        if not book.entries:
            return False, "trace chain is empty"
        if book.entries[0].type != "trace_genesis":
            return False, "UNKNOWN: initial volume missing (trace_genesis not found)"

        signer = (book.entries[0].payload or {}).get("signer")
        t = trust or _keys.Trust.load()
        name = t.name_of("verifier", str(signer))
        if name is None:
            return False, "trace signer is not on the accepted-signer list"
        if not book.verify_chain(PublicIdentity.from_hex(name, str(signer))):
            return False, "trace chain does not verify"
        last = book.entries[-1]
        if self._head_ahead(head, last):
            return False, (f"trace chain ends at entry {last.seq} but its recorded head is entry "
                           f"{head.get('seq')} (truncated or replaced — or a live session was still "
                           f"writing during the check; re-run `vacant trace verify`)")
        if anchor is not None:
            try:
                aseq = int(anchor.get("seq") or -1)
            except (TypeError, ValueError):
                aseq = -1
            if aseq < 1:
                return False, "the task ledger's trace head for this project is malformed"
            if aseq > last.seq:
                return False, (f"trace chain ends at entry {last.seq} but the task ledger anchored "
                               f"entry {aseq} (truncated or replaced)")
            at = next((x for x in book.entries if x.seq == aseq), None)
            if at is None or at.hash() != anchor.get("hash"):
                return False, (f"trace entry {aseq} does not match the hash the task ledger "
                               f"anchored (replaced)")
        if torn:
            return True, f"{len(book)} entries (+{torn} bytes of a torn last line, not counted)"
        return True, f"{len(book)} entries"

    def verify_objects(self, *, verify_hashes: bool = False) -> dict[str, Any]:
        """核對本專案簽章鏈引用的所有內容定址物件是否仍存在於物件庫（`retention.verify_trace_objects`）。"""
        from ..retention import verify_trace_objects
        return verify_trace_objects(project_dir=self.dir, objects_root=self.blobs.root,
                                    verify_hashes=verify_hashes)

    def verify_since(self, mark: dict[str, Any] | None, trust: _keys.Trust | None = None
                     ) -> tuple[bool, str, dict[str, Any] | None]:
        """零設定的回合結束用：只驗**上次驗過之後新增的那一段**＋接點（完整驗證仍是 `verify`／
        `vacant trace verify`）。`mark`＝上次驗過的最後一筆 `{"seq", "hash"}`；沒有、或對不上
        （那一筆不在了、雜湊變了）⇒ 整條驗。回 `(過了沒, 說明, 這次的記號)`。
        ⚠ 記號存在病歷旁邊、沒有簽章：它只省時間，不是證據——能改病歷的也能改記號，
        這一層防的是壞掉（寫到一半、磁碟、手動編輯），不是有心人（那一層是收件端的帳本錨點）。"""
        from ..identity import PublicIdentity
        vols = self._sealed_volume_paths()
        if not vols and not self.chain_path.is_file():
            return False, "no trace", None
        book, torn, head = self._consistent_snapshot()
        es = book.entries
        if not es:
            return False, "trace chain is empty", None
        last = es[-1]
        new_mark = {"seq": last.seq, "hash": last.hash()}
        i = -1
        if mark:
            try:
                i = int(mark.get("seq") or 0) - 1
            except (TypeError, ValueError):
                i = -1
            if not (0 <= i < len(es) and es[i].seq == i + 1 and es[i].hash() == mark.get("hash")):
                i = -1
        if i < 0:
            ok, why = self.verify(trust)
            return ok, why, (new_mark if ok else None)
        signer = (es[0].payload or {}).get("signer")
        t = trust or _keys.Trust.load()
        name = t.name_of("verifier", str(signer))
        if name is None:
            return False, "trace signer is not on the accepted-signer list", None
        who = PublicIdentity.from_hex(name, str(signer))
        stream, branch, prev = es[0].hash(), es[0].branch_id, es[i].hash()
        for k, e in enumerate(es[i + 1:], start=i + 2):
            if e.seq != k or e.prev_hash != prev or e.stream_id != stream or e.branch_id != branch:
                return False, f"trace chain breaks at entry {k}", None
            if not who.verify(_signed_bytes(e.stream_id, e.branch_id, e.seq, e.prev_hash, e.ts_ms,
                                            e.type, e.payload), bytes.fromhex(e.sig)):
                return False, f"trace entry {k} does not verify", None
            prev = e.hash()
        if self._head_ahead(head, last):
            return False, (f"trace chain ends at entry {last.seq} but its recorded head is entry "
                           f"{head.get('seq')} (truncated or replaced — or a live session was still "
                           f"writing during the check; re-run to confirm)"), None
        return True, f"{len(es) - i - 1} new entries since entry {i + 1}" + (
            f" (+{torn} bytes of a torn last line, not counted)" if torn else ""), new_mark

    def set_aside(self, why: str) -> str:
        """病歷驗不過：把舊的鏈與鏈頭**改名留著**（不刪、不改內容），下一筆從新的創世開始。
        回舊鏈的新檔名。零設定的回合結束用——沒有收件端帳本可記 `trace_broken`，
        不能讓一條壞掉的鏈讓這個專案從此每一次都查不了。
        支援多卷封印鏈（DECISION_20261103 Phase A/B）：包含所有封印卷一併改名留存。
        注意：不用 `_sealed_volume_paths`（它同號明文＋.gz 去重取明文）——`compact_sealed_volume`
        的半殘態（os.replace 後、刪原檔前失敗/中斷）會留下同號明文＋`.gz` 共存；set_aside 必須
        **全數**搬走（不刪、不改內容），否則殘留 `.gz` 會讓新創世鏈永久 BROKEN。"""
        with self._lock():
            if not self.dir.is_dir():
                vols: list[pathlib.Path] = []
            else:
                vols = sorted(
                    p for p in self.dir.iterdir()
                    if p.is_file() and _volume_num(p.name) is not None
                )
            if not self.chain_path.is_file() and not vols:
                return ""
            stamp = int(time.time() * 1000)
            names: list[str] = []
            for vp in vols:
                target_name = f"chain.set-aside.{stamp}.{vp.name}"
                os.replace(vp, self.dir / target_name)
                names.append(target_name)
            name = ""
            if self.chain_path.is_file():
                name = f"chain.set-aside.{stamp}.ndjson"
                os.replace(self.chain_path, self.dir / name)
                names.append(name)
            head = self.dir / "head.json"
            if head.is_file():
                os.replace(head, self.dir / f"head.set-aside.{stamp}.json")
            self._vol_line_count = None
            self._vol_size = None
            atomic_write_text(self.dir / f"chain.set-aside.{stamp}.why.txt", str(why)[:2000] + "\n")
        return name or (names[0] if names else "")


def main(argv: list[str] | None = None) -> int:
    """`python -m vacant_network.trace.recorder {baseline|rescan|step_start_watch} <工作區>`：背景作業。

    `baseline`＝第一次完整觀察（看過了就不動）；`rescan`＝重新完整觀察——救回被超時
    停用的專案，與手動 `vacant trace rescan` 同一份程式；`step_start_watch`＝背景補寫超過
    門檻秒數仍在跑的 `step_start` 簽章事件。"""
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) in (2, 3) and args[0] == "step_start_watch":
        rec = Recorder(args[1])
        delay = float(args[2]) if len(args) == 3 else rec.step_start_delay_s
        return rec._watch_step_starts(delay)
    if len(args) != 2 or args[0] not in ("baseline", "rescan"):
        print("usage: python -m vacant_network.trace.recorder {baseline|rescan|step_start_watch} <workspace>",
              file=sys.stderr)
        return 2
    rec = Recorder(args[1])
    print(json.dumps(rec.baseline() if args[0] == "baseline" else rec.rescan()))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

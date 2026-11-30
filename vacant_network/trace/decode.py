"""病歷解碼器：把一個專案已經在寫的紀錄解成「人看得懂、查得回原行」的兩層（純函式、只讀）。

設計：`docs/research/RECORD_DECODER_DESIGN_20261130.md` B1（事件 schema）、B5（遮罩與不做的事）、
B6（回合摘要）；市場定位：`docs/research/AGENT_RECORDING_LANDSCAPE_20261130.md`。

承重的地方：
- **只讀**。不開 `Recorder` 的任何寫入路徑、不碰 `state.json` 的鎖、不建目錄；`$VACANT_HOME`
  逐位元不變（`tests/test_trace_decode.py`）。
- **每一列都查得回原行**：`src`＝卷檔名、行號、seq、該行位元組的 sha256、該筆的鏈雜湊。
  每一筆原始事件要嘛有一列，要嘛被明示「收起」並計數（`counts.raw == rows + collapsed`）。
- **驗鏈自己做一次、標出第一個壞掉的位置**（卷檔、行號、seq、原因）；不改 logbook 的 canonical 欄位
  與簽章格式，只呼叫它。之後的列標 `after_break`。
- **對不到的不猜**：回合、子 agent 的父子、步驟和驗收的關聯，紀錄裡沒有就寫「來源不明」。
- 未簽的來源（`state.json`、`events.jsonl`、`perf.jsonl`）標「未簽、即時狀態」；模型自己說的欄位
  （模型 id、逐字稿裡的 `models_claimed`、`model_usage`）標「agent 自報」。
- 遮罩只在呈現層：常見憑證樣式與家目錄在**輸出前**就換掉，原始檔不動。
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import zlib
from typing import Any, Iterable

from ..identity import PublicIdentity
from ..logbook import EMPTY_PREV_HASH, GENESIS_STREAM_ID, LogEntry, Logbook, _signed_bytes
from .tools import tool_kind

SCHEMA = "vacant-decoded/1"
UNSIGNED = "未簽、即時狀態"
SELF_REPORTED = "agent 自報"
UNKNOWN = "來源不明"
#: `docs/AUDIT_RECORD_V1.md`「Same-user key limit」原文（不弱化、不改寫）
SAME_USER_KEY_LIMIT = (
    "Same-user key limit (structural in 0.9.2): The signing key is a file readable by any "
    "process running as the user, including the agent. Signed receipts protect against "
    "tampering after the fact (change one record and every later hash stops matching); they "
    "do NOT protect against forgery by a process running as the same user, because it "
    "can read the key — and that includes the agent itself.")

#: 動作類別（代碼 → 介面文字）
ACTIONS = {
    "request": "使用者要求", "read": "讀檔", "edit": "改檔", "shell": "跑指令",
    "ask_user": "問使用者", "subagent": "子 agent 派工或回報", "check": "驗收",
    "deliver": "交件", "gap": "缺口", "other": "其他",
}
RESULTS = {"ok": "成功", "fail": "失敗", "blocked": "被擋", "unknown": "結果不明", "none": "—"}
#: 預設收起的維護事件（仍有一列、仍查得回原行，只是 `collapsed=True` 並計數）
COLLAPSED_TYPES = frozenset({
    "trace_genesis", "session_seen", "volume_seal", "volume_reclaimed", "objects_evicted",
    "coverage", "restart_receipt", "source_snapshot", "checkpoint_restore", "model_usage",
})
_ASK_TOOLS = frozenset({"askuserquestion", "question", "ask_user", "askuser", "request_user_input"})
_USER_SOURCES = frozenset({"user", "vacant do"})
BLOB_PREVIEW = 4096
PROMPT_PREVIEW = 120

# ---------------------------------------------------------------- 遮罩（B5）

_MASKS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
                re.S), "[已遮罩：私鑰]"),
    (re.compile(r"(?i)\b(authorization|proxy-authorization)\s*:\s*[^\r\n\"']+"), r"\1: [已遮罩]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [已遮罩]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"), "sk-[已遮罩]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{8,}"), "gh_[已遮罩]"),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{12,}"), "AKIA[已遮罩]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{8,}"), "xox-[已遮罩]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"), "AIza[已遮罩]"),
    (re.compile(r"(?i)\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD))\s*=\s*"
                r"(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"']{4,})"), r"\1=[已遮罩]"),
    (re.compile(r"(?i)(\\?[\"'][A-Za-z0-9_-]*(?:password|passwd|secret|token|api_?key|apikey|credential)"
                r"[A-Za-z0-9_-]*\\?[\"']\s*:\s*)(\\?[\"'])(?:\\.|[^\"'\\\n])*\2"), r"\1\2[已遮罩]\2"),
    (re.compile(r"(?i)(--?(?:password|passwd|token|api-key|secret)(?:=|\s+))(?:\"[^\"\n]*\"|'[^'\n]*'|\S+)"),
     r"\1[已遮罩]"),
]
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_HOME_RE = re.compile(r"(?<![\w.-])(?:/home|/Users)/[^/\s\"']+|[A-Za-z]:\\\\?Users\\\\?[^\\\s\"']+")


def mask(text: str) -> str:
    """呈現層遮罩：常見憑證樣式、家目錄（換成 `~`）。原始紀錄不動。"""
    if not text:
        return text
    for rx, rep in _MASKS:
        text = rx.sub(rep, text)
    home = os.path.expanduser("~")
    if home and home not in ("/", "~") and len(home) > 1:
        text = text.replace(home, "~")
    return _HOME_RE.sub("~", text)


def _mask_obj(o: Any) -> Any:
    if isinstance(o, str):
        return mask(o)
    if isinstance(o, list):
        return [_mask_obj(x) for x in o]
    if isinstance(o, dict):
        return {k: _mask_obj(v) for k, v in o.items()}
    return o


# ---------------------------------------------------------------- 讀卷（只讀）

def _volume_num(name: str) -> int | None:
    if not name.startswith("chain-"):
        return None
    for suffix in (".ndjson.gz", ".ndjson"):
        if name.endswith(suffix):
            stem = name[len("chain-"):-len(suffix)]
            return int(stem) if stem.isdigit() else None
    return None


def volume_paths(project_dir: pathlib.Path) -> list[pathlib.Path]:
    """封印卷（按卷號；明文與 `.gz` 並存取明文，同 `Recorder._sealed_volume_paths`）＋活動卷。"""
    project_dir = pathlib.Path(project_dir)
    if not project_dir.is_dir():
        return []
    best: dict[int, pathlib.Path] = {}
    for p in project_dir.iterdir():
        num = _volume_num(p.name)
        if num is None or not p.is_file():
            continue
        if num not in best or (best[num].name.endswith(".gz") and not p.name.endswith(".gz")):
            best[num] = p
    out = [best[k] for k in sorted(best)]
    active = project_dir / "chain.ndjson"
    if active.is_file():
        out.append(active)
    return out


def read_volume(p: pathlib.Path) -> bytes:
    data = p.read_bytes()
    if p.name.endswith(".gz"):
        return zlib.decompress(data, 16 + zlib.MAX_WBITS)
    return data


class RawLine:
    """一行原始紀錄：在哪個卷檔第幾行、原始位元組的 sha256、解析出的筆（壞行＝None）。"""
    __slots__ = ("file", "line", "sha256", "obj", "entry", "error", "raw")

    def __init__(self, file: str, line: int, raw: bytes):
        self.file, self.line, self.raw = file, line, raw
        self.sha256 = hashlib.sha256(raw).hexdigest()
        self.obj: dict[str, Any] | None = None
        self.entry: LogEntry | None = None
        self.error: str | None = None
        try:
            obj = json.loads(raw)
            self.obj = obj
            self.entry = LogEntry.from_json(obj)
        except Exception as e:  # noqa: BLE001 — 壞行照樣有一列，原因寫出來
            self.error = f"malformed line ({type(e).__name__})"


def split_lines(file: str, data: bytes, start_line: int = 1) -> tuple[list[RawLine], int]:
    """只吃完整行；回傳（行、尾巴半行的位元組數）。空白行不算一筆（同 `Recorder._book`）。"""
    cut = data.rfind(b"\n") + 1
    torn = len(data) - cut
    out: list[RawLine] = []
    for i, x in enumerate(data[:cut].split(b"\n")[:-1]):
        if x.strip():
            out.append(RawLine(file, start_line + i, x))
    return out, torn


def check_sealed_volume(name: str, raw: bytes) -> str | None:
    """封印卷自己的完整性（同 `Recorder.verify` 的逐卷檢查）；對 ⇒ None。"""
    lines = [x for x in raw.split(b"\n") if x.strip()]
    if not lines:
        return f"sealed volume {name} is empty"
    try:
        seal = LogEntry.from_json(json.loads(lines[-1]))
    except Exception:
        return f"sealed volume {name} tail is malformed"
    if seal.type != "volume_seal":
        return f"sealed volume {name} does not end with volume_seal"
    pl = seal.payload or {}
    cut = raw.rfind(b"\n", 0, len(raw) - 1)
    if hashlib.sha256(raw[:cut + 1] if cut >= 0 else b"").hexdigest() != pl.get("sha256_prefix"):
        return f"sealed volume {name} sha256_prefix mismatch (tampered or truncated)"
    if pl.get("entry_count") != len(lines):
        return f"sealed volume {name} entry_count mismatch"
    if len(lines) >= 2:
        try:
            if pl.get("last_entry_hash") != LogEntry.from_json(json.loads(lines[-2])).hash():
                return f"sealed volume {name} last_entry_hash mismatch"
        except Exception:
            return f"sealed volume {name} prior entry malformed"
    return None


class ChainVerifier:
    """逐筆驗鏈（可增量：`vacant watch` 每吃到一行就餵一次）。判準同 `Logbook.verify_chain`：
    seq 連續、prev_hash 串對、stream／branch 一致、每筆簽章用創世筆記下的簽章者公鑰驗。
    第一個壞掉的位置記在 `first_bad`，之後不再往下驗（後面的列一律 `after_break`）。"""

    def __init__(self) -> None:
        self.n = 0
        self.expected_seq = 1
        self.prev_hash = EMPTY_PREV_HASH
        self.stream: str | None = None
        self.branch: str | None = None
        self.signer: str | None = None
        self._pub: PublicIdentity | None = None
        self.last: LogEntry | None = None
        self.first_bad: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return self.first_bad is None

    def _bad(self, ln: RawLine, why: str) -> bool:
        self.first_bad = {"file": ln.file, "line": ln.line,
                          "seq": ln.entry.seq if ln.entry else None, "reason": why}
        return False

    def feed(self, ln: RawLine) -> bool:
        if self.first_bad is not None:
            return False
        e = ln.entry
        if e is None:
            return self._bad(ln, ln.error or "malformed line")
        if e.seq != self.expected_seq:
            return self._bad(ln, f"seq gap (expected {self.expected_seq}, got {e.seq})")
        if e.prev_hash != self.prev_hash:
            return self._bad(ln, "prev_hash mismatch (an earlier line was changed or removed)")
        if e.seq == 1:
            if e.stream_id != GENESIS_STREAM_ID or e.type != "trace_genesis":
                return self._bad(ln, "first entry is not trace_genesis")
            self.signer = str((e.payload or {}).get("signer") or "")
            try:
                self._pub = PublicIdentity.from_hex("trace-signer", self.signer)
            except Exception:
                return self._bad(ln, "genesis signer is not a valid public key")
            self.stream, self.branch = e.hash(), e.branch_id
        elif e.stream_id != self.stream or e.branch_id != self.branch:
            return self._bad(ln, "stream_id/branch_id mismatch")
        assert self._pub is not None
        try:
            good = self._pub.verify(_signed_bytes(e.stream_id, e.branch_id, e.seq, e.prev_hash,
                                                  e.ts_ms, e.type, e.payload), bytes.fromhex(e.sig))
        except (ValueError, TypeError):
            good = False
        if not good:
            return self._bad(ln, "signature does not verify (line content changed)")
        self.prev_hash = e.hash()
        self.expected_seq += 1
        self.n += 1
        self.last = e
        return True

    def mark(self) -> dict[str, Any]:
        return {"seq": self.last.seq if self.last else 0,
                "hash": self.last.hash() if self.last else None}


def read_chain(project_dir: pathlib.Path) -> tuple[list[RawLine], dict[str, Any]]:
    """整條鏈的原始行（跨封印卷與活動卷）＋讀取資訊（卷清單、各封印卷檢查、尾巴半行）。"""
    lines: list[RawLine] = []
    info: dict[str, Any] = {"volumes": [], "volume_errors": [], "torn_bytes": 0}
    paths = volume_paths(project_dir)
    for i, p in enumerate(paths):
        try:
            data = read_volume(p)
        except (OSError, EOFError, zlib.error) as e:
            info["volume_errors"].append({"file": p.name, "reason":
                                          f"volume {p.name} unreadable ({type(e).__name__})"})
            continue
        if p.name != "chain.ndjson":
            why = check_sealed_volume(p.name, data)
            if why:
                info["volume_errors"].append({"file": p.name, "reason": why})
        got, torn = split_lines(p.name, data)
        if torn and i == len(paths) - 1:
            info["torn_bytes"] = torn
        info["volumes"].append({"file": p.name, "entries": len(got), "bytes": len(data)})
        lines.extend(got)
    return lines, info


def _read_json(p: pathlib.Path) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def verify_lines(lines: Iterable[RawLine], info: dict[str, Any] | None = None,
                 project_dir: pathlib.Path | None = None,
                 trust: Any = None, *, head: Any = None,
                 verifier: ChainVerifier | None = None) -> tuple[dict[str, Any], ChainVerifier]:
    """驗鏈並寫出人看得懂的結論；`trust`（`intake.keys.Trust`）給了才判斷簽章者在不在清單上。
    `head`：先讀好的 head.json（即時模式要在讀鏈**之前**讀，免得寫入中的新鏈頭被當成截短）。
    `verifier`：已經餵過的驗證器（增量模式），給了就不重驗 `lines`。"""
    v = verifier or ChainVerifier()
    if verifier is None:
        for ln in lines:
            if not v.feed(ln):
                break
    info_d: dict[str, Any] = info or {}
    out: dict[str, Any] = {"ok": v.ok, "entries_verified": v.n, "first_bad": v.first_bad,
                           "signer": v.signer, "signer_listed": None, "notes": []}
    for ve in info_d.get("volume_errors") or []:
        out["ok"] = False
        out["notes"].append(ve["reason"])
        if out["first_bad"] is None:
            out["first_bad"] = {"file": ve["file"], "line": None, "seq": None, "reason": ve["reason"]}
    if info_d.get("torn_bytes"):
        out["notes"].append(f"active volume ends with a partial line ({info_d['torn_bytes']} bytes, not counted)")
    if (project_dir is not None or head is not None) and v.last is not None and v.ok:
        if head is None and project_dir is not None:
            head = _read_json(pathlib.Path(project_dir) / "head.json")
        if isinstance(head, dict):
            seq = head.get("seq")
            if (not isinstance(seq, int) or isinstance(seq, bool) or seq > v.last.seq
                    or (seq == v.last.seq and head.get("hash") != v.last.hash())):
                out["ok"] = False
                out["first_bad"] = {"file": "head.json", "line": None, "seq": seq,
                                    "reason": "chain tail is behind head.json (truncated)"}
    if trust is not None and v.signer:
        out["signer_listed"] = trust.name_of("verifier", v.signer) is not None
        if not out["signer_listed"]:
            out["notes"].append("trace signer is not on the accepted-signer list")
    if not v.n and not v.first_bad:
        out["ok"] = False
        out["notes"].append("trace chain is empty")
    out["summary"] = _verify_summary(out)
    return out, v


def _verify_summary(vr: dict[str, Any]) -> str:
    if vr["ok"]:
        s = f"鏈驗證通過（{vr['entries_verified']} 筆，簽章與雜湊都對得上）"
        if vr.get("signer_listed") is False:
            s += "；簽章者不在收件端清單上"
        return s
    fb = vr.get("first_bad") or {}
    if not fb:
        return "鏈驗證失敗：" + "; ".join(vr.get("notes") or ["trace chain is empty"])
    where = fb.get("file") or "?"
    if fb.get("line"):
        where += f" 第 {fb['line']} 行"
    if fb.get("seq") is not None:
        where += f"（seq {fb['seq']}）"
    return f"鏈驗證失敗：{where}——{fb.get('reason')}"


# ---------------------------------------------------------------- 物件庫（只讀）

class Blobs:
    """`objects/<前兩碼>/<sha256>` 唯讀讀取；不在就回 None（被回收、或根本沒有物件庫）。"""

    def __init__(self, root: pathlib.Path | None):
        self.root = pathlib.Path(root) if root else None
        self._cache: dict[str, bytes | None] = {}

    def get(self, sha: Any) -> bytes | None:
        if not self.root or not isinstance(sha, str) or not _SHA256_RE.fullmatch(sha):
            return None                      # 只收 64 位小寫 hex：鏈上的參照不能變成任意路徑
        if sha not in self._cache:
            try:
                self._cache[sha] = (self.root / sha[:2] / sha).read_bytes()
            except OSError:
                self._cache[sha] = None
        return self._cache[sha]

    def text(self, sha: Any, limit: int = BLOB_PREVIEW) -> str | None:
        b = self.get(sha)
        if b is None:
            return None
        t = b[:limit].decode("utf-8", errors="replace")
        if len(b) > limit:
            t += f"\n…（另有 {len(b) - limit} 位元組未顯示）"
        return mask(t)

    def json(self, sha: Any) -> Any:
        b = self.get(sha)
        if b is None:
            return None
        try:
            return json.loads(b)
        except ValueError:
            return None


# ---------------------------------------------------------------- 事件流

def _session_key(actor: Any) -> str | None:
    a = actor if isinstance(actor, dict) else {}
    if not a.get("platform") or not a.get("session"):
        return None
    return f"{a['platform']}:{a['session']}"


def _who(actor: Any) -> dict[str, Any]:
    a = actor if isinstance(actor, dict) else {}
    who: dict[str, Any] = {"platform": a.get("platform"), "session": a.get("session"),
                           "agent": a.get("agent"), "agent_type": a.get("agent_type"),
                           "role": "child" if a.get("agent") else "main"}
    if a.get("model"):
        who["model"] = a.get("model")
        who["model_label"] = SELF_REPORTED
    return who


def _first(d: Any, *keys: str) -> Any:
    if not isinstance(d, dict):
        return None
    for k in keys:
        v = d.get(k)
        if v:
            return v
    return None


def _short(s: Any, n: int = 100) -> str:
    t = " ".join(str(s).split())
    return t if len(t) <= n else t[: n - 1] + "…"


def _paths(items: Any) -> list[str]:
    out: list[str] = []
    for x in items or []:
        p = x.get("path") if isinstance(x, dict) else x
        if isinstance(p, str) and p and p not in out:
            out.append(p)
    return out


def _rel(p: str, ws: str | None) -> str:
    """工作區底下的絕對路徑 → 相對路徑（呈現用）。"""
    if ws and isinstance(p, str) and p.startswith(ws.rstrip("/") + "/"):
        return p[len(ws.rstrip("/")) + 1:]
    return p


def _step_row(pl: dict[str, Any], blobs: Blobs, ws: str | None = None) -> dict[str, Any]:
    tool = str(pl.get("tool") or "")
    kind = tool_kind(tool)
    inp = blobs.json(pl.get("input_blob"))
    action = {"read": "read", "search": "read", "write": "edit", "shell": "shell",
              "agent": "subagent"}.get(kind, "other")
    if tool.lower() in _ASK_TOOLS:
        action = "ask_user"
    writes = _paths(pl.get("writes"))
    reads = _paths(pl.get("reads"))
    target = _first(inp, "file_path", "filePath", "path", "filename", "notebook_path")
    obj: list[str] = []
    pattern = False
    if action == "shell":
        cmd = _first(inp, "command", "cmd", "script")
        if isinstance(cmd, list):
            cmd = " ".join(map(str, cmd))
        obj = [_short(mask(str(cmd)))] if cmd else ["（指令原文不在物件庫）" if pl.get("input_blob") else UNKNOWN]
    elif action == "subagent":
        d = _first(inp, "description", "subagent_type", "agent", "prompt", "task", "message")
        obj = [_short(mask(str(d)), 80)] if d else [UNKNOWN]
    elif kind == "fetch":
        u = _first(inp, "url", "uri", "query")
        obj = [_short(mask(str(u)), 120)] if u else [UNKNOWN]
    else:
        if isinstance(target, str):
            obj.append(mask(_rel(target, ws)))
        if kind == "search" and not obj:
            q = _first(inp, "pattern", "query", "glob")
            if q:
                obj.append(_short(mask(str(q)), 80))
                pattern = True
    for p in writes:
        if mask(_rel(p, ws)) not in obj:
            obj.append(mask(_rel(p, ws)))
    if pl.get("denied"):
        result = "blocked"
    elif pl.get("error"):
        result = "fail"
    elif pl.get("post_missing"):
        result = "unknown"                   # 沒看到工具結束：結果不知道，不寫成功
    else:
        result = "ok"
    flags = [f for f in ("pre_missing", "post_missing", "baseline_missing", "writes_unknown")
             if pl.get(f)]
    row: dict[str, Any] = {
        "action": action, "tool": tool, "object": obj, "result": result,
        "dur_ms": pl.get("wall_ms"), "step": pl.get("step"), "reads": [mask(_rel(p, ws)) for p in reads],
        "writes": [mask(_rel(p, ws)) for p in writes], "flags": flags,
        "observed_by": pl.get("observed_by"),
    }
    if pattern:
        row["object_is_pattern"] = True
    if pl.get("error_preview") or (isinstance(pl.get("error"), str) and pl.get("error")):
        row["error"] = _short(mask(str(pl.get("error_preview") or pl.get("error"))), 200)
    if pl.get("delegated"):
        row["delegated"] = True
    if pl.get("spawned_agent"):
        row["spawned_agent"] = str(pl["spawned_agent"])
    if pl.get("spawned_agents"):
        row["spawned_agents"] = [str(x) for x in pl["spawned_agents"]]
    return row


def _step_start_row(pl: dict[str, Any], blobs: Blobs, ws: str | None = None) -> dict[str, Any]:
    tool = str(pl.get("tool") or "")
    kind = tool_kind(tool)
    inp = blobs.json(pl.get("input_blob"))
    action = {"read": "read", "search": "read", "write": "edit", "shell": "shell",
              "agent": "subagent"}.get(kind, "other")
    if tool.lower() in _ASK_TOOLS:
        action = "ask_user"
    obj: list[str] = []
    if action == "shell":
        cmd = _first(inp, "command", "cmd", "script")
        if isinstance(cmd, list):
            cmd = " ".join(map(str, cmd))
        obj = [_short(mask(str(cmd)))] if cmd else [UNKNOWN]
    elif action == "subagent":
        d = _first(inp, "description", "subagent_type", "agent", "prompt", "task", "message")
        obj = [_short(mask(str(d)), 80)] if d else [UNKNOWN]
    elif kind == "fetch":
        u = _first(inp, "url", "uri", "query")
        obj = [_short(mask(str(u)), 120)] if u else [UNKNOWN]
    else:
        target = _first(inp, "file_path", "filePath", "path", "filename", "notebook_path")
        if isinstance(target, str):
            obj.append(mask(_rel(target, ws)))
    row: dict[str, Any] = {
        "action": action, "tool": tool, "object": obj or [tool or UNKNOWN], "result": "none",
        "dur_ms": None, "step": pl.get("step"), "step_start": True,
        "started_ms": pl.get("started_ms"), "observed_by": pl.get("observed_by"),
    }
    if pl.get("delay_s") is not None:
        row["delay_s"] = pl.get("delay_s")
    return row


def _subagent_row(pl: dict[str, Any], blobs: Blobs) -> dict[str, Any]:
    phase = str(pl.get("phase") or "")
    ag_id = str(pl.get("agent_id") or (pl.get("actor") or {}).get("agent") or UNKNOWN)
    ag_type = pl.get("agent_type")
    reason = pl.get("reason")
    label = f"子 agent {'開始' if phase == 'start' else '結束' if phase == 'stop' else phase or UNKNOWN}：{ag_id}"
    if ag_type:
        label += f" ({ag_type})"
    if reason:
        label += f" — {_short(mask(str(reason)), 80)}"
    sub: dict[str, Any] = {
        "phase": phase or None,
        "agent_id": pl.get("agent_id"),
        "agent_type": ag_type,
        "reason": mask(str(reason)) if reason else None,
        "spawned_by": pl.get("spawned_by"),
        "parent_session_id": pl.get("parent_session_id"),
        "parent_agent_id": pl.get("parent_agent_id"),
        "task_blob": pl.get("task_blob"),
        "task_bytes": pl.get("task_bytes"),
        "report_blob": pl.get("report_blob"),
        "report_bytes": pl.get("report_bytes"),
        "sources": pl.get("sources") if isinstance(pl.get("sources"), dict) else None,
    }
    row: dict[str, Any] = {
        "action": "subagent", "object": [label], "result": "none", "dur_ms": None,
        "subagent": sub, "observed_by": pl.get("observed_by"),
    }
    if pl.get("spawned_by"):
        row["spawned_by"] = pl.get("spawned_by")
    return row


def _review_row(pl: dict[str, Any]) -> dict[str, Any]:
    action = pl.get("action")
    findings = [f for f in pl.get("findings") or [] if isinstance(f, dict)]
    failed = [_finding_label(f) for f in findings]
    resolved = [str(x) for x in pl.get("resolved") or []]
    if action == "continue":
        res, act = "fail", "check"
        summary = f"退回第 {pl.get('round')} 次：{len(pl.get('sent') or [])} 項沒過"
    elif action == "allow":
        # 觀察模式／檢查出錯時是 fail-open 的放行：`left_open` 是空的，但查出的項目還在（`findings`）
        left = list(pl.get("left_open") or []) or [f.get("finding_id") or _finding_label(f) for f in findings]
        res, act = ("fail" if left else "ok"), "deliver"
        summary = f"放行交件（仍有 {len(left)} 項沒過）" if left else "放行交件：沒有沒過的項目"
        if left and not pl.get("left_open"):
            summary += f"（{pl.get('mode') or UNKNOWN} 模式沒有退回）"
    else:
        res, act = "none", "check"
        summary = f"驗收：{action or UNKNOWN}"
    row_out: dict[str, Any] = {
        "action": act, "object": [summary], "result": res, "dur_ms": None,
        "check": {"review_action": action, "round": pl.get("round"), "findings": failed,
                  "finding_ids": [f.get("finding_id") for f in findings],
                  "resolved": resolved,
                  "left_open": (left if action == "allow" else list(pl.get("left_open") or [])),
                  "mode": pl.get("mode"),
                  "checks": pl.get("checks") if isinstance(pl.get("checks"), list) else None,
                  "checks_summary": pl.get("checks_summary") if isinstance(pl.get("checks_summary"), dict) else None},
    }
    if isinstance(pl.get("delivery"), dict):
        row_out["delivery"] = dict(pl["delivery"])
    return row_out


def _finding_label(f: dict[str, Any]) -> str:
    kind = f.get("kind") or f.get("sub") or "finding"
    where = f.get("path") or f.get("asked") or f.get("claim") or ""
    return mask(f"{kind}: {where}" if where else str(kind))


def _prompt_row(pl: dict[str, Any], blobs: Blobs) -> dict[str, Any]:
    src = pl.get("source") or ""
    text = blobs.text(pl.get("text_blob"), 2000)
    preview = _short(text, PROMPT_PREVIEW) if text else ("（原文不在物件庫）" if pl.get("text_blob") else UNKNOWN)
    if src in _USER_SOURCES:
        action = "request"
    elif src == "vacant_feedback":
        action = "check"
    elif src in ("subagent_result", "parent_agent"):
        action = "subagent"
    else:
        action = "other"
    row: dict[str, Any] = {"action": action, "object": [preview], "result": "none", "dur_ms": None,
                           "prompt_source": src, "prompt_preview": preview,
                           "spawned_by": pl.get("spawned_by")}
    if isinstance(pl.get("sender"), dict):
        row["sender"] = pl["sender"]
    if isinstance(pl.get("recipient"), dict):
        row["recipient"] = pl["recipient"]
    return row


def _other_row(etype: str, pl: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {"action": "other", "object": [etype], "result": "none", "dur_ms": None}
    if etype == "unrecorded_change":
        paths = _paths(pl.get("paths") or pl.get("changes") or pl.get("writes"))
        row.update(action="gap", object=[mask(p) for p in paths] or ["沒被任何一步解釋的改動"],
                   flags=["unrecorded_change"])
    elif etype == "session_closed":
        row.update(object=[f"工作階段結束（{pl.get('reason') or UNKNOWN}）"],
                   open_steps=list(pl.get("open_steps") or []))
        if pl.get("open_steps"):
            row["flags"] = ["open_steps"]
    elif etype == "transcript":
        row.update(object=["逐字稿封存"], self_reported=["models_claimed"])
    elif etype == "model_usage":
        row["self_reported"] = ["model_usage"]
    elif etype in ("finding", "flag"):
        row.update(action="check", object=[_short(mask(json.dumps(pl.get("claim") or pl.get("note")
                                                              or pl.get("finding") or etype,
                                                              ensure_ascii=False)), 120)])
    elif etype in ("nudge", "ended"):
        row.update(action="check", object=[f"{etype}：{pl.get('reason') or pl.get('kind') or ''}".rstrip("：")])
        if etype == "ended":
            if isinstance(pl.get("checks"), list):
                row["checks"] = pl["checks"]
            if isinstance(pl.get("checks_summary"), dict):
                row["checks_summary"] = pl["checks_summary"]
            if isinstance(pl.get("delivery"), dict):
                row["delivery"] = dict(pl["delivery"])
    elif etype == "consequence":
        row.update(action="check", object=["後果：" + str(pl.get("kind") or pl.get("level") or "")])
    elif etype.startswith("source_"):
        row.update(action="read", object=[_short(mask(str(pl.get("url") or pl.get("path") or etype)), 120)])
    return row


class RowDecoder:
    """原始行 → 事件列，可增量（`vacant watch` 每吃到一行就餵一次；`decode_lines` 一次餵完）。
    prompt／review 只帶裸 session 時，平台從同一 session 的其他事件拿；`vacant do` 的任務訊息
    （session="do:<run>"）歸到 session_seen 帶同一個 do_run 的工作階段。之後才出現的也會回填
    （回填過的列記在 `patched`，給增量推送用）。"""

    def __init__(self, blobs: Blobs) -> None:
        self.blobs = blobs
        self.ws: str | None = None
        self.plat: dict[str, str] = {}
        self.do_runs: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        self._waiting: dict[str, list[dict[str, Any]]] = {}
        self.patched: list[dict[str, Any]] = []

    def _resolve(self, key: str, who: dict[str, Any]) -> None:
        for r in self._waiting.pop(key, []):
            r["who"]["platform"] = who["platform"]
            if who.get("session"):
                r["who"]["session"] = who["session"]
            self.patched.append(r)

    def learn(self, ln: RawLine) -> None:
        e = ln.entry
        if e is None or not isinstance(e.payload, dict):
            return
        if e.type == "trace_genesis" and self.ws is None:
            w = e.payload.get("workspace")
            self.ws = str(w) if w else None
        a = e.payload.get("actor")
        if isinstance(a, dict) and a.get("session") and a.get("platform"):
            sess, pf = str(a["session"]), str(a["platform"])
            if sess not in self.plat:
                self.plat[sess] = pf
                self._resolve(sess, {"platform": pf})
            if e.type == "session_seen" and e.payload.get("do_run") and isinstance(e.seq, int):
                # 同一跑的重試：任務訊息／回饋給的是它之後才開出來的那個工作階段
                key = f"do:{e.payload['do_run']}"
                who = {"platform": pf, "session": sess}
                self.do_runs.setdefault(key, []).append((e.seq, who))
                self._resolve(key, who)

    def row(self, ln: RawLine, verify: str) -> dict[str, Any]:
        """`verify`：ok／bad／after_break／unverified。先 `learn` 再 `row`。"""
        e = ln.entry
        src = {"file": ln.file, "line": ln.line, "seq": e.seq if e else None,
               "sha256": ln.sha256, "entry_hash": e.hash() if e else None}
        if e is None:
            return {"seq": None, "t_ms": None, "type": "malformed", "who": _who(None),
                    "action": "other", "object": [ln.error or "malformed"], "result": "none",
                    "dur_ms": None, "src": src, "signed": False, "collapsed": False,
                    "verify": "bad" if verify in ("bad", "after_break") else "unverified",
                    "flags": ["malformed"]}
        pl = e.payload if isinstance(e.payload, dict) else {}
        if e.type == "step":
            row = _step_row(pl, self.blobs, self.ws)
        elif e.type == "step_start":
            row = _step_start_row(pl, self.blobs, self.ws)
        elif e.type == "subagent":
            row = _subagent_row(pl, self.blobs)
        elif e.type == "review":
            row = _review_row(pl)
        elif e.type == "prompt":
            row = _prompt_row(pl, self.blobs)
        else:
            row = _other_row(e.type, pl)
        actor = pl.get("actor")
        wait_for: str | None = None
        if not actor and e.type in ("prompt", "review"):
            sess = str(pl.get("session") or "")
            here = e.seq if isinstance(e.seq, int) else -1
            if sess in self.do_runs and any(q > here for q, _ in self.do_runs[sess]):
                actor = dict(next(w for q, w in self.do_runs[sess] if q > here))
            elif ":" in sess and sess.split(":", 1)[1] in self.plat:
                actor = {"platform": sess.split(":", 1)[0], "session": sess.split(":", 1)[1]}
            else:
                # 裸 id：平台從同一 session 的其他事件拿；拿不到就留空（不猜）
                actor = {"platform": self.plat.get(sess), "session": sess or None}
                if sess in self.do_runs:             # 之後沒有新的嘗試：歸最後一個（之後出現就回填）
                    actor = dict(self.do_runs[sess][-1][1])
                    wait_for = sess
                elif sess and actor["platform"] is None:
                    wait_for = sess
            if pl.get("agent"):
                actor["agent"] = pl.get("agent")
        row.update(seq=e.seq, t_ms=e.ts_ms, type=e.type, who=_who(actor), src=src, signed=True,
                   collapsed=e.type in COLLAPSED_TYPES)
        row.setdefault("flags", [])
        row["verify"] = verify
        blobs_ref = {k: pl.get(k) for k in ("input_blob", "output_blob", "text_blob",
                                            "task_blob", "report_blob") if pl.get(k)}
        deliv = pl.get("delivery")
        if isinstance(deliv, dict):
            if deliv.get("md_blob"):
                blobs_ref["delivery_md_blob"] = deliv["md_blob"]
            if deliv.get("json_blob"):
                blobs_ref["delivery_json_blob"] = deliv["json_blob"]
        if blobs_ref:
            row["blobs"] = blobs_ref
        if wait_for:
            self._waiting.setdefault(wait_for, []).append(row)
        return row


def decode_lines(lines: list[RawLine], blobs: Blobs, verifier_break: dict[str, Any] | None = None
                 ) -> list[dict[str, Any]]:
    """原始行 → 事件列（一筆一列；維護事件 `collapsed=True`）。"""
    dec = RowDecoder(blobs)
    for ln in lines:
        dec.learn(ln)
    rows: list[dict[str, Any]] = []
    broken = False
    for ln in lines:
        here = bool(verifier_break and ln.file == verifier_break.get("file")
                    and ln.line == verifier_break.get("line"))
        if here:
            broken = True
        rows.append(dec.row(ln, "bad" if here else "after_break" if broken else "ok"))
    for i, r in enumerate(rows):
        r["idx"] = i                         # 回合卡片用列號指回事件列（鏈斷掉時 seq 可能重複）
    if verifier_break and verifier_break.get("line") is None and verifier_break.get("file"):
        for r in rows:
            if r["src"]["file"] == verifier_break["file"]:
                r["verify"] = "bad"
    return rows


def link_checks(rows: list[dict[str, Any]]) -> None:
    """每一步連到它之後、同一工作階段、同一個要求之內的第一次驗收（`review`）；沒有就 None（不猜）。"""
    pending: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        key = _session_key(r.get("who"))
        if r["type"] == "prompt" and r.get("action") == "request" and key:
            pending.pop(key, None)           # 驗收只看當前要求的範圍；前一個要求沒被查的步驟留「沒被查到」
        elif r["type"] == "step" and key:
            r["check_seq"] = None
            pending.setdefault(key, []).append(r)
        elif r["type"] == "review" and key:
            for s in pending.pop(key, []):
                s["check_seq"] = r["seq"]
                s["check_result"] = r["result"]


# ---------------------------------------------------------------- 回合摘要（B6）

def _new_turn(tid: int, key: str | None, prompt_row: dict[str, Any] | None) -> dict[str, Any]:
    return {"id": tid, "session": key, "who": (prompt_row or {}).get("who"),
            "request": (prompt_row or {}).get("prompt_preview") or UNKNOWN,
            "request_source": "prompt" if prompt_row else UNKNOWN,
            "request_seq": (prompt_row or {}).get("seq"),
            "t_start": (prompt_row or {}).get("t_ms"), "t_end": None, "dur_ms": None,
            "rows": [], "reads": [], "edits": [], "commands": [], "subagents": {},
            "checks": [], "sent_back": 0, "delivered": None, "gaps": {}, "fixed_in_turn": None,
            "ended_by": None, "steps": 0, "failures": 0, "blocked": 0}


def build_turns(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """回合＝同一工作階段裡，使用者的一次要求到下一次要求或交件（放行）。純規則、不呼叫模型。"""
    turns: list[dict[str, Any]] = []
    open_by: dict[str | None, dict[str, Any]] = {}

    def close(key: str | None, why: str) -> None:
        t = open_by.pop(key, None)
        if t is not None:
            t["ended_by"] = why

    for r in rows:
        key = _session_key(r.get("who"))
        if r["type"] == "prompt" and r.get("action") == "request":
            close(key, "next_request")
            t = _new_turn(len(turns) + 1, key, r)
            turns.append(t)
            open_by[key] = t
            t["rows"].append(r["idx"])
            t["t_end"] = r["t_ms"]
            continue
        if r.get("collapsed") and r["type"] != "model_usage":
            continue
        if r["type"] in ("trace_genesis", "malformed"):
            continue
        got = open_by.get(key)
        if got is not None:
            t = got
        else:
            if r["type"] in ("session_closed", "transcript") or key is None:
                for cand in reversed(turns):
                    if cand["session"] == key:
                        cand["rows"].append(r["idx"])
                        if r["type"] == "session_closed" and r.get("flags"):
                            cand["gaps"]["open_steps"] = cand["gaps"].get("open_steps", 0) + len(r.get("open_steps") or [])
                        break
                continue
            t = _new_turn(len(turns) + 1, key, None)
            t["who"] = r.get("who")
            t["t_start"] = r["t_ms"]
            turns.append(t)
            open_by[key] = t
        t["rows"].append(r["idx"])
        t["t_end"] = r["t_ms"]
        for f in r.get("flags") or []:
            t["gaps"][f] = t["gaps"].get(f, 0) + 1
        if r["type"] == "step":
            t["steps"] += 1
            t["failures"] += r["result"] == "fail"
            t["blocked"] += r["result"] == "blocked"
            who = r.get("who") or {}
            if who.get("agent"):
                sa = t["subagents"].setdefault(str(who["agent"]), {"agent_type": who.get("agent_type"),
                                                                   "steps": 0})
                sa["steps"] += 1
            ok = r["result"] == "ok"
            named = r["object"] if (r["action"] == "read" and ok and not r.get("object_is_pattern")) else []
            for p in named + r.get("reads", []):
                if p not in t["reads"] and not p.startswith("（") and p != UNKNOWN:
                    t["reads"].append(p)
            # 改了哪些檔：看到的寫入（前後掃描比對）為準；沒有掃描結果時才用成功的改檔工具的目標
            for p in r.get("writes") or (r["object"] if r["action"] == "edit" and ok else []):
                if p not in t["edits"] and not p.startswith("（") and p != UNKNOWN:
                    t["edits"].append(p)
            if r["action"] == "shell":
                t["commands"].append({"cmd": r["object"][0] if r["object"] else UNKNOWN,
                                      "result": r["result"], "seq": r["seq"]})
        elif r["type"] == "subagent":
            sub = r.get("subagent") or {}
            ag_id = str(sub.get("agent_id") or (r.get("who") or {}).get("agent") or "")
            if ag_id:
                sa = t["subagents"].setdefault(ag_id, {"agent_type": sub.get("agent_type"), "steps": 0})
                if sub.get("agent_type") and not sa.get("agent_type"):
                    sa["agent_type"] = sub["agent_type"]
                if sub.get("phase"):
                    sa["phase"] = sub["phase"]
                if sub.get("reason"):
                    sa["reason"] = sub["reason"]
                if sub.get("spawned_by"):
                    sa["spawned_by"] = sub["spawned_by"]
                if sub.get("task_bytes") is not None:
                    sa["task_bytes"] = sub["task_bytes"]
                if sub.get("report_bytes") is not None:
                    sa["report_bytes"] = sub["report_bytes"]
        elif r["type"] == "review":
            c = r["check"]
            t["checks"].append({"seq": r["seq"], "action": c["review_action"], "round": c["round"],
                                "failed": c["findings"], "resolved": c["resolved"],
                                "left_open": c["left_open"], "result": r["result"],
                                "checks": c.get("checks"),
                                "checks_summary": c.get("checks_summary")})
            if c["review_action"] == "continue":
                t["sent_back"] += 1
            elif c["review_action"] == "allow":
                t["delivered"] = {"seq": r["seq"], "left_open": len(c["left_open"])}
                if isinstance(r.get("delivery"), dict):
                    t["delivery"] = r["delivery"]
                close(key, "delivered")
        elif r["type"] == "unrecorded_change":
            pass
    for t in turns:
        if t["t_start"] is not None and t["t_end"] is not None:
            t["dur_ms"] = t["t_end"] - t["t_start"]
        t["reads_total"] = len(t["reads"])
        t["reads_shown"] = t["reads"][:5]
        _check_summary(t)
    _link_sendbacks(turns)
    return turns


def _check_summary(t: dict[str, Any]) -> None:
    """驗收結果的人話：查出幾項、之後改好幾項、交件時還沒過的是哪幾項。紀錄裡沒有「總共查了幾項」
    這個分母，所以不寫「幾項裡過了幾項」的比率（不猜）。"""
    found: list[str] = []
    for c in t["checks"]:
        for f in c["failed"]:
            if f not in found:
                found.append(f)
    resolved = sum(len(c["resolved"]) for c in t["checks"])
    left = t["delivered"]["left_open"] if t["delivered"] else None
    last_cs = None
    for c in reversed(t["checks"]):
        if isinstance(c.get("checks_summary"), dict):
            last_cs = c["checks_summary"]
            break
    t["check_summary"] = {
        "reviews": len(t["checks"]), "found": len(found), "found_items": found[:10],
        "resolved": resolved, "left_open_at_delivery": left,
        "checks_total": last_cs.get("total") if last_cs else None,
        "checks_passed": last_cs.get("passed") if last_cs else None,
        "checks_failed": last_cs.get("failed") if last_cs else None,
    }
    if not t["checks"]:
        t["check_summary"]["text"] = "這個回合沒有驗收紀錄"
    elif t["delivered"] and not left:
        t["check_summary"]["text"] = (f"退回 {t['sent_back']} 次後放行，交件時沒有沒過的項目"
                                      if t["sent_back"] else "驗收放行，沒有查出沒過的項目")
    elif t["delivered"]:
        t["check_summary"]["text"] = f"放行交件，但仍有 {left} 項沒過"
    else:
        t["check_summary"]["text"] = f"退回 {t['sent_back']} 次，回合內沒有看到放行"


def _link_sendbacks(turns: list[dict[str, Any]]) -> None:
    """退回後沒在同一回合放行 ⇒ 同一工作階段下一個回合是「退回後的回合」（只在它緊接著時才連）。"""
    for i, t in enumerate(turns):
        if t["sent_back"] and not t["delivered"]:
            for nxt in turns[i + 1:]:
                if nxt["session"] == t["session"]:
                    t["fixed_in_turn"] = nxt["id"] if nxt["delivered"] else None
                    nxt["after_sendback_of"] = t["id"]
                    break


# ---------------------------------------------------------------- 未簽的即時狀態

def live_state(project_dir: pathlib.Path) -> dict[str, Any]:
    """`state.json` 裡還在跑的步驟、工作階段、子 agent 與父子連結（未簽、即時狀態）。"""
    st = _read_json(pathlib.Path(project_dir) / "state.json")
    out: dict[str, Any] = {"label": UNSIGNED, "available": isinstance(st, dict), "pending": [],
                           "sessions": [], "subagents": [], "children": {}}
    if not isinstance(st, dict):
        return out
    for step, p in sorted((st.get("pending") or {}).items()):
        if isinstance(p, dict):
            out["pending"].append({"step": step, "tool": p.get("tool"), "who": _who(p.get("actor")),
                                   "t0": p.get("t0")})
    for key, s in sorted((st.get("sessions") or {}).items()):
        if isinstance(s, dict):
            out["sessions"].append({"session": key, "closed": bool(s.get("closed")),
                                    "first_seen": s.get("first_seen")})
    for key, s in sorted((st.get("subagents") or {}).items()):
        if isinstance(s, dict):
            out["subagents"].append({"key": key, "running": bool(s.get("running", True)),
                                     "t": s.get("t")})
    for key, c in sorted((st.get("children") or {}).items()):
        if isinstance(c, dict):
            out["children"][key] = {"spawned_by": c.get("spawned_by"), "agent_type": c.get("agent_type"),
                                    "candidates": c.get("candidates")}
    return out


def signed_live(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """純從簽章鏈上的 `step_start`／`step`／`subagent`／`session_closed` 推導目前進行中的工具與子 agent，
    不依賴未簽章的 `state.json`。"""
    open_tools: dict[str, dict[str, Any]] = {}
    open_subs: dict[str, dict[str, Any]] = {}
    for r in rows:
        t = r.get("type")
        who = r.get("who") or {}
        skey = _session_key(who)
        if t == "step_start" and r.get("step"):
            open_tools[str(r["step"])] = {
                "step": str(r["step"]), "tool": r.get("tool"), "action": r.get("action"),
                "object": r.get("object"), "who": who, "seq": r.get("seq"),
                "started_ms": r.get("started_ms") or r.get("t_ms"),
                "delay_s": r.get("delay_s"),
            }
        elif t == "step" and r.get("step"):
            open_tools.pop(str(r["step"]), None)
        elif t == "subagent":
            sub = r.get("subagent") or {}
            ag_id = str(sub.get("agent_id") or who.get("agent") or "")
            if skey and ag_id:
                k = f"{skey}:{ag_id}"
                if sub.get("phase") == "start":
                    open_subs[k] = {
                        "key": k, "agent_id": ag_id, "agent_type": sub.get("agent_type"),
                        "who": who, "spawned_by": sub.get("spawned_by"),
                        "seq": r.get("seq"), "t_ms": r.get("t_ms"),
                    }
                elif sub.get("phase") == "stop":
                    open_subs.pop(k, None)
        elif t == "session_closed" and skey:
            for k in [k for k, v in open_tools.items() if _session_key(v.get("who")) == skey]:
                open_tools.pop(k, None)
            for k in [k for k in open_subs if k.startswith(skey + ":")]:
                open_subs.pop(k, None)
    return {"running_tools": list(open_tools.values()),
            "running_subagents": list(open_subs.values())}


def agent_tree(rows: list[dict[str, Any]], live: dict[str, Any]) -> list[dict[str, Any]]:
    """工作階段 → 主 agent → 子 agent。父子優先用簽章鏈上的紀錄：`subagent.spawned_by`／
    `parent_session_id`／`parent_agent_id`、`step.spawned_agent`、`prompt.spawned_by`，其次才退回
    未簽的 `state.children`（`link_child`）。對不到的子 agent 掛在「來源不明」底下。"""
    step_agent: dict[str, Any] = {}
    sessions: dict[str, dict[str, Any]] = {}
    spawned: dict[str, str] = {}
    parent_sess: dict[str, str] = {}
    parent_ag: dict[str, str] = {}
    sub_meta: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = _session_key(r.get("who"))
        if not key:
            continue
        s = sessions.setdefault(key, {"session": key, "platform": r["who"].get("platform"),
                                      "raw_session": r["who"].get("session"),
                                      "steps": 0, "agents": {}})
        ag = r["who"].get("agent")
        if r["type"] == "step":
            if r.get("step"):
                step_agent[str(r["step"])] = ag
                if r.get("spawned_agent"):
                    sag_id = str(r["spawned_agent"])
                    spawned.setdefault(f"{key}:{sag_id}", str(r["step"]))
                    s["agents"].setdefault(sag_id, {"agent": sag_id, "agent_type": None, "steps": 0})
                for sag in r.get("spawned_agents") or []:
                    sag_id = str(sag)
                    spawned.setdefault(f"{key}:{sag_id}", str(r["step"]))
                    s["agents"].setdefault(sag_id, {"agent": sag_id, "agent_type": None, "steps": 0})
            if ag:
                a = s["agents"].setdefault(str(ag), {"agent": str(ag), "agent_type": r["who"].get("agent_type"),
                                                     "steps": 0})
                a["steps"] += 1
            else:
                s["steps"] += 1
        elif r["type"] == "subagent":
            sub = r.get("subagent") or {}
            ag_id = str(sub.get("agent_id") or ag or "")
            if ag_id:
                a = s["agents"].setdefault(ag_id, {"agent": ag_id, "agent_type": sub.get("agent_type"),
                                                   "steps": 0})
                if sub.get("agent_type") and not a.get("agent_type"):
                    a["agent_type"] = sub["agent_type"]
                k = f"{key}:{ag_id}"
                if sub.get("spawned_by"):
                    spawned[k] = str(sub["spawned_by"])
                if sub.get("parent_session_id"):
                    parent_sess[k] = str(sub["parent_session_id"])
                if sub.get("parent_agent_id"):
                    parent_ag[k] = str(sub["parent_agent_id"])
                meta = sub_meta.setdefault(k, {})
                if sub.get("phase"):
                    meta["phase"] = sub["phase"]
                if sub.get("reason"):
                    meta["reason"] = sub["reason"]
                if sub.get("task_bytes") is not None:
                    meta["task_bytes"] = sub["task_bytes"]
                if sub.get("report_bytes") is not None:
                    meta["report_bytes"] = sub["report_bytes"]
        elif r["type"] == "prompt" and ag and r.get("spawned_by"):
            spawned[f"{key}:{ag}"] = str(r["spawned_by"])
    for k, c in (live.get("children") or {}).items():
        if c.get("spawned_by"):
            spawned.setdefault(k, str(c["spawned_by"]))
    out = []
    for key, s in sessions.items():
        main_children: list[dict[str, Any]] = []
        unknown_children: list[dict[str, Any]] = []
        main: dict[str, Any] = {"agent": None, "label": "主 agent", "steps": s["steps"],
                                "children": main_children}
        nodes: dict[str, dict[str, Any]] = {}
        for a, v in s["agents"].items():
            k = f"{key}:{a}"
            n: dict[str, Any] = {"agent": a, "agent_type": v["agent_type"], "steps": v["steps"],
                                 "children": [], "spawned_by": spawned.get(k)}
            if k in parent_sess:
                n["parent_session_id"] = parent_sess[k]
            if k in sub_meta:
                n.update(sub_meta[k])
            nodes[a] = n
        for a, n in nodes.items():
            k = f"{key}:{a}"
            sb = n["spawned_by"]
            if sb and sb in step_agent:
                parent = step_agent[sb]
                target = (nodes[str(parent)]["children"] if parent and str(parent) in nodes
                          and str(parent) != a else main_children)
                target.append(n)
            elif k in parent_ag and parent_ag[k] in nodes and parent_ag[k] != a:
                nodes[parent_ag[k]]["children"].append(n)
            elif k in parent_sess:
                ps = parent_sess[k]
                if ps in nodes and ps != a:
                    nodes[ps]["children"].append(n)
                elif ps == s.get("raw_session"):
                    main_children.append(n)
                else:
                    unknown_children.append(n)
            else:
                unknown_children.append(n)
        out.append({"session": key, "platform": s["platform"], "main": main,
                    "unknown_parent": unknown_children})
    return out


# ---------------------------------------------------------------- 任務帳本（選配）

def _ledger_verified(data: bytes, trust: Any) -> tuple[bool, str]:
    """任務帳本自己的鏈驗得過、簽章者（有給 `trust` 時）在收件端清單上，才拿它的鏈頭來對。"""
    try:
        entries = [LogEntry.from_json(json.loads(x)) for x in data.split(b"\n") if x.strip()]
    except Exception:  # noqa: BLE001
        return False, "task ledger is malformed"
    if not entries or entries[0].type != "ledger_genesis":
        return False, "task ledger has no genesis"
    signer = str((entries[0].payload or {}).get("signer") or "")
    if trust is not None and trust.name_of("verifier", signer) is None:
        return False, "task ledger signer is not on the accepted-signer list"
    try:
        pub = PublicIdentity.from_hex("ledger", signer)
    except Exception:  # noqa: BLE001
        return False, "task ledger signer is not a valid public key"
    try:
        good = Logbook(entries).verify_chain(pub)
    except Exception:  # noqa: BLE001 — 壞簽章（非 hex 等）＝驗不過，不讓解碼中止
        good = False
    if not good:
        return False, "task ledger chain does not verify"
    return True, ""


def ledger_anchors(project_name: str, ledger_paths: Iterable[pathlib.Path],
                   trust: Any = None) -> list[dict[str, Any]]:
    """任務帳本裡對這個專案的 `trace_head`（收件端簽的鏈頭）；唯讀。每一筆帶 `ledger_verified`：
    帳本本身驗不過（或簽章者不在清單上）的錨點不拿來判斷「對得上」。"""
    out: list[dict[str, Any]] = []
    for p in ledger_paths:
        p = pathlib.Path(p)
        try:
            data = p.read_bytes()
        except OSError:
            continue
        ok, why = _ledger_verified(data, trust)
        got, _ = split_lines(p.name, data)
        for ln in got:
            if ln.entry is None:
                continue
            pl = ln.entry.payload if isinstance(ln.entry.payload, dict) else {}
            if ln.entry.type in ("trace_head", "trace_broken") and pl.get("project") == project_name:
                out.append({"type": ln.entry.type, "ledger": p.name, "line": ln.line,
                            "sha256": ln.sha256, "seq": pl.get("seq"), "hash": pl.get("hash"),
                            "why": pl.get("why"), "t_ms": ln.entry.ts_ms,
                            "ledger_verified": ok, "ledger_problem": why or None})
    return out


# ---------------------------------------------------------------- 入口

def decode_project(project_dir: pathlib.Path, *, objects_root: pathlib.Path | None = None,
                   ledger_paths: Iterable[pathlib.Path] = (), trust: Any = None,
                   include_raw: bool = True) -> dict[str, Any]:
    """一個專案的完整解碼結果（JSON 可序列化）。全程只讀。"""
    project_dir = pathlib.Path(project_dir)
    if objects_root is None:
        cand = project_dir.parent.parent / "objects"
        objects_root = cand if cand.is_dir() else None
    blobs = Blobs(objects_root)
    lines, info = read_chain(project_dir)
    vr, _ = verify_lines(lines, info, project_dir, trust)
    rows = decode_lines(lines, blobs, vr.get("first_bad"))
    link_checks(rows)
    turns = build_turns(rows)
    live = live_state(project_dir)
    anchors = ledger_anchors(project_dir.name, ledger_paths, trust)
    bad_ledgers = sorted({a["ledger_problem"] for a in anchors if not a["ledger_verified"]})
    if bad_ledgers:
        vr["notes"].extend(f"{w}; its trace anchor is not used" for w in bad_ledgers)
        vr["ledger_unverified"] = True
        vr["summary"] += "；任務帳本驗不過，沒拿它的鏈頭對（截短查不出來）"
    good = [a for a in anchors if a["ledger_verified"] and a["type"] == "trace_head"]
    broke = [a for a in anchors if a["ledger_verified"] and a["type"] == "trace_broken"]
    if broke:
        # 收件端記過「這條鏈驗不過了」＝永久失敗（同 `stopcheck.ledger_anchor`），之後鏈再驗得過也不算數
        b = broke[0]
        vr["ok"] = False
        vr["ledger_broken"] = {"seq": b["seq"], "why": b["why"], "ledger": b["ledger"]}
        vr["notes"].append(f"the task ledger recorded that this trace stopped verifying at entry "
                           f"{b['seq']} ({b['why']})")
        vr["summary"] = f"鏈驗證失敗：任務帳本記錄這條鏈在第 {b['seq']} 筆起驗不過（{b['why']}）"
    if good and not broke:
        last = good[-1]
        hit = next((r for r in rows if r["seq"] == last["seq"]), None)
        vr["ledger_anchor"] = {"seq": last["seq"], "ledger": last["ledger"],
                               "match": bool(hit and hit["src"]["entry_hash"] == last["hash"])}
        if not vr["ledger_anchor"]["match"]:
            vr["ok"] = False
            vr["notes"].append("chain does not match the receiving ledger anchor")
            vr["summary"] = _verify_summary(vr) if vr.get("first_bad") else (
                "鏈驗證失敗：和任務帳本記下的鏈頭對不上（被截短或改寫）")
    collapsed = sum(1 for r in rows if r["collapsed"])
    workspace = None
    if rows and rows[0]["type"] == "trace_genesis" and lines[0].entry is not None:
        workspace = mask(str((lines[0].entry.payload or {}).get("workspace") or ""))
    out: dict[str, Any] = {
        "schema": SCHEMA, "project": project_dir.name, "workspace": workspace,
        "verify": vr, "same_user_key_limit": SAME_USER_KEY_LIMIT,
        "counts": {"raw": len(lines), "rows": len(rows) - collapsed, "collapsed": collapsed,
                   "volumes": len(info["volumes"]), "torn_bytes": info["torn_bytes"]},
        "volumes": info["volumes"], "events": rows, "turns": turns,
        "agents": agent_tree(rows, live), "live": live, "signed_live": signed_live(rows),
        "ledger_anchors": anchors,
        "labels": {"unsigned": UNSIGNED, "self_reported": SELF_REPORTED, "unknown": UNKNOWN,
                   "actions": ACTIONS, "results": RESULTS},
        "blob_previews": _blob_previews(rows, blobs),
    }
    if include_raw:
        out["raw"] = {str(i): mask(ln.raw.decode("utf-8", errors="replace"))
                      for i, ln in enumerate(lines)}
        for i, r in enumerate(rows):
            r["raw_id"] = str(i)
    return out


def _blob_previews(rows: list[dict[str, Any]], blobs: Blobs) -> dict[str, str]:
    """事件列引用的物件：遮罩後的前 4 KB（預設收起；不在物件庫的不列）。"""
    out: dict[str, str] = {}
    if blobs.root is None:
        return out
    for r in rows:
        for sha in (r.get("blobs") or {}).values():
            if sha not in out:
                t = blobs.text(sha)
                if t is not None:
                    out[sha] = t
    return out


def find_project_dir(workspace: str | os.PathLike, home: pathlib.Path | None = None) -> pathlib.Path:
    """工作區 → 病歷目錄（不建目錄）。"""
    from .recorder import project_key, trace_home
    return (home or trace_home()) / "projects" / project_key(workspace)

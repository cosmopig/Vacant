"""retention — **磁碟空間與資料留存治理**：清掉過程留下的巨量工作區副本與孤立物件，**不動任何簽章鏈**。

這支在架構裡承重什麼：
Vacant 的幾個路徑會在磁碟上留下副本；每一塊都有留存上限或回收路徑：
1. **追緝版本庫（`$VACANT_HOME/trace/objects/`）**：2026-10-28（Axis 2）起 `workspace.scan` **不再**把工作區檔案
   位元組複製進來——索引只記 sha/size/mtime，讀取端需要時回工作區驗 sha 取回，取不回就誠實 UNKNOWN
   （見 `workspace.scan` docstring）。只有「被改動的那一刻」由 Recorder 存下 after 版本（copy-on-change），
   加上每步的 `input_blob`／`output_blob`／索引。整塊受 `DEFAULT_TRACE_BUDGET_BYTES`（64 MiB，
   `VACANT_TRACE_BUDGET_BYTES` 可覆寫）上限約束，超標由 `_sweep_to_target` 回收最舊。
   （本 docstring 曾在 round 142 前描述舊的「全量複製 ≤ 8 MB」行為，round 166 修正為現行行為——
   人類 10/28 回報的主因引用正是這段過時文字。）
2. **收件隔離區（`$VACANT_HOME/quarantine/`）**：每次 `vacant check`（含掛鉤在 Stop 的檢查）與 `vacant submit`
   都會把繳付物再凍結一份進 `quarantine/objects/`；`compact_quarantine` 只留每 task 最近
   `DEFAULT_KEEP_DECISIONS`（2）次決策，其餘回收。
3. **一次性工作區（`~/.vacant-work/<task>/<run>/ws*`）與 `vacant run` 暫存（`_frozen_ws`／`_origin_ws`）**：
   每次重試都完整複製整個專案；`compact_work`／`compact_vrun_dir` 只留每 task 最近 `DEFAULT_KEEP_RUNS`（3）
   次並剝離 workspace，簽章鏈引用的 receipts／attestation 保留。
4. **掛鉤追加日誌（`$VACANT_HOME/intake/hooks/*.jsonl`、`*.log`）**：`compact_logs` 把單檔截在
   `DEFAULT_MAX_LOG_BYTES`（2 MiB，保留最新一半完整行）。
5. **wire 中介記錄（`$VACANT_HOME/possess/proxyd/wire`）**：`compact_wire` 依
   `DEFAULT_WIRE_BODY_BYTES`（96 MiB）／`DEFAULT_WIRE_INDEX_BYTES`（8 MiB）上限回收最舊。
6. **count-based 分組的命名總上限（round 192，packet §4 誠實缺口收口）**：
   `trace/projects`（步鏈＋步索引）、`intake`、`quarantine` 上面只有**機制**上限
   （50 步回收／2 MiB 每檔／每 task 2 裁決），檔案數／專案數／步數隨時間累積時仍可
   長期增長；round 192 起各有一條命名**總**位元組上限（`COMPONENT_TOTAL_CAPS`：
   projects 32 MiB／intake 8 MiB／quarantine 16 MiB），越限由
   `envelope_accounting.overrun` 點名、`vacant usage` 報告——只報告、不刪除
   （fail-open；步鏈是記責記錄，向來不在回收路徑內）。所有命名上限加總仍
   ≤ `STABLE_ENVELOPE_BYTES`（256 MiB）。

## 為什麼清理不會弄壞簽章鏈（究責紅線）

`Recorder`（`chain.ndjson`）、`Ledger`（`ledger.ndjson`）與 `vrun`（`receipts_*.ndjson`）簽在鏈上的都是
**內容的 SHA-256 摘要**（`pre_index`、`post_index`、`input_blob`、`output_blob`、`artifact_sha256`、
`workspace_tree_sha256`），而不是把檔案位元組塞進簽章鏈本身：
- `Recorder.verify()` 與 `Recorder.verify_since()` 只驗 `chain.ndjson` 與 `head.json`，完全不讀 `objects/`。
- 未被任何步驟改動過、且目前仍在工作區原位（SHA-256 經重算吻合）的檔案，`Trace.file_text` 與
  `workspace.materialize` 可直接從工作區讀取並核對雜湊，無須在 `trace/objects/` 留一份重複副本。
- 收件帳本只保留最新接受／放行／待審與最近 N 次決策的候選物件，其餘中間 `check` 或舊退回的隔離物件
  可直接回收，帳本簽章鏈照常通過。

## 誠實邊界

1. 被清掉的**舊步驟中間版本**（超過 `keep_recent_steps` 且工作區原檔後來又被改寫過的版本）無法再用
   `materialize` 重建出當時的檔案內容；那一步的簽章、寫入清單（路徑＋前後 sha256）仍在 `chain.ndjson`。
   若之後對已被清掉中間版本的古老步驟跑 `blame`，`Trace` 會誠實標記該狀態 `unreadable`（`UNOBSERVED`），
   絕不會把過錯栽給別的步驟。
2. 預設保留最新回合與最近 `keep_recent_steps`（預設 50 步）的全部索引與修改版本，因此當下與近期的
   `zerostop`、`evidence`、`blame`、`delivery.md` 行為 100% 不變。

## 自動回收（零設定）與用量檢視

- `auto_gc`：零設定自動 gc——**單例鎖（flock，持鎖行程死掉時由 OS 自動釋放）＋頻率限制
  （預設一小時一次）＋時間預算（預設 30 秒，在下一個迴圈邊界停下；已刪的都是簽章鏈不引用的
  blob，中途停下也是安全點）**，全程 fail-open（出錯只記不拋）。工作階段結束／Stop 掛鉤在背景
  離程啟動它（`adapters/hook.py:_spawn_auto_gc`），人也可以手動 `vacant gc --auto`。
- `usage_report`：`vacant usage`——總用量、分區、每專案、物件前 10、可回收估算、上次 gc 結果。
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import pathlib
import shutil
import sys
import time
from typing import Any
import zlib

from .atomic import atomic_write_text
from .intake.statepaths import state_dir, work_dir
from .trace import workspace as W

DEFAULT_KEEP_STEPS = 50
DEFAULT_KEEP_DECISIONS = 2
DEFAULT_KEEP_RUNS = 3
DEFAULT_KEEP_SET_ASIDE = 3
DEFAULT_MAX_LOG_BYTES = 2 * 1024 * 1024  # 2 MB
# round 72 設計決定（gc↔rescan whack-a-mole）：鏈上活動在此窗口內的專案視為「活躍」，
# gc 保留其「未變動且工作區原檔 bit 相同」的 live 背景 blob（下次修改所需的 before
# 版本；回收它們只買回 I/O、超時與失觀，省不下任何持久磁碟）。預設 7 天。
DEFAULT_ACTIVE_WINDOW_S = 7 * 86400.0

# 2026-10-28 Axis 2（取代 round 72 的「保留活躍專案 before 版本」）：
# store-on-change 之後，版本庫不再重存未改動檔案；自動 gc 另設一個使用量上限，
# 超過時按「工作區冗餘 → 最舊舊版本」的順序回收（讀取端回退工作區＋驗 sha，
# 取不回誠實 UNKNOWN）。`VACANT_TRACE_BUDGET_BYTES` 可覆寫（0＝關）。
#
# round 142（2026-10-28）：512 MiB → 64 MiB。512 MiB 實測為「恰好高於舊式全量
# 複製快照（2G repo 上 542 MB，其中 247 MB 是未變動檔的零價值副本）」⇒ sweep
# 空轉、垃圾永不回收（ASSIGNMENT 主軸 2 人類回報的 564 M 現狀）。64 MiB＝2G
# repo 的 3.2%，實測硬底（活躍索引＋近 50 步 I/O＋已改檔版本）裝得下
# （本專案實測 5.97 MiB，2026-10-28 round 145）；未變動檔副本（同專案 63.18 MiB）
# 由讀端工作區回退兜底，超標時 sweep 優先回收、零損失。
# round 145 另修 `_sweep_to_target` 計數 bug（只數候選不數硬底 ⇒ 69.15 MiB 現狀
# 下 sweep 空轉），見同檔 round 145 註記與 tests/test_retention.py 回歸測試。
DEFAULT_TRACE_BUDGET_BYTES = 64 * 1024 * 1024

# 2026-10-28 Axis 2 最優先（人類點名：~/.vacant 用量沒有上限）：
# `possess/proxyd/wire` 是模型通道的 wire 原始捕獲——每一通模型呼叫一對
# `.req.bin`/`.resp.bin`（原始位元組），隨每通呼叫無上限成長（本機實測
# 4957 個檔案／17.1 MiB，單通回應 ~755 KB）。
# 可究責證據在 `index.jsonl`：一通一行（ts、request/response sha256、狀態、
# 位元組數），`vrun/attest.read_relay_calls` 讀它做「通道是否被中介」的對帳。
# 原始 body 唯一消費者是 wireproxy 同一通內回讀位元組數，**沒有其他讀端**。
# ⇒ 原始 body 設位元組上限（保留最新、刪最舊）；被刪 body 的內容誠實 UNKNOWN，
#   其 sha256/ts/狀態仍在 journal 裡——「這通被中介、內容是 X」的 X 取不回。
DEFAULT_WIRE_BODY_BYTES = 96 * 1024 * 1024
#: index.jsonl 是中介證據（requests_seen／attest 對帳）。8 MiB ≈ 1.7 萬通；
#: 超過時保留最新完整行（一半上限），更早行的證據誠實 UNKNOWN（不是 0、不是 PASS）。
DEFAULT_WIRE_INDEX_BYTES = 8 * 1024 * 1024
#: possess/hooks 每 session 一個事件 jsonl（canary／session_start…，attest 對帳用）。
#: 單檔 2 MiB 上限（與 intake 日誌同口徑）；只保留最新 N 個 session，更早的誠實 UNKNOWN。
DEFAULT_HOOKS_MAX_FILE_BYTES = 2 * 1024 * 1024
DEFAULT_HOOKS_KEEP_SESSIONS = 200
#: `vacant do` 零設定重開模式工作目錄（`$VACANT_WORK/restart-*`）命名上限（16 MiB）。
#: 舊 run 剝離 `attempt_k/w` 與 `attempt_k/snap-*`（保留 `result.json`、`attempt_k/logs/` 與簽章收據）；
#: 超此上限時再依最舊優先剝離近期 run 的工作區副本，仍計入 256 MiB 穩態封頂內（228.25 + 16 = 244.25 MiB）。
DEFAULT_RESTART_WORK_CAP_BYTES = 16 * 1024 * 1024

# 2026-10-29 round 166 DECISION（ASSIGNMENT 🔴 最優先「用量有上限」，目標數字見
# ops/packets/disk_top_priority.md §3）：`~/.vacant` 的**穩態封頂**＝各分組上限的
# 加總（trace 64 MiB ＋ wire body 96 ＋ wire index 8 ＋ 日誌 2 MiB/檔 ＋ 固定安裝面
# 1 MiB/組件，round 190 起 fixed 面也有命名上限，見 ENVELOPE_COMPONENTS）。
# 對 2 GiB repo 是 12.5%——「不該是 repo 的一半」有 4 倍餘裕。
# ⚠ 誠實口徑（§4）：它是**加總**，不是一條程式保證的單一硬上限；`vacant usage`
# 的量具輸出必須自報這一點，不得被讀成單一開關。
STABLE_ENVELOPE_BYTES = 256 * 1024 * 1024

# 2026-10-29 round 186（ASSIGNMENT 🔴 最優先驗收 4(a)/(b)：「量它從零開始一天長多少」）：
# 此前成長量測靠人手跑 ops/vlab/tools/vacant_growth_log.py（~/dev/ops/data/vacant_growth.jsonl）。
# 現行 auto gc 每次真跑（至多每小時一次、≤24 筆/日）就自動記一筆用量點進
# $VACANT_HOME/growth.jsonl——零設定、fail-open、schema 與 ops 工具同欄位可併排。
# 量具本身也須有上限（否則封頂自我矛盾）：位元組硬上限，保留最新、淘汰最舊。
DEFAULT_GROWTH_LOG_BYTES = 256 * 1024  # 256 KiB ≈ 400+ 筆/日 × 數月

# 2026-10-29 round 190（ASSIGNMENT 🔴 最優先「用量有上限」；packet
# ops/packets/disk_top_priority.md §4 誠實缺口：「`fixed` 類型組件沒有 byte 封頂，
# 靠『不增長』的語義保證＋實測；若未來某 fixed 組件實際增長，需在此表升級為計數制
# 或位元組上限」→ 本輪收口）：fixed 安裝面組件（adapters / gc_report.json /
# gc_last.json / gc.lock）平時是幾 KiB；給它們 1 MiB 的命名位元組上限，留 25 倍餘裕，
# 但某條程式路徑若開始往固定面寫無上限資料，`envelope_accounting` 會點名
# （`fixed_overrun`），封頂量具不再宣稱「在封頂內」。fixed 面沒有回收路徑——量具
# 只報告、不刪除（fail-open：Vacant 不刪自己語義不認得的增長）。
DEFAULT_FIXED_COMPONENT_BYTES = 1024 * 1024  # 1 MiB

# round 192（ASSIGNMENT 🔴 最優先；packet §4「count-based 分組有界但無 byte cap」
# → 收口）：count-based 分組只有**機制**上限（計數制／每檔截斷），檔案數／專案數／
# 步數隨時間累積時仍可能長期增長，而量具偵測不到。這裡給每個 count-based 分組一個
# 命名**總位元組上限**——量具越限時點名（`envelope_accounting.overrun`），只報告、
# 不刪除（fail-open：這些分組的回收路徑是計數制／每檔截斷，越限是量具的事，不是
# 回收路徑的事；trace/projects 步鏈更是記責記錄，GC 向來不碰 chain.ndjson）。
DEFAULT_TRACE_PROJECTS_CAP_BYTES = 32 * 1024 * 1024   # trace/projects：步鏈＋步索引（50 步計數制回收＋總警報）
DEFAULT_INTAKE_TOTAL_CAP_BYTES = 8 * 1024 * 1024      # intake 總（2 MiB/檔機制＋總警報）
DEFAULT_QUARANTINE_TOTAL_CAP_BYTES = 16 * 1024 * 1024  # quarantine 總（每 task 2 裁決機制＋總警報）

#: 每個 count-based 分組的**整體** top-level 位元組上限（量具警報線；非回收觸發線）。
#: trace 的總上限＝objects 機制上限（64 MiB）＋ projects 子上限（32 MiB）。
COMPONENT_TOTAL_CAPS: dict[str, int] = {
    "trace": DEFAULT_TRACE_BUDGET_BYTES + DEFAULT_TRACE_PROJECTS_CAP_BYTES,
    "intake": DEFAULT_INTAKE_TOTAL_CAP_BYTES,
    "quarantine": DEFAULT_QUARANTINE_TOTAL_CAP_BYTES,
}

#: round 883（senior 指示 #3，2026-11-02）：count-based 子目錄的命名**子上限**。
#: trace/projects 的 32 MiB 子上限此前只折進 trace 的 96 MiB 總上限
#: （COMPONENT_TOTAL_CAPS）；`envelope_accounting` 只量 `trace` 整體 ⇒ projects
#: 越過子上限而 trace 仍在總限內時是量具盲區（真機實例：
#: ~/.vacant/trace/projects 39 MB、trace 總 69 MB ＜ 96 MiB ⇒ 量具報
#: within_caps True）。子上限越限由 `envelope_accounting` 回傳的 `sub_overrun` 鍵
#: 點名（`vacant usage`／`usage_report` 人讀輸出同點名）；
#: 只報告、不刪除（fail-open：步鏈是記責記錄，GC 向來不碰 chain.ndjson）。
SUBDIR_TOTAL_CAPS: dict[str, int] = {
    "trace/projects": DEFAULT_TRACE_PROJECTS_CAP_BYTES,
}

# 2026-10-29 round 176（ASSIGNMENT 🔴 最優先「用量有上限」；packet
# ops/packets/disk_top_priority.md §4 誠實缺口「總計封頂本身不是一條程式保證，
# 只是一個可驗算的加總」→ 本輪把它變成程式可驗的不變量）：
# ENVELOPE_COMPONENTS ＝ state_dir 的**每個** top-level 組件的名冊。每個組件必須
# 有名有姓的上限（bytes＝位元組硬上限；per_file＝每檔位元組上限；count＝計數制；
# fixed＝固定不增長的安裝面/小檔）。若某程式路徑日後無上限地在 state_dir 寫新
# top-level 目錄，`envelope_accounting` 會把它点名為 unaccounted，`vacant usage`
# 的封頂量具不再宣稱「在封頂內」（只報告、不刪除——fail-open：Vacant 不刪自己
# 語義不認得的檔）。新增 state_dir top-level 寫入時，必須在此表註冊並說明上限，
# 否則常規測試 test_envelope_accounting_* 會紅。
ENVELOPE_COMPONENTS: tuple[tuple[str, str, int | None, str], ...] = (
    # (top-level 名, 上限類型, 位元組值（count 為計數；bytes/fixed 為位元組上限）, 註記)
    ("trace", "bytes", DEFAULT_TRACE_BUDGET_BYTES,
     "objects 位元組硬上限（env VACANT_TRACE_BUDGET_BYTES 可覆寫、0＝關）；"
     "projects 是步索引（keep 50 步）＋其 blob 歸 objects；"
     "整體總上限＝objects＋projects 子 32 MiB（COMPONENT_TOTAL_CAPS，round 192 §4 收口）"),
    ("possess", "bytes", DEFAULT_WIRE_BODY_BYTES + DEFAULT_WIRE_INDEX_BYTES,
     "wire body 96 MiB＋index 8 MiB 位元組硬上限（env 可覆寫）；hooks 2 MiB/檔；"
     "bin/state.json 為固定安裝面"),
    ("intake", "per_file", DEFAULT_MAX_LOG_BYTES,
     "hook 日誌 2 MiB/檔（compact_logs）；keys/ledger/trust/store/tasks 為計數制"
     "（帳本裁決，DEFAULT_KEEP_DECISIONS/每 task）；整體總上限 8 MiB"
     "（COMPONENT_TOTAL_CAPS，round 192 §4 收口）"),
    ("quarantine", "count", DEFAULT_KEEP_DECISIONS,
     "每 task 保留 2 裁決（compact_quarantine）；單 blob ≤ MAX_BLOB 8 MiB；"
     "整體總上限 16 MiB（COMPONENT_TOTAL_CAPS，round 192 §4 收口）"),
    ("adapters", "fixed", DEFAULT_FIXED_COMPONENT_BYTES,
     "安裝面（install.json／hook 註冊），不增長；命名上限 1 MiB（round 190 §4 收口："
     "增長越限時量具點名，不刪除）"),
    ("gc_report.json", "fixed", DEFAULT_FIXED_COMPONENT_BYTES,
     "上次 gc 結果，小檔；命名上限 1 MiB（round 190）"),
    ("gc_last.json", "fixed", DEFAULT_FIXED_COMPONENT_BYTES,
     "上次 gc 時間，小檔；命名上限 1 MiB（round 190）"),
    ("gc.lock", "fixed", DEFAULT_FIXED_COMPONENT_BYTES,
     "gc 鎖，0 B；命名上限 1 MiB（round 190）"),
    ("growth.jsonl", "bytes", DEFAULT_GROWTH_LOG_BYTES,
     "auto gc 用量點（≤1 筆/小時）；位元組硬上限 256 KiB（保留最新、淘汰最舊）"),
)


def _resolve_state_dir(root: pathlib.Path | str | None = None) -> pathlib.Path:
    return (pathlib.Path(root) if root is not None else state_dir()).resolve()


def _resolve_work_dir(work_root: pathlib.Path | str | None = None) -> pathlib.Path:
    return (pathlib.Path(work_root) if work_root is not None else work_dir()).resolve()


def envelope_accounting(root: pathlib.Path | str | None = None) -> dict[str, Any]:
    """round 176：封頂**帳目**——state_dir 的每個 top-level 組件必須在
    ENVELOPE_COMPONENTS 註冊（有名有姓的上限）；不在的列為 `unaccounted`
    （某程式路徑無上限寫了新資料，或外人放檔）→ 封頂量具不得宣稱「在封頂內」。

    唯讀：不刪、不改（fail-open）。回傳：
      components                  各 top-level 組件現行位元組數
      unaccounted                 註冊表外的 top-level 名（按名排序）
      accounting_complete         unaccounted 為空（帳目完整）
      overrun                     越過命名總上限的組件 {name: {bytes, cap_bytes}}
                                  （round 192：fixed ＋ count-based 分組都在內）
      sub_overrun                 越過命名子上限的子目錄 {rel: {bytes, cap_bytes}}
                                  （round 883：SUBDIR_TOTAL_CAPS，例 trace/projects 32 MiB）
      sub_within_caps             沒有子目錄越子上限（round 883）
      within_caps                 沒有組件越限（「固定不增長」與計數制長期增長都由量具盯住）
                                  ＋沒有子目錄越子上限（round 883）
      fixed_overrun               overrun 中 fixed 組件的子集（round 190 欄位，保持同義）
      fixed_within_caps           沒有 fixed 組件越限（「固定不增長」由量具盯住）
      byte_caps_sum               位元組硬上限分組的加總（bytes ＋ fixed 類型）
      byte_caps_sum_within_envelope  該加總 ≤ STABLE_ENVELOPE_BYTES（封頂不是紙面數字）
      all_caps_sum                **所有**命名位元組上限加總（機制上限＋總上限，
                                  round 192：count-based 分組也在內）
      all_caps_sum_within_envelope  該加總 ≤ STABLE_ENVELOPE_BYTES（封頂不是紙面數字）
    """
    r = _resolve_state_dir(root)
    known = {name for name, *_ in ENVELOPE_COMPONENTS}
    fixed_caps = {name: cap for name, kind, cap, _ in ENVELOPE_COMPONENTS
                  if kind == "fixed" and cap}
    # round 192：每個 top-level 組件的**有效總上限**＝機制上限（bytes/fixed）或
    # COMPONENT_TOTAL_CAPS 的總上限（count-based 分組），兩者取較大者（trace＝96 MiB）。
    total_caps: dict[str, int] = {name: cap for name, kind, cap, _ in ENVELOPE_COMPONENTS
                                  if kind in ("bytes", "fixed") and cap}
    total_caps.update(COMPONENT_TOTAL_CAPS)
    components: list[dict[str, Any]] = []
    unaccounted: list[str] = []
    overrun: dict[str, dict[str, int]] = {}
    # round 883：子目錄子上限（SUBDIR_TOTAL_CAPS）——top-level 總限量不到
    # trace/projects 這種「總限內但子上限外」的增長，這裡單獨量、單獨點名。
    sub_overrun: dict[str, dict[str, int]] = {}
    if r.is_dir():
        for entry in sorted(r.iterdir(), key=lambda p: p.name):
            if entry.name in known:
                comp = {"name": entry.name, "bytes": _tree_size(entry)}
                cap = total_caps.get(entry.name)
                if cap is not None and comp["bytes"] > cap:
                    overrun[entry.name] = {"bytes": comp["bytes"], "cap_bytes": cap}
                components.append(comp)
            else:
                unaccounted.append(entry.name)
        for rel, cap in sorted(SUBDIR_TOTAL_CAPS.items()):
            sub = r / rel
            if not sub.exists():
                continue
            b = _tree_size(sub)
            if b > cap:
                sub_overrun[rel] = {"bytes": b, "cap_bytes": cap}
    fixed_overrun = {name: v for name, v in overrun.items() if name in fixed_caps}
    byte_caps_sum = sum(b for _, kind, b, _ in ENVELOPE_COMPONENTS
                        if kind in ("bytes", "fixed") and b)
    all_caps_sum = sum(total_caps.values())
    return {
        "components": components,
        "unaccounted": unaccounted,
        "accounting_complete": not unaccounted,
        "overrun": overrun,
        "sub_overrun": sub_overrun,
        "sub_within_caps": not sub_overrun,
        "within_caps": not overrun and not sub_overrun,
        "fixed_overrun": fixed_overrun,
        "fixed_within_caps": not fixed_overrun,
        "byte_caps_sum": byte_caps_sum,
        "byte_caps_sum_within_envelope": byte_caps_sum <= STABLE_ENVELOPE_BYTES,
        "all_caps_sum": all_caps_sum,
        "all_caps_sum_within_envelope": all_caps_sum <= STABLE_ENVELOPE_BYTES,
    }

#: 自動 gc 的守門參數（零設定：沒有這些參數也要安全）。
AUTO_GC_MIN_INTERVAL_S = 3600.0   # 頻率限制：同一台機器至多每小時真跑一次
AUTO_GC_BUDGET_S = 30.0           # 時間預算：一次自動 gc 最多佔住多久（超過就停在安全點）
AUTO_GC_ORPHAN_GRACE_S = 60.0     # 孤立物件寬限期：自動 gc 不清理 60s 內剛建立的 blob，防併發寫入競態
AUTO_GC_LOCK_NAME = "gc.lock"
AUTO_GC_LAST_NAME = "gc_last.json"
AUTO_GC_REPORT_NAME = "gc_report.json"
AUTO_GC_GROWTH_LOG_NAME = "growth.jsonl"


def _file_size(p: pathlib.Path) -> int:
    try:
        return p.lstat().st_size if not p.is_symlink() else 0
    except OSError:
        return 0


def _tree_size(p: pathlib.Path) -> int:
    if not p.exists():
        return 0
    if p.is_file() or p.is_symlink():
        return _file_size(p)
    total = 0
    for root, _dirs, files in os.walk(p, followlinks=False):
        for f in files:
            try:
                st = os.lstat(os.path.join(root, f))
                total += st.st_size
            except OSError:
                pass
    return total


def _sweep_to_target(
    obj_root: pathlib.Path,
    keep_shas: set[str],
    redundant_live: set[str],
    target_bytes: int,
    *,
    dry_run: bool,
    budget: _Budget | None = None,
    excluded_shas: set[str] | None = None,
    structural_shas: set[str] | None = None,
    file_shas: set[str] | None = None,
    latest_file_shas: set[str] | None = None,
    first_seen_order: dict[str, int] | None = None,
    referenced_shas: set[str] | None = None,
    grace_protected_shas: set[str] | None = None,
    defer_delete_shas: set[str] | None = None,
) -> dict[str, Any]:
    """把版本庫壓到 `target_bytes` 以下（2026-10-28 Axis 2；2026-11-26 強化）。

    預設（呼叫端將所有鏈引用 sha 放入 `structural_shas` 且 `redundant_live=set()`）：
    只允許回收未被任何簽章鏈引用的物件；若受鏈引用的物件總大小仍超出 `target_bytes`，
    絕不刪除它們，回報 `budget_unmet=True` 與 `referenced_bytes_held`。

    僅當呼叫端明確啟用 `--allow-breaking-chain-references` 時，非結構性鏈引用物件才進入
    候選（依 `defer_delete_shas` 延後至呼叫端先簽寫 `objects_evicted` 事件後再刪除）。
    """
    excluded = excluded_shas or set()
    structural = (
        structural_shas
        if structural_shas is not None
        else (keep_shas - redundant_live)
    )
    files_set = file_shas or set()
    latest_set = latest_file_shas or set()
    order_map = first_seen_order or {}
    ref_set = referenced_shas if referenced_shas is not None else keep_shas
    grace_set = grace_protected_shas or set()
    defer_set = defer_delete_shas or set()
    cands: list[tuple[int, int, int, int, pathlib.Path]] = []
    total = 0          # 整個版本庫（含硬底，排除第一階段已刪孤兒）的位元組數
    hard_keep = 0      # 硬底位元組（本機制不可回收）
    ref_held = 0       # 仍留在版本庫中、受簽章鏈引用的物件位元組數
    if obj_root.is_dir():
        for sub in sorted(obj_root.iterdir()):
            if not sub.is_dir():
                continue
            for bf in sorted(sub.iterdir()):
                sha = bf.name
                if sha in excluded:
                    continue
                try:
                    st = bf.stat()
                    sz = st.st_size
                except OSError:
                    continue
                total += sz
                if sha in ref_set:
                    ref_held += sz
                if sha in grace_set:
                    hard_keep += sz
                    continue
                if sha in structural and sha not in redundant_live:
                    hard_keep += sz
                    continue
                # 0＝工作區冗餘或孤兒（先回收，零損失）
                # 1＝已被覆寫的舊檔案版本（次優先回收，內容轉 UNKNOWN）
                # 2＝最新檔案版本（可回退工作區或轉 UNKNOWN）
                # 3＝步驟 I/O／提示內容 blob
                if sha in redundant_live or sha not in keep_shas:
                    rank = 0
                elif sha in files_set and sha not in latest_set:
                    rank = 1
                elif sha in files_set:
                    rank = 2
                else:
                    rank = 3
                cands.append((rank, order_map.get(sha, 0), st.st_mtime_ns, sz, bf))
    cands.sort(key=lambda t: (t[0], t[1], t[2]))
    freed = 0
    removed = 0
    aborted = False
    remaining = total
    deferred_evictions: list[tuple[str, pathlib.Path, int]] = []
    for _rank, _ord, _mts, sz, bf in cands:
        if remaining <= target_bytes:
            break
        if budget is not None and budget.expired():
            aborted = True
            break
        sha = bf.name
        if sha in defer_set:
            deferred_evictions.append((sha, bf, sz))
            remaining -= sz
            freed += sz
            removed += 1
            if sha in ref_set:
                ref_held -= sz
            continue
        b, c = _remove_path(bf, dry_run=dry_run)
        remaining -= b
        freed += b
        removed += c
        if c > 0 and sha in ref_set:
            ref_held -= b
    if not dry_run and obj_root.is_dir():
        for sub in sorted(obj_root.iterdir()):
            with contextlib.suppress(OSError):
                if sub.is_dir() and not any(sub.iterdir()):
                    sub.rmdir()
    out: dict[str, Any] = {
        "target_bytes": target_bytes,
        "bytes_freed": freed,
        "files_removed": removed,
        "bytes_remaining": remaining,
        "target_reached": remaining <= target_bytes,
        "budget_unmet": remaining > target_bytes,
        "hard_keep_bytes": hard_keep,
        "referenced_bytes_held": max(0, ref_held),
        "aborted": aborted,
    }
    if deferred_evictions:
        out["_deferred_evictions"] = deferred_evictions
    return out


def _remove_path(p: pathlib.Path, *, dry_run: bool) -> tuple[int, int]:
    """回傳 `(釋放位元組數, 刪除檔案數)`。

    誠實約束（round 826 發現①）：只計「確實消失」的位元組。刪除失敗（unlink/rmtree
    被 OSError 吞掉）⇒ 回傳 `(0, 0)`，寧少報、下次 gc 再收斂，絕不高估 freed
    而誤報 target_reached（872M 實測首跑曾高估 7,527,563 B）。
    """
    if not p.exists() and not p.is_symlink():
        return 0, 0
    if p.is_file() or p.is_symlink():
        sz = _file_size(p)
        if not dry_run:
            with contextlib.suppress(OSError):
                p.unlink(missing_ok=True)
            if p.exists() or p.is_symlink():
                return 0, 0  # unlink 失敗：不計入 freed
        return sz, 1
    sz, count = 0, 0
    for root, _dirs, files in os.walk(p, followlinks=False):
        for f in files:
            count += 1
            with contextlib.suppress(OSError):
                sz += os.lstat(os.path.join(root, f)).st_size
    if not dry_run:
        for q in (p, *p.rglob("*")):
            if not q.is_symlink():
                with contextlib.suppress(OSError):
                    q.chmod(0o700)
        shutil.rmtree(p, ignore_errors=True)
        if p.exists() or p.is_symlink():
            return 0, 0  # rmtree 未清乾淨：不計入 freed
    return sz, max(1, count)


def _sealed_volume_meta(p: pathlib.Path) -> tuple[int, int, int] | None:
    """封印卷（明文或 .gz）→ (first_seq, last_seq, bytes)。尾行是 seal 筆，
    其 payload 帶 first_seq/last_seq（Phase A 封印語義）；讀不出 ⇒ None（跳過，不刪）。"""
    try:
        if p.name.endswith(".gz"):
            import gzip
            with gzip.open(p, "rt", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        else:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        lines = [x for x in lines if x.strip()]
        if len(lines) < 2:
            return None
        seal = json.loads(lines[-1])
        pl = seal.get("payload") or {}
        fs, ls = pl.get("first_seq"), pl.get("last_seq")
        if fs is None or ls is None:
            fs, ls = int(json.loads(lines[0]).get("seq", 1)), int(seal.get("seq", 1))
        return int(fs), int(ls), _file_size(p)
    except Exception:  # noqa: BLE001——讀不出的卷不回收（fail-open），原因記上報表
        return None


def _reclaim_sealed_volumes_to_target(
    proj_root: pathlib.Path,
    target_bytes: int,
    current_bytes: int,
    *,
    keep_recent_volumes: int = DEFAULT_KEEP_SET_ASIDE,
    dry_run: bool = False,
    budget: _Budget | None = None,
) -> dict[str, Any]:
    """L3 預算回收（DECISION_20261103 §3.4；Phase C）。僅在「有明確預算且 objects
    回收後仍超」時由 `compact_trace` 呼叫——無預算 ⇒ 本函數不執行（零刪除，C5）。

    跨專案按 mtime 最舊封印卷優先回收；**絕不動**活動卷、卷 1（創世）、每專案最近
    `keep_recent_volumes` 卷（鏡 `DEFAULT_KEEP_SET_ASIDE=3`）。每筆回收先簽一筆
    `volume_reclaimed`（卷名、first_seq–last_seq、位元組、預算）上該專案活動鏈，
    再刪卷；簽章失敗（如混簽章鏈 MixedSignerRefused）⇒ 還原已刪檔案、跳過該卷——
    沒有無簽章的回收（§3.4：回收動作本身入鏈記責）。回收後 `verify` 對缺卷區間
    報 UNKNOWN（Phase A 語義，本函數不改裁定出口）。
    同號雙胞胎（明文+.gz 共存半殘態）必須以卷號為單位**全數**移除，不得殘留任一檔；
    保護窗亦以不重複卷號計，不因雙胞胎縮小保護窗。
    """
    from .trace.recorder import Recorder, _volume_num

    cands: list[tuple[int, str, pathlib.Path, int, list[pathlib.Path]]] = []
    for pdir in sorted(proj_root.iterdir()):
        if not pdir.is_dir():
            continue
        num_to_files: dict[int, list[pathlib.Path]] = {}
        for q in pdir.iterdir():
            if not q.is_file():
                continue
            vnum = _volume_num(q.name)
            if vnum is not None:
                num_to_files.setdefault(vnum, []).append(q)
        distinct_nums = sorted(num_to_files.keys())
        if len(distinct_nums) <= keep_recent_volumes:
            continue
        protected = {1} | set(distinct_nums[-keep_recent_volumes:])
        for num in distinct_nums:
            if num in protected:
                continue
            files = num_to_files[num]
            mtimes = []
            for f in files:
                with contextlib.suppress(OSError):
                    mtimes.append(f.stat().st_mtime_ns)
            mtime = min(mtimes) if mtimes else 0
            cands.append((mtime, pdir.name, pdir, num, files))
    cands.sort(key=lambda t: (t[0], t[1]))

    actual: list[dict[str, Any]] = []
    would: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    freed = 0
    for _mtime, _pname, pdir, _num, files in cands:
        if current_bytes - freed <= target_bytes:
            break
        primary = next((f for f in files if f.name.endswith(".ndjson")), files[0])
        if budget is not None and budget.expired():
            skipped.append({"volume": primary.name, "why": "budget_expired"})
            continue
        meta = _sealed_volume_meta(primary)
        if meta is None:
            # 若 primary 讀不出，嘗試同卷其他檔（如 .gz）
            for alt in files:
                if alt != primary:
                    meta = _sealed_volume_meta(alt)
                    if meta is not None:
                        primary = alt
                        break
        if meta is None:
            skipped.append({"volume": primary.name, "why": "unreadable_volume"})
            continue
        fs, ls, _ = meta
        vol_total_size = sum(_file_size(f) for f in files)
        if dry_run:
            would.append({"volume": primary.name, "first_seq": fs, "last_seq": ls, "bytes": vol_total_size})
            freed += vol_total_size
            continue
        payload = {"schema": "vacant-trace/1", "volume": primary.name,
                   "first_seq": fs, "last_seq": ls, "bytes": vol_total_size,
                   "reason": "budget", "target_bytes": target_bytes}
        rec = Recorder(pdir, root=proj_root.parent)
        rec.dir = pdir
        rec.chain_path = pdir / "chain.ndjson"
        rec.state_path = pdir / "state.json"
        with rec._lock():
            backed: list[tuple[pathlib.Path, bytes]] = []
            try:
                for f in files:
                    backed.append((f, f.read_bytes()))
                for f in files:
                    f.unlink()
                try:
                    rec._append("volume_reclaimed", payload)
                except Exception:  # noqa: BLE001——簽不成 ⇒ 還原全部檔案（fail-open）
                    for f, data in backed:
                        f.write_bytes(data)
                    skipped.append({"volume": primary.name, "why": "signing_refused"})
                    continue
            except OSError as e:
                for f, data in backed:
                    if not f.exists():
                        f.write_bytes(data)
                skipped.append({"volume": primary.name, "why": f"unlink_failed: {e.__class__.__name__}"})
                continue
        freed += vol_total_size
        actual.append({"volume": primary.name, "first_seq": fs, "last_seq": ls, "bytes": vol_total_size})
    return {"volumes_reclaimed": len(actual), "reclaimed_volumes": actual,
            "would_reclaim": would, "skipped_volumes": skipped,
            "bytes_freed": freed if not dry_run else 0}


def _index_base_sha(blobs: W.Blobs, idx_sha: str | None) -> str | None:
    """若 `idx_sha` 是差異索引，回傳它指向的關鍵幀 `base` sha256。"""
    if not idx_sha or ":" in idx_sha or not blobs.has(idx_sha):
        return None
    try:
        raw = json.loads(blobs.get(idx_sha))
        if isinstance(raw, dict) and "" in raw and isinstance(raw[""], dict):
            base = raw[""].get("base")
            return str(base) if isinstance(base, str) else None
    except (OSError, ValueError):
        return None
    return None


def _load_project_index(
    blobs: W.Blobs,
    idx_sha: str | None,
    _base_cache: dict[str, dict[str, W.Entry]] | None = None,
) -> W.Index:
    if not idx_sha or ":" in idx_sha or not blobs.has(idx_sha):
        return {}
    try:
        raw = json.loads(blobs.get(idx_sha))
        if not isinstance(raw, dict):
            return {}
        if "" not in raw:
            out = {str(k): W.Entry.from_json(v) for k, v in raw.items()}
            if _base_cache is not None:
                _base_cache[idx_sha] = out
            return dict(out)
        meta = raw[""]
        base_sha = meta.get("base")
        if not isinstance(base_sha, str) or not blobs.has(base_sha):
            return {}
        if _base_cache is not None and base_sha in _base_cache:
            out = dict(_base_cache[base_sha])
        else:
            base_raw = json.loads(blobs.get(base_sha))
            if not isinstance(base_raw, dict) or "" in base_raw:
                return {}
            base_entries = {str(k): W.Entry.from_json(v) for k, v in base_raw.items()}
            if _base_cache is not None:
                _base_cache[base_sha] = base_entries
            out = dict(base_entries)
        for d in meta.get("del") or []:
            out.pop(str(d), None)
        for k, v in raw.items():
            if k != "":
                out[str(k)] = W.Entry.from_json(v)
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return {}


class _Budget:
    """一次 gc 的時間預算。`expired()` 為真時各 `compact_*` 在下一個迴圈邊界停下；
    已刪的檔案都停在安全點（簽章鏈引用的 blob 永不刪），所以中途停下也是合法的。"""

    def __init__(self, deadline: float | None):
        self.deadline = deadline

    def expired(self) -> bool:
        return self.deadline is not None and time.time() >= self.deadline


def _atomic_write_json(path: pathlib.Path, obj: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _is_blob_sha(v: Any) -> bool:
    """純 64 碼小寫十六進位 sha256（排除 link:/big:/secret: 前綴與畸形字串）。"""
    return isinstance(v, str) and len(v) == 64 and ":" not in v and all(c in "0123456789abcdef" for c in v)


def _iter_chain_files(pdir: pathlib.Path) -> list[pathlib.Path]:
    """列舉專案所有殘存封印卷（按卷號排序）＋活動卷 `chain.ndjson`。"""
    vols: list[tuple[int, pathlib.Path]] = []
    if pdir.is_dir():
        for q in pdir.iterdir():
            if q.is_file() and q.name.startswith("chain-"):
                stem = q.name.removeprefix("chain-")
                if stem.endswith(".ndjson.gz"):
                    num_str = stem.removesuffix(".ndjson.gz")
                elif stem.endswith(".ndjson"):
                    num_str = stem.removesuffix(".ndjson")
                else:
                    continue
                if num_str.isdigit():
                    vols.append((int(num_str), q))
    vols.sort(key=lambda x: x[0])
    out = [q for _, q in vols]
    active = pdir / "chain.ndjson"
    if active.is_file():
        out.append(active)
    return out


def _read_chain_events(chain_files: list[pathlib.Path]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for cf in chain_files:
        with contextlib.suppress(OSError, EOFError, zlib.error):
            if cf.name.endswith(".gz"):
                import gzip
                with gzip.open(cf, "rt", encoding="utf-8", errors="replace") as gz_f:
                    lines = gz_f.readlines()
            else:
                lines = cf.read_text(encoding="utf-8", errors="replace").splitlines()
            for ln in lines:
                if not ln.strip():
                    continue
                with contextlib.suppress(ValueError):
                    row = json.loads(ln)
                    if isinstance(row, dict):
                        events.append({"seq": row.get("seq", 0), "type": row.get("type"),
                                       **(row.get("payload") or {})})
    return events


def _collect_event_direct_refs(
    e: dict[str, Any],
    blobs: W.Blobs,
    *,
    seen_payload_blobs: set[str] | None = None,
) -> tuple[list[tuple[str, str]], list[tuple[str, str]], list[tuple[str, str]]]:
    """從單一事件抽出 `(必須在庫的直接 blob [(sha, field)], 索引 blob [(sha, field)], 變更前/附帶 sha [(sha, field)])`。

    涵蓋全部事件類型：step、unrecorded_change、checkpoint_restore、prompt、transcript、
    coverage（baseline＋rescanned）、session_closed、source_snapshot（pages）、source_fetch（sha256）、
    source_check、以及溢出到 `payload_blob`/`writes_blob`/`reads_blob`/`changes_blob` 的內容。"""
    direct: list[tuple[str, str]] = []
    indices: list[tuple[str, str]] = []
    before_shas: list[tuple[str, str]] = []
    seen_pb = seen_payload_blobs if seen_payload_blobs is not None else set()
    t = e.get("type")

    # 通用溢出 blob（_fit 寫出的 payload_blob / writes_blob / reads_blob / changes_blob）
    for bk in ("payload_blob", "writes_blob", "reads_blob", "changes_blob"):
        bv = e.get(bk)
        if _is_blob_sha(bv):
            direct.append((bv, bk))

    pb = e.get("payload_blob")
    if _is_blob_sha(pb) and pb not in seen_pb and blobs.has(pb):
        seen_pb.add(pb)
        with contextlib.suppress(OSError, ValueError):
            inner = json.loads(blobs.get(pb))
            if isinstance(inner, dict):
                sub_e = {"type": t, **inner}
                d2, i2, b2 = _collect_event_direct_refs(sub_e, blobs, seen_payload_blobs=seen_pb)
                direct.extend(d2)
                indices.extend(i2)
                before_shas.extend(b2)

    if t == "step":
        for k in ("input_blob", "output_blob"):
            v = e.get(k)
            if _is_blob_sha(v):
                direct.append((v, k))
        for k in ("pre_index", "post_index"):
            v = e.get(k)
            if _is_blob_sha(v):
                indices.append((v, k))
        reads = list(e.get("reads") or [])
        rb = e.get("reads_blob")
        if _is_blob_sha(rb) and blobs.has(rb):
            with contextlib.suppress(OSError, ValueError):
                loaded_r = json.loads(blobs.get(rb))
                if isinstance(loaded_r, list):
                    reads = loaded_r
        for r in reads:
            if isinstance(r, dict) and _is_blob_sha(r.get("blob")):
                direct.append((r["blob"], "reads.blob"))
        writes = list(e.get("writes") or [])
        wb = e.get("writes_blob")
        if _is_blob_sha(wb) and blobs.has(wb):
            with contextlib.suppress(OSError, ValueError):
                loaded_w = json.loads(blobs.get(wb))
                if isinstance(loaded_w, list):
                    writes = loaded_w
        for w in writes:
            if isinstance(w, dict):
                if _is_blob_sha(w.get("after")):
                    direct.append((w["after"], "writes.after"))
                if _is_blob_sha(w.get("before")):
                    before_shas.append((w["before"], "writes.before"))
    elif t == "unrecorded_change":
        for k in ("before_index", "after_index"):
            v = e.get(k)
            if _is_blob_sha(v):
                indices.append((v, k))
        changes = list(e.get("changes") or [])
        cb = e.get("changes_blob")
        if _is_blob_sha(cb) and blobs.has(cb):
            with contextlib.suppress(OSError, ValueError):
                loaded_c = json.loads(blobs.get(cb))
                if isinstance(loaded_c, list):
                    changes = loaded_c
        for ch in changes:
            if isinstance(ch, dict):
                if _is_blob_sha(ch.get("after")):
                    direct.append((ch["after"], "changes.after"))
                if _is_blob_sha(ch.get("before")):
                    before_shas.append((ch["before"], "changes.before"))
    elif t == "checkpoint_restore":
        tidx = e.get("target_index")
        if _is_blob_sha(tidx):
            indices.append((tidx, "target_index"))
        for ch in e.get("changes") or []:
            if isinstance(ch, dict):
                if _is_blob_sha(ch.get("after")):
                    direct.append((ch["after"], "changes.after"))
                if _is_blob_sha(ch.get("before")):
                    before_shas.append((ch["before"], "changes.before"))
    elif t == "prompt":
        tb = e.get("text_blob")
        if _is_blob_sha(tb):
            direct.append((tb, "text_blob"))
    elif t == "subagent":
        for k in ("task_blob", "report_blob"):
            v = e.get(k)
            if _is_blob_sha(v):
                direct.append((v, k))
    elif t == "step_start":
        v = e.get("input_blob")
        if _is_blob_sha(v):
            direct.append((v, "input_blob"))
    elif t in ("review", "ended"):
        deliv = e.get("delivery")
        if isinstance(deliv, dict):
            for k in ("md_blob", "json_blob"):
                v = deliv.get(k)
                if _is_blob_sha(v):
                    direct.append((v, f"delivery.{k}"))
    elif t == "transcript":
        for k in ("blob", "sha256", "transcript_blob"):
            v = e.get(k)
            if _is_blob_sha(v):
                direct.append((v, k))
    elif t == "coverage":
        for subk in ("baseline", "rescanned"):
            sub = e.get(subk)
            if isinstance(sub, dict) and _is_blob_sha(sub.get("index")):
                indices.append((sub["index"], f"{subk}.index"))
    elif t == "session_closed":
        fidx = e.get("final_index")
        if _is_blob_sha(fidx):
            indices.append((fidx, "final_index"))
    elif t == "source_snapshot":
        pages = e.get("pages")
        if isinstance(pages, dict):
            for u, sha in pages.items():
                if _is_blob_sha(sha):
                    direct.append((sha, f"pages[{u}]"))
    elif t == "source_fetch":
        sha = e.get("sha256")
        if _is_blob_sha(sha):
            direct.append((sha, "sha256"))
    elif t == "source_check":
        pages = e.get("pages")
        if isinstance(pages, dict):
            for u, sha in pages.items():
                if _is_blob_sha(sha):
                    direct.append((sha, f"pages[{u}]"))
        for cl in e.get("claims") or []:
            if isinstance(cl, dict):
                src = cl.get("source")
                if isinstance(src, dict):
                    for k in ("blob", "sha256"):
                        if _is_blob_sha(src.get(k)):
                            direct.append((src[k], f"claims.source.{k}"))
    return direct, indices, before_shas


def collect_project_blob_refs(
    pdir: pathlib.Path,
    blobs: W.Blobs,
    *,
    base_cache: dict[str, dict[str, W.Entry]] | None = None,
) -> dict[str, Any]:
    """掃描單一專案的全部簽章鏈卷、`state.json` 與 `egress.jsonl`，回傳所有被引用的物件集合。

    回傳：
      - `expected_store_refs`: `{sha: [{"seq", "type", "field"}, ...]}`（必須存在於 `objects/` 的物件）
      - `index_shas`: 被引用的所有索引與差異基底索引 sha
      - `index_file_refs`: `{sha: [{"index", "path"}, ...]}`（索引內指向的工作區檔案版本）
      - `before_shas`: `writes/changes` 裡的 `before` sha 集合
      - `all_shas`: 上述全部被引用 sha 的聯集（GC 保護集）
      - `workspace`: 專案工作區路徑（若找得到且存在）
    """
    expected: dict[str, list[dict[str, Any]]] = {}
    index_shas: set[str] = set()
    index_file_refs: dict[str, list[dict[str, Any]]] = {}
    before_shas: set[str] = set()
    evicted_refs: dict[str, dict[str, Any]] = {}
    ws_path: pathlib.Path | None = None

    def _add_expected(sha: str, seq: int, etype: str, field: str) -> None:
        lst = expected.setdefault(sha, [])
        if len(lst) < 8:
            lst.append({"seq": seq, "type": etype, "field": field})

    def _add_index(sha: str, seq: int, etype: str, field: str) -> None:
        _add_expected(sha, seq, etype, field)
        cur: str | None = sha
        seen_chain: set[str] = set()
        while cur and _is_blob_sha(cur) and cur not in seen_chain:
            seen_chain.add(cur)
            index_shas.add(cur)
            base = _index_base_sha(blobs, cur)
            if base and _is_blob_sha(base):
                _add_expected(base, seq, etype, f"{field}.base")
                cur = base
            else:
                break

    with contextlib.suppress(OSError, ValueError):
        pmeta = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
        if isinstance(pmeta, dict) and pmeta.get("workspace"):
            cand = pathlib.Path(str(pmeta["workspace"]))
            if cand.is_dir():
                ws_path = cand

    with contextlib.suppress(OSError, ValueError):
        st = json.loads((pdir / "state.json").read_text(encoding="utf-8"))
        if isinstance(st, dict):
            if ws_path is None and st.get("workspace"):
                cand = pathlib.Path(str(st["workspace"]))
                if cand.is_dir():
                    ws_path = cand
            for k in ("last_index", "index_key"):
                v = st.get(k)
                if _is_blob_sha(v):
                    _add_index(v, 0, "state", k)
            for pend_map in (st.get("pending"), st.get("open")):
                for pend in (pend_map or {}).values():
                    if isinstance(pend, dict):
                        for k in ("pre_index", "bound_index"):
                            v = pend.get(k)
                            if _is_blob_sha(v):
                                _add_index(v, 0, "state.pending", k)
                        ib = pend.get("input_blob")
                        if _is_blob_sha(ib):
                            _add_expected(ib, 0, "state.pending", "input_blob")

    chain_files = _iter_chain_files(pdir)
    events = _read_chain_events(chain_files)
    for e in events:
        t = str(e.get("type") or "")
        seq_num = int(e.get("seq") or 0)
        if t == "trace_genesis" and ws_path is None and e.get("workspace"):
            cand = pathlib.Path(str(e["workspace"]))
            if cand.is_dir():
                ws_path = cand
        if t == "objects_evicted":
            pb = e.get("payload_blob")
            if _is_blob_sha(pb):
                _add_expected(pb, seq_num, t, "payload_blob")
            ev_shas = list(e.get("evicted_shas") or [])
            ev_reason = e.get("reason") or "explicit_gc"
            ev_trigger = e.get("trigger")
            if _is_blob_sha(pb) and blobs.has(pb):
                with contextlib.suppress(OSError, ValueError):
                    inner = json.loads(blobs.get(pb))
                    if isinstance(inner, dict):
                        ev_shas.extend(inner.get("evicted_shas") or [])
                        ev_reason = inner.get("reason") or ev_reason
                        ev_trigger = inner.get("trigger") or ev_trigger
            for esha in ev_shas:
                if _is_blob_sha(esha):
                    evicted_refs[esha] = {
                        "seq": seq_num,
                        "reason": ev_reason,
                        "trigger": ev_trigger,
                    }
            continue
        direct, idxs, befores = _collect_event_direct_refs(e, blobs)
        for sha, fld in direct:
            _add_expected(sha, seq_num, t, fld)
        for sha, fld in idxs:
            _add_index(sha, seq_num, t, fld)
        for sha, _fld in befores:
            before_shas.add(sha)

    # 未進鏈的網路出口紀錄（egress.jsonl）：先存進 objects/ 再由 ingest_egress 上鏈
    eg_path = pdir / "egress.jsonl"
    if eg_path.is_file():
        with contextlib.suppress(OSError):
            for ln in eg_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not ln.strip():
                    continue
                with contextlib.suppress(ValueError):
                    row = json.loads(ln)
                    if isinstance(row, dict) and _is_blob_sha(row.get("sha256")):
                        _add_expected(row["sha256"], 0, "egress_log", "sha256")

    # 展開所有已存在於版本庫的索引，收集它們指向的檔案 sha
    bc = base_cache if base_cache is not None else {}
    for idx_sha in sorted(index_shas):
        idx = _load_project_index(blobs, idx_sha, bc)
        for rel, ent in idx.items():
            if _is_blob_sha(ent.sha256):
                lst = index_file_refs.setdefault(ent.sha256, [])
                if len(lst) < 4:
                    lst.append({"index": idx_sha, "path": rel})

    all_shas = set(expected) | set(index_file_refs) | before_shas
    return {
        "expected_store_refs": expected,
        "index_shas": index_shas,
        "index_file_refs": index_file_refs,
        "before_shas": before_shas,
        "evicted_refs": evicted_refs,
        "all_shas": all_shas,
        "workspace": ws_path,
    }


def referenced_trace_blobs(root: pathlib.Path | None = None) -> set[str]:
    """回傳 `$VACANT_HOME/trace/projects/*` 底下所有簽章鏈引用的 blob sha256 聯集。"""
    sroot = _resolve_state_dir(root)
    troot = sroot / "trace"
    pdir = troot / "projects"
    if not pdir.is_dir():
        return set()
    blobs = W.Blobs(troot / "objects")
    base_cache: dict[str, dict[str, W.Entry]] = {}
    out: set[str] = set()
    for proj in sorted(x for x in pdir.iterdir() if x.is_dir()):
        out |= collect_project_blob_refs(proj, blobs, base_cache=base_cache)["all_shas"]
    return out


def verify_trace_objects(
    root: pathlib.Path | None = None,
    *,
    project_dir: pathlib.Path | None = None,
    objects_root: pathlib.Path | None = None,
    verify_hashes: bool = False,
) -> dict[str, Any]:
    """核對簽章鏈引用的所有內容定址物件是否仍在 `trace/objects/` 裡（2026-11-26 強化）。

    對應獨立稽核發現（s43/c_verify 有 16 個被鏈引用的物件被舊版 GC 刪掉）：
    - `missing`：事件直接引用（`input_blob`/`output_blob`/`text_blob`/`transcript`/`source_snapshot` `pages`/
      `source_fetch` `sha256`/`reads.blob`/`writes.after`/`changes.after`/索引檔與差異基底/`payload_blob` 等）
      但已不在 `objects/` 的物件。任一筆缺失 ⇒ `ok=False`。
    - `corrupt`（`verify_hashes=True` 時檢查）：在 `objects/` 裡但位元組 sha256 對不上檔名。
    - `unmaterializable_index_entries`：索引裡指向的檔案版本既不在 `objects/`、也不與工作區原檔吻合
      （誠實報告；在 store-on-change 下，從未修改且事後在工作區被改掉的初始檔版本原本就不落盤）。
    """
    if project_dir is not None:
        pdirs = [pathlib.Path(project_dir)]
        obj_root = pathlib.Path(objects_root) if objects_root is not None else (
            pathlib.Path(project_dir).parent.parent / "objects"
        )
    else:
        sroot = _resolve_state_dir(root)
        troot = sroot / "trace"
        obj_root = pathlib.Path(objects_root) if objects_root is not None else (troot / "objects")
        proj_root = troot / "projects"
        pdirs = sorted(x for x in proj_root.iterdir() if x.is_dir()) if proj_root.is_dir() else []

    blobs = W.Blobs(obj_root)
    base_cache: dict[str, dict[str, W.Entry]] = {}
    evicted: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    corrupt: list[dict[str, Any]] = []
    unmat: list[dict[str, Any]] = []
    projects_checked = 0
    referenced_total = 0
    present_total = 0

    for pdir in pdirs:
        if not pdir.is_dir():
            continue
        if not _iter_chain_files(pdir) and not (pdir / "state.json").is_file():
            continue
        projects_checked += 1
        info = collect_project_blob_refs(pdir, blobs, base_cache=base_cache)
        expected: dict[str, list[dict[str, Any]]] = info["expected_store_refs"]
        evicted_refs: dict[str, dict[str, Any]] = info.get("evicted_refs") or {}
        referenced_total += len(expected)
        for sha, refs in sorted(expected.items()):
            if not blobs.has(sha):
                if sha in evicted_refs:
                    ev_meta = evicted_refs[sha]
                    evicted.append({
                        "project": pdir.name,
                        "sha256": sha,
                        "refs": refs,
                        "status": "evicted by explicit GC",
                        "evicted_at_seq": ev_meta.get("seq"),
                        "reason": ev_meta.get("reason") or "explicit_gc",
                        "trigger": ev_meta.get("trigger"),
                    })
                else:
                    missing.append({"project": pdir.name, "sha256": sha, "refs": refs})
            else:
                present_total += 1
                if verify_hashes:
                    try:
                        blobs.get(sha)
                    except (OSError, ValueError) as exc:
                        corrupt.append({"project": pdir.name, "sha256": sha, "error": str(exc)})
        ws = info["workspace"]
        for sha, irefs in sorted(info["index_file_refs"].items()):
            if sha in expected or blobs.has(sha):
                continue
            if sha in evicted_refs:
                referenced_total += 1
                ev_meta = evicted_refs[sha]
                evicted.append({
                    "project": pdir.name,
                    "sha256": sha,
                    "refs": [
                        {"type": "index", "field": "index_file",
                         "index": ir["index"], "path": ir["path"]}
                        for ir in irefs
                    ],
                    "status": "evicted by explicit GC",
                    "evicted_at_seq": ev_meta.get("seq"),
                    "reason": ev_meta.get("reason") or "explicit_gc",
                    "trigger": ev_meta.get("trigger"),
                })
                continue
            live_ok = False
            if ws is not None:
                for ir in irefs:
                    src = ws / ir["path"]
                    with contextlib.suppress(OSError):
                        if src.is_file() and not src.is_symlink() and W._sha_file(src) == sha:
                            live_ok = True
                            break
            if not live_ok:
                unmat.append({"project": pdir.name, "sha256": sha,
                              "path": irefs[0]["path"], "index": irefs[0]["index"]})

    return {
        "ok": len(missing) == 0 and len(corrupt) == 0,
        "all_present": len(missing) == 0 and len(corrupt) == 0 and len(evicted) == 0,
        "projects_checked": projects_checked,
        "referenced_count": referenced_total,
        "present_count": present_total,
        "evicted_count": len(evicted),
        "missing_count": len(missing),
        "corrupt_count": len(corrupt),
        "evicted": evicted,
        "missing": missing,
        "corrupt": corrupt,
        "unmaterializable_index_entries": unmat,
    }


#: 單筆 `objects_evicted` 簽章事件最多列出的 sha256 數量（保持事件內聯在鏈上、不溢出至 payload_blob）。
MAX_EVICTED_PER_EVENT = 400


def _record_objects_evicted(
    proj_root: pathlib.Path,
    pdir: pathlib.Path,
    shas: list[str],
    sha_sizes: dict[str, int],
    *,
    triggers: list[str],
    target_bytes: int | None,
    keep_recent_steps: int | None,
) -> tuple[bool, list[dict[str, Any]], str | None]:
    """在 `pdir` 活動鏈上簽寫一或多筆 `objects_evicted` 事件（先簽再刪；失敗 ⇒ fail-closed 不刪）。"""
    from .trace.recorder import Recorder

    if not shas:
        return True, [], None
    rec = Recorder(pdir, root=proj_root.parent)
    rec.dir = pdir
    rec.chain_path = pdir / "chain.ndjson"
    rec.state_path = pdir / "state.json"
    refs: list[dict[str, Any]] = []
    try:
        with rec._lock():
            for i in range(0, len(shas), MAX_EVICTED_PER_EVENT):
                batch = shas[i:i + MAX_EVICTED_PER_EVENT]
                payload: dict[str, Any] = {
                    "schema": "vacant-trace/1",
                    "reason": "explicit_gc",
                    "trigger": triggers,
                    "evicted_shas": batch,
                    "count": len(batch),
                    "total_evicted": len(shas),
                    "bytes_evicted": sum(sha_sizes.get(s, 0) for s in batch),
                    "target_bytes": target_bytes,
                    "keep_recent_steps": keep_recent_steps,
                    "allow_breaking_chain_references": True,
                }
                ref = rec._append("objects_evicted", payload)
                refs.append({"project": pdir.name, "seq": ref["seq"], "hash": ref["hash"],
                             "count": len(batch)})
        return True, refs, None
    except Exception as exc:  # noqa: BLE001 — fail-closed：簽不成 ⇒ 不刪除該專案引用物件
        return False, refs, f"{type(exc).__name__}: {exc}"


def compact_trace(
    root: pathlib.Path | None = None,
    *,
    keep_recent_steps: int | None = None,
    prune_redundant_workspace_blobs: bool = True,
    max_age_days: float | None = None,
    keep_set_aside: int = DEFAULT_KEEP_SET_ASIDE,
    dry_run: bool = False,
    budget: _Budget | None = None,
    active_window_s: float | None = DEFAULT_ACTIVE_WINDOW_S,
    target_bytes: int | None = None,
    orphan_grace_s: float = 0.0,
    allow_breaking_chain_references: bool = False,
) -> dict[str, Any]:
    """清理 `$VACANT_HOME/trace/` 下未被引用的孤立物件與過期的擱置鏈，不動 `chain.ndjson` 與 `head.json`。

    2026-11-26 紀錄強化（預設零破壞鏈引用）：
    - 預設（`allow_breaking_chain_references=False`）：**絕不刪除任何被簽章鏈引用的物件**
      （包含事件直接引用的 `input_blob`／`output_blob`／`prompt`／`transcript`／`source_snapshot`／
      `source_fetch`／`source_check`／`reads`／`writes`／`changes`／`egress.jsonl`／`payload_blob`
      與其內容，以及任何鏈引用索引檔與索引內指向的檔案版本），**無論 `target_bytes`／
      `VACANT_TRACE_BUDGET_BYTES`／`keep_recent_steps`／`active_window_s` 為何**。
    - 預算壓力下只能回收真正未被引用的孤立物件；若受鏈引用的物件仍超出 `target_bytes`，
      回報 `budget_unmet: True` 與 `referenced_bytes_held`（不刪除任何引用物件）。
    - 僅當呼叫端明確傳入 `allow_breaking_chain_references=True`（CLI `--allow-breaking-chain-references`）
      時，才允許依 `keep_recent_steps`／`active_window_s`／`target_bytes` 驅逐非結構性鏈引用物件；
      每次實際驅逐前必先在所有受影響專案的簽章鏈上簽寫 `objects_evicted` 事件（列出每個被驅逐的
      sha256），簽章失敗則 fail-closed 拒絕刪除，使 `vacant trace verify --objects` 能明確區分
      「evicted by explicit GC」與未經說明的缺失。"""
    sroot = _resolve_state_dir(root)
    troot = sroot / "trace"
    obj_root = troot / "objects"
    proj_root = troot / "projects"
    if not troot.is_dir():
        # 必須與完整回傳同形（round 164：缺 `kept_blobs`/`aborted` 會讓 `vacant gc`
        # 的人類輸出在新狀態目錄上 KeyError）
        return {"bytes_freed": 0, "files_removed": 0, "projects_scanned": 0,
                "kept_blobs": 0, "aborted": False}

    blobs = W.Blobs(obj_root)
    keep_shas: set[str] = set()
    all_referenced_shas: set[str] = set()
    proj_all_refs: dict[pathlib.Path, set[str]] = {}
    proj_has_chain: dict[pathlib.Path, bool] = {}
    # 已被工作區原位檔案涵蓋、且從未在任何步驟被改寫的純重複檔案 sha256
    redundant_candidates: set[str] = set()
    # 2026-10-28 Axis 2：「工作區仍有 bit 相同原檔」的 blob（含活躍專案的）——
    # 僅在 allow_breaking_chain_references=True 下參與淘汰
    redundant_live: set[str] = set()
    must_keep_file_shas: set[str] = set()
    structural_shas: set[str] = set()
    latest_file_shas: set[str] = set()
    first_seen_order: dict[str, int] = {}
    projects_scanned = 0
    bytes_freed = 0
    files_removed = 0
    scan_aborted = False
    now = time.time()

    base_cache: dict[str, dict[str, W.Entry]] = {}

    def _keep_index(sha: str | None) -> None:
        if not sha or ":" in sha or sha in structural_shas:
            return
        keep_shas.add(sha)
        structural_shas.add(sha)
        base = _index_base_sha(blobs, sha)
        if base:
            keep_shas.add(base)
            structural_shas.add(base)

    def _note_file_sha(sha: str) -> None:
        keep_shas.add(sha)
        must_keep_file_shas.add(sha)
        first_seen_order.setdefault(sha, len(first_seen_order) + 1)

    def _note_io_sha(sha: str) -> None:
        keep_shas.add(sha)
        first_seen_order.setdefault(sha, len(first_seen_order) + 1)

    if proj_root.is_dir():
        for pdir in sorted(x for x in proj_root.iterdir() if x.is_dir()):
            if budget is not None and budget.expired():
                scan_aborted = True
                break
            projects_scanned += 1
            # 1) 清理過多的 chain.set-aside.*.ndjson
            set_asides = sorted(pdir.glob("chain.set-aside.*.ndjson"),
                                key=lambda p: p.stat().st_mtime if p.exists() else 0)
            drop_asides = set_asides[:-keep_set_aside] if keep_set_aside > 0 else set_asides
            if max_age_days is not None:
                cutoff = now - max_age_days * 86400.0
                for sa in set_asides:
                    with contextlib.suppress(OSError):
                        if sa not in drop_asides and sa.stat().st_mtime < cutoff:
                            drop_asides.append(sa)
            for sa in drop_asides:
                b, c = _remove_path(sa, dry_run=dry_run)
                bytes_freed += b
                files_removed += c
                stamp = sa.name.removeprefix("chain.set-aside.").removesuffix(".ndjson")
                for aux in (pdir / f"head.set-aside.{stamp}.json",
                            pdir / f"chain.set-aside.{stamp}.why.txt"):
                    b2, c2 = _remove_path(aux, dry_run=dry_run)
                    bytes_freed += b2
                    files_removed += c2

            # 完整收集該專案鏈（含索引與差異基底、state.json、egress.jsonl）引用的全部 sha
            proj_refs = collect_project_blob_refs(pdir, blobs, base_cache=base_cache)
            proj_all_refs[pdir] = proj_refs["all_shas"]
            proj_has_chain[pdir] = bool(_iter_chain_files(pdir))
            all_referenced_shas |= proj_refs["all_shas"]

            if not allow_breaking_chain_references:
                # 預設安全模式：所有被任一鏈引用的物件皆不可刪除（連同索引內檔案與硬底）。
                keep_shas |= proj_refs["all_shas"]
                structural_shas |= proj_refs["all_shas"]
                continue

            ws_path: pathlib.Path | None = None
            with contextlib.suppress(OSError, ValueError):
                pmeta = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
                if isinstance(pmeta, dict) and pmeta.get("workspace"):
                    cand_ws = pathlib.Path(str(pmeta["workspace"]))
                    if cand_ws.is_dir():
                        ws_path = cand_ws

            # 2) state.json 裡的現用索引一定要留（下一步增量掃描靠它們）
            active_indices: set[str] = set()
            latest_idx: str | None = None
            with contextlib.suppress(OSError, ValueError):
                st = json.loads((pdir / "state.json").read_text(encoding="utf-8"))
                if isinstance(st, dict):
                    if ws_path is None and st.get("workspace"):
                        cand_ws = pathlib.Path(str(st["workspace"]))
                        if cand_ws.is_dir():
                            ws_path = cand_ws
                    for k in ("last_index", "index_key"):
                        v = st.get(k)
                        if isinstance(v, str) and v:
                            _keep_index(v)
                            if k == "last_index":
                                active_indices.add(v)
                                latest_idx = v
                    for pend_map in (st.get("pending"), st.get("open")):
                        for pend in (pend_map or {}).values():
                            if isinstance(pend, dict):
                                for k in ("pre_index", "bound_index"):
                                    v = pend.get(k)
                                    if isinstance(v, str) and v:
                                        _keep_index(v)
                                        active_indices.add(v)
                                ib = pend.get("input_blob")
                                if isinstance(ib, str) and ib:
                                    keep_shas.add(ib)
                                    structural_shas.add(ib)

            # 支援分卷封印（DECISION_20261103 §3.3/§7 R2）：掃描全部殘存封印卷＋活動卷
            vols: list[tuple[int, pathlib.Path]] = []
            for q in pdir.iterdir():
                if q.is_file() and q.name.startswith("chain-"):
                    stem = q.name.removeprefix("chain-")
                    if stem.endswith(".ndjson.gz"):
                        num_str = stem.removesuffix(".ndjson.gz")
                    elif stem.endswith(".ndjson"):
                        num_str = stem.removesuffix(".ndjson")
                    else:
                        continue
                    if num_str.isdigit():
                        vols.append((int(num_str), q))
            vols.sort(key=lambda x: x[0])
            chain_files = [q for _, q in vols]
            active_chain = pdir / "chain.ndjson"
            if active_chain.is_file():
                chain_files.append(active_chain)

            if not chain_files:
                continue

            # round 72：活躍邊界（以鏈上活動的磁碟時間為準；與本檔其他 max_age 判斷同用 mtime）
            project_active = False
            if active_window_s is not None:
                last_activity = 0.0
                for f in chain_files:
                    with contextlib.suppress(OSError):
                        last_activity = max(last_activity, f.stat().st_mtime)
                for _name in ("state.json", "head.json"):
                    with contextlib.suppress(OSError):
                        last_activity = max(last_activity, (pdir / _name).stat().st_mtime)
                project_active = last_activity > 0 and (now - last_activity) < active_window_s

            events: list[dict[str, Any]] = []
            for cf in chain_files:
                with contextlib.suppress(OSError, EOFError, zlib.error):
                    if cf.name.endswith(".gz"):
                        import gzip
                        with gzip.open(cf, "rt", encoding="utf-8", errors="replace") as gz_f:
                            lines = gz_f.readlines()
                    else:
                        lines = cf.read_text(encoding="utf-8", errors="replace").splitlines()
                    for ln in lines:
                        if not ln.strip():
                            continue
                        with contextlib.suppress(ValueError):
                            row = json.loads(ln)
                            if isinstance(row, dict):
                                events.append({"seq": row.get("seq", 0), "type": row.get("type"),
                                               **(row.get("payload") or {})})

            # 找出初始索引、最後一則使用者提示的起點、以及保留視窗內的步驟與修改檔案版本
            initial_idx: str | None = None
            last_user_seq = -1
            step_events: list[dict[str, Any]] = []
            aux_index_events: list[tuple[int, str]] = []
            modified_paths: set[str] = set()
            do_sessions: dict[str, set[str]] = {}

            for e in events:
                t = e.get("type")
                seq_num = int(e.get("seq") or 0)
                if t == "trace_genesis" and ws_path is None and e.get("workspace"):
                    cand_ws = pathlib.Path(str(e["workspace"]))
                    if cand_ws.is_dir():
                        ws_path = cand_ws
                elif t == "session_seen" and e.get("do_run"):
                    a = e.get("actor") or {}
                    do_sessions.setdefault(str(e["do_run"]), set()).add(
                        f"{a.get('platform')}:{a.get('session')}"
                    )
                elif t == "prompt":
                    if str(e.get("source") or "user") in ("user", "vacant do"):
                        last_user_seq = max(last_user_seq, seq_num)
                elif t == "step":
                    step_events.append(e)
                    if initial_idx is None and isinstance(e.get("pre_index"), str):
                        initial_idx = e["pre_index"]
                    if isinstance(e.get("post_index"), str) and e["post_index"]:
                        latest_idx = e["post_index"]
                elif t == "unrecorded_change":
                    if initial_idx is None and isinstance(e.get("before_index"), str):
                        initial_idx = e["before_index"]
                    if isinstance(e.get("after_index"), str) and e["after_index"]:
                        latest_idx = e["after_index"]
                    for k in ("before_index", "after_index"):
                        v = e.get(k)
                        if isinstance(v, str) and v:
                            aux_index_events.append((seq_num, v))
                elif t == "coverage":
                    for subk in ("baseline", "rescanned"):
                        sub = e.get(subk)
                        if isinstance(sub, dict):
                            bidx = sub.get("index")
                            if isinstance(bidx, str) and bidx:
                                if subk == "baseline" and initial_idx is None:
                                    initial_idx = bidx
                                aux_index_events.append((seq_num, bidx))
                elif t == "session_closed" and isinstance(e.get("final_index"), str):
                    fidx = e["final_index"]
                    if fidx:
                        if initial_idx is None:
                            initial_idx = fidx
                        latest_idx = fidx
                        aux_index_events.append((seq_num, fidx))
                elif t == "checkpoint_restore":
                    tidx = e.get("target_index")
                    if isinstance(tidx, str) and tidx:
                        latest_idx = tidx
                        aux_index_events.append((seq_num, tidx))

            # 預設（keep_recent_steps is None）：保留整條鏈**全部**事件引用的物件（不以步數視窗刪除）。
            # 僅當呼叫端明確指定 keep_recent_steps=N 時，才按最近 N 步＋目前要求切視窗。
            if keep_recent_steps is None:
                kept_steps = {id(s): s for s in step_events}
                min_kept_seq = 0
            else:
                recent_steps = step_events[-keep_recent_steps:] if keep_recent_steps > 0 else []
                kept_steps = {id(s): s for s in recent_steps}
                if last_user_seq >= 0:
                    for s in step_events:
                        if int(s.get("seq") or 0) > last_user_seq:
                            kept_steps[id(s)] = s

                min_kept_seq = (
                    min(
                        (int(s.get("seq") or 0) for s in kept_steps.values()),
                        default=(max((int(e.get("seq") or 0) for e in events), default=0) + 1),
                    )
                    if len(step_events) > keep_recent_steps
                    else 0
                )
            kept_sessions = {
                str((s.get("actor") or {}).get("session") or "")
                for s in kept_steps.values()
            }
            kept_actors = {
                f"{(s.get('actor') or {}).get('platform')}:{(s.get('actor') or {}).get('session')}"
                for s in kept_steps.values()
            }
            for dr, sess_set in do_sessions.items():
                if sess_set & kept_actors:
                    kept_sessions.add(f"do:{dr}")

            if initial_idx:
                _keep_index(initial_idx)
                if min_kept_seq == 0:
                    active_indices.add(initial_idx)
            if latest_idx:
                _keep_index(latest_idx)
                active_indices.add(latest_idx)

            # 未進鏈的網路出口紀錄（egress.jsonl）：其 sha256 尚未上鏈也不可誤刪
            eg_path = pdir / "egress.jsonl"
            if eg_path.is_file():
                with contextlib.suppress(OSError):
                    for ln in eg_path.read_text(encoding="utf-8", errors="replace").splitlines():
                        if not ln.strip():
                            continue
                        with contextlib.suppress(ValueError):
                            row = json.loads(ln)
                            if isinstance(row, dict) and _is_blob_sha(row.get("sha256")):
                                keep_shas.add(row["sha256"])
                                structural_shas.add(row["sha256"])

            for e in events:
                t = e.get("type")
                seq_num = int(e.get("seq") or 0)
                # 來源快照／出口抓取／來源檢查與結構溢出 blob：整條鏈一律保護（含 target_bytes 硬底）
                if t == "source_snapshot":
                    pages = e.get("pages")
                    if isinstance(pages, dict):
                        for sha in pages.values():
                            if _is_blob_sha(sha):
                                keep_shas.add(sha)
                                structural_shas.add(sha)
                elif t == "source_fetch":
                    sha = e.get("sha256")
                    if _is_blob_sha(sha):
                        keep_shas.add(sha)
                        structural_shas.add(sha)
                elif t == "source_check":
                    pages = e.get("pages")
                    if isinstance(pages, dict):
                        for sha in pages.values():
                            if _is_blob_sha(sha):
                                keep_shas.add(sha)
                                structural_shas.add(sha)
                    for cl in e.get("claims") or []:
                        if isinstance(cl, dict):
                            src = cl.get("source")
                            if isinstance(src, dict):
                                for k in ("blob", "sha256"):
                                    if _is_blob_sha(src.get(k)):
                                        keep_shas.add(src[k])
                                        structural_shas.add(src[k])
                pb = e.get("payload_blob")
                if _is_blob_sha(pb) and (keep_recent_steps is None or seq_num >= min_kept_seq):
                    keep_shas.add(pb)
                    structural_shas.add(pb)
                    if blobs.has(pb):
                        with contextlib.suppress(OSError, ValueError):
                            inner = json.loads(blobs.get(pb))
                            if isinstance(inner, dict):
                                d2, i2, _b2 = _collect_event_direct_refs({"type": t, **inner}, blobs)
                                for sha, _f in d2:
                                    keep_shas.add(sha)
                                    structural_shas.add(sha)
                                for sha, _f in i2:
                                    _keep_index(sha)
                                    active_indices.add(sha)
                if t == "transcript":
                    sess = str((e.get("actor") or {}).get("session") or "")
                    if seq_num >= min_kept_seq or (sess and sess in kept_sessions):
                        for k in ("blob", "sha256", "transcript_blob"):
                            v = e.get(k)
                            if isinstance(v, str) and v and ":" not in v:
                                _note_io_sha(v)
                elif t == "prompt":
                    psess = str(e.get("session") or "")
                    src = str(e.get("source") or "user")
                    keep_prompt = (
                        seq_num >= min_kept_seq
                        or (last_user_seq >= 0 and seq_num >= last_user_seq)
                        or (psess and psess in kept_sessions)
                        or (psess == "*" and src == "vacant do" and bool(kept_steps))
                    )
                    if keep_prompt:
                        tb = e.get("text_blob")
                        if isinstance(tb, str) and tb:
                            _note_io_sha(tb)
                elif t == "unrecorded_change" and seq_num >= min_kept_seq:
                    for ch in e.get("changes") or []:
                        if isinstance(ch, dict):
                            if ch.get("path"):
                                modified_paths.add(str(ch["path"]))
                            for k in ("before", "after"):
                                v = ch.get(k)
                                if isinstance(v, str) and ":" not in v:
                                    _note_file_sha(v)
                    cb = e.get("changes_blob")
                    if isinstance(cb, str) and blobs.has(cb):
                        keep_shas.add(cb)
                        structural_shas.add(cb)
                        with contextlib.suppress(OSError, ValueError):
                            for ch in json.loads(blobs.get(cb)):
                                if isinstance(ch, dict):
                                    if ch.get("path"):
                                        modified_paths.add(str(ch["path"]))
                                    for k in ("before", "after"):
                                        v = ch.get(k)
                                        if isinstance(v, str) and ":" not in v:
                                            _note_file_sha(v)
                elif t == "checkpoint_restore" and seq_num >= min_kept_seq:
                    for ch in e.get("changes") or []:
                        if isinstance(ch, dict):
                            if ch.get("path"):
                                modified_paths.add(str(ch["path"]))
                            for k in ("before", "after"):
                                v = ch.get(k)
                                if isinstance(v, str) and ":" not in v:
                                    _note_file_sha(v)

            for seq_num, aidx in aux_index_events:
                if seq_num >= min_kept_seq:
                    _keep_index(aidx)
                    active_indices.add(aidx)

            for s in kept_steps.values():
                for k in ("writes_blob", "reads_blob", "payload_blob"):
                    v = s.get(k)
                    if isinstance(v, str) and v:
                        keep_shas.add(v)
                        structural_shas.add(v)
                for k in ("input_blob", "output_blob"):
                    v = s.get(k)
                    if isinstance(v, str) and v:
                        _note_io_sha(v)
                for k in ("pre_index", "post_index"):
                    v = s.get(k)
                    if isinstance(v, str) and v:
                        _keep_index(v)
                        active_indices.add(v)
                reads = list(s.get("reads") or [])
                rb = s.get("reads_blob")
                if isinstance(rb, str) and blobs.has(rb):
                    with contextlib.suppress(OSError, ValueError):
                        reads = json.loads(blobs.get(rb))
                for r in reads:
                    if isinstance(r, dict) and isinstance(r.get("blob"), str) and r["blob"]:
                        _note_io_sha(r["blob"])
                writes = list(s.get("writes") or [])
                wb = s.get("writes_blob")
                if isinstance(wb, str) and blobs.has(wb):
                    with contextlib.suppress(OSError, ValueError):
                        writes = json.loads(blobs.get(wb))
                for w in writes:
                    if isinstance(w, dict):
                        if w.get("path"):
                            modified_paths.add(str(w["path"]))
                        for k in ("before", "after"):
                            v = w.get(k)
                            if isinstance(v, str) and ":" not in v:
                                _note_file_sha(v)

            if latest_idx:
                lidx_map = _load_project_index(blobs, latest_idx, base_cache)
                for rel in modified_paths:
                    ent = lidx_map.get(rel)
                    if ent is not None and ":" not in ent.sha256:
                        latest_file_shas.add(ent.sha256)
                        _note_file_sha(ent.sha256)

            # 索引裡出現的檔案內容：
            # 若檔案曾被改動過、或工作區已不在／內容已變 ⇒ 留在版本庫；
            # 若檔案從頭到尾未被任何步驟改動，且目前工作區原檔大小與 sha256 完全相同 ⇒
            # 工作區本身就是這份內容，版本庫裡的重複副本可安全回收。
            seen_idx_entries: dict[tuple[str, str], bool] = {}
            for idx_sha in list(active_indices):
                idx = _load_project_index(blobs, idx_sha, base_cache)
                for rel, entry in idx.items():
                    fsha = entry.sha256
                    if ":" in fsha or not blobs.has(fsha):
                        continue
                    if rel in modified_paths or not prune_redundant_workspace_blobs or ws_path is None:
                        _note_file_sha(fsha)
                        continue
                    cache_key = (rel, fsha)
                    if cache_key not in seen_idx_entries:
                        live_ok = False
                        src = ws_path / rel
                        with contextlib.suppress(OSError):
                            st_live = src.lstat()
                            if not os.path.islink(src) and st_live.st_size == entry.size:
                                if st_live.st_mtime_ns == entry.mtime_ns or W._sha_file(src) == fsha:
                                    live_ok = True
                        seen_idx_entries[cache_key] = live_ok
                    if seen_idx_entries[cache_key]:
                        redundant_live.add(fsha)
                        if project_active:
                            # 活躍專案：保留（下次修改所需的 before 版本；回收＝whack-a-mole）
                            _note_file_sha(fsha)
                        else:
                            redundant_candidates.add(fsha)
                    else:
                        _note_file_sha(fsha)
            if not dry_run and prune_redundant_workspace_blobs and (pdir / "state.json").is_file():
                with contextlib.suppress(OSError, ValueError):
                    st_cur = json.loads((pdir / "state.json").read_text(encoding="utf-8"))
                    if isinstance(st_cur, dict) and not st_cur.get("compacted"):
                        st_cur["compacted"] = True
                        atomic_write_text(pdir / "state.json", json.dumps(st_cur, ensure_ascii=False))

    # 任何在別處被標記必須保留的 sha，不可當成重複副本刪掉
    keep_shas |= must_keep_file_shas
    if not allow_breaking_chain_references:
        keep_shas |= all_referenced_shas
        structural_shas |= all_referenced_shas
    cutoff_ts = (now - max_age_days * 86400.0) if max_age_days is not None else None

    aborted = scan_aborted
    phase1_removed: set[str] = set()
    phase1_planned_ref: dict[str, tuple[pathlib.Path, int, str]] = {}
    grace_protected_orphans: set[str] = set()
    referenced_bytes_held = 0
    if not scan_aborted and obj_root.is_dir():
        for sub in sorted(obj_root.iterdir()):
            if budget is not None and budget.expired():
                aborted = True
                break
            if not sub.is_dir():
                continue
            for blob_file in sorted(sub.iterdir()):
                if budget is not None and budget.expired():
                    aborted = True
                    break
                sha = blob_file.name
                if sha in keep_shas:
                    if sha in all_referenced_shas:
                        referenced_bytes_held += _file_size(blob_file)
                    continue
                try:
                    st = blob_file.stat()
                    mtime = st.st_mtime
                    sz = st.st_size
                except OSError:
                    continue
                if mtime >= now or (orphan_grace_s > 0 and (now - mtime) < orphan_grace_s):
                    if sha in all_referenced_shas:
                        referenced_bytes_held += sz
                    else:
                        grace_protected_orphans.add(sha)
                    continue
                if cutoff_ts is not None and sha not in redundant_candidates:
                    if mtime >= cutoff_ts:
                        if sha in all_referenced_shas:
                            referenced_bytes_held += sz
                        continue
                if sha in all_referenced_shas:
                    if not allow_breaking_chain_references:
                        referenced_bytes_held += sz
                        continue
                    trig = "redundant_workspace" if sha in redundant_candidates else "keep_steps"
                    phase1_planned_ref[sha] = (blob_file, sz, trig)
                    continue
                b, c = _remove_path(blob_file, dry_run=dry_run)
                bytes_freed += b
                files_removed += c
                if c > 0:
                    phase1_removed.add(sha)
            if not dry_run:
                with contextlib.suppress(OSError):
                    if not any(sub.iterdir()):
                        sub.rmdir()

    target: dict[str, Any] | None = None
    sweep_deferred: list[tuple[str, pathlib.Path, int]] = []
    if not scan_aborted and target_bytes is not None and target_bytes >= 0:
        target = _sweep_to_target(
            obj_root,
            keep_shas,
            redundant_live if allow_breaking_chain_references else set(),
            int(target_bytes),
            dry_run=dry_run,
            budget=budget,
            excluded_shas=phase1_removed | set(phase1_planned_ref),
            structural_shas=structural_shas if allow_breaking_chain_references else all_referenced_shas,
            file_shas=must_keep_file_shas,
            latest_file_shas=latest_file_shas,
            first_seen_order=first_seen_order,
            referenced_shas=all_referenced_shas,
            grace_protected_shas=grace_protected_orphans,
            defer_delete_shas=all_referenced_shas,
        )
        sweep_deferred = target.pop("_deferred_evictions", [])
        referenced_bytes_held = target["referenced_bytes_held"]
        if target["aborted"]:
            aborted = True

    # ── Phase 2b：明確 opt-in（allow_breaking_chain_references=True）的引用物件驅逐 ──
    # 必須先在每一條引用到這些 sha 的專案鏈上簽寫 `objects_evicted` 事件，成功後才刪檔；
    # 任一引用鏈簽章失敗 ⇒ fail-closed，絕不刪除該專案引用的物件。
    all_planned_ref: list[tuple[str, pathlib.Path, int, str, bool]] = [
        (sha, bf, sz, trig, False)
        for sha, (bf, sz, trig) in sorted(phase1_planned_ref.items())
    ]
    seen_planned = set(phase1_planned_ref)
    for sha, bf, sz in sweep_deferred:
        if sha not in seen_planned:
            seen_planned.add(sha)
            all_planned_ref.append((sha, bf, sz, "target_bytes", True))

    evicted_ref_shas: list[str] = []
    would_evict_ref: list[str] = []
    eviction_events_recorded: list[dict[str, Any]] = []
    skipped_referenced: list[dict[str, Any]] = []

    if all_planned_ref and allow_breaking_chain_references:
        if dry_run:
            would_evict_ref = sorted(sha for sha, *_ in all_planned_ref)
            for _sha, _bf, sz, _trig, from_sweep in all_planned_ref:
                if not from_sweep:
                    bytes_freed += sz
                    files_removed += 1
        else:
            planned_set = {sha for sha, *_ in all_planned_ref}
            sha_sizes = {sha: sz for sha, _bf, sz, _trig, _fs in all_planned_ref}
            sha_triggers = {sha: trig for sha, _bf, _sz, trig, _fs in all_planned_ref}
            failed_projects: set[pathlib.Path] = set()
            for pdir in sorted(proj_all_refs, key=lambda p: p.name):
                shas_for_proj = sorted(planned_set & proj_all_refs[pdir])
                if not shas_for_proj:
                    continue
                if not proj_has_chain.get(pdir, False):
                    failed_projects.add(pdir)
                    skipped_referenced.append({"project": pdir.name, "count": len(shas_for_proj),
                                               "why": "no_chain"})
                    continue
                proj_trigs = sorted({sha_triggers[s] for s in shas_for_proj})
                ok_ev, ev_refs, ev_err = _record_objects_evicted(
                    proj_root,
                    pdir,
                    shas_for_proj,
                    sha_sizes,
                    triggers=proj_trigs,
                    target_bytes=target_bytes,
                    keep_recent_steps=keep_recent_steps,
                )
                eviction_events_recorded.extend(ev_refs)
                if not ok_ev:
                    failed_projects.add(pdir)
                    skipped_referenced.append({"project": pdir.name, "count": len(shas_for_proj),
                                               "why": ev_err or "signing_failed"})
            blocked_shas: set[str] = set()
            for fp in failed_projects:
                blocked_shas |= proj_all_refs.get(fp, set())
            for sha, bf, sz, _trig, from_sweep in all_planned_ref:
                if sha in blocked_shas:
                    if from_sweep and target is not None:
                        target["bytes_freed"] = max(0, target["bytes_freed"] - sz)
                        target["files_removed"] = max(0, target["files_removed"] - 1)
                        target["bytes_remaining"] += sz
                        target["referenced_bytes_held"] += sz
                    else:
                        referenced_bytes_held += sz
                    continue
                b, c = _remove_path(bf, dry_run=False)
                if c > 0:
                    evicted_ref_shas.append(sha)
                    if not from_sweep:
                        bytes_freed += b
                        files_removed += c
                else:
                    if from_sweep and target is not None:
                        target["bytes_freed"] = max(0, target["bytes_freed"] - sz)
                        target["files_removed"] = max(0, target["files_removed"] - 1)
                        target["bytes_remaining"] += sz
                        target["referenced_bytes_held"] += sz
                    else:
                        referenced_bytes_held += sz
            if target is not None:
                target["target_reached"] = target["bytes_remaining"] <= target["target_bytes"]
                target["budget_unmet"] = target["bytes_remaining"] > target["target_bytes"]
                referenced_bytes_held = target["referenced_bytes_held"]
            if obj_root.is_dir():
                for sub in sorted(obj_root.iterdir()):
                    with contextlib.suppress(OSError):
                        if sub.is_dir() and not any(sub.iterdir()):
                            sub.rmdir()

    # ── Phase C（L3 預算回收，DECISION_20261103 §3.4）────────────────────────────
    # 僅當有明確預算且 objects 回收後整棵 trace 樹仍超：回收最舊封印卷（活動/卷 1/
    # 最近 N 卷絕不動），每筆先簽 volume_reclaimed 再刪。無預算 ⇒ 不執行（C5 零刪除）。
    reclaim_rep: dict[str, Any] | None = None
    if not scan_aborted and target_bytes is not None and target_bytes >= 0 and proj_root.is_dir():
        cur = _tree_size(troot)
        if cur > target_bytes:
            reclaim_rep = _reclaim_sealed_volumes_to_target(
                proj_root, int(target_bytes), cur, dry_run=dry_run, budget=budget)

    budget_unmet = bool(target is not None and target["budget_unmet"])
    budget_note: str | None = None
    if budget_unmet and target is not None:
        budget_note = (
            f"budget_unmet: {_human_bytes(target['bytes_remaining'])} remaining exceeds target "
            f"{_human_bytes(target['target_bytes'])} ({_human_bytes(referenced_bytes_held)} held by "
            f"chain-referenced objects; default GC never deletes chain-referenced objects — "
            f"pass --allow-breaking-chain-references to opt in)"
        )
        target["note"] = budget_note

    rep: dict[str, Any] = {
        "bytes_freed": bytes_freed + (target["bytes_freed"] if target else 0)
                       + (reclaim_rep["bytes_freed"] if reclaim_rep else 0),
        "files_removed": files_removed + (target["files_removed"] if target else 0)
                         + (reclaim_rep["volumes_reclaimed"] if reclaim_rep else 0),
        "projects_scanned": projects_scanned,
        "kept_blobs": len(keep_shas),
        "aborted": aborted,
        "volumes_reclaimed": reclaim_rep["volumes_reclaimed"] if reclaim_rep else 0,
        "budget_unmet": budget_unmet,
        "referenced_bytes_held": referenced_bytes_held,
        "allow_breaking_chain_references": allow_breaking_chain_references,
        "evicted_referenced_count": len(evicted_ref_shas),
        "evicted_referenced": sorted(evicted_ref_shas),
    }
    if budget_note is not None:
        rep["note"] = budget_note
    if would_evict_ref:
        rep["would_evict_referenced"] = would_evict_ref
    if eviction_events_recorded:
        rep["eviction_events_recorded"] = eviction_events_recorded
    if skipped_referenced:
        rep["skipped_referenced"] = skipped_referenced
    if target is not None:
        rep["target"] = target
    if reclaim_rep is not None:
        rep["reclaim"] = reclaim_rep
    return rep


def compact_quarantine(
    root: pathlib.Path | None = None,
    *,
    keep_latest_per_task: int = DEFAULT_KEEP_DECISIONS,
    max_age_days: float | None = None,
    dry_run: bool = False,
    budget: _Budget | None = None,
    orphan_grace_s: float = 0.0,
) -> dict[str, Any]:
    """清理 `$VACANT_HOME/quarantine/` 裡未被帳本最新裁決／放行引用的候選清單與隔離物件。"""
    sroot = _resolve_state_dir(root)
    store_roots = [p for p in (sroot / "intake" / "store", sroot / "quarantine") if p.is_dir()]
    if not store_roots:
        return {"bytes_freed": 0, "files_removed": 0, "candidates_kept": 0}

    ledger_files: list[pathlib.Path] = []
    ldir = sroot / "intake" / "ledger"
    if ldir.is_dir():
        ledger_files.extend(sorted(ldir.glob("*.ndjson")))
    tasks_dir = sroot / "intake" / "tasks"
    if tasks_dir.is_dir():
        for tdir in sorted(x for x in tasks_dir.iterdir() if x.is_dir()):
            lf = tdir / "ledger.ndjson"
            if lf.is_file():
                ledger_files.append(lf)

    keep_artifacts: set[str] = set()
    for ledger_file in ledger_files:
        decisions: list[str] = []
        with contextlib.suppress(OSError):
            for ln in ledger_file.read_text(encoding="utf-8", errors="replace").splitlines():
                if not ln.strip():
                    continue
                with contextlib.suppress(ValueError):
                    row = json.loads(ln)
                    p = (row.get("payload") or {}) if isinstance(row, dict) else {}
                    t = row.get("type") if isinstance(row, dict) else None
                    asha = p.get("artifact_sha256")
                    if not isinstance(asha, str) or not asha:
                        continue
                    if t in ("release", "released", "approval", "approval_recorded"):
                        keep_artifacts.add(asha)
                    elif t == "decision":
                        decisions.append(asha)
                        if p.get("outcome") in ("accept", "hold", "escalate"):
                            keep_artifacts.add(asha)
        if keep_latest_per_task > 0:
            for asha in decisions[-keep_latest_per_task:]:
                keep_artifacts.add(asha)

    now = time.time()
    cutoff_ts = (now - max_age_days * 86400.0) if max_age_days is not None else None
    bytes_freed = 0
    files_removed = 0
    kept_manifests = 0
    keep_objects: set[str] = set()

    for qroot in store_roots:
        if budget is not None and budget.expired():
            break
        cand_dir = qroot / "candidates"
        obj_dir = qroot / "objects"
        if cand_dir.is_dir():
            for mf in sorted(cand_dir.glob("*.json")):
                asha = mf.stem
                keep_this = asha in keep_artifacts
                if not keep_this and cutoff_ts is not None:
                    with contextlib.suppress(OSError):
                        if mf.stat().st_mtime >= cutoff_ts:
                            keep_this = True
                if keep_this:
                    kept_manifests += 1
                    with contextlib.suppress(OSError, ValueError):
                        data = json.loads(mf.read_text(encoding="utf-8"))
                        for fentry in data.get("files") or []:
                            if isinstance(fentry, dict) and isinstance(fentry.get("sha256"), str):
                                keep_objects.add(fentry["sha256"])
                else:
                    b, c = _remove_path(mf, dry_run=dry_run)
                    bytes_freed += b
                    files_removed += c

        if obj_dir.is_dir():
            for sub in sorted(obj_dir.iterdir()):
                if budget is not None and budget.expired():
                    break
                if not sub.is_dir():
                    continue
                for obj_file in sorted(sub.iterdir()):
                    if budget is not None and budget.expired():
                        break
                    if obj_file.name in keep_objects:
                        continue
                    try:
                        mtime = obj_file.stat().st_mtime
                    except OSError:
                        continue
                    if mtime >= now or (orphan_grace_s > 0 and (now - mtime) < orphan_grace_s):
                        continue
                    if cutoff_ts is not None:
                        if mtime >= cutoff_ts:
                            continue
                    b, c = _remove_path(obj_file, dry_run=dry_run)
                    bytes_freed += b
                    files_removed += c
                if not dry_run:
                    with contextlib.suppress(OSError):
                        if not any(sub.iterdir()):
                            sub.rmdir()

    return {
        "bytes_freed": bytes_freed,
        "files_removed": files_removed,
        "candidates_kept": kept_manifests,
        "objects_kept": len(keep_objects),
    }


def _is_restart_run_dir(p: pathlib.Path) -> bool:
    return p.is_dir() and not p.is_symlink() and p.name.startswith("restart-")


def _restart_work_stats(wroot: pathlib.Path) -> tuple[int, int]:
    """回傳 `(restart-* 執行數, 合計位元組數)`。"""
    if not wroot.is_dir():
        return 0, 0
    runs = 0
    total = 0
    for entry in wroot.iterdir():
        if _is_restart_run_dir(entry):
            runs += 1
            total += _tree_size(entry)
    return runs, total


#: 沒有 result.json 的 restart run：bkp-* 至少保留這麼多天（rc6，資料遺失等級的留存小修；start-copy-* 本來就不清）
INCOMPLETE_RUN_KEEP_DAYS = 7


def _incomplete_run_recent(rdir: pathlib.Path) -> bool:
    """沒有 `result.json`、而且最後修改在 `INCOMPLETE_RUN_KEEP_DAYS` 天內 ⇒ True（要保留救援材料）。"""
    if (rdir / "result.json").exists():
        return False
    try:
        age = time.time() - rdir.stat().st_mtime
    except OSError:
        return True
    return age < INCOMPLETE_RUN_KEEP_DAYS * 86400.0


def _strip_restart_run(
    rdir: pathlib.Path,
    *,
    dry_run: bool,
    budget: _Budget | None = None,
) -> tuple[int, int]:
    """剝離單一 `restart-*` 目錄底下的工作區副本（`attempt_k/w`）與快照（`attempt_k/snap-*`）
    以及任何殘留寫回備份（`bkp-*`）；**保留 `result.json`、收據檔與 `attempt_k/logs/`**。

    rc6：沒有 `result.json` 的 run（寫回途中被 SIGKILL／斷電，或還在跑）在 `INCOMPLETE_RUN_KEEP_DAYS` 天內
    不清 `bkp-*`（被換掉的原檔）——那是專案寫到一半時唯一的救援材料（見 KNOWN_LIMITS 第 21 條）；
    `start-copy-*`（開始時的專案複本）本來就不在這裡清。"""
    freed = 0
    removed = 0
    keep_backups = _incomplete_run_recent(rdir)
    for child in sorted(rdir.iterdir(), key=lambda p: p.name):
        if budget is not None and budget.expired():
            break
        if child.is_symlink():
            continue
        if child.is_dir() and child.name.startswith("attempt_"):
            for sub in sorted(child.iterdir(), key=lambda p: p.name):
                if budget is not None and budget.expired():
                    break
                if sub.name == "w" or sub.name.startswith("snap-"):
                    b, c = _remove_path(sub, dry_run=dry_run)
                    freed += b
                    removed += c
        elif child.is_dir() and child.name.startswith("bkp-") and not keep_backups:
            b, c = _remove_path(child, dry_run=dry_run)
            freed += b
            removed += c
    return freed, removed


def _truncate_restart_logs(
    rdir: pathlib.Path,
    *,
    keep_bytes: int,
    dry_run: bool,
) -> tuple[int, int]:
    """僅在剝除全部工作區與快照後仍超 `restart_work` 位元組上限時，截短舊 run 過大的 `attempt_*/logs/*.log`
    （保留尾部完整行）；絕不刪 `result.json` 或收據。"""
    freed = 0
    touched = 0
    keep_bytes = max(4096, keep_bytes)
    for child in sorted(rdir.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or child.is_symlink() or not child.name.startswith("attempt_"):
            continue
        ldir = child / "logs"
        if not ldir.is_dir() or ldir.is_symlink():
            continue
        for lf in sorted(ldir.iterdir(), key=lambda p: p.name):
            if not lf.is_file() or lf.is_symlink() or not lf.name.endswith(".log"):
                continue
            try:
                sz = lf.lstat().st_size
                if sz <= keep_bytes:
                    continue
                raw = lf.read_bytes()[-keep_bytes:]
                nl = raw.find(b"\n")
                if 0 <= nl < len(raw) - 1:
                    raw = raw[nl + 1:]
                text = raw.decode("utf-8", errors="replace")
                new_sz = len(text.encode("utf-8"))
                if not dry_run:
                    atomic_write_text(lf, text)
                    new_sz = lf.lstat().st_size
                diff = max(0, sz - new_sz)
                if diff > 0:
                    freed += diff
                    touched += 1
            except OSError:
                continue
    return freed, touched


def compact_work(
    wroot: pathlib.Path | None = None,
    *,
    keep_runs_per_task: int = DEFAULT_KEEP_RUNS,
    max_age_days: float | None = None,
    strip_workspaces_only: bool = True,
    max_restart_bytes: int | None = None,
    dry_run: bool = False,
    budget: _Budget | None = None,
) -> dict[str, Any]:
    """清理 `~/.vacant-work/`（`vacant do` 的隔離工作區副本）。

    - 契約模式（`<task_id>/<run_id>/ws*`）：
      - 同一次執行若重試產生了 `ws`、`ws2`、`ws3`，中間被淘汰的 `ws`、`ws2` 副本直接回收，只留最後一個。
      - 每個 task 超過 `keep_runs_per_task` 的舊執行：移除佔空間的 `ws*` 工作區副本（`strip_workspaces_only=True`
        時保留輕量的 `a*/agent_stdout.log`；`False` 時連同舊 run 目錄一併移除）。
    - 零設定重開模式（`restart-<ts>-<pid>-<hex>/attempt_k/{w,snap-*,logs}`）：
      - 超過 `keep_runs_per_task` 或逾齡的舊執行：剝離 `attempt_k/w` 與 `attempt_k/snap-*`（及殘留 `bkp-*`），
        **保留 `result.json`、收據與 `attempt_k/logs/`**。
      - 總量若仍超過 `max_restart_bytes`（預設 `DEFAULT_RESTART_WORK_CAP_BYTES`＝16 MiB，
        `VACANT_RESTART_WORK_CAP_BYTES` 可覆寫，0＝關）：依最舊優先連近期執行的 `w`/`snap-*` 一併剝離；
        仍超標則截短舊執行過大的日誌，絕不刪除專案檔、`result.json` 或簽章收據。
    """
    base = _resolve_work_dir(wroot)
    if not base.is_dir():
        return {"bytes_freed": 0, "files_removed": 0, "runs_scanned": 0}

    if max_restart_bytes is None:
        max_restart_bytes = _resolve_restart_work_budget()
    now = time.time()
    cutoff_ts = (now - max_age_days * 86400.0) if max_age_days is not None else None
    bytes_freed = 0
    files_removed = 0
    runs_scanned = 0

    restart_runs: list[pathlib.Path] = []
    task_dirs: list[pathlib.Path] = []
    for entry in sorted(base.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.is_symlink():
            continue
        if _is_restart_run_dir(entry):
            restart_runs.append(entry)
        else:
            task_dirs.append(entry)

    for task_d in task_dirs:
        if budget is not None and budget.expired():
            break
        runs = sorted(
            (x for x in task_d.iterdir() if x.is_dir()),
            key=lambda p: (p.stat().st_mtime if p.exists() else 0, p.name),
        )
        runs_scanned += len(runs)
        # 1) 每一跑內部：若有 ws, ws2, ws3，中間失敗的舊工作區只留最後一個
        for rdir in runs:
            ws_dirs = sorted(
                (x for x in rdir.iterdir() if x.is_dir() and (x.name == "ws" or x.name.startswith("ws"))),
                key=lambda p: int(p.name[2:] or "1") if p.name[2:].isdigit() or p.name == "ws" else 0,
            )
            for old_ws in ws_dirs[:-1]:
                b, c = _remove_path(old_ws, dry_run=dry_run)
                bytes_freed += b
                files_removed += c

        # 2) 超過保留數量的舊 run
        keep_n = max(0, keep_runs_per_task)
        old_runs = runs[:-keep_n] if keep_n > 0 else list(runs)
        if cutoff_ts is not None:
            for rdir in runs:
                with contextlib.suppress(OSError):
                    if rdir not in old_runs and rdir.stat().st_mtime < cutoff_ts:
                        old_runs.append(rdir)
        for rdir in old_runs:
            if budget is not None and budget.expired():
                break
            if strip_workspaces_only:
                for ws_d in sorted(x for x in rdir.iterdir() if x.is_dir() and x.name.startswith("ws")):
                    b, c = _remove_path(ws_d, dry_run=dry_run)
                    bytes_freed += b
                    files_removed += c
            else:
                b, c = _remove_path(rdir, dry_run=dry_run)
                bytes_freed += b
                files_removed += c
        if not dry_run:
            with contextlib.suppress(OSError):
                if not any(task_d.iterdir()):
                    task_d.rmdir()

    # 3) 零設定重開模式（restart-*）
    restart_runs.sort(key=lambda p: (p.stat().st_mtime if p.exists() else 0, p.name))
    runs_scanned += len(restart_runs)
    restart_total_before = sum(_tree_size(r) for r in restart_runs)
    restart_freed = 0
    restart_removed = 0
    keep_n = max(0, keep_runs_per_task)
    old_restart = restart_runs[:-keep_n] if keep_n > 0 else list(restart_runs)
    if cutoff_ts is not None:
        for rdir in restart_runs:
            with contextlib.suppress(OSError):
                if rdir not in old_restart and rdir.stat().st_mtime < cutoff_ts:
                    old_restart.append(rdir)
    stripped_set: set[pathlib.Path] = set()
    for rdir in old_restart:
        if budget is not None and budget.expired():
            break
        b, c = _strip_restart_run(rdir, dry_run=dry_run, budget=budget)
        restart_freed += b
        restart_removed += c
        stripped_set.add(rdir)

    remaining_restart = max(0, restart_total_before - restart_freed)
    if max_restart_bytes > 0 and remaining_restart > max_restart_bytes:
        # 仍超命名上限：依最舊優先連近期保留的 restart run 也剝離 w 與 snap-*
        for rdir in restart_runs:
            if remaining_restart <= max_restart_bytes or (budget is not None and budget.expired()):
                break
            if rdir in stripped_set:
                continue
            b, c = _strip_restart_run(rdir, dry_run=dry_run, budget=budget)
            restart_freed += b
            restart_removed += c
            remaining_restart = max(0, restart_total_before - restart_freed)
            stripped_set.add(rdir)
        # 最後防線：若舊 run 龐大的 agent 日誌單獨撐爆上限，截短日誌（保留 result.json 與收據）
        if remaining_restart > max_restart_bytes:
            log_keep = max(4096, min(DEFAULT_MAX_LOG_BYTES // 2, max_restart_bytes // 4))
            for rdir in old_restart or restart_runs:
                if remaining_restart <= max_restart_bytes or (budget is not None and budget.expired()):
                    break
                b, c = _truncate_restart_logs(rdir, keep_bytes=log_keep, dry_run=dry_run)
                restart_freed += b
                restart_removed += c
                remaining_restart = max(0, restart_total_before - restart_freed)

    bytes_freed += restart_freed
    files_removed += restart_removed

    return {
        "bytes_freed": bytes_freed,
        "files_removed": files_removed,
        "runs_scanned": runs_scanned,
        "restart_runs_scanned": len(restart_runs),
        "restart_bytes_freed": restart_freed,
        "restart_files_removed": restart_removed,
        "restart_bytes_remaining": remaining_restart,
        "restart_cap_bytes": max_restart_bytes if max_restart_bytes > 0 else None,
    }


def compact_logs(
    root: pathlib.Path | None = None,
    *,
    max_log_bytes: int = DEFAULT_MAX_LOG_BYTES,
    keep_rounds_files: int = DEFAULT_HOOKS_KEEP_SESSIONS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """截斷過大的掛鉤追加日誌（保留最新一半的完整行），避免 `events.jsonl`／`errors.jsonl`／`perf.jsonl` 無限膨脹，
    並清理超額的舊 `intake/hooks/rounds_*.json`。"""
    sroot = _resolve_state_dir(root)
    if max_log_bytes <= 0:
        return {"bytes_freed": 0, "logs_compacted": 0}

    bytes_freed = 0
    logs_compacted = 0
    keep_bytes = max(4096, max_log_bytes // 2)
    hdir = sroot / "intake" / "hooks"
    candidates: list[pathlib.Path] = []
    if hdir.is_dir():
        for name in ("events.jsonl", "errors.jsonl", "submit.log", "finalize.log", "auto_gc.log"):
            candidates.append(hdir / name)
    pdir = sroot / "trace" / "projects"
    if pdir.is_dir():
        for pj in sorted(pdir.iterdir()):
            if pj.is_dir():
                candidates.append(pj / "perf.jsonl")

    for p in candidates:
        if not p.is_file() or p.is_symlink():
            continue
        try:
            sz = p.stat().st_size
            if sz <= max_log_bytes:
                continue
            logs_compacted += 1
            raw = p.read_bytes()[-keep_bytes:]
            nl = raw.find(b"\n")
            if nl >= 0 and nl + 1 < len(raw):
                raw = raw[nl + 1:]
            kept_text = raw.decode("utf-8", errors="replace")
            new_sz = len(kept_text.encode("utf-8"))
            if not dry_run:
                atomic_write_text(p, kept_text)
                new_sz = p.stat().st_size
            bytes_freed += max(0, sz - new_sz)
        except OSError:
            continue

    if hdir.is_dir() and keep_rounds_files >= 0:
        rfiles: list[tuple[float, int, pathlib.Path]] = []
        for rf in hdir.glob("rounds_*.json"):
            if not rf.is_file() or rf.is_symlink():
                continue
            with contextlib.suppress(OSError):
                st = rf.lstat()
                rfiles.append((st.st_mtime, st.st_size, rf))
        rfiles.sort(key=lambda t: t[0], reverse=True)
        for _mt, sz, rf in rfiles[keep_rounds_files:]:
            if not dry_run:
                with contextlib.suppress(OSError):
                    rf.unlink(missing_ok=True)
            bytes_freed += sz
    return {"bytes_freed": bytes_freed, "logs_compacted": logs_compacted}


def compact_vrun_dir(
    run_dir: pathlib.Path,
    *,
    dry_run: bool = False,
    budget: _Budget | None = None,
) -> dict[str, Any]:
    """清理 `vacant run` 留下的 `_frozen_ws`、`_origin_ws` 與 `wire_RUN-ON` 原始請求包，
    **保留 `receipts_*.ndjson`、`attestation.json`、`result.json`**，使 `verify_run_receipts` 100% 維持通過。"""
    base = pathlib.Path(run_dir).resolve()
    if not base.is_dir():
        return {"bytes_freed": 0, "files_removed": 0}

    bytes_freed = 0
    files_removed = 0
    targets = [base] + [x for x in base.rglob("*") if x.is_dir()]
    seen: set[pathlib.Path] = set()
    for d in targets:
        if budget is not None and budget.expired():
            break
        if any(p in seen for p in (d, *d.parents)):
            continue
        has_receipts = bool(list(d.glob("receipts_*.ndjson"))) or (d / "result.json").is_file()
        if not has_receipts:
            continue
        for heavy in ("_frozen_ws", "_origin_ws", "wire_RUN-ON"):
            hp = d / heavy
            if hp.exists():
                seen.add(hp)
                b, c = _remove_path(hp, dry_run=dry_run)
                bytes_freed += b
                files_removed += c
        for retry_ws in sorted(d.glob("_attempt_*_ws")):
            seen.add(retry_ws)
            b, c = _remove_path(retry_ws, dry_run=dry_run)
            bytes_freed += b
            files_removed += c
    return {"bytes_freed": bytes_freed, "files_removed": files_removed}


def verify_trace_chains(root: pathlib.Path | None = None) -> tuple[int, bool, list[str]]:
    """驗證 trace 版本庫下所有專案的簽章鏈（Recorder.verify）。回傳 (驗證專案數, 是否全數通過, 錯誤訊息列表)。"""
    base = _resolve_state_dir(root) / "trace"
    pdir = base / "projects"
    if not pdir.is_dir():
        return 0, True, []
    from .trace.recorder import Recorder
    count = 0
    errors = []
    for p in sorted(pdir.iterdir()):
        if not p.is_dir():
            continue
        if not (p / "chain.ndjson").is_file() and not any(p.glob("chain-*.ndjson*")):
            continue
        count += 1
        try:
            rec = Recorder(p, root=base)
            rec.dir = p
            rec.chain_path = p / "chain.ndjson"
            rec.state_path = p / "state.json"
            v = rec.verify()
            if isinstance(v, tuple):
                ok, reason = v
            else:
                ok, reason = v.get("ok"), v.get("reason")
            if not ok:
                errors.append(f"{p.name}: {reason}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{p.name}: {e}")
    return count, len(errors) == 0, errors


def gc_all(
    *,
    root: pathlib.Path | None = None,
    work_root: pathlib.Path | None = None,
    vrun_dirs: list[pathlib.Path] | None = None,
    keep_recent_steps: int | None = None,
    keep_latest_per_task: int = DEFAULT_KEEP_DECISIONS,
    keep_runs_per_task: int = DEFAULT_KEEP_RUNS,
    max_age_days: float | None = None,
    older_than_hours: float | None = None,
    max_log_bytes: int = DEFAULT_MAX_LOG_BYTES,
    aggressive: bool = False,
    dry_run: bool = False,
    verify: bool = False,
    verify_objects: bool = False,
    budget: _Budget | None = None,
    target_bytes: int | None = None,
    orphan_grace_s: float = 0.0,
    allow_breaking_chain_references: bool = False,
) -> dict[str, Any]:
    """一次清理所有 Vacant 狀態目錄的冗餘資料，回傳結構化報告。

    預設（`allow_breaking_chain_references=False`）：絕不刪除任何被簽章鏈引用的 trace 物件，
    即使超出 `target_bytes`／`VACANT_TRACE_BUDGET_BYTES` 或啟用 `aggressive=True` 亦然；
    預算壓力只能回收未被引用的孤立物件，若仍超標則回報 `budget_unmet=True` 與 `referenced_bytes_held`。"""
    if target_bytes is None:
        target_bytes = _resolve_auto_budget()
    if older_than_hours is not None and max_age_days is None:
        max_age_days = older_than_hours / 24.0

    if aggressive:
        if allow_breaking_chain_references:
            keep_recent_steps = 10 if keep_recent_steps is None else min(keep_recent_steps, 10)
        keep_latest_per_task = min(keep_latest_per_task, 1)
        keep_runs_per_task = 0

    tr = compact_trace(
        root,
        keep_recent_steps=keep_recent_steps,
        prune_redundant_workspace_blobs=True,
        max_age_days=max_age_days,
        dry_run=dry_run,
        budget=budget,
        target_bytes=target_bytes,
        orphan_grace_s=orphan_grace_s,
        allow_breaking_chain_references=allow_breaking_chain_references,
    )
    qr = compact_quarantine(
        root,
        keep_latest_per_task=keep_latest_per_task,
        max_age_days=max_age_days,
        dry_run=dry_run,
        budget=budget,
        orphan_grace_s=orphan_grace_s,
    )
    wk = compact_work(
        work_root,
        keep_runs_per_task=keep_runs_per_task,
        max_age_days=max_age_days,
        strip_workspaces_only=not aggressive,
        dry_run=dry_run,
        budget=budget,
    )
    lg = compact_logs(root, max_log_bytes=max_log_bytes, dry_run=dry_run)
    # 4b) 模型通道 wire 捕獲＋session hook 事件（2026-10-28 Axis 2 最優先）
    wire = compact_wire(root, dry_run=dry_run, budget=budget)
    hooks = compact_session_hooks(root, dry_run=dry_run)
    vr = {"bytes_freed": 0, "files_removed": 0}
    for vd in vrun_dirs or []:
        if budget is not None and budget.expired():
            break
        res = compact_vrun_dir(vd, dry_run=dry_run, budget=budget)
        vr["bytes_freed"] += res["bytes_freed"]
        vr["files_removed"] += res["files_removed"]

    total_bytes = (tr["bytes_freed"] + qr["bytes_freed"] + wk["bytes_freed"]
                   + lg["bytes_freed"]
                   + wire["body_bytes_freed"] + wire["index_bytes_freed"]
                   + hooks["bytes_freed"] + vr["bytes_freed"])
    total_files = (tr["files_removed"] + qr["files_removed"] + wk["files_removed"]
                   + lg["logs_compacted"]
                   + wire["body_files_removed"] + hooks["files_removed"]
                   + vr["files_removed"])

    aborted = any(r.get("aborted") for r in (tr, qr, wk, lg)) or (
        budget is not None and budget.expired())
    rep: dict[str, Any] = {
        "dry_run": dry_run,
        "aggressive": aggressive,
        "allow_breaking_chain_references": allow_breaking_chain_references,
        "aborted": aborted,
        "budget_unmet": bool(tr.get("budget_unmet", False)),
        "referenced_bytes_held": int(tr.get("referenced_bytes_held", 0)),
        "bytes_freed": total_bytes,
        "mb_freed": round(total_bytes / (1024 * 1024), 3),
        "files_removed": total_files,
        "trace": tr,
        "quarantine": qr,
        "work": wk,
        "logs": lg,
        "wire": wire,
        "session_hooks": hooks,
        "vrun": vr,
    }
    if tr.get("budget_unmet") and tr.get("note"):
        rep["note"] = tr["note"]
    if verify:
        v_count, v_ok, v_errs = verify_trace_chains(root)
        rep["verified_projects"] = v_count
        rep["verify_ok"] = v_ok
        rep["verify_errors"] = v_errs
    if verify_objects:
        obj_rep = verify_trace_objects(root)
        rep["objects_verify"] = obj_rep
        rep["objects_ok"] = obj_rep["ok"]
    return rep


def _resolve_auto_budget() -> int | None:
    """自動 gc 的版本庫上限：`VACANT_TRACE_BUDGET_BYTES` 覆寫（0＝關），
    否則 64 MiB 預設（round 142 由 512 MiB 下修；Axis 2）。"""
    env = os.environ.get("VACANT_TRACE_BUDGET_BYTES")
    if env is not None:
        try:
            v = int(env)
            return None if v <= 0 else v
        except ValueError:
            return DEFAULT_TRACE_BUDGET_BYTES
    return DEFAULT_TRACE_BUDGET_BYTES


def _resolve_wire_body_budget() -> int:
    """`VACANT_WIRE_BODY_BYTES` 覆寫（0＝關），否則 96 MiB 預設（Axis 2 最優先）。"""
    env = os.environ.get("VACANT_WIRE_BODY_BYTES")
    if env is not None:
        try:
            v = int(env)
            return max(0, v)
        except ValueError:
            return DEFAULT_WIRE_BODY_BYTES
    return DEFAULT_WIRE_BODY_BYTES


def _resolve_wire_index_budget() -> int:
    """`VACANT_WIRE_INDEX_BYTES` 覆寫（0＝關），否則 8 MiB 預設（Axis 2 最優先）。"""
    env = os.environ.get("VACANT_WIRE_INDEX_BYTES")
    if env is not None:
        try:
            v = int(env)
            return max(0, v)
        except ValueError:
            return DEFAULT_WIRE_INDEX_BYTES
    return DEFAULT_WIRE_INDEX_BYTES


def _resolve_restart_work_budget() -> int:
    """`VACANT_RESTART_WORK_CAP_BYTES` 覆寫（0＝關），否則 16 MiB 預設。"""
    env = os.environ.get("VACANT_RESTART_WORK_CAP_BYTES")
    if env is not None:
        try:
            v = int(env)
            return max(0, v)
        except ValueError:
            return DEFAULT_RESTART_WORK_CAP_BYTES
    return DEFAULT_RESTART_WORK_CAP_BYTES


def compact_wire(
    root: pathlib.Path | None = None,
    *,
    max_body_bytes: int | None = None,
    max_index_bytes: int | None = None,
    dry_run: bool = False,
    budget: _Budget | None = None,
) -> dict[str, Any]:
    """收緊模型通道 wire 原始捕獲（`possess/proxyd/wire`；2026-10-28 Axis 2 最優先）。

    - `.req.bin`／`.resp.bin`：每一通模型呼叫的原始位元組，無上限成長。保留最新、
      刪最舊，直到合計 ≤ `max_body_bytes`。唯一讀端是 wireproxy 同一通內的位元組數
      自驗；**可究責證據在 index.jsonl（每通 sha256/ts/狀態），本函式不刪它**。
      被刪 body 的內容誠實 UNKNOWN（journal 的 sha256 仍在）。
    - `index.jsonl`：中介日誌（`vrun/attest.read_relay_calls`／requests_seen 對帳）。
      超過 `max_index_bytes` 時保留最新完整行（一半上限、至少 4 KB）原子重寫；
      更早行的證據誠實 UNKNOWN。常駐 proxy 每通以 `open("a")` 追記，gc 重寫與它
      競爭時最多丟少量行（fail-open：證據缺失＝UNKNOWN，不損毀、不會偽成 PASS）。
    - 任何 OSError 跳過不拋（fail-open）。
    """
    if max_body_bytes is None:
        max_body_bytes = _resolve_wire_body_budget()
    if max_index_bytes is None:
        max_index_bytes = _resolve_wire_index_budget()
    sroot = _resolve_state_dir(root)
    wdir = sroot / "possess" / "proxyd" / "wire"
    rep: dict[str, Any] = {
        "wire_dir": str(wdir),
        "body_bytes_before": 0, "body_files_before": 0,
        "body_bytes_freed": 0, "body_files_removed": 0,
        "index_bytes_before": 0, "index_lines_before": 0,
        "index_bytes_freed": 0, "index_lines_dropped": 0,
    }
    if not wdir.is_dir():
        return rep
    # ── 原始 body：位元組上限，保留最新 ──
    bodies: list[tuple[float, int, pathlib.Path]] = []
    total = 0
    for f in wdir.iterdir():
        if f.name == "index.jsonl" or not f.is_file() or f.is_symlink():
            continue
        try:
            st = f.lstat()
        except OSError:
            continue
        bodies.append((st.st_mtime, st.st_size, f))
        total += st.st_size
    rep["body_bytes_before"] = total
    rep["body_files_before"] = len(bodies)
    if max_body_bytes > 0 and total > max_body_bytes:
        bodies.sort(key=lambda t: t[0])  # 最舊在前
        for _mt, sz, f in bodies:
            if total <= max_body_bytes or (budget is not None and budget.expired()):
                break
            if not dry_run:
                with contextlib.suppress(OSError):
                    f.unlink(missing_ok=True)
            total -= sz
            rep["body_bytes_freed"] += sz
            rep["body_files_removed"] += 1
    # ── index.jsonl：保留最新完整行 ──
    ip = wdir / "index.jsonl"
    try:
        isz = ip.lstat().st_size if ip.is_file() else 0
    except OSError:
        isz = 0
    rep["index_bytes_before"] = isz
    if max_index_bytes > 0 and isz > max_index_bytes:
        keep_bytes = max(4096, max_index_bytes // 2)
        try:
            raw = ip.read_bytes()
        except OSError:
            raw = b""
        tail = raw[-keep_bytes:]
        nl = tail.find(b"\n")
        if 0 <= nl < len(tail) - 1:
            tail = tail[nl + 1:]
        if not dry_run and tail != raw:
            try:
                atomic_write_text(ip, tail.decode("utf-8", errors="replace"))
            except OSError:
                tail = raw  # 重寫失敗＝不動原檔（fail-open）
        freed = max(0, len(raw) - len(tail))
        if freed > 0:
            rep["index_bytes_freed"] = freed
            rep["index_lines_before"] = raw.count(b"\n")
            rep["index_lines_dropped"] = max(0, raw.count(b"\n") - tail.count(b"\n"))
    return rep


def compact_session_hooks(
    root: pathlib.Path | None = None,
    *,
    max_file_bytes: int = DEFAULT_HOOKS_MAX_FILE_BYTES,
    keep_sessions: int = DEFAULT_HOOKS_KEEP_SESSIONS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """收緊 `possess/hooks` 的 per-session 事件 jsonl（2026-10-28 Axis 2 最優先）。

    每個 agent session 一個 `pi_<uuid>.jsonl`（canary／session_start…），
    `vrun/attest.read_hook_events` 依 run_id 讀**當下 session** 的事件做對帳。
    單檔超 `max_file_bytes` 保留最新完整行；session 數超 `keep_sessions` 保留最新。
    被刪 session 的事件誠實 UNKNOWN（不是 0、不是 PASS）。fail-open。
    """
    sroot = _resolve_state_dir(root)
    hdir = sroot / "possess" / "hooks"
    rep: dict[str, Any] = {
        "hooks_dir": str(hdir),
        "bytes_before": 0, "files_before": 0,
        "bytes_freed": 0, "files_removed": 0, "files_truncated": 0,
    }
    if not hdir.is_dir():
        return rep
    files: list[tuple[float, int, pathlib.Path]] = []
    total = 0
    for f in hdir.iterdir():
        if not f.is_file() or f.is_symlink() or not f.name.endswith(".jsonl"):
            continue
        try:
            st = f.lstat()
        except OSError:
            continue
        files.append((st.st_mtime, st.st_size, f))
        total += st.st_size
    rep["bytes_before"] = total
    rep["files_before"] = len(files)
    # session 數上限：先保留最新 keep_sessions 個、刪超額舊 session（避免先截斷再刪除重複計入 bytes_freed）
    files.sort(key=lambda t: t[0], reverse=True)  # 最新在前
    kept_files = files[:keep_sessions] if keep_sessions >= 0 else []
    drop_files = files[keep_sessions:] if keep_sessions >= 0 else files
    for _mt, sz, f in drop_files:
        if not dry_run:
            with contextlib.suppress(OSError):
                f.unlink(missing_ok=True)
        rep["bytes_freed"] += sz
        rep["files_removed"] += 1
    # 單檔上限：對保留下來的 session 保留最新完整行
    for _mt, sz, f in kept_files:
        if sz <= max_file_bytes:
            continue
        keep_bytes = max(4096, max_file_bytes // 2)
        try:
            raw = f.read_bytes()
        except OSError:
            continue
        tail = raw[-keep_bytes:]
        nl = tail.find(b"\n")
        if 0 <= nl < len(tail) - 1:
            tail = tail[nl + 1:]
        if tail == raw:
            continue
        if not dry_run:
            try:
                atomic_write_text(f, tail.decode("utf-8", errors="replace"))
            except OSError:
                continue
        rep["bytes_freed"] += max(0, len(raw) - len(tail))
        rep["files_truncated"] += 1
    return rep


def _growth_snapshot(sroot: pathlib.Path) -> dict[str, Any]:
    """round 186：算一筆 `~/.vacant` 用量快照（唯讀；出錯照拋，由呼叫端 fail-open）。

    schema 與 `ops/vlab/tools/vacant_growth_log.py` 同欄位（ts/home/total_bytes/
    per_dir_bytes/objects_files/gc_last），另加 `source` 標明來源；兩份 JSONL 可併排。
    """
    sroot = _resolve_state_dir(sroot)
    rec: dict[str, Any] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "home": str(sroot),
        "total_bytes": 0,
        "source": "auto_gc",
    }
    if not sroot.is_dir():
        rec["note"] = "home missing"
        return rec
    rec["total_bytes"] = _tree_size(sroot)
    per_dir: dict[str, int] = {}
    for d in sorted(p for p in sroot.iterdir() if p.is_dir()):
        per_dir[d.name] = _tree_size(d)
    rec["per_dir_bytes"] = per_dir
    obj = sroot / "trace" / "objects"
    if obj.is_dir():
        rec["objects_files"] = sum(1 for _ in obj.glob("**/*") if _.is_file())
    rep = sroot / AUTO_GC_REPORT_NAME
    if rep.is_file():
        try:
            r = json.loads(rep.read_text(encoding="utf-8"))
            rec["gc_last"] = {
                "status": r.get("status"),
                "target_reached": (r.get("trace") or {}).get("target", {}).get("target_reached"),
            }
        except (OSError, ValueError):
            pass
    return rec


def record_growth_point(root: pathlib.Path | None = None) -> dict[str, Any]:
    """round 186（ASSIGNMENT 🔴 最優先：「量它從零開始一天長多少」）：auto gc 每次真跑
    自動記一筆用量點進 `$VACANT_HOME/growth.jsonl`。

    - **零設定、fail-open**：快照出錯只回 `ok=False`＋錯誤訊息，不拋（gc 主路徑不受影響）。
    - **去重**：同一分鐘＋同一 home 的舊筆由本筆取代（`--force` 連跑不濫記）。
    - **位元組硬上限**（`DEFAULT_GROWTH_LOG_BYTES`）：超標淘汰最舊行、最新行必留；
      無效行直接丟。原子寫入，不半截。
    """
    sroot = _resolve_state_dir(root)
    path = sroot / AUTO_GC_GROWTH_LOG_NAME
    out: dict[str, Any] = {"status": "error", "ok": False, "path": str(path)}
    try:
        rec = _growth_snapshot(sroot)
        minute = rec["ts"][:16]
        lines: list[str] = []
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    last = json.loads(line)
                    if last.get("home") == rec["home"] and str(last.get("ts", ""))[:16] == minute:
                        continue  # 同分鐘同 home：本筆取代舊筆
                except ValueError:
                    continue  # 無效行：丟（量具不背外人的垃圾）
                lines.append(line)
        lines.append(json.dumps(rec, ensure_ascii=False))
        while (len(lines) > 1 and
               sum(len(l.encode("utf-8")) + 1 for l in lines) > DEFAULT_GROWTH_LOG_BYTES):
            lines.pop(0)  # 最舊優先淘汰；最新行（本筆）必留
        atomic_write_text(path, "\n".join(lines) + "\n")
        out.update({"status": "ok", "ok": True, "record": rec})
    except Exception as e:  # noqa: BLE001 — fail-open：量具錯誤不得拖垮 gc
        out["status"] = "error"
        out["error"] = f"{type(e).__name__}: {e}"[:300]
    return out


def auto_gc(
    root: pathlib.Path | None = None,
    work_root: pathlib.Path | None = None,
    *,
    min_interval_s: float = AUTO_GC_MIN_INTERVAL_S,
    budget_s: float = AUTO_GC_BUDGET_S,
    force: bool = False,
    dry_run: bool = False,
    target_bytes: int | None = None,
) -> dict[str, Any]:
    """零設定自動 gc：單例鎖（flock）＋頻率限制＋時間預算，全程 fail-open。

    - **單例**：`$VACANT_HOME/gc.lock` 用 `fcntl.flock` 非阻塞取鎖；持鎖行程死掉時 OS 自動
      釋放，不會留死鎖。拿不到鎖 → `skipped_locked`。
    - **頻率**：`$VACANT_HOME/gc_last.json` 記上次真跑的 ts；未到間隔 → `skipped_rate_limited`
      （`force=True` 跳過）。
    - **預算**：`gc_all(budget=_Budget(now+budget_s))`，各迴圈在邊界檢查並停下。
    - **fail-open**：任何例外 → `status="error"`＋錯誤訊息，不拋不阻（掛鉤路徑永遠放行）。
    - **dry_run**：只估算不刪除、不取鎖不計頻（供人檢視）。

    回傳結構：`{"status": "ok"|"skipped_rate_limited"|"skipped_locked"|"error", "ok": bool, ...}`。
    """
    sroot = _resolve_state_dir(root)
    wroot = _resolve_work_dir(work_root)
    rep: dict[str, Any] = {"status": "error", "ok": False, "state_dir": str(sroot)}
    try:
        if target_bytes is None:
            target_bytes = _resolve_auto_budget()
        if dry_run:
            rep.update(gc_all(root=sroot, work_root=wroot, dry_run=True, target_bytes=target_bytes,
                              orphan_grace_s=AUTO_GC_ORPHAN_GRACE_S))
            rep["status"] = "dry_run"
            rep["ok"] = True
            return rep

        sroot.mkdir(parents=True, exist_ok=True)
        lock_path = sroot / AUTO_GC_LOCK_NAME
        last_path = sroot / AUTO_GC_LAST_NAME
        report_path = sroot / AUTO_GC_REPORT_NAME

        lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            import fcntl
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                rep["status"] = "skipped_locked"
                rep["reason"] = "another gc is running (lock held)"
                return rep
            if not force:
                try:
                    last = json.loads(last_path.read_text(encoding="utf-8"))
                    if time.time() - float(last.get("ts", 0)) < min_interval_s:
                        rep["status"] = "skipped_rate_limited"
                        rep["reason"] = f"last gc {int(time.time() - float(last['ts']))}s ago < {int(min_interval_s)}s"
                        rep["last"] = last
                        return rep
                except (OSError, ValueError, KeyError):
                    pass  # 沒有上次記錄或讀不到 → 照跑

            t0 = time.time()
            budget = _Budget(t0 + budget_s)
            body = gc_all(root=sroot, work_root=wroot, dry_run=False, budget=budget,
                          target_bytes=target_bytes, orphan_grace_s=AUTO_GC_ORPHAN_GRACE_S)
            elapsed = time.time() - t0
            body.update({
                "status": "ok",
                "ok": True,
                "elapsed_s": round(elapsed, 3),
                "budget_s": budget_s,
                "auto": True,
            })
            if aborted := body.get("aborted"):
                body["status"] = "ok_partial"
            # 寫回頻與報告（原子寫）
            summary = {"ts": t0, "elapsed_s": body["elapsed_s"], "bytes_freed": body["bytes_freed"],
                       "files_removed": body["files_removed"], "status": body["status"]}
            with contextlib.suppress(OSError):
                _atomic_write_json(last_path, summary)
            with contextlib.suppress(OSError):
                _atomic_write_json(report_path, body)
            # round 186：記一筆用量點（「從零開始一天長多少」的自動量測；fail-open，
            # 快照出錯只記 body、不影響 gc 結果）
            body["growth"] = record_growth_point(sroot)
            return body
        finally:
            with contextlib.suppress(OSError):
                import fcntl
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)
    except Exception as e:  # noqa: BLE001 — fail-open：出錯只記不拋
        rep["status"] = "error"
        rep["error"] = f"{type(e).__name__}: {e}"[:300]
        with contextlib.suppress(OSError):
            _atomic_write_json(sroot / AUTO_GC_REPORT_NAME, rep)
        return rep


def usage_report(
    root: pathlib.Path | None = None,
    work_root: pathlib.Path | None = None,
    *,
    with_estimate: bool = True,
) -> dict[str, Any]:
    """`vacant usage`：總用量、分區、每專案、物件前 10、可回收估算、上次 gc 結果。

    估算走 `gc_all(dry_run=True)`：只計算不刪除、不取鎖不計頻，失敗不阻（回 `error` 欄位）。
    """
    sroot = _resolve_state_dir(root)
    wroot = _resolve_work_dir(work_root)
    out: dict[str, Any] = {
        "state_dir": str(sroot),
        "work_dir": str(wroot),
        "totals": {},
        "areas": {},
        "objects": {},
        "projects": [],
    }
    try:
        out["totals"]["state_dir"] = _tree_size(sroot)
        out["totals"]["work_dir"] = _tree_size(wroot)
        for name, sub in (
            ("trace_objects", sroot / "trace" / "objects"),
            ("trace_projects", sroot / "trace" / "projects"),
            ("intake", sroot / "intake"),
            ("quarantine", sroot / "quarantine"),
            ("possess", sroot / "possess"),
            ("possess_wire", sroot / "possess" / "proxyd" / "wire"),
            ("possess_hooks", sroot / "possess" / "hooks"),
            ("adapters", sroot / "adapters"),
        ):
            out["areas"][name] = _tree_size(sub)
        restart_runs, restart_bytes = _restart_work_stats(wroot)
        out["areas"]["restart_work"] = restart_bytes
        # 物件前 10
        obj_root = sroot / "trace" / "objects"
        if obj_root.is_dir():
            tops: list[tuple[int, str]] = []
            n_obj = 0
            b_obj = 0
            for sub in obj_root.iterdir():
                if not sub.is_dir():
                    continue
                for f in sub.iterdir():
                    try:
                        sz = f.stat().st_size
                    except OSError:
                        sz = 0
                    n_obj += 1
                    b_obj += sz
                    tops.append((sz, f.name))
            tops.sort(reverse=True)
            out["objects"] = {
                "count": n_obj,
                "bytes": b_obj,
                "top": [{"sha256": name, "bytes": sz} for sz, name in tops[:10]],
            }
        # 2026-10-28 Axis 2：使用量上限（自動 gc 的收縮目標）
        _budget = _resolve_auto_budget()
        out["budget"] = {
            "trace_objects_bytes": (out.get("objects") or {}).get("bytes", 0),
            "budget_bytes": _budget,
            "within_budget": (_budget is None)
            or ((out.get("objects") or {}).get("bytes", 0) <= _budget),
            "override_env": "VACANT_TRACE_BUDGET_BYTES",
        }
        # 2026-10-28 Axis 2 最優先：模型通道 wire 捕獲上限
        out["budget"]["wire"] = {
            "wire_bytes": out["areas"].get("possess_wire", 0),
            "hooks_bytes": out["areas"].get("possess_hooks", 0),
            "wire_body_budget_bytes": _resolve_wire_body_budget(),
            "wire_index_budget_bytes": _resolve_wire_index_budget(),
            "override_env": ["VACANT_WIRE_BODY_BYTES", "VACANT_WIRE_INDEX_BYTES"],
        }
        rw_cap_raw = _resolve_restart_work_budget()
        rw_cap: int | None = rw_cap_raw if rw_cap_raw > 0 else None
        out["budget"]["restart_work"] = {
            "bytes": restart_bytes,
            "runs": restart_runs,
            "cap_bytes": rw_cap,
            "within_budget": (rw_cap is None) or (restart_bytes <= rw_cap),
            "override_env": "VACANT_RESTART_WORK_CAP_BYTES",
        }
        # 2026-10-29 round 168（ASSIGNMENT 🔴 最優先、驗收條件 1 → 常規量具）：
        # 穩態封頂＝各分組上限的**加總**（STABLE_ENVELOPE_BYTES；口徑與理由見
        # ops/packets/disk_top_priority.md §3/§4）＋各分組餘量。⚠ 它不是一條程式
        # 保證的單一硬上限——`note` 必須自報這一點，避免被讀成單一開關。
        # 量具失敗不阻報告其餘部分（fail-open）。
        try:
            # round 176：封頂帳目（每個 top-level 組件都要有命名上限；不在註冊表
            # 的組件 → 量具不得宣稱「在封頂內」）。唯讀、fail-open。
            acct = envelope_accounting(sroot)
            tr_bytes = (out.get("objects") or {}).get("bytes", 0)
            tr_cap = _resolve_auto_budget()
            wire_total = out["areas"].get("possess_wire", 0)
            idx_f = sroot / "possess" / "proxyd" / "wire" / "index.jsonl"
            try:
                idx_bytes = idx_f.stat().st_size if idx_f.is_file() else 0
            except OSError:
                idx_bytes = 0
            body_bytes = max(wire_total - idx_bytes, 0)
            body_cap_raw = _resolve_wire_body_budget()
            idx_cap_raw = _resolve_wire_index_budget()
            body_cap: int | None = body_cap_raw if body_cap_raw > 0 else None
            idx_cap: int | None = idx_cap_raw if idx_cap_raw > 0 else None
            total = (out.get("totals", {}).get("state_dir", 0)
                     + out.get("totals", {}).get("work_dir", 0))
            groups = [
                {"name": "trace_objects", "bytes": tr_bytes, "cap_bytes": tr_cap,
                 "headroom_bytes": (tr_cap - tr_bytes) if tr_cap is not None else None},
                {"name": "wire_body", "bytes": body_bytes, "cap_bytes": body_cap,
                 "headroom_bytes": (body_cap - body_bytes) if body_cap is not None else None},
                {"name": "wire_index", "bytes": idx_bytes, "cap_bytes": idx_cap,
                 "headroom_bytes": (idx_cap - idx_bytes) if idx_cap is not None else None},
                {"name": "restart_work", "bytes": restart_bytes, "cap_bytes": rw_cap,
                 "headroom_bytes": (rw_cap - restart_bytes) if rw_cap is not None else None},
            ]
            within_groups = all(
                g["cap_bytes"] is None or g["bytes"] <= g["cap_bytes"]
                for g in groups
            )
            out["envelope"] = {
                "planned_steady_state_bytes": STABLE_ENVELOPE_BYTES,
                "note": ("各分組上限的加總（trace objects 64 MiB ＋ projects 子 32 MiB ＋"
                         "wire body 96 MiB ＋ wire index 8 MiB＋intake 總 8 MiB＋"
                         "quarantine 總 16 MiB＋restart_work 16 MiB＋日誌 2 MiB/檔＋固定安裝面 1 MiB/件），"
                         "不是一條單一開關；每個 top-level 組件都須有命名上限"
                         "（accounting.unaccounted 為空、accounting.within_caps 為真才算帳目完整）；"
                         "口徑與理由見 ops/packets/disk_top_priority.md §3/§4"),
                "total_bytes": total,
                "within_envelope": (total <= STABLE_ENVELOPE_BYTES) and within_groups
                and acct["accounting_complete"] and acct["within_caps"],
                "pct_of_envelope": round(100.0 * total / STABLE_ENVELOPE_BYTES, 2),
                "groups": groups,
                "accounting": acct,
            }
        except Exception:  # noqa: BLE001 — 封頂量具失敗不阻報告（fail-open）
            pass
        # 每專案
        pdir = sroot / "trace" / "projects"
        if pdir.is_dir():
            projs = []
            for p in sorted(pdir.iterdir()):
                if not p.is_dir():
                    continue
                info: dict[str, Any] = {"project": p.name, "bytes": _tree_size(p)}
                with contextlib.suppress(OSError, ValueError):
                    meta = json.loads((p / "project.json").read_text(encoding="utf-8"))
                    if isinstance(meta, dict) and meta.get("workspace"):
                        info["workspace"] = str(meta["workspace"])
                chain_files_to_count = []
                for q in p.iterdir():
                    if q.is_file():
                        if q.name == "chain.ndjson" or (q.name.startswith("chain-") and (q.name.endswith(".ndjson") or q.name.endswith(".ndjson.gz"))):
                            chain_files_to_count.append(q)
                total_events = 0
                for q in chain_files_to_count:
                    with contextlib.suppress(OSError, EOFError, zlib.error):
                        if q.name.endswith(".gz"):
                            import gzip
                            with gzip.open(q, "rt", encoding="utf-8", errors="replace") as gz_f:
                                total_events += sum(1 for ln in gz_f if ln.strip())
                        else:
                            total_events += sum(1 for ln in q.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip())
                if chain_files_to_count:
                    info["chain_events"] = total_events
                try:
                    mts = [q.stat().st_mtime for q in chain_files_to_count] if chain_files_to_count else [p.stat().st_mtime]
                    info["last_activity"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(max(mts)))
                except OSError:
                    pass
                projs.append(info)
            projs.sort(key=lambda r: r["bytes"], reverse=True)
            out["projects"] = projs
        # 上次 gc
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            out["last_gc"] = json.loads((sroot / AUTO_GC_REPORT_NAME).read_text(encoding="utf-8"))
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            out["last_gc_meta"] = json.loads((sroot / AUTO_GC_LAST_NAME).read_text(encoding="utf-8"))
        # 可回收估算（dry-run；不取鎖不計頻）
        if with_estimate:
            try:
                est = gc_all(root=sroot, work_root=wroot, dry_run=True)
                out["reclaimable_estimate"] = {"bytes": est["bytes_freed"], "files": est["files_removed"]}
            except Exception as e:  # noqa: BLE001 — 估算失敗不阻
                out["reclaimable_estimate"] = {"error": f"{type(e).__name__}: {e}"[:200]}
    except Exception as e:  # noqa: BLE001 — fail-open
        out["error"] = f"{type(e).__name__}: {e}"[:300]
    return out


def usage_main(argv: list[str] | None = None) -> int:
    """`vacant usage` CLI：預設人類可讀，`--json` 結構化。"""
    raw = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(prog="vacant usage", description="Vacant 磁碟用量檢視")
    ap.add_argument("--state-dir", type=pathlib.Path, default=None)
    ap.add_argument("--work-dir", type=pathlib.Path, default=None)
    ap.add_argument("--no-estimate", action="store_true", help="不算可回收估算（快一點）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(raw)
    rep = usage_report(args.state_dir, args.work_dir, with_estimate=not args.no_estimate)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0
    h = _human_bytes
    tot = rep.get("totals", {})
    print(f"Vacant 磁碟用量（{rep['state_dir']}）")
    print("  （數字是 apparent size＝st_size 加總（du -sb 同義）；du -sh 數的是已分配 block，兩者可能不同）")
    if "state_dir" in tot:
        print(f"  狀態目錄總計  : {h(tot['state_dir'])}")
    for name, b in rep.get("areas", {}).items():
        print(f"  · {name:<16}: {h(b)}")
    if "work_dir" in tot:
        rw_info = (rep.get("budget") or {}).get("restart_work") or {}
        rw_runs = rw_info.get("runs", 0)
        rw_note = f"，含 {rw_runs} 次 restart" if rw_runs else ""
        print(f"  工作區目錄    : {h(tot['work_dir'])}（{rep['work_dir']}{rw_note}）")
    ob = rep.get("objects", {})
    if ob:
        print(f"  trace 物件    : {ob['count']:,} 個、{h(ob['bytes'])}")
        for t in ob.get("top", [])[:5]:
            print(f"    {h(t['bytes']):>10}  {t['sha256'][:16]}…")
    bu = rep.get("budget", {})
    if bu and bu.get("budget_bytes") is not None:
        state = "✓ 在上限內" if bu.get("within_budget") else "⚠ 超上限（vacant gc --auto 會收縮）"
        print(f"  使用量上限    : {h(bu['budget_bytes'])}（trace 物件 {h(bu.get('trace_objects_bytes', 0))}）{state}")
    envl = rep.get("envelope")
    if isinstance(envl, dict) and envl.get("planned_steady_state_bytes") is not None:
        cap = envl["planned_steady_state_bytes"]
        # 封頂以 MiB 定義（64/96/8/256 MiB）：整 MiB 就印 MiB（「256 MiB」），
        # 非整（使用者 env 覆寫）才退回 _human_bytes 的 MB 口徑。
        def _capfmt(n: int) -> str:
            return f"{n // (1024 * 1024)} MiB" if n % (1024 * 1024) == 0 else h(n)
        acct = envl.get("accounting") or {}
        unacc = acct.get("unaccounted") or []
        if envl.get("within_envelope"):
            mark = "✓ 在封頂內"
        elif unacc:
            mark = "⚠ 帳目不完整（有無命名上限的 top-level 組件）"
        elif acct.get("overrun") or acct.get("sub_overrun"):
            mark = "⚠ 有組件超命名上限（只報告、不刪除）"
        else:
            mark = "⚠ 超封頂（vacant gc --auto 會逐組收縮）"
        print(f"  穩態封頂    : 總計 {h(envl['total_bytes'])} / {_capfmt(cap)}（{envl['pct_of_envelope']}%）{mark}")
        for g in envl.get("groups", []):
            if g.get("cap_bytes") is None:
                print(f"    · {g['name']:<13}: {h(g['bytes'])}（上限已關）")
                continue
            ok = g["bytes"] <= g["cap_bytes"]
            tail = (f"✓ 餘量 {h(g['cap_bytes'] - g['bytes'])}" if ok
                    else "⚠ 超上限（vacant gc --auto 會收縮）")
            print(f"    · {g['name']:<13}: {h(g['bytes'])} / {_capfmt(g['cap_bytes'])} {tail}")
        if unacc:
            print(f"    ⚠ 無命名上限的組件: {', '.join(unacc)}（只報告、不刪除；"
                  "新增 top-level 寫入必須在 retention.ENVELOPE_COMPONENTS 註冊）")
        for name, v in (acct.get("overrun") or {}).items():
            print(f"    ⚠ {name} 超命名上限: {h(v['bytes'])} / {h(v['cap_bytes'])}"
                  "（只報告、不刪除；上限見 retention.COMPONENT_TOTAL_CAPS 或 ENVELOPE_COMPONENTS）")
        for name, v in (acct.get("sub_overrun") or {}).items():
            print(f"    ⚠ {name} 超命名子上限: {h(v['bytes'])} / {h(v['cap_bytes'])}"
                  "（只報告、不刪除；子上限見 retention.SUBDIR_TOTAL_CAPS）")
        print("    └ 封頂＝各分組上限的加總，不是一條單一開關；每個 top-level 組件都須有命名上限"
              "（ops/packets/disk_top_priority.md §3/§4）")
    for pj in rep.get("projects", [])[:10]:
        extra = f"  （{pj['chain_events']} 步）" if pj.get("chain_events") is not None else ""
        print(f"  專案 {pj['project']}: {h(pj['bytes'])}{extra}  {pj.get('last_activity', '')}")
    est = rep.get("reclaimable_estimate")
    if isinstance(est, dict) and "bytes" in est:
        print(f"  可回收（估算）: {h(est['bytes'])}（{est['files']} 個檔案；vacant gc --dry-run 可預覽）")
    if isinstance(est, dict) and "error" in est:
        print(f"  可回收（估算）: 失敗：{est['error']}")
    meta = rep.get("last_gc_meta")
    if isinstance(meta, dict) and meta.get("ts"):
        print(f"  上次自動 gc   : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(meta['ts']))}"
              f"  釋放 {h(meta.get('bytes_freed', 0))}（{meta.get('status')}）")
    if rep.get("error"):
        print(f"  （部分統計失敗：{rep['error']}）")
    return 0


def _human_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.2f} MB"
    return f"{n / (1024 * 1024 * 1024):.2f} GB"


def _parse_size(s: str) -> int:
    """`--target-bytes` 的值：整數位元組，或帶 K/M/G 後綴（如 `256M`、`1G`）。"""
    s = s.strip().upper()
    mult = 1
    if s and s[-1] in "KMG":
        mult = {"K": 1024, "M": 1024 * 1024, "G": 1024 * 1024 * 1024}[s[-1]]
        s = s[:-1]
    try:
        v = int(s, 10)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expecting bytes or K/M/G suffix, got {s!r}")
    if v < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return v * mult


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="vacant gc",
        description="清理 Vacant 留下的工作區副本、未改動檔案副本、舊隔離物件與過大日誌（保留所有簽章鏈可驗）",
    )
    ap.add_argument("--state-dir", type=pathlib.Path, default=None,
                    help="Vacant 狀態根目錄（預設 $VACANT_HOME 或 ~/.vacant）")
    ap.add_argument("--work-dir", type=pathlib.Path, default=None,
                    help="vacant do 工作區根目錄（預設 $VACANT_WORK 或 ~/.vacant-work）")
    ap.add_argument("--vrun-dir", type=pathlib.Path, action="append", default=[],
                    help="額外清理的 vacant run 輸出目錄（可重複；移除 _frozen_ws/_origin_ws/wire_RUN-ON）")
    ap.add_argument("--keep-steps", type=int, default=None,
                    help="每個專案保留完整步驟版本的最近步數（須搭配 --allow-breaking-chain-references 才會驅逐鏈引用物件）")
    ap.add_argument("--keep-runs", type=int, default=DEFAULT_KEEP_RUNS,
                    help=f"每個任務保留 ~/.vacant-work 的最近執行數（預設 {DEFAULT_KEEP_RUNS}）")
    ap.add_argument("--max-age-days", type=float, default=None,
                    help="只清理早於 N 天的非必要物件（預設立即清理冗餘副本）")
    ap.add_argument("--target-bytes", type=_parse_size, default=None, metavar="N",
                    help="trace 版本庫預算上限（如 256M／1G）：預設只回收未被引用的孤立物件；"
                         "若仍超標則回報 budget_unmet（不刪除鏈引用物件），除非明確加上 --allow-breaking-chain-references")
    ap.add_argument("--older-than-hours", type=float, default=None,
                    help="只清理超過指定小時數的非必要物件（例如 0.5 代表 30 分鐘前）")
    ap.add_argument("--verify", action="store_true",
                    help="清理後自動對保留之專案執行 Recorder.verify() 驗簽，確保簽章鏈 100%% 完好")
    ap.add_argument("--verify-objects", action="store_true",
                    help="清理後檢查所有簽章鏈引用的物件是否仍存在於 trace/objects/，未經說明的缺失或損毀則退出碼 1")
    ap.add_argument("--aggressive", action="store_true",
                    help="積極模式：只留 1 份候選、清空所有 ~/.vacant-work 舊目錄（搭配 --allow-breaking-chain-references 時亦只留最近 10 步物件）")
    ap.add_argument("--allow-breaking-chain-references", action="store_true",
                    help="DESTRUCTIVE OPT-IN: 允許 GC 依 --target-bytes／--keep-steps／--aggressive 驅逐仍被簽章鏈引用的非結構物件，"
                         "並在刪除前於每條受影響的鏈上簽寫 objects_evicted 事件（不可與 --auto 併用）")
    ap.add_argument("--auto", action="store_true",
                    help="零設定自動 gc：單例鎖＋頻率限制（預設 1h）＋時間預算（預設 30s），fail-open；絕不刪除鏈引用物件")
    ap.add_argument("--force", action="store_true",
                    help="跳過頻率限制（仍受單例鎖保護）")
    ap.add_argument("--min-interval-s", type=float, default=AUTO_GC_MIN_INTERVAL_S,
                    help=f"--auto 的頻率限制秒數（預設 {int(AUTO_GC_MIN_INTERVAL_S)}）")
    ap.add_argument("--budget-s", type=float, default=AUTO_GC_BUDGET_S,
                    help=f"--auto 的時間預算秒數（預設 {int(AUTO_GC_BUDGET_S)}）")
    ap.add_argument("--dry-run", action="store_true",
                    help="只計算可釋放空間，不實際刪除任何檔案")
    ap.add_argument("--json", action="store_true", help="輸出 JSON")
    return ap


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw[:1] in (["gc"], ["clean"]):
        raw = raw[1:]
    if raw[:1] == ["usage"]:
        return usage_main(raw[1:])
    args = build_parser().parse_args(raw)
    if args.auto and args.allow_breaking_chain_references:
        print("vacant gc: --allow-breaking-chain-references cannot be combined with --auto",
              file=sys.stderr)
        return 2
    if args.auto:
        rep = auto_gc(
            args.state_dir,
            args.work_dir,
            min_interval_s=args.min_interval_s,
            budget_s=args.budget_s,
            force=args.force,
            dry_run=args.dry_run,
            target_bytes=args.target_bytes,
        )
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            st = rep["status"]
            if st in ("ok", "ok_partial"):
                tail = f"（時間預算內未完成，停在安全點）" if st == "ok_partial" else ""
                print(f"自動 gc {tail}: 釋放 {_human_bytes(rep['bytes_freed'])}"
                      f"（{rep['files_removed']} 個檔案，{rep.get('elapsed_s', '?')}s）")
                if rep.get("budget_unmet"):
                    held = rep.get("referenced_bytes_held", 0)
                    print(f"  NOTE: budget_unmet — {_human_bytes(held)} still held by chain-referenced "
                          f"objects (auto GC never deletes chain-referenced objects; "
                          f"run `vacant gc --allow-breaking-chain-references` to opt in)")
                print("  （簽章鏈完整保留；vacant usage 看用量）")
            elif st == "dry_run":
                print(f"自動 gc 預覽（--dry-run，未刪除）: 可釋放 {_human_bytes(rep['bytes_freed'])}"
                      f"（{rep['files_removed']} 個檔案）")
                if rep.get("budget_unmet"):
                    held = rep.get("referenced_bytes_held", 0)
                    print(f"  NOTE: budget_unmet — {_human_bytes(held)} held by chain-referenced objects "
                          f"(not deleted by default)")
            elif st == "skipped_rate_limited":
                print(f"自動 gc 跳過：{rep.get('reason', 'rate limit')}（--force 可強制）")
            elif st == "skipped_locked":
                print("自動 gc 跳過：另一支 gc 正在執行")
            else:
                print(f"自動 gc 失敗（fail-open，未影響任何資料）: {rep.get('error', st)}")
        return 0 if rep.get("ok") else 1
    rep = gc_all(
        root=args.state_dir,
        work_root=args.work_dir,
        vrun_dirs=args.vrun_dir,
        keep_recent_steps=args.keep_steps,
        keep_runs_per_task=args.keep_runs,
        max_age_days=args.max_age_days,
        older_than_hours=args.older_than_hours,
        aggressive=args.aggressive,
        dry_run=args.dry_run,
        verify=args.verify,
        verify_objects=args.verify_objects,
        target_bytes=args.target_bytes,
        allow_breaking_chain_references=args.allow_breaking_chain_references,
    )
    ok_all = rep.get("verify_ok", True) and rep.get("objects_ok", True)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if ok_all else 1
    mode_tag = "（預覽 --dry-run，未刪除）" if rep["dry_run"] else "✓ 已清理"
    print(f"{mode_tag} 釋放空間：{_human_bytes(rep['bytes_freed'])}（共處理 {rep['files_removed']} 個檔案／項目）")
    tinfo = rep["trace"].get("target")
    if tinfo is not None:
        if tinfo.get("budget_unmet"):
            tag = "⚠ 預算未達標（budget_unmet）"
        elif tinfo["target_reached"] and not tinfo["aborted"]:
            tag = "✓ 已達標"
        else:
            tag = "（預算內未達標）"
        print(f"  · trace 版本庫   : 釋放 {_human_bytes(rep['trace']['bytes_freed'])} "
              f"（掃描 {rep['trace']['projects_scanned']} 個專案，保留 {rep['trace']['kept_blobs']} 個必要物件）")
        tgt_b = tinfo["target_bytes"]
        tgt_str = (f"{tgt_b // (1024 * 1024)} MiB"
                   if tgt_b >= 1024 * 1024 and tgt_b % (1024 * 1024) == 0
                   else _human_bytes(tgt_b))
        print(f"    └ 目標 {tgt_str} {tag}: 現餘 {_human_bytes(tinfo['bytes_remaining'])}")
        if tinfo.get("budget_unmet"):
            held = tinfo.get("referenced_bytes_held", rep["trace"].get("referenced_bytes_held", 0))
            print(f"    └ NOTE: budget_unmet — {_human_bytes(held)} still held by chain-referenced "
                  f"objects (never deleted by default; use --allow-breaking-chain-references to opt in)")
    else:
        print(f"  · trace 版本庫   : 釋放 {_human_bytes(rep['trace']['bytes_freed'])} "
              f"（掃描 {rep['trace']['projects_scanned']} 個專案，保留 {rep['trace']['kept_blobs']} 個必要物件）")
    if args.keep_steps is not None and not args.allow_breaking_chain_references:
        print("    └ NOTE: --keep-steps did not evict chain-referenced objects "
              "(requires --allow-breaking-chain-references)")
    if args.allow_breaking_chain_references and rep["trace"].get("evicted_referenced_count", 0) > 0:
        print(f"    └ WARNING: evicted {rep['trace']['evicted_referenced_count']} chain-referenced "
              f"object(s) under --allow-breaking-chain-references (recorded via signed objects_evicted event)")
    print(f"  · quarantine 隔離: 釋放 {_human_bytes(rep['quarantine']['bytes_freed'])} "
          f"（保留 {rep['quarantine']['candidates_kept']} 份候選清單）")
    print(f"  · vacant-work    : 釋放 {_human_bytes(rep['work']['bytes_freed'])} "
          f"（掃描 {rep['work']['runs_scanned']} 次執行）")
    print(f"  · hooks 日誌     : 釋放 {_human_bytes(rep['logs']['bytes_freed'])} "
          f"（截斷 {rep['logs']['logs_compacted']} 個日誌）")
    # 2026-10-28 Axis 2 最優先新增的兩段（wire 捕獲／session 事件）：總計
    # bytes_freed 已含它們，但明細必須逐段顯示，使用者才看得到回收到哪。
    w = rep["wire"]
    print(f"  · 模型 wire    : 釋放 {_human_bytes(w['body_bytes_freed'] + w['index_bytes_freed'])} "
          f"（bodies {w['body_files_removed']} 檔／index 行 {w['index_lines_dropped']}）")
    sh = rep["session_hooks"]
    print(f"  · session 事件 : 釋放 {_human_bytes(sh['bytes_freed'])} "
          f"（刪 {sh['files_removed']} 檔／截斷 {sh['files_truncated']} 檔）")
    if args.vrun_dir:
        print(f"  · vrun 目錄      : 釋放 {_human_bytes(rep['vrun']['bytes_freed'])}")
    if args.verify:
        v_ok_tag = "全數通過 ✓" if rep.get("verify_ok") else "驗證失敗 ✗"
        print(f"  · 鏈驗章 (--verify): {rep.get('verified_projects', 0)} 個專案簽章鏈 {v_ok_tag}")
        if rep.get("verify_errors"):
            for err in rep["verify_errors"]:
                print(f"    - {err}")
    if args.verify_objects:
        orep = rep.get("objects_verify") or {}
        ev_cnt = orep.get("evicted_count", 0)
        if orep.get("ok") and ev_cnt == 0:
            o_ok_tag = "完整 ✓"
        elif orep.get("ok") and ev_cnt > 0:
            o_ok_tag = f"已明確 GC 驅逐 {ev_cnt} 個（0 缺失）"
        else:
            ev_part = f" 明確驅逐 {ev_cnt}" if ev_cnt else ""
            o_ok_tag = f"缺失 {orep.get('missing_count', 0)} 損毀 {orep.get('corrupt_count', 0)}{ev_part} ✗"
        print(f"  · 物件引用 (--verify-objects): {orep.get('present_count', 0)}/{orep.get('referenced_count', 0)} {o_ok_tag}")
        for m in (orep.get("missing") or [])[:10]:
            ref0 = (m.get("refs") or [{}])[0]
            print(f"    - missing {m['sha256'][:16]}… ({m['project']} seq={ref0.get('seq')} {ref0.get('type')}.{ref0.get('field')})")
        for ev in (orep.get("evicted") or [])[:10]:
            ref0 = (ev.get("refs") or [{}])[0]
            print(f"    - evicted by explicit GC {ev['sha256'][:16]}… ({ev['project']} evicted_at_seq={ev.get('evicted_at_seq')} {ref0.get('type')}.{ref0.get('field')})")
    print("  （簽章鏈 chain.ndjson / ledger.ndjson / receipts_*.ndjson 完整保留，離線驗章不變）")
    return 0 if ok_all else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

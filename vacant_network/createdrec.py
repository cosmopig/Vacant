"""createdrec — Vacant 在自己的資料夾裡**建立了哪些頂層項目**的紀錄（`vacant uninstall --purge` 的依據）。

這支在架構裡承重什麼（2026-12-04 第二輪獨立查證）：`--purge` 以前用特徵判斷整個資料夾能不能刪，
`VACANT_HOME=$HOME/proj` 會把專案裡的 `main.py` 一起刪掉、`VACANT_POSSESS_HOME=$HOME/.local` 會刪掉 `~/.local`。
改成：**只刪 Vacant 自己記錄建立的項目**，其他一律不碰。

紀錄檔 `<資料夾>/.vacant-created.json`：

- `root_created`：資料夾本身是不是 Vacant 建的（是而且刪完是空的，才 `rmdir`；永遠不 `rmtree` 資料夾本身）。
- `preexisting`：Vacant 第一次動這個資料夾時，裡面已經有的頂層名稱——**這些永遠不刪**。
- `created`：Vacant 記下自己建立的頂層名稱。

刪除目標＝（`created` ∪ 這個資料夾的固定名冊）－ `preexisting`。固定名冊是 Vacant 會在頂層寫的名稱
（0.9.2 的 `retention.ENVELOPE_COMPONENTS`，加上 possess 狀態目錄的五個名稱）；它讓 `vacant do`、掛鉤等
沒有經過安裝指令就建出來的項目（`trace`、`intake`、`quarantine`、gc 檔）也收得到。

沒有紀錄檔的資料夾（0.9.x 建的）：只刪固定名冊裡的名稱，其他不碰；資料夾本身只在它就是預設的
`~/.vacant` 時才當成 Vacant 建的。

## 誠實邊界

1. 使用者在安裝**之後**自己在資料夾頂層建了一個與名冊同名的項目（例如 `trace/`），會被當成 Vacant 的刪掉。
   名冊外的名稱不會。預設位置 `~/.vacant` 在第一次寫紀錄時已經存在的名冊項目，也當成 0.9.x 的 Vacant 建的。
2. `vacant do`／掛鉤第一次建資料夾時不寫紀錄；那種資料夾照「沒有紀錄檔」處理（只刪名冊名稱）。
3. 只記頂層；頂層項目底下的內容整個屬於那個項目。
"""
from __future__ import annotations

import json
import os
import pathlib
from typing import Any

RECORD = ".vacant-created.json"

#: 0.9.2 在 `$VACANT_HOME` 頂層會寫的名稱（`retention.ENVELOPE_COMPONENTS`，0.9.2 原始碼逐字）。
KNOWN_DATA_092: tuple[str, ...] = ("trace", "possess", "intake", "quarantine", "adapters",
                                   "gc_report.json", "gc_last.json", "gc.lock", "growth.jsonl")
#: possess 的狀態目錄（`VACANT_POSSESS_HOME` 或 `~/.vacant/possess`）頂層會寫的名稱（0.9.2 `possess.py`）。
KNOWN_POSSESS_092: tuple[str, ...] = ("backups", "bin", "proxyd", "state.json", "uninstall_report.json")
#: 本版（修正版開發途中）曾寫過的標記檔；認得它，刪得掉它。
KNOWN_DATA: tuple[str, ...] = KNOWN_DATA_092 + (".vacant-data-dir",)


def load(root: pathlib.Path) -> dict[str, Any] | None:
    p = root / RECORD
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def _save(root: pathlib.Path, d: dict[str, Any]) -> None:
    tmp = root / (RECORD + ".tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, root / RECORD)


def begin(root: pathlib.Path, *, assume_ours: tuple[str, ...] = ()) -> dict[str, Any]:
    """在 Vacant 第一次往 `root` 寫東西**之前**呼叫：記下資料夾在不在、裡面原本有什麼。冪等。

    `assume_ours`：只給**預設位置**（`~/.vacant`、`~/.vacant/possess`）用——0.9.x 已經在那裡建過的
    名冊項目（升級後第一次安裝時已經存在）仍算 Vacant 的，不記成「原本就有」。自訂位置不傳。"""
    d = load(root)
    if d is not None:
        return d
    existed = root.exists()
    pre = sorted(n for n in os.listdir(root) if n not in assume_ours) if existed and root.is_dir() else []
    root.mkdir(parents=True, exist_ok=True)
    d = {"schema": 1, "root_created": not existed, "preexisting": pre, "created": []}
    _save(root, d)
    return d


def note(root: pathlib.Path, names: list[str], *, assume_ours: tuple[str, ...] = ()) -> None:
    """記下 Vacant 建立的頂層名稱（`begin` 之前就存在的不記）。失敗不擋安裝。"""
    try:
        d = begin(root, assume_ours=assume_ours)
        pre = set(d.get("preexisting") or [])
        cur = list(d.get("created") or [])
        for n in names:
            if n and n not in pre and n not in cur and n != RECORD:
                cur.append(n)
        d["created"] = cur
        _save(root, d)
    except OSError:
        pass


def targets(root: pathlib.Path, known: tuple[str, ...], *, default_root: bool) -> tuple[list[str], list[str], bool]:
    """回（要刪的頂層名稱、留下的頂層名稱、資料夾本身是不是 Vacant 建的）。只看現在存在的項目。"""
    d = load(root)
    present = sorted(os.listdir(root)) if root.is_dir() else []
    if d is None:
        want = set(known)
        root_created = default_root
    else:
        want = (set(d.get("created") or []) | set(known)) - set(d.get("preexisting") or [])
        root_created = bool(d.get("root_created"))
    rm = [n for n in present if n in want and n != RECORD]
    keep = [n for n in present if n not in want and n != RECORD]
    return rm, keep, root_created

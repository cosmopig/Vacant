#!/usr/bin/env python3
"""正式批 prompt／答案鍵外洩檢查重掃：依 RUN.json 記錄的 manifest sha 解析清單版本。

凍結檔 ``prompt_answer_leak_check.py`` 只看 RUN.json 當下指向的目錄。正式批發射
期間 ``final/`` 曾被改名成 ``final_prov_*`` 再重產，因此這個 wrapper 先把每個
materials entry 解析到同一個 materials 根目錄下、``manifest.json`` bytes 的 sha256
等於 RUN.json 所記 ``manifest_sha256`` 的 ``final``／``final_prov_*`` 目錄，再呼叫
凍結模組。找不到符合者時不猜；多個符合者的 manifest 必定逐位元相同（這裡仍直接
比對 bytes 確認），此時以目錄名排序的第一個作為報告代表，因為凍結檢查只讀
``manifest.json``，選任一逐位元相同副本不影響掃描結果。

為不複製凍結模組的遮罩、比對、計數或報告邏輯，本檔做了三個薄 monkeypatch：

* ``_material_dir``：凍結模組唯一的清單目錄解析點。它不接收 ``manifest_sha256``，
  所以只在 original ``load_run_root_answers`` 執行期間，依該 run root 的 materials
  順序改成回傳預先解析好的目錄；原始 raw-dir 驗證仍先呼叫凍結版。
* ``load_run_root_answers``：薄 wrapper，只負責解析、記下無值 metadata，並在呼叫
  original implementation 期間安裝上一項的 per-root 解析佇列。
* ``scan_root``：薄 wrapper，只把該 root 掃描期間記下的 metadata 放進
  ``manifest_resolution``；所有掃描、遮罩、比對、計數、pass/fail 與 report schema
  都仍由凍結 implementation 執行。

輸出不寫任何清單絕對路徑；``resolved_dir`` 只寫目錄名。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import sys
from collections import deque
from typing import Any

HERE = pathlib.Path(__file__).resolve()
FROZEN_PATH = HERE.with_name("prompt_answer_leak_check.py")


def _load_frozen():
    spec = importlib.util.spec_from_file_location("prompt_answer_leak_check_frozen", FROZEN_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load frozen leak-check module")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["prompt_answer_leak_check_frozen"] = mod
    spec.loader.exec_module(mod)
    return mod


frozen = _load_frozen()
_original_material_dir = frozen._material_dir
_original_load_run_root_answers = frozen.load_run_root_answers
_original_scan_root = frozen.scan_root

_resolution_events: list[dict[str, Any]] = []
_active_resolution_queue: deque[pathlib.Path] | None = None
_UNRESOLVED_DIRNAME = "__vacant_unresolved_manifest__"


def _extract_material_entries(run_root: pathlib.Path) -> list[Any] | None:
    """Best-effort extraction used only to know what must be resolved.

    The frozen loader remains the authority for validation and error handling.  If
    this extraction cannot understand RUN.json, no resolution queue is installed
    and the frozen loader fails closed exactly as it would without this wrapper.
    """
    try:
        run = json.loads((run_root / "RUN.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    plan = run.get("plan_body")
    if not isinstance(plan, dict):
        return None
    materials = plan.get("materials")
    if not isinstance(materials, list) or not materials:
        return None
    return materials


def _resolution_error(index: int, recorded_sha: Any, error: str) -> dict[str, Any]:
    return {
        "material_index": index,
        "recorded_manifest_sha256": recorded_sha if isinstance(recorded_sha, str) and recorded_sha else None,
        "resolved_dir": None,
        "status": "error",
        "error": error,
    }


def _resolve_material_dir(raw_dir: Any, recorded_sha: Any, index: int) -> tuple[pathlib.Path | None, dict[str, Any]]:
    """Resolve one materials entry by recorded manifest sha, without path output."""
    if not isinstance(recorded_sha, str) or not recorded_sha:
        return None, _resolution_error(index, recorded_sha, "missing_recorded_manifest_sha256")
    try:
        recorded_dir = _original_material_dir(raw_dir)
    except ValueError:
        return None, _resolution_error(index, recorded_sha, "invalid_materials_dir")

    materials_root = recorded_dir.parent
    try:
        children = sorted(materials_root.iterdir(), key=lambda p: p.name)
    except OSError:
        return None, _resolution_error(index, recorded_sha, "materials_root_unreadable")
    candidates = [
        p for p in children
        if p.is_dir() and (p.name == "final" or p.name.startswith("final_prov_"))
    ]

    matches: list[pathlib.Path] = []
    for candidate in candidates:
        actual_sha = frozen._sha256_or_none(candidate / "manifest.json")
        if actual_sha == recorded_sha:
            matches.append(candidate)
    if not matches:
        return None, _resolution_error(index, recorded_sha, "no_matching_manifest_sha256")

    try:
        payloads = [(candidate / "manifest.json").read_bytes() for candidate in matches]
    except OSError:
        return None, _resolution_error(index, recorded_sha, "matching_manifest_unreadable")
    if any(payload != payloads[0] for payload in payloads[1:]):
        return None, _resolution_error(index, recorded_sha, "multiple_different_matching_manifests")

    chosen = sorted(matches, key=lambda p: p.name)[0]
    return chosen, {
        "material_index": index,
        "recorded_manifest_sha256": recorded_sha,
        "resolved_dir": chosen.name,
        "status": "resolved",
        "error": None,
        "identical_manifest_matches": len(matches),
    }


def _unresolved_path_for(run_root: pathlib.Path) -> pathlib.Path:
    return run_root / _UNRESOLVED_DIRNAME


def _resolving_material_dir(raw: Any) -> pathlib.Path:
    """Frozen _material_dir hook: validate with frozen code, then use resolved queue."""
    original = _original_material_dir(raw)
    if _active_resolution_queue is None:
        return original
    if not _active_resolution_queue:
        raise ValueError("manifest resolution queue exhausted")
    return _active_resolution_queue.popleft()


def _load_run_root_answers_with_resolution(run_root: pathlib.Path):
    """Thin wrapper around frozen load_run_root_answers for sha-directed resolution."""
    global _active_resolution_queue
    materials = _extract_material_entries(run_root)
    if materials is None:
        _resolution_events.append({
            "material_index": None,
            "recorded_manifest_sha256": None,
            "resolved_dir": None,
            "status": "error",
            "error": "run_materials_unreadable",
        })
        return _original_load_run_root_answers(run_root)

    queue: deque[pathlib.Path] = deque()
    infos: list[dict[str, Any]] = []
    for index, material in enumerate(materials):
        if not isinstance(material, dict):
            infos.append(_resolution_error(index, None, "material_entry_not_object"))
            queue.append(_unresolved_path_for(run_root))
            continue
        resolved, info = _resolve_material_dir(material.get("dir"), material.get("manifest_sha256"), index)
        infos.append(info)
        queue.append(resolved if resolved is not None else _unresolved_path_for(run_root))

    old_queue = _active_resolution_queue
    _active_resolution_queue = queue
    try:
        return _original_load_run_root_answers(run_root)
    finally:
        _active_resolution_queue = old_queue
        _resolution_events.extend(infos)


def _scan_root_with_resolution(label: str, root: pathlib.Path) -> dict[str, Any]:
    """Thin wrapper attaching value-free resolution metadata to frozen scan output."""
    start = len(_resolution_events)
    out = _original_scan_root(label, root)
    out["manifest_resolution"] = [dict(item) for item in _resolution_events[start:]]
    del _resolution_events[start:]
    return out


# Install the thin patches at import time.  The implementations called below remain
# the frozen originals; no scanning or comparison code is duplicated here.
frozen._material_dir = _resolving_material_dir
frozen.load_run_root_answers = _load_run_root_answers_with_resolution
frozen.scan_root = _scan_root_with_resolution


def main(argv: list[str] | None = None) -> int:
    return frozen.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())

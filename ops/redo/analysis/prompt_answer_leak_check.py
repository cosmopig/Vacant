#!/usr/bin/env python3
"""局部修復 pilot 冒煙 root 的 prompt／答案鍵外洩檢查（離線、唯讀、無值輸出）。

掃描每個 run root 底下 L、R、F 臂每一輪的 `prompt.txt`；同一輪若同時存在
`round_N/prompt.txt` 與 `round_N/run/prompt.txt` 且內容逐位元相同，只計一次
邏輯 prompt（前者是後者的副本；後者是實際送給 agent 的字串）。若同一輪有
多份不同的 prompt 文字，全部掃描並記結構異常。

`canon` 在這裡是表面形式正規化，不做語義等值：Unicode NFKC、去掉頭尾空白與
markdown/backtick、連續空白壓成一個空格、Unicode minus 視同 ASCII hyphen、
casefold。答案字串與 prompt 全文都用同一個 `canon` 後再作 substring 比對。
輸出只含比對數、命中數與抽象結構計數；不含答案值、條目名、私有路徑或私有目錄名。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Iterable

ARMS = ("L", "R", "F")
SET_RE = re.compile(r"^set_[A-Z]\d{2}$")
REP_RE = re.compile(r"^r\d+$")
ROUND_RE = re.compile(r"^round_\d+$")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canon(value: Any) -> str:
    """Surface canonical form used for both answer values and prompt text."""
    s = unicodedata.normalize("NFKC", str(value))
    s = s.replace("−", "-")
    s = s.strip().strip("`*").strip()
    s = re.sub(r"\s+", " ", s)
    return s.casefold()


def load_answer_values(manifest_path: pathlib.Path) -> tuple[dict[str, list[dict[str, str]]], dict[str, int]]:
    """Load cycle truth values keyed by set, without exposing any value in the result."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    answers: dict[str, list[dict[str, str]]] = {}
    stats = {"sets": 0, "answer_values": 0, "empty_canonical_values": 0}
    for set_entry in manifest.get("sets") or []:
        sid = str(set_entry.get("set") or "")
        if not SET_RE.fullmatch(sid):
            raise ValueError("unexpected set id shape in materials manifest")
        rows: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        truth_rows = set_entry.get("truth") or []
        if not isinstance(truth_rows, list):
            raise ValueError("materials manifest truth must be a list")
        for truth_row in truth_rows:
            if not isinstance(truth_row, dict):
                raise ValueError("materials manifest truth row must be an object")
            for cid in sorted(truth_row):
                cv = canon(truth_row[cid])
                key = (str(cid), cv)
                if key in seen:
                    continue
                seen.add(key)
                rows.append({"claim_id": str(cid), "canon": cv})
                stats["answer_values"] += 1
                stats["empty_canonical_values"] += int(not cv)
        answers[sid] = rows
        stats["sets"] += 1
    return answers, stats


def _round_path_parts(round_dir: pathlib.Path, cells_dir: pathlib.Path) -> tuple[str, str, str, str]:
    rel = round_dir.relative_to(cells_dir).parts
    if len(rel) != 4:
        raise ValueError("unexpected round path depth")
    sid, rep, arm, round_name = rel
    if not SET_RE.fullmatch(sid) or not REP_RE.fullmatch(rep) or arm not in ARMS or not ROUND_RE.fullmatch(round_name):
        raise ValueError("unexpected round path shape")
    return sid, rep, arm, round_name


def _unique_prompt_texts(round_dir: pathlib.Path) -> tuple[list[bytes], int, int]:
    """Return unique prompt byte strings, prompt file count, and unreadable file count."""
    paths = sorted(p for p in round_dir.rglob("prompt.txt") if p.is_file())
    unique: dict[str, bytes] = {}
    unreadable = 0
    for path in paths:
        try:
            data = path.read_bytes()
        except OSError:
            unreadable += 1
            continue
        unique.setdefault(sha256_bytes(data), data)
    return list(unique.values()), len(paths), unreadable


def empty_arm_counts() -> dict[str, int]:
    return {
        "rounds": 0,
        "prompt_files": 0,
        "unique_prompt_artifacts": 0,
        "comparisons": 0,
        "hits": 0,
        "hit_prompt_artifacts": 0,
        "rounds_missing_prompt": 0,
        "rounds_with_multiple_distinct_prompt_texts": 0,
    }


def scan_root(label: str, root: pathlib.Path, answers: dict[str, list[dict[str, str]]]) -> dict[str, Any]:
    """Scan one smoke root read-only and return value-free aggregate counts.

    `root` may be a run root containing `cells/`, or the smoke container that
    holds one or more run roots as immediate subdirectories. Nested run-root
    names are deliberately not written to the public report.
    """
    out: dict[str, Any] = {
        "label": label,
        "exists": root.is_dir(),
        "cells_dir_present": False,
        "run_roots_scanned": 0,
        "rounds": 0,
        "prompt_files": 0,
        "unique_prompt_artifacts": 0,
        "comparisons": 0,
        "hits": 0,
        "hit_prompt_artifacts": 0,
        "rounds_missing_prompt": 0,
        "rounds_with_multiple_distinct_prompt_texts": 0,
        "unreadable_prompt_files": 0,
        "rounds_with_unknown_set": 0,
        "path_shape_errors": 0,
        "by_arm": {arm: empty_arm_counts() for arm in ARMS},
    }
    if not root.is_dir():
        out["structural_errors"] = 1
        out["pass"] = False
        return out

    if (root / "cells").is_dir():
        cell_parents = [root]
    else:
        try:
            cell_parents = sorted(p for p in root.iterdir() if p.is_dir() and (p / "cells").is_dir())
        except OSError:
            cell_parents = []
    out["cells_dir_present"] = bool(cell_parents)
    out["run_roots_scanned"] = len(cell_parents)

    for cell_parent in cell_parents:
        cells_dir = cell_parent / "cells"
        for round_dir in sorted(cells_dir.glob("set_*/r*/[LRF]/round_*")):
            if not round_dir.is_dir():
                continue
            try:
                sid, _rep, arm, _round_name = _round_path_parts(round_dir, cells_dir)
            except (ValueError, KeyError):
                out["path_shape_errors"] += 1
                continue
            values = answers.get(sid)
            if values is None:
                out["rounds_with_unknown_set"] += 1
                continue

            prompt_blobs, prompt_file_count, unreadable = _unique_prompt_texts(round_dir)
            out["unreadable_prompt_files"] += unreadable
            missing = not prompt_blobs
            multiple = len(prompt_blobs) > 1

            for target in (out, out["by_arm"][arm]):
                target["rounds"] += 1
                target["prompt_files"] += prompt_file_count
                target["unique_prompt_artifacts"] += len(prompt_blobs)
                target["rounds_missing_prompt"] += int(missing)
                target["rounds_with_multiple_distinct_prompt_texts"] += int(multiple)

            for blob in prompt_blobs:
                prompt_canon = canon(blob.decode("utf-8", errors="replace"))
                hits_here = 0
                for value in values:
                    cv = value["canon"]
                    if not cv:
                        continue
                    out["comparisons"] += 1
                    out["by_arm"][arm]["comparisons"] += 1
                    if cv in prompt_canon:
                        hits_here += 1
                out["hits"] += hits_here
                out["by_arm"][arm]["hits"] += hits_here
                out["hit_prompt_artifacts"] += int(hits_here > 0)
                out["by_arm"][arm]["hit_prompt_artifacts"] += int(hits_here > 0)

    structural_errors = (
        out["unreadable_prompt_files"]
        + out["rounds_with_unknown_set"]
        + out["path_shape_errors"]
        + out["rounds_missing_prompt"]
        + out["rounds_with_multiple_distinct_prompt_texts"]
    )
    out["structural_errors"] = structural_errors
    out["pass"] = bool(out["cells_dir_present"] and out["comparisons"] > 0 and out["hits"] == 0 and structural_errors == 0)
    return out


def merge_totals(roots: Iterable[dict[str, Any]]) -> dict[str, Any]:
    keys = (
        "run_roots_scanned",
        "rounds",
        "prompt_files",
        "unique_prompt_artifacts",
        "comparisons",
        "hits",
        "hit_prompt_artifacts",
        "rounds_missing_prompt",
        "rounds_with_multiple_distinct_prompt_texts",
        "unreadable_prompt_files",
        "rounds_with_unknown_set",
        "path_shape_errors",
        "structural_errors",
    )
    totals = {key: 0 for key in keys}
    by_arm = {arm: empty_arm_counts() for arm in ARMS}
    for root in roots:
        for key in keys:
            totals[key] += int(root.get(key) or 0)
        for arm in ARMS:
            for key, value in (root.get("by_arm") or {}).get(arm, {}).items():
                by_arm[arm][key] = by_arm[arm].get(key, 0) + int(value or 0)
    totals["by_arm"] = by_arm
    totals["pass"] = bool(all(root.get("pass") for root in roots))
    return totals


def parse_root_spec(spec: str) -> tuple[str, pathlib.Path]:
    if "=" not in spec:
        raise argparse.ArgumentTypeError("--root must use LABEL=PATH")
    label, raw_path = spec.split("=", 1)
    label = label.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,40}", label):
        raise argparse.ArgumentTypeError("root label must be short and value-free")
    if not raw_path:
        raise argparse.ArgumentTypeError("root path is empty")
    return label, pathlib.Path(raw_path).expanduser()


def build_report(manifest_path: pathlib.Path, root_specs: list[tuple[str, pathlib.Path]]) -> dict[str, Any]:
    answers, answer_stats = load_answer_values(manifest_path)
    roots = [scan_root(label, path, answers) for label, path in root_specs]
    totals = merge_totals(roots)
    return {
        "schema": "vacant.repair.prompt_answer_leak_check/1",
        "generated_utc": utc_now(),
        "pass": totals["pass"],
        "method": {
            "canon": "Unicode NFKC; strip edge whitespace/markdown/backticks; collapse whitespace; Unicode minus to ASCII hyphen; casefold; no semantic equivalence",
            "comparison": "canon(answer value) is a substring of canon(prompt text); each answer value x unique prompt artifact counts once",
            "arms": list(ARMS),
            "prompt_deduplication": "identical prompt.txt bytes within the same round are one logical prompt artifact",
        },
        "materials": {
            "manifest_sha256": sha256_file(manifest_path),
            **answer_stats,
        },
        "roots": roots,
        "totals": totals,
        "leakage_policy": "This file intentionally contains no answer values, article/item names, endpoint IP addresses, home/private absolute paths, or private directory names.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials-manifest", required=True, type=pathlib.Path)
    parser.add_argument("--root", action="append", required=True, type=parse_root_spec,
                        help="LABEL=PATH; label is the only root identifier written to output")
    parser.add_argument("--out", required=True, type=pathlib.Path)
    args = parser.parse_args(argv)

    report = build_report(args.materials_manifest, args.root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "pass": report["pass"],
        "comparisons": report["totals"]["comparisons"],
        "hits": report["totals"]["hits"],
        "structural_errors": report["totals"]["structural_errors"],
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

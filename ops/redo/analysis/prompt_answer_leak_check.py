#!/usr/bin/env python3
"""局部修復 pilot 冒煙 root 的 prompt／答案鍵外洩檢查 v2（離線、唯讀、無值輸出）。

掃描每個 run root 底下 c0 base prompt 與 S（runner 內臂名 TB）、L、R、F、FP 臂
每一輪的 `prompt.txt`；同一輪若同時存在 `round_N/prompt.txt` 與
`round_N/run/prompt.txt` 且內容逐位元相同，只計一次邏輯 prompt（前者是後者
的副本；後者是實際送給 agent 的字串）。c0 的 `c0/run/prompt.txt` 也視為一個
邏輯 prompt 單位。若同一邏輯單位有多份不同的 prompt 文字，全部掃描並記結構
異常。

每個 run root 的答案鍵從該 root 自己的 `RUN.json`／`plan_body.materials` 解析；
不接受一份外來 manifest 套掃所有 root。比對前先遮掉兩種不構成答案鍵外洩的
模板內容：agent 自己的 `current value = ...`（到 `. Field specification` 前或行尾）
與 `Evidence snippet (...): ...` 行內提供的頁面片段。遮罩前的原始命中數另行列出
供對照；`hits` 一律指遮罩後命中。

`canon` 在這裡是表面形式正規化，不做語義等值：Unicode NFKC、去掉頭尾空白與
markdown/backtick、連續空白壓成一個空格、Unicode minus 視同 ASCII hyphen、
casefold。答案字串與 prompt 全文都用同一個 `canon` 後再作 substring 比對。
輸出只含比對數、命中數與抽象結構計數；不含答案值、條目名、私有路徑或私有目錄名。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Iterable

ARMS = ("c0", "TB", "L", "R", "F", "FP")
ROUND_ARMS = ("TB", "L", "R", "F", "FP")
SET_RE = re.compile(r"^set_(?:[A-Z]\d{2}|\d{2})$")
REP_RE = re.compile(r"^r\d+$")
ROUND_RE = re.compile(r"^round_\d+$")
CURRENT_VALUE_RE = re.compile(
    r"(?im)^(?P<prefix>[^\n]*?current value\s*=\s*)(?P<current>[^\n]*?)(?=\.\s*\n\s*Field specification:|\n|$)"
)
EVIDENCE_SNIPPET_RE = re.compile(
    r"(?im)^(?P<prefix>\s*Evidence snippet\s*\([^\n]*?\):\s*)(?P<snippet>[^\n]*)"
)
MASK_CURRENT = "<masked-agent-current-value>"
MASK_SNIPPET = "<masked-provided-page-snippet>"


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


def mask_non_leak_template_content(text: str) -> str:
    """Mask agent-reported current values and provided evidence-snippet bodies.

    The masks are deliberately template-anchored.  Field specifications, claim
    labels, instructions, and all other explanatory text remain visible to the
    substring check, so an answer key appearing there is still a hit.
    """
    text = CURRENT_VALUE_RE.sub(lambda m: m.group("prefix") + MASK_CURRENT, text)
    text = EVIDENCE_SNIPPET_RE.sub(lambda m: m.group("prefix") + MASK_SNIPPET, text)
    return text


def _material_dir(raw: Any) -> pathlib.Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("materials entry has no dir")
    return pathlib.Path(os.path.expanduser(os.path.expandvars(raw)))


def _sha256_or_none(path: pathlib.Path) -> str | None:
    try:
        return sha256_file(path)
    except OSError:
        return None


def load_run_root_answers(run_root: pathlib.Path) -> tuple[dict[str, list[dict[str, str]]], list[dict[str, Any]]]:
    """Resolve this run root's own materials manifest(s) from RUN.json.

    Returns combined answer values plus value-free per-manifest metadata.  Any
    mismatch or unreadable file raises ValueError; callers fail closed and count
    the structural error rather than falling back to another root's manifest.
    """
    run_path = run_root / "RUN.json"
    try:
        run = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("unreadable RUN.json") from exc
    plan = run.get("plan_body")
    if not isinstance(plan, dict):
        raise ValueError("RUN.json has no plan_body object")
    materials = plan.get("materials")
    if not isinstance(materials, list) or not materials:
        raise ValueError("plan_body has no materials list")

    combined: dict[str, list[dict[str, str]]] = {}
    infos: list[dict[str, Any]] = []
    for index, material in enumerate(materials):
        if not isinstance(material, dict):
            raise ValueError("materials entry must be an object")
        manifest_path = _material_dir(material.get("dir")) / "manifest.json"
        actual_sha = _sha256_or_none(manifest_path)
        if actual_sha is None:
            raise ValueError("materials manifest unreadable")
        expected_sha = material.get("manifest_sha256")
        if isinstance(expected_sha, str) and expected_sha and actual_sha != expected_sha:
            raise ValueError("materials manifest sha256 mismatch")
        answers, stats = load_answer_values(manifest_path)
        planned_sets = material.get("sets")
        if isinstance(planned_sets, list) and planned_sets:
            allowed = {str(x) for x in planned_sets}
            answers = {sid: rows for sid, rows in answers.items() if sid in allowed}
            stats = {
                "sets": len(answers),
                "answer_values": sum(len(rows) for rows in answers.values()),
                "empty_canonical_values": sum(1 for rows in answers.values() for row in rows if not row["canon"]),
            }
        for sid, rows in answers.items():
            bucket = combined.setdefault(sid, [])
            seen = {(row["claim_id"], row["canon"]) for row in bucket}
            for row in rows:
                key = (row["claim_id"], row["canon"])
                if key not in seen:
                    bucket.append(row)
                    seen.add(key)
        infos.append({
            "index": index,
            "manifest_sha256": actual_sha,
            **stats,
        })
    return combined, infos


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


def _prompt_unit_path_parts(prompt_unit_dir: pathlib.Path, cells_dir: pathlib.Path) -> tuple[str, str, str, str]:
    """Return set/rep/arm/unit for a feedback round or the c0 base prompt directory."""
    rel = prompt_unit_dir.relative_to(cells_dir).parts
    if len(rel) != 4:
        raise ValueError("unexpected prompt path depth")
    sid, rep, arm, unit_name = rel
    if not SET_RE.fullmatch(sid) or not REP_RE.fullmatch(rep):
        raise ValueError("unexpected prompt path shape")
    if arm in ROUND_ARMS and ROUND_RE.fullmatch(unit_name):
        return sid, rep, arm, unit_name
    if arm == "c0" and unit_name == "run":
        return sid, rep, arm, unit_name
    raise ValueError("unexpected prompt path shape")


def _prompt_unit_dirs(cells_dir: pathlib.Path) -> list[pathlib.Path]:
    """Collect existing agent-facing prompt units without assuming one is present.

    Round arms live under ``<arm>/round_N``; the initial base prompt lives under
    ``c0/run``.  A missing optional feedback round is normal (for example when an
    arm stopped because nothing was flagged), so absence of a directory is not in
    itself a structural error.  If a collected unit exists but has no readable
    ``prompt.txt``, the existing missing-prompt counters fail the scan closed.
    """
    units: list[pathlib.Path] = []
    for arm in ROUND_ARMS:
        units.extend(p for p in cells_dir.glob(f"set_*/r*/{arm}/round_*") if p.is_dir())
    units.extend(p for p in cells_dir.glob("set_*/r*/c0/run") if p.is_dir())
    return sorted(units)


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
        "raw_hits": 0,
        "raw_hit_prompt_artifacts": 0,
        "rounds_missing_prompt": 0,
        "rounds_with_multiple_distinct_prompt_texts": 0,
    }


def scan_root(label: str, root: pathlib.Path) -> dict[str, Any]:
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
        "raw_hits": 0,
        "raw_hit_prompt_artifacts": 0,
        "rounds_missing_prompt": 0,
        "rounds_with_multiple_distinct_prompt_texts": 0,
        "unreadable_prompt_files": 0,
        "rounds_with_unknown_set": 0,
        "path_shape_errors": 0,
        "material_errors": 0,
        "materials": [],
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

    materials_by_sha: dict[str, dict[str, Any]] = {}
    for cell_parent in cell_parents:
        try:
            answers, material_infos = load_run_root_answers(cell_parent)
        except ValueError:
            out["material_errors"] += 1
            continue
        for info in material_infos:
            materials_by_sha[info["manifest_sha256"]] = info
        cells_dir = cell_parent / "cells"
        for prompt_unit_dir in _prompt_unit_dirs(cells_dir):
            try:
                sid, _rep, arm, _unit_name = _prompt_unit_path_parts(prompt_unit_dir, cells_dir)
            except (ValueError, KeyError):
                out["path_shape_errors"] += 1
                continue
            values = answers.get(sid)
            if values is None:
                out["rounds_with_unknown_set"] += 1
                continue

            prompt_blobs, prompt_file_count, unreadable = _unique_prompt_texts(prompt_unit_dir)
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
                prompt_text = blob.decode("utf-8", errors="replace")
                raw_prompt_canon = canon(prompt_text)
                prompt_canon = canon(mask_non_leak_template_content(prompt_text))
                hits_here = 0
                raw_hits_here = 0
                for value in values:
                    cv = value["canon"]
                    if not cv:
                        continue
                    out["comparisons"] += 1
                    out["by_arm"][arm]["comparisons"] += 1
                    raw_hit = cv in raw_prompt_canon
                    masked_hit = cv in prompt_canon
                    raw_hits_here += int(raw_hit)
                    hits_here += int(masked_hit)
                out["raw_hits"] += raw_hits_here
                out["by_arm"][arm]["raw_hits"] += raw_hits_here
                out["raw_hit_prompt_artifacts"] += int(raw_hits_here > 0)
                out["by_arm"][arm]["raw_hit_prompt_artifacts"] += int(raw_hits_here > 0)
                out["hits"] += hits_here
                out["by_arm"][arm]["hits"] += hits_here
                out["hit_prompt_artifacts"] += int(hits_here > 0)
                out["by_arm"][arm]["hit_prompt_artifacts"] += int(hits_here > 0)

    out["materials"] = [materials_by_sha[key] for key in sorted(materials_by_sha)]
    structural_errors = (
        out["unreadable_prompt_files"]
        + out["rounds_with_unknown_set"]
        + out["path_shape_errors"]
        + out["material_errors"]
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
        "raw_hits",
        "raw_hit_prompt_artifacts",
        "rounds_missing_prompt",
        "rounds_with_multiple_distinct_prompt_texts",
        "unreadable_prompt_files",
        "rounds_with_unknown_set",
        "path_shape_errors",
        "material_errors",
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


def build_report(root_specs: list[tuple[str, pathlib.Path]]) -> dict[str, Any]:
    roots = []
    for label, path in root_specs:
        # Answers are resolved inside scan_root from each encountered RUN.json;
        # no shared caller-supplied answer set exists in this version.
        roots.append(scan_root(label, path))
    totals = merge_totals(roots)
    return {
        "schema": "vacant.repair.prompt_answer_leak_check/2",
        "generated_utc": utc_now(),
        "pass": totals["pass"],
        "method": {
            "canon": "Unicode NFKC; strip edge whitespace/markdown/backticks; collapse whitespace; Unicode minus to ASCII hyphen; casefold; no semantic equivalence",
            "comparison": "canon(answer value) is a substring of canon(masked prompt text); each answer value x unique prompt artifact counts once",
            "arms": list(ARMS),
            "scan_scope": "c0/run base prompts plus TB(S)/L/R/F/FP round_N prompts; TB is the runner directory name for arm S",
            "set_id_shapes": ["set_A01 legacy class-letter shape", "set_01 formal numeric shape"],
            "prompt_deduplication": "identical prompt.txt bytes within the same logical prompt unit are one logical prompt artifact",
            "manifest_resolution": "each run root uses only the materials manifest(s) resolved from its own RUN.json plan_body.materials; no caller-supplied manifest is applied across roots",
            "masks_before_comparison": [
                "template-anchored agent current value after 'current value =' through the line end or before the following Field specification line",
                "template-anchored body of provided 'Evidence snippet (...)' lines",
            ],
            "raw_hits": "unmasked substring-hit count reported only as a control; pass/fail uses masked hits",
        },
        "prior_report_invalid": {
            "report": "ops/redo/audit/repair_pilot_plan_20261129/prompt_leak_check.json",
            "reason": "the v1 scan applied the pilot 12-set materials manifest to smoke roots even though the smoke runs used different materials under the same set labels; therefore its hit counts were not a valid leakage measurement",
        },
        "roots": roots,
        "totals": totals,
        "leakage_policy": "This file intentionally contains no answer values, article/item names, endpoint IP addresses, home/private absolute paths, or private directory names.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", required=True, type=parse_root_spec,
                        help="LABEL=PATH; label is the only root identifier written to output")
    parser.add_argument("--out", required=True, type=pathlib.Path)
    args = parser.parse_args(argv)

    report = build_report(args.root)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "pass": report["pass"],
        "comparisons": report["totals"]["comparisons"],
        "hits": report["totals"]["hits"],
        "raw_hits": report["totals"]["raw_hits"],
        "structural_errors": report["totals"]["structural_errors"],
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

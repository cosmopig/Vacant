#!/usr/bin/env python3
"""Describe where S/TB and L repair-round tokens went in the formal batch.

The scanner is read-only with respect to the private run roots and emits only
aggregates. It never prints candidate values, answer values, entity names,
page names, URLs, or filesystem paths from the run roots.
"""
from __future__ import annotations

import collections
import json
import math
import os
import posixpath
import re
import shlex
import statistics
from pathlib import Path
from typing import Any, Counter

HERE = Path(__file__).resolve().parent
OUT_MD = HERE / "TOKEN_SL_DESCRIPTION.md"
ARMS = {"S(TB)": "TB", "L": "L", "R": "R"}
MAIN_ARMS = ("S(TB)", "L")
FIRST_TOKEN_ORDER = ("find", "cat", "ls", "grep", "curl", "wget", "python3", "other")
LINE_BUCKET_ORDER = ("0", "1-5", "6-10", "11-15", "16-20")
TOKEN_BUCKET_ORDER = ("0", "1-9999", "10k-49k", "50k-99k", "100k-499k", "500k-999k", ">=1M")


def usage_total(usage: Any) -> int:
    if not isinstance(usage, dict):
        return 0
    return (
        int(usage.get("input") or 0)
        + int(usage.get("cache_creation_input_tokens") or 0)
        + int(usage.get("cache_read_input_tokens") or 0)
        + int(usage.get("output") or 0)
    )


def usage_signature(usage: Any) -> tuple[int, int, int, int]:
    if not isinstance(usage, dict):
        return (0, 0, 0, 0)
    return (
        int(usage.get("input") or 0),
        int(usage.get("cache_creation_input_tokens") or 0),
        int(usage.get("cache_read_input_tokens") or 0),
        int(usage.get("output") or 0),
    )


def percentile(vals: list[float], p: float) -> float:
    if not vals:
        raise ValueError("percentile of empty list")
    xs = sorted(vals)
    k = (len(xs) - 1) * p / 100.0
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return float(xs[lo])
    return float(xs[lo] * (hi - k) + xs[hi] * (k - lo))


def stat(vals: list[float]) -> dict[str, float | int]:
    if not vals:
        raise ValueError("statistics of empty list")
    return {
        "n": len(vals),
        "mean": sum(vals) / len(vals),
        "median": float(statistics.median(vals)),
        "p25": percentile(vals, 25),
        "p75": percentile(vals, 75),
        "p90": percentile(vals, 90),
        "min": min(vals),
        "max": max(vals),
    }


def mean_median(vals: list[float]) -> dict[str, float]:
    if not vals:
        return {"mean": 0.0, "median": 0.0}
    return {"mean": sum(vals) / len(vals), "median": float(statistics.median(vals))}


def fmt(x: float | int | None) -> str:
    if x is None:
        return "—"
    return f"{float(x):.2f}"


def fmt_int_or_dash(x: int | None) -> str:
    return "—" if x is None else str(x)


def line_bucket(x: int) -> str:
    if x == 0:
        return "0"
    if x <= 5:
        return "1-5"
    if x <= 10:
        return "6-10"
    if x <= 15:
        return "11-15"
    return "16-20"


def token_bucket(x: int) -> str:
    if x == 0:
        return "0"
    if x < 10000:
        return "1-9999"
    if x < 50000:
        return "10k-49k"
    if x < 100000:
        return "50k-99k"
    if x < 500000:
        return "100k-499k"
    if x < 1000000:
        return "500k-999k"
    return ">=1M"


def ordered_counts(counts: Counter[str], order: tuple[str, ...]) -> str:
    return "、".join(f"{key}:{counts.get(key, 0)}" for key in order)


def first_shell_token(command: str) -> str:
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    for tok in tokens:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            continue
        return posixpath.basename(tok)
    return ""


def contains_command(command: str, name: str) -> bool:
    return re.search(r"(^|[^A-Za-z0-9_])" + re.escape(name) + r"([^A-Za-z0-9_]|$)", command) is not None


def scan_round_tools(round_dir: Path) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    sessions_dir = round_dir / "run" / "sessions"
    for session_file in sorted(sessions_dir.glob("*.jsonl")):
        with session_file.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                message = event.get("message")
                if isinstance(message, dict):
                    events.append(message)

    calls: dict[str, tuple[str, dict[str, Any]]] = {}
    tool_counts: Counter[str] = collections.Counter()
    bash_first: Counter[str] = collections.Counter()
    bash_contains: Counter[str] = collections.Counter()
    for message in events:
        if message.get("role") != "assistant" or not isinstance(message.get("content"), list):
            continue
        for item in message["content"]:
            if not isinstance(item, dict) or item.get("type") != "toolCall":
                continue
            name = str(item.get("name") or "")
            args = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
            calls[str(item.get("id"))] = (name, args)
            tool_counts[name] += 1
            if name == "bash":
                command = str(args.get("command") or "")
                first = first_shell_token(command)
                bash_first[first if first in FIRST_TOKEN_ORDER else "other"] += 1
                for needle in ("curl", "wget"):
                    if contains_command(command, needle):
                        bash_contains[needle] += 1

    results_seen = 0
    results_missing = 0
    fetch_result: Counter[str] = collections.Counter()
    tool_errors: Counter[str] = collections.Counter()
    for message in events:
        if message.get("role") != "toolResult":
            continue
        call_id = str(message.get("toolCallId"))
        if call_id not in calls:
            continue
        results_seen += 1
        name, args = calls[call_id]
        is_error = bool(message.get("isError"))
        if is_error:
            tool_errors[name] += 1
        if name == "bash":
            command = str(args.get("command") or "")
            for needle in ("curl", "wget"):
                if contains_command(command, needle):
                    fetch_result[f"{needle}_{'error' if is_error else 'nonerror'}"] += 1
    results_missing = sum(1 for call_id in calls if call_id and call_id not in {
        str(message.get("toolCallId"))
        for message in events
        if message.get("role") == "toolResult"
    })

    return {
        "tool_counts": tool_counts,
        "bash_first": bash_first,
        "bash_contains": bash_contains,
        "fetch_result": fetch_result,
        "tool_errors": tool_errors,
        "results_seen": results_seen,
        "results_missing": results_missing,
    }


def scan_arm(base: Path, arm_dir: str) -> dict[str, Any]:
    cells: list[dict[str, Any]] = []
    rounds: list[dict[str, Any]] = []
    roots_seen: set[str] = set()
    keys_seen: set[tuple[str, str, str]] = set()
    c0_signature_by_key: dict[tuple[str, str, str], tuple[int, int, int, int]] = {}
    arithmetic_matches = 0
    extra_matches = 0

    for root in sorted(base.glob("repairformal_w*_q9_*")):
        if not root.is_dir():
            continue
        roots_seen.add(root.name)
        for cell_file in sorted((root / "cells").glob("set_*/r*/" + arm_dir + "/cell.json")):
            cell_doc = json.loads(cell_file.read_text(encoding="utf-8"))
            set_name = cell_file.parents[2].name
            rep_name = cell_file.parents[1].name
            key = (root.name, set_name, rep_name)
            keys_seen.add(key)
            c0_signature_by_key[key] = usage_signature(cell_doc.get("c0_usage"))

            round_rows: list[dict[str, Any]] = []
            for meta in cell_doc.get("rounds") or []:
                round_index = int(meta.get("round") or 0)
                round_dir = cell_file.parent / f"round_{round_index}"
                round_file = round_dir / "round.json"
                if not round_dir.is_dir() or not round_file.is_file():
                    raise RuntimeError("missing round record in formal batch")
                round_doc = json.loads(round_file.read_text(encoding="utf-8"))
                if round_doc != meta:
                    raise RuntimeError("round.json does not match the cell.json embedded round record")
                usage = (round_doc.get("agent") or {}).get("usage")
                tools = scan_round_tools(round_dir)
                row = {
                    "round": round_index,
                    "tokens": usage_total(usage),
                    "input": int((usage or {}).get("input") or 0),
                    "output": int((usage or {}).get("output") or 0),
                    "cache_creation": int((usage or {}).get("cache_creation_input_tokens") or 0),
                    "cache_read": int((usage or {}).get("cache_read_input_tokens") or 0),
                    "usage_calls": int((usage or {}).get("calls") or 0),
                    "trigger": int(round_doc.get("trigger_flagged_count") or 0),
                    "post": int(round_doc.get("post_flagged_count") or 0),
                    "round_fetch_count": round_doc.get("round_fetch_count"),
                    "tools": tools,
                }
                round_rows.append(row)
                rounds.append(row)

            round_sum = sum(row["tokens"] for row in round_rows)
            c0_total = usage_total(cell_doc.get("c0_usage"))
            if c0_total + round_sum == int(cell_doc.get("used_tokens_total") or -1):
                arithmetic_matches += 1
            extra_total = usage_total(cell_doc.get("extra_usage"))
            if extra_total == round_sum:
                extra_matches += 1
            cells.append({
                "used": int(cell_doc.get("used_tokens_total") or 0),
                "c0": c0_total,
                "extra": extra_total,
                "rounds_run": int(cell_doc.get("rounds_run") or 0),
                "sent": int(cell_doc.get("sent_back_count") or 0),
                "stop": str(cell_doc.get("stop_reason") or ""),
                "rounds": round_rows,
            })

    return {
        "cells": cells,
        "rounds": rounds,
        "roots_seen": roots_seen,
        "keys_seen": keys_seen,
        "c0_signature_by_key": c0_signature_by_key,
        "arithmetic_matches": arithmetic_matches,
        "extra_matches": extra_matches,
    }


def validate_shape(data: dict[str, dict[str, Any]]) -> None:
    for label in ARMS:
        item = data[label]
        if len(item["roots_seen"]) != 16 or len(item["cells"]) != 156:
            raise RuntimeError("unexpected formal-batch shape; refusing to describe partial data")
        if item["arithmetic_matches"] != 156 or item["extra_matches"] != 156:
            raise RuntimeError("used-token arithmetic does not match c0 plus round usage")
    common_keys = None
    for label in ARMS:
        keys = data[label]["keys_seen"]
        common_keys = keys if common_keys is None else common_keys & keys
    if len(common_keys) != 156:
        raise RuntimeError("arm cell keys do not align")
    for key in common_keys:
        signatures = {data[label]["c0_signature_by_key"][key] for label in ARMS}
        if len(signatures) != 1:
            raise RuntimeError("paired cells do not share identical c0 usage")


def main() -> None:
    private_root = os.environ.get("D2_PRIVATE")
    if not private_root:
        raise SystemExit("D2_PRIVATE is required to locate the private formal run roots")
    base = Path(private_root)
    data = {label: scan_arm(base, arm_dir) for label, arm_dir in ARMS.items()}
    validate_shape(data)

    lines: list[str] = []
    add = lines.append
    add("# 正式批 S 與 L token 差來源描述（不做檢定）")
    add("")
    add("- 範圍：正式批 16 個 run root；S（實作目錄 TB）、L、R 各 156 cells。腳本只讀 `cell.json`、`round.json` 與修復回合 session JSONL。")
    add("- 性質：只給描述統計；不做檢定、不估計因果、不改變正式批結論。")
    add("- 遮蔽：本文不含候選值、答案、實體名、頁名、URL 或任何 run-root 路徑；工具行為只列工具種類與計數。")
    add("")

    add("## 1. `used_tokens_total` 是否包含 c0")
    add("")
    add("程式依據：")
    add("")
    add("- token 公式：`ops/d2/expT_feedback.py:1658-1667` 的 `usage_total_tokens`＝`input + cache_creation_input_tokens + cache_read_input_tokens + output`。")
    add("- S（TB）走一般 flag-triggered 路徑：`ops/d2/run_expT.py:1328` 先把 `used_tokens` 設成 c0 usage；`1501-1504` 每個修復回合把該回合 usage 加進去；`1577-1604` 的 `total_usage` 也是 c0 與 extra 合併；`1622` 寫入 `used_tokens_total`。")
    add("- L／R 走 local-repair 路徑：`ops/d2/run_expT.py:1726` 先把 `used_tokens` 設成 c0 usage；`1906-1909` 每個修復回合把該回合 usage 加進去；`2005-2041` 的 `total_usage` 也是 c0 與 extra 合併；`2027` 寫入 `used_tokens_total`。")
    add("")
    add("對正式批逐格機械核對：`used_tokens_total == usage_total(c0_usage) + Σ usage_total(round agent usage)`，且 `usage_total(extra_usage) == Σ usage_total(round agent usage)`。")
    add("")
    add("| 臂 | cells | c0＋回合算式相符 | extra＝回合合計相符 | mean c0 tokens |")
    add("|---|---:|---:|---:|---:|")
    for label in ("S(TB)", "L", "R"):
        cells = data[label]["cells"]
        c0_mean = sum(c["c0"] for c in cells) / len(cells)
        add(f"| {label} | 156 | {data[label]['arithmetic_matches']}/156 | {data[label]['extra_matches']}/156 | {fmt(c0_mean)} |")
    add("")
    add("三臂同格共用同一份 c0，mean c0 也完全相同；因此下面 S−L 的 `used_tokens_total` 均值差，算術上等於修復回合 extra tokens 的均值差。")
    add("")

    add("## 2. 總量：差額全部在修復回合 extra")
    add("")
    add("| 臂 | mean used_tokens_total | mean c0 | mean extra | median extra | extra>0 cells | conditional extra mean（extra>0） | conditional extra median | max extra |")
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        cells = data[label]["cells"]
        extra = [c["extra"] for c in cells]
        positive = [x for x in extra if x > 0]
        add(
            f"| {label} | {fmt(sum(c['used'] for c in cells) / 156)} | {fmt(sum(c['c0'] for c in cells) / 156)} | "
            f"{fmt(sum(extra) / 156)} | {fmt(statistics.median(extra))} | {len(positive)}/156 | {fmt(sum(positive) / len(positive))} | "
            f"{fmt(statistics.median(positive))} | {max(extra)} |"
        )
    s_extra_mean = sum(c["extra"] for c in data["S(TB)"]["cells"]) / 156
    l_extra_mean = sum(c["extra"] for c in data["L"]["cells"]) / 156
    s_used_mean = sum(c["used"] for c in data["S(TB)"]["cells"]) / 156
    l_used_mean = sum(c["used"] for c in data["L"]["cells"]) / 156
    add("")
    add(f"S−L mean used diff = **{fmt(s_used_mean - l_used_mean)}**；S−L mean extra diff = **{fmt(s_extra_mean - l_extra_mean)}**。兩者相同，因為 c0 完全抵消。")
    add("")

    add("## 3. 每格修復回合數分佈")
    add("")
    add("| 臂 | rounds_run=0 | 1 | 2 | mean rounds/cell | median | 有修復回合 cells |")
    add("|---|---:|---:|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        cells = data[label]["cells"]
        counts = collections.Counter(c["rounds_run"] for c in cells)
        rounds_per_cell = [c["rounds_run"] for c in cells]
        add(
            f"| {label} | {counts.get(0, 0)} | {counts.get(1, 0)} | {counts.get(2, 0)} | "
            f"{fmt(sum(rounds_per_cell) / 156)} | {fmt(statistics.median(rounds_per_cell))} | {sum(1 for x in rounds_per_cell if x > 0)}/156 |"
        )
    add("")
    add("停止原因分佈（只列計數）：")
    add("")
    add("| 臂 | stop_no_flags | stop_max_rounds | stop_token_budget | 其他 |")
    add("|---|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        stops = collections.Counter(c["stop"] for c in data[label]["cells"])
        known = sum(stops.get(x, 0) for x in ("stop_no_flags", "stop_max_rounds", "stop_token_budget"))
        add(f"| {label} | {stops.get('stop_no_flags', 0)} | {stops.get('stop_max_rounds', 0)} | {stops.get('stop_token_budget', 0)} | {sum(stops.values()) - known} |")
    add("")

    add("## 4. 每回合 token：S 回合較少，但每回合大很多")
    add("")
    add("| 臂 | rounds | mean tokens/round | median | p25 | p75 | p90 | min | max |")
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        st = stat([r["tokens"] for r in data[label]["rounds"]])
        add(f"| {label} | {st['n']} | {fmt(st['mean'])} | {fmt(st['median'])} | {fmt(st['p25'])} | {fmt(st['p75'])} | {fmt(st['p90'])} | {fmt(st['min'])} | {fmt(st['max'])} |")
    add("")
    add("按回合序號：")
    add("")
    add("| 臂 | round | rounds | mean tokens | median tokens | mean input | mean output | mean `usage.calls` |")
    add("|---|---:|---:|---:|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        rows = data[label]["rounds"]
        for round_index in sorted({r["round"] for r in rows}):
            subset = [r for r in rows if r["round"] == round_index]
            add(
                f"| {label} | {round_index} | {len(subset)} | {fmt(sum(r['tokens'] for r in subset) / len(subset))} | "
                f"{fmt(statistics.median([r['tokens'] for r in subset]))} | {fmt(sum(r['input'] for r in subset) / len(subset))} | "
                f"{fmt(sum(r['output'] for r in subset) / len(subset))} | {fmt(sum(r['usage_calls'] for r in subset) / len(subset))} |"
            )
    add("")
    add("全回合 input/output 合計形狀：")
    add("")
    add("| 臂 | mean input/round | median input | mean output/round | median output | input／(input+output)（合計） | cache 欄位 |")
    add("|---|---:|---:|---:|---:|---:|---|")
    for label in MAIN_ARMS:
        rows = data[label]["rounds"]
        input_sum = sum(r["input"] for r in rows)
        output_sum = sum(r["output"] for r in rows)
        cache_sum = sum(r["cache_creation"] + r["cache_read"] for r in rows)
        cache_note = "各回合 cache_creation+cache_read 合計皆為 0" if cache_sum == 0 else f"cache 合計 {cache_sum}"
        add(
            f"| {label} | {fmt(input_sum / len(rows))} | {fmt(statistics.median([r['input'] for r in rows]))} | "
            f"{fmt(output_sum / len(rows))} | {fmt(statistics.median([r['output'] for r in rows]))} | {input_sum / (input_sum + output_sum):.6f} | {cache_note} |"
        )
    add("")
    add("每回合 token 分佈桶：")
    add("")
    add("| 臂 | " + " | ".join(TOKEN_BUCKET_ORDER) + " |")
    add("|---|" + "---:|" * len(TOKEN_BUCKET_ORDER))
    for label in MAIN_ARMS:
        counts = collections.Counter(token_bucket(r["tokens"]) for r in data[label]["rounds"])
        add(f"| {label} | " + " | ".join(str(counts.get(k, 0)) for k in TOKEN_BUCKET_ORDER) + " |")
    add("")
    add("每格 extra token 分佈桶：")
    add("")
    add("| 臂 | " + " | ".join(TOKEN_BUCKET_ORDER) + " |")
    add("|---|" + "---:|" * len(TOKEN_BUCKET_ORDER))
    for label in MAIN_ARMS:
        counts = collections.Counter(token_bucket(c["extra"]) for c in data[label]["cells"])
        add(f"| {label} | " + " | ".join(str(counts.get(k, 0)) for k in TOKEN_BUCKET_ORDER) + " |")
    add("")

    add("## 5. 回合中的工具呼叫與是否重新抓頁")
    add("")
    add("以下 tool 計數取自 session JSONL 的 assistant `toolCall` 項；`usage.calls` 是 runner 記錄的模型 API 呼叫數，兩者不是同一個量。")
    add("")
    add("| 臂 | rounds | mean `usage.calls` | median | mean tool calls | median | mean bash | mean read | mean edit | mean write |")
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        rows = data[label]["rounds"]
        vals = {
            "usage": [r["usage_calls"] for r in rows],
            "tools": [sum(r["tools"]["tool_counts"].values()) for r in rows],
            "bash": [r["tools"]["tool_counts"].get("bash", 0) for r in rows],
            "read": [r["tools"]["tool_counts"].get("read", 0) for r in rows],
            "edit": [r["tools"]["tool_counts"].get("edit", 0) for r in rows],
            "write": [r["tools"]["tool_counts"].get("write", 0) for r in rows],
        }
        add(
            f"| {label} | {len(rows)} | {fmt(sum(vals['usage']) / len(rows))} | {fmt(statistics.median(vals['usage']))} | "
            f"{fmt(sum(vals['tools']) / len(rows))} | {fmt(statistics.median(vals['tools']))} | {fmt(sum(vals['bash']) / len(rows))} | "
            f"{fmt(sum(vals['read']) / len(rows))} | {fmt(sum(vals['edit']) / len(rows))} | {fmt(sum(vals['write']) / len(rows))} |"
        )
    add("")
    add("bash 的第一個 shell token 總計（括號內是平均每修復回合）；`other` 是其他 shell 入口或 shell 關鍵字，不列名：")
    add("")
    add("| 臂 | " + " | ".join(FIRST_TOKEN_ORDER) + " |")
    add("|---|" + "---:|" * len(FIRST_TOKEN_ORDER))
    first_totals: dict[str, Counter[str]] = {}
    for label in MAIN_ARMS:
        rows = data[label]["rounds"]
        total: Counter[str] = collections.Counter()
        for row in rows:
            total.update(row["tools"]["bash_first"])
        first_totals[label] = total
        add(f"| {label} | " + " | ".join(f"{total.get(k, 0)}（{fmt(total.get(k, 0) / len(rows))}）" for k in FIRST_TOKEN_ORDER) + " |")
    add("")
    add("curl/wget 是另外用整段 bash 指令字串做 token 包含判斷；所以含 composite command 時會比「第一個 shell token」多。`non-error` 只表示工具結果沒有被標成 error，不證明抓到可用頁面或內容正確。")
    add("")
    add("| 臂 | rounds | 任一 curl/wget 的 rounds | 含 curl 的 bash calls | 含 wget 的 bash calls | curl non-error/error | wget non-error/error |")
    add("|---|---:|---:|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        rows = data[label]["rounds"]
        contains: Counter[str] = collections.Counter()
        fetch_results: Counter[str] = collections.Counter()
        rounds_any = 0
        for row in rows:
            contains.update(row["tools"]["bash_contains"])
            fetch_results.update(row["tools"]["fetch_result"])
            if row["tools"]["bash_contains"].get("curl", 0) or row["tools"]["bash_contains"].get("wget", 0):
                rounds_any += 1
        add(
            f"| {label} | {len(rows)} | {rounds_any}/{len(rows)} | {contains.get('curl', 0)} | {contains.get('wget', 0)} | "
            f"{fetch_results.get('curl_nonerror', 0)}/{fetch_results.get('curl_error', 0)} | {fetch_results.get('wget_nonerror', 0)}/{fetch_results.get('wget_error', 0)} |"
        )
    add("")
    add("harness 的 `round_fetch_count` 與工具紀錄要分開讀：L 的 79 個修復回合中 78 個是 0、1 個是 5；S(TB) 的 30 個修復回合全是 null。null 的原因是 TB 在 `ops/d2/run_expT.py:1520-1522` 用 `compute_blank_flags`，post flags 本來就不查紀錄；`1537` 把不存在的 `round_fetch_count` 複製成 null。因此 S 的 null **不是沒有重新抓頁的證據**；是否嘗試抓頁只能看上表的工具行為計數。")
    add("")
    add("按「該回合是否任一 curl/wget」分層的 round tokens（只描述，不檢定）：")
    add("")
    add("| 臂 | curl/wget | rounds | mean tokens | median tokens | max |")
    add("|---|---|---:|---:|---:|---:|")
    for label in MAIN_ARMS:
        rows = data[label]["rounds"]
        for wanted, name in ((True, "有"), (False, "無")):
            subset = [
                r for r in rows
                if bool(r["tools"]["bash_contains"].get("curl", 0) or r["tools"]["bash_contains"].get("wget", 0)) == wanted
            ]
            if not subset:
                continue
            tokens = [r["tokens"] for r in subset]
            add(f"| {label} | {name} | {len(subset)} | {fmt(sum(tokens) / len(tokens))} | {fmt(statistics.median(tokens))} | {max(tokens)} |")
    add("")

    add("## 6. 送回行數")
    add("")
    add("初始送回行數取 `cell.json:sent_back_count`；S(TB) 只送回空白行，L 送回判定器旗標行。分佈桶固定為 0／1-5／6-10／11-15／16-20。")
    add("")
    add("| 臂 | mean initial sent/cell | median | sent>0 cells | conditional mean（sent>0） | conditional median | 分佈 |")
    add("|---|---:|---:|---:|---:|---:|---|")
    for label in MAIN_ARMS:
        sent = [c["sent"] for c in data[label]["cells"]]
        positive = [x for x in sent if x > 0]
        counts = collections.Counter(line_bucket(x) for x in sent)
        add(
            f"| {label} | {fmt(sum(sent) / 156)} | {fmt(statistics.median(sent))} | {len(positive)}/156 | "
            f"{fmt(sum(positive) / len(positive))} | {fmt(statistics.median(positive))} | {ordered_counts(counts, LINE_BUCKET_ORDER)} |"
        )
    add("")
    add("逐回合 trigger 行數（每一輪實際送回的行數）：")
    add("")
    add("| 臂 | rounds | mean trigger lines | median | p25 | p75 | p90 | 分佈 |")
    add("|---|---:|---:|---:|---:|---:|---:|---|")
    for label in MAIN_ARMS:
        rows = data[label]["rounds"]
        vals = [r["trigger"] for r in rows]
        st = stat(vals)
        counts = collections.Counter(line_bucket(x) for x in vals)
        add(
            f"| {label} | {len(rows)} | {fmt(st['mean'])} | {fmt(st['median'])} | {fmt(st['p25'])} | {fmt(st['p75'])} | {fmt(st['p90'])} | "
            f"{ordered_counts(counts, LINE_BUCKET_ORDER)} |"
        )
    add("")

    add("## 7. 描述性歸納")
    add("")
    add("1. S 比 L 多的約 8.3 萬 mean tokens，算術上全部在 c0 之後的修復回合；c0 兩臂相同。")
    add("2. S 進修復回合的 cells 較少（19/156 vs L 57/156），但一旦有回合，conditional mean extra 約 800,626 tokens、median 562,541；L 對應是 39,757／29,805。")
    add("3. S 每回合的 token 主要是 input：input／(input+output) 合計約 0.991892；每回合平均 26.77 次 `usage.calls`、25.90 次工具呼叫，其中 bash 平均 22.07 次。L 每回合平均 4.11 次 `usage.calls`、3.11 次工具呼叫，其中 bash 平均 1.08 次。")
    add("4. S 回合確實更常出現 curl/wget（10/30 rounds vs L 1/79 rounds），但沒有 curl/wget 的 20 個 S rounds 仍有 mean 469,515 tokens／median 388,258；所以「重新抓頁」不是全部差額的充分描述。更完整的描述是：S 回合反覆做大量 shell 檢索／讀取（find、cat、ls、grep 與部分 curl/wget），並伴隨多次模型呼叫；input tokens 是這些回合的主要組成。")
    add("5. 差額也不是因為 S 送回更多行：有送回時，S 初始送回 conditional mean 10.15 行、L 11.62 行；逐回合 trigger mean 分別是 9.63／11.66 行。")
    add("6. 以上全是描述統計；不把工具行為當成品質、正確性或因果證據。")
    add("")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT_MD.name}")


if __name__ == "__main__":
    main()

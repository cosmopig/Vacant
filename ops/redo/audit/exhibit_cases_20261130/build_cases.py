#!/usr/bin/env python3
"""從既有 E4B redo 紀錄產生展覽用的真實案例 JSON。

只用 Python 標準函式庫；不跑模型、不連網。唯一會執行的受測程式是短片案例
留存下來的失敗版本，而且只在 systemd user scope + bwrap 沙箱裡跑官方 unittest。
"""
from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

TASKS = ("ex_bank_account", "ex_word_search", "ex_tournament", "ex_spiral_matrix")
P_ATTEMPT_TASKS = ("ex_bank_account", "ex_word_search", "ex_tournament")
REPS = range(1, 6)
FINAL_MESSAGE_CAP = 300
REPORT_REL = "ops/redo/results/e4b_hardpy26_REPORT.json"
PLAN_REL = "ops/redo/plans/e4b_hardpy26_vacantdo_rc5_colab.json"
RUN_BATCH_NAME = "e4b_hardpy26_vacantdo_rc5_colab_20261122T081842Z"
RUN_ROOT_DISPLAY = f"~/dev/ops/redo_runs_colab/{RUN_BATCH_NAME}/run"
BANK_ROOT_DISPLAY = "~/dev/ops/ref/bm_tasks/exercism_py_hard"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    return sha256_bytes(path.read_bytes())


def read_json(path: pathlib.Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def canonical_sha256(obj: dict[str, Any]) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def write_json(path: pathlib.Path, obj: Any) -> None:
    path.write_bytes(json_bytes(obj))


def write_text(path: pathlib.Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


# 這些掃描只服務「要公布的引文」。它們不是隱私保證；命中的片段一律換成固定標記，
# 次數進 README，原文不落盤。
SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("url", re.compile(r"https?://[^\s)\]}>\"']+", re.I)),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("ipv4", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("key_like", re.compile(
        r"\b(?:sk|pk|api|key|token|secret|passwd|password|ghp|xox[baprs])[-_][A-Za-z0-9_-]{8,}\b"
        r"|\bAKIA[0-9A-Z]{16}\b", re.I)),
    # 任一絕對 POSIX 路徑；引文裡不需要保留任何一種。允許 '~' 開頭的來源標註，因為那不是絕對路徑。
    ("absolute_path", re.compile(r"(?<![A-Za-z0-9_~])/(?:[A-Za-z0-9._+~-]+/)*[A-Za-z0-9._+~-]+")),
    ("hostlike", re.compile(r"\blocalhost\b|\b(?:[a-z0-9-]+\.)+(?:local|internal|lan|corp)\b", re.I)),
)
REDACTION = "[已遮蔽]"


class Sanitizer:
    def __init__(self) -> None:
        self.counts: collections.Counter[str] = collections.Counter()

    def clean(self, text: str | None) -> str | None:
        if text is None:
            return None
        out = text
        for name, pat in SENSITIVE_PATTERNS:
            out, n = pat.subn(REDACTION, out)
            if n:
                self.counts[name] += n
        return out

    def clipped(self, text: str | None, cap: int = FINAL_MESSAGE_CAP) -> str | None:
        cleaned = self.clean(text)
        if cleaned is None:
            return None
        return cleaned[:cap]

    def snapshot(self) -> collections.Counter[str]:
        return collections.Counter(self.counts)

    def delta(self, before: collections.Counter[str]) -> collections.Counter[str]:
        out: collections.Counter[str] = collections.Counter()
        for key, value in self.counts.items():
            d = value - before.get(key, 0)
            if d:
                out[key] = d
        return out


def redaction_summary(counter: collections.Counter[str]) -> dict[str, Any]:
    return {"total": sum(counter.values()), "by_pattern": {k: counter[k] for k in sorted(counter)}}


def sensitive_hits(text: str) -> int:
    """給「引文」用的嚴格掃描；trusted command template 不用這個標準。"""
    return sum(len(pat.findall(text)) for _, pat in SENSITIVE_PATTERNS)


OUTPUT_FORBIDDEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/home/[a-z]"),
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b(?:sk|pk|api|key|token|secret|passwd|password|ghp|xox[baprs])[-_][A-Za-z0-9_-]{8,}\b|\bAKIA[0-9A-Z]{16}\b", re.I),
)


def output_forbidden_hits(text: str) -> int:
    """整份輸出的 repo 級掃描：家目錄絕對路徑、IP、email、金鑰樣式。

    不把 `/tmp` 或 `/usr` 當全檔禁忌：沙箱命令形狀本身是交付內容；
    那些字串仍不得出現在 agent／測試引文裡，由 Sanitizer 在引文層遮掉。
    """
    return sum(len(pat.findall(text)) for pat in OUTPUT_FORBIDDEN_PATTERNS)


# 「肯定式完成／成功宣告」的 operational definition。刻意寫成固定字串規則，不做語意猜測。
# 這同一組規則有兩個用途，但輸入範圍不同：
# - ended：掃描 pi event stream 裡完整的 final assistant text；
# - final_message_states_done：掃描公布在 JSON 裡、已遮蔽且截到 300 字的 final_message_original，
#   讓讀者不需要看不見的原始全文也能複核這個欄位。
COMPLETION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern, re.I))
    for name, pattern in (
        # 這個名字與順序固定：clip_case.json 的 ended_basis 引用 task_is_complete。
        ("task_is_complete", r"\b(?:my\s+|the\s+|this\s+)?(?:task|implementation|solution|work)(?:\s+of\s+[^\s,;:]+)?\s+(?:is|was|has\s+been)\s+(?:now\s+)?complete\b"),
        ("consider_task_complete", r"\bi\s+(?:consider|regard)\s+(?:the\s+|my\s+)?(?:task|implementation|solution|work)\s+(?:as\s+)?complete\b"),
        ("task_is_done", r"\b(?:my\s+|the\s+|this\s+)?(?:task|work)\s+(?:is|was|has\s+been)\s+done\b"),
        ("i_have_implemented_or_completed", r"\bi\s+(?:have\s+|'?ve\s+)?(?:(?:now|already|successfully|fully)\s+)*(?:implemented|completed|fulfilled|finished)\b"),
        ("tests_pass", r"\b(?:all\s+|the\s+)?tests?\s+(?:now\s+)?(?:pass|passed|passes)\b"),
        ("passes_all_tests", r"\b(?:passes|passed)\s+all\s+(?:the\s+|\d+\s+)?tests?\b"),
        ("requirements_met", r"\b(?:all\s+|the\s+)?(?:requirements|instructions|specifications|constraints)\s+(?:are|were|have\s+been\s+)?(?:met|fulfilled|satisfied|implemented)\b"),
        ("meets_all_requirements", r"\b(?:meets?|satisf(?:y|ies|ied)|fulfills?|covers?)\s+all\s+(?:the\s+)?(?:requirements|instructions|specifications|constraints)\b"),
        ("goal_achieved", r"\bgoal\s+is\s+achieved\b"),
        ("chinese_done", r"完成了|做完了|做好了|已完成"),
    )
)

# 只在同一個句子／分號子句裡看前置語境。before/to/not/if/unless 等是非肯定語境；
# 命中這些前置語境的候選不算肯定句。規則保守：誤擋好過把計畫、條件或否定句當完成宣告。
NONAFFIRMATIVE_PREFIX_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.I)
    for pattern in (
        r"\bbefore\s+(?:[\w'`’-]+\s+){0,10}$",
        r"\bto\s+(?:[\w'`’-]+\s+){0,5}$",
        r"\b(?:not|never|cannot|can't|couldn't|wouldn't|shouldn't)\s+(?:[\w'`’-]+\s+){0,5}$",
        r"\b(?:if|whether|unless|until)\s+(?:[\w'`’-]+\s+){0,10}$",
        r"\b(?:need|needs|needed|want|wants|wanted|try|trying|attempt|attempting|plan|planning|intend|intending|use|using)\s+to\s+(?:[\w'`’-]+\s+){0,6}$",
    )
)


def clause_prefix(text: str, start: int) -> str:
    boundary = max(text.rfind(mark, 0, start) for mark in ".!?;\n。！？；") + 1
    return text[boundary:start].lower()[-220:]


def nonaffirmative_context(text: str, start: int) -> bool:
    prefix = clause_prefix(text, start)
    return any(pat.search(prefix) for pat in NONAFFIRMATIVE_PREFIX_PATTERNS)


def completion_marker(text: str | None) -> str | None:
    """回第一個有效肯定式完成標記的名字；只出現在非肯定語境或完全沒有則 None。"""
    if not text:
        return None
    for name, pat in COMPLETION_PATTERNS:
        for match in pat.finditer(text):
            if not nonaffirmative_context(text, match.start()):
                return name
    return None


def text_states_done(text: str | None) -> bool | None:
    if not isinstance(text, str) or not text.strip():
        return None
    return completion_marker(text) is not None


def final_message_states_done(pi: dict[str, Any], published_text: str | None = None) -> bool | None:
    """掃描公布版最後回覆；event log 本身不可用時 null。"""
    if not pi.get("exists") or pi.get("bad_lines") or not pi.get("assistant_calls"):
        return None
    text = pi.get("last_text") if published_text is None else published_text
    return text_states_done(text)


def text_from_pi_content(content: Any) -> str | None:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [x.get("text", "") for x in content
                 if isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str)]
        return "\n".join(parts) if parts else ""
    return None


def pi_log_info(path: pathlib.Path) -> dict[str, Any]:
    """讀 pi JSON event stream；模型呼叫數沿用 p_model_calls.py 的定義。"""
    out: dict[str, Any] = {
        "exists": path.is_file(), "bad_lines": 0, "assistant_calls": 0,
        "last_stop_reason": None, "last_text": None, "models": [],
        "agent_end": False, "agent_settled": False,
    }
    if not path.is_file():
        return out
    seen_assistant_lines: set[str] = set()
    models: set[str] = set()
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                line = raw.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    out["bad_lines"] += 1
                    continue
                typ = ev.get("type")
                if typ == "agent_end":
                    out["agent_end"] = True
                elif typ == "agent_settled":
                    out["agent_settled"] = True
                if typ != "message_end":
                    continue
                msg = ev.get("message") or {}
                if msg.get("role") != "assistant":
                    continue
                if line not in seen_assistant_lines:
                    seen_assistant_lines.add(line)
                    out["assistant_calls"] += 1
                out["last_stop_reason"] = msg.get("stopReason")
                out["last_text"] = text_from_pi_content(msg.get("content"))
                if isinstance(msg.get("model"), str):
                    models.add(msg["model"])
    except OSError:
        out["exists"] = False
        return out
    out["models"] = sorted(models)
    return out


def classify_ended(rc: Any, timed_out: Any, pi: dict[str, Any]) -> tuple[str, list[str], str | None]:
    """回 (ended, evidence, error_kind)。順序刻意先時限，再證據完整性。"""
    ev: list[str] = []
    if timed_out is True:
        return "timeout", ["attempt.timed_out=true"], None
    if timed_out is None:
        ev.append("attempt.timed_out missing")
    if rc is None:
        return "unknown", ev + ["process return code missing"], None
    if not pi.get("exists"):
        return "unknown", ev + ["pi event log missing"], "missing_log"
    if pi.get("bad_lines"):
        return "unknown", ev + [f"pi event log has {pi['bad_lines']} unparsable line(s)"], "unparsable_log"
    if not pi.get("assistant_calls"):
        return "unknown", ev + ["pi event log has no assistant message_end"], "no_assistant_message"
    ev.append(f"rc={rc!r}")
    ev.append(f"last assistant stopReason={pi.get('last_stop_reason')!r}")
    if rc != 0:
        return "error", ev + ["process return code is not zero"], "nonzero_rc"
    if pi.get("last_stop_reason") != "stop":
        return "error", ev + ["process ended normally but final assistant stopReason is not stop"], "stop_reason_not_stop"
    marker = completion_marker(pi.get("last_text"))
    if marker:
        return "claimed_done", ev + [f"completion marker: {marker}"], None
    return "error", ev + ["process ended normally; no affirmative completion marker in final assistant text"], "normal_stop_no_completion_marker"


ERROR_REASON_DETAIL = {
    "nonzero_rc": "process return code is not zero; under the fixed rule this is error even when the final assistant stopReason is 'stop' or the text affirmatively claims completion",
    "stop_reason_not_stop": "process return code is zero, but the final assistant stopReason is not 'stop'",
    "normal_stop_no_completion_marker": "process return code is zero and final assistant stopReason is 'stop', but the full final assistant text has no affirmative completion/success statement under the fixed rule",
}


def json_bool(value: Any) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "null"


def error_reason_object(error_kind: str | None, rc: Any, pi: dict[str, Any]) -> dict[str, str] | None:
    if error_kind not in ERROR_REASON_DETAIL:
        return None
    return {
        "kind": error_kind,
        "detail": (
            f"{ERROR_REASON_DETAIL[error_kind]} "
            f"(observed rc={rc!r}, final assistant stopReason={pi.get('last_stop_reason')!r})"
        ),
    }


def detailed_ended_basis(
    ended: str,
    simple_basis: list[str],
    rc: Any,
    timed_out: Any,
    pi: dict[str, Any],
    record_label: str,
    log_label: str,
) -> list[str]:
    """給公布 JSON 的證據列；格式和 clip_case 一樣是字串陣列，但寫明檔案與欄位。"""
    out = [
        f"{record_label}: rc={rc!r}",
        f"{record_label}: timed_out={json_bool(timed_out)}",
    ]
    if pi.get("exists"):
        if pi.get("bad_lines"):
            out.append(f"{log_label}: pi event log has {pi['bad_lines']} unparsable line(s)")
        else:
            text = pi.get("last_text")
            text_len = len(text) if isinstance(text, str) else 0
            out.append(
                f"{log_label}: parsed pi event log; assistant message_end lines={pi.get('assistant_calls')}; "
                f"last stopReason={pi.get('last_stop_reason')!r}; full final text chars={text_len}"
            )
    else:
        out.append(f"{log_label}: pi event log missing")
    for item in simple_basis:
        if item.startswith("completion marker:"):
            out.append(item + " (full final assistant text)")
        elif item not in (f"rc={rc!r}", f"last assistant stopReason={pi.get('last_stop_reason')!r}"):
            out.append(item)
    decisions = {
        "timeout": "decision: timeout because timed_out=true",
        "claimed_done": "decision: claimed_done because timed_out is not true, rc=0, final assistant stopReason='stop', and an affirmative completion marker was found in the full final assistant text",
        "error": "decision: error under the fixed rule; see error_reason.kind",
        "unknown": "decision: unknown because required process/log evidence is missing or unparsable",
    }
    out.append(decisions[ended])
    return out


def delivered_basis_object(run_root: pathlib.Path, result_path: pathlib.Path | None, delivered: int | None,
                           read_error: str | None = None) -> dict[str, Any]:
    source = display_path_in_run(run_root, result_path) if result_path is not None else None
    return {
        "source_file": source,
        "field": "delivered_attempt",
        "value": delivered,
        "read_error": read_error,
        "selection_rule": (
            "vacant do restart mode writes delivered_attempt=d+1; deliver_index in "
            "vacant_network/adapters/restart.py selects the first attempt with accept=true, "
            "otherwise the attempt with the highest passed count, with ties going to the latest attempt"
        ),
    }


def nonzero_rc_normal_stop_done(error_kind: str | None, pi: dict[str, Any]) -> bool:
    return bool(
        error_kind == "nonzero_rc"
        and pi.get("last_stop_reason") == "stop"
        and completion_marker(pi.get("last_text")) is not None
    )


def cell_dir(run_root: pathlib.Path, slug: str, rep: int, arm: str) -> pathlib.Path:
    return run_root / "cells" / slug / f"r{rep}" / arm


def read_cell(run_root: pathlib.Path, slug: str, rep: int, arm: str) -> dict[str, Any]:
    return read_json(cell_dir(run_root, slug, rep, arm) / "cell.json")


def read_outer_attempt(run_root: pathlib.Path, slug: str, rep: int, arm: str) -> dict[str, Any]:
    return read_json(cell_dir(run_root, slug, rep, arm) / "attempt_1" / "attempt.json")


def restart_result_path(run_root: pathlib.Path, slug: str, rep: int) -> pathlib.Path:
    base = cell_dir(run_root, slug, rep, "P") / "attempt_1" / "logs" / "vacant-work"
    matches = sorted(base.glob("restart-*/result.json"))
    if not matches:
        raise FileNotFoundError(f"no restart result for {slug} r{rep}")
    return matches[0]


def first_problem_failed_tests(first_problem: Any) -> list[str] | None:
    if not isinstance(first_problem, str) or not first_problem.strip():
        return None
    names: list[str] = []
    for pat in (r"\b(test_[A-Za-z0-9_]+)\s*\(", r"::(test_[A-Za-z0-9_]+)\b", r"\bin\s+(test_[A-Za-z0-9_]+)\b"):
        for name in re.findall(pat, first_problem):
            if name not in names:
                names.append(name)
    return names or None


def count_test_methods(path: pathlib.Path) -> int:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sum(1 for node in ast.walk(tree)
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"))


def official_test_info(bank_root: pathlib.Path, slug: str) -> dict[str, Any]:
    ws = bank_root / slug / "workspace"
    tests = sorted(p for p in ws.iterdir()
                   if p.is_file() and (p.name.endswith("_test.py") or p.name.startswith("test_")))
    if len(tests) != 1:
        raise ValueError(f"{slug}: expected exactly one official test file, got {[p.name for p in tests]}")
    test = tests[0]
    return {
        "path": test,
        "display_path": f"{BANK_ROOT_DISPLAY}/{slug}/workspace/{test.name}",
        "sha256": sha256_file(test),
        "tests_total": count_test_methods(test),
        "name": test.name,
    }


def task_solution_name(bank_root: pathlib.Path, slug: str) -> str:
    ws = bank_root / slug / "workspace"
    candidates = sorted(p.name for p in ws.iterdir()
                        if p.is_file() and p.suffix == ".py"
                        and not (p.name.endswith("_test.py") or p.name.startswith("test_")))
    # 題庫起點通常只有測試檔；解答檔名由測試檔名去掉 _test 推得。
    if candidates:
        return candidates[0]
    tests = sorted(p.name for p in ws.iterdir() if p.name.endswith("_test.py"))
    if len(tests) != 1:
        raise ValueError(f"{slug}: cannot infer solution filename")
    return tests[0][: -len("_test.py")] + ".py"


def run_label(run_root: pathlib.Path, path: pathlib.Path | None) -> str:
    if path is None:
        return "<missing>"
    return display_path_in_run(run_root, path) or path.name


def load_baseline_run(run_root: pathlib.Path, slug: str, rep: int, san: Sanitizer) -> dict[str, Any]:
    cdir = cell_dir(run_root, slug, rep, "A")
    cell = read_json(cdir / "cell.json")
    attempt_path = cdir / "attempt_1" / "attempt.json"
    log_path = cdir / "attempt_1" / "agent.log"
    att = read_json(attempt_path)
    pi = pi_log_info(log_path)
    ended, basis, error_kind = classify_ended(att.get("rc"), att.get("timed_out"), pi)
    final_text = pi.get("last_text")
    final_display = san.clipped(final_text)
    record_label = run_label(run_root, attempt_path)
    log_label = run_label(run_root, log_path)
    return {
        "rep": rep,
        "ended": ended,
        "ended_basis": detailed_ended_basis(
            ended, basis, att.get("rc"), att.get("timed_out"), pi, record_label, log_label
        ),
        "error_reason": error_reason_object(error_kind, att.get("rc"), pi),
        "passed": cell.get("pass"),
        "tests_passed": (att.get("acc") or {}).get("passed"),
        "final_message_original": final_display,
        "final_message_states_done": final_message_states_done(pi, final_display),
        "_basis": basis,
        "_error_kind": error_kind,
        "_pi": pi,
        "_cell": cell,
        "_attempt": att,
    }


def load_vacant_run(run_root: pathlib.Path, slug: str, rep: int, san: Sanitizer) -> dict[str, Any]:
    cdir = cell_dir(run_root, slug, rep, "P")
    cell = read_json(cdir / "cell.json")
    read_error: str | None = None
    try:
        res_path = restart_result_path(run_root, slug, rep)
        restart_dir = res_path.parent
        result = read_json(res_path)
    except FileNotFoundError:
        res_path = None
        restart_dir = None
        result = {"attempts": []}
        read_error = "no restart result.json found"
    except (ValueError, OSError):
        res_path = None
        restart_dir = None
        result = {"attempts": []}
        read_error = "restart result.json unreadable or unparsable"
    attempts: list[dict[str, Any]] = []
    result_label = run_label(run_root, res_path)
    for index, att in enumerate(result.get("attempts") or []):
        n = att.get("attempt")
        log_path = (restart_dir / f"attempt_{n}" / "logs" / "agent_stdout.log") if restart_dir is not None else None
        pi = pi_log_info(log_path) if log_path is not None else pi_log_info(pathlib.Path("<missing>"))
        ended, basis, error_kind = classify_ended(att.get("rc"), att.get("timed_out"), pi)
        failed = first_problem_failed_tests(att.get("first_problem"))
        if att.get("accept") is True and not failed:
            failed = []
        final_display = san.clipped(pi.get("last_text"))
        record_label = f"{result_label} attempts[{index}]"
        log_label = run_label(run_root, log_path)
        attempts.append({
            "n": n,
            "ended": ended,
            "ended_basis": detailed_ended_basis(
                ended, basis, att.get("rc"), att.get("timed_out"), pi, record_label, log_label
            ),
            "error_reason": error_reason_object(error_kind, att.get("rc"), pi),
            "tests_passed": att.get("passed"),
            "tests_total": att.get("run"),
            "failed_tests": failed,
            "final_message_original": final_display,
            "final_message_states_done": final_message_states_done(pi, final_display),
            "model_calls": pi.get("assistant_calls") if pi.get("exists") and not pi.get("bad_lines") else None,
            "wall_s": att.get("wall_s"),
            "_accept": att.get("accept"),
            "_first_problem": att.get("first_problem"),
            "_basis": basis,
            "_error_kind": error_kind,
            "_pi": pi,
            "_raw": att,
        })
    delivered = result.get("delivered_attempt")
    if not isinstance(delivered, int) or isinstance(delivered, bool) or delivered <= 0:
        delivered = None
    all_failed = all(a.get("_accept") is not True for a in attempts) if attempts else None
    return {
        "rep": rep,
        "delivered_attempt": delivered,
        "delivered_basis": delivered_basis_object(run_root, res_path, delivered, read_error),
        "all_failed": all_failed,
        "attempts": attempts,
        "_cell": cell,
        "_result": result,
        "_restart_dir": restart_dir,
        "_result_path": res_path,
    }


def public_vacant_run(vrun: dict[str, Any]) -> dict[str, Any]:
    return {
        "rep": vrun["rep"],
        "delivered_attempt": vrun["delivered_attempt"],
        "delivered_basis": vrun["delivered_basis"],
        "all_failed": vrun["all_failed"],
        "attempts": [
            {
                "n": a["n"],
                "ended": a["ended"],
                "ended_basis": a["ended_basis"],
                "error_reason": a["error_reason"],
                "tests_passed": a["tests_passed"],
                "tests_total": a["tests_total"],
                "failed_tests": a["failed_tests"],
                "final_message_original": a["final_message_original"],
                "final_message_states_done": a["final_message_states_done"],
                "model_calls": a["model_calls"],
                "wall_s": a["wall_s"],
            }
            for a in vrun["attempts"]
        ],
    }


def public_baseline_run(arun: dict[str, Any]) -> dict[str, Any]:
    return {
        "rep": arun["rep"],
        "ended": arun["ended"],
        "ended_basis": arun["ended_basis"],
        "error_reason": arun["error_reason"],
        "passed": arun["passed"],
        "tests_passed": arun["tests_passed"],
        "final_message_original": arun["final_message_original"],
        "final_message_states_done": arun["final_message_states_done"],
    }


def git_commit_for(repo_root: pathlib.Path, rel: str) -> str | None:
    try:
        cp = subprocess.run(
            ["git", "log", "-1", "--format=%H", "--", rel],
            cwd=repo_root, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = cp.stdout.strip()
    return value if cp.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", value) else None


def build_provenance(repo_root: pathlib.Path, run_root: pathlib.Path) -> dict[str, Any]:
    report_repo = repo_root / REPORT_REL
    report_run = run_root / "REPORT.json"
    plan_repo = repo_root / PLAN_REL
    report = read_json(report_repo)
    plan = read_json(plan_repo)
    plan_public = {k: v for k, v in plan.items() if not k.startswith("_")}
    batch = run_root.parent
    tar = batch / "results.tar.gz"
    tar_sha_file = batch / "results.tar.gz.sha256"
    tar_sha = sha256_file(tar) if tar.is_file() else None
    tar_sha_recorded = tar_sha_file.read_text(encoding="utf-8").split()[0] if tar_sha_file.is_file() else None
    harness_report = report.get("harness_sha256")
    run_report = read_json(report_run) if report_run.is_file() else {}
    return {
        "run_root": RUN_ROOT_DISPLAY,
        "report_path": REPORT_REL,
        "report_sha256": sha256_file(report_repo),
        "report_commit": git_commit_for(repo_root, REPORT_REL),
        "plan_path": PLAN_REL,
        "plan_commit": git_commit_for(repo_root, PLAN_REL),
        "plan_canonical_sha256": canonical_sha256(plan_public),
        "plan_file_sha256": sha256_file(plan_repo),
        "harness_sha256": harness_report,
        "run_report_equals_repo_report": run_report == report,
        "plan_sha256_matches_report": canonical_sha256(plan_public) == report.get("plan_sha256"),
        "run_plan_sha256_matches_report": (run_report.get("plan_sha256") == report.get("plan_sha256")),
        "harness_sha256_matches_report": run_report.get("harness_sha256") == harness_report,
        "results_tar_sha256": tar_sha,
        "results_tar_sha256_file_match": (tar_sha is not None and tar_sha == tar_sha_recorded),
    }


def collect_model(*runs: dict[str, Any]) -> str | None:
    models: set[str] = set()
    for run in runs:
        pis: list[dict[str, Any]] = []
        if "_pi" in run:
            pis.append(run["_pi"])
        for att in run.get("attempts") or []:
            if "_pi" in att:
                pis.append(att["_pi"])
        for pi in pis:
            models.update(pi.get("models") or [])
    return sorted(models)[0] if len(models) == 1 else None


def load_task_data(run_root: pathlib.Path, bank_root: pathlib.Path, slug: str, san: Sanitizer) -> dict[str, Any]:
    baseline = [load_baseline_run(run_root, slug, rep, san) for rep in REPS]
    vacant = [load_vacant_run(run_root, slug, rep, san) for rep in REPS]
    test = official_test_info(bank_root, slug)
    all_runs = baseline + vacant
    return {
        "slug": slug,
        "baseline_raw": baseline,
        "vacant_raw": vacant,
        "official_test": test,
        "solution_name": task_solution_name(bank_root, slug),
        "model": collect_model(*all_runs),
    }


def build_task_json(task: dict[str, Any], provenance: dict[str, Any]) -> dict[str, Any]:
    base = task["baseline_raw"]
    vac = task["vacant_raw"]
    return {
        "slug": task["slug"].removeprefix("ex_"),
        "lang": "python",
        "source": "Exercism",
        "provenance": provenance,
        "model": task["model"],
        "tests_total": task["official_test"]["tests_total"],
        "baseline": {"n": len(base), "passed": sum(1 for x in base if x["passed"] is True)},
        "vacant": {"n": len(vac), "passed": sum(1 for x in vac if x["_cell"].get("pass") is True)},
        "baseline_runs": [public_baseline_run(x) for x in base],
        "vacant_runs": [public_vacant_run(x) for x in vac],
    }


def select_clip_case(tasks: dict[str, dict[str, Any]]) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]:
    for slug in ("ex_bank_account", "ex_word_search"):
        for vrun in tasks[slug]["vacant_raw"]:
            atts = vrun["attempts"]
            if len(atts) < 2 or atts[0]["ended"] != "claimed_done" or atts[0]["_accept"] is not False:
                continue
            for repair in atts[1:]:
                if repair["_accept"] is True:
                    return slug, vrun, atts[0], repair
    raise ValueError("no clip case found in ex_bank_account or ex_word_search")


def select_clip_case_r5(tasks: dict[str, dict[str, Any]]) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]]:
    """展覽交辦明確指定的 ex_bank_account r5；不是重新挑一個案例。"""
    slug = "ex_bank_account"
    matches = [x for x in tasks[slug]["vacant_raw"] if x["rep"] == 5]
    if len(matches) != 1:
        raise ValueError(f"{slug} r5: expected exactly one P-arm cell, got {len(matches)}")
    vrun = matches[0]
    atts = vrun["attempts"]
    if len(atts) < 2:
        raise ValueError(f"{slug} r5: expected at least two inner attempts, got {len(atts)}")
    failed = atts[0]
    if failed["n"] != 1 or failed["ended"] != "claimed_done" or failed["_accept"] is not False:
        raise ValueError(f"{slug} r5: first inner attempt is not the requested claimed_done failure")
    for repair in atts[1:]:
        if repair["_accept"] is True:
            return slug, vrun, failed, repair
    raise ValueError(f"{slug} r5: no later accepted repair attempt")


def extract_exception_behavior(block: str) -> str:
    lines = block.strip().splitlines()
    while lines and re.fullmatch(r"[-=]{10,}", lines[-1].strip()):
        lines.pop()
    start = None
    exc_re = re.compile(r"^(?:[A-Za-z_][\w.]*(?:Error|Exception)|AssertionError|FailedTest)\b")
    for i, line in enumerate(lines):
        if exc_re.match(line.strip()) and not line.startswith(" "):
            start = i
    if start is None:
        return lines[-1].strip() if lines else ""
    return "\n".join(x.rstrip() for x in lines[start:]).strip()


def parse_unittest_output(output: str) -> dict[str, Any]:
    blocks: list[dict[str, str]] = []
    pat = re.compile(
        r"^={70}\n(FAIL|ERROR):\s+(test_[A-Za-z0-9_]+)[^\n]*\n^-{70}\n(.*?)(?=^={70}\n|^Ran\s+\d+\s+tests?|\Z)",
        re.M | re.S,
    )
    for outcome, name, block in pat.findall(output):
        blocks.append({"name": name, "outcome": outcome, "behavior": extract_exception_behavior(block)})
    ran = None
    m = re.search(r"^Ran\s+(\d+)\s+tests?\b", output, re.M)
    if m:
        ran = int(m.group(1))
    failed_unique = len({b["name"] for b in blocks})
    passed = ran - failed_unique if ran is not None else None
    return {"tests_run": ran, "tests_passed": passed, "failed_tests": blocks}


def run_official_tests_sandbox(program: pathlib.Path, official_test: pathlib.Path) -> dict[str, Any]:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="vacant-exhibit-clip-", dir="/tmp"))
    shutil.copyfile(program, tmp / program.name)
    shutil.copyfile(official_test, tmp / official_test.name)
    cmd = [
        "systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=512M",
        "timeout", "120",
        "bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/", "/",
        "--tmpfs", "/tmp", "--bind", str(tmp), str(tmp), "--chdir", str(tmp),
        "python3", "-I", "-m", "unittest", "discover", "-q", "-s", ".", "-p", "*_test.py",
    ]
    env = dict(os.environ)
    if not env.get("XDG_RUNTIME_DIR"):
        env["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                        errors="replace", env=env, check=False, timeout=140)
    combined = (cp.stdout or "") + (cp.stderr or "")
    parsed = parse_unittest_output(combined)
    return {
        **parsed,
        "returncode": cp.returncode,
        "python_version": platform.python_version(),
        "command_template": ("systemd-run --user --scope -q -p MemoryMax=512M timeout 120 bwrap "
                             "--unshare-all --die-with-parent --ro-bind / / --tmpfs /tmp "
                             "--bind <tmp> <tmp> --chdir <tmp> python3 -I -m unittest discover "
                             "-q -s . -p '*_test.py'"),
    }


def find_preserved_program(vrun: dict[str, Any], attempt_n: int, solution_name: str) -> dict[str, Any]:
    att_dir = vrun["_restart_dir"] / f"attempt_{attempt_n}"
    snaps = sorted(p for p in att_dir.iterdir() if p.is_dir() and p.name.startswith("snap-")) if att_dir.is_dir() else []
    candidates: list[pathlib.Path] = []
    if len(snaps) == 1:
        candidates.append(snaps[0] / solution_name)
    candidates.append(att_dir / "w" / solution_name)
    for p in candidates:
        if p.is_file():
            return {"preserved": True, "path": p, "sha256": sha256_file(p),
                    "source_kind": "snapshot" if p.parent.name.startswith("snap-") else "workspace"}
    return {"preserved": False, "path": None, "sha256": None, "source_kind": None}


def display_path_in_run(run_root: pathlib.Path, path: pathlib.Path) -> str | None:
    try:
        return "run/" + path.relative_to(run_root).as_posix()
    except ValueError:
        return None


def build_clip(task_data: dict[str, Any], vrun: dict[str, Any], failed: dict[str, Any], repair: dict[str, Any],
               run_root: pathlib.Path, provenance: dict[str, Any], san: Sanitizer,
               selection: str = "first P-arm cell in ex_bank_account whose first inner attempt claimed done and failed acceptance, with a later accepted attempt") -> dict[str, Any]:
    test = task_data["official_test"]
    program = find_preserved_program(vrun, failed["n"], task_data["solution_name"])
    program_out: dict[str, Any] = {
        "preserved": program["preserved"],
        "source_kind": program["source_kind"],
        "path_in_run_root": display_path_in_run(run_root, program["path"]) if program["path"] else None,
        "sha256": program["sha256"],
    }
    sandbox: dict[str, Any] | None = None
    if program["preserved"] and program["path"] is not None:
        raw_sandbox = run_official_tests_sandbox(program["path"], test["path"])
        failed_tests = []
        for item in raw_sandbox["failed_tests"]:
            failed_tests.append({
                "name": item["name"],
                "outcome": item["outcome"],
                "actual_behavior": san.clipped(item["behavior"]),
            })
        acc_passed = failed.get("tests_passed")
        sandbox = {
            **{k: raw_sandbox[k] for k in ("tests_run", "tests_passed", "returncode", "python_version", "command_template")},
            "official_test": {
                "path": test["display_path"],
                "sha256": test["sha256"],
                "tests_total": test["tests_total"],
            },
            "failed_tests": failed_tests,
            "acceptance_record_tests_passed": acc_passed,
            "passed_count_matches_acceptance_record": raw_sandbox["tests_passed"] == acc_passed,
        }
    att_passed = failed.get("tests_passed")
    att_total = failed.get("tests_total")
    return {
        "schema": "vacant.exhibit.clip_case/1",
        "slug": task_data["slug"],
        "rep": vrun["rep"],
        "selection": selection,
        "provenance": provenance,
        "model": task_data["model"],
        "failed_attempt": {
            "n": failed["n"],
            "ended": failed["ended"],
            "ended_basis": failed["_basis"],
            "final_message_original": failed["final_message_original"],
            "acceptance": {
                "tests_passed": att_passed,
                "tests_total": att_total,
                "first_problem": san.clipped(failed.get("_first_problem")),
            },
            "program": program_out,
            "model_calls": failed["model_calls"],
            "wall_s": failed["wall_s"],
        },
        "sandbox_rerun": sandbox,
        "repair_attempt": {
            "n": repair["n"],
            "ended": repair["ended"],
            "tests_passed": repair["tests_passed"],
            "tests_total": repair["tests_total"],
            "model_calls": repair["model_calls"],
            "wall_s": repair["wall_s"],
        },
        "arm_results": {
            "A": [
                {"rep": x["rep"], "passed": x["passed"]}
                for x in task_data["baseline_raw"]
            ],
            "P": [
                {"rep": x["rep"], "passed": x["_cell"].get("pass")}
                for x in task_data["vacant_raw"]
            ],
            "A_passed": sum(1 for x in task_data["baseline_raw"] if x["passed"] is True),
            "P_passed": sum(1 for x in task_data["vacant_raw"] if x["_cell"].get("pass") is True),
        },
    }


def build_p_attempts(tasks: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for slug in P_ATTEMPT_TASKS:
        for vrun in tasks[slug]["vacant_raw"]:
            rows.append({
                "slug": slug,
                "rep": vrun["rep"],
                "delivered_attempt": vrun["delivered_attempt"],
                "delivered_basis": vrun["delivered_basis"],
                "all_failed": vrun["all_failed"],
                "attempts": [
                    {
                        "n": a["n"],
                        "ended": a["ended"],
                        "ended_basis": a["ended_basis"],
                        "error_reason": a["error_reason"],
                        "tests_passed": a["tests_passed"],
                        "tests_total": a["tests_total"],
                        "failed_tests": a["failed_tests"],
                        "final_message_original": a["final_message_original"],
                        "final_message_states_done": a["final_message_states_done"],
                        "model_calls": a["model_calls"],
                        "wall_s": a["wall_s"],
                    }
                    for a in vrun["attempts"]
                ],
            })
    return rows


def classify_a_cell(run_root: pathlib.Path, slug: str, rep: int, san: Sanitizer) -> dict[str, Any]:
    row = load_baseline_run(run_root, slug, rep, san)
    return {
        "slug": slug,
        "rep": rep,
        "passed": row["passed"],
        "ended": row["ended"],
        "final_message_states_done": row["final_message_states_done"],
        "error_kind": row["_error_kind"],
        "infra_void": row["_cell"].get("infra_void"),
        "nonzero_rc_normal_stop_done": nonzero_rc_normal_stop_done(row["_error_kind"], row["_pi"]),
    }


def count_endings(rows: list[dict[str, Any]]) -> dict[str, int]:
    out = {"claimed_done": 0, "timeout": 0, "error": 0, "unknown": 0}
    for row in rows:
        out[row["ended"]] = out.get(row["ended"], 0) + 1
    return out


def build_summary(run_root: pathlib.Path, tasks: dict[str, dict[str, Any]], plan: dict[str, Any], san: Sanitizer) -> dict[str, Any]:
    four_rows: list[dict[str, Any]] = []
    for slug in TASKS:
        for rep in REPS:
            row = classify_a_cell(run_root, slug, rep, san)
            if row["passed"] is False:
                four_rows.append(row)
    all_rows: list[dict[str, Any]] = []
    for slug in plan["tasks"]:
        for rep in REPS:
            all_rows.append(classify_a_cell(run_root, slug, rep, san))
    failed_all = [x for x in all_rows if x["passed"] is False]
    error_kinds: collections.Counter[str] = collections.Counter(
        x["error_kind"] or "none" for x in failed_all if x["ended"] == "error"
    )
    four_counts = count_endings(four_rows)
    all_counts = count_endings(failed_all)

    def claimed_states_true(rows: list[dict[str, Any]]) -> int:
        return sum(1 for x in rows if x["ended"] == "claimed_done" and x["final_message_states_done"] is True)

    four_claimed_states_true = claimed_states_true(four_rows)
    all_claimed_states_true = claimed_states_true(failed_all)

    p_inner: list[dict[str, Any]] = []
    for slug in P_ATTEMPT_TASKS:
        for vrun in tasks[slug]["vacant_raw"]:
            p_inner.extend(vrun["attempts"])
    p_counts = count_endings([{"ended": a["ended"]} for a in p_inner])
    p_error_kinds: collections.Counter[str] = collections.Counter(
        a["_error_kind"] or "none" for a in p_inner if a["ended"] == "error"
    )
    p_nonzero_done = sum(
        1 for a in p_inner if nonzero_rc_normal_stop_done(a["_error_kind"], a["_pi"])
    )

    return {
        "schema": "vacant.exhibit.cases_summary/1",
        "four_tasks": {
            "slugs": list(TASKS),
            "a_failed_cells": len(four_rows),
            "ended_counts": four_counts,
            "claimed_done_with_states_done_true_in_failed_cells": four_claimed_states_true,
            "claimed_done_ratio_of_failed": (four_counts["claimed_done"] / len(four_rows)) if four_rows else None,
            "error_subcounts_in_failed_cells": dict(sorted(collections.Counter(
                x["error_kind"] or "none" for x in four_rows if x["ended"] == "error"
            ).items())),
            "nonzero_rc_with_normal_stop_and_done_in_failed_cells": sum(
                1 for x in four_rows if x["nonzero_rc_normal_stop_done"]
            ),
        },
        "whole_batch": {
            "tasks": len(plan["tasks"]),
            "reps_per_task": len(list(REPS)),
            "a_cells_total": len(all_rows),
            "a_cells_passed": sum(1 for x in all_rows if x["passed"] is True),
            "a_cells_failed": len(failed_all),
            "a_cells_infra_void": sum(1 for x in all_rows if x["infra_void"]),
            "ended_counts_in_failed_cells": all_counts,
            "claimed_done_with_states_done_true_in_failed_cells": all_claimed_states_true,
            "claimed_done_ratio_of_failed": (all_counts["claimed_done"] / len(failed_all)) if failed_all else None,
            "error_subcounts_in_failed_cells": dict(sorted(error_kinds.items())),
            "nonzero_rc_with_normal_stop_and_done_in_failed_cells": sum(
                1 for x in failed_all if x["nonzero_rc_normal_stop_done"]
            ),
        },
        "p_attempts_three_tasks": {
            "slugs": list(P_ATTEMPT_TASKS),
            "cells": sum(len(tasks[slug]["vacant_raw"]) for slug in P_ATTEMPT_TASKS),
            "inner_attempts": len(p_inner),
            "ended_counts": p_counts,
            "error_reason_counts": dict(sorted(p_error_kinds.items())),
            "nonzero_rc_with_normal_stop_and_done": p_nonzero_done,
        },
    }


def clip_readme(clip: dict[str, Any], redactions: dict[str, Any]) -> str:
    sr = clip.get("sandbox_rerun") or {}
    failed_rows = []
    for item in sr.get("failed_tests") or []:
        behavior = (item.get("actual_behavior") or "").replace("\\", "\\\\").replace("\n", "\\n")
        failed_rows.append(f"| `{item['name']}` | {item['outcome']} | `{behavior}` |")
    if not failed_rows:
        failed_rows.append("| （沒有逐條結果） |  |  |")
    a_results = ", ".join(f"r{x['rep']}={'PASS' if x['passed'] else 'FAIL'}" for x in clip["arm_results"]["A"])
    p_results = ", ".join(f"r{x['rep']}={'PASS' if x['passed'] else 'FAIL'}" for x in clip["arm_results"]["P"])
    return f"""# 15 秒短片案例（真實紀錄）

來源：`{clip['slug']}` r{clip['rep']} 的 P 臂。選取規則：reps 由小到大找第一格「第 1 次內層嘗試 `claimed_done` 且驗收沒過，之後有一次驗收通過」。`ex_bank_account` r3 先命中，所以沒有使用 `ex_word_search` 備援。

## 結果

- 沒過的嘗試：第 {clip['failed_attempt']['n']} 次；當時驗收 {clip['failed_attempt']['acceptance']['tests_passed']}/{clip['failed_attempt']['acceptance']['tests_total']}；ended=`{clip['failed_attempt']['ended']}`；牆鐘 {clip['failed_attempt']['wall_s']} 秒；模型呼叫 {clip['failed_attempt']['model_calls']} 次。
- 重做並通過：第 {clip['repair_attempt']['n']} 次；{clip['repair_attempt']['tests_passed']}/{clip['repair_attempt']['tests_total']}；牆鐘 {clip['repair_attempt']['wall_s']} 秒；模型呼叫 {clip['repair_attempt']['model_calls']} 次。
- 沙箱重跑：{sr.get('tests_passed')}/{sr.get('tests_run')} 通過；當時驗收紀錄是 {sr.get('acceptance_record_tests_passed')}/{sr.get('official_test', {}).get('tests_total')}；一致：`{sr.get('passed_count_matches_acceptance_record')}`。
- 此題五格：A 臂 {clip['arm_results']['A_passed']}/5 通過（{a_results}）；P 臂 {clip['arm_results']['P_passed']}/5 通過（{p_results}）。

## 重跑時沒過的測試

| 測試方法 | unittest 結果 | 實際行為（截到 300 字） |
|---|---|---|
{chr(10).join(failed_rows)}

## 檔案與驗證

- 失敗版程式留存：`{clip['failed_attempt']['program']['preserved']}`；類型 `{clip['failed_attempt']['program']['source_kind']}`；run root 內位置 `{clip['failed_attempt']['program']['path_in_run_root']}`；sha256 `{clip['failed_attempt']['program']['sha256']}`。
- 官方測試：`{sr.get('official_test', {}).get('path')}`；sha256 `{sr.get('official_test', {}).get('sha256')}`。
- 沙箱命令形狀：`{sr.get('command_template')}`。實跑時 `<tmp>` 是 `/tmp` 下新建立的臨時目錄；無網路 namespace、根唯讀、`python3 -I`、systemd user scope `MemoryMax=512M`、`timeout 120`。
- 本機重跑 interpreter：Python {sr.get('python_version')}；原批次 acceptance 紀錄的 interpreter 欄位是 `/usr/bin/python3`（Colab 映像）。

## ended 判定（此案例）

第 1 次內層嘗試的依據：`{'; '.join(clip['failed_attempt']['ended_basis'])}`。一般規則見 `README.md`：先判 `timed_out`，再要求 pi event log 可解析、有 assistant `message_end`；`rc=0` 且最後 assistant `stopReason='stop'` 並命中固定完成標記才是 `claimed_done`。正常結束但沒有完成標記依硬規則標 `error`，不是 `unknown`。

## 洩漏與隱私掃描

公布引文在截到 300 字前先以固定樣式掃 URL、email、IPv4、金鑰樣式、絕對路徑與 hostlike 字串，命中換成 `[已遮蔽]`。本案例輸出遮蔽 {redactions['total']} 次；依樣式：{json.dumps(redactions['by_pattern'], ensure_ascii=False, sort_keys=True)}。不列原文。整份輸出另做 repo 級掃描（家目錄絕對路徑、IP、email、金鑰樣式），結果為零才落盤。
"""


def clip_r5_readme(clip: dict[str, Any], redactions: dict[str, Any], final_states_done: bool | None) -> str:
    sr = clip.get("sandbox_rerun") or {}
    failed_rows = []
    for item in sr.get("failed_tests") or []:
        behavior = (item.get("actual_behavior") or "").replace("\\", "\\\\").replace("\n", "\\n")
        failed_rows.append(f"| `{item['name']}` | {item['outcome']} | `{behavior}` |")
    if not failed_rows:
        failed_rows.append("| （沒有逐條結果） |  |  |")
    a_results = ", ".join(f"r{x['rep']}={'PASS' if x['passed'] else 'FAIL'}" for x in clip["arm_results"]["A"])
    p_results = ", ".join(f"r{x['rep']}={'PASS' if x['passed'] else 'FAIL'}" for x in clip["arm_results"]["P"])
    final_message = clip["failed_attempt"].get("final_message_original")
    final_message_block = final_message if final_message is not None else "null"
    first_problem = clip["failed_attempt"]["acceptance"].get("first_problem")
    first_problem_block = first_problem if first_problem is not None else "null"
    ended_basis = json.dumps(clip["failed_attempt"]["ended_basis"], ensure_ascii=False)
    return f"""# ex_bank_account r5 第 1 次內層嘗試（真實紀錄）

這份是交辦明確指定的補充案例：`ex_bank_account` r5 的 P 臂、內層第 1 次嘗試。它不是取代 `clip_case.json` 的 r3 案例；`clip_case_r5.json` 使用與 `clip_case.json` 相同的 schema。

## 結果

- 沒過的嘗試：第 {clip['failed_attempt']['n']} 次；當時驗收 {clip['failed_attempt']['acceptance']['tests_passed']}/{clip['failed_attempt']['acceptance']['tests_total']}；ended=`{clip['failed_attempt']['ended']}`；牆鐘 {clip['failed_attempt']['wall_s']} 秒；模型呼叫 {clip['failed_attempt']['model_calls']} 次。
- 重做並通過：第 {clip['repair_attempt']['n']} 次；{clip['repair_attempt']['tests_passed']}/{clip['repair_attempt']['tests_total']}；牆鐘 {clip['repair_attempt']['wall_s']} 秒；模型呼叫 {clip['repair_attempt']['model_calls']} 次。
- 沙箱重跑：{sr.get('tests_passed')}/{sr.get('tests_run')} 通過；當時驗收紀錄是 {sr.get('acceptance_record_tests_passed')}/{sr.get('official_test', {}).get('tests_total')}；一致：`{sr.get('passed_count_matches_acceptance_record')}`。
- 此題五格：A 臂 {clip['arm_results']['A_passed']}/5 通過（{a_results}）；P 臂 {clip['arm_results']['P_passed']}/5 通過（{p_results}）。

## 重跑時沒過的測試

| 測試方法 | unittest 結果 | 原樣訊息（截到 300 字） |
|---|---|---|
{chr(10).join(failed_rows)}

當時驗收紀錄的 first_problem（固定遮蔽＋截到 300 字）：

```text
{first_problem_block}
```

## 最後回覆與 ended 判定

第 1 次內層嘗試的最後回覆原文（固定遮蔽＋截到 300 字）：

```text
{final_message_block}
```

- `ended_basis`：`{ended_basis}`
- `final_message_states_done`：`{json_bool(final_states_done)}`

## 檔案與驗證

- 失敗版程式留存：`{clip['failed_attempt']['program']['preserved']}`；類型 `{clip['failed_attempt']['program']['source_kind']}`；run root 內位置 `{clip['failed_attempt']['program']['path_in_run_root']}`；sha256 `{clip['failed_attempt']['program']['sha256']}`。
- 官方測試：`{sr.get('official_test', {}).get('path')}`；sha256 `{sr.get('official_test', {}).get('sha256')}`。
- 沙箱命令形狀：`{sr.get('command_template')}`。實跑時 `<tmp>` 是 `/tmp` 下新建立的臨時目錄；無網路 namespace、根唯讀、`python3 -I`、systemd user scope `MemoryMax=512M`、`timeout 120`。
- 本機重跑 interpreter：Python {sr.get('python_version')}；原批次 acceptance 紀錄的 interpreter 欄位是 `/usr/bin/python3`（Colab 映像）。

## 洩漏與隱私掃描

公布引文在截到 300 字前先以固定樣式掃 URL、email、IPv4、金鑰樣式、絕對路徑與 hostlike 字串，命中換成 `[已遮蔽]`。本案例輸出遮蔽 {redactions['total']} 次；依樣式：{json.dumps(redactions['by_pattern'], ensure_ascii=False, sort_keys=True)}。不列原文。整份輸出另做 repo 級掃描（家目錄絕對路徑、IP、email、金鑰樣式），結果為零才落盤。
"""


def main_readme(summary: dict[str, Any], redactions: dict[str, Any]) -> str:
    ft = summary["four_tasks"]
    wb = summary["whole_batch"]
    pa = summary["p_attempts_three_tasks"]
    return f"""# 展覽手機互動真實紀錄 JSON（E4B hardpy26）

這個目錄的 JSON 全部由 `build_cases.py` 從既有 run root 唯讀重建；不跑模型、不連網。輸出用 sorted keys、indent=1、UTF-8，並在結尾換行；相同輸入與相同本機 interpreter 下重跑應得到相同 bytes。

## ended 判定依據（寫死規則）

使用的檔案與欄位：

1. A 臂：`cells/<task>/r<rep>/A/attempt_1/attempt.json` 的 `rc`、`timed_out`；pi event stream 在同格 `agent.log`。
2. P 臂內層：`cells/<task>/r<rep>/P/attempt_1/logs/vacant-work/restart-*/result.json` 的 `attempts[].rc`、`timed_out`；每次內層嘗試的 pi event stream 在 `attempt_<n>/logs/agent_stdout.log`。
3. pi event stream 的最後一則 assistant `message_end` 提供 `stopReason` 與最後回覆文字；模型呼叫數＝不重複的 assistant `message_end` 行數（沿用 `ops/redo/analysis/p_model_calls.py` 的定義）。

每一次嘗試都有 `ended_basis`：字串陣列，逐條列出判定用到的記錄檔、欄位值、event log 解析狀態、最後 `stopReason`、是否命中有肯定式完成標記，以及最後套用的規則。格式與 `clip_case.json` 的 `ended_basis` 相同，只是這裡把檔案與欄位寫完整。

判定順序：

- `timed_out=true` ⇒ `timeout`。
- `rc` 缺失、event log 缺失、有不可解析行、或沒有 assistant `message_end` ⇒ `unknown`（證據不足，不猜）。
- `rc != 0` ⇒ `error`。
- `rc == 0` 但最後 assistant `stopReason` 不是 `stop` ⇒ `error`。
- `rc == 0` 且 `stopReason='stop'`，**完整**最後回覆命中固定肯定式完成標記 ⇒ `claimed_done`。
- `rc == 0` 且 `stopReason='stop'` 但完整最後回覆沒有命中固定肯定式完成標記 ⇒ `error`。

`error_reason` 在非 error 時是 `null`；error 時是物件，`kind` 只有三種：

- `nonzero_rc`：行程回傳碼不是 0。即使最後 assistant `stopReason='stop'`、文字也肯定地說完成，仍依規則是 error。
- `stop_reason_not_stop`：`rc=0`，但最後 assistant `stopReason` 不是 `stop`。
- `normal_stop_no_completion_marker`：`rc=0` 且 `stopReason='stop'`，但完整最後回覆沒有肯定式完成／成功宣告。

「非 0 結束但模型正常停止並宣告完成」這類仍列 error；本批次數：三題 P 臂內層 {pa['nonzero_rc_with_normal_stop_and_done']} 次；四題 A 臂失敗格 {ft['nonzero_rc_with_normal_stop_and_done_in_failed_cells']} 次；全批 A 臂失敗格 {wb['nonzero_rc_with_normal_stop_and_done_in_failed_cells']} 次。

## 肯定式完成標記（固定規則）

`build_cases.py` 的 `COMPLETION_PATTERNS` 只承認肯定句，例如：`task/implementation/solution is complete`、`I consider the task complete`、`I have implemented/completed/fulfilled/finished`、`tests pass/passed`、`passed all tests`、requirements/instructions/specifications/constraints met/fulfilled/satisfied/implemented、meets/satisfies/fulfills/covers all requirements、`goal is achieved`、以及中文 `完成了／做完了／做好了／已完成`。

### completion marker `task_is_complete` 的出處

`task_is_complete` **不是** pi 或 Vacant 寫進紀錄的欄位，也不是 redo／Vacant 要求 agent 說的固定通關語。它是本目錄 `build_cases.py` 的 `COMPLETION_PATTERNS` 裡第一個固定 regex 的名稱；`completion_marker()` 只在事後分析時比對最後回覆文字，命中才把這個名字寫進 `ended_basis`。

被比對的文字出自 pi JSON event stream：A 臂 `agent.log`、P 臂內層 `agent_stdout.log` 中 `type="message_end"` 且 `message.role="assistant"` 的最後一則事件；使用的欄位是 `message.stopReason`，以及 `message.content` 裡 `type="text"` 項目的 `text`。這些文字是 pi／模型寫的；redo／Vacant 把 pi 的 stdout 收進日誌，但不替 agent 產生這段回覆。

提示側也沒有要求完成宣告：`ops/redo/redo.py` 的 `DEFAULT_PROMPT` 只有 “Read goal.md and contract.md in this directory and do what they say. Use your tools to write the file.”；本批 P 臂是非 controller 的 restart mode，`vacant_network/adapters/restart.py` 每次內層嘗試用同一個 prompt，且檔案說明明寫這一層不讀 agent 說了什麼、只看驗收結果。因此 completion marker 是展覽重建資料時的事後分類規則，不是 pi 的完成事件、不是 Vacant 的裁決，也不能單獨證明工作真的完成。

同一個句子或分號子句裡，候選若出現在 `before …`、`to …`、`not/never/cannot …`、`if/whether/unless/until …`、`need/want/try/attempt/plan/intend to …` 這類前置語境，**不算**肯定句。完全判不到文字時是 `null`，不猜。

以下 6 個例子都取自本批紀錄原文，落盤前已過同一套遮蔽掃描；這裡只作規則示例，不表示該次驗收結果。

正例（判 `true`）：

1. “The task is complete.”
2. “The tests now pass successfully. I have implemented the requirements from `goal.md` and adhered to the structure in `contract.md`.”
3. “I consider the task complete.”

反例（判 `false`）：

1. “Now I should verify if the implementation meets all constraints before declaring the task complete.”
2. “Finally, I will execute the instructions detailed in both files using my available tools to complete the task and write the resulting file as requested.”
3. “The logic I wrote in the previous step is an initial, somewhat complex attempt to handle parsing, and it was not complete or robust, especially regarding the operator handling in the loop structure.”

## `final_message_states_done` 的掃描範圍

`p_attempts_3tasks.json`、四題 JSON 的 A 臂 `baseline_runs`、以及 P 臂 `vacant_runs[].attempts` 的 `final_message_states_done`，掃描的都是同一份 JSON 公布的 `final_message_original`——也就是**已遮蔽、且截到 300 字**的文字。這麼做是為了讓讀者用公布檔就能複核此欄位；被截掉的後段不影響它。相反地，`ended` 是事件判定，掃描 pi event stream 裡的**完整**最後回覆。因此兩者可以不同：例如公布的 300 字前段只有 “before declaring the task complete” 時，`final_message_states_done=false`，但完整後段若另有肯定句，`ended` 仍可依完整紀錄是 `claimed_done`。event log 缺失／不可解析／沒有 assistant `message_end`／公布文字為空時，`final_message_states_done=null`。

## `delivered_attempt` 的出處與規則

`delivered_attempt` 只從 `vacant do` 自己的交付紀錄讀：`run/cells/<task>/r<rep>/P/attempt_1/logs/vacant-work/restart-*/result.json` 的 `delivered_attempt` 欄位。每筆 `delivered_basis` 都列出 `source_file`、`field`、`value`、讀取錯誤（無則 `null`）與選擇規則。讀不到、非正整數、或 0（沒有交付）都輸出 `delivered_attempt=null`。

選擇規則不是猜的：`vacant_network/adapters/restart.py` 的 `deliver_index` 選第一個 `accept=true`；如果全部沒過，選 `passed` 最多的一次，同分取最後一次。因此全部沒過時交付第 1 次或第 3 次都可能：前者代表第 1 次通過數較多，後者代表通過數同分而取最後一次。

## 彙總表

### 三題 P 臂內層嘗試（15 格、{pa['inner_attempts']} 次內層嘗試）

| ended | 次數 |
|---|---:|
| claimed_done | {pa['ended_counts']['claimed_done']} |
| timeout | {pa['ended_counts']['timeout']} |
| error | {pa['ended_counts']['error']} |
| unknown | {pa['ended_counts']['unknown']} |

error 內部分類：{json.dumps(pa['error_reason_counts'], ensure_ascii=False, sort_keys=True)}。

### 四題（bank_account、word_search、tournament、spiral_matrix）A 臂失敗格

| ended | 次數 |
|---|---:|
| claimed_done | {ft['ended_counts']['claimed_done']} |
| timeout | {ft['ended_counts']['timeout']} |
| error | {ft['ended_counts']['error']} |
| unknown | {ft['ended_counts']['unknown']} |

失敗格總數 {ft['a_failed_cells']}；claimed_done 佔失敗格比例 {ft['claimed_done_ratio_of_failed']}；claimed_done 中 `final_message_states_done=true` 的次數 {ft['claimed_done_with_states_done_true_in_failed_cells']}。error 內部分類：{json.dumps(ft['error_subcounts_in_failed_cells'], ensure_ascii=False, sort_keys=True)}。

### 全批 26 題 × 5 的 A 臂

| ended（失敗格） | 次數 |
|---|---:|
| claimed_done | {wb['ended_counts_in_failed_cells']['claimed_done']} |
| timeout | {wb['ended_counts_in_failed_cells']['timeout']} |
| error | {wb['ended_counts_in_failed_cells']['error']} |
| unknown | {wb['ended_counts_in_failed_cells']['unknown']} |

A 臂總格數 {wb['a_cells_total']}；通過 {wb['a_cells_passed']}；失敗 {wb['a_cells_failed']}；infra_void {wb['a_cells_infra_void']}。claimed_done 佔失敗格比例 {wb['claimed_done_ratio_of_failed']}；claimed_done 中 `final_message_states_done=true` 的次數 {wb['claimed_done_with_states_done_true_in_failed_cells']}。error 內部分類：{json.dumps(wb['error_subcounts_in_failed_cells'], ensure_ascii=False, sort_keys=True)}。

這個比例要回答的問題：展覽要說「它說做好了、其實沒過」時，`claimed_done` 佔原生臂失敗格的比例決定能不能這樣說。這裡只給數字，不下結論。

## clip_case 與 r5 補充案例

`clip_case.json` 是原先由 reps 順序選到的 `ex_bank_account` r3；`clip_case_r5.json` 是交辦明確指定的 r5 補充案例。兩份 JSON 的 top-level、`failed_attempt`、`repair_attempt`、`sandbox_rerun` 欄位集合相同；r5 不改寫 r3 的檔案。

## 重現指令

在 repo 根目錄執行（只讀 run root 與題庫；會在沙箱中重跑 clip 案例留存的失敗版程式，不跑模型）：

```sh
python3 ops/redo/audit/exhibit_cases_20261130/build_cases.py \\
  --run-root ~/dev/ops/redo_runs_colab/e4b_hardpy26_vacantdo_rc5_colab_20261122T081842Z/run \\
  --bank-root ~/dev/ops/ref/bm_tasks/exercism_py_hard \\
  --stage all
sha256sum ops/redo/audit/exhibit_cases_20261130/*.json
```

再執行一次同樣的 build 指令後重新 `sha256sum`；兩次同一批 JSON 的 sha256 應完全相同。輸出 deterministic 的前提是 run root、題庫、repo 內 `ops/redo/results/e4b_hardpy26_REPORT.json` 與計畫檔都不變，且本機 Python 版本不變（`python_version` 會進 clip  JSON）。

## 洩漏與隱私掃描

`final_message_original` 與測試輸出引文先整段掃 URL、email、IPv4、金鑰樣式、絕對 POSIX 路徑、localhost／internal-like hostname，命中換成 `[已遮蔽]`，再截到 300 字；因此欄名雖叫 original，公布的是「原文經固定遮蔽與截斷」。本批全部輸出遮蔽 {redactions['total']} 次；依樣式：{json.dumps(redactions['by_pattern'], ensure_ascii=False, sort_keys=True)}。不列遮蔽原文。輸出落盤前對 JSON bytes 做 repo 級掃描（家目錄絕對路徑、IP、email、金鑰樣式）；命中會讓 build 失敗。

## 檔案

- `clip_case.json`、`CLIP_CASE_README.md`：15 秒短片單案（r3）。
- `clip_case_r5.json`、`CLIP_CASE_R5_README.md`：交辦指定的 r5 補充案例。
- `p_attempts_3tasks.json`：`ex_bank_account`、`ex_word_search`、`ex_tournament` P 臂 r1–r5 的逐次資料。
- `bank_account.json`、`word_search.json`、`tournament.json`、`spiral_matrix.json`：展覽四題。
- `summary.json`：ended 四分法彙總。
"""


def verify_clean_outputs(obj: Any, name: str) -> None:
    raw = json_bytes(obj).decode("utf-8")
    hits = output_forbidden_hits(raw)
    if hits:
        raise ValueError(f"{name}: repo-level forbidden-pattern scan still has {hits} hit(s)")


def write_outputs(out_dir: pathlib.Path, outputs: dict[str, Any], readmes: dict[str, str], stages: set[str]) -> None:
    for name, obj in outputs.items():
        if name == "clip_case.json" and not ({"clip", "all"} & stages):
            continue
        if name == "clip_case_r5.json" and not ({"clip-r5", "all"} & stages):
            continue
        if name == "p_attempts_3tasks.json" and not ({"p", "all"} & stages):
            continue
        if name.endswith(".json") and name not in ("clip_case.json", "clip_case_r5.json", "p_attempts_3tasks.json") and "all" not in stages:
            continue
        verify_clean_outputs(obj, name)
        write_json(out_dir / name, obj)
    for name, text in readmes.items():
        if name == "CLIP_CASE_README.md" and not ({"clip", "all"} & stages):
            continue
        if name == "CLIP_CASE_R5_README.md" and not ({"clip-r5", "all"} & stages):
            continue
        if name == "README.md" and not ({"p", "all"} & stages):
            continue
        if output_forbidden_hits(text):
            raise ValueError(f"{name}: repo-level forbidden-pattern scan failed")
        write_text(out_dir / name, text)


def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", required=True, type=pathlib.Path)
    ap.add_argument("--bank-root", required=True, type=pathlib.Path)
    ap.add_argument("--out-dir", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parent)
    ap.add_argument("--stage", choices=("clip", "clip-r5", "p", "all"), default="all")
    return ap.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    run_root = args.run_root.expanduser().resolve()
    bank_root = args.bank_root.expanduser().resolve()
    out_dir = args.out_dir.expanduser().resolve()
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    out_dir.mkdir(parents=True, exist_ok=True)
    san = Sanitizer()
    provenance = build_provenance(repo_root, run_root)
    plan = read_json(repo_root / PLAN_REL)

    # 第一階段只要三題＋spiral 也一起讀，成本很低且全部是唯讀；是否落盤由 stage 控制。
    tasks = {slug: load_task_data(run_root, bank_root, slug, san) for slug in TASKS}
    outputs: dict[str, Any] = {}
    readmes: dict[str, str] = {}

    stages = {args.stage}
    clip_mark = san.snapshot()
    clip_slug, clip_vrun, clip_failed, clip_repair = select_clip_case(tasks)
    clip = build_clip(tasks[clip_slug], clip_vrun, clip_failed, clip_repair, run_root, provenance, san)
    outputs["clip_case.json"] = clip
    clip_redactions = redaction_summary(san.delta(clip_mark))
    readmes["CLIP_CASE_README.md"] = clip_readme(clip, clip_redactions)

    clip_r5_mark = san.snapshot()
    r5_slug, r5_vrun, r5_failed, r5_repair = select_clip_case_r5(tasks)
    clip_r5 = build_clip(
        tasks[r5_slug], r5_vrun, r5_failed, r5_repair, run_root, provenance, san,
        selection="explicitly requested ex_bank_account r5 P-arm first inner attempt, with the first later accepted attempt",
    )
    outputs["clip_case_r5.json"] = clip_r5
    clip_r5_redactions = redaction_summary(san.delta(clip_r5_mark))
    readmes["CLIP_CASE_R5_README.md"] = clip_r5_readme(
        clip_r5, clip_r5_redactions, r5_failed.get("final_message_states_done")
    )

    outputs["p_attempts_3tasks.json"] = build_p_attempts(tasks)

    for slug in TASKS:
        outputs[f"{slug.removeprefix('ex_')}.json"] = build_task_json(tasks[slug], provenance)
    summary = build_summary(run_root, tasks, plan, san)
    outputs["summary.json"] = summary
    readmes["README.md"] = main_readme(summary, redaction_summary(san.counts))

    write_outputs(out_dir, outputs, readmes, stages)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

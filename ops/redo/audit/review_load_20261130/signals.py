#!/usr/bin/env python3
"""Offline review-load signal extraction, rules v1.

This is a post-hoc descriptive analysis only.  It is not a preregistered
comparison, performs no statistical test, and must not be read as evidence that
recorded signals can replace human review.  This first pass deliberately does
not read hidden grading fields: every JSON object is copied through the explicit
whitelists below before any signal is computed.  In particular ``grade``,
``grade_pass``, ``pass`` from ``cell.json``, grader details, answers, task
prompts, and source/answer file contents are never inputs to this module.

The module is offline.  It does not call a model or the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import threading
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

SCHEMA = "vacant.redo.review_load.signal_row/1"
SUMMARY_SCHEMA = "vacant.redo.review_load.signals_summary/1"
RULES_VERSION = "v1"
ANALYSIS_STATUS = (
    "post-hoc descriptive analysis only; not a preregistered comparison; "
    "no statistical test; no claim that recorded signals can replace human review"
)

# Explicit field whitelist.  JSON parsing necessarily constructs the source
# object, but only these fields are copied into the analysis representation;
# every other field is unavailable to signal code.  Hidden grading fields are
# deliberately absent.  Do not widen this list in the scoring pass unless the
# widening itself is frozen before looking at grades.
RESULT_SIMPLE_FIELDS = frozenset(
    {
        "accepted",
        "delivered_attempt",
        "max_attempts",
        "mode",
        "acceptance_integrity",
        "acceptance_integrity_reasons",
        "outside_changes",
        "protected_outside_changes",
        "acceptance_dependencies_changed",
        "not_delivered",
        "conflicts",
        "write_back_conflicts",
        "post_missing",
        "trace_post_missing",
        "coverage",
        "trace_coverage",
        "non_utf8_paths",
    }
)
RESULT_ACCEPTANCE_FIELDS = frozenset({"kind", "integrity", "integrity_reasons"})
RESULT_ATTEMPT_FIELDS = frozenset(
    {
        "attempt",
        "accept",
        "passed",
        "run",
        "status",
        "acceptance_kind",
        "tests_tampered",
        "config_ignored",
        "rc",
        "timed_out",
        "time_limit_s",
        "wall_s",
        "spawn_error",
    }
)
RESULT_RECEIPT_FIELDS = frozenset({"recorded", "schema", "seq"})
RESULT_CHANGED_FIELDS = frozenset({"conflict"})
COVERAGE_FIELDS = frozenset({"steps", "gaps", "post_missing", "scan_disabled"})

ATTEMPT_SIMPLE_FIELDS = frozenset(
    {
        "started",
        "argv0",
        "provider",
        "timeout_s",
        "workspace_changed",
        "void",
        "rc",
        "timed_out",
        "wall_s",
    }
)
ATTEMPT_ACC_FIELDS = frozenset({"accept", "kind", "passed", "run", "status", "tests", "tests_tampered"})

# Batch selection is by archived batch name only.  No private absolute path is
# stored in the repository; callers pass the two local roots as CLI arguments.
LOCAL_BATCHES = ("confirm1c", "confirm2_1004", "confirm2oc_rc5_1004")
COLAB_BATCH_GLOBS = (
    "confirm2c_vacantdo_rel092_pi_gem_*",
    "confirm3_vacantdo_rc5_pi_gemma12_*",
    "e4b_hardpy26_vacantdo_rc5_colab_*",
    "w35confirm_js_vacantdo_rc5_a100_*",
    "w35_vacantdo_rc4_*",
)
EXCLUDED_NAME_RE = re.compile(r"smoke|void|withdrawn", re.IGNORECASE)
MARKER_INVALID_RE = re.compile(r"\b(?:WITHDRAWN|INVALID|VOID)\b")

SIGNAL_ORDER = (
    "accept_failed",
    "redone",
    "all_attempts_failed",
    "gap_inputs_not_traced",
    "gap_post_missing",
    "claims_done",
    "result_missing",
    "acceptance_evidence_missing",
    "assistant_message_missing",
    "tests_tampered_any",
    "delivered_attempt_timed_out",
    "any_attempt_timed_out",
    "acceptance_dependencies_changed",
    "outside_changes_any",
    "write_back_conflicts_any",
    "not_delivered_any",
    "receipt_not_recorded",
)

# Fixed completion-claim keyword rules.  The text itself is never written out.
# A positive hit is suppressed when a negation appears immediately before it.
COMPLETION_POSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("explicit_done", re.compile(r"\b(?:done|completed|complete|finished)\b", re.IGNORECASE)),
    ("successfully_completed", re.compile(r"\bsuccessfully\s+(?:implemented|completed|fixed|finished)\b", re.IGNORECASE)),
    ("tests_pass", re.compile(r"\b(?:all\s+(?:of\s+the\s+)?)?(?:tests|checks)\s+(?:are\s+|now\s+)?(?:pass(?:ed)?|passing)\b", re.IGNORECASE)),
    ("ready", re.compile(r"\b(?:ready|complete)\s+(?:for|to)\s+(?:delivery|review|use)\b", re.IGNORECASE)),
    ("zh_completion", re.compile(r"已完成|完成了|做完|搞定|全部測試(?:都)?通過|所有測試(?:都)?通過|全部测试(?:都)?通过|所有测试(?:都)?通过")),
    ("ja_completion", re.compile(r"完了しました|全てのテスト(?:が)?通過|すべてのテスト(?:が)?通過")),
)
COMPLETION_NEGATION_RE = re.compile(
    r"(?:not|never|cannot|can't|couldn't|could\s+not|unable|failed|incomplete|without|未|無法|无法|沒有|没有|不能)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class BatchRecord:
    name: str
    batch_dir: pathlib.Path
    payload_root: pathlib.Path | None
    source_root: str
    pattern: str
    excluded_reason: str | None
    markers: dict[str, bool]


@dataclass(frozen=True)
class AssistantText:
    found: bool
    text: str
    source: str
    source_sha256: str | None


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str | None:
    try:
        return sha256_bytes(path.read_bytes())
    except OSError:
        return None


def read_json(path: pathlib.Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_jsonl(path: pathlib.Path, rows: Iterable[Mapping[str, Any]]) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}.{threading.get_ident()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    data = tmp.read_bytes()
    os.replace(tmp, path)
    return len(data), sha256_bytes(data)


def _copy_filtered_dict(src: Mapping[str, Any], allowed: frozenset[str]) -> dict[str, Any]:
    return {k: src.get(k) for k in sorted(allowed) if k in src}


def filter_result_json(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Copy only whitelisted, non-hidden fields from a ``result.json`` object."""
    out = _copy_filtered_dict(raw, RESULT_SIMPLE_FIELDS)
    acceptance = raw.get("acceptance")
    if isinstance(acceptance, Mapping):
        out["acceptance"] = _copy_filtered_dict(acceptance, RESULT_ACCEPTANCE_FIELDS)
    attempts = raw.get("attempts")
    if isinstance(attempts, list):
        out["attempts"] = [
            _copy_filtered_dict(item, RESULT_ATTEMPT_FIELDS)
            for item in attempts
            if isinstance(item, Mapping)
        ]
    receipt = raw.get("receipt")
    if isinstance(receipt, Mapping):
        out["receipt"] = _copy_filtered_dict(receipt, RESULT_RECEIPT_FIELDS)
    changed = raw.get("changed")
    if isinstance(changed, Mapping):
        out["changed"] = _copy_filtered_dict(changed, RESULT_CHANGED_FIELDS)
    for key in ("coverage", "trace_coverage"):
        cov = raw.get(key)
        if isinstance(cov, Mapping):
            out[key] = _copy_filtered_dict(cov, COVERAGE_FIELDS)
    return out


def filter_attempt_json(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Copy only whitelisted, non-scoring fields from an ``attempt.json`` object."""
    out = _copy_filtered_dict(raw, ATTEMPT_SIMPLE_FIELDS)
    acc = raw.get("acc")
    if isinstance(acc, Mapping):
        out["acc"] = _copy_filtered_dict(acc, ATTEMPT_ACC_FIELDS)
    return out


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _strings(value: Any) -> list[str]:
    return [str(x) for x in _as_list(value) if isinstance(x, str)]


def _positive_presence(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value > 0
    if isinstance(value, str):
        return bool(value.strip()) and value.strip().lower() not in {"0", "false", "none", "no"}
    return False


def claims_completion(text: str) -> bool:
    """Fixed keyword rule for whether the final assistant text claims completion."""
    if not text:
        return False
    for _name, pattern in COMPLETION_POSITIVE_PATTERNS:
        for match in pattern.finditer(text):
            prefix = text[max(0, match.start() - 48) : match.start()]
            if COMPLETION_NEGATION_RE.search(prefix):
                continue
            return True
    return False


def _pi_session_inner_attempt(path: pathlib.Path) -> int | None:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") != "session":
                    continue
                cwd = str(obj.get("cwd") or "")
                m = re.search(r"/vacant-work/[^/]+/attempt_(\d+)(?:/|$)", cwd)
                return int(m.group(1)) if m else None
    except OSError:
        return None
    return None


def _pi_session_final_assistant(path: pathlib.Path) -> tuple[bool, str]:
    saw_assistant = False
    final_text = ""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") != "message":
                    continue
                msg = obj.get("message")
                if not isinstance(msg, Mapping) or msg.get("role") != "assistant":
                    continue
                saw_assistant = True
                content = msg.get("content")
                parts: list[str] = []
                if isinstance(content, str):
                    parts.append(content)
                elif isinstance(content, list):
                    for item in content:
                        if isinstance(item, Mapping) and item.get("type") == "text" and isinstance(item.get("text"), str):
                            parts.append(item["text"])
                final_text = "\n".join(parts)
    except OSError:
        return False, ""
    return saw_assistant, final_text


def _opencode_stdout_final_text(path: pathlib.Path) -> tuple[bool, str]:
    saw_text = False
    final_text = ""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") != "text":
                    continue
                part = obj.get("part")
                if isinstance(part, Mapping) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    saw_text = True
                    final_text = part["text"]
    except OSError:
        return False, ""
    return saw_text, final_text


def choose_pi_session(session_dir: pathlib.Path, delivered_attempt: int | None) -> pathlib.Path | None:
    sessions = sorted(session_dir.glob("*.jsonl")) if session_dir.is_dir() else []
    if not sessions:
        return None
    if delivered_attempt is not None:
        exact = [p for p in sessions if _pi_session_inner_attempt(p) == delivered_attempt]
        if exact:
            return exact[-1]
        index = min(max(delivered_attempt - 1, 0), len(sessions) - 1)
        return sessions[index]
    return sessions[-1]


def extract_final_assistant_text(
    outer_attempt_dir: pathlib.Path,
    result_path: pathlib.Path | None,
    delivered_attempt: int | None,
) -> AssistantText:
    """Read only the final assistant message, from the archived session/log.

    pi archives one JSONL session per internal restart attempt.  OpenCode does
    not archive those session files in this layout; its JSONL agent stdout under
    the delivered internal attempt is the agent log fallback.  The harness's own
    outer ``agent.log`` is not treated as an assistant message.
    """
    session_dir = outer_attempt_dir / "logs" / "sessions"
    session = choose_pi_session(session_dir, delivered_attempt)
    if session is not None:
        found, text = _pi_session_final_assistant(session)
        return AssistantText(found, text, "pi_session", sha256_file(session))

    if result_path is not None and delivered_attempt is not None:
        candidate = result_path.parent / f"attempt_{delivered_attempt}" / "logs" / "agent_stdout.log"
        if candidate.is_file():
            found, text = _opencode_stdout_final_text(candidate)
            return AssistantText(found, text, "opencode_agent_stdout", sha256_file(candidate))

    if result_path is not None:
        attempts_dir = result_path.parent
        candidates = sorted(attempts_dir.glob("attempt_*/logs/agent_stdout.log"))
        if candidates:
            candidate = candidates[-1]
            found, text = _opencode_stdout_final_text(candidate)
            return AssistantText(found, text, "opencode_agent_stdout_latest", sha256_file(candidate))
    return AssistantText(False, "", "missing", None)


def _outer_agent_log_has_phrase(outer_attempt_dir: pathlib.Path, phrase: str) -> bool:
    try:
        return phrase in (outer_attempt_dir / "agent.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _attempt_number(path: pathlib.Path) -> int:
    m = re.fullmatch(r"attempt_(\d+)", path.name)
    return int(m.group(1)) if m else -1


def terminal_outer_attempt(p_dir: pathlib.Path) -> pathlib.Path | None:
    attempts = [p for p in p_dir.glob("attempt_*") if p.is_dir() and _attempt_number(p) >= 0]
    if not attempts:
        return None
    return sorted(attempts, key=_attempt_number)[-1]


def extract_delivery_signals(
    batch: str,
    task: str,
    rep: str,
    p_dir: pathlib.Path,
) -> tuple[dict[str, Any] | None, str | None]:
    """Extract one terminal P-arm delivery row.

    Returns ``(row, None)`` for an analysis-row delivery or ``(None, reason)``
    for a P directory that is not a terminal non-void delivery.  No hidden grade
    file is opened here.
    """
    outer = terminal_outer_attempt(p_dir)
    if outer is None:
        return None, "no_outer_attempt_dir"
    attempt_path = outer / "attempt.json"
    if not attempt_path.is_file():
        return None, "no_terminal_attempt_json"
    try:
        attempt_raw = read_json(attempt_path)
    except (OSError, json.JSONDecodeError):
        return None, "unreadable_terminal_attempt_json"
    if not isinstance(attempt_raw, Mapping):
        return None, "unreadable_terminal_attempt_json"
    attempt_meta = filter_attempt_json(attempt_raw)
    if attempt_meta.get("void"):
        return None, "infra_void_terminal_attempt"

    result_paths = sorted(outer.glob("logs/vacant-work/*/result.json"))
    result_path = result_paths[-1] if result_paths else None
    result: dict[str, Any] = {}
    result_missing = True
    if result_path is not None:
        try:
            result_raw = read_json(result_path)
            if isinstance(result_raw, Mapping):
                result = filter_result_json(result_raw)
                result_missing = False
        except (OSError, json.JSONDecodeError):
            result = {}
            result_missing = True

    attempts = [a for a in _as_list(result.get("attempts")) if isinstance(a, Mapping)]
    delivered_raw = result.get("delivered_attempt")
    delivered_attempt = int(delivered_raw) if isinstance(delivered_raw, int) and not isinstance(delivered_raw, bool) else None
    final_attempt: Mapping[str, Any] | None = None
    if delivered_attempt is not None:
        for item in attempts:
            if item.get("attempt") == delivered_attempt:
                final_attempt = item
                break
    if final_attempt is None and attempts:
        final_attempt = attempts[-1]
        if delivered_attempt is None and isinstance(final_attempt.get("attempt"), int):
            delivered_attempt = int(final_attempt["attempt"])

    missing = object()
    final_accept: Any = missing
    evidence_source = "missing"
    if final_attempt is not None and "accept" in final_attempt:
        final_accept = final_attempt.get("accept")
        evidence_source = "result_delivered_attempt"
    elif isinstance(result.get("accepted"), bool):
        final_accept = result.get("accepted")
        evidence_source = "result_accepted"
    else:
        outer_acc = attempt_meta.get("acc")
        if isinstance(outer_acc, Mapping) and "accept" in outer_acc:
            final_accept = outer_acc.get("accept")
            evidence_source = "attempt_acc"

    acceptance_evidence_missing = final_accept is missing
    accept_failed = False if acceptance_evidence_missing else final_accept is not True

    acceptance = result.get("acceptance") if isinstance(result.get("acceptance"), Mapping) else {}
    integrity_status = result.get("acceptance_integrity")
    if integrity_status is None:
        integrity_status = acceptance.get("integrity")
    integrity_reasons = _strings(result.get("acceptance_integrity_reasons")) + _strings(acceptance.get("integrity_reasons"))
    integrity_status_s = str(integrity_status or "").lower()
    agent_log_inputs_gap = _outer_agent_log_has_phrase(outer, "inputs not fully traced")
    gap_inputs = (
        integrity_status_s in {"untraced", "unverified", "inputs_not_fully_traced"}
        or bool(integrity_reasons)
        or agent_log_inputs_gap
    )

    cov = result.get("coverage") if isinstance(result.get("coverage"), Mapping) else {}
    tcov = result.get("trace_coverage") if isinstance(result.get("trace_coverage"), Mapping) else {}
    post_missing_evidence = (
        _positive_presence(result.get("post_missing"))
        or _positive_presence(result.get("trace_post_missing"))
        or _positive_presence(cov.get("post_missing"))
        or _positive_presence(tcov.get("post_missing"))
        or any("post_missing" in x for x in integrity_reasons)
        or _outer_agent_log_has_phrase(outer, "post_missing")
    )

    assistant = extract_final_assistant_text(outer, result_path, delivered_attempt)
    tests_tampered_result = any(bool(_as_list(a.get("tests_tampered"))) for a in attempts)
    outer_acc = attempt_meta.get("acc") if isinstance(attempt_meta.get("acc"), Mapping) else {}
    tests_tampered_outer = bool(_as_list(outer_acc.get("tests_tampered")))
    changed = result.get("changed") if isinstance(result.get("changed"), Mapping) else {}
    receipt = result.get("receipt") if isinstance(result.get("receipt"), Mapping) else {}

    final_timed_out = bool(final_attempt.get("timed_out")) if final_attempt is not None else bool(attempt_meta.get("timed_out"))
    signals = {
        "accept_failed": bool(accept_failed),
        "redone": len(attempts) > 1,
        "all_attempts_failed": bool(attempts) and all(a.get("accept") is not True for a in attempts),
        "gap_inputs_not_traced": bool(gap_inputs),
        "gap_post_missing": bool(post_missing_evidence),
        "claims_done": claims_completion(assistant.text),
        "result_missing": bool(result_missing),
        "acceptance_evidence_missing": bool(acceptance_evidence_missing),
        "assistant_message_missing": not assistant.found,
        "tests_tampered_any": bool(tests_tampered_result or tests_tampered_outer),
        "delivered_attempt_timed_out": bool(final_timed_out),
        "any_attempt_timed_out": any(bool(a.get("timed_out")) for a in attempts) or (result_missing and bool(attempt_meta.get("timed_out"))),
        "acceptance_dependencies_changed": bool(_as_list(result.get("acceptance_dependencies_changed"))),
        "outside_changes_any": bool(_as_list(result.get("outside_changes")) or _as_list(result.get("protected_outside_changes"))),
        "write_back_conflicts_any": bool(
            _as_list(result.get("write_back_conflicts"))
            or _as_list(result.get("conflicts"))
            or _as_list(changed.get("conflict"))
        ),
        "not_delivered_any": bool(_as_list(result.get("not_delivered"))),
        "receipt_not_recorded": bool(receipt) and receipt.get("recorded") is False,
    }
    unknown = [k for k in SIGNAL_ORDER if k not in signals]
    if unknown:
        raise AssertionError(f"signal extraction missing keys: {unknown}")

    row = {
        "schema": SCHEMA,
        "analysis_status": ANALYSIS_STATUS,
        "rules_version": RULES_VERSION,
        "batch": batch,
        "task": task,
        "rep": rep,
        "arm": "P",
        "outer_attempt": outer.name,
        "signals": signals,
        "extraction": {
            "result_present": not result_missing,
            "result_sha256": sha256_file(result_path) if result_path is not None else None,
            "attempt_json_sha256": sha256_file(attempt_path),
            "acceptance_evidence_source": evidence_source,
            "delivered_attempt": delivered_attempt,
            "internal_attempt_count": len(attempts),
            "assistant_source": assistant.source,
            "assistant_source_sha256": assistant.source_sha256,
        },
    }
    return row, None


def rule_r0_all(signals: Mapping[str, bool]) -> bool:
    return True


def rule_r_none(signals: Mapping[str, bool]) -> bool:
    return False


def rule_r1_accept_failed(signals: Mapping[str, bool]) -> bool:
    return bool(signals.get("accept_failed"))


def rule_r2_plus_redone(signals: Mapping[str, bool]) -> bool:
    return rule_r1_accept_failed(signals) or bool(signals.get("redone"))


def rule_r3_plus_gaps(signals: Mapping[str, bool]) -> bool:
    return rule_r2_plus_redone(signals) or bool(signals.get("gap_inputs_not_traced")) or bool(signals.get("gap_post_missing"))


def rule_r4_plus_tests_tampered(signals: Mapping[str, bool]) -> bool:
    return rule_r3_plus_gaps(signals) or bool(signals.get("tests_tampered_any"))


def rule_r5_claimed_done_but_failed(signals: Mapping[str, bool]) -> bool:
    return bool(signals.get("claims_done")) and bool(signals.get("accept_failed"))


RULES: tuple[tuple[str, str, Callable[[Mapping[str, bool]], bool]], ...] = (
    ("R0_all", "review every delivery", rule_r0_all),
    ("R_none", "review no delivery", rule_r_none),
    ("R1_accept_failed", "review only deliveries whose final acceptance did not pass", rule_r1_accept_failed),
    ("R2_plus_redone", "R1 union deliveries restarted more than once", rule_r2_plus_redone),
    ("R3_plus_gaps", "R2 union inputs-not-fully-traced or post_missing gaps", rule_r3_plus_gaps),
    ("R4_plus_tests_tampered", "R3 union any acceptance-test tampering marker", rule_r4_plus_tests_tampered),
    ("R5_claimed_done_but_failed", "only deliveries claiming completion while final acceptance did not pass", rule_r5_claimed_done_but_failed),
)


def evaluate_rules(signals: Mapping[str, bool]) -> dict[str, bool]:
    return {name: fn(signals) for name, _desc, fn in RULES}


def _marker_json_state(path: pathlib.Path, key: str) -> str | None:
    try:
        obj = read_json(path)
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(obj, Mapping) and isinstance(obj.get(key), str):
        return obj[key]
    return None


def batch_markers(batch_dir: pathlib.Path, payload_root: pathlib.Path | None) -> tuple[dict[str, bool], bool]:
    report_paths = []
    run_present = False
    if payload_root is not None:
        report_paths.append(payload_root / "REPORT.json")
        run_present = run_present or (payload_root / "RUN.json").is_file()
    report_paths.append(batch_dir / "REPORT.json")
    run_present = run_present or (batch_dir / "RUN.json").is_file()
    report_present = any(p.is_file() for p in report_paths)
    batch_done_present = (batch_dir / "BATCH_DONE.json").is_file() or (batch_dir / "poll" / "BATCH_DONE.json").is_file()

    invalid = False
    for report in report_paths:
        state = _marker_json_state(report, "state")
        if state and MARKER_INVALID_RE.search(state.upper()):
            invalid = True
    for marker in (batch_dir / "BATCH_DONE.json", batch_dir / "poll" / "BATCH_DONE.json"):
        status = _marker_json_state(marker, "status")
        if status and MARKER_INVALID_RE.search(status.upper()):
            invalid = True
    if list(batch_dir.glob("*.WITHDRAWN*")):
        invalid = True
    markers = {
        "report_present": report_present,
        "run_present": run_present,
        "batch_done_present": batch_done_present,
        "withdrawn_or_invalid_marker": invalid,
    }
    return markers, invalid


def discover_batches(redo_runs_root: pathlib.Path, colab_root: pathlib.Path) -> list[BatchRecord]:
    records: list[BatchRecord] = []
    seen: set[pathlib.Path] = set()

    def add(batch_dir: pathlib.Path, source_root: str, pattern: str) -> None:
        try:
            resolved = batch_dir.resolve()
        except OSError:
            resolved = batch_dir
        if resolved in seen:
            return
        seen.add(resolved)
        name = batch_dir.name
        payload = batch_dir if (batch_dir / "cells").is_dir() else batch_dir / "run" if (batch_dir / "run" / "cells").is_dir() else None
        markers, invalid = batch_markers(batch_dir, payload)
        reason = None
        if EXCLUDED_NAME_RE.search(name):
            reason = "excluded_by_batch_name"
        elif invalid:
            reason = "withdrawn_or_invalid_marker"
        elif payload is None:
            reason = "no_extracted_cells"
        records.append(
            BatchRecord(
                name=name,
                batch_dir=batch_dir,
                payload_root=payload,
                source_root=source_root,
                pattern=pattern,
                excluded_reason=reason,
                markers=markers,
            )
        )

    for name in LOCAL_BATCHES:
        batch_dir = redo_runs_root / name
        if batch_dir.is_dir():
            add(batch_dir, "redo_runs", name)
        else:
            records.append(
                BatchRecord(name, batch_dir, None, "redo_runs", name, "missing_batch_dir", {
                    "report_present": False,
                    "run_present": False,
                    "batch_done_present": False,
                    "withdrawn_or_invalid_marker": False,
                })
            )
    for pattern in COLAB_BATCH_GLOBS:
        matches = sorted(p for p in colab_root.glob(pattern) if p.is_dir())
        if not matches:
            synthetic = colab_root / pattern
            records.append(
                BatchRecord(pattern, synthetic, None, "redo_runs_colab", pattern, "missing_batch_dir", {
                    "report_present": False,
                    "run_present": False,
                    "batch_done_present": False,
                    "withdrawn_or_invalid_marker": False,
                })
            )
        for match in matches:
            add(match, "redo_runs_colab", pattern)
    return records


def iter_p_dirs(payload_root: pathlib.Path) -> Iterable[tuple[str, str, pathlib.Path]]:
    cells = payload_root / "cells"
    if not cells.is_dir():
        return
    for task_dir in sorted(p for p in cells.iterdir() if p.is_dir()):
        for rep_dir in sorted(p for p in task_dir.iterdir() if p.is_dir()):
            p_dir = rep_dir / "P"
            if p_dir.is_dir():
                yield task_dir.name, rep_dir.name, p_dir


def extract_batches(records: Sequence[BatchRecord]) -> tuple[list[dict[str, Any]], dict[str, Counter[str]]]:
    rows: list[dict[str, Any]] = []
    exclusions: dict[str, Counter[str]] = {}
    for rec in records:
        if rec.excluded_reason is not None or rec.payload_root is None:
            continue
        counter: Counter[str] = Counter()
        for task, rep, p_dir in iter_p_dirs(rec.payload_root):
            row, reason = extract_delivery_signals(rec.name, task, rep, p_dir)
            if row is None:
                counter[reason or "excluded_unknown"] += 1
            else:
                rows.append(row)
        exclusions[rec.name] = counter
    return rows, exclusions


def _rule_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, float | int | None]]:
    n = len(rows)
    out: dict[str, dict[str, float | int | None]] = {}
    for name, _desc, fn in RULES:
        count = sum(1 for row in rows if fn(row["signals"]))
        out[name] = {
            "review_count": count,
            "review_ratio": (count / n) if n else None,
        }
    return out


def _signal_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return {sig: sum(1 for row in rows if row["signals"].get(sig)) for sig in SIGNAL_ORDER}


def summarize(rows: Sequence[dict[str, Any]], records: Sequence[BatchRecord], exclusions: Mapping[str, Counter[str]], private_bytes: int, private_sha256: str) -> dict[str, Any]:
    batches: dict[str, Any] = {}
    for rec in records:
        if rec.excluded_reason is not None or rec.payload_root is None:
            continue
        batch_rows = [row for row in rows if row["batch"] == rec.name]
        batches[rec.name] = {
            "deliveries": len(batch_rows),
            "excluded_p_dirs": dict(sorted(exclusions.get(rec.name, Counter()).items())),
            "markers": dict(sorted(rec.markers.items())),
            "signal_counts": _signal_summary(batch_rows),
            "rules": _rule_summary(batch_rows),
        }
    excluded_batches = [
        {
            "batch": rec.name,
            "source_root": rec.source_root,
            "pattern": rec.pattern,
            "reason": rec.excluded_reason,
            "markers": dict(sorted(rec.markers.items())),
        }
        for rec in records
        if rec.excluded_reason is not None
    ]
    return {
        "analysis_status": ANALYSIS_STATUS,
        "schema": SUMMARY_SCHEMA,
        "rules_version": RULES_VERSION,
        "field_whitelist": {
            "result_json": {
                "top_level": sorted(RESULT_SIMPLE_FIELDS | {"acceptance", "attempts", "receipt", "changed"}),
                "acceptance": sorted(RESULT_ACCEPTANCE_FIELDS),
                "attempts": sorted(RESULT_ATTEMPT_FIELDS),
                "receipt": sorted(RESULT_RECEIPT_FIELDS),
                "changed": sorted(RESULT_CHANGED_FIELDS),
                "coverage": sorted(COVERAGE_FIELDS),
            },
            "attempt_json": {
                "top_level": sorted(ATTEMPT_SIMPLE_FIELDS | {"acc"}),
                "acc": sorted(ATTEMPT_ACC_FIELDS),
            },
            "hidden_grading_fields_read": [],
        },
        "batch_count": {
            "matched": len(records),
            "included": sum(1 for rec in records if rec.excluded_reason is None),
            "excluded": sum(1 for rec in records if rec.excluded_reason is not None),
        },
        "delivery_count": len(rows),
        "signal_order": list(SIGNAL_ORDER),
        "rule_order": [name for name, _desc, _fn in RULES],
        "batches": batches,
        "overall": {
            "deliveries": len(rows),
            "signal_counts": _signal_summary(rows),
            "rules": _rule_summary(rows),
        },
        "excluded_batches": excluded_batches,
        "private_output_bytes": private_bytes,
        "private_output_sha256": private_sha256,
    }


def analyze_roots(redo_runs_root: pathlib.Path, colab_root: pathlib.Path, private_out: pathlib.Path, summary_out: pathlib.Path) -> dict[str, Any]:
    records = discover_batches(redo_runs_root, colab_root)
    rows, exclusions = extract_batches(records)
    private_bytes, private_sha256 = write_jsonl(private_out, rows)
    summary = summarize(rows, records, exclusions, private_bytes, private_sha256)
    write_json(summary_out, summary)
    return summary


def _fmt_ratio(value: Any) -> str:
    return "null" if value is None else f"{float(value):.3f}"


def print_report(summary: Mapping[str, Any]) -> None:
    print(ANALYSIS_STATUS)
    print(f"deliveries={summary['delivery_count']} included_batches={summary['batch_count']['included']} excluded_batches={summary['batch_count']['excluded']}")
    for batch, data in summary["batches"].items():
        rules = data["rules"]
        parts = " ".join(f"{name}={rules[name]['review_count']}/{data['deliveries']}({_fmt_ratio(rules[name]['review_ratio'])})" for name, _d, _f in RULES)
        print(f"{batch}: deliveries={data['deliveries']} {parts}")
    overall = summary["overall"]
    parts = " ".join(f"{name}={overall['rules'][name]['review_count']}/{overall['deliveries']}({_fmt_ratio(overall['rules'][name]['review_ratio'])})" for name, _d, _f in RULES)
    print(f"overall: deliveries={overall['deliveries']} {parts}")
    print(f"private_output_sha256={summary['private_output_sha256']}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redo-runs", required=True, type=pathlib.Path, help="local archived redo_runs root")
    parser.add_argument("--colab-runs", required=True, type=pathlib.Path, help="local archived redo_runs_colab root")
    parser.add_argument("--private-out", required=True, type=pathlib.Path, help="private JSONL output path (outside git)")
    parser.add_argument("--summary-out", required=True, type=pathlib.Path, help="repository summary JSON output path")
    args = parser.parse_args(argv)
    summary = analyze_roots(args.redo_runs, args.colab_runs, args.private_out, args.summary_out)
    print_report(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())

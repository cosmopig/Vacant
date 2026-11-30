"""record_size_20261130/measure.py 的合成資料單元測試。

只用 tmp_path 造小鏈與小轉錄；不讀任何歸檔。
"""
from __future__ import annotations

import gzip
import importlib.util
import json
import pathlib

import pytest

SPEC = importlib.util.spec_from_file_location(
    "record_size_measure",
    pathlib.Path(__file__).resolve().parents[1] / "ops" / "redo" / "audit" / "record_size_20261130" / "measure.py",
)
M = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(M)

UUID = "01a218ab-732f-77f3-973b-be1fec91d165"


def _line(obj: dict) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode() + b"\n"


def _project(tmp_path: pathlib.Path) -> pathlib.Path:
    pd = tmp_path / "trace" / "projects" / "p"
    pd.mkdir(parents=True)
    return pd


def test_measure_chain_active_counts_and_objects(tmp_path: pathlib.Path):
    pd = _project(tmp_path)
    entries = [
        {"type": "trace_genesis", "payload": {}},
        {"type": "step", "payload": {"actor": {"session": UUID}}},
        {"type": "step", "payload": {"actor": {"session": UUID}}},
        {"type": "coverage", "payload": {}},
    ]
    raw = b"".join(_line(x) for x in entries)
    (pd / "chain.ndjson").write_bytes(raw)
    obj1 = tmp_path / "trace" / "objects" / "aa"
    obj1.mkdir(parents=True)
    (obj1 / ("a" * 64)).write_bytes(b"12345")
    obj2 = tmp_path / "trace" / "objects" / "bb"
    obj2.mkdir()
    (obj2 / ("b" * 64)).write_bytes(b"xy")

    got = M.measure_chain(pd)
    assert got["chain_active_bytes"] == len(raw)
    assert got["chain_disk_bytes"] == len(raw)
    assert got["chain_logical_bytes"] == len(raw)
    assert got["chain_events"] == 4
    assert got["chain_lines"] == 4
    assert got["chain_event_types"] == {"trace_genesis": 1, "step": 2, "coverage": 1}
    assert got["chain_step_events"] == 2
    assert got["objects_count"] == 2
    assert got["objects_bytes"] == 7
    assert got["chain_plus_objects_disk_bytes"] == len(raw) + 7
    assert UUID in got["_chain_sessions"]


def test_measure_chain_sealed_gzip_counts_disk_and_uncompressed(tmp_path: pathlib.Path):
    pd = _project(tmp_path)
    sealed_raw = _line({"type": "trace_genesis", "payload": {}}) + _line({"type": "step", "payload": {}})
    with gzip.open(pd / "chain-000001.ndjson.gz", "wb") as fh:
        fh.write(sealed_raw)
    active_raw = _line({"type": "session_closed", "payload": {}})
    (pd / "chain.ndjson").write_bytes(active_raw)

    got = M.measure_chain(pd)
    gz_size = (pd / "chain-000001.ndjson.gz").stat().st_size
    assert got["sealed_volume_count"] == 1
    assert got["sealed_volume_files"] == 1
    assert got["sealed_volume_disk_bytes"] == gz_size
    assert got["sealed_volume_uncompressed_bytes"] == len(sealed_raw)
    assert got["chain_disk_bytes"] == gz_size + len(active_raw)
    assert got["chain_logical_bytes"] == len(sealed_raw) + len(active_raw)
    assert got["chain_events"] == 3
    assert got["chain_event_types"] == {"trace_genesis": 1, "step": 1, "session_closed": 1}


def test_measure_transcript_pi_tool_calls_and_malformed(tmp_path: pathlib.Path):
    rows = [
        {"type": "session", "id": UUID},
        {"type": "message", "message": {"role": "assistant", "content": [
            {"type": "text"}, {"type": "toolCall", "id": "c1"}, {"type": "toolCall", "id": "c2"}]}},
        {"type": "message", "message": {"role": "toolResult", "toolCallId": "c1"}},
    ]
    raw = b"".join(_line(x) for x in rows) + b"not-json\n"
    p = tmp_path / f"2026-01-01T00-00-00-000Z_{UUID}.jsonl"
    p.write_bytes(raw)

    got = M.measure_transcript([p], kind="session_jsonl")
    assert got["transcript_bytes"] == len(raw)
    assert got["transcript_lines"] == 4
    assert got["transcript_malformed_lines"] == 1
    assert got["transcript_tool_calls"] == 2
    assert got["transcript_session_count"] == 1
    assert UUID in got["_transcript_sessions"]


def test_measure_attempt_pairs_session_and_computes_ratios(tmp_path: pathlib.Path):
    pd = _project(tmp_path)
    chain_raw = _line({"type": "trace_genesis", "payload": {}}) + \
        _line({"type": "step", "payload": {"actor": {"session": UUID}}})
    (pd / "chain.ndjson").write_bytes(chain_raw)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    sp = sessions / f"2026-01-01T00-00-00-000Z_{UUID}.jsonl"
    sp.write_bytes(_line({"type": "message", "message": {"role": "assistant", "content": [{"type": "toolCall"}]}}))
    cand = {"source_label": "synthetic", "trace_home": tmp_path / "trace", "sessions_dir": sessions,
            "stdout": tmp_path / "missing.log"}

    row, why = M.measure_attempt(cand)
    assert why is None
    assert row is not None
    assert row["cohort"] == "step_chain"
    assert row["pairing_basis"] == "session_id"
    assert row["session_id_match"] is True
    assert row["chain_step_events"] == 1
    assert row["transcript_tool_calls"] == 1
    assert row["chain_to_transcript_ratio"] == pytest.approx(len(chain_raw) / sp.stat().st_size)
    assert row["chain_bytes_per_step"] == pytest.approx(float(len(chain_raw)))


def test_measure_attempt_rejects_step_chain_without_session_match(tmp_path: pathlib.Path):
    pd = _project(tmp_path)
    (pd / "chain.ndjson").write_bytes(_line({"type": "step", "payload": {"actor": {"session": UUID}}}))
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    other = "11111111-2222-3333-4444-555555555555"
    (sessions / f"2026-01-01T00-00-00-000Z_{other}.jsonl").write_bytes(b"{}\n")
    cand = {"source_label": "synthetic", "trace_home": tmp_path / "trace", "sessions_dir": sessions,
            "stdout": tmp_path / "missing.log"}
    row, why = M.measure_attempt(cand)
    assert row is None
    assert why == "session_id_unconfirmed"


def test_percentile_and_linear_fit():
    assert M.percentile([0, 10], 0.25) == pytest.approx(2.5)
    assert M.percentile([3, 1, 2], 0.5) == pytest.approx(2)
    fit = M.linear_fit([1, 2, 3], [2, 4, 6])
    assert fit["slope"] == pytest.approx(2.0)
    assert fit["intercept"] == pytest.approx(0.0)
    assert fit["r2"] == pytest.approx(1.0)

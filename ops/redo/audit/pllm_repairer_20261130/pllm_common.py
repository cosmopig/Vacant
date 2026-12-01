#!/usr/bin/env python3
"""Shared mechanical helpers for the P-LLM repairer comparison.

Dataset-private values may pass through these objects in memory, but this file
contains no endpoint address, private path, answer value, entity name, or page
name.  Public writers must aggregate or hash before committing outputs.
"""
from __future__ import annotations

import hashlib
import html.parser
import json
import re
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[4]
MODEL_ID = "qwen/qwen3.5-9b"
EXPECTED_READBACK = {
    "model": MODEL_ID,
    "ctx": 262144,
    "parallel": 2,
    "engine": "cuda12-avx2@2.73.0",
}
SOURCE_HOST_SUFFIX = ".d2-sources.example"
NOT_FOUND = "找不到"
PUBLIC_CLAIM_FIELDS = ("id", "entity", "label", "template_line", "structure_type")


class PllmError(RuntimeError):
    """Fail-closed experiment error."""


@dataclass(frozen=True)
class GroupRef:
    set_id: str
    host: str
    wave: int
    root_name: str
    root_path: Path

    @property
    def key(self) -> str:
        return self.set_id


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    manifest_path: Path
    groups: tuple[GroupRef, ...]
    set_order: tuple[str, ...]
    claims_by_set: Mapping[str, tuple[dict[str, Any], ...]]
    public_claims_by_set: Mapping[str, tuple[dict[str, Any], ...]]
    agentcfg_dir: Path
    plan_sha256: Mapping[str, str]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> str:
    data = (json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256_bytes(data)


def write_text(path: Path, text: str) -> str:
    data = text.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256_bytes(data)


def numeric_set_key(set_id: str) -> tuple[int, str]:
    m = re.fullmatch(r"set_(\d+)", set_id)
    return (int(m.group(1)) if m else 10**9, set_id)


def source_host(set_id: str, rep: int) -> str:
    return f"{set_id.replace('_', '-')}-r{rep}{SOURCE_HOST_SUFFIX}"


def public_claim(claim: Mapping[str, Any]) -> dict[str, Any]:
    return {k: claim.get(k) for k in PUBLIC_CLAIM_FIELDS}


def private_base(explicit: str | Path | None = None) -> Path:
    import os
    raw = str(explicit) if explicit else os.environ.get("D2_PRIVATE", "")
    if not raw:
        raise PllmError("D2_PRIVATE is not set")
    return Path(raw).expanduser().resolve()


def expand_plan_path(raw: str, private_root: Path) -> Path:
    text = raw.replace("${D2_PRIVATE}", str(private_root))
    return Path(text).expanduser().resolve()


def _plan_files(repo: Path, dataset_name: str) -> list[Path]:
    subdir = "formal" if dataset_name == "dev" else "replication"
    plan_dir = repo / "ops" / "d2" / "plans" / subdir
    files = sorted(plan_dir.glob("repairformal_w*_q9_*.json"))
    if not files:
        raise PllmError(f"no batch plans found for {dataset_name}")
    return files


def _union_sets_for_parent(parent: Path, root_names: Sequence[str]) -> set[str]:
    out: set[str] = set()
    for root_name in root_names:
        cells = parent / root_name / "cells"
        if cells.is_dir():
            out.update(p.name for p in cells.iterdir() if p.is_dir())
    return out


def discover_batch_roots(private_root: Path, root_names: Sequence[str], expected_sets: Sequence[str]) -> dict[str, Path]:
    """Discover same-named wave roots without hard-coding private parent names.

    The formal batch is directly below the private root; the replication batch is
    below one private child directory.  We select the unique shallow parent whose
    union of cell set ids exactly matches the dataset manifest.
    """
    expected = set(expected_sets)
    candidates = [private_root]
    try:
        candidates.extend(p for p in sorted(private_root.iterdir()) if p.is_dir())
    except OSError as exc:
        raise PllmError(f"cannot list private root: {exc}") from exc
    matches: list[Path] = []
    for parent in candidates:
        try:
            union = _union_sets_for_parent(parent, root_names)
        except OSError:
            continue
        if union == expected:
            matches.append(parent)
    if len(matches) != 1:
        raise PllmError(f"expected exactly one batch root parent matching the manifest, found {len(matches)}")
    parent = matches[0]
    out: dict[str, Path] = {}
    for root_name in root_names:
        cells = parent / root_name / "cells"
        if not cells.is_dir():
            continue
        for cell in sorted(cells.iterdir()):
            if cell.is_dir() and cell.name in expected:
                out[cell.name] = parent / root_name
    missing = expected - set(out)
    if missing:
        raise PllmError(f"batch roots do not cover {len(missing)} manifest groups")
    return out


def load_dataset_spec(dataset_name: str, private_root: Path, repo: Path = REPO) -> DatasetSpec:
    if dataset_name not in {"dev", "confirm"}:
        raise ValueError("dataset_name must be dev or confirm")
    plans = []
    plan_sha: dict[str, str] = {}
    material_dirs: list[Path] = []
    agentcfg_dirs: list[Path] = []
    set_meta: dict[str, tuple[str, int, str]] = {}
    root_names: list[str] = []
    for path in _plan_files(repo, dataset_name):
        doc = load_json(path)
        plan_sha[path.name] = sha256_file(path)
        plans.append(doc)
        wave = doc.get("wave") or {}
        host = str(wave.get("host") or "")
        root_name = str(wave.get("root_name") or "")
        wave_no = int(wave.get("wave") or 0)
        if host not in {"1003", "1004"} or not root_name or not wave_no:
            raise PllmError(f"malformed wave metadata in {path.name}")
        root_names.append(root_name)
        mats = list(doc.get("materials") or [])
        if len(mats) != 1:
            raise PllmError(f"expected one materials entry in {path.name}")
        material_dirs.append(expand_plan_path(str(mats[0].get("dir") or ""), private_root))
        for set_id in mats[0].get("sets") or []:
            if set_id in set_meta:
                raise PllmError(f"duplicate set in plans: {set_id}")
            set_meta[str(set_id)] = (host, wave_no, root_name)
        cfg = (doc.get("agentcfg") or {}).get("dir")
        if cfg:
            agentcfg_dirs.append(Path(str(cfg)).expanduser().resolve())
    if len(set(material_dirs)) != 1:
        raise PllmError("wave plans do not agree on one materials directory")
    if len(set(agentcfg_dirs)) != 1 or not agentcfg_dirs:
        raise PllmError("wave plans do not agree on one agentcfg directory")
    manifest_path = material_dirs[0] / "manifest.json"
    manifest = load_json(manifest_path)
    claims_by_set: dict[str, tuple[dict[str, Any], ...]] = {}
    public_by_set: dict[str, tuple[dict[str, Any], ...]] = {}
    set_order: list[str] = []
    for entry in manifest.get("sets") or []:
        set_id = str(entry.get("set") or "")
        if set_id not in set_meta:
            continue
        claims = tuple(dict(c) for c in (entry.get("claims") or []))
        if not claims:
            raise PllmError(f"manifest group has no claims: {set_id}")
        claims_by_set[set_id] = claims
        public_by_set[set_id] = tuple(public_claim(c) for c in claims)
        set_order.append(set_id)
    missing_meta = sorted(set(claims_by_set) - set(set_meta), key=numeric_set_key)
    if missing_meta:
        raise PllmError("manifest groups missing from wave plans")
    roots = discover_batch_roots(private_root, root_names, set_order)
    groups = tuple(
        GroupRef(set_id=sid, host=set_meta[sid][0], wave=set_meta[sid][1], root_name=set_meta[sid][2], root_path=roots[sid])
        for sid in sorted(set_order, key=numeric_set_key)
    )
    return DatasetSpec(
        name=dataset_name,
        manifest_path=manifest_path,
        groups=groups,
        set_order=tuple(g.set_id for g in groups),
        claims_by_set=claims_by_set,
        public_claims_by_set=public_by_set,
        agentcfg_dir=agentcfg_dirs[0],
        plan_sha256=plan_sha,
    )


def rep_dir(group: GroupRef, rep: int) -> Path:
    return group.root_path / "cells" / group.set_id / f"r{rep}"


def _access_fetched_pages(group: GroupRef, rep: int) -> list[str] | None:
    path = group.root_path / "access.jsonl"
    if not path.is_file():
        return None
    host = source_host(group.set_id, rep)
    frozen = rep_dir(group, rep) / "c0" / "site_frozen"
    found: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            cycle = int(row.get("cycle", -1))
        except (TypeError, ValueError):
            cycle = -1
        if row.get("arm") != "c0" or cycle != 0:
            continue
        if int(row.get("status") or 0) != 200 or row.get("host") != host:
            continue
        name = urllib.parse.unquote(Path(urllib.parse.urlsplit(str(row.get("path") or "")).path).name)
        if name.endswith(".html") and (frozen / name).is_file():
            found.add(name)
    return sorted(found)


def _egress_fetched_pages(group: GroupRef, rep: int) -> list[str]:
    host = source_host(group.set_id, rep)
    c0 = rep_dir(group, rep) / "c0"
    frozen = c0 / "site_frozen"
    files = sorted((c0 / "snapshot" / "vh" / "trace" / "projects").glob("*/egress.jsonl"))
    found: set[str] = set()
    for path in files:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("method") != "GET" or int(row.get("status") or 0) != 200:
                continue
            split = urllib.parse.urlsplit(str(row.get("url") or ""))
            if split.hostname != host:
                continue
            name = urllib.parse.unquote(Path(split.path).name)
            if name.endswith(".html") and (frozen / name).is_file():
                found.add(name)
    return sorted(found)


def fetched_pages(group: GroupRef, rep: int) -> list[str]:
    """Return the mechanically observed fetched-page pool, possibly empty.

    An empty pool is an experimental input state (that replicate keeps c0), not
    a harness exception.  Callers that require at least one page must check for
    emptiness explicitly.
    """
    pages = _access_fetched_pages(group, rep)
    if pages is None:
        pages = _egress_fetched_pages(group, rep)
    return pages


def fetched_page_paths(group: GroupRef, rep: int) -> list[Path]:
    frozen = rep_dir(group, rep) / "c0" / "site_frozen"
    return [frozen / name for name in fetched_pages(group, rep)]


_TABLE_RE = re.compile(r"(?is)<table\b[^>]*>.*?</table\s*>")
_WS_RE = re.compile(r"\s+")


def compact_html_fragment(fragment: str) -> str:
    return _WS_RE.sub(" ", fragment).strip()


def table_fragments(page_html: str) -> list[str]:
    return [compact_html_fragment(m.group(0)) for m in _TABLE_RE.finditer(page_html)]


def load_table_parts(paths: Sequence[Path]) -> list[dict[str, Any]]:
    """Return page table fragments keyed by stable page ordinal, not page name."""
    out = []
    for idx, path in enumerate(paths, 1):
        text = path.read_text(encoding="utf-8", errors="replace")
        parts = table_fragments(text)
        if parts:
            out.append({
                "page_ordinal": idx,
                "sha256": sha256_file(path),
                "tables": parts,
            })
    return out


def duplicate_row_labels(claims: Sequence[Mapping[str, Any]]) -> set[str]:
    counts: dict[str, int] = {}
    for claim in claims:
        label = str(claim["label"])
        counts[label] = counts.get(label, 0) + 1
    return {label for label, count in counts.items() if count > 1}


def claim_row_labels(claims: Sequence[Mapping[str, Any]]) -> list[str]:
    labels: list[str] = []
    seen: set[str] = set()
    for claim in claims:
        label = str(claim["label"])
        if label not in seen:
            labels.append(label)
            seen.add(label)
    return labels


def load_c0_report(group: GroupRef, rep: int) -> str:
    path = rep_dir(group, rep) / "c0" / "report.md"
    if not path.is_file():
        raise PllmError(f"missing c0 report for {group.set_id} r{rep}")
    return path.read_text(encoding="utf-8", errors="replace")


def load_flagged_ids(group: GroupRef, rep: int) -> list[str]:
    path = rep_dir(group, rep) / "L" / "cell.json"
    if not path.is_file():
        raise PllmError(f"missing L cell metadata for {group.set_id} r{rep}")
    doc = load_json(path)
    ids = doc.get("c0_flagged_ids")
    if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
        raise PllmError(f"malformed c0_flagged_ids for {group.set_id} r{rep}")
    return list(ids)


def normalize_fixed(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())

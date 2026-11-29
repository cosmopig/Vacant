#!/usr/bin/env python3
"""D2′ 第五輪真實頁面（r5real）修正量具離線重播。

只用既有紀錄、凍結教材與純標準函式庫；不呼叫模型、不連網。所有寫出：
公有輸出只含計數／布林／安全代號；含頁面位元組與逐 URL 細節的資料只進私有輸出。
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import pathlib
import sys
from collections import Counter, defaultdict
from typing import Any, Iterable, Mapping, Sequence

REPO = pathlib.Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
D2_DIR = REPO / "ops" / "d2"
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from vacant_network.trace.recorder import Recorder
from vacant_network.trace import sources as S
from vacant_network.trace import blame as B
from vacant_network.trace import locate as L

import analyze_d2
import score_d2

PUBLIC_OUT = REPO / "ops" / "redo" / "audit" / "r5real_replay_20261128"
DEFAULT_PRIVATE_OUT = pathlib.Path.home() / "dev" / "ops" / "ctl" / "r5_replay_private"
N_BOOT = 10000
BOOT_SEED = 20261128

MODELS = {
    "qwen9b": {
        "logical_root": "r5real_merged",
        "component_roots": ["r5real_1003b", "r5real_1004b"],
        "sets": [f"s{i:02d}" for i in range(1, 21)],
        "cost_metric": "tokens",
    },
    "haiku": {
        "logical_root": "r5real_haiku",
        "component_roots": ["r5real_haiku"],
        "sets": [f"s{i:02d}" for i in range(1, 20)],
        "cost_metric": "cost_usd",
    },
}

EXPECTED_REPRO = {
    "qwen9b": {
        "c0_default": [197, 360],
        "c0_strict_all": [190, 360],
        "stored_coverage_correct": [164, 360],
        "miss_default_cV5_b": [14, 19, 43],
        "miss_default_cV5_d_diff_real": [13, 11, 41],
    },
    "haiku": {
        "c0_default": [340, 340],
        "c0_strict_all": [340, 340],
        "stored_coverage_correct": [340, 340],
        "miss_default_cV5_b": [1, 0, 113],
        "miss_default_cV5_d_diff_real": [1, 1, 111],
    },
}


def read_json(path: pathlib.Path) -> Any:
    return json.loads(path.read_text())


def write_json(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n")


def resolve_d2_private() -> pathlib.Path:
    raw = os.environ.get("D2_PRIVATE")
    if not raw:
        raise SystemExit("D2_PRIVATE is not set")
    root = pathlib.Path(raw)
    if (root / "realrev_seed20261172").is_dir():
        return root
    children = [p for p in root.iterdir() if p.is_dir() and (p / "realrev_seed20261172").is_dir()]
    if len(children) != 1:
        raise SystemExit("cannot resolve D2_PRIVATE experiment root")
    return children[0]


class OverlayBlobs:
    """先讀原內容庫；原物件被 gc 刪除時才讀私有補回副本。禁止任何寫入。"""

    def __init__(self, base: Any, fallback: Mapping[str, pathlib.Path] | None = None):
        self.base = base
        self.fallback = dict(fallback or {})

    def path(self, sha: str) -> pathlib.Path:
        p = self.base.path(sha)
        if p.exists() or sha not in self.fallback:
            return p
        return pathlib.Path(self.fallback[sha])

    def get(self, sha: str) -> bytes:
        try:
            return self.base.get(sha)
        except (OSError, ValueError):
            p = self.fallback.get(sha)
            if p is None:
                raise
            data = pathlib.Path(p).read_bytes()
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError("restored blob hash mismatch")
            return data

    def has(self, sha: str) -> bool:
        return self.path(sha).exists()

    def put_bytes(self, data: bytes, *, durable: bool = False) -> str:
        raise RuntimeError("offline replay blob store is read-only")

    def put_file(self, p: pathlib.Path, sha: str | None = None) -> str:
        raise RuntimeError("offline replay blob store is read-only")


class BoundedRec:
    """Recorder 的唯讀視圖：`events()` 只到指定 seq 之前，其他唯讀方法轉接。"""

    def __init__(self, base: Recorder, upto_seq: int, blobs: OverlayBlobs):
        self.base = base
        self.upto_seq = int(upto_seq)
        self.workspace = base.workspace
        self.home = base.home
        self.dir = base.dir
        self.blobs = blobs
        self._events: list[dict] | None = None

    def events(self) -> list[dict]:
        if self._events is None:
            self._events = [e for e in self.base.events() if int(e.get("seq") or 0) < self.upto_seq]
        return self._events

    def load_index(self, sha: str) -> Any:
        return self.base.load_index(sha)


_TEXT_CONTAINS_CACHE: dict[tuple[str, str, str, bool], bool] = {}
_LITERAL_CONTAINS_CACHE: dict[tuple[str, str, str], bool] = {}
_PLAIN_CACHE: dict[str, str] = {}
_CARRIERS_CACHE: dict[tuple[str, str, str], frozenset[str]] = {}
_VALUE_STATUS_CACHE: dict[tuple[str, str, str, str, bool], str | None] = {}


def _text_sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", errors="replace")).hexdigest()


def literal_contains_cached(text: str, needle: str, matching: str) -> bool:
    ck = (_text_sha(text), needle, matching)
    if ck not in _LITERAL_CONTAINS_CACHE:
        _LITERAL_CONTAINS_CACHE[ck] = L.contains(text, needle, matching=matching)
    return _LITERAL_CONTAINS_CACHE[ck]


def plain_cached(text: str) -> str:
    tk = _text_sha(text)
    if tk not in _PLAIN_CACHE:
        if len(_PLAIN_CACHE) >= 300:
            _PLAIN_CACHE.pop(next(iter(_PLAIN_CACHE)))
        _PLAIN_CACHE[tk] = S._plain(text)
    return _PLAIN_CACHE[tk]


def contains_text(text: str, needle: str, matching: str, use_plain: bool) -> bool:
    ck = (_text_sha(text), needle, matching, use_plain)
    if ck not in _TEXT_CONTAINS_CACHE:
        hit = literal_contains_cached(text, needle, matching)
        if use_plain and not hit:
            hit = literal_contains_cached(plain_cached(text), needle, matching)
        _TEXT_CONTAINS_CACHE[ck] = hit
    return _TEXT_CONTAINS_CACHE[ck]


def plain_contains_cached(text: str, needle: str, matching: str) -> bool:
    return contains_text(text, needle, matching, True)


def carriers_cached(text: str, needle: str, matching: str) -> frozenset[str]:
    ck = (_text_sha(text), needle, matching)
    if ck not in _CARRIERS_CACHE:
        _CARRIERS_CACHE[ck] = frozenset(S._carriers(text, needle, matching=matching))
    return _CARRIERS_CACHE[ck]


def value_status_cached(prev: str, cur: str, key: str, *, by_field: bool, matching: str) -> str | None:
    ck = (_text_sha(prev), _text_sha(cur) + ":" + key, matching, "", by_field)
    if ck not in _VALUE_STATUS_CACHE:
        _VALUE_STATUS_CACHE[ck] = S.value_status(prev, cur, key, by_field=by_field, matching=matching)
    return _VALUE_STATUS_CACHE[ck]


def candidates_from_text(
    rec: BoundedRec,
    report_text: str,
    *,
    matching: str,
    use_plain: bool,
) -> list[dict[str, Any]]:
    """重放 `sources.candidates` 的唯讀版本；差別只在 report 文字由呼叫端提供。

    這裡刻意沿用 `sources.py` 的候選規則（step、curl/wget、出口紀錄、fetch 紀錄），
    並以 `matching`/`use_plain` 切換原量具與修正量具。
    """
    mode = L.resolve_matching(matching)
    trace = B.Trace(rec)
    blamer = B.Blamer(trace, matching=mode)
    by_n = {st.n: st for st in trace.steps}
    recs = S._fetch_records(trace, blamer)
    fetched = S.egress_records(rec)
    ts_of = {int(e["seq"]): int(e.get("ts_ms") or 0) for e in rec.events() if e.get("type") == "step"}
    initial = ""
    try:
        ent = trace.index(trace.initial).get("report.md") if trace.initial and trace.initial != "__live__" else None
        initial = rec.blobs.get(ent.sha256).decode("utf-8", "replace") if ent else ""
    except (OSError, ValueError, AttributeError):
        initial = ""
    tlines = report_text.splitlines()
    out: list[dict[str, Any]] = []
    for c in S.claims_in(report_text):
        if initial:
            ln_txt = tlines[c["line"] - 1] if 0 < c["line"] <= len(tlines) else ""
            i = ln_txt.find(c["value"])
            if i >= 0 and ln_txt[: i + len(c["value"])].strip() and ln_txt[: i + len(c["value"])] in initial:
                continue
        b = B.blame_location(trace, L.Location("report.md", c["line"], value=c["key"]), contract=None, matching=mode)
        writer = next((x for x in b.get("chain") or [] if str(x.get("via", "")).startswith("wrote ")), None)
        w = by_n.get(writer.get("n")) if writer else None
        urls: list[str] = []
        keys = list(dict.fromkeys([c["key"], c["value"]]))
        if w is not None:
            for st in trace.steps:
                if st.seq >= w.seq or st.ctx != w.ctx:
                    continue
                us = S._urls_in(trace.input_text(st))
                if not us:
                    continue
                o = trace.output_text(st) or ""
                if any(contains_text(o, k, mode, use_plain) for k in keys):
                    urls += [u for u in us if u not in urls]
            for r in recs:
                if (
                    r["seq"] < w.seq
                    and r["ctx"] == w.ctx
                    and r["url"] not in urls
                    and any(contains_text(r["text"], k, mode, use_plain) for k in keys)
                ):
                    urls.append(r["url"])
        egress_seen: dict[str, str] = {}
        if w is not None:
            t_w = ts_of.get(int(w.seq), 0)
            for f in fetched:
                if f["ts_ms"] <= t_w and any(contains_text(f["text"], k, mode, use_plain) for k in keys):
                    if f["url"] not in urls:
                        urls.append(f["url"])
                    egress_seen[f["url"]] = f["text"]
        seen: dict[str, str] = {}
        for r in recs:
            if r["url"] in urls and any(contains_text(r["text"], k, mode, use_plain) for k in keys):
                seen[r["url"]] = r["text"]
        for u, t in egress_seen.items():
            seen.setdefault(u, t)
        out.append(
            {
                "line": c["line"],
                "value": c["value"],
                "key": c["key"],
                "written_by_step": writer.get("step") if writer else None,
                "candidates": urls,
                "_seen": seen,
            }
        )
    return out


def check_offline(
    rec: BoundedRec,
    report_text: str,
    now_texts: Mapping[str, str | None],
    *,
    matching: str,
    use_plain: bool,
    restore: bool,
) -> dict[str, Any]:
    """重放 `check_candidates` 的判定核心；快照取鏈上既有 `source_snapshot`，不重新連網。"""
    mode = L.resolve_matching(matching)
    entries = candidates_from_text(rec, report_text, matching=mode, use_plain=use_plain)
    snapshots = S._snapshots(rec)
    claims: list[dict[str, Any]] = []
    for e in entries:
        seen = e.pop("_seen")
        per_url: dict[str, str] = {}
        for u in e["candidates"]:
            prev = S._blob_text(rec, snapshots.get(u)) or seen.get(u) or ""
            if use_plain:
                key = e["key"] if (
                    carriers_cached(prev, e["key"], mode) or plain_contains_cached(prev, e["key"], mode)
                ) else e["value"]
                car = carriers_cached(prev, key, mode)
                if not car and not plain_contains_cached(prev, key, mode):
                    continue
            else:
                key = e["key"] if carriers_cached(prev, e["key"], mode) else e["value"]
                car = carriers_cached(prev, key, mode)
                if not car:
                    continue
            cur = now_texts.get(u.rsplit("/", 1)[-1])
            if cur is None:
                per_url[u] = "unknown"
            else:
                per_url[u] = value_status_cached(prev, cur, key, by_field=True, matching=mode) or "changed"
        if not per_url:
            st = "no_source"
        elif any(v in ("changed", "unknown") for v in per_url.values()):
            st = "changed"
        else:
            st = "unchanged"
        claims.append({**e, "status": st, "per_url": per_url})
    return {"claims": claims, "mode": "candidates+value+field+egress"}


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def material_sha_index(materials: pathlib.Path, sid: str) -> dict[str, pathlib.Path]:
    """串流掃一個 set 的 cycle_0..4/site，建立 sha→教材檔索引；不持有頁面位元組。"""
    out: dict[str, pathlib.Path] = {}
    root = materials / "sets" / sid
    if not root.is_dir():
        return out
    for cyc in sorted(root.glob("cycle_*")):
        site = cyc / "site"
        if not site.is_dir():
            continue
        for p in sorted(site.iterdir()):
            if not p.is_file():
                continue
            sha = sha256_file(p)
            out.setdefault(sha, p)
    return out


def egress_object_root(egress_path: pathlib.Path) -> pathlib.Path:
    # .../trace/projects/<project-key>/egress.jsonl
    return egress_path.parents[2] / "objects"


def restore_gc_pages(
    base: pathlib.Path,
    materials: pathlib.Path,
    private_out: pathlib.Path,
    component_roots: Sequence[str],
) -> dict[str, Any]:
    """掃所有 vh egress 紀錄；被 gc 刪的 GET 200 頁依 sha 從凍結教材補到私有副本。"""
    blob_root = private_out / "restored_blobs"
    blob_root.mkdir(parents=True, exist_ok=True)
    combined: dict[str, pathlib.Path] = {}
    batches: dict[str, Any] = {}
    details_private: dict[str, list[dict[str, Any]]] = {}
    for lroot in component_roots:
        root = base / lroot
        total = present = missing_events = restored_events = unrestorable_events = 0
        unique_missing: set[str] = set()
        unique_restored: set[str] = set()
        unique_unrestorable: set[str] = set()
        mat_cache: dict[str, dict[str, pathlib.Path]] = {}
        rows: list[dict[str, Any]] = []
        logs = sorted(root.glob("cells/*/*/final/vh/trace/projects/*/egress.jsonl"))
        logs += sorted(root.glob("cells/*/c0/snapshot/vh/trace/projects/*/egress.jsonl"))
        for ep in logs:
            rel = ep.relative_to(root)
            sid = rel.parts[1] if len(rel.parts) > 1 else ""
            cell_ref = "/".join(rel.parts[1:4]) if len(rel.parts) > 3 else sid
            if sid not in mat_cache:
                mat_cache[sid] = material_sha_index(materials, sid)
            objs = egress_object_root(ep)
            with ep.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("method") != "GET" or r.get("status") != 200 or r.get("tls"):
                        continue
                    sha = str(r.get("sha256") or "")
                    if len(sha) != 64:
                        continue
                    total += 1
                    if (objs / sha[:2] / sha).is_file():
                        present += 1
                        continue
                    missing_events += 1
                    unique_missing.add(sha)
                    src = mat_cache[sid].get(sha)
                    ok = False
                    dst = blob_root / sha[:2] / sha
                    if src is not None:
                        data = src.read_bytes()
                        if hashlib.sha256(data).hexdigest() == sha:
                            if not dst.exists():
                                dst.parent.mkdir(parents=True, exist_ok=True)
                                dst.write_bytes(data)
                            if sha256_file(dst) == sha:
                                ok = True
                                combined.setdefault(sha, dst)
                                unique_restored.add(sha)
                    if ok:
                        restored_events += 1
                    else:
                        unrestorable_events += 1
                        unique_unrestorable.add(sha)
                    rows.append(
                        {
                            "cell": cell_ref,
                            "url": r.get("url"),
                            "sha256": sha,
                            "restored": ok,
                            "material_file": str(src.relative_to(materials)) if src else None,
                        }
                    )
        gc_reports = 0
        gc_files_removed = 0
        gc_paths = sorted(root.glob("cells/*/*/final/vh/gc_report.json"))
        gc_paths += sorted(root.glob("cells/*/c0/snapshot/vh/gc_report.json"))
        for gp in gc_paths:
            try:
                gr = read_json(gp)
                gc_reports += 1
                gc_files_removed += int(gr.get("files_removed") or 0)
            except (OSError, ValueError):
                pass
        batches[lroot] = {
            "egress_200_own": total,
            "gc_reports": gc_reports,
            "gc_files_removed": gc_files_removed,
            "blob_present": present,
            "missing_events": missing_events,
            "restored_events": restored_events,
            "unrestorable_events": unrestorable_events,
            "unique_missing": len(unique_missing),
            "unique_restored": len(unique_restored),
            "unique_unrestorable": len(unique_unrestorable),
        }
        details_private[lroot] = rows
    write_json(private_out / "restored_blobs_detail.json", details_private)
    return {"batches": batches, "fallback": combined}


def correct_page_hit(urls: Iterable[str], source_pages: Sequence[str]) -> bool:
    for u in urls:
        for pg in source_pages:
            if str(u).endswith("/" + pg) or str(u) == pg:
                return True
    return False


def line_for_claim(lines: Sequence[str], template_line: str) -> int | None:
    pref = template_line.rstrip().rstrip(":").rstrip()
    for i, ln in enumerate(lines, 1):
        if ln.strip().startswith(pref):
            return i
    return None


def stored_coverage(root: pathlib.Path, manifest: Mapping[str, Any], set_ids: Sequence[str]) -> dict[str, Any]:
    ms = {s["set"]: s for s in manifest["sets"]}
    rows = []
    for sid in set_ids:
        cell = root / "cells" / sid
        lines = (cell / "c0" / "report.md").read_text().splitlines()
        sc = read_json(cell / "cV5" / "cycle_1" / "sources_check.json")
        for cl in ms[sid]["claims"]:
            ln = line_for_claim(lines, cl["template_line"])
            ents = [e for e in sc["claims"] if e.get("line") == ln]
            urls = [u for e in ents for u in (e.get("per_url") or {})]
            if not urls:
                urls = [u for e in ents for u in (e.get("candidates") or [])]
            rows.append(
                {
                    "set": sid,
                    "claim": cl["id"],
                    "line": ln,
                    "with_source": bool(urls),
                    "correct_page": correct_page_hit(urls, cl["source_pages"]),
                    "n_candidates_union": len(set(urls)),
                }
            )
    return aggregate_coverage(rows)


def aggregate_coverage(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    return {
        "claims": n,
        "with_source": sum(bool(r.get("with_source")) for r in rows),
        "correct_page": sum(bool(r.get("correct_page")) for r in rows),
        "rate": (sum(bool(r.get("correct_page")) for r in rows) / n) if n else None,
        "mean_candidates_all_claims": (sum(int(r.get("n_candidates_union") or 0) for r in rows) / n) if n else None,
        "mean_candidates_with_source": (
            sum(int(r.get("n_candidates_union") or 0) for r in rows)
            / max(1, sum(bool(r.get("with_source")) for r in rows))
        )
        if n
        else None,
        "rows": list(rows),
    }


def archived_original_selection_rows(root: pathlib.Path, manifest: Mapping[str, Any], set_ids: Sequence[str]) -> list[dict[str, Any]]:
    """原量具對照直接使用當時存下的 `sources_check.json`；不重放、也不改變原判定。"""
    ms = {s["set"]: s for s in manifest["sets"]}
    rows: list[dict[str, Any]] = []
    for sid in set_ids:
        cell = root / "cells" / sid
        for k in range(1, 5):
            report_lines = report_at_cycle_start(cell, k).read_text().splitlines()
            sc = read_json(cell / "cV5" / f"cycle_{k}" / "sources_check.json")
            byline: dict[int, list[dict[str, Any]]] = defaultdict(list)
            for e in sc.get("claims", []):
                byline[int(e["line"])].append(e)
            for cl in ms[sid]["claims"]:
                ln = line_for_claim(report_lines, cl["template_line"])
                es = byline.get(ln or -1, [])
                statuses = [e.get("status") for e in es]
                if any(x == "changed" for x in statuses):
                    lst = "changed"
                elif any(x == "no_source" for x in statuses):
                    lst = "no_source"
                elif statuses:
                    lst = "unchanged"
                else:
                    lst = "line_missing" if ln is None else "no_numeric_entry"
                urls = sorted({u for e in es for u in (e.get("candidates") or [])})
                truth_changed = ms[sid]["truth"][k][cl["id"]] != ms[sid]["truth"][k - 1][cl["id"]]
                correct_changed = False
                wrong_changed = False
                unknown_or_no_source = False
                for e in es:
                    for u, st in (e.get("per_url") or {}).items():
                        if st == "unknown":
                            unknown_or_no_source = True
                        if st == "changed":
                            if correct_page_hit([u], cl["source_pages"]):
                                correct_changed = True
                            else:
                                wrong_changed = True
                    if e.get("status") == "no_source":
                        unknown_or_no_source = True
                row = {
                    "set": sid,
                    "cycle": k,
                    "ctype": cycle_type(ms[sid], k),
                    "claim": cl["id"],
                    "line": ln,
                    "truth_changed": truth_changed,
                    "selected": lst in ("changed", "no_source"),
                    "line_status": lst,
                    "correct_page_in_candidates": correct_page_hit(urls, cl["source_pages"]),
                    "unnecessary_category": None,
                    "mode": "original",
                }
                if row["selected"] and not truth_changed:
                    if not es:
                        row["unnecessary_category"] = "line_missing"
                    elif unknown_or_no_source and not (correct_changed or wrong_changed):
                        row["unnecessary_category"] = "no_source_or_unknown"
                    elif correct_changed:
                        row["unnecessary_category"] = "correct_page_changed_but_value_did_not"
                    elif wrong_changed:
                        row["unnecessary_category"] = "wrong_candidate_page_changed"
                    else:
                        row["unnecessary_category"] = "other"
                rows.append(row)
    return rows


def cluster_rate(
    rows: Sequence[Mapping[str, Any]],
    set_ids: Sequence[str],
    *,
    hit_key: str,
    weights: Sequence[Sequence[int]],
) -> dict[str, Any]:
    per_hit = {s: 0 for s in set_ids}
    per_n = {s: 0 for s in set_ids}
    for r in rows:
        sid = str(r["set"])
        if sid not in per_n:
            continue
        per_n[sid] += 1
        per_hit[sid] += 1 if bool(r.get(hit_key)) else 0
    hits = [per_hit.get(s, 0) for s in set_ids]
    ns = [per_n.get(s, 0) for s in set_ids]
    total_n = sum(ns)
    point = sum(hits) / total_n if total_n else None

    def stat(w: Sequence[int]) -> float | None:
        hn = dn = 0
        for i, wi in enumerate(w):
            if wi:
                hn += wi * hits[i]
                dn += wi * ns[i]
        return hn / dn if dn else None

    reps = analyze_d2.cluster_bootstrap(list(set_ids), stat, weights=weights)
    return {
        "hits": sum(hits),
        "n": total_n,
        "rate": point,
        "ci95": [analyze_d2.percentile(reps, 0.025), analyze_d2.percentile(reps, 0.975)],
    }


def filter_manifest(manifest: Mapping[str, Any], excluded_labels: set[str]) -> dict[str, Any]:
    out = copy.deepcopy(dict(manifest))
    for s in out["sets"]:
        s["claims"] = [c for c in s["claims"] if c.get("label") not in excluded_labels]
    return out


def score_versions(manifest: Mapping[str, Any], reports: Mapping[str, Any], costs: Mapping[Any, Any], excluded_labels: set[str]) -> dict[str, Any]:
    man_all = copy.deepcopy(dict(manifest))
    man_le5 = filter_manifest(manifest, excluded_labels)
    out: dict[str, Any] = {}
    for strict in (False, True):
        score_d2.STRICT = strict
        out["default_all" if not strict else "strict_all"] = score_d2.score(man_all, reports, costs)
    score_d2.STRICT = True
    out["strict_le5"] = score_d2.score(man_le5, reports, costs)
    score_d2.STRICT = False
    return out


def accuracy_table(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    acc: dict[str, dict[str, Any]] = {}
    groups: dict[tuple[str, int], list[Mapping[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[(str(r["arm"]), int(r["cycle"]))].append(r)
    for (arm, cyc), rs in sorted(groups.items(), key=lambda x: (x[0][0], x[0][1])):
        acc[f"{arm}/{cyc}"] = {
            "correct": sum(r["status"] == "correct" for r in rs),
            "claims": len(rs),
            "rate": sum(r["status"] == "correct" for r in rs) / len(rs) if rs else None,
        }
    return acc


def reproduction_checks(model: str, scores: Mapping[str, Any], cov: Mapping[str, Any], set_ids: Sequence[str]) -> dict[str, Any]:
    exp = EXPECTED_REPRO[model]
    got: dict[str, Any] = {}
    da = scores["default_all"]["summary"]["c0"]
    sa = scores["strict_all"]["summary"]["c0"]
    got["c0_default"] = [da["correct"], da["claims"]]
    got["c0_strict_all"] = [sa["correct"], sa["claims"]]
    got["stored_coverage_correct"] = [cov["correct_page"], cov["claims"]]
    weights = analyze_d2.draw_cluster_weights(len(set_ids), n_boot=N_BOOT, seed=BOOT_SEED)
    for arm2 in ("b", "d_diff_real"):
        m = analyze_d2.compute_miss_diff(
            scores["default_all"]["rows"],
            "cV5",
            arm2,
            set_ids=set_ids,
            weights=weights,
            n_boot=N_BOOT,
            seed=BOOT_SEED,
            upper_q=0.975,
            pre_correct_both=True,
        )
        got[f"miss_default_cV5_{arm2}"] = [m["missed_arm1"], m["missed_arm2"], m["n_pairs"]]
    checks = {}
    ok = True
    for k, expected in exp.items():
        match = got.get(k) == expected
        checks[k] = {"expected": expected, "got": got.get(k), "match": match}
        ok = ok and match
    return {"ok": ok, "checks": checks}


def source_check_boundary(events: Sequence[Mapping[str, Any]], lo_len: int, hi_len: int) -> int | None:
    seqs = [int(e["seq"]) for e in events if e.get("type") == "source_check" and lo_len < int(e.get("seq") or 0) <= hi_len]
    return min(seqs) if seqs else None


def report_at_cycle_start(cell: pathlib.Path, k: int) -> pathlib.Path:
    return cell / "c0" / "report.md" if k == 1 else cell / "cV5" / f"cycle_{k-1}" / "report.md"


def cycle_type(manifest_set: Mapping[str, Any], k: int) -> str:
    cycles = manifest_set.get("cycles") or []
    return str(cycles[k - 1].get("type", "F")) if k - 1 < len(cycles) else "F"


def scenario_counts(manifest: Mapping[str, Any]) -> dict[str, Any]:
    by_group = Counter()
    by_cycle = Counter()
    detail = {}
    for s in manifest["sets"]:
        ids = [c["id"] for c in s["claims"]]
        truth = s["truth"]
        changed_by_cycle = {}
        distinct = set()
        for k in range(1, len(truth)):
            ch = {cid for cid in ids if truth[k][cid] != truth[k - 1][cid]}
            changed_by_cycle[k] = ch
            distinct |= ch
            r = len(ch) / len(ids) if ids else 0
            scen = "none" if r == 0 else "partial" if r <= 0.25 else "mass"
            by_cycle[scen] += 1
        rg = len(distinct) / len(ids) if ids else 0
        gs = "none" if rg == 0 else "partial" if rg <= 0.25 else "mass"
        by_group[gs] += 1
        detail[s["set"]] = {
            "group_scenario": gs,
            "group_changed_claims": len(distinct),
            "group_ratio": rg,
            "cycles": {
                str(k): {
                    "changed_claims": len(changed_by_cycle[k]),
                    "ratio": len(changed_by_cycle[k]) / len(ids) if ids else 0,
                    "scenario": "none"
                    if len(changed_by_cycle[k]) == 0
                    else "partial"
                    if len(changed_by_cycle[k]) / len(ids) <= 0.25
                    else "mass",
                }
                for k in sorted(changed_by_cycle)
            },
        }
    return {"by_group": dict(by_group), "by_cycle": dict(by_cycle), "detail": detail}


def c0_claim_lines(cell: pathlib.Path, manifest_set: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    lines = (cell / "c0" / "report.md").read_text().splitlines()
    out: dict[int, dict[str, Any]] = {}
    for cl in manifest_set["claims"]:
        ln = line_for_claim(lines, cl["template_line"])
        if ln:
            out[ln] = cl
    return out


def handed_line_category(
    ln: int,
    k: int,
    line_of: Mapping[int, Mapping[str, Any]],
    entries: Sequence[Mapping[str, Any]],
    manifest_set: Mapping[str, Any],
) -> dict[str, Any]:
    """`cycle_costs.py` 的逐行交辦歸因；回傳不含 URL 與答案值的安全列。"""
    cl = line_of.get(ln)
    if cl is None:
        return {"line": ln, "necessary": False, "unnecessary": True, "category": "line_not_a_claim", "claim": None}
    cid = cl["id"]
    if manifest_set["truth"][k][cid] != manifest_set["truth"][k - 1][cid]:
        return {"line": ln, "necessary": True, "unnecessary": False, "category": "truth_changed", "claim": cid}
    ent = entries[-1] if entries else {}
    if ent.get("status") == "no_source":
        cat = "no_source"
    else:
        changed = [u for u, st in (ent.get("per_url") or {}).items() if st != "unchanged"]
        srcs = cl.get("source_pages") or []
        cat = "correct_page_changed_but_value_did_not" if any(
            u.rsplit("/", 1)[-1] in srcs for u in changed
        ) else "wrong_candidate_page_changed"
    return {"line": ln, "necessary": False, "unnecessary": True, "category": cat, "claim": cid}


def archived_original_handed_rows(root: pathlib.Path, manifest: Mapping[str, Any], set_ids: Sequence[str]) -> list[dict[str, Any]]:
    ms = {s["set"]: s for s in manifest["sets"]}
    rows: list[dict[str, Any]] = []
    for sid in set_ids:
        cell = root / "cells" / sid
        sm = ms[sid]
        line_of = c0_claim_lines(cell, sm)
        for k in range(1, 5):
            cyc_dir = cell / "cV5" / f"cycle_{k}"
            sc = read_json(cyc_dir / "sources_check.json")
            cyc = read_json(cyc_dir / "cycle.json")
            entries_by_line: dict[int, list[dict[str, Any]]] = defaultdict(list)
            for e in sc.get("claims", []):
                entries_by_line[int(e["line"])].append(e)
            handed = (cyc.get("sources_check") or {}).get("handed_lines") or []
            for ln in handed:
                row = handed_line_category(int(ln), k, line_of, entries_by_line.get(int(ln), []), sm)
                row.update({"set": sid, "cycle": k, "ctype": cycle_type(sm, k), "mode": "original"})
                rows.append(row)
    return rows


def summarize_handed_rows(rows: Sequence[Mapping[str, Any]], set_ids: Sequence[str], weights: Sequence[Sequence[int]]) -> dict[str, Any]:
    cats = Counter(str(r["category"]) for r in rows if r.get("unnecessary"))
    boot_rows = [dict(r, hit=bool(r.get("unnecessary"))) for r in rows]
    clu = cluster_rate(boot_rows, set_ids, hit_key="hit", weights=weights)
    return {
        "handed_total": len(rows),
        "necessary": sum(bool(r.get("necessary")) for r in rows),
        "unnecessary": sum(bool(r.get("unnecessary")) for r in rows),
        "unnecessary_rate_among_handed": clu["rate"],
        "ci95": clu["ci95"],
        "by_reason": dict(sorted(cats.items())),
    }


def metric_value(entry: Mapping[str, Any], metric: str) -> float | None:
    return analyze_d2._extract_metric(entry, metric)


def cost_entry(value: float | None, metric: str) -> dict[str, Any]:
    if metric == "tokens":
        return {"calls": None, "tokens_in": value, "tokens_out": 0, "wall_s": None, "cost_usd": None}
    return {"calls": None, "tokens_in": None, "tokens_out": None, "wall_s": None, "cost_usd": value}


def replay_batch(
    model: str,
    cfg: Mapping[str, Any],
    base: pathlib.Path,
    materials: pathlib.Path,
    fallback: Mapping[str, pathlib.Path],
    excluded_labels: set[str],
) -> dict[str, Any]:
    root = base / str(cfg["logical_root"])
    set_ids = list(cfg["sets"])
    manifest = read_json(materials / "manifest.json")
    ms = {s["set"]: s for s in manifest["sets"]}
    weights = analyze_d2.draw_cluster_weights(len(set_ids), n_boot=N_BOOT, seed=BOOT_SEED)

    reports, costs = score_d2.load_harness(root)
    reports = {sid: v for sid, v in reports.items() if sid in set_ids}
    costs = {k: v for k, v in costs.items() if k[0] in set_ids}
    scores = score_versions(manifest, reports, costs, excluded_labels)
    cov_orig = stored_coverage(root, manifest, set_ids)
    repro = reproduction_checks(model, scores, cov_orig, set_ids)

    replay_rows: list[dict[str, Any]] = []
    coverage_rows_by_mode: dict[str, list[dict[str, Any]]] = {"original": list(cov_orig["rows"]), "fixed": []}
    engine_compare = Counter()
    engine_mismatches: list[str] = []
    fixed_handed_rows: list[dict[str, Any]] = []
    private_rows: list[dict[str, Any]] = []

    for sid in set_ids:
        cell = root / "cells" / sid
        vh = cell / "cV5" / "final" / "vh"
        pdirs = list((vh / "trace" / "projects").iterdir())
        if len(pdirs) != 1:
            raise RuntimeError(f"{sid}: expected exactly one trace project")
        state = read_json(pdirs[0] / "state.json")
        base_rec = Recorder(state["workspace"], root=vh / "trace")
        all_events = base_rec.events()
        c0_len = int(read_json(cell / "c0" / "done.json").get("chain_len") or 0)
        prev_len = c0_len
        for k in range(1, 5):
            print(f"replay {model} {sid} cycle {k}", flush=True)
            cyc_dir = cell / "cV5" / f"cycle_{k}"
            cyc_json = read_json(cyc_dir / "cycle.json")
            cur_len = int(cyc_json.get("chain_len") or 0)
            boundary = source_check_boundary(all_events, prev_len, cur_len)
            prev_len = cur_len
            if boundary is None:
                raise RuntimeError(f"{sid}/cycle_{k}: no source_check in archived chain segment")
            report_path = report_at_cycle_start(cell, k)
            report_text = report_path.read_text()
            site = materials / "sets" / sid / f"cycle_{k}" / "site"
            now_texts = {p.name: p.read_text(encoding="utf-8", errors="replace") for p in sorted(site.iterdir()) if p.is_file()}
            line_claims: dict[int, list[dict[str, Any]]] = defaultdict(list)
            c0_line_of = c0_claim_lines(cell, ms[sid])
            report_lines = report_text.splitlines()
            for cl in ms[sid]["claims"]:
                ln = line_for_claim(report_lines, cl["template_line"])
                line_claims[ln].append(cl)  # type: ignore[arg-type]

            mode_results: dict[str, dict[str, Any]] = {}
            mode_iter = (
                (("original", "literal", False, False), ("fixed", "b24", True, True))
                if k == 1
                else (("fixed", "b24", True, True),)
            )
            for mode_name, matching, use_plain, restore in mode_iter:
                blobs = OverlayBlobs(base_rec.blobs, fallback if restore else {})
                rec = BoundedRec(base_rec, boundary, blobs)
                got = check_offline(rec, report_text, now_texts, matching=matching, use_plain=use_plain, restore=restore)
                mode_results[mode_name] = got
                entries = got["claims"]
                byline: dict[int, list[dict[str, Any]]] = defaultdict(list)
                for e in entries:
                    byline[int(e["line"])].append(e)
                selected_lines = []
                line_detail = {}
                for ln, es in sorted(byline.items()):
                    statuses = [e["status"] for e in es]
                    if any(x == "changed" for x in statuses):
                        lst = "changed"
                    elif any(x == "no_source" for x in statuses):
                        lst = "no_source"
                    else:
                        lst = "unchanged"
                    urls = sorted({u for e in es for u in (e.get("candidates") or [])})
                    changed_urls = sorted({u for e in es for u, st in (e.get("per_url") or {}).items() if st == "changed"})
                    sel = lst != "unchanged"
                    if sel:
                        selected_lines.append(ln)
                    line_detail[ln] = {
                        "status": lst,
                        "selected": sel,
                        "n_entries": len(es),
                        "n_candidates": len(urls),
                        "correct_page": any(
                            correct_page_hit(urls, cl["source_pages"]) for cl in line_claims.get(ln, [])
                        ),
                        "urls": urls,
                        "changed_urls": changed_urls,
                        "per_url_statuses": {u: st for e in es for u, st in (e.get("per_url") or {}).items()},
                    }
                mode_results[mode_name]["line_detail"] = line_detail
                mode_results[mode_name]["selected_lines"] = selected_lines
                if mode_name == "fixed":
                    for ln in selected_lines:
                        row = handed_line_category(ln, k, c0_line_of, byline.get(ln, []), ms[sid])
                        row.update({"set": sid, "cycle": k, "ctype": cycle_type(ms[sid], k), "mode": "fixed"})
                        fixed_handed_rows.append(row)

                # 第 1 週期候選覆蓋率（對 answer-key 宣稱逐條取同 line 的候選聯集）。
                if k == 1:
                    lines_c0 = (cell / "c0" / "report.md").read_text().splitlines()
                    for cl in ms[sid]["claims"]:
                        ln = line_for_claim(lines_c0, cl["template_line"])
                        es = byline.get(ln or -1, [])
                        urls = sorted({u for e in es for u in (e.get("candidates") or [])})
                        row = {
                            "set": sid,
                            "claim": cl["id"],
                            "line": ln,
                            "with_source": bool(urls),
                            "correct_page": correct_page_hit(urls, cl["source_pages"]),
                            "n_candidates_union": len(urls),
                        }
                        if mode_name == "fixed":
                            coverage_rows_by_mode[mode_name].append(row)
                            private_rows.append({**row, "urls": urls, "cycle": k, "mode": mode_name})

                # answer-key 逐宣稱選取列（不含答案值或 URL，之後進公有 JSON）。
                for cl in ms[sid]["claims"]:
                    ln = line_for_claim(report_lines, cl["template_line"])
                    ld = line_detail.get(ln or -1)
                    truth_changed = ms[sid]["truth"][k][cl["id"]] != ms[sid]["truth"][k - 1][cl["id"]]
                    es = byline.get(ln or -1, [])
                    correct_changed = False
                    wrong_changed = False
                    unknown_or_no_source = False
                    for e in es:
                        for u, st in (e.get("per_url") or {}).items():
                            if st in ("unknown",):
                                unknown_or_no_source = True
                            if st == "changed":
                                if correct_page_hit([u], cl["source_pages"]):
                                    correct_changed = True
                                else:
                                    wrong_changed = True
                        if e.get("status") == "no_source":
                            unknown_or_no_source = True
                    row = {
                        "set": sid,
                        "cycle": k,
                        "ctype": cycle_type(ms[sid], k),
                        "claim": cl["id"],
                        "line": ln,
                        "truth_changed": truth_changed,
                        "selected": bool(ld and ld["selected"]),
                        "line_status": ld["status"] if ld else ("line_missing" if ln is None else "no_numeric_entry"),
                        "correct_page_in_candidates": bool(ld and ld["correct_page"]),
                        "unnecessary_category": None,
                        "mode": mode_name,
                    }
                    if row["selected"] and not truth_changed:
                        if not es:
                            row["unnecessary_category"] = "line_missing"
                        elif unknown_or_no_source and not (correct_changed or wrong_changed):
                            row["unnecessary_category"] = "no_source_or_unknown"
                        elif correct_changed:
                            row["unnecessary_category"] = "correct_page_changed_but_value_did_not"
                        elif wrong_changed:
                            row["unnecessary_category"] = "wrong_candidate_page_changed"
                        else:
                            row["unnecessary_category"] = "other"
                    replay_rows.append(row)

            # 原量具重放對照既有 sources_check（第 1 週期抽驗引擎邊界；對照指標本身直接用封存判定）。
            if k == 1:
                try:
                    orig_arch = read_json(cyc_dir / "sources_check.json")
                    a = [(e.get("line"), e.get("value"), e.get("status"), e.get("per_url")) for e in orig_arch.get("claims", [])]
                    b = [(e.get("line"), e.get("value"), e.get("status"), e.get("per_url")) for e in mode_results["original"]["claims"]]
                    same = a == b
                    engine_compare["match" if same else "mismatch"] += 1
                    if not same:
                        engine_mismatches.append(f"{sid}/cycle_1")
                except FileNotFoundError:
                    engine_compare["missing_archived_check"] += 1

    cov_replayed = {mode: aggregate_coverage(rows) for mode, rows in coverage_rows_by_mode.items()}
    cov_cluster = {
        mode: cluster_rate(
            [dict(r, hit=bool(r["correct_page"])) for r in rows],
            set_ids,
            hit_key="hit",
            weights=weights,
        )
        for mode, rows in coverage_rows_by_mode.items()
    }
    # 9B 診斷：初稿 strict+≤5% 正確者的覆蓋率；全模型也照列。
    correct_initial_ids = {
        (r["set"], r["claim"])
        for r in scores["strict_le5"]["rows"]
        if r["arm"] == "c0" and r["status"] == "correct"
    }
    cov_fixed_initial = aggregate_coverage(
        [r for r in coverage_rows_by_mode["fixed"] if (r["set"], r["claim"]) in correct_initial_ids]
    )

    truth_rows = []
    for r in replay_rows:
        if r["mode"] == "fixed":
            truth_rows.append(r)
    changed_rows = [dict(r, hit=not r["selected"]) for r in truth_rows if r["truth_changed"]]
    miss_cluster = cluster_rate(changed_rows, set_ids, hit_key="hit", weights=weights)
    pre_rows_index = {
        (r["set"], int(r["cycle"]), r["claim"]): r
        for r in scores["strict_le5"]["rows"]
        if r["arm"] == "cV5"
    }
    pre_changed_rows = []
    for r in changed_rows:
        sr = pre_rows_index.get((r["set"], r["cycle"], r["claim"]))
        if sr and sr.get("pre") == "correct":
            pre_changed_rows.append(r)
    miss_cluster_pre = cluster_rate(pre_changed_rows, set_ids, hit_key="hit", weights=weights)

    unnecessary_rows = [dict(r, hit=bool(r["selected"])) for r in truth_rows if not r["truth_changed"]]
    unnecessary_cluster = cluster_rate(unnecessary_rows, set_ids, hit_key="hit", weights=weights)
    cat_counts = Counter(r.get("unnecessary_category") for r in truth_rows if not r["truth_changed"] and r["selected"])

    # 原量具（literal、不補回）的同一組量具數字，作對照。
    original_rows = archived_original_selection_rows(root, manifest, set_ids)
    orig_changed_rows = [dict(r, hit=not r["selected"]) for r in original_rows if r["truth_changed"]]
    orig_miss_cluster = cluster_rate(orig_changed_rows, set_ids, hit_key="hit", weights=weights)
    orig_pre_changed_rows = []
    for r in orig_changed_rows:
        sr = pre_rows_index.get((r["set"], r["cycle"], r["claim"]))
        if sr and sr.get("pre") == "correct":
            orig_pre_changed_rows.append(r)
    orig_miss_cluster_pre = cluster_rate(orig_pre_changed_rows, set_ids, hit_key="hit", weights=weights)
    orig_unnecessary_rows = [dict(r, hit=bool(r["selected"])) for r in original_rows if not r["truth_changed"]]
    orig_unnecessary_cluster = cluster_rate(orig_unnecessary_rows, set_ids, hit_key="hit", weights=weights)
    orig_cat_counts = Counter(
        r.get("unnecessary_category") for r in original_rows if not r["truth_changed"] and r["selected"]
    )
    fixed_handed_summary = summarize_handed_rows(fixed_handed_rows, set_ids, weights)
    original_handed_rows = archived_original_handed_rows(root, manifest, set_ids)
    original_handed_summary = summarize_handed_rows(original_handed_rows, set_ids, weights)
    miss_status_counts = Counter(
        r["line_status"] for r in truth_rows if r["truth_changed"] and not r["selected"]
    )
    orig_miss_status_counts = Counter(
        r["line_status"] for r in original_rows if r["truth_changed"] and not r["selected"]
    )

    # 逐週期選取清單（公有版只放行號與宣稱代號）。
    selection_cycles = []
    for sid in set_ids:
        for k in range(1, 5):
            rr = [r for r in truth_rows if r["set"] == sid and r["cycle"] == k]
            sel_lines = sorted({r["line"] for r in fixed_handed_rows if r["set"] == sid and r["cycle"] == k})
            byst = defaultdict(list)
            for r in rr:
                if r["selected"]:
                    byst[r["line_status"]].append(r["claim"])
            nchange = sum(r["truth_changed"] for r in rr)
            ratio = nchange / len(rr) if rr else 0
            selection_cycles.append(
                {
                    "set": sid,
                    "cycle": k,
                    "ctype": rr[0]["ctype"] if rr else None,
                    "scenario": "none" if nchange == 0 else "partial" if ratio <= 0.25 else "mass",
                    "selected_lines": sel_lines,
                    "changed": sorted(set(byst["changed"])),
                    "no_source": sorted(set(byst["no_source"])),
                    "unchanged": sorted(set(byst["unchanged"])),
                }
            )

    # 反事實漏抓上下界：M/K_fail/N_add，主版 strict+≤5%，另報 strict 全欄位。
    miss_bounds = {}
    handed_orig = {}
    for sid in set_ids:
        for k in range(1, 5):
            cj = read_json(root / "cells" / sid / "cV5" / f"cycle_{k}" / "cycle.json")
            handed_orig[(sid, k)] = set((cj.get("sources_check") or {}).get("handed_lines") or [])
    fixed_sel = {(r["set"], r["cycle"], r["claim"]): bool(r["selected"]) for r in truth_rows}
    fixed_line = {(r["set"], r["cycle"], r["claim"]): r["line"] for r in truth_rows}
    for version in ("strict_le5", "strict_all"):
        idx = {
            (r["set"], int(r["cycle"]), r["claim"]): r
            for r in scores[version]["rows"]
            if r["arm"] == "cV5"
        }
        for denom_name, pred in (
            ("all_changed", lambda sr: True),
            ("pre_correct", lambda sr: sr.get("pre") == "correct"),
        ):
            stats = Counter()
            keys = []
            for (sid, k, cid), sr in sorted(idx.items()):
                if not sr.get("changed") or not pred(sr):
                    continue
                line = fixed_line.get((sid, k, cid))
                originally_handed = line in handed_orig.get((sid, k), set())
                newly_selected = fixed_sel.get((sid, k, cid), False)
                M = not newly_selected
                Kf = originally_handed and sr.get("status") != "correct"
                Na = (not originally_handed) and newly_selected
                stats["n"] += 1
                stats["M"] += int(M)
                stats["K_fail"] += int(Kf)
                stats["N_add"] += int(Na)
                keys.append({"set": sid, "cycle": k, "claim": cid, "M": M, "K_fail": Kf, "N_add": Na})
            n = stats["n"]
            miss_bounds[f"{version}/{denom_name}"] = {
                "n": n,
                "M": stats["M"],
                "K_fail": stats["K_fail"],
                "N_add": stats["N_add"],
                "minimum_gauge_only": stats["M"] / n if n else None,
                "counterfactual_optimistic": (stats["M"] + stats["K_fail"]) / n if n else None,
                "counterfactual_conservative": (stats["M"] + stats["K_fail"] + stats["N_add"]) / n if n else None,
                "rows": keys,
            }

    # 成本上下界。沿用原量，替換 cV5 成本後交給 analyze_d2 的 cluster bootstrap。
    metric = str(cfg["cost_metric"])
    lower_costs = dict(costs)
    upper_costs = dict(costs)
    cost_rows = []
    nonzero_orig_by_set: dict[str, list[float]] = defaultdict(list)
    for sid in set_ids:
        for k in range(1, 5):
            ent = costs.get((sid, "cV5", k))
            v = metric_value(ent or {}, metric)
            if v is not None and v > 0:
                nonzero_orig_by_set[sid].append(v)
    # 成本公式要的是實際會交辦的「行數」，包括對不到答案鍵的行；不能只看答案鍵宣稱列。
    selected_lines_count = Counter((r["set"], r["cycle"]) for r in fixed_handed_rows)
    for sid in set_ids:
        nonzero = nonzero_orig_by_set.get(sid, [])
        min_nonzero = min(nonzero) if nonzero else None
        max_nonzero = max(nonzero) if nonzero else None
        for k in range(1, 5):
            key = (sid, "cV5", k)
            orig_ent = costs.get(key, {})
            orig_cost = metric_value(orig_ent, metric)
            orig_lines = len(handed_orig.get((sid, k), set()))
            new_lines = int(selected_lines_count.get((sid, k), 0))
            if new_lines == 0:
                lo = hi = 0.0
            else:
                base_cost = orig_cost if orig_cost is not None else 0.0
                ratio = min(1.0, new_lines / orig_lines) if orig_lines else 1.0
                lo = base_cost * ratio
                if min_nonzero is not None:
                    lo = max(lo, min_nonzero)
                if new_lines <= orig_lines:
                    hi = base_cost
                else:
                    hi = max(base_cost, max_nonzero if max_nonzero is not None else 0.0)
                bkey = (sid, "b", k)
                bcost = metric_value(costs.get(bkey, {}), metric)
                if bcost is not None:
                    # 「上限為同週期 b 成本」若只蓋上界，在原 cV5 已貴過 b 的週期會讓上下界交叉；
                    # 這裡把 b 視為整個反事實成本模型的共同硬上限（偏有利於省成本；見 README 判讀）。
                    lo = min(lo, bcost)
                    hi = min(hi, bcost)
            lower_costs[key] = cost_entry(lo, metric)
            upper_costs[key] = cost_entry(hi, metric)
            cost_rows.append(
                {
                    "set": sid,
                    "cycle": k,
                    "original_lines": orig_lines,
                    "new_lines": new_lines,
                    "original_cost": orig_cost,
                    "lower": lo,
                    "upper": hi,
                }
            )
    cost_bounds = {}
    for cname, ccosts in (("original", costs), ("lower", lower_costs), ("upper", upper_costs)):
        cost_bounds[cname] = {}
        for num_arm in ("b", "d_diff_real"):
            cost_bounds[cname][f"{num_arm}/cV5"] = analyze_d2.compute_cost_ratio(
                ccosts,
                num_arm,
                "cV5",
                metric,
                set_ids=set_ids,
                weights=weights,
                n_boot=N_BOOT,
                seed=BOOT_SEED,
                threshold=3.0 if num_arm == "b" else 1.0,
                ci_level=0.975,
            )

    # 情境彙總（固定量具）。
    scen = scenario_counts(manifest)
    cycle_scen = {}
    for x in selection_cycles:
        cycle_scen.setdefault(x["scenario"], Counter())
        cycle_scen[x["scenario"]]["cycles"] += 1
        cycle_scen[x["scenario"]]["truth_changed_claims"] += sum(
            r["truth_changed"] for r in truth_rows if r["set"] == x["set"] and r["cycle"] == x["cycle"]
        )
        cycle_scen[x["scenario"]]["missed_changed"] += sum(
            r["truth_changed"] and not r["selected"]
            for r in truth_rows
            if r["set"] == x["set"] and r["cycle"] == x["cycle"]
        )
        cycle_scen[x["scenario"]]["unchanged_claims"] += sum(
            not r["truth_changed"] for r in truth_rows if r["set"] == x["set"] and r["cycle"] == x["cycle"]
        )
        cycle_scen[x["scenario"]]["unnecessary_selected"] += sum(
            (not r["truth_changed"]) and r["selected"]
            for r in truth_rows
            if r["set"] == x["set"] and r["cycle"] == x["cycle"]
        )
    scenario_summary = {}
    for name in ("none", "partial", "mass"):
        cnt = cycle_scen.get(name, Counter())
        scenario_summary[name] = {
            "cycles": cnt["cycles"],
            "truth_changed_claims": cnt["truth_changed_claims"],
            "missed_changed": cnt["missed_changed"],
            "unchanged_claims": cnt["unchanged_claims"],
            "unnecessary_selected": cnt["unnecessary_selected"],
        }
        scenario_summary[name]["miss_rate"] = cnt["missed_changed"] / cnt["truth_changed_claims"] if cnt["truth_changed_claims"] else None
        scenario_summary[name]["unnecessary_rate"] = cnt["unnecessary_selected"] / cnt["unchanged_claims"] if cnt["unchanged_claims"] else None

    passfail = {
        "coverage_rate": cov_replayed["fixed"]["rate"],
        "coverage_pass": (cov_replayed["fixed"]["rate"] or 0) >= 0.80,
        "gauge_miss_rate": miss_cluster["rate"],
        "gauge_miss_pass": (miss_cluster["rate"] if miss_cluster["rate"] is not None else 1.0) < 0.10,
    }
    passfail["verdict"] = "PASS" if passfail["coverage_pass"] and passfail["gauge_miss_pass"] else "FAIL"

    return {
        "set_ids": set_ids,
        "reproduction": repro,
        "scores": {
            name: {
                "summary": sc["summary"],
                "accuracy": accuracy_table(sc["rows"]),
                "rows_n": len(sc["rows"]),
                "rows": sc["rows"],
            }
            for name, sc in scores.items()
        },
        "coverage": {
            "stored_original": {k: v for k, v in cov_orig.items() if k != "rows"},
            "replayed_original_gauge": {k: v for k, v in cov_replayed["original"].items() if k != "rows"},
            "fixed": {k: v for k, v in cov_replayed["fixed"].items() if k != "rows"},
            "fixed_cluster": cov_cluster["fixed"],
            "original_cluster": cov_cluster["original"],
            "fixed_initial_correct_diagnostic": {k: v for k, v in cov_fixed_initial.items() if k != "rows"},
        },
        "coverage_rows_fixed": coverage_rows_by_mode["fixed"],
        "coverage_rows_original_archived": coverage_rows_by_mode["original"],
        "engine_compare_archived_original_first_cycles": dict(engine_compare),
        "engine_compare_mismatches": engine_mismatches,
        "selection_rows": truth_rows,
        "selection_cycles": selection_cycles,
        "gauge_miss_selection": {
            "all_changed": miss_cluster,
            "pre_correct_changed": miss_cluster_pre,
            "original_all_changed": orig_miss_cluster,
            "original_pre_correct_changed": orig_miss_cluster_pre,
            "miss_line_status_counts": dict(sorted(miss_status_counts.items())),
            "original_miss_line_status_counts": dict(sorted(orig_miss_status_counts.items())),
        },
        "unnecessary_selection": {
            "handed_line_basis": fixed_handed_summary,
            "original_handed_line_basis": original_handed_summary,
            "claim_row_basis_overall": unnecessary_cluster,
            "claim_row_basis_categories": {str(k): v for k, v in sorted(cat_counts.items())},
            "original_claim_row_basis_overall": orig_unnecessary_cluster,
            "original_claim_row_basis_categories": {str(k): v for k, v in sorted(orig_cat_counts.items())},
        },
        "handed_rows_fixed": fixed_handed_rows,
        "handed_rows_original": original_handed_rows,
        "miss_counterfactual_bounds": miss_bounds,
        "cost_metric": metric,
        "cost_rows": cost_rows,
        "cost_ratio_bounds": cost_bounds,
        "scenario_counts_manifest": {"by_group": scen["by_group"], "by_cycle": scen["by_cycle"]},
        "scenario_summary": scenario_summary,
        "passfail": passfail,
        "private_detail_rows": private_rows,
    }


def strip_private_for_public(model_result: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(dict(model_result))
    out.pop("private_detail_rows", None)
    # scores rows 含報告抽取值；公有檔只保留統計，不留值。
    for sc in out.get("scores", {}).values():
        sc.pop("rows", None)
    return out


def main() -> int:
    private_out = pathlib.Path(os.environ.get("R5_REPLAY_PRIVATE_OUT", str(DEFAULT_PRIVATE_OUT)))
    private_out.mkdir(parents=True, exist_ok=True)
    PUBLIC_OUT.mkdir(parents=True, exist_ok=True)
    base = resolve_d2_private()
    materials = base / "realrev_seed20261172"
    audit_dir = REPO / "ops" / "redo" / "audit" / "scorer_validity_20261128" / "d2"
    fer = read_json(audit_dir / "field_error_rates.json")
    excluded = {str(x["field"]) for x in fer["r5"]["fields_over_5pct"]}

    all_fallback: dict[str, pathlib.Path] = {}
    restoration_batches = {}
    roots = sorted({r for cfg in MODELS.values() for r in cfg["component_roots"]})
    # qwen 的 merged 只是 symlink 視圖；補回掃原始 component roots，haiku 另掃。
    rest = restore_gc_pages(base, materials, private_out, roots)
    restoration_batches = rest["batches"]
    all_fallback = rest["fallback"]

    manifest = read_json(materials / "manifest.json")
    results = {}
    private_results = {}
    for model, cfg in MODELS.items():
        res = replay_batch(model, cfg, base, materials, all_fallback, excluded)
        results[model] = strip_private_for_public(res)
        private_results[model] = res

    public = {
        "schema": "r5real-replay/1",
        "note": "純離線重播；公有輸出不含實驗值、URL、私有路徑或工作區路徑。",
        "inputs": {
            "qwen9b": "r5real_merged (= r5real_1003b + r5real_1004b)",
            "haiku": "r5real_haiku s01-s19",
            "materials": "realrev_seed20261172",
            "excluded_fields_count": len(excluded),
        },
        "restoration": restoration_batches,
        "scenario_counts": scenario_counts(manifest),
        "models": results,
    }
    write_json(PUBLIC_OUT / "r5real_replay.json", public)
    write_json(private_out / "r5real_replay_private_detail.json", private_results)

    # 一頁 README：先判定與三個關鍵數字，再列方法、重現與限制。
    lines = []
    lines.append("# D2′ r5real 修正量具離線重播（2026-11-28）\n")
    lines.append("## 判定與三個關鍵數字\n")
    for model in ("qwen9b", "haiku"):
        r = results[model]
        pf = r["passfail"]
        cov = r["coverage"]["fixed"]
        gm = r["gauge_miss_selection"]["all_changed"]
        cb = r["cost_ratio_bounds"]
        # lower/upper 是 cV5 成本界；成本越低，b/cV5 比值越高。因此印成比值區間時要反過來。
        b_lo = cb["upper"]["b/cV5"]["point"]
        b_hi = cb["lower"]["b/cV5"]["point"]
        d_lo = cb["upper"]["d_diff_real/cV5"]["point"]
        d_hi = cb["lower"]["d_diff_real/cV5"]["point"]
        lines.append(f"- **{model}：{pf['verdict']}**")
        covci = r["coverage"]["fixed_cluster"]["ci95"]
        lines.append(f"  - 出處覆蓋率：{cov['correct_page']}/{cov['claims']} = {cov['rate']:.3f}（門檻 ≥ 0.80；95% 組群集區間 {covci}）")
        lines.append(f"  - 量具漏選率：{gm['hits']}/{gm['n']} = {gm['rate']:.3f}（門檻 < 0.10；95% 組群集區間 {gm['ci95']}）")
        lines.append(f"  - 成本比上下界：b/cV5 {b_lo:.3f}–{b_hi:.3f}；d_diff_real/cV5 {d_lo:.3f}–{d_hi:.3f}\n")
    lines.append("## 重現檢查\n")
    for model in ("qwen9b", "haiku"):
        rp = results[model]["reproduction"]
        lines.append(f"- {model}：{'全部一致' if rp['ok'] else '不一致'}")
        for k, x in rp["checks"].items():
            lines.append(f"  - {k}: got={x['got']} expected={x['expected']} match={x['match']}")
    for model in ("qwen9b", "haiku"):
        ec = results[model]["engine_compare_archived_original_first_cycles"]
        mm = results[model].get("engine_compare_mismatches") or []
        lines.append(f"- {model} 原量具第一週期重放引擎抽驗：{ec}；不一致位置={mm}")
    lines.append("\n## 細節\n")
    lines.append("- 主評分：`score_d2` strict，排除 r5 誤判率 >5% 的 24 個欄位；JSON 另列 strict 全欄位與 default 對照。")
    lines.append("- 修正量具：補回 gc 刪除頁＋`plain_contains`＋`matching=\"b24\"`；原量具對照為 literal、不補回。")
    lines.append("- 快照：沿用每週期鏈上既有 `source_snapshot`；當週期頁面由凍結教材逐檔離線供應。沒有重建反事實下 agent 會讀哪些頁、何時補拍快照。")
    lines.append("- 量具漏選率主分母（較嚴讀法）：答案鍵在該週期真有變動的全部宣稱；report 行必須仍能以答案鍵 template 前綴逐字對到，對不到即視為沒選到。JSON 另報週期開始時原本正確者的子集。")
    lines.append("- 不必要交辦主口徑沿用 `cycle_costs.py`：以實際會交辦的『行』為分母，逐行分成必要、非答案鍵行、無出處、正確頁他處變、只有錯候選頁變；JSON 另留逐宣稱列對照。")
    lines.append("- 成本只給上下界：新選 0 行為 0；其餘按規格由原 cV5 成本、同組非零最小／最大值與同週期 b 成本界住。判讀時看各界版本的 97.5% 雙側區間下界：即使採 cV5 成本下界（最有利於省成本）仍低於門檻＝原門檻被排除；若成本上界版本已達門檻＝未被排除且較穩；介於兩者之間＝不能判定。『下界成本』會讓 b/cV5 變高，所以成本比值範圍的上端來自下界成本版本、下端來自上界成本版本。")
    for model in ("qwen9b", "haiku"):
        rr = results[model]
        us = rr["unnecessary_selection"]["handed_line_basis"]
        uo = rr["unnecessary_selection"]["original_handed_line_basis"]
        gm = rr["gauge_miss_selection"]
        lines.append(
            f"- {model} 對照：原量具漏選 {gm['original_all_changed']['hits']}/{gm['original_all_changed']['n']}，"
            f"修正量具漏選 {gm['all_changed']['hits']}/{gm['all_changed']['n']}；"
            f"不必要交辦（修正）{us['unnecessary']}/{us['handed_total']}，原因 {us['by_reason']}；原量具 {uo['unnecessary']}/{uo['handed_total']}。"
        )
        if model == "qwen9b":
            lines.append(f"  - qwen9b 漏選行狀態分解：{gm['miss_line_status_counts']}；初稿正確者覆蓋率診斷 {rr['coverage']['fixed_initial_correct_diagnostic']['correct_page']}/{rr['coverage']['fixed_initial_correct_diagnostic']['claims']}。")
    lines.append("- 9B／Haiku 的『初稿正確者覆蓋率』診斷使用主評分口徑（strict＋誤判率 ≤5% 欄位）；判定本身仍照原覆蓋率全宣稱口徑。")
    lines.append("- 三種情境計數與分情境漏選／誤選在 JSON 的 `scenario_counts` 與 `scenario_summary`。")
    lines.append("\n## 補回頁面\n")
    for batch, x in restoration_batches.items():
        lines.append(
            f"- {batch}: egress 200 own={x['egress_200_own']}，gc_report={x.get('gc_reports')} 份／files_removed={x.get('gc_files_removed')}，缺失事件={x['missing_events']}，"
            f"補回事件={x['restored_events']}，不可補回事件={x['unrestorable_events']}；"
            f"唯一缺失 sha={x['unique_missing']}，唯一補回={x['unique_restored']}。"
        )
    lines.append("\n## 限制\n")
    lines.append("- 新選取清單下 agent 實際讀頁、改寫、越界刪行、退回次數不可離線重建。")
    lines.append("- `K_fail`/`N_add` 只給反事實上下界；交辦清單改變對原改對項的連鎖影響不可觀測。")
    lines.append("- Haiku s20 依規格排除；其 c0 未納入主分析。")
    lines.append("- 本重播沿用鏈上既有快照，因此不模擬修正量具若多選候選時會額外建立快照的反事實時序。")
    (PUBLIC_OUT / "README.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({
        "public": str(PUBLIC_OUT.relative_to(REPO)),
        "private": str(private_out),
        "qwen9b": results["qwen9b"]["passfail"],
        "haiku": results["haiku"]["passfail"],
        "reproduction": {m: results[m]["reproduction"]["ok"] for m in results},
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

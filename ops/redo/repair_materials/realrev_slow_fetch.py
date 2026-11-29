"""Resumable, rate-limited realrev fetcher.

This is a generalized version of the private slow-fetch driver used for the
run2c pilot.  It keeps the stock ``fetch_realrev`` selection and output logic,
but adds:

* explicit output/cache/exclusion arguments;
* a strict sequential Wikipedia client (default minimum interval: 3 seconds);
* Retry-After handling and consecutive-429 exponential backoff capped at 10
  minutes;
* graceful STOP-file and deadline controls;
* journal-based resume after interruption; and
* aggregate request statistics.

The fetcher only calls the English Wikipedia API endpoint baked into
``realrev_lib``.  Article titles and answer values may appear in the private
output directory, but this module's public diagnostics are counts and digests
only.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Iterator

REPO_ROOT = Path(__file__).resolve().parents[3]
REALREV_GEN_DIR = REPO_ROOT / "ops" / "d2" / "realrev_gen"
if str(REALREV_GEN_DIR) not in sys.path:
    sys.path.insert(0, str(REALREV_GEN_DIR))

import fetch_realrev as FR  # noqa: E402
import realrev_lib as RL  # noqa: E402

GENERIC_USER_AGENT = "vacant-realrev-slow-fetch/1.0 (research snapshot)"
STATE_SCHEMA = "vacant.realrev_slow_fetch.state/1"
STATS_SCHEMA = "vacant.realrev_slow_fetch.stats/1"
JOURNAL_SCHEMA = "vacant.realrev_slow_fetch.set_journal/1"
DEFAULT_END = "2026-11-20T00:00:00Z"
DEFAULT_DAYS = 120
BATCH_SIZE = 50
REVISION_CONTENT_CHUNK = 20
MAX_429_BACKOFF_S = 600.0

ORIGINAL_BATCH_CHECK = FR.batch_check_edited_after
ORIGINAL_CYCLE_REVISIONS = FR.get_cycle_revisions


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_title(title: str) -> str:
    return RL.normalize_wiki_title(str(title))


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def atomic_write_json(path: Path, value: Any) -> None:
    payload = (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    atomic_write_bytes(path, payload)


class StopRequested(RuntimeError):
    pass


class DeadlineExceeded(RuntimeError):
    pass


class FetchControl:
    """Shared STOP/deadline check used by the fetch loop and network sleeps."""

    def __init__(
        self,
        *,
        deadline_s: float,
        stop_file: Path | None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.deadline_s = float(deadline_s)
        self.stop_file = Path(stop_file) if stop_file is not None else None
        self.monotonic = monotonic
        self.started_monotonic = monotonic()

    def elapsed(self) -> float:
        return self.monotonic() - self.started_monotonic

    def check(self) -> None:
        if self.stop_file is not None and self.stop_file.exists():
            raise StopRequested(f"STOP file present: {self.stop_file.name}")
        if self.deadline_s > 0 and self.elapsed() >= self.deadline_s:
            raise DeadlineExceeded("fetch deadline reached")


def interruptible_sleep(
    seconds: float,
    control: FetchControl,
    *,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> None:
    end = monotonic() + max(0.0, seconds)
    while True:
        control.check()
        remaining = end - monotonic()
        if remaining <= 0:
            return
        sleep(min(remaining, 5.0))


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (dt - datetime.now(timezone.utc)).total_seconds())


def validate_wikipedia_endpoint(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "en.wikipedia.org" or parsed.path != "/w/api.php":
        raise ValueError("realrev slow fetch may only use https://en.wikipedia.org/w/api.php")


class SlowWikiClient(RL.WikiClient):
    """Sequential cached MediaWiki client with strict 429 handling.

    ``network_requests`` counts every HTTP request attempt, including requests
    that receive 429/5xx or fail at the network layer.  Cache hits do not count
    as requests.  A proxy-disabled opener is used so the API request goes only
    to the validated Wikipedia endpoint rather than to a configured proxy.
    """

    def __init__(
        self,
        cache_dir: Path,
        min_interval: float = 3.0,
        max_retries: int = 200,
        *,
        control: FetchControl | None = None,
        opener: Any = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        validate_wikipedia_endpoint(RL.WIKI_API_URL)
        super().__init__(cache_dir=cache_dir, min_interval=min_interval, max_retries=max_retries)
        self.control = control or FetchControl(deadline_s=0, stop_file=None)
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.sleep = sleep
        self.monotonic = monotonic
        self.consecutive_429 = 0
        self.stats: dict[str, Any] = {
            "http_429_count": 0,
            "retry_after_seconds": [],
            "sleep_after_429_seconds": [],
            "max_consecutive_429": 0,
            "http_5xx_count": 0,
            "network_error_count": 0,
        }

    def _sleep_check(self, seconds: float) -> None:
        interruptible_sleep(seconds, self.control, sleep=self.sleep, monotonic=self.monotonic)

    def query(self, params: dict[str, Any]) -> dict[str, Any]:
        full_params = {str(k): str(v) for k, v in params.items()}
        full_params.setdefault("format", "json")
        full_params.setdefault("formatversion", "2")

        cpath = self._cache_path(full_params)
        if cpath.exists():
            self.cache_hits += 1
            return json.loads(cpath.read_text(encoding="utf-8"))

        qs = urllib.parse.urlencode(sorted(full_params.items()))
        url = f"{RL.WIKI_API_URL}?{qs}"
        headers = {
            "User-Agent": GENERIC_USER_AGENT,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        }

        transient_backoff = 2.0
        for attempt in range(self.max_retries + 1):
            self.control.check()
            now = self.monotonic()
            wait = self.min_interval - (now - self._last_request_ts)
            if wait > 0:
                self._sleep_check(wait)

            req = urllib.request.Request(url, headers=headers, method="GET")
            self._last_request_ts = self.monotonic()
            self.network_requests += 1
            try:
                with self.opener.open(req, timeout=30) as resp:
                    raw = resp.read()
                    if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                        raw = gzip.decompress(raw)
                    data = json.loads(raw.decode("utf-8"))
                    atomic_write_bytes(cpath, json.dumps(data, ensure_ascii=False).encode("utf-8"))
                    self.consecutive_429 = 0
                    return data
            except urllib.error.HTTPError as exc:
                retry_after_f = parse_retry_after(exc.headers.get("Retry-After") if exc.headers else None)
                if exc.code == 429 and attempt < self.max_retries:
                    self.stats["http_429_count"] += 1
                    self.stats["retry_after_seconds"].append(retry_after_f)
                    self.consecutive_429 += 1
                    self.stats["max_consecutive_429"] = max(
                        self.stats["max_consecutive_429"], self.consecutive_429
                    )
                    exp_delay = min(2.0 * (2.0 ** (self.consecutive_429 - 1)), MAX_429_BACKOFF_S)
                    delay = max(exp_delay, retry_after_f or 0.0)
                    self.stats["sleep_after_429_seconds"].append(delay)
                    print(
                        "[realrev_slow_fetch] HTTP 429 "
                        f"consecutive={self.consecutive_429} sleeping={delay:.1f}s",
                        file=sys.stderr,
                        flush=True,
                    )
                    self._sleep_check(delay)
                    continue
                if exc.code in (500, 502, 503, 504) and attempt < self.max_retries:
                    self.stats["http_5xx_count"] += 1
                    delay = min(transient_backoff, 60.0)
                    if retry_after_f is not None:
                        delay = max(delay, retry_after_f)
                    print(
                        f"[realrev_slow_fetch] HTTP {exc.code}, sleeping {delay:.1f}s",
                        file=sys.stderr,
                        flush=True,
                    )
                    self._sleep_check(delay)
                    transient_backoff = min(transient_backoff * 2.0, 60.0)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt < self.max_retries:
                    self.stats["network_error_count"] += 1
                    delay = min(transient_backoff, 60.0)
                    print(
                        "[realrev_slow_fetch] network error "
                        f"{type(exc).__name__}, sleeping {delay:.1f}s",
                        file=sys.stderr,
                        flush=True,
                    )
                    self._sleep_check(delay)
                    transient_backoff = min(transient_backoff * 2.0, 60.0)
                    continue
                raise

        raise RuntimeError("exhausted slow-client retries")


# ---- Batched revision selection and exact wikitext prefilter ----
# These routines are the generalized form of the private run2c prefetch
# wrapper.  Revision selection remains identical to stock fetch_realrev;
# batching only avoids repeating API calls.  The wikitext prefilter skips a
# page only when every selected revision either has no first infobox at all or
# has byte-identical first-infobox wikitext.  Anything uncertain falls through
# to the stock rendered-HTML evaluator unchanged.


def first_infobox_wikitext(text: str) -> str | None:
    match = re.search(r"\{\{\s*infobox\b", text, flags=re.I)
    if not match:
        return None
    start = match.start()
    depth = 0
    i = start
    while i + 1 < len(text):
        pair = text[i : i + 2]
        if pair == "{{":
            depth += 1
            i += 2
            continue
        if pair == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                return text[start:i]
            continue
        i += 1
    return None


class BatchRevisionUnsupported(RuntimeError):
    pass


class BatchPrefetcher:
    def __init__(self, client: SlowWikiClient, timepoints: list[str]) -> None:
        self.client = client
        self.timepoints = list(timepoints)
        self.revisions: dict[str, list[dict[str, Any] | None]] = {}
        self.skip_exact: set[str] = set()
        self.batch_interface_available = True

    def _batch_timepoint_revisions(self, titles: list[str], timepoint: str) -> dict[str, dict[str, Any]]:
        gathered: dict[str, dict[str, Any]] = {}
        rvcontinue: str | None = None
        for _ in range(20):
            params: dict[str, Any] = {
                "action": "query",
                "prop": "revisions",
                "titles": "|".join(titles),
                "rvprop": "ids|timestamp|flags",
                "rvstart": timepoint,
                "rvdir": "older",
                "rvlimit": "1",
            }
            if rvcontinue:
                params["rvcontinue"] = rvcontinue
            data = self.client.query(params)
            if "error" in data:
                raise BatchRevisionUnsupported(str(data["error"])[:240])
            for page in data.get("query", {}).get("pages", []) or []:
                title = page.get("title")
                revisions = page.get("revisions") or []
                if title and revisions:
                    gathered[str(title)] = revisions[0]
            rvcontinue = data.get("continue", {}).get("rvcontinue")
            if not rvcontinue:
                break
        else:
            raise BatchRevisionUnsupported("too much batch revision continuation")
        return gathered

    def _batch_revision_contents(self, revids: list[int]) -> dict[int, str] | None:
        out: dict[int, str] = {}
        unique = sorted(set(int(x) for x in revids))
        for pos in range(0, len(unique), REVISION_CONTENT_CHUNK):
            chunk = unique[pos : pos + REVISION_CONTENT_CHUNK]
            params = {
                "action": "query",
                "prop": "revisions",
                "revids": "|".join(str(x) for x in chunk),
                "rvprop": "ids|timestamp|content",
                "rvslots": "main",
            }
            data = self.client.query(params)
            if "error" in data:
                return None
            for page in data.get("query", {}).get("pages", []) or []:
                for revision in page.get("revisions") or []:
                    try:
                        revid = int(revision.get("revid"))
                    except (TypeError, ValueError):
                        continue
                    main = (revision.get("slots") or {}).get("main") or {}
                    text = main.get("content")
                    if text is None:
                        text = main.get("*")
                    if isinstance(text, str):
                        out[revid] = text
        return out

    def prepare(self, titles: list[str], t0_str: str) -> set[str]:
        """Prepare one batch and return titles that can possibly qualify."""
        self.revisions = {}
        self.skip_exact = set()
        if not titles:
            return set()

        per_title: dict[str, list[dict[str, Any] | None]] = {
            title: [None] * len(self.timepoints) for title in titles
        }
        try:
            if not self.batch_interface_available:
                raise BatchRevisionUnsupported("batch revision interface previously failed")
            for index, timepoint in enumerate(self.timepoints):
                got = self._batch_timepoint_revisions(titles, timepoint)
                for title in titles:
                    revision = got.get(title)
                    if revision is not None:
                        per_title[title][index] = revision
        except BatchRevisionUnsupported as exc:
            self.batch_interface_available = False
            self.revisions = {}
            print(
                f"[realrev_slow_fetch] batch revision interface unavailable; falling back: {exc}",
                file=sys.stderr,
                flush=True,
            )
            return ORIGINAL_BATCH_CHECK(self.client, titles, t0_str)

        t0_dt = RL.parse_iso_utc(t0_str)
        edited: set[str] = set()
        revids_needed: list[int] = []
        candidates_for_content_check: list[str] = []
        for title in titles:
            rows = per_title[title]
            if all(row is None for row in rows):
                continue
            self.revisions[title] = rows
            t4 = rows[-1]
            if not t4 or RL.parse_iso_utc(str(t4["timestamp"])) <= t0_dt:
                continue
            edited.add(title)
            if any(row is None for row in rows):
                # Stock evaluation certainly rejects a page with no revision at
                # any required timepoint, so rendered HTML can be skipped.
                self.skip_exact.add(title)
                continue
            unique_revids = list(dict.fromkeys(int(row["revid"]) for row in rows if row is not None))
            if len(unique_revids) < 2:
                self.skip_exact.add(title)
                continue
            candidates_for_content_check.append(title)
            revids_needed.extend(unique_revids)

        contents = self._batch_revision_contents(revids_needed) if revids_needed else {}
        for title in candidates_for_content_check:
            rows = self.revisions.get(title) or []
            unique_revids = list(dict.fromkeys(int(row["revid"]) for row in rows if row is not None))
            if contents is None or any(revid not in contents for revid in unique_revids):
                continue  # uncertain: use the stock rendered-HTML evaluator
            boxes = [first_infobox_wikitext(contents[revid]) for revid in unique_revids]
            if all(box is None for box in boxes):
                self.skip_exact.add(title)
            elif all(box is not None for box in boxes) and len(set(boxes)) == 1:
                self.skip_exact.add(title)
        return edited

    def cycle_revisions(
        self, client: RL.WikiClient, title: str, timepoints: list[str]
    ) -> list[dict[str, Any]] | None:
        rows = self.revisions.get(title)
        if rows is None or list(timepoints) != self.timepoints:
            return ORIGINAL_CYCLE_REVISIONS(client, title, timepoints)
        if len(rows) != len(timepoints) or any(row is None for row in rows):
            return None
        chosen: list[dict[str, Any]] = []
        for row in rows:
            assert row is not None
            if row.get("texthidden") or row.get("suppressed"):
                return None
            chosen.append(
                {
                    "title": title,
                    "revid": int(row["revid"]),
                    "timestamp": str(row["timestamp"]),
                }
            )
        return chosen

    @contextmanager
    def patched_cycle_revisions(self) -> Iterator[None]:
        original = FR.get_cycle_revisions
        FR.get_cycle_revisions = self.cycle_revisions
        try:
            yield
        finally:
            FR.get_cycle_revisions = original

    def evaluate(self, title: str) -> FR.QualifyingArticle | None:
        if title in self.skip_exact:
            return None
        with self.patched_cycle_revisions():
            return FR.evaluate_candidate(self.client, title, self.timepoints)


def manifest_titles(path: Path) -> set[str]:
    """Extract canonical article titles from realrev or repair-material manifests."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out: set[str] = set()
    for set_entry in data.get("sets", []) or []:
        if not isinstance(set_entry, dict):
            continue
        revisions = set_entry.get("revisions")
        revision_cycles = revisions if isinstance(revisions, list) else [revisions]
        for cycle in revision_cycles:
            if not isinstance(cycle, dict):
                continue
            for revision in cycle.values():
                if isinstance(revision, dict) and isinstance(revision.get("title"), str):
                    title = canonical_title(revision["title"])
                    if title:
                        out.add(title)
        for claim in set_entry.get("claims", []) or []:
            if isinstance(claim, dict) and isinstance(claim.get("entity"), str):
                title = canonical_title(claim["entity"])
                if title:
                    out.add(title)
    return out


def load_title_list(path: Path) -> set[str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise ValueError(f"title exclusion file must be a JSON string list: {path.name}")
    return {canonical_title(item) for item in data if canonical_title(item)}


def load_exclusions(manifest_paths: list[Path], title_paths: list[Path]) -> set[str]:
    excluded: set[str] = set()
    for path in manifest_paths:
        excluded.update(manifest_titles(path))
    for path in title_paths:
        excluded.update(load_title_list(path))
    return excluded


def titles_digest(titles: set[str]) -> str:
    payload = (json.dumps(sorted(titles), ensure_ascii=False, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )
    return sha256_bytes(payload)


def config_fingerprint(seed: int, end: str, days: int, excluded: set[str]) -> str:
    payload = {
        "seed": seed,
        "end": end,
        "days": days,
        "categories": list(FR.CATEGORIES),
        "articles_per_set": FR.ARTICLES_PER_SET,
        "min_claims_per_set": FR.MIN_CLAIMS_PER_SET,
        "max_claims_per_article": FR.MAX_CLAIMS_PER_ARTICLE,
        "excluded_titles_sha256": titles_digest(excluded),
    }
    return sha256_bytes(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )


def set_entry_titles(entry: dict[str, Any]) -> set[str]:
    return manifest_titles_from_set_entry(entry)


def manifest_titles_from_set_entry(set_entry: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    revisions = set_entry.get("revisions")
    revision_cycles = revisions if isinstance(revisions, list) else [revisions]
    for cycle in revision_cycles:
        if not isinstance(cycle, dict):
            continue
        for revision in cycle.values():
            if isinstance(revision, dict) and isinstance(revision.get("title"), str):
                title = canonical_title(revision["title"])
                if title:
                    out.add(title)
    for claim in set_entry.get("claims", []) or []:
        if isinstance(claim, dict) and isinstance(claim.get("entity"), str):
            title = canonical_title(claim["entity"])
            if title:
                out.add(title)
    return out


def sorted_set_names(entries: dict[str, dict[str, Any]]) -> list[str]:
    def key(name: str) -> tuple[int, str]:
        try:
            return (int(name.rsplit("_", 1)[1]), name)
        except (IndexError, ValueError):
            return (10**9, name)

    return sorted(entries, key=key)


def reconstruct_sources(entries: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for set_name in sorted_set_names(entries):
        entry = entries[set_name]
        pages = entry.get("pages", []) or []
        revisions = entry.get("revisions", []) or []
        page_hashes = entry.get("page_sha256", []) or []
        for cycle_index in range(5):
            if cycle_index >= len(revisions) or cycle_index >= len(page_hashes):
                continue
            for filename in pages:
                revision = revisions[cycle_index].get(filename)
                digest = page_hashes[cycle_index].get(filename)
                if not isinstance(revision, dict) or not isinstance(digest, str):
                    continue
                key = (str(revision["title"]), int(revision["revid"]))
                if key in seen:
                    continue
                seen.add(key)
                records.append(
                    {
                        "title": revision["title"],
                        "revid": int(revision["revid"]),
                        "timestamp": revision["timestamp"],
                        "url": RL.wiki_permalink(str(revision["title"]), int(revision["revid"])),
                        "sha256": digest,
                    }
                )
    return records


def write_if_absent_or_identical(path: Path, data: bytes) -> None:
    if path.exists() and path.read_bytes() != data:
        raise RuntimeError(f"refusing to overwrite different existing output file: {path.name}")
    if not path.exists():
        atomic_write_bytes(path, data)


@dataclass
class FetchSettings:
    out_dir: Path
    sets: int
    seed: int
    cache_dir: Path
    min_interval: float
    deadline_s: float
    end: str
    days: int
    exclude_from: list[Path]
    exclude_titles: list[Path]
    stop_file: Path
    stats_file: Path


class ResumableRealrevFetch:
    def __init__(self, settings: FetchSettings) -> None:
        self.settings = settings
        self.out_dir = settings.out_dir
        self.resume_dir = self.out_dir / ".resume"
        self.staging_root = self.out_dir / ".build_staging"
        self.state_path = self.resume_dir / "state.json"
        self.entries: dict[str, dict[str, Any]] = {}
        self.client: SlowWikiClient | None = None
        self.started_utc = utcnow()
        self.started_monotonic = time.monotonic()
        self.inspected = 0
        self.qualified = 0

    def _journal_path(self, set_name: str) -> Path:
        return self.resume_dir / f"{set_name}.json"

    def _staging_set_dir(self, set_name: str) -> Path:
        return self.staging_root / set_name / "sets" / set_name

    def _final_set_dir(self, set_name: str) -> Path:
        return self.out_dir / "sets" / set_name

    def _write_state(self, fingerprint: str, status: str) -> None:
        atomic_write_json(
            self.state_path,
            {
                "schema": STATE_SCHEMA,
                "config_sha256": fingerprint,
                "status": status,
                "completed_sets": sorted_set_names(self.entries),
                "updated_utc": utcnow(),
            },
        )

    def _load_or_check_state(self, fingerprint: str) -> None:
        if not self.state_path.exists():
            return
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        if state.get("schema") != STATE_SCHEMA or state.get("config_sha256") != fingerprint:
            raise RuntimeError("existing fetch state belongs to a different fetch configuration")

    def _recover_journals(self) -> None:
        entries: dict[str, dict[str, Any]] = {}
        if self.resume_dir.exists():
            for journal in sorted(self.resume_dir.glob("set_*.json")):
                payload = json.loads(journal.read_text(encoding="utf-8"))
                if payload.get("schema") != JOURNAL_SCHEMA:
                    raise RuntimeError(f"malformed set journal: {journal.name}")
                entry = payload.get("entry")
                set_name = payload.get("set")
                if not isinstance(entry, dict) or not isinstance(set_name, str):
                    raise RuntimeError(f"malformed set journal payload: {journal.name}")
                final_dir = self._final_set_dir(set_name)
                staging_dir = self._staging_set_dir(set_name)
                if not final_dir.exists() and staging_dir.exists():
                    final_dir.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(staging_dir, final_dir)
                if not final_dir.exists():
                    raise RuntimeError(f"set journal exists but set output is missing: {set_name}")
                entries[set_name] = entry

        sets_dir = self.out_dir / "sets"
        if sets_dir.exists():
            unjournaled = sorted(
                child.name for child in sets_dir.iterdir() if child.is_dir() and child.name not in entries
            )
            if unjournaled:
                raise RuntimeError(
                    "existing set output has no resume journal; refusing to guess or overwrite"
                )
        self.entries = entries

    def _build_and_commit_set(
        self,
        set_name: str,
        articles: list[FR.QualifyingArticle],
    ) -> dict[str, Any]:
        journal = self._journal_path(set_name)
        final_dir = self._final_set_dir(set_name)
        if final_dir.exists() and journal.exists():
            payload = json.loads(journal.read_text(encoding="utf-8"))
            return payload["entry"]
        if final_dir.exists():
            raise RuntimeError(f"set output already exists without a journal: {set_name}")

        staging_parent = self.staging_root / set_name
        if staging_parent.exists():
            shutil.rmtree(staging_parent)
        staging_parent.mkdir(parents=True, exist_ok=True)
        sources_records: list[dict[str, Any]] = []
        seen_sources: set[tuple[str, int]] = set()
        entry = FR.build_and_write_set(
            staging_parent,
            set_name,
            articles,
            sources_records,
            seen_sources,
        )
        built_dir = staging_parent / "sets" / set_name
        atomic_write_json(
            journal,
            {
                "schema": JOURNAL_SCHEMA,
                "set": set_name,
                "written_utc": utcnow(),
                "entry": entry,
            },
        )
        final_dir.parent.mkdir(parents=True, exist_ok=True)
        os.rename(built_dir, final_dir)
        shutil.rmtree(staging_parent, ignore_errors=True)
        return entry

    def _write_final_outputs(self, seed: int, end: str, days: int, requested_sets: int) -> None:
        ordered_names = sorted_set_names(self.entries)
        built_sets = [self.entries[name] for name in ordered_names]
        if len(built_sets) != requested_sets:
            raise RuntimeError("internal error: final output count does not match requested sets")
        timepoints = RL.compute_timepoints(end, days)
        manifest = {
            "schema": RL.MANIFEST_SCHEMA,
            "generator": RL.MANIFEST_GENERATOR,
            "seed": seed,
            "n_sets": len(built_sets),
            "window": {
                "end": timepoints[4],
                "days": days,
                "timepoints": timepoints,
            },
            "sets": built_sets,
        }
        manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        write_if_absent_or_identical(self.out_dir / "manifest.json", manifest_bytes)
        write_if_absent_or_identical(
            self.out_dir / "manifest.sha256", (sha256_bytes(manifest_bytes) + "\n").encode("utf-8")
        )
        records = reconstruct_sources(self.entries)
        lines = [
            "# Sources",
            "",
            RL.LICENSE_NOTE,
            "",
            "| Title | RevID | Timestamp | URL | SHA-256 |",
            "| --- | ---: | --- | --- | --- |",
        ]
        for record in records:
            safe_title = str(record["title"]).replace("|", "\\|")
            lines.append(
                f"| {safe_title} | {record['revid']} | {record['timestamp']} | {record['url']} | `{record['sha256']}` |"
            )
        write_if_absent_or_identical(
            self.out_dir / "SOURCES.md", ("\n".join(lines) + "\n").encode("utf-8")
        )

    def _collect_pool(self, client: SlowWikiClient, seed: int, excluded: set[str]) -> list[str]:
        titles: set[str] = set()
        for category in FR.CATEGORIES:
            cmcontinue: str | None = None
            while True:
                params: dict[str, Any] = {
                    "action": "query",
                    "list": "categorymembers",
                    "cmtitle": category,
                    "cmnamespace": "0",
                    "cmlimit": "500",
                }
                if cmcontinue:
                    params["cmcontinue"] = cmcontinue
                data = client.query(params)
                for member in data.get("query", {}).get("categorymembers", []) or []:
                    if member.get("ns") == 0 and isinstance(member.get("title"), str):
                        titles.add(canonical_title(member["title"]))
                cmcontinue = data.get("continue", {}).get("cmcontinue")
                if not cmcontinue:
                    break
        titles -= {canonical_title(title) for title in excluded}
        import random

        pool = sorted(titles)
        random.Random(seed).shuffle(pool)
        return pool

    def _write_stats(self, status: str, error: str | None, control: FetchControl | None) -> None:
        client = self.client
        retry_values = list(client.stats["retry_after_seconds"]) if client else []
        numeric_retry_values = [value for value in retry_values if value is not None]
        stats = {
            "schema": STATS_SCHEMA,
            "status": status,
            "error": error,
            "started_utc": self.started_utc,
            "finished_utc": utcnow(),
            "elapsed_s": round(time.monotonic() - self.started_monotonic, 3),
            "deadline_s": self.settings.deadline_s,
            "min_interval_s": self.settings.min_interval,
            "user_agent": GENERIC_USER_AGENT,
            "api_endpoint_host": urllib.parse.urlparse(RL.WIKI_API_URL).netloc,
            "network_requests": client.network_requests if client else 0,
            "cache_hits": client.cache_hits if client else 0,
            "http_429_count": client.stats["http_429_count"] if client else 0,
            "retry_after_distribution": {
                str(value): numeric_retry_values.count(value) for value in sorted(set(numeric_retry_values))
            },
            "retry_after_missing_count": sum(1 for value in retry_values if value is None),
            "retry_after_values_sha256": hashlib.sha256(
                "".join(sorted(str(value) for value in numeric_retry_values)).encode("utf-8")
            ).hexdigest(),
            "max_consecutive_429": client.stats["max_consecutive_429"] if client else 0,
            "sleep_after_429_count": len(client.stats["sleep_after_429_seconds"]) if client else 0,
            "http_5xx_count": client.stats["http_5xx_count"] if client else 0,
            "network_error_count": client.stats["network_error_count"] if client else 0,
            "inspected_candidates_this_run": self.inspected,
            "qualified_articles_this_run": self.qualified,
            "completed_sets": len(self.entries),
            "target_sets": self.settings.sets,
            "manifest_exists": (self.out_dir / "manifest.json").exists(),
            "stopped_by": "stop_file" if status == "stopped" else None,
            "control_elapsed_s": round(control.elapsed(), 3) if control else None,
        }
        atomic_write_json(self.settings.stats_file, stats)

    def run(self) -> int:
        settings = self.settings
        settings.out_dir.mkdir(parents=True, exist_ok=True)
        settings.cache_dir.mkdir(parents=True, exist_ok=True)

        excluded = load_exclusions(settings.exclude_from, settings.exclude_titles)
        fingerprint = config_fingerprint(settings.seed, settings.end, settings.days, excluded)
        control = FetchControl(deadline_s=settings.deadline_s, stop_file=settings.stop_file)
        status = "ok"
        error: str | None = None
        rc = 0
        try:
            self._load_or_check_state(fingerprint)
            self._recover_journals()
            if len(self.entries) > settings.sets:
                raise RuntimeError("existing output already has more sets than the requested total")
            used_titles: set[str] = set()
            for entry in self.entries.values():
                used_titles.update(set_entry_titles(entry))
            effective_exclusions = set(excluded) | used_titles

            if len(self.entries) >= settings.sets:
                self._write_final_outputs(settings.seed, settings.end, settings.days, settings.sets)
                self._write_state(fingerprint, "complete")
                return 0

            client = SlowWikiClient(
                cache_dir=settings.cache_dir,
                min_interval=settings.min_interval,
                control=control,
            )
            self.client = client
            timepoints = RL.compute_timepoints(settings.end, settings.days)
            pool = self._collect_pool(client, settings.seed, effective_exclusions)
            print(
                f"[realrev_slow_fetch] candidates={len(pool)} completed={len(self.entries)}/{settings.sets} "
                f"excluded={len(effective_exclusions)}",
                file=sys.stderr,
                flush=True,
            )

            prefetcher = BatchPrefetcher(client, timepoints)
            current_group: list[FR.QualifyingArticle] = []
            next_set_index = len(self.entries) + 1

            for batch_start in range(0, len(pool), BATCH_SIZE):
                if len(self.entries) >= settings.sets:
                    break
                control.check()
                batch = pool[batch_start : batch_start + BATCH_SIZE]
                edited = prefetcher.prepare(batch, timepoints[0])
                for title in batch:
                    if len(self.entries) >= settings.sets:
                        break
                    control.check()
                    self.inspected += 1
                    if title not in edited:
                        continue
                    article = prefetcher.evaluate(title)
                    if article is None:
                        continue

                    current_sum = sum(len(item.claims) for item in current_group)
                    remaining_slots = FR.ARTICLES_PER_SET - len(current_group) - 1
                    if (
                        current_sum + len(article.claims) + remaining_slots * FR.MAX_CLAIMS_PER_ARTICLE
                        < FR.MIN_CLAIMS_PER_SET
                    ):
                        continue

                    current_group.append(article)
                    self.qualified += 1
                    if len(current_group) == FR.ARTICLES_PER_SET:
                        set_name = f"set_{next_set_index:02d}"
                        entry = self._build_and_commit_set(set_name, current_group)
                        self.entries[set_name] = entry
                        current_group = []
                        next_set_index += 1
                        self._write_state(fingerprint, "running")
                        print(
                            f"[realrev_slow_fetch] built {set_name}: {len(entry['claims'])} claims "
                            f"({len(self.entries)}/{settings.sets})",
                            file=sys.stderr,
                            flush=True,
                        )

            if len(self.entries) < settings.sets:
                status = "incomplete"
                error = f"exhausted candidate pool after building {len(self.entries)}/{settings.sets} sets"
                rc = 1
            else:
                self._write_final_outputs(settings.seed, settings.end, settings.days, settings.sets)
                self._write_state(fingerprint, "complete")
        except StopRequested as exc:
            status = "stopped"
            error = str(exc)
            rc = 0
        except DeadlineExceeded as exc:
            status = "deadline"
            error = str(exc)
            rc = 2
        except Exception as exc:  # persist statistics for postmortem, then report failure
            status = "error"
            error = f"{type(exc).__name__}: {exc}"
            rc = 1
            print(f"[realrev_slow_fetch] ERROR {error}", file=sys.stderr, flush=True)
        finally:
            try:
                if status not in {"ok"}:
                    self._write_state(fingerprint, status)
            except Exception:
                pass
            self._write_stats(status, error, control)
        return rc


def parse_args(argv: list[str] | None = None) -> FetchSettings:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True, help="private output directory")
    parser.add_argument("--sets", type=int, required=True, help="total number of sets to build in out-dir")
    parser.add_argument("--seed", type=int, required=True, help="deterministic candidate shuffle seed")
    parser.add_argument(
        "--exclude-from",
        type=Path,
        action="append",
        default=[],
        help="prior manifest.json whose titles are excluded (repeatable)",
    )
    parser.add_argument(
        "--exclude-titles",
        type=Path,
        action="append",
        default=[],
        help="JSON string-list of titles to exclude (repeatable)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="API cache directory (default: sibling realrev_cache of out-dir)",
    )
    parser.add_argument("--min-interval", type=float, default=3.0, help="minimum seconds between API requests")
    parser.add_argument("--deadline-s", type=float, default=0.0, help="deadline in seconds; 0 disables it")
    parser.add_argument("--end", default=DEFAULT_END, help="window end timestamp in ISO-8601 UTC")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="window length in days")
    parser.add_argument(
        "--stop-file",
        type=Path,
        default=None,
        help="STOP file path (default: <out-dir>/STOP)",
    )
    parser.add_argument(
        "--stats-file",
        type=Path,
        default=None,
        help="statistics output path (default: <out-dir>/slow_fetch_stats.json)",
    )
    args = parser.parse_args(argv)
    if args.sets < 1:
        parser.error("--sets must be >= 1")
    if args.min_interval < 0:
        parser.error("--min-interval must be >= 0")
    if args.deadline_s < 0:
        parser.error("--deadline-s must be >= 0")
    out_dir = args.out_dir
    cache_dir = args.cache_dir if args.cache_dir is not None else out_dir.parent / "realrev_cache"
    return FetchSettings(
        out_dir=out_dir,
        sets=args.sets,
        seed=args.seed,
        cache_dir=cache_dir,
        min_interval=args.min_interval,
        deadline_s=args.deadline_s,
        end=args.end,
        days=args.days,
        exclude_from=list(args.exclude_from),
        exclude_titles=list(args.exclude_titles),
        stop_file=args.stop_file if args.stop_file is not None else out_dir / "STOP",
        stats_file=args.stats_file if args.stats_file is not None else out_dir / "slow_fetch_stats.json",
    )


def main(argv: list[str] | None = None) -> int:
    settings = parse_args(argv)
    return ResumableRealrevFetch(settings).run()


if __name__ == "__main__":
    raise SystemExit(main())

"""Network fetcher for pinned English Wikipedia cycle-0 repair materials.

Network policy is deliberately concentrated in this module: only the MediaWiki API
endpoint is contacted, at most one request per second, with a generic User-Agent,
and every response is written to a local cache before use.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

WIKI_API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "vacant-research-materials/0.1 (research; no contact)"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_iso_utc(ts: str) -> datetime:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def canonical_title(title: str) -> str:
    out = str(title).replace("_", " ").strip()
    if not out:
        return out
    return out[0].upper() + out[1:]


def canonical_params(params: dict[str, Any]) -> dict[str, str]:
    full = {str(k): str(v) for k, v in params.items()}
    full.setdefault("format", "json")
    full.setdefault("formatversion", "2")
    return full


def request_digest(params: dict[str, Any]) -> str:
    canonical = json.dumps(
        sorted(canonical_params(params).items()),
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class WikiClient:
    """Polite, rate-limited, cached MediaWiki API client (stdlib only)."""

    def __init__(self, cache_dir: Path, min_interval: float = 1.05, max_retries: int = 5) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._last_request_ts = 0.0
        self.network_requests = 0
        self.cache_hits = 0

    def _cache_path(self, params: dict[str, Any]) -> Path:
        digest = request_digest(params)
        sub = self.cache_dir / digest[:2]
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"{digest}.json"

    def query(self, params: dict[str, Any]) -> dict[str, Any]:
        full_params = canonical_params(params)
        cpath = self._cache_path(full_params)
        if cpath.exists():
            self.cache_hits += 1
            return json.loads(cpath.read_text(encoding="utf-8"))

        qs = urllib.parse.urlencode(sorted(full_params.items()))
        url = f"{WIKI_API_URL}?{qs}"
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        }
        backoff = 2.0
        for attempt in range(self.max_retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last_request_ts)
            if wait > 0:
                time.sleep(wait)
            req = urllib.request.Request(url, headers=headers)
            self._last_request_ts = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read()
                    if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                        raw = gzip.decompress(raw)
                    self.network_requests += 1
                    data = json.loads(raw.decode("utf-8"))
                    tmp = cpath.with_suffix(".tmp")
                    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    tmp.replace(cpath)
                    return data
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    retry_after = exc.headers.get("Retry-After")
                    delay = backoff
                    if retry_after:
                        try:
                            delay = max(delay, float(retry_after))
                        except ValueError:
                            pass
                    print(f"[WikiClient] HTTP {exc.code}; retry in {delay:.1f}s", file=sys.stderr, flush=True)
                    time.sleep(delay)
                    backoff = min(backoff * 2.0, 60.0)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt < self.max_retries:
                    time.sleep(backoff)
                    backoff = min(backoff * 2.0, 60.0)
                    continue
                raise
        raise RuntimeError("exhausted MediaWiki API retries")


def collect_category_members(
    client: WikiClient,
    categories: list[str],
    excluded_titles: set[str],
    seed: int,
) -> tuple[list[str], dict[str, Any]]:
    titles: set[str] = set()
    category_counts: dict[str, int] = {}
    request_hashes: list[str] = []
    for category in categories:
        category_titles: set[str] = set()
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
            request_hashes.append(request_digest(params))
            data = client.query(params)
            for member in data.get("query", {}).get("categorymembers", []):
                if member.get("ns") == 0 and isinstance(member.get("title"), str):
                    category_titles.add(canonical_title(member["title"]))
            cmcontinue = data.get("continue", {}).get("cmcontinue")
            if not cmcontinue:
                break
        category_counts[category] = len(category_titles)
        titles.update(category_titles)
    before = len(titles)
    titles = {t for t in titles if canonical_title(t) not in excluded_titles}
    pool = sorted(titles)
    random.Random(seed).shuffle(pool)
    diagnostics = {
        "category_counts": category_counts,
        "pool_before_exclusion": before,
        "pool_after_exclusion": len(pool),
        "category_request_sha256": sorted(set(request_hashes)),
    }
    return pool, diagnostics


def revisions_at_t0_batch(
    client: WikiClient,
    titles: list[str],
    t0: str,
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Fetch latest revision at or before t0.

    MediaWiki rejects rvstart/rvlimit revision queries for multiple titles, so the
    compatibility batch interface is implemented as deterministic per-title queries.
    The client cache prevents refetching on rerun.
    """
    out: dict[str, dict[str, Any]] = {}
    hashes: dict[str, str] = {}
    for original in titles:
        canon_input = canonical_title(original)
        params: dict[str, Any] = {
            "action": "query",
            "prop": "revisions",
            "titles": original,
            "rvprop": "ids|timestamp|flags",
            "rvstart": t0,
            "rvdir": "older",
            "rvlimit": "1",
        }
        digest = request_digest(params)
        data = client.query(params)
        pages = data.get("query", {}).get("pages", [])
        if not pages:
            continue
        page = pages[0]
        if page.get("missing"):
            continue
        revs = page.get("revisions") or []
        if not revs:
            continue
        rev = revs[0]
        if rev.get("texthidden") or rev.get("suppressed") or rev.get("sha1hidden"):
            continue
        try:
            revid = int(rev.get("revid"))
        except Exception:
            continue
        if revid <= 0 or not rev.get("timestamp"):
            continue
        if parse_iso_utc(str(rev["timestamp"])) > parse_iso_utc(t0):
            continue
        title = canonical_title(str(page.get("title") or canon_input))
        out[canon_input] = {"title": title, "revid": revid, "timestamp": str(rev["timestamp"])}
        hashes[canon_input] = digest
    return out, hashes

def fetch_revision_html(client: WikiClient, revid: int) -> tuple[str | None, str]:
    params: dict[str, Any] = {
        "action": "parse",
        "oldid": str(revid),
        "prop": "text",
        "formatversion": "2",
    }
    digest = request_digest(params)
    data = client.query(params)
    if "error" in data:
        return None, digest
    text = data.get("parse", {}).get("text")
    if not isinstance(text, str):
        return None, digest
    return text, digest


def is_redirect_or_disambig(title: str, raw_html: str) -> bool:
    low_title = title.lower()
    if "(disambiguation)" in low_title:
        return True
    markers = (
        'class="redirectMsg"',
        "redirectText",
        'id="disambigbox"',
        "dmbox-disambig",
        "mw-disambig",
    )
    return any(marker in raw_html for marker in markers)

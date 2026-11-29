"""Offline unit tests for the generalized slow realrev fetcher."""

from __future__ import annotations

import gzip
import json
import sys
import urllib.error
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials import realrev_slow_fetch as RSF  # noqa: E402


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeResponse:
    def __init__(self, payload: dict, *, gzip_encode: bool = False) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.body = gzip.compress(raw) if gzip_encode else raw
        self.headers = {"Content-Encoding": "gzip"} if gzip_encode else {}

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class FakeOpener:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def open(self, request, timeout=0):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def http_error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = {}
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://en.wikipedia.org/w/api.php", code, "error", headers, None)


def make_client(tmp_path: Path, opener: FakeOpener, clock: FakeClock) -> RSF.SlowWikiClient:
    return RSF.SlowWikiClient(
        cache_dir=tmp_path / "cache",
        min_interval=0.0,
        max_retries=30,
        opener=opener,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )


def test_slow_client_honors_retry_after_and_then_uses_cache(tmp_path):
    clock = FakeClock()
    opener = FakeOpener(
        [
            http_error(429, "3"),
            FakeResponse({"ok": True}, gzip_encode=True),
        ]
    )
    client = make_client(tmp_path, opener, clock)

    assert client.query({"action": "query", "titles": "Synthetic"}) == {"ok": True}
    assert clock.sleeps == [3.0]
    assert client.network_requests == 2
    assert client.stats["http_429_count"] == 1
    assert client.stats["retry_after_seconds"] == [3.0]

    opener.outcomes.append(AssertionError("network must not be used for a cache hit"))
    assert client.query({"action": "query", "titles": "Synthetic"}) == {"ok": True}
    assert client.cache_hits == 1
    assert client.network_requests == 2
    assert opener.calls == 2


def test_slow_client_consecutive_429_exponential_backoff_is_capped(tmp_path):
    clock = FakeClock()
    outcomes = [http_error(429) for _ in range(10)] + [FakeResponse({"ok": 1})]
    opener = FakeOpener(outcomes)
    client = make_client(tmp_path, opener, clock)

    assert client.query({"action": "query"}) == {"ok": 1}
    backoff_sleeps = client.stats["sleep_after_429_seconds"]
    assert backoff_sleeps[:4] == [2.0, 4.0, 8.0, 16.0]
    assert backoff_sleeps[-1] == 600.0
    assert max(backoff_sleeps) <= 600.0
    assert sum(clock.sleeps) == sum(backoff_sleeps)
    assert client.stats["max_consecutive_429"] == 10
    assert client.stats["retry_after_seconds"] == [None] * 10


def test_endpoint_validation_rejects_non_wikipedia_host(tmp_path, monkeypatch):
    monkeypatch.setattr(RSF.RL, "WIKI_API_URL", "https://example.invalid/w/api.php")
    with pytest.raises(ValueError, match="en.wikipedia.org"):
        RSF.SlowWikiClient(cache_dir=tmp_path / "cache")


def test_first_infobox_wikitext_balances_nested_templates():
    text = "prefix {{Infobox test|a={{nested|1}}|b=2}} suffix"
    assert RSF.first_infobox_wikitext(text) == "{{Infobox test|a={{nested|1}}|b=2}}"
    assert RSF.first_infobox_wikitext("plain text") is None


def synthetic_article(title: str) -> RSF.FR.QualifyingArticle:
    revisions = [
        {"title": title, "revid": 1000 + index, "timestamp": f"2026-01-{index + 1:02d}T00:00:00Z"}
        for index in range(5)
    ]
    claims = [(f"field_{index}", ["v0", "v0", "v0", "v0", "v1"]) for index in range(5)]
    raw_htmls = ["<html><body><p>synthetic</p></body></html>" for _ in range(5)]
    return RSF.FR.QualifyingArticle(title=title, revisions=revisions, raw_htmls=raw_htmls, claims=claims)


def settings_for(out_dir: Path, cache_dir: Path) -> RSF.FetchSettings:
    return RSF.FetchSettings(
        out_dir=out_dir,
        sets=1,
        seed=7,
        cache_dir=cache_dir,
        min_interval=0.0,
        deadline_s=0.0,
        end="2026-01-05T00:00:00Z",
        days=4,
        exclude_from=[],
        exclude_titles=[],
        stop_file=out_dir / "STOP",
        stats_file=out_dir / "stats.json",
    )


def test_runner_builds_one_set_offline_and_rerun_is_a_noop(tmp_path, monkeypatch):
    titles = [f"t{index:03d}" for index in range(3)]

    def fake_pool(self, client, seed, excluded):
        return titles

    def fake_prepare(self, batch, t0):
        return set(batch)

    def fake_evaluate(self, title):
        return synthetic_article(title)

    monkeypatch.setattr(RSF.ResumableRealrevFetch, "_collect_pool", fake_pool)
    monkeypatch.setattr(RSF.BatchPrefetcher, "prepare", fake_prepare)
    monkeypatch.setattr(RSF.BatchPrefetcher, "evaluate", fake_evaluate)

    out_dir = tmp_path / "out"
    settings = settings_for(out_dir, tmp_path / "cache")
    assert RSF.ResumableRealrevFetch(settings).run() == 0

    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["n_sets"] == 1
    assert len(manifest["sets"][0]["claims"]) == 15
    assert (out_dir / "sets" / "set_01" / "template.md").is_file()
    stats = json.loads((out_dir / "stats.json").read_text(encoding="utf-8"))
    assert stats["status"] == "ok"
    assert stats["network_requests"] == 0
    assert stats["completed_sets"] == 1

    # A same-configuration rerun recovers the journal and returns before any
    # candidate evaluation.  The counters therefore remain zero and the final
    # manifest is accepted as identical rather than overwritten.
    rerun = RSF.ResumableRealrevFetch(settings)
    assert rerun.run() == 0
    rerun_stats = json.loads((out_dir / "stats.json").read_text(encoding="utf-8"))
    assert rerun_stats["inspected_candidates_this_run"] == 0
    assert rerun_stats["completed_sets"] == 1


def test_journal_recovery_excludes_completed_titles_from_pool(tmp_path, monkeypatch):
    out_dir = tmp_path / "out"
    final_set = out_dir / "sets" / "set_01"
    final_set.mkdir(parents=True)
    entry = {
        "set": "set_01",
        "pages": ["a.html"],
        "claims": [{"entity": "used synthetic title"}],
        "revisions": [
            {"a.html": {"title": "used synthetic title", "revid": 1, "timestamp": "2026-01-01T00:00:00Z"}}
            for _ in range(5)
        ],
        "page_sha256": [{"a.html": "0" * 64} for _ in range(5)],
    }
    settings = settings_for(out_dir, tmp_path / "cache")
    runner = RSF.ResumableRealrevFetch(settings)
    RSF.atomic_write_json(
        runner._journal_path("set_01"),
        {"schema": RSF.JOURNAL_SCHEMA, "set": "set_01", "entry": entry},
    )
    runner._recover_journals()
    assert sorted(runner.entries) == ["set_01"]
    assert RSF.set_entry_titles(runner.entries["set_01"]) == {"Used synthetic title"}


def test_stop_file_gracefully_stops_and_same_outdir_can_resume(tmp_path, monkeypatch):
    titles = [f"t{index:03d}" for index in range(3)]
    out_dir = tmp_path / "out"
    settings = settings_for(out_dir, tmp_path / "cache")
    evaluations: list[str] = []

    def fake_pool(self, client, seed, excluded):
        return titles

    def fake_prepare(self, batch, t0):
        return set(batch)

    def fake_evaluate(self, title):
        evaluations.append(title)
        if len(evaluations) == 1:
            settings.stop_file.write_text("stop\n", encoding="utf-8")
        return synthetic_article(title)

    monkeypatch.setattr(RSF.ResumableRealrevFetch, "_collect_pool", fake_pool)
    monkeypatch.setattr(RSF.BatchPrefetcher, "prepare", fake_prepare)
    monkeypatch.setattr(RSF.BatchPrefetcher, "evaluate", fake_evaluate)

    assert RSF.ResumableRealrevFetch(settings).run() == 0
    stats = json.loads((out_dir / "stats.json").read_text(encoding="utf-8"))
    assert stats["status"] == "stopped"
    assert not (out_dir / "manifest.json").exists()

    settings.stop_file.unlink()
    assert RSF.ResumableRealrevFetch(settings).run() == 0
    stats = json.loads((out_dir / "stats.json").read_text(encoding="utf-8"))
    assert stats["status"] == "ok"
    assert json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))["n_sets"] == 1

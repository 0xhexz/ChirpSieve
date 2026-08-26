"""Unit tests for core/cache_manager.py.

Uses an in-memory SQLite database only (never real file paths). A single shared
:memory: connection is injected via monkeypatching _connect so that all calls in a
test see the same database.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

from core import cache_manager
from core.data_models import NormalizedTweet


@pytest.fixture
def mem_db(monkeypatch):
    """Provide a shared in-memory SQLite connection for all cache_manager calls."""
    import sqlite3

    conn = sqlite3.connect(":memory:")

    @contextmanager
    def _fake_connect():
        # Yield the shared connection without closing it between calls.
        yield conn

    monkeypatch.setattr(cache_manager, "_connect", _fake_connect)
    cache_manager.initialize_db()
    yield conn
    conn.close()


def _tweet(tweet_id="1", **overrides) -> NormalizedTweet:
    data = dict(
        tweet_id=tweet_id,
        author_name="John Doe",
        author_handle="john_doe",
        author_followers=5000,
        content="Looking for someone to build a custom AI workflow.",
        created_at=datetime(2026, 8, 24, 10, 0, 0),
        likes=10,
        retweets=2,
        tweet_url=f"https://twitter.com/john_doe/status/{tweet_id}",
        source="twtapi",
        relevance_score=88,
        intent_label="seeking_help",
        reasoning="High intent",
    )
    data.update(overrides)
    return NormalizedTweet(**data)


# --------------------------------------------------------------------------- #
# get_cache_key
# --------------------------------------------------------------------------- #
def test_get_cache_key_is_sha256_hex():
    key = cache_manager.get_cache_key("hello")
    # SHA-256 hex digest is 64 chars; known value for "hello"
    assert len(key) == 64
    assert key == (
        "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    )


def test_get_cache_key_differs_per_query():
    assert cache_manager.get_cache_key("a") != cache_manager.get_cache_key("b")


# --------------------------------------------------------------------------- #
# initialize_db — idempotent
# --------------------------------------------------------------------------- #
def test_initialize_db_idempotent(mem_db):
    # Calling again must not raise and tables should exist.
    cache_manager.initialize_db()
    tables = {
        row[0]
        for row in mem_db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    assert {"search_cache", "saved_leads"}.issubset(tables)


# --------------------------------------------------------------------------- #
# save_results / get_cached_results — hit, miss, TTL
# --------------------------------------------------------------------------- #
def test_cache_miss_returns_none(mem_db):
    assert cache_manager.get_cached_results("never stored") is None


def test_cache_hit_roundtrip(mem_db):
    tweets = [_tweet("1"), _tweet("2")]
    cache_manager.save_results("my query", tweets)
    cached = cache_manager.get_cached_results("my query")
    assert cached is not None
    assert [t.tweet_id for t in cached] == ["1", "2"]
    assert cached[0].relevance_score == 88
    assert cached[0].reasoning == "High intent"
    assert isinstance(cached[0], NormalizedTweet)


def test_results_permanent_no_expiry(mem_db):
    """Search history is permanent: rows never expire on their own
    (docs/PROJECT_DECISIONS.md 2026-08-25 — TTL removed)."""
    cache_manager.save_results("old query", [_tweet("1")])
    # Even a row stamped far in the past must still be returned.
    mem_db.execute(
        "UPDATE search_cache SET created_at = ? WHERE query_text = 'old query'",
        ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),),
    )
    mem_db.commit()
    cached = cache_manager.get_cached_results("old query")
    assert cached is not None
    assert [t.tweet_id for t in cached] == ["1"]


def test_service_description_is_part_of_identity(mem_db):
    """Same prompt with a different offering is a DIFFERENT stored search."""
    cache_manager.save_results("video leads", [_tweet("1")], service_description="editing")
    cache_manager.save_results("video leads", [_tweet("2")], service_description="thumbnails")

    as_editing = cache_manager.get_cached_results("video leads", "editing")
    as_thumbs = cache_manager.get_cached_results("video leads", "thumbnails")

    assert [t.tweet_id for t in as_editing] == ["1"]
    assert [t.tweet_id for t in as_thumbs] == ["2"]


def test_list_load_delete_clear_roundtrip(mem_db):
    cache_manager.save_results("alpha", [_tweet("1")], session_id="s1")
    cache_manager.save_results("beta", [_tweet("2"), _tweet("3")], session_id="s2")

    all_rows = cache_manager.list_searches()
    assert len(all_rows) == 2
    # newest first
    assert all_rows[0]["query_text"] in ("alpha", "beta")
    beta = next(r for r in all_rows if r["query_text"] == "beta")
    assert beta["n_results"] == 2

    only_s1 = cache_manager.list_searches(session_id="s1")
    assert [r["query_text"] for r in only_s1] == ["alpha"]

    qh = beta["query_hash"]
    loaded = cache_manager.load_search(qh)
    assert [t.tweet_id for t in loaded] == ["2", "3"]

    assert cache_manager.delete_search(qh) is True
    assert cache_manager.load_search(qh) is None
    assert len(cache_manager.list_searches()) == 1

    assert cache_manager.clear_all_searches() == 1
    assert cache_manager.list_searches() == []


def test_save_results_overwrites_same_query(mem_db):
    cache_manager.save_results("dup", [_tweet("1")])
    cache_manager.save_results("dup", [_tweet("2"), _tweet("3")])
    cached = cache_manager.get_cached_results("dup")
    assert [t.tweet_id for t in cached] == ["2", "3"]
    count = mem_db.execute("SELECT COUNT(*) FROM search_cache").fetchone()[0]
    assert count == 1  # replaced, not duplicated


# --------------------------------------------------------------------------- #
# save_lead / get_saved_leads
# --------------------------------------------------------------------------- #
def test_save_and_get_saved_leads(mem_db):
    cache_manager.save_lead(_tweet("10"), "q1")
    cache_manager.save_lead(_tweet("11"), "q2")
    leads = cache_manager.get_saved_leads()
    assert {t.tweet_id for t in leads} == {"10", "11"}
    assert all(isinstance(t, NormalizedTweet) for t in leads)


def test_save_lead_is_idempotent_per_tweet_id(mem_db):
    cache_manager.save_lead(_tweet("10"), "q1")
    cache_manager.save_lead(_tweet("10"), "q1")  # duplicate ignored
    leads = cache_manager.get_saved_leads()
    assert len(leads) == 1


def test_get_saved_leads_empty(mem_db):
    assert cache_manager.get_saved_leads() == []



def test_legacy_ttl_schema_is_migrated(monkeypatch):
    """A pre-v2 DB (expires_at column) is transparently migrated on startup."""
    import sqlite3
    from contextlib import contextmanager

    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE search_cache (
            query_hash TEXT PRIMARY KEY,
            query_text TEXT NOT NULL,
            results    TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )
    conn.commit()

    @contextmanager
    def _fake_connect():
        yield conn

    monkeypatch.setattr(cache_manager, "_connect", _fake_connect)
    cache_manager.initialize_db()

    cols = {r[1] for r in conn.execute("PRAGMA table_info(search_cache)").fetchall()}
    assert "session_id" in cols and "service_description" in cols
    assert "expires_at" not in cols

    # The new schema is fully usable right after migration.
    assert cache_manager.save_results("post-migration", [_tweet("9")]) is True
    cached = cache_manager.get_cached_results("post-migration")
    assert [t.tweet_id for t in cached] == ["9"]
    conn.close()


def test_delete_saved_lead_roundtrip(mem_db):
    from core.cache_manager import delete_saved_lead, get_saved_leads, save_lead

    t = _tweet("77")
    save_lead(t, "test query")
    assert len(get_saved_leads()) == 1
    assert delete_saved_lead("77") is True
    assert get_saved_leads() == []
    assert delete_saved_lead("77") is False  # idempotent second call

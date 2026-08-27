"""Tests for Gap 1 — Real-Time Monitor mode, MULTI-MONITOR architecture.

Covers:
- the DB-backed monitor lifecycle (create / update / pause / resume / delete),
- the refresh bookkeeping that keeps each run cheap (seen-ids merge, counters,
  next-run scheduling) and off the Search-History path (save=False),
- the TwtAPI monthly-cost estimate (aggregate warning),
- Telegram card formatting + delivery (HTTP mocked).

The monitor-engine fragment itself (app.py) is browser behavior and is
verified with AppTest + the acceptance checklist.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from core import cache_manager, monitor_manager as mm, telegram_bot
from core.data_models import NormalizedTweet


@pytest.fixture
def mem_db(monkeypatch):
    """Shared in-memory SQLite for all cache/monitor calls in a test."""
    conn = sqlite3.connect(":memory:")

    @contextmanager
    def _fake_connect():
        yield conn

    monkeypatch.setattr(cache_manager, "_connect", _fake_connect)
    cache_manager.initialize_db()
    yield conn
    conn.close()


def _tweet(tweet_id: str, created_at=None) -> NormalizedTweet:
    return NormalizedTweet(
        tweet_id=tweet_id,
        author_name="A",
        author_handle="a",
        author_followers=10,
        content=f"tweet {tweet_id}",
        created_at=created_at or datetime(2026, 8, 27, 10, 0, 0, tzinfo=timezone.utc),
        likes=0,
        retweets=0,
        tweet_url=f"u/{tweet_id}",
        source="twtapi",
    )


def _make(interval_s=1800, **kw) -> dict:
    inputs = {"prompt": "video editor", "service": "editing",
              "timeframe": "7d", "custom_start": None, "custom_end": None,
              "keyword_mode": False}
    return mm.create_monitor("my monitor", inputs, interval_s, **kw)


# ------------------------------------------------------------------ lifecycle


def test_create_monitor_persists(mem_db):
    m = _make()
    got = cache_manager.get_monitor(m["monitor_id"])
    assert got["name"] == "my monitor"
    assert got["inputs"]["prompt"] == "video editor"
    assert got["seen_ids"] == []
    assert got["next_run"] == 0  # refresh on the first engine tick


def test_update_preserves_seen_and_reschedules(mem_db):
    m = _make()
    cache_manager.save_monitor({**m, "seen_ids": ["1", "2"]})
    updated = mm.update_monitor(m["monitor_id"], interval_s=3600, name="renamed")
    assert updated["name"] == "renamed"
    assert updated["interval_s"] == 3600
    assert updated["seen_ids"] == ["1", "2"]  # never re-deliver old tweets
    assert updated["next_run"] > 0  # rescheduled from the new interval


def test_pause_resume_delete(mem_db):
    m = _make()
    mm.pause_monitor(m["monitor_id"])
    assert cache_manager.get_monitor(m["monitor_id"])["paused"] is True
    mm.resume_monitor(m["monitor_id"])
    assert cache_manager.get_monitor(m["monitor_id"])["paused"] is False
    assert mm.delete_monitor(m["monitor_id"]) is True
    assert cache_manager.get_monitor(m["monitor_id"]) is None


# ------------------------------------------------------------- refresh engine


def test_due_monitors_skips_paused_and_future(mem_db):
    a = _make()  # next_run=0 -> due
    b = _make()
    mm.pause_monitor(b["monitor_id"])
    c = _make()
    cache_manager.save_monitor({**c, "next_run": 10 ** 12})  # far future

    due = mm.due_monitors(cache_manager.get_monitors(), now=999999)
    ids = {m["monitor_id"] for m in due}
    assert a["monitor_id"] in ids
    assert b["monitor_id"] not in ids  # paused
    assert c["monitor_id"] not in ids  # not due


def test_apply_refresh_results_merges_seen_and_advances(mem_db):
    m = _make()
    t1 = _tweet("1")
    t2 = _tweet("2")
    mm.apply_refresh_results(m["monitor_id"], [t1, t2], now=1_000_000)
    got = cache_manager.get_monitor(m["monitor_id"])
    assert got["seen_ids"] == ["1", "2"]
    assert got["new_count"] == 2
    assert got["next_run"] == 1_000_000 + 1800
    assert got["last_refresh"] is not None

    # Second refresh with an overlap + one brand-new tweet.
    t3 = _tweet("3")
    mm.apply_refresh_results(m["monitor_id"], [t1, t3], now=1_001_800)
    got = cache_manager.get_monitor(m["monitor_id"])
    assert got["new_count"] == 3
    assert got["seen_ids"] == ["1", "2", "3"]
    assert got["next_run"] == 1_001_800 + 1800


def test_apply_refresh_stores_latest_tweets_for_view_feed(mem_db):
    m = _make()
    mm.apply_refresh_results(m["monitor_id"], [_tweet(f"t{i}") for i in range(3)], now=1)
    got = cache_manager.get_monitor(m["monitor_id"])
    restored = mm.tweets_from_json(got["last_new_tweets"])
    assert [t.tweet_id for t in restored] == ["t0", "t1", "t2"]


def test_apply_refresh_missing_monitor_returns_none(mem_db):
    assert mm.apply_refresh_results("nope", [_tweet("1")], now=1) is None


# -------------------------------------------------------------------- cost


def test_monthly_calls_and_aggregate(mem_db):
    assert mm.monthly_calls(1800) == 1440   # 30 min
    assert mm.monthly_calls(21600) == 120   # 6 hours
    a = _make(interval_s=3600)              # 720/mo
    b = _make(interval_s=21600)             # 120/mo
    mm.pause_monitor(b["monitor_id"])       # paused -> excluded
    assert mm.aggregate_monthly_calls(cache_manager.get_monitors()) == 720
    assert a["monitor_id"]  # keep the reference alive


# ------------------------------------------------------------------ telegram


def test_format_tweet_card_escapes_and_links():
    t = _tweet("9")
    t.relevance_score = 88
    card = telegram_bot.format_tweet_card(t)
    assert "<b>🆕 A</b>" in card
    assert "@a" in card
    assert "88/100" in card
    assert "u/9" in card  # link present


@patch("core.telegram_bot._send_message", return_value=True)
def test_send_tweet_to_all(mock_send, mem_db, monkeypatch):
    monkeypatch.setattr(telegram_bot.settings, "TG_BOT_TOKEN", "tok:abc")
    cache_manager.add_tg_user("111", "me")
    cache_manager.add_tg_user("222", "client")
    sent = telegram_bot.send_tweet_to_all([_tweet("1"), _tweet("2")],
                                          ["111", "222"])
    assert sent == 4  # 2 tweets x 2 recipients
    assert mock_send.call_count == 4


@patch("core.telegram_bot._send_message", return_value=False)
def test_send_tweet_to_all_logs_failures_without_raising(mock_send, mem_db, monkeypatch):
    monkeypatch.setattr(telegram_bot.settings, "TG_BOT_TOKEN", "tok:abc")
    sent = telegram_bot.send_tweet_to_all([_tweet("1")], ["111"])
    assert sent == 0  # failed sends counted as not delivered, no crash


def test_is_configured_reads_env(monkeypatch):
    monkeypatch.setattr(telegram_bot.settings, "TG_BOT_TOKEN", "tok:abc")
    assert telegram_bot.is_configured() is True
    monkeypatch.setattr(telegram_bot.settings, "TG_BOT_TOKEN", "")
    assert telegram_bot.is_configured() is False


# --------------------------------------------------- process_query cost guards


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
def test_process_query_skip_tweet_ids_only_scores_new(mock_fetch, mock_classify, mock_save):
    from core.query_processor import build_keyword_structured_query, process_query

    t1, t2 = _tweet("1"), _tweet("2")
    mock_fetch.return_value = [t1, t2]
    mock_classify.return_value = [t2]

    sq = build_keyword_structured_query("video editor")
    result = process_query("video editor", "svc", structured_query=sq,
                           skip_tweet_ids={"1"})
    assert result == [t2]
    assert mock_classify.call_args.args[0] == [t2]
    mock_save.assert_called_once()  # default path still saves


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
def test_process_query_monitor_refresh_does_not_save(mock_fetch, mock_classify, mock_save):
    from core.query_processor import build_keyword_structured_query, process_query

    t1 = _tweet("1")
    mock_fetch.return_value = [t1]
    mock_classify.return_value = [t1]
    sq = build_keyword_structured_query("video editor")
    result = process_query("video editor", "svc", structured_query=sq,
                           skip_tweet_ids=set(), save=False)
    assert result == [t1]
    mock_save.assert_not_called()


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
def test_process_query_all_seen_returns_empty_without_llm(mock_fetch, mock_classify, mock_save):
    from core.query_processor import build_keyword_structured_query, process_query

    t1 = _tweet("1")
    mock_fetch.return_value = [t1]
    sq = build_keyword_structured_query("video editor")
    result = process_query("video editor", "svc", structured_query=sq,
                           skip_tweet_ids={"1"}, save=False)
    assert result == []
    mock_classify.assert_not_called()
    mock_save.assert_not_called()

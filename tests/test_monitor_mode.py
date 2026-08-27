"""Tests for Gap 1 — Real-Time Monitor mode (docs/DEEP_RESEARCH_MONITOR_MODE.md).

Covers the app-layer merge helper (monitor refresh → feed), the countdown
format, and the process_query cost guards (skip_tweet_ids + save=False) that
make a refresh cheap. The fragment lifecycle itself (monitor bar ticking) is
browser behavior and is verified manually per the acceptance checklist.
"""

from datetime import datetime, timedelta, timezone

import pytest
from unittest.mock import patch

from app import _fmt_countdown, _merge_new_tweets
from core.data_models import NormalizedTweet
from core.query_processor import build_keyword_structured_query, process_query


def _tweet(tweet_id: str, created_at: datetime) -> NormalizedTweet:
    return NormalizedTweet(
        tweet_id=tweet_id,
        author_name="A",
        author_handle="a",
        author_followers=10,
        content=f"tweet {tweet_id}",
        created_at=created_at,
        likes=0,
        retweets=0,
        tweet_url=f"u/{tweet_id}",
        source="twtapi",
    )


# ---------------------------------------------------------------- merge helper


def test_merge_new_tweets_prepends_and_dedups():
    t1 = _tweet("1", datetime(2026, 8, 27, 10, 0, 0, tzinfo=timezone.utc))
    t2 = _tweet("2", datetime(2026, 8, 27, 9, 0, 0, tzinfo=timezone.utc))
    t3 = _tweet("3", datetime(2026, 8, 27, 11, 0, 0, tzinfo=timezone.utc))

    merged, new_ids = _merge_new_tweets(old=[t1, t2], new=[t3])

    # Newest first, t1 (seen in old) kept exactly once despite appearing in new.
    assert [t.tweet_id for t in merged] == ["3", "1", "2"]
    assert new_ids == {"3"}


def test_merge_new_tweets_handles_empty_sides():
    t1 = _tweet("1", datetime(2026, 8, 27, 10, 0, 0, tzinfo=timezone.utc))
    merged, new_ids = _merge_new_tweets(old=[t1], new=[])
    assert [t.tweet_id for t in merged] == ["1"]
    assert new_ids == set()

    merged2, new_ids2 = _merge_new_tweets(old=[], new=[t1])
    assert [t.tweet_id for t in merged2] == ["1"]
    assert new_ids2 == {"1"}


def test_merge_new_tweets_no_duplicate_on_refresh_overlap():
    """A tweet returned twice (old + new) must appear exactly once."""
    t1 = _tweet("1", datetime(2026, 8, 27, 10, 0, 0, tzinfo=timezone.utc))
    merged, new_ids = _merge_new_tweets(old=[t1], new=[t1])
    assert len(merged) == 1
    assert new_ids == {"1"}


# --------------------------------------------------------------- countdown fmt


def test_fmt_countdown():
    assert _fmt_countdown(95) == "1:35"
    assert _fmt_countdown(3661) == "1:01:01"
    assert _fmt_countdown(0) == "0:00"
    assert _fmt_countdown(-5) == "0:00"  # overdue → clamp


# ------------------------------------------------------- process_query guards


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
def test_process_query_skip_tweet_ids_only_scores_new(
    mock_fetch, mock_classify, mock_save
):
    """Monitor refresh: tweets already classified are dropped BEFORE the LLM —
    the essential cost guard (every fetched tweet costs one LLM call)."""
    t1 = _tweet("1", datetime(2026, 8, 27, 10, 0, 0, tzinfo=timezone.utc))
    t2 = _tweet("2", datetime(2026, 8, 27, 11, 0, 0, tzinfo=timezone.utc))
    mock_fetch.return_value = [t1, t2]
    mock_classify.return_value = [t2]  # LLM only ever sees the unseen tweet

    sq = build_keyword_structured_query("video editor")
    result = process_query(
        "video editor", "svc", structured_query=sq,
        skip_tweet_ids={"1"},
    )

    assert result == [t2]
    mock_fetch.assert_called_once()
    # classify_and_score received ONLY the unseen tweet.
    assert mock_classify.call_args.args[0] == [t2]
    # save still happens by default (initial search path unaffected).
    mock_save.assert_called_once()


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
def test_process_query_monitor_refresh_does_not_save(mock_fetch, mock_classify, mock_save):
    """save=False (monitor refresh): the history row written by the initial
    search must not be overwritten with just the increment."""
    t1 = _tweet("1", datetime(2026, 8, 27, 10, 0, 0, tzinfo=timezone.utc))
    mock_fetch.return_value = [t1]
    mock_classify.return_value = [t1]

    sq = build_keyword_structured_query("video editor")
    result = process_query(
        "video editor", "svc", structured_query=sq,
        skip_tweet_ids=set(), save=False,
    )

    assert result == [t1]
    mock_save.assert_not_called()


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
def test_process_query_all_seen_returns_empty_without_llm(
    mock_fetch, mock_classify, mock_save
):
    """No new tweets since the last refresh → return [] and never touch the LLM."""
    t1 = _tweet("1", datetime(2026, 8, 27, 10, 0, 0, tzinfo=timezone.utc))
    mock_fetch.return_value = [t1]

    sq = build_keyword_structured_query("video editor")
    result = process_query(
        "video editor", "svc", structured_query=sq,
        skip_tweet_ids={"1"}, save=False,
    )

    assert result == []
    mock_classify.assert_not_called()  # no LLM spend on an empty refresh
    mock_save.assert_not_called()

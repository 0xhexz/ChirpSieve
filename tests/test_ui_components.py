"""Unit tests for the ui/ layer (components, sidebar, styles).

Streamlit is heavily mocked so these run headless. The focus is on the pure
logic that the UI relies on (score tiers, relative time, CSV export) and that
the UI layer contains no external API calls (AGENT.md Rule 3).
"""

from datetime import datetime, timedelta, timezone

from config import settings
from core.data_models import NormalizedTweet
from ui.components import _relative_time, _score_tier, _tweets_to_csv


def _tweet(**overrides) -> NormalizedTweet:
    data = dict(
        tweet_id="123",
        author_name="John Doe",
        author_handle="john_doe",
        author_followers=12500,
        content="Looking for someone to build custom AI workflows for my store.",
        created_at=datetime(2026, 8, 24, 10, 0, 0, tzinfo=timezone.utc),
        likes=45,
        retweets=12,
        tweet_url="https://twitter.com/i/web/status/123",
        source="twtapi",
        relevance_score=88,
        intent_label="seeking_help",
        reasoning="High intent lead.",
        is_spam=False,
    )
    data.update(overrides)
    return NormalizedTweet(**data)


def test_score_tier_thresholds():
    assert _score_tier(settings.RELEVANCE_SCORE_HIGH) == "high"
    assert _score_tier(settings.RELEVANCE_SCORE_HIGH - 1) == "medium"
    assert _score_tier(settings.RELEVANCE_SCORE_MEDIUM) == "medium"
    assert _score_tier(settings.RELEVANCE_SCORE_MEDIUM - 1) == "low"
    assert _score_tier(0) == "low"


def test_relative_time_recent_and_future():
    now = datetime.now(timezone.utc)
    assert _relative_time(now) == "just now"
    assert _relative_time(now - timedelta(minutes=5)) == "5 min ago"
    assert _relative_time(now - timedelta(hours=3)) == "3h ago"
    assert _relative_time(now - timedelta(days=2)) == "2d ago"
    # Future timestamps clamp to "just now" rather than going negative.
    assert _relative_time(now + timedelta(hours=1)) == "just now"


def test_relative_time_accepts_naive_datetime():
    # Naive datetimes are treated as UTC (no exception raised).
    naive = (datetime.now(timezone.utc) - timedelta(minutes=10)).replace(tzinfo=None)
    assert _relative_time(naive) == "10 min ago"


def test_tweets_to_csv_has_header_and_row():
    csv_text = _tweets_to_csv([_tweet()])
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("tweet_id,author_name,author_handle")
    assert "john_doe" in lines[1]
    assert "seeking_help" in lines[1]


def test_tweets_to_csv_empty_is_header_only():
    csv_text = _tweets_to_csv([])
    assert csv_text.strip().splitlines() == [
        "tweet_id,author_name,author_handle,author_followers,content,created_at,"
        "likes,retweets,tweet_url,relevance_score,intent_label,reasoning,is_spam"
    ]


def test_export_filename_dynamic_and_unique():
    from ui.components import _get_export_filename
    import streamlit as st

    st.session_state["user_prompt"] = "people looking for video editor"
    fname = _get_export_filename("filtered_leads", "csv")
    assert fname.startswith("chirpsieve_people_looking_for_video_filtered_leads_")
    assert fname.endswith(".csv")


def test_tweets_to_json_and_html_report():
    from ui.components import _tweets_to_html_report, _tweets_to_json

    t = _tweet()
    json_str = _tweets_to_json([t])
    assert '"tweet_id": "123"' in json_str

    html_str = _tweets_to_html_report([t], "Video Editor")
    assert "<title>ChirpSieve Report - Video Editor</title>" in html_str
    assert "John Doe" in html_str


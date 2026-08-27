"""Unit tests for core/twitter_fetcher.py.

External HTTP is fully mocked via requests.get — no network calls are made.
"""

from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
import requests

from core.data_models import NormalizedTweet, StructuredQuery
from core.twitter_fetcher import (
    build_query_string,
    fetch_for_query,
    fetch_tweets_twtapi,
    normalize_twtapi_response,
)


# --------------------------------------------------------------------------- #
# build_query_string
# --------------------------------------------------------------------------- #
def _sq(**overrides) -> StructuredQuery:
    data = dict(
        keywords="looking for AI video creator",
        alternative_queries=["need AI UGC", "hire AI video"],
        hashtags=["#AIvideo", "UGC"],
        exclude_terms=["I make", "-DM"],
        intent_description="People seeking an AI video creator",
    )
    data.update(overrides)
    return StructuredQuery(**data)


def test_build_query_string_or_joins_and_appends_flags():
    q = build_query_string(_sq())
    assert " OR " in q
    assert "looking for AI video creator" in q
    assert "need AI UGC" in q
    assert q.endswith("-is:retweet lang:en")


def test_build_query_string_normalizes_hashtags_and_exclusions():
    q = build_query_string(_sq())
    assert "#AIvideo" in q
    assert "#UGC" in q  # bare 'UGC' gets a leading '#'
    assert "-DM" in q  # already-prefixed exclusion preserved (not doubled)
    assert "--DM" not in q


def test_build_query_string_single_phrase_no_or():
    q = build_query_string(_sq(keywords="hire AI dev", alternative_queries=[]))
    assert " OR " not in q
    assert "hire AI dev" in q
    assert q.endswith("-is:retweet lang:en")


def test_build_query_string_skips_empty_entries():
    q = build_query_string(
        _sq(alternative_queries=["", "  "], hashtags=[""], exclude_terms=["  "])
    )
    assert " OR " not in q  # empty alts dropped -> single phrase
    assert q.endswith("-is:retweet lang:en")


# --------------------------------------------------------------------------- #
# fetch_tweets_twtapi — happy path + error paths
# --------------------------------------------------------------------------- #
@patch("core.twitter_fetcher.requests.get")
def test_fetch_success_returns_data(mock_get):
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"data": [{"id": "1"}, {"id": "2"}]}
    mock_get.return_value = mock_resp

    result = fetch_tweets_twtapi("query", max_results=10)
    assert result == [{"id": "1"}, {"id": "2"}]
    _, kwargs = mock_get.call_args
    assert kwargs["params"]["max_results"] == 10
    assert kwargs["params"]["sort"] == "recency"
    assert kwargs["timeout"] == 10


@patch("core.twitter_fetcher.requests.get")
def test_fetch_missing_data_key_returns_empty(mock_get):
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {}
    mock_get.return_value = mock_resp
    assert fetch_tweets_twtapi("q") == []


def _http_error(status_code):
    resp = MagicMock()
    resp.status_code = status_code
    return requests.exceptions.HTTPError(response=resp)


@patch("core.twitter_fetcher.requests.get")
def test_fetch_429_rate_limit_returns_empty(mock_get, caplog):
    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = _http_error(429)
    mock_get.return_value = mock_resp
    with caplog.at_level("WARNING"):
        assert fetch_tweets_twtapi("q") == []
    assert any("429" in r.message for r in caplog.records)


@patch("core.twitter_fetcher.requests.get")
def test_fetch_401_raises_search_error(mock_get, caplog):
    from core.errors import SearchError

    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = _http_error(401)
    mock_get.return_value = mock_resp
    with caplog.at_level("ERROR"), pytest.raises(SearchError) as ei:
        fetch_tweets_twtapi("q")
    assert ei.value.stage == "fetch"
    assert any("401" in r.message for r in caplog.records)


@patch("core.twitter_fetcher.requests.get")
def test_fetch_other_http_error_returns_empty(mock_get):
    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = _http_error(500)
    mock_get.return_value = mock_resp
    assert fetch_tweets_twtapi("q") == []


@patch("core.twitter_fetcher.requests.get")
def test_fetch_connection_error_raises_search_error(mock_get):
    from core.errors import SearchError

    mock_get.side_effect = requests.exceptions.ConnectionError("down")
    with pytest.raises(SearchError) as ei:
        fetch_tweets_twtapi("q")
    assert ei.value.stage == "fetch"


@patch("core.twitter_fetcher.requests.get")
def test_fetch_timeout_returns_empty(mock_get):
    mock_get.side_effect = requests.exceptions.Timeout()
    assert fetch_tweets_twtapi("q") == []


@patch("core.twitter_fetcher.requests.get")
def test_fetch_unexpected_error_returns_empty(mock_get):
    mock_get.side_effect = ValueError("boom")
    assert fetch_tweets_twtapi("q") == []



# --------------------------------------------------------------------------- #
# normalize_twtapi_response
# --------------------------------------------------------------------------- #
def test_normalize_populates_all_fields_source_twtapi():
    raw = [
        {
            "id": "123",
            "text": "Looking for an AI automation freelancer for my store.",
            "created_at": "2026-08-24T10:00:00Z",
            "like_count": 45,
            "retweet_count": 12,
            "url": "https://twitter.com/john_doe/status/123",
            "author": {
                "name": "John Doe",
                "username": "john_doe",
                "followers_count": 12500,
            },
        }
    ]
    tweets = normalize_twtapi_response(raw)
    assert len(tweets) == 1
    t = tweets[0]
    assert isinstance(t, NormalizedTweet)
    assert t.tweet_id == "123"
    assert t.author_name == "John Doe"
    assert t.author_handle == "john_doe"
    assert t.author_followers == 12500
    assert t.content.startswith("Looking for")
    assert isinstance(t.created_at, datetime)
    assert t.likes == 45
    assert t.retweets == 12
    assert t.tweet_url == "https://twitter.com/john_doe/status/123"
    assert t.source == "twtapi"


def test_normalize_handles_alternate_key_variants():
    raw = [
        {
            "tweet_id": "999",
            "full_text": "Need someone to build a custom AI workflow, recommendations?",
            "createdAt": "Wed Aug 24 10:00:00 +0000 2026",
            "likes": 3,
            "retweets": 1,
            "user": {
                "display_name": "Jane",
                "screen_name": "@jane_ai",
                "followers": 320,
            },
        }
    ]
    tweets = normalize_twtapi_response(raw)
    assert len(tweets) == 1
    t = tweets[0]
    assert t.tweet_id == "999"
    assert t.author_handle == "jane_ai"  # leading @ stripped
    assert t.author_followers == 320
    assert t.tweet_url == "https://twitter.com/jane_ai/status/999"


def test_normalize_missing_fields_use_defaults():
    tweets = normalize_twtapi_response([{"id": "5"}])
    assert len(tweets) == 1
    t = tweets[0]
    assert t.tweet_id == "5"
    assert t.author_followers == 0
    assert t.likes == 0
    assert t.retweets == 0
    assert isinstance(t.created_at, datetime)
    assert t.tweet_url == "https://twitter.com/i/web/status/5"


def test_normalize_empty_list_returns_empty():
    assert normalize_twtapi_response([]) == []


def test_normalize_skips_malformed_record():
    tweets = normalize_twtapi_response([{"id": "1", "text": "ok"}, "not-a-dict"])
    assert len(tweets) == 1
    assert tweets[0].tweet_id == "1"


# --------------------------------------------------------------------------- #
# fetch_for_query — TwtAPI fetch + normalize
# --------------------------------------------------------------------------- #
@patch("core.twitter_fetcher.fetch_tweets_twtapi")
def test_fetch_for_query_returns_normalized_tweets(mock_twt):
    mock_twt.return_value = [{"id": "1", "text": "hi", "author": {"username": "a"}}]
    result = fetch_for_query(_sq())
    assert len(result) == 1
    assert result[0].source == "twtapi"
    assert result[0].tweet_id == "1"
    mock_twt.assert_called_once()


@patch("core.twitter_fetcher.fetch_tweets_twtapi")
def test_fetch_for_query_empty_returns_empty(mock_twt):
    mock_twt.return_value = []
    assert fetch_for_query(_sq()) == []


def test_deduplicate_and_sort_tweets_removes_duplicates_and_sorts_recent():
    from datetime import datetime, timezone
    from core.twitter_fetcher import deduplicate_and_sort_tweets

    t1_old = NormalizedTweet(
        tweet_id="1", author_name="A", author_handle="user_a", author_followers=100,
        content="We are hiring web developer!", created_at=datetime(2026, 8, 1, 10, 0, tzinfo=timezone.utc),
        likes=10, retweets=1, tweet_url="https://twitter.com/user_a/1", source="twtapi"
    )
    t1_new = NormalizedTweet(
        tweet_id="2", author_name="A", author_handle="user_a", author_followers=100,
        content="We are hiring web developer! (recent)", created_at=datetime(2026, 8, 25, 10, 0, tzinfo=timezone.utc),
        likes=5, retweets=0, tweet_url="https://twitter.com/user_a/2", source="twtapi"
    )
    t2_bot = NormalizedTweet(
        tweet_id="3", author_name="B", author_handle="bot_b", author_followers=50,
        content="We are hiring web developer!", created_at=datetime(2026, 8, 20, 10, 0, tzinfo=timezone.utc),
        likes=1, retweets=0, tweet_url="https://twitter.com/bot_b/3", source="twtapi"
    )

    unique = deduplicate_and_sort_tweets([t1_old, t1_new, t2_bot])
    # Keeps newest t1_new for user_a, drops older t1_old, and t2_bot is evaluated
    assert len(unique) <= 2
    assert unique[0].tweet_id == "2"  # newest first


def test_build_query_string_includes_since_and_until():
    sq = StructuredQuery(
        keywords="logo designer",
        alternative_queries=[],
        hashtags=[],
        exclude_terms=[],
        intent_description="test",
        since_date="2026-08-18",
        until_date="2026-08-25",
    )
    query = build_query_string(sq)
    assert 'since:2026-08-18' in query
    assert 'until:2026-08-25' in query


def test_deduplicate_and_sort_tweets_filters_by_since_date():
    from datetime import datetime, timezone
    from core.twitter_fetcher import deduplicate_and_sort_tweets

    t_in = NormalizedTweet(
        tweet_id="1", author_name="A", author_handle="a", author_followers=10,
        content="need designer", created_at=datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc),
        likes=0, retweets=0, tweet_url="http://a/1", source="twtapi"
    )
    t_out = NormalizedTweet(
        tweet_id="2", author_name="B", author_handle="b", author_followers=10,
        content="need designer older", created_at=datetime(2026, 8, 10, 12, 0, tzinfo=timezone.utc),
        likes=0, retweets=0, tweet_url="http://b/2", source="twtapi"
    )
    result = deduplicate_and_sort_tweets([t_in, t_out], since_date="2026-08-15")
    assert len(result) == 1
    assert result[0].tweet_id == "1"


def test_fetch_tweets_twtapi_paginates_until_since_date():
    from unittest.mock import MagicMock, patch
    from core.twitter_fetcher import fetch_tweets_twtapi

    resp1 = MagicMock()
    resp1.json.return_value = {
        "_normalized": {
            "tweets": [
                {
                    "id": "1",
                    "text": "new tweet",
                    "author": {"userName": "u1", "name": "U1", "followers": 100},
                    "createdAt": "2026-08-25T10:00:00Z",
                    "likeCount": 0,
                    "retweetCount": 0,
                }
            ],
            "next_cursor": "cur_page_2",
        }
    }
    resp1.raise_for_status = MagicMock()

    resp2 = MagicMock()
    resp2.json.return_value = {
        "_normalized": {
            "tweets": [
                {
                    "id": "2",
                    "text": "older tweet past timeframe",
                    "author": {"userName": "u2", "name": "U2", "followers": 100},
                    "createdAt": "2026-08-10T10:00:00Z",
                    "likeCount": 0,
                    "retweetCount": 0,
                }
            ],
            "next_cursor": None,
        }
    }
    resp2.raise_for_status = MagicMock()

    with patch("core.twitter_fetcher.requests.get", side_effect=[resp1, resp2]) as mock_get:
        items = fetch_tweets_twtapi("test query", since_date="2026-08-18", max_pages=3)
        assert len(items) == 2
        assert mock_get.call_count == 2


def test_calculate_max_pages_for_timeframe():
    from core.twitter_fetcher import _calculate_max_pages_for_timeframe

    assert _calculate_max_pages_for_timeframe("2026-08-24", "2026-08-25") == 2
    assert _calculate_max_pages_for_timeframe("2026-08-18", "2026-08-25") == 4
    assert _calculate_max_pages_for_timeframe("2026-07-25", "2026-08-25") == 8
    assert _calculate_max_pages_for_timeframe("2026-05-25", "2026-08-25") == 10
    assert _calculate_max_pages_for_timeframe(None) == 4








def test_build_query_string_keyword_mode_quotes_and_ors():
    """Gap 2: short keywords produce a combinatorial query (intent × nouns)."""
    from core.query_processor import build_keyword_structured_query

    sq = build_keyword_structured_query("video editor, AI workflow, automation")
    q = build_query_string(sq)
    # Combinatorial: two OR-groups — intent verbs × topic nouns.
    assert '"video editor"' in q
    assert '"AI workflow"' in q
    assert "automation" in q
    # Intent verbs present (the built-in group).
    assert '"looking for"' in q or '"need"' in q
    # Default spam exclusions + no-retweet + English enforced.
    assert "-is:retweet" in q
    assert "lang:en" in q
    assert "-giveaway" in q

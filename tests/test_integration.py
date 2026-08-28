"""End-to-end integration tests for the ChirpSieve pipeline (Phase 9).

These exercise the real ``process_query`` orchestration with only the true
external boundaries mocked:
- TwtAPI HTTP  → ``requests.get`` (patched in core.twitter_fetcher)
- LLM          → ``get_llm_client`` (patched in both modules that use it)

No network calls are made. A fresh temporary SQLite DB is used per test via a
patched ``settings.DB_PATH`` so cache state never leaks between tests.
"""

import json
from unittest.mock import MagicMock, patch

import pytest

from core import cache_manager
from core.data_models import TweetAnalysis

# --------------------------------------------------------------------------- #
# Fixtures & helpers
# --------------------------------------------------------------------------- #


@pytest.fixture()
def temp_db(tmp_path):
    """Point settings.DB_PATH at a fresh temp DB and initialize the schema."""
    db_file = tmp_path / "chirpsieve.db"
    with patch.object(cache_manager.settings, "DB_PATH", str(db_file)):
        cache_manager.initialize_db()
        yield str(db_file)


# The structured-query JSON the LLM "returns" for extraction.
_EXTRACTION_JSON = json.dumps(
    {
        "keywords": "need an AI chatbot built",
        "alternative_queries": ["hire AI chatbot developer", "build me a chatbot"],
        "hashtags": ["#AI"],
        "exclude_terms": ["I offer"],
        "intent_description": "People who want to hire someone to build a chatbot",
    }
)


def _raw_tweet(tweet_id: str, content: str, likes: int = 10, followers: int = 5000):
    """Build a raw TwtAPI-shaped tweet dict."""
    return {
        "id": tweet_id,
        "text": content,
        "created_at": "2026-08-24T10:00:00Z",
        "like_count": likes,
        "retweet_count": 3,
        "author": {
            "name": f"User {tweet_id}",
            "username": f"user{tweet_id}",
            "followers_count": followers,
        },
    }


def _twtapi_response(raw_tweets: list[dict]) -> MagicMock:
    """Build a mock requests.Response for TwtAPI returning the given tweets."""
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = {"data": raw_tweets}
    return resp


def _extraction_client() -> MagicMock:
    """Mock LLM client whose chat completion returns the extraction JSON."""
    client = MagicMock()
    message = MagicMock()
    message.content = _EXTRACTION_JSON
    choice = MagicMock()
    choice.message = message
    client.chat.completions.create.return_value = MagicMock(choices=[choice])
    return client


def _classification(intent: str, score: int, reasoning: str = "note") -> MagicMock:
    """Attach a parsed TweetAnalysis to a mock .beta.chat.completions.parse."""
    analysis = TweetAnalysis(
        intent=intent, confidence=0.9, relevance_score=score, reasoning=reasoning
    )
    parsed_msg = MagicMock()
    parsed_msg.parsed = analysis
    return MagicMock(choices=[MagicMock(message=parsed_msg)])


def _llm_client_for(analyses: list[MagicMock]) -> MagicMock:
    """Mock LLM client for the v2 pipeline.

    Since query-plan v2 (#1), extraction consumes exactly ONE beta.parse call
    (native Structured Outputs) and returns the canned StructuredQuery built
    from _EXTRACTION_JSON; every subsequent parse call is a classification
    result, returned in order.
    """
    from core.data_models import NormalizedTweet  # noqa: F401  (parity w/ docs)
    from core.data_models import StructuredQuery

    client = _extraction_client()
    extraction_parse = MagicMock(
        choices=[
            MagicMock(
                message=MagicMock(
                    parsed=StructuredQuery(**json.loads(_EXTRACTION_JSON))
                )
            )
        ]
    )
    client.beta.chat.completions.parse.side_effect = [extraction_parse, *analyses]
    return client


# --------------------------------------------------------------------------- #
# Scenario 1 — full happy path, sorted by score desc
# --------------------------------------------------------------------------- #
@patch("core.twitter_fetcher.requests.get")
@patch("core.query_processor.get_llm_client")
@patch("core.intent_classifier.get_llm_client")
def test_full_pipeline_returns_sorted_results(
    mock_cls_client, mock_qp_client, mock_get, temp_db
):
    from core.query_processor import process_query

    # Two genuine leads; the classifier scores the second higher than the first.
    mock_get.return_value = _twtapi_response(
        [
            _raw_tweet("1", "I really need someone to build an AI chatbot for support"),
            _raw_tweet("2", "Anyone available to build me a custom AI chatbot ASAP?"),
        ]
    )
    client = _llm_client_for(
        [
            _classification("seeking_help", 70, "moderate intent"),
            _classification("seeking_help", 95, "very high intent"),
        ]
    )
    mock_qp_client.return_value = client
    mock_cls_client.return_value = client

    results = process_query("I need an AI chatbot built", "AI automation")

    assert len(results) == 2
    # Sorted by composite relevance_score descending.
    assert results[0].relevance_score >= results[1].relevance_score
    # The higher AI score wins the top slot.
    assert results[0].tweet_id == "2"
    # 💡 AI Note is populated for the UI.
    assert results[0].reasoning == "very high intent"


# --------------------------------------------------------------------------- #
# Scenario 2 — TwtAPI returns no tweets → [] with no classification
# --------------------------------------------------------------------------- #
@patch("core.twitter_fetcher.requests.get")
@patch("core.query_processor.get_llm_client")
@patch("core.intent_classifier.get_llm_client")
def test_twtapi_empty_returns_empty(
    mock_cls_client, mock_qp_client, mock_get, temp_db
):
    from core.query_processor import process_query

    mock_get.return_value = _twtapi_response([])  # no tweets
    client = _extraction_client()
    mock_qp_client.return_value = client
    mock_cls_client.return_value = client

    results = process_query("I need an AI chatbot built", "AI automation")

    assert results == []
    # No tweets means classification is never attempted. Extraction may use
    # beta.parse once (query-plan v2 structured outputs) but never twice.
    assert client.beta.chat.completions.parse.call_count <= 1


# --------------------------------------------------------------------------- #
# Scenario 3 — extraction fails → [] gracefully, no fetch attempted
# --------------------------------------------------------------------------- #
@patch("core.twitter_fetcher.requests.get")
@patch("core.query_processor.get_llm_client")
def test_extraction_failure_returns_empty(mock_qp_client, mock_get, temp_db):
    from core.query_processor import process_query

    # LLM returns non-JSON → extract_structured_query returns None.
    bad_client = MagicMock()
    bad_msg = MagicMock()
    bad_msg.content = "not valid json"
    bad_client.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=bad_msg)]
    )
    mock_qp_client.return_value = bad_client

    from core.errors import SearchError

    # v2.6: plan failure is surfaced to the user, not swallowed as empty.
    with pytest.raises(SearchError) as ei:
        process_query("gibberish prompt", "AI automation")
    assert ei.value.stage == "extract"
    # Fetch must never be reached when extraction fails.
    mock_get.assert_not_called()


# --------------------------------------------------------------------------- #
# Scenario 4 — classify_tweet fails → tweet scored 0 / irrelevant, excluded
# --------------------------------------------------------------------------- #
@patch("core.twitter_fetcher.requests.get")
@patch("core.query_processor.get_llm_client")
@patch("core.intent_classifier.get_llm_client")
def test_classification_failure_excludes_tweet(
    mock_cls_client, mock_qp_client, mock_get, temp_db
):
    from core.query_processor import process_query

    mock_get.return_value = _twtapi_response(
        [_raw_tweet("1", "Looking to hire someone to build an AI chatbot for me")]
    )
    client = _extraction_client()
    # The classification LLM call raises → classify_tweet returns a safe
    # irrelevant/score-0 analysis, which classify_and_score treats as spam.
    client.beta.chat.completions.parse.side_effect = RuntimeError("LLM down")
    mock_qp_client.return_value = client
    mock_cls_client.return_value = client

    results = process_query("I need an AI chatbot built", "AI automation")

    # Failed tweet is safely assigned score 0 and is_spam=True
    assert len(results) == 1
    assert results[0].relevance_score == 0
    assert results[0].is_spam is True



# --------------------------------------------------------------------------- #
# Scenario 5 — repeat search goes LIVE again; history keeps ONE updated row
# --------------------------------------------------------------------------- #
@patch("core.twitter_fetcher.requests.get")
@patch("core.query_processor.get_llm_client")
@patch("core.intent_classifier.get_llm_client")
def test_repeat_search_goes_live_and_overwrites_history(
    mock_cls_client, mock_qp_client, mock_get, temp_db
):
    from core import cache_manager
    from core.query_processor import process_query

    mock_get.return_value = _twtapi_response(
        [_raw_tweet("1", "I need someone to build an AI chatbot for my startup")]
    )
    client = _llm_client_for([_classification("seeking_help", 88)])
    mock_qp_client.return_value = client
    mock_cls_client.return_value = client

    prompt = "I need an AI chatbot built"

    # First live search persists one history row.
    first = process_query(prompt, "AI automation")
    assert len(first) == 1
    assert len(cache_manager.list_searches()) == 1

    # Second identical call is LIVE again — stored results are never replayed.
    second = process_query(prompt, "AI automation")

    assert [t.tweet_id for t in second] == [t.tweet_id for t in first]
    # TwtAPI was hit both times.
    assert mock_get.call_count == 2
    # History still holds exactly one row for this identity (overwritten).
    rows = cache_manager.list_searches()
    assert len(rows) == 1
    assert rows[0]["query_text"] == prompt


# --------------------------------------------------------------------------- #
# Scenario 6 — provider switching via .env only (no code change)
# --------------------------------------------------------------------------- #
@patch("core.query_processor.openai.OpenAI")
def test_provider_switch_uses_env_base_url_and_key(mock_openai):
    """get_llm_client must build the client purely from settings values, so a
    user can point at Groq/Ollama/OpenRouter by editing .env only."""
    from core import query_processor

    with patch.object(
        query_processor.settings, "LLM_API_KEY", "groq-key"
    ), patch.object(
        query_processor.settings,
        "LLM_BASE_URL",
        "https://api.groq.com/openai/v1",
    ):
        query_processor.get_llm_client()

    _, kwargs = mock_openai.call_args
    assert kwargs["api_key"] == "groq-key"
    assert kwargs["base_url"] == "https://api.groq.com/openai/v1"



"""Unit tests for core/query_processor.py.

The OpenAI client is mocked at get_llm_client — no network calls are made.
"""

import json

import pytest
from datetime import datetime
from unittest.mock import MagicMock, patch

import openai

from core.data_models import NormalizedTweet, StructuredQuery
from core.query_processor import (
    build_keyword_structured_query,
    extract_structured_query,
    get_llm_client,
    process_query,
)

VALID_JSON = json.dumps(
    {
        "keywords": "looking for AI video creator",
        "alternative_queries": ["need AI UGC", "hire AI video"],
        "hashtags": ["#AIvideo"],
        "exclude_terms": ["I make"],
        "intent_description": "People seeking an AI video creator to hire",
    }
)


def _mock_client_returning(content: str) -> MagicMock:
    """Build a mock OpenAI client whose completion returns the given content."""
    client = MagicMock()
    message = MagicMock()
    message.content = content
    choice = MagicMock()
    choice.message = message
    client.chat.completions.create.return_value = MagicMock(choices=[choice])
    return client


def _make_openai_error(exc_type):
    """Instantiate an openai error type across SDK version differences."""
    try:
        return exc_type("boom", response=MagicMock(), body=None)
    except TypeError:
        return exc_type("boom")


# --------------------------------------------------------------------------- #
# get_llm_client
# --------------------------------------------------------------------------- #
@patch("core.query_processor.openai.OpenAI")
def test_get_llm_client_uses_settings(mock_openai):
    get_llm_client()
    _, kwargs = mock_openai.call_args
    assert "api_key" in kwargs
    assert "base_url" in kwargs


# --------------------------------------------------------------------------- #
# extract_structured_query — validation
# --------------------------------------------------------------------------- #
def test_extract_empty_prompt_returns_none():
    assert extract_structured_query("") is None
    assert extract_structured_query("   ") is None


def test_extract_too_long_prompt_returns_none():
    assert extract_structured_query("x" * 501) is None


# --------------------------------------------------------------------------- #
# extract_structured_query — happy path
# --------------------------------------------------------------------------- #
@patch("core.query_processor.get_llm_client")
def test_extract_success_returns_structured_query(mock_get_client):
    mock_get_client.return_value = _mock_client_returning(VALID_JSON)
    result = extract_structured_query("people looking for AI video help")
    assert isinstance(result, StructuredQuery)
    assert result.keywords == "looking for AI video creator"
    assert result.alternative_queries == ["need AI UGC", "hire AI video"]


@patch("core.query_processor.get_llm_client")
def test_extract_uses_configured_model(mock_get_client):
    client = _mock_client_returning(VALID_JSON)
    mock_get_client.return_value = client
    extract_structured_query("find leads")
    _, kwargs = client.chat.completions.create.call_args
    from config import settings

    assert kwargs["model"] == settings.LLM_MODEL


# --------------------------------------------------------------------------- #
# extract_structured_query — error paths
# --------------------------------------------------------------------------- #
@patch("core.query_processor.get_llm_client")
def test_extract_invalid_json_returns_none(mock_get_client):
    mock_get_client.return_value = _mock_client_returning("not json at all")
    assert extract_structured_query("find leads") is None


@patch("core.query_processor.get_llm_client")
def test_extract_missing_field_returns_none(mock_get_client):
    incomplete = json.dumps({"keywords": "x"})  # missing required fields
    mock_get_client.return_value = _mock_client_returning(incomplete)
    assert extract_structured_query("find leads") is None


@patch("core.query_processor.get_llm_client")
def test_extract_authentication_error_returns_none(mock_get_client):
    client = MagicMock()
    client.chat.completions.create.side_effect = _make_openai_error(
        openai.AuthenticationError
    )
    mock_get_client.return_value = client
    assert extract_structured_query("find leads") is None


@patch("core.query_processor.get_llm_client")
def test_extract_rate_limit_error_returns_none(mock_get_client):
    client = MagicMock()
    client.chat.completions.create.side_effect = _make_openai_error(
        openai.RateLimitError
    )
    mock_get_client.return_value = client
    assert extract_structured_query("find leads") is None


@patch("core.query_processor.get_llm_client")
def test_extract_connection_error_returns_none(mock_get_client):
    client = MagicMock()
    try:
        err = openai.APIConnectionError(request=MagicMock())
    except TypeError:
        err = openai.APIConnectionError("boom")
    client.chat.completions.create.side_effect = err
    mock_get_client.return_value = client
    assert extract_structured_query("find leads") is None


@patch("core.query_processor.get_llm_client")
def test_extract_unexpected_error_returns_none(mock_get_client):
    client = MagicMock()
    client.chat.completions.create.side_effect = ValueError("boom")
    mock_get_client.return_value = client
    assert extract_structured_query("find leads") is None


# --------------------------------------------------------------------------- #
# process_query — full pipeline
# --------------------------------------------------------------------------- #
@patch("core.query_processor.extract_structured_query")
def test_process_query_raises_on_extraction_failure(mock_extract):
    from core.errors import SearchError

    mock_extract.return_value = None
    with pytest.raises(SearchError) as ei:
        process_query("anything", "AI automation")
    assert ei.value.stage == "extract"


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
@patch("core.query_processor.extract_structured_query")
def test_process_query_full_pipeline_success(
    mock_extract, mock_fetch, mock_classify, mock_save
):
    from core.data_models import NormalizedTweet

    mock_extract.return_value = StructuredQuery(
        keywords="x",
        alternative_queries=[],
        hashtags=[],
        exclude_terms=[],
        intent_description="y",
    )
    tweet = NormalizedTweet(
        tweet_id="1",
        author_name="A",
        author_handle="a",
        author_followers=10,
        content="need help",
        created_at=datetime(2026, 8, 24, 10, 0, 0),
        likes=1,
        retweets=0,
        tweet_url="https://twitter.com/a/status/1",
        source="twtapi",
        relevance_score=80,
        intent_label="seeking_help",
    )
    mock_fetch.return_value = [tweet]
    mock_classify.return_value = [tweet]

    result = process_query("find AI leads", "AI automation")

    assert result == [tweet]
    mock_fetch.assert_called_once()
    mock_classify.assert_called_once()
    # Persisted permanently, with service provenance.
    mock_save.assert_called_once()
    kwargs = mock_save.call_args.kwargs
    assert kwargs["service_description"] == "AI automation"


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
@patch("core.query_processor.extract_structured_query")
def test_repeat_search_is_live_not_replayed(
    mock_extract, mock_fetch, mock_classify, mock_save
):
    """No auto-caching: an identical second search must go live again."""
    from core.data_models import NormalizedTweet

    mock_extract.return_value = StructuredQuery(
        keywords="x",
        alternative_queries=[],
        hashtags=[],
        exclude_terms=[],
        intent_description="y",
    )
    tweet = NormalizedTweet(
        tweet_id="1",
        author_name="A",
        author_handle="a",
        author_followers=10,
        content="need help",
        created_at=datetime(2026, 8, 24, 10, 0, 0),
        likes=1,
        retweets=0,
        tweet_url="https://twitter.com/a/status/1",
        source="twtapi",
    )
    mock_fetch.return_value = [tweet]
    mock_classify.return_value = [tweet]

    process_query("same prompt", "AI automation")
    process_query("same prompt", "AI automation")

    # Both searches ran live — stored history is never replayed.
    assert mock_fetch.call_count == 2


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
@patch("core.query_processor.extract_structured_query")
def test_process_query_returns_empty_when_no_tweets(
    mock_extract, mock_fetch, mock_classify, mock_save
):
    mock_extract.return_value = StructuredQuery(
        keywords="x",
        alternative_queries=[],
        hashtags=[],
        exclude_terms=[],
        intent_description="y",
    )
    mock_fetch.return_value = []

    assert process_query("find AI leads", "AI automation") == []
    mock_classify.assert_not_called()
    mock_save.assert_not_called()




@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
@patch("core.query_processor.extract_structured_query")
def test_process_query_emits_progress_events(
    mock_extract, mock_fetch, mock_classify, mock_save
):
    """v2.6: progress callback receives extract/plan/fetch/score/save events."""
    events = []

    def cb(evt):
        events.append(evt)

    mock_extract.return_value = StructuredQuery(
        keywords="x",
        alternative_queries=[],
        hashtags=[],
        exclude_terms=[],
        intent_description="y",
    )
    tweet = NormalizedTweet(
        tweet_id="1",
        author_name="A",
        author_handle="a",
        author_followers=10,
        content="c",
        created_at=datetime(2026, 8, 26, 10, 0, 0),
        likes=0,
        retweets=0,
        tweet_url="u",
        source="twtapi",
    )
    mock_fetch.return_value = [tweet]
    mock_classify.return_value = [tweet]

    process_query("p", "svc", progress=cb)

    stages = [e["stage"] for e in events]
    assert stages[0] == "extract"
    assert "plan" in stages and "fetch" in stages and "save" in stages
    # Scoring progress is forwarded into the classifier as a callable.
    kwargs = mock_classify.call_args.kwargs
    assert callable(kwargs.get("progress_cb"))


# --- Keyword search mode (Gap 2) -----------------------------------------


def test_build_keyword_query_short_terms_use_combinatorial():
    """Short keywords (≤3 words) → Format C: intent verbs × topic nouns.

    This is the documented "core insight" (DEEP_RESEARCH_QUERY_PROCESSOR.md #3):
    a lone topic noun matches chatter, so the builder ANDs the user's nouns
    with a universal buyer-intent verb group.
    """
    sq = build_keyword_structured_query("video editor, AI workflow; automation")
    # All terms short → combinatorial mode.
    assert sq.intent_phrases  # built-in intent verbs present
    assert "need" in sq.intent_phrases and "looking for" in sq.intent_phrases
    assert "video editor" in sq.target_nouns
    assert "AI workflow" in sq.target_nouns
    assert "automation" in sq.target_nouns
    # No legacy alternatives — combo mode ignores them.
    assert sq.alternative_queries == []
    # Default spam exclusions carried over.
    assert "giveaway" in sq.exclude_terms


def test_build_keyword_query_expands_short_nouns():
    """Multi-word keywords also derive their last word (recall for informal
    phrasings like 'my editor ghosted me'), skipping generic words."""
    sq = build_keyword_structured_query("video editor")
    assert "video editor" in sq.target_nouns
    assert "editor" in sq.target_nouns  # short version derived
    # Generic words are NOT expanded.
    sq2 = build_keyword_structured_query("AI video ads")
    assert "ads" not in sq2.target_nouns


def test_build_keyword_query_single_term():
    """A single keyword → still combinatorial (intent verbs + one noun)."""
    sq = build_keyword_structured_query("chatbot")
    assert sq.keywords == "chatbot"
    assert "chatbot" in sq.target_nouns
    assert sq.intent_phrases  # intent verbs still added


def test_build_keyword_query_strips_empty_terms():
    """Trailing/leading separators and blank terms are dropped."""
    sq = build_keyword_structured_query("  video ,, editor ;  ")
    assert "video" in sq.target_nouns
    assert "editor" in sq.target_nouns
    assert sq.intent_phrases


def test_build_keyword_query_long_phrase_falls_back_to_flat_or():
    """A user typing a complete intent phrase (>3 words) keeps it as-is via the
    legacy flat-OR path — no combinatorial rewriting."""
    sq = build_keyword_structured_query("looking for a video editor")
    assert sq.keywords == "looking for a video editor"
    assert sq.alternative_queries == []
    # Legacy mode: no intent_phrases/target_nouns.
    assert sq.intent_phrases == []
    assert sq.target_nouns == []


def test_build_keyword_query_mixed_input_falls_back_to_flat_or():
    """Short + long mixed input → legacy OR of all terms (least surprise)."""
    sq = build_keyword_structured_query("video editor, looking for AI UGC")
    assert sq.keywords == "video editor"
    assert sq.alternative_queries == ["looking for AI UGC"]
    assert sq.intent_phrases == []
    assert sq.target_nouns == []


@patch("core.query_processor.save_results")
@patch("core.intent_classifier.classify_and_score")
@patch("core.twitter_fetcher.fetch_for_query")
@patch("core.query_processor.extract_structured_query")
def test_process_query_with_structured_query_skips_llm(
    mock_extract, mock_fetch, mock_classify, mock_save
):
    """Keyword mode: when a StructuredQuery is provided, the LLM extraction
    is NOT called and no 'extract'/'plan' progress events are emitted."""
    events = []

    def cb(evt):
        events.append(evt)

    tweet = NormalizedTweet(
        tweet_id="1",
        author_name="A",
        author_handle="a",
        author_followers=10,
        content="c",
        created_at=datetime(2026, 8, 26, 10, 0, 0),
        likes=0,
        retweets=0,
        tweet_url="u",
        source="twtapi",
    )
    mock_fetch.return_value = [tweet]
    mock_classify.return_value = [tweet]

    sq = build_keyword_structured_query("video editor, AI workflow")
    result = process_query("video editor", "svc", progress=cb, structured_query=sq)

    assert result == [tweet]
    mock_extract.assert_not_called()  # NO LLM planning call
    mock_fetch.assert_called_once()
    stages = [e["stage"] for e in events]
    assert "extract" not in stages
    assert "plan" not in stages
    assert "fetch" in stages
    # Timeframe bounds still injected into the provided query.
    assert sq.since_date is not None

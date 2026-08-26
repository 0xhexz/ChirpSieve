"""Unit tests for core/data_models.py — StructuredQuery, NormalizedTweet, TweetAnalysis."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from core.data_models import NormalizedTweet, StructuredQuery, TweetAnalysis


# --------------------------------------------------------------------------- #
# StructuredQuery
# --------------------------------------------------------------------------- #
def test_structured_query_instantiation():
    sq = StructuredQuery(
        keywords="looking for AI video creator",
        alternative_queries=["need AI UGC", "hire AI video"],
        hashtags=["#AIvideo", "#UGC"],
        exclude_terms=["I make", "DM for"],
        intent_description="People seeking an AI video creator to hire",
    )
    assert sq.keywords == "looking for AI video creator"
    assert sq.alternative_queries == ["need AI UGC", "hire AI video"]
    assert sq.hashtags == ["#AIvideo", "#UGC"]
    assert sq.exclude_terms == ["I make", "DM for"]
    assert sq.intent_description.startswith("People seeking")


def test_structured_query_has_expected_fields():
    assert set(StructuredQuery.model_fields) == {
        "keywords",
        "alternative_queries",
        "hashtags",
        "exclude_terms",
        "intent_description",
        "since_date",
        "until_date",
        # query-plan v2 (DEEP_RESEARCH_QUERY_PROCESSOR.md #3)
        "intent_phrases",
        "target_nouns",
        # query-plan v2.5 (self-grounding samples + explorer bets)
        "sample_buyer_tweets",
        "explorer_terms",
    }



def test_structured_query_missing_required_field_raises():
    with pytest.raises(ValidationError):
        StructuredQuery(
            keywords="x",
            alternative_queries=[],
            hashtags=[],
            exclude_terms=[],
            # intent_description missing
        )


# --------------------------------------------------------------------------- #
# NormalizedTweet
# --------------------------------------------------------------------------- #
def _valid_tweet(**overrides):
    data = dict(
        tweet_id="123",
        author_name="John Doe",
        author_handle="john_doe",
        author_followers=12500,
        content="Looking for someone to build custom AI workflows for my store.",
        created_at=datetime(2026, 8, 24, 10, 0, 0),
        likes=45,
        retweets=12,
        tweet_url="https://twitter.com/i/web/status/123",
        source="twtapi",
    )
    data.update(overrides)
    return NormalizedTweet(**data)


def test_normalized_tweet_instantiation_and_defaults():
    tweet = _valid_tweet()
    assert tweet.tweet_id == "123"
    assert tweet.author_followers == 12500
    # created_at is a datetime, not a str
    assert isinstance(tweet.created_at, datetime)
    # scoring/intent fields default correctly
    assert tweet.relevance_score == 0
    assert tweet.intent_label == ""
    assert tweet.reasoning == ""
    assert tweet.is_spam is False


def test_normalized_tweet_uses_content_and_tweet_url_field_names():
    fields = set(NormalizedTweet.model_fields)
    assert "content" in fields and "text" not in fields
    assert "tweet_url" in fields and "url" not in fields


def test_normalized_tweet_source_literal_accepts_twtapi():
    tweet = _valid_tweet(source="twtapi")
    assert tweet.source == "twtapi"


def test_normalized_tweet_source_literal_rejects_apify():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _valid_tweet(source="apify")


def test_normalized_tweet_source_literal_rejects_invalid():
    with pytest.raises(ValidationError):
        _valid_tweet(source="twitter")


def test_normalized_tweet_created_at_parses_iso_string_to_datetime():
    # Pydantic coerces ISO strings into datetime objects
    tweet = _valid_tweet(created_at="2026-08-24T10:00:00")
    assert isinstance(tweet.created_at, datetime)


def test_normalized_tweet_rejects_non_int_followers():
    with pytest.raises(ValidationError):
        _valid_tweet(author_followers="lots")


# --------------------------------------------------------------------------- #
# TweetAnalysis
# --------------------------------------------------------------------------- #
def test_tweet_analysis_instantiation():
    analysis = TweetAnalysis(
        intent="seeking_help",
        confidence=0.92,
        relevance_score=87,
        reasoning="User explicitly asks to hire an AI workflow builder.",
    )
    assert analysis.intent == "seeking_help"
    assert analysis.confidence == pytest.approx(0.92)
    assert analysis.relevance_score == 87
    assert analysis.reasoning


def test_tweet_analysis_has_exactly_four_fields():
    assert set(TweetAnalysis.model_fields) == {
        "intent",
        "confidence",
        "relevance_score",
        "reasoning",
    }


@pytest.mark.parametrize(
    "intent",
    ["seeking_help", "self_promotion", "general_discussion", "irrelevant"],
)
def test_tweet_analysis_accepts_all_valid_intents(intent):
    analysis = TweetAnalysis(
        intent=intent, confidence=0.5, relevance_score=50, reasoning="ok"
    )
    assert analysis.intent == intent


def test_tweet_analysis_rejects_invalid_intent():
    with pytest.raises(ValidationError):
        TweetAnalysis(
            intent="maybe", confidence=0.5, relevance_score=50, reasoning="x"
        )

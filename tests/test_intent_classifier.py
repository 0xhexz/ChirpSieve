"""Unit tests for core/intent_classifier.py.

The LLM (classify_tweet) is mocked — no network calls are made.
"""

from datetime import datetime
from unittest.mock import MagicMock, patch

from core.data_models import NormalizedTweet, TweetAnalysis
from core.intent_classifier import (
    NEGATIVE_SIGNALS,
    classify_and_score,
    classify_tweet,
    compute_final_score,
    pre_filter,
)


def _tweet(**overrides) -> NormalizedTweet:
    data = dict(
        tweet_id="1",
        author_name="John Doe",
        author_handle="john_doe",
        author_followers=5000,
        content="Looking for someone to build a custom AI workflow for my store.",
        created_at=datetime(2026, 8, 24, 10, 0, 0),
        likes=10,
        retweets=2,
        tweet_url="https://twitter.com/john_doe/status/1",
        source="twtapi",
    )
    data.update(overrides)
    return NormalizedTweet(**data)


# --------------------------------------------------------------------------- #
# pre_filter
# --------------------------------------------------------------------------- #
def test_pre_filter_keeps_valid_tweet():
    assert pre_filter(_tweet()) is True


def test_pre_filter_keeps_short_valid_tweet():
    assert pre_filter(_tweet(content="Need a designer.")) is True


def test_pre_filter_discards_empty_content():
    assert pre_filter(_tweet(content="")) is False
    assert pre_filter(_tweet(content="   ")) is False



# --------------------------------------------------------------------------- #
# compute_final_score
# --------------------------------------------------------------------------- #
def test_compute_final_score_ai_component_dominant():
    # zero engagement/authority: score should be ai_score * 0.6, rounded
    t = _tweet(likes=0, retweets=0, author_followers=0, is_spam=False)
    assert compute_final_score(t, ai_score=100) == 60
    assert compute_final_score(t, ai_score=50) == 30


def test_compute_final_score_includes_engagement_and_authority():
    # max engagement + max authority + full ai score should clamp to 100
    t = _tweet(likes=1000, retweets=500, author_followers=100_000, is_spam=False)
    assert compute_final_score(t, ai_score=100) == 100


def test_compute_final_score_spam_penalty_clamped_to_zero():
    t = _tweet(likes=0, retweets=0, author_followers=0, is_spam=True)
    # 0*0.6 - 50 => negative, clamped to 0
    assert compute_final_score(t, ai_score=0) == 0


def test_compute_final_score_spam_penalty_reduces_score():
    t = _tweet(likes=0, retweets=0, author_followers=0, is_spam=True)
    # 100*0.6 = 60, minus 50 spam penalty = 10
    assert compute_final_score(t, ai_score=100) == 10


def test_compute_final_score_result_is_int_within_bounds():
    t = _tweet()
    score = compute_final_score(t, ai_score=75)
    assert isinstance(score, int)
    assert 0 <= score <= 100


# --------------------------------------------------------------------------- #
# classify_tweet — mocked LLM
# --------------------------------------------------------------------------- #
def _mock_client_parsing(analysis: TweetAnalysis) -> MagicMock:
    client = MagicMock()
    message = MagicMock()
    message.parsed = analysis
    choice = MagicMock()
    choice.message = message
    client.beta.chat.completions.parse.return_value = MagicMock(choices=[choice])
    return client


@patch("core.intent_classifier.get_llm_client")
def test_classify_tweet_returns_parsed_analysis(mock_get_client):
    expected = TweetAnalysis(
        intent="seeking_help", confidence=0.9, relevance_score=88, reasoning="hires"
    )
    mock_get_client.return_value = _mock_client_parsing(expected)
    result = classify_tweet(_tweet(), "AI automation")
    assert result.intent == "seeking_help"
    assert result.relevance_score == 88


@patch("core.intent_classifier.get_llm_client")
def test_classify_tweet_uses_configured_model(mock_get_client):
    client = _mock_client_parsing(
        TweetAnalysis(intent="seeking_help", confidence=0.5, relevance_score=50, reasoning="x")
    )
    mock_get_client.return_value = client
    classify_tweet(_tweet(), "AI automation")
    _, kwargs = client.beta.chat.completions.parse.call_args
    from config import settings

    assert kwargs["model"] == settings.LLM_MODEL


@patch("core.intent_classifier.get_llm_client")
def test_classify_tweet_error_returns_safe_irrelevant(mock_get_client):
    client = MagicMock()
    client.beta.chat.completions.parse.side_effect = ValueError("boom")
    mock_get_client.return_value = client
    result = classify_tweet(_tweet(), "AI automation")
    assert result.intent == "irrelevant"
    assert result.relevance_score == 0
    assert result.confidence == 0.0


# --------------------------------------------------------------------------- #
# classify_and_score — orchestration
# --------------------------------------------------------------------------- #
@patch("core.intent_classifier.classify_tweet")
def test_classify_and_score_sets_fields_and_sorts(mock_classify):
    high = _tweet(tweet_id="hi", content="I need to hire an AI automation expert now.")
    low = _tweet(tweet_id="lo", content="Anyone know good AI automation tools around?")

    def _side_effect(tweet, _desc):
        if tweet.tweet_id == "hi":
            return TweetAnalysis(
                intent="seeking_help", confidence=0.95, relevance_score=95, reasoning="strong"
            )
        return TweetAnalysis(
            intent="general_discussion", confidence=0.6, relevance_score=45, reasoning="mild"
        )

    mock_classify.side_effect = _side_effect
    results = classify_and_score([low, high], "AI automation")

    assert [t.tweet_id for t in results] == ["hi", "lo"]  # sorted desc
    assert results[0].intent_label == "seeking_help"
    assert results[0].reasoning == "strong"  # copied to 💡 AI Note field
    assert all(not t.is_spam for t in results)


@patch("core.intent_classifier.classify_tweet")
def test_classify_and_score_prefilter_marks_empty_tweet_no_llm(mock_classify):
    empty_tweet = _tweet(tweet_id="s", content="   ")
    results = classify_and_score([empty_tweet], "AI automation")
    assert results == []
    mock_classify.assert_not_called()



@patch("core.intent_classifier.classify_tweet")
def test_classify_and_score_marks_irrelevant_and_self_promo(mock_classify):
    t = _tweet(tweet_id="x", content="This is a perfectly long normal discussion tweet.")
    mock_classify.return_value = TweetAnalysis(
        intent="irrelevant", confidence=0.8, relevance_score=5, reasoning="off-topic"
    )
    results = classify_and_score([t], "AI automation")
    assert len(results) == 1
    assert results[0].is_spam is True
    assert t.is_spam is True



@patch("core.intent_classifier.get_llm_client")
def test_classify_tweets_batch_parses_json_array(mock_get_client):
    from core.intent_classifier import classify_tweets_batch
    import json

    client = MagicMock()
    batch_response = json.dumps([
        {"id": "t1", "intent": "seeking_help", "confidence": 0.9, "relevance_score": 90, "reasoning": "hiring"},
        {"id": "t2", "intent": "general_discussion", "confidence": 0.7, "relevance_score": 40, "reasoning": "chat"},
    ])
    choice = MagicMock()
    choice.message.content = f"```json\n{batch_response}\n```"
    client.chat.completions.create.return_value.choices = [choice]
    mock_get_client.return_value = client

    t1 = _tweet(tweet_id="t1", content="Looking to hire a video editor")
    t2 = _tweet(tweet_id="t2", content="Video editing tools in 2026")

    results = classify_tweets_batch([t1, t2], "video editing")
    assert len(results) == 2
    assert results[0].intent == "seeking_help"
    assert results[0].relevance_score == 90
    assert results[1].intent == "general_discussion"
    assert results[1].relevance_score == 40



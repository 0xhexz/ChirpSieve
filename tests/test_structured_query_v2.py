"""Unit tests for the query-plan v2 upgrade (DEEP_RESEARCH_QUERY_PROCESSOR.md).

Covers: additive schema backward-compat, combinatorial build_query_string mode,
caps + length guard, extraction retry-with-feedback, structured-output fast
path, and the north-star metric logging.
"""

import json
from unittest.mock import MagicMock, patch

import pytest

from core.data_models import NormalizedTweet, StructuredQuery
from core.intent_classifier import classify_and_score
from core.query_processor import EXTRACTION_TEMPERATURE, extract_structured_query
from core.twitter_fetcher import MAX_QUERY_LENGTH, build_query_string


def _sq(**overrides) -> StructuredQuery:
    base = dict(
        keywords="need video editor",
        alternative_queries=["looking for video editor"],
        hashtags=["#AIvideo"],
        exclude_terms=["DM", "giveaway"],
        intent_description="test buyers",
    )
    base.update(overrides)
    return StructuredQuery(**base)


# --------------------------------------------------------------------------- #
# Schema backward compatibility (#3 caution)
# --------------------------------------------------------------------------- #
def test_old_shape_still_validates_with_empty_defaults():
    """A cached/legacy dict WITHOUT the v2 fields must keep working."""
    sq = StructuredQuery(
        keywords="x",
        alternative_queries=[],
        hashtags=[],
        exclude_terms=[],
        intent_description="y",
    )
    assert sq.intent_phrases == []
    assert sq.target_nouns == []


# --------------------------------------------------------------------------- #
# Combinatorial builder branch (#3)
# --------------------------------------------------------------------------- #
def test_combo_mode_emits_two_or_groups():
    q = build_query_string(
        _sq(
            intent_phrases=["looking for", "need", "LF", "ISO"],
            target_nouns=["video editor", "video editing"],
        )
    )
    # multi-word phrases quoted, single words bare (consistent with legacy)
    assert '("looking for" OR need OR LF OR ISO)' in q
    assert '("video editor" OR "video editing")' in q
    assert "#AIvideo" in q
    assert "-DM" in q
    assert q.endswith("-is:retweet lang:en")


def test_combo_mode_quotes_multiword_phrases_only():
    q = build_query_string(
        _sq(intent_phrases=["need", "looking for"], target_nouns=["logo"])
    )
    # multi-word phrases get quoted…
    assert '"looking for"' in q
    # …while single words stay bare inside the group
    assert '(need OR "looking for")' in q
    assert "logo" in q


def test_combo_mode_caps_lists():
    verbs = [f"v{i}" for i in range(9)]  # 9 > cap 8
    nouns = [f"n{i}" for i in range(7)]  # 7 > cap 6
    q = build_query_string(_sq(intent_phrases=verbs, target_nouns=nouns))
    assert "v8" not in q
    assert "n6" not in q
    assert "v0" in q and "n0" in q


def test_explorer_terms_join_noun_pool():
    """v2.5b: ungrounded explorer bets widen the net inside the noun group."""
    q = build_query_string(
        _sq(
            intent_phrases=["need"],
            target_nouns=["video editor"],
            explorer_terms=["premiere pro", "capcut"],
        )
    )
    # Explorer terms are OR-ed into the noun group alongside core nouns;
    # multi-word ones quoted, single words stay bare per the quoting rule.
    assert '"video editor"' in q and '"premiere pro"' in q and "capcut" in q
    # They do NOT leak outside the noun group: one paren group (nouns);
    # the lone verb needs no group.
    assert q.count("(") == 1


def test_legacy_mode_unchanged_when_v2_fields_absent():
    q = build_query_string(_sq())
    # Legacy enumeration OR-joins COMPLETE phrases in exactly ONE group;
    # no v2 verb/noun groups are emitted.
    assert '("need video editor" OR "looking for video editor")' in q
    assert q.count("(") == 1


def test_combo_mode_length_guard_shrinks_query():
    long_verbs = [f"{w} {i}" for i, w in enumerate(
        ["urgently seeking skilled", "desperately need", "actively looking",
         "right now need", "please recommend", "anyone know"])]
    long_nouns = [f"senior {w} specialist" for w in ["motion", "brand", "web", "seo"]]
    q = build_query_string(_sq(intent_phrases=long_verbs, target_nouns=long_nouns))
    assert len(q) <= MAX_QUERY_LENGTH


# --------------------------------------------------------------------------- #
# Extraction robustness (#1)
# --------------------------------------------------------------------------- #
def _client_returning_sequential(contents: list[str]) -> MagicMock:
    client = MagicMock()
    responses = []
    for c in contents:
        msg = MagicMock()
        msg.content = c
        responses.append(MagicMock(choices=[MagicMock(message=msg)]))
    client.chat.completions.create.side_effect = responses
    return client


@patch("core.query_processor.get_llm_client")
def test_extract_retries_with_feedback_after_bad_json(mock_get_client):
    good = json.dumps(
        {
            "keywords": "need podcast editor",
            "alternative_queries": ["looking for podcast editor"],
            "hashtags": [],
            "exclude_terms": [],
            "intent_description": "buyers",
            "intent_phrases": ["need", "looking for"],
            "target_nouns": ["podcast editor"],
        }
    )
    client = _client_returning_sequential(["oops not json {{{", good])
    mock_get_client.return_value = client

    result = extract_structured_query("people who need podcast help")

    assert isinstance(result, StructuredQuery)
    assert result.target_nouns == ["podcast editor"]
    assert client.chat.completions.create.call_count == 2
    # Second call carried the validation feedback to the model.
    second_messages = client.chat.completions.create.call_args.kwargs["messages"]
    assert any("failed validation" in m["content"] for m in second_messages)


@patch("core.query_processor.get_llm_client")
def test_extract_uses_low_temperature(mock_get_client):
    good = json.dumps(
        {
            "keywords": "k",
            "alternative_queries": [],
            "hashtags": [],
            "exclude_terms": [],
            "intent_description": "d",
        }
    )
    client = _client_returning_sequential([good])
    mock_get_client.return_value = client
    extract_structured_query("find leads")
    kwargs = client.chat.completions.create.call_args.kwargs
    assert kwargs["temperature"] == EXTRACTION_TEMPERATURE


@patch("core.query_processor.get_llm_client")
def test_extract_prefers_native_structured_outputs(mock_get_client):
    """When beta.parse yields a real StructuredQuery, JSON-mode is never called."""
    client = MagicMock()
    parsed_sq = _sq(keywords="native path")
    client.beta.chat.completions.parse.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(parsed=parsed_sq))]
    )
    mock_get_client.return_value = client

    result = extract_structured_query("find leads")
    assert isinstance(result, StructuredQuery)
    assert result.keywords == "native path"
    client.chat.completions.create.assert_not_called()


@patch("core.query_processor.get_llm_client")
def test_extract_gives_up_after_all_attempts(mock_get_client):
    client = _client_returning_sequential(["bad one", "bad two"])
    mock_get_client.return_value = client
    assert extract_structured_query("find leads") is None
    assert client.chat.completions.create.call_count == 2


# --------------------------------------------------------------------------- #
# North-star metric (#6a)
# --------------------------------------------------------------------------- #
def _tweet(tid: str, intent: str) -> NormalizedTweet:
    from datetime import datetime

    return NormalizedTweet(
        tweet_id=tid,
        author_name="A",
        author_handle="a",
        author_followers=10,
        content="some buyer words here",
        created_at=datetime(2026, 8, 24, 10, 0, 0),
        likes=1,
        retweets=0,
        tweet_url=f"https://twitter.com/a/status/{tid}",
        source="twtapi",
        relevance_score=80,
        intent_label=intent,
    )


@patch("core.intent_classifier.classify_tweets_batch")
def test_classify_and_score_logs_north_star_metric(mock_batch, caplog):
    mock_batch.return_value = [
        MagicMock(intent="seeking_help", confidence=0.9, relevance_score=90, reasoning="r"),
        MagicMock(intent="general_discussion", confidence=0.9, relevance_score=40, reasoning="r"),
    ]
    tweets = [_tweet("1", ""), _tweet("2", "")]

    with caplog.at_level("INFO", logger="core.intent_classifier"):
        scored = classify_and_score(tweets, "AI automation")

    assert len(scored) == 2
    assert any("North-star" in rec.message for rec in caplog.records)
    assert any("50%" in rec.message for rec in caplog.records)


# --------------------------------------------------------------------------- #
# Confidence-gated feed exclusion (docs/PROJECT_DECISIONS.md 2026-08-25)
# --------------------------------------------------------------------------- #
@patch("core.intent_classifier.classify_tweets_batch")
def test_confident_seller_excluded_but_borderline_seller_kept(mock_batch):
    mock_batch.return_value = [
        MagicMock(intent="self_promotion", confidence=0.9, relevance_score=50, reasoning="r"),
        MagicMock(intent="self_promotion", confidence=0.4, relevance_score=30, reasoning="r"),
        MagicMock(intent="irrelevant", confidence=0.95, relevance_score=0, reasoning="r"),
        MagicMock(intent="seeking_help", confidence=0.8, relevance_score=90, reasoning="r"),
    ]
    tweets = [_tweet(str(i), "") for i in range(1, 5)]

    scored = classify_and_score(tweets, "AI automation")
    by_id = {t.tweet_id: t for t in scored}

    assert by_id["1"].feed_excluded is True   # confident self_promotion
    assert by_id["2"].feed_excluded is False  # borderline seller stays visible
    assert by_id["3"].feed_excluded is True   # irrelevant always out
    assert by_id["4"].feed_excluded is False  # buyer always in


@patch("core.intent_classifier.classify_tweets_batch")
def test_nothing_is_dropped_from_returned_list(mock_batch):
    """Exclusion must de-prioritize, never destroy: all evaluated tweets are
    returned so the UI expander and CSV (All Tweets) export keep them."""
    mock_batch.return_value = [
        MagicMock(intent="irrelevant", confidence=0.99, relevance_score=0, reasoning="r"),
        MagicMock(intent="seeking_help", confidence=0.95, relevance_score=88, reasoning="r"),
    ]
    tweets = [_tweet("1", ""), _tweet("2", "")]

    scored = classify_and_score(tweets, "AI automation")

    assert len(scored) == 2
    assert sum(1 for t in scored if t.feed_excluded) == 1

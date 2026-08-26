"""Pydantic data models shared across the core/ and ui/ layers.

Three models (see ARCHITECTURE.md §4.1, §4.2, §4.3):
- StructuredQuery — LLM output produced from the user's natural-language prompt;
  fields mirror the OpenAI function-calling schema in §4.1.
- NormalizedTweet — a tweet from TwtAPI, normalized to a single
  shape and enriched with LLM scoring/intent fields.
- TweetAnalysis — the per-tweet LLM analysis result (OpenAI Structured Output).

This module is data-only and contains no Streamlit imports (AGENT.md Rule 3).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class StructuredQuery(BaseModel):
    """Structured Twitter search parameters extracted by the LLM from the user's
    natural-language prompt (ARCHITECTURE.md §4.1)."""

    keywords: str  # Primary Twitter search string
    alternative_queries: list[str]  # 2-3 alternative phrasings
    hashtags: list[str]  # Relevant hashtags to include
    exclude_terms: list[str]  # Terms to add as -term exclusions
    intent_description: str  # What kind of posts we're looking for
    since_date: str | None = None  # Optional YYYY-MM-DD cutoff
    until_date: str | None = None  # Optional YYYY-MM-DD upper bound
    # --- Query-plan v2 (combinatorial search, DEEP_RESEARCH_QUERY_PROCESSOR.md #3).
    # Additive with empty defaults so cached entries and legacy callers stay valid.
    # When BOTH are non-empty, build_query_string() emits
    # ("phrase1" OR ...) ("noun1" OR ...) instead of enumerated full sentences.
    intent_phrases: list[str] = []  # Buyer-intent verbs/questions: "need", "LF", "who can"…
    target_nouns: list[str] = []  # What buyers call the role/service: "video editor"…
    # Query-plan v2.5b (two-tier recall): explorer terms are UN grounded bets on
    # buyer vocabulary beyond the sample set — platforms, tools, synonyms.
    # They widen the net inside the same OR-noun-group; intent phrases still
    # gate precision. Defaults keep legacy callers valid.
    explorer_terms: list[str] = []
    # Query-plan v2.5 (self-grounding): synthetic buyer tweets the model drafted
    # BEFORE choosing keywords — core keyword words must appear in ≥1 sample.
    # Not used in the search query itself; kept for debugging/eval inspection.
    sample_buyer_tweets: list[str] = []



class NormalizedTweet(BaseModel):
    """A tweet fetched from TwtAPI, normalized to a single shape
    (ARCHITECTURE.md §4.2). Scoring/intent fields default to empty until the
    intent classifier populates them."""

    tweet_id: str
    author_name: str  # Display name (e.g. "John Doe")
    author_handle: str  # @handle without @ (e.g. "john_doe")
    author_followers: int  # Follower count — used in authority scoring
    content: str  # Full tweet text
    created_at: datetime  # datetime object (NOT str)
    likes: int  # Like count — used in engagement scoring
    retweets: int  # Retweet count — used in engagement scoring
    tweet_url: str  # Direct URL to the tweet
    source: Literal["twtapi"]
    relevance_score: int = 0
    intent_label: str = ""  # seeking_help|self_promotion|general_discussion|irrelevant
    reasoning: str = ""  # LLM reasoning — shown as 💡 AI Note in UI
    is_spam: bool = False
    # True when the tweet is kept out of the main feed (confident seller /
    # off-topic). Never deleted: still exported via CSV (All Tweets) and shown
    # under the UI's "Filtered out" expander (DEEP_RESEARCH_QUERY_PROCESSOR.md).
    feed_excluded: bool = False


class TweetAnalysis(BaseModel):
    """Per-tweet LLM analysis result (ARCHITECTURE.md §4.3). Returned via OpenAI
    Structured Output; the relevance_score here is the AI component only, before
    the composite scoring formula is applied."""

    intent: Literal["seeking_help", "self_promotion", "general_discussion", "irrelevant"]
    confidence: float  # 0.0 – 1.0
    relevance_score: int  # 0 – 100 (AI component only, before composite)
    reasoning: str  # 1-2 sentence explanation — shown as 💡 AI Note in UI

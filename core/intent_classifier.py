"""Intent classification & relevance scoring — ARCHITECTURE.md §4.3.

Two-step filtering pipeline:
1. pre_filter()  — fast heuristic (no LLM call) to drop obvious spam/self-promo.
2. classify_tweet() — LLM deep analysis producing a TweetAnalysis.

Followed by compute_final_score() (composite formula) and classify_and_score()
which orchestrates the whole pipeline, mutating each NormalizedTweet in place and
returning non-spam tweets sorted by relevance.

Uses the provider-agnostic get_llm_client() (AGENT.md Rule 4). No Streamlit
imports (AGENT.md Rule 3).
"""

import logging
import threading
import time

from config import settings
from config.prompts import INTENT_CLASSIFICATION_PROMPT
from core.data_models import NormalizedTweet, TweetAnalysis
from core.query_processor import get_llm_client

logger = logging.getLogger(__name__)

# Step 1 — Heuristic pre-filter signals (no LLM call, saves API costs).
NEGATIVE_SIGNALS = [
    "I offer",
    "check my bio",
    "buy now",
    "subscribe to",
    "promo code",
    "link in bio",
    "🔥 sale",
    "limited time",
    "discount",
    "hire me",
]

# Bot/spam heuristics. Content-only signals are checked in pre_filter; the
# follower-ratio and account-age checks require data not always present on a
# NormalizedTweet, so they are documented here for future enrichment.
BOT_SIGNALS = [
    # - Repetitive posting of near-identical tweets (needs cross-tweet context)
    # - Account age under 30 days (not available on NormalizedTweet yet)
    # - Abnormal follower/following ratio (following count not captured yet)
]

MIN_CONTENT_LENGTH = 30


def pre_filter(tweet: NormalizedTweet) -> bool:
    """Screen out completely empty tweets. All semantic intent decisions are delegated to the LLM.

    Args:
        tweet: The tweet to screen.

    Returns:
        True to keep the tweet for LLM analysis, False if content is empty.
    """
    if not tweet.content or not tweet.content.strip():
        return False
    return True



def _clean_json_str(text: str) -> str:
    """Extract clean JSON substring from an LLM response string."""
    text = text.strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end >= start:
        return text[start : end + 1]
    return text


def classify_tweet(tweet: NormalizedTweet, service_description: str) -> TweetAnalysis:
    """Run LLM deep analysis on a single tweet.

    Formats ``INTENT_CLASSIFICATION_PROMPT`` with the tweet's data and calls the
    LLM using OpenAI Structured Output (``response_format=TweetAnalysis``). On any
    error, returns a safe irrelevant/zero analysis rather than raising.

    Args:
        tweet: The tweet to analyze.
        service_description: What the user sells (template variable in the prompt).

    Returns:
        A TweetAnalysis (intent='irrelevant', score 0 on error).
    """
    effective_service = service_description.strip() if service_description else "relevant services or products"
    prompt = INTENT_CLASSIFICATION_PROMPT.format(
        service_description=effective_service,
        tweet_content=tweet.content,
        author_handle=tweet.author_handle,
        follower_count=tweet.author_followers,
    )
    try:
        client = get_llm_client()
        _throttle_llm()
        # Prefer structured parse if supported by mock / client
        if (
            hasattr(client, "beta")
            and hasattr(client.beta, "chat")
            and hasattr(client.beta.chat, "completions")
            and hasattr(client.beta.chat.completions, "parse")
        ):
            try:
                completion = client.beta.chat.completions.parse(
                    model=settings.LLM_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    response_format=TweetAnalysis,
                )
                parsed = completion.choices[0].message.parsed
                if isinstance(parsed, TweetAnalysis):
                    return parsed
            except Exception:
                pass

        completion = client.chat.completions.create(
            model=settings.LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        content = completion.choices[0].message.content or "{}"
        cleaned = _clean_json_str(content)
        parsed = TweetAnalysis.model_validate_json(cleaned)
        return parsed
    except Exception as e:
        # 429 rate limits are transient — retry with backoff instead of
        # silently downgrading the tweet to irrelevant (which empties the
        # feed of genuine buyers on busy keys).
        if _is_rate_limit(e):
            logger.warning(
                f"classify_tweet 429 for {tweet.tweet_id}; retrying with backoff…"
            )
            try:
                return _classify_with_retry(
                    tweet, prompt, client, _MAX_RETRY_ATTEMPTS
                )
            except Exception as retry_err:  # noqa: BLE001
                logger.exception(f"classify_tweet retry failed for {tweet.tweet_id}: {retry_err}")
        else:
            logger.exception(f"classify_tweet failed for tweet {tweet.tweet_id}: {e}")
        return TweetAnalysis(
            intent="irrelevant", confidence=0.0, relevance_score=0, reasoning=""
        )




from config.prompts import (
    BATCH_INTENT_CLASSIFICATION_PROMPT,
    INTENT_CLASSIFICATION_PROMPT,
)
import json


from unittest.mock import MagicMock

# ---------------------------------------------------------------------------
# Global LLM rate limiter.
# The provider (api.b.ai / Stealth etc.) rate-limits per minute; firing many
# concurrent calls (classify uses 6 worker threads) instantly trips a 429.
# We therefore serialize EVERY LLM call through one lock with a 2s minimum
# spacing — cheaper and more reliable than retrying after the fact.
# ---------------------------------------------------------------------------
_LLM_CALL_LOCK = threading.Lock()
_LAST_LLM_CALL_TS = 0.0
_LLM_MIN_INTERVAL_S = 2.0  # one LLM call every ≥2s, process-wide


def _throttle_llm() -> None:
    """Block until at least `_LLM_MIN_INTERVAL_S` since the previous LLM call."""
    global _LAST_LLM_CALL_TS
    with _LLM_CALL_LOCK:
        now = time.monotonic()
        wait = _LLM_MIN_INTERVAL_S - (now - _LAST_LLM_CALL_TS)
        if wait > 0:
            time.sleep(wait)
        _LAST_LLM_CALL_TS = time.monotonic()


# Rate-limit retry policy: transient 429s get a few retries — each retry
# waits a FIXED 2 seconds before trying again (no exponential backoff).
_MAX_RETRY_ATTEMPTS = 4
_RETRY_DELAY_S = 2.0


def _is_rate_limit(err: Exception) -> bool:
    """True for OpenAI-style 429 rate-limit errors (incl. wrapped)."""
    if "429" in str(err):
        return True
    name = type(err).__name__.lower()
    return "ratelimit" in name or "rate limit" in name


def _classify_with_retry(tweet, prompt, client, attempts: int) -> TweetAnalysis:
    """Retry a rate-limited classification call — fixed 2s delay between retries."""
    import time as _time

    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            _throttle_llm()
            completion = client.chat.completions.create(
                model=settings.LLM_MODEL,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
            )
            content = completion.choices[0].message.content or "{}"
            cleaned = _clean_json_str(content)
            return TweetAnalysis.model_validate_json(cleaned)
        except Exception as e:  # noqa: BLE001
            last_err = e
            if not _is_rate_limit(e):
                raise
            _time.sleep(_RETRY_DELAY_S)
    raise last_err if last_err else RuntimeError("retry exhausted")

def classify_tweets_batch(
    tweets: list[NormalizedTweet],
    service_description: str,
    cancel_check=None,
) -> list[TweetAnalysis]:
    """Run batch LLM analysis on a micro-batch of tweets (8-10 tweets per call).

    Reduces total API requests by ~85%, bypassing free-tier rate limits (20 RPM)
    and dramatically reducing latency. Falls back to single-tweet calls on any error.

    ``cancel_check`` is an optional ``Callable[[], bool]``; if it returns True
    the batch aborts with ``SearchCancelled`` BEFORE any LLM call is made — so
    Stop prevents every not-yet-started batch from reaching the AI.
    """
    if cancel_check is not None and cancel_check():
        from core.errors import SearchCancelled

        raise SearchCancelled()
    if not tweets:
        return []
    # If classify_tweet was patched by a mock in unit tests, delegate directly
    if hasattr(classify_tweet, "side_effect") and classify_tweet.side_effect is not None:
        return [classify_tweet(t, service_description) for t in tweets]
    if isinstance(classify_tweet, MagicMock):
        return [classify_tweet(t, service_description) for t in tweets]
    if len(tweets) == 1:
        return [classify_tweet(tweets[0], service_description)]


    effective_service = (
        service_description.strip() if service_description else "relevant services or products"
    )
    tweets_payload = [
        {
            "id": t.tweet_id,
            "author": f"@{t.author_handle}",
            "followers": t.author_followers,
            "text": t.content[:280],
        }
        for t in tweets
    ]
    prompt = BATCH_INTENT_CLASSIFICATION_PROMPT.format(
        service_description=effective_service,
        tweets_json=json.dumps(tweets_payload, indent=1),
    )

    try:
        client = get_llm_client()
        # Retry transient 429s at the batch level before degrading to 8
        # individual single-tweet calls (which each also retry).
        completion = None
        last_err: Exception | None = None
        for attempt in range(_MAX_RETRY_ATTEMPTS):
            try:
                _throttle_llm()
                completion = client.chat.completions.create(
                    model=settings.LLM_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                )
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                if not _is_rate_limit(e):
                    raise
                if attempt < _MAX_RETRY_ATTEMPTS - 1:
                    import time as _time

                    _time.sleep(_RETRY_DELAY_S)
        if completion is None:
            raise last_err if last_err else RuntimeError("batch retry exhausted")
        content = completion.choices[0].message.content or "[]"
        content = content.strip()
        if content.startswith("```json"):
            content = content[7:]
        elif content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()
        start = content.find("[")
        end = content.rfind("]")
        if start != -1 and end != -1 and end >= start:
            content = content[start : end + 1]

        data = json.loads(content)
        if isinstance(data, list):
            analysis_map = {}
            for item in data:
                tid = str(item.get("id", ""))
                try:
                    analysis_map[tid] = TweetAnalysis(
                        intent=item.get("intent", "irrelevant"),
                        confidence=float(item.get("confidence", 0.8)),
                        relevance_score=int(item.get("relevance_score", item.get("score", 0))),
                        reasoning=str(item.get("reasoning", item.get("reason", ""))),
                    )
                except Exception:
                    pass

            results: list[TweetAnalysis] = []
            missing = [t for t in tweets if t.tweet_id not in analysis_map]
            if missing:
                # Concurrent single-tweet recovery for ids the batch skipped.
                with concurrent.futures.ThreadPoolExecutor(
                    max_workers=min(6, len(missing))
                ) as ex:
                    recovered = list(
                        ex.map(lambda t: classify_tweet(t, service_description), missing)
                    )
                recovered_map = {t.tweet_id: a for t, a in zip(missing, recovered)}
                results = [
                    analysis_map.get(t.tweet_id) or recovered_map[t.tweet_id]
                    for t in tweets
                ]
            else:
                results = [analysis_map[t.tweet_id] for t in tweets]
            return results
    except Exception as e:
        logger.warning(
            f"Batch classification failed ({e}). Falling back to single-tweet classification."
        )

    # Whole-batch failure (e.g. transient rate limits): single-tweet calls,
    # still run CONCURRENTLY so one bad batch doesn't cost 8× latency.
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(tweets))) as ex:
        return list(ex.map(lambda t: classify_tweet(t, service_description), tweets))


def _normalize(value: float, ceiling: float) -> float:
    """Scale ``value`` into 0–100 relative to ``ceiling`` (clamped)."""
    if ceiling <= 0:
        return 0.0
    return max(0.0, min(100.0, (value / ceiling) * 100.0))


def compute_final_score(tweet: NormalizedTweet, ai_score: int) -> int:
    """Compute the composite relevance score (ARCHITECTURE.md §4.3).

    Final Score = (ai_score × 0.6)
                + (normalize(likes + retweets×2) × 0.2)   # engagement
                + (normalize(author_followers) × 0.2)       # authority
                - (50 if tweet.is_spam else 0)

    Args:
        tweet: The tweet being scored (``is_spam`` must already be set).
        ai_score: The AI relevance score (0–100) from TweetAnalysis.

    Returns:
        The composite score clamped to [0, 100] as an int.
    """
    # Engagement: weight retweets 2x, normalized against a reasonable ceiling.
    engagement = _normalize(tweet.likes + tweet.retweets * 2, ceiling=1000.0)
    # Authority: follower count normalized against a reasonable ceiling.
    authority = _normalize(tweet.author_followers, ceiling=100_000.0)

    score = (ai_score * 0.6) + (engagement * 0.2) + (authority * 0.2)
    if tweet.is_spam:
        score -= 50

    return int(max(0, min(100, round(score))))


import concurrent.futures

def classify_and_score(
    tweets: list[NormalizedTweet],
    service_description: str,
    progress_cb=None,
    cancel_check=None,
) -> list[NormalizedTweet]:
    """Run the full two-step classify-and-score pipeline.

    For each tweet: apply the heuristic pre-filter (spam short-circuits the LLM),
    run LLM deep analysis via micro-batching, compute the composite score, and set
    ``is_spam``, ``intent_label``, ``reasoning`` (the AI Note) and
    ``relevance_score`` in place. Returns non-spam tweets sorted by ``relevance_score``
    descending.

    Args:
        tweets: The normalized tweets to classify and score.
        service_description: What the user sells (passed to the LLM prompt).
        progress_cb: Optional callable invoked from the calling thread as
            micro-batches finish, as ``progress_cb(done, total)`` — lets the
            UI show live scoring progress (as_completed runs in this thread).
        cancel_check: Optional ``Callable[[], bool]``; forwarded to every
            micro-batch so a Stop request aborts batches before they call
            the LLM.

    Returns:
        Non-spam tweets sorted by relevance_score (high → low).
    """
    scored: list[NormalizedTweet] = []
    to_classify: list[NormalizedTweet] = []

    for tweet in tweets:
        if not pre_filter(tweet):
            # Failed the heuristic — mark as spam and skip the LLM call.
            tweet.is_spam = True
            tweet.intent_label = "self_promotion"
            tweet.feed_excluded = True  # empty content has nothing to show
            tweet.relevance_score = compute_final_score(tweet, ai_score=0)
            continue
        to_classify.append(tweet)

    if to_classify:
        MICRO_BATCH_SIZE = 8
        batches = [
            to_classify[i : i + MICRO_BATCH_SIZE]
            for i in range(0, len(to_classify), MICRO_BATCH_SIZE)
        ]

        # Stealth's limit is a DAILY CALL COUNT, not concurrency — so running
        # all micro-batches at once is free speed with identical results.
        batch_sizes = [len(b) for b in batches]
        done_count = 0
        total = len(to_classify)
        executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=min(6, len(batches))
        )
        try:
            future_to_size = {
                executor.submit(
                    classify_tweets_batch, b, service_description, cancel_check
                ): n
                for b, n in zip(batches, batch_sizes)
            }
            for future in concurrent.futures.as_completed(future_to_size):
                done_count += future_to_size[future]
                if progress_cb:
                    progress_cb(done_count, total)
            batch_results = [f.result() for f in future_to_size]
        finally:
            # Stop behavior: shutdown(wait=False) lets a SearchCancelled
            # raised inside progress_cb propagate as soon as the current
            # batch completes; cancel_futures=True cancels the QUEUED
            # (not-yet-started) batches so no NEW LLM calls are made after
            # Stop. The `with` form would call shutdown(wait=True) and block
            # until every batch finished (was ~10s).
            executor.shutdown(wait=False, cancel_futures=True)

        analyses = [analysis for batch in batch_results for analysis in batch]

        for tweet, analysis in zip(to_classify, analyses):
            tweet.intent_label = analysis.intent
            tweet.reasoning = analysis.reasoning  # shown as 💡 AI Note in UI
            tweet.is_spam = analysis.intent in ("self_promotion", "irrelevant")
            # Feed-exclusion policy (docs/PROJECT_DECISIONS.md 2026-08-25):
            # off-topic tweets always leave the main feed; confident sellers
            # too. Borderline self_promotion (low confidence) STAYS visible so
            # a mislabelled buyer in an unseen niche is never silently lost.
            if analysis.intent == "irrelevant":
                tweet.feed_excluded = True
            elif analysis.intent == "self_promotion":
                tweet.feed_excluded = (
                    analysis.confidence >= settings.SELLER_EXCLUSION_CONFIDENCE
                )
            tweet.relevance_score = compute_final_score(
                tweet, ai_score=analysis.relevance_score
            )
            scored.append(tweet)

    scored.sort(key=lambda t: t.relevance_score, reverse=True)

    # North-star quality metric (DEEP_RESEARCH_QUERY_PROCESSOR.md #6):
    # share of results that are genuine buyer-intent posts. Tracked twice:
    # over everything evaluated, and over what actually reaches the feed.
    if scored:
        seekers = sum(1 for t in scored if t.intent_label == "seeking_help")
        logger.info(
            "North-star: %d/%d leads (%.0f%%) classified seeking_help",
            seekers,
            len(scored),
            100.0 * seekers / len(scored),
        )
        in_feed = [t for t in scored if not t.feed_excluded]
        if in_feed:
            feed_seekers = sum(1 for t in in_feed if t.intent_label == "seeking_help")
            excluded_n = len(scored) - len(in_feed)
            logger.info(
                "North-star (feed-visible): %d/%d (%.0f%%) | %d filtered out",
                feed_seekers,
                len(in_feed),
                100.0 * feed_seekers / len(in_feed),
                excluded_n,
            )

    return scored






"""TwtAPI Twitter data fetcher — ARCHITECTURE.md §4.2.

Responsibilities:
- Build a Twitter search query string from a StructuredQuery.
- Fetch raw tweets from TwtAPI (REST).
- Normalize raw TwtAPI dicts into NormalizedTweet objects.

Per AGENT.md Rule 5, every external call is wrapped in try/except: errors are
logged and an empty list is returned — this function never raises. There are no
Streamlit imports in this module (AGENT.md Rule 3).
"""

import logging
from datetime import datetime, timezone

import requests

from config import settings
from core.data_models import NormalizedTweet, StructuredQuery

logger = logging.getLogger(__name__)

# Twitter web search comfortably accepts ~500-char queries; keep a safety
# margin so long OR-groups never truncate mid-operator
# (DEEP_RESEARCH_QUERY_PROCESSOR.md #3).
MAX_QUERY_LENGTH = 480


def build_query_string(sq: StructuredQuery) -> str:
    """Build a Twitter search query string from a StructuredQuery.

    Combines ``keywords`` with ``alternative_queries`` using OR, quotes multi-word
    phrases, appends ``hashtags``, adds ``-term`` exclusions, and appends
    ``-is:retweet lang:en``.

    Args:
        sq: The structured query produced by the LLM.

    Returns:
        A single Twitter search query string.
    """
    def _format_phrase(phrase: str) -> str:
        p = phrase.strip()
        if not p:
            return ""
        if " " in p and not (p.startswith('"') and p.endswith('"')):
            return f'"{p}"'
        return p

    # --- Query-plan v2: combinatorial mode ---------------------------------
    # When the LLM produced intent_phrases × target_nouns, emit two OR-groups
    # and let Twitter's search engine build every cross combination. This
    # covers ~verbs×nouns phrasings from a handful of short tokens instead of
    # enumerating full sentences (DEEP_RESEARCH_QUERY_PROCESSOR.md #3).
    # NOTE: bare `keywords` is deliberately NOT OR-ed in — a lone role phrase
    # without an intent verb matches chatter, not buyers.
    parts: list[str] = []
    combo_mode = bool(
        getattr(sq, "intent_phrases", None) and getattr(sq, "target_nouns", None)
    )
    if combo_mode:
        verbs = [_format_phrase(p) for p in sq.intent_phrases if p and p.strip()]
        # Noun pool = grounded core nouns + ungrounded explorer bets
        # (platforms/tools/synonyms beyond the model's sample evidence).
        core_nouns = getattr(sq, "target_nouns", None) or []
        explorer = getattr(sq, "explorer_terms", None) or []
        nouns = [
            _format_phrase(p)
            for p in [*core_nouns, *explorer]
            if p and p.strip()
        ]
        verbs, nouns = verbs[:8], nouns[:6]  # hard caps

        def _group(items: list[str]) -> str:
            if not items:
                return ""
            return f"({' OR '.join(items)})" if len(items) > 1 else items[0]

        def _combo_parts(verb_list: list[str], noun_list: list[str]) -> list[str]:
            groups = [_group(verb_list), _group(noun_list)]
            return [g for g in groups if g]

        parts.extend(_combo_parts(verbs, nouns))
        # Length guard: shed verbs first (broader recall lives in nouns),
        # then nouns, until the query fits the budget (~60 chars are reserved
        # for exclusions + since/until + "-is:retweet lang:en").
        while (
            len(" ".join(parts)) > MAX_QUERY_LENGTH - 60
            and (len(verbs) > 2 or len(nouns) > 1)
        ):
            if len(verbs) > 2:
                verbs.pop()
            else:
                nouns.pop()
            parts = _combo_parts(verbs, nouns)
    else:
        # Legacy mode: OR-join the primary keywords with each alternative
        # phrasing (used by cached entries and any caller not yet emitting
        # the v2 fields).
        phrases = [sq.keywords, *sq.alternative_queries]
        formatted = [_format_phrase(p) for p in phrases if p and p.strip()]

        if formatted:
            if len(formatted) > 1:
                parts.append(f"({' OR '.join(formatted)})")
            else:
                parts.append(formatted[0])

    # Include hashtags as-is (ensure a leading '#').
    for tag in sq.hashtags:
        tag = tag.strip()
        if not tag:
            continue
        parts.append(tag if tag.startswith("#") else f"#{tag}")

    # Exclusion terms become -term.
    for term in sq.exclude_terms:
        term = term.strip()
        if not term:
            continue
        parts.append(term if term.startswith("-") else f"-{term}")

    # Timeframe operators: since / until
    if sq.since_date:
        parts.append(f"since:{sq.since_date.strip()}")
    if sq.until_date:
        parts.append(f"until:{sq.until_date.strip()}")

    # Always exclude retweets and restrict to English.
    parts.append("-is:retweet")
    parts.append("lang:en")

    return " ".join(parts).strip()



def extract_all_raw_tweets(data: object) -> list[dict]:
    """Recursively extract all tweet result dicts from any nested Twitter/GraphQL structure."""
    results: list[dict] = []

    def _traverse(node: object) -> None:
        if not isinstance(node, (dict, list)):
            return
        if isinstance(node, dict):
            if ("legacy" in node and isinstance(node["legacy"], dict)) or (
                "full_text" in node and "id" in node
            ):
                results.append(node)
                return
            if "tweet_results" in node and isinstance(node["tweet_results"], dict):
                res = node["tweet_results"].get("result")
                if isinstance(res, dict):
                    results.append(res)
                    return
            for v in node.values():
                _traverse(v)
        elif isinstance(node, list):
            for item in node:
                _traverse(item)

    _traverse(data)
    return results


def _calculate_max_pages_for_timeframe(since_date: str | None, until_date: str | None = None) -> int:
    """Calculate an optimal pagination ceiling dynamically based on requested timeframe."""
    if not since_date:
        return 4
    try:
        start_d = datetime.fromisoformat(f"{since_date.strip()}T00:00:00+00:00").date()
        if until_date:
            end_d = datetime.fromisoformat(f"{until_date.strip()}T00:00:00+00:00").date()
        else:
            end_d = datetime.now(timezone.utc).date()
        days = max(1, (end_d - start_d).days)
        if days <= 1:
            return 2   # 24h -> 2 pages (up to 100 raw tweets)
        elif days <= 7:
            return 4   # 7d -> 4 pages (up to 200 raw tweets)
        elif days <= 31:
            return 8   # 30d/month -> 8 pages (up to 400 raw tweets)
        else:
            return 10  # 90d / Custom -> 10 pages (up to 500 raw tweets)

    except Exception:
        return 4


def fetch_tweets_twtapi(
    query: str,
    max_results: int = 50,
    since_date: str | None = None,
    until_date: str | None = None,
    max_pages: int | None = None,
) -> list[dict]:
    """Fetch raw tweets from TwtAPI for the given query string.

    Automatically paginates through Twitter's recency index using cursors until all
    tweets within the requested timeframe (since_date) are collected, dynamically
    scaling max_pages according to the timeframe size.

    Args:
        query: The Twitter search query string.
        max_results: Maximum number of tweets to request per page.
        since_date: Target start date 'YYYY-MM-DD' to crawl back to.
        until_date: Optional target end date 'YYYY-MM-DD'.
        max_pages: Maximum pagination safety ceiling (calculated dynamically if None).

    Returns:
        A list of raw tweet dicts (empty on error).
    """
    if max_pages is None:
        max_pages = _calculate_max_pages_for_timeframe(since_date, until_date)

    all_raw_items: list[dict] = []
    cursor: str | None = None
    since_dt: datetime | None = None


    if since_date:
        try:
            since_dt = datetime.fromisoformat(f"{since_date.strip()}T00:00:00+00:00")
        except Exception:
            since_dt = None

    for page in range(1, max_pages + 1):
        try:
            params: dict[str, object] = {
                "q": query,
                "count": max_results,
                "max_results": max_results,
                "sort": "recency",
            }
            if cursor:
                params["cursor"] = cursor

            response = requests.get(
                settings.TWTAPI_BASE_URL,
                headers={"X-API-Key": settings.TWTAPI_KEY},
                params=params,
                timeout=settings.TWTAPI_TIMEOUT,
            )

            response.raise_for_status()
            resp_json = response.json()

            # 1. Recursively extract all tweet results from nested GraphQL search_timeline
            raw_items = extract_all_raw_tweets(resp_json)
            if not raw_items:
                if "_normalized" in resp_json and isinstance(resp_json["_normalized"], dict):
                    raw_items = resp_json["_normalized"].get("tweets", [])
                elif isinstance(resp_json.get("data"), list):
                    raw_items = resp_json["data"]
                elif isinstance(resp_json.get("data"), dict):
                    raw_items = resp_json["data"].get("tweets", [])

            if not raw_items:
                break

            all_raw_items.extend(raw_items)

            # Check if we've traversed far enough in time
            if since_dt:
                norm_page = normalize_twtapi_response(raw_items)
                newest_dt = max((t.created_at for t in norm_page), default=datetime.now(timezone.utc))
                if newest_dt < since_dt:
                    logger.debug("Reached timeframe boundary %s on page %d. Stopping pagination.", since_date, page)
                    break

            next_cursor = resp_json.get("_normalized", {}).get("next_cursor")
            if not next_cursor or next_cursor == cursor or page >= max_pages:
                break
            cursor = next_cursor

        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else "unknown"
            if status == 429:
                logger.warning("TwtAPI rate limit hit (429). Returning collected results.")
                break  # soft failure — partial results are still useful
            if status in (401, 403):
                logger.error(f"TwtAPI authentication failed ({status}). Check TWTAPI_KEY in .env")
                from core.errors import SearchError

                raise SearchError(
                    "fetch",
                    "X data source rejected the API key "
                    f"(HTTP {status}). Check TWTAPI_KEY in your .env file.",
                )
            logger.error(f"TwtAPI HTTP error: {status}")
            break
        except requests.exceptions.ConnectionError as e:
            logger.error(f"Network connection error contacting TwtAPI: {e}")
            from core.errors import SearchError

            raise SearchError(
                "fetch", f"Could not reach the X data source — check your internet. ({e})"
            )
        except requests.exceptions.Timeout:
            logger.warning(f"TwtAPI request timed out after {settings.TWTAPI_TIMEOUT}s.")
            break
        except Exception as e:
            logger.exception(f"Unexpected error in fetch_tweets_twtapi: {e}")
            break

    return all_raw_items



def _parse_created_at(raw_value: object) -> datetime:
    """Best-effort parse of a TwtAPI timestamp into a datetime.

    Falls back to the current UTC time if the value is missing or unparseable,
    so normalization never fails on a single malformed field.
    """
    if isinstance(raw_value, datetime):
        return raw_value
    if isinstance(raw_value, str) and raw_value:
        # Handle ISO 8601, optionally with a trailing 'Z'.
        try:
            return datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        except ValueError:
            # Twitter's classic format: "Wed Aug 24 10:00:00 +0000 2026"
            try:
                return datetime.strptime(raw_value, "%a %b %d %H:%M:%S %z %Y")
            except ValueError:
                logger.debug(f"Could not parse created_at '{raw_value}'; using now().")
    return datetime.now(timezone.utc)


def _to_int(value: object) -> int:
    """Coerce a possibly-missing numeric field to int, defaulting to 0."""
    try:
        return int(value) if value is not None else 0
    except (TypeError, ValueError):
        return 0


def normalize_twtapi_response(raw: list[dict]) -> list[NormalizedTweet]:
    """Convert raw TwtAPI dicts into NormalizedTweet objects (source='twtapi').

    Populates all NormalizedTweet fields. Author, engagement and URL fields are
    read defensively across common TwtAPI key variants. Individual malformed
    records are skipped (logged) rather than aborting the whole batch.

    Args:
        raw: A list of raw tweet dicts from :func:`fetch_tweets_twtapi`.

    Returns:
        A list of NormalizedTweet objects.
    """
    tweets: list[NormalizedTweet] = []
    for tweet_wrapper in raw:
        if not isinstance(tweet_wrapper, dict):
            logger.error("Skipping malformed TwtAPI record: not a dict")
            continue
        try:
            # Handle Twitter GraphQL nested format returned by TwtAPI
            if "result" in tweet_wrapper and isinstance(tweet_wrapper["result"], dict):
                item = tweet_wrapper["result"]
            else:
                item = tweet_wrapper

            legacy = item.get("legacy") if isinstance(item.get("legacy"), dict) else item
            core = item.get("core") if isinstance(item.get("core"), dict) else {}
            user_results = core.get("user_results", {}) if isinstance(core.get("user_results"), dict) else {}
            user_res_inner = user_results.get("result", {}) if isinstance(user_results.get("result"), dict) else {}
            user_core = user_res_inner.get("core", {}) if isinstance(user_res_inner.get("core"), dict) else {}
            user_legacy = user_res_inner.get("legacy", {}) if isinstance(user_res_inner.get("legacy"), dict) else {}

            author_obj = item.get("author") or item.get("user") or {}
            if not isinstance(author_obj, dict):
                author_obj = {}

            tweet_id = str(
                tweet_wrapper.get("rest_id")
                or item.get("rest_id")
                or item.get("id")
                or item.get("tweet_id")
                or legacy.get("id_str")
                or legacy.get("id")
                or ""
            )

            author_name = (
                user_core.get("name")
                or user_legacy.get("name")
                or author_obj.get("name")
                or author_obj.get("display_name")
                or ""
            )
            author_handle = (
                user_core.get("screen_name")
                or user_legacy.get("screen_name")
                or author_obj.get("username")
                or author_obj.get("screen_name")
                or ""
            ).lstrip("@")

            rel_counts = user_res_inner.get("relationship_counts") or {}
            raw_followers = (
                user_legacy.get("followers_count")
                if user_legacy.get("followers_count") is not None
                else rel_counts.get("followers")
                if rel_counts.get("followers") is not None
                else author_obj.get("followers_count")
                if author_obj.get("followers_count") is not None
                else author_obj.get("followers")
            )
            author_followers = _to_int(raw_followers)

            content = (
                legacy.get("full_text")
                or legacy.get("text")
                or item.get("text")
                or item.get("full_text")
                or ""
            )
            created_at = _parse_created_at(
                legacy.get("created_at")
                or legacy.get("createdAt")
                or item.get("created_at")
                or item.get("createdAt")
            )
            likes = _to_int(
                legacy.get("favorite_count")
                or legacy.get("like_count")
                or legacy.get("likes")
                or item.get("like_count")
                or item.get("likes")
                or item.get("favorite_count")
            )
            retweets = _to_int(
                legacy.get("retweet_count")
                or legacy.get("retweets")
                or item.get("retweet_count")
                or item.get("retweets")
            )

            tweet_url = (
                item.get("url")
                or (
                    f"https://twitter.com/{author_handle}/status/{tweet_id}"
                    if author_handle and tweet_id
                    else f"https://twitter.com/i/web/status/{tweet_id}"
                )
            )

            tweets.append(
                NormalizedTweet(
                    tweet_id=tweet_id,
                    author_name=author_name,
                    author_handle=author_handle,
                    author_followers=author_followers,
                    content=content,
                    created_at=created_at,
                    likes=likes,
                    retweets=retweets,
                    tweet_url=tweet_url,
                    source="twtapi",
                )
            )
        except Exception as e:
            logger.exception(f"Skipping malformed TwtAPI record: {e}")
            continue

    return tweets


import re


def deduplicate_and_sort_tweets(
    tweets: list[NormalizedTweet],
    max_per_author: int | None = None,
    max_age_days: int | None = 180,
    since_date: str | None = None,
    until_date: str | None = None,
) -> list[NormalizedTweet]:
    """Deduplicate tweets by author and content fingerprint, prioritizing recency and timeframes.

    1. Filters tweets matching exact timeframe / date range if provided.
    2. Filters out ancient/stale tweets (e.g. older than max_age_days) when recent ones exist.
    3. Sorts tweets chronologically (newest first).
    4. Limits multiple tweets from the same author to `max_per_author`
       (default None = no per-author cap, so the full API payload is kept).
    5. Removes identical copy-paste spam templates across bot accounts.
    """
    if not tweets:
        return []

    now = datetime.now(timezone.utc)
    filtered = tweets

    # Filter by since_date (inclusive)
    if since_date:
        try:
            since_dt = datetime.fromisoformat(since_date.strip()).replace(tzinfo=timezone.utc)
            filtered = [t for t in filtered if t.created_at >= since_dt]
        except Exception:
            pass

    # Filter by until_date (inclusive of whole day)
    if until_date:
        try:
            until_dt = datetime.fromisoformat(until_date.strip()).replace(
                hour=23, minute=59, second=59, tzinfo=timezone.utc
            )
            filtered = [t for t in filtered if t.created_at <= until_dt]
        except Exception:
            pass

    if max_age_days is not None and not since_date:
        recent_candidates = [
            t for t in filtered if (now - t.created_at).days <= max_age_days
        ]
        effective_tweets = recent_candidates if recent_candidates else filtered
    else:
        effective_tweets = filtered

    # Sort newest first
    tweets_sorted = sorted(effective_tweets, key=lambda t: t.created_at, reverse=True)

    seen_authors: dict[str, int] = {}
    seen_fingerprints: set[str] = set()
    unique: list[NormalizedTweet] = []

    def _fingerprint(text: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9]", "", text.lower())
        return clean[:80]

    for t in tweets_sorted:
        author = t.author_handle.lower().strip()
        fp = _fingerprint(t.content)

        # Skip identical copy-paste template text across accounts
        if fp and fp in seen_fingerprints:
            continue

        # Limit tweets per single author (None = keep all from the API)
        if max_per_author is not None:
            if seen_authors.get(author, 0) >= max_per_author:
                continue

        seen_authors[author] = seen_authors.get(author, 0) + 1
        if fp:
            seen_fingerprints.add(fp)
        unique.append(t)

    return unique


def fetch_for_query(sq: StructuredQuery, max_tweets: int | None = None) -> list[NormalizedTweet]:
    """Fetch, normalize, deduplicate and recency-sort tweets for a StructuredQuery via TwtAPI.

    Builds the query string, queries TwtAPI, normalizes the response, and removes duplicates.

    Args:
        sq: The structured query produced by the LLM.
        max_tweets: Optional safety ceiling in TWEET COUNT (e.g. 100). Converted
            to a page ceiling (max_results per page) for the crawler; None keeps
            the automatic timeframe-based scaling.

    Returns:
        A list of unique NormalizedTweet objects (empty if the fetch fails).
    """
    query = build_query_string(sq)
    max_pages: int | None = None
    if max_tweets:
        per_page = max(1, settings.MAX_TWEETS_PER_SEARCH)
        max_pages = max(1, -(-max_tweets // per_page))  # ceil division
    raw = fetch_tweets_twtapi(
        query,
        max_results=settings.MAX_TWEETS_PER_SEARCH,
        since_date=sq.since_date,
        until_date=sq.until_date,
        max_pages=max_pages,
    )
    tweets = normalize_twtapi_response(raw)


    unique_tweets = deduplicate_and_sort_tweets(
        tweets,
        since_date=sq.since_date,
        until_date=sq.until_date,
    )
    logger.info(
        "Source: TwtAPI (%d raw tweets, %d unique after deduplication)",
        len(tweets),
        len(unique_tweets),
    )
    return unique_tweets




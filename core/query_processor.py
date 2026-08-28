"""Query processing pipeline — the orchestration layer for a search.

Contains the provider-agnostic LLM client factory (OpenCode Abstraction Layer,
ARCHITECTURE.md §3.3), the natural-language → StructuredQuery extraction, and the
top-level process_query() pipeline that the ui/ layer calls.

Provider is switched purely via .env (LLM_API_KEY / LLM_BASE_URL / LLM_MODEL) —
no provider strings are hardcoded here (AGENT.md Rule 2 & Rule 4). This module
has no Streamlit imports (AGENT.md Rule 3).
"""

import json
import logging
import re

import openai
import pydantic

from config import settings

from config.prompts import DEFAULT_EXCLUDE_TERMS, KEYWORD_EXTRACTION_PROMPT, KEYWORD_MODE_INTENT_VERBS
from core.cache_manager import save_results
from core.data_models import NormalizedTweet, StructuredQuery

logger = logging.getLogger(__name__)

MAX_PROMPT_LENGTH = 500

# Extraction is a deterministic planning task, not creative writing — keep the
# temperature low so identical prompts yield stable query plans
# (DEEP_RESEARCH_QUERY_PROCESSOR.md #1).
EXTRACTION_TEMPERATURE = 0.3
# On a validation/JSON failure, retry once feeding the error back to the model.
EXTRACTION_MAX_ATTEMPTS = 2

def get_llm_client() -> openai.OpenAI:
    """Return a provider-agnostic LLM client.

    Uses ``settings.LLM_API_KEY`` and ``settings.LLM_BASE_URL`` so the caller can
    switch between OpenAI, OpenRouter, Groq, or any OpenAI-compatible local server
    (Ollama) by changing only the environment (AGENT.md Rule 4).

    Returns:
        A configured ``openai.OpenAI`` client.
    """
    return openai.OpenAI(
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL,
        default_headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        },
    )


def _build_extraction_messages(user_prompt: str, feedback: str | None = None) -> list[dict]:
    """Build the chat messages for extraction, optionally with retry feedback.

    ``feedback`` carries the previous attempt's validation error so the model
    can self-correct on the retry (DEEP_RESEARCH_QUERY_PROCESSOR.md #1).
    """
    user_content = user_prompt.strip()
    if feedback:
        user_content += (
            "\n\nYour previous reply failed validation with this error:\n"
            f"{feedback[:300]}\n"
            "Return corrected output that matches the required JSON schema exactly."
        )
    return [
        {"role": "system", "content": KEYWORD_EXTRACTION_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _clean_json_str(text: str) -> str:
    """Strip markdown fences and slice out the outermost JSON object."""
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


def _parse_query_json(content: str) -> StructuredQuery:
    """Parse raw LLM content into a StructuredQuery; raises on bad format."""
    data = json.loads(_clean_json_str(content))
    return StructuredQuery(**data)


# Last-word expansions that are too generic to help precision — a bare
# "ads", "site" or "design" ANDed with intent verbs floods the 50-result cap
# with chatter. The keyword builder skips these when deriving short versions.
_GENERIC_NOUN_WORDS = {
    "ads", "app", "apps", "help", "service", "services", "software", "site",
    "tool", "tools", "company", "business", "solution", "solutions", "design",
    "content", "marketing", "agency", "agent", "bot", "page", "video",
}


def _expand_nouns(terms: list[str], limit: int = 6) -> list[str]:
    """Derive short topic words from multi-word keywords.

    "video editor" → also "editor", so informal buyer tweets like
    "my editor ghosted me, looking for a new one" still match. The last word is
    the core noun of English role/service phrases. Generic words are skipped.
    """
    nouns = list(terms)
    for t in terms:
        words = [w for w in t.split() if w]
        if len(words) > 1:
            last = words[-1].lower()
            if len(last) >= 4 and last not in _GENERIC_NOUN_WORDS:
                nouns.append(last)
    # De-dup, preserve order, cap (build_query_string caps the noun group at 6).
    seen: set[str] = set()
    out: list[str] = []
    for n in nouns:
        key = n.lower()
        if key not in seen:
            seen.add(key)
            out.append(n)
    return out[:limit]


def build_keyword_structured_query(raw: str) -> StructuredQuery:
    """Turn comma/semicolon-separated keywords into a StructuredQuery directly.

    Keyword mode skips the LLM planning call entirely (Gap 2). Two behaviours
    (docs/KEYWORD_FORMAT_RESEARCH.md, Format C):

    - **Short terms** (≤3 words each) are treated as TOPIC NOUNS and
      AND-combined with the built-in buyer-intent verb group
      (``KEYWORD_MODE_INTENT_VERBS``) — the combinatorial query
      ``(need OR looking for OR …) ("video editor" OR editor OR …)`` that
      surfaces seekers, not chatter.
    - **Long terms** (>3 words — e.g. a user pasting "looking for a video
      editor") fall back to the legacy flat-OR path so those complete phrases
      keep working untouched.

    Args:
        raw: e.g. ``"video editor, AI UGC, n8n"``

    Returns:
        A ready-to-fetch StructuredQuery (no LLM round-trip).
    """
    terms = [t.strip() for t in re.split(r"[,;]+", raw) if t.strip()]
    if not terms:
        terms = [""]

    short = [t for t in terms if len(t.split()) <= 3]
    long = [t for t in terms if len(t.split()) > 3]

    if short and not long:
        # Combinatorial (Format C): intent verbs × short topic nouns.
        nouns = _expand_nouns(short)
        return StructuredQuery(
            keywords=", ".join(short),
            alternative_queries=[],
            hashtags=[],
            exclude_terms=DEFAULT_EXCLUDE_TERMS.copy(),
            intent_description=f"Keyword search: {', '.join(short[:3])}",
            intent_phrases=KEYWORD_MODE_INTENT_VERBS.copy(),
            target_nouns=nouns,
            explorer_terms=[],
            sample_buyer_tweets=[],
            reasoning="",
        )

    # Legacy flat-OR (mixed or all-long input): respect every phrase as-is.
    return StructuredQuery(
        keywords=terms[0],
        alternative_queries=terms[1:] or [],
        hashtags=[],
        exclude_terms=DEFAULT_EXCLUDE_TERMS.copy(),
        intent_description=f"Keyword search: {', '.join(terms[:3])}",
        intent_phrases=[],
        target_nouns=[],
        explorer_terms=[],
        sample_buyer_tweets=[],
        reasoning="",
    )


def extract_structured_query(user_prompt: str) -> StructuredQuery | None:
    """Extract a StructuredQuery from the user's natural-language prompt.

    Strategy (DEEP_RESEARCH_QUERY_PROCESSOR.md #1):
    1. Path A — native OpenAI Structured Outputs
       (``beta.chat.completions.parse(response_format=StructuredQuery)``) when
       the provider/SDK supports it. Any failure here degrades silently.
    2. Path B — JSON-mode fallback for providers like Groq/Ollama, keeping the
       legacy response_format-rejection handling.
    3. On a validation/JSON failure in Path B, retry once feeding the
       validation error back to the model instead of killing the search.

    Args:
        user_prompt: The user's natural-language search description.

    Returns:
        A StructuredQuery, or None if the prompt is empty/too long or every
        path fails.
    """
    if not user_prompt or not user_prompt.strip():
        logger.warning("extract_structured_query: empty prompt.")
        return None
    if len(user_prompt) > MAX_PROMPT_LENGTH:
        logger.warning(
            f"extract_structured_query: prompt exceeds {MAX_PROMPT_LENGTH} chars."
        )
        return None

    try:
        client = get_llm_client()

        # --- Path A: native Structured Outputs -----------------------------
        if (
            hasattr(client, "beta")
            and hasattr(client.beta, "chat")
            and hasattr(client.beta.chat, "completions")
            and hasattr(client.beta.chat.completions, "parse")
        ):
            try:
                completion = client.beta.chat.completions.parse(
                    model=settings.LLM_MODEL,
                    messages=_build_extraction_messages(user_prompt),
                    response_format=StructuredQuery,
                    temperature=EXTRACTION_TEMPERATURE,
                )
                parsed = completion.choices[0].message.parsed
                if isinstance(parsed, StructuredQuery):
                    return parsed
                if isinstance(parsed, dict):
                    return StructuredQuery(**parsed)
            except openai.BadRequestError:
                # Provider does not support structured outputs — use Path B.
                logger.debug(
                    "Structured Outputs rejected by provider; using JSON mode."
                )
            except (TypeError, AttributeError):
                # Older SDK / unusual client without parse support.
                logger.debug("beta.chat.completions.parse unavailable; JSON mode.")
            except Exception as e:
                # Anything else on this path (mocks, transient SDK issues):
                # degrade to Path B rather than failing the whole search.
                logger.debug(f"Structured-output path failed ({e}); JSON mode.")

        # --- Path B: JSON mode with one validation-feedback retry ----------
        last_error: Exception | None = None
        for attempt in range(1, EXTRACTION_MAX_ATTEMPTS + 1):
            try:
                try:
                    response = client.chat.completions.create(
                        model=settings.LLM_MODEL,
                        messages=_build_extraction_messages(
                            user_prompt,
                            feedback=str(last_error) if last_error else None,
                        ),
                        temperature=EXTRACTION_TEMPERATURE,
                        response_format={"type": "json_object"},
                    )
                except (openai.BadRequestError, openai.APIError) as e:
                    # Provider rejects response_format entirely — retry bare.
                    if "response_format" in str(e).lower() or "schema" in str(e).lower():
                        response = client.chat.completions.create(
                            model=settings.LLM_MODEL,
                            messages=_build_extraction_messages(
                                user_prompt,
                                feedback=str(last_error) if last_error else None,
                            ),
                            temperature=EXTRACTION_TEMPERATURE,
                        )
                    else:
                        raise

                content = response.choices[0].message.content or "{}"
                return _parse_query_json(content)

            except json.JSONDecodeError as e:
                last_error = e
                logger.warning(
                    f"Extraction attempt {attempt}/{EXTRACTION_MAX_ATTEMPTS}: "
                    f"invalid JSON from LLM: {e}"
                )
            except pydantic.ValidationError as e:
                last_error = e
                logger.warning(
                    f"Extraction attempt {attempt}/{EXTRACTION_MAX_ATTEMPTS}: "
                    f"schema mismatch: {e}"
                )

        logger.error(
            "extract_structured_query: giving up after "
            f"{EXTRACTION_MAX_ATTEMPTS} attempts."
        )
        return None

    except openai.AuthenticationError:
        logger.error("LLM authentication failed. Check LLM_API_KEY in .env")
        return None
    except openai.RateLimitError:
        logger.warning("LLM rate limit hit during keyword extraction.")
        return None
    except openai.APIConnectionError as e:
        logger.error(f"LLM connection error during keyword extraction: {e}")
        return None
    except (KeyError, TypeError) as e:
        logger.warning(f"Invalid StructuredQuery format from LLM: {e}")
        return None
    except Exception as e:
        logger.exception(f"Unexpected error in extract_structured_query: {e}")
        return None






from datetime import date, datetime, timedelta, timezone


def process_query(
    user_prompt: str,
    service_description: str,
    timeframe: str = "7d",
    custom_start: date | str | None = None,
    custom_end: date | str | None = None,
    session_id: str = "",
    progress=None,
    cancel_check=None,
    structured_query: StructuredQuery | None = None,
    skip_tweet_ids: set[str] | None = None,
    save: bool = True,
    max_tweets: int | None = None,
) -> list[NormalizedTweet]:
    """Run the full search pipeline for a user prompt with timeframe filtering.

    Every call performs a LIVE search (fetch + classify) — previous results
    are never replayed automatically. Each completed search is persisted to
    the permanent Search History, where it can be browsed, reloaded or deleted
    from the sidebar (docs/PROJECT_DECISIONS.md 2026-08-25).

    Monitor mode (docs/DEEP_RESEARCH_MONITOR_MODE.md) uses two extra knobs:
    ``skip_tweet_ids`` makes a refresh classify ONLY tweets not seen before
    (the essential LLM-cost guard — otherwise every refresh re-scores the full
    window), and ``save=False`` stops the refresh from overwriting the history
    row that the initial search wrote.

    Args:
        user_prompt: The user's natural-language search description.
        service_description: What the user sells; passed to the intent classifier.
        timeframe: '24h' | '7d' | '30d' | 'custom'
        custom_start: Optional start date for 'custom' timeframe.
        custom_end: Optional end date for 'custom' timeframe.
        session_id: Provenance tag stored with the search (UI session).
        progress: Optional callable receiving stage events as dicts so the UI
            can show live status. Events::
                {"stage": "extract"}
                {"stage": "plan", "query": str, "n_nouns": int}
                {"stage": "fetch", "count": int}
                {"stage": "score", "done": int, "total": int}
                {"stage": "save"}
        structured_query: Pre-built query (keyword mode) — skips the LLM
            extraction step entirely.
        skip_tweet_ids: Tweet ids already classified; they are dropped right
            after the fetch so only genuinely NEW tweets reach the LLM.
        save: Persist this run to Search History (False for monitor refreshes —
            the initial search already wrote the row; overwriting it with just
            the increment would lose the previously found leads).

    Returns:
        A list of scored NormalizedTweet objects sorted by relevance.

    Raises:
        SearchError: When a stage fails in a way the user must hear about
            ('extract' plan failure, or fetch-level auth/network errors).
    """
    # 1. Compute since_date and until_date based on timeframe
    today = datetime.now(timezone.utc).date()
    since_date: str | None = None
    until_date: str | None = None

    if timeframe == "24h":
        since_date = (today - timedelta(days=1)).strftime("%Y-%m-%d")
    elif timeframe == "7d":
        since_date = (today - timedelta(days=7)).strftime("%Y-%m-%d")
    elif timeframe == "30d":
        since_date = (today - timedelta(days=30)).strftime("%Y-%m-%d")
    elif timeframe == "custom":
        if custom_start:
            since_date = str(custom_start).strip()
        if custom_end:
            until_date = str(custom_end).strip()

    # Every search is LIVE — stored history is never replayed automatically.
    from core.errors import SearchError
    from core.intent_classifier import classify_and_score
    from core.twitter_fetcher import build_query_string, fetch_for_query

    from core.errors import SearchCancelled

    def emit(evt: dict) -> None:
        if progress:
            try:
                progress(evt)
            except SearchCancelled:
                raise  # user asked to stop — unwind now
            except Exception:  # a UI glitch must never kill the pipeline
                logger.exception("progress callback failed")

    # 3. Build a structured query — from the LLM (natural language) or, in
    # keyword mode, straight from the raw keywords with NO LLM round-trip.
    if structured_query is None:
        emit({"stage": "extract"})
        structured_query = extract_structured_query(user_prompt)
        if structured_query is None:
            logger.warning("process_query: could not build a structured query.")
            raise SearchError(
                "extract",
                "The AI could not turn that prompt into a search plan. "
                "Try rephrasing it (e.g. 'people looking for a video editor').",
            )
        emit(
            {
                "stage": "plan",
                "query": build_query_string(structured_query),
                "n_nouns": len(getattr(structured_query, "target_nouns", []) or []),
            }
        )

    # Inject timeframe date bounds into StructuredQuery
    structured_query.since_date = since_date
    structured_query.until_date = until_date

    # 4. Fetch tweets from TwtAPI (auth/network failures raise SearchError).
    tweets = fetch_for_query(structured_query, max_tweets=max_tweets)
    # Monitor refresh: drop tweets already classified so the LLM only scores
    # genuinely NEW posts (the essential cost guard — docs/DEEP_RESEARCH_MONITOR_MODE.md).
    if skip_tweet_ids:
        tweets = [t for t in tweets if t.tweet_id not in skip_tweet_ids]
    if not tweets:
        logger.info("process_query: no tweets returned from TwtAPI.")
        return []
    emit({"stage": "fetch", "count": len(tweets)})

    # 5. Classify & score (returns non-spam, sorted by relevance desc).
    scored = classify_and_score(
        tweets,
        service_description,
        progress_cb=lambda done, total: emit(
            {"stage": "score", "done": done, "total": total}
        ),
        cancel_check=cancel_check,
    )

    # 6. Persist the scored results permanently (until the user deletes them).
    #    Monitor refreshes pass save=False: the initial search already wrote the
    #    history row, and overwriting it with only the increment would lose the
    #    previously found leads.
    if save:
        emit({"stage": "save"})
        save_results(
            user_prompt.strip(),
            scored,
            service_description=service_description.strip(),
            session_id=session_id,
        )

    # 7. Return the sorted results.
    return scored


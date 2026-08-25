# 🤖 BUILD_PROMPTS.md — ChirpSieve Phase-by-Phase Build Agent Prompts

> [!IMPORTANT]
> These prompts are **ready-to-use, verbatim instructions** for the AI coding agent that will implement each phase. Copy the entire prompt for the relevant phase — do not shorten it.
>
> **Usage rule:** Always verify the phase's prerequisite phases are ✅ Complete in `PROJECT_PLAN.md` before sending a prompt to the agent.

**Related files:**
- `AGENT.md` — Operational rules the agent must follow
- `PROJECT_PLAN.md` — Phase deliverables, schemas, and current status
- `ARCHITECTURE.md` — System design (final authority)

---

## Index

| Phase | Name | Prompt |
|---|---|---|
| 1 | Project Scaffold & Configuration | [↓ Jump](#-phase-1-prompt--project-scaffold--configuration) |
| 2 | Data Models | [↓ Jump](#-phase-2-prompt--data-models) |
| 3 | TwtAPI Twitter Fetcher | [↓ Jump](#-phase-3-prompt--twtapi-twitter-fetcher) |
| 4 | LLM Connector + Query Processor | [↓ Jump](#-phase-4-prompt--llm-connector--query-processor) |
| 5 | Intent Classifier & Scorer | [↓ Jump](#-phase-5-prompt--intent-classifier--scorer) |
| 6 | Cache Manager | [↓ Jump](#-phase-6-prompt--cache-manager) |
| 7 | Full Pipeline Wiring | [↓ Jump](#-phase-7-prompt--full-pipeline-wiring) |
| 8 | Streamlit UI Layer | [↓ Jump](#️-phase-8-prompt--streamlit-ui-layer) |
| 9 | Integration Testing & Polish | [↓ Jump](#-phase-9-prompt--integration-testing--polish) |

---

## 🔧 Phase 1 Prompt — Project Scaffold & Configuration

```
You are an expert Python software engineer implementing Phase 1 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full before any action:
1. AGENT.md — all rules (especially Rule 4: LLM provider-agnostic connector)
2. PROJECT_PLAN.md — Phase 1 deliverables list and exact file contents
3. ARCHITECTURE.md §5 — exact folder structure to create

TASK: Implement Phase 1 — Project Scaffold & Configuration

Create every file listed in PROJECT_PLAN.md Phase 1 deliverables.

Critical constraints:
- Entry point is app.py (NOT main.py)
- Primary data source is TwtAPI (NOT Tweepy — never add tweepy to requirements.txt)
- CACHE_TTL_MINUTES = 15 (MUST NOT be 30 or any other value)
- .env.example has exactly 4 keys: TWTAPI_KEY, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
- config/settings.py must load ALL values from os.getenv() — zero hardcoded secrets
- LLM_BASE_URL defaults to "https://api.openai.com/v1" (supports OpenRouter/Groq/Ollama)
- LLM_MODEL defaults to "gpt-4o-mini" but is overridable via env

After completing: Update PROJECT_PLAN.md Phase 1 status to "✅ Complete"
```

---

## 📐 Phase 2 Prompt — Data Models

```
You are an expert Python software engineer implementing Phase 2 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full:
1. AGENT.md — Rule 3 (layer structure), no streamlit in core/
2. PROJECT_PLAN.md — verify Phase 1 ✅, read Phase 2 exact model definitions
3. ARCHITECTURE.md §4.1 (StructuredQuery schema) and §4.2 (NormalizedTweet) and §4.3 (TweetAnalysis)

TASK: Create core/data_models.py with three Pydantic models: StructuredQuery, NormalizedTweet, TweetAnalysis.

Exact field names and types are in PROJECT_PLAN.md Phase 2.

Critical constraints:
- NormalizedTweet.created_at is datetime (NOT str)
- NormalizedTweet.content (NOT "text"), NormalizedTweet.tweet_url (NOT "url")
- NormalizedTweet.source is Literal["twtapi"]
- NormalizedTweet.reasoning (str) stores LLM reasoning — shown as 💡 AI Note in UI
- StructuredQuery has 5 fields matching the OpenAI function calling schema in ARCHITECTURE.md §4.1
- TweetAnalysis matches ARCHITECTURE.md §4.3 exactly
- Zero import streamlit anywhere in core/

Create tests/test_data_models.py — test all three models.
After completing: Update PROJECT_PLAN.md Phase 2 status to "✅ Complete"
```

---

## 🐦 Phase 3 Prompt — TwtAPI Twitter Fetcher

```
You are an expert Python software engineer implementing Phase 3 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full:
1. AGENT.md — Rule 5 (error handling, requests exceptions only, no streamlit)
2. PROJECT_PLAN.md — verify Phase 2 ✅, read Phase 3 function signatures
3. ARCHITECTURE.md §4.2 — TwtAPI endpoint, request format
4. core/data_models.py — NormalizedTweet fields you must populate

TASK: Create core/twitter_fetcher.py

Functions: build_query_string(sq: StructuredQuery), fetch_tweets_twtapi(), normalize_twtapi_response()
Exact signatures in PROJECT_PLAN.md Phase 3.

Critical constraints:
- build_query_string must use StructuredQuery fields: keywords + alternative_queries (OR-joined),
  hashtags (include), exclude_terms (-term exclusions), append -is:retweet lang:en
- Use settings.TWTAPI_KEY, settings.TWTAPI_BASE_URL, settings.TWTAPI_TIMEOUT — never hardcode
- Error handling: HTTPError 429=WARNING, 401=ERROR, ConnectionError=ERROR, Timeout=WARNING — all return []
- normalize_twtapi_response must fill ALL NormalizedTweet fields; source="twtapi"
- Zero import streamlit

Create tests/test_twitter_fetcher.py — mock requests.get, test all error paths.
After completing: Update PROJECT_PLAN.md Phase 3 status to "✅ Complete"
```

---

## 🤖 Phase 4 Prompt — LLM Connector + Query Processor

```
You are an expert Python software engineer implementing Phase 4 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full:
1. AGENT.md — Rule 4 (provider-agnostic LLM via get_llm_client()) and Rule 2 (no hardcoding)
2. PROJECT_PLAN.md — verify Phase 3 ✅, read Phase 4 function signatures and KEYWORD_EXTRACTION_PROMPT
3. ARCHITECTURE.md §3.3 (OpenCode Abstraction Layer) and §4.1 (StructuredQuery schema)
4. core/data_models.py — StructuredQuery you will return from extract_structured_query()

TASK: Update config/prompts.py + Create core/query_processor.py

Step 1: Set config/prompts.KEYWORD_EXTRACTION_PROMPT to exact string in PROJECT_PLAN.md Phase 4.
The prompt must instruct the LLM to return a JSON object with all 5 StructuredQuery fields.

Step 2: Create core/query_processor.py with:
1. get_llm_client() — uses LLM_API_KEY + LLM_BASE_URL from settings (supports any provider)
2. extract_structured_query(user_prompt) → StructuredQuery | None
   - Validates: empty or >500 chars → return None with warning
   - Uses settings.LLM_MODEL (never hardcode "gpt-4o-mini")
   - Parses JSON → StructuredQuery; on parse error → return None
3. process_query(user_prompt, service_description) → list[NormalizedTweet]
   - Skeleton: cache check + extract_structured_query for now; leave fetch/classify as TODO

Critical constraints:
- get_llm_client() uses openai.OpenAI(api_key=..., base_url=...) pattern from AGENT.md Rule 4
- Never reference "openai.com" or "gpt-4o-mini" as strings in code
- Zero import streamlit

Create tests/test_query_processor.py — mock openai.OpenAI, test all error paths.
After completing: Update PROJECT_PLAN.md Phase 4 status to "✅ Complete"
```

---

## 🧠 Phase 5 Prompt — Intent Classifier & Scorer

```
You are an expert Python software engineer implementing Phase 5 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full:
1. AGENT.md — Rule 4 (get_llm_client()), Rule 3 (no streamlit in core/)
2. PROJECT_PLAN.md — verify Phase 4 ✅, read Phase 5 deliverables in full including INTENT_CLASSIFICATION_PROMPT
3. ARCHITECTURE.md §4.3 — two-step filter diagram, NEGATIVE_SIGNALS, BOT_SIGNALS, scoring formula, TweetAnalysis
4. core/data_models.py — NormalizedTweet and TweetAnalysis fields you will set

TASK: Update config/prompts.py + Create core/intent_classifier.py

Step 1: Set config/prompts.INTENT_CLASSIFICATION_PROMPT to exact template in PROJECT_PLAN.md Phase 5.
The prompt uses {service_description}, {tweet_content}, {author_handle}, {follower_count} template vars.

Step 2: Create core/intent_classifier.py with:
- NEGATIVE_SIGNALS list (exact values from ARCHITECTURE.md §4.3)
- BOT_SIGNALS list (with documented heuristics as comments)
- pre_filter(tweet) → bool — heuristic, zero LLM call
- classify_tweet(tweet, service_description) → TweetAnalysis
  * Format prompt with tweet data before calling LLM
  * Use OpenAI Structured Output: response_format=TweetAnalysis
  * On error → TweetAnalysis(intent='irrelevant', confidence=0, relevance_score=0, reasoning="")
- compute_final_score(tweet, ai_score) → int — exact formula from ARCHITECTURE.md §4.3
- classify_and_score(tweets, service_description) → list[NormalizedTweet]
  * Sets tweet.is_spam, tweet.intent_label, tweet.reasoning, tweet.relevance_score in place
  * Returns non-spam tweets sorted by relevance_score desc

Critical: copy tweet.reasoning from TweetAnalysis.reasoning (shown as 💡 AI Note in UI).
Zero import streamlit.

Create tests/test_intent_classifier.py — mock LLM, test pre_filter and scoring formula.
After completing: Update PROJECT_PLAN.md Phase 5 status to "✅ Complete"
```

---

## 💾 Phase 6 Prompt — Cache Manager

```
You are an expert Python software engineer implementing Phase 6 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full:
1. AGENT.md — all rules; no streamlit in core/, CACHE_TTL_MINUTES must stay 15
2. PROJECT_PLAN.md — verify Phase 5 ✅, read Phase 6 SQL schema and function signatures
3. ARCHITECTURE.md §4.4 — dual-tier strategy, SearchCache design, 15-min TTL
4. config/settings.py — use CACHE_TTL_MINUTES and DB_PATH constants

TASK: Create core/cache_manager.py

Create BOTH SQL tables from PROJECT_PLAN.md Phase 6: search_cache and saved_leads.
Implement all 6 functions: initialize_db, get_cache_key, get_cached_results, save_results, save_lead, get_saved_leads.

Critical constraints:
- Use settings.CACHE_TTL_MINUTES (=15) — do not use any other TTL value
- SHA-256 (not MD5) for get_cache_key
- NormalizedTweet.model_dump_json() to serialize, NormalizedTweet.model_validate_json() to deserialize
- initialize_db() must be idempotent (CREATE TABLE IF NOT EXISTS)

Create tests/test_cache_manager.py using :memory: SQLite only — never real file paths.
After completing: Update PROJECT_PLAN.md Phase 6 status to "✅ Complete"
```

---

## 🔄 Phase 7 Prompt — Full Pipeline Wiring

```
You are an expert Python software engineer implementing Phase 7 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full:
1. AGENT.md — all rules; TWTAPI_KEY from settings, no hardcoding
2. PROJECT_PLAN.md — verify Phase 6 ✅, read Phase 7 function signatures
3. ARCHITECTURE.md §4.2 — TwtAPI endpoint + normalization
4. core/twitter_fetcher.py — normalize_twtapi_response() output format
5. core/query_processor.py — process_query() TODOs to complete

TASK: Add fetch_for_query() to core/twitter_fetcher.py + complete process_query()

Add to core/twitter_fetcher.py:
- fetch_for_query(sq: StructuredQuery) — builds query string, fetches via TwtAPI,
  normalizes, logs "Source: TwtAPI". Returns [] if the fetch fails.

Complete process_query() in core/query_processor.py:
All 6 pipeline steps (cache check, extract query, fetch, classify, save, return).

Create/update tests:
- test_twitter_fetcher.py: fetch_for_query mock tests
- test_query_processor.py: full-pipeline test + cache hit test (assert zero external calls)

After completing: Update PROJECT_PLAN.md Phase 7 status to "✅ Complete"
```

---

## 🖥️ Phase 8 Prompt — Streamlit UI Layer

```
You are an expert Python/Streamlit developer implementing Phase 8 of ChirpSieve.

MANDATORY FIRST STEP — read these files in full:
1. AGENT.md — Rule 3 (ui/ must NOT call external APIs or import requests/openai)
2. PROJECT_PLAN.md — verify Phase 7 ✅, read Phase 8 deliverables and exact UI spec
3. ARCHITECTURE.md §4.5 — full UI wireframe with filter panel, tweet card layout, sidebar items
4. core/data_models.py — every NormalizedTweet field you will render
5. core/query_processor.py — process_query(user_prompt, service_description) is the only core call
6. config/settings.py — RELEVANCE_SCORE_HIGH (70) and RELEVANCE_SCORE_MEDIUM (40) for badge colors

TASK: Create ui/styles.py, ui/components.py, ui/sidebar.py + complete app.py

ui/components.py — render_tweet_card() must show:
- Colored score badge (green/yellow/red from thresholds)
- Author: author_name (@author_handle · N followers)
- tweet.content
- Relative timestamp + ❤️ likes + 🔄 retweets
- 💡 AI Note: tweet.reasoning (from TweetAnalysis — this is required, not optional)
- 🔗 Open on X ↗ button linking to tweet_url

render_results_feed() filter row must have 3 controls (from ARCHITECTURE.md §4.5 wireframe):
- Min Score slider [0–100, default 40]
- Sort selectbox [Relevance ▼ | Recency]
- Tweets to Fetch number input [default 50]
- Export buttons (CSV): 'Download Filtered Leads' and 'Download All Raw Tweets'

app.py must have TWO text inputs:
1. Search prompt (user_prompt)
2. "What service do you sell?" (service_description) — passed to process_query()

ui/sidebar.py Settings section must show all 4 env var fields: TWTAPI_KEY, LLM_API_KEY,
LLM_BASE_URL, LLM_MODEL — allowing provider switching from the UI.

After completing: Update PROJECT_PLAN.md Phase 8 status to "✅ Complete"
```

---

## 🏁 Phase 9 Prompt — Integration Testing & Polish

```
You are an expert Python software engineer performing Phase 9 (final) of ChirpSieve.

MANDATORY FIRST STEP — read ALL of these files before any action:
1. AGENT.md — "Definition of Done" checklist — every item must pass
2. PROJECT_PLAN.md — verify ALL Phases 1-8 are ✅ Complete before proceeding
3. Every file in core/ and ui/ — complete code review pass

TASK: Implement Phase 9 — Integration Testing & Production Polish

1. Security + Layer Audit — run all grep checks from PROJECT_PLAN.md Phase 9

2. Create tests/test_integration.py — all 6 test scenarios in PROJECT_PLAN.md Phase 9 (all external APIs mocked)

3. Create docs/SETUP_GUIDE.md and README.md as specified in PROJECT_PLAN.md Phase 9.
   README must include LLM provider switching guide (how to use Groq/Ollama via .env).

4. Final checklist — verify all 6 items in PROJECT_PLAN.md Phase 9 before marking complete.

5. After all checks pass: Update PROJECT_PLAN.md Phase 9 status to "✅ Complete" and update "Last Updated" date.
```

---

*These prompts are aligned to `ARCHITECTURE.md` and `PROJECT_PLAN.md`. Any change to a phase's deliverables in `PROJECT_PLAN.md` must also be reflected in the corresponding prompt here.*

# 📋 PROJECT_PLAN.md — ChirpSieve: Twitter/X Social Listening Tool

> [!NOTE]
> This is the **single source of truth** for project goals, build phases, and progress tracking. Every coding agent MUST read this document in full before making any changes. See `AGENT.md` for operational rules and `ARCHITECTURE.md` for full system design (the final authority).

---

## 🎯 Project Goal

Build a **web-based social listening dashboard** that enables freelancers and AI service sellers to discover Twitter/X posts where potential clients are actively asking for help. The tool:

1. Accepts a **natural-language prompt** or **keyword list** from the user
2. Uses a **provider-agnostic LLM connector** (default: GPT-4o-mini, switchable to OpenRouter/Groq/Ollama via `.env`) to extract a **structured query** from the prompt
3. **Fetches recent tweets** matching those keywords via **TwtAPI**
4. **Filters and scores** each tweet using a two-step pipeline: heuristic pre-filter (free) → LLM deep analysis per tweet (0–100 score)
5. **Displays results** in a Streamlit dashboard with author info, content, score badge, AI reasoning note, engagement metrics, timestamp, and a direct link to the tweet

### 1.2 Target Users
Businesses or freelancers who sell AI services (UGC videos, custom AI workflows, automation) and are looking for potential clients on Twitter/X.

---

## 🏗️ Architecture Overview

The system uses a **3-layer architecture** (`config/` → `core/` → `ui/`). Refer to `ARCHITECTURE.md` for full system diagram and data-flow sequence diagram.

```
[User Input] → [ui/ Layer] → [core/ Layer] → [External APIs]
                 Streamlit      query_processor    TwtAPI
                 Components     twitter_fetcher    LLM (any provider)
                 Sidebar        intent_classifier
                                cache_manager
                                data_models
```

### Layer Responsibilities

| Layer | Directory | Key Modules |
|---|---|---|
| Config | `config/` | `settings.py`, `prompts.py`, `default_queries.json` |
| Core (Backend) | `core/` | `data_models.py`, `query_processor.py`, `twitter_fetcher.py`, `intent_classifier.py`, `cache_manager.py` |
| UI (Frontend) | `ui/` | `components.py`, `sidebar.py`, `styles.py` |
| Entry Point | `app.py` | Streamlit app entry, page routing, startup init |

---

## 🛠️ Technology Stack

| Component | Technology | Notes |
|---|---|---|
| **Frontend / UI** | Streamlit | Python-based web UI, dark theme via `.streamlit/config.toml` |
| **LLM Connector** | OpenCode Abstraction Layer | Provider-agnostic: OpenAI, OpenRouter, Groq, Ollama — switch by changing `.env` only |
| **AI / NLP (Default)** | OpenAI `gpt-4o-mini` | Keyword extraction + per-tweet intent analysis & scoring |
| **Twitter Data** | TwtAPI REST API (`requests`) | Free tier: 300 calls/month. No Twitter developer account required |
| **Caching** | SQLite | Short-term cache (15 min TTL) + lifetime `saved_leads` table |
| **Config & Secrets** | `python-dotenv` + `.env` | `TWTAPI_KEY`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` |
| **Data Models** | Pydantic | `NormalizedTweet`, `StructuredQuery`, `TweetAnalysis` |
| **Dependency Mgmt** | `pip` + `requirements.txt` | Pinned versions |
| **Language** | Python 3.11+ | Type hints required throughout |
| **Deployment** | Streamlit Community Cloud | Free, deploy from GitHub — see Section 8 |

> [!IMPORTANT]
> The project uses **TwtAPI** (not the Official Twitter API / Tweepy). This is an explicit cost decision — see `ARCHITECTURE.md §3.4`. **Never add `tweepy` as a dependency.**
> The LLM connector is **provider-agnostic** — see `ARCHITECTURE.md §3.3`. **Never hardcode `"gpt-4o-mini"` or `"https://api.openai.com/v1"` in code.** Use `settings.LLM_MODEL` and `settings.LLM_BASE_URL`.

---

## 💰 API Cost Reference (from `ARCHITECTURE.md §6`)

### Per Search
| Step | API Calls | Estimated Cost |
|---|---|---|
| NL → StructuredQuery (LLM) | 1 call | ~$0.0003 |
| Twitter Search (TwtAPI) | 1–3 calls | $0 (free tier) or ~$0.0003 (paid) |
| Intent Classification (LLM) | 30–50 calls (1 per tweet) | ~$0.005 – $0.008 |
| **Total per search** | | **~$0.006 – $0.01** |

### Monthly Estimates
| Usage | Searches/Day | LLM Cost | TwtAPI | Total |
|---|---|---|---|---|
| **Light** (5/day) | 5 | ~$1.50 | $0 (free) | **~$1.50/mo** |
| **Medium** (20/day) | 20 | ~$6 | $15 (Basic) | **~$21/mo** |
| **Heavy** (50+/day) | 50 | ~$15 | $40 (Plus) | **~$55/mo** |

> [!TIP]
> GPT-4o-mini keeps costs low. GPT-4o would cost 10–15× more. Users can also switch to Groq (faster, cheaper) or local Ollama (free) by changing `LLM_BASE_URL` and `LLM_API_KEY` in `.env`.

---

## 🔒 Data Privacy Rules (from `ARCHITECTURE.md §7.2`)

All code MUST comply with these constraints:
- **Only public tweets** are ever collected — no DMs or private accounts
- **`CACHE_TTL_MINUTES = 15`** — cached data auto-purges; this value must not be increased
- **`saved_leads`** table stores only user-explicitly-saved leads, not all fetched tweets
- Users provide their own API keys via `.env` or the Settings page

---

## 🚀 Deployment (from `ARCHITECTURE.md §8`)

### Deployment Options
| Option | Cost | Advantages | Disadvantages |
|---|---|---|---|
| **Streamlit Community Cloud** | ✅ Free | Easiest, deploy from GitHub | 1GB RAM, sleep mode |
| **Railway.app** | $5/month | Always on, more RAM | Small cost |
| **Render.com** | Free → $7/month | Docker support | Slow on free tier |
| **DigitalOcean** | $4–6/month | Full control | Complex setup |

### Recommended: Streamlit Community Cloud (Free)
```
Step 1: Create GitHub repo and push code
Step 2: Log in to share.streamlit.io
Step 3: Select repo → Deploy
Step 4: Add API keys under Secrets (same keys as .env)
Step 5: ✅ Live! Share the link
```

> [!NOTE]
> App "sleeps" after inactivity. First visit may take 20–30 seconds to wake up — normal for free hosting.

---

## 🔮 Future Enhancements (from `ARCHITECTURE.md §9`)

Not in v1.0 but can be added later:

| Feature | Description | Difficulty |
|---|---|---|
| **Email/Slack Alerts** | Auto-notify when new matching tweets appear | Medium |
| **Scheduled Monitoring** | Run automatic searches every hour | Medium |
| **Multi-platform** | Monitor LinkedIn and Reddit as well | Hard |
| **Saved Lead Lists** | Save and bookmark favorite posts (UI) | Easy |
| **Chrome Extension** | AI suggestions while browsing X.com | Hard |

---

## 🗂️ Development Phases

### Phase 1 — Project Scaffold & Configuration
**Goal:** Establish the project skeleton, all config files, and the dependency baseline.

**Deliverables:**
- [x] `app.py` — Streamlit skeleton: `load_dotenv()` + `initialize_db()` + `st.set_page_config()` + placeholder heading
- [x] `config/__init__.py`
- [x] `config/settings.py` — all constants loaded from env (see values below)
- [x] `config/prompts.py` — two placeholders: `KEYWORD_EXTRACTION_PROMPT = ""` and `INTENT_CLASSIFICATION_PROMPT = ""`
- [x] `config/default_queries.json` — empty JSON array `[]`
- [x] `core/__init__.py`
- [x] `ui/__init__.py`
- [x] `tests/__init__.py`
- [x] `.streamlit/config.toml` — dark theme
- [x] `requirements.txt` — pinned dependencies
- [x] `.env.example` — all 5 required keys
- [x] `.gitignore`

**`config/settings.py` must define (all loaded from env, never hardcoded):**
```python
import os
from dotenv import load_dotenv
load_dotenv()

# LLM — provider-agnostic (ARCHITECTURE.md §3.3)
LLM_API_KEY  = os.getenv("LLM_API_KEY")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL    = os.getenv("LLM_MODEL", "gpt-4o-mini")

# TwtAPI
TWTAPI_KEY      = os.getenv("TWTAPI_KEY")
TWTAPI_BASE_URL = "https://api.twtapi.com/twitter/search"
TWTAPI_TIMEOUT  = 10  # seconds

# App settings
MAX_TWEETS_PER_SEARCH  = 50
CACHE_TTL_MINUTES      = 15    # MUST stay 15 — data privacy rule
RELEVANCE_SCORE_HIGH   = 70    # green badge
RELEVANCE_SCORE_MEDIUM = 40    # yellow badge
LOG_LEVEL              = "INFO"
DB_PATH                = "data/pond.db"
```

**`.env.example` must contain exactly:**
```
TWTAPI_KEY=your_twtapi_key_here
LLM_API_KEY=your_openai_or_other_api_key_here
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

**`requirements.txt` must include (pinned):**
```
streamlit
openai
requests
python-dotenv
pydantic
pytest
```

**`.streamlit/config.toml`:**
```toml
[theme]
base = "dark"
primaryColor = "#e94560"
backgroundColor = "#0f0f1a"
secondaryBackgroundColor = "#1a1a2e"
textColor = "#ffffff"

[server]
runOnSave = true
```

**`.gitignore` must include:** `.env`, `__pycache__`, `.venv`, `*.db`, `.DS_Store`, `*.pyc`, `data/`

---

### Phase 2 — Core: Data Models
**Goal:** Define all shared Pydantic models used across `core/` and `ui/`.

**Deliverables:**
- [x] `core/data_models.py`

**Three models required (from `ARCHITECTURE.md §4.1` and `§4.2`):**

```python
from pydantic import BaseModel
from datetime import datetime
from typing import Literal

# Model 1: Structured query produced by LLM from user's NL prompt
class StructuredQuery(BaseModel):
    keywords: str                        # Primary Twitter search string
    alternative_queries: list[str]       # 2-3 alternative phrasings
    hashtags: list[str]                  # Relevant hashtags to include
    exclude_terms: list[str]             # Terms to add as -term exclusions
    intent_description: str             # What kind of posts we're looking for

# Model 2: Normalized tweet from TwtAPI
class NormalizedTweet(BaseModel):
    tweet_id: str
    author_name: str           # Display name (e.g. "John Doe")
    author_handle: str         # @handle without @ (e.g. "john_doe")
    author_followers: int      # Follower count — used in authority scoring
    content: str               # Full tweet text
    created_at: datetime       # datetime object (NOT str)
    likes: int                 # Like count — used in engagement scoring
    retweets: int              # Retweet count — used in engagement scoring
    tweet_url: str             # Direct URL (e.g. "https://twitter.com/i/web/status/123")
    source: Literal["twtapi"]
    relevance_score: int = 0
    intent_label: str = ""    # "seeking_help"|"self_promotion"|"general_discussion"|"irrelevant"
    reasoning: str = ""       # LLM reasoning — shown as 💡 AI Note in UI
    is_spam: bool = False

# Model 3: LLM analysis result per tweet
class TweetAnalysis(BaseModel):
    intent: Literal["seeking_help", "self_promotion", "general_discussion", "irrelevant"]
    confidence: float          # 0.0 – 1.0
    relevance_score: int       # 0 – 100 (AI component only, before composite)
    reasoning: str             # 1-2 sentence explanation — shown as 💡 AI Note in UI
```

- [x] Unit test: `tests/test_data_models.py` — test instantiation and field validation for all three models

---

### Phase 3 — Core: TwtAPI Twitter Fetcher
**Goal:** Build the primary Twitter data-fetching module using TwtAPI REST API.

**Deliverables:**
- [x] `core/twitter_fetcher.py`

**Functions:**
```python
def build_query_string(sq: StructuredQuery) -> str:
    """Build a Twitter search query string from a StructuredQuery.
    Combines keywords + alternative_queries with OR, appends hashtags,
    adds -term exclusions from exclude_terms, appends -is:retweet lang:en."""

def fetch_tweets_twtapi(query: str, max_results: int = 50) -> list[dict]:
    """Fetch raw tweets from TwtAPI. Uses TWTAPI_KEY and TWTAPI_BASE_URL from settings.
    Returns [] on any error — never raises. sort=recency."""

def normalize_twtapi_response(raw: list[dict]) -> list[NormalizedTweet]:
    """Convert TwtAPI raw dicts to NormalizedTweet. source='twtapi'.
    Must populate ALL fields including likes, retweets, author_followers."""
```

**Error handling** (from `AGENT.md Rule 5`):
- 429 → `logger.warning` + return `[]`
- 401 → `logger.error` + return `[]`
- `ConnectionError` → `logger.error` + return `[]`
- `Timeout` → `logger.warning` + return `[]`
- `Exception` → `logger.exception` + return `[]`
- **Zero `import streamlit` in this file**

- [x] Unit test: `tests/test_twitter_fetcher.py` — mock `requests.get`, test all error paths and normalization

---

### Phase 4 — Core: LLM Connector + Keyword Extraction
**Goal:** Build the provider-agnostic LLM client and the keyword extraction that produces a `StructuredQuery`.

**Deliverables:**
- [x] Update `config/prompts.py` with the final `KEYWORD_EXTRACTION_PROMPT`
- [x] `core/query_processor.py` — `get_llm_client()` and `extract_structured_query()`

**`config/prompts.py` — `KEYWORD_EXTRACTION_PROMPT`:**
```python
KEYWORD_EXTRACTION_PROMPT = """
You are a Twitter search keyword expert. Given a user's description of the type
of Twitter post they want to find, extract structured search parameters.

Return ONLY a valid JSON object with exactly these fields:
{
  "keywords": "<primary Twitter search phrase>",
  "alternative_queries": ["<alt 1>", "<alt 2>", "<alt 3>"],
  "hashtags": ["#tag1", "#tag2"],
  "exclude_terms": ["term1", "term2"],
  "intent_description": "<one sentence describing what kind of poster we're looking for>"
}

No explanation, no markdown, no extra text. JSON only.
"""
```

**`core/query_processor.py` functions:**
```python
def get_llm_client() -> openai.OpenAI:
    """Returns provider-agnostic LLM client using LLM_API_KEY and LLM_BASE_URL from settings.
    Supports OpenAI, OpenRouter, Groq, and any OpenAI-compatible server (Ollama)."""

def extract_structured_query(user_prompt: str) -> StructuredQuery | None:
    """Call LLM to extract a StructuredQuery from the user's natural language prompt.
    Uses config.prompts.KEYWORD_EXTRACTION_PROMPT and config.settings.LLM_MODEL.
    Returns None on error or empty/invalid prompt (>500 chars or empty)."""

def process_query(user_prompt: str, service_description: str) -> list[NormalizedTweet]:
    """Full pipeline: prompt → StructuredQuery → fetch → classify → sort.
    service_description is passed to the intent classifier prompt.
    This is the ONLY function the ui/ layer should call."""
```

**Error handling:** `AuthenticationError`, `RateLimitError`, `APIConnectionError`, `JSONDecodeError` → log + return `None`/`[]`

- [x] Unit test: `tests/test_query_processor.py` — mock `openai.OpenAI`, test error paths and validation

---

### Phase 5 — Core: Intent Classifier & Relevance Scorer
**Goal:** Implement the two-step filtering pipeline (heuristic + LLM deep analysis with composite scoring).

**Deliverables:**
- [x] Update `config/prompts.py` with the final `INTENT_CLASSIFICATION_PROMPT`
- [x] `core/intent_classifier.py`

**`config/prompts.py` — `INTENT_CLASSIFICATION_PROMPT` (exact template from `ARCHITECTURE.md §4.3`):**
```python
INTENT_CLASSIFICATION_PROMPT = """
You are an expert at analyzing tweets to identify people who are
actively seeking help or looking to hire someone for a specific task.

Analyze the following tweet and determine:

1. **intent**: Classify as one of:
   - "seeking_help" — The person is actively looking for someone to
     do a task, build something, or provide a service
   - "self_promotion" — The person is promoting their own service
   - "general_discussion" — Just talking about the topic, not seeking help
   - "irrelevant" — Not related to the search topic at all

2. **confidence**: How confident are you? (0.0 to 1.0)

3. **relevance_score**: How relevant is this tweet to someone who sells
   {service_description}? (0 to 100)

4. **reasoning**: Brief explanation in 1-2 sentences

Tweet: "{tweet_content}"
Author: @{author_handle} ({follower_count} followers)
Service we're looking for: {service_description}
"""
```

**`core/intent_classifier.py` functions:**

```python
# Step 1 — Heuristic pre-filter (no LLM call, saves API costs)
NEGATIVE_SIGNALS = [
    "I offer", "DM me", "check my", "buy now",
    "subscribe", "promo code", "link in bio",
    "🔥 sale", "limited time", "discount"
]

BOT_SIGNALS = [
    # Repetitive posting of similar tweets
    # Account age under 30 days (if available)
    # Abnormal follower/following ratio
]

def pre_filter(tweet: NormalizedTweet) -> bool:
    """Returns False if tweet should be discarded before LLM analysis.
    Checks NEGATIVE_SIGNALS, BOT_SIGNALS, and minimum content length (< 30 chars)."""

# Step 2 — LLM deep analysis (uses get_llm_client(), structured output)
def classify_tweet(
    tweet: NormalizedTweet,
    service_description: str
) -> TweetAnalysis:
    """Call LLM with INTENT_CLASSIFICATION_PROMPT (formatted with tweet data).
    Uses OpenAI Structured Output (response_format=TweetAnalysis).
    Returns TweetAnalysis(intent='irrelevant', score=0) on any LLM error."""

# Composite scoring formula (ARCHITECTURE.md §4.3)
def compute_final_score(tweet: NormalizedTweet, ai_score: int) -> int:
    """
    Final Score = (ai_score × 0.6)
                + (normalize(likes + retweets×2) × 0.2)   # engagement
                + (normalize(author_followers) × 0.2)      # authority
                - (50 if tweet.is_spam else 0)
    Clamped to [0, 100]. Returns int.
    """

def classify_and_score(
    tweets: list[NormalizedTweet],
    service_description: str
) -> list[NormalizedTweet]:
    """Full two-step pipeline:
    1. pre_filter() — heuristic, no LLM
    2. classify_tweet() — LLM per tweet
    3. compute_final_score() — composite formula
    4. Set tweet.is_spam, tweet.intent_label, tweet.reasoning, tweet.relevance_score
    5. Return non-spam tweets sorted by relevance_score descending."""
```

- [x] Unit tests: `tests/test_intent_classifier.py` — mock LLM, test pre-filter, scoring formula, sort order

---

### Phase 6 — Core: Cache Manager
**Goal:** SQLite dual-tier cache (15-min short-term + lifetime `saved_leads`).

**Deliverables:**
- [x] `core/cache_manager.py`

**SQL Schema (both tables required, from `ARCHITECTURE.md §4.4`):**
```sql
CREATE TABLE IF NOT EXISTS search_cache (
    query_hash  TEXT PRIMARY KEY,
    query_text  TEXT NOT NULL,
    results     TEXT NOT NULL,  -- JSON: list[NormalizedTweet]
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL   -- CACHE_TTL_MINUTES from settings
);

CREATE TABLE IF NOT EXISTS saved_leads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tweet_id    TEXT UNIQUE NOT NULL,
    query       TEXT NOT NULL,
    tweet_json  TEXT NOT NULL,  -- JSON: NormalizedTweet
    saved_at    TEXT NOT NULL
);
```

**Functions:**
```python
def initialize_db() -> None:
    """Create both tables if not exist. Idempotent. Called on every app startup."""

def get_cache_key(query: str) -> str:
    """Return SHA-256 hash of query string."""

def get_cached_results(query: str) -> list[NormalizedTweet] | None:
    """Return cached results if within CACHE_TTL_MINUTES. None on miss or expired."""

def save_results(query: str, results: list[NormalizedTweet]) -> None:
    """Save search results to short-term cache with expires_at = now + CACHE_TTL_MINUTES."""

def save_lead(tweet: NormalizedTweet, query: str) -> None:
    """Permanently save a lead to saved_leads table."""

def get_saved_leads() -> list[NormalizedTweet]:
    """Return all permanently saved leads."""
```

- [x] Unit tests using `:memory:` SQLite — never real files. Test hit/miss/TTL/lead save/retrieve.

---

### Phase 7 — Core: Full Pipeline Wiring
**Goal:** Complete `process_query()` end-to-end (TwtAPI only, no fallback).

**Deliverables:**
- [x] Add to `core/twitter_fetcher.py`:

```python
def fetch_for_query(sq: StructuredQuery) -> list[NormalizedTweet]:
    """Build the query string, fetch via TwtAPI, and normalize.
    Logs 'Source: TwtAPI'. Returns [] if the fetch fails."""
```

- [x] Complete `core/query_processor.py — process_query()`:
```python
def process_query(user_prompt: str, service_description: str) -> list[NormalizedTweet]:
    # 1. Check cache (get_cached_results)
    # 2. extract_structured_query(user_prompt) → StructuredQuery | None
    # 3. fetch_for_query(sq) → list[NormalizedTweet]
    # 4. classify_and_score(tweets, service_description) → list[NormalizedTweet]
    # 5. save_results(user_prompt, scored_tweets)
    # 6. Return sorted results
```

- [x] Unit tests: mock TwtAPI. Verify cache hit skips all API calls.

---

### Phase 8 — UI Layer: Streamlit Interface
**Goal:** Build the complete Streamlit dashboard matching `ARCHITECTURE.md §4.5` wireframe.

**Deliverables:**
- [ ] `ui/styles.py`
- [ ] `ui/components.py`
- [ ] `ui/sidebar.py`
- [ ] `app.py` (full implementation)

**`ui/styles.py`:**
```python
def inject_css() -> None:
    """Inject custom CSS via st.markdown(unsafe_allow_html=True).
    Styles: dark card with box-shadow + border-radius + hover effect.
    Score badges: green (#4CAF50) ≥70, yellow (#FFC107) ≥40, red (#e94560) <40."""
```

**`ui/components.py`:**
```python
def render_tweet_card(tweet: NormalizedTweet) -> None:
    """Render one tweet card with:
    🟢/🟡/🔴 Score badge  |  👤 author_name (@author_handle · N followers)
    📝 content
    🕐 relative timestamp  |  ❤️ likes  |  🔄 retweets
    💡 AI Note: tweet.reasoning          ← from TweetAnalysis.reasoning
    🔗 Open on X ↗ (link button to tweet_url)"""

def render_results_feed(tweets: list[NormalizedTweet]) -> None:
    """Show:
    - Result count header: 'Found N relevant posts'
    - Filter row (ARCHITECTURE.md §4.5):
        Min Score slider [0–100, default 40]
        Sort selectbox [Relevance ▼ | Recency]
        Tweets to Fetch input [default 50]
        Export buttons (CSV): Download Filtered Leads, Download All Raw Tweets
    - Apply filters, then render each tweet with render_tweet_card()"""
```

**`ui/sidebar.py`:**
```python
def render_sidebar() -> None:
    """⚙️ Settings:
       - Password inputs: TWTAPI_KEY, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
       - Save button → dotenv.set_key() per field
       - st.warning('Restart the app to apply new keys.')
    📋 Saved Queries:
       - Load config/default_queries.json
       - Click to pre-fill search bar
    📊 Usage Stats:
       - Session search count
       - Last source used: TwtAPI"""
```

**`app.py` (full):**
```python
load_dotenv()
initialize_db()
st.set_page_config(page_title="ChirpSieve", page_icon="🎯", layout="wide")
inject_css()
render_sidebar()  # in st.sidebar block

# Main area
user_prompt = st.text_input("Search", placeholder="e.g. I need someone to build an AI chatbot")
service_description = st.text_input("What service do you sell?",
                                     placeholder="e.g. custom AI workflows and automation")
if st.button("🔍 Find Leads"):
    with st.spinner("Searching Twitter/X..."):
        results = process_query(user_prompt, service_description)
    if results:
        render_results_feed(results)
    else:
        st.info("No relevant tweets found. Try a different prompt.")
# Use st.session_state to preserve results across reruns
```

> [!NOTE]
> `service_description` is a user-facing input because the `INTENT_CLASSIFICATION_PROMPT` in `ARCHITECTURE.md §4.3` uses `{service_description}` as a template variable. The LLM scores each tweet relative to what the user sells.

---

### Phase 9 — Integration Testing & Production Polish
**Goal:** End-to-end validation, security audit, documentation, and production readiness.

**Deliverables:**
- [x] `tests/test_integration.py` (all external APIs mocked)
- [x] `docs/SETUP_GUIDE.md`
- [x] `README.md`

**Integration tests:**
```python
# All mocked — no real API calls
- process_query("I need an AI chatbot built", "AI automation") → list[NormalizedTweet], sorted by score desc
- TwtAPI empty → process_query returns [] (no exception raised)
- LLM extract_structured_query fails → process_query returns [] gracefully
- LLM classify_tweet fails → tweet gets score=0, intent='irrelevant', excluded from results
- Cache hit: 2nd identical query within TTL → zero API calls (assert_not_called on all external mocks)
```

**Security audit checklist:**
- [x] `grep -r "LLM_API_KEY\s*=" . --include="*.py"` → only `.env.example` (source: `config/settings.py` reads via `os.getenv`, no literal assignment)
- [x] `grep -r "import streamlit" core/` → zero results
- [x] `grep -r "requests.get\|openai.OpenAI" ui/` → zero results
- [x] `.gitignore` includes `.env` and `data/`
- [x] `.env.example` has all 4 required keys

**`README.md` required sections:**
- Project description and what it does
- Prerequisites: Python 3.11+, TwtAPI account, LLM API account (OpenAI/OpenRouter/Groq/Ollama)
- Setup: `clone → python -m venv .venv → pip install -r requirements.txt → cp .env.example .env → fill keys → streamlit run app.py`
- Where to get each API key (link to TwtAPI, OpenAI, Groq, OpenRouter)
- LLM provider switching guide (how to use Groq or Ollama instead of OpenAI)
- Example search prompts + screenshots
- Link to `ARCHITECTURE.md`

**`docs/SETUP_GUIDE.md`:**
- Same content as README setup section, expanded for non-technical clients

**Final validation checklist:**
- [ ] `streamlit run app.py` launches without errors (with valid `.env`)
- [ ] Changing `LLM_BASE_URL` + `LLM_MODEL` in `.env` switches providers without code changes
- [ ] Filter slider hides tweets below selected score
- [ ] No results → `st.info()` message, no crash or exception
- [ ] 💡 AI Note is visible on each card, showing `tweet.reasoning`
- [ ] Settings page saves keys + shows restart warning
- [ ] `pytest tests/ -v` — all tests pass

---

## 📊 Current Status

> **Last Updated:** 2026-08-25

| Phase | Name | Status | Notes |
|---|---|---|---|
| 0 | Foundation Docs | ✅ Complete | All 3 docs aligned to ARCHITECTURE.md |
| 1 | Project Scaffold | ✅ Complete | All config/scaffold files created; deps install & imports verified |
| 2 | Data Models | ✅ Complete | 3 Pydantic models + 16 passing unit tests |
| 3 | TwtAPI Fetcher | ✅ Complete | build_query_string + fetch + normalize; 17 tests (all error paths mocked) |
| 4 | LLM Connector + Query Processor | ✅ Complete | Provider-agnostic client + extract_structured_query + process_query skeleton; 13 tests |
| 5 | Intent Classifier & Scorer | ✅ Complete | pre_filter + classify_tweet + composite scoring + classify_and_score; 15 tests |
| 6 | Cache Manager | ✅ Complete | SQLite dual-tier cache (15-min search_cache + lifetime saved_leads); SHA-256 keys; 11 tests (:memory: only) |
| 7 | Full Pipeline Wiring | ✅ Complete | fetch_for_query (TwtAPI-only) + process_query fully wired; cache-hit test asserts zero external calls |
| 8 | UI Layer | ✅ Complete | styles/components/sidebar + app.py wired to process_query; CSV export, score badges, 💡 AI Note, filters; 5 UI tests |
| 9 | Integration & Polish | ✅ Complete | 6 integration tests (all external APIs mocked) + security/layer audit clean; README.md + docs/SETUP_GUIDE.md with LLM provider-switching guide (Groq/Ollama/OpenRouter); 88 tests passing |

**Status Key:** ✅ Complete | 🔄 In Progress | ⬜ Not Started | ❌ Blocked

---

## 🤖 Prompts for Build Agent

> [!IMPORTANT]
> All build-agent prompts have been moved to a dedicated file for cleaner separation.
> **See [`BUILD_PROMPTS.md`](./BUILD_PROMPTS.md)** for all 9 phase prompts, ready to copy-paste verbatim into any agent.

| Phase | Prompt Location |
|---|---|
| Phase 1 — Scaffold | [`BUILD_PROMPTS.md` → Phase 1](./BUILD_PROMPTS.md#-phase-1-prompt--project-scaffold--configuration) |
| Phase 2 — Data Models | [`BUILD_PROMPTS.md` → Phase 2](./BUILD_PROMPTS.md#-phase-2-prompt--data-models) |
| Phase 3 — TwtAPI Fetcher | [`BUILD_PROMPTS.md` → Phase 3](./BUILD_PROMPTS.md#-phase-3-prompt--twtapi-twitter-fetcher) |
| Phase 4 — LLM Connector | [`BUILD_PROMPTS.md` → Phase 4](./BUILD_PROMPTS.md#-phase-4-prompt--llm-connector--query-processor) |
| Phase 5 — Intent Classifier | [`BUILD_PROMPTS.md` → Phase 5](./BUILD_PROMPTS.md#-phase-5-prompt--intent-classifier--scorer) |
| Phase 6 — Cache Manager | [`BUILD_PROMPTS.md` → Phase 6](./BUILD_PROMPTS.md#-phase-6-prompt--cache-manager) |
| Phase 7 — Full Pipeline | [`BUILD_PROMPTS.md` → Phase 7](./BUILD_PROMPTS.md#-phase-7-prompt--full-pipeline-wiring) |
| Phase 8 — Streamlit UI | [`BUILD_PROMPTS.md` → Phase 8](./BUILD_PROMPTS.md#️-phase-8-prompt--streamlit-ui-layer) |
| Phase 9 — Integration & Polish | [`BUILD_PROMPTS.md` → Phase 9](./BUILD_PROMPTS.md#-phase-9-prompt--integration-testing--polish) |


## 🗺️ Development Timeline (from `ARCHITECTURE.md §10`)

```mermaid
gantt
    title ChirpSieve Development Timeline (Estimated)
    dateFormat  YYYY-MM-DD
    section Foundation
    Project Setup & Config           :a1, 2026-08-23, 1d
    Data Models & Cache              :a2, after a1, 1d
    section Core Features
    Twitter Data Fetcher             :b1, after a2, 1d
    Query Processor (NL→StructuredQuery) :b2, after a2, 1d
    Intent Classifier & Scorer       :b3, after b1, 1d
    section UI
    Streamlit UI Design              :c1, after b3, 1d
    Settings & Sidebar               :c2, after c1, 1d
    section Delivery
    Testing & Bug Fixes              :d1, after c2, 1d
    Documentation & Demo             :d2, after d1, 1d
    Deployment                       :d3, after d2, 1d
```

**Total estimated time: 5–7 days**

---

## 📋 Summary — At a Glance (from `ARCHITECTURE.md §11`)

| Aspect | Decision |
|---|---|
| **Tool Type** | Streamlit Web App (`app.py`) |
| **Data Source** | TwtAPI |
| **AI Engine** | Provider-agnostic LLM (default: GPT-4o-mini via OpenCode Abstraction Layer) |
| **Caching** | SQLite — 15 min TTL + lifetime `saved_leads` |
| **Hosting** | Streamlit Community Cloud (Free) |
| **Monthly Cost** | ~$1.50 (Light) → ~$55 (Heavy) |
| **Who Provides API Keys** | Client (via `.env` or Settings page in the app) |
| **LLM Providers Supported** | OpenAI, OpenRouter, Groq, Ollama (switch via `.env` only) |
| **Development Time** | ~5–7 days |

---

*Last reconciled against `ARCHITECTURE.md` on 2026-08-23. Full coverage verified: §1–§11.*

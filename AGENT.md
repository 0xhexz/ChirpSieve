# 🤖 AGENT.md — Coding Agent Operational Guidelines

> [!IMPORTANT]
> **ALL coding agents MUST read and comply with every rule in this document before writing a single line of application code.** Non-compliance will result in architectural drift, security vulnerabilities, and unmaintainable code.
> **`ARCHITECTURE.md` is the final authority.** When any rule here conflicts with `ARCHITECTURE.md`, `ARCHITECTURE.md` wins.

---

## 🔴 MANDATORY PRE-WORK (Do This First — Every Time)

Before touching any file in this repository, an agent MUST:

1. **Read `PROJECT_PLAN.md`** in full — understand the current phase, status, and what has/hasn't been built yet.
2. **Read `ARCHITECTURE.md`** — understand the full system design, data flow, module responsibilities, and every technology decision.
3. **Read `docs/PROJECT_DECISIONS.md`** — review all past architectural decisions so you don't undo them.
4. **Identify the Current Phase** from `PROJECT_PLAN.md → Current Status` before writing any code.

> [!CAUTION]
> If you skip the above steps, you risk duplicating work, breaking existing modules, or introducing architectural inconsistencies. There are **no exceptions** to this rule.

---

## 📋 THE RULES

### Rule 1 — Always Read `PROJECT_PLAN.md` First

- The plan is the single source of truth for what to build and in what order.
- Check the **"Current Status"** table in `PROJECT_PLAN.md` before starting.
- After completing a task, **update the status** of the relevant phase in `PROJECT_PLAN.md`.
- Never implement a feature that belongs to a future phase unless the current phase is fully complete.

### Rule 2 — Never Hardcode API Keys or Secrets

- **All secrets** (API keys, tokens, base URLs) MUST be stored in a `.env` file at the project root.
- Always load secrets using `python-dotenv`:
  ```python
  from dotenv import load_dotenv
  import os
  load_dotenv()
  TWTAPI_KEY = os.getenv("TWTAPI_KEY")
  LLM_API_KEY = os.getenv("LLM_API_KEY")
  LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
  LLM_MODEL    = os.getenv("LLM_MODEL", "gpt-4o-mini")
  ```
- A `.env.example` file MUST be kept up to date with all required keys (using placeholder values).
- The `.env` file MUST be listed in `.gitignore`. Verify this before every commit.
- **Never** print, log, or expose secret values in any output, error message, or Streamlit UI element.

### Rule 3 — Write Strictly Modular Code

The project uses a **3-layer separation of concerns**. Each layer has a dedicated directory, as defined in `ARCHITECTURE.md §5`:

| Layer | Directory | Responsibility |
|---|---|---|
| **Config** | `config/` | Constants, AI prompts, default queries — no logic |
| **Core (Backend)** | `core/` | All data fetching, AI processing, caching, data models |
| **UI (Frontend)** | `ui/` | All Streamlit components, sidebar, styles — no business logic |

**Detailed module assignments:**

| Module | File | Role |
|---|---|---|
| Data models | `core/data_models.py` | `NormalizedTweet` + `StructuredQuery` Pydantic definitions |
| Query orchestration | `core/query_processor.py` | Orchestrates NL → StructuredQuery → tweets → scored results |
| Twitter fetching | `core/twitter_fetcher.py` | TwtAPI REST calls |
| Intent + scoring | `core/intent_classifier.py` | Two-step: heuristic pre-filter → LLM deep analysis per tweet |
| Cache & DB | `core/cache_manager.py` | SQLite short-term cache + lifetime `saved_leads` table |
| Constants | `config/settings.py` | Model names, thresholds, paths, TTL, base URLs |
| AI prompts | `config/prompts.py` | All LLM prompts (editable without touching `core/` logic) |
| Default queries | `config/default_queries.json` | Pre-loaded example search queries |
| Tweet cards | `ui/components.py` | Tweet card, score badge, result feed, filter controls |
| Sidebar | `ui/sidebar.py` | Sidebar: settings, saved queries, usage stats |
| Custom CSS | `ui/styles.py` | All custom CSS injected via `st.markdown` |

**Layer rules:**
- A `ui/` module MUST NOT directly call TwtAPI, OpenAI, or any external service. It calls `core/` functions only.
- A `core/` module MUST NOT contain any `import streamlit` statement. Ever.
- `config/` files MUST NOT contain any logic — only data (constants, strings, JSON).
- Functions MUST be small, single-purpose, and independently testable.
- No function should exceed 50 lines. Refactor if it does.
- Use type hints on all function signatures.

```python
# ✅ CORRECT — UI calls Core, Core calls external APIs
# ui/components.py
from core.query_processor import process_query
results = process_query(user_prompt, service_description)

# ✅ CORRECT — Core orchestrates fetching and scoring
# core/query_processor.py
from core.twitter_fetcher import fetch_with_fallback
from core.intent_classifier import classify_and_score
tweets = fetch_with_fallback(structured_query)
scored = classify_and_score(tweets, service_description)

# ❌ WRONG — UI directly calls external API
# ui/components.py
import requests
response = requests.get("https://api.twtapi.com/twitter/search", ...)

# ❌ WRONG — Core module imports Streamlit
# core/twitter_fetcher.py
import streamlit as st  # NEVER do this in core/
```

### Rule 4 — Use the LLM Connector (Provider-Agnostic)

This project uses the **OpenCode Abstraction Layer** pattern for all LLM calls — NOT a hardcoded OpenAI client.  
See `ARCHITECTURE.md §3.3`. The user can switch LLM providers (OpenAI → OpenRouter → Groq → Ollama) by **only changing `.env`** — no code changes needed.

**Always create the LLM client like this:**
```python
import openai
import os

def get_llm_client() -> openai.OpenAI:
    """Returns a provider-agnostic LLM client using env-configured base_url and api_key.
    Supports OpenAI, OpenRouter, Groq, and any OpenAI-compatible local server (Ollama).
    Switch providers by changing LLM_BASE_URL and LLM_API_KEY in .env only."""
    return openai.OpenAI(
        api_key=os.getenv("LLM_API_KEY"),
        base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    )

# Always use config.settings.LLM_MODEL — never hardcode a model name
client = get_llm_client()
response = client.chat.completions.create(
    model=settings.LLM_MODEL,   # from os.getenv("LLM_MODEL", "gpt-4o-mini")
    ...
)
```

**Never do this:**
```python
# ❌ WRONG — hardcoded provider
from openai import OpenAI
client = OpenAI(api_key="sk-...")   # hardcoded key
response = client.chat.completions.create(model="gpt-4o-mini", ...)  # hardcoded model
```

### Rule 5 — Handle All External API Errors Gracefully

- **Every** external API call MUST be wrapped in a `try/except` block.
- `core/` modules handle errors silently: log the error and return an empty/safe result.
- `ui/` modules display user-friendly messages based on the empty/error return value.
- **Never** call `st.error()` or `st.warning()` from inside `core/` — that is the UI layer's responsibility.

```python
# ✅ CORRECT error handling pattern for core/twitter_fetcher.py
import requests, logging, os
logger = logging.getLogger(__name__)

def fetch_tweets_twtapi(query: str, max_results: int = 50) -> list[dict]:
    """Fetch tweets from TwtAPI for the given query string."""
    try:
        response = requests.get(
            os.getenv("TWTAPI_BASE_URL", "https://api.twtapi.com/twitter/search"),
            headers={"Authorization": f"Bearer {os.getenv('TWTAPI_KEY')}"},
            params={"query": query, "max_results": max_results, "sort": "recency"},
            timeout=10
        )
        response.raise_for_status()
        return response.json().get("data", [])
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response else "unknown"
        if status == 429:
            logger.warning("TwtAPI rate limit hit (429). Returning no results.")
        elif status == 401:
            logger.error("TwtAPI authentication failed (401). Check TWTAPI_KEY in .env")
        else:
            logger.error(f"TwtAPI HTTP error: {status}")
        return []
    except requests.exceptions.ConnectionError as e:
        logger.error(f"Network connection error: {e}")
        return []
    except requests.exceptions.Timeout:
        logger.warning("TwtAPI request timed out after 10s.")
        return []
    except Exception as e:
        logger.exception(f"Unexpected error in fetch_tweets_twtapi: {e}")
        return []
```

```python
# ✅ CORRECT — UI reads the empty result and shows a message
# ui/components.py
results = process_query(user_prompt, service_description)
if not results:
    st.info("No relevant tweets found. Try a different prompt.")
```

- Apply the same pattern for `openai` (LLM connector) and any other third-party library.
- Log at: `DEBUG` minor/expected, `WARNING` recoverable, `ERROR` failures, `CRITICAL` system-breaking.

---

## 🧱 Project Structure (Always Maintain This)

> This structure is from `ARCHITECTURE.md §5`. Never deviate from it.

```
ChirpSieve/
├── app.py                      # Main Streamlit entry point
├── requirements.txt            # Python dependencies (pinned)
├── .env                        # 🔒 NEVER COMMIT — secrets only
├── .env.example                # ✅ Commit this — placeholder keys
├── .gitignore
├── README.md
│
├── .streamlit/
│   └── config.toml             # Streamlit dark theme & layout settings
│
├── config/
│   ├── settings.py             # Constants, thresholds, env-loaded values
│   ├── prompts.py              # All LLM prompts (KEYWORD_EXTRACTION + INTENT_CLASSIFICATION)
│   └── default_queries.json   # Pre-loaded example search queries
│
├── core/                       # All backend logic — zero Streamlit imports
│   ├── __init__.py
│   ├── data_models.py          # NormalizedTweet + StructuredQuery (Pydantic)
│   ├── query_processor.py      # NL → StructuredQuery → fetch → classify → sorted results
│   ├── twitter_fetcher.py      # TwtAPI fetch + normalization
│   ├── intent_classifier.py    # Pre-filter (heuristic) + LLM deep analysis + scoring
│   └── cache_manager.py        # SQLite: short-term cache + saved_leads table
│
├── ui/                         # All Streamlit UI — zero external API calls
│   ├── __init__.py
│   ├── components.py           # Tweet card, score badge, results feed, filter panel
│   ├── sidebar.py              # Settings, saved queries, usage stats
│   └── styles.py               # Custom CSS injected via st.markdown
│
├── tests/
│   ├── __init__.py
│   ├── test_data_models.py
│   ├── test_twitter_fetcher.py
│   ├── test_query_processor.py
│   ├── test_intent_classifier.py
│   ├── test_cache_manager.py
│   └── test_integration.py
│
└── docs/
    ├── PROJECT_DECISIONS.md
    ├── SETUP_GUIDE.md
    └── API_REFERENCE.md
```

---

## 🔒 Data Privacy Rules (from `ARCHITECTURE.md §7.2`)

These are non-negotiable constraints that must be respected in all code:

- **Only public tweets** are ever collected. Never access DMs, protected accounts, or private data.
- **No personal data storage** beyond what the tweet itself publicly contains.
- **Cached data auto-purges** after 15 minutes (`CACHE_TTL_MINUTES = 15`). Do not increase this.
- The `saved_leads` table stores only user-saved leads — never bulk-stores all fetched tweets permanently.

---

## ✅ Definition of Done (Per Task)

A coding task is only considered **complete** when ALL of the following are true:

- [ ] Code follows the `config/` → `core/` → `ui/` structure above
- [ ] No API keys, model names, or URLs are hardcoded — all come from `config/settings.py` or `os.getenv()`
- [ ] All LLM calls use `get_llm_client()` pattern (provider-agnostic)
- [ ] All external API calls have `try/except` with proper logging
- [ ] `core/` modules contain zero `import streamlit` statements
- [ ] Type hints are present on all public functions
- [ ] A docstring exists on every public function
- [ ] `PROJECT_PLAN.md → Current Status` has been updated
- [ ] `.env.example` is updated if new env vars were introduced
- [ ] `requirements.txt` is updated if new packages were installed

---

## 🚫 Prohibited Actions

| Prohibited | Reason |
|---|---|
| `import streamlit` inside `core/` or `config/` | Violates layer separation |
| `import requests` or `import openai` directly inside `ui/` | Violates layer separation |
| `st.error()` / `st.warning()` inside `core/` | UI concerns must stay in `ui/` |
| Hardcoding any model name (e.g. `"gpt-4o-mini"`) | Use `settings.LLM_MODEL` |
| Hardcoding `base_url="https://api.openai.com/v1"` | Use `settings.LLM_BASE_URL` |
| Hardcoding any API key or token | Critical security violation |
| `except Exception: pass` (silent failure) | Hides bugs permanently |
| Installing packages without updating `requirements.txt` | Breaks reproducibility |
| Merging phases | Creates unreviewed complexity |
| Committing `.env` to version control | **Critical security violation** |
| Using `tweepy` or Official Twitter API | Project uses TwtAPI — see `ARCHITECTURE.md §3.4` |
| `CACHE_TTL_MINUTES` > 15 | Data privacy violation — see `ARCHITECTURE.md §7.2` |
| Accessing DMs or private account data | Data privacy violation |

---

*This document is aligned to `ARCHITECTURE.md`. When in doubt, `ARCHITECTURE.md` is the final authority.*

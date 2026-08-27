"""Global configuration for ChirpSieve.

All secrets and environment-specific values are loaded from environment variables
(via a .env file in development, or Streamlit Secrets in production). Nothing here
is hardcoded to a specific provider — the LLM connector is provider-agnostic
(see ARCHITECTURE.md §3.3): switch between OpenAI, OpenRouter, Groq, or Ollama by
changing LLM_BASE_URL and LLM_API_KEY in .env only.

This module contains data (constants) only — no logic (AGENT.md Rule 3).
"""

import os

from dotenv import load_dotenv

load_dotenv()

# LLM — provider-agnostic (ARCHITECTURE.md §3.3)
LLM_API_KEY = (os.getenv("LLM_API_KEY") or "").strip()
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1").strip()
LLM_MODEL = (os.getenv("LLM_MODEL") or "gpt-4o-mini").strip()

# TwtAPI (Twitter data source)
TWTAPI_KEY = os.getenv("TWTAPI_KEY")
TWTAPI_BASE_URL = "https://www.twtapi.com/api-proxy/api/v1/twitter/Search"
TWTAPI_TIMEOUT = 10  # seconds

# Telegram delivery (auto-monitoring page). Only the bot TOKEN is a secret and
# stays in the environment; recipient chat ids are managed from the UI and
# persisted in SQLite (tg_users table).
TG_BOT_TOKEN = (os.getenv("TG_BOT_TOKEN") or "").strip()
TG_API_BASE = "https://api.telegram.org"
TG_MSG_MAX_LEN = 4000  # Telegram hard cap per message

# App settings
# NOTE: TwtAPI itself caps a single search at ~50 results — this is the
# source's constraint, not ours. Recall is gained through BETTER KEYWORDS
# (query-plan diversity) and multi-sub-query fan-out below, not bigger caps.
MAX_TWEETS_PER_SEARCH = 50
# Distinct searches per Find-Leads click: the main combinatorial query plus up
# to (N-1) alternative phrasings, merged through the existing dedup pass.
# Override with env TWTAPI_SUB_QUERIES (1 = old single-query behaviour).
MAX_SUB_QUERIES = int(os.getenv("TWTAPI_SUB_QUERIES", "2"))
# NOTE: CACHE_TTL_MINUTES (15-min auto-expiry) was REMOVED on 2026-08-25 at the
# owner's request — search results are now permanent until explicitly deleted
# from the Search History panel (docs/PROJECT_DECISIONS.md). This supersedes
# the old ARCHITECTURE.md §7.2 privacy rule.
RELEVANCE_SCORE_HIGH = 70  # green badge
RELEVANCE_SCORE_MEDIUM = 30  # yellow badge / default feed threshold

# Feed-exclusion policy (docs/PROJECT_DECISIONS.md 2026-08-25):
# "irrelevant" is always kept out of the main feed; "self_promotion" only when
# the classifier is at least this confident — borderline cases stay visible so
# a mislabelled buyer in an unseen niche is never silently lost.
SELLER_EXCLUSION_CONFIDENCE = 0.75

LOG_LEVEL = "INFO"
DB_PATH = "data/pond.db"

# 🐦 ChirpSieve

**ChirpSieve** is a Streamlit social-listening / lead-generation dashboard that
sifts Twitter/X for high-intent leads. Describe what you sell in plain English,
and ChirpSieve uses an LLM to turn that into a Twitter search, fetches matching
tweets via TwtAPI, then runs a two-step intent-classification and scoring
pipeline to surface the people most likely to become customers — ranked, scored,
and annotated with a 💡 AI Note explaining *why* each one is a lead.

---

## What it does

1. **Two search modes** — describe your goal in natural language (e.g. *"People
   asking for help editing their podcast"*), or switch to **🔍 Keywords** for a
   direct, instant Twitter query (e.g. `video editor, AI workflow`) with no AI
   planning call.
2. **LLM query extraction** — your prompt becomes a structured Twitter search
   (keywords, alternative phrasings, hashtags, exclusions).
3. **TwtAPI fetch** — recent, English, non-retweet tweets matching the query.
4. **Two-step filtering** — a fast heuristic pre-filter drops obvious
   self-promotion/spam, then an LLM classifies intent and scores relevance.
5. **Composite scoring** — the AI score is blended with engagement and author
   authority into a final 0–100 relevance score.
6. **Ranked feed** — leads are shown as cards with a score badge, a 💡 AI Note,
   the **absolute timestamp** (full time on hover), and a link to the tweet.
   Filter by minimum score, sort, and export to CSV.
7. **🛰️ Auto Monitoring (own page)** — turn any search into a scheduled monitor
   from the dedicated **Monitoring** page (sidebar): create, pause/resume, edit
   and delete as many monitors as you want. Each monitor re-checks Twitter on
   its own interval (10 min – 12 h), scores **only new** tweets, and pushes
   them to **Telegram instantly** (optional, per-monitor toggle). Monitors
   survive app restarts, keep running while you browse any page, and the page
   shows a live aggregate TwtAPI-calls-per-month estimate.

Every search runs **live** — stored results are never replayed automatically.
Each completed search is saved permanently to SQLite (Search History in the
sidebar), where you can reload or delete it any time.

---

## Prerequisites

- **Python 3.11+**
- A **TwtAPI account** (Twitter/X data source) — https://twtapi.com
- An **LLM API account**, any OpenAI-compatible provider:
  - **OpenAI** — https://platform.openai.com/api-keys
  - **Groq** (fast, free tier) — https://console.groq.com/keys
  - **OpenRouter** (many models) — https://openrouter.ai/keys
  - **Ollama** (fully local, no key) — https://ollama.com

---

## Setup

```bash
# 1. Clone
git clone <your-repo-url> ChirpSieve
cd ChirpSieve

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your .env from the template
cp .env.example .env

# 5. Open .env and fill in your keys (see below)

# 6. Launch
streamlit run app.py
```

Streamlit opens the dashboard at http://localhost:8501.

---

## Environment variables

All configuration lives in `.env` (never committed). The template `.env.example`
has all four keys:

| Variable | Required | Description | Default |
|---|---|---|---|
| `TWTAPI_KEY` | ✅ | Your TwtAPI key (Twitter data source) | — |
| `LLM_API_KEY` | ✅* | API key for your LLM provider | — |
| `LLM_BASE_URL` | ✅ | OpenAI-compatible base URL | `https://api.openai.com/v1` |
| `LLM_MODEL` | ✅ | Model name to use | `gpt-4o-mini` |
| `TG_BOT_TOKEN` | ❌ | Telegram bot token for monitor push delivery (optional) | — |

\* `LLM_API_KEY` may be any placeholder (e.g. `ollama`) when using a local
Ollama server that doesn't require authentication.

### Where to get each key

- **TWTAPI_KEY** → https://twtapi.com (sign up → API dashboard)
- **OpenAI** → https://platform.openai.com/api-keys
- **Groq** → https://console.groq.com/keys
- **OpenRouter** → https://openrouter.ai/keys
- **Telegram Bot Token** → message **@BotFather** on Telegram → `/newbot`
- **Telegram Chat ID** → message **@userinfobot** on Telegram

---

## 🔄 LLM provider switching guide

ChirpSieve uses a **provider-agnostic** LLM connector: it talks to any
OpenAI-compatible endpoint. Switching providers requires **editing `.env` only —
no code changes**. Set the three `LLM_*` variables to match your provider:

### OpenAI (default)

```env
LLM_API_KEY=sk-...your-openai-key...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

### Groq (fast, generous free tier)

```env
LLM_API_KEY=gsk_...your-groq-key...
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.3-70b-versatile
```

### OpenRouter (access many models)

```env
LLM_API_KEY=sk-or-...your-openrouter-key...
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=anthropic/claude-3.5-sonnet
```

### Ollama (fully local, no API key, no cost)

First run a model locally: `ollama pull llama3.1` and keep `ollama serve`
running. Then:

```env
LLM_API_KEY=ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=llama3.1
```

> **Note:** The intent classifier uses OpenAI *Structured Outputs*
> (`response_format=TweetAnalysis`). Providers or local models that don't support
> structured/JSON-schema outputs may degrade classification quality; ChirpSieve
> fails safe (scores such tweets as irrelevant) rather than crashing.

After changing `.env`, **restart the app** for the new provider to take effect.

---

## Example search prompts

| Your prompt | What you offer |
|---|---|
| "People looking for someone to edit their YouTube videos" | Video editing |
| "Founders asking how to get their first 100 users" | Growth consulting |
| "Anyone frustrated with their current CRM" | CRM software |
| "People wanting help building an AI chatbot" | AI automation |
| "Small businesses needing a new logo" | Design services |

> _Screenshots: add your own under `docs/img/` and reference them here once you
> have a live instance running._

---

## Running tests

```bash
pytest tests/ -v
```

All external services (TwtAPI HTTP and the LLM) are mocked — the suite makes no
network calls and needs no real API keys. Currently **136 tests** (all pass).

---

## Deployment (see [`docs/HOSTING.md`](./docs/HOSTING.md))

**Docker (recommended):**
```bash
cp .env.example .env      # fill in your keys
docker compose up -d      # one-command deploy
```

**Self-hosted (classic):**
```bash
streamlit run app.py
```

Search history and saved leads persist in a SQLite database — with Docker the
`data/` folder lives in a named volume that survives restarts and redeploys.

---

## Project structure & architecture

ChirpSieve follows a strict 3-layer separation:

- `config/` — settings, prompts, default queries (data only, no logic)
- `core/` — data fetching, LLM processing, scoring, caching, data models
- `ui/` — all Streamlit components (no business logic, no external API calls)

For the full system design, data flow, and every technology decision, see
[`ARCHITECTURE.md`](./ARCHITECTURE.md). Setup for non-technical users is expanded
in [`docs/SETUP_GUIDE.md`](./docs/SETUP_GUIDE.md).

# 🚀 ChirpSieve — Hosting Guide

Two ways to run ChirpSieve so other people (or a buyer) can use it from a
browser without installing Python:

| Path | Best for | Persists data? |
|---|---|---|
| **Docker** (recommended) | Anything real | ✅ Yes (named volume) |
| **Streamlit Community Cloud** | Free quick demo | ⚠️ No (ephemeral disk) |

---

## Option A — Docker (recommended)

> ⚠️ **Warning: do NOT use Docker without a `.env` file.** ChirpSieve has no
> built-in keys. `cp .env.example .env` and fill in your `TWTAPI_KEY` and the
> three `LLM_*` variables first.

### 1. Install Docker

- Windows/Mac: install [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- Linux: install the `docker` + `docker compose` packages for your distro.

### 2. Run

```bash
cp .env.example .env          # then edit .env with your keys
docker compose up -d
```

ChirpSieve is now at **http://localhost:8501**.

### 3. Everything you need to know

| Action | Command |
|---|---|
| See logs | `docker compose logs -f` |
| Stop | `docker compose down` |
| Start again | `docker compose up -d` |
| Update after code changes | `docker compose up -d --build` |
| **Reset saved data** | `docker compose down -v` ⚠️ deletes history + saved leads |

**How data persistence works:** the `chirpsieve_data` volume is mounted at
`/app/data`, which holds the SQLite database (`data/chirpsieve.db`). Restarts and
redeploys keep it — only `docker compose down -v` wipes it.

### 4. Make it accessible on the internet

- **Quick + free:** [ngrok](https://ngrok.com) → `ngrok http 8501`. Works while
  your machine is on.
- **Proper hosting:** any box with Docker — a VPS (DigitalOcean, Hetzner,
  Linode) or a home server. `docker compose up -d` on the server, then point a
  domain at it. Keep `.env` on the server; never commit it.
- **HTTPS:** put [Caddy](https://caddyserver.com) or Nginx in front of port 8501.

---

## Option B — Streamlit Community Cloud (free, ephemeral)

[Streamlit Community Cloud](https://share.streamlit.io) runs ChirpSieve for free
from a GitHub repo — no server to manage.

1. Push ChirpSieve to a **GitHub repo** (`.env` must NOT be committed).
2. In the dashboard: **New app** → pick the repo, main branch, `app.py`.
3. Set the secrets under **Settings → Secrets** (do not put keys in the repo):
   ```toml
   TWTAPI_KEY="..."
   LLM_API_KEY="..."
   LLM_BASE_URL="https://api.openai.com/v1"
   LLM_MODEL="gpt-4o-mini"
   CHIRPSIEVE_USERNAME="admin"
   CHIRPSIEVE_PASSWORD="a_strong_password"
   ```
   > ChirpSieve reads `LLM_*` from the environment, so these become the app's
   > secrets automatically.

### ⚠️ The catch — your data is not saved

Community Cloud gives every app a **temporary disk that is wiped on every
restart or redeploy**. That means:
- Search history and ⭐ saved leads are **lost** whenever the app restarts.
- TwtAPI/LLM keys still work, but nothing persists.

If the buyer needs to keep leads, use **Docker** (Option A). Treat Cloud as a
free live demo only.

---

## Which should you ship?

| Requirement | Docker | Cloud |
|---|---|---|
| "Works out of the box with minimal setup" | `docker compose up -d` | Publish + click |
| Data persists (leads/history) | ✅ | ❌ |
| No server needed | ❌ needs a machine | ✅ |
| Free | 🟡 needs hardware | ✅ |

**Recommendation:** ship Docker + the one-command compose file. It satisfies
"self-hosted web app, ready to use out of the box" AND keeps saved leads — the
thing a lead-finding tool is actually for.

# 🎯 Bounty Gaps — Implementation Plan

**Date:** 2026-08-27 · **Scope:** close the 4 gaps identified in the bounty audit
so ChirpSieve satisfies every requirement in the task description.

> **Status: ✅ ALL 4 GAPS CLOSED** (Gap 1 = multi-monitor page + Telegram push,
> Gap 2 = keyword mode, Gap 3 = absolute timestamp, Gap 4 = Docker/hosting).
> Implementation details below are the plan as written; the SHIPPED design for
> Gap 1 is a superset requested by the owner — a dedicated **Monitoring page**
> (create / pause / resume / edit / delete, DB-persisted, aggregate cost
> estimate) plus per-tweet **Telegram push** — see
> `docs/DEEP_RESEARCH_MONITOR_MODE.md` §9 and `core/monitor_manager.py`,
> `core/telegram_bot.py`, `ui/monitor_page.py`.

Requirement audit: `docs/BOUNTY_AUDIT.md` (or chat summary). Plan is grounded
in the actual code — every file/line referenced below was read.

---

## Gap 1 — Real-time monitoring (auto-refresh "Monitor" mode) ✅ DONE

**Bounty requirement:** *"Monitor Twitter/X in real time for posts matching a given intent."*

### Current behavior
- `app.py:235-248` — a search click starts one `_run_search_worker` thread + a
  `@st.fragment(run_every=1)` `_live_panel` that polls the queue, then exits
  (`running_search=False`, `st.rerun(scope="app")` at `app.py:319`).
- One-shot: fetch recent posts (within timeframe) → classify → show. No re-run
  while idle, no "new posts appeared" signal.

### Design (incremental, reuses existing worker/fragment)
1. **Core:** `process_query(..., skip_tweet_ids: set[str] | None = None)` in
   `core/query_processor.py`. After `fetch_for_query` (`:329`), drop already-seen
   tweets before classification: `tweets = [t for t in tweets if t.tweet_id not in (skip_tweet_ids or set())]`.
   → Re-monitoring only LLM-classifies NEW posts (big cost saver).
2. **Session state:** `st.session_state["monitor"] = {
   "active": bool, "interval_min": int, "seen_ids": set[str],
   "last_run": float, "new_count": int }`.
3. **UI (app.py):** after a search completes, if monitor active, show a
   "Monitoring — refresh every N min" bar with a **Stop monitoring** button
   + "🔔 N new since last refresh" count.
4. **Trigger:** a `@st.fragment(run_every=1)` countdown bar re-runs the worker
   with the SAME inputs when `time.time() >= last_run + interval*60` **and** no
   search is currently running (guard against overlap).
5. **Merge on done:** append only NEW tweet_ids (dedup by id), mark them with a
   `is_new` flag → "🆕" badge in the card, update `seen_ids`, schedule next.
6. **New badge:** extend `NormalizedTweet` rendering — pass `is_new=True` into
   `render_tweet_card` (optional param, default False) → show `🆕 NEW` chip.

### Cost guardrails (TwtAPI free tier: 300 req/mo, 100/hr)
- Default interval **30 min**; selectable 10/15/30/60.
- Show live estimate: `(1440 / interval_min) * 30 ≈ N requests/month`.
- If `TWTAPI_KEY` is on free tier, show a warning banner in monitor mode.
- Recommend TwtAPI Basic ($15/mo, 50k req) for active monitoring.

### Edge cases
- Overlapping refresh → skip if `running_search`.
- Interval fires during scoring → defer to next tick.
- `skip_tweet_ids` filtering must still respect `since_date` (fresh window).

### Tests
- `process_query(skip_tweet_ids=...)` returns only unseen tweets (mock TwtAPI+LLM).
- Merge logic in app-level test: re-run → old ids preserved, new ids appended once.

---

## Gap 2 — Keyword-based search mode

**Bounty requirement:** *"Also support keyword-based search for quick, targeted queries."*

### Current behavior
- Always goes through `extract_structured_query` (LLM) at `query_processor.py:307`.
- Short phrases work (prompt handles them) but there is no raw-keyword path
  (no LLM call, direct query) — so "quick, targeted" + zero-cost is not possible.

### Design
1. **Core:** new `process_query` param `structured_query: StructuredQuery | None = None`.
   If provided, SKIP `extract_structured_query` (saves LLM call + latency) and use
   it directly (`:307` becomes conditional).
2. **Core:** `build_keyword_structured_query(raw: str) -> StructuredQuery` in
   `core/query_processor.py`:
   - Split on `,` / `;` → `keywords` = first term, `alternative_queries` = rest
     (each term also quoted multi-word → legacy OR-join in `twitter_fetcher.py:97-100`).
   - Empty `intent_phrases`/`target_nouns` → `build_query_string` uses the legacy
     path (exact behavior preserved).
   - Keep default `exclude_terms` (`giveaway`, `airdrop`, …) from `prompts.py`.
3. **UI (app.py:118-131):** a `st.radio("Search mode", ["✨ Natural language",
   "🔍 Keywords"])` above the input.
   - NL mode: existing behavior.
   - Keyword mode: input label becomes *"Keywords (comma-separated)"*, placeholder
     e.g. `video editor, AI workflow, automation`; `process_query` called with
     `structured_query=build_keyword_structured_query(...)`.
   - `service_description` input stays (still used for intent scoring).

### Notes
- Keyword mode is a strict SUBSET of NL mode (no LLM planning) → faster + free.
- Saves an LLM call per search (~$0.002-0.005 on gpt-4o-mini) and removes
  extraction latency (~1-2s).

### Tests
- `build_keyword_structured_query` splits & quotes correctly.
- `process_query(structured_query=...)` skips the LLM (mock asserts no `create`).
- Integration: keyword flow returns scored results.

---

## Gap 3 — Absolute timestamp on cards

**Bounty requirement:** *"author, post content, link, timestamp."*

### Current behavior
- `ui/components.py:102` shows only `_relative_time(...)` → "2h ago".
- Absolute date only for >30-day-old tweets (`components.py:50`).
- CSV export has full ISO `created_at` (`components.py:174`).

### Design (minimal)
- In the card `<span class="chirp-time">` add `title` + visible absolute date:
  ```
  {_relative_time(tweet.created_at)} <span title="{dt:%b %d, %Y %I:%M %p}">
  · {dt:%b %d, %Y}</span>
  ```
- Visible absolute date satisfies the requirement; hover `title` adds full
  time-of-day without cluttering the card.

### Tests
- Existing `test_relative_time_*` still pass; add one for the new span format.

---

## Gap 4 — Hosted deployment (Docker + guide)

**Bounty deliverable format:** *"A web app accessible via browser (hosted or self-hosted) … ready to use out of the box with minimal setup."*

### Current behavior
- Self-hosted `streamlit run app.py` only. No container story.
- DEEP_RESEARCH_REPORT.md P1-3: Streamlit Cloud has an **ephemeral filesystem** —
  `data/pond.db` (saved leads + history) is wiped on redeploy. Must be addressed.

### Design
1. **`Dockerfile`** (project root):
   - `python:3.11-slim`, `pip install -r requirements.txt`,
     `EXPOSE 8501`, `CMD ["streamlit", "run", "app.py", "--server.port=8501",
     "--server.address=0.0.0.0", "--server.headless=true"]`.
2. **`docker-compose.yml`**:
   - ports `8501:8501`, `env_file: .env`, named volume mounted at `/app/data`
     → **persists SQLite across restarts** (solves P1-3).
3. **`docs/HOSTING.md`**: two paths —
   - **Docker (recommended)**: `docker compose up -d` — one command, data persists.
   - **Streamlit Community Cloud**: free but ephemeral — note the data caveat and
     recommend Docker for anything real.

### Tests
- No code tests; verify `docker compose build` + `up` locally.

---

## Execution order & estimate

| # | Task | Files | Effort | Depends on |
|---|---|---|---|---|
| 3 | Absolute timestamp | `ui/components.py` | Tiny (10 min) | — |
| 2 | Keyword mode | `core/query_processor.py`, `app.py`, `ui/components.py` | Small (45 min) | — |
| 1 | Monitor mode | `core/query_processor.py`, `app.py`, `ui/components.py` | Medium (2h) | none |
| 4 | Docker + hosting | `Dockerfile`, `docker-compose.yml`, `docs/HOSTING.md` | Small (30 min) | — |

Order = value-per-effort. Ship 3→2→1→4, running full suite (113 tests) after each.

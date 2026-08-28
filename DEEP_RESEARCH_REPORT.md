# 🔬 ChirpSieve — Deep Research Report

**Date:** 2026-08-25 · **Scope:** full-codebase technical audit, docs-vs-reality verification, external market/compliance research.
**Method:** every source file under `config/`, `core/`, `ui/`, `app.py` read in full; test suite executed; live checks against twtapi.com and public web sources.

---

## 1. Executive Summary

ChirpSieve is **further along than its own documentation says** — and its documentation claims things the code no longer does. The core pipeline works, the architecture rules are genuinely respected, and the test suite passes (95 tests, vs. 88 claimed). But there are **two correctness bugs that affect real users**, **one broken promise in the data-privacy story**, **three repo-level blockers** (missing `.env.example`, no git repo, no screenshots), and a **single-point-of-failure dependence on an unofficial Twitter scraping proxy** that is acceptable for a hobby tool but must be a conscious decision for anything commercial.

The competitive gap the PROJECT_PLAN targets — cheap, intent-based buyer detection on X — is real and largely unoccupied. The cost model is accurate. The main strategic risks are vendor continuity (TwtAPI) and compliance hygiene (the 15-minute purge is claimed but not implemented).

---

## 2. Verified State of the Project

| Claim | Reality | Verdict |
|---|---|---|
| All 9 phases complete | Code implements phases 1–9 **plus undocumented extras**: timeframes (24h/7d/30d/custom), force-refresh, author-dedup, micro-batch LLM classification, thread-pool parallelism, CSV/JSON/HTML exports, print CSS | ✅ Exceeded |
| 88 tests passing | **95 passed** in 28s, 0 failures | ✅ (docs stale) |
| Layer separation (`config` → `core` → `ui`) | Verified by grep: zero `streamlit` imports in `core/`; zero `requests`/`openai` in `ui/`; provider strings only in `config/settings.py` defaults | ✅ Clean |
| `.env.example` exists | **File does not exist** — README step 4 (`cp .env.example .env`) fails for every new user | ❌ Broken |
| Version-controlled repo | **No `.git` directory exists** — nothing is committed anywhere; GitHub deployment path impossible until initialized | ❌ Missing |
| Cached data auto-purges after 15 min (`ARCHITECTURE.md` §7) | Expired rows are **never deleted** — `data/chirpsieve.db` currently holds 26 expired result sets containing full tweet text, authors, scores | ❌ Privacy claim false |
| TwtAPI free tier 300 calls/mo, Basic $15, Plus $40 | Confirmed live on twtapi.com: Free $0 (300/mo, 100/hr), Basic $15 (50k/mo), Plus $40 (150k/mo) | ✅ Accurate |
| ~$0.006–0.01 LLM cost/search (gpt-4o-mini @ $0.15/$0.60 per M tokens) | Arithmetic checks out (~20K input + few K output tokens per search incl. batching) | ✅ Plausible |
| `RELEVANCE_SCORE_MEDIUM = 40` (docs) | Code says **30** (`settings.py:32`) | ⚠️ Drift |
| TwtAPI base URL `https://api.twtapi.com/twitter/search` (docs ×3) | Code uses `https://www.twtapi.com/api-proxy/api/v1/twitter/Search` (`settings.py:25`) | ⚠️ Drift |

---

## 3. Technical Findings

### P0 — Correctness / trust

| # | Finding | Location | Impact |
|---|---|---|---|
| P0-1 | **Cache key omits `service_description`.** Key = `prompt\|tf:…\|s:…\|u:…` only. Same prompt searched with a different "What do you sell?" within 15 min returns leads scored for the *previous* service. | `core/query_processor.py:179` | Users get wrong-ranked leads silently; the feature that defines the product (per-service scoring) is bypassed |
| P0-2 | **Privacy purge doesn't exist.** Expired `search_cache` rows are never deleted (only overwritten per identical key). Docs promise auto-purge in 15 min; DB accumulates tweet content indefinitely on disk. | `core/cache_manager.py` (no DELETE anywhere) | Contradicts stated data-privacy rule §7.2; liability if shown to clients |
| P0-3 | **Docs/tests claim failed classifications are excluded; they're included.** Irrelevant/spam-marked tweets stay in results penalized −50 (clamp ≥ 0). Test `test_classification_failure_excludes_tweet` actually asserts `len(results)==1`. Default slider (30) hides them, but slider→0 exposes raw noise; docs §Phase 9 say "excluded". | `core/intent_classifier.py:320-324`, `tests/test_integration.py:210-212` | Spec-behavior mismatch; misleading test name |

### P1 — Repo & deployment blockers

| # | Finding | Impact |
|---|---|---|
| P1-1 | `.env.example` missing while referenced by README ×3 and SETUP_GUIDE | Onboarding is broken for anyone but you |
| P1-2 | No git repository at all | No history, no backup, no deploy path (plan targets Streamlit Cloud via GitHub) |
| P1-3 | Streamlit Community Cloud has an **ephemeral filesystem** — `data/chirpsieve.db` (saved_leads!) is wiped on every restart/redeploy. Plan never addresses persistence | Saved leads silently vanish in production |

### P2 — Quality / robustness

- **Production code imports test machinery**: `from unittest.mock import MagicMock` and `isinstance(classify_tweet, MagicMock)` branching inside `classify_tweets_batch` (`core/intent_classifier.py:149-165`). Tests should adapt to prod code, never the reverse. Fix: inject the classify function as a parameter.
- **Pre-filter was gutted but its corpse remains**: `NEGATIVE_SIGNALS` and `MIN_CONTENT_LENGTH` are defined and never used; `pre_filter()` now only drops empty strings (`intent_classifier.py:50-61`). Consequence: every fetched tweet now costs an LLM call (batched, but still ~2× the design volume), and `ARCHITECTURE.md §4.3` no longer matches reality.
- **CSV formula injection** unmitigated — tweet content beginning with `=`, `+`, `-`, `@` can execute in Excel (`_tweets_to_csv`). Standard fix: prefix dangerous leading chars with `'`.
- **HTML report injects `tweet_url` unescaped** into an href (`components.py:172`) — URL comes from the remote API; escape it like everything else.
- **Timestamp fallback poisons recency logic**: `_parse_created_at` returns `now()` on unparseable dates (`twitter_fetcher.py:263`) — a malformed tweet looks brand-new in sort/dedup and can stop pagination early.
- **SQLite concurrency**: connections open per call with no `busy_timeout`/WAL; the new ThreadPoolExecutor batches + Streamlit reruns can produce sporadic `database is locked`.
- **Errors indistinguishable from empty**: auth failure, rate limit, and "genuinely no leads" all surface as the same "No relevant tweets found" info box. A lead-gen tool must tell the user their API key is dead.
- Sidebar `.env` writing (`set_key`) will fail on read-only cloud filesystems — fine locally, but needs a graceful message + `st.secrets` story for deployment.

### P3 — Nits

- JSON-fence-stripping logic duplicated 3× (query_processor, intent_classifier ×2) → extract one helper.
- Mid-file imports (`re`, `json`, `datetime`, `concurrent.futures`, `unittest.mock`) scattered below functions.
- Fake browser User-Agent header on the OpenAI client (`query_processor.py:42-44`) does nothing useful for API calls — remove or document why it exists.
- `BOT_SIGNALS` is an empty placeholder list kept "for documentation".

### What's genuinely good

- **Normalization layer is excellent** — defensively traversing Twitter's nested GraphQL payloads across key variants (`legacy`/`core`/`user_results`…) with per-record skip-on-error is exactly right for an unofficial source that will change shape without notice.
- **Micro-batching + thread pool** (8 tweets/call, ≤3 workers) cuts LLM calls ~85% — smart, practical rate-limit engineering.
- **Author + fingerprint dedup** (max 1 tweet/author, template-spam collapse) directly improves feed quality.
- **XSS discipline in cards** — every interpolated field is `html.escape()`d before `unsafe_allow_html`.
- Timeframe-aware pagination ceilings, force-refresh, and multi-format exports are thoughtful user-facing additions well beyond the original plan.

---

## 4. External Landscape

### 4.1 The TwtAPI dependency — verdict: **medium-high vendor risk, low direct legal risk**

- **Live and operating**, with self-serve pricing matching the plan exactly (Free 300 calls/mo → Basic $15 → Plus $40).
- Its own marketing positions it as "get public X data without maintaining fragile scrapers," and the endpoint your code hits literally contains `api-proxy` — i.e., it proxies scraped Twitter GraphQL sessions. That means:
  - **Continuity risk sits upstream**: when X changes its internals or cracks down, TwtAPI breaks and ChirpSieve returns `[]` with no fallback (a deliberate single-source decision recorded in `docs/PROJECT_DECISIONS.md`). Acceptable for v1; unacceptable for paying customers without a status page/error surfacing.
  - **The legal exposure of scraping belongs mostly to TwtAPI**, not to you as an API customer — but "we display scraped data resold via proxy" is still a choice to make consciously.
- Precedent cuts in your favor: *X Corp v. Bright Data* (N.D. Cal., dismissed July 2024) rejected X's contract and copyright claims over scraping-and-reselling **public** data. Practical mitigations for ChirpSieve: store/echo tweet IDs + link-outs where possible, keep displayed metadata minimal, make the 15-min TTL real (fix P0-2), and never persist more than the user explicitly saves.

### 4.2 Competitive position

| Tool | Price ballpark | What it does | Intent-based buyer detection? |
|---|---|---|---|
| Tweet Hunter | ~$49/mo | X content creation + audience growth | ❌ |
| Taplio (same team) | ~$49–65/mo | LinkedIn growth | ❌ |
| Brand24 / Mention | ~$79–299/mo | Generic mention monitoring/alerting | Partial (keyword-level) |
| Enterprise listening (Sprout, Meltwater) | $999+/mo | Broad listening + analytics | Partial |
| **ChirpSieve's niche** | **$0–40/mo achievable** | Plain-English → search → per-*your-service* intent scoring | ✅ Core feature |

**Takeaway:** nobody owns "type what you sell, get ranked buyers-with-reasons from X" at indie pricing. Three realistic differentiators: (1) per-service composite scoring (once P0-1 is fixed), (2) the 💡 AI Note explaining *why* each lead matters — sales-call framing competitors don't offer, (3) cost engineering (batching + caching) enabling a profitable low price point.

### 4.3 Cost model — validated

gpt-4o-mini at $0.15/M input + $0.60/M output: one search ≈ 1 extraction call + ~50 tweets ÷ 8-per-batch ≈ 7 batch calls ≈ ~20K tokens ≈ **$0.004–0.01** — consistent with the documented estimate. Groq's `llama-3.3-70b-versatile` would undercut it further; Ollama makes marginal cost zero. The business math works at $15/mo retail.

---

## 5. Prioritized Recommendations

1. **Fix the cache key** — include a hash of `service_description` (`query_processor.py:179`). One line; restores the core value proposition.
2. **Make the purge real** — delete expired rows opportunistically on `initialize_db()`/read (or `DELETE FROM search_cache WHERE expires_at < now` on every write). Required for the privacy claim to be true.
3. **Repo hygiene day**: create `.env.example` (4 keys per PROJECT_DECISIONS), `git init` + initial commit + GitHub push, regenerate README screenshots into `docs/img/`.
4. **Decide exclusion semantics** — either filter `is_spam` tweets out of `classify_and_score` return (matches spec) or update docs + rename the misleading integration test.
5. **Evict test machinery from production** — replace the `MagicMock` sniffing with an optional `classifier_fn` parameter defaulting to `classify_tweet`.
6. **Surface errors distinctly** — return a result object or raise typed exceptions so the UI can say "TwtAPI key invalid" vs "0 leads found".
7. **Restore or bury the pre-filter** — reinstate cheap heuristics before the LLM (cost halving), or delete `NEGATIVE_SIGNALS` and amend ARCHITECTURE §4.3.
8. **Export hardening** — CSV formula-injection guard; escape `tweet_url` in the HTML report.
9. **Deployment reality check** — for Streamlit Cloud: expect cache wipe, move `DB_PATH` awareness into docs, add `st.secrets` support so keys work without `.env`.
10. **Docs reconciliation pass** — TwtAPI URL, score threshold 30 vs 40, test count 95, and document all the post-plan features (timeframes, exports, dedup) that currently exist only in code.

*Sources consulted for §4: twtapi.com (live pricing page), DuckDuckGo-indexed coverage of X Corp v. Bright Data (pearlcohen.com, natlawreview.com, courthousenews.com, skadden.com), competitor pricing pages (xpatla.com, bulkpublishing.com, voicemoat.com), OpenAI pricing listings.*

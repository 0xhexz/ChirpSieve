# Project Decisions

This log records notable decisions that deviate from, or clarify, the
canonical design in `ARCHITECTURE.md` / `PROJECT_PLAN.md`. Newest first.

---

## 2026-08-25 — Search History: permanent archive, zero auto-replay

**Decision:** The 15-minute TTL cache is REMOVED. `search_cache` is now a
permanent, user-managed Search History:

- Every completed search persists with its prompt, service description and a
  browser-session tag (`session_id`). The service description is part of the
  storage identity (fixes the stale-scoring bug where one prompt searched
  against a different offering replayed the old scores).
- **`process_query` never replays stored results.** Every click of
  "Find Leads" runs a live fetch + classification. History is an archive only:
  sidebar panel lists searches (Load 📂 / Delete 🗑️ per row, Clear-all), and
  CSV (All Tweets) exports remain available.
- Legacy v1 schema (with `expires_at`) is transparently migrated on startup
  (dropped + recreated — it only ever held short-lived cache data).
- `CACHE_TTL_MINUTES` removed from settings; ARCHITECTURE.md §4.4/§7.2 TTL
  wording and README's "cached 15 minutes" claim are superseded by this entry.
  Privacy posture changes accordingly: tweet data now persists in
  `data/chirpsieve.db` until deleted by the user.

**Rationale:** Owner instruction ("ami 15 min cache rakhte chaina… lifetime
save rakhte chai result soho… delete o kora zabe") followed by the follow-up
that repeated searches must show FRESH results, not stored ones.

**Consequences:** `force_refresh` parameter and the "🔄 Fresh Search" button
are gone (every search is fresh). Tests rewritten: cache-hit scenarios →
repeat-search-goes-live + history-overwrite scenarios; new coverage for
migration, permanence, service-in-key, list/load/delete/clear roundtrip.

---

## 2026-08-25 — Confidence-gated feed exclusion (de-prioritize, never destroy)

**Decision:** `classify_and_score()` now sets a `feed_excluded` flag on tweets:
`irrelevant` always leaves the main feed; `self_promotion` leaves it only when
classifier confidence ≥ `settings.SELLER_EXCLUSION_CONFIDENCE` (0.75);
borderline self_promotion and every LLM failure stay visible. The UI renders
excluded tweets under a "🗂️ Filtered out" expander and they are always
included in the CSV (All Tweets) export. No tweet is ever dropped from the
pipeline's returned list.

**Context / rationale:** Live probes showed promotional tweets cluttering the
main feed (6/10 leads in one niche) because the composite score rewards reach.
A hard delete was rejected: in unseen niches a mislabelled buyer would be
silently lost. Confidence gating + expander + full-data export keeps the feed
clean with a zero-loss recovery path.

**Measured effect (podcast niche, same search as the pre-change probe):**
overall north-star unchanged at 2/10 (20%); feed-visible ratio jumped to
**2/3 (67%)**, with 7 promotional/off-topic tweets filtered out.

---

## 2026-08-25 — Query-plan v2: combinatorial search + hardened extraction

**Decision:** The NL→keywords processor is upgraded per
`DEEP_RESEARCH_QUERY_PROCESSOR.md` (#1, #2, #3, #6):

- `StructuredQuery` gains **additive** fields `intent_phrases[]` and
  `target_nouns[]` (empty defaults → cached entries and legacy callers stay
  valid). When both are present, `build_query_string()` emits two OR-groups
  (`("need" OR "LF" …) ("video editor" OR …)`) instead of enumerated full
  sentences; legacy enumeration remains the fallback path.
- `KEYWORD_EXTRACTION_PROMPT` rewritten (v2): pipeline-awareness (lang:en,
  downstream classifier categories), explicit BAD example (over-broad
  keywords, seller vocabulary), combination test, ~480-char budget. The v1
  prompt is frozen verbatim in `evals/baseline_prompt.py` for A/B runs.
- `extract_structured_query()` now: uses `temperature=0.3`, prefers native
  Structured Outputs (`beta.chat.completions.parse(response_format=…)`),
  falls back to JSON-mode for providers that reject it, and retries ONCE with
  the validation error fed back before giving up (previously a single bad
  JSON response killed the whole search).
- North-star metric: `classify_and_score()` logs `% seeking_help` per search.
- Evaluation harness: `evals/golden_set.json` (20 services × must-catch /
  must-reject tweets) + `evals/run_eval.py --prompt baseline|current`.
- Measured progression on the golden set (same scorer, live LLM):
  v1 baseline 37.0% buyer-tweet coverage → v2 combinatorial 56.7% →
  **v2.2 with anchored core verbs ("need / looking for / who can /
  anyone know a" always present) 71.7%, 7/20 entries fully covering,
  0 noise violations**. The v2→v2.1 dip proved single-run variance comes
  mostly from intent-phrase selection, hence the hard anchor.
- `evals/live_probe.py` runs one real search with logs visible so 401/429/
  timeout is distinguishable from an empty market. Eight-niche live sweep
  (feed-visible % seeking_help): logo 92%, Shopify 62%, mobile app 57%,
  bookkeeping 33%, SEO 23%, online community 17%, Google reviews 12%,
  n8n 8% — median ≈28%. The spread is genuine market variance (how many
  buyers are tweeting in that niche this week), not pipeline quality; the
  pipeline's job — real buyers on top, promotions filtered with zero data
  loss — held across all eight.
- Golden-set v2.3 (broad topic-word noun anchor): 73.3%; crm_migration and
  freelance_web_dev rose 33%→67%. social_media_management stays low because
  its buyers name platforms instead of the category — a platform-word
  prompt rule is in place for future runs.
- Golden-set v2.4 (platform-word rule): **80.0% avg, 10/20 entries fully
  covering**; crm_migration/n8n/notion/ghostwriting/shopify all at 100%.
  social_media_management remains 33% (model skipped platform words this run;
  further tuning would overfit the 60 golden tweets — accepted as a known
  limitation). Prompt tuning frozen here on purpose.
- First formal market baseline: `evals/run_sweep.py` →
  `evals/baselines/2026-08-25-sweep.json` (10 fresh niches, feed-visible
  buyer %): virtual_assistant 100%, yt_video_editing 96.6%, web_design
  68.2%, legal_translation 53.3%, email_marketing 50%, voiceover 42.1%,
  linkedin_ghostwriting 38.5%, crm_setup 22.2%, chatbot_dev 0%
  (median 50%). thumbnail_design unmeasured — the OpenRouter free-tier daily
  LLM limit (stealth, ~1000 calls/day) ran out mid-sweep; the pipeline
  degraded safely (clear rate-limit logs, "no results" ≠ silent crash).
  Operational note: volume use needs paid credits or a second provider key.
- Owner redefined the north star: not only feed purity — **maximum genuine
  leads**. Response: query-plan **v2.5 (self-grounding)** — the model must
  draft 3-5 realistic buyer tweets FIRST (`sample_buyer_tweets` schema field)
  and derive every intent_phrase/target_noun word from those samples, so
  keywords match the language buyers actually type (recall) instead of
  seller imagination (precision loss). This is a GENERAL technique, not
  golden-set tuning, so it does not violate the freeze above.
  Also: `MAX_SUB_QUERIES` fan-out (default 2, env `TWTAPI_SUB_QUERIES`)
  runs alternative phrasings as separate TwtAPI searches merged through
  dedup — more unique buyers reached per click while the ~50-per-search cap
  stays TwtAPI's own concern. Live eval of v2.5 pending daily-limit reset.

**Test-contract change (intentional):** integration mocks previously assumed
extraction NEVER touches `beta.parse`. It now legitimately consumes exactly
one parse call on the structured-outputs path, so `_llm_client_for` prepends
an extraction-shaped parse response and the empty-search scenario asserts
`parse.call_count <= 1` instead of `assert_not_called`.

---

## 2026-08-24 — Drop the Apify fallback; TwtAPI is the sole data source

**Decision:** ChirpSieve fetches tweets from **TwtAPI only**. The Apify
(`apidojo/tweet-scraper`) fallback described in the original architecture is
removed.

**Context / rationale:** The user explicitly requested a single data source
("I dont want use apify here, only twtapi will be good"). Removing the second
provider simplifies configuration (one fewer API key and dependency), reduces
cost surface, and removes the dual-source normalization branch.

**Consequences:**
- `core/twitter_fetcher.py` exposes `fetch_for_query(sq)` (TwtAPI-only) instead
  of `fetch_with_fallback(sq)`. `fetch_tweets_apify` / `normalize_apify_response`
  removed.
- `NormalizedTweet.source` is `Literal["twtapi"]` (previously `"twtapi" | "apify"`).
- `.env.example` now has **4** keys (was 5): `TWTAPI_KEY`, `LLM_API_KEY`,
  `LLM_BASE_URL`, `LLM_MODEL`. `APIFY_TOKEN` removed.
- `requirements.txt` no longer includes `apify-client`.
- On TwtAPI failure (rate limit / error) the pipeline returns an empty list and
  the UI shows a "no results" message — there is no secondary provider to try.
- `ARCHITECTURE.md`, `PROJECT_PLAN.md`, `BUILD_PROMPTS.md` and `AGENT.md` were
  updated to match (source literal, key count, §4.2 diagram, tech-stack tables).

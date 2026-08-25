# 🔬 Deep Research #2 — Natural-Language → Keywords Processor

**Scope:** `KEYWORD_EXTRACTION_PROMPT` (`config/prompts.py`) → `extract_structured_query()` / `get_llm_client()` (`core/query_processor.py`) → `build_query_string()` (`core/twitter_fetcher.py`). How to raise this component from "works" to high-quality.
**Fact base:** TwtAPI Search docs confirm the raw `q` string goes straight to X's search engine — quoted phrases, `OR` groups, parentheses, `-term`, `lang:`, `type=Latest` all pass through. Anything X advanced search understands, we can use.

---

## 1. How it works today

```
user prompt ──► KEYWORD_EXTRACTION_PROMPT (few-shot, JSON-only)
              ──► gpt-4o-mini, response_format={"type":"json_object"}
              ──► manual fence-stripping + brace-slicing → json.loads
              ──► StructuredQuery{ keywords, alternative_queries[3-5],
                                   hashtags[], exclude_terms[], intent_description }
              ──► build_query_string():  (kw OR alt1 OR … ) -giveaway … since:… -is:retweet lang:en
              ──► ONE TwtAPI search with that single OR-megaquery
```

### Quality scorecard

| Dimension | Grade | Why |
|---|---|---|
| Phrase diversity | 🟢 Good | Prompt already generates hiring/question/slang variants (LF, ISO, recs) |
| Spam guardrails | 🟢 Good | Exclude list limited to true spam words; protects buyer vocabulary |
| Hashtag discipline | 🟢 Good | Correctly avoids `#design`-style AND-traps |
| **Query architecture** | 🟠 Weak | Enumerates full phrases instead of combining slots → recall ceiling + long queries |
| **Precision controls** | 🔴 Missing | No link-spam filter, no way to down-weight past-tense/self-congratulation noise before LLM spend |
| **Robustness** | 🟠 Weak | One malformed JSON = entire search dies (`return None`); no retry-with-feedback |
| **Determinism** | 🟠 Weak | No temperature set → defaults to 1.0; same prompt can yield different query plans |
| **Parsing** | 🟡 Fragile | Hand-rolled fence-stripping when native Structured Outputs are already used elsewhere in this codebase (`beta.chat.completions.parse` for TweetAnalysis) |
| **Verifiability** | 🔴 None | No eval set; you can't know if a prompt edit helped or hurt |

---

## 2. The core insight: stop enumerating phrases, start combining slots

Today the LLM must pre-enumerate every combination as a full phrase:

> `("looking for video editor" OR "hiring video editor" OR "who can edit video" OR "recs for video editor" OR "LF video editor")`

Two problems:
1. **Recall ceiling** — every real-world phrasing not in the list is invisible ("need an editor for my pod", "my editor ghosted me, anyone?", "ISO editor").
2. **Dilution** — X treats each OR arm independently; long chains return noisier result sets and push against query-length limits (~500 chars is the safe budget).

The X search grammar supports **two-axis grouping**, which is exactly what human recruiters type manually:

```
("looking for" OR "need" OR "hiring" OR "LF" OR "ISO" OR "recs" OR "who can")
("video editor" OR "video editing")
lang:en -is:retweet
```

~15 combinations from ~9 tokens of LLM output instead of 15 enumerated sentences. Shorter prompt output, bigger recall, easier to reason about. This is the single highest-leverage change available.

---

## 3. Upgrade Blueprint

### Level 1 — Prompt & call hygiene *(no schema change, low risk)*

1. **Set determinism**: `temperature=0.3` on the extraction call. Query planning is a task, not a creative writing exercise.
2. **Use native Structured Outputs**: replace the `json_object` + fence-stripping path with `client.beta.chat.completions.parse(response_format=StructuredQuery)` — the codebase already trusts this mechanism for `TweetAnalysis`; reuse `_clean_json_str` only as fallback.
3. **Retry-with-feedback**: on `pydantic.ValidationError`, re-call once with the validation error appended ("Your JSON failed validation: … Return corrected JSON."). Today one bad parse kills the whole search.
4. **Add a negative example to the prompt** — teach what *not* to emit:
   > Bad: `"keywords": "video editor"` alone — matches everyone *talking about* editors, not buyers.
5. **Tell the model about the pipeline**: state that tweets are filtered to `lang:en` and later scored by an intent classifier whose categories are `seeking_help / self_promotion / general_discussion / irrelevant`. A generator that knows its consumer produces better-shaped output.
6. **Cap the final query**: instruct ≤ ~480 characters total; `build_query_string` should hard-truncate defensively.

### Level 2 — Combinatorial query plan *(small schema extension)*

Extend `StructuredQuery` (additive, backward-compatible defaults):

```python
class StructuredQuery(BaseModel):
    # ...existing fields stay...
    intent_phrases: list[str] = []   # buyer-intent verbs: ["looking for", "need", "LF", "ISO", ...]
    target_nouns:   list[str] = []   # what buyers call it: ["video editor", "video editing"]
    sub_queries:    list[str] = []   # optional ready-made alternate searches (≤3)
```

New prompt contract (v2 skeleton):

```
Produce a Twitter/X search PLAN for finding people actively trying to HIRE:
{
  "reasoning": "<1-2 sentences analyzing how buyers phrase this need>",
  "keywords": "<best single high-intent phrase>",
  "intent_phrases": [4-8 SHORT buyer-intent verbs/questions, e.g. "looking for",
      "need", "hiring", "who can", "recommendations", "LF", "ISO", "anyone know a"],
  "target_nouns": [1-4 nouns/phrases buyers use for the ROLE or SERVICE,
      e.g. "video editor", "podcast editor"],
  "alternative_queries": ["2-3 complete fallback searches if the combo fails"],
  "hashtags": [],                       // keep [] unless industry-mandatory
  "exclude_terms": ["giveaway","airdrop","whitelist","nft","bot"],
  "intent_description": "<ideal buyer profile>"
}
RULES:
- intent_phrases × target_nouns must read naturally when combined.
- Every phrase 2-4 words. English only (tweets are lang:en-filtered).
- NEVER include seller-side words (portfolio, rates, hire ME, commission open).
- Total final query will be capped near 480 chars — keep lists tight.
```

And `build_query_string()` gains one branch:

```python
if sq.intent_phrases and sq.target_nouns:
    verbs  = "(" + " OR ".join(f'"{v}"' for v in sq.intent_phrases[:8]) + ")"
    nouns  = "(" + " OR ".join(f'"{n}"' for n in sq.target_nouns[:4]) + ")"
    parts += [verbs, nouns]
else:
    ...  # legacy enumeration path stays for cached entries/tests
```

Plus two operator upgrades while you're there:
- Append **`-filter:links`** (test on TwtAPI first) — link-heavy posts are overwhelmingly self-promo; cutting them before classification saves LLM calls.
- Do **not** add `-filter:replies`: buyer intent frequently lives *inside replies* ("I need one of these, who did you use?"). Keep replies in.

### Level 3 — Execute sub-queries, merge with existing dedup

Instead of betting everything on one mega-query, run the primary combo query plus up to 2 `alternative_queries` as separate TwtAPI calls (Basic tier: 50k calls/mo makes this nearly free), then let the **already-built** `deduplicate_and_sort_tweets()` collapse overlaps by author/fingerprint. Per-pattern recall goes up; a single degenerate pattern can no longer zero out a whole search.

```python
def fetch_for_query(sq) -> list[NormalizedTweet]:
    candidates = [build_query_string(sq)] + [f"{alt} -is:retweet lang:en"
                 for alt in sq.alternative_queries[:2]]
    raw = []
    for q in candidates:
        raw.extend(fetch_tweets_twtapi(q, since_date=sq.since_date, ...))
    return deduplicate_and_sort_tweets(normalize_twtapi_response(raw), ...)
```

### Level 4 — Close the loop with evaluation (this is what makes it "high shot")

Without measurement, every prompt edit is vibes. Minimal harness:

1. **Golden set**: 20–30 realistic service descriptions (podcast editing, CRM migration, n8n automation…), each with 3–5 hand-written tweets that MUST be caught and 3 that must NOT (sellers, past-tense bragging).
2. **Offline check** (no API cost): for each entry, assert generated plan's phrase coverage — does some combination of `intent_phrases × target_nouns` appear in the must-catch tweets?
3. **Live north-star metric**: log `% of fetched tweets classified seeking_help` per search (you already persist results — derive it). If prompt v2 raises this from, say, 8% → 20%, it's a win; track it in the sidebar Usage panel.
4. **Regression rule**: never ship a prompt change without the golden set diff attached to the commit message.

---

## 4. Before / after example

Input: *"people asking for help editing their podcast"*

**Today:** `( "need podcast editor" OR "looking for podcast editor" OR "hiring podcast editor" OR "who can edit podcast" OR "recs for podcast editor" OR "LF podcast editor" ) -giveaway -airdrop -whitelist -nft -bot since:2026-08-18 -is:retweet lang:en`
→ 6 fixed phrases; misses "editor for my pod", "my podcast needs an editor", non-native phrasings.

**v2:** `( "looking for" OR "need" OR "who can" OR "recs" OR "LF" OR "ISO" OR "anyone know a" ) ( "podcast editor" OR "edit my podcast" OR "podcast editing" ) -giveaway -airdrop -whitelist -nft -bot since:2026-08-18 -is:retweet lang:en`
→ 21 natural combinations from shorter LLM output; catches phrasings nobody enumerated.

---

## 5. Priority order

| # | Change | Effort | Expected payoff |
|---|---|---|---|
| 1 | temperature 0.3 + native structured outputs + retry-with-feedback | ~30 min | Ends random parse failures & plan drift |
| 2 | Negative example + pipeline-awareness in prompt | ~30 min | Fewer seller/noise arms in queries |
| 3 | `intent_phrases × target_nouns` combinatorial schema + builder branch | half day | Biggest recall jump; shorter queries |
| 4 | Multi-sub-query fetch + existing dedup | ~1 hr | Recall insurance, near-zero cost |
| 5 | `-filter:links` test & adoption; golden-set eval harness | 1 day | Measurable, compounding quality |

**One caution:** keep the legacy `alternative_queries` path working (cached entries and 60+ existing tests depend on the old shape) — additive fields with defaults, new behavior behind presence-check, exactly as sketched above.

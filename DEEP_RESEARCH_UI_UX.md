# Deep Research: ChirpSieve Frontend (UI/UX) Audit & Improvement Plan

**Date:** 2026-08-26 · **Scope:** `app.py`, `ui/*`, `.streamlit/*` ONLY — zero
backend edits proposed or made. Every recommendation below is achievable with
existing backend APIs (`process_query`, `cache_manager.*`) called differently,
or with pure presentation changes.

---

## 1. Current State Map

```
Sidebar                    Main column
─────────                  ────────────────────────────────────────
📊 Usage Stats             🎯 Title + tagline
🕘 Search History          🔎 Search input
   (load/delete/clear)     💬 "What do you sell?" input
                           📅 Timeframe select (24h/7d/30d/custom)
                           [🔍 Find Leads]  ← ~2 min spinner
                           ────────────────────────────────────
                           🎯 Showing N leads (full accounting)
                           📥 Export ×4 (CSV×2/JSON/HTML)
                           Tweet cards (score badge, AI note, X link)
                           🗂️ Hidden expander (filtered tweets)
```

## 2. Scores by Dimension

| Dimension | Grade | Evidence |
|---|---|---|
| Visual consistency | **A−** | Dark theme coherent, tier colors systematic, print CSS excellent |
| Trust & transparency | **B+** | Full accounting header, AI Note per card, hidden-expander philosophy |
| Information hierarchy | **B** | Score-first cards work; intent label missing |
| Workflow efficiency | **B−** | Good exports; no per-lead actions; history unsearchable |
| Loading feedback | **C−** | ONE static spinner for a 2-minute operation |
| Error handling | **D+** | Auth failure and genuinely-empty market look IDENTICAL to user |
| Empty/onboarding state | **C** | First-run screen = bare form, zero guidance |
| Accessibility | **B−** | Muted contrast ~4:1, emoji-only semantics, no aria landmarks |
| Mobile | **B (untested)** | Streamlit columns collapse natively; cards fluid |

**Overall: B** — solid bones (the honesty features are rare), held back by
feedback and error-path gaps.

## 3. Findings — by severity

### 🔴 P0 — hurts daily use

1. **The blind 2-minute spinner.** One static "Searching…" while extraction →
   fetch → classification run. Users refresh mid-search and lose everything.
   *Fix (UI-layer only):* `app.py` orchestrates the EXISTING pipeline steps
   (`extract_structured_query` → `fetch_for_query` → `classify_and_score`)
   inside an `st.status()` block that updates live: "🧠 Understanding your
   niche… ✓ plan ready" → "📡 Searching X… 54 raw tweets" → "⚖️ Scoring…
   32/50 done". Same backend functions, zero core edits. Biggest single
   perceived-speed win available.
2. **Clear ALL history has no confirmation.** One accidental click erases the
   permanent archive. *Fix:* two-step button ("Sure? Click again") — pure UI.
3. **Errors masquerade as 'no results'.** Bad API key → "No relevant tweets
   found. Try a different prompt." Misleading. *Fix:* wrap the orchestrated
   stages in try/except at app level and show distinct error states. (Full
   fidelity would need backend error codes later — noted, not done.)

### 🟡 P1 — clear value, low risk

4. **Dead feature: `saved_leads` table has NO UI.** Backend stores starred
   leads; frontend never uses it. *Fix:* ⭐ button on each card +
   "⭐ Saved Leads" viewer in sidebar — wires existing `save_lead` /
   `get_saved_leads`. Turns a tool into a CRM-lite.
5. **Cards don't show intent.** Score badge exists but `seeking_help` vs
   general_discussion invisible. Add a small intent chip next to score.
6. **First-run emptiness.** No examples, no explanation. *Fix:* 3 clickable
   example-prompt chips below the form when no search yet.
7. **History panel scales poorly.** No filter box, silently capped at 15 rows.
   *Fix:* `st.text_input` filter + "showing 15 of N" caption.
8. **Missing 90d timeframe.** Timing test proved wider windows find more buyers
   in thin niches; UI can't express it.
9. **Custom-date validation absent** (From > To accepted silently).

### 🟢 P2 — polish

10. Usage Stats is nearly useless now ("Last source: Live" always). Replace
    with lifetime counters from `list_searches()` (total searches, total leads,
    last search time).
11. Near-duplicate tweets clutter feed (same text, different authors — seen in
    resume niche). Optional "collapse duplicates" toggle (presentation filter).
12. Export tip paragraph is wordy; move into expander.
13. Muted text contrast (#8a8aa5) borderline; bump one step for WCAG AA.
14. After clicking Find Leads, results render below the fold — consider
    anchoring/scroll hint.

### 🔵 P3 — future vision

15. Lead-status workflow (New → Contacted → Won) per saved lead — becomes a
    real mini-CRM; storage already exists to extend safely LATER (needs backend
    then — flagged only).
16. Charts: intent-mix bar chart per search (pure aggregation of session data).
17. Light/dark toggle via `.streamlit/config.toml` theme variants.

## 4. Recommended Execution Order

| Wave | Items | Effort | Impact |
|---|---|---|---|
| 1 (now) | #2 confirm, #5 intent chip, #6 examples, #7 history filter, #8 90d, #9 date validation, #10 stats upgrade | ~2h | Daily-use quality |
| 2 (next) | #1 staged progress, #3 error states, #4 star/save leads | ~3h | Transforms feel of the app |
| 3 (later) | #11–14 polish, #16 charts | ~2h | Shine |

## 5. Non-Goals (this research)

No `core/` or `config/` file is touched in Waves 1–2. The only backend-adjacent
note (#15) is explicitly deferred and flagged.

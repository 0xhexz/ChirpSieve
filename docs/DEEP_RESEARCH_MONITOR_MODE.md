# 🔬 Deep Research — Gap 1: Real-Time Monitoring ("Monitor" mode)

**Date:** 2026-08-27 · **Status:** ✅ **SHIPPED — superseded by the multi-monitor page.**
The owner then requested a dedicated **Monitoring page** (see §9 below), so the
single-search "monitor this search" bar was replaced by a full multi-monitor
system: `core/monitor_manager.py` (DB-backed lifecycle + refresh bookkeeping),
`core/telegram_bot.py` (instant per-tweet Telegram push), `ui/monitor_page.py`
(page with create/pause/resume/edit/delete + Telegram recipient management) and
a background engine fragment in `app.py::_monitor_engine` that refreshes due
monitors on every page. §1–§8 below remain the research/design record; §9
documents the shipped superset.
**Bounty requirement:** *"Monitor Twitter/X in real time for posts matching a given intent."*
**Owner decision to respect:** keyword mode = short keywords; full sentences → NL mode (no verb-stripping).

---

## 1. What "real-time monitoring" must deliver

| Bounty phrase | What the tool must do | ChirpSieve today |
|---|---|---|
| "Monitor Twitter/X" | Re-check the same search automatically over time | ❌ One-shot live search only |
| "in real time" | New matching posts appear without manual re-search | ❌ User must click "Re-run search" |
| "posts matching a given intent" | Same NL/keyword intent, re-scored | ✅ (on demand) |
| No auto-outreach | Review-only | ✅ |

**Honest framing:** ChirpSieve is a **live on-demand search**, not a monitor.
The bounty's "monitor in real time" is the one requirement still unmet.

---

## 2. Current architecture — the exact mechanism that exists

### 2.1 Search trigger (`app.py:305-339`)
```
click "Find leads" → running_search=True → st.rerun()
  → if running_search and inputs valid:
      cancel_evt = threading.Event()
      q = queue.Queue()
      Thread(_run_search_worker, args=(q, cancel_evt, prompt, service, tf, ...))
```

### 2.2 Live progress (`app.py:341-412`)
```
@st.fragment(run_every=1)  # ONLY this fragment survives today
def _live_panel():
    poll q every tick
    show st.status(...)
    on terminal ("done"/"cancelled"/"error"):
        running_search = False
        results = payload
        time.sleep(0.6); st.rerun(scope="app")
```

### 2.3 Worker (`app.py:95-116`)
```
_run_search_worker → process_query(prompt, service, tf, cs, ce, sid, progress=cb,
                                   cancel_check, structured_query=kw_sq)
                   → q.put(("done", res))
```

### 2.4 Feed (`app.py:414-431`)
Versioned container `feed_v{feed_version}` → `render_results_feed(results)`.
`feed_version` bumped on Load/New-Search to force clean DOM.

### 2.5 Cost of ONE search
- **TwtAPI:** 1 call + pagination pages (up to `_calculate_max_pages_for_timeframe`: 2-10)
- **LLM:** `extract_structured_query` (NL only) + batch classification of EVERY fetched tweet (~50)
  (pre-filter is gutted — `DEEP_RESEARCH_REPORT.md` P0-3: every tweet costs an LLM call)

---

## 3. Design options — deep trade-off

### Option A — Fragment-driven monitor (RECOMMENDED)
A persistent monitor bar, separate from `_live_panel`:

```
@st.fragment(run_every=5)
def _monitor_bar():
    show "🟢 Monitoring — refresh every N min · next in Xs · 🔔 K new"
    if time.time() >= next_run and not running_search:
        running_search = True; monitor_mode = True   # reuse existing flow!
    if st.button("Stop monitoring"): monitor_active = False
```

| Pro | Con |
|---|---|
| Reuses the EXACT existing worker + live-panel flow (no new machinery) | Streamlit fragment DOM bugs in this codebase's history |
| `run_every` gives true hands-free refresh | Fragment + full-page rerun interplay must be tested in a real browser |
| Only one extra fragment | Must guard overlap (tick while refresh running) |

### Option B — Background scheduler thread
A daemon thread loops `while monitor_active: sleep(N); process_query(...)`.

| Pro | Con |
|---|---|
| No fragment | `st.session_state` is NOT thread-safe; writes from a thread race the UI |
| Independent of reruns | UI only updates on a rerun — monitor results invisible until interaction |
| | Harder to cancel, harder to merge, harder to test |

**Verdict:** B is architecturally wrong for Streamlit. A is the fit.

### Option C — Server-side scheduled job (APScheduler etc.)
Real cron-style polling with its own store + push to UI.

| Pro | Con |
|---|---|
| True background | Huge: new process, new storage, websocket/poll push, auth |
| | Out of scope for a single-process Streamlit app |

**Verdict:** overkill for the bounty; A delivers the same user-visible value.

---

## 4. Recommended design (Option A) — full state machine

### 4.1 Session state
```python
monitor = {
    "active": bool,          # master switch
    "interval_s": int,       # 600 / 900 / 1800 / 3600 (default 1800)
    "next_run": float,       # epoch — when to fire the next refresh
    "seen_ids": set,         # tweet_ids already classified (LLM cost guard)
    "new_ids": set,          # tweet_ids from the LATEST refresh (NEW badge)
    "new_count": int,        # 🔔 counter since monitor start
}
```

### 4.2 Flow
```
Initial search completes (existing flow) → user clicks "Monitor this search"
  → monitor = {active:True, interval, next_run=now+interval, seen_ids={all ids},
               new_ids=set(), new_count=0}
  → st.rerun()

Monitor bar fragment (run_every=5):
  if not active: return
  if time.time() >= next_run and not running_search:
      running_search = True; monitor_mode = True     # fall into existing worker
  countdown display + "Stop monitoring"

Existing live panel runs the refresh (worker → process_query(skip_tweet_ids=seen_ids))
  on "done":
      new = payload
      seen_ids |= {t.id for t in new}
      new_ids = {t.id for t in new}
      new_count += len(new)
      results = dedup(new + old_results) sorted by recency desc
      if monitor_mode: monitor["next_run"] = now + interval; monitor_mode=False
      st.rerun()
```

### 4.3 The `skip_tweet_ids` cost guard (ESSENTIAL)
```python
# core/query_processor.py — after fetch, before classify:
if skip_tweet_ids:
    tweets = [t for t in tweets if t.tweet_id not in skip_tweet_ids]
```
Refresh **LLM-classifies only NEW tweets** — otherwise every refresh re-scores
all ~50 tweets (each refresh = full cost). This is the difference between a
viable monitor and a money printer.

### 4.4 Merge + NEW badge
- `new_ids` set → `render_results_feed(results, new_ids=...)` renders a
  `🆕 NEW` chip on those cards (no model/DB schema change).
- Merged feed = new tweets prepended, dedup by tweet_id, recency-sorted.

### 4.5 Persistence
- The initial search already `save_results(...)` → history entry exists.
- **Monitor refreshes do NOT auto-save** (would spam history). Star (⭐) individual leads instead.
- (Alternative: overwrite the same history row with the merged set via `INSERT OR REPLACE` — same key. Cheaper, keeps history fresh. **Open decision.**)

---

## 5. Cost model — per refresh & monthly

Assumptions: TwtAPI free 300 calls/mo, 100/hr · Basic $15 → 50k/mo.
LLM ≈ $0.004-0.01 per fresh search (DEEP_RESEARCH_REPORT.md §4).

| Interval | Refreshes/day | TwtAPI calls/mo (30d) | LLM/month* | Fits free tier? |
|---|---|---|---|---|
| 10 min | 144 | ~4,300 | ~$4-8 | ❌ no (need Basic) |
| 30 min | 48 | ~1,440 | ~$1.4-2.9 | ❌ no (Basic) |
| 60 min | 24 | ~720 | ~$0.7-1.4 | ❌ no (Basic) |
| 6 hours | 4 | ~120 | ~$0.12-0.24 | ✅ yes |
| 12 hours | 2 | ~60 | ~$0.06-0.12 | ✅ yes |

\* LLM counted only for NEW tweets when `skip_tweet_ids` is on — typically far
less than a full fresh search.

**Guardrails to ship:**
1. Default interval **30-60 min**; selectable 10/15/30/60/180/360.
2. Live estimate banner: "≈ N TwtAPI calls/month at this interval".
3. If the user appears on the free tier, warn once (no reliable way to query the
   plan — show a static note + link to twtapi.com/pricing).
4. `skip_tweet_ids` ON (default) — a toggle "Only score new tweets" (default ON).

---

## 6. Implementation plan

### Files & exact changes
| File | Change |
|---|---|
| `core/query_processor.py` | `process_query(..., skip_tweet_ids: set[str] \| None = None)` → filter after fetch, before classify |
| `app.py` | `_run_search_worker` → pass `skip_tweet_ids`; add `monitor` session state init; add `_monitor_bar` fragment; on "done" merge when `monitor_mode` |
| `ui/components.py` | `render_results_feed(results, new_ids=None)` → `🆕 NEW` chip |
| `ui/sidebar.py` | nothing (monitor lives on the search page) |

### Steps (ordered)
1. `skip_tweet_ids` in core + unit test (mock fetch → only unseen passed to classify).
2. Merge helper + `new_ids` → NEW chip + test.
3. Monitor bar fragment + state machine (start/stop/interval/countdown).
4. Cost guardrails banner.
5. Full suite (121 → ~127) + AppTest + **real-browser test** (fragment DOM risk).

### New tests
- `process_query(skip_tweet_ids=...)` returns only unseen, classifies only unseen.
- Merge dedup + recency sort.
- `render_results_feed(..., new_ids=...)` emits NEW chip.
- AppTest: monitor start/stop toggles, interval select, countdown.

---

## 7. Risks & mitigations

| Risk | Mitigation |
|---|---|
| **Fragment DOM bugs** (this codebase's history — all fragments except `_live_panel` were removed) | Ship behind a toggle; test in real browser; keep `_monitor_bar` minimal (no cards inside, only the bar); if it misbehaves → degrade to a "Refresh now" button + auto-rerun while the tab is open |
| Overlapping refreshes | `if not running_search` guard in the fragment |
| Monitor + manual search conflict | Starting a NEW manual search stops monitoring (clear intent) |
| Session reset (browser close) | Monitor is per-session — expected; document it |
| `save_results` spam | Don't auto-save refreshes (decision §4.5) |
| TwtAPI quota burn | Default 30-60 min + estimate banner + free-tier note |

---

## 8. Acceptance checklist (what "done" looks like in a browser)

- [ ] Run a search → click "Monitor this search"
- [ ] Bar shows "🟢 Monitoring — every 30 min · next refresh in 29:58"
- [ ] New tweet appears (posted during the window) → gets a 🆕 NEW chip, top of feed
- [ ] Old tweets keep their scores (no re-scoring visible)
- [ ] "Stop monitoring" halts; bar disappears
- [ ] No ghost buttons / no duplicate feed cards (fragment regression check)
- [ ] Cost estimate banner visible

---

## 9. Shipped superset — Multi-Monitor page + Telegram (owner request)

The single-search monitor bar was replaced by a full monitoring system:

**Page (sidebar → 🛰️ Monitoring):**
- Overview metrics: running / paused / 🔔 new leads / aggregate TwtAPI calls-per-month.
- **➕ New Monitoring** opens a create form (name, NL-or-Keywords, prompt, service,
  timeframe, interval 10 min–12 h, Telegram toggle).
- Each monitor card: status (🟢/⏸), interval, live next-refresh countdown, 🔔 new
  count, 📡 TG state, plus **Pause / Resume / Edit / Delete / View feed** buttons.
- **View feed** loads the latest new tweets into the normal search feed (🆕 badge).
- **Telegram settings**: add/remove recipients (chat ids) from the UI; only the
  bot TOKEN lives in the environment (`TG_BOT_TOKEN`).

**Engine (`app.py::_monitor_engine`):** a `run_every=5` fragment rendered on EVERY
page spawns a refresh thread for each due monitor (active, not paused, not already
in flight) and drains finished/stale entries. It skips itself while a manual search
is running (live-panel owns that window). Monitor refreshes reuse `_run_search_worker`
with `skip_tweet_ids=seen_ids` (score only new) + `save=False` (never touch history).

**Persistence (`core/monitor_manager.py` + SQLite):** monitors + recipients survive
app restarts. Refresh threads write straight to the DB (no session_state from
threads); the UI re-reads on every render. `apply_refresh_results` dedups against
`seen_ids` so an overlapping refresh never double-counts, advances `next_run`,
stamps `last_refresh` and keeps the latest 20 new tweets for "View feed".

**Telegram (`core/telegram_bot.py`):** per-tweet instant push (owner chose this over
a digest) — `sendMessage` with an HTML card (author, score, truncated content,
X link). Delivery is best-effort: failures are logged, never crash the refresh.

**Tests:** `tests/test_monitor_mode.py` (15 tests) covers lifecycle, due-detection,
refresh bookkeeping, aggregate cost, TG formatting/send, and the process_query
cost guards. Full suite 136 passing.

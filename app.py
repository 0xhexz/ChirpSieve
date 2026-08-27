"""ChirpSieve — Streamlit application entry point.

Loads environment, initializes the SQLite database (short-term cache +
saved_leads), sets page config, injects CSS, renders the sidebar, and wires the
search inputs to the ``process_query`` pipeline. This module is the only place
the UI and core layers are joined together.
"""

import queue
import time
import threading
from collections.abc import Callable

import streamlit as st
from dotenv import load_dotenv

from core.cache_manager import get_saved_leads, initialize_db
from core.errors import SearchCancelled, SearchError
from core.query_processor import build_keyword_structured_query, process_query
from ui.components import render_results_feed, render_saved_view
from ui.sidebar import render_sidebar
from ui.styles import inject_css


def main() -> None:
    """Run the ChirpSieve Streamlit app."""
    load_dotenv()
    initialize_db()
    st.set_page_config(page_title="ChirpSieve", page_icon="🎯", layout="wide")
    inject_css()

    # One stable provenance tag per browser session, stored alongside every
    # search so the History panel can group/filter by it.
    import uuid

    st.session_state.setdefault("session_id", uuid.uuid4().hex)

    # Header: brand left, theme toggle right (CSS reads it on this same run).
    head_l, head_r = st.columns([5, 1])
    with head_l:
        st.title("🎯 ChirpSieve")
        st.caption("Find people actively asking to buy your service.")
    with head_r:
        st.write("")  # align the toggle with the title line
        st.toggle("Light mode", key="light_mode", value=True)

    inject_css()

    render_sidebar()

    saved_leads = get_saved_leads()

    # Page router - the sidebar button flips this between two full pages.
    if st.session_state.get("view") == "saved":
        render_saved_page(len(saved_leads))
        return
    render_search_page()


def render_saved_page(count: int) -> None:
    """Dedicated Saved Leads page."""
    saved_leads = get_saved_leads()
    st.subheader(f"\u2b50 Starred leads - {count}")
    if st.button("<- Back to lead search"):
        st.session_state["view"] = "search"
        st.rerun()
    st.write("")
    if not saved_leads:
        st.info(
            "Nothing starred yet - hit the star on a lead in the search page and "
            "it will live here permanently."
        )
        return
    render_saved_view(saved_leads)



def _event_lines(evt: dict) -> tuple[str, str]:
    """Map a pipeline progress event to (status label, log line)."""
    stage = evt.get("stage")
    if stage == "extract":
        return "Understanding your niche…", "Understanding your niche…"
    if stage == "plan":
        line = f"Plan ready — {evt['n_nouns']} keyword groups"
        return line, line
    if stage == "fetch":
        line = f"Fetched {evt['count']} raw tweets from X"
        return line, line
    if stage == "score":
        return f"Scoring tweets… {evt['done']}/{evt['total']}", ""
    if stage == "save":
        return "Saving to history…", "Saving to history…"
    return "Working…", ""


def _run_search_worker(q, cancel_evt, prompt, service, tf, cs, ce, sid,
                       structured_query=None, skip_tweet_ids=None, save=True):
    """Pipeline thread: pushes ('evt'|'done'|'cancelled'|'error', payload).

    ``structured_query`` (optional) short-circuits the LLM planning step — used
    by keyword search mode (Gap 2). ``skip_tweet_ids`` + ``save`` are the
    monitor-refresh knobs (only score new tweets; don't overwrite history).
    """
    def cb(evt):
        if cancel_evt.is_set():
            raise SearchCancelled()
        q.put(("evt", evt))

    try:
        res = process_query(
            prompt, service,
            timeframe=tf, custom_start=cs, custom_end=ce,
            session_id=sid, progress=cb,
            cancel_check=cancel_evt.is_set,
            structured_query=structured_query,
            skip_tweet_ids=skip_tweet_ids,
            save=save,
        )
        q.put(("done", res))
    except SearchCancelled:
        q.put(("cancelled", None))
    except SearchError as se:
        q.put(("error", se))
    except Exception as e:  # noqa: BLE001
        q.put(("exception", e))


def _merge_new_tweets(old: list, new: list) -> tuple[list, set[str]]:
    """Merge monitor-refresh results into the existing feed.

    New tweets are prepended (they are the most recent), de-duplicated by
    tweet_id, then recency-sorted. Returns ``(merged, new_ids)`` where
    ``new_ids`` marks the cards that get a 🆕 NEW chip.
    """
    seen: set[str] = set()
    merged: list = []
    for t in [*new, *old]:
        if t.tweet_id not in seen:
            seen.add(t.tweet_id)
            merged.append(t)
    merged.sort(key=lambda t: t.created_at, reverse=True)
    return merged, {t.tweet_id for t in new}


def _fmt_countdown(secs: float) -> str:
    """'mm:ss' (or 'h:mm:ss' past an hour) countdown for the monitor bar."""
    total = max(0, int(secs))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _start_search_worker(
    q: queue.Queue,
    cancel_evt: threading.Event,
    prompt: str,
    service: str,
    tf: str,
    cs,
    ce,
    sid: str,
    keyword_sq=None,
    skip_tweet_ids=None,
    save: bool = True,
    label: str = "Starting live search…",
) -> None:
    """Reset the live status and spawn the pipeline thread.

    Shared by the manual search flow AND monitor refreshes — monitor passes
    ``skip_tweet_ids`` (score only new) + ``save=False`` (don't touch history).
    """
    st.session_state["search_log"] = []
    st.session_state["search_label"] = label
    st.session_state["cancel_search"] = cancel_evt
    threading.Thread(
        target=_run_search_worker,
        args=(q, cancel_evt, prompt, service, tf, cs, ce, sid),
        kwargs={
            "structured_query": keyword_sq,
            "skip_tweet_ids": skip_tweet_ids,
            "save": save,
        },
        daemon=True,
    ).start()


def _render_live_panel(q: queue.Queue, cancel_evt: threading.Event,
                       is_refresh: bool = False) -> None:
    """Live progress fragment (run_every=1) for a running search.

    On terminal, a monitor refresh MERGES new tweets into the existing feed;
    a manual search REPLACES the feed. Ends with a full app rerun.
    """
    @st.fragment(run_every=1)
    def _live_panel():
        log = st.session_state.setdefault("search_log", [])
        terminal = None

        while True:
            try:
                kind, payload = q.get_nowait()
            except queue.Empty:
                break
            if kind == "evt":
                label, line = _event_lines(payload)
                st.session_state["search_label"] = label
                if line:
                    log.append(line)
            else:
                terminal = (kind, payload)
                break

        status = st.status(
            st.session_state.get("search_label", "Working…"), expanded=True
        )
        for line in log:
            status.write(line)

        if st.button("Stop search"):
            st.session_state["cancel_search"].set()
            st.session_state["search_label"] = "Stopping…"

        if terminal is None:
            return  # keep polling next tick

        kind, payload = terminal
        st.session_state["running_search"] = False
        st.session_state["last_error_msg"] = None
        if kind == "done":
            buyers = sum(
                1 for t in payload
                if not t.feed_excluded and t.intent_label == "seeking_help"
            )
            status.update(label=f"Done — {buyers} genuine buyers in feed",
                          state="complete", expanded=False)
            st.session_state["search_count"] = (
                st.session_state.get("search_count", 0) + 1
            )
            st.session_state["last_source"] = "TwtAPI (Live)"
            st.session_state["last_search_failed"] = False
            st.session_state["last_info_msg"] = None
            if is_refresh:
                # Merge only NEW tweets into the existing feed (recency-sorted).
                merged, new_ids = _merge_new_tweets(
                    st.session_state.get("results") or [], payload
                )
                st.session_state["results"] = merged
                st.session_state["new_ids"] = new_ids
                mon = st.session_state.get("monitor") or {}
                if mon.get("active"):
                    mon["seen_ids"].update(t.tweet_id for t in payload)
                    mon["new_count"] = mon.get("new_count", 0) + len(payload)
                    mon["next_run"] = time.time() + mon.get("interval_s", 1800)
                    st.session_state["monitor"] = mon
            else:
                st.session_state["results"] = payload
                st.session_state["new_ids"] = set()
        elif kind == "cancelled":
            status.update(label="Stopped", state="error")
            st.session_state["last_info_msg"] = "Search stopped — nothing was saved."
        elif kind == "error":
            se = payload
            status.update(label="Search failed", state="error", expanded=False)
            msg = se.message if se.stage == "extract" else f"Data source problem — {se.message}"
            st.session_state["last_error_msg"] = msg
            st.session_state["last_search_failed"] = True
            st.session_state.setdefault("results", [])
        else:
            status.update(label="Unexpected error", state="error")
            st.session_state["last_error_msg"] = (
                f"{type(payload).__name__} — details in server log."
            )
            st.session_state["last_search_failed"] = True

        time.sleep(0.6)          # let the final frame paint
        st.rerun(scope="app")    # leave fragment; full page redraws

    _live_panel()


def _render_monitor_section(
    user_prompt: str,
    effective_service: str,
    timeframe_val: str,
    custom_start,
    custom_end,
    keyword_sq,
) -> None:
    """Monitor controls — runs when NO search is currently running.

    Two faces:
    1. Results exist + monitor inactive → a "🛰️ Monitor this search" start
       control (interval picker + start button) that FREEZES the current
       inputs so refreshes re-run the same search.
    2. Monitor active → a live bar (run_every=5 fragment) with countdown,
       monthly TwtAPI-call estimate and a Stop button. When the countdown hits
       zero it flips ``monitor_refresh`` and reruns the app, which starts the
       existing worker + live panel (skip_tweet_ids=seen, save=False).
    """
    mon = st.session_state.setdefault("monitor", {
        "active": False, "interval_s": 1800, "next_run": 0.0,
        "seen_ids": set(), "new_ids": set(), "new_count": 0, "inputs": None,
    })

    if mon["active"]:
        @st.fragment(run_every=5)
        def _monitor_bar():
            now = time.time()
            due = now >= mon["next_run"]
            if due:
                if st.session_state.get("running_search"):
                    return  # refresh already in flight — wait
                st.session_state["monitor_refresh"] = True
                st.rerun(scope="app")
                return

            mins = max(1, mon["interval_s"] // 60)
            calls = round(1440 * 30 / mins)  # TwtAPI calls/month estimate
            c1, c2, c3 = st.columns([2.6, 1.1, 0.9])
            with c1:
                st.info(
                    f"🛰️ **Monitoring** — every {mins} min · next refresh in "
                    f"{_fmt_countdown(mon['next_run'] - now)} · 🔔 {mon['new_count']} new",
                    icon="🔎",
                )
            with c2:
                warn = " — free tier insufficient" if calls > 300 else ""
                st.caption(f"≈ {calls:,} TwtAPI calls/mo{warn}")
            with c3:
                if st.button("Stop monitoring", key="stop_monitor",
                             use_container_width=True):
                    mon["active"] = False
                    mon["new_count"] = 0
                    mon["next_run"] = 0.0
                    st.session_state["monitor"] = mon
                    st.rerun(scope="app")

        _monitor_bar()
        return

    # Monitor inactive — always visible so the feature is discoverable.
    # Without results there is nothing to monitor yet: show a one-line hint
    # instead of the full controls (Gap 1 — the section must be findable
    # even before the first search).
    if not st.session_state.get("results"):
        st.caption(
            "🛰️ **Monitoring:** after a search completes, you can watch this "
            "query here to auto-catch new matching posts (🆕 NEW badge)."
        )
        return

    col_a, col_b = st.columns([2.6, 1.0])
    with col_a:
        interval_label = st.selectbox(
            "Monitor refresh interval",
            ["10 min", "15 min", "30 min", "60 min",
             "3 hours", "6 hours", "12 hours"],
            index=2,
            key="monitor_interval",
            help=(
                "How often to re-check Twitter for NEW matching posts. Shorter "
                "intervals cost more TwtAPI calls (free tier ≈ 300/month)."
            ),
        )
    with col_b:
        st.write("")
        if st.button("🛰️ Monitor this search",
                     key="start_monitor", use_container_width=True):
            _INTERVAL_SECS = {
                "10 min": 600, "15 min": 900, "30 min": 1800, "60 min": 3600,
                "3 hours": 10800, "6 hours": 21600, "12 hours": 43200,
            }
            mon["active"] = True
            mon["interval_s"] = _INTERVAL_SECS[interval_label]
            mon["next_run"] = time.time() + mon["interval_s"]
            mon["seen_ids"] = {t.tweet_id for t in st.session_state["results"]}
            mon["new_ids"] = set()
            mon["new_count"] = 0
            mon["inputs"] = {
                "prompt": user_prompt,
                "service": effective_service,
                "timeframe": timeframe_val,
                "custom_start": custom_start,
                "custom_end": custom_end,
                "keyword_sq": keyword_sq,
            }
            st.session_state["monitor"] = mon
            st.rerun(scope="app")


def render_search_page() -> None:
    """Search form + staged pipeline + results feed (the home page)."""
    # Apply any pending keyword fill from the niche chips BEFORE the widget
    # renders (Streamlit forbids modifying a widget key after it is created).
    _fill = st.session_state.pop("kw_fill", "")
    if _fill:
        st.session_state["user_prompt"] = _fill

    # Search mode: natural-language (LLM plans the query) or raw keywords
    # (direct Twitter query, no LLM call — Gap 2, bounty requires both).
    keyword_mode = st.radio(
        "Search mode",
        ["✨ Natural language", "🔍 Keywords"],
        horizontal=True,
        index=0,
        key="search_mode",
        help=(
            "Natural language: the AI turns your sentence into a search plan. "
            "Keywords: type comma-separated terms for a direct, instant query."
        ),
    ) == "🔍 Keywords"
    if keyword_mode:
        user_prompt = st.text_input(
            "Keywords (comma-separated)",
            key="user_prompt",
            placeholder="e.g. video editor, AI workflow, chatbot",
            help=(
                "Short topic words (1-3 words each) are auto-matched with "
                "buyer-intent phrases (need, looking for, hire…). Complete "
                "phrases like 'looking for a video editor' work too."
            ),
        )
        # One-click proven niches: fills the keyword box so the user can try a
        # battle-tested query instantly (no search auto-triggered — review first).
        # PROVEN NICHE KEYWORDS are SHORT topic terms only (1-3 words) — the
        # builder ANDs them with buyer-intent verbs automatically (Format C,
        # docs/KEYWORD_FORMAT_RESEARCH.md), so full sentences are unnecessary.
        _NICHES = (
            ("🎬 AI UGC",
             "AI UGC, UGC ads, AI video creator, AI video ads, faceless video"),
            ("⚙️ Workflows",
             "AI workflow, AI automation, n8n, make.com, AI agent"),
            ("🎞️ Video Edit",
             "video editor, video editing, YouTube editor, podcast editor, shorts editor"),
            ("🤖 Chatbot",
             "AI chatbot, chatbot, custom GPT, ChatGPT, GPT integration"),
            ("🌐 Web Design",
             "website, landing page, web designer, web design, ecommerce site"),
        )
        st.caption("**Try a proven niche** — click to fill:")
        _cols = st.columns(len(_NICHES))
        for _col, (_label, _kws) in zip(_cols, _NICHES):
            with _col:
                if st.button(
                    _label, key=f"kw_{_label}", use_container_width=True,
                ):
                    st.session_state["kw_fill"] = _kws
                    st.rerun(scope="app")
    else:
        user_prompt = st.text_input(
            "Search",
            key="user_prompt",
            placeholder="e.g. people looking for someone to build an AI chatbot",
        )
    if keyword_mode:
        # Keyword mode is self-contained: the keywords ARE the service, so no
        # separate "What service do you sell?" field — effective_service falls
        # back to the keywords (app.py), giving the intent classifier exactly
        # the context it needs (config/prompts.py BATCH_*_PROMPT).
        service_description = ""
        timeframe_label = st.selectbox(
            "Lead Freshness (Timeframe)",
            options=[
                "🔥 Past 7 Days (Recommended)",
                "⚡ Past 24 Hours",
                "📅 Past 30 Days",
                "⚙️ Custom Date Range...",
            ],
            index=0,
            key="timeframe_select",
        )
    else:
        col_svc, col_tf = st.columns([1.6, 1.4])
        with col_svc:
            service_description = st.text_input(
                "What service do you sell?",
                key="service_description",
                placeholder="e.g. custom AI workflows and automation",
            )
        with col_tf:
            timeframe_label = st.selectbox(
                "Lead Freshness (Timeframe)",
                options=[
                    "🔥 Past 7 Days (Recommended)",
                    "⚡ Past 24 Hours",
                    "📅 Past 30 Days",
                    "⚙️ Custom Date Range...",
                ],
                index=0,
                key="timeframe_select",
            )

    custom_start = None
    custom_end = None
    if timeframe_label == "⚙️ Custom Date Range...":
        from datetime import datetime, timedelta, timezone

        col_d1, col_d2 = st.columns(2)
        with col_d1:
            custom_start = st.date_input(
                "From Date",
                value=datetime.now(timezone.utc).date() - timedelta(days=7),
                key="custom_start_date",
            )
        with col_d2:
            custom_end = st.date_input(
                "To Date",
                value=datetime.now(timezone.utc).date(),
                key="custom_end_date",
            )

    tf_map = {
        "🔥 Past 7 Days (Recommended)": "7d",
        "⚡ Past 24 Hours": "24h",
        "📅 Past 30 Days": "30d",
        "⚙️ Custom Date Range...": "custom",
    }
    timeframe_val = tf_map.get(timeframe_label, "7d")

    # Validate custom range BEFORE spending quota on a doomed search.
    dates_ok = True
    if (
        timeframe_val == "custom"
        and custom_start
        and custom_end
        and custom_start > custom_end
    ):
        st.error("From date must be on or before To date.")
        dates_ok = False

    # First-run guidance (NATURAL-LANGUAGE mode only): three proven niches,
    # one click to fill the box. Keyword mode has its own chips above — showing
    # both made the section render twice.
    if not keyword_mode and st.session_state.get("results") is None:
        st.markdown(
            '<p class="example-hint">Try a proven niche:</p>',
            unsafe_allow_html=True,
        )
        examples = [
            ("Video editors for YouTubers", "YouTubers looking for someone to edit their videos"),
            ("Resume rewriting help", "job seekers looking for someone to rewrite their resume"),
            ("Book cover designers", "self-published authors looking for a book cover designer"),
        ]
        ex_cols = st.columns(3)
        for col, (label, prompt) in zip(ex_cols, examples):
            def _fill(p=prompt):
                st.session_state["user_prompt"] = p

            col.button(label, on_click=_fill, use_container_width=True)

    # Every search is live — history is an archive, never a replay source.
    #
    # Persistent outcome banners (survive the post-fragment rerun).
    if st.session_state.get("last_error_msg"):
        st.error(st.session_state["last_error_msg"])
    elif st.session_state.get("last_info_msg"):
        st.info(st.session_state["last_info_msg"])

    # Search button with live state: Find leads -> Searching… -> Re-run.
    # Explicit key prevents widget-key reconciliation bugs in the browser
    # that could create a ghost button at the bottom of the feed.
    running = st.session_state.get("running_search", False)
    has_prev = bool(st.session_state.get("results"))
    clicked = st.button(
        "Searching…" if running else ("Re-run search" if has_prev else "Find leads"),
        key="main_search_btn",
        type="primary",
        use_container_width=True,
        disabled=running,
        help=("Same inputs, fresh live results" if has_prev and not running else None),
    )
    if clicked:
        st.session_state.pop("last_error_msg", None)
        st.session_state.pop("last_info_msg", None)
        st.session_state["running_search"] = True
        st.rerun()

    # Values needed for both the manual search flow and the monitor section.
    kw_sq = (
        build_keyword_structured_query(user_prompt.strip())
        if keyword_mode and user_prompt.strip()
        else None
    )
    effective_service = service_description.strip() or user_prompt.strip()

    # Stale-flag guards (inputs vanished or invalid between phases).
    # Skip for monitor refreshes — inputs are frozen, not the current form.
    refresh = st.session_state.get("monitor_refresh", False)
    if running and not refresh and not user_prompt.strip():
        st.warning("Enter a search prompt first.")
        st.session_state["running_search"] = False
    elif running and not refresh and not dates_ok:
        st.session_state["running_search"] = False

    # --- Search flow: monitor refresh OR manual search ---
    refresh = st.session_state.pop("monitor_refresh", False)
    mon = st.session_state.get("monitor") or {}

    if refresh and mon.get("active") and mon.get("inputs"):
        # Monitor refresh: use frozen inputs, skip seen tweets, don't save.
        st.session_state["running_search"] = True
        m = mon["inputs"]
        cancel_evt = threading.Event()
        q: queue.Queue = queue.Queue()
        _start_search_worker(
            q, cancel_evt, m["prompt"], m["service"], m["timeframe"],
            m["custom_start"], m["custom_end"],
            st.session_state["session_id"],
            keyword_sq=m.get("keyword_sq"),
            skip_tweet_ids=mon.get("seen_ids") or None,
            save=False,
            label="Refreshing monitor…",
        )
        _render_live_panel(q, cancel_evt, is_refresh=True)
    elif st.session_state.get("running_search") and user_prompt.strip() and dates_ok:
        # Manual search: if monitor is active, stop it (fresh intent).
        if mon.get("active"):
            mon["active"] = False
            st.session_state["monitor"] = mon
        cancel_evt = threading.Event()
        q: queue.Queue = queue.Queue()
        _start_search_worker(
            q, cancel_evt, user_prompt.strip(), effective_service,
            timeframe_val, custom_start, custom_end,
            st.session_state["session_id"],
            keyword_sq=kw_sq,
        )
        _render_live_panel(q, cancel_evt, is_refresh=False)
    else:
        # Monitor controls (start or active bar) — only when NOT searching.
        _render_monitor_section(
            user_prompt.strip(), effective_service,
            timeframe_val, custom_start, custom_end, kw_sq,
        )

    # Feed rendering (fresh searches AND history Loads land here).
    saved_ids = {t.tweet_id for t in get_saved_leads()}
    results = st.session_state.get("results")
    if results is None:
        return
    if results:
        # Versioned container key: Load/New-Search bumps feed_version, so
        # Streamlit treats the feed as a brand-new element and the browser
        # fully removes the previous feed's DOM (fixes stale cards on
        # sequential Loads / New Search not clearing the old feed).
        feed_key = f"feed_v{st.session_state.get('feed_version', 0)}"
        with st.container(key=feed_key):
            render_results_feed(results, new_ids=st.session_state.get("new_ids"))
    elif not st.session_state.get("last_search_failed"):
        st.info(
            "No relevant tweets found in this window. Try a wider timeframe "
            "or rephrase the search."
        )





if __name__ == "__main__":
    main()

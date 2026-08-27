"""ChirpSieve — Streamlit application entry point.

Loads environment, initializes the SQLite database (short-term cache +
saved_leads), sets page config, injects CSS, renders the sidebar, and wires the
search inputs to the ``process_query`` pipeline. This module is the only place
the UI and core layers are joined together.
"""

import logging
import queue
import time
import threading
import uuid
from collections.abc import Callable

import streamlit as st
from dotenv import load_dotenv

from core import cache_manager, monitor_manager, telegram_bot
from core.cache_manager import get_saved_leads, initialize_db
from core.errors import SearchCancelled, SearchError
from core.query_processor import build_keyword_structured_query, process_query
from ui import monitor_page as ui_monitor
from ui.components import render_results_feed, render_saved_view
from ui.sidebar import render_sidebar
from ui.styles import inject_css

logger = logging.getLogger(__name__)

# Global refresh tracker: monitor_id → {"started": float, "done": bool}. Worker
# threads set "done" when they finish; the engine drains stale / finished entries.
# This is the ONLY cross-thread state — all other data lives in SQLite.
_REFRESH_STATE: dict[str, dict] = {}
_REFRESH_STALE_S = 1800  # if a thread is stuck this long, assume dead


def main() -> None:
    """Run the ChirpSieve Streamlit app."""
    load_dotenv()
    initialize_db()
    st.set_page_config(
        page_title="ChirpSieve", page_icon="🎯", layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_css()

    # One stable provenance tag per browser session, stored alongside every
    # search so the History panel can group/filter by it.
    import uuid

    st.session_state.setdefault("session_id", uuid.uuid4().hex)

    # Header: brand left; the theme toggle floats on the system header bar
    # (positioned via CSS in ui/styles.py, top-right of stHeader).
    st.title("🎯 ChirpSieve")
    st.caption("Find people actively asking to buy your service.")
    st.session_state.setdefault("light_mode", True)
    mode_label = "☀️ Light mode" if st.session_state["light_mode"] else "🌙 Dark mode"
    st.toggle(mode_label, key="light_mode", value=True)

    inject_css()

    render_sidebar()

    saved_leads = get_saved_leads()

    # Page router — the sidebar buttons flip between three pages. The monitor
    # engine fragment is rendered on EVERY page so refreshes keep firing (and
    # Telegram keeps delivering) no matter where the user is looking.
    view = st.session_state.get("view")
    if view == "saved":
        render_saved_page(len(saved_leads))
        _monitor_engine(cards=False)
        return
    if view == "monitoring":
        ui_monitor.render_monitor_page()
        _monitor_engine(cards=True)
        return
    render_search_page()
    _monitor_engine(cards=False)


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


def _render_live_panel(q: queue.Queue, cancel_evt: threading.Event) -> None:
    """Live progress fragment (run_every=1) for a running search.

    Ends with a full app rerun once the worker pushes a terminal event.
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


def _monitor_engine(cards: bool = False) -> None:
    """Background refresh scheduler — a run_every=5 fragment rendered on every
    page (Gap 1, multi-monitor).

    Each tick it:
    1. Drains finished / stale refresh entries from ``_REFRESH_STATE``.
    2. Spawns a worker thread for every monitor whose ``next_run`` is due
       (active, not paused, not already in flight).
    3. Optionally renders the monitor cards (live countdowns) when the user
       is on the Monitoring page.

    Worker threads write results straight to SQLite (never session_state), so
    the UI picks them up on the next render. Delivery to Telegram happens
    inside the worker — push works even when the web page isn't focused.
    """
    @st.fragment(run_every=5)
    def _engine():
        if st.session_state.get("running_search"):
            return  # the live-panel fragment owns this window; try next tick
        _drain_and_schedule()
        if cards:
            ui_monitor.render_monitor_cards()
    _engine()


def _drain_and_schedule() -> None:
    """Clear finished/stale refresh entries and start due monitors."""
    now = time.time()
    for mid in list(_REFRESH_STATE):
        state = _REFRESH_STATE[mid]
        if state.get("done") or (now - state.get("started", now)) > _REFRESH_STALE_S:
            del _REFRESH_STATE[mid]

    monitors = cache_manager.get_monitors()
    for mon in monitor_manager.due_monitors(monitors, now):
        mid = mon["monitor_id"]
        if mid in _REFRESH_STATE:
            continue  # refresh already in flight
        _REFRESH_STATE[mid] = {"started": now, "done": False}
        threading.Thread(
            target=_run_monitor_refresh, args=(mon,), daemon=True
        ).start()


def _run_monitor_refresh(monitor: dict) -> None:
    """One monitor refresh: fetch + score ONLY new tweets, fold into the DB,
    then push the new leads to Telegram when enabled. Best-effort — a failure
    is logged and never crashes the scheduler."""
    mid = monitor["monitor_id"]
    started = time.time()
    try:
        inp = monitor.get("inputs") or {}
        sq = (
            build_keyword_structured_query(inp.get("prompt") or "")
            if inp.get("keyword_mode") and inp.get("prompt")
            else None
        )
        new_tweets = process_query(
            inp.get("prompt") or "",
            inp.get("service") or "",
            timeframe=inp.get("timeframe") or "7d",
            custom_start=inp.get("custom_start"),
            custom_end=inp.get("custom_end"),
            session_id=f"monitor-{mid}",
            structured_query=sq,
            skip_tweet_ids=set(monitor.get("seen_ids") or []),
            save=False,
        )
        duration_s = round(time.time() - started, 1)
        if new_tweets:
            updated = monitor_manager.apply_refresh_results(
                mid, new_tweets, fetch_count=len(new_tweets), duration_s=duration_s
            )
            if updated and updated.get("tg_enabled") and telegram_bot.is_configured():
                # Telegram gets ONLY buyer-intent leads (seeking_help) — the
                # user's explicit rule: everything else stays out of the chat.
                buyers = [
                    t for t in new_tweets
                    if (t.intent_label or "").lower() == "seeking_help"
                ]
                if buyers:
                    chat_ids = [u["chat_id"] for u in cache_manager.get_tg_users()]
                    sent = telegram_bot.send_tweet_to_all(buyers, chat_ids)
                    if sent:
                        logger.info(f"Monitor {mid}: pushed {sent} buyer lead(s) to Telegram")
    except Exception as e:  # noqa: BLE001 — monitor refresh is best-effort
        logger.exception(f"Monitor refresh failed for {mid}: {e}")
    finally:
        _REFRESH_STATE.setdefault(mid, {})["done"] = True



def _render_feed_only_view(info: dict) -> None:
    """Show only a monitor's results feed — no search form.

    Triggered by a monitor card's "View feed". The search inputs belong to the
    monitor's Edit form on the Monitoring page, so showing the home form here
    would be confusing. A caption identifies the monitor; "Back" returns.
    """
    st.caption(
        f"Feed from monitor **{info.get('monitor', '')}** · "
        f"{info.get('mode', '')} · timeframe {info.get('timeframe', '7d')}"
    )
    if st.button("← Back to Monitoring", key="back_from_feed"):
        st.session_state.pop("viewing_feed", None)
        st.session_state["view"] = "monitoring"
        st.rerun(scope="app")
    st.divider()
    results = st.session_state.get("results")
    if not results:
        st.info("This monitor hasn't collected any new tweets yet.")
        return
    saved_ids = {t.tweet_id for t in get_saved_leads()}
    feed_key = f"feed_v{st.session_state.get('feed_version', 0)}"
    with st.container(key=feed_key):
        render_results_feed(results, new_ids=st.session_state.get("new_ids"))


def render_search_page() -> None:
    """Search form + staged pipeline + results feed (the home page)."""
    # Feed-only mode: arrived via a monitor card's "View feed" — show just the
    # results, no search form (the inputs live in the monitor's Edit form).
    viewing_feed = st.session_state.get("viewing_feed")
    if viewing_feed:
        _render_feed_only_view(viewing_feed)
        return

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

    kw_sq = (
        build_keyword_structured_query(user_prompt.strip())
        if keyword_mode and user_prompt.strip()
        else None
    )
    effective_service = service_description.strip() or user_prompt.strip()

    # Stale-flag guards (inputs vanished or invalid between phases).
    if running and not user_prompt.strip():
        st.warning("Enter a search prompt first.")
        st.session_state["running_search"] = False
    elif running and not dates_ok:
        st.session_state["running_search"] = False

    # --- Search flow: manual search ---
    if st.session_state.get("running_search") and user_prompt.strip() and dates_ok:
        cancel_evt = threading.Event()
        q: queue.Queue = queue.Queue()
        _start_search_worker(
            q, cancel_evt, user_prompt.strip(), effective_service,
            timeframe_val, custom_start, custom_end,
            st.session_state["session_id"],
            keyword_sq=kw_sq,
        )
        _render_live_panel(q, cancel_evt)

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
        # Bridge to the Monitoring page: turn this search into an auto-monitor
        # (opens the new-monitor form pre-filled with the current inputs).
        if not st.session_state.get("running_search"):
            if st.button(
                "🛰️ Watch this query — auto-monitor + Telegram push",
                key="watch_query_btn",
            ):
                st.session_state["monitor_form"] = {
                    "mode": "new",
                    "form_id": uuid.uuid4().hex,
                    "prefill": {
                        "name": user_prompt.strip()[:40],
                        "inputs": {
                            "prompt": user_prompt.strip(),
                            "service": effective_service,
                            "timeframe": timeframe_val,
                            "custom_start": str(custom_start) if custom_start else None,
                            "custom_end": str(custom_end) if custom_end else None,
                            "keyword_mode": keyword_mode,
                        },
                    },
                }
                st.session_state["view"] = "monitoring"
                st.rerun(scope="app")
    elif not st.session_state.get("last_search_failed"):
        st.info(
            "No relevant tweets found in this window. Try a wider timeframe "
            "or rephrase the search."
        )





if __name__ == "__main__":
    main()

"""ChirpSieve — Streamlit application entry point.

Loads environment, initializes the SQLite database (short-term cache +
saved_leads), sets page config, injects CSS, renders the sidebar, and wires the
search inputs to the ``process_query`` pipeline. This module is the only place
the UI and core layers are joined together.
"""

import queue
import time
import threading

import streamlit as st
from dotenv import load_dotenv

from core.cache_manager import get_saved_leads, initialize_db
from core.errors import SearchCancelled, SearchError
from core.query_processor import process_query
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


def _run_search_worker(q, cancel_evt, prompt, service, tf, cs, ce, sid):
    """Pipeline thread: pushes ('evt'|'done'|'cancelled'|'error', payload)."""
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
        )
        q.put(("done", res))
    except SearchCancelled:
        q.put(("cancelled", None))
    except SearchError as se:
        q.put(("error", se))
    except Exception as e:  # noqa: BLE001
        q.put(("exception", e))


def render_search_page() -> None:
    """Search form + staged pipeline + results feed (the home page)."""
    user_prompt = st.text_input(
        "Search",
        key="user_prompt",
        placeholder="e.g. people looking for someone to build an AI chatbot",
    )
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

    # First-run guidance: three proven niches, one click to fill the box.
    if st.session_state.get("results") is None:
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

    # Stale-flag guards (inputs vanished or invalid between phases).
    if running and not user_prompt.strip():
        st.warning("Enter a search prompt first.")
        st.session_state["running_search"] = False
    elif running and not dates_ok:
        st.session_state["running_search"] = False

    if st.session_state.get("running_search") and user_prompt.strip() and dates_ok:
        effective_service = service_description.strip() or user_prompt.strip()
        cancel_evt = threading.Event()
        q: queue.Queue = queue.Queue()
        st.session_state["search_log"] = []
        st.session_state["search_label"] = "Starting live search…"
        st.session_state["cancel_search"] = cancel_evt
        threading.Thread(
            target=_run_search_worker,
            args=(q, cancel_evt, user_prompt.strip(), effective_service,
                  timeframe_val, custom_start, custom_end,
                  st.session_state["session_id"]),
            daemon=True,
        ).start()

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
                # Show the real in-progress state immediately instead of the
                # stale "Scoring…" label while the worker unwinds (~1s).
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
            render_results_feed(results)
    elif not st.session_state.get("last_search_failed"):
        st.info(
            "No relevant tweets found in this window. Try a wider timeframe "
            "or rephrase the search."
        )





if __name__ == "__main__":
    main()

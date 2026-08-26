"""ChirpSieve — Streamlit application entry point.

Loads environment, initializes the SQLite database (short-term cache +
saved_leads), sets page config, injects CSS, renders the sidebar, and wires the
search inputs to the ``process_query`` pipeline. This module is the only place
the UI and core layers are joined together.
"""

import streamlit as st
from dotenv import load_dotenv

from core.cache_manager import get_saved_leads, initialize_db
from core.errors import SearchError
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
        st.toggle("Light mode", key="light_mode")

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
    st.subheader(f"Saved leads - {count}")
    if st.button("<- Back to lead search"):
        st.session_state["view"] = "search"
        st.rerun()
    st.write("")
    if not saved_leads:
        st.info(
            "Nothing saved yet - hit the star on a lead in the search page and "
            "it will live here permanently."
        )
        return
    render_saved_view(saved_leads)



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
    # Two-phase button: phase 1 click flips running_search and reruns so the
    # label/disabled state updates BEFORE the long pipeline blocks the thread.
    running = st.session_state.get("running_search", False)
    clicked = st.button(
        "Searching…" if running else "Find leads",
        type="primary",
        use_container_width=True,
        disabled=running,
    )
    if clicked:
        st.session_state["running_search"] = True
        st.rerun()

    if running and not user_prompt.strip():
        st.warning("Enter a search prompt first.")
        st.session_state["running_search"] = False
    elif running and not dates_ok:
        # date-range error is already displayed above
        st.session_state["running_search"] = False

    should_run = (
        running
        and bool(user_prompt.strip())
        and dates_ok
    )
    if should_run:
        effective_service = service_description.strip() or user_prompt.strip()

        status = st.status("Starting live search…", expanded=True)

        def on_event(evt: dict) -> None:
            stage = evt.get("stage")
            if stage == "extract":
                status.write("Understanding your niche…")
            elif stage == "plan":
                status.write(
                    f"Plan ready — {evt['n_nouns']} keyword groups"
                )
                status.code(evt["query"])
            elif stage == "fetch":
                status.update(label=f"Found {evt['count']} raw tweets")
                status.write(f"Fetched {evt['count']} raw tweets from X")
            elif stage == "score":
                done, total = evt["done"], evt["total"]
                status.update(
                    label=f"Scoring tweets… {done}/{total}", expanded=True
                )

        failed = False
        try:
            results = process_query(
                user_prompt,
                effective_service,
                timeframe=timeframe_val,
                custom_start=custom_start,
                custom_end=custom_end,
                session_id=st.session_state["session_id"],
                progress=on_event,
            )
            buyers = sum(
                1
                for t in results
                if not t.feed_excluded and t.intent_label == "seeking_help"
            )
            status.update(
                label=f"Done — {buyers} genuine buyers in feed",
                state="complete",
                expanded=False,
            )
        except SearchError as se:
            status.update(label="Search failed", state="error", expanded=False)
            if se.stage == "extract":
                st.error(se.message)
            else:
                st.error(f"Data source problem — {se.message}")
            results, failed = [], True
        except Exception as e:  # noqa: BLE001 — last-resort UI guard
            status.update(label="Unexpected error", state="error", expanded=False)
            msg = str(e)
            if "401" in msg or "403" in msg:
                hint = "An API key was rejected. Check .env keys."
            elif "429" in msg:
                hint = "Provider rate limit hit. Wait a minute and retry."
            else:
                hint = "Something went wrong. Details are in the server log."
            st.error(f"{hint} ({type(e).__name__})")
            results, failed = [], True

        if failed:
            # Keep the previous feed hidden; an error is NOT 'empty market'.
            st.session_state["results"] = []
            st.session_state["last_search_failed"] = True
        else:
            # Track usage stats for the sidebar.
            st.session_state["search_count"] = (
                st.session_state.get("search_count", 0) + 1
            )
            st.session_state["last_source"] = "TwtAPI (Live)"
            st.session_state["last_search_failed"] = False
            # Persist results across reruns (filter/sort re-render).
            st.session_state["results"] = results
        st.session_state["running_search"] = False

    # Feed rendering (fresh searches AND history Loads land here).
    saved_ids = {t.tweet_id for t in get_saved_leads()}
    results = st.session_state.get("results")
    if results is None:
        return
    if results:
        render_results_feed(results, saved_ids=saved_ids)
    elif not st.session_state.get("last_search_failed"):
        st.info(
            "No relevant tweets found in this window. Try a wider timeframe "
            "or rephrase the search."
        )





if __name__ == "__main__":
    main()

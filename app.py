"""ChirpSieve — Streamlit application entry point.

Loads environment, initializes the SQLite database (short-term cache +
saved_leads), sets page config, injects CSS, renders the sidebar, and wires the
search inputs to the ``process_query`` pipeline. This module is the only place
the UI and core layers are joined together.
"""

import streamlit as st
from dotenv import load_dotenv

from core.cache_manager import initialize_db
from core.query_processor import process_query
from ui.components import render_results_feed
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

    render_sidebar()

    st.title("🎯 ChirpSieve")
    st.caption("Find people actively asking to buy your service.")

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
    if st.button("Find leads", type="primary", use_container_width=True):
        if not user_prompt.strip():
            st.warning("Enter a search prompt first.")
        elif not dates_ok:
            pass  # the date-range error is already displayed above
        else:
            with st.spinner("Searching Twitter/X for live leads..."):
                effective_service = service_description.strip() or user_prompt.strip()
                results = process_query(
                    user_prompt,
                    effective_service,
                    timeframe=timeframe_val,
                    custom_start=custom_start,
                    custom_end=custom_end,
                    session_id=st.session_state["session_id"],
                )

            # Track usage stats for the sidebar.
            st.session_state["search_count"] = (
                st.session_state.get("search_count", 0) + 1
            )
            st.session_state["last_source"] = "TwtAPI (Live)"
            # Persist results across reruns (filter/sort re-render).
            st.session_state["results"] = results


    results = st.session_state.get("results")
    if results is not None:
        if results:
            render_results_feed(results)
        else:
            st.info("No relevant tweets found. Try a different prompt.")


if __name__ == "__main__":
    main()


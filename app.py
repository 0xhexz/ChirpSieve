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

    if st.session_state.get("view") == "saved":
        render_saved_page(len(saved_leads))
        return

    render_search_page()


def render_saved_page(count: int) -> None:
    """Dedicated Saved Leads page."""
    saved_leads = get_saved_leads()
    st.subheader(f"Saved leads · {len(saved_leads)}")
    if st.button("← Back to lead search"):
        st.session_state["view"] = "search"
        st.rerun()
    st.write("")
    if not saved_leads:
        st.info(
            "Nothing saved yet — hit ☆ on a lead in the search page and it "
            "will live here permanently."
        )
        return
    render_saved_view(saved_leads)
    saved_leads = get_saved_leads()

    # Page router — the sidebar button flips this between two full pages.
    if st.session_state.get("view") == "saved":
        st.subheader(f"Saved leads · {len(saved_leads)}")
        if st.button("← Back to lead search"):
            st.session_state["view"] = "search"
            st.rerun()
        st.write("")
        if not saved_leads:
            st.info(
                "Nothing saved yet — hit ☆ on a lead in the search page and "
                "it will live here permanently."
            )
        else:
            render_saved_view(saved_leads)
    else:
        results = st.session_state.get("results")
        if results is None:
            pass  # fresh session: form + example chips are the whole page
        elif results:
            render_results_feed(
                results, saved_ids={t.tweet_id for t in saved_leads}
            )
        elif not st.session_state.get("last_search_failed"):
            st.info(
                "No relevant tweets found in this window. Try a wider "
                "timeframe or rephrase the search."
            )


if __name__ == "__main__":
    main()


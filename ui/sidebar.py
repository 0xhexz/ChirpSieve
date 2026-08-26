"""Sidebar rendering (ARCHITECTURE.md §4.5).

Sections: Usage Stats, Saved Leads shortcut, Search History.
Presentation-only — no external API calls (AGENT.md Rule 3).

API keys are deliberately NOT editable from the UI: secrets must never be
rendered into the browser (a password field still ships the value to the
client). Edit the .env file directly — see README / .env.example.

The History section runs as a ``st.fragment`` so its many small interactions
(arming Delete, Cancel, typing the clear-all confirmation) redraw only this
box instead of flashing the whole page. 'Load' is the one action that
escalates to a full app rerun, because it swaps the main-page feed.
"""

import streamlit as st

from core import cache_manager


def render_sidebar() -> None:
    """Render the sidebar: Usage Stats, Saved Leads link, History fragment."""
    with st.sidebar:
        searches = cache_manager.list_searches()

        st.header("Usage Stats")
        total_leads = sum(s["n_results"] for s in searches)
        last_time = (
            searches[0]["created_at"][:16].replace("T", " ") if searches else "—"
        )
        c1, c2 = st.columns(2)
        with c1:
            st.metric("Searches", len(searches))
        with c2:
            st.metric("Leads stored", f"{total_leads:,}")
        st.caption(f"Last search · {last_time}")

        st.divider()

        saved = cache_manager.get_saved_leads()
        st.header(f"Saved Leads · {len(saved)}")
        if st.button(
            f"View all saved leads ({len(saved)}) →",
            use_container_width=True,
        ):
            st.session_state["view"] = "saved"
            st.rerun()

        st.divider()

        # Exit affordance: only after an archived session was loaded.
        if st.session_state.get("loaded_from_archive"):
            if st.button("New Search", type="primary", use_container_width=True):
                for k in ("results", "last_search_failed",
                          "last_error_msg", "last_info_msg",
                          "loaded_from_archive"):
                    st.session_state.pop(k, None)
                st.session_state["user_prompt"] = ""
                st.session_state["service_description"] = ""
                st.session_state["view"] = "search"
                st.rerun()

        _history_fragment()


@st.dialog("Delete this search?", width="small")
def _confirm_delete(qh: str, title: str) -> None:
    """Modal confirm for one search. Closes on either button."""
    st.warning(f'Delete "**{title}**" permanently?')
    c_del, c_no = st.columns(2)
    if c_del.button("Delete", type="primary", use_container_width=True):
        cache_manager.delete_search(qh)
        st.rerun()
    if c_no.button("Cancel", use_container_width=True):
        st.rerun()


@st.dialog("Clear all history?", width="small")
def _confirm_clear_all(count: int) -> None:
    """Modal type-to-confirm for wiping every stored search."""
    st.warning(f"This deletes ALL {count} searches permanently.")
    typed = st.text_input('Type "ChirpSieve" to confirm', key="clear_all_typed")
    if st.button(
        "Delete everything",
        type="primary",
        disabled=typed.strip() != "ChirpSieve",
        use_container_width=True,
    ):
        cache_manager.clear_all_searches()
        st.rerun()


def _history_fragment() -> None:
    """Search History panel (plain function).

    NOTE: deliberately NOT a fragment. On Streamlit 1.38, fragments inside
    the sidebar need two clicks per action (event mis-routing). The page
    flash on confirm-typing is the accepted trade-off for single-click.
    """
    searches = cache_manager.list_searches()
    st.header("Search History")
    st.caption("Saved permanently. Load or delete any time.")

    query_filter = (
        st.text_input(
            "Filter", placeholder="Type to filter…", key="history_filter"
        )
        .strip()
        .lower()
    )
    if query_filter:
        searches = [
            s
            for s in searches
            if query_filter in (s["query_text"] or "").lower()
            or query_filter in (s["service_description"] or "").lower()
        ]

    if not searches:
        st.caption(
            "No matching searches." if query_filter else "No saved searches yet."
        )
        return

    shown = searches[:15]
    scope_note = f" of {len(searches)}" if query_filter else ""
    st.caption(f"Latest {len(shown)}{scope_note}")

    for s in shown:
        title = (s["query_text"] or "untitled")[:40]
        created = (s["created_at"] or "")[:16].replace("T", " ")
        svc = s["service_description"]
        meta = f"{created} · {s['n_results']} leads"
        if svc:
            meta += f" · {svc[:24]}"
        qh = s["query_hash"]

        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(meta)
            b_load, b_del = st.columns(2)
            with b_load:
                if st.button(
                    "Load", key=f"load_{qh}", use_container_width=True
                ):
                    loaded = cache_manager.load_search(qh)
                    if loaded is not None:
                        st.session_state["loaded_from_archive"] = True
                        st.session_state["results"] = loaded
                        st.session_state["user_prompt"] = s["query_text"]
                        st.session_state["service_description"] = s[
                            "service_description"
                        ]
                        st.rerun(scope="app")  # swap main-page feed
            with b_del:
                if st.button(
                    "Delete", key=f"del_{qh}", use_container_width=True
                ):
                    _confirm_delete(qh, title)

    # Nuclear option opens a modal with type-to-confirm.
    if st.button("Clear all…"):
        _confirm_clear_all(len(searches))

"""Sidebar rendering (ARCHITECTURE.md §4.5).

Sections: Usage Stats, Starred shortcut, Search History.
Presentation-only — no external API calls (AGENT.md Rule 3).

The History panel is a fragment. Its action buttons mutate session state
via on_click CALLBACKS, which run BEFORE the fragment re-renders — so
arm/confirm/cancel take effect in a single click without page flash.
'Load' escalates to a full app rerun because it swaps the main-page feed.

Note: we deliberately use INLINE confirms instead of @st.dialog — calling
a dialog from inside a fragment kept the modal stuck open on 1.62.
"""

import streamlit as st

from core import cache_manager


def render_sidebar() -> None:
    """Render the sidebar: Usage Stats, Starred link, History fragment."""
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

        # Auto-monitoring shortcut (Gap 1) with a live running count.
        monitors = cache_manager.get_monitors()
        running = sum(
            1 for m in monitors if m.get("active") and not m.get("paused")
        )
        if st.button(
            f"🛰️ Monitoring {f'· {running} running' if running else ''}",
            use_container_width=True,
        ):
            st.session_state["view"] = "monitoring"
            st.rerun(scope="app")

        saved = cache_manager.get_saved_leads()
        st.header(f"⭐ Starred · {len(saved)}")
        if st.button(
            f"View all starred ({len(saved)}) →",
            use_container_width=True,
        ):
            st.session_state["view"] = "saved"
            st.rerun(scope="app")

        st.divider()

        # Exit affordance: only after an archived session was loaded.
        # Placed ABOVE the history list so it is the first thing a user sees
        # after Load — resets the feed back to a fresh search form.
        if st.session_state.get("loaded_from_archive"):
            if st.button("New Search", type="primary", use_container_width=True):
                for k in ("results", "last_search_failed",
                          "last_error_msg", "last_info_msg",
                          "loaded_from_archive"):
                    st.session_state.pop(k, None)
                st.session_state["user_prompt"] = ""
                st.session_state["service_description"] = ""
                st.session_state["view"] = "search"
                # Bump the feed container key + explicit rerun so the old
                # archive's cards are fully removed from the browser DOM.
                st.session_state["feed_version"] = (
                    st.session_state.get("feed_version", 0) + 1
                )
                st.rerun(scope="app")

        _history_fragment()

        st.divider()
        # Custom collapse toggle (the system header — and its hamburger — is
        # removed entirely, so this is the only way to hide the sidebar).
        if st.button("◀ Hide sidebar", use_container_width=True, key="sb_collapse_btn"):
            st.session_state["_sb_collapsed"] = True
            st.rerun(scope="app")


def _history_fragment() -> None:
    """Search History panel — plain function, NO fragment.

    IMPORTANT: no @st.fragment here. With a fragment, clicking Load/Cancel
    only reruns the sidebar, so the main-page feed never refreshes with the
    loaded results and confirm-state changes can be lost in the browser.
    on_click callbacks run BEFORE the script body, so arm/confirm/cancel
    still take effect in a single click on a full-app rerun.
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
    armed = st.session_state.setdefault("armed_delete", {})

    # ---- callbacks: run BEFORE the fragment re-renders ----
    def _arm(qh: str):
        armed[qh] = True

    def _cancel(qh: str):
        armed.pop(qh, None)

    def _confirm(qh: str):
        cache_manager.delete_search(qh)
        armed.pop(qh, None)

    def _bump_feed():
        # New key every Load/New-Search: the browser treats the feed container
        # as a brand-new element and fully removes the previous feed's DOM.
        st.session_state["feed_version"] = (
            st.session_state.get("feed_version", 0) + 1
        )

    for s in shown:
        title = (s["query_text"] or "untitled")[:40]
        created = (s["created_at"] or "")[:16].replace("T", " ")
        svc = s["service_description"]
        meta = f"{created} · {s["n_results"]} leads"
        if svc:
            meta += f" · {svc[:24]}"
        qh = s["query_hash"]

        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(meta)
            if armed.get(qh):
                c_yes, c_no = st.columns(2)
                c_yes.button(
                    "Confirm",
                    key=f"delok_{qh}",
                    type="primary",
                    use_container_width=True,
                    on_click=_confirm,
                    args=(qh,),
                )
                c_no.button(
                    "Cancel",
                    key=f"delno_{qh}",
                    use_container_width=True,
                    on_click=_cancel,
                    args=(qh,),
                )
            else:
                b_load, b_del = st.columns(2)
                # DIRECT-IF + explicit app rerun (NOT on_click): the callback
                # form relies on Streamlit's automatic rerun, which in the real
                # browser can leave the OLD feed's DOM behind — producing mixed
                # cards from two searches (or no cards) on sequential Loads.
                # Setting state here and calling st.rerun(scope="app") forces a
                # clean full rerun with the new feed (git: 50dc7dd regression).
                with b_load:
                    if b_load.button(
                        "Load", key=f"load_{qh}", use_container_width=True
                    ):
                        loaded = cache_manager.load_search(qh)
                        if loaded is not None:
                            st.session_state["loaded_from_archive"] = True
                            st.session_state["results"] = loaded
                            st.session_state["user_prompt"] = s["query_text"]
                            st.session_state["service_description"] = svc
                            st.session_state["view"] = "search"
                            _bump_feed()
                            st.rerun(scope="app")
                with b_del:
                    b_del.button(
                        "Delete",
                        key=f"del_{qh}",
                        use_container_width=True,
                        on_click=_arm,
                        args=(qh,),
                    )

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

        _history_fragment()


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
        # only one confirmation UI open at a time
        st.session_state["confirm_clear_history"] = False

    def _arm_clear_all():
        armed.clear()
        st.session_state["confirm_clear_history"] = True

    def _cancel(qh: str):
        armed.pop(qh, None)

    def _confirm(qh: str):
        cache_manager.delete_search(qh)
        armed.pop(qh, None)

    def _load(qh: str, query_text: str, service_description: str):
        loaded = cache_manager.load_search(qh)
        if loaded is not None:
            st.session_state["loaded_from_archive"] = True
            st.session_state["results"] = loaded
            st.session_state["user_prompt"] = query_text
            st.session_state["service_description"] = service_description
            st.session_state["view"] = "search"

    def _cancel_clear_all():
        st.session_state["confirm_clear_history"] = False
        armed.clear()

    def _delete_everything():
        cache_manager.clear_all_searches()
        st.session_state["confirm_clear_history"] = False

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
                b_load.button(
                    "Load",
                    key=f"load_{qh}",
                    use_container_width=True,
                    on_click=_load,
                    args=(qh, s["query_text"], svc),
                )
                b_del.button(
                    "Delete",
                    key=f"del_{qh}",
                    use_container_width=True,
                    on_click=_arm,
                    args=(qh,),
                )

    # Type-to-confirm nuclear option, inline in the same fragment.
    if st.session_state.get("confirm_clear_history"):
        st.warning(f"This deletes ALL {len(searches)} searches permanently.")
        typed = st.text_input('Type "ChirpSieve" to confirm', key='clear_all_typed')
        c_yes, c_no = st.columns(2)
        c_yes.button(
            "Delete everything",
            key="clear_all_delete",
            type="primary",
            disabled=typed.strip() != "ChirpSieve",
            use_container_width=True,
            on_click=_delete_everything,
        )
        c_no.button(
            "Cancel",
            key="clear_all_cancel",
            use_container_width=True,
            on_click=_cancel_clear_all,
        )
    elif st.button("Clear all…", key="clear_all_arm", on_click=_arm_clear_all):
        pass

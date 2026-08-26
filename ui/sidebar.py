"""Sidebar rendering (ARCHITECTURE.md §4.5).

Sections: Usage Stats and Search History (permanent store).
Presentation-only — no external API calls (AGENT.md Rule 3).

API keys are deliberately NOT editable from the UI: secrets must never be
rendered into the browser (a password field still ships the value to the
client). Edit the .env file directly — see README / .env.example.
"""

import streamlit as st

from core import cache_manager


def render_sidebar() -> None:
    """Render the sidebar: Usage Stats and Search History."""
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
        if not saved:
            st.caption("Star a lead in the feed to keep it here forever.")
        else:
            for t in saved:
                snippet = (t.content or "")[:70]
                with st.expander(f"{t.author_name} — {t.relevance_score}/100"):
                    st.write(t.content)
                    if t.tweet_url:
                        st.link_button("Open on X ↗", t.tweet_url)
                    if st.button("Remove", key=f"unsave_{t.tweet_id}"):
                        cache_manager.delete_saved_lead(t.tweet_id)
                        st.rerun()

        st.divider()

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
        else:
            shown = searches[:15]
            scope = f" of {len(searches)}" if query_filter else ""
            st.caption(f"Latest {len(shown)}{scope}")
            for s in shown:
                title = (s["query_text"] or "untitled")[:40]
                created = (s["created_at"] or "")[:16].replace("T", " ")
                svc = s["service_description"]
                meta = f"{created} · {s['n_results']} leads"
                if svc:
                    meta += f" · {svc[:24]}"
                with st.container(border=True):
                    st.markdown(f"**{title}**")
                    st.caption(meta)
                    b_load, b_del = st.columns(2)
                    with b_load:
                        if st.button(
                            "Load",
                            key=f"load_{s['query_hash']}",
                            use_container_width=True,
                        ):
                            loaded = cache_manager.load_search(s["query_hash"])
                            if loaded is not None:
                                st.session_state["results"] = loaded
                                st.session_state["user_prompt"] = s["query_text"]
                                st.session_state["service_description"] = s[
                                    "service_description"
                                ]
                                st.rerun()
                    with b_del:
                        if st.button(
                            "Delete",
                            key=f"del_{s['query_hash']}",
                            use_container_width=True,
                        ):
                            cache_manager.delete_search(s["query_hash"])
                            st.rerun()

        # Two-step destructive action: the first click only arms confirmation,
        # so a stray click can never wipe the permanent archive.
        if not searches:
            return

        if st.session_state.get("confirm_clear_history"):
            st.warning(f"Delete ALL {len(searches)} listed searches?")
            c_yes, c_no = st.columns(2)
            if c_yes.button("Yes, delete", type="primary"):
                cache_manager.clear_all_searches()
                st.session_state["confirm_clear_history"] = False
                st.rerun()
            if c_no.button("Cancel"):
                st.session_state["confirm_clear_history"] = False
                st.rerun()
        else:
            if st.button("Clear all…"):
                st.session_state["confirm_clear_history"] = True
                st.rerun()

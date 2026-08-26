"""Sidebar rendering (ARCHITECTURE.md §4.5).

Sections: 📊 Usage Stats and 🕘 Search History (permanent store).
Presentation-only — no external API calls (AGENT.md Rule 3).

API keys are deliberately NOT editable from the UI: secrets must never be
rendered into the browser (a password field still ships the value to the
client). Edit the .env file directly instead — see README / .env.example.
"""

import streamlit as st


def render_sidebar() -> None:
    """Render the sidebar: Usage Stats and Search History."""
    with st.sidebar:
        st.header("📊 Usage Stats")
        search_count = st.session_state.get("search_count", 0)
        last_source = st.session_state.get("last_source", "—")
        st.metric("Searches this session", search_count)
        st.metric("Last source used", last_source)

        st.divider()

        st.header("🕘 Search History")
        st.caption("Results are saved permanently — load or delete any time.")

        from core import cache_manager

        searches = cache_manager.list_searches()
        if not searches:
            st.caption("No saved searches yet.")
        for s in searches[:15]:
            title = (s["query_text"] or "untitled")[:40]
            with st.container(border=True):
                st.markdown(f"**{title}**")
                created = (s["created_at"] or "")[:16].replace("T", " ")
                svc = s["service_description"]
                meta = f"{created} · {s['n_results']} leads"
                if svc:
                    meta += f" · {svc[:24]}"
                st.caption(meta)
                b_load, b_del = st.columns(2)
                with b_load:
                    if st.button(
                        "📂 Load", key=f"load_{s['query_hash']}", use_container_width=True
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
                        "🗑️ Delete", key=f"del_{s['query_hash']}", use_container_width=True
                    ):
                        cache_manager.delete_search(s["query_hash"])
                        st.rerun()
        if searches:
            if st.button("🧹 Clear ALL history", type="primary"):
                cache_manager.clear_all_searches()
                st.rerun()

"""Sidebar rendering (ARCHITECTURE.md §4.5).

Sections: ⚙️ Settings (env-var editing), 📊 Usage Stats, and 🕘 Search
History (permanent store). Presentation-only — no external API calls
(AGENT.md Rule 3). Saving keys uses ``dotenv.set_key`` to write to the
local .env file.
"""

import os

import streamlit as st
from dotenv import set_key

# The 4 environment variables editable from the UI (TwtAPI-only build).
_ENV_FIELDS = [
    ("TWTAPI_KEY", "TwtAPI Key", True),
    ("LLM_API_KEY", "LLM API Key", True),
    ("LLM_BASE_URL", "LLM Base URL", False),
    ("LLM_MODEL", "LLM Model", False),
]

_ENV_PATH = ".env"


def render_sidebar() -> None:
    """Render the sidebar: Settings, Usage Stats, and Search History."""
    with st.sidebar:
        st.header("⚙️ Settings")
        st.caption("Switch LLM providers by editing the base URL, key, and model.")

        with st.form("settings_form"):
            values: dict[str, str] = {}
            for env_key, label, is_secret in _ENV_FIELDS:
                current = os.getenv(env_key, "") or ""
                values[env_key] = st.text_input(
                    label,
                    value=current,
                    type="password" if is_secret else "default",
                )
            saved = st.form_submit_button("💾 Save Keys")

        if saved:
            try:
                for env_key, value in values.items():
                    # Persist to the local .env; empty values are still written
                    # so the user can clear a key intentionally.
                    set_key(_ENV_PATH, env_key, value)
                st.warning("Restart the app to apply new keys.")
            except OSError as e:
                st.error(f"Could not write .env: {e}")

        st.divider()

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

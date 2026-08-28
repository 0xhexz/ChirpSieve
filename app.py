"""ChirpSieve — Streamlit application entry point.

Loads environment, initializes the SQLite database (short-term cache +
saved_leads), sets page config, injects CSS, renders the sidebar, and wires the
search inputs to the ``process_query`` pipeline. This module is the only place
the UI and core layers are joined together.
"""

import logging
import queue
import time
import threading
from collections.abc import Callable

import streamlit as st
from dotenv import load_dotenv

from core import cache_manager
from core.cache_manager import get_saved_leads, initialize_db
from config import settings
from core.errors import SearchCancelled, SearchError
from core.query_processor import build_keyword_structured_query, process_query
from ui.components import render_results_feed, render_saved_view
from ui.sidebar import render_sidebar
from ui.styles import inject_css

logger = logging.getLogger(__name__)


def _check_password() -> bool:
    """Password gate so the deployed app stays private. Credentials come from
    environment variables (CHIRPSIEVE_USERNAME / CHIRPSIEVE_PASSWORD) or
    .streamlit/secrets.toml under [auth]. Returns True when the session is
    unlocked."""
    if st.session_state.get("authenticated"):
        return True
    st.title("🔒 ChirpSieve")
    st.caption("Private — sign in to continue.")
    user = st.text_input("Username", key="login_username")
    pw = st.text_input("Password", type="password", key="login_password")
    if st.button("Sign in", type="primary", key="login_btn"):
        import os
        expected_user = os.environ.get("CHIRPSIEVE_USERNAME") or st.secrets.get("auth", {}).get("username", "")
        expected_pw = os.environ.get("CHIRPSIEVE_PASSWORD") or st.secrets.get("auth", {}).get("password", "")
        if expected_user and expected_pw and user.strip() == expected_user and pw == expected_pw:
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Wrong username or password. Try again.")
    return False


def main() -> None:
    """Run the ChirpSieve Streamlit app."""
    load_dotenv()
    initialize_db()
    st.set_page_config(
        page_title="ChirpSieve", page_icon="🎯", layout="wide",
        initial_sidebar_state="expanded",
    )
    st.session_state.setdefault("light_mode", True)  # default: light everywhere
    inject_css()

    if not _check_password():
        return  # locked — nothing below renders until unlocked

    # One stable provenance tag per browser session, stored alongside every
    # search so the History panel can group/filter by it.
    import uuid

    st.session_state.setdefault("session_id", uuid.uuid4().hex)

    # Header: brand left; the theme toggle floats on the system header bar
    # (positioned via CSS in ui/styles.py, top-right of stHeader).
    st.title("🎯 ChirpSieve")
    st.caption("Find people actively asking to buy your service.")
    mode_label = "☀️ Light mode" if st.session_state["light_mode"] else "🌙 Dark mode"
    st.toggle(mode_label, key="light_mode", value=True)

    inject_css()

    render_sidebar()

    saved_leads = get_saved_leads()

    # Page router — the sidebar buttons flip between the search and saved pages.
    view = st.session_state.get("view")
    if view == "saved":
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


def _run_search_worker(q, cancel_evt, prompt, service, tf, cs, ce, sid,
                       structured_query=None, skip_tweet_ids=None, save=True):
    """Pipeline thread: pushes ('evt'|'done'|'cancelled'|'error', payload).

    ``structured_query`` (optional) short-circuits the LLM planning step — used
    by keyword search mode (Gap 2).
    """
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
            structured_query=structured_query,
            skip_tweet_ids=skip_tweet_ids,
            save=save,
        )
        q.put(("done", res))
    except SearchCancelled:
        q.put(("cancelled", None))
    except SearchError as se:
        q.put(("error", se))
    except Exception as e:  # noqa: BLE001
        q.put(("exception", e))


def _start_search_worker(
    q: queue.Queue,
    cancel_evt: threading.Event,
    prompt: str,
    service: str,
    tf: str,
    cs,
    ce,
    sid: str,
    keyword_sq=None,
    skip_tweet_ids=None,
    save: bool = True,
    label: str = "Starting live search…",
) -> None:
    """Reset the live status and spawn the pipeline thread."""
    st.session_state["search_log"] = []
    st.session_state["search_label"] = label
    st.session_state["cancel_search"] = cancel_evt
    threading.Thread(
        target=_run_search_worker,
        args=(q, cancel_evt, prompt, service, tf, cs, ce, sid),
        kwargs={
            "structured_query": keyword_sq,
            "skip_tweet_ids": skip_tweet_ids,
            "save": save,
        },
        daemon=True,
    ).start()


def _render_live_panel(q: queue.Queue, cancel_evt: threading.Event) -> None:
    """Live progress fragment (run_every=1) for a running search.

    Ends with a full app rerun once the worker pushes a terminal event.
    """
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
            st.session_state["new_ids"] = set()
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


def render_search_page() -> None:
    """Search form + staged pipeline + results feed (the home page)."""
    # Apply any pending keyword fill from the niche chips BEFORE the widget
    # renders (Streamlit forbids modifying a widget key after it is created).
    _fill = st.session_state.pop("kw_fill", "")
    if _fill:
        st.session_state["user_prompt"] = _fill

    # Search mode: natural-language (LLM plans the query) or raw keywords
    # (direct Twitter query, no LLM call — Gap 2, bounty requires both).
    keyword_mode = st.radio(
        "Search mode",
        ["✨ Natural language", "🔍 Keywords"],
        horizontal=True,
        index=0,
        key="search_mode",
        help=(
            "Natural language: the AI turns your sentence into a search plan. "
            "Keywords: type comma-separated terms for a direct, instant query."
        ),
    ) == "🔍 Keywords"
    if keyword_mode:
        user_prompt = st.text_input(
            "Keywords (comma-separated)",
            key="user_prompt",
            placeholder="e.g. video editor, AI workflow, chatbot",
            help=(
                "Short topic words (1-3 words each) are auto-matched with "
                "buyer-intent phrases (need, looking for, hire…). Complete "
                "phrases like 'looking for a video editor' work too."
            ),
        )
        # One-click proven niches: fills the keyword box so the user can try a
        # battle-tested query instantly (no search auto-triggered — review first).
        # PROVEN NICHE KEYWORDS are SHORT topic terms only (1-3 words) — the
        # builder ANDs them with buyer-intent verbs automatically (Format C,
        # docs/KEYWORD_FORMAT_RESEARCH.md), so full sentences are unnecessary.
        _NICHES = (
            ("🎬 AI UGC",
             "AI UGC, UGC ads, AI video creator, AI video ads, faceless video"),
            ("⚙️ Workflows",
             "AI workflow, AI automation, n8n, make.com, AI agent"),
            ("🎞️ Video Edit",
             "video editor, video editing, YouTube editor, podcast editor, shorts editor"),
            ("🤖 Chatbot",
             "AI chatbot, chatbot, custom GPT, ChatGPT, GPT integration"),
            ("🌐 Web Design",
             "website, landing page, web designer, web design, ecommerce site"),
        )
        st.caption("**Try a proven niche** — click to fill:")
        _cols = st.columns(len(_NICHES))
        for _col, (_label, _kws) in zip(_cols, _NICHES):
            with _col:
                if st.button(
                    _label, key=f"kw_{_label}", use_container_width=True,
                ):
                    st.session_state["kw_fill"] = _kws
                    st.rerun(scope="app")
    else:
        user_prompt = st.text_input(
            "Search",
            key="user_prompt",
            placeholder="e.g. people looking for someone to build an AI chatbot",
        )
    # When the timeframe changes, snap "Max tweets to fetch" to the recommended
    # value for that window (100/24h, 200/7d, 400/30d; custom keeps user choice).
    if keyword_mode:
        # Keyword mode is self-contained: the keywords ARE the service, so no
        # separate "What service do you sell?" field — effective_service falls
        # back to the keywords (app.py), giving the intent classifier exactly
        # the context it needs (config/prompts.py BATCH_*_PROMPT).
        service_description = ""
    else:
        service_description = st.text_input(
            "What service do you sell?",
            key="service_description",
            placeholder="e.g. custom AI workflows and automation",
        )

    # Every search pulls the freshest results the API allows — no manual
    # timeframe or tweet-count controls. The crawler pages until the API's
    # cursor runs out (~2-3 pages / up to ~55 unique tweets per query).
    tf = None
    custom_start = None
    custom_end = None

    # First-run guidance (NATURAL-LANGUAGE mode only): three proven niches,
    # one click to fill the box. Keyword mode has its own chips above — showing
    # both made the section render twice.
    if not keyword_mode and st.session_state.get("results") is None:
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

    kw_sq = (
        build_keyword_structured_query(user_prompt.strip())
        if keyword_mode and user_prompt.strip()
        else None
    )
    effective_service = service_description.strip() or user_prompt.strip()

    # Stale-flag guards (inputs vanished or invalid between phases).
    if running and not user_prompt.strip():
        st.warning("Enter a search prompt first.")
        st.session_state["running_search"] = False

    # --- Search flow: manual search ---
    if st.session_state.get("running_search") and user_prompt.strip():
        cancel_evt = threading.Event()
        q: queue.Queue = queue.Queue()
        _start_search_worker(
            q, cancel_evt, user_prompt.strip(), effective_service,
            None, None, None,
            st.session_state["session_id"],
            keyword_sq=kw_sq,
        )
        _render_live_panel(q, cancel_evt)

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
            render_results_feed(results, new_ids=st.session_state.get("new_ids"))
    elif not st.session_state.get("last_search_failed"):
        st.info(
            "No relevant tweets found. Try rephrasing the search."
        )





if __name__ == "__main__":
    main()

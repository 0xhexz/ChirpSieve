"""🛰️ Auto Monitoring page (Gap 1, multi-monitor).

Layout (top → bottom):
1. Header + overview metrics (running / paused / new leads / calls-per-month).
2. **➕ New Monitoring** — opens the create form.
3. Create/Edit form (static widgets — deliberately OUTSIDE the live fragment,
   so 5-second fragment ticks never reset the user's typing).
4. Telegram delivery settings (add/remove recipients).
5. Monitor cards — rendered by the live engine fragment in ``app.py``
   (``run_every=5``) so countdowns tick and new counts update on their own.

All data is read from SQLite every render; worker threads write to the DB
directly (no Streamlit session_state from threads).
"""

import time
import uuid
from datetime import datetime, timedelta, timezone

import streamlit as st

from core import cache_manager, monitor_manager, telegram_bot
from core.monitor_manager import monthly_calls

# Display labels → seconds. 5 min is the most aggressive option; 30 min is
# default; 24 hours is the longest. The free tier (≈300 calls/mo) fits when
# a single monitor runs at ≥60 min.
INTERVAL_OPTIONS = {
    "5 min": 300,
    "10 min": 600,
    "15 min": 900,
    "30 min": 1800,
    "60 min": 3600,
    "3 hours": 10800,
    "6 hours": 21600,
    "12 hours": 43200,
    "24 hours": 86400,
}
DEFAULT_INTERVAL = "30 min"

_TIMEFRAME_OPTIONS = [
    "⚡ Past 24 Hours (Recommended for monitoring)",
    "🔥 Past 7 Days",
    "📅 Past 30 Days",
    "⚙️ Custom Date Range...",
]
_TIMEFRAME_MAP = {
    "⚡ Past 24 Hours (Recommended for monitoring)": "24h",
    "🔥 Past 7 Days": "7d",
    "📅 Past 30 Days": "30d",
    "⚙️ Custom Date Range...": "custom",
}


def fmt_countdown(secs: float) -> str:
    """'mm:ss' (or 'h:mm:ss' past an hour) countdown for monitor cards."""
    total = max(0, int(secs))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# --------------------------------------------------------------------------- page


def render_monitor_page() -> None:
    """Static top half of the Monitoring page (header, form, TG settings)."""
    st.subheader("🛰️ Auto Monitoring")
    st.caption(
        "Monitors re-check Twitter on a schedule and push **new** matching "
        "posts to Telegram instantly. They keep running even while you browse "
        "other pages — and survive app restarts."
    )

    monitors = cache_manager.get_monitors()
    running = sum(1 for m in monitors if m.get("active") and not m.get("paused"))
    paused = sum(1 for m in monitors if m.get("paused"))
    total_new = sum(m.get("new_count", 0) for m in monitors)
    agg = monitor_manager.aggregate_monthly_calls(monitors)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("🟢 Running", running)
    c2.metric("⏸ Paused", paused)
    c3.metric("🔔 New leads", total_new)
    c4.metric("TwtAPI calls/mo", f"≈{agg:,}" + (" ⚠️" if agg > 300 else ""))

    if st.button("➕ New Monitoring", key="new_monitor_btn", type="primary",
                 use_container_width=True):
        st.session_state["monitor_form"] = {"mode": "new", "form_id": uuid.uuid4().hex}
        st.rerun(scope="app")

    form = st.session_state.get("monitor_form")
    if form:
        _render_monitor_form(form)

    _render_tg_settings()


def render_monitor_cards() -> None:
    """Monitor cards — called from the live engine fragment (app.py).

    Re-reads the DB every tick so countdowns / new counts update on their own.
    Action buttons (pause / resume / edit / delete / view) mutate the DB and
    trigger a full rerun.
    """
    monitors = cache_manager.get_monitors()
    if not monitors:
        st.info(
            "No monitors yet. Click **➕ New Monitoring** to start watching a "
            "query — new matching tweets will be pushed to Telegram and shown "
            "here with a 🆕 badge."
        )
        return

    # Inline delete confirmation (rendered above the card list).
    confirm_mid = st.session_state.get("confirm_delete_mid")
    if confirm_mid:
        target = next((x for x in monitors if x["monitor_id"] == confirm_mid), None)
        if target:
            n_tweets = len(target.get("last_new_tweets") or [])
            st.warning(
                f"🗑️ Delete monitor **{target.get('name', 'Untitled')}**? This "
                f"permanently removes it **and its {n_tweets} stored tweet(s)** "
                "from the database. **Cannot be undone.**"
            )
            cc1, cc2, cc3 = st.columns([1, 1, 2])
            if cc1.button("❌ Cancel", key=f"del_cancel_{confirm_mid}",
                          use_container_width=True):
                st.session_state.pop("confirm_delete_mid", None)
                st.rerun(scope="app")
            if cc2.button("🗑️ Yes, delete", type="primary",
                          key=f"del_yes_{confirm_mid}",
                          use_container_width=True):
                st.session_state.pop("confirm_delete_mid", None)
                if cache_manager.delete_monitor(confirm_mid):
                    st.session_state.pop("monitor_form", None)
                    st.rerun(scope="app")
                else:
                    st.error("Failed to delete the monitor.")
            st.divider()

    for m in monitors:
        _render_monitor_card(m)


# ------------------------------------------------------------------- monitor card


def _render_monitor_card(m: dict) -> None:
    mid = m["monitor_id"]
    paused = bool(m.get("paused")) or not m.get("active")
    status = "⏸ PAUSED" if paused else "🟢 RUNNING"
    mins = max(1, m.get("interval_s", 1800) // 60)
    next_run = m.get("next_run") or 0
    remain = fmt_countdown(next_run - time.time()) if next_run > time.time() else "now"
    tg = "📡 ON" if m.get("tg_enabled") else "📡 off"
    last = m.get("last_refresh")
    last_s = (last or "")[:16].replace("T", " ") or "never"
    inp = m.get("inputs") or {}
    mode_badge = "🔤 Keywords" if inp.get("keyword_mode") else "✨ NL"
    prompt_preview = (inp.get("prompt") or "")[:44]

    with st.container(border=True):
        st.markdown(
            f"**{m.get('name', 'Untitled')}** · {status} · every {mins} min · "
            f"next in {remain} · 🔔 {m.get('new_count', 0)} new · {tg}"
        )
        _rc = m.get("refresh_count", 0)
        _lf = m.get("last_fetch_count", 0)
        _dur = m.get("last_refresh_duration_s", 0.0)
        stats = (
            f"· ⚙️ refreshed {_rc}× · last fetched {_lf} tweets · "
            f"{_dur:.1f}s"
            if _rc
            else ""
        )
        st.caption(
            f"Last refresh: {last_s}{stats} · [{mode_badge}] `{prompt_preview}`"
            + ("…" if len(prompt_preview) == 44 else "")
        )

        b1, b2, b3, b4 = st.columns([1, 1, 1, 1])
        if paused:
            if b1.button("▶ Resume", key=f"mon_resume_{mid}", use_container_width=True):
                monitor_manager.resume_monitor(mid)
                st.rerun(scope="app")
        else:
            if b1.button("⏸ Pause", key=f"mon_pause_{mid}", use_container_width=True):
                monitor_manager.pause_monitor(mid)
                st.rerun(scope="app")
        if b2.button("✏️ Edit", key=f"mon_edit_{mid}", use_container_width=True):
            st.session_state["monitor_form"] = {
                "mode": "edit", "monitor_id": mid,
                "form_id": f"edit_{mid}",
            }
            st.rerun(scope="app")
        if b3.button("🗑️ Delete", key=f"mon_del_{mid}", use_container_width=True):
            st.session_state["confirm_delete_mid"] = mid
            st.rerun(scope="app")
        has_feed = bool(m.get("last_new_tweets"))
        if b4.button("👀 View feed", key=f"mon_view_{mid}",
                     use_container_width=True, disabled=not has_feed):
            tweets = monitor_manager.tweets_from_json(m.get("last_new_tweets"))
            st.session_state["results"] = tweets
            st.session_state["new_ids"] = {t.tweet_id for t in tweets}
            st.session_state["last_source"] = "Monitor (live)"
            st.session_state["feed_version"] = (
                st.session_state.get("feed_version", 0) + 1
            )
            st.session_state["viewing_feed"] = {
                "monitor": m.get("name", "Untitled"),
                "mode": "🔤 Keywords" if inp.get("keyword_mode") else "✨ NL",
                "timeframe": inp.get("timeframe") or "7d",
            }
            st.session_state["view"] = "search"
            st.rerun(scope="app")


# ------------------------------------------------------------------- form


def _render_monitor_form(form: dict) -> None:
    """Create (mode 'new') or Edit (mode 'edit') form. Uses a stable form_id so
    widget keys survive reruns; ALL widgets are keyed with that prefix."""
    form_id = form.get("form_id") or uuid.uuid4().hex
    editing = form.get("mode") == "edit"
    existing = (
        cache_manager.get_monitor(form["monitor_id"])
        if editing
        else None
    )
    prefill = form.get("prefill") or {}

    p = existing.get("inputs") if existing else prefill.get("inputs") or {}
    title = "✏️ Edit Monitor" if editing else "➕ New Monitoring"
    st.markdown(f"#### {title}")

    # Search-mode radio lives OUTSIDE the form (like the home search page).
    # Inside a st.form, Streamlit batches widget state — a radio change would
    # not re-render the conditional fields (service box vs keyword box) until
    # submit, which made the two modes look identical in the browser. With the
    # radio in the page body, clicking it reruns the script and the form fields
    # switch instantly. Form widgets keep their values via their keys.
    kw_mode = bool(p.get("keyword_mode"))
    mode = st.radio(
        "Search mode",
        ["✨ Natural language", "🔍 Keywords"],
        index=1 if kw_mode else 0,
        key=f"monf_{form_id}_mode",
        horizontal=True,
    )

    with st.form(key=f"monitor_form_{form_id}"):
        name = st.text_input(
            "Monitor name",
            value=existing.get("name") if existing else (prefill.get("name") or ""),
            key=f"monf_{form_id}_name",
            placeholder="e.g. Video editor leads",
        )
        prompt = st.text_input(
            "Search" if mode == "✨ Natural language" else "Keywords (comma-separated)",
            value=p.get("prompt", ""),
            key=f"monf_{form_id}_prompt",
            placeholder=(
                "e.g. people looking for someone to build an AI chatbot"
                if mode == "✨ Natural language"
                else "e.g. video editor, AI workflow"
            ),
        )
        service = ""
        if mode == "✨ Natural language":
            service = st.text_input(
                "What service do you sell?",
                value=p.get("service", ""),
                key=f"monf_{form_id}_service",
            )
        tf_label = st.selectbox(
            "Lead Freshness (Timeframe)",
            _TIMEFRAME_OPTIONS,
            index=_TIMEFRAME_OPTIONS.index(
                next((o for o in _TIMEFRAME_OPTIONS if _TIMEFRAME_MAP[o] == p.get("timeframe")), _TIMEFRAME_OPTIONS[0])
            ),
            key=f"monf_{form_id}_tf",
        )
        custom_start = custom_end = None
        if tf_label == "⚙️ Custom Date Range...":
            cd1, cd2 = st.columns(2)
            with cd1:
                custom_start = st.date_input(
                    "From Date",
                    value=datetime.now(timezone.utc).date() - timedelta(days=7),
                    key=f"monf_{form_id}_cs",
                )
            with cd2:
                custom_end = st.date_input(
                    "To Date",
                    value=datetime.now(timezone.utc).date(),
                    key=f"monf_{form_id}_ce",
                )
        cur_interval = existing.get("interval_s") if existing else None
        interval_label = st.selectbox(
            "Refresh interval",
            list(INTERVAL_OPTIONS.keys()),
            index=list(INTERVAL_OPTIONS.keys()).index(
                next(
                    (lbl for lbl, secs in INTERVAL_OPTIONS.items() if secs == cur_interval),
                    DEFAULT_INTERVAL,
                )
            ),
            key=f"monf_{form_id}_interval",
            help="How often to re-check Twitter for NEW matching posts. ≥60 min fits the free tier.",
        )
        tg_ok = telegram_bot.is_configured()
        tg_enabled = st.checkbox(
            "📡 Push new tweets to Telegram",
            value=existing.get("tg_enabled", False) if existing else False,
            disabled=not tg_ok,
            key=f"monf_{form_id}_tg",
            help=(
                "Sends each new tweet to your recipients instantly."
                if tg_ok
                else "Add TG_BOT_TOKEN to .env to enable Telegram delivery."
            ),
        )
        submit_col, cancel_col = st.columns(2)
        with submit_col:
            submitted = st.form_submit_button("💾 Save monitor", type="primary",
                                              use_container_width=True)
        with cancel_col:
            cancelled = st.form_submit_button("Cancel", use_container_width=True)

    if cancelled:
        st.session_state.pop("monitor_form", None)
        st.rerun(scope="app")
    if submitted:
        tf_val = _TIMEFRAME_MAP[tf_label]
        inputs = {
            "prompt": prompt.strip(),
            "service": service.strip(),
            "timeframe": tf_val,
            "custom_start": str(custom_start) if custom_start else None,
            "custom_end": str(custom_end) if custom_end else None,
            "keyword_mode": mode == "🔍 Keywords",
        }
        if tf_val == "custom" and custom_start and custom_end and custom_start > custom_end:
            st.error("From date must be on or before To date.")
        elif not prompt.strip():
            st.error("Enter a search prompt or keywords first.")
        else:
            interval_s = INTERVAL_OPTIONS[interval_label]
            if editing:
                monitor_manager.update_monitor(
                    form["monitor_id"],
                    name=name,
                    inputs=inputs,
                    interval_s=interval_s,
                    tg_enabled=tg_enabled,
                )
            else:
                monitor_manager.create_monitor(
                    name, inputs, interval_s, tg_enabled=tg_enabled
                )
            st.session_state.pop("monitor_form", None)
            st.rerun(scope="app")


# -------------------------------------------------------------- TG settings


def _render_tg_settings() -> None:
    st.divider()
    st.markdown("#### 📡 Telegram delivery")
    if not telegram_bot.is_configured():
        st.warning(
            "Add **`TG_BOT_TOKEN`** to your `.env` file to enable Telegram "
            "delivery. Monitors still work without it — you just won't get "
            "push notifications."
        )
        return
    st.caption(
        "New tweets from monitors with Telegram enabled are sent to every "
        "recipient below, instantly."
    )
    users = cache_manager.get_tg_users()

    with st.form(key="tg_add_form"):
        ca, cb, cc = st.columns([1.2, 1.2, 1])
        with ca:
            chat_id = st.text_input("Chat ID", key="tg_chat_id",
                                    placeholder="e.g. 123456789")
        with cb:
            label = st.text_input("Label", key="tg_label",
                                  placeholder="e.g. My phone")
        with cc:
            st.write("")
            added = st.form_submit_button("➕ Add recipient",
                                          use_container_width=True)
        if added and chat_id.strip():
            if chat_id.strip().lstrip("-").isdigit():
                cache_manager.add_tg_user(chat_id, label)
                st.rerun(scope="app")
            else:
                st.error("Chat ID must be a number — ask @userinfobot on Telegram.")

    if not users:
        st.caption("No recipients yet — add one above.")
    for u in users:
        c1, c2 = st.columns([4, 1])
        c1.write(f"`{u['chat_id']}` — {u['label'] or 'unlabelled'}")
        if c2.button("Remove", key=f"tg_rm_{u['chat_id']}",
                     use_container_width=True):
            cache_manager.remove_tg_user(u["chat_id"])
            st.rerun(scope="app")

"""Reusable Streamlit UI components (ARCHITECTURE.md §4.5).

Renders the results feed, per-tweet cards, colored score badges, and the
filter/export row. This module is presentation-only: it never calls TwtAPI,
OpenAI, or any external service (AGENT.md Rule 3) — it only receives already
scored :class:`NormalizedTweet` objects from ``core.query_processor``.
"""

import csv
import html
import io
from datetime import datetime, timezone

import streamlit as st

from config import settings
from core.cache_manager import get_saved_leads
from core.data_models import NormalizedTweet


def _score_tier(score: int) -> str:
    """Return the CSS tier ('high' | 'medium' | 'low') for a score."""
    if score >= settings.RELEVANCE_SCORE_HIGH:
        return "high"
    if score >= settings.RELEVANCE_SCORE_MEDIUM:
        return "medium"
    return "low"


def _relative_time(dt: datetime) -> str:
    """Return a short human-friendly 'time ago' string for a datetime."""
    now = datetime.now(timezone.utc)
    # Treat naive datetimes as UTC to avoid subtraction errors.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    seconds = (now - dt).total_seconds()
    if seconds < 0:
        seconds = 0
    minutes = seconds / 60
    hours = minutes / 60
    days = hours / 24
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{int(minutes)} min ago"
    if hours < 24:
        return f"{int(hours)}h ago"
    if days < 30:
        return f"{int(days)}d ago"
    return dt.strftime("%b %d, %Y")


_INTENT_CHIP = {
    "seeking_help": ("Buyer", "chip-buyer"),
    "general_discussion": ("Chat", "chip-chat"),
}


def render_tweet_card(tweet: NormalizedTweet, is_saved: bool = False,
                      is_new: bool = False) -> None:
    """Render one tweet card.

    Shows the score badge, an intent chip (Buyer / Chat), author line,
    content, engagement/timestamp meta, the AI note, and an X link.
    The star bookmark button sits INSIDE the card frame, top-right.
    ``is_new`` (monitor refresh) adds a 🆕 NEW chip next to the badge.

    Args:
        tweet: The scored tweet to render.
        is_saved: Already in the Saved Leads store (star renders disabled).
    """
    tier = _score_tier(tweet.relevance_score)
    chip_label, chip_class = _INTENT_CHIP.get(
        tweet.intent_label,
        ((tweet.intent_label or "lead").title(), "chip-chat"),
    )

    followers = tweet.author_followers
    if followers >= 1000:
        followers_str = f"{followers / 1000:.1f}K"
    else:
        followers_str = str(followers)

    # Escape all user-controlled text before embedding in HTML.
    author_name = html.escape(tweet.author_name or "Unknown")
    author_handle = html.escape(tweet.author_handle or "")
    content = html.escape(tweet.content or "")
    reasoning = html.escape(tweet.reasoning or "")
    tweet_url = html.escape(tweet.tweet_url or "#", quote=True)

    note_html = (
        f'<div class="chirp-note"><span class="note-tag">AI</span>{reasoning}</div>'
        if reasoning
        else ""
    )

    # Absolute timestamp — the bounty requires an explicit timestamp, and a
    # relative "2h ago" alone is ambiguous. Show the absolute date in-line and
    # the full time-of-day (with TZ) on hover.
    created_dt = tweet.created_at
    if created_dt.tzinfo is None:
        created_dt = created_dt.replace(tzinfo=timezone.utc)
    created_abs = created_dt.strftime("%b %d, %Y")
    created_title = created_dt.strftime("%b %d, %Y at %I:%M %p %Z")

    card_html = f"""
    <div class="chirp-card score-{tier}">
        <span class="chirp-badge score-{tier}">{tweet.relevance_score}/100</span>
        {"<span class='chirp-chip chip-new'>🆕 NEW</span>" if is_new else ""}<span class="chirp-chip {chip_class}">{chip_label}</span>
        <div class="chirp-author">{author_name}
            <span class="chirp-handle">@{author_handle} · {followers_str} followers</span>
        </div>
        <div class="chirp-content">{content}</div>
        <div class="chirp-meta">{_relative_time(tweet.created_at)}
            &nbsp;·&nbsp; <span class="chirp-date" title="{created_title}">{created_abs}</span>
            &nbsp;·&nbsp; {tweet.likes} likes &nbsp;·&nbsp; {tweet.retweets} reposts
            &nbsp;·&nbsp; <a href="{tweet_url}" target="_blank">Open on X ↗</a>
        </div>
        {note_html}
    </div>
    """
    # Card + small bookmark star OUTSIDE on the right. Gold = saved (toggle).
    c_card, c_star = st.columns([11, 1])
    with c_card:
        st.markdown(card_html, unsafe_allow_html=True)
    with c_star:
        st.markdown('<div class="star-top"></div>', unsafe_allow_html=True)
        if st.button(
            "\u2b50" if is_saved else "\u2606",
            key=f"bm_{tweet.tweet_id}",
            use_container_width=True,
        ):
            from core.cache_manager import delete_saved_lead, save_lead

            if is_saved:
                delete_saved_lead(tweet.tweet_id)
            else:
                save_lead(tweet, st.session_state.get("user_prompt", ""))
            st.rerun()


import json
import re


def _get_export_filename(prefix: str, ext: str = "csv") -> str:
    """Generate a clean, unique filename containing the query slug and timestamp."""
    user_prompt = st.session_state.get("user_prompt", "")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", user_prompt.strip().lower()).strip("_")
    if not slug:
        slug = "leads"
    else:
        slug = slug[:25].rstrip("_")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"chirpsieve_{slug}_{prefix}_{timestamp}.{ext}"


def _tweets_to_csv(tweets: list[NormalizedTweet]) -> str:
    """Serialize tweets to a CSV string for download."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "tweet_id",
            "author_name",
            "author_handle",
            "author_followers",
            "content",
            "created_at",
            "likes",
            "retweets",
            "tweet_url",
            "relevance_score",
            "intent_label",
            "reasoning",
            "is_spam",
        ]
    )
    for t in tweets:
        writer.writerow(
            [
                t.tweet_id,
                t.author_name,
                t.author_handle,
                t.author_followers,
                t.content,
                t.created_at.isoformat(),
                t.likes,
                t.retweets,
                t.tweet_url,
                t.relevance_score,
                t.intent_label,
                t.reasoning,
                t.is_spam,
            ]
        )
    return buf.getvalue()





def render_saved_view(saved: list[NormalizedTweet]) -> None:
    """Render the Saved Leads page: each lead as a full card.

    The gold star beside a card un-saves it (same toggle as the feed)."""
    for t in saved:
        render_tweet_card(t, is_saved=True)


def render_results_feed(tweets: list[NormalizedTweet], new_ids: set[str] | None = None) -> None:
    """Render the filter/export row and the scored tweet cards.

    ``new_ids`` (monitor mode) marks cards that arrived in the latest refresh
    with a 🆕 NEW chip — never persisted, purely a UI hint.

    NOTE: deliberately NOT a @st.fragment. The star toggle inside calls
    st.rerun() (scope="app") regardless, so the fragment provided no
    performance benefit. Its widget-key reconciliation in the browser was
    the suspected cause of a ghost 'Find leads' button appearing below
    the feed after archive Load.
    """
    new_ids = new_ids or set()
    saved_ids = {t.tweet_id for t in get_saved_leads()}
    # --- Filter & export row (ARCHITECTURE.md §4.5) ---
    col1, col2 = st.columns([3, 2])
    with col1:
        min_score = st.slider(
            "Minimum Relevance Score",
            min_value=0,
            max_value=100,
            value=settings.RELEVANCE_SCORE_MEDIUM,
            step=5,
            help="Adjust to show more leads or only top-priority buyers.",
        )
    with col2:
        sort_mode = st.selectbox("Sort By", ["Relevance (Highest First)", "Recency (Newest First)"], index=0)

    # Feed-exclusion policy (docs/PROJECT_DECISIONS.md 2026-08-25): confident
    # promotional/off-topic tweets leave the MAIN feed but are never destroyed
    # — they remain viewable under the expander, never exported.
    hidden = [t for t in tweets if t.feed_excluded]
    candidates = [t for t in tweets if not t.feed_excluded]

    filtered = [t for t in candidates if t.relevance_score >= min_score]
    if sort_mode == "Recency (Newest First)":
        filtered = sorted(filtered, key=lambda t: t.created_at, reverse=True)
    else:
        filtered = sorted(filtered, key=lambda t: t.relevance_score, reverse=True)

    # Complete accounting: shown + excluded + below-slider == total evaluated.
    below_slider = len(candidates) - len(filtered)
    header = f"### 🎯 Showing {len(filtered)} leads (out of {len(tweets)} evaluated)"
    extras: list[str] = []
    if hidden:
        extras.append(f"🗂️ {len(hidden)} promotional/off-topic")
    if below_slider > 0:
        extras.append(f"⚙️ {below_slider} below your {min_score}-score slider")
    if extras:
        header += "  ·  " + "  ·  ".join(extras)
    st.markdown(header)


    # Export: one purposeful format — spreadsheets / outreach tracking.
    # (Page itself prints to PDF via browser Ctrl+P; print CSS handles it.)
    st.download_button(
        "Export CSV",
        data=_tweets_to_csv(filtered),
        file_name=_get_export_filename("leads", "csv"),
        mime="text/csv",
        disabled=not filtered,
        use_container_width=False,
    )

    if not filtered:
        st.info("No tweets match the current filter. Lower the minimum score.")
    else:
        for tweet in filtered:
            render_tweet_card(
                tweet,
                is_saved=tweet.tweet_id in saved_ids,
                is_new=tweet.tweet_id in new_ids,
            )

    if hidden:
        with st.expander(
            f"🗂️ Filtered out ({len(hidden)} promotional/off-topic) — nothing is lost, just de-prioritized"
        ):
            for tweet in sorted(hidden, key=lambda t: t.relevance_score, reverse=True):
                render_tweet_card(tweet)



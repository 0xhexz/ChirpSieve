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


def render_tweet_card(tweet: NormalizedTweet, is_saved: bool = False) -> None:
    """Render one tweet card.

    Shows the score badge, an intent chip (Buyer / Chat), author line,
    content, engagement/timestamp meta, the AI note, and an X link.
    The star bookmark button sits INSIDE the card frame, top-right.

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

    body_html = f"""
    <span class="chirp-badge score-{tier}">{tweet.relevance_score}/100</span><span class="chirp-chip {chip_class}">{chip_label}</span>
    <div class="chirp-author">{author_name}
        <span class="chirp-handle">@{author_handle} · {followers_str} followers</span>
    </div>
    <div class="chirp-content">{content}</div>
    <div class="chirp-meta">{_relative_time(tweet.created_at)}
        &nbsp;·&nbsp; {tweet.likes} likes &nbsp;·&nbsp; {tweet.retweets} reposts
        &nbsp;·&nbsp; <a href="{tweet_url}" target="_blank">Open on X ↗</a>
    </div>
    {note_html}
    """

    # Bordered container = the card frame (theme-aware); the star button lives
    # INSIDE it, top-right, exactly like a bookmark affordance.
    with st.container(border=True):
        st.markdown(f'<div class="tier-bar score-{tier}"></div>', unsafe_allow_html=True)
        c_main, c_act = st.columns([9, 1])
        with c_main:
            st.markdown(body_html, unsafe_allow_html=True)
        with c_act:
            st.markdown('<div class="star-spacer"></div>', unsafe_allow_html=True)
            if st.button(
                "★" if is_saved else "☆",
                key=f"save_{tweet.tweet_id}",
                disabled=is_saved,
                use_container_width=True,
                help="Save this lead",
            ):
                from core.cache_manager import save_lead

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


def _tweets_to_json(tweets: list[NormalizedTweet]) -> str:
    """Serialize tweets to formatted JSON string."""
    return json.dumps([t.model_dump(mode="json") for t in tweets], indent=2, default=str)


def _tweets_to_html_report(tweets: list[NormalizedTweet], query_title: str) -> str:
    """Generate a clean standalone HTML report ready for printing, PDF export or sharing."""
    cards_html = ""
    for t in tweets:
        tier = _score_tier(t.relevance_score)
        cards_html += f"""
        <div class="card tier-{tier}">
            <div class="score">Score: {t.relevance_score}/100 | Intent: {t.intent_label}</div>
            <div class="author"><strong>{html.escape(t.author_name)}</strong> (@{html.escape(t.author_handle)}) · {t.author_followers} followers</div>
            <div class="content">{html.escape(t.content)}</div>
            <div class="meta">Date: {t.created_at.strftime('%Y-%m-%d %H:%M UTC')} | Likes: {t.likes} | Retweets: {t.retweets} | <a href="{t.tweet_url}" target="_blank">View Tweet</a></div>
            {f'<div class="note"><strong>AI Note:</strong> {html.escape(t.reasoning)}</div>' if t.reasoning else ''}
        </div>
        """

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>ChirpSieve Report - {html.escape(query_title)}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 30px; color: #222; background: #fff; line-height: 1.5; }}
        h1 {{ color: #1a1a2e; margin-bottom: 4px; }}
        .subtitle {{ color: #666; font-size: 0.95rem; margin-bottom: 24px; }}
        .card {{ border: 1px solid #e1e8ed; border-left: 5px solid #2ecc71; border-radius: 8px; padding: 16px; margin-bottom: 16px; page-break-inside: avoid; }}
        .card.tier-medium {{ border-left-color: #f1c40f; }}
        .card.tier-low {{ border-left-color: #e94560; }}
        .score {{ font-weight: bold; color: #2c3e50; font-size: 0.9rem; margin-bottom: 6px; }}
        .author {{ font-size: 1rem; color: #111; margin-bottom: 6px; }}
        .content {{ font-size: 0.95rem; color: #333; margin-bottom: 10px; white-space: pre-wrap; }}
        .meta {{ font-size: 0.85rem; color: #777; }}
        .note {{ background: #f8f9fa; border: 1px solid #e9ecef; border-radius: 6px; padding: 8px 12px; font-size: 0.88rem; color: #495057; margin-top: 10px; }}
        a {{ color: #1da1f2; text-decoration: none; }}
        @media print {{ body {{ margin: 10mm; }} }}
    </style>
</head>
<body>
    <h1>🎯 ChirpSieve Lead Report</h1>
    <div class="subtitle">Query: <strong>{html.escape(query_title)}</strong> | Exported: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Total Leads: {len(tweets)}</div>
    {cards_html}
</body>
</html>"""


def render_saved_view(saved: list[NormalizedTweet]) -> None:
    """Render the Saved Leads view on the main page (read + remove)."""
    from core.cache_manager import delete_saved_lead

    for t in saved:
        render_tweet_card(t, is_saved=True)
        _, btn = st.columns([3.4, 1])
        with btn:
            if st.button(
                "Remove", key=f"rmv_{t.tweet_id}", use_container_width=True
            ):
                delete_saved_lead(t.tweet_id)
                st.rerun()


def render_results_feed(
    tweets: list[NormalizedTweet], saved_ids=None
) -> None:
    """Render the filter/export row and the scored tweet cards.

    The caller is responsible for having run ``process_query`` already; this
    function only filters/sorts the given list for display.

    Args:
        tweets: The scored tweets to display.
        saved_ids: Tweet ids already in the Saved Leads store (stars render
            as 'Saved' and stay disabled).
    """
    saved_ids = saved_ids or set()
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
    # — they remain visible under an expander and inside CSV (All Tweets).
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


    # Professional multi-format export bar with dynamic timestamped naming
    st.markdown("##### Export")
    exp1, exp2, exp3, exp4 = st.columns(4)
    with exp1:
        st.download_button(
            "CSV · filtered",
            data=_tweets_to_csv(filtered),
            file_name=_get_export_filename("filtered_leads", "csv"),
            mime="text/csv",
            disabled=not filtered,
            use_container_width=True,
        )
    with exp2:
        st.download_button(
            "CSV · all tweets",
            data=_tweets_to_csv(tweets),
            file_name=_get_export_filename("all_tweets", "csv"),
            mime="text/csv",
            disabled=not tweets,
            use_container_width=True,
        )
    with exp3:
        st.download_button(
            "JSON",
            data=_tweets_to_json(filtered),
            file_name=_get_export_filename("filtered_leads", "json"),
            mime="application/json",
            disabled=not filtered,
            use_container_width=True,
        )
    with exp4:
        query_title = st.session_state.get("user_prompt", "Search Leads")
        st.download_button(
            "HTML report",
            data=_tweets_to_html_report(filtered, query_title),
            file_name=_get_export_filename("report", "html"),
            mime="text/html",
            disabled=not filtered,
            use_container_width=True,
        )

    st.caption("The HTML report prints straight to PDF — Ctrl+P (Cmd+P on Mac).")

    st.divider()

    if not filtered:
        st.info("No tweets match the current filter. Lower the minimum score.")
    else:
        for tweet in filtered:
            render_tweet_card(tweet, is_saved=tweet.tweet_id in saved_ids)

    if hidden:
        with st.expander(
            f"🗂️ Filtered out ({len(hidden)} promotional/off-topic) — nothing is lost, just de-prioritized"
        ):
            st.caption(
                "These were classified as sellers or off-topic with high confidence. "
                "If a genuine buyer was mislabelled here, lower the Minimum Score "
                "slider is not needed — they are listed below and always included "
                "in the CSV (All Tweets) export."
            )
            for tweet in sorted(hidden, key=lambda t: t.relevance_score, reverse=True):
                render_tweet_card(tweet)




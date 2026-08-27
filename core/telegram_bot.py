"""Telegram delivery for the auto-monitoring page (Gap 1).

When a monitor refresh finds NEW matching tweets, they are pushed to the
recipients stored in the ``tg_users`` table (managed from the Monitoring page
UI). Only the bot TOKEN lives in the environment (``TG_BOT_TOKEN``); chat ids
are never secrets.

This module makes NO Streamlit calls — it is pure delivery logic (AGENT.md
Rule 3) and is fully unit-testable with a mocked ``requests.post``.
"""

import html as html_mod
import logging

import requests

from config import settings
from core.data_models import NormalizedTweet

logger = logging.getLogger(__name__)

# Telegram's parse_mode=HTML allowed tags: <b> <i> <code> <pre> <a href>.
_ALLOWED_EMOJI = "🆕"


def is_configured() -> bool:
    """True when a Telegram bot token is present in the environment."""
    return bool(settings.TG_BOT_TOKEN)


def _escape(text: str) -> str:
    """Escape text for Telegram's HTML parse mode (& < >)."""
    return html_mod.escape(text or "", quote=False)


def _truncate(text: str, limit: int = 350) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def format_tweet_card(tweet: NormalizedTweet) -> str:
    """Build the HTML message for one scored tweet.

    Mirrors the web card: author, score, content (truncated) and the X link —
    everything a user needs to act on the lead from the chat.
    """
    author = _escape(tweet.author_name or tweet.author_handle or "Unknown")
    handle = _escape(tweet.author_handle or "")
    content = _escape(_truncate(tweet.content))
    url = _escape(tweet.tweet_url or "#")
    tier = "🔥" if tweet.relevance_score >= 70 else ("💡" if tweet.relevance_score >= 30 else "⚪")
    label = "Buyer" if tweet.intent_label == "seeking_help" else (
        tweet.intent_label or "Lead"
    )

    return (
        f"<b>🆕 {author}</b> (@{handle}) · {tier} <b>{tweet.relevance_score}/100</b> · {_escape(label)}\n"
        f"{content}\n\n"
        f"<a href=\"{url}\">Open on X ↗</a>"
    )


def send_tweet_to_all(tweets: list[NormalizedTweet], chat_ids: list[str]) -> int:
    """Send every new tweet to every recipient. Returns how many were sent.

    Failures are logged, never raised — a broken bot must not kill a monitor
    refresh (the feed/TG delivery is best-effort on top of the core search).
    """
    if not is_configured() or not chat_ids or not tweets:
        return 0
    sent = 0
    for tweet in tweets:
        text = format_tweet_card(tweet)
        for chat_id in chat_ids:
            try:
                ok = _send_message(chat_id, text)
                sent += 1 if ok else 0
            except Exception as e:  # noqa: BLE001 — delivery is best-effort
                logger.warning(f"TG send failed to {chat_id}: {e}")
    return sent


def _send_message(chat_id: str, text: str, token: str | None = None) -> bool:
    """POST one message to Telegram's sendMessage. True on success."""
    token = token or settings.TG_BOT_TOKEN
    if not token:
        logger.warning("TG_BOT_TOKEN missing — cannot send Telegram message.")
        return False
    url = f"{settings.TG_API_BASE}/bot{token}/sendMessage"
    payload = {
        "chat_id": str(chat_id).strip(),
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = requests.post(url, json=payload, timeout=settings.TWTAPI_TIMEOUT)
    if resp.status_code != 200:
        # Log the Telegram-side error (e.g. chat not found) without crashing.
        logger.warning(
            f"TG sendMessage {resp.status_code}: {resp.text[:200]}"
        )
        return False
    return True

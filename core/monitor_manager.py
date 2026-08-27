"""Auto-monitoring engine — pure logic, no Streamlit (AGENT.md Rule 3).

Owns the multi-monitor lifecycle behind the Monitoring page: create / update /
pause / resume / delete, plus the refresh bookkeeping that makes each run
cheap (skip already-seen ids) and never touches Search History (save=False).

Monitors persist to SQLite via :mod:`core.cache_manager` — they survive app
restarts. Background refresh threads call :func:`apply_refresh_results` and
write directly to the DB; the UI re-reads the DB each render, which sidesteps
Streamlit's non-thread-safe session_state for worker updates.
"""

import json
import logging
import uuid
from datetime import datetime, timezone

from core import cache_manager
from core.data_models import NormalizedTweet

logger = logging.getLogger(__name__)

# Cap on how many of the latest NEW tweets we keep on the monitor record for
# the "View feed" shortcut. Raised to 1000 so the full history is visible;
# the user can delete the monitor to purge everything.
MAX_STORED_TWEETS = 1000

# TwtAPI free tier ≈ 300 calls/month (100/hr); used for the estimate banner.
FREE_TIER_CALLS = 300


def new_monitor_id() -> str:
    """Random, collision-safe monitor id."""
    return uuid.uuid4().hex


def monthly_calls(interval_s: int) -> int:
    """Estimated TwtAPI calls/month for one monitor at this interval."""
    mins = max(1, int(interval_s) // 60)
    return round(1440 * 30 / mins)


def aggregate_monthly_calls(monitors: list[dict]) -> int:
    """Sum of monthly calls across all ACTIVE (non-paused) monitors."""
    return sum(
        monthly_calls(m.get("interval_s", 1800))
        for m in monitors
        if m.get("active") and not m.get("paused")
    )


def create_monitor(
    name: str,
    inputs: dict,
    interval_s: int,
    tg_enabled: bool = False,
    active: bool = True,
) -> dict:
    """Create and persist a new monitor.

    Args:
        name: Display name (defaults to the prompt when empty).
        inputs: JSON-safe search inputs::
            {"prompt", "service", "timeframe", "custom_start", "custom_end",
             "keyword_mode"}
        interval_s: Refresh period in seconds.
        tg_enabled: Push new tweets to Telegram recipients when True.
        active: Monitor runs (only False when created paused).

    Returns:
        The stored monitor dict.
    """
    now = datetime.now(timezone.utc).isoformat()
    monitor = {
        "monitor_id": new_monitor_id(),
        "name": (name or inputs.get("prompt") or "Untitled").strip(),
        "inputs": {
            "prompt": str(inputs.get("prompt") or ""),
            "service": str(inputs.get("service") or ""),
            "timeframe": str(inputs.get("timeframe") or "7d"),
            "custom_start": inputs.get("custom_start"),
            "custom_end": inputs.get("custom_end"),
            "keyword_mode": bool(inputs.get("keyword_mode")),
        },
        "interval_s": int(interval_s),
        "active": bool(active),
        "paused": False,
        "tg_enabled": bool(tg_enabled),
        # Refresh statistics (transparency: how many TwtAPI calls ran, what
        # they returned, how long they took).
        "refresh_count": 0,
        "last_fetch_count": 0,
        "last_refresh_duration_s": 0.0,
        "total_fetched": 0,
        "seen_ids": [],
        "new_count": 0,
        "last_new_tweets": [],  # latest NEW tweets, for "View feed"
        "last_refresh": None,
        "next_run": 0,  # 0 → refresh on the first engine tick
        "created_at": now,
    }
    return cache_manager.save_monitor(monitor)


def update_monitor(monitor_id: str, **fields) -> dict | None:
    """Update editable fields (name/inputs/interval_s/tg_enabled) in place.

    ``seen_ids`` and the counters are preserved so edits never re-deliver old
    tweets.
    """
    mon = cache_manager.get_monitor(monitor_id)
    if mon is None:
        return None
    if "name" in fields:
        mon["name"] = (fields["name"] or "").strip() or mon["name"]
    if "inputs" in fields and fields["inputs"] is not None:
        inp = fields["inputs"]
        mon["inputs"] = {
            "prompt": str(inp.get("prompt") or ""),
            "service": str(inp.get("service") or ""),
            "timeframe": str(inp.get("timeframe") or "7d"),
            "custom_start": inp.get("custom_start"),
            "custom_end": inp.get("custom_end"),
            "keyword_mode": bool(inp.get("keyword_mode")),
        }
    if "interval_s" in fields:
        mon["interval_s"] = int(fields["interval_s"])
        # Reschedule from the new interval.
        mon["next_run"] = _now_ts() + mon["interval_s"]
    if "tg_enabled" in fields:
        mon["tg_enabled"] = bool(fields["tg_enabled"])
    return cache_manager.save_monitor(mon)


def pause_monitor(monitor_id: str) -> dict | None:
    """Pause a monitor (engine skips it)."""
    mon = cache_manager.get_monitor(monitor_id)
    if mon is None:
        return None
    mon["paused"] = True
    return cache_manager.save_monitor(mon)


def resume_monitor(monitor_id: str) -> dict | None:
    """Resume a monitor and schedule its next refresh from now."""
    mon = cache_manager.get_monitor(monitor_id)
    if mon is None:
        return None
    mon["paused"] = False
    mon["next_run"] = _now_ts() + mon["interval_s"]
    return cache_manager.save_monitor(mon)


def delete_monitor(monitor_id: str) -> bool:
    """Permanently remove a monitor."""
    return cache_manager.delete_monitor(monitor_id)


def due_monitors(monitors: list[dict], now: float) -> list[dict]:
    """Monitors that should refresh right now: active, not paused, next_run due."""
    return [
        m for m in monitors
        if m.get("active") and not m.get("paused")
        and now >= (m.get("next_run") or 0)
    ]


def apply_refresh_results(monitor_id: str, new_tweets: list[NormalizedTweet],
                          now: float | None = None,
                          fetch_count: int = 0,
                          duration_s: float = 0.0) -> dict | None:
    """Fold one refresh's tweets into the monitor record.

    - Counts ONLY genuinely-new tweets (dedup against ``seen_ids`` — a refresh
      may legitimately overlap a previous one, e.g. two runs racing or a
      restarted app whose seen_ids lag the DB).
    - Adds their ids to ``seen_ids`` (so the next run only scores newer posts).
    - Bumps ``new_count`` and stores the latest tweets for "View feed".
    - Advances ``next_run`` and stamps ``last_refresh``.
    - Tracks refresh stats (count, fetched, duration).

    Returns the updated monitor (None if it was deleted mid-refresh).
    """
    mon = cache_manager.get_monitor(monitor_id)
    if mon is None:
        return None
    now = now if now is not None else _now_ts()
    seen = set(mon.get("seen_ids") or [])
    fresh = [t for t in new_tweets if t.tweet_id and t.tweet_id not in seen]
    seen.update(t.tweet_id for t in fresh)
    mon["seen_ids"] = sorted(seen)
    mon["new_count"] = mon.get("new_count", 0) + len(fresh)
    mon["refresh_count"] = mon.get("refresh_count", 0) + 1
    mon["last_fetch_count"] = fetch_count or len(new_tweets)
    mon["last_refresh_duration_s"] = duration_s
    mon["total_fetched"] = mon.get("total_fetched", 0) + (fetch_count or len(new_tweets))
    if fresh:
        stored = [tweets_to_json(t) for t in fresh][-MAX_STORED_TWEETS:]
        mon["last_new_tweets"] = (mon.get("last_new_tweets") or [])[-MAX_STORED_TWEETS:] + stored
    mon["last_refresh"] = datetime.now(timezone.utc).isoformat()
    mon["next_run"] = now + mon["interval_s"]
    return cache_manager.save_monitor(mon)


def tweets_to_json(tweet: NormalizedTweet) -> dict:
    """Serialize one tweet for the monitor JSON blob (pydantic handles dt)."""
    return json.loads(tweet.model_dump_json())


def tweets_from_json(payload: list[dict]) -> list[NormalizedTweet]:
    """Deserialize stored tweet dicts back into NormalizedTweet objects."""
    tweets = []
    for item in payload or []:
        try:
            tweets.append(NormalizedTweet.model_validate_json(json.dumps(item)))
        except Exception as e:  # noqa: BLE001 — skip corrupt rows
            logger.warning(f"Skipping unreadable stored tweet: {e}")
    return tweets


def _now_ts() -> float:
    return datetime.now(timezone.utc).timestamp()

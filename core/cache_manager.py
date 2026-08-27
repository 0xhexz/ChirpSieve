"""SQLite persistent store — search history + saved leads.

Search results are PERMANENT by design (docs/PROJECT_DECISIONS.md
2026-08-25, "Permanent + delete button"): every search is stored with its
query, service description and session id, can be reloaded any time from the
sidebar, and is only ever removed by explicit user deletion. The old 15-minute
TTL behaviour was removed at the owner's request (it originated as a privacy
rule in ARCHITECTURE.md §7.2 — now superseded there).

Tables:
- search_cache — persistent search history (name kept for compatibility).
    query_hash TEXT PRIMARY KEY   = sha256(query | service_description)
    query_text TEXT NOT NULL      = the user's natural-language prompt
    service_description TEXT      = what the seller offers (part of the key)
    session_id  TEXT              = browser-session provenance
    results     TEXT NOT NULL     = JSON list[NormalizedTweet]
    created_at  TEXT NOT NULL
- saved_leads — lifetime store of user-saved individual leads.

No Streamlit imports (AGENT.md Rule 3). All values come from config.settings.
"""

import hashlib
import json
import logging
import os
import sqlite3
from datetime import datetime, timezone

from config import settings
from core.data_models import NormalizedTweet

logger = logging.getLogger(__name__)

_SCHEMA_VERSION = 2


def _connect() -> sqlite3.Connection:
    """Open a SQLite connection to settings.DB_PATH, creating parent dirs.

    A ':memory:' DB_PATH is honored as-is (used by tests).
    ``timeout`` lets monitor-refresh worker threads (which write from
    background threads) wait out a brief write lock instead of failing.
    """
    db_path = settings.DB_PATH
    if db_path != ":memory:":
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
    return sqlite3.connect(db_path, timeout=10)


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row[1] for row in rows}


def initialize_db() -> None:
    """Create tables if needed; migrate away the legacy TTL-era schema.

    Idempotent; safe on every startup. If a pre-v2 `search_cache` table is
    found (identified by its `expires_at` column), it is dropped and recreated:
    that table only ever held short-lived cache data by definition, so nothing
    of value is lost in the migration.
    """
    try:
        with _connect() as conn:
            cols = _table_columns(conn, "search_cache")
            if cols and ("expires_at" in cols or "session_id" not in cols):
                logger.info(
                    "Migrating legacy search_cache (v1 TTL schema) → v2 history schema."
                )
                conn.execute("DROP TABLE search_cache")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS search_cache (
                    query_hash          TEXT PRIMARY KEY,
                    query_text          TEXT NOT NULL,
                    service_description TEXT NOT NULL DEFAULT '',
                    session_id          TEXT NOT NULL DEFAULT '',
                    results             TEXT NOT NULL,
                    created_at          TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_leads (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    tweet_id    TEXT UNIQUE NOT NULL,
                    query       TEXT NOT NULL,
                    tweet_json  TEXT NOT NULL,
                    saved_at    TEXT NOT NULL
                )
                """
            )
            # Auto-monitoring page (Gap 1, multi-monitor): each monitor is a
            # JSON blob so the schema never changes when fields are added.
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS monitors (
                    monitor_id TEXT PRIMARY KEY,
                    data       TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            # Telegram delivery recipients — managed from the UI (chat ids are
            # never secrets; the bot TOKEN stays in the environment).
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tg_users (
                    chat_id  TEXT PRIMARY KEY,
                    label    TEXT NOT NULL DEFAULT '',
                    added_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
    except sqlite3.Error as e:
        logger.error(f"Failed to initialize database: {e}")


def get_cache_key(query: str) -> str:
    """Return the SHA-256 hex digest of the query string."""
    return hashlib.sha256(query.encode("utf-8")).hexdigest()


def get_cached_results(
    query: str, service_description: str = ""
) -> list[NormalizedTweet] | None:
    """Return stored results for this query+service, no expiry.

    The service description is part of the identity of a search: the same
    prompt scored against a different offering is a different search.

    Args:
        query: The user's raw natural-language prompt.
        service_description: What the seller offers (may be empty).

    Returns:
        The stored list of NormalizedTweet, or None on miss / error.
    """
    key = get_cache_key(f"{query}|svc:{service_description.strip()}")
    try:
        with _connect() as conn:
            row = conn.execute(
                "SELECT results FROM search_cache WHERE query_hash = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return [
            NormalizedTweet.model_validate_json(item)
            for item in _loads_list(row[0])
        ]
    except sqlite3.Error as e:
        logger.error(f"Failed to read search history: {e}")
        return None
    except Exception as e:
        logger.exception(f"Unexpected error reading search history: {e}")
        return None


def save_results(
    query: str,
    results: list[NormalizedTweet],
    service_description: str = "",
    session_id: str = "",
) -> bool:
    """Persist one completed search permanently (INSERT OR REPLACE).

    Args:
        query: The user's raw natural-language prompt.
        results: The scored tweets to store.
        service_description: What the seller offers (part of the identity).
        session_id: Provenance tag for per-session listing/filtering.

    Returns:
        True on success.
    """
    key = get_cache_key(f"{query}|svc:{service_description.strip()}")
    payload = _dumps_list([t.model_dump_json() for t in results])
    try:
        with _connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO search_cache
                    (query_hash, query_text, service_description,
                     session_id, results, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    key,
                    query,
                    service_description.strip(),
                    session_id,
                    payload,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        return True
    except sqlite3.Error as e:
        logger.error(f"Failed to save search results: {e}")
        return False


def list_searches(session_id: str | None = None) -> list[dict]:
    """List stored searches, newest first.

    Args:
        session_id: When given, only searches from that session are listed.
                    None lists everything.

    Returns:
        dicts with keys: query_hash, query_text, service_description,
        created_at, n_results.
    """
    sql = """
        SELECT query_hash, query_text, service_description, session_id,
               created_at, results
        FROM search_cache
    """
    params: tuple = ()
    if session_id is not None:
        sql += " WHERE session_id = ?"
        params = (session_id,)
    sql += " ORDER BY created_at DESC"

    out: list[dict] = []
    try:
        with _connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        for qh, qt, svc, sid, created, results in rows:
            try:
                n = len(json.loads(results))
            except json.JSONDecodeError:
                n = 0
            out.append(
                {
                    "query_hash": qh,
                    "query_text": qt,
                    "service_description": svc,
                    "session_id": sid,
                    "created_at": created,
                    "n_results": n,
                }
            )
    except sqlite3.Error as e:
        logger.error(f"Failed to list search history: {e}")
    return out


def load_search(query_hash: str) -> list[NormalizedTweet] | None:
    """Reload a stored search's tweets by its hash (None on miss/error)."""
    try:
        with _connect() as conn:
            row = conn.execute(
                "SELECT results FROM search_cache WHERE query_hash = ?",
                (query_hash,),
            ).fetchone()
        if row is None:
            return None
        return [
            NormalizedTweet.model_validate_json(item)
            for item in _loads_list(row[0])
        ]
    except sqlite3.Error as e:
        logger.error(f"Failed to load search {query_hash[:8]}: {e}")
        return None
    except Exception as e:
        logger.exception(f"Unexpected error loading search: {e}")
        return None


def delete_search(query_hash: str) -> bool:
    """Delete one stored search. Returns True if a row was removed."""
    try:
        with _connect() as conn:
            cur = conn.execute(
                "DELETE FROM search_cache WHERE query_hash = ?", (query_hash,)
            )
            conn.commit()
            return cur.rowcount > 0
    except sqlite3.Error as e:
        logger.error(f"Failed to delete search {query_hash[:8]}: {e}")
        return False


def clear_all_searches() -> int:
    """Delete EVERY stored search. Returns how many rows were removed."""
    try:
        with _connect() as conn:
            cur = conn.execute("DELETE FROM search_cache")
            conn.commit()
            logger.warning("Cleared entire search history (%d rows).", cur.rowcount)
            return cur.rowcount
    except sqlite3.Error as e:
        logger.error(f"Failed to clear search history: {e}")
        return 0


def save_lead(tweet: NormalizedTweet, query: str) -> None:
    """Permanently save a lead to the saved_leads table.

    Idempotent per tweet_id (INSERT OR IGNORE), so re-saving the same tweet is
    a no-op.
    """
    try:
        with _connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO saved_leads
                    (tweet_id, query, tweet_json, saved_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    tweet.tweet_id,
                    query,
                    tweet.model_dump_json(),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
    except sqlite3.Error as e:
        logger.error(f"Failed to save lead: {e}")


def get_saved_leads() -> list[NormalizedTweet]:
    """Return all permanently saved leads, most recently saved first."""
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT tweet_json FROM saved_leads ORDER BY saved_at DESC"
            ).fetchall()
        return [NormalizedTweet.model_validate_json(row[0]) for row in rows]
    except sqlite3.Error as e:
        logger.error(f"Failed to read saved leads: {e}")
        return []
    except Exception as e:
        logger.exception(f"Unexpected error reading saved leads: {e}")
        return []


def delete_saved_lead(tweet_id: str) -> bool:
    """Remove one saved lead by tweet id. True if a row was deleted."""
    try:
        with _connect() as conn:
            cur = conn.execute(
                "DELETE FROM saved_leads WHERE tweet_id = ?", (tweet_id,)
            )
            conn.commit()
            return cur.rowcount > 0
    except sqlite3.Error as e:
        logger.error(f"Failed to delete saved lead {tweet_id}: {e}")
        return False


def _dumps_list(items: list[str]) -> str:
    """Serialize a list of JSON strings into a single JSON array string."""
    return json.dumps(items)


def _loads_list(payload: str) -> list[str]:
    """Deserialize a JSON array string back into a list of JSON strings."""
    return json.loads(payload)


# ---------------------------------------------------------------------------
# Auto-monitoring CRUD (Gap 1, multi-monitor page)
# ---------------------------------------------------------------------------


def save_monitor(monitor: dict) -> dict:
    """Upsert one monitor record. Returns the saved dict."""
    data = json.dumps(monitor, ensure_ascii=False)
    now = datetime.now(timezone.utc).isoformat()
    try:
        with _connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO monitors (monitor_id, data, updated_at)
                   VALUES (?, ?, ?)""",
                (monitor["monitor_id"], data, now),
            )
            conn.commit()
        return monitor
    except sqlite3.Error as e:
        logger.error(f"Failed to save monitor {monitor.get('monitor_id')}: {e}")
        return monitor


def get_monitors() -> list[dict]:
    """Return all monitors, most-recently-updated first."""
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT data FROM monitors ORDER BY updated_at DESC"
            ).fetchall()
            return [json.loads(r[0]) for r in rows]
    except sqlite3.Error as e:
        logger.error(f"Failed to load monitors: {e}")
        return []


def get_monitor(monitor_id: str) -> dict | None:
    """Return a single monitor dict, or None."""
    try:
        with _connect() as conn:
            row = conn.execute(
                "SELECT data FROM monitors WHERE monitor_id = ?",
                (monitor_id,),
            ).fetchone()
            return json.loads(row[0]) if row else None
    except sqlite3.Error as e:
        logger.error(f"Failed to load monitor {monitor_id}: {e}")
        return None


def delete_monitor(monitor_id: str) -> bool:
    """Remove one monitor. True if a row was deleted."""
    try:
        with _connect() as conn:
            cur = conn.execute(
                "DELETE FROM monitors WHERE monitor_id = ?", (monitor_id,)
            )
            conn.commit()
            return cur.rowcount > 0
    except sqlite3.Error as e:
        logger.error(f"Failed to delete monitor {monitor_id}: {e}")
        return False


# ---------------------------------------------------------------------------
# Telegram delivery recipients (managed from the UI)
# ---------------------------------------------------------------------------


def add_tg_user(chat_id: str, label: str = "") -> bool:
    """Add one Telegram recipient. Returns True if inserted."""
    try:
        with _connect() as conn:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT OR IGNORE INTO tg_users (chat_id, label, added_at) VALUES (?, ?, ?)",
                (chat_id.strip(), label.strip(), now),
            )
            conn.commit()
            return True
    except sqlite3.Error as e:
        logger.error(f"Failed to add TG user {chat_id}: {e}")
        return False


def get_tg_users() -> list[dict]:
    """Return all Telegram recipients, newest first."""
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT chat_id, label, added_at FROM tg_users ORDER BY added_at DESC"
            ).fetchall()
            return [
                {"chat_id": r[0], "label": r[1], "added_at": r[2]} for r in rows
            ]
    except sqlite3.Error as e:
        logger.error(f"Failed to load TG users: {e}")
        return []


def remove_tg_user(chat_id: str) -> bool:
    """Remove one Telegram recipient. True if a row was deleted."""
    try:
        with _connect() as conn:
            cur = conn.execute(
                "DELETE FROM tg_users WHERE chat_id = ?", (chat_id.strip(),)
            )
            conn.commit()
            return cur.rowcount > 0
    except sqlite3.Error as e:
        logger.error(f"Failed to remove TG user {chat_id}: {e}")
        return False

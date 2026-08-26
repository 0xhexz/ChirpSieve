#!/usr/bin/env python
"""Multi-niche live sweep — builds the market-quality baseline for ChirpSieve.

Runs the full production pipeline (live TwtAPI fetch + LLM classification)
across a diverse set of niches, then records per niche:

    leads            total scored tweets returned by the pipeline
    seeking_help     count classified as genuine buyer intent
    feed_visible_pct % of tweets that survive feed exclusion which are buyers
    filtered         how many were excluded (confident sellers / off-topic)

Results append to evals/baselines/<date>-sweep.json so successive sweeps can
be diffed over time. NOTE: spends real TwtAPI quota + LLM cents; ~2 min/niche.
A 20 s gap between niches avoids provider rate limits.

Usage (from project root):
    .venv/bin/python -u evals/run_sweep.py [--limit N] [--tag mylabel]
"""

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = str(EVALS_DIR.parent)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Diverse cross-section: content, design, dev, ops, legal, marketing niches.
NICHES = [
    {"id": "yt_video_editing", "prompt": "YouTubers looking for someone to edit their videos", "service": "video editing"},
    {"id": "web_design", "prompt": "small businesses wanting a professional website built", "service": "web design"},
    {"id": "linkedin_ghostwriting", "prompt": "founders looking for a ghostwriter for their LinkedIn posts", "service": "ghostwriting"},
    {"id": "voiceover", "prompt": "video creators needing voiceover artists", "service": "voiceover"},
    {"id": "crm_setup", "prompt": "small teams wanting help setting up their CRM", "service": "CRM consulting"},
    {"id": "chatbot_dev", "prompt": "businesses wanting a customer support chatbot built", "service": "AI chatbot development"},
    {"id": "virtual_assistant", "prompt": "busy founders looking for a virtual assistant", "service": "virtual assistant services"},
    {"id": "email_marketing", "prompt": "ecommerce brands looking for email marketing help", "service": "email marketing"},
    {"id": "legal_translation", "prompt": "companies needing legal documents translated", "service": "legal translation"},
    {"id": "thumbnail_design", "prompt": "YouTubers needing custom thumbnail designers", "service": "thumbnail design"},
]


def probe_one(prompt: str, service: str) -> dict | None:
    """Run one live search through the production pipeline."""
    from core.cache_manager import initialize_db
    from core.query_processor import process_query

    initialize_db()
    results = process_query(prompt, service, timeframe="7d")
    if not results:
        return None

    mix = Counter(t.intent_label for t in results)
    in_feed = [t for t in results if not t.feed_excluded]
    feed_seekers = sum(1 for t in in_feed if t.intent_label == "seeking_help")

    return {
        "leads": len(results),
        "intent_mix": dict(mix),
        "seeking_help": mix.get("seeking_help", 0),
        "feed_visible_n": len(in_feed),
        "feed_seekers": feed_seekers,
        "feed_visible_pct": round(100.0 * feed_seekers / len(in_feed), 1) if in_feed else None,
        "seeking_pct": round(100.0 * mix.get("seeking_help", 0) / len(results), 1),
        "filtered": len(results) - len(in_feed),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-niche live baseline sweep")
    parser.add_argument("--limit", type=int, default=None, help="Only first N niches")
    parser.add_argument("--tag", type=str, default="", help="Label stored in the baseline file")
    args = parser.parse_args()

    niches = NICHES[: args.limit] if args.limit else NICHES
    out_dir = EVALS_DIR / "baselines"
    out_dir.mkdir(exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows = []
    print(f"Sweeping {len(niches)} niches (live)…\n")

    for i, n in enumerate(niches, 1):
        print(f"[{i}/{len(niches)}] {n['id']}: {n['prompt']!r}")
        try:
            r = probe_one(n["prompt"], n["service"])
        except Exception as e:
            r = None
            print(f"    ERROR: {type(e).__name__}: {e}")
        if r is None:
            rows.append({"id": n["id"], "error": "empty_or_failed"})
            print("    → no results (see notes on error-vs-empty)\n")
        else:
            rows.append({"id": n["id"], **r})
            print(
                f"    → leads {r['leads']:>3} | seekers {r['seeking_help']:>3}"
                f" ({r['seeking_pct']:>5}%) | feed-visible buyers"
                f" {r['feed_visible_pct'] or 0:>5}% | filtered {r['filtered']}\n"
            )
        if i < len(niches):
            time.sleep(20)  # rate-limit courtesy

    done = [r for r in rows if "error" not in r]
    pcts = sorted(r["feed_visible_pct"] for r in done if r["feed_visible_pct"] is not None)
    median = pcts[len(pcts) // 2] if pcts else None

    payload = {
        "date": stamp,
        "tag": args.tag,
        "niches_run": len(rows),
        "failed": len(rows) - len(done),
        "median_feed_visible_pct": median,
        "rows": rows,
    }
    out_path = out_dir / f"{stamp}-sweep.json"
    # Merge into an existing file for the same day instead of clobbering.
    if out_path.exists():
        try:
            prev = json.loads(out_path.read_text(encoding="utf-8"))
            prev_rows = {r["id"]: r for r in prev.get("rows", [])}
            for r in rows:
                prev_rows[r["id"]] = r
            payload["rows"] = list(prev_rows.values())
            payload["niches_run"] = len(payload["rows"])
        except json.JSONDecodeError:
            pass
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("===== SWEEP SUMMARY =====")
    print(f"Niches measured : {len(done)}/{len(rows)}")
    print(f"Median feed-visible buyer % : {median}")
    print(f"Saved → {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

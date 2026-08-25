#!/usr/bin/env python
"""Live end-to-end quality probe for ChirpSieve (DEEP_RESEARCH #6, north star).

Runs ONE real search through the production pipeline (TwtAPI + LLM) with log
output visible, so the two failure modes that normally hide behind an empty
result list — dead TwtAPI key (401), rate limit (429), timeouts — are
explicitly distinguishable from a genuinely empty market.

Usage (from project root):
    .venv/bin/python -u evals/live_probe.py \
        --prompt "people asking for help editing their podcast" \
        --service "podcast editing services" [--timeframe 7d] [--fresh]

NOTE: spends real TwtAPI quota (~2-8 calls) and a few LLM cents.
"""

import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

# Project-root imports when invoked as a script from anywhere.
PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)-7s %(name)s: %(message)s",
)


def main() -> None:
    parser = argparse.ArgumentParser(description="ChirpSieve live quality probe")
    parser.add_argument("--prompt", required=True, help="Natural-language search prompt")
    parser.add_argument("--service", required=True, help="What the seller offers")
    parser.add_argument("--timeframe", default="7d", choices=["24h", "7d", "30d"])
    parser.add_argument("--fresh", action="store_true", help="Bypass 15-min cache")
    args = parser.parse_args()

    from core.cache_manager import initialize_db
    from core.query_processor import process_query

    initialize_db()
    results = process_query(
        args.prompt,
        args.service,
        timeframe=args.timeframe,
        force_refresh=args.fresh,
    )

    print("\n" + "=" * 62)
    if not results:
        print("RESULT: 0 leads.")
        print("If the log lines above show 401/429/Timeout, this is an")
        print("infrastructure failure — NOT an empty market. (error-vs-empty)")
        return

    mix = Counter(t.intent_label for t in results)
    seekers = mix.get("seeking_help", 0)
    pct = 100.0 * seekers / len(results)

    print(f"LIVE PROBE — {args.prompt!r} / sells: {args.service!r}")
    print(f"Leads returned : {len(results)}")
    print(f"Intent mix     : {dict(mix)}")
    print(f"NORTH STAR     : {seekers}/{len(results)} = {pct:.0f}% seeking_help")
    print("-" * 62)
    print("Top leads:")
    for t in results[:5]:
        print(f"  [{t.relevance_score:>3}] @{t.author_handle:<15} {t.author_followers:>7,}f  ❤️{t.likes}")
        print(f"        {t.content[:88]!r}")
        if t.reasoning:
            print(f"        💡 {t.reasoning[:96]}")
    print("=" * 62)


if __name__ == "__main__":
    main()

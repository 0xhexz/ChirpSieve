#!/usr/bin/env python
"""A/B evaluation runner for ChirpSieve's NL-to-query processor.

Measures whether a query PLAN can actually reach known buyer tweets
(golden_set.json must_catch) while avoiding noise (must_reject), using a
phrase-coverage proxy at plan level:

    a tweet is REACHABLE when
        (∃ intent_phrase in tweet AND ∃ target_noun in tweet)
        OR any complete phrase (keywords/alternative_queries) appears in it;

    a must_reject tweet counts as a VIOLATION when it is reachable.

This is deliberately offline-cheap: no TwtAPI calls, one LLM call per entry.

Usage (from project root):
    .venv/bin/python evals/run_eval.py --prompt current   [--limit N] [--save out.json]
    .venv/bin/python evals/run_eval.py --prompt baseline  [--limit N] [--save out.json]
    .venv/bin/python evals/run_eval.py --dry-run          # validate set, no LLM

NOTE: non-dry runs make LIVE LLM calls (~$0.001/entry on gpt-4o-mini-class
models) using whatever provider .env points to.
"""

import argparse
import json
import re
import sys
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent
GOLDEN_PATH = EVALS_DIR / "golden_set.json"

# Make project-root imports (core/, config/, evals/) work when invoked as a
# script from anywhere.
PROJECT_ROOT = str(EVALS_DIR.parent)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def norm(text: str) -> str:
    """Token set after lowercasing + crude stemming (models X's word-based
    quoted-phrase semantics, where plural/singular variants match)."""
    toks = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(t[:-1] if len(t) > 3 and t.endswith("s") else t for t in toks)


def load_golden() -> list[dict]:
    data = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    entries = data["entries"]
    assert all(
        {"id", "service_prompt", "must_catch", "must_reject"} <= set(e) for e in entries
    ), "golden_set.json entries are malformed"
    return entries


def _phrase_in(phrase_norm: str, tweet_tokens: set[str]) -> bool:
    """True when every (stemmed) token of the phrase appears in the tweet,
    mirroring how Twitter treats quoted phrases as word-conjunction queries."""
    toks = phrase_norm.split()
    return bool(toks) and all(t in tweet_tokens for t in toks)


def tweet_reachable(tweet: str, sq) -> bool:
    """Plan-level reachability proxy (see module docstring)."""
    t_tokens = set(norm(tweet).split())
    phrases = [norm(p) for p in getattr(sq, "intent_phrases", []) if p.strip()]
    nouns = [norm(n) for n in getattr(sq, "target_nouns", []) if n.strip()]
    fulls = [norm(p) for p in [sq.keywords, *sq.alternative_queries] if p.strip()]

    has_phrase = any(_phrase_in(p, t_tokens) for p in phrases)
    has_noun = any(_phrase_in(n, t_tokens) for n in nouns)
    has_full = any(_phrase_in(f, t_tokens) for f in fulls)
    return (has_phrase and has_noun) or has_full


# --------------------------------------------------------------------------- #
# Extraction backends
# --------------------------------------------------------------------------- #
def extract_with_current_prompt(user_prompt: str):
    """Production path: uses config.prompts.KEYWORD_EXTRACTION_PROMPT via core."""
    from core.query_processor import extract_structured_query

    return extract_structured_query(user_prompt)


def extract_with_baseline_prompt(user_prompt: str):
    """Frozen v1 prompt (evals/baseline_prompt.py) through JSON-mode transport
    identical in robustness to production (fallback when the provider rejects
    response_format), so the only A/B variable is the prompt itself."""
    import json as _json

    from config import settings
    from core.data_models import StructuredQuery
    from core.query_processor import (
        EXTRACTION_TEMPERATURE,
        MAX_PROMPT_LENGTH,
        _clean_json_str,
        get_llm_client,
    )
    from evals.baseline_prompt import BASELINE_KEYWORD_EXTRACTION_PROMPT

    global LAST_ERROR
    if not user_prompt.strip() or len(user_prompt) > MAX_PROMPT_LENGTH:
        return None
    try:
        client = get_llm_client()
        messages = [
            {"role": "system", "content": BASELINE_KEYWORD_EXTRACTION_PROMPT},
            {"role": "user", "content": user_prompt.strip()},
        ]
        try:
            response = client.chat.completions.create(
                model=settings.LLM_MODEL,
                messages=messages,
                temperature=EXTRACTION_TEMPERATURE,
                response_format={"type": "json_object"},
            )
        except Exception as e:
            if "response_format" not in str(e).lower():
                raise
            response = client.chat.completions.create(
                model=settings.LLM_MODEL,
                messages=messages,
                temperature=EXTRACTION_TEMPERATURE,
            )
        content = response.choices[0].message.content or "{}"
        data = _json.loads(_clean_json_str(content))
        return StructuredQuery(**data)
    except Exception as e:
        LAST_ERROR = f"{type(e).__name__}: {e}"[:200]
        return None


LAST_ERROR: str | None = None


BACKENDS = {"current": extract_with_current_prompt, "baseline": extract_with_baseline_prompt}


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #
def run(backend_name: str, limit: int | None, save_path: str | None, dry_run: bool) -> None:
    entries = load_golden()
    if limit:
        entries = entries[:limit]

    print(f"Golden set: {len(entries)} entries")
    if dry_run:
        total_catch = sum(len(e["must_catch"]) for e in entries)
        total_reject = sum(len(e["must_reject"]) for e in entries)
        print(f"Dry run OK — {total_catch} must_catch, {total_reject} must_reject tweets.")
        return

    backend = BACKENDS[backend_name]
    print(f"Backend: '{backend_name}' — LIVE LLM calls ahead (~1 per entry).\n")

    rows = []
    total_catch_covered = 0
    total_catch_all = 0
    full_coverage_entries = 0
    reject_violations = 0
    extraction_failures = 0

    for e in entries:
        sq = backend(e["service_prompt"])
        if sq is None:
            extraction_failures += 1
            rows.append({"id": e["id"], "error": "extraction_failed"})
            print(f"✗ {e['id']:<26} EXTRACTION FAILED")
            continue

        catches = [tweet_reachable(t, sq) for t in e["must_catch"]]
        rejects = [tweet_reachable(t, sq) for t in e["must_reject"]]
        cov = sum(catches) / len(catches) if catches else 0.0
        viol = sum(rejects)

        total_catch_covered += sum(catches)
        total_catch_all += len(catches)
        full_coverage_entries += int(all(catches))
        reject_violations += viol

        from core.twitter_fetcher import build_query_string

        query = build_query_string(sq)
        rows.append(
            {
                "id": e["id"],
                "catch_coverage": cov,
                "reject_violations": viol,
                "query": query,
                "plan": {
                    "keywords": sq.keywords,
                    "intent_phrases": sq.intent_phrases,
                    "target_nouns": sq.target_nouns,
                    # v2.5 grounding visibility
                    "sample_buyer_tweets": getattr(
                        sq, "sample_buyer_tweets", []
                    ),
                    "explorer_terms": getattr(sq, "explorer_terms", []),
                    "alternative_queries": sq.alternative_queries,
                },
            }
        )
        flag = "✓" if all(catches) and viol == 0 else "~"
        print(
            f"{flag} {e['id']:<26} catch {sum(catches)}/{len(catches)}"
            f" ({cov:>5.0%})   noise-violations {viol}"
        )

    avg_cov = total_catch_covered / total_catch_all if total_catch_all else 0.0
    print("\n===== SUMMARY =====")
    print(f"Avg buyer-tweet coverage : {avg_cov:.1%}")
    print(f"Entries fully covering   : {full_coverage_entries}/{len(entries)}")
    print(f"Noise violations (total) : {reject_violations}")
    print(f"Extraction failures      : {extraction_failures}")

    if save_path:
        out = {
            "backend": backend_name,
            "avg_catch_coverage": avg_cov,
            "full_coverage_entries": full_coverage_entries,
            "noise_violations": reject_violations,
            "extraction_failures": extraction_failures,
            "rows": rows,
        }
        Path(save_path).write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(f"\nSaved → {save_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Query-plan golden-set evaluation")
    parser.add_argument("--prompt", choices=list(BACKENDS), default="current")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--save", type=str, default=None, help="Write JSON results here")
    parser.add_argument("--dry-run", action="store_true", help="No LLM calls; validate set")
    args = parser.parse_args()
    sys.exit(run(args.prompt, args.limit, args.save, args.dry_run))

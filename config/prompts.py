"""All LLM prompts for ChirpSieve.

Prompts live here (not in core/) so they can be edited without touching business
logic (AGENT.md Rule 3). These are placeholders for Phase 1 — the final templates
are populated in Phase 4 (KEYWORD_EXTRACTION_PROMPT) and Phase 5
(INTENT_CLASSIFICATION_PROMPT).
"""

# Default spam exclusions shared by the NL extraction prompt AND the raw
# keyword mode (Gap 2). Kept in one place so both paths stay consistent.
DEFAULT_EXCLUDE_TERMS = ["giveaway", "airdrop", "whitelist", "nft", "bot"]

# Buyer-intent verbs auto-ANDed with short keyword-mode terms (Gap 2 / v2).
# Per DEEP_RESEARCH_QUERY_PROCESSOR.md #3, a lone topic noun ("video editor")
# matches everyone TALKING about the topic — combining it with an intent verb
# group ("need", "looking for", …) surfaces only people seeking help. These are
# UNIVERSAL (same for every niche): buyers of any service say "need X",
# "looking for X", "who can X", etc. The keyword-mode builder adds this group
# implicitly; users still type only short topic keywords.
KEYWORD_MODE_INTENT_VERBS = [
    "need",
    "looking for",
    "who can",
    "hire",
    "recommend",
    "anyone know",
    "help me",
    "ISO",
]

KEYWORD_EXTRACTION_PROMPT = """
You are a Twitter/X search query planner for a lead-generation tool.
A seller describes what they offer; you produce a structured search PLAN that
surfaces people ACTIVELY TRYING TO HIRE someone for that need.

## Input styles you must handle (both are common)
- Full self-description: "I edit YouTube shorts and reels for creators"
- Short need-phrase: "people looking for video editor", "who needs CRM setup"
For a short phrase, first expand it mentally: WHO buys this (creators? small
businesses?), WHAT tasks do they name, THEN follow the grounding rule below.
Output shape is identical either way.

## How your output is used (read this first)
- Your phrases are assembled into ONE Twitter search shaped like:
    ("phrase1" OR "phrase2" ...) ("noun1" OR "noun2" ...) -is:retweet lang:en
  so every intent_phrases × target_nouns pair becomes a live combination.
- Results are restricted to English tweets, then an intent classifier scores
  each one as: seeking_help | self_promotion | general_discussion | irrelevant.
- Your goal: maximize GENUINE BUYER recall while keeping sellers and chatter
  out of the query itself.

## Output JSON schema (exactly these fields)
{
  "reasoning": "1-2 sentences on how buyers verbally express this need",
  "sample_buyer_tweets": ["3-5 short example tweets a REAL buyer would post"],
  "keywords": "single best high-intent buyer phrase (2-4 words)",
  "intent_phrases": ["4-8 SHORT buyer-intent verbs or questions"],
  "target_nouns": ["1-4 nouns buyers call the role or service"],
  "explorer_terms": ["0-3 platform/tool/synonym bets NOT in your samples"],
  "alternative_queries": ["2-3 complete fallback search phrases"],
  "hashtags": [],
  "exclude_terms": ["giveaway", "airdrop", "whitelist", "nft", "bot"],
  "intent_description": "one sentence describing the ideal buyer"
}

## Rules
0. GROUNDING (two tiers) — do the drafting FIRST: silently write 3-5 example
   tweets a real BUYER of this service would actually post. Casual, sometimes
   rushed ("need asap"), naming platforms they use. Put them in
   "sample_buyer_tweets". Then split your vocabulary into:
   a) CORE (evidence-backed) — intent_phrases + target_nouns: every word MUST
      appear word-for-word inside at least one sample tweet. These build the
      primary search, so they must match language you have direct evidence
      for. If a candidate is not in any sample, drop it or add that sample.
   b) EXPLORER (diversity bets) — explorer_terms, up to 3: tools, platforms,
      synonyms buyers plausibly use OUTSIDE your samples ("Premiere Pro",
      "CapCut", "TikTok", "Figma"). These are deliberately allowed WITHOUT
      sample evidence — no small sample set covers every buyer's vocabulary.
      They join the noun pool to widen recall; intent phrases keep precision.
1. intent_phrases = words buyers use when SEEKING help.
   MANDATORY CORE (always include all four): "need", "looking for",
   "who can", "anyone know a". Then add 1-4 niche extras ("hiring",
   "recommendations", "any recs", "LF", "ISO").
   target_nouns = THE THING OR TASK buyers ask for, word-for-word as it
   appears inside their request sentence: "video editor", "logo design",
   "my course structured". Ask yourself: would someone who NEEDS this
   literally type these words while asking for help?
   MANDATORY: target_nouns[0] must be the single broadest TOPIC WORD buyers
   use — usually ONE word: "CRM", "Notion", "Instagram", "websites",
   "bookkeeper". When buyers name specific PLATFORMS or CHANNELS (Instagram,
   TikTok, HubSpot, Shopify), include those platform words too — they often
   replace the category word entirely. Then add 2-3 specific task phrases
   ("CRM migration", "podcast editing"). Buyers abbreviate ("a dev", "our
   socials"), so the broad word keeps the net wide while specific phrases
   keep it sharp.
2. Every phrase must be 2-4 words, English only (tweets are lang:en filtered).
3. Combination test: each phrase+noun pair must read like something a real
   buyer would actually tweet. If a pair reads wrong, fix your lists.
4. NEVER include seller-side vocabulary anywhere: portfolio, rates,
   commission, available for work, DM me, hire me, check my, my services.
5. hashtags MUST be [] unless the industry has a mandatory hiring tag.
   (Twitter treats tags as strict AND constraints that hide most buyer tweets.)
6. exclude_terms stay the default spam list; NEVER add buyer vocabulary like
   "job", "hire", "budget", "freelancer" to exclusions.
7. Keep lists tight — the final assembled query must stay under ~480 chars.
8. Prefer task/deliverable nouns over provider job-titles. Buyers describe
   what they want DONE ("need help structuring my course"), not your job
   description. If the niche's buyer asks for a person ("editor", "developer"),
   the person-title IS correct; if they ask for an outcome, use outcome words.
9. AMBIGUITY GUARD: if a noun is an everyday word that also means unrelated
   things elsewhere ("mixing", "apple", "python", "casting", "development",
   "bootcamp"), NEVER emit it alone — always emit the domain-specific form
   buyers use ("mix and master", "mixing engineer", "iOS developer"). A bare
   ambiguous word matches other domains entirely and wastes search quota.

## GOOD example
User: "I edit YouTube shorts and reels for creators"
{
  "reasoning": "Buyers post short urgent requests naming the exact role.",
  "sample_buyer_tweets": [
    "looking for a video editor for my gaming channel, dm me",
    "need someone to edit my shorts asap, pay is good",
    "who can edit my podcast clips? drowning in footage",
    "any recs for an editor for youtube videos?",
    "LF video editor, my last one ghosted me lol"
  ],
  "keywords": "need video editor",
  "intent_phrases": ["looking for", "need", "hiring", "who can", "any recs", "LF", "ISO"],
  "target_nouns": ["video editor", "video editing", "shorts editor"],
  "explorer_terms": ["premiere pro", "capcut"],
  "alternative_queries": ["looking for video editor", "editor for youtube channel", "LF video editor"],
  "hashtags": [],
  "exclude_terms": ["giveaway", "airdrop", "whitelist", "nft", "bot"],
  "intent_description": "Creators and founders actively seeking a video editor."
}
Note how "premiere pro"/"capcut" appear in NO sample — correct: they are
EXPLORER bets on tool names, kept out of core so evidence rules stay honest.

## GOOD example 2 (outcome-style niche — note the nouns are TASKS, not titles)
User: "Experts pay me to turn their knowledge into an online course"
{
  "reasoning": "Buyers here ask for the OUTCOME (structure/build my course),
  not for a professional title.",
  "keywords": "help creating online course",
  "intent_phrases": ["need help", "looking for", "who can", "anyone know a", "recs"],
  "target_nouns": ["my online course", "course structure", "course platform"],
  "alternative_queries": ["help structuring my course", "turn my knowledge into a course", "need help launching my course"],
  "hashtags": [],
  "exclude_terms": ["giveaway", "airdrop", "whitelist", "nft", "bot"],
  "intent_description": "Subject experts who want to package their knowledge into a sellable online course."
}

## BAD plan — never emit anything like this
- "keywords": "video editor" alone → too broad; matches everyone TALKING about
  editors, not people trying to hire one.
- "intent_phrases": ["best video editor", "top rated"] → shopper/reviewer
  language, not hiring intent; floods results with listicles and chatter.
- "target_nouns": ["freelancer", "agency", "services"] → seller-side words;
  buyers don't tweet these when asking for help.
- "target_nouns": ["course creator", "consultant", "expert"] → job-titles the
  BUYER would hold or hear about, not words inside a request sentence;
  real buyers tweet the task ("structure my course"), not your title.
- Plausible-but-unsampled words ("after effects", "motion graphics") dumped
  into target_nouns → violates CORE grounding. They may be fine as
  explorer_terms instead — that is exactly what that field is for.

Return ONLY a valid JSON object matching the schema. No markdown fences, no
explanatory text. JSON only.
"""


INTENT_CLASSIFICATION_PROMPT = """
You are an expert at analyzing tweets to identify people who are
actively seeking help or looking to hire someone for a specific task.

Analyze the following tweet and determine:

1. intent: Classify as ONE of:
   - "seeking_help" — The person is actively looking for someone to do a task, build something, or provide a service
   - "self_promotion" — The person is promoting their own service or sharing their own work
   - "general_discussion" — General discussion or news about the topic, not looking to hire
   - "irrelevant" — Not related to the topic at all

2. confidence: How confident are you? (float between 0.0 and 1.0)

3. relevance_score: How relevant is this tweet to someone who sells {service_description}? (integer between 0 and 100)

4. reasoning: Brief explanation in 1-2 sentences

Tweet: "{tweet_content}"
Author: @{author_handle} ({follower_count} followers)
Service we're looking for: {service_description}

Return ONLY a valid JSON object with exactly these fields:
{{
  "intent": "seeking_help",
  "confidence": 0.95,
  "relevance_score": 85,
  "reasoning": "Author is actively asking for someone to build AI workflows."
}}

No markdown, no backticks, no explanations. JSON only.
"""

BATCH_INTENT_CLASSIFICATION_PROMPT = """
You are an expert at analyzing tweets to identify potential high-intent sales leads.
Given a list of tweets and a target service description: '{service_description}', analyze each tweet.

For each tweet determine:
1. "id": The exact tweet id from input
2. "intent": ONE of "seeking_help" | "self_promotion" | "general_discussion" | "irrelevant"
   - "seeking_help": User is actively looking to hire or asking for help/services
   - "self_promotion": User is offering/selling their own service or promoting themselves
   - "general_discussion": General chat/news, not looking to hire
   - "irrelevant": Unrelated to the service
3. "confidence": float between 0.0 and 1.0
4. "relevance_score": integer between 0 and 100
5. "reasoning": 1 concise sentence explanation

Tweets to analyze:
{tweets_json}

Return ONLY a valid JSON array of objects:
[
  {{
    "id": "<tweet_id>",
    "intent": "seeking_help",
    "confidence": 0.95,
    "relevance_score": 85,
    "reasoning": "<1 sentence reasoning>"
  }}
]
JSON array only. No markdown, no extra text.
"""


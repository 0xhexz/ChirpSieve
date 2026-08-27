# 🔬 Research — Ideal Keyword Format for Keyword Search Mode

**Date:** 2026-08-27 · **Status:** research only — NO code changed.
**Question from owner:** *"egulo ki keywords? এগুলো sentence হয়ে গেছে — keyword 1, 2 or 3 words-এর হওয়া উচিত না?"*

---

## 1. সংক্ষিপ্ত উত্তর

**হ্যাঁ, owner-এর instinct-ই সঠিক।** Project-এর নিজস্ব research
(`DEEP_RESEARCH_QUERY_PROCESSOR.md` + `config/prompts.py`-এর NL extraction
contract) বলছে:

- `keywords` = **"single best high-intent buyer phrase (2-4 words)"**
- `intent_phrases` = **4-8 SHORT verbs**: `need`, `looking for`, `who can`, `anyone know a`, `hire`, `recommend`, `LF`, `ISO`
- `target_nouns` = **short topic words buyers type**: `video editor`, `logo design`, `CRM`
- **কাঠামো** = `(intent verbs) × (topic nouns)` — combinatorial, full sentence নয়।

মানে ideal keyword 1-3 শব্দ, আর buyer-intent verbs আলাদা group-এ। **আমি আগেরবার ৮টা full sentence দিয়েছিলাম — সেটা ঠিক ছিল না।** Owner-এর প্রশ্ন বৈধ।

---

## 2. তিনটা সম্ভাব্য format — neutral তুলনা

### Format A — Flat OR, short keywords
```
("video editor" OR "AI UGC" OR "n8n") -is:retweet lang:en
```
| Dimension | Score | Why |
|---|---|---|
| Recall | 🟢 High | যেকোনো topic mention match |
| Precision | 🔴 Low | "video editor" → sellers/educators/chatter সবাই |
| UX | 🟢 "keywords" | 1-3 শব্দ, পরিচ্ছন্ন |
| LLM cost | 🔴 High | Noise-ই 50-slot ভরে → প্রতি noise tweet-এ LLM call (pre-filter gutted, সব fetched tweet classify হয়) |

### Format B — Flat OR, full buyer sentences (আমার আগের version)
```
("looking for a video editor" OR "need AI UGC videos" OR "build an n8n workflow") -is:retweet lang:en
```
| Dimension | Score | Why |
|---|---|---|
| Recall | 🟡 Medium | শুধু exact phrase match — unconventional phrasings invisible |
| Precision | 🟢 High | প্রতিটা phrase buyer-intent |
| UX | 🔴 "sentences" | owner-এর আপত্তি — এটা আর keyword না |
| LLM cost | 🟢 Low | কম noise → কম wasteful calls |

### Format C — Combinatorial (intent verbs × short nouns)
```
("need" OR "looking for" OR "who can" OR "hire" OR "recommend" OR "anyone know" OR "LF" OR "ISO")
("video editor" OR "AI UGC" OR "n8n")
-is:retweet lang:en
```
| Dimension | Score | Why |
|---|---|---|
| Recall | 🟢 High | যেকোনো intent verb + যেকোনো noun combination match — full sentence-এর চেয়ে বেশি |
| Precision | 🟢 High | intent gate — topic-only chatter বাদ |
| UX | 🟢 "keywords" | input = 1-3 শব্দ, builder নিজে verb group যোগ করে |
| LLM cost | 🟢 Low | intent gate-এর কারণে কম noise |

**Format C, Format B-কে dominate করে**: একই precision, কিন্তু recall বেশি (sentence enumerate না করে verbs×nouns combine)। এটাই
`DEEP_RESEARCH_QUERY_PROCESSOR.md #3`-এর **"core insight"** — এবং NL mode ইতিমধ্যে এটাই করে।

---

## 3. বাস্তব buyer tweet দিয়ে চেক (Format C)

| Buyer tweet | Format C match? | Format B match? |
|---|---|---|
| "need a video editor for my podcast" | ✅ need + video editor | ❌ exact phrase নেই |
| "my editor vanished, ISO replacement" | ✅ ISO + editor (যদি noun "editor" থাকে) | ❌ |
| "anyone know a good editor for YT shorts?" | ✅ anyone know + editor | ❌ |
| "I'm a video editor looking for clients" (SELLER) | ⚠️ match — কিন্তু **classifier filter করে** | ⚠️ classifer filter করে |

→ Format C: **আরো buyer recall** + classifier এখনো safety net হিসেবে কাজ করে।

---

## 4. Recs on noun pool

`("video editor" OR "editor" OR "video editing")`-রকম রাখা উচিত — full role phrase **+** short topic word। কারণ:
- `"video editor"` exact-phrase match → "a good editor for my podcast" miss করবে
- `"editor"` যোগ করলে সেটা catch হয়
- Trade-off: `editor` AND `looking for` → "looking for a code editor" chatter-ও আসবে (classifier filter)

---

## 5. Recommendation

**Format C** adopt করো:
1. **Input = short keywords** (1-3 শব্দ, comma-separated) — owner-এর expectation অনুযায়ী
2. `build_keyword_structured_query` upgrade: short terms → `target_nouns`; built-in
   `KEYWORD_MODE_INTENT_VERBS` (`need`, `looking for`, `who can`, `hire`,
   `recommend`, `anyone know`, `help me`, `ISO`) → `intent_phrases` → combinatorial
3. >3 শব্দের term দিলে (user নিজে full phrase paste করলে) → fallback legacy flat-OR
4. Preset niches-গুলো back to **short keywords**
5. UI caption: "Short keywords auto-match with buyer-intent phrases (need, looking for, hire…)"

**একটা সতর্কতা:** Combinatorial mode-এ tweet-এ intent verb + noun **দুটোই** থাকতে হয়। কেউ "video editor for hire needed by my brand" বললে match হবে; কিন্তু অদ্ভুত phrasing miss হতে পারে। এটা classifer-এর net-এর বাইরে যায় — accept করা trade-off।

---

## 6. Open decision for owner

| Choice | মানে |
|---|---|
| **A. Short keywords + intent verbs (Format C)** — recommended | input short, results precise |
| **B. Keep full sentences (Format B)** — current | precise কিন্তু "sentence"-এর মতো দেখায় |
| **C. Short keywords, flat OR (Format A)** | সবচেয়ে সহজ, কিন্তু noise বেশি |

আমি **Format C** recommend করি। Owner confirm করলে implement করবো।

# 🏗️ Twitter/X Social Listening Tool — Architecture & System Design

> [!NOTE]
> This document describes the full architecture, data flow, technology stack, and deployment strategy of the tool in detail. Read it completely before starting any coding.

---

## 1. Project Overview

### 1.1 What Does the Tool Do?
A web-based dashboard that:
- Finds posts on Twitter/X **in real-time** where people are asking for help
- Users can search using **plain natural language** or **keywords**
- Uses AI to filter and show only **relevant posts** (removes spam, bots, and promotional content)
- Displays each post's **author, content, link, timestamp**, and **relevance score**

### 1.2 Target Users
Businesses or freelancers who sell AI services (UGC videos, custom AI workflows, automation) and are looking for potential clients.

---

## 2. High-Level Architecture

### 2.1 System Architecture Diagram

```mermaid
graph TB
    subgraph "👤 User Interface (Frontend)"
        A["🌐 Streamlit Web App"]
        A1["Search Bar<br/>(Natural Language / Keyword)"]
        A2["Results Feed<br/>(Tweet Card List)"]
        A3["Filter Panel<br/>(Date, Score, Language)"]
        A4["Settings Page<br/>(API Keys, Saved Queries)"]
    end

    subgraph "🧠 AI Processing Layer (Backend)"
        B["Query Processor"]
        B1["NL → Keywords<br/>(OpenAI Function Calling)"]
        B2["Intent Classifier<br/>(GPT-4o-mini)"]
        B3["Relevance Scorer<br/>(0-100 Score)"]
        B4["Bot/Spam Detector"]
    end

    subgraph "📡 Data Ingestion Layer"
        C["Twitter Data Fetcher"]
        C1["TwtAPI<br/>(Data Source)"]
    end

    subgraph "💾 Caching & Storage"
        D["SQLite / JSON Cache"]
        D1["Search Result Cache"]
        D2["Saved Queries"]
        D3["User Settings"]
    end

    A1 -->|"User Input"| B
    B --> B1
    B1 -->|"Keywords Generated"| C
    C --> C1
    C --> C2
    C1 -->|"Raw Tweets"| B2
    C2 -->|"Raw Tweets"| B2
    B2 -->|"Intent Filtered"| B3
    B3 -->|"Scored Tweets"| B4
    B4 -->|"Clean Results"| A2
    B -->|"Cache Check"| D
    D -->|"Cached Results"| A2
    A4 -->|"Save Settings"| D

    style A fill:#1a1a2e,stroke:#e94560,color:#fff
    style B fill:#16213e,stroke:#0f3460,color:#fff
    style C fill:#0f3460,stroke:#533483,color:#fff
    style D fill:#533483,stroke:#e94560,color:#fff
```

### 2.2 Data Flow (A Complete Search Journey)

```mermaid
sequenceDiagram
    participant U as 👤 User
    participant UI as 🌐 Streamlit UI
    participant QP as 🧠 Query Processor
    participant LLM as 🤖 OpenAI API
    participant TW as 📡 TwtAPI
    participant AI as 🎯 Intent Classifier
    participant Cache as 💾 Cache

    U->>UI: "Show me posts from people looking for an AI UGC video creator"
    UI->>Cache: Check if result is cached
    Cache-->>UI: Cache miss ❌

    UI->>QP: Send Natural Language Query
    QP->>LLM: Function Calling — Extract keywords from NL
    LLM-->>QP: {"keywords": "looking for AI UGC video creator", "hashtags": ["#AIvideo", "#UGC"], "exclude": ["selling", "buy my"]}

    QP->>TW: Twitter Search with keywords
    TW-->>QP: Return 50-100 Raw Tweets

    loop For each tweet
        QP->>AI: Is someone asking for help in this tweet?
        AI-->>QP: {intent: "seeking_help", confidence: 0.92, score: 87}
    end

    QP->>QP: Sort by score (high → low)
    QP->>Cache: Save results to cache
    QP-->>UI: Filtered and scored tweets
    UI-->>U: Display results in a clean card view
```

---

## 3. Technology Stack — Detailed Decisions

### 3.1 Decision Summary

| Layer | Technology | Why Chosen |
|---|---|---|
| **Frontend/UI** | Streamlit (Python) | Rapid development, Python-only, free hosting |
| **Data Source** | TwtAPI | Free tier available (300 calls/month), simple REST API |
| **AI/NLP (Default)** | OpenAI GPT-4o-mini | Cheap, fast, supports Function Calling |
| **LLM Connector** | OpenCode Abstraction Layer | Provider Agnostic (supports OpenRouter, Groq, Ollama) |
| **Caching** | SQLite + Streamlit Cache | Lightweight, no separate server required |
| **Deployment** | Streamlit Community Cloud | Completely free, deploy directly from GitHub |
| **Language** | Python 3.11+ | Everything in a single language |

### 3.2 Why Streamlit? (Not Next.js?)

| Aspect | Streamlit | Next.js |
|---|---|---|
| Development Time | 1–3 days | 1–2 weeks |
| Programming Language | Python only | JavaScript + React |
| Free Hosting | ✅ (Community Cloud) | ❌ (Limited on Vercel free tier) |
| AI Integration | Very easy (Python ecosystem) | Moderate |
| Custom UI | Limited but sufficient | Full control |
| **For This Project** | ✅ **Best choice** | ❌ Overkill |

> [!TIP]
> For this project, **data processing and AI logic** are far more important than a fancy UI. Streamlit is ideal here — everything is written in Python, and clients can run it easily.

### 3.3 Why Use the OpenCode Abstraction Layer as an LLM Connector?
Instead of using the full "OpenCode Harness", we cherry-pick only its **API Connector Layer**.
- **Flexibility:** The client can switch from OpenAI to OpenRouter, Groq, or local Ollama simply by changing `API_KEY` and `BASE_URL` in the `.env` file (Provider Agnostic).
- **Zero Bloat:** No overhead from the full harness (sub-agents, TUI) — only the connection logic remains (Decoupled Adapter Pattern).

### 3.4 Why TwtAPI? (Not the Official Twitter API?)

| Aspect | Twitter Official API | TwtAPI |
|---|---|---|
| Price | $100–$5000/month | Free (300 calls) → $15/month |
| Setup | Complex (Developer Account, OAuth) | Simple (start with API Key) |
| Rate Limit | Very low (free tier) | 100 req/hr (free) → 100 req/sec |
| Data Quality | Best | Very good |
| Developer Account Required | ✅ Yes | ❌ No |

> [!IMPORTANT]
> **TwtAPI's free plan includes 300 API calls per month.** Sufficient for demos and testing. For production, the $15/month Basic plan will be needed.

---

## 4. Module-Level Detailed Design

### 4.1 Module 1: Query Processor

This module takes the user's input and converts it into a structured query suitable for Twitter search.

#### How It Works:

```mermaid
graph LR
    A["User Input"] --> B{Input Type?}
    B -->|"Natural Language"| C["OpenAI Function Calling"]
    B -->|"Keyword"| D["Send directly to search"]
    C --> E["Build Structured Query"]
    E --> F["Call Twitter Search API"]
    D --> F
```

#### OpenAI Function Calling Schema:

```python
# Converts the user's plain-language input
# into a structured query for Twitter search

search_query_schema = {
    "name": "generate_twitter_search",
    "description": "Convert a natural language request into structured Twitter search parameters",
    "parameters": {
        "type": "object",
        "properties": {
            "keywords": {
                "type": "string",
                "description": "Primary search query for Twitter (English)"
            },
            "alternative_queries": {
                "type": "array",
                "items": {"type": "string"},
                "description": "2-3 alternative phrasings to maximize coverage"
            },
            "hashtags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Relevant hashtags to include"
            },
            "exclude_terms": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Terms to exclude (spam, self-promotion)"
            },
            "intent_description": {
                "type": "string",
                "description": "Brief description of what kind of posts we're looking for"
            }
        },
        "required": ["keywords", "alternative_queries", "intent_description"]
    }
}
```

#### Example Input & Output:

| User Input (NL) | AI Output (Structured) |
|---|---|
| "Show me posts from people looking for someone who can make videos using AI" | `keywords: "looking for AI video creator"`, `alt: ["need AI UGC", "hire AI video"]`, `exclude: ["I make", "DM for"]` |
| "People looking for custom AI automation tools" | `keywords: "need custom AI automation"`, `alt: ["looking for AI workflow builder", "hire someone automate AI"]` |

---

### 4.2 Module 2: Twitter Data Fetcher

This module uses TwtAPI to retrieve raw tweets from Twitter.

#### Fetch Architecture:

```mermaid
graph TD
    A["Structured Query Ready"] --> B["Call TwtAPI"]
    B --> C{Successful?}
    C -->|"✅ Yes"| D["Return Raw Tweets"]
    C -->|"❌ No (Rate Limit/Error)"| G["Return empty list / Show message to User"]
```

#### TwtAPI Call Example:

```python
import requests

def fetch_tweets_twtapi(query: str, max_results: int = 50) -> list[dict]:
    """Fetches tweets using TwtAPI."""
    url = "https://api.twtapi.com/twitter/search"
    headers = {"Authorization": f"Bearer {TWTAPI_KEY}"}
    params = {
        "query": query,
        "max_results": max_results,
        "sort": "recency"  # Most recent first
    }
    response = requests.get(url, headers=headers, params=params)
    return response.json().get("data", [])
```

#### Data Normalization:
A **Normalizer** function converts the raw TwtAPI payload into a single uniform format:

```python
@dataclass
class NormalizedTweet:
    tweet_id: str           # Unique ID of the tweet
    author_name: str        # Author's display name
    author_handle: str      # @handle
    author_followers: int   # Follower count
    content: str            # Full tweet text
    created_at: datetime    # When it was posted
    likes: int              # Like count
    retweets: int           # Retweet count
    tweet_url: str          # Direct link to the tweet
    source: str             # "twtapi"
```

---

### 4.3 Module 3: AI Intent Classifier & Relevance Scorer

This is the **most critical part** of the tool — it uses AI to determine which tweets genuinely contain someone asking for help and which are irrelevant.

#### Two-Step Filtering Process:

```mermaid
graph TD
    A["50-100 Raw Tweets"] --> B["Step 1: Fast Filter<br/>(Keyword-based)"]
    B -->|"~30 tweets remaining"| C["Step 2: AI Deep Analysis<br/>(GPT-4o-mini)"]
    C --> D["Intent Classification"]
    C --> E["Relevance Scoring (0-100)"]
    C --> F["Bot/Spam Detection"]
    D --> G{Intent?}
    G -->|"seeking_help ✅"| H["Keep in results"]
    G -->|"self_promotion ❌"| I["Discard"]
    G -->|"general_discussion 🔶"| J["Keep with lower score"]
    H --> K["Sort by score"]
    J --> K
```

#### Step 1 — Fast Pre-Filter (No LLM):

```python
# This filter runs before any LLM call
# Removes irrelevant tweets early — saves API costs

NEGATIVE_SIGNALS = [
    "I offer", "DM me", "check my", "buy now",
    "subscribe", "promo code", "link in bio",
    "🔥 sale", "limited time", "discount"
]

BOT_SIGNALS = [
    # Repetitive posting of similar tweets
    # Account age under 30 days
    # Abnormal follower/following ratio
]

def pre_filter(tweet: NormalizedTweet) -> bool:
    """Fast filter: returns False if the tweet should be discarded."""
    content_lower = tweet.content.lower()

    # Discard self-promotional posts
    for signal in NEGATIVE_SIGNALS:
        if signal.lower() in content_lower:
            return False

    # Discard very short tweets (unlikely to be meaningful)
    if len(tweet.content) < 30:
        return False

    return True
```

#### Step 2 — AI Deep Analysis (GPT-4o-mini):

```python
INTENT_CLASSIFICATION_PROMPT = """
You are an expert at analyzing tweets to identify people who are
actively seeking help or looking to hire someone for a specific task.

Analyze the following tweet and determine:

1. **intent**: Classify as one of:
   - "seeking_help" — The person is actively looking for someone to
     do a task, build something, or provide a service
   - "self_promotion" — The person is promoting their own service
   - "general_discussion" — Just talking about the topic, not seeking help
   - "irrelevant" — Not related to the search topic at all

2. **confidence**: How confident are you? (0.0 to 1.0)

3. **relevance_score**: How relevant is this tweet to someone who sells
   {service_description}? (0 to 100)

4. **reasoning**: Brief explanation in 1-2 sentences

Tweet: "{tweet_content}"
Author: @{author_handle} ({follower_count} followers)
Service we're looking for: {service_description}
"""

# OpenAI Structured Output guarantees that
# responses always come back in the same format

class TweetAnalysis(BaseModel):
    intent: Literal["seeking_help", "self_promotion",
                     "general_discussion", "irrelevant"]
    confidence: float  # 0.0 - 1.0
    relevance_score: int  # 0 - 100
    reasoning: str
```

#### Relevance Scoring Formula:

```
Final Score = (AI Relevance Score × 0.6)
            + (Engagement Score × 0.2)
            + (Author Authority × 0.2)
            - (Spam Penalty)

Where:
- AI Relevance Score = Score received from GPT-4o-mini (0-100)
- Engagement Score   = normalize(likes + retweets × 2)
- Author Authority   = normalize(followers, account_age)
- Spam Penalty       = -50 if bot/spam is detected
```

---

### 4.4 Module 4: Caching & History Storage

To reduce API calls and permanently save user leads, we use a dual-storage strategy.

#### Dual-Storage Strategy:
1. **Short-term Cache (15 minutes):** Raw tweets rejected by AI (spam/promotional) are cached for only 15 minutes to keep the database size small.
2. **Lifetime Storage:** The user's search queries and filtered successful results (Leads) are permanently stored in the `saved_leads` table, which the user can view and export from the "History" tab.

```mermaid
graph LR
    A["New Search"] --> B{In Cache?}
    B -->|"Yes + less than 15 min old"| C["Serve from cache ⚡"]
    B -->|"Yes + but stale"| D["Fetch new data + update cache"]
    B -->|"No"| E["Fetch new data + save to cache"]
    D --> F["Show results"]
    E --> F
    C --> F
```

```python
# SQLite-based simple cache

import sqlite3, json, hashlib
from datetime import datetime, timedelta

CACHE_TTL_MINUTES = 15  # Cache expires after 15 minutes

class SearchCache:
    def __init__(self, db_path="cache.db"):
        self.conn = sqlite3.connect(db_path)
        self._create_table()

    def _create_table(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS search_cache (
                query_hash TEXT PRIMARY KEY,
                query_text TEXT,
                results TEXT,       -- JSON
                created_at TEXT,
                expires_at TEXT
            )
        """)

    def get(self, query: str) -> list | None:
        """Retrieve results from cache; returns None if expired."""
        query_hash = hashlib.md5(query.encode()).hexdigest()
        row = self.conn.execute(
            "SELECT results, expires_at FROM search_cache WHERE query_hash = ?",
            (query_hash,)
        ).fetchone()

        if row and datetime.fromisoformat(row[1]) > datetime.now():
            return json.loads(row[0])
        return None

    def set(self, query: str, results: list):
        """Save results to cache."""
        query_hash = hashlib.md5(query.encode()).hexdigest()
        expires = datetime.now() + timedelta(minutes=CACHE_TTL_MINUTES)
        self.conn.execute(
            """INSERT OR REPLACE INTO search_cache
               VALUES (?, ?, ?, ?, ?)""",
            (query_hash, query, json.dumps(results),
             datetime.now().isoformat(), expires.isoformat())
        )
        self.conn.commit()

    def save_lead(self, query: str, final_results: list):
        """Permanently save filtered leads for lifetime storage."""
        # Permanent save to saved_leads table goes here
        pass
```

---

### 4.5 Module 5: Streamlit UI (User Interface)

#### UI Layout:

```
┌──────────────────────────────────────────────────────────────┐
│  🔍 ChirpSieve — Social Listening Tool                       │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌─────────────────────────────────────────────────────┐     │
│  │  Search: [______________________________] 🔍        │     │
│  │  📝 "people looking for AI video creation help"     │     │
│  └─────────────────────────────────────────────────────┘     │
│                                                              │
│  ┌─ Filters & Export ─────────────────────────────────┐     │
│  │  Min Score: [70] │ Tweets to Fetch: [50]           │     │
│  │  [⬇️ Download Filtered]    [⬇️ Download All Raw]     │     │
│  └────────────────────────────────────────────────────┘     │
│                                                              │
│  ════════ 23 relevant posts found ══════════════           │
│                                                              │
│  ┌────────────────────────────────────────────────────┐     │
│  │ 🟢 Score: 94/100                                   │     │
│  │ 👤 @john_doe (12.5K followers)                     │     │
│  │ 📝 "Looking for someone who can build custom       │     │
│  │    AI workflows for my e-commerce business.        │     │
│  │    Need automation for product descriptions..."    │     │
│  │ 🕐 2 hours ago │ ❤️ 45 │ 🔄 12                     │     │
│  │ 🔗 Open on X ↗                                     │     │
│  │ 💡 AI Note: "User explicitly seeking AI workflow   │     │
│  │    builder — high intent lead"                     │     │
│  └────────────────────────────────────────────────────┘     │
│                                                              │
│  ┌────────────────────────────────────────────────────┐     │
│  │ 🟡 Score: 72/100                                   │     │
│  │ 👤 @jane_ai (3.2K followers)                       │     │
│  │ 📝 "Does anyone know a good tool for creating      │     │
│  │    UGC-style videos with AI? Tired of doing        │     │
│  │    everything manually..."                         │     │
│  │ 🕐 5 hours ago │ ❤️ 23 │ 🔄 5                      │     │
│  │ 🔗 Open on X ↗                                     │     │
│  │ 💡 AI Note: "User expressing frustration with      │     │
│  │    manual process — moderate buying intent"        │     │
│  └────────────────────────────────────────────────────┘     │
│                                                              │
│  ─── Sidebar ──────────────────────────────────────────     │
│  │ ⚙️ Settings                                        │     │
│  │ 🔑 API Keys (TwtAPI, OpenAI)                       │     │
│  │ 📋 Saved Queries                                   │     │
│  │ 📊 Usage Stats                                     │     │
│  └────────────────────────────────────────────────────┘     │
└──────────────────────────────────────────────────────────────┘
```

---

## 5. File & Folder Structure

```
ChirpSieve/
├── app.py                      # Main Streamlit entry point
├── requirements.txt            # Python dependencies
├── .env.example                # API key template (for clients)
├── .streamlit/
│   └── config.toml             # Streamlit theme & settings
│
├── config/
│   ├── settings.py             # Global configuration
│   ├── prompts.py              # All AI prompts here (easy to update)
│   └── default_queries.json    # Pre-loaded search queries
│
├── core/
│   ├── __init__.py
│   ├── query_processor.py      # NL → Structured Query conversion
│   ├── twitter_fetcher.py      # TwtAPI data fetcher
│   ├── intent_classifier.py    # AI Intent & Relevance Scoring
│   ├── cache_manager.py        # SQLite cache manager
│   └── data_models.py          # Pydantic data models
│
├── ui/
│   ├── __init__.py
│   ├── components.py           # Reusable UI components (tweet cards, etc.)
│   ├── sidebar.py              # Sidebar (settings, saved queries)
│   └── styles.py               # Custom CSS
│
├── tests/
│   ├── test_query_processor.py
│   ├── test_twitter_fetcher.py
│   └── test_intent_classifier.py
│
├── docs/
│   ├── SETUP_GUIDE.md          # Setup guide (for clients)
│   └── API_REFERENCE.md        # Technical reference
│
├── README.md                   # Project overview
└── .gitignore
```

---

## 6. API Cost Estimates

### 6.1 Cost Per Search

| Step | API Calls | Estimated Cost |
|---|---|---|
| NL → Keywords (OpenAI) | 1 call (GPT-4o-mini) | ~$0.0003 |
| Twitter Search (TwtAPI) | 1–3 calls | $0 (free tier) or ~$0.0003 (paid) |
| Intent Classification (OpenAI) | 30–50 calls (1 per tweet) | ~$0.005 – $0.008 |
| **Total per search** | | **~$0.006 – $0.01** |

### 6.2 Monthly Cost Estimate

| Usage | Searches/Day | Monthly OpenAI | Monthly TwtAPI | Total |
|---|---|---|---|---|
| **Light** (5 searches/day) | 5 | ~$1.50 | $0 (free) | **~$1.50/month** |
| **Medium** (20 searches/day) | 20 | ~$6 | $15 (Basic) | **~$21/month** |
| **Heavy** (50+ searches/day) | 50 | ~$15 | $40 (Plus) | **~$55/month** |

> [!TIP]
> Using **GPT-4o-mini** keeps AI costs extremely low. Using GPT-4o would cost 10–15x more. GPT-4o-mini performs well enough for this type of classification task.

---

## 7. Security Design

### 7.1 API Key Management

```mermaid
graph TD
    A["API Keys"] --> B{Where to Store?}
    B -->|"Local Development"| C[".env file<br/>(git-ignored)"]
    B -->|"Streamlit Cloud"| D["Streamlit Secrets<br/>(Encrypted)"]
    B -->|"Other Hosting"| E["Environment Variables"]

    style C fill:#2d5016,stroke:#4CAF50,color:#fff
    style D fill:#2d5016,stroke:#4CAF50,color:#fff
    style E fill:#2d5016,stroke:#4CAF50,color:#fff
```

> [!CAUTION]
> **Never hardcode API keys in source code.** Always use a `.env` file or Streamlit Secrets. `.env` must always be listed in `.gitignore`.

### 7.2 Data Privacy
- Only **public tweets** will be collected
- No personal data (DMs, private accounts) will be accessed
- Cached data is automatically purged after 15 minutes

---

## 8. Deployment Strategy

### 8.1 Deployment Options

| Option | Cost | Advantages | Disadvantages |
|---|---|---|---|
| **Streamlit Community Cloud** | ✅ Free | Easiest, deploy directly from GitHub | 1GB RAM, Sleep Mode |
| **Railway.app** | $5/month | Always on, more RAM | Small cost |
| **Render.com** | Free → $7/month | Docker support | Slow on free tier |
| **DigitalOcean** | $4–6/month | Full control | Complex setup |

### 8.2 Recommended Plan: Streamlit Community Cloud (Free)

```
Step 1: Create GitHub repo and push code
Step 2: Log in to share.streamlit.io
Step 3: Select repo → Deploy
Step 4: Add API keys under Secrets
Step 5: ✅ Live! Share the link
```

> [!NOTE]
> **Streamlit Community Cloud limitation:** The app "sleeps" after a period of inactivity. The first visit after sleeping may take 20–30 seconds to wake up. This is normal and acceptable for free hosting.

---

## 9. Future Enhancements

These features will not be in v1.0 but can be added later:

| Feature | Description | Difficulty |
|---|---|---|
| **Email/Slack Alerts** | Auto-notify when new matching tweets appear | Medium |
| **Scheduled Monitoring** | Run automatic searches every hour | Medium |
| **Multi-platform** | Monitor LinkedIn and Reddit as well | Hard |
| **Saved Lead Lists** | Save and bookmark favorite posts | Easy |
| **Chrome Extension** | AI suggestions while browsing X.com | Hard |

---

## 10. Development Timeline

```mermaid
gantt
    title Development Timeline (Estimated)
    dateFormat  YYYY-MM-DD
    section Foundation
    Project Setup & Config           :a1, 2026-08-23, 1d
    Data Models & Cache              :a2, after a1, 1d
    section Core Features
    Twitter Data Fetcher             :b1, after a2, 1d
    Query Processor (NL→Keywords)    :b2, after a2, 1d
    Intent Classifier & Scorer       :b3, after b1, 1d
    section UI
    Streamlit UI Design              :c1, after b3, 1d
    Settings & Sidebar               :c2, after c1, 1d
    section Delivery
    Testing & Bug Fixes              :d1, after c2, 1d
    Documentation & Demo             :d2, after d1, 1d
    Deployment                       :d3, after d2, 1d
```

**Total estimated time: 5–7 days**

---

## 11. Summary — At a Glance

| Aspect | Decision |
|---|---|
| **Tool Type** | Streamlit Web App |
| **Data Source** | TwtAPI |
| **AI Engine** | OpenAI GPT-4o-mini |
| **Caching** | SQLite (15 min TTL) |
| **Hosting** | Streamlit Community Cloud (Free) |
| **Monthly Cost** | ~$1.50 (Light) → ~$55 (Heavy) |
| **Who Provides API Keys** | Client (via `.env` or Settings page) |
| **Development Time** | ~5–7 days |

> [!IMPORTANT]
> Once this architecture document is approved, coding can begin immediately. Each module will be built and tested independently.

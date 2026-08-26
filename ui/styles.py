"""Custom CSS for the ChirpSieve dashboard (ARCHITECTURE.md §4.5).

Design system — "quiet dark, one accent":
- Neutral near-black surfaces (#0e0f13 / #16181f / #1c1f28), 1px borders.
- ONE interactive accent (indigo #6366f1) for primary actions and focus.
- Semantic colors reserved for score tiers only (green/amber/red).
All styling is injected via ``st.markdown(..., unsafe_allow_html=True)`` from
:func:`inject_css`. Keeping CSS here (not inline in components) matches
AGENT.md Rule 3 — this is the only place raw CSS lives.
"""

import streamlit as st

_CSS = """
<style>
    /* ---------- Tweet cards ---------- */
    .chirp-card {
        background: #1c1f28;
        border: 1px solid #262a35;
        border-left: 3px solid #3a3f4d;
        border-radius: 10px;
        padding: 14px 16px;
        margin-bottom: 12px;
        transition: border-color .15s ease;
    }
    .chirp-card:hover { border-color: #3d4254; }
    .chirp-card.score-high   { border-left-color: #2ecc71; }
    .chirp-card.score-medium { border-left-color: #f1c40f; }
    .chirp-card.score-low    { border-left-color: #e94560; }

    /* ---------- Badges & chips ---------- */
    .chirp-badge {
        display: inline-block;
        font-weight: 700;
        font-size: 0.8rem;
        padding: 2px 10px;
        border-radius: 999px;
        color: #0e0f13;
        margin-right: 6px;
    }
    .chirp-badge.score-high   { background: #2ecc71; }
    .chirp-badge.score-medium { background: #f1c40f; }
    .chirp-badge.score-low    { background: #e94560; color: #ffffff; }

    .chirp-chip {
        display: inline-block;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: .08em;
        text-transform: uppercase;
        padding: 3px 9px;
        border-radius: 999px;
        vertical-align: middle;
    }
    .chip-buyer { background: rgba(46,204,113,.14); color: #58d68d; border: 1px solid rgba(46,204,113,.35); }
    .chip-chat  { background: rgba(154,160,174,.12); color: #aab0bd; border: 1px solid rgba(154,160,174,.30); }

    /* ---------- Card typography ---------- */
    .chirp-author {
        font-weight: 600;
        color: #e8eaf0;
        margin: 10px 0 2px 0;
    }
    .chirp-handle { color: #9aa0ae; font-weight: 400; }
    .chirp-content {
        color: #d7dae2;
        line-height: 1.55;
        margin: 6px 0 8px 0;
        white-space: pre-wrap;
    }
    .chirp-meta { color: #8b91a0; font-size: 0.82rem; margin-bottom: 6px; }
    .chirp-meta a { color: #9ba3ff; text-decoration: none; }
    .chirp-meta a:hover { text-decoration: underline; }

    .chirp-note {
        background: #14161d;
        border: 1px solid #23262f;
        border-radius: 8px;
        padding: 8px 12px;
        color: #b9bfcc;
        font-size: 0.85rem;
        margin-top: 8px;
    }
    .note-tag {
        font-size: 0.62rem;
        font-weight: 800;
        letter-spacing: .12em;
        color: #9ba3ff;
        margin-right: 8px;
        text-transform: uppercase;
    }

    /* ---------- Example chips (empty state) ---------- */
    .example-hint { color: #9aa0ae; font-size: 0.85rem; margin: 4px 0 6px 0; }

    /* ---------- Print / PDF export ---------- */
    @media print {
        header, footer, [data-testid="stSidebar"], .stButton,
        [data-testid="stDownloadButton"], .stSelectbox, .stSlider,
        .stDivider, form, .example-hint {
            display: none !important;
        }
        body, .stApp { background: #ffffff !important; color: #111111 !important; }
        .chirp-card {
            background: #ffffff !important;
            border: 1px solid #dcdde1 !important;
            border-left: 4px solid #27ae60 !important;
            color: #111111 !important;
            page-break-inside: avoid;
            margin-bottom: 16px;
        }
        .chirp-card.score-high   { border-left-color: #27ae60 !important; }
        .chirp-card.score-medium { border-left-color: #f39c12 !important; }
        .chirp-card.score-low    { border-left-color: #c0392b !important; }
        .chirp-author, .chirp-content { color: #222222 !important; }
        .chirp-handle, .chirp-meta { color: #666666 !important; }
        .chirp-note { background: #f5f6fa !important; border: 1px solid #dcdde1 !important; color: #2c3e50 !important; }
        .note-tag { color: #4a52c4 !important; }
        .chirp-badge { border: 1px solid #999; }
        .chip-buyer  { background: #eafaf1 !important; color: #1e8449 !important; }
        .chip-chat   { background: #f2f3f5 !important; color: #5d6d7e !important; }
    }
</style>
"""


def inject_css() -> None:
    """Inject the dashboard's custom CSS. Call once, early in app startup."""
    st.markdown(_CSS, unsafe_allow_html=True)

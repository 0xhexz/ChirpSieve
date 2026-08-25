"""Custom CSS for the ChirpSieve dashboard (ARCHITECTURE.md §4.5).

All styling is injected via ``st.markdown(..., unsafe_allow_html=True)`` from
:func:`inject_css`. Keeping CSS here (not inline in components) matches AGENT.md
Rule 3 — this is the only place raw CSS lives.
"""

import streamlit as st

# Dark theme accent colors mirror .streamlit/config.toml.
_CSS = """
<style>
    .chirp-card {
        background: #1a1a2e;
        border: 1px solid #2a2a44;
        border-left: 4px solid #444;
        border-radius: 10px;
        padding: 16px 18px;
        margin-bottom: 14px;
    }
    .chirp-card.score-high { border-left-color: #2ecc71; }
    .chirp-card.score-medium { border-left-color: #f1c40f; }
    .chirp-card.score-low { border-left-color: #e94560; }

    .chirp-badge {
        display: inline-block;
        font-weight: 700;
        font-size: 0.85rem;
        padding: 2px 10px;
        border-radius: 12px;
        color: #0f0f1a;
    }
    .chirp-badge.score-high { background: #2ecc71; }
    .chirp-badge.score-medium { background: #f1c40f; }
    .chirp-badge.score-low { background: #e94560; color: #ffffff; }

    .chirp-author {
        font-weight: 600;
        color: #ffffff;
        margin: 8px 0 4px 0;
    }
    .chirp-handle { color: #8a8aa5; font-weight: 400; }
    .chirp-content {
        color: #e6e6f0;
        line-height: 1.5;
        margin: 6px 0 10px 0;
        white-space: pre-wrap;
    }
    .chirp-meta { color: #8a8aa5; font-size: 0.85rem; margin-bottom: 8px; }
    .chirp-note {
        background: #12121f;
        border-radius: 8px;
        padding: 8px 12px;
        color: #c9c9e0;
        font-size: 0.88rem;
        margin-top: 8px;
    }

    /* Print, PDF export & Screencast presentation styling */
    @media print {
        header, footer, [data-testid="stSidebar"], .stButton, [data-testid="stDownloadButton"], .stSelectbox, .stSlider, .stDivider, form {
            display: none !important;
        }
        body, .stApp {
            background: #ffffff !important;
            color: #111111 !important;
        }
        .chirp-card {
            background: #ffffff !important;
            border: 1px solid #dcdde1 !important;
            border-left: 5px solid #2ecc71 !important;
            color: #111111 !important;
            page-break-inside: avoid;
            margin-bottom: 16px;
            box-shadow: none !important;
        }
        .chirp-card.score-high { border-left-color: #27ae60 !important; }
        .chirp-card.score-medium { border-left-color: #f39c12 !important; }
        .chirp-card.score-low { border-left-color: #c0392b !important; }
        .chirp-author { color: #111111 !important; }
        .chirp-handle { color: #555555 !important; }
        .chirp-content { color: #222222 !important; }
        .chirp-meta { color: #666666 !important; }
        .chirp-note {
            background: #f5f6fa !important;
            border: 1px solid #dcdde1 !important;
            color: #2c3e50 !important;
        }
        .chirp-badge {
            border: 1px solid #999;
        }
    }
</style>
"""


def inject_css() -> None:
    """Inject the dashboard's custom CSS. Call once, early in app startup."""
    st.markdown(_CSS, unsafe_allow_html=True)

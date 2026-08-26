"""Custom CSS for the ChirpSieve dashboard (ARCHITECTURE.md §4.5).

Design system — "quiet surfaces, one accent", in TWO modes:

Token map (dark / light):
    background   #0e0f13  /  #f7f8fa     app canvas
    surface      #16181f  /  #ffffff     sidebar, inputs, panels
    card         #1c1f28  /  #ffffff     tweet cards
    border       #262a35  /  #e3e6ec     hairlines
    text         #e8eaf0  /  #171923     primary text
    muted        #9aa0ae  /  #5f6673     secondary text (AA on both)
    accent       #6366f1  /  #4f46e5     single interactive hue (indigo)
    buyer tint   rgba(46,204,113,.14)/#e7f7ee  chip backgrounds
Semantic score colors keep their hues in both modes; only tints/borders adapt.
Streamlit's own chrome (sidebar, inputs, status widget) is overridden below so
the runtime light-mode toggle restyles everything without a server restart.

This is the only place raw CSS lives (AGENT.md Rule 3).
"""

import streamlit as st

from string import Template

_THEMES = {
    "dark": {
        "BG": "#0e0f13",
        "SURFACE": "#16181f",
        "CARD": "#1c1f28",
        "BORDER": "#262a35",
        "TEXT": "#e8eaf0",
        "MUTED": "#9aa0ae",
        "ACCENT": "#6366f1",
        "ACCENT_SOFT": "#9ba3ff",
        "CARD_HOVER": "#3d4254",
        "BUYER_BG": "rgba(46,204,113,.14)",
        "BUYER_FG": "#58d68d",
        "CHAT_BG": "rgba(154,160,174,.12)",
        "CHAT_FG": "#aab0bd",
        "NOTE_BG": "#14161d",
        "NOTE_BORDER": "#23262f",
        "NOTE_FG": "#b9bfcc",
        "SHADOW": "none",
        "INPUT_BG": "#101218",
    },
    "light": {
        "BG": "#f7f8fa",
        "SURFACE": "#ffffff",
        "CARD": "#ffffff",
        "BORDER": "#e3e6ec",
        "TEXT": "#171923",
        "MUTED": "#5f6673",
        "ACCENT": "#4f46e5",
        "ACCENT_SOFT": "#4a52c4",
        "CARD_HOVER": "#c7cbdb",
        "BUYER_BG": "#e7f7ee",
        "BUYER_FG": "#1e8449",
        "CHAT_BG": "#eef0f3",
        "CHAT_FG": "#5d6d7e",
        "NOTE_BG": "#f2f4f8",
        "NOTE_BORDER": "#e3e6ec",
        "NOTE_FG": "#3d4451",
        "SHADOW": "0 1px 3px rgba(16,24,40,.06)",
        "INPUT_BG": "#ffffff",
    },
}

_CSS_TEMPLATE = Template("""
<style>
    /* ---------- App chrome (both Streamlit widgets and our cards) ---------- */
    .stApp, [data-testid="stAppViewContainer"] { background: $BG !important; color: $TEXT; }
    section[data-testid="stSidebar"] { background: $SURFACE !important; }
    section[data-testid="stSidebar"] * { color: $TEXT; }
    .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5 { color: $TEXT; }
    .stApp .stMarkdown, .stApp caption, .stApp label, .stApp span, .stApp p { color: inherit; }

    div[data-testid="stTextInput"] input, div[data-testid="stTextArea"] textarea,
    div[data-bas-web-view="theme"] .stTextInput input {
        background: $INPUT_BG !important; color: $TEXT !important;
        border: 1px solid $BORDER !important; border-radius: 8px;
    }
    div[data-testid="stDateInput"] input { background: $INPUT_BG !important; color: $TEXT !important; }
    div[data-testid="stSelectbox"] > div > div {
        background: $INPUT_BG !important; color: $TEXT !important;
        border: 1px solid $BORDER !important; border-radius: 8px;
    }
    div[data-testid="stStatusWidget"], div[data-testid="stExpander"],
    details[data-testid="stExpander"] {
        background: $SURFACE !important; border-color: $BORDER !important;
        color: $TEXT !important;
    }
    div[data-testid="stStatusWidget"] p, details summary p { color: $TEXT !important; }
    .stCodeBlock code, pre code { background: $NOTE_BG !important; color: $TEXT !important; }
    hr { border-color: $BORDER !important; }

    /* ---------- Tweet cards ---------- */
    .chirp-card {
        background: $CARD;
        border: 1px solid $BORDER;
        border-left: 3px solid #3a3f4d;
        border-radius: 10px;
        padding: 14px 16px;
        margin-bottom: 12px;
        transition: border-color .15s ease;
        box-shadow: $SHADOW;
    }
    .chirp-card:hover { border-color: $CARD_HOVER; }
    .chirp-card.score-high   { border-left-color: #2ecc71; }
    .chirp-card.score-medium { border-left-color: #f1c40f; }
    .chirp-card.score-low    { border-left-color: #e94560; }

    .chirp-badge {
        display: inline-block;
        font-weight: 700;
        font-size: 0.8rem;
        padding: 2px 10px;
        border-radius: 999px;
        margin-right: 6px;
    }
    .chirp-badge.score-high   { background: #2ecc71; color: #08130c; }
    .chirp-badge.score-medium { background: #f1c40f; color: #211c04; }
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
    .chip-buyer { background: $BUYER_BG; color: $BUYER_FG; border: 1px solid $BUYER_FG; }
    .chip-chat  { background: $CHAT_BG;  color: $CHAT_FG;  border: 1px solid $CHAT_FG; }

    .chirp-author { font-weight: 600; color: $TEXT; margin: 10px 0 2px 0; }
    .chirp-handle { color: $MUTED; font-weight: 400; }
    .chirp-content { color: $TEXT; line-height: 1.55; margin: 6px 0 8px 0; white-space: pre-wrap; opacity: .92; }
    .chirp-meta { color: $MUTED; font-size: 0.82rem; margin-bottom: 6px; }
    .chirp-meta a { color: $ACCENT_SOFT; text-decoration: none; }
    .chirp-meta a:hover { text-decoration: underline; }

    .chirp-note {
        background: $NOTE_BG;
        border: 1px solid $NOTE_BORDER;
        border-radius: 8px;
        padding: 8px 12px;
        color: $NOTE_FG;
        font-size: 0.85rem;
        margin-top: 8px;
    }
    .note-tag {
        font-size: 0.62rem; font-weight: 800; letter-spacing: .12em;
        color: $ACCENT_SOFT; margin-right: 8px; text-transform: uppercase;
    }

    .example-hint { color: $MUTED; font-size: 0.85rem; margin: 4px 0 6px 0; }

    @media print {
        header, footer, [data-testid="stSidebar"], .stButton,
        [data-testid="stDownloadButton"], .stSelectbox, .stSlider,
        .stDivider, form, .example-hint { display: none !important; }
        body, .stApp { background: #ffffff !important; color: #111111 !important; }
        .chirp-card {
            background: #ffffff !important; border: 1px solid #dcdde1 !important;
            border-left: 4px solid #27ae60 !important; color: #111111 !important;
            page-break-inside: avoid; margin-bottom: 16px;
        }
        .chirp-author, .chirp-content { color: #222222 !important; }
        .chirp-handle, .chirp-meta { color: #666666 !important; }
        .chirp-note { background: #f5f6fa !important; border: 1px solid #dcdde1 !important; color: #2c3e50 !important; }
        .note-tag { color: #4a52c4 !important; }
        .chip-buyer  { background: #eafaf1 !important; color: #1e8449 !important; }
        .chip-chat   { background: #f2f3f5 !important; color: #5d6d7e !important; }
    }
</style>
""")


def inject_css() -> None:
    """Inject theme-aware CSS. Mode comes from session (default: dark)."""
    mode = "light" if st.session_state.get("light_mode") else "dark"
    css = _CSS_TEMPLATE.safe_substitute(_THEMES[mode])
    st.markdown(css, unsafe_allow_html=True)

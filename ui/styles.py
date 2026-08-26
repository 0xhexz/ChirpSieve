"""Custom CSS for the ChirpSieve dashboard (ARCHITECTURE.md §4.5).

Design system — "quiet surfaces, one accent", TWO modes (dark/light).
Tokens are substituted per mode; Streamlit chrome is overridden with SCOPED
selectors (no blanket '*' rules — those caused invisible-text bugs).
This is the only place raw CSS lives (AGENT.md Rule 3).
"""

from string import Template

import streamlit as st

_THEMES = {
    "dark": {
        "BG": "#0e0f13",
        "SURFACE": "#16181f",
        "CARD": "#1c1f28",
        "BORDER": "#2b303d",
        "TEXT": "#e8eaf0",
        "MUTED": "#9aa0ae",
        "ACCENT": "#6366f1",
        "ACCENT_SOFT": "#9ba3ff",
        "BUYER_BG": "rgba(46,204,113,.14)",
        "BUYER_FG": "#58d68d",
        "CHAT_BG": "rgba(154,160,174,.12)",
        "CHAT_FG": "#aab0bd",
        "NOTE_BG": "#14161d",
        "NOTE_BORDER": "#23262f",
        "NOTE_FG": "#b9bfcc",
        "INPUT_BG": "#101218",
        "HOVER_BG": "#20242e",
    },
    "light": {
        "BG": "#f7f8fa",
        "SURFACE": "#ffffff",
        "CARD": "#ffffff",
        "BORDER": "#dfe3ea",
        "TEXT": "#171923",
        "MUTED": "#5f6673",
        "ACCENT": "#4f46e5",
        "ACCENT_SOFT": "#4a52c4",
        "BUYER_BG": "#e7f7ee",
        "BUYER_FG": "#1e8449",
        "CHAT_BG": "#eef0f3",
        "CHAT_FG": "#5d6d7e",
        "NOTE_BG": "#f2f4f8",
        "NOTE_BORDER": "#e3e6ec",
        "NOTE_FG": "#3d4451",
        "INPUT_BG": "#ffffff",
        "HOVER_BG": "#eef0f6",
    },
}

_CSS_TEMPLATE = Template("""
<style>
    /* Hide Streamlit's system header (hamburger + Deploy toolbar).
       We ship our own brand header; the app menu is not needed in prod. */
    header[data-testid="stHeader"] { display: none !important; }
    .block-container { padding-top: 1.2rem !important; }

    /* ================= App canvas ================= */
    .stApp, [data-testid="stAppViewContainer"],
    [data-testid="stAppViewContainer"] > .main,
    section.main { background: $BG !important; }
    h1, h2, h3, h4, h5, p, span, li, label, summary { color: $TEXT; }
    [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] span { color: $TEXT; }
    [data-testid="stMarkdownContainer"] caption,
    [data-testid="stCaptionContainer"], figcaption { color: $MUTED !important; }

    /* ================= Sidebar ================= */
    section[data-testid="stSidebar"] {
        background: $SURFACE !important;
        border-right: 1px solid $BORDER;
    }
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] span,
    section[data-testid="stSidebar"] label { color: $TEXT !important; }
    section[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
    section[data-testid="stSidebar"] figcaption { color: $MUTED !important; }
    section[data-testid="stSidebar"] [data-testid="stMetricValue"] { color: $TEXT !important; }
    section[data-testid="stSidebar"] [data-testid="stMetricLabel"] p { color: $MUTED !important; }

    /* ================= Inputs ================= */
    div[data-testid="stTextInput"] input,
    div[data-testid="stTextArea"] textarea,
    div[data-testid="stDateInput"] input,
    div[data-testid="stSelectbox"] > div > div,
    div[data-bas-web-view="theme"] input {
        background: $INPUT_BG !important; color: $TEXT !important;
        border: 1px solid $BORDER !important; border-radius: 8px !important;
    }
    div[data-testid="stSelectbox"] svg { fill: $MUTED; }

    /* ================= Buttons ================= */
    .stButton > button {
        border-radius: 8px; border: 1px solid $BORDER;
        background: $SURFACE; color: $TEXT;
        transition: all .12s ease;
    }
    .stButton > button:hover {
        border-color: $ACCENT; color: $ACCENT; background: $HOVER_BG;
    }
    .stButton > button[kind="primary"] {
        background: $ACCENT; border-color: $ACCENT; color: #ffffff;
    }
    .stButton > button[kind="primary"]:hover { filter: brightness(1.08); color: #fff; }
    .stButton > button:disabled { opacity: .55; color: $MUTED; }

    /* ================= Panels: status, expander, alert, code ================= */
    div[data-testid="stStatusWidget"], details[data-testid="stExpander"],
    div[data-testid="stExpanderDetails"] {
        background: $SURFACE !important; border-color: $BORDER !important;
    }
    div[data-testid="stStatusWidget"] *,
    details[data-testid="stExpander"] *, div[data-testid="stExpanderDetails"] * {
        color: $TEXT !important;
    }
    div[data-testid="stStatusWidget"] code,
    details code, pre code { background: $NOTE_BG !important; color: $TEXT !important; }
    div[data-testid="stAlert"] { background: $SURFACE !important; color: $TEXT !important; }
    div[data-testid="stAlert"] p { color: $TEXT !important; }
    hr { border-color: $BORDER !important; }


    /* ================= Tweet cards =================
       Card frame = bordered container, styled ONLY in the main area.
       Sidebar keeps its own neutral look (scoped override below) so the
       history rows never get sucked into card styling again. */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background: $CARD !important;
        border: 1px solid $BORDER !important;
        border-radius: 10px !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"] {
        background: $SURFACE !important;
        border-color: $BORDER !important;
        border-radius: 8px !important;
    }

    .tier-bar { height: 3px; border-radius: 3px; width: 42px; margin-bottom: 8px; }
    .tier-bar.score-high { background: #2ecc71; }
    .tier-bar.score-medium { background: #f1c40f; }
    .tier-bar.score-low { background: #e94560; }

    .chirp-badge {
        display: inline-block; font-weight: 700; font-size: .8rem;
        padding: 2px 10px; border-radius: 999px; margin-right: 6px;
    }
    .chirp-badge.score-high   { background: #2ecc71; color: #08130c; }
    .chirp-badge.score-medium { background: #f1c40f; color: #211c04; }
    .chirp-badge.score-low    { background: #e94560; color: #fff; }

    .chirp-chip {
        display: inline-block; font-size: .68rem; font-weight: 700;
        letter-spacing: .08em; text-transform: uppercase;
        padding: 3px 9px; border-radius: 999px; vertical-align: middle;
    }
    .chip-buyer { background: $BUYER_BG; color: $BUYER_FG; border: 1px solid $BUYER_FG; }
    .chip-chat  { background: $CHAT_BG;  color: $CHAT_FG;  border: 1px solid $CHAT_FG; }

    .chirp-author { font-weight: 600; color: $TEXT; margin: 10px 0 2px 0; }
    .chirp-handle { color: $MUTED; font-weight: 400; }
    .chirp-content { color: $TEXT; line-height: 1.55; margin: 6px 0 8px 0; white-space: pre-wrap; opacity: .92; }
    .chirp-meta { color: $MUTED; font-size: .82rem; margin-bottom: 6px; }
    .chirp-meta a { color: $ACCENT_SOFT; text-decoration: none; }
    .chirp-meta a:hover { text-decoration: underline; }

    .chirp-note {
        background: $NOTE_BG; border: 1px solid $NOTE_BORDER; border-radius: 8px;
        padding: 8px 12px; color: $NOTE_FG; font-size: .85rem; margin-top: 8px;
    }
    .note-tag {
        font-size: .62rem; font-weight: 800; letter-spacing: .12em;
        color: $ACCENT_SOFT; margin-right: 8px; text-transform: uppercase;
    }

    .example-hint { color: $MUTED; font-size: .85rem; margin: 4px 0 6px 0; }

    @media print {
        header, footer, [data-testid="stSidebar"], .stButton,
        [data-testid="stDownloadButton"], .stSelectbox, .stSlider,
        .stDivider, form, .example-hint { display: none !important; }
        body, .stApp { background: #fff !important; color: #111 !important; }
        .chirp-content, .chirp-author { color: #222 !important; }
        .chirp-handle, .chirp-meta { color: #666 !important; }
        .chirp-note { background: #f5f6fa !important; color: #2c3e50 !important; }
        .note-tag { color: #4a52c4 !important; }
        .chip-buyer { background: #eafaf1 !important; color: #1e8449 !important; }
        .chip-chat { background: #f2f3f5 !important; color: #5d6d7e !important; }
    }
</style>
""")


def inject_css() -> None:
    """Inject theme-aware CSS. Mode comes from session (default: dark)."""
    mode = "light" if st.session_state.get("light_mode") else "dark"
    css = _CSS_TEMPLATE.safe_substitute(_THEMES[mode])
    st.markdown(css, unsafe_allow_html=True)

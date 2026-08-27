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
    },
}

_CSS_TEMPLATE = Template("""
<style>
    /* REMOVE Streamlit's system header entirely (hamburger + ⋮ app menu +
       Deploy bar) — owner wants zero Streamlit chrome anywhere. The sidebar
       is forced open (initial_sidebar_state='expanded' in app.py) and the
       sidebar's own collapse button is hidden below so a user can never get
       stuck in a collapsed state with no header button to reopen it. */
    header[data-testid="stHeader"] { display: none !important; }
    section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] {
        display: none !important;
    }

    /* Theme toggle floats at the top-right of the app canvas (no header to
       anchor to). st-key-light_mode is the stable Streamlit widget hook. */
    .st-key-light_mode {
        position: fixed !important;
        top: 0.9rem !important;
        right: 1rem !important;
        z-index: 1000000 !important;
        width: auto !important;
        height: auto !important;
        margin: 0 !important;
        padding: 0 !important;
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
    }
    .st-key-light_mode label {
        background: $SURFACE !important;
        border: 1px solid $BORDER !important;
        border-radius: 999px !important;
        padding: 0.05rem 0.6rem !important;
        box-shadow: 0 2px 6px rgba(0,0,0,.08);
        gap: 0.3rem !important;
        margin: 0 !important;
        width: auto !important;
        height: auto !important;
        align-items: center !important;
    }
    .st-key-light_mode label:hover {
        border-color: $ACCENT !important;
    }
    /* Label text — compact, visible in both themes */
    .st-key-light_mode [data-testid="stWidgetLabel"] p {
        color: $TEXT !important;
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        margin: 0 !important;
    }
    /* Switch track — the div that is NOT the hidden input span and NOT
       the stWidgetLabel. Forced colors so the knob is never white-on-white
       in light mode. Checked = light mode active (track accent, knob white).
       Unchecked track uses $MUTED (not $BORDER) so it reads on dark mode. */
    .st-key-light_mode label > div:not([data-testid="stWidgetLabel"]):not([style*="clip"]) {
        background: $MUTED !important;
        width: 2rem !important;
        height: 1.1rem !important;
        border-radius: 999px !important;
        position: relative !important;
        flex-shrink: 0 !important;
        overflow: hidden !important; /* keep the knob inside the track */
    }
    .st-key-light_mode label:has(input:checked) > div:not([data-testid="stWidgetLabel"]):not([style*="clip"]) {
        background: $ACCENT !important;
    }
    /* Switch knob — the child div inside the track. transform: none cancels
       Streamlit's native translateX (which otherwise doubles with our left
       and pushes the knob over the label text). */
    .st-key-light_mode label > div:not([data-testid="stWidgetLabel"]):not([style*="clip"]) > div {
        background: $TEXT !important;
        width: 0.8rem !important;
        height: 0.8rem !important;
        border-radius: 50% !important;
        position: absolute !important;
        top: 0.15rem !important;
        left: 0.15rem !important;
        transform: none !important;
        transition: left 0.15s ease !important;
    }
    .st-key-light_mode label:has(input:checked) > div:not([data-testid="stWidgetLabel"]):not([style*="clip"]) > div {
        background: #ffffff !important;
        left: 1.05rem !important;
    }
    .block-container { padding-top: 1.2rem !important; }

    /* Custom sidebar hamburger toggle (☰) — replaces the removed system
       header hamburger. One click closes the sidebar, another opens it.
       Sits over the sidebar's empty top-right corner (the native spot);
       jumps to the top-left corner while collapsed (see _COLLAPSE_ON_CSS). */
    .st-key-sb_toggle_btn {
        height: 0 !important;
        overflow: visible !important;
        margin: 0 !important;
        padding: 0 !important;
    }
    .st-key-sb_toggle_btn button {
        position: fixed !important;
        left: 252px !important;
        top: 12px !important;
        z-index: 1000001 !important;
        width: 2.4rem !important;
        height: 2.4rem !important;
        min-height: 2.4rem !important;
        border-radius: 8px !important;
        padding: 0 !important;
        background: transparent !important;
        border: none !important;
        color: $TEXT !important;
        font-size: 1.2rem !important;
        line-height: 1 !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
    }
    .st-key-sb_toggle_btn button:hover {
        background: $CARD !important;
    }
    .st-key-sb_toggle_btn:focus-within button {
        outline: 2px solid $ACCENT !important;
    }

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
    /* Placeholders must stay readable on dark input backgrounds */
    div[data-testid="stTextInput"] input::placeholder,
    div[data-testid="stTextArea"] textarea::placeholder,
    div[data-testid="stDateInput"] input::placeholder,
    input::placeholder, textarea::placeholder {
        color: $MUTED !important; opacity: 1 !important;
    }
    /* Calendar / chevron icons inherit muted tone */
    div[data-testid="stDateInput"] svg,
    div[data-testid="stSelectbox"] svg,
    div[data-testid="stTextInput"] button svg { fill: $MUTED; }

    /* Modal dialogs follow the same surfaces as cards */
    [data-testid="stDialog"] div[role="dialog"] {
        background: $CARD !important;
        border: 1px solid $BORDER !important;
        border-radius: 12px !important;
    }
    [data-testid="stDialog"] h2,
    [data-testid="stDialog"] p,
    [data-testid="stDialog"] span,
    [data-testid="stDialog"] label { color: $TEXT !important; }

    /* Header three-dot (⋮) app menu popover — the native base theme keeps a
       dark background even in light mode (menu text was dark-on-dark). */
    [data-testid="stMainMenuPopover"] {
        background: $SURFACE !important;
        border: 1px solid $BORDER !important;
        border-radius: 8px !important;
        box-shadow: 0 4px 12px rgba(0,0,0,.12);
    }
    [data-testid="stMainMenuPopover"] [data-testid="stMainMenuItemLabel"] {
        color: $TEXT !important;
    }
    [data-testid="stMainMenuPopover"] [data-testid="stMainMenuDivider"] {
        background: $BORDER !important;
    }
    [data-testid="stMainMenuPopover"] [data-testid="stMainMenuRecordingIndicator"] {
        color: $MUTED !important;
    }

    div[data-testid="stTextInput"] input,
    div[data-testid="stTextArea"] textarea,
    div[data-testid="stDateInput"] input,
    div[data-testid="stSelectbox"] > div > div,
    div[data-bas-web-view="theme"] input {
        background: $INPUT_BG !important; color: $TEXT !important;
        border: 1px solid $BORDER !important; border-radius: 8px !important;
    }
    /* Selectbox inner value text — Streamlit 1.62 renders it in an <input>
       whose color comes from the native base theme (white in dark base),
       making it invisible on the light INPUT_BG. */
    div[data-testid="stSelectbox"] input {
        color: $TEXT !important;
        caret-color: $TEXT !important;
    }

    /* Slider (Minimum Relevance Score) — the native base theme (dark) makes
       the track transparent/white in light mode. Force the rail colour and
       ensure the value label and tick marks follow the theme. */
    [data-testid="stSlider"] [class*="e23vpic5"] {
        background: $BORDER !important;
    }
    [data-testid="stSlider"] [data-testid="stSliderThumbValue"] p {
        color: $ACCENT !important;
    }
    [data-testid="stSlider"] [data-testid="stSliderTickBar"] p {
        color: $MUTED !important;
    }
    /* Selectbox dropdown popup — Streamlit 1.62 uses this testid (NOT
       baseweb). The native base theme gives it a black background even in
       light mode. Theme tokens adapt both ways. */
    div[data-testid="stSelectboxVirtualDropdown"] {
        background: $SURFACE !important;
        border: 1px solid $BORDER !important;
        border-radius: 8px !important;
    }
    div[data-testid="stSelectboxVirtualDropdown"] li,
    div[data-testid="stSelectboxVirtualDropdown"] [data-item-hl] {
        color: $TEXT !important;
        background: transparent !important;
    }
    div[data-testid="stSelectboxVirtualDropdown"] [data-hovered] [data-item-hl],
    div[data-testid="stSelectboxVirtualDropdown"] [data-focused] [data-item-hl] {
        background: $CARD !important;
        color: $TEXT !important;
    }
    /* Date picker popups (calendar, month/year header, quick-select) — same
       native-dark-theme bleed; make them follow the theme tokens too. */
    div[data-testid="stDateInputCalendar"],
    div[data-testid="stDateInputHeaderPickerPopover"],
    div[data-testid="stDateInputQuickSelectPopover"] {
        background: $SURFACE !important;
        border: 1px solid $BORDER !important;
        border-radius: 8px !important;
        color: $TEXT !important;
    }
    div[data-testid="stDateInputCalendar"] * {
        color: $TEXT !important;
    }
    div[data-testid="stSelectbox"] svg { fill: $MUTED; }

    /* ================= Tooltips (the "?" help bubble) =================
       The blanket "p, span { color: $TEXT }" rule above also hits tooltip
       content, and Streamlit's native base theme is DARK: in light mode the
       tooltip box is dark (native) but our rule paints the text dark too →
       dark-on-dark, invisible. Force the whole bubble to follow theme tokens. */
    [data-testid="stTooltipContent"],
    [data-testid="stTooltipErrorContent"] {
        background: $SURFACE !important;
        color: $TEXT !important;
        border: 1px solid $BORDER !important;
        box-shadow: 0 6px 20px rgba(0, 0, 0, .15) !important;
    }
    [data-testid="stTooltipContent"] p,
    [data-testid="stTooltipContent"] span,
    [data-testid="stTooltipContent"] li,
    [data-testid="stTooltipErrorContent"] p,
    [data-testid="stTooltipErrorContent"] span {
        color: $TEXT !important;
    }

    /* ================= Buttons: hierarchy, not decoration ============
       Only the PRIMARY kind gets color (the one true CTA per screen).
       Secondary/utility buttons stay native-quiet; destructive actions are
       guarded by confirmation flows instead of loud styling. */
    /* Secondary/utility buttons need an explicit ghost surface so borders
       and labels stay visible on the dark sidebar (native ones vanish).
       Covers plain, download (export CSV/JSON/HTML) and link buttons. */
    .stButton > button:not([kind="primary"]),
    .stButton > button[kind="secondary"],
    [data-testid="stBaseButton-secondary"],
    [data-testid="stDownloadButton"] > button,
    [data-testid="stLinkButton"] > button {
        background: $SURFACE !important;
        border: 1px solid $BORDER !important;
        color: $TEXT !important;
    }
    .stButton > button:not([kind="primary"]):hover,
    [data-testid="stBaseButton-secondary"]:hover,
    [data-testid="stDownloadButton"] > button:hover,
    [data-testid="stLinkButton"] > button:hover {
        border-color: $ACCENT !important;
        color: $ACCENT !important;
    }
    /* Bookmark star: bigger glyph, centered */
    .stButton > button {
        font-size: 1.05rem;
        line-height: 1.2;
    }
    .stButton > button:not([kind="primary"]):disabled {
        opacity: .55; color: $MUTED;
    }
    .stButton > button[kind="primary"] {
        background: $ACCENT !important;
        border-color: $ACCENT !important;
        color: #ffffff !important;
    }
    .stButton > button[kind="primary"]:hover { filter: brightness(1.08); }

    /* ================= Panels: status, expander, alert, code ================= */
    div[data-testid="stStatusWidget"], details[data-testid="stExpander"],
    div[data-testid="stExpanderDetails"] {
        background: $SURFACE !important; border-color: $BORDER !important;
    }
    div[data-testid="stStatusWidget"] *,
    details[data-testid="stExpander"] *, div[data-testid="stExpanderDetails"] * {
        color: $TEXT !important;
    }
    /* Status widget (st.status) + expanders — title row is the <summary>
       inside div[data-testid="stExpander"]. NOTE: the testid sits on the
       outer DIV, NOT on the <details> element, so "details[data-testid=...]"
       never matched. The native base theme paints this summary dark
       (#121419), so in light mode the title goes black when expanded. */
    div[data-testid="stExpander"] summary {
        background: $SURFACE !important;
        color: $TEXT !important;
        border: none !important;
    }
    div[data-testid="stExpander"] summary:hover {
        background: $CARD !important;
    }
    /* Status widget's expanded body — Streamlit paints an inner
       emotion-styled div (class like st-emotion-cache-*) with the native
       dark base-theme background, so it goes black when expanded in light
       mode. Wildcard keeps this robust across Streamlit rebuilds. */
    div[data-testid="stStatusWidget"] div[class*="st-emotion-cache"] {
        background: $SURFACE !important;
        color: $TEXT !important;
    }
    div[data-testid="stStatusWidget"] code,
    details code, pre code { background: $NOTE_BG !important; color: $TEXT !important; }
    div[data-testid="stAlert"] { background: $SURFACE !important; color: $TEXT !important; }
    div[data-testid="stAlert"] p { color: $TEXT !important; }
    hr { border-color: $BORDER !important; }


    /* ================= Tweet cards ================= */
    .chirp-card {
        background: $CARD;
        border: 1px solid $BORDER;
        border-left: 3px solid #3a3f4d;
        border-radius: 10px;
        padding: 14px 16px;
        margin-bottom: 12px;
        transition: border-color .15s ease;
    }
    .chirp-card:hover { border-color: $MUTED; }
    .chirp-card.score-high   { border-left-color: #2ecc71; }
    .chirp-card.score-medium { border-left-color: #f1c40f; }
    .chirp-card.score-low    { border-left-color: #e94560; }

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
    .chip-new   { background: $ACCENT;   color: #ffffff;   border: 1px solid $ACCENT; }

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

    .star-top { height: 10px; }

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

# Injected only while the sidebar is collapsed: shrink the sidebar to zero
# (main expands to full width) and slide the ☰ toggle to the top-left corner.
_COLLAPSE_ON_CSS = Template("""
<style>
    section[data-testid="stSidebar"] {
        width: 0px !important;
        min-width: 0px !important;
        max-width: 0px !important;
        flex: 0 0 0px !important;
        visibility: hidden !important;
        overflow: hidden !important;
    }
    [data-testid="stMain"] { width: 100% !important; }
    .st-key-sb_toggle_btn button {
        left: 12px !important;
        background: $SURFACE !important;
        border: 1px solid $BORDER !important;
    }
</style>
""")


def inject_css() -> None:
    """Inject theme-aware CSS. Mode comes from session (default: dark)."""
    mode = "light" if st.session_state.get("light_mode") else "dark"
    css = _CSS_TEMPLATE.safe_substitute(_THEMES[mode])
    if st.session_state.get("_sb_collapsed"):
        css += _COLLAPSE_ON_CSS.safe_substitute(_THEMES[mode])
    st.markdown(css, unsafe_allow_html=True)

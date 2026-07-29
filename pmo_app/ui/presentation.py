"""Bright production presentation layer; contains styling only."""
import pandas as pd
import streamlit as st


def apply_bright_presentation():
    LIGHT_THEME = {
        "bg": "#F6F1EA",
        "surface": "#FFFDFC",
        "surface2": "#EFE7DD",
        "border": "#D4C0A8",
        "text": "#30231E",
        "muted": "#6E5C52",
        "primary_bg": "#B96E2F",
        "primary_hover": "#A85F25",
        "primary_text": "#FFFFFF",
        "secondary_bg": "#355E61",
        "secondary_hover": "#294B4E",
        "secondary_text": "#FFFFFF",
        "disabled_bg": "#D8C9B8",
        "disabled_text": "#6E6258",
        "input_bg": "#FFFFFF",
        "input_text": "#30231E",
        "table_bg": "#FFFFFF",
        "table_alt": "#F7F1EA",
        "table_header": "#E8DACB",
        "table_text": "#2D211D",
        "table_border": "#CDBBA7",
    }
    
    _ui = LIGHT_THEME
    
    st.markdown(f"""
    <style>
    :root {{
        --bg: {_ui["bg"]}; --surface: {_ui["surface"]}; --surface2: {_ui["surface2"]};
        --border: {_ui["border"]}; --text: {_ui["text"]}; --muted: {_ui["muted"]};
        --primary-bg: {_ui["primary_bg"]}; --primary-hover: {_ui["primary_hover"]}; --primary-text: {_ui["primary_text"]};
        --secondary-bg: {_ui["secondary_bg"]}; --secondary-hover: {_ui["secondary_hover"]}; --secondary-text: {_ui["secondary_text"]};
        --disabled-bg: {_ui["disabled_bg"]}; --disabled-text: {_ui["disabled_text"]};
        --input-bg: {_ui["input_bg"]}; --input-text: {_ui["input_text"]};
    }}
    html, body, [class*="css"], .stApp, button, input, textarea, select {{
        font-family: "Segoe UI Variable", "Segoe UI", Aptos, sans-serif !important;
    }}
    .stApp {{ background: var(--bg) !important; color: var(--text) !important; }}
    .block-container {{ max-width: 1500px; padding-top: 1.8rem; padding-bottom: 3rem; }}
    h1, h2, h3, h4, h5, h6, label {{ color: var(--text) !important; font-weight: 650 !important; }}
    p, .stCaption, [data-testid="stCaptionContainer"] {{ color: var(--muted) !important; }}
    
    div[data-testid="stMetric"], div[data-testid="stFileUploader"], div[data-testid="stExpander"], div[data-testid="stPopoverBody"] {{
        background: var(--surface) !important; border: 1px solid var(--border) !important; border-radius: 14px;
    }}
    div[data-testid="stMetric"] {{ padding: 14px 16px; box-shadow: 0 5px 18px rgba(0,0,0,.12); }}
    div[data-testid="stMetricValue"], div[data-testid="stMetricLabel"] {{ color: var(--text) !important; }}
    div[data-testid="stFileUploader"] {{ padding: 10px 14px; min-height: 150px; }}
    section[data-testid="stFileUploaderDropzone"] {{ background: var(--surface2) !important; border-color: var(--border) !important; }}
    
    div[data-baseweb="select"] > div, div[data-baseweb="input"] > div, div[data-baseweb="base-input"],
    input, textarea {{ background: var(--input-bg) !important; color: var(--input-text) !important; border-color: var(--border) !important; }}
    div[data-baseweb="select"] span, div[data-baseweb="select"] input, div[data-baseweb="input"] input {{
        color: var(--input-text) !important; -webkit-text-fill-color: var(--input-text) !important;
    }}
    [data-baseweb="popover"], [role="listbox"], [role="option"] {{ background: var(--surface) !important; color: var(--text) !important; }}
    
    /* Primary actions */
    .stButton > button[kind="primary"], button[data-testid="baseButton-primary"] {{
        min-height: 46px; border-radius: 10px; font-weight: 750 !important;
        background: var(--primary-bg) !important; border: 1px solid var(--primary-hover) !important;
        color: var(--primary-text) !important; opacity: 1 !important; text-shadow: none !important;
    }}
    .stButton > button[kind="primary"] *, button[data-testid="baseButton-primary"] * {{ color: var(--primary-text) !important; }}
    .stButton > button[kind="primary"]:hover, button[data-testid="baseButton-primary"]:hover {{ background: var(--primary-hover) !important; }}
    
    /* Secondary and upload actions */
    .stButton > button:not([kind="primary"]), button[data-testid="baseButton-secondary"],
    section[data-testid="stFileUploaderDropzone"] button {{
        border-radius: 9px; font-weight: 700 !important; background: var(--secondary-bg) !important;
        border: 1px solid var(--border) !important; color: var(--secondary-text) !important;
        opacity: 1 !important; text-shadow: none !important;
    }}
    .stButton > button:not([kind="primary"]) *, button[data-testid="baseButton-secondary"] *,
    section[data-testid="stFileUploaderDropzone"] button * {{ color: var(--secondary-text) !important; }}
    .stButton > button:not([kind="primary"]):hover, button[data-testid="baseButton-secondary"]:hover,
    section[data-testid="stFileUploaderDropzone"] button:hover {{ background: var(--secondary-hover) !important; }}
    
    /* Disabled actions retain readable mode-specific contrast */
    .stButton > button:disabled, button[data-testid="baseButton-primary"]:disabled,
    button[data-testid="baseButton-secondary"]:disabled {{
        background: var(--disabled-bg) !important; border-color: var(--border) !important;
        color: var(--disabled-text) !important; opacity: 1 !important; cursor: not-allowed !important;
    }}
    .stButton > button:disabled *, button:disabled * {{ color: var(--disabled-text) !important; }}
    
    /* Upload text and filenames */
    div[data-testid="stFileUploader"] label, div[data-testid="stFileUploader"] small,
    div[data-testid="stFileUploader"] span, [data-testid="stUploadedFile"],
    [data-testid="stFileUploaderDropzoneInstructions"] div, [data-testid="stFileUploaderDropzoneInstructions"] small {{
        color: var(--text) !important;
    }}
    
    button[data-baseweb="tab"] {{ color: var(--muted) !important; font-weight: 650; }}
    button[data-baseweb="tab"][aria-selected="true"] {{ color: var(--text) !important; }}
    [data-testid="stDataFrame"], [data-testid="stTable"] {{ border: 1px solid {_ui["table_border"]}; border-radius: 12px; overflow: hidden; background: #FFFFFF !important; }}
    hr {{ border-color: var(--border) !important; }}
    #MainMenu, footer, header[data-testid="stHeader"] {{ visibility: hidden; }}
    </style>
    """, unsafe_allow_html=True)
    
    _native_dataframe = st.dataframe
    
    def _themed_dataframe(data=None, *args, **kwargs):
        """Render all display tables on a light surface for consistent readability."""
        if isinstance(data, pd.DataFrame):
            row_bg = _ui["table_bg"]
            alt_bg = _ui["table_alt"]
            header_bg = _ui["table_header"]
            text = _ui["table_text"]
            border = _ui["table_border"]
            styler = data.style.set_table_styles([
                {"selector": "table", "props": [("background-color", row_bg), ("color", text)]},
                {"selector": "thead th", "props": [("background-color", header_bg), ("color", text), ("font-weight", "700"), ("border", f"1px solid {border}")]},
                {"selector": "tbody td", "props": [("color", text), ("border", f"1px solid {border}")]},
            ]).set_properties(**{"background-color": row_bg, "color": text, "border-color": border})
            if len(data) > 1:
                styler = styler.apply(lambda row: [f"background-color: {alt_bg}; color: {text}" if row.name % 2 else f"background-color: {row_bg}; color: {text}" for _ in row], axis=1)
            data = styler
        return _native_dataframe(data, *args, **kwargs)
    
    st.dataframe = _themed_dataframe
    return LIGHT_THEME

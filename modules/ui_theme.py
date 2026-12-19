"""Shared Midnight Navy + Teal UI theme for all FinSight AI pages."""

import streamlit as st

MIDNIGHT_NAVY = "#101C2C"
TEAL = "#26B8A5"
OFF_WHITE = "#F5F7FA"


def inject_finsight_theme() -> None:
    """Apply the fixed FinSight AI visual theme across Streamlit pages."""
    st.markdown(
        f"""
        <style>
        :root {{
            --finsight-navy: {MIDNIGHT_NAVY};
            --finsight-teal: {TEAL};
            --finsight-white: {OFF_WHITE};
        }}
        html, body, [data-testid="stAppViewContainer"] {{
            background: {MIDNIGHT_NAVY} !important;
            color: {OFF_WHITE} !important;
            font-family: "Inter", "Segoe UI", sans-serif !important;
        }}
        [data-testid="stHeader"] {{ background: {MIDNIGHT_NAVY} !important; }}
        [data-testid="stSidebar"] {{
            background: #0D1826 !important;
            border-right: 1px solid rgba(38, 184, 165, 0.20);
        }}
        [data-testid="stSidebar"] * {{ color: {OFF_WHITE} !important; }}
        .block-container {{
            max-width: 1400px;
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
        }}
        h1, h2, h3, h4, h5, h6, p, label, span, div {{
            color: {OFF_WHITE};
        }}
        [data-testid="stCaptionContainer"] {{ color: #C7D2DF !important; }}
        [data-baseweb="tab-list"] {{
            background: rgba(245, 247, 250, 0.06) !important;
            border: 1px solid rgba(38, 184, 165, 0.22) !important;
            border-radius: 10px !important;
        }}
        [data-baseweb="tab"] {{ color: #C7D2DF !important; }}
        [aria-selected="true"][data-baseweb="tab"] {{
            background: {TEAL} !important;
            color: {MIDNIGHT_NAVY} !important;
        }}
        [data-baseweb="tab-highlight"] {{ display: none !important; }}
        [data-testid="stVerticalBlockBorderWrapper"] {{
            background: rgba(245, 247, 250, 0.055) !important;
            border: 1px solid rgba(245, 247, 250, 0.12) !important;
            border-radius: 12px !important;
        }}
        [data-testid="stForm"] {{
            background: rgba(245, 247, 250, 0.055) !important;
            border: 1px solid rgba(38, 184, 165, 0.18) !important;
            border-radius: 12px !important;
            padding: 1rem !important;
        }}
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-baseweb="select"] > div,
        [data-testid="stDateInput"] div {{
            background: #17283B !important;
            color: {OFF_WHITE} !important;
            border-color: rgba(38, 184, 165, 0.28) !important;
        }}
        [data-testid="stTextInput"] input::placeholder {{ color: #AAB7C4 !important; }}
        button[kind="primary"] {{
            background: {TEAL} !important;
            color: {MIDNIGHT_NAVY} !important;
            border: none !important;
            font-weight: 700 !important;
        }}
        button[kind="secondary"] {{
            background: transparent !important;
            color: {OFF_WHITE} !important;
            border: 1px solid rgba(38, 184, 165, 0.55) !important;
        }}
        [data-testid="stDataFrame"] {{
            border: 1px solid rgba(38, 184, 165, 0.20);
            border-radius: 10px;
        }}
        [data-testid="stAlert"] {{
            background: #17283B !important;
            color: {OFF_WHITE} !important;
            border: 1px solid rgba(38, 184, 165, 0.24);
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )

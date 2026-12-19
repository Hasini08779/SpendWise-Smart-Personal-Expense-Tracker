

from __future__ import annotations

import html
import re
from typing import Dict, Tuple

import streamlit as st

from modules.auth import (
    MIN_PASSWORD_LENGTH,
    AuthError,
    init_auth_session,
    login_user,
    register_user,
)
from modules.database import DatabaseConnectionError

ACCENT_THEMES: Dict[str, Dict[str, str]] = {
    "FinSight": {
        "primary": "#4F78F4",
        "secondary": "#7E63E8",
        "hover": "#3F66DF",
        "glow": "rgba(79, 120, 244, 0.28)",
        "soft": "rgba(79, 120, 244, 0.10)",
    },
}

# Crisp inline Lucide-compatible SVG icons (24x24 viewBox)
_LUCIDE_PATHS: Dict[str, str] = {
    "shield-check": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    "sparkles": '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/><path d="M20 3v4"/><path d="M22 5h-4"/>',
    "trending-up": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "mail": '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
    "user": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "wallet": '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    "moon": '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    "palette": '<circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".5" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/>',
    "alert-circle": '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>',
    "check-circle": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
}


def _lucide(name: str, size: int = 16, color: str = "currentColor") -> str:
    """Return a clean inline Lucide SVG icon string."""
    paths = _LUCIDE_PATHS.get(name, "")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" '
        f'style="vertical-align:middle;flex-shrink:0;">{paths}</svg>'
    )


def _strip_indent(markup: str) -> str:
    """Strip leading whitespace on each line so Streamlit never parses HTML as code blocks."""
    return "\n".join(line.strip() for line in markup.splitlines() if line.strip())


def _init_auth_ui_state() -> None:
    """Initialize authentication presentation state only."""
    if "auth_dark_mode" not in st.session_state:
        st.session_state["auth_dark_mode"] = False
    if "auth_mode" not in st.session_state:
        st.session_state["auth_mode"] = "login"


def _compute_password_strength(password: str) -> Tuple[int, str, str]:
    """Return (percent, label, hex_color) for live password strength feedback."""
    if not password:
        return 0, "Enter at least 8 characters", "#F5F7FA"

    score = 0
    if len(password) >= MIN_PASSWORD_LENGTH:
        score += 1
    if len(password) >= 12:
        score += 1
    if re.search(r"[A-Z]", password) and re.search(r"[a-z]", password):
        score += 1
    if re.search(r"\d", password):
        score += 1
    if re.search(r"[^A-Za-z0-9]", password):
        score += 1

    if score <= 2:
        return 35, "Weak — add uppercase, digits & symbols", "#26B8A5"
    if score == 3:
        return 68, "Good — strong enough to continue", "#F5F7FA"
    return 100, "Strong — enterprise-grade password", "#26B8A5"


def _inject_fintech_auth_styles() -> None:
    """Inject the fixed Midnight Navy + Teal auth styling."""
    accent = ACCENT_THEMES["FinSight"]

    bg_base = "#101C2C"
    bg_surface = "rgba(23, 40, 59, 0.96)"
    bg_input = "#17283B"
    hero_surface = "linear-gradient(145deg, #101C2C, #17283B)"
    surface_right = hero_surface
    text_main = "#F5F7FA"
    text_muted = "#C7D2DF"
    border_glass = "rgba(38, 184, 165, 0.22)"
    border = border_glass
    shadow_card = "0 24px 60px rgba(16, 28, 44, 0.55), inset 0 1px 0 rgba(245, 247, 250, 0.08)"

    err_color = "#F5F7FA"
    css = _strip_indent(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
        :root {{
            --fs-bg: {bg_base};
            --fs-surface: {bg_surface};
            --fs-input: {bg_input};
            --fs-hero: {hero_surface};
            --fs-text: {text_main};
            --fs-muted: {text_muted};
            --fs-border: {border_glass};
            --fs-shadow: {shadow_card};
            --fs-accent: {accent['primary']};
            --fs-accent-2: {accent['secondary']};
            --fs-accent-hover: {accent['hover']};
            --fs-glow: {accent['glow']};
            --fs-soft: {accent['soft']};
        }}

    /* Hide sidebar and top chrome cleanly on auth screen */
    [data-testid="stSidebar"],
    [data-testid="collapsedControl"] {{
        display: none !important;
    }}

    [data-testid="stAppViewContainer"] {{
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
        color: var(--fs-text) !important;
        background:
            radial-gradient(880px circle at 12% 18%, var(--fs-soft), transparent 55%),
            radial-gradient(760px circle at 88% 82%, rgba(38, 184, 165, 0.12), transparent 55%),
            var(--fs-bg) !important;
        transition: background 0.4s ease, color 0.3s ease;
    }}

    [data-testid="stHeader"] {{
        background: transparent !important;
    }}

    .block-container {{
        max-width: 1250px !important;
        padding: 5.2rem 1.25rem 2.5rem !important;
        margin: 0 auto !important;
    }}

    /* Typography & Widget Styling */
    .stApp, .stApp p, .stApp label, .stApp span, .stApp div {{
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }}

    [data-testid="stWidgetLabel"] p {{
        color: var(--fs-text) !important;
        font-weight: 500 !important;
        font-size: 0.85rem !important;
    }}

    /* Glassmorphic Text Inputs */
    [data-testid="stTextInput"] input {{
        background-color: var(--fs-input) !important;
        color: var(--fs-text) !important;
        border: 1px solid var(--fs-border) !important;
        border-radius: 12px !important;
        padding: 0.65rem 0.9rem !important;
        font-size: 0.92rem !important;
        transition: border-color 0.25s ease, box-shadow 0.25s ease, transform 0.2s ease !important;
    }}

    [data-testid="stTextInput"] input::placeholder {{
        color: var(--fs-muted) !important;
        opacity: 0.7 !important;
    }}

    [data-testid="stTextInput"] input:focus {{
        border-color: var(--fs-accent) !important;
        box-shadow: 0 0 0 3px var(--fs-soft) !important;
    }}

    /* Primary Gradient CTA Button */
    button[kind="primary"] {{
        background: linear-gradient(135deg, var(--fs-accent), var(--fs-accent-2)) !important;
        color: #FFFFFF !important;
        border: none !important;
        border-radius: 12px !important;
        padding: 0.65rem 1.25rem !important;
        font-weight: 600 !important;
        font-size: 0.95rem !important;
        box-shadow: 0 10px 28px var(--fs-glow) !important;
        transition: transform 0.22s ease, box-shadow 0.22s ease, filter 0.22s ease !important;
    }}

    button[kind="primary"]:hover {{
        transform: translateY(-2px) !important;
        filter: brightness(1.06) !important;
        box-shadow: 0 14px 34px var(--fs-glow) !important;
    }}

    button[kind="primary"]:active {{
        transform: translateY(0) !important;
    }}

    /* Tabs */
    [data-baseweb="tab-list"] {{
        background: var(--fs-soft) !important;
        border-radius: 12px !important;
        padding: 4px !important;
        gap: 4px !important;
        border: 1px solid var(--fs-border) !important;
    }}

    [data-baseweb="tab"] {{
        border-radius: 9px !important;
        font-weight: 600 !important;
        color: var(--fs-muted) !important;
        padding: 0.48rem 1rem !important;
        transition: all 0.25s ease !important;
    }}

    [aria-selected="true"][data-baseweb="tab"] {{
        background: linear-gradient(135deg, var(--fs-accent), var(--fs-accent-2)) !important;
        color: #FFFFFF !important;
        box-shadow: 0 4px 14px var(--fs-glow) !important;
    }}

    [data-baseweb="tab-highlight"] {{
        display: none !important;
    }}

    /* Centered Auth Glass Container */
    [data-testid="stVerticalBlockBorderWrapper"] {{
        background: var(--fs-surface) !important;
        backdrop-filter: blur(22px) saturate(160%) !important;
        -webkit-backdrop-filter: blur(22px) saturate(160%) !important;
        border: 1px solid var(--fs-border) !important;
        border-radius: 22px !important;
        padding: 1.5rem 1.6rem !important;
        box-shadow: var(--fs-shadow) !important;
    }}

    /* Animations */
    @keyframes auroraShift {{
        0%   {{ transform: translate3d(0px, 0px, 0) scale(1); }}
        50%  {{ transform: translate3d(22px, -16px, 0) scale(1.06); }}
        100% {{ transform: translate3d(0px, 0px, 0) scale(1); }}
    }}

    @keyframes coinFloatA {{
        0%, 100% {{ transform: translateY(0px) rotate(-6deg); }}
        50%      {{ transform: translateY(-14px) rotate(6deg); }}
    }}

    @keyframes coinFloatB {{
        0%, 100% {{ transform: translateY(0px) rotate(8deg); }}
        50%      {{ transform: translateY(-18px) rotate(-5deg); }}
    }}

    @keyframes coinFloatC {{
        0%, 100% {{ transform: translateY(0px) rotate(-4deg); }}
        50%      {{ transform: translateY(-11px) rotate(8deg); }}
    }}

    @keyframes cardFloat3D {{
        0%, 100% {{ transform: rotateX(10deg) rotateY(-11deg) translateY(0px); }}
        50%      {{ transform: rotateX(7deg) rotateY(-7deg) translateY(-8px); }}
    }}

    /* 3D Showcase Hero Panel */
    .fintech-hero {{
        position: relative;
        overflow: hidden;
        border-radius: 24px;
        padding: 2.1rem 2rem;
        min-height: 620px;
        background: var(--fs-hero);
        backdrop-filter: blur(22px);
        -webkit-backdrop-filter: blur(22px);
        border: 1px solid var(--fs-border);
        box-shadow: var(--fs-shadow);
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        transition: background 0.35s ease, border-color 0.35s ease;
    }}

    .hero-orb-1 {{
        position: absolute;
        width: 300px;
        height: 300px;
        border-radius: 50%;
        top: -80px;
        right: -60px;
        background: radial-gradient(circle, var(--fs-glow), transparent 70%);
        filter: blur(18px);
        animation: auroraShift 9s ease-in-out infinite;
        pointer-events: none;
    }}

    .hero-orb-2 {{
        position: absolute;
        width: 260px;
        height: 260px;
        border-radius: 50%;
        bottom: -70px;
        left: -50px;
        background: radial-gradient(circle, rgba(38, 184, 165, 0.28), transparent 70%);
        filter: blur(20px);
        animation: auroraShift 12s ease-in-out infinite reverse;
        pointer-events: none;
    }}

    .brand-pill {{
        display: inline-flex;
        align-items: center;
        gap: 8px;
        padding: 6px 14px;
        border-radius: 999px;
        background: var(--fs-soft);
        border: 1px solid var(--fs-border);
        color: var(--fs-text);
        font-size: 0.78rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        width: fit-content;
    }}

    .brand-mark {{
        width:48px !important; height:48px !important; border-radius:13px !important; margin:0 auto 9px !important;
        background:linear-gradient(135deg,#315FD9,#6F87F7);
        display:flex;align-items:center;justify-content:center;color:white;
        box-shadow:0 10px 22px rgba(79,120,244,.24);
    }}

    .brand-name {{
        color:{text_main};
        font-size:1.45rem;
        font-weight:800;
        letter-spacing:-.03em;
        line-height:1;
    }}

    .brand-name span {{
        color:#4F78F4;
    }}

    .brand-tagline {{
        color:{text_muted};
        font-size:.72rem;
        font-weight:600;
        margin-top:.35rem;
    }}

    .auth-mode-wrap {{
        display:flex;
        border-bottom:1px solid {border_glass};
        margin:.75rem 0 1rem;
    }}

    .auth-mode-wrap button {{
        flex:1;
        border:0 !important;
        border-radius:0 !important;
        background:transparent !important;
        box-shadow:none !important;
        color:{text_muted} !important;
    }}

    [data-testid="stButton"] button[kind="primary"] {{
        background:linear-gradient(135deg,#4F78F4,#6670EA) !important;
        color:white !important;
        border:none !important;
    }}

    [data-testid="stTextInput"] input {{
        background:{bg_input} !important;
        color:{text_main} !important;
        border:1px solid {border_glass} !important;
        border-radius:10px !important;
        min-height:44px !important;
    }}

    [data-testid="stTextInput"] input::placeholder {{
        color:{text_muted} !important;
    }}

    [data-testid="stTextInput"] label, [data-testid="stCheckbox"] label {{
        color:{text_main} !important;
    }}

    [data-testid="stToggle"] label {{
        color:{text_muted} !important;
    }}

    [data-testid="stButton"] button {{
        border-radius:10px !important;
        min-height:44px !important;
        font-weight:700 !important;
    }}

    .auth-switch {{
        text-align:center;
        color:{text_muted};
        font-size:.78rem;
        margin-top:.65rem;
    }}

    .auth-hero {{
        position:relative;
        min-height:620px;
        height:100%;
        border-radius:24px;
        padding:2.4rem 1rem 1.2rem 1.8rem;
        overflow:hidden;
        background:{surface_right};
        border:1px solid {border};
        box-shadow:0 22px 48px rgba(58,72,120,.10);
    }}

    .hero-theme {{
        position:absolute;
        right:1.3rem;
        top:1.1rem;
        z-index:5;
    }}

    .hero-title {{
        color:{text_main} !important;
        font-size:clamp(2.6rem,4.2vw,3.8rem) !important;
        line-height:1.04 !important;
        max-width:560px;
        margin:.35rem 0 .7rem;
    }}

    .hero-title span {{
        color:#4F78F4 !important;
    }}

    .hero-subtitle {{
        color:{text_muted} !important;
        max-width:500px;
        font-size:1.05rem !important;
    }}

    .feature-row {{
        display:grid;
        grid-template-columns:repeat(3,1fr);
        gap:.7rem;
        max-width:560px;
        margin-top:1.55rem;
    }}

    .feature-item {{
        text-align:center;
        color:{text_main} !important;
        font-size:.84rem !important;
        font-weight:700;
    }}

    .feature-icon {{
        width:54px;
        height:54px;
        margin:0 auto .6rem;
        border-radius:16px;
        display:flex;
        align-items:center;
        justify-content:center;
        background:rgba(79,120,244,.1);
        border:1px solid {border};
        color:#3976F6;
        box-shadow:0 8px 18px rgba(79,120,244,.08);
    }}

    .finance-art {{
        position:absolute;
        width:460px;
        height:360px;
        right:-1.6rem;
        bottom:-.3rem;
        transform:scale(.92);
        transform-origin:right bottom;
    }}

    .dashboard-board {{
        position:absolute;
        width:265px;
        height:245px;
        right:30px;
        bottom:27px;
        border-radius:22px;
        background:rgba(255,255,255,.82);
        border:1px solid rgba(255,255,255,.9);
        box-shadow:0 22px 40px rgba(58,91,180,.2);
        transform:rotate(5deg);
        overflow:hidden;
    }}

    .board-grid {{
        position:absolute;
        inset:24px 18px 22px;
        background:linear-gradient(rgba(79,120,244,.09) 1px,transparent 1px),linear-gradient(90deg,rgba(79,120,244,.09) 1px,transparent 1px);
        background-size:27px 27px;
    }}

    .dashboard-board svg {{
        position:absolute;
        inset:0;
        width:100%;
        height:100%;
        padding:0;
    }}

    .wallet {{
        position:absolute;
        width:178px;
        height:130px;
        left:8px;
        bottom:16px;
        border-radius:24px;
        background:linear-gradient(145deg,#86A8FF,#4778F2);
        box-shadow:0 20px 34px rgba(79,120,244,.3);
        transform:rotate(5deg);
        z-index:3;
    }}

    .wallet::before {{
        content:"";
        position:absolute;
        width:150px;
        height:55px;
        right:-8px;
        top:-15px;
        border-radius:17px;
        background:linear-gradient(145deg,#B2C7FF,#688CF7);
        border:2px solid rgba(255,255,255,.72);
        box-shadow:0 8px 15px rgba(42,82,190,.16);
    }}

    .wallet::after {{
        content:"";
        position:absolute;
        width:25px;
        height:25px;
        right:16px;
        top:51px;
        border-radius:50%;
        background:#EDF2FF;
        box-shadow:0 0 0 5px rgba(79,120,244,.34);
    }}

    .coin {{
        position:absolute;
        width:49px;
        height:49px;
        border-radius:50%;
        background:linear-gradient(145deg,#D5DFFF,#7BA1FF);
        border:5px solid #E8EDFF;
        box-shadow:0 10px 18px rgba(79,120,244,.22);
        z-index:4;
    }}

    .coin-one {{
        left:2px;
        bottom:5px;
    }}

    .coin-two {{
        left:-24px;
        bottom:-7px;
        width:38px;
        height:38px;
    }}

    .hero-ambient {{
        position:absolute;
        width:330px;
        height:330px;
        right:-70px;
        top:95px;
        border-radius:50%;
        background:rgba(125,155,245,.13);
        filter:blur(1px);
        pointer-events:none;
    }}

    @media (max-width: 960px) {{
        .fintech-hero {{
            min-height: auto;
            padding: 1.5rem 1.25rem;
        }}
        .hero-features {{
            grid-template-columns: 1fr;
        }}
    }}

    @media (max-width: 900px) {{
        .block-container {{ max-width:760px !important; }}
        [data-testid="stHorizontalBlock"] {{ flex-wrap:wrap !important; }}
        [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{ flex:1 1 100% !important; width:100% !important; }}
        .auth-hero {{ min-height:430px; }}
        .finance-art {{ transform:scale(.74); right:-.5rem; }}
    }}

    @media (max-width: 700px) {{
        .block-container {{ padding:1rem .7rem 2rem !important; }}
        [data-testid="column"] {{ width:100% !important; flex:1 1 100% !important; }}
        .auth-hero {{ min-height:390px; padding:2.2rem 1.35rem 1.25rem; }}
        .finance-art {{ transform:scale(.58); right:-60px; bottom:-.7rem; }}
        .feature-row {{ gap:.35rem; }}
        .feature-item {{ font-size:.68rem; }}
    }}

    @media (max-width: 600px) {{
        .block-container {{ padding:.8rem .65rem 1.5rem !important; }}
        [data-testid="stVerticalBlockBorderWrapper"] {{ padding:1.15rem 1rem 1rem !important; border-radius:18px !important; }}
        .auth-hero {{ min-height:410px; padding:1.25rem .25rem; }}
        .hero-title {{ font-size:2.05rem !important; }}
        .feature-row {{ gap:.25rem; }}
        .finance-art {{ transform:scale(.60); right:-55px; bottom:-.3rem; }}
    }}
    </style>
    """
    )
    st.markdown(css, unsafe_allow_html=True)


def _render_alert(message: str, kind: str = "error") -> None:
    """Render a glassmorphic validation/error/success banner."""
    safe_msg = html.escape(message)
    icon = (
        _lucide("alert-circle", 17, "#26B8A5")
        if kind == "error"
        else _lucide("check-circle", 17, "#26B8A5")
    )
    css_cls = "glass-alert-error" if kind == "error" else "glass-alert-success"
    st.markdown(
        _strip_indent(
            f"""
            <div class="glass-alert {css_cls}" role="alert">
                {icon}
                <span>{safe_msg}</span>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def _inject_reference_auth_styles(dark_mode: bool) -> None:
    """Apply the responsive pastel split-screen FinSight auth design."""
    if dark_mode:
        page_bg = "linear-gradient(135deg, #0B1324 0%, #111C34 58%, #1A2440 100%)"
        surface = "rgba(20, 31, 52, 0.92)"
        surface_right = "linear-gradient(145deg, rgba(31, 44, 76, 0.96), rgba(18, 27, 48, 0.96))"
        text = "#F5F7FF"
        muted = "#B8C2DC"
        input_bg = "rgba(12, 21, 39, 0.92)"
        border = "rgba(173, 188, 236, 0.18)"
        curve = "rgba(118, 139, 220, 0.16)"
    else:
        page_bg = "linear-gradient(135deg, #F2F1FF 0%, #EDF4FF 48%, #E8EFFF 100%)"
        surface = "rgba(255, 255, 255, 0.78)"
        surface_right = "linear-gradient(145deg, rgba(238, 241, 255, 0.98), rgba(226, 236, 255, 0.95))"
        text = "#17245B"
        muted = "#6474A3"
        input_bg = "rgba(255, 255, 255, 0.92)"
        border = "rgba(79, 120, 244, 0.16)"
        curve = "rgba(121, 151, 245, 0.18)"

    st.markdown(
        f"""
        <style>
        [data-testid="stSidebar"], [data-testid="stHeader"] {{ display:none !important; }}
        [data-testid="stAppViewContainer"] {{
            background: {page_bg} !important;
            font-family: 'Inter', 'Segoe UI', sans-serif !important;
        }}
        [data-testid="stAppViewContainer"]::before {{
            content:""; position:fixed; width:42vw; height:42vw; right:-12vw; bottom:-18vw;
            border-radius:50%; background:{curve}; filter:blur(4px); pointer-events:none;
        }}
        [data-testid="stAppViewContainer"]::after {{
            content:""; position:fixed; width:28vw; height:28vw; left:-12vw; top:-14vw;
            border-radius:50%; background:{curve}; pointer-events:none;
        }}
        .block-container {{ max-width:1180px !important; padding:1.6rem 1.25rem 1.4rem !important; }}
        .auth-left-card {{
            background:{surface} !important; border:1px solid {border} !important;
            border-radius:22px !important; padding:1.6rem 1.8rem 1.45rem !important;
            box-shadow:0 22px 48px rgba(58,72,120,.13) !important;
            backdrop-filter:blur(18px); height:100%;
        }}
        .brand-lockup {{ text-align:center; margin:0 0 .75rem !important; }}
        .brand-mark {{
            width:48px !important; height:48px !important; border-radius:13px !important; margin:0 auto 9px !important;
            background:linear-gradient(135deg,#315FD9,#6F87F7);
            display:flex;align-items:center;justify-content:center;color:white;
            box-shadow:0 10px 22px rgba(79,120,244,.24);
        }}
        .brand-name {{
            color:{text};
            font-size:1.45rem;
            font-weight:800;
            letter-spacing:-.03em;
            line-height:1;
        }}
        .brand-name span {{
            color:#4F78F4;
        }}
        .brand-tagline {{
            color:{muted};
            font-size:.72rem;
            font-weight:600;
            margin-top:.35rem;
        }}
        .auth-mode-wrap {{
            display:flex;
            border-bottom:1px solid {border};
            margin:.75rem 0 1rem;
        }}
        .auth-mode-wrap button {{
            flex:1;
            border:0 !important;
            border-radius:0 !important;
            background:transparent !important;
            box-shadow:none !important;
            color:{muted} !important;
        }}
        [data-testid="stButton"] button[kind="primary"] {{
            background:linear-gradient(135deg,#4F78F4,#6670EA) !important;
            color:white !important;
            border:none !important;
        }}
        [data-testid="stTextInput"] input {{
            background:{input_bg} !important; color:{text} !important; border:1px solid {border} !important;
            border-radius:10px !important; min-height:44px !important;
        }}
        [data-testid="stTextInput"] input::placeholder {{ color:{muted} !important; }}
        [data-testid="stTextInput"] label, [data-testid="stCheckbox"] label {{ color:{text} !important; }}
        [data-testid="stToggle"] label {{ color:{muted} !important; }}
        [data-testid="stButton"] button {{
            border-radius:10px !important; min-height:44px !important; font-weight:700 !important;
        }}
        .auth-switch {{ text-align:center; color:{muted}; font-size:.78rem; margin-top:.65rem; }}
        .auth-hero {{
            position:relative; min-height:620px; height:100%; padding:2.4rem 1rem 1.2rem 1.8rem;
            background:{surface_right}; border:1px solid {border};
            box-shadow:0 22px 48px rgba(58,72,120,.10);
        }}
        .hero-theme {{ position:absolute; right:1.3rem; top:1.1rem; z-index:5; }}
        .hero-title {{ color:{text} !important; font-size:clamp(2.6rem,4.2vw,3.8rem) !important; line-height:1.04 !important; max-width:560px; margin:.35rem 0 .7rem; }}
        .hero-title span {{ color:#4F78F4 !important; }}
        .hero-subtitle {{ color:{muted} !important; max-width:500px; font-size:1.05rem !important; }}
        .feature-row {{ display:grid; grid-template-columns:repeat(3,1fr); gap:.7rem; max-width:560px; margin-top:1.55rem; }}
        .feature-item {{ text-align:center; color:{text} !important; font-size:.84rem !important; font-weight:700; }}
        .feature-icon {{ width:54px; height:54px; margin:0 auto .6rem;border-radius:16px;display:flex;align-items:center;justify-content:center;background:rgba(79,120,244,.1);border:1px solid {border};color:#3976F6;box-shadow:0 8px 18px rgba(79,120,244,.08); }}
        .finance-art {{ position:absolute; width:460px; height:360px; right:-1.6rem; bottom:-.3rem; transform:scale(.92); transform-origin:right bottom; }}
        .dashboard-board {{ position:absolute; width:265px; height:245px; right:30px; bottom:27px; border-radius:22px; background:rgba(255,255,255,.82); border:1px solid rgba(255,255,255,.9); box-shadow:0 22px 40px rgba(58,91,180,.2); transform:rotate(5deg); overflow:hidden; }}
        .board-grid {{ position:absolute; inset:24px 18px 22px; background:linear-gradient(rgba(79,120,244,.09) 1px,transparent 1px),linear-gradient(90deg,rgba(79,120,244,.09) 1px,transparent 1px);background-size:27px 27px; }}
        .dashboard-board svg {{ position:absolute; inset:0; width:100%; height:100%; }}
        .wallet {{ position:absolute; width:178px; height:130px; left:8px; bottom:16px; border-radius:24px; background:linear-gradient(145deg,#86A8FF,#4778F2);box-shadow:0 20px 34px rgba(79,120,244,.3);transform:rotate(5deg);z-index:3; }}
        .wallet::before {{ content:""; position:absolute;width:150px;height:55px;right:-8px;top:-15px;border-radius:17px;background:linear-gradient(145deg,#B2C7FF,#688CF7);border:2px solid rgba(255,255,255,.72);box-shadow:0 8px 15px rgba(42,82,190,.16); }}
        .wallet::after {{ content:""; position:absolute;width:25px;height:25px;right:16px;top:51px;border-radius:50%;background:#EDF2FF;box-shadow:0 0 0 5px rgba(79,120,244,.34); }}
        .coin {{ position:absolute;width:49px;height:49px;border-radius:50%;background:linear-gradient(145deg,#D5DFFF,#7BA1FF);border:5px solid #E8EDFF;box-shadow:0 10px 18px rgba(79,120,244,.22);z-index:4; }}
        .coin-one {{ left:2px;bottom:5px; }} .coin-two {{ left:-24px;bottom:-7px;width:38px;height:38px; }}

        .hero-ambient {{ position:absolute; width:330px;height:330px;right:-70px;top:95px;border-radius:50%;background:rgba(125,155,245,.13);filter:blur(1px);pointer-events:none; }}

        @media (max-width:900px) {{
            .block-container {{ max-width:760px !important; padding-top:1rem !important; }}
            [data-testid="stHorizontalBlock"] {{ flex-wrap:wrap !important; }}
            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{ flex:1 1 100% !important; width:100% !important; }}
            .auth-hero {{ min-height:430px; padding:1.5rem 1rem; }}
            .finance-art {{ transform:scale(.74); right:-.5rem; }}
        }}
        @media (max-width:700px) {{
            .block-container {{ padding:1rem .7rem 2rem !important; }}
            [data-testid="column"] {{ width:100% !important; flex:1 1 100% !important; }}
            .auth-hero {{ min-height:390px; padding:2.2rem 1.35rem 1.25rem; }}
            .finance-art {{ transform:scale(.58); right:-60px; bottom:-.7rem; }}
            .feature-row {{ gap:.35rem; }}
            .feature-item {{ font-size:.68rem; }}
        }}
        @media (max-width:600px) {{
            .block-container {{ padding:.8rem .65rem 1.5rem !important; }}
            [data-testid="stVerticalBlockBorderWrapper"] {{ padding:1.15rem 1rem 1rem !important; border-radius:18px !important; }}
            .auth-hero {{ min-height:410px; padding:1.25rem .25rem; }}
            .hero-title {{ font-size:2.05rem !important; }}
            .feature-row {{ gap:.25rem; }}
            .finance-art {{ transform:scale(.60); right:-55px; bottom:-.3rem; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _inject_premium_auth_styles(dark_mode: bool) -> None:
    """Apply the premium split-screen authentication presentation."""
    if dark_mode:
        page_bg = "linear-gradient(135deg, #0B1428 0%, #101C34 55%, #182442 100%)"
        card_bg = "rgba(22, 34, 58, 0.94)"
        hero_bg = "transparent"
        text = "#F6F8FF"
        muted = "#ADB8D3"
        input_bg = "rgba(10, 18, 34, 0.82)"
        border = "rgba(178, 191, 230, 0.16)"
    else:
        page_bg = "linear-gradient(135deg, #F4F1FF 0%, #EDF4FF 52%, #F9FCFF 100%)"
        card_bg = "rgba(255, 255, 255, 0.82)"
        hero_bg = "transparent"
        text = "#1A2858"
        muted = "#697AA7"
        input_bg = "rgba(248, 250, 255, 0.92)"
        border = "rgba(79, 120, 244, 0.14)"

    st.markdown(
        f"""
        <style>
        [data-testid="stSidebar"], [data-testid="collapsedControl"] {{ display:none !important; }}
        [data-testid="stHeader"] {{ background:transparent !important; }}
        [data-testid="stAppViewContainer"] {{
            background:{page_bg} !important;
            font-family:'Inter','Segoe UI',sans-serif !important;
        }}
        [data-testid="stAppViewContainer"]::before {{
            content:""; position:fixed; width:34vw; height:34vw; right:-11vw; bottom:-16vw;
            border-radius:50%; background:rgba(155,178,238,.20); filter:blur(8px); pointer-events:none;
        }}
        [data-testid="stAppViewContainer"]::after {{
            content:""; position:fixed; width:26vw; height:26vw; left:-11vw; top:-14vw;
            border-radius:50%; background:rgba(176,170,238,.16); filter:blur(5px); pointer-events:none;
        }}
        .block-container {{ max-width:1180px !important; padding:1.6rem 1.25rem 1.4rem !important; }}
        [data-testid="stHorizontalBlock"] {{ align-items:center; }}
        [data-testid="stVerticalBlockBorderWrapper"] {{
            background:{card_bg} !important;
            border:1px solid {border} !important;
            border-radius:24px !important;
            padding:1.45rem 1.7rem 1.25rem !important;
            box-shadow:0 24px 55px rgba(70,86,145,.16) !important;
            backdrop-filter:blur(20px) !important;
            height:auto !important;
        }}
        .brand-lockup {{ text-align:center; margin:0 0 .75rem !important; }}
        .brand-mark {{ width:42px !important; height:42px !important; border-radius:12px !important; margin:0 auto 7px !important; }}
        .brand-name {{ color:{text} !important; font-size:1.48rem !important; }}
        .brand-tagline {{ color:{muted} !important; font-size:.72rem !important; }}
        [data-baseweb="tab-list"] {{
            border-bottom:1px solid {border} !important;
            background:transparent !important;
            gap:0 !important;
            margin:.15rem 0 .85rem !important;
        }}
        [data-baseweb="tab"] {{
            flex:1; color:{muted} !important; font-weight:700 !important;
            border-radius:0 !important; padding:.55rem 0 .68rem !important;
        }}
        [aria-selected="true"][data-baseweb="tab"] {{
            color:#4F78F4 !important; background:transparent !important;
            border-bottom:2px solid #4F78F4 !important; box-shadow:none !important;
        }}
        [data-baseweb="tab-highlight"] {{ display:none !important; }}
        [data-testid="stTextInput"] {{ margin-bottom:.28rem; }}
        [data-testid="stTextInput"] input {{
            background:{input_bg} !important; color:{text} !important;
            border:1px solid {border} !important; border-radius:11px !important;
            min-height:46px !important; padding:.72rem .82rem .72rem 2.55rem !important;
            box-shadow:0 4px 12px rgba(62,78,130,.04) !important;
        }}
        [data-testid="stTextInput"] input::placeholder {{ color:{muted} !important; opacity:.78; }}
        [data-testid="stTextInput"] label {{ color:{text} !important; font-size:.82rem !important; font-weight:700 !important; }}
        [data-testid="stButton"] button {{ border-radius:11px !important; min-height:46px !important; font-weight:750 !important; }}
        [data-testid="stButton"] button[kind="primary"] {{
            background:linear-gradient(135deg,#4F78F4,#6670EA) !important;
            color:#FFFFFF !important; border:none !important;
            box-shadow:0 12px 24px rgba(79,120,244,.20) !important;
        }}
        [data-testid="stButton"] button[kind="secondary"] {{
            background:rgba(255,255,255,.35) !important; color:#4F78F4 !important;
            border:1.5px solid rgba(79,120,244,.42) !important;
        }}
        .auth-divider {{ display:flex; align-items:center; gap:.7rem; color:{muted}; font-size:.78rem; margin:.45rem 0 .25rem; }}
        .auth-divider::before,.auth-divider::after {{ content:""; height:1px; background:{border}; flex:1; }}
        .auth-switch {{ text-align:center; color:{muted}; font-size:.78rem; margin:.5rem 0 .15rem; }}
        .theme-toggle {{ display:flex; justify-content:center; align-items:center; height:34px; border-radius:999px; background:{card_bg}; border:1px solid {border}; color:{text}; font-size:.72rem; font-weight:700; box-shadow:0 8px 18px rgba(70,86,145,.08); }}
        .auth-hero {{
            position:relative; min-height:530px; height:100%; padding:2.35rem 1.25rem 1.15rem 1.7rem;
            background:{hero_bg} !important; border:none !important; box-shadow:none !important;
            overflow:hidden;
        }}
        .hero-title {{ color:{text} !important; font-size:clamp(2.35rem,4vw,3.15rem) !important; line-height:1.04 !important; max-width:470px; margin:.35rem 0 .7rem; }}
        .hero-title span {{ color:#4F78F4 !important; }}
        .hero-subtitle {{ color:{muted} !important; max-width:470px; font-size:.95rem !important; }}
        .feature-row {{ max-width:560px; margin-top:1.25rem; }}
        .feature-item {{ color:{text} !important; font-size:.76rem !important; }}
        .finance-art {{ width:390px; height:255px; right:-.2rem; bottom:-.25rem; transform:scale(.78); transform-origin:right bottom; }}
        .dashboard-board {{ width:205px; height:160px; right:38px; bottom:24px; }}
        .wallet {{ width:132px; height:96px; left:18px; bottom:12px; }}
        /* Premium hero illustration layers */
        .finance-art {{ position:absolute; width:460px; height:360px; right:-1.6rem; bottom:-.3rem; transform:scale(.92); transform-origin:right bottom; }}
        .dashboard-board {{ position:absolute; width:265px; height:245px; right:30px; bottom:27px; border-radius:22px; background:rgba(255,255,255,.82); border:1px solid rgba(255,255,255,.9); box-shadow:0 22px 40px rgba(58,91,180,.2); transform:rotate(5deg); overflow:hidden; }}
        .board-grid {{ position:absolute; inset:24px 18px 22px; background:linear-gradient(rgba(79,120,244,.09) 1px,transparent 1px),linear-gradient(90deg,rgba(79,120,244,.09) 1px,transparent 1px);background-size:27px 27px; }}
        .dashboard-board svg {{ position:absolute; inset:0; width:100%; height:100%; }}
        .wallet {{ position:absolute; width:178px; height:130px; left:8px; bottom:16px; border-radius:24px; background:linear-gradient(145deg,#86A8FF,#4778F2);box-shadow:0 20px 34px rgba(79,120,244,.3);transform:rotate(5deg);z-index:3; }}
        .wallet::before {{ content:""; position:absolute;width:150px;height:55px;right:-8px;top:-15px;border-radius:17px;background:linear-gradient(145deg,#B2C7FF,#688CF7);border:2px solid rgba(255,255,255,.72);box-shadow:0 8px 15px rgba(42,82,190,.16); }}
        .wallet::after {{ content:""; position:absolute;width:25px;height:25px;right:16px;top:51px;border-radius:50%;background:#EDF2FF;box-shadow:0 0 0 5px rgba(79,120,244,.34); }}
        .coin {{ position:absolute;width:49px;height:49px;border-radius:50%;background:linear-gradient(145deg,#D5DFFF,#7BA1FF);border:5px solid #E8EDFF;box-shadow:0 10px 18px rgba(79,120,244,.22);z-index:4; }}
        .coin-one {{ left:2px;bottom:5px; }} .coin-two {{ left:-24px;bottom:-7px;width:38px;height:38px; }}

        .hero-ambient {{ position:absolute; width:330px;height:330px;right:-70px;top:95px;border-radius:50%;background:rgba(125,155,245,.13);filter:blur(1px);pointer-events:none; }}

        @media (max-width:900px) {{
            .block-container {{ max-width:760px !important; padding-top:1rem !important; }}
            [data-testid="stHorizontalBlock"] {{ flex-wrap:wrap !important; }}
            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{ flex:1 1 100% !important; width:100% !important; }}
            .auth-hero {{ min-height:430px; padding:1.5rem 1rem; }}
            .finance-art {{ transform:scale(.74); right:-.5rem; }}
        }}
        @media (max-width:600px) {{
            .block-container {{ padding:.8rem .65rem 1.5rem !important; }}
            [data-testid="stVerticalBlockBorderWrapper"] {{ padding:1.15rem 1rem 1rem !important; border-radius:18px !important; }}
            .auth-hero {{ min-height:410px; padding:1.25rem .25rem; }}
            .hero-title {{ font-size:2.05rem !important; }}
            .feature-row {{ gap:.25rem; }}
            .finance-art {{ transform:scale(.60); right:-55px; bottom:-.3rem; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_fintech_auth_portal() -> bool:
    """Render the premium split-screen FinSight login and registration portal."""
    init_auth_session()
    _init_auth_ui_state()

    if st.session_state.get("authenticated") and st.session_state.get("current_user"):
        return True

    dark_mode = st.session_state.get("auth_dark_mode", False)
    _inject_premium_auth_styles(dark_mode)

    top_right = st.columns([1, 0.22])
    with top_right[1]:
        st.markdown('<div class="theme-toggle">🌙  Dark &nbsp;&nbsp; ☀️  Light</div>', unsafe_allow_html=True)
        st.toggle(
            "Dark mode",
            value=dark_mode,
            key="auth_dark_mode",
            label_visibility="collapsed",
        )

    left_col, right_col = st.columns([0.92, 1.08], gap="large")

    with left_col:
        with st.container(border=True):
            st.markdown('<span class="auth-card-marker"></span>', unsafe_allow_html=True)
            st.markdown(
                _strip_indent(
                    """
                    <div class="brand-lockup">
                        <div class="brand-mark">
                            <svg width="25" height="25" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                                <path d="M3 17l5-5 4 3 7-8"/><path d="M14 7h5v5"/><rect x="4" y="18" width="3" height="3" rx="1"/><rect x="9" y="15" width="3" height="6" rx="1"/><rect x="14" y="12" width="3" height="9" rx="1"/><rect x="19" y="9" width="3" height="12" rx="1"/>
                            </svg>
                        </div>
                        <div class="brand-name">FinSight <span>AI</span></div>
                        <div class="brand-tagline">Track • Analyze • Plan • Grow</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

            selected_mode = st.radio(
                "Account mode",
                ["Login", "Sign Up"],
                index=0 if st.session_state.auth_mode == "login" else 1,
                horizontal=True,
                label_visibility="collapsed",
                key="auth_mode_radio",
            )
            st.session_state.auth_mode = "login" if selected_mode == "Login" else "signup"

            if selected_mode == "Login":
                st.markdown('<div class="auth-field-label"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m3 7 9 6 9-6"/></svg>Email Address</div>', unsafe_allow_html=True)
                login_email = st.text_input("Email Address", placeholder="you@example.com", key="login_email", label_visibility="collapsed")

                st.markdown('<div class="auth-field-label"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="10" width="16" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>Password</div>', unsafe_allow_html=True)
                login_password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Enter your password",
                    key="login_password",
                    label_visibility="collapsed",
                )

                if st.button("Login", key="login_submit_btn", type="primary", width="stretch"):
                    try:
                        user = login_user(login_email, login_password)
                        st.session_state["authenticated"] = True
                        st.session_state["current_user"] = user
                        _render_alert(f"Welcome back, {user['name']}!", kind="success")
                        st.rerun()
                    except (AuthError, DatabaseConnectionError) as exc:
                        _render_alert(str(exc), kind="error")

                st.markdown('<div class="auth-divider">or</div>', unsafe_allow_html=True)
                if st.button("Create an Account", key="switch_to_signup", type="secondary", width="stretch"):
                    st.session_state.auth_mode = "signup"
                    st.session_state.auth_mode_radio = "Sign Up"
                    st.rerun()

            else:
                st.markdown('<div class="auth-field-label"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="8" r="4"/><path d="M5 21a7 7 0 0 1 14 0"/></svg>Full Name</div>', unsafe_allow_html=True)
                reg_name = st.text_input("Full Name", placeholder="Aarav Sharma", key="reg_name", label_visibility="collapsed")
                st.markdown('<div class="auth-field-label"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m3 7 9 6 9-6"/></svg>Email Address</div>', unsafe_allow_html=True)
                reg_email = st.text_input("Email Address", placeholder="aarav@example.com", key="reg_email", label_visibility="collapsed")
                st.markdown('<div class="auth-field-label"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="10" width="16" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>Password</div>', unsafe_allow_html=True)
                reg_password = st.text_input(
                    "Password",
                    type="password",
                    placeholder=f"Minimum {MIN_PASSWORD_LENGTH} characters",
                    key="reg_password",
                    label_visibility="collapsed",
                )
                st.markdown('<div class="auth-field-label"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="10" width="16" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>Confirm Password</div>', unsafe_allow_html=True)
                reg_confirm = st.text_input(
                    "Confirm Password",
                    type="password",
                    placeholder="Re-enter your password",
                    key="reg_confirm",
                    label_visibility="collapsed",
                )

                pct, strength_lbl, strength_col = _compute_password_strength(reg_password)
                st.markdown(
                    f'<div class="strength-wrap"><div class="strength-track"><div class="strength-fill" style="width:{pct}%;background:{strength_col};"></div></div><div class="strength-label">{html.escape(strength_lbl)}</div></div>',
                    unsafe_allow_html=True,
                )

                if st.button("Create Account", key="reg_submit_btn", type="primary", width="stretch"):
                    if reg_password != reg_confirm:
                        _render_alert("Passwords do not match.", kind="error")
                    else:
                        try:
                            user = register_user(reg_name, reg_email, reg_password)
                            st.session_state["authenticated"] = True
                            st.session_state["current_user"] = user
                            _render_alert(f"Account created for {user['name']}!", kind="success")
                            st.rerun()
                        except (AuthError, DatabaseConnectionError) as exc:
                            _render_alert(str(exc), kind="error")

                st.markdown('<div class="auth-divider">or</div>', unsafe_allow_html=True)
                if st.button("Login", key="switch_to_login", type="secondary", width="stretch"):
                    st.session_state.auth_mode = "login"
                    st.session_state.auth_mode_radio = "Login"
                    st.rerun()

    with right_col:
        st.markdown(
            _strip_indent(
                """
                <div class="auth-hero">
                    <h1 class="hero-title">Take Control<br>of Your <span>Money.</span></h1>
                    <p class="hero-subtitle">Understand your spending. Make smarter financial decisions.</p>
                    <div class="feature-row">
                        <div class="feature-item">
                            <div class="feature-icon"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="6" width="18" height="13" rx="3"/><path d="M16 13h5V9h-5a2 2 0 0 0 0 4z"/><path d="M7 6V4h10v2"/></svg></div>
                            <span>Track Expenses</span>
                        </div>
                        <div class="feature-item">
                            <div class="feature-icon"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 20V10M10 20V4M16 20v-7M22 20V7"/><path d="M2 20h20"/></svg></div>
                            <span>Analyze Spending</span>
                        </div>
                        <div class="feature-item">
                            <div class="feature-icon"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 18h6M10 22h4"/><path d="M8.2 14.5A7 7 0 1 1 15.8 14.5c-.9.7-1.8 1.6-1.8 3.5h-4c0-1.9-.9-2.8-1.8-3.5z"/></svg></div>
                            <span>Get Smart Insights</span>
                        </div>
                    </div>
                    <div class="finance-art" aria-hidden="true">
                        <div class="dashboard-board">
                            <div class="board-grid"></div>
                            <svg width="205" height="160" viewBox="0 0 205 160" fill="none">
                                <path d="M25 118C48 102 54 112 72 92C91 70 106 96 125 74C145 51 160 67 181 43" stroke="#4F78F4" stroke-width="5" stroke-linecap="round"/>
                                <circle cx="72" cy="92" r="5" fill="#4F78F4"/><circle cx="125" cy="74" r="5" fill="#4F78F4"/><circle cx="181" cy="43" r="5" fill="#4F78F4"/>
                                <rect x="26" y="132" width="12" height="20" rx="4" fill="#A9BAF8"/><rect x="48" y="119" width="12" height="33" rx="4" fill="#8EAAF6"/><rect x="70" y="126" width="12" height="26" rx="4" fill="#7397F4"/><rect x="92" y="108" width="12" height="44" rx="4" fill="#91A9F7"/><rect x="114" y="116" width="12" height="36" rx="4" fill="#6F93F2"/><rect x="136" y="94" width="12" height="58" rx="4" fill="#8CA7F5"/><rect x="158" y="102" width="12" height="50" rx="4" fill="#668AF1"/>
                            </svg>
                        </div>
                        <div class="wallet"></div>
                        <div class="coin coin-one"></div>
                        <div class="coin coin-two"></div>
                    </div>
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

    return False

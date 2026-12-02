"""Shared look for CareerPilot: clean, modern jobboard aesthetic.

Warm off-white canvas, charcoal ink, an orange accent, geometric sans
typography, pill buttons and flat cards with soft radii — a calm, trusted,
jobboard feel. Import on every page:

    from theme import apply_theme, fly_plane
    apply_theme()
"""
import uuid
import streamlit as st

# ---- palette -------------------------------------------------------------
PAPER = "#F7F6F4"   # app background (warm off-white)
CARD = "#FFFFFF"    # inner surfaces
INK = "#1C1A22"     # primary text (charcoal)
MUTED = "#5F5B6B"   # secondary text
ACCENT = "#FF5E00"  # action / highlight (jobboard orange)
BORDER = "#E7E4DE"  # hairlines
DARK = "#1C1C1C"    # primary buttons (dark pill, like the reference site)

# Backwards-compatible aliases — older pages imported these color names.
SKY_TOP = PAPER
SKY_BOTTOM = PAPER
NAVY = INK
SLATE = MUTED
GOLD = ACCENT

PLANE_SVG = """<svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M6 34 L58 10 L44 54 L32 40 L24 50 L22 38 Z" fill="{fill}"/>
  <path d="M22 38 L58 10 L32 40 Z" fill="{shade}"/>
</svg>
"""


def logo_svg(size=44, fill=INK, shade="#000000"):
    svg = PLANE_SVG.format(fill=fill, shade=shade)
    return f'<span style="display:inline-block;width:{size}px;height:{size}px;">{svg}</span>'


_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stApp, .stMarkdown, .stMarkdown p {{
  font-family: 'Figtree', 'DM Sans', system-ui, sans-serif !important;
  color: {INK};
}}

/* canvas */
.stApp {{
  background: {PAPER};
  background-attachment: fixed;
}}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 1.75rem; max-width: 1080px; }}

/* quieter Streamlit chrome */
#MainMenu, footer, [data-testid="stToolbar"], .stDeployButton {{ visibility: hidden; height: 0; }}

/* typography */
h1, h2, h3, h4, .cp-display {{
  font-family: 'Figtree', sans-serif !important;
  color: {INK}; letter-spacing: -0.02em; font-weight: 700;
}}
h1 {{ font-size: 1.9rem; }}
h2 {{ font-size: 1.35rem; }}

/* buttons: dark pill primary, ghost secondary */
.stButton > button, .stPageLink a {{
  border-radius: 999px; font-weight: 600; transition: transform .12s ease, box-shadow .12s ease;
}}
.stButton > button[kind="primary"] {{
  background: {DARK}; color: #fff; border: none; padding: 0.55rem 1.5rem;
  box-shadow: 0 6px 18px rgba(28,28,28,.18);
}}
.stButton > button[kind="primary"]:hover {{ background: #000; transform: translateY(-1px); }}
.stButton > button[kind="secondary"] {{
  background: {CARD}; color: {INK}; border: 1px solid {BORDER};
}}
.stButton > button[kind="secondary"]:hover {{ border-color: {INK}; transform: translateY(-1px); }}
.stButton > button:focus-visible {{ outline: 3px solid {ACCENT}; outline-offset: 2px; }}

/* forms: soft white fields */
.stTextInput input, .stTextArea textarea, [data-testid="stSelectbox"] > div > div,
[data-testid="stMultiselect"] > div > div, [data-testid="stFileUploader"] section {{
  background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px;
}}
.stTextInput input:focus, .stTextArea textarea:focus {{
  border-color: {ACCENT}; box-shadow: 0 0 0 3px rgba(255,94,0,.15);
}}

/* tabs */
[data-testid="stTabs"] [data-baseweb="tab-list"] {{ gap: 0.5rem; border-bottom: 1px solid {BORDER}; }}
[data-testid="stTabs"] [data-baseweb="tab"] {{
  border-radius: 999px 999px 0 0; padding: 0.4rem 1rem; color: {MUTED};
}}
[data-testid="stTabs"] [data-baseweb="tab"][aria-selected="true"] {{ color: {INK}; font-weight: 600; }}

/* metrics & anything alert-ish: flat cards */
[data-testid="stMetric"] {{
  background: {CARD}; border: 1px solid {BORDER}; border-radius: 16px; padding: 0.9rem 1.25rem;
}}
[data-testid="stMetricLabel"], [data-testid="stMetricValue"] {{ color: {INK}; }}
[data-testid="stMetricDelta"] {{ color: {ACCENT}; }}

[data-testid="stAlert"] {{ border-radius: 12px; border: 1px solid {BORDER}; background: {CARD}; }}
[data-testid="stExpander"] {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 14px; }}
[data-testid="stExpander"] summary {{ font-weight: 600; }}

[data-testid="stProgress"] > div > div > div {{ background: {ACCENT}; }}
hr {{ border-color: {BORDER}; }}

/* sidebar: white panel */
[data-testid="stSidebar"] {{ background: {CARD}; border-right: 1px solid {BORDER}; }}
[data-testid="stSidebar"] .stMarkdown p, [data-testid="stSidebar"] a {{ color: {INK}; }}
[data-testid="stSidebar"] a:hover {{ color: {ACCENT}; }}

/* skill chips + score badge (see Matches page) */
.cp-chip {{
  display: inline-block; padding: 3px 11px; margin: 2px 4px 2px 0;
  border-radius: 999px; font-size: .82rem; font-weight: 600; letter-spacing: .01em;
}}
.cp-chip.match {{ background: #E6F4EA; color: #1C6B3F; }}
.cp-chip.miss {{ background: #FDEBE2; color: #A63A1F; }}
.cp-score {{ font-size: 2.6rem; font-weight: 800; color: {INK}; line-height: 1; }}
.cp-score small {{ font-size: 1.1rem; font-weight: 600; color: {MUTED}; }}
.cp-score-label {{ color: {MUTED}; font-size: .9rem; margin-top: .25rem; }}

/* plane flyby (kept as a playful touch) */
.cp-fly {{ position: fixed; top: 22%; left: -140px; width: 110px; z-index: 9999; pointer-events: none;
  animation: cp-flyby 3.6s cubic-bezier(.45,.05,.35,1) forwards; filter: drop-shadow(0 8px 10px rgba(28,28,28,.20)); }}
.cp-fly::before {{ content: ""; position: absolute; right: 92%; top: 50%; width: 320px; height: 3px;
  background: linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,.95)); border-radius: 3px; }}
@keyframes cp-flyby {{
  0%   {{ transform: translate(0, 60px) rotate(-8deg); }}
  100% {{ transform: translate(calc(100vw + 300px), -90px) rotate(-14deg); }}
}}

@media (prefers-reduced-motion: reduce) {{
  .cp-fly {{ animation-duration: .01s; }}
}}
</style>
"""


def apply_theme():
    """Call once at the top of every page."""
    st.markdown(_CSS, unsafe_allow_html=True)


def fly_plane():
    """Call right after a resume is successfully submitted. Plays once."""
    svg = PLANE_SVG.format(fill=INK, shade="#000000")
    # unique id forces Streamlit to mount a fresh element, so the animation replays
    st.markdown(f'<div class="cp-fly" id="fly-{uuid.uuid4().hex}">{svg}</div>', unsafe_allow_html=True)

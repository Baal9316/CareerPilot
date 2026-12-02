"""Shared look for CareerPilot: sky background, drifting clouds, plane logo,
and a plane flyby animation. Import on every page:

    from theme import apply_theme, fly_plane
    apply_theme()
"""
import uuid
import streamlit as st

# ---- palette -------------------------------------------------------------
SKY_TOP = "#9CC4EA"
SKY_BOTTOM = "#EAF4FC"
NAVY = "#14284B"
SLATE = "#4A5D7E"
GOLD = "#E8B04B"

PLANE_SVG = """
<svg viewBox="0 0 64 64" width="{size}" height="{size}" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M6 34 L58 10 L44 54 L32 40 L24 50 L22 38 Z" fill="{fill}"/>
  <path d="M22 38 L58 10 L32 40 Z" fill="{shade}"/>
</svg>
"""


def logo_svg(size=44, fill=NAVY, shade="#0B1930"):
    svg = PLANE_SVG.format(size=size, fill=fill, shade=shade)
    return f'<span style="display:inline-block;width:{size}px;height:{size}px;">{svg}</span>'


_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600&family=DM+Sans:wght@400;500;600&display=swap');

html, body, [class*="css"], .stApp {{ font-family: 'DM Sans', sans-serif; color: {NAVY}; }}
h1, h2, h3, .cp-display {{ font-family: 'Fraunces', serif !important; color: {NAVY}; letter-spacing: -0.01em; }}

/* sky */
.stApp {{
  background: linear-gradient(180deg, {SKY_TOP} 0%, #C9E0F4 45%, {SKY_BOTTOM} 100%);
  background-attachment: fixed;
}}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 2.5rem; max-width: 980px; position: relative; z-index: 2; }}

/* clouds: soft blurred blobs drifting at different speeds */
.cp-clouds {{ position: fixed; inset: 0; overflow: hidden; pointer-events: none; z-index: 0; }}
.cp-cloud {{
  position: absolute; background: #fff; border-radius: 999px; filter: blur(2px); opacity: .9;
  animation: cp-drift linear infinite;
}}
.cp-cloud::before, .cp-cloud::after {{ content: ""; position: absolute; background: #fff; border-radius: 50%; }}
.cp-cloud::before {{ width: 55%; height: 160%; left: 14%; top: -85%; }}
.cp-cloud::after  {{ width: 40%; height: 130%; right: 12%; top: -55%; }}
.cp-c1 {{ width: 260px; height: 56px; top: 12%; left: -300px; animation-duration: 120s; }}
.cp-c2 {{ width: 340px; height: 72px; top: 34%; left: -400px; animation-duration: 170s; animation-delay: -60s; opacity: .75; }}
.cp-c3 {{ width: 200px; height: 44px; top: 62%; left: -250px; animation-duration: 140s; animation-delay: -95s; opacity: .8; }}
.cp-c4 {{ width: 300px; height: 64px; top: 82%; left: -350px; animation-duration: 200s; animation-delay: -30s; opacity: .65; }}
@keyframes cp-drift {{ from {{ transform: translateX(0); }} to {{ transform: translateX(calc(100vw + 700px)); }} }}

/* buttons */
.stButton > button, .stPageLink a {{
  border-radius: 14px; font-weight: 600; transition: transform .15s ease, box-shadow .15s ease;
}}
.stButton > button[kind="primary"] {{
  background: {NAVY}; color: #fff; border: none; box-shadow: 0 10px 28px rgba(20,40,75,.28);
}}
.stButton > button[kind="primary"]:hover {{ background: #1d3a6b; transform: translateY(-2px); }}
.stButton > button[kind="secondary"] {{
  background: rgba(255,255,255,.88); color: {NAVY}; border: 2px solid {NAVY};
  box-shadow: 0 10px 28px rgba(20,40,75,.14);
}}
.stButton > button[kind="secondary"]:hover {{ background: #fff; transform: translateY(-2px); }}
.stButton > button:focus-visible {{ outline: 3px solid {GOLD}; outline-offset: 3px; }}

/* navy top navigation stripe (sidebar navigation is hidden by app.py).
   Base styles for the brand and status chip, then the stripe itself. */
.cp-brand {{ display: flex; align-items: center; gap: .5rem; font-family: 'Fraunces', serif;
  font-weight: 600; font-size: 1.2rem; color: {NAVY}; line-height: 1; }}
.cp-chip {{ display: inline-block; background: rgba(255,255,255,.92); border: 1px solid rgba(20,40,75,.14);
  border-radius: 999px; padding: .32rem .9rem; font-size: .85rem; color: {NAVY}; font-weight: 600; }}
.cp-chip.ok {{ color: #1e6b3a; border-color: rgba(30,107,58,.35); }}
.cp-chip.warn {{ color: {SLATE}; }}

/* The bar row is the horizontal block holding the brand markdown. It is
   fixed to the top of the VIEWPORT (left/right stretch, no 100vw — that
   overflows behind the scrollbar and forces a horizontal scroll) and
   spans the visible screen. (Note: Streamlit 1.66 renders buttons with
   empty ids, so everything scopes off .cp-brand, which only the top bar
   contains.) */
[data-testid="stHorizontalBlock"]:has(.cp-brand) {{
  position: fixed; top: 0; left: 0; right: 0; z-index: 100;
  max-width: none !important; width: auto;
  background: {NAVY}; padding: .7rem 1.3rem; gap: .9rem;
}}
[data-testid="stHorizontalBlock"]:has(.cp-brand) .cp-brand {{ color: #fff; font-size: 1.3rem; }}
[data-testid="stHorizontalBlock"]:has(.cp-brand) button {{
  background: transparent !important; border: none !important;
  color: rgba(255,255,255,.92) !important; font-weight: 600;
  border-radius: 6px; min-height: auto !important; font-size: .97rem;
  padding: .3rem .1rem; box-shadow: none !important; white-space: nowrap;
}}
[data-testid="stHorizontalBlock"]:has(.cp-brand) button:hover {{ color: #fff !important; text-decoration: underline; text-underline-offset: 4px; }}
[data-testid="stHorizontalBlock"]:has(.cp-brand) button:focus-visible {{ outline: 2px solid {GOLD}; outline-offset: 3px; }}

/* profile-status chip sits at the right end of the stripe */
[data-testid="stHorizontalBlock"]:has(.cp-brand) .cp-chip {{
  background: rgba(255,255,255,.16); border: none; color: #fff;
  white-space: nowrap;
}}
[data-testid="stHorizontalBlock"]:has(.cp-brand) .cp-chip.ok {{ color: #bdf3cb; }}
/* on narrow windows drop the chip so the links still fit one screen */
@media (max-width: 1100px) {{
  [data-testid="stHorizontalBlock"]:has(.cp-brand) .cp-chip {{ display: none; }}
}}

/* hide Streamlit's own chrome so the stripe really is the top */
header[data-testid="stHeader"] {{ display: none !important; }}
.block-container {{ padding-top: 3.5rem; }}
html, body {{ overflow-x: hidden; }}

/* content surfaces on inner pages */
[data-testid="stFileUploader"] section, .stTextInput input, .stTextArea textarea {{
  background: rgba(255,255,255,.85); border-radius: 12px;
}}

/* plane flyby */
.cp-fly {{ position: fixed; top: 22%; left: -140px; width: 110px; z-index: 9999; pointer-events: none;
  animation: cp-flyby 3.6s cubic-bezier(.45,.05,.35,1) forwards; filter: drop-shadow(0 8px 10px rgba(20,40,75,.25)); }}
.cp-fly::before {{ content: ""; position: absolute; right: 92%; top: 50%; width: 320px; height: 3px;
  background: linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,.95)); border-radius: 3px; }}
@keyframes cp-flyby {{
  0%   {{ transform: translate(0, 60px) rotate(-8deg); }}
  100% {{ transform: translate(calc(100vw + 300px), -90px) rotate(-14deg); }}
}}

/* top navigation bar (replaces the sidebar) */
.cp-topbar {{
  background: linear-gradient(180deg, #1d3a6b 0%, {NAVY} 100%);
  padding: .55rem .9rem; border-radius: 16px;
  box-shadow: 0 10px 24px rgba(20,40,75,.28); margin-bottom: 1.1rem;
}}
.cp-topbar .stButton > button {{
  background: rgba(255,255,255,.14); color: #fff; border: none;
  border-radius: 10px; font-weight: 600; min-height: 2.3rem; box-shadow: none;
}}
.cp-topbar .stButton > button:hover {{ background: rgba(255,255,255,.28); transform: none; }}
.cp-topbar .stButton > button:focus-visible {{ outline: 3px solid {GOLD}; outline-offset: 2px; }}
.cp-chip {{
  color: #eaf1fb; font-size: .85rem; font-weight: 600; white-space: nowrap;
  padding: .45rem .85rem; background: rgba(255,255,255,.12); border-radius: 999px;
  text-align: center;
}}
@media (max-width: 700px) {{
  .cp-topbar {{ padding: .45rem .6rem; }}
  .cp-chip {{ font-size: .75rem; }}
}}

@media (prefers-reduced-motion: reduce) {{
  .cp-cloud {{ animation: none; left: 12%; }}
  .cp-fly {{ animation-duration: .01s; }}
}}
</style>
<div class="cp-clouds"><div class="cp-cloud cp-c1"></div><div class="cp-cloud cp-c2"></div>
<div class="cp-cloud cp-c3"></div><div class="cp-cloud cp-c4"></div></div>
"""


def apply_theme():
    """Call once at the top of every page."""
    st.markdown(_CSS, unsafe_allow_html=True)


def fly_plane():
    """Call right after a resume is successfully submitted. Plays once."""
    svg = PLANE_SVG.format(fill=NAVY, shade="#0B1930")
    # unique id forces Streamlit to mount a fresh element, so the animation replays
    st.markdown(f'<div class="cp-fly" id="fly-{uuid.uuid4().hex}">{svg}</div>', unsafe_allow_html=True)

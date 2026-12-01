"""CSP GPS Complaint Dashboard.

    streamlit run dashboard/app.py                       # real data in output/
    streamlit run dashboard/app.py -- --data output_synthetic

Tabs: Overview (what to do first) · Complaints (sorted by priority) · App Visits (SBI CSP Visit App
report linked to complaints) · Photos.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import hmac
import html
import io
import json
import os
import sys
import urllib.request
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from csp_gps.labels import PROBLEM_NAMES, STATUS_NAMES  # noqa: E402  (shared with the Excel Daily Update sheet)
from csp_gps.locations import load_locations as read_locations  # noqa: E402
from csp_gps.locations import merge_locations  # noqa: E402
from csp_gps.uploads import (  # noqa: E402
    UploadResult,
    log_upload,
    remove_report,
    run_report,
    save_upload,
    uploaded_reports,
    uploads_enabled,
)
from csp_gps.visits import LOW_SCORE, load_target_alias_map, monthly_summary, visit_month  # noqa: E402

try:  # DASHBOARD_PASSWORD etc. live in .env on the server
    from dotenv import load_dotenv
    load_dotenv(PROJECT / ".env", override=False)
except ImportError:
    pass

NA = "Not Available"
NOT_MENTIONED = "Not mentioned"

# Eko Kiosk look (kiosk.eko.in): teal header, Eko blue, saffron highlight, forest green, cream background.
HEADER_BG = "#00668F"
FOREST = "#1D5E43"
RED = "#C0392B"
INK = "#0C1217"
MUTED = "#5E6B78"
BORDER = "#E0D9D1"
SAFFRON_GRADIENT = "linear-gradient(135deg, #EFB839, #E69B1A)"
STATUS_COLORS = {"Pending": "#E69B1A", "Escalated": RED, "Solved": FOREST, "Not a problem": "#9AA3AF"}

# Priority shown on every complaint, in the order the team should work through them.
PRIORITIES = [
    ("🔴 Escalate", "Pending 5+ days or escalated – raise it today", RED),
    ("🟣 Confirm & close", "Visit later recorded in the app – confirm with the DC and close", "#6C4BB4"),
    ("🟠 Follow up", "Pending 2–4 days – remind the DC / support", "#E69B1A"),
    ("🔵 New", "Just reported – take the suggested action", "#0092CC"),
    ("🟢 Solved", "Solved or not a problem", FOREST),
]
PRIORITY_RANK = {name: i for i, (name, _, _) in enumerate(PRIORITIES)}


def load_brand() -> dict:
    brand = {"company": "Eko India Financial Services", "product": "CSP GPS Complaints",
             "primary": "#0092CC", "accent": "#E69B1A", "logo": "dashboard/assets/logo.png"}
    try:
        cfg_path = next((p for p in (PROJECT / "config" / "settings.yaml", PROJECT / "config.yaml") if p.exists()), None)
        cfg = (yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path else {}) or {}
        brand.update({k: v for k, v in (cfg.get("brand") or {}).items() if v})
    except Exception:
        pass
    return brand


BRAND = load_brand()
PRIMARY, ACCENT = BRAND["primary"], BRAND["accent"]

st.set_page_config(page_title="CSP GPS Complaints | Eko", page_icon="📍", layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(f"""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');
  html, body, .stApp, .stApp p, .stApp span, .stApp div, .stApp label, .stApp input, .stApp textarea,
  .stApp button, .stApp li, .stApp td, .stApp th, .stApp h1, .stApp h2, .stApp h3, .stApp summary {{
      font-family: "Plus Jakarta Sans", Inter, "Segoe UI", system-ui, sans-serif !important;}}
  .stApp [data-testid="stIconMaterial"], .stApp .material-symbols-rounded, .stApp [class*="material-icons"] {{
      font-family: "Material Symbols Rounded" !important;}}
  .stApp p, .stApp li {{font-size:0.95rem;}}
  #MainMenu, footer, header [data-testid="stToolbar"] {{visibility: hidden;}}
  .stApp {{background:
      radial-gradient(1200px 500px at 100% -10%, rgba(0,146,204,0.06), transparent 60%),
      radial-gradient(900px 400px at -10% 10%, rgba(239,184,57,0.06), transparent 60%), #FFFFFF;}}
  .block-container {{padding-top: 1.8rem; padding-bottom: 3rem; max-width: 1420px;}}
  @keyframes rise {{from {{opacity:0; transform:translateY(8px);}} to {{opacity:1; transform:none;}}}}
  @keyframes pulse {{0% {{box-shadow:0 0 0 0 rgba(74,222,128,0.7);}} 70% {{box-shadow:0 0 0 8px rgba(74,222,128,0);}}
                     100% {{box-shadow:0 0 0 0 rgba(74,222,128,0);}}}}

  .top {{position:relative; overflow:hidden; color:#fff; border-radius:22px; padding:24px 28px; display:flex;
         align-items:center; justify-content:space-between; gap:16px; margin-bottom:16px;
         background:linear-gradient(120deg, #00557A 0%, {HEADER_BG} 35%, #0092CC 100%);
         box-shadow:0 14px 34px rgba(0,85,122,0.28); animation:rise .5s ease both;}}
  .top::before {{content:""; position:absolute; width:340px; height:340px; right:-90px; top:-160px; border-radius:50%;
                 background:radial-gradient(circle, rgba(239,184,57,0.35), transparent 65%);}}
  .top::after {{content:""; position:absolute; width:260px; height:260px; left:38%; bottom:-170px; border-radius:50%;
                background:radial-gradient(circle, rgba(255,255,255,0.14), transparent 65%);}}
  .top > * {{position:relative; z-index:1;}}
  .top .left {{display:flex; align-items:center; gap:18px;}}
  .top .logo img {{height:46px; display:block; margin:0 auto 4px;}}
  .logo {{line-height:1; text-align:center; background:rgba(255,255,255,0.10); border:1px solid rgba(255,255,255,0.18);
          border-radius:14px; padding:8px 12px;}}
  .logo .eko {{font-weight:800; font-size:30px; letter-spacing:-1px;
              background:{SAFFRON_GRADIENT}; -webkit-background-clip:text; background-clip:text; color:transparent;}}
  .logo .sub {{font-size:9px; letter-spacing:4px; color:#EFB839; font-weight:700;}}
  .divider {{display:none;}}
  .top h1 {{color:#fff; font-size:1.75rem; margin:0; padding:0; font-weight:800; letter-spacing:-0.5px;}}
  .top h1 span {{background:{SAFFRON_GRADIENT}; -webkit-background-clip:text; background-clip:text; color:transparent;}}
  .top .small {{font-size:0.9rem; opacity:0.9;}}
  .since {{display:inline-block; margin-left:6px; font-size:0.72rem; font-weight:700; letter-spacing:0.08em;
           text-transform:uppercase; color:#FBD38D; border:1px solid rgba(251,211,141,0.45); border-radius:999px;
           padding:1px 9px; vertical-align:1px;}}
  .logo svg {{display:block;}}
  .top .right {{text-align:right; font-size:0.9rem; line-height:1.9; white-space:nowrap; flex-shrink:0;}}
  .top .chip {{display:inline-block; background:rgba(255,255,255,0.14); border:1px solid rgba(255,255,255,0.25);
              border-radius:999px; padding:4px 14px; font-weight:700; backdrop-filter:blur(4px);}}
  .live {{display:inline-flex; align-items:center; gap:8px; font-size:0.82rem; opacity:0.95;}}
  .live .dot {{width:9px; height:9px; border-radius:50%; background:#4ADE80; animation:pulse 2s infinite;}}
  .test {{background:#FFF6E0; color:#8A5A00; border:1px solid #F3D48A; padding:10px 16px; border-radius:12px;
          font-weight:600; margin-bottom:16px;}}

  .cards {{display:grid; grid-template-columns:repeat(5, minmax(0, 1fr)); gap:14px; margin-bottom:16px;}}
  .cards.six {{grid-template-columns:repeat(6, minmax(0, 1fr));}}
  @media (max-width: 1100px) {{ .cards, .cards.six {{grid-template-columns:repeat(3, minmax(0, 1fr));}} }}
  @media (max-width: 640px) {{ .cards, .cards.six {{grid-template-columns:repeat(2, minmax(0, 1fr));}} }}
  .card {{--c:{PRIMARY}; background:#fff; border:1px solid {BORDER}; border-radius:18px; padding:16px 18px 14px;
          position:relative; overflow:hidden; box-shadow:0 2px 10px rgba(12,18,23,0.05);
          transition:transform .18s ease, box-shadow .18s ease; animation:rise .45s ease both;}}
  .card:nth-child(2) {{animation-delay:.05s;}} .card:nth-child(3) {{animation-delay:.1s;}}
  .card:nth-child(4) {{animation-delay:.15s;}} .card:nth-child(5) {{animation-delay:.2s;}} .card:nth-child(6) {{animation-delay:.25s;}}
  .card:hover {{transform:translateY(-3px); box-shadow:0 12px 26px rgba(12,18,23,0.10);}}
  .card::before {{content:""; position:absolute; left:0; right:0; top:0; height:4px; background:var(--c);}}
  .card.orange {{--c:#E69B1A;}} .card.green {{--c:{FOREST};}} .card.red {{--c:{RED};}} .card.purple {{--c:#6C4BB4;}}
  .card .head {{display:flex; align-items:center; justify-content:space-between;}}
  .card .t {{font-size:0.84rem; font-weight:700; color:{MUTED}; text-transform:uppercase; letter-spacing:0.04em;}}
  .card .ic {{width:38px; height:38px; border-radius:12px; display:flex; align-items:center; justify-content:center;
             font-size:1.15rem; background:color-mix(in srgb, var(--c) 12%, white);}}
  .card .n {{font-size:2.4rem; font-weight:800; color:{INK}; line-height:1.1; margin-top:6px; letter-spacing:-1px;}}
  .card .s {{font-size:0.82rem; color:{MUTED};}}
  div[data-testid="stExpander"] details {{border:none !important; border-bottom:1px solid #F0ECE6 !important;
      border-radius:0 !important; background:transparent !important;}}
  div[data-testid="stExpander"] summary {{padding:8px 4px !important; font-size:0.95rem;}}
  div[data-testid="stExpander"] summary:hover {{background:#FBF8F3 !important; border-radius:10px;}}
  .st-key-login_card {{background:#fff; border:1px solid {BORDER}; border-radius:24px; overflow:hidden; padding:0 0 18px;
      box-shadow:0 24px 60px rgba(0,85,122,0.18); animation:rise .5s ease both;}}
  .st-key-login_card > div {{gap:0.6rem;}}
  .login-hero {{position:relative; overflow:hidden; text-align:center; color:#fff; padding:30px 24px 26px;
      background:linear-gradient(135deg, #00557A 0%, {HEADER_BG} 45%, #0092CC 100%);}}
  .login-hero::before {{content:""; position:absolute; width:260px; height:260px; right:-90px; top:-120px; border-radius:50%;
      background:radial-gradient(circle, rgba(239,184,57,0.40), transparent 65%);}}
  .login-hero > * {{position:relative;}}
  .login-hero .logo {{display:inline-block; padding:10px 16px; margin-bottom:12px;}}
  .login-hero .logo img {{height:52px;}}
  .login-hero h1 {{color:#fff; font-size:1.7rem; font-weight:800; margin:6px 0 2px; padding:0; letter-spacing:-0.5px;}}
  .login-hero h1 span {{background:{SAFFRON_GRADIENT}; -webkit-background-clip:text; background-clip:text; color:transparent;}}
  .login-brand {{font-size:0.92rem; font-weight:600; opacity:0.95;}}
  .login-tag {{font-size:0.84rem; opacity:0.85;}}
  .st-key-login_card [data-testid="stForm"] {{padding:6px 26px 0;}}
  .login-label {{font-weight:700; color:{INK}; font-size:0.95rem; margin:6px 0 2px;}}
  .st-key-login_card input {{font-size:1rem !important;}}
  .st-key-login_card [data-baseweb="input"] {{border:1.5px solid {BORDER} !important; border-radius:12px !important;
      background:#FBF8F3 !important;}}
  .st-key-login_card [data-baseweb="input"]:focus-within {{border-color:#0092CC !important;
      box-shadow:0 0 0 3px rgba(0,146,204,0.15);}}
  .title-x {{color:#fff; font-weight:800; letter-spacing:-0.5px; line-height:1.15; font-size:1.75rem; margin:4px 0 2px;}}
  .login-hero .title-x {{font-size:1.8rem; margin:8px 0 4px;}}
  .title-x .gold {{background:{SAFFRON_GRADIENT}; -webkit-background-clip:text; background-clip:text;
      -webkit-text-fill-color:transparent; color:transparent;}}
  .st-key-login_card [data-testid="stTextInputRootElement"] {{border:1.5px solid {BORDER} !important; border-radius:12px !important;
      background:#FBF8F3 !important;}}
  .st-key-login_card [data-testid="stTextInputRootElement"]:focus-within {{border-color:#0092CC !important;
      box-shadow:0 0 0 3px rgba(0,146,204,0.15);}}
  .st-key-login_btn button {{background:linear-gradient(120deg, {HEADER_BG}, #0092CC) !important; color:#fff !important;
      border:none !important; border-radius:12px !important; min-height:46px; font-weight:700 !important;
      box-shadow:0 8px 18px rgba(0,102,143,0.25);}}
  .st-key-login_btn button p {{color:#fff !important; font-weight:700 !important; font-size:1rem !important;}}
  .st-key-login_btn button:hover {{filter:brightness(1.05);}}
  .st-key-login_card [data-testid="stAlert"] {{margin:0 26px;}}
  .login-foot {{text-align:center; font-size:0.78rem; color:{MUTED}; padding:0 20px;}}
  .signed-in {{text-align:right; white-space:nowrap; font-size:0.82rem; color:{MUTED}; font-weight:600;}}
  .st-key-logout_btn button {{border:1px solid {BORDER} !important; border-radius:10px !important; background:#fff !important;
      color:{HEADER_BG} !important; min-height:36px;}}
  .st-key-logout_btn button p {{color:{HEADER_BG} !important; font-weight:700 !important; white-space:nowrap;}}
  .st-key-logout_btn button:hover {{border-color:{HEADER_BG} !important; background:#F0F7FA !important;}}
  [class*="st-key-kpi_"] {{margin-top:-6px;}}
  [class*="st-key-kpi_"] button {{border-radius:999px !important; border:1px solid {BORDER} !important;
      background:#fff !important; color:{HEADER_BG} !important; font-weight:700 !important; min-height:34px;
      transition:all .15s ease;}}
  [class*="st-key-kpi_"] button:hover {{background:linear-gradient(120deg, {HEADER_BG}, #0092CC) !important;
      color:#fff !important; border-color:transparent !important; box-shadow:0 6px 14px rgba(0,102,143,0.25);}}
  [class*="st-key-kpi_"] button p {{font-weight:700 !important; color:inherit !important;}}
  div[data-testid="stDialog"] div[role="dialog"] {{border-radius:20px; width:min(1200px, 95vw) !important;}}

  .box-title {{font-family:"Plus Jakarta Sans", sans-serif; font-size:1.1rem; font-weight:700; color:{INK};}}
  .box-sub {{font-size:0.86rem; color:{MUTED}; margin-bottom:6px;}}
  div[data-testid="stVerticalBlockBorderWrapper"] {{background:#fff; border-color:{BORDER} !important; border-radius:18px;
                                                    box-shadow:0 2px 10px rgba(12,18,23,0.04); animation:rise .45s ease both;}}

  .stTabs [role="tablist"] {{gap:6px !important; border-bottom:none !important; margin:0 0 18px; padding:6px;
                             background:#fff; border:1px solid {BORDER}; border-radius:16px; width:100%;
                             box-shadow:0 2px 8px rgba(12,18,23,0.04);}}
  .stTabs [role="tab"] {{flex:1 1 0; justify-content:center; font-weight:700 !important; padding:11px 18px !important;
                         border-radius:12px !important; background:transparent !important; border:none !important;
                         color:{MUTED} !important;}}
  .stTabs [role="tab"]:hover {{background:#F5F1EB !important; color:{INK} !important;}}
  .stTabs [role="tab"] p {{font-size:1.02rem !important; font-weight:700 !important;}}
  .stTabs [role="tab"][aria-selected="true"] {{background:linear-gradient(120deg, {HEADER_BG}, #0092CC) !important;
                                               color:#fff !important; box-shadow:0 6px 16px rgba(0,102,143,0.25);}}
  .stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{display:none;}}
  /* Plain/white, matching the DC Visit App's own header style (it already shows the Eko branding and
     the DC Visit App / SBI Visit App switch, so this stays minimal rather than repeating it). */
  .embed-top {{display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px 18px;
      background:#fff; color:{INK}; border:1px solid {BORDER}; border-radius:16px; padding:14px 20px;
      margin:0 0 16px; box-shadow:0 2px 10px rgba(12,18,23,0.05);}}
  .embed-title {{font-family:"Plus Jakarta Sans", Inter, sans-serif; font-weight:800; font-size:1.25rem;
      letter-spacing:-.01em; color:{INK};}}
  .embed-sub {{font-weight:600; font-size:.85rem; opacity:.7; margin-left:8px; color:{MUTED};}}
  .embed-right {{font-size:.85rem; line-height:1.8; text-align:right; color:{MUTED};}}
  .embed-right .chip {{display:inline-block; color:{PRIMARY}; background:color-mix(in srgb, {PRIMARY} 10%, white);
      border:1px solid color-mix(in srgb, {PRIMARY} 25%, white); border-radius:999px; padding:2px 12px; font-weight:700;}}
  section[data-testid="stSidebar"] {{background:#fff; border-right:1px solid {BORDER};}}
  .stDownloadButton button {{background:{SAFFRON_GRADIENT}; color:#fff; border:none; border-radius:12px; font-weight:600;}}
  .stDownloadButton button:hover {{color:#fff; filter:brightness(0.97);}}

  .today {{background:#fff; border:1px solid {BORDER}; border-left:6px solid #E69B1A; border-radius:14px;
           padding:14px 18px; margin-bottom:16px;}}
  .today.quiet {{border-left-color:{FOREST};}}
  .today-h {{font-family:"Plus Jakarta Sans", sans-serif; font-weight:700; font-size:1.05rem; color:{INK}; margin-bottom:8px;}}
  .small-note {{font-size:0.85rem; color:{MUTED};}}

  .cc {{display:grid; grid-template-columns:150px 1fr 260px; gap:16px; align-items:center; background:#fff;
         border:1px solid {BORDER}; border-left:6px solid var(--c); border-radius:14px; padding:12px 16px; margin-bottom:10px;
         transition:transform .15s ease, box-shadow .15s ease; animation:rise .4s ease both;}}
  .cc:hover {{transform:translateX(3px); box-shadow:0 8px 20px rgba(12,18,23,0.08);}}
  @media (max-width: 900px) {{ .cc {{grid-template-columns:1fr;}} }}
  .cc .csp {{font-weight:800; font-size:1.05rem; color:{INK}; letter-spacing:0.02em;}}
  .cc .id {{font-size:0.78rem; color:{MUTED};}}
  .cc .prob {{display:inline-block; font-weight:700; font-size:0.86rem; border-radius:999px; padding:3px 11px;
              background:color-mix(in srgb, var(--c) 12%, white); color:var(--c);}}
  .cc .meta {{font-size:0.82rem; color:{MUTED}; margin-top:4px;}}
  .cc .act {{font-size:0.84rem; color:{INK}; line-height:1.35;}}
  .cc .days {{display:inline-block; font-weight:800; font-size:0.8rem; color:#fff; background:var(--c);
              border-radius:999px; padding:2px 10px; margin-bottom:4px;}}

  .split {{display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:6px 0 10px;}}
  .split .yes, .split .no {{border-radius:12px; padding:12px 16px;}}
  .split .yes {{background:rgba(29,94,67,0.08); border:1px solid rgba(29,94,67,0.25);}}
  .split .no {{background:rgba(192,57,43,0.06); border:1px solid rgba(192,57,43,0.22);}}
  .split .big {{font-family:"Plus Jakarta Sans",sans-serif; font-weight:800; font-size:1.8rem;}}

  .rank {{display:flex; align-items:center; justify-content:space-between; gap:12px; padding:9px 4px;
           border-bottom:1px solid #F0ECE6;}}
  .rank:last-child {{border-bottom:none;}}
  .rank .l {{display:flex; align-items:center; gap:10px; color:{INK}; font-size:0.95rem; font-weight:500;}}
  .rank .i {{width:24px; height:24px; border-radius:8px; background:#F5F1EB; color:{MUTED}; display:flex;
             align-items:center; justify-content:center; font-size:0.78rem; font-weight:700;}}
  .rank .r {{display:flex; align-items:center; gap:10px;}}
  .rank .pct {{color:{MUTED}; font-size:0.82rem; min-width:38px; text-align:right;}}
  .rank .b {{min-width:44px; text-align:center; border-radius:999px; padding:3px 10px; font-weight:800;
             font-size:0.92rem; color:#fff; white-space:nowrap;}}
  .row {{display:flex; gap:12px; padding:7px 0; border-bottom:1px solid #F0ECE6;}}
  .row .k {{width:120px; color:{MUTED}; font-size:0.9rem;}} .row .v {{font-size:0.95rem; color:{INK};}}

  /* clean, quiet polish: ranked rows, upload box, buttons, tables */
  div[data-testid="stExpander"] summary {{border-radius:10px; transition:background .15s ease;}}
  div[data-testid="stExpander"] summary p {{font-size:0.97rem !important;}}
  div[data-testid="stExpander"] details[open] {{background:#FBF8F3 !important; border-radius:12px !important;
      border-bottom-color:transparent !important; margin:4px 0;}}
  div[data-testid="stExpander"] details[open] > summary {{border-bottom:1px solid #EFE9E1;}}
  [data-testid="stDataFrame"] {{border:1px solid #EFE9E1; border-radius:12px; overflow:hidden;}}
  .box-title {{padding-left:10px; border-left:4px solid #E69B1A; line-height:1.3;}}
  .box-sub {{padding-left:14px;}}
  .st-key-upload_box {{background:#fff;}}
  .st-key-upload_box [data-testid="stFileUploaderDropzone"] {{background:#F0F7FA; border:1.5px dashed #7FB8CF;
      border-radius:12px;}}
  .st-key-upload_box [data-testid="stFileUploaderDropzoneInstructions"] small {{display:none;}}
  .stApp button[kind="primary"] {{background:{HEADER_BG} !important; border:none !important; border-radius:10px !important;
      font-weight:700 !important;}}
  .stApp button[kind="primary"]:hover {{background:#00557A !important;}}
  .stApp button[kind="primary"]:disabled {{background:#C9D9E1 !important;}}
  section[data-testid="stSidebar"] h3 {{font-size:1.05rem !important; color:{INK};}}
  /* the upload box lives in the sidebar: keep it always open, even if the browser remembers it closed */
  [data-testid="stSidebarCollapseButton"] {{display:none !important;}}
  [data-testid="stExpandSidebarButton"] {{visibility:visible !important;}}
  @media (min-width: 768px) {{
    section[data-testid="stSidebar"] {{transform:none !important; visibility:visible !important;
        min-width:300px !important; width:300px !important; margin-left:0 !important; position:relative !important;}}
  }}

  /* DC-wise Target vs Done */
  .dcrow {{display:flex; align-items:center; gap:14px; padding:12px 14px; margin-bottom:8px; border-radius:14px;
      background:#fff; border:1px solid {BORDER}; box-shadow:0 2px 8px rgba(12,18,23,0.04);
      transition:transform .15s ease, box-shadow .15s ease;}}
  .dcrow:hover {{transform:translateY(-2px); box-shadow:0 8px 18px rgba(12,18,23,0.08);}}
  .dcrow .dcname {{flex:0 0 230px; display:flex; align-items:center; gap:10px; font-weight:700; color:{INK};
      font-size:0.92rem; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;}}
  .dcrow .dcrank {{flex:0 0 auto; font-size:0.74rem; font-weight:800; color:{MUTED}; width:16px; text-align:center;}}
  .dcrow .dcavatar {{flex:0 0 auto; width:28px; height:28px; border-radius:50%; display:flex; align-items:center;
      justify-content:center; font-weight:800; font-size:0.82rem; color:#fff;
      background:linear-gradient(135deg, {PRIMARY}, {HEADER_BG});}}
  .dcrow .dcbar {{flex:1 1 auto; position:relative; height:14px; background:#F0ECE6; border-radius:999px; overflow:visible;}}
  .dcrow .dcbar-fill {{position:absolute; inset:0 auto 0 0; height:100%; border-radius:999px; background:{PRIMARY};
      transition:width .4s ease;}}
  .dcrow .dcbar-fill.below {{background:{RED};}}
  .dcrow .dcbar-mark {{position:absolute; top:-3px; bottom:-3px; left:85%; width:0; border-left:2px dashed {MUTED};
      z-index:2;}}
  .dcrow .dcnums {{flex:0 0 230px; text-align:right; font-size:0.86rem; color:{MUTED}; white-space:nowrap;}}
  .dcrow .dcnums b {{color:{INK}; font-size:0.95rem;}}
  .dcrow .dctrend {{display:inline-block; margin-left:6px; font-size:0.74rem; font-weight:700;}}
  .dcrow .dctrend.up {{color:{FOREST};}} .dcrow .dctrend.down {{color:{RED};}}
  .dcrow .dcpct {{flex:0 0 52px; text-align:right; font-weight:800; font-size:0.98rem;}}
  .dcrow .dcpct.ok {{color:{FOREST};}} .dcrow .dcpct.low {{color:{RED};}}
  .dcrow .dcpill {{flex:0 0 auto; font-size:0.72rem; font-weight:700; padding:3px 10px; border-radius:999px;
      white-space:nowrap;}}
  .dcrow .dcpill.ok {{color:{FOREST}; background:color-mix(in srgb, {FOREST} 12%, white);}}
  .dcrow .dcpill.low {{color:{RED}; background:color-mix(in srgb, {RED} 10%, white);}}
  .dc-legend {{font-size:0.78rem; color:{MUTED}; margin:2px 0 10px;}}
  .dc-legend .mk {{display:inline-block; width:10px; border-top:2px dashed {MUTED}; margin:0 4px -3px;}}
  .cmp {{display:grid; grid-template-columns:1.3fr 1fr 1fr; gap:4px 10px; align-items:center;}}
  .cmp .cmp-h {{font-weight:800; color:{INK}; font-size:0.98rem; padding:4px 0 10px;}}
  .cmp .cmp-h span {{display:block; font-weight:500; color:{MUTED}; font-size:0.74rem; margin-top:2px;}}
  .cmp .cmp-h.new {{color:{PRIMARY};}}
  .cmp .cmp-label {{color:{MUTED}; font-size:0.86rem; padding:8px 0;}}
  .cmp .cmp-val {{font-weight:700; font-size:1.05rem; color:{INK}; text-align:center; padding:8px 0;
      border-left:1px solid {BORDER};}}
  .cmp .cmp-val.new {{color:{PRIMARY};}}
  .cmp .cmp-row {{display:contents;}}
  .cmp .cmp-row:nth-child(even) .cmp-label, .cmp .cmp-row:nth-child(even) .cmp-val {{background:#FAFAFA;}}
  .cmp .cmp-delta {{display:inline-block; margin-left:6px; font-size:0.72rem; font-weight:700; padding:2px 8px;
      border-radius:999px; vertical-align:middle;}}
  .cmp .cmp-delta.up {{color:{FOREST}; background:color-mix(in srgb, {FOREST} 12%, white);}}
  .cmp .cmp-delta.down {{color:{RED}; background:color-mix(in srgb, {RED} 10%, white);}}
  .cmp .cmp-delta.flat {{color:{MUTED}; background:#F0ECE6;}}

</style>""", unsafe_allow_html=True)


# --- data --------------------------------------------------------------------------------------------
def data_dirs() -> list[Path]:
    found = [p.parent for p in PROJECT.glob("output*/issues.csv")]
    return sorted(found, key=lambda p: (p.name != "output", p.name))


def cli_data_dir() -> Path | None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    args, _ = ap.parse_known_args(sys.argv[1:])
    return (PROJECT / args.data).resolve() if args.data else None


def priority(row) -> str:
    if row["Status"] in ("Solved", "Not a problem"):
        return "🟢 Solved"
    step = str(row["Next Step"])
    if step.startswith("App visit recorded"):
        return "🟣 Confirm & close"
    if row["Status"] == "Escalated" or step.startswith("Escalate"):
        return "🔴 Escalate"
    if step.startswith("Follow up"):
        return "🟠 Follow up"
    return "🔵 New"


@st.cache_data(show_spinner=False)
def load(data_dir: str, mtime: float):
    d = Path(data_dir)
    df = pd.read_csv(d / "issues.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df["Message Date"] = pd.to_datetime(df["Message Date"], errors="coerce").dt.date
    # Blank distance = not mentioned. It is never treated as zero.
    df["Distance Mismatch (metres)"] = pd.to_numeric(df["Distance Mismatch (metres)"].replace("", None), errors="coerce")
    df["Days Pending"] = pd.to_numeric(df.get("Days Pending", "").replace("", None), errors="coerce")
    df["Problem"] = df["Issue Type"].map(PROBLEM_NAMES).fillna(df["Issue Type"])
    df["Status"] = df["Resolution Status"].map(STATUS_NAMES).fillna(df["Resolution Status"])
    df["CSP"] = df["CSP ID"].where(df["CSP ID"] != NA, NOT_MENTIONED)
    df["Area"] = df["District"].where(df["District"] != NA, NOT_MENTIONED)
    df["Added On"] = pd.to_datetime(df["Added On"], errors="coerce").dt.date
    if "App Visit After Complaint" not in df:
        df["App Visit After Complaint"] = ""
    df["App Visit"] = pd.to_datetime(df["App Visit After Complaint"].replace("", None), errors="coerce").dt.date
    df["Priority"] = df.apply(priority, axis=1)
    df["_rank"] = df["Priority"].map(PRIORITY_RANK)

    visits = pd.DataFrame()
    if (d / "visits.csv").exists() and (d / "visits.csv").stat().st_size > 5:
        visits = pd.read_csv(d / "visits.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
        if len(visits):
            visits["Visit Date"] = pd.to_datetime(visits["Visit Date"], errors="coerce").dt.date
            visits["Visit Score"] = pd.to_numeric(visits["Visit Score"], errors="coerce")
            if "Visit Done" not in visits.columns:  # data written before v1.7
                visits["Visit Done"] = (visits["Visit Score"].isna() | (visits["Visit Score"] > 0)).map({True: "Yes", False: "No"})
    summary = json.loads((d / "run_summary.json").read_text(encoding="utf-8"))
    brief_file = d / "agent_brief.json"
    brief = json.loads(brief_file.read_text(encoding="utf-8")) if brief_file.exists() else {}
    return df, visits, summary, brief


@st.cache_data(show_spinner=False)
def load_locations(data_dir: str, mtime: float) -> pd.DataFrame:
    """CSP locations from config/csp_locations.csv + uploaded lists, joined to the current complaints and visits.
    Built here (not only by process.py) so the tab works right after a deploy, without a report run."""
    issues, visits_, _, _ = load(data_dir, mtime)
    done = (visits_[(visits_["Duplicate Row"] == "No") & (visits_["Visit Done"] != "No")]
            if len(visits_) else pd.DataFrame(columns=["CSP Code", "Visit Date"]))
    loc = merge_locations(read_locations(PROJECT / "input" / "csp_locations", PROJECT), issues, done)
    if loc.empty:
        return loc
    loc["Last App Visit"] = loc["Last App Visit"].map(lambda d: f"{d:%d %b %Y}" if pd.notna(d) and d != "" else "")
    received = pd.to_datetime(loc["Received"].replace("", None), errors="coerce") + pd.Timedelta(hours=5, minutes=30)
    loc["Received (IST)"] = received.dt.strftime("%d %b %H:%M").fillna("")
    return loc


def location_view(loc: pd.DataFrame) -> pd.DataFrame:
    """The location columns to show, leaving out ones that are empty for every CSP (e.g. names not shipped)."""
    keep = [c for c in LOCATION_VIEW if c in ("CSP Code", "Map") or
            not loc[c].astype(str).isin(["", "nan", "None", NA]).all()]
    return loc[keep]


def evidence_file(data_dir: Path, rel: str) -> Path | None:
    """Only show files from this data folder's evidence directory."""
    if not rel:
        return None
    p = (data_dir / rel).resolve()
    return p if p.is_file() and (data_dir / "evidence").resolve() in p.parents else None


def to_excel(df: pd.DataFrame, sheet: str = "Complaints") -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name=sheet, index=False)
        ws = xw.sheets[sheet]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(50, max(12, len(str(col[0].value)) + 4))
    return buf.getvalue()




def card(title: str, number, sub: str = "", tone: str = "", icon: str = "") -> str:
    return (f"<div class='card {tone}'><div class='head'><span class='t'>{html.escape(title)}</span>"
            f"<span class='ic'>{icon}</span></div>"
            f"<div class='n'>{number}</div><div class='s'>{html.escape(sub)}</div></div>")


def box_title(title: str, sub: str = "") -> None:
    st.markdown(f"<div class='box-title'>{title}</div>" + (f"<div class='box-sub'>{sub}</div>" if sub else ""),
                unsafe_allow_html=True)


DATE_COL = st.column_config.DateColumn(format="DD MMM")


def complaint_view(d: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "Priority": d["Priority"], "No.": d["Record ID"], "Date": d["Message Date"], "CSP": d["CSP"],
        "Problem": d["Problem"], "Reported by": d["Reported By"], "Chat": d["Group/Chat"], "Status": d["Status"],
        "Days": d["Days Pending"], "App visit": d["App Visit"].map(lambda x: f"✅ {x:%d %b}" if pd.notna(x) else "—"),
        "What to do": d["Suggested Action"], "Message": d["Issue Description"],
    })


def csp_view(d: pd.DataFrame) -> pd.DataFrame:
    g = d.groupby("CSP")
    out = pd.DataFrame({
        "Complaints": g.size(),
        "Pending": g["Status"].apply(lambda x: int(x.isin(["Pending", "Escalated"]).sum())),
        "First": g["Message Date"].min(), "Latest": g["Message Date"].max(),
        "Problems": g["Problem"].apply(lambda x: ", ".join(sorted(set(x)))),
        "Reported by": g["Reported By"].apply(lambda x: ", ".join(sorted(set(x)))),
        "App visit": g["App Visit"].apply(lambda x: f"✅ {x.dropna().min():%d %b}" if x.notna().any() else "❌ Not in app"),
    }).sort_values(["Complaints", "Latest"], ascending=False).reset_index()
    return out


def visit_view(d: pd.DataFrame) -> pd.DataFrame:
    return d[["CSP Code", "Visit Date", "Circle", "Branch Code", "DC User", "DC Name", "Visit Score", "Visit Done",
              "Compliance Completed", "Closures Completed"]]


def dc_view(d: pd.DataFrame) -> pd.DataFrame:
    g = d.groupby(["DC User", "DC Name"])
    return pd.DataFrame({"Visits": g.size(), "CSPs": g["CSP Code"].nunique(), "Avg score": g["Visit Score"].mean().round(1),
                         f"Low score (<{LOW_SCORE})": g["Visit Score"].apply(lambda x: int((x < LOW_SCORE).sum())),
                         "Circles": g["Circle"].apply(lambda x: ", ".join(sorted(set(x))))}
                        ).sort_values("Visits", ascending=False).reset_index()


VIEWS = {"complaints": complaint_view, "csp": csp_view, "visits": visit_view, "dc": dc_view,
         "locations": lambda d: d}


@st.dialog("📂 Details", width="large")
def show_list(title: str, frame: pd.DataFrame, kind: str = "complaints") -> None:
    st.markdown(f"<div class='box-title' style='font-size:1.25rem'>{html.escape(title)}</div>", unsafe_allow_html=True)
    if frame.empty:
        st.info("There's nothing here yet.")
        return
    view = VIEWS[kind](frame)
    st.caption(f"{len(view)} row(s)")
    st.dataframe(view, hide_index=True, width="stretch", height=min(560, 40 + 35 * len(view)),
                 column_config={"Date": DATE_COL, "First": DATE_COL, "Latest": DATE_COL,
                                "Visit Date": st.column_config.DateColumn(format="DD MMM YYYY"),
                                "Days": st.column_config.NumberColumn(format="%d d"),
                                "Visit Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
                                "What to do": st.column_config.TextColumn(width="large"),
                                "Map": st.column_config.LinkColumn("Map", display_text="📍 Open")})
    slug = "".join(ch if ch.isalnum() else "_" for ch in title.lower()).strip("_")[:40] or "list"
    st.download_button("⬇ Download Excel", to_excel(view, "List"), f"{slug}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def drill(frame: pd.DataFrame, keys: pd.Series, color: str = "blue", view: str = "complaints", limit: int = 10,
          order: list | None = None, value: pd.Series | None = None, unit: str = "", key: str = "drill") -> None:
    """Ranked list where every row is an expander: click it to see exactly which records are counted. In a visits
    list, click a row inside to open that CSP's full history (all its app visits and complaints)."""
    keys = keys.astype(str)
    counts = keys.value_counts() if value is None else value.groupby(keys).max().sort_values(ascending=False)
    if order is not None:
        counts = counts.reindex([o for o in order if o in counts.index])
    counts = counts[counts > 0]
    if counts.empty:
        st.markdown("<div class='small-note'>Nothing here.</div>", unsafe_allow_html=True)
        return
    for i, (name, n) in enumerate(counts.head(limit).items(), start=1):
        badge = "gray" if name == NOT_MENTIONED else color
        with st.expander(f"{i}. &nbsp; **{name}** &nbsp; :{badge}-badge[{n:,.0f}{unit}]"):
            sub = frame[keys == name]
            v = VIEWS[view](sub)
            if view == "complaints":  # short table inside a list row; full detail stays in the popup / Complaints tab
                v = v[["Priority", "No.", "Date", "CSP", "Problem", "Reported by", "Days", "App visit"]]
            if view == "visits":
                st.caption(f"{len(sub)} visit · {sub['CSP Code'].nunique()} CSP · avg score "
                           f"{sub['Visit Score'].mean():.0f} · score < {LOW_SCORE}: {int((sub['Visit Score'] < LOW_SCORE).sum())}"
                           " · 👇 Click a CSP to open its full history")
            picked = st.dataframe(v, hide_index=True, width="stretch", height=min(360, 40 + 35 * len(v)),
                                  key=f"{key}_{i}", on_select="rerun" if view == "visits" else "ignore",
                                  selection_mode="single-row",
                                  column_config={"Date": DATE_COL, "First": DATE_COL, "Latest": DATE_COL,
                                                 "Visit Date": st.column_config.DateColumn(format="DD MMM YYYY"),
                                                 "Days": st.column_config.NumberColumn(format="%d d"),
                                                 "Visit Score": st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                                                                format="%d")})
            if view == "visits" and picked.selection.rows:
                csp_history(str(v.iloc[picked.selection.rows[0]]["CSP Code"]))
    if len(counts) > limit:
        st.caption(f"+ {len(counts) - limit} more – use the filters on the left to see them")


@st.dialog("📍 Full CSP history", width="large")
def csp_history(code: str) -> None:
    st.markdown(f"<div class='box-title' style='font-size:1.25rem'>CSP {html.escape(code)}</div>", unsafe_allow_html=True)
    cv = visits[(visits["CSP Code"] == code) & (visits["Duplicate Row"] == "No")].sort_values("Visit Date")
    box_title("🗓 App visits", f"{len(cv)} visit(s) (including score 0)")
    if cv.empty:
        st.info("No app visits for this CSP.")
    else:
        st.dataframe(visit_view(cv), hide_index=True, width="stretch",
                     column_config={"Visit Date": st.column_config.DateColumn(format="DD MMM YYYY"),
                                    "Visit Score": st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                                                   format="%d")})
    cc = df[(df["CSP"] == code) & (df["Duplicate Flag"] != "Possible Duplicate")]
    box_title("📋 WhatsApp complaints", f"{len(cc)} complaint(s)")
    if cc.empty:
        st.info("No complaints for this CSP.")
    else:
        st.dataframe(complaint_view(cc)[["No.", "Date", "Problem", "Reported by", "Status", "App visit", "Message"]],
                     hide_index=True, width="stretch", column_config={"Date": DATE_COL})


def card_row(items: list[tuple]) -> None:
    """items: (card_html, key, popup_title, frame, kind). Each card gets a 'Dekho' button that opens the popup."""
    cols = st.columns(len(items), gap="small")
    for col, (card_html, key, title, frame, kind) in zip(cols, items, strict=True):
        with col:
            st.markdown(card_html, unsafe_allow_html=True)
            if st.button("View ▸", key=key, width="stretch", help=f"Open: {title}"):
                show_list(title, frame, kind)

# --- logo ----------------------------------------------------------------------------------------------
logo = PROJECT / BRAND["logo"]
# Official Eko logo (dashboard/assets/logo.png, transparent background); plain wordmark if the file is missing.
logo_html = ("<div class='logo'><img src='data:image/png;base64,"
             f"{base64.b64encode(logo.read_bytes()).decode()}' alt='eko'/><div class='sub'>KIOSK</div></div>"
             if logo.is_file() else "<div class='logo'><div class='eko'>eko</div><div class='sub'>KIOSK</div></div>")


# --- login ---------------------------------------------------------------------------------------------
def _expected_secret() -> tuple[str, str]:
    """('sha256', hex) when DASHBOARD_PASSWORD_SHA256 is set, ('plain', pw) for DASHBOARD_PASSWORD, else ('', '')."""
    hashed = os.environ.get("DASHBOARD_PASSWORD_SHA256", "").strip().lower()
    if hashed:
        return "sha256", hashed
    plain = os.environ.get("DASHBOARD_PASSWORD", "").strip()
    return ("plain", plain) if plain else ("", "")


def _sso_api() -> str:
    """DC Visit API base for single sign-on: DC_VISITS_SSO_API env, else settings.yaml `dc_visits_sso_api`. Empty = off."""
    api = os.environ.get("DC_VISITS_SSO_API", "").strip()
    if not api:
        try:
            cfg = yaml.safe_load((PROJECT / "config" / "settings.yaml").read_text(encoding="utf-8")) or {}
            api = str(cfg.get("dc_visits_sso_api") or "").strip()
        except Exception:
            api = ""
    return api.rstrip("/")


def _target_pct() -> int:
    try:
        cfg = yaml.safe_load((PROJECT / "config" / "settings.yaml").read_text(encoding="utf-8")) or {}
        return int(cfg.get("visit_target_percent") or 85)
    except Exception:
        return 85


TARGET_PCT = _target_pct()

# The hand-maintained Google Sheet behind the Calling Sheet -- same one the server-side DC sync job
# reads from. Read live (CSV export, no auth needed -- the sheet is shared "anyone with the link"), not
# via the server's own Calling Sheet.xlsx copy, which is only refreshed once a day and was found to
# disagree with this sheet by a meaningful margin.
CALLING_SHEET_GID_URL = ("https://docs.google.com/spreadsheets/d/1KHy7ejiUWZg9EQA0x4lm0axnVS5Hpiw1vLruc-0jSOg"
                         "/export?format=csv&gid=1807123739")


@st.cache_data(ttl=60, show_spinner=False)   # re-read the sheet at most once a minute, so edits show up quickly
def calling_sheet_totals() -> dict:
    """Total / assigned / not-assigned / active / inactive CSP counts, read live from the Google Sheet.
    Empty dict (all cards hidden) on any fetch/parse problem -- never a stale or made-up number."""
    try:
        with urllib.request.urlopen(CALLING_SHEET_GID_URL, timeout=20) as res:
            text = res.read().decode("utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(text)))
        headers = rows[1]
        dc_col = next(i for i, h in enumerate(headers) if h and "district coordinator" in h.lower())
        status_col = next(i for i, h in enumerate(headers) if h and "terminal status" in h.lower())
    except Exception:
        return {}
    total = assigned = active = inactive = 0
    for r in rows[2:]:
        if not r or not r[0].strip():
            continue
        total += 1
        dc = r[dc_col].strip() if dc_col < len(r) else ""
        if dc and dc != "TBA":
            assigned += 1
        status = r[status_col].strip() if status_col < len(r) else ""
        if status == "Active":
            active += 1
        elif status == "Inactive":
            inactive += 1
    return {"total": total, "assigned": assigned, "not_assigned": total - assigned,
            "active": active, "inactive": inactive,
            "read_at": pd.Timestamp.now(tz="Asia/Kolkata").strftime("%d %b, %H:%M")}


@st.cache_data(ttl=300, show_spinner=False)
def dc_targets(token: str) -> dict[str, int]:
    """DC name -> CSP count (Target), fetched live from the DC Visit dashboard's own
    /dashboard/overview API (assignments_by_dc) using the same admin token that got us into embedded
    mode -- no separate auth, no file to keep in sync. No token (opened outside the DC Visit dashboard)
    or any request error -> {} so the UI quietly falls back to Done-only."""
    api = _sso_api()
    if not api or not token:
        return {}
    today = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y-%m-%d")
    req = urllib.request.Request(f"{api}/dashboard/overview?date={today}",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            data = json.loads(res.read().decode())
    except Exception:
        return {}
    return {
        str(dc.get("dc_name", "")).strip(): int(dc.get("csp_count", 0))
        for dc in data.get("assignments_by_dc", [])
        if dc.get("dc_name") and dc.get("csp_count")
    }


@st.cache_data(ttl=300, show_spinner=False)
def csp_to_dc_name(token: str) -> dict[str, str]:
    """CSP Code -> DC name, fetched live from the DC Visit dashboard's own /dashboard/csps API.

    The SBI Visit App report only gives us each visit's raw app login ("DC User", e.g. "BC1A852773"),
    not a real name -- config/dc_users.csv (username -> name) was meant to fill that gap but was never
    set up on the server, so every visit shows "name not found". This sidesteps that file entirely: a
    visit's CSP Code is matched to whichever DC it's actually assigned to in the DC Visit App right now,
    the same authoritative source Target already comes from. No token or any request error -> {}."""
    api = _sso_api()
    if not api or not token:
        return {}
    req = urllib.request.Request(f"{api}/dashboard/csps",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            data = json.loads(res.read().decode())
    except Exception:
        return {}
    return {
        str(row["code"]).strip(): str(row["dc_name"]).strip()
        for row in data.get("items", [])
        if row.get("code") and row.get("dc_name")
    }


def _dc_visits_sso_ok(token: str) -> bool:
    """True when `token` is a live DC Visit dashboard login of an Admin or National Head.

    The DC Visit API answers /dashboard/overview only for those two roles, so HTTP 200 is the check.
    """
    api = _sso_api()
    if not api or not token or len(token) > 4096:
        return False
    today = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y-%m-%d")
    req = urllib.request.Request(f"{api}/dashboard/overview?date={today}",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            return res.status == 200
    except Exception:
        return False


def require_login() -> None:
    kind, secret = _expected_secret()
    if not kind or st.session_state.get("auth_ok"):
        return  # no password configured (local use) or already signed in
    # Opened inside the DC Visit dashboard: its login stands in for the password.
    sso = st.query_params.get("sso", "")
    if sso:
        del st.query_params["sso"]  # keep the token out of the address bar
        if _dc_visits_sso_ok(sso):
            st.session_state["auth_ok"] = True
            st.session_state["embedded"] = True
            st.session_state["sso_token"] = sso  # reused later to fetch DC-wise Target, no separate auth needed
            st.rerun()
    st.markdown("<div style='height:6vh'></div>", unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 1.25, 1])
    with mid, st.container(key="login_card"):
        st.markdown(
            f"<div class='login-hero'>{logo_html}"
            f"<div class='login-brand'>{html.escape(BRAND['company'])} <span class='since'>Since 2007</span></div>"
            "<div class='title-x'>CSP GPS <span class='gold'>Complaints</span></div>"
            "<div class='login-tag'>SBI CSP Visit app · failed visits, tracked and followed up</div></div>",
            unsafe_allow_html=True)
        with st.form("login", border=False):
            st.markdown("<div class='login-label'>🔒 Team login</div>", unsafe_allow_html=True)
            pw = st.text_input("Password", type="password", placeholder="Enter password",
                               label_visibility="collapsed")
            ok = st.form_submit_button("Open dashboard  →", width="stretch", key="login_btn")
        if ok:
            given = hashlib.sha256(pw.encode()).hexdigest() if kind == "sha256" else pw
            if hmac.compare_digest(given, secret):
                st.session_state["auth_ok"] = True
                st.rerun()
            st.error("Incorrect password. Please try again.")
        st.markdown("<div class='login-foot'>Internal use only · phone numbers hidden · data stays on Eko systems</div>",
                    unsafe_allow_html=True)
    st.stop()


require_login()
EMBEDDED = bool(st.session_state.get("embedded"))  # opened through the DC Visit dashboard (single sign-on)

# --- header --------------------------------------------------------------------------------------------
dirs = data_dirs()


def header(right: str) -> None:
    if EMBEDDED:
        # The DC Visit dashboard already shows the Eko header and login: keep only a slim title bar.
        st.markdown("""<div class='embed-top'><div class='embed-title'>SBI CSP Visit App
            <span class='embed-sub'>visits &amp; complaints</span></div></div>""", unsafe_allow_html=True)
        return
    st.markdown(f"""<div class='top'><div class='left'>{logo_html}<div class='divider'></div><div>
        <div class='title-x'>CSP GPS <span class='gold'>Complaints</span></div>
        <div class='small'>{html.escape(BRAND['company'])} <span class='since'>Since 2007</span></div>
        <div class='small'>CSP visits that failed in the SBI CSP Visit app</div>
        </div></div><div class='right'>{right}</div></div>""", unsafe_allow_html=True)
    sign_out_bar()


def sign_out_bar() -> None:
    """'Signed in' note + Sign out button under the header (only when a dashboard password is set)."""
    if not _expected_secret()[0]:
        return
    _, note, btn = st.columns([3, 2, 1.3], vertical_alignment="center")
    note.markdown("<div class='signed-in'>🔓 Team login · signed in</div>", unsafe_allow_html=True)
    if btn.button("⎋ Sign out", key="logout_btn", width="stretch"):
        st.session_state.clear()
        st.rerun()


UPLOADS_ON = uploads_enabled(os.environ)


def _rebuild() -> tuple[bool, str]:
    with st.spinner("Building report… (1–2 minutes)"):
        ok, tail = run_report(PROJECT)
    log_upload(PROJECT / "logs", [UploadResult("(rebuild)", ok, "report rebuilt" if ok else "report failed")])
    return ok, tail


def upload_box() -> None:
    """Sidebar box to add a WhatsApp export or SBI visit report and rebuild the report (CSP_UPLOADS=1)."""
    if not UPLOADS_ON:
        return
    with st.sidebar, st.container(border=True, key="upload_box"):
        st.markdown("### 📤 Add new data")
        st.caption("WhatsApp export (.zip / .txt) or SBI visit report (.xlsx / .xls). Max 10 MB.")
        files = st.file_uploader("Files", type=["zip", "txt", "xlsx", "xls", "csv"], accept_multiple_files=True,
                                 label_visibility="collapsed", key=f"up_{st.session_state.get('up_round', 0)}")
        if st.button("Upload & update", key="upload_btn", width="stretch", disabled=not files, type="primary"):
            results = [save_upload(f.name, f.getvalue(), PROJECT / "input") for f in files]
            log_upload(PROJECT / "logs", results)
            # rebuild for new files AND for files already there (an earlier upload may have saved them
            # without a successful report run)
            rebuild = any(r.ok or r.known for r in results)
            ok, tail = _rebuild() if rebuild else (False, "")
            st.session_state["upload_msgs"] = (
                [(r.ok or r.known, f"{r.name}: {r.message}") for r in results]
                + ([(ok, "Report updated ✅" if ok else "Report failed – see details below")] if rebuild else []))
            st.session_state["upload_tail"] = "" if ok else tail
            st.session_state["up_round"] = st.session_state.get("up_round", 0) + 1  # clears the picker
            st.rerun()
        if st.button("🔄 Rebuild report", key="rebuild_btn", width="stretch",
                     help="Rebuild the report from whatever files are on the server"):
            ok, tail = _rebuild()
            st.session_state["upload_msgs"] = [(ok, "Report updated ✅" if ok else "Report failed – see details below")]
            st.session_state["upload_tail"] = "" if ok else tail
            st.rerun()
        reports = uploaded_reports(PROJECT / "input")
        if reports:
            with st.expander("🗑 Remove a wrong file"):
                gone = st.selectbox("Visit report", reports, index=None, placeholder="Choose a file…",
                                    label_visibility="collapsed", key="remove_pick")
                if st.button("Remove this file", key="remove_btn", width="stretch", disabled=not gone):
                    r = remove_report(gone, PROJECT / "input")
                    log_upload(PROJECT / "logs", [UploadResult(r.name, r.ok, "removed: " + r.message)])
                    ok, tail = _rebuild() if r.ok else (False, "")
                    st.session_state["upload_msgs"] = [(r.ok, f"{r.name}: {r.message}")] + (
                        [(ok, "Report updated ✅" if ok else "Report failed – see details below")] if r.ok else [])
                    st.session_state["upload_tail"] = "" if ok else tail
                    st.rerun()
        for good, msg in st.session_state.get("upload_msgs", []):
            (st.success if good else st.warning)(msg)
        if st.session_state.get("upload_tail"):
            st.code(st.session_state["upload_tail"], language=None)


upload_box()

if not dirs:
    header("")
    st.info("No data yet. Add a WhatsApp export via '📤 Add new data' on the left"
            if UPLOADS_ON else "No data yet. Put the WhatsApp export in Downloads and double-click 'Update Report.bat'.")
    st.stop()

default = cli_data_dir()
by_name = {d.name: d for d in dirs}
names = list(by_name)
chosen = by_name[names[names.index(default.name) if default and default.name in names else 0]]
if len(names) > 1:
    with st.sidebar:
        chosen = by_name[st.selectbox("Data", names, index=names.index(chosen.name),
                                      help="output = real data · output_synthetic = test data")]

loaded_mtime = (chosen / "issues.csv").stat().st_mtime
df, visits, summary, brief = load(str(chosen), loaded_mtime)
locations = load_locations(str(chosen), loaded_mtime)


@st.fragment(run_every="60s")
def _watch_for_new_data() -> None:
    """Re-draw the whole dashboard as soon as a scheduled run writes new data (checked every minute)."""
    if (chosen / "issues.csv").stat().st_mtime != loaded_mtime:
        st.rerun()


_watch_for_new_data()
is_test = summary.get("data_source") == "SYNTHETIC TEST DATA"
start, end = summary.get("period_start") or "—", summary.get("period_end") or "—"
header(f"<span class='chip'>📅 {start} → {end}</span><br><span class='live'><span class='dot'></span>"
       f"Updated {str(summary.get('generated_at', '')).replace('T', ' ')[:16]} · "
       f"{'📤 updated via upload' if UPLOADS_ON else 'auto 10:00 &amp; 15:00'}</span>")
if is_test:
    st.markdown("<div class='test'>⚠ TEST DATA – these are not real complaints.</div>", unsafe_allow_html=True)
if df.empty:
    st.info("No GPS / location complaints found.")
    st.stop()

# --- filters ---------------------------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🔎 Filter")
    dmin, dmax = min(df["Message Date"]), max(df["Message Date"])
    dates = st.date_input("Complaint date", (dmin, dmax), min_value=dmin, max_value=dmax)
    f_chat = st.multiselect("Chat", sorted(df["Group/Chat"].unique()), placeholder="All chats",
                            help="The WhatsApp group or a DC's one-to-one chat the complaint came from")
    f_dc = st.multiselect("Reported by", sorted(df["Reported By"].unique()), placeholder="All DCs")
    f_problem = st.multiselect("Problem", [p for p in PROBLEM_NAMES.values() if p in set(df["Problem"])],
                               placeholder="All problems")
    f_area = st.multiselect("District", sorted(df["Area"].unique()), placeholder="All districts")
    show_dupes = st.checkbox("Show repeated reports", value=False,
                             help="Same complaint forwarded or reported again. Hidden so nothing is counted twice.")
    st.markdown("<div class='small-note'>Phone numbers are hidden. Data stays on this computer.</div>",
                unsafe_allow_html=True)

f = df.copy()
if isinstance(dates, (list, tuple)) and len(dates) == 2:
    f = f[(f["Message Date"] >= dates[0]) & (f["Message Date"] <= dates[1])]
for values, col in ((f_chat, "Group/Chat"), (f_dc, "Reported By"), (f_problem, "Problem"), (f_area, "Area")):
    if values:
        f = f[f[col].isin(values)]
if not show_dupes:
    f = f[f["Duplicate Flag"] != "Possible Duplicate"]
f = f.sort_values(["_rank", "Message Date"])

open_ = f["Status"].isin(["Pending", "Escalated"])

if EMBEDDED:
    # Inside the DC Visit dashboard, App Visits is the only thing shown -- relabelled "Overview" since
    # it's now the sole tab. The real Overview (complaint triage) and Complaints render into a hidden box.
    (tab_visits,) = st.tabs(["🏠 Overview"])
    tab_home = tab_agent = tab_list = tab_locations = tab_photos = st.container(key="embed_hidden")
    st.markdown("<style>.st-key-embed_hidden{display:none !important;}</style>", unsafe_allow_html=True)
else:
    tab_home, tab_agent, tab_list, tab_visits, tab_locations, tab_photos = st.tabs(
        ["🏠 Overview", "🤖 Agent", "📋 Complaints", "🗓 App Visits", "📍 CSP Locations", "🖼 Photos"])


# --- Overview -------------------------------------------------------------------------------------------------
with tab_home:
    # only the pending complaints: what still needs action, most urgent first
    pending = f[open_]
    solved = f[f["Status"].isin(["Solved", "Not a problem"])]
    card_row([
        (card("Total complaints", len(f), "pending + solved", "", "📨"),
         "kpi_total", f"📨 All complaints – {len(f)}", f, "complaints"),
        (card("Pending complaints", len(pending), "not solved yet", "orange", "⏳"),
         "kpi_pending", f"⏳ Pending – {len(pending)}", pending, "complaints"),
        (card("Solved", len(solved), "done / closed", "green", "✅"),
         "kpi_solved", f"✅ Solved – {len(solved)}", solved, "complaints"),
    ])
    with st.container(border=True):
        box_title(f"⏳ Pending complaints – {len(pending)}", "Most urgent first · full detail in the 📋 Complaints tab")
        if len(pending):
            color_of = {name: color for name, _, color in PRIORITIES}
            cards_html = []
            for _, r in pending.iterrows():
                days = "" if pd.isna(r["Days Pending"]) else f"pending {int(r['Days Pending'])} day(s)"
                cards_html.append(
                    f"<div class='cc' style='--c:{color_of.get(r['Priority'], PRIMARY)}'>"
                    f"<div><div class='csp'>{html.escape(r['CSP'])}</div><div class='id'>{html.escape(r['Record ID'])} · "
                    f"{r['Message Date']:%d %b}</div></div>"
                    f"<div><span class='prob'>{html.escape(r['Problem'])}</span>"
                    f"<div class='meta'>👤 {html.escape(r['Reported By'])} · 💬 {html.escape(r['Group/Chat'])}</div></div>"
                    f"<div><span class='days'>{html.escape(r['Priority'])}{' · ' + days if days else ''}</span>"
                    f"<div class='act'>{html.escape(r['Suggested Action'])}</div></div></div>")
            st.markdown("".join(cards_html), unsafe_allow_html=True)
        else:
            st.success("Nothing pending. 🎉")

# --- Complaints ------------------------------------------------------------------------------------------------
with tab_list:
    c1, c2 = st.columns([3, 2])
    q = c1.text_input("Search", placeholder="🔍 CSP ID, DC name, district, or any word…", label_visibility="collapsed")
    pick = c2.segmented_control("Priority", ["All"] + [n for n, _, _ in PRIORITIES], default="All",
                                label_visibility="collapsed")
    t = f
    if pick and pick != "All":
        t = t[t["Priority"] == pick]
    if q:
        t = t[t.astype(str).apply(lambda c: c.str.contains(q, case=False, regex=False)).any(axis=1)]
    view = pd.DataFrame({
        "Priority": t["Priority"], "No.": t["Record ID"], "Date": t["Message Date"], "Time": t["Message Time"].str[:5],
        "CSP": t["CSP"], "Problem": t["Problem"], "Reported by": t["Reported By"], "Chat": t["Group/Chat"],
        "Status": t["Status"], "Days": t["Days Pending"],
        "App visit": t["App Visit"].map(lambda d: f"✅ {d:%d %b}" if pd.notna(d) else "—"),
        "Next step": t["Next Step"], "What to do": t["Suggested Action"], "Message": t["Issue Description"],
        "District": t["Area"], "Distance (m)": t["Distance Mismatch (metres)"],
    })
    a, b, c = st.columns([4, 1, 1])
    a.markdown(f"**{len(view)} complaint(s)** · sorted by priority, oldest first")
    name = "TEST_csp_gps_complaints" if is_test else "csp_gps_complaints"
    b.download_button("⬇ Excel", to_excel(view), f"{name}.xlsx", width="stretch",
                      mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    c.download_button("⬇ CSV", view.to_csv(index=False).encode("utf-8-sig"), f"{name}.csv", "text/csv", width="stretch")
    st.dataframe(view, hide_index=True, height=520, width="stretch",
                 column_config={"Date": DATE_COL, "Days": st.column_config.NumberColumn(format="%d d"),
                                "Distance (m)": st.column_config.NumberColumn(format="%d m"),
                                "Message": st.column_config.TextColumn(width="large"),
                                "What to do": st.column_config.TextColumn(width="medium")})
    st.caption("App visit = the same CSP later appears in the SBI CSP Visit App report. Empty distance = not mentioned.")

    check = t[t["Needs Verification"] == "Yes"]
    with st.expander(f"⚠ {len(check)} complaint(s) to double-check in WhatsApp"):
        st.dataframe(pd.DataFrame({"No.": check["Record ID"], "Date": check["Message Date"], "CSP": check["CSP"],
                                   "Reported by": check["Reported By"], "What to check": check["Verification Reasons"]}),
                     hide_index=True, width="stretch", column_config={"Date": DATE_COL})

# --- App Visits ------------------------------------------------------------------------------------------------
with tab_visits:
    if visits.empty:
        st.info("No visit report yet. Put the SBI CSP Visit App report (\"Visit report ... .xlsx\") in Downloads "
                "and run 'Update Report.bat'.")
    else:
        once = visits[visits["Duplicate Row"] == "No"]
        months = monthly_summary(visits)
        month_name = {m: pd.Period(m).strftime("%B %Y") for m in months["Month"]}
        # the key carries the newest month, so when a new month's report arrives the page jumps to it
        month = st.pills("Month", list(months["Month"]), default=months["Month"].iloc[0],
                         key=f"visit_month_{months['Month'].iloc[0]}",
                         format_func=lambda m: f"📅 {month_name[m]}",
                         help="Pick a month, everything below will show that month's data")
        month = month or months["Month"].iloc[0]
        once = once[visit_month(once) == month]
        u, zero = once[once["Visit Done"] != "No"], once[once["Visit Done"] == "No"]  # score 0 = not completed
        vmin, vmax = min(once["Visit Date"]), max(once["Visit Date"])
        st.markdown(
            f"<div class='today quiet'><div class='today-h'>📅 {month_name[month]} · SBI CSP Visit App report: "
            f"{vmin:%d %b} – {vmax:%d %b %Y}</div>"
            f"<div class='small-note'>Each CSP is counted once (even if visited on 2 days, it counts as 1) · "
            f"score 0 = visit not completed, shown separately</div></div>",
            unsafe_allow_html=True)
        vdates = st.date_input("Visit date", (vmin, vmax), min_value=vmin, max_value=vmax, key=f"visit_dates_{month}",
                               help="Show only visits made between these dates")
        if isinstance(vdates, (list, tuple)) and len(vdates) == 2:
            u = u[(u["Visit Date"] >= vdates[0]) & (u["Visit Date"] <= vdates[1])]
            zero = zero[(zero["Visit Date"] >= vdates[0]) & (zero["Visit Date"] <= vdates[1])]
        # each CSP once (its latest completed visit); score 0 only for CSPs with no completed visit at all
        u_all = u  # every completed visit once: a DC's own work (a CSP visited by two DCs counts for both)
        u = u.sort_values("Visit Date").drop_duplicates("CSP Code", keep="last")
        zero = (zero[~zero["CSP Code"].isin(set(once.loc[once["Visit Done"] != "No", "CSP Code"]))]
                .sort_values("Visit Date").drop_duplicates("CSP Code", keep="last"))
        if u.empty and zero.empty:
            st.info("No app visits in this date range.")
            st.stop()
        period = f"{min(u['Visit Date']):%d %b} – {max(u['Visit Date']):%d %b %Y}" if len(u) else "—"
        low = u[u["Visit Score"] < LOW_SCORE]
        sso_token = st.session_state.get("sso_token", "")

        va_done, va_notdone, va_dcwise = st.tabs([
            f"✅ Visit Done ({len(u_all)})", f"📍 Not Done (Lat/Long) ({len(zero)})", "🎯 DC-wise Target vs Done",
        ])

        # --- sub-tab 1: Visit Done (everything that was here before, unchanged) -----------------------------
        with va_done:
            card_row([
                (card("Visits done", len(u_all), f"{len(u)} distinct CSPs · {period}", "", "📲"), "kpi_v_all",
                 f"📲 Visits done – {len(u_all)} visits · {len(u)} distinct CSPs", u_all, "visits"),
                (card("DCs (app users)", u["DC User"].nunique(), "made these visits", "", "👥"),
                 "kpi_v_dc", f"👥 DCs – {u['DC User'].nunique()}", u, "dc"),
                (card("Avg visit score", f"{u['Visit Score'].mean():.0f}" if len(u) else "—", "out of 100", "orange", "⭐"),
                 "kpi_v_score", "⭐ All visits by score (lowest first)", u.sort_values("Visit Score"), "visits"),
                (card(f"Low score (<{LOW_SCORE})", len(low), "need a look", "orange", "⚠️"),
                 "kpi_v_low", f"⚠️ Low-score visits – {len(low)}", low.sort_values("Visit Score"), "visits"),
            ])

            with st.container(border=True):
                box_title("📅 Monthly Compare", "This month vs last month · older months in the expander below")

                def _delta_chip(now, before, higher_is_better: bool = True) -> str:
                    if pd.isna(before) or pd.isna(now) or now == before:
                        return ""
                    up = now > before
                    good = up if higher_is_better else not up
                    cls = "up" if good else "down"
                    arrow = "▲" if up else "▼"
                    return f"<span class='cmp-delta {cls}'>{arrow} {abs(now - before):.0f}</span>"

                if len(months) >= 2:
                    m0, m1 = months.iloc[0], months.iloc[1]
                    rows = [
                        ("Visits", m0["Visits"], m1["Visits"], True),
                        ("Distinct CSPs", m0["CSPs"], m1["CSPs"], True),
                        ("DCs who visited", m0["DCs"], m1["DCs"], True),
                        ("Average score", m0["Avg Score"], m1["Avg Score"], True),
                        (f"Score below {LOW_SCORE}", m0["Low Score"], m1["Low Score"], False),
                    ]
                    rows_html = "".join(
                        f"<div class='cmp-row'><div class='cmp-label'>{label}</div>"
                        f"<div class='cmp-val new'>{v0:g}{'' if pd.isna(v0) else ' ' + _delta_chip(v0, v1, better)}</div>"
                        f"<div class='cmp-val'>{v1:g}</div></div>"
                        for label, v0, v1, better in rows)
                    st.markdown(
                        "<div class='cmp'>"
                        "<div class='cmp-h'></div>"
                        f"<div class='cmp-h new'>{month_name[m0['Month']]}<span>{m0['From']:%d %b} – {m0['To']:%d %b}</span></div>"
                        f"<div class='cmp-h'>{month_name[m1['Month']]}<span>{m1['From']:%d %b} – {m1['To']:%d %b}</span></div>"
                        f"{rows_html}</div>", unsafe_allow_html=True)
                else:
                    m0 = months.iloc[0]
                    st.markdown(
                        f"<div class='cmp'><div class='cmp-h'></div><div class='cmp-h new'>{month_name[m0['Month']]}"
                        f"<span>{m0['From']:%d %b} – {m0['To']:%d %b}</span></div><div class='cmp-h'>—</div>"
                        + "".join(
                            f"<div class='cmp-row'><div class='cmp-label'>{label}</div>"
                            f"<div class='cmp-val new'>{v:g}</div><div class='cmp-val'>—</div></div>"
                            for label, v in [("Visits", m0["Visits"]), ("Distinct CSPs", m0["CSPs"]),
                                             ("DCs who visited", m0["DCs"]),
                                             ("Average score", m0["Avg Score"]),
                                             (f"Score below {LOW_SCORE}", m0["Low Score"])])
                        + "</div>", unsafe_allow_html=True)

                if len(months) > 2:
                    with st.expander(f"Older months ({len(months) - 2} more)"):
                        st.dataframe(pd.DataFrame({
                            "Month": months["Month"].iloc[2:].map(month_name),
                            "Period": [f"{a:%d %b} – {b:%d %b}"
                                       for a, b in zip(months["From"].iloc[2:], months["To"].iloc[2:], strict=True)],
                            "Visits": months["Visits"].iloc[2:], "Distinct CSPs": months["CSPs"].iloc[2:],
                            "DCs who visited": months["DCs"].iloc[2:], "Average score": months["Avg Score"].iloc[2:],
                            f"Score below {LOW_SCORE}": months["Low Score"].iloc[2:],
                        }), hide_index=True, width="stretch")
                if len(months) == 1:
                    st.caption("Only one month of data so far. As soon as next month's visit report arrives, it "
                               "will move to the top and this month will move down.")
                elif months["To"].iloc[0].day < 28:
                    st.caption(f"{month_name[months['Month'].iloc[0]]} is still in progress "
                               f"(data till {months['To'].iloc[0]:%d %b}), so it will show less than a full "
                               f"previous month.")

            if len(u):
                with st.container(border=True):
                    box_title("📅 Date-wise app visits",
                              "Left: daily total · click a date to see that day's visits on the right")
                    daily = (u.groupby("Visit Date")
                             .agg(Visits=("CSP Code", "count"), DCs=("DC User", "nunique"),
                                  Avg_score=("Visit Score", "mean"),
                                  Low=("Visit Score", lambda x: int((x < LOW_SCORE).sum())))
                             .sort_index(ascending=False).reset_index())
                    dl, dr = st.columns([5, 7], gap="medium")
                    with dl:
                        day_pick = st.dataframe(
                            daily.rename(columns={"Visit Date": "Date", "Avg_score": "Avg score",
                                                   "Low": f"< {LOW_SCORE}"}),
                            hide_index=True, width="stretch", height=420, key="vday_table", on_select="rerun",
                            selection_mode="single-row",
                            column_config={"Date": st.column_config.DateColumn(format="ddd, DD MMM"),
                                           "Avg score": st.column_config.NumberColumn(format="%.0f")})
                    rows = day_pick.selection.rows
                    day = daily.iloc[rows[0] if rows else 0]["Visit Date"]
                    with dr:
                        dv = u[u["Visit Date"] == day]
                        st.markdown(f"<div class='box-title' style='font-size:1rem'>{day:%A, %d %b %Y} · "
                                    f"{len(dv)} visit</div>"
                                    "<div class='small-note'>👇 Click a CSP to open its full history</div>",
                                    unsafe_allow_html=True)
                        vv = visit_view(dv)[["CSP Code", "Circle", "DC User", "DC Name", "Visit Score"]]
                        csp_pick = st.dataframe(vv, hide_index=True, width="stretch", height=380, key="vday_visits",
                                                on_select="rerun", selection_mode="single-row",
                                                column_config={"Visit Score": st.column_config.ProgressColumn(
                                                    min_value=0, max_value=100, format="%d")})
                        if csp_pick.selection.rows:
                            csp_history(str(vv.iloc[csp_pick.selection.rows[0]]["CSP Code"]))

                if not EMBEDDED:
                    with st.container(border=True):
                        box_title("🔗 CSPs with complaints – did an app visit happen afterwards?",
                                  "Matches each complaint's CSP ID with the app's visit report")
                        cmp_ = f[f["CSP"] != NOT_MENTIONED].drop_duplicates("CSP")
                        in_period = cmp_[cmp_["Message Date"] <= max(u["Visit Date"])]
                        done = in_period[in_period["App Visit"].notna()]
                        not_done = in_period[in_period["App Visit"].isna()]
                        st.markdown(
                            f"<div class='split'><div class='yes'>✅ <b>App visit happened</b>"
                            f"<div class='big' style='color:{FOREST}'>{len(done)}</div>"
                            f"<div class='small-note'>CSPs visited in the app after the complaint</div></div>"
                            f"<div class='no'>❌ <b>No app visit shown</b>"
                            f"<div class='big' style='color:{RED}'>{len(not_done)}</div>"
                            f"<div class='small-note'>not in the app report till {max(u['Visit Date']):%d %b} – "
                            f"likely still failing</div></div></div>", unsafe_allow_html=True)
                        link = pd.concat([not_done, done]).assign(
                            Visit=lambda d: d["App Visit"].map(lambda x: f"✅ {x:%d %b}" if pd.notna(x) else "❌ Not in app"))
                        st.dataframe(pd.DataFrame({
                            "CSP": link["CSP"], "Complaint date": link["Message Date"], "Problem": link["Problem"],
                            "Reported by": link["Reported By"], "App visit": link["Visit"], "Priority": link["Priority"],
                        }), hide_index=True, width="stretch", height=min(380, 38 + 35 * len(link)),
                            column_config={"Complaint date": DATE_COL})

                c1, c2 = st.columns(2, gap="medium")
                with c1, st.container(border=True):
                    box_title("🏢 Circle-wise visits", "SBI circle of the CSP")
                    drill(u, u["Circle"], "blue", view="visits", key="vcircle")
                with c2, st.container(border=True):
                    box_title("⭐ Visit score", "Visits in each score band")
                    bands = pd.cut(u["Visit Score"], [-1, 49, LOW_SCORE - 1, 89, 100],
                                   labels=["0–49", f"50–{LOW_SCORE - 1}", f"{LOW_SCORE}–89", "90–100"])
                    drill(u, bands.astype(str), "green", view="visits", key="vband",
                          order=["90–100", f"{LOW_SCORE}–89", f"50–{LOW_SCORE - 1}", "0–49"])
                    if len(low):
                        st.caption(f"Low-score visits (<{LOW_SCORE}): "
                                   + ", ".join(sorted(low["CSP Code"].astype(str))[:12])
                                   + (" …" if len(low) > 12 else ""))

                if not EMBEDDED:
                    with st.container(border=True):
                        box_title("📋 Saare app visits", "From the SBI CSP Visit App report")
                        vq = st.text_input("Search visits", placeholder="🔍 CSP code, circle, DC user…",
                                           label_visibility="collapsed")
                        vt = visits if not vq else visits[visits.astype(str).apply(
                            lambda c: c.str.contains(vq, case=False, regex=False)).any(axis=1)]
                        vview = vt[["CSP Code", "Visit Date", "Circle", "Branch Code", "DC User", "DC Name",
                                    "Visit Score", "Visit Done", "Compliance Completed", "Closures Completed",
                                    "Duplicate Row"]]
                        st.dataframe(vview, hide_index=True, width="stretch", height=420,
                                     column_config={"Visit Date": st.column_config.DateColumn(format="DD MMM YYYY"),
                                                    "Visit Score": st.column_config.ProgressColumn(
                                                        min_value=0, max_value=100, format="%d")})
                        st.download_button("⬇ Visits Excel", to_excel(vview, "App Visits"), "csp_app_visits.xlsx",
                                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        # --- sub-tab 2: visits the app recorded but did not count (lat/long too far from the CSP) -------------
        with va_notdone:
            card_row([
                (card("Not done (lat/long)", len(zero), "recorded in app, not completed", "red", "⛔"),
                 "kpi_v_zero", f"⛔ Score 0 visits – {len(zero)} (not counted)", zero, "visits"),
            ])
            with st.container(border=True):
                box_title("📍 CSPs where the visit wasn't completed",
                          "The DC opened the CSP in the app, but the location was too far from the CSP's "
                          "address (score 0) — the visit wasn't counted")
                if zero.empty:
                    st.success("No such visits this month. 🎉")
                else:
                    zview = visit_view(zero)[["CSP Code", "Visit Date", "Circle", "DC User", "DC Name", "Visit Score"]]
                    st.dataframe(zview, hide_index=True, width="stretch", height=min(420, 38 + 35 * len(zview)),
                                 column_config={"Visit Date": st.column_config.DateColumn(format="DD MMM YYYY")})
                    st.download_button("⬇ Excel", to_excel(zview, "Not Done"), "csp_visits_not_done.xlsx",
                                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        # --- sub-tab 3: DC-wise target vs done. "Done" is this report's real visit count; "Target" is the
        # live CSP count per DC straight from the DC Visit dashboard's own API -- never a made-up number. ------
        with va_dcwise:
            targets = dc_targets(sso_token)
            box_title("🎯 DC-wise Target vs Done",
                      "Target = how many CSPs are assigned to that DC per the DC Visit App (live) · "
                      "Done = how many distinct CSPs were visited this month in the CSP Visit App"
                      if targets else
                      "Target isn't available yet (not signed in via the DC Visit App) — showing 'Done' only. "
                      "This only shows up when opened from inside the DC Visit App.")
            sheet_totals = calling_sheet_totals()
            if sheet_totals:
                with st.container(border=True):
                    head, btn = st.columns([5, 1], vertical_alignment="center")
                    with head:
                        box_title("📋 Calling Sheet (all CSPs)",
                                  f"Live from the Google Sheet · re-read every minute · last read {sheet_totals['read_at']}")
                    if btn.button("🔄 Refresh", key="calling_refresh", width="stretch",
                                  help="Read the Google Sheet again right now"):
                        calling_sheet_totals.clear()
                        st.rerun()
                    snap_cols = st.columns(4, gap="small")
                    for col, card_html in zip(snap_cols, [
                        card("Total CSPs", sheet_totals["total"], "in the Calling Sheet", "", "📋"),
                        card("Not assigned", sheet_totals["not_assigned"], "no DC yet (TBA)", "red", "🔴"),
                        card("Active", sheet_totals["active"], "terminal status: active", "green", "✅"),
                        card("Inactive", sheet_totals["inactive"], "terminal status: inactive", "red", "⛔"),
                    ], strict=True):
                        with col:
                            st.markdown(card_html, unsafe_allow_html=True)

            if u_all.empty:
                st.info("No visits this month.")
            else:
                # Credit each visit to the DC who actually made it, straight from the SBI report's own
                # "DC Name" column (username -> name via config/dc_users.csv) -- not the DC Visit App's
                # live CSP assignment, which only says who owns the CSP *today* and moves a visit to a
                # different DC entirely if the CSP has since been reassigned. SBI's own data is the
                # source of truth here; a name not yet in config/dc_users.csv shows as "Not Available".
                real_dc = u_all["DC Name"]
                done_by_dc = u_all.assign(_dc=real_dc).groupby("_dc")["CSP Code"].nunique()
                # Target still comes from the DC Visit App, which may spell the same person's name
                # differently (e.g. "Anil Sharma" there, "Anil Kumar" in the SBI report) -- this alias
                # (config/dc_users.csv's target_alias column) is only to look up the right Target number,
                # never to change who a visit is credited to.
                alias_of = load_target_alias_map(PROJECT / "config" / "dc_users.csv")

                def target_for(name: str) -> int | None:
                    return targets.get(alias_of.get(name, name))

                # Only DCs the SBI report itself knows about (config/dc_users.csv) -- a DC Visit App
                # entry with no SBI counterpart (e.g. not yet given a visit account) is left out rather
                # than shown as a stray, Target-only, always-0 row.
                dc_names = [d for d in (set(alias_of.keys()) | set(done_by_dc.index)) if d]

                # Last month's done count per DC, for the "vs last month" column -- same logic as "Done" above,
                # just against the previous month's data instead of the one currently picked above.
                month_list = list(months["Month"])
                prev_idx = month_list.index(month) + 1 if month in month_list else -1
                prev_done_by_dc: pd.Series = pd.Series(dtype=int)
                if 0 <= prev_idx < len(month_list):
                    prev_once = visits[(visits["Duplicate Row"] == "No") & (visit_month(visits) == month_list[prev_idx])]
                    prev_u = prev_once[prev_once["Visit Done"] != "No"]
                    prev_done_by_dc = prev_u.assign(_dc=prev_u["DC Name"]).groupby("_dc")["CSP Code"].nunique()

                def _rank_key(name: str) -> tuple[int, float]:
                    done = int(done_by_dc.get(name, 0))
                    target = target_for(name)
                    # Group 0 (has a Target) always sorts above group 1 (no Target yet) -- within a
                    # group, highest % (or highest Done, for group 1) first.
                    return (0, -(done / target)) if target else (1, -done)

                dc_names.sort(key=_rank_key)

                if targets:
                    assigned_target = sum(target_for(dc) or 0 for dc in dc_names)
                    # Every visit this month counts here, whether or not its CSP is currently matched to a
                    # DC (matches the "Visit Done" tab's own total) -- the leaderboard below only shows the
                    # per-DC breakdown for the ones that ARE matched.
                    total_done = len(u_all)
                    # Target = every CSP in the Calling Sheet, assigned to a DC or not -- an unassigned CSP
                    # still needs a visit, it just doesn't show up under any one DC in the leaderboard below.
                    # Falls back to the DC Visit App's own assigned total if the Calling Sheet can't be
                    # reached right now.
                    all_csps_total = sheet_totals.get("total") or assigned_target
                    overall_pct = round(total_done / all_csps_total * 100) if all_csps_total else 0
                    cols = st.columns(3, gap="small")
                    for col, card_html in zip(cols, [
                        card("Total CSPs (Target)", all_csps_total, "all CSPs, assigned or not", "", "🎯"),
                        card("Total Visited (Done)", total_done, "distinct CSPs visited this month", "green", "✅"),
                        card("Overall %", f"{overall_pct}%", f"of {all_csps_total} total CSPs · "
                             f"vs {TARGET_PCT}% SBI guideline", "green" if overall_pct >= TARGET_PCT else "red", "📊"),
                    ], strict=True):
                        with col:
                            st.markdown(card_html, unsafe_allow_html=True)

                with st.container(border=True):
                    box_title("🏆 Leaderboard", f"Ranked by % of target completed · dashed line = SBI's {TARGET_PCT}% guideline"
                              if targets else "Ranked by visits done · Target not available")
                    rows_html = []
                    for rank, dc in enumerate(dc_names, start=1):
                        done = int(done_by_dc.get(dc, 0))
                        target = target_for(dc)
                        initial = html.escape(dc[:1].upper())
                        name_html = (f"<span class='dcrank'>{rank}</span><span class='dcavatar'>{initial}</span>"
                                     f"{html.escape(dc)}")
                        prev_done = int(prev_done_by_dc.get(dc, 0))
                        trend = (f" <span class='dctrend {'up' if done >= prev_done else 'down'}'>"
                                 f"{'▲' if done >= prev_done else '▼'} {abs(done - prev_done)} vs last month</span>"
                                 if not prev_done_by_dc.empty else "")
                        if target:
                            pct_exact = done / target * 100
                            pct = min(100, round(pct_exact))
                            tone = "ok" if pct_exact >= TARGET_PCT else "low"
                            fill_cls = "" if tone == "ok" else "below"
                            pill = f"<span class='dcpill {tone}'>{'✓ On target' if tone == 'ok' else '⚠ Behind'}</span>"
                            rows_html.append(
                                f"<div class='dcrow'><div class='dcname'>{name_html}</div>"
                                f"<div class='dcbar'><div class='dcbar-fill {fill_cls}' style='width:{pct}%'></div>"
                                f"<div class='dcbar-mark'></div></div>"
                                f"<div class='dcnums'><b>{done}</b> / {target} CSP{trend}</div>"
                                f"<div class='dcpct {tone}'>{round(pct_exact)}%</div>{pill}</div>")
                        else:
                            rows_html.append(
                                f"<div class='dcrow'><div class='dcname'>{name_html}</div>"
                                f"<div class='dcbar'><div class='dcbar-fill' style='width:0%'></div></div>"
                                f"<div class='dcnums'><b>{done}</b> visits · target N/A{trend}</div>"
                                f"<div class='dcpct'>—</div></div>")
                    st.markdown("".join(rows_html), unsafe_allow_html=True)

                with st.container(border=True):
                    box_title("📋 Visit details per DC", "Click a DC to see every CSP they visited this month")
                    drill(u_all, real_dc, "orange", view="visits", limit=20, key="vdc")


# --- CSP Locations ----------------------------------------------------------------------------------------------
LOCATION_VIEW = ["CSP Code", "CSP Name", "Number", "Latitude", "Longitude", "Map", "Received (IST)", "Complaints",
                 "Pending Complaints", "Last App Visit", "Location Check", "Reply"]
LOCATION_COLS = {"Map": st.column_config.LinkColumn("Map", display_text="📍 Open"),
                 "Latitude": st.column_config.NumberColumn(format="%.6f"),
                 "Longitude": st.column_config.NumberColumn(format="%.6f")}

with tab_locations:
    if locations.empty:
        st.info("No CSP location list yet. Add the CSP location Excel / CSV via '📤 Add new data' on the left "
                "(columns: CSP Code, Latitude, Longitude).")
    else:
        st.markdown(
            "<div class='today quiet'><div class='today-h'>📍 CSPs that sent their location (lat, long)</div>"
            "<div class='small-note'>Each CSP once (latest) · matched with complaints and SBI app visits · "
            "📍 Open opens Google Maps · phone numbers hidden</div></div>", unsafe_allow_html=True)
        check = locations[locations["Location Check"] != "OK"]
        with_complaint = locations[locations["Complaints"] > 0]
        visited = locations[locations["Last App Visit"] != ""]
        card_row([
            (card("CSPs with location", len(locations), "has lat / long", "", "📍"),
             "kpi_l_all", f"📍 CSP locations – {len(locations)}", location_view(locations), "locations"),
            (card("With complaints", len(with_complaint), "these CSPs have a complaint", "orange", "📨"),
             "kpi_l_cmp", f"📨 CSPs with complaints – {len(with_complaint)}", location_view(with_complaint), "locations"),
            (card("App visit done", len(visited), "visit shown in SBI app", "green", "✅"),
             "kpi_l_vis", f"✅ App visit done – {len(visited)}", location_view(visited), "locations"),
            (card("Needs check", len(check), "location outside India / missing", "red", "⚠️"),
             "kpi_l_chk", f"⚠️ Location check – {len(check)}", location_view(check), "locations"),
        ])
        with st.container(border=True):
            box_title("📋 All CSP locations", "Search: CSP code, name or place")
            lq = st.text_input("Search locations", placeholder="🔍 CSP code, name…", label_visibility="collapsed")
            lt = locations if not lq else locations[locations.astype(str).apply(
                lambda c: c.str.contains(lq, case=False, regex=False)).any(axis=1)]
            st.dataframe(location_view(lt), hide_index=True, width="stretch", height=min(620, 40 + 35 * len(lt)),
                         column_config=LOCATION_COLS)
            st.download_button("⬇ Locations Excel", to_excel(location_view(lt).drop(columns="Map"), "CSP Locations"),
                               "csp_locations.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# --- Agent ------------------------------------------------------------------------------------------------------
with tab_agent:
    if not brief:
        st.info("Agent brief hasn't been generated yet. Run 'Update Report.bat' or wait for the 10:00 / 15:00 run.")
    else:
        c = brief["counts"]
        st.markdown(
            f"<div class='today quiet'><div class='today-h'>🤖 Agent ran at "
            f"{brief['generated_at'].replace('T', ' ')[:16]}</div><div class='small-note'>Read WhatsApp and app "
            f"visit reports, updated complaints, closed the ones already resolved, and prepared messages for who "
            f"to send what. <b>The agent never sends anything itself</b> – check the messages and send them "
            f"yourself.</div></div>", unsafe_allow_html=True)
        st.markdown("<div class='cards'>" + "".join([
            card("Auto-closed", c["auto_closed"], "app visit recorded, so closed", "green", "🤖"),
            card("Closed", c["closed_since_last_run"], "since last update", "green", "✅"),
            card("New complaints", c["new"], "since last update", "orange", "🆕"),
            card("Now escalating", c["newly_escalate"], "just crossed 5 days", "red", "🚨"),
            card("Messages ready", c["drafts"], "copy and send", "purple", "📨"),
        ]) + "</div>", unsafe_allow_html=True)

        def brief_table(rows: list[dict], empty: str) -> None:
            if not rows:
                st.markdown(f"<div class='small-note'>{empty}</div>", unsafe_allow_html=True)
                return
            t = pd.DataFrame(rows).rename(columns={"id": "No.", "date": "Date", "csp": "CSP", "problem": "Problem",
                                                   "by": "Reported by", "evidence": "Why / evidence"})
            st.dataframe(t, hide_index=True, width="stretch", height=min(320, 40 + 35 * len(t)),
                         column_config={"Why / evidence": st.column_config.TextColumn(width="large")})

        a1, a2 = st.columns(2, gap="medium")
        with a1, st.container(border=True):
            box_title("🤖 Auto-closed by the agent", "A visit showed up in the SBI CSP Visit App after the complaint")
            brief_table(brief["auto_closed"], "No complaint has been auto-closed yet.")
        with a2, st.container(border=True):
            box_title("🆕 New complaints", "Added since the last update")
            brief_table(brief["new"], "No new complaints since the last update.")

        with st.container(border=True):
            box_title("📨 Messages ready to send",
                      "Each message has a copy button in the corner – paste it into WhatsApp and send")
            for d in brief["drafts"]:
                st.markdown(f"<div style='margin-top:10px'><b>To {html.escape(d['to'])}</b> "
                            f"<span class='small-note'>· {html.escape(d['why'])}</span></div>", unsafe_allow_html=True)
                st.code(d["message"], language=None, wrap_lines=True)

# --- Photos ----------------------------------------------------------------------------------------------------
with tab_photos:
    with_photo = f[f["Evidence Paths"] != ""]
    if with_photo.empty:
        st.info("These complaints don't have photos. Export WhatsApp with 'Include media' for them to show up here.")
    else:
        options = (with_photo["Record ID"] + " · " + with_photo["CSP"] + " · " + with_photo["Problem"]).tolist()
        rec = with_photo.iloc[options.index(st.selectbox("Choose a complaint", options))]
        c1, c2 = st.columns([1, 1.2], gap="large")
        with c1:
            for rel in rec["Evidence Paths"].split("; "):
                p = evidence_file(chosen, rel)
                if p:
                    st.image(str(p), caption=Path(rel).name, width="stretch")
                else:
                    st.warning(f"Photo not found: {Path(rel).name}")
        with c2, st.container(border=True):
            dist = rec["Distance Mismatch (metres)"]
            rows = [("Priority", rec["Priority"]), ("Date", f"{rec['Message Date']:%d %b %Y}, {rec['Message Time'][:5]}"),
                    ("Chat", rec["Group/Chat"]), ("Reported by", rec["Reported By"]),
                    ("CSP", f"{rec['CSP']} – {rec['CSP Name'].replace(NA, 'name not mentioned')}"),
                    ("Problem", rec["Problem"]), ("Distance", "not mentioned" if pd.isna(dist) else f"{dist:,.0f} m"),
                    ("Status", rec["Status"]), ("What to do", rec["Suggested Action"])]
            st.markdown("".join(f"<div class='row'><div class='k'>{k}</div><div class='v'>{html.escape(str(v))}</div></div>"
                                for k, v in rows), unsafe_allow_html=True)
            st.markdown("**Message**")
            st.info(rec["Issue Description"])

with st.expander("ℹ About this data"):
    st.write(f"WhatsApp messages read: {summary.get('messages_parsed', 0)} · App visit rows: {summary.get('visit_rows', 0)} · "
             f"Files that could not be read: {len(summary.get('files_failed', []))}")
    for fail in summary.get("files_failed", []):
        st.write(f"⚠ {fail['file']}: {fail['error']}")
    st.write("Phone numbers are hidden. All data stays on this computer. The Excel report has every detail.")

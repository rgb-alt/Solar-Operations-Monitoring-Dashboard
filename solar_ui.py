"""Theme tokens, CSS, icons and reusable components for the control centre.

Two themes share one set of tokens. Every colour used by the CSS, the Plotly
charts and the map comes from the active token set, so switching theme changes
the whole app consistently.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from solar_data import STATUS_COLORS

# Status and series colours are the same in both themes.
ACCENT = "#22c55e"
CYAN = "#38bdf8"
AMBER = "#facc15"
RED = "#ef4444"
PALETTE = [ACCENT, CYAN, AMBER, "#a78bfa", "#f472b6", "#fb923c"]
MUTED = "#8ea3b8"  # kept for backwards compatibility with existing imports

DARK = {
    "name": "Dark",
    "plotly": "plotly_dark",
    "bg": "#0a1017",
    "bg2": "#101a25",
    "panel": "#111b26",
    "panel2": "#152230",
    "line": "#263647",
    "ink": "#e3e9ef",
    "ink_strong": "#f3f6f9",
    "muted": "#94a3b3",
    "label": "#b4c1ce",
    "sidebar": "#0d151e",
    "input": "#0c1620",
    "accent_text": "#4ade80",
    "cyan_text": "#7dd3fc",
    "amber_text": "#fcd34d",
    "red_text": "#fca5a5",
    "shadow": "none",
    "grid": "#1c2b3b",
    "plot_font": "#c3cfdb",
    "tooltip_bg": "#111b26",
    "map_bg": [7, 13, 20],
    "map_outline_fill": [16, 52, 70, 200],
    "map_outline_line": [56, 189, 248, 150],
    "map_grid_glow": [56, 189, 248, 60],
    "map_grid_core": [186, 230, 253, 220],
    "map_marker_stroke": [255, 255, 255, 235],
    "map_label_text": [230, 238, 246, 255],
    "map_label_outline": [7, 13, 20, 255],
    "map_region_text": [120, 144, 166, 170],
}

LIGHT = {
    "name": "Light",
    "plotly": "plotly_white",
    "bg": "#f1f5f9",
    "bg2": "#e2ecf6",
    "panel": "#ffffff",
    "panel2": "#f8fbfd",
    "line": "#d3dee9",
    "ink": "#13263a",
    "ink_strong": "#07121c",
    "muted": "#5b6f84",
    "label": "#34495e",
    "sidebar": "#ffffff",
    "input": "#ffffff",
    "accent_text": "#15803d",
    "cyan_text": "#0369a1",
    "amber_text": "#a16207",
    "red_text": "#b91c1c",
    "shadow": "none",
    "grid": "#e1e9f1",
    "plot_font": "#243b50",
    "tooltip_bg": "#ffffff",
    "map_bg": [226, 234, 242],
    "map_outline_fill": [190, 212, 232, 210],
    "map_outline_line": [14, 116, 144, 190],
    "map_grid_glow": [2, 132, 199, 60],
    "map_grid_core": [3, 105, 161, 230],
    "map_marker_stroke": [15, 31, 46, 220],
    "map_label_text": [19, 38, 58, 255],
    "map_label_outline": [255, 255, 255, 255],
    "map_region_text": [71, 98, 124, 190],
}

THEMES = {"Dark": DARK, "Light": LIGHT}
THEME_KEY = "theme_choice"


def current_theme() -> dict:
    """Active token set, from the sidebar appearance control (defaults to dark)."""
    return THEMES.get(st.session_state.get(THEME_KEY) or "Dark", DARK)


# ----------------------------------------------------------------------------
# Icons (inline SVG, stroke = currentColor so they follow the theme)
# ----------------------------------------------------------------------------
_ICON_PATHS = {
    "bolt": '<path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "leaf": '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 2 8 0 5.5-4.8 10-10 10z"/><path d="M2 21c0-3 1.9-5.4 5.1-6C9.5 14.5 12 13 13 12"/>',
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "gauge": '<path d="M12 14l4-4"/><path d="M3.3 17a9 9 0 1 1 17.4 0"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    "dollar": '<line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
    "alert": '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "cpu": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
    "cloud": '<path d="M18 10h-1.3A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z"/>',
    "tools": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.5-2.5z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/>',
    "wind": '<path d="M9.6 4.6A2 2 0 1 1 11 8H2M12.6 19.4A2 2 0 1 0 14 16H2M17.7 7.7A2.5 2.5 0 1 1 19.5 12H2"/>',
    "droplet": '<path d="M12 2.7l5.7 5.7a8 8 0 1 1-11.4 0z"/>',
    "thermo": '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/>',
}

# Keyword → icon for KPI cards, matched against the lowercased label.
_KPI_ICON_RULES = [
    ("co₂", "leaf"), ("tree", "leaf"), ("household", "sun"), ("renewable", "leaf"),
    ("revenue", "dollar"), ("roic", "dollar"), ("o&m", "tools"), ("capital", "dollar"),
    ("payback", "dollar"), ("net operating", "dollar"), ("alarm", "alert"), ("critical", "alert"),
    ("warning", "alert"), ("comms", "alert"), ("forced", "alert"), ("overdue", "tools"),
    ("maintenance", "tools"), ("in progress", "tools"), ("inverter", "cpu"), ("scheduled", "clock"),
    ("temperature", "thermo"), ("temp", "thermo"), ("humidity", "droplet"), ("rain", "droplet"),
    ("wind", "wind"), ("cloud", "cloud"), ("weather", "cloud"), ("irradiance", "sun"),
    ("energy", "bolt"), ("yield", "bolt"), ("output", "activity"), ("generation", "bolt"),
    ("availability", "shield"), ("reliab", "shield"), ("health", "shield"),
    ("performance", "gauge"), ("ratio", "gauge"), ("pr", "gauge"), ("capacity", "target"),
    ("target", "target"),
]


def icon(name: str, size: int = 18) -> str:
    path = _ICON_PATHS.get(name, _ICON_PATHS["activity"])
    return (
        f'<svg class="ui-icon" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true">{path}</svg>'
    )


def _icon_for_label(label: str) -> str:
    lowered = label.lower()
    for keyword, name in _KPI_ICON_RULES:
        if keyword in lowered:
            return name
    return "activity"


# ----------------------------------------------------------------------------
# CSS
# ----------------------------------------------------------------------------
_BODY_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
.stApp { background: var(--bg); color: var(--ink); }
html, body, [class*="css"], [data-testid="stAppViewContainer"] { font-family: 'Inter', system-ui, -apple-system, sans-serif; }
h1, h2, h3, h4 { font-family: 'Inter', system-ui, sans-serif !important; letter-spacing: -.02em; color: var(--ink-strong) !important; font-weight: 700; }
header[data-testid="stHeader"] { background: var(--bg); border-bottom: 1px solid transparent; }
[data-testid="stToolbar"], [data-testid="stAppDeployButton"], #MainMenu, [data-testid="stMainMenu"],
[data-testid="stMainMenuButton"], [data-testid="stMainMenuItem-source"] {
  display: none !important;
}
footer { visibility: hidden; }
.cal-wrap { border:1px solid var(--line); border-radius:12px; background:var(--panel); padding:14px 16px; overflow-x:auto; }
.cal { display:grid; grid-template-rows: repeat(7, 13px); grid-auto-flow: column; grid-auto-columns: 13px; gap:3px; }
.cal-cell { width:13px; height:13px; border-radius:3px; box-sizing:border-box; }
.cal-cell.cal-l0 { background: var(--input); border:1px solid var(--line); }
.cal-cell.cal-l1 { background: color-mix(in srgb, var(--accent-text) 22%, var(--input)); }
.cal-cell.cal-l2 { background: color-mix(in srgb, var(--accent-text) 42%, var(--input)); }
.cal-cell.cal-l3 { background: color-mix(in srgb, var(--accent-text) 68%, var(--input)); }
.cal-cell.cal-l4 { background: color-mix(in srgb, var(--accent-text) 90%, var(--input)); }
.cal-foot { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-top:10px; font-size:12px; color:var(--muted); }
.cal-legend { display:flex; align-items:center; gap:4px; }
.cal-legend .cal-cell { width:11px; height:11px; }
.block-container { padding-top: 4.25rem; padding-bottom: 2.5rem; }
section.main > div { max-width: 1800px; }
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-thumb { background: var(--line); border-radius: 8px; }

/* Sidebar */
[data-testid="stSidebar"] { background: var(--sidebar); border-right: 1px solid var(--line); }
[data-testid="stSidebar"][data-collapsed="false"] { min-width: 220px; }
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding: 0.55rem 0.85rem 1rem; }
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding: 0; }

/* Responsive layout: the content area is a size container, so its rules react to
   the space actually left by the sidebar (collapsed, expanded or user-resized)
   rather than to a fixed breakpoint. */
[data-testid="stMainBlockContainer"], .block-container {
  container-type: inline-size;
  max-width: 1800px;
  transition: padding 0.25s ease;
  --dashboard-gap: 1rem;
}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"],
[data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"] {
  gap: var(--dashboard-gap);
}
@container (max-width: 900px) {
  [data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: calc(50% - 0.5rem) !important; flex: 1 1 calc(50% - 0.5rem) !important; }
  [data-testid="stMainBlockContainer"] .topbar { flex-wrap: wrap; gap: 6px 14px; }
}
@container (max-width: 560px) {
  [data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: 100% !important; flex: 1 1 100% !important; }
}
.brand { display:flex; align-items:center; gap:11px; padding: 6px 2px 15px; border-bottom: 1px solid var(--line); margin-bottom: 12px; }
.brand-mark { width: 34px; height: 34px; border-radius: 8px; flex: 0 0 34px;
  background: #15803d; color: #ffffff;
  display:flex; align-items:center; justify-content:center; }
.brand-name { font-size: 12px; font-weight: 700; color: var(--ink-strong); letter-spacing: .06em; }
.brand-sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
.brand-state { display:flex; align-items:center; gap:6px; font-size:11px; color:var(--accent-text); margin-top:4px; font-weight:600; }
.live-dot { width:6px; height:6px; border-radius:50%; background: var(--accent-text); }
.side-label { display:flex; justify-content:space-between; align-items:center; font-size: 10px; text-transform: uppercase;
  letter-spacing: .14em; color: var(--muted); font-weight: 700; margin: 14px 0 7px; }
.side-label small { font-size:9px; letter-spacing:.04em; text-transform:none; color:var(--muted); font-weight:600; }
.chip-row { display:flex; flex-wrap:wrap; gap:6px; }
.chip { display:inline-flex; align-items:center; gap:6px; font-size: 11px; font-weight: 600; padding: 5px 9px; border-radius: 999px;
  border: 1px solid var(--line); background: var(--panel2); color: var(--ink); }
.clock { font-size: 11px; color: var(--label); font-weight: 600; }
.status-grid { display:grid; grid-template-columns:1fr 1fr; gap:7px; }
.status-card { display:flex; align-items:center; min-height:48px; gap:7px; padding:8px 9px; border:1px solid var(--line);
  border-radius:9px; background:var(--panel2); }
.status-card > div { display:flex; flex:1; justify-content:space-between; align-items:center; min-width:0; }
.status-card span { font-size:10px; color:var(--muted); }
.status-card b { font-size:14px; color:var(--ink-strong); }
.status-card .led { flex:0 0 8px; margin-right:0; }
.side-foot { margin-top:14px; padding:10px 11px; border:1px solid var(--line); border-radius:9px;
  background:var(--panel2); font-size:10px; color:var(--muted); }
.side-foot-row { display:flex; justify-content:space-between; align-items:center; margin-bottom:3px; }
.side-foot-note { margin-top:7px; padding-top:7px; border-top:1px solid var(--line); text-align:center; }

/* KPI tiles */
.kpi { background: var(--panel); border: 1px solid var(--line); border-radius: 6px;
  padding: 12px 14px; height: 100%; position: relative; }
.kpi.cyan .kpi-icon { color: var(--cyan-text); }
.kpi.amber .kpi-icon { color: var(--amber-text); }
.kpi.red .kpi-icon { color: var(--red-text); }
.kpi-top { display:flex; justify-content: space-between; align-items: center; gap: 8px; }
.kpi-icon { width: 24px; height: 24px; border-radius: 5px; display:flex; align-items:center; justify-content:center;
  background: var(--panel2); color: var(--accent-text); flex: 0 0 24px; }
.kpi .label { color: var(--muted); font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; }
.kpi .value { font-size: 22px; font-weight: 600; margin-top: 8px; color: var(--ink-strong); letter-spacing: -.01em;
  font-variant-numeric: tabular-nums; }
.kpi .sub { color: var(--label); font-size: 12px; margin-top: 4px; font-variant-numeric: tabular-nums; }

/* Compact HMI cards (single-screen overview) */
.hmi-grid { display:grid; gap:12px; }
.hmi-card { background: var(--panel); border:1px solid var(--line); border-left:3px solid var(--line);
  border-radius:6px; padding:9px 12px; min-width:0; }
.hmi-row { display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:12px; }
.hmi-name { color: var(--ink-strong); font-size:13px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.hmi-value { font-size:20px; font-weight:600; color: var(--ink-strong); margin:4px 0 2px; font-variant-numeric: tabular-nums; }
.hmi-value span { font-size:12px; font-weight:500; color: var(--muted); }
.hmi-card .sub { font-size:11px; color: var(--label); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.kpi { padding: 10px 12px; }
.kpi .value { font-size: 20px; margin-top: 4px; }

/* Status pills and LEDs */
.pill { display:inline-block; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:600; letter-spacing:.04em; text-transform:uppercase; }
.led { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:7px; vertical-align:middle; }

/* Section headers */
.sec { font-size:12px; color: var(--ink-strong); text-transform:uppercase; letter-spacing:.05em; font-weight:600; margin:8px 0; border-bottom:1px solid var(--line); padding-bottom:6px; display:flex; align-items:center; gap:8px; }
.sec .ui-icon { color: var(--muted); }
.hero { font-size:24px; font-weight:600; margin:0; color: var(--ink-strong); letter-spacing:-.01em; }
.eyebrow { color: var(--muted); font-size:11px; letter-spacing:.04em; text-transform:uppercase; font-weight:600; }
.muted { color: var(--muted); font-size: 13px; }
.topbar { display:flex; justify-content:space-between; align-items:center; gap:16px; border:1px solid var(--line); background: var(--panel); border-radius:6px; padding:8px 12px; font-size:12px; color: var(--label); font-variant-numeric: tabular-nums; }
.topbar-title { display:block; color:var(--ink-strong); font-size:14px; font-weight:600; margin-bottom:1px; }

/* Weather tiles */
.wx { background: var(--panel); border:1px solid var(--line); border-radius:12px; padding:12px 14px; }
.wx .v { font-size:20px; font-weight:700; margin-top:4px; color: var(--ink-strong); }
.wx .l { color: var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.1em; }

/* Progress bar */
.bar { background: var(--input); border:1px solid var(--line); border-radius:3px; height:8px; overflow:hidden; }
.bar > div { height:100%; border-radius:3px; background: var(--accent-text); }

/* Notices */
.notice { color: var(--label); background: var(--panel2); border: 1px solid var(--line); border-radius: 6px; padding: 9px 12px; font-size: 12px; }

/* Plant directory rows */
.dir-row { display:flex; align-items:center; gap:10px; background: var(--panel);
  border:1px solid var(--line); border-radius:6px; padding:10px 12px; margin-bottom:8px; }
.dir-name { font-size:13px; font-weight:600; color: var(--ink-strong); }
.dir-val { font-size:14px; font-weight:600; color: var(--ink-strong); margin-bottom:4px; font-variant-numeric: tabular-nums; }

/* Streamlit metrics and containers */
[data-testid="stMetric"] { background: var(--panel); border:1px solid var(--line); padding:12px 14px; border-radius:6px; }
[data-testid="stMetricValue"] { color: var(--ink-strong); }
[data-testid="stMetricLabel"] { color: var(--label); }
div[data-testid="stDataFrame"], div[data-testid="stPlotlyChart"] { border:1px solid var(--line); border-radius:6px; overflow:hidden; }
[data-testid="stDataFrame"] { font-size: 12px; }
[data-testid="stExpander"] { background: var(--panel); border:1px solid var(--line); border-radius:6px; }
.stCaption, [data-testid="stCaptionContainer"] { color: var(--muted) !important; }
hr { border-color: var(--line) !important; }

/* Sidebar view buttons */
[data-testid="stSidebar"] [data-testid="stButton"] > button { width:100%; min-height:36px; text-align:left; justify-content:flex-start;
  padding:7px 11px; border-radius:6px; background:transparent; border:1px solid transparent; color:var(--label);
  transition: background-color .15s ease, border-color .15s ease, color .15s ease; }
[data-testid="stSidebar"] [data-testid="stButton"] > button > div { width:100%; justify-content:flex-start; }
[data-testid="stSidebar"] [data-testid="stButton"] > button p { font-size:13px; font-weight:500; text-align:left; }
[data-testid="stSidebar"] [data-testid="stButton"] > button:hover { background: var(--panel2); border-color: var(--line); color: var(--ink-strong); }
[data-testid="stSidebar"] [data-testid="stButton"] > button[kind="primary"] { background: var(--panel2) !important; color: var(--ink-strong) !important;
  border-color: var(--line) !important; box-shadow: inset 3px 0 0 var(--accent-text); font-weight: 600; }
[data-testid="stSidebar"] [data-testid="stButton"] > button[kind="primary"] p { color: var(--ink-strong); }
.nav-group { font-size:10px; font-weight:700; letter-spacing:.12em; text-transform:uppercase; color:var(--muted);
  margin:12px 2px 4px; }
[data-testid="stSidebar"] [data-testid="stButton"] > button:focus-visible { outline:2px solid var(--accent-text); outline-offset:2px; }
.workspace-current { display:flex; align-items:flex-start; gap:10px; margin:7px 0 2px; padding:9px;
  border:1px solid var(--line); border-radius:6px; background:var(--panel2); }
.workspace-current-icon { display:flex; align-items:center; justify-content:center; flex:0 0 28px; height:28px;
  border-radius:5px; background: var(--panel); color: var(--accent-text); font-size:16px; }
.workspace-current-label { color:var(--accent-text); font-size:9px; font-weight:700; letter-spacing:.12em; }
.workspace-current-name { margin-top:2px; color:var(--ink-strong); font-size:12px; font-weight:700; }
.workspace-current-description { margin-top:2px; color:var(--muted); font-size:10px; line-height:1.35; }

/* Form controls */
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label { color: var(--label) !important; font-weight: 500; }
[data-baseweb="select"] > div, [data-baseweb="input"] > div, [data-testid="stDateInput"] input,
[data-testid="stNumberInput"] input { background: var(--input) !important; color: var(--ink) !important; border-color: var(--line) !important; border-radius:8px !important; }
[data-testid="stSidebar"] [data-baseweb="segmented"] { border:1px solid var(--line); border-radius:8px; background:var(--panel2); }
button[data-variant="segmented_control"][aria-checked="true"] { background:#15803d !important; color:#ffffff !important; }
button[data-variant="segmented_control"][aria-checked="true"] * { color:#ffffff !important; }
button[data-variant="segmented_control"][aria-checked="false"] { background:var(--panel2) !important; color:var(--ink) !important; }
button[data-variant="segmented_control"][aria-checked="false"] * { color:var(--ink) !important; }
.stButton > button { border-radius: 6px; border: 1px solid var(--line); background: var(--panel2); color: var(--ink); font-weight: 500; }
.stButton > button:hover { border-color: var(--accent-text); color: var(--ink-strong); }

/* Grafana-style panels: bordered tiles, compact padding, coloured top edge on stat panels.
   Figma-style cards: 10px radius, calm section headers on an 8px spacing rhythm. */
div[data-testid="stPlotlyChart"], div[data-testid="stDataFrame"] { border-radius: 10px !important; padding: 6px; background: var(--panel); }
.kpi, .hmi-card, .wx, .notice { border-radius: 10px !important; }
.kpi { border-top: 2px solid var(--accent-text); }
.kpi.cyan { border-top-color: var(--cyan-text); }
.kpi.amber { border-top-color: var(--amber-text); }
.kpi.red { border-top-color: var(--red-text); }
[data-testid="stVerticalBlock"] { gap: 0.75rem; }
[data-testid="stBaseButton-primary"] { background: #15803d !important; border-color: #15803d !important; color: #ffffff !important; }
.stTabs [data-baseweb="tab-list"] { gap: 6px; }
.stTabs [data-baseweb="tab"] { background: transparent; color: var(--muted); }
[data-testid="stToggle"] label p { color: var(--label) !important; font-size: 12px; }
"""


def _root_vars(t: dict) -> str:
    keys = {
        "bg": "bg", "bg2": "bg2", "panel": "panel", "panel2": "panel2", "line": "line",
        "ink": "ink", "ink_strong": "ink-strong", "muted": "muted", "label": "label",
        "sidebar": "sidebar", "input": "input", "accent_text": "accent-text",
        "cyan_text": "cyan-text", "amber_text": "amber-text", "red_text": "red-text", "shadow": "shadow",
    }
    decls = "; ".join(f"--{css}: {t[key]}" for key, css in keys.items())
    return f":root {{ {decls}; }}"


def _nav_styles(t: dict) -> dict:
    return {
        "container": {"padding": "4px 0", "background-color": "transparent"},
        "icon": {"color": t["accent_text"], "font-size": "16px"},
        "nav-link": {"font-size": "13px", "text-align": "left", "margin": "1px 0", "padding": "7px 10px",
                     "border-radius": "6px", "color": t["label"], "--hover-color": t["panel2"]},
        "nav-link-selected": {"background-color": t["panel2"], "color": t["ink_strong"],
                              "border": f"1px solid {t['line']}", "font-weight": "600"},
    }


def nav_styles() -> dict:
    return _nav_styles(current_theme())


def inject_css(theme: dict | None = None) -> None:
    t = theme or current_theme()
    st.markdown(f"<style>{_root_vars(t)}{_BODY_CSS}</style>", unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Components
# ----------------------------------------------------------------------------
def section(title: str, icon_name: str | None = None) -> None:
    glyph = icon(icon_name, 16) if icon_name else ""
    st.markdown(f'<div class="sec">{glyph}<span>{title}</span></div>', unsafe_allow_html=True)


def status_pill(status: str) -> str:
    color = STATUS_COLORS.get(status, "#64748b")
    return (
        f'<span class="pill" style="background:{color}22;color:{color};border:1px solid {color}66;">'
        f"{status}</span>"
    )


def led(status: str, pulse: bool = False) -> str:
    color = STATUS_COLORS.get(status, "#64748b")
    cls = "led pulse" if pulse else "led"
    return f'<span class="{cls}" style="background:{color};color:{color};"></span>'


def kpi(label: str, value: str, sub: str = "", tone: str = "", icon_name: str | None = None) -> str:
    glyph = icon(icon_name or _icon_for_label(label), 16)
    return (
        f'<div class="kpi {tone}"><div class="kpi-top"><div class="label">{label}</div>'
        f'<div class="kpi-icon">{glyph}</div></div>'
        f'<div class="value">{value}</div><div class="sub">{sub}</div></div>'
    )


def progress(label: str, pct: float, right: str = "") -> None:
    pct = max(0.0, min(100.0, pct))
    st.markdown(
        f'<div class="muted" style="display:flex;justify-content:space-between;">'
        f'<span>{label}</span><span>{right}</span></div>'
        f'<div class="bar"><div style="width:{pct:.1f}%"></div></div>',
        unsafe_allow_html=True,
    )


def gauge(value: float, title: str, suffix: str = "%", vmin: float = 0, vmax: float = 100,
          bands: tuple[tuple[float, float, str], ...] | None = None, height: int = 250) -> go.Figure:
    t = current_theme()
    steps = [{"range": [a, b], "color": c} for a, b, c in (bands or ((vmin, vmax, "rgba(34,197,94,0.25)"),))]
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=value,
            number={"suffix": suffix, "font": {"family": "Inter, sans-serif", "size": 28, "color": t["ink_strong"]}},
            title={"text": title, "font": {"size": 13, "color": t["muted"]}},
            gauge={
                "axis": {"range": [vmin, vmax], "tickcolor": t["muted"], "tickfont": {"color": t["muted"], "size": 10}},
                "bar": {"color": ACCENT, "thickness": 0.28},
                "bgcolor": t["input"],
                "borderwidth": 0,
                "steps": steps,
            },
        )
    )
    # Half-gauges place the value just below the arc, so keep the drawing area clear of the bottom edge.
    fig.update_traces(domain=dict(x=[0, 1], y=[0.14, 1.0]))
    return _layout(fig, height=height, margin=dict(l=18, r=18, t=40, b=12))


def _layout(fig: go.Figure, height: int = 320, margin: dict | None = None) -> go.Figure:
    t = current_theme()
    fig.update_layout(
        template=t["plotly"],
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", color=t["plot_font"], size=12),
        height=height,
        margin=margin or dict(l=10, r=10, t=36, b=44),
        # Legend sits under the plot so it never collides with the chart title.
        legend=dict(orientation="h", yanchor="top", y=-0.16, x=0, bgcolor="rgba(0,0,0,0)",
                    font=dict(color=t["ink"], size=12)),
        hoverlabel=dict(bgcolor=t["tooltip_bg"], bordercolor=t["line"], font_color=t["ink"]),
    )
    fig.update_xaxes(gridcolor=t["grid"], zerolinecolor=t["grid"])
    fig.update_yaxes(gridcolor=t["grid"], zerolinecolor=t["grid"])
    # Chart titles use the theme ink colour and a compact size, matching the section headers.
    if fig.layout.title.text:
        fig.update_layout(title=dict(font=dict(size=13, color=t["ink"]), x=0, xanchor="left", pad=dict(l=0)))
    return fig


def layout(fig: go.Figure, height: int = 320) -> go.Figure:
    return _layout(fig, height=height)

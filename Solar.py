"""Solar Operations Control Center: Philippine portfolio SCADA-style dashboard.

Run with:  streamlit run Solar.py
Data is simulated (see solar_data.py); the UI is Streamlit-only.
"""

from __future__ import annotations

import time
from datetime import date, timedelta

import anthropic
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ai_assistant
import bess
import bess_page
import equipment as eq
import grid_compliance
import ppc
import report_page
import sim_engine
import sim_page
import sim_sld
import solar_data as sd
from solar_data import SITES, SITE_NAMES, STATUS_COLORS, now_pht
from solar_map import build_deck, picked_site
from solar_ui import (
    ACCENT, AMBER, CYAN, PALETTE, RED, THEME_KEY,
    gauge, icon, inject_css, kpi, layout, led, progress, section, status_pill,
)

st.set_page_config(
    page_title="Solar Control Center | Philippines",
    page_icon="â˜€ï¸",
    layout="wide",
    initial_sidebar_state="expanded",
)
# Cached wrappers: history is expensive-ish and changes only daily.
history_all = st.cache_data(ttl=3600, show_spinner=False)(sd.daily_history)
ALL_HISTORY = history_all(365)
TODAY = now_pht().date()
PORTFOLIO = "Portfolio (all plants)"
STATUS_ORDER = {"Critical": 0, "Offline": 1, "Warning": 2, "Online": 3}
WORST = {"Critical", "Offline", "Warning"}


# ----------------------------------------------------------------------------
# Map selection → sidebar sync (runs before the sidebar widget is created)
# ----------------------------------------------------------------------------
pick = picked_site(st.session_state.get("ph_map"))
if pick and pick != st.session_state.get("_last_map_pick"):
    st.session_state["plant_select"] = pick
    st.session_state["_last_map_pick"] = pick


# Sidebar navigation: groups in display order. Icons are Material Symbols, so they match.
NAV_GROUPS = [
    ("Monitor", [
        ("Executive overview", ":material/factory:"),
        ("Philippines asset map", ":material/map:"),
        ("Solar operations", ":material/solar_power:"),
        ("Inverter analytics", ":material/developer_board:"),
    ]),
    ("Storage & control", [
        ("BESS operations", ":material/battery_charging_full:"),
        ("PPC control center", ":material/tune:"),
    ]),
    ("Operations", [
        ("Alarm center", ":material/notification_important:"),
        ("Simulation Center", ":material/science:"),
    ]),
    ("Reporting", [
        ("Reports & downloads", ":material/summarize:"),
    ]),
]
NAV_ICONS = {name: icon_name for _, items in NAV_GROUPS for name, icon_name in items}
NAV_DESCRIPTIONS = {
    "Executive overview": "Portfolio KPIs and operating summary",
    "Philippines asset map": "Geographic plant status and live output",
    "Solar operations": "Generation, weather and performance",
    "BESS operations": "Storage dispatch, state of charge and health",
    "PPC control center": "Plant power control and grid response",
    "Inverter analytics": "Inverter fleet and equipment health",
    "Alarm center": "Active events, history and maintenance",
    "Reports & downloads": "Build and export portfolio reports",
    "Simulation Center": "Demonstration simulation (not plant data)",
}
SECTIONS = list(NAV_ICONS)
snapshot = sd.portfolio_snapshot()
fleet_counts = snapshot["Status"].value_counts()

# ----------------------------------------------------------------------------
# Sidebar: brand, appearance, navigation, plant filters, fleet status
# ----------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        f"<div class='brand'><div class='brand-mark'>{icon('bolt', 22)}</div>"
        "<div><div class='brand-name'>SOLAR OPERATIONS</div>"
        "<div class='brand-sub'>Philippines portfolio · PHT</div>"
        "<div class='brand-state'><span class='live-dot'></span>System online</div></div></div>",
        unsafe_allow_html=True,
    )

    st.markdown("<div class='side-label'><span>Appearance</span></div>", unsafe_allow_html=True)
    st.segmented_control("Theme", ["Dark", "Light"], default="Dark", key=THEME_KEY,
                         label_visibility="collapsed")

    def _set_view(view_name: str) -> None:
        st.session_state["nav"] = view_name

    section_name = st.session_state.get("nav", SECTIONS[0])
    if section_name not in SECTIONS:
        section_name = SECTIONS[0]
        st.session_state["nav"] = section_name
    st.markdown(
        f"<div class='side-label'><span>Workspace</span><small>{len(SECTIONS)} views</small></div>",
        unsafe_allow_html=True,
    )
    view_index = 0
    for group_name, items in NAV_GROUPS:
        st.markdown(f"<div class='nav-group'>{group_name}</div>", unsafe_allow_html=True)
        for view_name, icon_name in items:
            st.button(
                view_name,
                key=f"nav_view_{view_index}",
                icon=icon_name,
                type="primary" if view_name == section_name else "secondary",
                width="stretch",
                on_click=_set_view,
                args=(view_name,),
            )
            view_index += 1
    st.caption(NAV_DESCRIPTIONS[section_name])

    st.markdown("<div class='side-label'><span>Scope & period</span></div>", unsafe_allow_html=True)
    choice = st.selectbox("Plant", [PORTFOLIO] + SITE_NAMES, key="plant_select",
                          label_visibility="collapsed",
                          help="Also set by clicking a plant marker on the map.")
    scope = SITE_NAMES if choice == PORTFOLIO else [choice]

    default_range = (TODAY - timedelta(days=29), TODAY)
    picked_range = st.date_input("Reporting period", value=default_range,
                                 min_value=TODAY - timedelta(days=364), max_value=TODAY,
                                 label_visibility="collapsed")

    def reported_range(value: object, fallback: date) -> tuple[date, date]:
        if isinstance(value, date):
            return value, value
        if isinstance(value, (tuple, list)) and len(value) == 2:
            start_date = value[0] if isinstance(value[0], date) else fallback
            end_date = value[1] if isinstance(value[1], date) else start_date
            return start_date, end_date
        return fallback, fallback

    start, end = reported_range(picked_range, TODAY)
    auto_refresh = st.toggle("Live refresh (30 s)", value=True)

    st.markdown(f"<div class='side-label'><span>Fleet status</span><small>{len(SITE_NAMES)} assets</small></div>", unsafe_allow_html=True)
    status_cards = "".join(
        f"<div class='status-card'>{led(s)}<div><span>{s}</span><b>{fleet_counts.get(s, 0)}</b></div></div>"
        for s in ["Online", "Warning", "Critical", "Offline"]
    )
    st.markdown(f"<div class='status-grid'>{status_cards}</div>", unsafe_allow_html=True)
    st.markdown(
        f"<div class='side-foot'><div class='side-foot-row'><span>Local time</span><span class='clock'>{now_pht():%H:%M}</span></div>"
        f"<div class='side-foot-row'><span>{now_pht():%a %d %b %Y}</span><span>PHT</span></div>"
        f"<div class='side-foot-note'>{snapshot.attrs.get('source', 'Simulated SCADA telemetry')}</div></div>",
        unsafe_allow_html=True,
    )

inject_css()

hist = ALL_HISTORY[
    ALL_HISTORY["Site"].isin(scope)
    & (ALL_HISTORY["Date"].dt.date >= start)
    & (ALL_HISTORY["Date"].dt.date <= end)
].copy()
days = max((end - start).days + 1, 1)
snap_scope = snapshot[snapshot["Site"].isin(scope)]
capacity_scope = sum(SITES[s]["capacity_mwp"] for s in scope)

# ----------------------------------------------------------------------------
# Header (current view comes from the sidebar navigation)
# ----------------------------------------------------------------------------
status_counts = snapshot["Status"].value_counts()
st.markdown(
    f"""
    <div class="topbar">
      <span><span class="topbar-title">{section_name}</span><span class="eyebrow">Philippines renewable energy operations</span></span>
      <span>{led('Online')}Online {status_counts.get('Online', 0)} &nbsp; {led('Warning')}Warning {status_counts.get('Warning', 0)}
      &nbsp; {led('Critical')}Critical {status_counts.get('Critical', 0)} &nbsp; {led('Offline')}Offline {status_counts.get('Offline', 0)}</span>
      <span><b>{choice}</b> · {capacity_scope:,.0f} MWp · {start:%d %b} – {end:%d %b %Y}</span>
    </div>
    """,
    unsafe_allow_html=True,
)

# ----------------------------------------------------------------------------
# 1. Control center: map, site status, executive KPIs
# ----------------------------------------------------------------------------
def render_map(snap: pd.DataFrame) -> None:
    """Philippine map with layer toggles; clicking a site marker selects that plant."""
    tool_cols = st.columns([1, 1, 1, 1, 2])
    show_grid = tool_cols[0].toggle("Transmission", value=True, key="map_grid")
    show_halo = tool_cols[1].toggle("Output halo", value=True, key="map_halo")
    show_weather = tool_cols[2].toggle("Cloud overlay", value=False, key="map_wx")
    show_bess = tool_cols[3].toggle("BESS", value=True, key="map_bess")
    focus = scope[0] if len(scope) == 1 else None
    deck = build_deck(
        snap, focus=focus, show_grid=show_grid, show_halo=show_halo, show_weather=show_weather,
        show_bess=show_bess,
    )
    st.pydeck_chart(deck, height=560, on_select="rerun", selection_mode="single-object", key="ph_map")


def live_panel(snap: pd.DataFrame) -> None:
    """Site status cards and per-site weather. Refreshes on the 30 s fragment timer."""
    st.markdown("<div class='sec'>Plant status · live</div>", unsafe_allow_html=True)
    cols = st.columns(len(scope))
    for col, name in zip(cols, scope):
        row = snap[snap["Site"] == name].iloc[0]
        spec = SITES[name]
        wx = sd.live_weather(name, now_pht())
        with col:
            st.markdown(
                f"""
                <div class="kpi" style="border-left-color:{STATUS_COLORS[row['Status']]};">
                  <div style="display:flex;justify-content:space-between;align-items:center;">
                    <span style="font-size:13px;font-weight:600;">{led(row['Status'], pulse=row['Status'] != 'Online')}{name}</span>
                    {status_pill(row['Status'])}
                  </div>
                  <div class="muted">{spec['location']} · {spec['role']}</div>
                  <div class="value" style="font-size:26px;">{row['Output (MW)']:.2f} MW</div>
                  <div class="sub">{row['Capacity (MWp)']:.0f} MWp · availability {row['Availability (%)']:.1f}% · inverters {row['Inverters online']}</div>
                  <div class="sub">{wx['condition']} · {wx['ambient_c']}°C · POA {wx['poa']} W/m² · {wx['wind_ms']} m/s</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


live_fragment = st.fragment(run_every="30s")(live_panel) if auto_refresh else live_panel


def exec_kpis(part: str = "primary") -> None:
    fin = sd.financials(scope, hist) if not hist.empty else {"revenue": 0, "roic": 0, "net": 0, "payback_years": 0}
    total_mwh = hist["Yield (MWh)"].sum()
    current_mw = snap_scope["Output (MW)"].sum()
    # Capacity-weighted, as the KPI label states: large plants count proportionally more.
    if not hist.empty:
        cap_w = hist["Site"].map(lambda site: SITES[str(site)]["capacity_mwp"]).astype(float)
        avail = float((hist["Availability (%)"] * cap_w).sum() / cap_w.sum())
    else:
        avail = 0
    pr = hist["PR (%)"].mean() if not hist.empty else 0
    cf = total_mwh / (capacity_scope * 24 * days) * 100 if capacity_scope else 0
    co2 = hist["CO₂ avoided (t)"].sum()
    # Health: availability, inverter online share and alarm load, weighted 50/30/20.
    inv_share = snap_scope["Inverters online"].str.split("/").apply(lambda x: int(x[0]) / int(x[1])).mean() * 100
    critical_sites = int((snap_scope["Status"] == "Critical").sum())
    health = max(0.0, min(100.0, 0.5 * avail + 0.3 * inv_share + 0.2 * (100 - 15 * critical_sites)))

    if part == "primary":
        section("Executive operations center")
        r1 = st.columns(4)
        # Last full day against the day before, so operators see the direction of change at a glance.
        daily_mwh = hist.groupby("Date")["Yield (MWh)"].sum().sort_index() if not hist.empty else pd.Series(dtype=float)
        if len(daily_mwh) >= 2 and daily_mwh.iloc[-2] > 0:
            change = (daily_mwh.iloc[-1] / daily_mwh.iloc[-2] - 1) * 100
            delta_txt = f"last day {change:+.1f}% vs prior day"
            tone = "cyan" if change >= 0 else "amber"
        else:
            delta_txt, tone = "no prior day in period", "cyan"
        r1[0].markdown(kpi("Total energy generated", f"{total_mwh:,.0f} MWh",
                           f"{days}-day period · {total_mwh / days:,.0f} MWh/day avg · {delta_txt}", tone),
                       unsafe_allow_html=True)
        r1[1].markdown(kpi("Current plant output", f"{current_mw:,.2f} MW", "live · AC export", "cyan"), unsafe_allow_html=True)
        r1[2].markdown(kpi("Portfolio availability", f"{avail:.2f}%", "capacity-weighted, period", "cyan"), unsafe_allow_html=True)
        r1[3].markdown(kpi("Performance ratio", f"{pr:.1f}%", f"design PR {sd.PR_DESIGN * 100:.0f}%", "amber"), unsafe_allow_html=True)
        return
    # Secondary indicators, shown on the Plant details tab to keep the overview on one screen.
    r2 = st.columns(4)
    r2[0].markdown(kpi("Capacity factor", f"{cf:.1f}%", f"on {capacity_scope:,.0f} MWp DC"), unsafe_allow_html=True)
    r2[1].markdown(kpi("CO₂ avoided", f"{co2:,.0f} t", f"≈ {co2 * 1000 / sd.CO2_PER_TREE_KG_YR:,.0f} trees-equivalent"), unsafe_allow_html=True)
    r2[2].markdown(kpi("Revenue (annualised)", f"₱{fin['revenue'] / 1e9:,.2f} B", f"net operating ₱{fin['net'] / 1e6:,.0f} M / yr"), unsafe_allow_html=True)
    r2[3].markdown(kpi("ROIC · health score", f"{fin['roic']:.1f}% · {health:.0f}", f"simple payback {fin['payback_years']:.1f} yrs"), unsafe_allow_html=True)


def weather_panel() -> None:
    section("Weather & environmental monitoring")
    cols = st.columns(len(scope))
    for col, name in zip(cols, scope):
        wx = sd.live_weather(name, now_pht())
        with col:
            st.markdown(f"**{name}** <span class='muted'>· {wx['condition']}</span>", unsafe_allow_html=True)
            c = st.columns(2)
            tiles = [
                ("Ambient", f"{wx['ambient_c']} °C"), ("Module", f"{wx['module_c']} °C"),
                ("Wind", f"{wx['wind_ms']} m/s {wx['wind_dir_deg']}°"), ("Humidity", f"{wx['humidity_pct']} %"),
                ("Cloud cover", f"{wx['cloud_pct']} %"), ("Rain", f"{wx['rain_mm_h']} mm/h"),
            ]
            for i, (label, value) in enumerate(tiles):
                c[i % 2].markdown(f"<div class='wx'><div class='l'>{label}</div><div class='v'>{value}</div></div>", unsafe_allow_html=True)
                c[i % 2].write("")


def site_comparison() -> None:
    section("Site comparison · selected period")
    cmp = hist.groupby("Site").agg(
        yield_mwh=("Yield (MWh)", "sum"), target=("Target (MWh)", "sum"),
        pr=("PR (%)", "mean"), avail=("Availability (%)", "mean"), co2=("CO₂ avoided (t)", "sum"),
    ).reindex(scope).fillna(0)
    cmp["achievement"] = cmp["yield_mwh"] / cmp["target"].replace(0, pd.NA) * 100
    left, right = st.columns([1.4, 1])
    with left:
        fig = go.Figure()
        fig.add_bar(name="Generated (MWh)", x=cmp.index, y=cmp["yield_mwh"], marker_color=ACCENT)
        fig.add_bar(name="Target (MWh)", x=cmp.index, y=cmp["target"], marker_color="#1e3a5f")
        fig.update_layout(barmode="group")
        st.plotly_chart(layout(fig, 300), width="stretch")
    with right:
        show = cmp[["yield_mwh", "achievement", "pr", "avail"]].rename(columns={
            "yield_mwh": "Generated (MWh)", "achievement": "Vs target (%)", "pr": "PR (%)", "avail": "Availability (%)"})
        st.dataframe(show.round(1), width="stretch")


def page_control_center() -> None:
    st.markdown(
        "<div class='eyebrow'>Geospatial overview</div>"
        "<div class='hero'>Philippine solar portfolio</div>"
        "<div class='muted'>Click a plant marker to focus it across every page. "
        "Halo size shows live output; markers show status.</div>",
        unsafe_allow_html=True,
    )
    st.write("")
    map_col, status_col = st.columns([2.1, 1])
    with map_col:
        render_map(snapshot)
        legend = " &nbsp; ".join(f"{led(s)}{s}" for s in ["Online", "Warning", "Critical", "Offline"])
        st.markdown(f"<div class='muted' style='margin-top:6px'>{legend} &nbsp;·&nbsp; "
                    "Lines: 115 kV Tarlac tie · illustrative Luzon–Visayas HVDC · 69 kV Negros feeder</div>",
                    unsafe_allow_html=True)
    with status_col:
        st.markdown("<div class='sec'>Plant directory</div>", unsafe_allow_html=True)
        for name in SITE_NAMES:
            r = snapshot[snapshot["Site"] == name].iloc[0]
            st.markdown(
                f"<div class='dir-row'>{led(r['Status'], pulse=r['Status'] != 'Online')}"
                f"<div style='flex:1'><div class='dir-name'>{name}</div>"
                f"<div class='muted'>{SITES[name]['location']} · {SITES[name]['capacity_mwp']:.0f} MWp</div></div>"
                f"<div style='text-align:right'><div class='dir-val'>{r['Output (MW)']:.1f} MW</div>"
                f"{status_pill(r['Status'])}</div></div>",
                unsafe_allow_html=True,
            )
    live_fragment(snapshot)
    section("Regional generation")
    site_comparison()
    weather_panel()


# ----------------------------------------------------------------------------
# 2. Plant performance
# ----------------------------------------------------------------------------
def page_plant_performance() -> None:
    section("Real-time power output")
    spec_cols = st.columns([1.3, 1])
    with spec_cols[0]:
        fig = go.Figure()
        per_site = pd.concat([sd.intraday_profile(s, TODAY).assign(Site=s) for s in scope], ignore_index=True)
        for i, s in enumerate(scope):
            sub = per_site[per_site["Site"] == s]
            fig.add_scatter(x=sub["Time"], y=sub["AC output (MW)"], name=s, mode="lines", line=dict(width=2, color=PALETTE[i]))
        fig.add_vline(x=now_pht().replace(tzinfo=None), line_color=RED, line_dash="dash")
        fig.update_layout(title="Today's AC output · 5-minute intervals (MW)")
        st.plotly_chart(layout(fig, 340), width="stretch")
    with spec_cols[1]:
        live_mw = snap_scope["Output (MW)"].sum()
        today_mwh = float(per_site["AC output (MW)"].sum() * 5 / 60)
        st.plotly_chart(gauge(live_mw / max(capacity_scope, 1) * 100, "Live output · % of MWp", vmax=100), width="stretch")
        progress("Energy today vs. capacity × 24 h", today_mwh / max(capacity_scope * 24, 1) * 100, f"{today_mwh:,.1f} MWh")

    section("Daily · monthly · annual energy")
    daily = hist.groupby("Date", as_index=False)[["Yield (MWh)", "Target (MWh)"]].sum()
    m = ALL_HISTORY[ALL_HISTORY["Site"].isin(scope)].copy()
    m["Month"] = m["Date"].dt.to_period("M").astype(str)
    monthly = m.groupby("Month", as_index=False)["Yield (MWh)"].sum()
    annual_total = m[m["Date"].dt.date >= TODAY - timedelta(days=364)]["Yield (MWh)"].sum()
    k = st.columns(3)
    k[0].metric("Daily yield (last day)", f"{daily['Yield (MWh)'].iloc[-1]:,.1f} MWh" if not daily.empty else "—")
    last_full = monthly[monthly["Month"] < TODAY.strftime("%Y-%m")]  # current month is still in progress
    k[1].metric("Monthly production (last full month)", f"{last_full['Yield (MWh)'].iloc[-1]:,.0f} MWh" if not last_full.empty else "—")
    k[2].metric("Annual generation (trailing 12 mo)", f"{annual_total / 1000:,.1f} GWh")

    c1, c2 = st.columns([1.5, 1])
    with c1:
        fig = go.Figure()
        fig.add_bar(name="Yield (MWh)", x=daily["Date"], y=daily["Yield (MWh)"], marker_color="#14532d")
        fig.add_scatter(name="Target (MWh)", x=daily["Date"], y=daily["Target (MWh)"], mode="lines", line=dict(color=CYAN, width=2))
        fig.update_layout(title="Daily yield vs target")
        st.plotly_chart(layout(fig, 320), width="stretch")
    with c2:
        fig = go.Figure(go.Bar(x=monthly["Month"], y=monthly["Yield (MWh)"], marker_color=ACCENT))
        fig.update_layout(title="Monthly production (MWh)")
        st.plotly_chart(layout(fig, 320), width="stretch")

    section("Target vs actual & energy yield trends")
    ach = hist.groupby("Site")[["Yield (MWh)", "Target (MWh)"]].sum()
    ach["Achievement (%)"] = (ach["Yield (MWh)"] / ach["Target (MWh)"] * 100).round(1)
    trend = hist.assign(Week=hist["Date"].dt.to_period("W").dt.start_time).groupby(["Week", "Site"], as_index=False)["Specific yield (kWh/kWp)"].sum()
    left, right = st.columns([1, 1.4])
    with left:
        st.dataframe(ach.round(1), width="stretch")
        spec_yield = hist.groupby("Site")["Specific yield (kWh/kWp)"].sum().round(1)
        st.caption("Specific yield for the period (kWh/kWp)")
        st.dataframe(spec_yield.to_frame("kWh/kWp"), width="stretch")
    with right:
        fig = go.Figure()
        for i, s in enumerate(scope):
            sub = trend[trend["Site"] == s]
            fig.add_scatter(x=sub["Week"], y=sub["Specific yield (kWh/kWp)"], name=s, mode="lines+markers", line=dict(color=PALETTE[i]))
        fig.update_layout(title="Weekly specific yield (kWh/kWp)")
        st.plotly_chart(layout(fig, 300), width="stretch")

    section("Site benchmarking")
    bench = hist.groupby("Site").agg(
        yield_mwh=("Yield (MWh)", "sum"), pr=("PR (%)", "mean"), avail=("Availability (%)", "mean"),
        spec=("Specific yield (kWh/kWp)", "mean"),
    ).reset_index()
    bench["Capacity factor (%)"] = (
        bench["yield_mwh"].fillna(0)
        / bench["Site"].map(lambda s: SITES[str(s)]["capacity_mwp"]).fillna(0)
        / (24 * days)
        * 100
    )
    bench = bench.sort_values("pr", ascending=False)
    st.dataframe(bench.rename(columns={"yield_mwh": "Yield (MWh)", "pr": "PR (%)", "avail": "Availability (%)", "spec": "Avg specific yield (kWh/kWp/day)"}).round(2), width="stretch", hide_index=True)

    solar_yield_calendar()


def solar_yield_calendar() -> None:
    """Daily yield heatmap: one cell per day, weeks as columns, shaded by yield."""
    section("Yield calendar · last 12 months", "sun")
    daily = (
        ALL_HISTORY[ALL_HISTORY["Site"].isin(scope)]
        .groupby(ALL_HISTORY["Date"].dt.normalize())["Yield (MWh)"].sum()
    )
    end = pd.Timestamp(TODAY)
    start = end - pd.Timedelta(days=364)
    start = start - pd.Timedelta(days=(start.weekday() + 1) % 7)  # back to the Sunday that opens the first week
    dates = pd.date_range(start, end)
    vals = daily.reindex(dates)
    positive = vals[vals > 0]
    cuts = positive.quantile([0.25, 0.5, 0.75]).tolist() if not positive.empty else []

    def level(v: float) -> int:
        if pd.isna(v) or v <= 0:
            return 0
        return 1 + sum(v > c for c in cuts)  # 1..4

    cells = []
    for d, v in zip(dates, vals):
        label = f"{d:%a %d %b %Y}: " + (f"{v:,.1f} MWh" if not pd.isna(v) and v > 0 else "no generation")
        cells.append(f"<div class='cal-cell cal-l{level(v)}' title='{label}'></div>")
    legend = "".join(f"<div class='cal-cell cal-l{i}'></div>" for i in range(5))
    total = float(positive.sum())
    peak = float(positive.max()) if not positive.empty else 0.0
    st.markdown(
        f"<div class='cal-wrap'><div class='cal'>{''.join(cells)}</div>"
        f"<div class='cal-foot'><span>{total:,.0f} MWh over {len(positive)} producing days · peak day {peak:,.1f} MWh</span>"
        f"<span class='cal-legend'>Less {legend} More</span></div></div>",
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------------
# 3. Weather & irradiance
# ----------------------------------------------------------------------------
def page_weather() -> None:
    section("Live irradiance")
    g = st.columns(4)
    readings = [sd.live_weather(s, now_pht()) for s in scope]
    avg = lambda key: sum(w[key] for w in readings) / len(readings)
    irradiance_bands = ((0, 400, "rgba(34,197,94,0.2)"), (400, 800, "rgba(34,197,94,0.4)"), (800, 1200, "rgba(34,197,94,0.6)"))
    g[0].plotly_chart(gauge(avg("ghi"), "GHI (W/m²)", " ", 0, 1200, irradiance_bands), width="stretch")
    g[1].plotly_chart(gauge(avg("poa"), "POA irradiance (W/m²)", " ", 0, 1200, irradiance_bands), width="stretch")
    g[2].plotly_chart(gauge(avg("dni"), "DNI (W/m²)", " ", 0, 1100), width="stretch")
    g[3].plotly_chart(gauge(avg("dhi"), "DHI (W/m²)", " ", 0, 400), width="stretch")
    today_psh = ALL_HISTORY[(ALL_HISTORY["Site"].isin(scope)) & (ALL_HISTORY["Date"].dt.date == TODAY)]["PSH (kWh/m²)"]
    psh_text = f"{today_psh.mean():.2f} kWh/m² (daily irradiation, selected plants)" if not today_psh.empty else "—"
    st.markdown(f"<div class='muted'>Peak sun hours today: {psh_text}</div>", unsafe_allow_html=True)

    section("72-hour weather forecast")
    fc = pd.concat([sd.forecast_72h(s, now_pht()).assign(Site=s) for s in scope])
    grouped = fc.groupby("Time", as_index=False).mean(numeric_only=True)
    fig = go.Figure()
    fig.add_scatter(x=grouped["Time"], y=grouped["GHI (W/m²)"], name="GHI (W/m²)", fill="tozeroy", line=dict(color=AMBER))
    fig.add_bar(x=grouped["Time"], y=grouped["Rain probability (%)"], name="Rain probability (%)", opacity=0.35, marker_color=CYAN, yaxis="y2")
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", range=[0, 100], title="%"))
    st.plotly_chart(layout(fig, 320), width="stretch")
    ext = fc[fc["Rain (mm)"] > 8]
    if not ext.empty:
        st.warning(f"Extreme weather alert: heavy rain (>8 mm/h) forecast for {ext['Site'].nunique()} site(s) within 72 h.")
    else:
        st.success("No extreme-weather alerts in the 72-hour outlook.")

    section("Rainfall, temperature & wind · history")
    hist_w = hist.groupby("Date", as_index=False).agg(rain=("Rain (mm)", "mean"), temp=("Avg temp (°C)", "mean"), wind=("Avg wind (m/s)", "mean"), psh=("PSH (kWh/m²)", "mean"))
    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure(go.Bar(x=hist_w["Date"], y=hist_w["rain"], marker_color=CYAN, name="Rain (mm, avg)"))
        fig.update_layout(title="Rainfall (mm/day, average across selected plants)")
        st.plotly_chart(layout(fig, 280), width="stretch")
    with c2:
        fig = go.Figure()
        fig.add_scatter(x=hist_w["Date"], y=hist_w["psh"], name="Peak sun hours", line=dict(color=AMBER))
        fig.add_scatter(x=hist_w["Date"], y=hist_w["temp"], name="Avg temp (°C)", line=dict(color=RED), yaxis="y2")
        fig.update_layout(title="Irradiance & temperature trend", yaxis2=dict(overlaying="y", side="right"))
        st.plotly_chart(layout(fig, 280), width="stretch")

    section("Irradiance heatmap · month × day")
    heat = hist.assign(M=hist["Date"].dt.strftime("%b %Y"), D=hist["Date"].dt.day).groupby(["M", "D"])["PSH (kWh/m²)"].mean().reset_index()
    if not heat.empty:
        pivot = heat.pivot(index="M", columns="D", values="PSH (kWh/m²)")
        fig = go.Figure(go.Heatmap(z=pivot.values, x=pivot.columns, y=pivot.index, colorscale="YlOrRd", colorbar=dict(title="PSH")))
        st.plotly_chart(layout(fig, max(260, 26 * len(pivot.index) + 80)), width="stretch")


# ----------------------------------------------------------------------------
# 4. Inverters
# ----------------------------------------------------------------------------
def page_inverters() -> None:
    fleets = {s: sd.inverter_fleet(s, TODAY).assign(Site=s) for s in scope}
    fleet = pd.concat(fleets.values(), ignore_index=True)
    section("Inverter fleet overview")
    counts = fleet["Status"].value_counts()
    k = st.columns(5)
    k[0].markdown(kpi("Inverters", f"{len(fleet)}", f"{len(scope)} plant(s)", "cyan"), unsafe_allow_html=True)
    k[1].markdown(kpi("Online", f"{counts.get('Online', 0)}", "normal operation"), unsafe_allow_html=True)
    k[2].markdown(kpi("Derated", f"{counts.get('Derated', 0)}", "warning", "amber"), unsafe_allow_html=True)
    k[3].markdown(kpi("Offline", f"{counts.get('Offline', 0)}", "critical", "red"), unsafe_allow_html=True)
    k[4].markdown(kpi("Avg efficiency", f"{fleet.loc[fleet['Status'] != 'Offline', 'Efficiency (%)'].mean():.2f}%", "online units"), unsafe_allow_html=True)

    c1, c2 = st.columns([1, 1.6])
    with c1:
        st.plotly_chart(gauge(counts.get("Online", 0) / len(fleet) * 100, "Inverter availability", vmin=0, vmax=100), width="stretch")
    with c2:
        fig = go.Figure()
        for i, s in enumerate(scope):
            sub = fleet[fleet["Site"] == s]
            fig.add_scatter(x=sub["Inverter"], y=sub["Temperature (°C)"], mode="markers", name=s, marker=dict(size=9, color=sub["Temperature (°C)"], colorscale="RdYlGn_r", showscale=i == 0, cmin=35, cmax=60))
        fig.add_hline(y=50, line_dash="dot", line_color=AMBER, annotation_text="derate threshold 50 °C")
        fig.update_layout(title="Inverter temperature monitoring (°C)")
        st.plotly_chart(layout(fig, 280), width="stretch")

    section("Efficiency, DC / AC power & faults")
    live_irr = sd.live_weather(scope[0], now_pht())["poa"]
    site_for_detail = st.selectbox("Inverter detail · plant", scope, key="inv_site")
    detail = fleets[site_for_detail].copy()
    online_mask = detail["Status"] != "Offline"
    detail["DC input (kW)"] = (detail["Rating (kW)"] * (live_irr / 1000) * 1.02 * online_mask).round(1)
    detail["AC output (kW)"] = (detail["DC input (kW)"] * detail["Efficiency (%)"] / 100).round(1)
    d1, d2 = st.columns([1.5, 1])
    with d1:
        fig = go.Figure()
        fig.add_bar(name="DC input (kW)", x=detail["Inverter"], y=detail["DC input (kW)"], marker_color="#1e3a5f")
        fig.add_bar(name="AC output (kW)", x=detail["Inverter"], y=detail["AC output (kW)"], marker_color=ACCENT)
        fig.update_layout(barmode="overlay", title=f"{site_for_detail} · DC vs AC per inverter (kW, live)")
        st.plotly_chart(layout(fig, 300), width="stretch")
    with d2:
        st.plotly_chart(
            layout(go.Figure(go.Histogram(x=detail.loc[online_mask, "Efficiency (%)"], nbinsx=20, marker_color=CYAN)).update_layout(title="Efficiency distribution (%)"), 300),
            width="stretch",
        )
    faults = detail[detail["Fault code"] != "None"][["Inverter", "Status", "Fault code", "Temperature (°C)", "Strings available", "Strings total"]]
    with st.expander(f"Fault status · {len(faults)} active code(s) at {site_for_detail}", expanded=len(faults) > 0):
        if faults.empty:
            st.success("No fault codes reported.")
        else:
            st.dataframe(faults, width="stretch", hide_index=True)

    section("Top & worst performing inverters")
    ranked = fleet.sort_values("Performance score", ascending=False)
    t1, t2 = st.columns(2)
    cols = ["Site", "Inverter", "Status", "Performance score", "Efficiency (%)", "Runtime (h)"]
    with t1:
        st.markdown("**Top 5**")
        st.dataframe(ranked[cols].head(5), width="stretch", hide_index=True)
    with t2:
        st.markdown("**Worst 5**")
        st.dataframe(ranked[cols].tail(5).iloc[::-1], width="stretch", hide_index=True)
    with st.expander("Full fleet register"):
        st.dataframe(fleet, width="stretch", hide_index=True)


# ----------------------------------------------------------------------------
# 5. Operations & maintenance
# ----------------------------------------------------------------------------
def page_maintenance() -> None:
    events = sd.event_history(30)
    events = events[events["Site"].isin(scope)]

    section("Maintenance status")
    sched = sd.maintenance_schedule(TODAY)
    sched = sched[sched["Site"].isin(scope)]
    m = st.columns(3)
    m[0].markdown(kpi("Overdue", str((sched["Status"] == "Overdue").sum()), "reschedule or escalate", "red"), unsafe_allow_html=True)
    m[1].markdown(kpi("In progress", str((sched["Status"] == "In progress").sum()), "crews on site", "amber"), unsafe_allow_html=True)
    m[2].markdown(kpi("Scheduled", str((sched["Status"] == "Scheduled").sum()), "next 60 days", "cyan"), unsafe_allow_html=True)
    st.dataframe(sched.assign(Due=sched["Due"].dt.date), width="stretch", hide_index=True, height=280)

    section("Downtime analysis & forced outages")
    dt = hist.groupby("Site").agg(downtime_h=("Downtime (h)", "sum"), outages=("Forced outage", "sum"), avail=("Availability (%)", "mean")).reset_index()
    fig = go.Figure(go.Bar(x=dt["Site"], y=dt["downtime_h"], marker_color=AMBER, text=dt["outages"].astype(str) + " forced outage day(s)", textposition="outside"))
    fig.update_layout(title="Downtime hours in period (plant-equivalent)")
    st.plotly_chart(layout(fig, 280), width="stretch")

    section("Asset reliability & health")
    rel = []
    ev_comp = events[events["Severity"] != "Normal"]
    for s in scope:
        se = ev_comp[ev_comp["Site"] == s]
        failures = max(len(se), 1)
        operating_h = 30 * 24
        mttr = se["Duration (min)"].mean() / 60 if not se.empty else 0
        mtbf = operating_h / failures
        availability_eq = mtbf / (mtbf + mttr) * 100 if mtbf + mttr else 100
        rel.append({"Site": s, "Failures (30 d)": len(se), "MTBF (h)": round(mtbf, 1), "MTTR (h)": round(mttr, 2), "Equipment availability (%)": round(availability_eq, 2)})
    rel_df = pd.DataFrame(rel)
    r1, r2 = st.columns([1, 1.4])
    with r1:
        st.dataframe(rel_df, width="stretch", hide_index=True)
    with r2:
        health = sd.asset_health()
        health = health[health["Site"].isin(scope)]
        by_class = health.groupby("Asset class", as_index=False)["Health score"].mean()
        fig = go.Figure(go.Bar(x=by_class["Health score"], y=by_class["Asset class"], orientation="h", marker_color=ACCENT))
        fig.update_layout(title="Average asset health score (%)")
        fig.update_xaxes(range=[60, 100])
        st.plotly_chart(layout(fig, 320), width="stretch")
    st.dataframe(health.sort_values("Health score"), width="stretch", hide_index=True, height=260)

    section("Predictive maintenance indicators")
    pick_site = st.selectbox("Predictive model · plant", scope, key="pdm_site")
    pdm = sd.predictive_indicators(pick_site, TODAY)
    st.dataframe(pdm.sort_values("Failure risk", key=lambda s: s.map({"High": 0, "Medium": 1, "Low": 2})), width="stretch", hide_index=True, height=300)


# ----------------------------------------------------------------------------
# 6. Analytics
# ----------------------------------------------------------------------------
def page_analytics() -> None:
    section("Performance ratio analysis")
    pr_series = hist.groupby("Date", as_index=False)["PR (%)"].mean()
    pr_series["7-day avg"] = pr_series["PR (%)"].rolling(7, min_periods=1).mean()
    fig = go.Figure()
    fig.add_scatter(x=pr_series["Date"], y=pr_series["PR (%)"], name="Daily PR (%)", mode="lines", line=dict(color="#475569", width=1))
    fig.add_scatter(x=pr_series["Date"], y=pr_series["7-day avg"], name="7-day average", line=dict(color=ACCENT, width=2))
    fig.add_hline(y=sd.PR_DESIGN * 100, line_dash="dot", line_color=AMBER, annotation_text="design PR")
    st.plotly_chart(layout(fig, 300), width="stretch")

    section("Loss analysis")
    yield_total = hist["Yield (MWh)"].sum()
    curtail = hist["Curtailed (MWh)"].sum()
    perf_loss = hist["Losses (MWh)"].sum()
    avail_loss = yield_total * (100 - hist["Availability (%)"].mean()) / hist["Availability (%)"].mean() if not hist.empty else 0
    cats = ["Net yield", "Performance loss", "Availability loss", "Curtailment"]
    vals = [yield_total, perf_loss, avail_loss, curtail]
    l1, l2 = st.columns([1.2, 1])
    with l1:
        fig = go.Figure(go.Bar(x=cats, y=vals, marker_color=[ACCENT, AMBER, CYAN, RED], text=[f"{v:,.0f}" for v in vals], textposition="outside"))
        fig.update_layout(title="Energy loss breakdown (MWh, estimated)")
        st.plotly_chart(layout(fig, 320), width="stretch")
    with l2:
        st.plotly_chart(gauge(hist["PR (%)"].mean() if not hist.empty else 0, "Period performance ratio", vmin=50, vmax=100,
                              bands=((50, 75, "rgba(127,29,29,0.4)"), (75, 82, "rgba(146,64,14,0.4)"), (82, 100, "rgba(20,83,45,0.53)"))), width="stretch")

    section("Curtailment monitoring")
    cur = hist.groupby(["Date", "Site"], as_index=False)["Curtailed (MWh)"].sum()
    fig = go.Figure()
    for i, s in enumerate(scope):
        sub = cur[cur["Site"] == s]
        fig.add_bar(x=sub["Date"], y=sub["Curtailed (MWh)"], name=s, marker_color=PALETTE[i])
    fig.update_layout(barmode="stack", title="Daily curtailed energy by plant (MWh)")
    st.plotly_chart(layout(fig, 260), width="stretch")

    section("Availability trends")
    av = hist.groupby("Date", as_index=False)[["Availability (%)", "Equipment availability (%)"]].mean()
    fig = go.Figure()
    fig.add_scatter(x=av["Date"], y=av["Availability (%)"], name="Plant availability (%)", line=dict(color=ACCENT))
    fig.add_scatter(x=av["Date"], y=av["Equipment availability (%)"], name="Equipment availability (%)", line=dict(color=CYAN))
    fig.update_yaxes(range=[93, 100.5])
    st.plotly_chart(layout(fig, 280), width="stretch")

    section("Energy forecasting · next 72 hours")
    fc = pd.concat([sd.forecast_72h(s, now_pht()).assign(Site=s) for s in scope])
    fc["Forecast AC (MW)"] = fc.apply(lambda r: sd.SITES[r["Site"]]["capacity_mwp"] * r["GHI (W/m²)"] / 1000 * sd.PR_DESIGN, axis=1)
    f_total = fc.groupby("Time", as_index=False)["Forecast AC (MW)"].sum()
    fig = go.Figure(go.Scatter(x=f_total["Time"], y=f_total["Forecast AC (MW)"], fill="tozeroy", line=dict(color=CYAN)))
    fig.update_layout(title="Forecast fleet output (MW, hourly)")
    st.plotly_chart(layout(fig, 280), width="stretch")
    st.caption(f"Forecast energy, next 72 h: {f_total['Forecast AC (MW)'].sum():,.0f} MWh (hourly MW summed)")

    section("Historical performance comparison")
    h = ALL_HISTORY[ALL_HISTORY["Site"].isin(scope)].copy()
    h["Month"] = h["Date"].dt.month
    h["Year"] = h["Date"].dt.year
    pivot = h.groupby(["Year", "Month"])["Yield (MWh)"].sum().unstack("Year")
    fig = go.Figure()
    for i, col in enumerate(pivot.columns):
        fig.add_scatter(x=pivot.index, y=pivot[col], name=str(col), mode="lines+markers", line=dict(color=PALETTE[i % len(PALETTE)]))
    fig.update_layout(title="Monthly yield by calendar month (MWh)", xaxis=dict(tickmode="array", tickvals=list(range(1, 13)), ticktext=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]))
    st.plotly_chart(layout(fig, 280), width="stretch")

    section("KPI trend analysis & portfolio economics")
    fin = sd.financials(scope, hist)
    f = st.columns(4)
    f[0].markdown(kpi("Annual revenue (est.)", f"₱{fin['revenue'] / 1e6:,.0f} M", "trailing average × 365", "cyan"), unsafe_allow_html=True)
    f[1].markdown(kpi("Annual O&M", f"₱{fin['om'] / 1e6:,.0f} M", "budgeted", "amber"), unsafe_allow_html=True)
    f[2].markdown(kpi("Invested capital", f"₱{fin['capex'] / 1e6:,.0f} M", "capex, assumed"), unsafe_allow_html=True)
    f[3].markdown(kpi("ROIC", f"{fin['roic']:.1f}%", f"payback {fin['payback_years']:.1f} yrs"), unsafe_allow_html=True)
    st.write("")
    sust = hist.agg({"Yield (MWh)": "sum", "CO₂ avoided (t)": "sum"})
    green = st.columns(4)
    green[0].markdown(kpi("CO₂ avoided", f"{sust['CO₂ avoided (t)']:,.0f} t", "period total"), unsafe_allow_html=True)
    green[1].markdown(kpi("Equivalent trees", f"{sust['CO₂ avoided (t)'] * 1000 / sd.CO2_PER_TREE_KG_YR:,.0f}", "planted-tree equivalent"), unsafe_allow_html=True)
    green[2].markdown(kpi("Households supplied", f"{sust['Yield (MWh)'] * 1000 / sd.HOUSEHOLD_KWH_YR / max(days / 365, 1e-9):,.0f}", "annualised estimate"), unsafe_allow_html=True)
    green[3].markdown(kpi("Renewable share", "100%", "solar fleet · see grid mix", "cyan"), unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# 7. Power Plant Controller (PPC)
# ----------------------------------------------------------------------------
def _ppc_store() -> dict:
    if "ppc_store" not in st.session_state:
        st.session_state["ppc_store"] = {
            name: {"mode": "Remote", "override": None, "pf": ppc.PF_DEFAULT} for name in SITE_NAMES
        }
    return st.session_state["ppc_store"]


def page_ppc() -> None:
    store = _ppc_store()
    log = st.session_state.setdefault("ppc_log", [])
    now = now_pht()

    st.markdown(
        "<div class='eyebrow'>Power plant controller</div>"
        "<div class='hero'>Active & reactive power control</div>"
        "<div class='muted'>Tracks the grid dispatch setpoint with a ramp-rate limit and a tracking deadband. "
        f"Firmware {ppc.PPC_FIRMWARE}.</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div class='notice'>Simulation: commands are validated, logged and applied to the simulated "
        "controller only. Nothing is sent to plant equipment.</div>",
        unsafe_allow_html=True,
    )
    st.write("")
    site = st.selectbox("PPC plant", scope, key="ppc_site")
    cfg = store[site]
    cap = SITES[site]["capacity_mwp"]
    s = ppc.live_state(site, now, cfg["mode"], cfg["override"], cfg["pf"])
    df = s["df"]

    section("Controller status · live")
    k = st.columns(5)
    k[0].markdown(kpi("Controller mode", cfg["mode"], s["state"], "cyan" if cfg["mode"] == "Remote" else "amber"), unsafe_allow_html=True)
    k[1].markdown(kpi("Active power setpoint", f"{s['setpoint_mw']:.2f} MW",
                      "operator override" if cfg["override"] is not None else "grid dispatch schedule"), unsafe_allow_html=True)
    k[2].markdown(kpi("Actual output", f"{s['actual_mw']:.2f} MW", f"available {s['available_mw']:.2f} MW", "cyan"), unsafe_allow_html=True)
    k[3].markdown(kpi("Tracking error", f"{s['tracking_error_mw']:+.2f} MW",
                      f"deadband ±{ppc.DEADBAND_FRACTION * cap:.2f} MW", "amber"), unsafe_allow_html=True)
    k[4].markdown(kpi("Reactive power", f"{s['q_actual']:.2f} MVAr", f"PF setpoint {cfg['pf']:.2f} lagging"), unsafe_allow_html=True)

    comm_text = "Online" if s["comm_ok"] else "Lost"
    hb_text = f"heartbeat {s['heartbeat_s']} s" if s["comm_ok"] else "no heartbeat"
    st.markdown(
        f"<div class='muted' style='margin-top:8px'>{led(status_for(s), pulse=not s['comm_ok'])}"
        f"PPC link <b>{comm_text}</b> · {hb_text} · ramp limit {s['ramp_limit_mw']:.2f} MW per "
        f"{ppc.STEP_MIN} min · {s['firmware']}</div>",
        unsafe_allow_html=True,
    )

    section("Dispatch tracking · today")
    left, right = st.columns([1.6, 1])
    with left:
        fig = go.Figure()
        fig.add_scatter(x=df["Time"], y=df["Available (MW)"], name="Available", line=dict(color="#475569", dash="dot"))
        fig.add_scatter(x=df["Time"], y=df["Setpoint (MW)"], name="Setpoint", line=dict(color=AMBER, width=2))
        fig.add_scatter(x=df["Time"], y=df["Actual (MW)"], name="Actual", fill="tozeroy", line=dict(color=ACCENT, width=2))
        fig.add_vline(x=now.replace(tzinfo=None), line_color=RED, line_dash="dash")
        fig.update_layout(title="Active power (MW), 5-minute control interval")
        st.plotly_chart(layout(fig, 340), width="stretch")
    with right:
        st.plotly_chart(gauge(ppc.deadband_compliance(df, site), "Deadband compliance (curtailed steps)"), width="stretch")
        peak_ramp = float(df["Actual (MW)"].diff().abs().max() or 0)
        progress("Peak ramp used today", peak_ramp / s["ramp_limit_mw"] * 100 if s["ramp_limit_mw"] else 0,
                 f"{peak_ramp:.2f} of {s['ramp_limit_mw']:.2f} MW")
        st.write("")
        progress("Plant output vs. rated capacity", s["actual_mw"] / cap * 100, f"{s['actual_mw']:.1f} / {cap:.0f} MW")

    grid_compliance.render(site, df, cfg, now, cap, s["ramp_limit_mw"])

    section("Reactive power control")
    fig = go.Figure()
    fig.add_scatter(x=df["Time"], y=df["Q setpoint (MVAr)"], name="Q setpoint", line=dict(color=CYAN, dash="dot"))
    fig.add_scatter(x=df["Time"], y=df["Q actual (MVAr)"], name="Q actual", line=dict(color=CYAN, width=2))
    fig.add_vline(x=now.replace(tzinfo=None), line_color=RED, line_dash="dash")
    fig.update_layout(title=f"Reactive power (MVAr) at PF setpoint {cfg['pf']:.2f} lagging")
    st.plotly_chart(layout(fig, 260), width="stretch")

    section("Operator command panel")
    st.caption(
        f"Remote commands require Remote mode and a live PPC link. Active power limits: 0 to {cap:.1f} MW. "
        f"Power factor limits: {ppc.PF_MIN:.2f} to {ppc.PF_MAX:.2f} lagging."
    )
    with st.form(key=f"ppc_form_{site}"):
        c1, c2, c3 = st.columns(3)
        new_mode = c1.radio("Controller mode", list(ppc.MODES), index=list(ppc.MODES).index(cfg["mode"]),
                            horizontal=True, key=f"ppc_mode_{site}")
        new_sp = c2.number_input("Active power setpoint (MW)", min_value=0.0, max_value=float(cap),
                                 value=float(round(s["setpoint_mw"], 2)), step=0.5, key=f"ppc_sp_{site}")
        new_pf = c3.number_input("Power factor setpoint (lagging)", min_value=ppc.PF_MIN, max_value=ppc.PF_MAX,
                                 value=float(cfg["pf"]), step=0.01, key=f"ppc_pf_{site}")
        confirm = st.checkbox("I confirm this command (simulation)", key=f"ppc_confirm_{site}")
        submitted = st.form_submit_button("Send command", type="primary")

    if submitted:
        if not confirm:
            st.warning("Tick the confirmation box before sending a command.")
        else:
            results = []
            if new_mode != cfg["mode"]:
                if new_mode == "Remote" and not s["comm_ok"]:
                    results.append(("Mode", "Remote", False, "No communication to the PPC. Mode unchanged."))
                else:
                    cfg["mode"] = new_mode
                    results.append(("Mode", new_mode, True, "Mode changed."))
            if abs(new_sp - s["setpoint_mw"]) > 1e-6:
                ok, reason = ppc.validate_command(site, "active", new_sp, cfg["mode"], s["comm_ok"])
                if ok:
                    cfg["override"] = new_sp
                results.append(("Active power", f"{new_sp:.2f} MW", ok, reason))
            if abs(new_pf - cfg["pf"]) > 1e-6:
                ok, reason = ppc.validate_command(site, "pf", new_pf, cfg["mode"], s["comm_ok"])
                if ok:
                    cfg["pf"] = round(new_pf, 2)
                results.append(("Power factor", f"{new_pf:.2f}", ok, reason))
            for kind, value, ok, reason in results:
                log.append({"Time": now.strftime("%H:%M:%S"), "Plant": site, "Command": kind,
                            "Value": value, "Result": "Accepted" if ok else "Rejected", "Reason": reason})
            if not results:
                st.info("No change: the requested values already match the controller.")
            else:
                st.toast("Command processed. See the log below.")
                st.rerun()

    if cfg["override"] is not None and st.button("Return to grid dispatch schedule", key=f"ppc_clear_{site}"):
        if cfg["mode"] == "Remote" and s["comm_ok"]:
            cfg["override"] = None
            log.append({"Time": now.strftime("%H:%M:%S"), "Plant": site, "Command": "Dispatch",
                        "Value": "schedule", "Result": "Accepted", "Reason": "Override cleared."})
            st.rerun()
        else:
            st.error("Cannot clear the override: the controller must be in Remote mode with a live link.")

    section("Command log")
    if not log:
        st.caption("No commands sent in this session.")
    else:
        view = pd.DataFrame(log[::-1][:100])
        st.dataframe(view, width="stretch", hide_index=True)

    section("PPC health · all plants")
    rows = []
    for name in SITE_NAMES:
        c = store[name]
        live = ppc.live_state(name, now, c["mode"], c["override"], c["pf"])
        rows.append({
            "Plant": name,
            "Mode": c["mode"],
            "Link": "Online" if live["comm_ok"] else "Lost",
            "Heartbeat (s)": live["heartbeat_s"],
            "Controller state": live["state"],
            "Setpoint (MW)": round(live["setpoint_mw"], 2),
            "Actual (MW)": round(live["actual_mw"], 2),
            "Tracking error (MW)": round(live["tracking_error_mw"], 2),
            "PF setpoint": c["pf"],
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def status_for(s: dict) -> str:
    """Map a controller snapshot to the portfolio status colour scheme."""
    if not s["comm_ok"]:
        return "Offline"
    if s["mode"] == "Local" or s["state"].startswith("Ramp"):
        return "Warning"
    return "Online"


# ----------------------------------------------------------------------------
# 0. Solar plant overview: profiles, specifications and period performance
# ----------------------------------------------------------------------------
def page_overview() -> None:
    st.markdown(
        "<div class='eyebrow'>Portfolio</div>"
        "<div class='hero'>Solar plant overview</div>"
        f"<div class='muted'>{len(scope)} of 3 plants · {capacity_scope:,.0f} MWp DC · "
        f"{start:%d %b} – {end:%d %b %Y}</div>",
        unsafe_allow_html=True,
    )
    st.write("")

    section("Plant profiles", "sun")
    cols = st.columns(len(scope))
    for col, name in zip(cols, scope):
        spec = SITES[name]
        row = snapshot[snapshot["Site"] == name].iloc[0]
        with col:
            st.markdown(
                f"""
                <div class="kpi" style="border-left-color:{STATUS_COLORS[row['Status']]};">
                  <div class="kpi-top">
                    <div class="label">{spec['role']}</div>
                    <div class="kpi-icon">{icon('sun', 16)}</div>
                  </div>
                  <div class="value" style="font-size:19px;">{name}</div>
                  <div class="sub">{spec['location']} · {spec['region']} · {spec['grid']} grid</div>
                  <div style="margin-top:12px;">{status_pill(row['Status'])}
                    <span class="muted">&nbsp; {row['Inverters online']} inverters online</span></div>
                  <div class="sub" style="margin-top:12px;">Output <b>{row['Output (MW)']:.2f} MW</b>
                    of {spec['capacity_mwp']:.0f} MWp · availability {row['Availability (%)']:.1f}%</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    section("Plant specifications", "target")
    spec_rows = []
    for name in scope:
        spec = SITES[name]
        h = hist[hist["Site"] == name]
        avg_daily_mwh = h["Yield (MWh)"].mean() if not h.empty else 0.0
        annual_revenue_m = avg_daily_mwh * 365 * 1000 * spec["tariff_php_kwh"] / 1e6
        spec_rows.append({
            "Plant": name,
            "Role": spec["role"],
            "Location": spec["location"],
            "Region": spec["region"],
            "Grid": spec["grid"],
            "Capacity (MWp)": spec["capacity_mwp"],
            "Inverter blocks": -(-int(spec["capacity_mwp"] * 1000) // sd.INVERTER_KW),
            "Tariff (₱/kWh)": spec["tariff_php_kwh"],
            "Capex (₱ M)": round(spec["capex_php_m_per_mwp"] * spec["capacity_mwp"], 1),
            "O&M (₱ M / yr)": round(spec["om_php_m_per_mwp"] * spec["capacity_mwp"], 2),
            "Est. revenue (₱ M / yr)": round(annual_revenue_m, 1),
            "Latitude": spec["lat"],
            "Longitude": spec["lon"],
        })
    st.dataframe(pd.DataFrame(spec_rows), width="stretch", hide_index=True)
    st.caption("Tariff, capex and O&M are placeholder assumptions. Revenue is the period-average yield annualised.")

    section("Period performance", "activity")
    perf = hist.groupby("Site").agg(
        yield_mwh=("Yield (MWh)", "sum"), target=("Target (MWh)", "sum"),
        pr=("PR (%)", "mean"), avail=("Availability (%)", "mean"),
        spec_yield=("Specific yield (kWh/kWp)", "mean"), co2=("CO₂ avoided (t)", "sum"),
    ).reindex(scope).fillna(0)
    perf["achievement"] = (perf["yield_mwh"] / perf["target"].replace(0, pd.NA) * 100).astype(float)
    perf_view = perf.rename(columns={
        "yield_mwh": "Generated (MWh)", "target": "Target (MWh)", "achievement": "Vs target (%)",
        "pr": "PR (%)", "avail": "Availability (%)", "spec_yield": "Specific yield (kWh/kWp/day)",
        "co2": "CO₂ avoided (t)",
    })
    st.dataframe(perf_view.round(2), width="stretch")

    left, right = st.columns([1, 1.4])
    with left:
        fig = go.Figure(go.Pie(
            labels=scope, values=[SITES[s]["capacity_mwp"] for s in scope], hole=0.55,
            marker=dict(colors=PALETTE[: len(scope)]), textinfo="label+percent",
        ))
        fig.update_layout(title="Capacity share (MWp)", showlegend=False)
        st.plotly_chart(layout(fig, 300), width="stretch")
    with right:
        fig = go.Figure(go.Bar(
            x=scope, y=perf["spec_yield"], marker_color=[PALETTE[i] for i in range(len(scope))],
            text=[f"{v:.1f}" for v in perf["spec_yield"]], textposition="outside",
        ))
        fig.update_layout(title="Average specific yield (kWh/kWp per day)")
        st.plotly_chart(layout(fig, 300), width="stretch")


# ----------------------------------------------------------------------------
# 8. Equipment & network: single-line diagram and per-class status
# ----------------------------------------------------------------------------
def _site_live(name: str) -> tuple[float, dict]:
    """Live AC output (MW) and the health summary for one plant."""
    row = snapshot[snapshot["Site"] == name].iloc[0]
    ac = float(row["Output (MW)"])
    return ac, eq.health_summary(name, now_pht(), "Online", ac)


def _status_cell(status: str) -> str:
    return status_pill(status)


def equipment_overview() -> None:
    section("Equipment & network status", "shield")
    now = now_pht()
    classes = ["Solar array", "Inverters", "Transformers", "Breakers", "Switchgear",
               "Other equipment", "Network", "Overall"]
    header = "".join(f"<th>{c}</th>" for c in ["Plant"] + classes)
    body = ""
    for name in scope:
        ac, health = _site_live(name)
        cells = "".join(f"<td>{_status_cell(health[c])}</td>" for c in classes)
        body += f"<tr><td><b>{name}</b></td>{cells}</tr>"
    st.markdown(
        "<div class='notice' style='padding:0;overflow-x:auto;'>"
        "<table style='width:100%;border-collapse:collapse;font-size:12px;'>"
        f"<thead><tr style='text-align:left;color:var(--muted);'>{header}</tr></thead>"
        f"<tbody>{body}</tbody></table></div>",
        unsafe_allow_html=True,
    )
    st.write("")
    for name in scope:
        ac, _ = _site_live(name)
        with st.expander(f"{name} · single-line diagram", expanded=len(scope) == 1):
            st.plotly_chart(eq.sld_figure(name, now, ac), width="stretch", key=f"sld_ov_{name}")


def page_equipment() -> None:
    now = now_pht()
    st.markdown(
        "<div class='eyebrow'>Equipment & network</div>"
        "<div class='hero'>Plant equipment status</div>"
        "<div class='muted'>Solar array, inverters, transformers, breakers, switchgear, other "
        "equipment, and telemetry network for each plant.</div>",
        unsafe_allow_html=True,
    )
    st.write("")
    site = st.selectbox("Plant", scope, key="eq_site")
    ac, health = _site_live(site)
    day = now.date()

    section("Health by system", "shield")
    tiles = ["Solar array", "Inverters", "Transformers", "Breakers", "Switchgear", "Other equipment", "Network", "Overall"]
    for start_i in (0, 4):
        cols = st.columns(4)
        for col, name in zip(cols, tiles[start_i:start_i + 4]):
            col.markdown(
                f"<div class='kpi'><div class='kpi-top'><div class='label'>{name}</div></div>"
                f"<div style='margin-top:10px'>{status_pill(health[name])}</div></div>",
                unsafe_allow_html=True,
            )
        st.write("")

    tab_names = ["Single-line diagram", "Solar array", "Inverters", "Transformers",
                 "Breakers & switchgear", "Other equipment", "Network"]
    tabs = st.tabs(tab_names)

    with tabs[0]:
        st.plotly_chart(eq.sld_figure(site, now, ac), width="stretch", key=f"sld_{site}")
        st.caption("Box and line colour show status. Breaker squares on the MV bus show each breaker's position.")

    with tabs[1]:
        arr = eq.array_summary(site, day)
        k = st.columns(4)
        k[0].markdown(kpi("Modules", f"{arr['modules']:,}", f"{arr['module_wp']} Wp each"), unsafe_allow_html=True)
        k[1].markdown(kpi("Strings", f"{arr['strings']:,}", f"{arr['modules_per_string']} modules per string"), unsafe_allow_html=True)
        k[2].markdown(kpi("Soiling loss", f"{arr['soiling_loss_pct']:.1f}%", "clean if above 3.5%", "amber"), unsafe_allow_html=True)
        k[3].markdown(kpi("Hotspot modules", f"{arr['hotspot_modules']:,}", f"string faults {arr['string_faults']}", "red" if arr['hotspot_modules'] > 20 else ""), unsafe_allow_html=True)
        st.write("")
        st.markdown(f"Module mismatch loss **{arr['mismatch_loss_pct']:.2f}%** · array status {status_pill(arr['status'])}",
                    unsafe_allow_html=True)
        st.write("")
        st.dataframe(eq.string_table(site, day), width="stretch", hide_index=True, height=360)

    with tabs[2]:
        fleet = sd.inverter_fleet(site, day)
        counts = fleet["Status"].value_counts()
        k = st.columns(4)
        k[0].markdown(kpi("Inverter blocks", f"{len(fleet)}", f"{sd.INVERTER_KW} kW each"), unsafe_allow_html=True)
        k[1].markdown(kpi("Online", f"{counts.get('Online', 0)}", "normal"), unsafe_allow_html=True)
        k[2].markdown(kpi("Derated", f"{counts.get('Derated', 0)}", "warning", "amber"), unsafe_allow_html=True)
        k[3].markdown(kpi("Offline", f"{counts.get('Offline', 0)}", "critical", "red"), unsafe_allow_html=True)
        st.write("")
        st.dataframe(fleet, width="stretch", hide_index=True, height=420)

    with tabs[3]:
        tx = eq.transformers(site, day, ac)
        st.dataframe(tx, width="stretch", hide_index=True)
        st.caption("Load is the live AC output shared across transformers. Oil temperature above 70 °C raises a warning.")

    with tabs[4]:
        cb = eq.breakers(site, day)
        st.markdown("**Breakers**")
        st.dataframe(cb, width="stretch", hide_index=True, height=340)
        st.markdown("**Switchgear**")
        st.dataframe(eq.switchgear(site, day), width="stretch", hide_index=True)

    with tabs[5]:
        st.dataframe(eq.other_equipment(site, day), width="stretch", hide_index=True)

    with tabs[6]:
        grid = eq.grid_connection(site, now, ac)
        k = st.columns(4)
        k[0].markdown(kpi("Point of connection", grid["Point of connection"], "grid interface", "cyan"), unsafe_allow_html=True)
        k[1].markdown(kpi("Voltage", f"{grid['Voltage (kV)']:.2f} kV", "at point of connection"), unsafe_allow_html=True)
        k[2].markdown(kpi("Frequency", f"{grid['Frequency (Hz)']:.3f} Hz", "nominal 60 Hz"), unsafe_allow_html=True)
        k[3].markdown(kpi("Export", f"{grid['Export (MW)']:.2f} MW", f"power factor {grid['Power factor']:.3f}"), unsafe_allow_html=True)
        st.write("")
        st.dataframe(eq.network(site, now), width="stretch", hide_index=True)


def page_overview_full() -> None:
    page_overview()
    st.write("")
    equipment_overview()


ROOT_CAUSE = {
    "Communication": "Gateway or network path interrupted. Check the site router, power supply and radio or fibre link.",
    "Inverter": "Inverter fault or derate. Read the fault register and check DC input and cabinet temperature.",
    "Weather": "Heavy rain is reducing irradiance. Expected output loss, not an equipment fault.",
    "BESS": "Battery thermal or cell-balance deviation. Check HVAC, BMS cell data and rack temperatures.",
}
ACKS_KEY = "alarm_acks"


def page_alarm_center() -> None:
    now = now_pht()
    acks: dict = st.session_state.setdefault(ACKS_KEY, {})
    base = sd.alarms_snapshot(now)
    extra = pd.DataFrame([a for name in scope for a in bess.bess_alarms(name, now)], columns=base.columns)
    live = pd.concat([base, extra], ignore_index=True)
    live = live[live["Site"].isin(scope)].reset_index(drop=True)
    live["Alarm ID"] = live["Site"] + " | " + live["Category"] + " | " + live["Asset"]
    live["Ack"] = live["Alarm ID"].map(lambda i: "Acknowledged" if i in acks else "Open")
    live["Acknowledged at"] = live["Alarm ID"].map(lambda i: acks.get(i, ""))
    live["Root cause"] = live["Category"].map(ROOT_CAUSE).fillna("Review the asset log.")
    open_alarms = live[live["Ack"] == "Open"]

    st.markdown(
        "<div class='eyebrow'>Alarm management</div>"
        "<div class='hero'>Alarm center</div>"
        "<div class='muted'>Live alarms for the selected plants. Acknowledge to record who has seen an "
        "alarm; acknowledgements last for this browser session.</div>",
        unsafe_allow_html=True,
    )
    st.write("")
    k = st.columns(4)
    k[0].markdown(kpi("Open alarms", str(len(open_alarms)), "awaiting acknowledgement", "cyan"), unsafe_allow_html=True)
    k[1].markdown(kpi("Critical (open)", str(int((open_alarms["Severity"] == "Critical").sum())),
                      "immediate action", "red"), unsafe_allow_html=True)
    k[2].markdown(kpi("Warning (open)", str(int((open_alarms["Severity"] == "Warning").sum())),
                      "investigate", "amber"), unsafe_allow_html=True)
    k[3].markdown(kpi("Acknowledged", str(len(live) - len(open_alarms)), "this session"), unsafe_allow_html=True)

    tab_active, tab_history, tab_maint = st.tabs(["Active alarms", "History & timeline", "Maintenance & reliability"])

    with tab_active:
        if live.empty:
            st.success("No active alarms across selected plants.")
        else:
            order = live["Severity"].map({"Critical": 0, "Warning": 1}).fillna(2)
            view = live.assign(_o=order).sort_values(["_o", "Ack"]).drop(columns="_o")
            st.dataframe(
                view[["Time", "Site", "Severity", "Category", "Message", "Asset", "Ack", "Acknowledged at", "Root cause"]],
                width="stretch", hide_index=True,
            )
            ids = list(dict.fromkeys(open_alarms["Alarm ID"]))
            st.multiselect("Select open alarms to acknowledge", ids, key="ack_pick",
                                   help="Several alarms can share one asset; they are acknowledged together.")
            st.button("Acknowledge selected", key="ack_btn", disabled=not ids,
                      on_click=_acknowledge, args=(now.strftime("%d %b %H:%M"),))

        section("AI alarm summary")
        if not ai_assistant.api_key_available():
            st.info("Add your key to the .env file (ANTHROPIC_API_KEY=...) to enable AI alarm summaries.")
        elif st.button("Summarize active alarms", key="ai_alarm_summary"):
            with st.spinner("Summarizing with Claude..."):
                try:
                    summary = ai_assistant.summarize_alarms(live[["Time", "Site", "Severity", "Category", "Message", "Ack"]].to_dict("records"))
                    st.markdown(f"<div class='notice'>{summary}</div>", unsafe_allow_html=True)
                except anthropic.APIError as exc:
                    st.error(f"AI summary unavailable: {exc.__class__.__name__}. Check the API key and network.")

    with tab_history:
        events = sd.event_history(14)
        events = events[events["Site"].isin(scope)].copy()
        events["When"] = pd.to_datetime(events["Date"].dt.strftime("%Y-%m-%d") + " " + events["Time"])
        fig = go.Figure()
        for sev, color in [("Critical", RED), ("Warning", AMBER), ("Normal", ACCENT)]:
            sub = events[events["Severity"] == sev]
            fig.add_scatter(
                x=sub["When"], y=sub["Category"], mode="markers", name=sev,
                marker=dict(color=color, size=sub["Duration (min)"].clip(4, 240) / 12),
                text=sub["Event"] + " · " + sub["Site"], hovertemplate="%{text}<br>%{x}<extra></extra>",
            )
        fig.update_layout(title="Event timeline · last 14 days (marker size = duration)")
        st.plotly_chart(layout(fig, 340), width="stretch")
        st.dataframe(
            events[["Date", "Time", "Site", "Category", "Severity", "Event", "Duration (min)"]].head(150),
            width="stretch", hide_index=True, height=320,
        )

    with tab_maint:
        page_maintenance()


def _acknowledge(stamp: str) -> None:
    acks = st.session_state.setdefault(ACKS_KEY, {})
    for alarm_id in st.session_state.get("ack_pick", []):
        acks[alarm_id] = stamp
    st.session_state["ack_pick"] = []


# ----------------------------------------------------------------------------
# Overview (single screen): single-line diagram, KPIs, alarms, equipment status
# ----------------------------------------------------------------------------
OVERVIEW_MODE_KEY = "ov_mode"
OVERVIEW_MODES = ["Telemetry", "Simulation"]


def hmi_alarms() -> None:
    """Open alarm counts and the most severe items for the selected telemetry plants."""
    alarms = sd.alarms_snapshot(now_pht())
    alarms = alarms[alarms["Site"].isin(scope)]
    crit = int((alarms["Severity"] == "Critical").sum())
    warn = int((alarms["Severity"] == "Warning").sum())
    st.markdown(
        f"<div class='hmi-row' style='margin-bottom:6px;'><span class='muted'>Open alarms</span>"
        f"<span><b style='color:var(--red-text);'>{crit}</b> critical · <b style='color:var(--amber-text);'>{warn}</b> warning</span></div>",
        unsafe_allow_html=True,
    )
    if alarms.empty:
        st.success("No open alarms in the selected plants.")
        return
    order = {"Critical": 0, "Warning": 1}
    top = alarms.assign(_rank=alarms["Severity"].map(order).fillna(2)).sort_values("_rank").head(3)
    st.dataframe(top[["Asset", "Severity", "Message"]], width="stretch", hide_index=True, height=120)


def _overview_intraday(site: str) -> None:
    """Compact today's AC output curve, matching the plant-performance page, with a now-marker."""
    prof = sd.intraday_profile(site, TODAY)
    fig = go.Figure(go.Scatter(x=prof["Time"], y=prof["AC output (MW)"], mode="lines",
                               line=dict(width=2, color=ACCENT), fill="tozeroy",
                               fillcolor="rgba(34,197,94,0.15)"))
    fig.add_vline(x=now_pht().replace(tzinfo=None), line_color=RED, line_dash="dash")
    fig.update_layout(title="Output today (MW)", showlegend=False)
    st.plotly_chart(layout(fig, 140), width="stretch", key=f"ov_intra_{site}")


def _overview_inverter_status(fleet: pd.DataFrame) -> None:
    """Every inverter at the site as a coloured square; counts summarised above the grid."""
    mapped = {"Online": "Online", "Derated": "Warning", "Offline": "Offline"}
    counts = fleet["Status"].value_counts()
    chips = " ".join(
        f"<span class='pill' style='background:transparent;color:var(--ink);border:1px solid var(--line);'>"
        f"{status} {int(counts.get(status, 0))}</span>" for status in ["Online", "Derated", "Offline"])
    cells = "".join(
        f"<div title='{u['Inverter']} · {u['Status']}' style='height:12px;border-radius:2px;"
        f"background:{sim_sld.STATUS_COLORS.get(mapped.get(u['Status'], 'Offline'), '#64748b')};'></div>"
        for _, u in fleet.iterrows())
    st.markdown(f"<div style='display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px;'>{chips}</div>"
                f"<div style='display:grid;grid-template-columns:repeat(12,1fr);gap:4px;'>{cells}</div>",
                unsafe_allow_html=True)


def _overview_energy(site: str) -> None:
    """Daily yield against target for the last 14 days at the selected plant."""
    d = (hist[hist["Site"] == site].groupby("Date", as_index=False)[["Yield (MWh)", "Target (MWh)"]]
         .sum().tail(14))
    fig = go.Figure()
    fig.add_bar(name="Yield", x=d["Date"], y=d["Yield (MWh)"], marker_color=ACCENT)
    fig.add_scatter(name="Target", x=d["Date"], y=d["Target (MWh)"], mode="lines", line=dict(color=CYAN, width=2))
    fig.update_layout(title="Daily energy, last 14 days (MWh)", showlegend=False)
    st.plotly_chart(layout(fig, 140), width="stretch", key=f"ov_energy_{site}")


def _overview_weather(wx: dict) -> None:
    """Live site conditions for the selected plant."""
    tiles = [("POA irradiance", f"{wx['poa']:.0f} W/m²"), ("Module temp", f"{wx['module_c']} °C"),
             ("Ambient", f"{wx['ambient_c']} °C"), ("Wind", f"{wx['wind_ms']} m/s"),
             ("Humidity", f"{wx['humidity_pct']} %"), ("Rain", f"{wx['rain_mm_h']} mm/h")]
    cells = "".join(
        f"<div style='border:1px solid var(--line);border-radius:6px;padding:5px 8px;background:var(--panel2);'>"
        f"<div class='muted' style='font-size:10px;text-transform:uppercase;letter-spacing:.04em;'>{label}</div>"
        f"<div style='font-size:16px;font-weight:600;color:var(--ink-strong);'>{value}</div></div>"
        for label, value in tiles)
    st.markdown(f"<div class='muted' style='font-size:11px;margin-bottom:4px;'>Site conditions · {wx['condition']}</div>"
                f"<div style='display:grid;grid-template-columns:repeat(3,1fr);gap:6px;'>{cells}</div>",
                unsafe_allow_html=True)


def _overview_telemetry_body(site: str) -> None:
    now = now_pht()
    ac, _ = _site_live(site)
    wx = sd.live_weather(site, now)
    left, right = st.columns([2.3, 1])
    with left:
        fig = sim_sld.draw_sld(sim_sld.telemetry_model(site, now, ac), height=420)
        st.plotly_chart(fig, width="stretch", key=f"ov_sld_{site}")
    with right:
        section("Inverter status · " + site)
        _overview_inverter_status(sd.inverter_fleet(site, TODAY))
        section("Alarms · selected plants")
        hmi_alarms()
    b1, b2, b3 = st.columns([1.2, 1.2, 1])
    with b1:
        _overview_intraday(site)
    with b2:
        _overview_energy(site)
    with b3:
        _overview_weather(wx)


def _overview_sim_kpis(state) -> None:
    row = state.latest
    cols = st.columns(4)
    cols[0].markdown(kpi("PPC output (measured)", f"{row['PPC output (MW)']:.2f} MW",
                         f"setpoint {row['Setpoint (MW)']:.2f} MW"), unsafe_allow_html=True)
    cols[1].markdown(kpi("Available solar", f"{row['Available (MW)']:.2f} MW",
                         f"fault loss {row['Fault loss (MW)']:.2f} MW", "cyan"), unsafe_allow_html=True)
    cols[2].markdown(kpi("Grid export", f"{row['Grid export (MW)']:.2f} MW",
                         f"battery {row['Battery (MW)']:+.2f} MW", "amber"), unsafe_allow_html=True)
    cols[3].markdown(kpi("Battery SOC", f"{row['SOC (%)']:.1f} %",
                         f"{row['Stored energy (MWh)']:.2f} MWh stored", "cyan"), unsafe_allow_html=True)


def _overview_breaker_tiles(model: dict) -> None:
    """Breaker positions from the simulation model, as compact Closed/Open tiles."""
    items = [(g["breaker"]["label"], g["breaker"]["closed"]) for g in model["groups"]]
    items.append(("CB-LV", model["lv_breaker"]["closed"]))
    items.append(("CB-GRID", model["grid"]["breaker"]["closed"]))
    tiles = "".join(
        f"<div style='flex:1;min-width:84px;border:1px solid var(--line);border-radius:6px;padding:6px 8px;"
        f"background:var(--panel2);'><div class='muted' style='font-size:11px;'>{label}</div>"
        f"<div style='font-weight:600;color:{'var(--accent-text)' if closed else 'var(--muted)'};'>"
        f"{'Closed' if closed else 'Open'}</div></div>"
        for label, closed in items
    )
    st.markdown(f"<div style='display:flex;gap:6px;margin:6px 0 2px;'>{tiles}</div>", unsafe_allow_html=True)


def _overview_inverter_bars(units: list[dict]) -> None:
    """One bar per inverter: output as a share of its rated AC, coloured by status."""
    cells = ""
    for u in units:
        rated = max(float(u["Rated AC (MW)"]), 1e-9)
        frac = max(0.0, min(1.0, float(u["Output (MW)"]) / rated)) * 100
        color = sim_sld.STATUS_COLORS.get(u["Status"], "#64748b")
        cells += (f"<div title='{u['Inverter']} · {u['Status']} · {u['Output (MW)']:.2f} MW' "
                  f"style='font-size:10px;color:var(--muted);'>{u['Inverter'][-2:]}"
                  f"<div style='height:6px;background:var(--line);border-radius:3px;overflow:hidden;'>"
                  f"<div style='height:6px;width:{frac:.0f}%;background:{color};'></div></div></div>")
    st.markdown(f"<div style='display:grid;grid-template-columns:repeat(5,1fr);gap:6px 8px;'>{cells}</div>",
                unsafe_allow_html=True)


def _overview_sim_body() -> None:
    """Simulation view of the overview. Advances the shared clock on each 1 s refresh."""
    state = sim_page._state()
    sim_engine.advance_clock(state, time.monotonic())
    latest = state.latest
    if latest is None:
        st.error("Simulation data is unavailable.")
        return
    _overview_sim_kpis(state)
    model = sim_sld.simulation_model(state)
    _overview_breaker_tiles(model)
    left, right = st.columns([2.3, 1])
    with left:
        fig = sim_sld.draw_sld(model, height=420)
        st.plotly_chart(fig, width="stretch", key="ov_sld_sim")
    with right:
        section("Active alarms · simulation")
        active = state.alarms.active_records()
        if not active:
            st.success("No active simulation alarms.")
        else:
            frame = pd.DataFrame([{"Severity": r.severity, "Equipment": r.equipment,
                                   "Issue": r.description} for r in active[:5]])
            st.dataframe(frame, width="stretch", hide_index=True, height=178)
            st.caption(f"{len(active)} active. Acknowledge and review history in the Simulation Center.")
        section("Inverter status · simulation")
        counts: dict[str, int] = {}
        for unit in state.inverters:
            counts[unit.status] = counts.get(unit.status, 0) + 1
        chips = " ".join(
            f"<span class='pill' style='background:transparent;color:var(--ink);border:1px solid var(--line);'>"
            f"{status} {count}</span>" for status, count in counts.items()
        )
        st.markdown(f"<div style='display:flex;gap:6px;flex-wrap:wrap;'>{chips}</div>", unsafe_allow_html=True)
        section("Inverter output · % of rated AC")
        _overview_inverter_bars(latest["_units"])
        st.caption(f"Simulated clock {state.sim_time:%H:%M} · {'running' if state.running else 'paused'} · "
                   f"scenario {state.scenario}")


def page_executive() -> None:
    """Single-screen overview: single-line diagram first, then KPIs, alarms and equipment."""
    seg_col, plant_col = st.columns([1.2, 1])
    with seg_col:
        mode = st.segmented_control("Data source", OVERVIEW_MODES, default="Telemetry", key=OVERVIEW_MODE_KEY,
                                    label_visibility="collapsed") or "Telemetry"
    if mode == "Simulation":
        st.markdown(
            "<div class='notice' style='border-left:3px solid var(--amber-text);'>"
            "<b>Simulation Mode - Demonstration Only.</b> Diagram and values reflect the Simulation Center state, "
            "not plant data. No commands are sent to equipment.</div>",
            unsafe_allow_html=True,
        )
        st.fragment(run_every="1s")(_overview_sim_body)()
        return
    exec_kpis("primary")
    with plant_col:
        site = st.selectbox("Plant", scope, key="ov_sld_site", label_visibility="collapsed")
    _overview_telemetry_body(site)
    _overview_analytics()


def _overview_analytics() -> None:
    """Scrollable analytics below the one-screen frame: secondary KPIs, computed insights and trends."""
    section("Performance analytics · selected period")
    exec_kpis("secondary")
    if hist.empty:
        st.info("No history for the selected plants.")
        return
    per = (hist.groupby("Site").agg(yield_mwh=("Yield (MWh)", "sum"), target=("Target (MWh)", "sum"),
                                    pr=("PR (%)", "mean"), avail=("Availability (%)", "mean"))
           .reindex(scope))
    per["achv"] = per["yield_mwh"] / per["target"].replace(0, pd.NA) * 100
    per = per.dropna(subset=["pr", "achv", "avail"])
    if per.empty:
        return
    alarms = sd.alarms_snapshot(now_pht())
    crit = alarms[alarms["Site"].isin(scope) & (alarms["Severity"] == "Critical")]["Site"].value_counts()
    best_pr = str(per["pr"].idxmax())
    worst_achv = str(per["achv"].idxmin())
    low_avail = str(per["avail"].idxmin())
    k = st.columns(4)
    k[0].markdown(kpi("Best performance ratio", f"{per.at[best_pr, 'pr']:.1f}%", best_pr, "cyan"), unsafe_allow_html=True)
    k[1].markdown(kpi("Largest shortfall vs target", f"{per.at[worst_achv, 'achv']:.1f}%",
                      f"{worst_achv} · share of target achieved", "amber"), unsafe_allow_html=True)
    k[2].markdown(kpi("Lowest availability", f"{per.at[low_avail, 'avail']:.2f}%", low_avail, "amber"),
                  unsafe_allow_html=True)
    k[3].markdown(kpi("Critical alarms now", f"{int(crit.sum())}",
                      f"most at {crit.index[0]}" if len(crit) else "none open", "red"), unsafe_allow_html=True)

    m = ALL_HISTORY[ALL_HISTORY["Site"].isin(scope)].copy()
    m["Month"] = m["Date"].dt.to_period("M").astype(str)
    mon = m.groupby("Month", as_index=False)[["Yield (MWh)", "Target (MWh)"]].sum()
    mon = mon[mon["Month"] < TODAY.strftime("%Y-%m")].tail(12)  # exclude the month still in progress
    c1, c2 = st.columns([1.6, 1])
    with c1:
        fig = go.Figure()
        fig.add_bar(name="Yield", x=mon["Month"], y=mon["Yield (MWh)"], marker_color=ACCENT)
        fig.add_scatter(name="Target", x=mon["Month"], y=mon["Target (MWh)"], mode="lines", line=dict(color=CYAN, width=2))
        fig.update_layout(title="Monthly yield vs target, last 12 full months (MWh)")
        st.plotly_chart(layout(fig, 260), width="stretch", key="ov_monthly")
    with c2:
        fig = go.Figure(go.Bar(x=per.index, y=per["pr"], marker_color=ACCENT,
                               text=[f"{v:.1f}%" for v in per["pr"]], textposition="outside"))
        fig.update_layout(title="Performance ratio by plant (period)")
        st.plotly_chart(layout(fig, 260), width="stretch", key="ov_pr_sites")


def page_solar_ops() -> None:
    t_perf, t_wx, t_an, t_det = st.tabs(
        ["Plant performance", "Weather & irradiance", "Analytics & insights", "Plant details"])
    with t_perf:
        page_plant_performance()
    with t_wx:
        page_weather()
    with t_an:
        page_analytics()
    with t_det:
        section("Financial & environmental indicators")
        exec_kpis("secondary")
        st.write("")
        page_overview()
        st.write("")
        equipment_overview()


def page_inverter_analytics() -> None:
    t_inv, t_eq = st.tabs(["Inverter fleet", "Equipment & network"])
    with t_inv:
        page_inverters()
    with t_eq:
        page_equipment()


PAGES = {
    "Executive overview": page_executive,
    "Philippines asset map": page_control_center,
    "Solar operations": page_solar_ops,
    "BESS operations": lambda: bess_page.render(scope, now_pht()),
    "PPC control center": page_ppc,
    "Inverter analytics": page_inverter_analytics,
    "Alarm center": page_alarm_center,
    "Reports & downloads": lambda: report_page.render(scope, ALL_HISTORY, snapshot, now_pht(), TODAY),
    "Simulation Center": sim_page.render,
}

if not scope:
    st.warning("Select at least one plant in the sidebar.")
    st.stop()

PAGES[section_name]()

st.write("")
st.caption(
    "Simulated SCADA telemetry, weather and finance assumptions (solar_data.py). "
    "Tariffs, capex and O&M are placeholders. Not for investment or operational decisions until connected to verified sources."
)

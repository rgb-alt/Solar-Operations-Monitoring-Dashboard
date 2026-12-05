from datetime import date, datetime, timedelta, timezone
import math
import random

import pandas as pd
import streamlit as st


st.set_page_config(
    page_title="Solar Operations | Philippines",
    page_icon="☀️",
    layout="wide",
    initial_sidebar_state="expanded",
)

PLANTS = {
    "North Luzon Remote": {
        "location": "Ilocos Norte",
        "type": "Remote site",
        "capacity_kw": 1850,
        "capex_php": 112_000_000,
        "tariff_php_kwh": 6.25,
        "annual_om_php": 4_250_000,
        "yield_kwh_kw_year": 1510,
        "latitude": 18.2,
        "color": "#22c55e",
    },
    "Central Visayas Remote": {
        "location": "Bohol",
        "type": "Remote site",
        "capacity_kw": 1420,
        "capex_php": 91_500_000,
        "tariff_php_kwh": 6.70,
        "annual_om_php": 3_600_000,
        "yield_kwh_kw_year": 1460,
        "latitude": 9.8,
        "color": "#38bdf8",
    },
    "Metro Manila Central": {
        "location": "Metro Manila",
        "type": "Central site",
        "capacity_kw": 980,
        "capex_php": 73_000_000,
        "tariff_php_kwh": 7.10,
        "annual_om_php": 3_050_000,
        "yield_kwh_kw_year": 1390,
        "latitude": 14.6,
        "color": "#f59e0b",
    },
}

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');
    :root { --ink: #e8f0f7; --muted: #91a4b7; --panel: #111d2a; --line: #223447; }
    .stApp { background: #0a121b; color: var(--ink); }
    html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
    h1, h2, h3 { font-family: 'Space Grotesk', sans-serif !important; color: var(--ink); }
    [data-testid="stSidebar"] { background: #0d1823; border-right: 1px solid var(--line); }
    [data-testid="stMetric"] {
      background: linear-gradient(145deg, #132130, #101b27);
      border: 1px solid var(--line); padding: 18px 20px; border-radius: 14px;
    }
    [data-testid="stMetricLabel"] { color: #a7b8c8; }
    [data-testid="stMetricValue"] { color: #f3f7fb; font-family: 'Space Grotesk', sans-serif; }
    .eyebrow { color: #53d68a; text-transform: uppercase; letter-spacing: .15em; font-size: 11px; font-weight: 700; }
    .hero-title { font-family: 'Space Grotesk', sans-serif; font-size: 34px; font-weight: 700; margin: 3px 0 2px; }
    .subtle { color: var(--muted); font-size: 13px; }
    .site-card {
      background: linear-gradient(145deg, #142333, #101b27); border: 1px solid var(--line);
      border-radius: 14px; padding: 17px 18px; min-height: 130px; margin-bottom: 4px;
    }
    .site-name { font-family: 'Space Grotesk', sans-serif; font-size: 16px; font-weight: 600; }
    .site-location { color: var(--muted); font-size: 12px; margin-top: 2px; }
    .site-value { font-family: 'Space Grotesk', sans-serif; font-size: 23px; margin-top: 17px; }
    .site-meta { color: #a7b8c8; font-size: 12px; }
    .status-dot { color: #53d68a; font-size: 12px; }
    .section-label { font-family: 'Space Grotesk', sans-serif; font-weight: 600; font-size: 18px; margin: 8px 0 12px; }
    .notice { color: #a9bac9; background: #111e2a; border: 1px solid #26394b; border-radius: 10px; padding: 11px 14px; font-size: 12px; }
    [data-testid="stSlider"] label, [data-testid="stSelectbox"] label { color: #b7c8d8; }
    [data-testid="stExpander"] { background: #101b27; border: 1px solid var(--line); border-radius: 12px; }
    .sim-banner {
      background: linear-gradient(110deg, #123426, #142333 70%); border: 1px solid #28533e;
      padding: 18px 22px; border-radius: 14px; margin: 6px 0 16px;
    }
    .sim-title { font-family: 'Space Grotesk', sans-serif; font-size: 19px; font-weight: 600; }
    .sim-subtitle { color: #a7b8c8; font-size: 12px; margin-top: 3px; }
    .stCaption { color: #91a4b7 !important; }
    .live-badge {
      display: inline-block; color: #68e39a; background: #123426; border: 1px solid #28533e;
      border-radius: 999px; padding: 5px 10px; font-size: 11px; font-weight: 700;
      letter-spacing: .04em;
    }
    .live-card {
      background: linear-gradient(145deg, #142333, #101b27); border: 1px solid var(--line);
      border-radius: 14px; padding: 16px; height: 100%;
    }
    .live-card-top { display: flex; justify-content: space-between; gap: 8px; align-items: center; }
    .live-weather { font-size: 12px; color: #adbdcc; }
    .live-power { font-family: 'Space Grotesk', sans-serif; font-size: 24px; font-weight: 700; margin-top: 12px; }
    .live-detail { color: #9aafc1; font-size: 12px; margin-top: 5px; }
    @media (max-width: 760px) {
      .hero-title { font-size: 28px; }
      [data-testid="stMetric"] { padding: 12px; }
      .live-power { font-size: 20px; }
    }
    div[data-testid="stPlotlyChart"], div[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data
def make_demo_data() -> pd.DataFrame:
    """Create reproducible illustrative daily telemetry for the three plants."""
    end_day = date.today()
    start_day = end_day - timedelta(days=179)
    records = []

    for plant_name, plant in PLANTS.items():
        rng = random.Random(plant_name)
        day = start_day
        while day <= end_day:
            day_of_year = day.timetuple().tm_yday
            seasonal = 0.94 + 0.08 * math.sin((day_of_year - 80) * 2 * math.pi / 365)
            weather = rng.uniform(0.70, 1.06)
            weekday_effect = 1.0 if day.weekday() < 5 else 0.985
            forecast_kwh = (
                plant["capacity_kw"]
                * plant["yield_kwh_kw_year"]
                / 365
                * seasonal
                * weekday_effect
            )
            generation_kwh = forecast_kwh * weather
            availability = min(99.9, max(94.0, rng.gauss(98.8, 0.7)))
            irradiance = generation_kwh / plant["capacity_kw"] * 1.34
            records.append(
                {
                    "date": pd.Timestamp(day),
                    "plant": plant_name,
                    "generation_kwh": generation_kwh,
                    "forecast_kwh": forecast_kwh,
                    "availability_pct": availability,
                    "irradiance_kwh_m2": irradiance,
                }
            )
            day += timedelta(days=1)
    return pd.DataFrame(records)


def php(value: float, compact: bool = False) -> str:
    if compact and abs(value) >= 1_000_000:
        return f"₱{value / 1_000_000:,.1f}M"
    return f"₱{value:,.0f}"


def build_live_snapshot(
    site_names: list[str], daily_data: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Create minute-bucketed demo telemetry for the live operations panel."""
    now = datetime.now(timezone(timedelta(hours=8)))
    hour = now.hour + now.minute / 60
    sun_factor = max(0.0, math.sin(math.pi * (hour - 6) / 12))
    minute_bucket = int(now.timestamp() // 60)
    site_rows = []
    inverter_rows = []
    alarm_rows = []

    for plant_name in site_names:
        plant = PLANTS[plant_name]
        weather_rng = random.Random(f"{plant_name}-{minute_bucket}")
        clouds = weather_rng.randint(8, 88)
        if clouds >= 76:
            condition = "Rain showers" if weather_rng.random() < 0.45 else "Overcast"
            weather_icon = "🌧️" if condition == "Rain showers" else "☁️"
        elif clouds >= 48:
            condition, weather_icon = "Cloudy", "☁️"
        elif clouds >= 25:
            condition, weather_icon = "Partly cloudy", "⛅"
        else:
            condition, weather_icon = "Sunny", "☀️"

        irradiance = 900 * sun_factor * (1 - 0.72 * clouds / 100)
        temperature = weather_rng.randint(26, 34)
        inverter_count = math.ceil(plant["capacity_kw"] / 350)
        inverter_capacity = plant["capacity_kw"] / inverter_count
        status_rng = random.Random(f"{plant_name}-{now.date()}-inverters")
        online_capacity = 0.0
        site_inverters = []
        for inverter_number in range(1, inverter_count + 1):
            roll = status_rng.random()
            if roll < 0.012:
                status = "Offline"
                severity = "Critical"
            elif roll < 0.065:
                status = "Derated"
                severity = "Warning"
            else:
                status = "Online"
                severity = "Normal"

            if status == "Online":
                online_capacity += inverter_capacity
            elif status == "Derated":
                online_capacity += inverter_capacity * 0.65
            inverter = {
                "Plant": plant_name,
                "Inverter": f"INV-{inverter_number:02d}",
                "Status": status,
                "AC output (kW)": (
                    inverter_capacity
                    * (irradiance / 1000)
                    * 0.84
                    * (1 if status == "Online" else 0.65 if status == "Derated" else 0)
                ),
                "Severity": severity,
            }
            inverter_rows.append(inverter)
            site_inverters.append(inverter)
            if status != "Online":
                alarm_rows.append(
                    {
                        "Severity": severity,
                        "Plant": plant_name,
                        "Alarm": f"{inverter['Inverter']} is {status.lower()}",
                        "Time (PHT)": now.strftime("%H:%M"),
                    }
                )

        live_power = online_capacity * (irradiance / 1000) * 0.84
        today = daily_data[
            (daily_data["plant"] == plant_name)
            & (daily_data["date"].dt.date == now.date())
        ]
        if today.empty:
            today = daily_data[daily_data["plant"] == plant_name].tail(1)
        energy_today = float(today["generation_kwh"].iloc[0]) if not today.empty else 0
        forecast_today = float(today["forecast_kwh"].iloc[0]) if not today.empty else 0
        availability = online_capacity / plant["capacity_kw"] * 100

        site_rows.append(
            {
                "Plant": plant_name,
                "Weather": condition,
                "Weather icon": weather_icon,
                "Temperature (°C)": temperature,
                "Cloud cover (%)": clouds,
                "Irradiance (W/m²)": round(irradiance),
                "Current power (kW)": round(live_power, 1),
                "Energy today (kWh)": round(energy_today),
                "Forecast today (kWh)": round(forecast_today),
                "Availability (%)": round(availability, 1),
                "Online inverters": sum(i["Status"] == "Online" for i in site_inverters),
                "Total inverters": inverter_count,
            }
        )
        if clouds >= 76 and sun_factor > 0.25:
            alarm_rows.append(
                {
                    "Severity": "Warning",
                    "Plant": plant_name,
                    "Alarm": f"{condition} conditions may reduce solar output",
                    "Time (PHT)": now.strftime("%H:%M"),
                }
            )

    sites = pd.DataFrame(site_rows)
    inverters = pd.DataFrame(inverter_rows)
    alarms = pd.DataFrame(
        alarm_rows, columns=["Severity", "Plant", "Alarm", "Time (PHT)"]
    )
    return sites, inverters, alarms


data = make_demo_data()
all_sites = list(PLANTS.keys())
default_start = date.today() - timedelta(days=29)

with st.sidebar:
    st.markdown('<div class="eyebrow">Portfolio controls</div>', unsafe_allow_html=True)
    st.markdown("### Solar fleet")
    selected_sites = st.multiselect("Plants", all_sites, default=all_sites)
    selected_range = st.date_input(
        "Reporting period",
        value=(default_start, date.today()),
        min_value=date.today() - timedelta(days=179),
        max_value=date.today(),
    )
    auto_refresh = st.toggle("Auto-refresh operations", value=True)
    st.caption("Operational telemetry refreshes every 30 seconds." if auto_refresh else "Auto-refresh is paused.")
    st.caption("All timestamps are shown in Philippine time (PHT, UTC+8).")
    st.markdown("---")
    st.markdown("**Network**")
    st.markdown("🟢 3 plants reporting")
    st.markdown("📡 2 remote · 1 central")
    st.markdown("---")
    st.caption("Demo mode · illustrative telemetry and financial assumptions")

if not selected_sites:
    st.warning("Select at least one plant from the sidebar to view the dashboard.")
    st.stop()

if isinstance(selected_range, tuple) and len(selected_range) == 2:
    start_date, end_date = selected_range
else:
    start_date = end_date = selected_range

selected = data[
    data["plant"].isin(selected_sites)
    & (data["date"].dt.date >= start_date)
    & (data["date"].dt.date <= end_date)
].copy()
days_in_period = max((end_date - start_date).days + 1, 1)

st.markdown('<div class="eyebrow">Philippines · Renewable energy operations</div>', unsafe_allow_html=True)
st.markdown('<div class="hero-title">Solar fleet overview</div>', unsafe_allow_html=True)
st.markdown(
    f'<div class="subtle">Live-style operational view · {start_date:%b %d} – {end_date:%b %d, %Y} · PHT</div>',
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="notice">☀️ &nbsp; Fleet snapshot &nbsp; · &nbsp; '
    f'{len(selected_sites)} of 3 plants in view &nbsp; · &nbsp; {sum(PLANTS[name]["capacity_kw"] for name in selected_sites):,} kWp monitored</div>',
    unsafe_allow_html=True,
)
st.write("")

total_generation = selected["generation_kwh"].sum()
total_forecast = selected["forecast_kwh"].sum()
performance_pct = total_generation / total_forecast * 100 if total_forecast else 0
weighted_availability = (
    (selected["availability_pct"] * selected["plant"].map(
        {name: site["capacity_kw"] for name, site in PLANTS.items()}
    )).sum()
    / selected["plant"].map(
        {name: site["capacity_kw"] for name, site in PLANTS.items()}
    ).sum()
    if not selected.empty
    else 0
)

annual_revenue = 0.0
annual_net_operating_return = 0.0
portfolio_capex = 0.0
for plant_name in selected_sites:
    plant_data = selected[selected["plant"] == plant_name]
    plant = PLANTS[plant_name]
    daily_generation = plant_data["generation_kwh"].mean() if not plant_data.empty else 0
    revenue = daily_generation * 365 * plant["tariff_php_kwh"]
    net_return = revenue - plant["annual_om_php"]
    annual_revenue += revenue
    annual_net_operating_return += net_return
    portfolio_capex += plant["capex_php"]
portfolio_roic = annual_net_operating_return / portfolio_capex * 100 if portfolio_capex else 0

kpi_cols = st.columns(4)
kpi_cols[0].metric("Energy generated", f"{total_generation / 1_000_000:.2f} GWh")
kpi_cols[1].metric("vs. forecast", f"{performance_pct:.1f}%", f"{performance_pct - 100:+.1f}%")
kpi_cols[2].metric("Fleet availability", f"{weighted_availability:.1f}%")
kpi_cols[3].metric("Portfolio ROIC", f"{portfolio_roic:.1f}%", "annualized estimate")

st.write("")


@st.fragment(run_every="30s" if auto_refresh else None)
def render_live_operations(site_names: list[str], daily_data: pd.DataFrame) -> None:
    sites, inverters, alarms = build_live_snapshot(site_names, daily_data)
    refreshed_at = datetime.now(timezone(timedelta(hours=8)))
    total_live_power = sites["Current power (kW)"].sum()
    average_irradiance = sites["Irradiance (W/m²)"].mean()
    weighted_live_availability = sum(
        row["Availability (%)"] * PLANTS[row["Plant"]]["capacity_kw"]
        for _, row in sites.iterrows()
    ) / sum(PLANTS[name]["capacity_kw"] for name in site_names)
    online_inverters = int((inverters["Status"] == "Online").sum())

    st.markdown('<div class="section-label">Live operations</div>', unsafe_allow_html=True)
    status_col, time_col = st.columns([3, 1])
    status_col.markdown(
        '<span class="live-badge">● &nbsp; SIMULATED TELEMETRY</span>',
        unsafe_allow_html=True,
    )
    time_col.markdown(
        f'<div class="subtle" style="text-align:right">Last refresh · {refreshed_at:%H:%M:%S} PHT</div>',
        unsafe_allow_html=True,
    )
    live_kpis = st.columns(5)
    live_kpis[0].metric("Current fleet output", f"{total_live_power:,.0f} kW")
    live_kpis[1].metric("Mean irradiance", f"{average_irradiance:,.0f} W/m²")
    live_kpis[2].metric("System availability", f"{weighted_live_availability:.1f}%")
    live_kpis[3].metric("Inverters online", f"{online_inverters}/{len(inverters)}")
    live_kpis[4].metric("Active alarms", str(len(alarms)))

    plant_cards = st.columns(len(sites))
    for card, (_, row) in zip(plant_cards, sites.iterrows()):
        plant = PLANTS[row["Plant"]]
        today_performance = (
            row["Energy today (kWh)"] / row["Forecast today (kWh)"] * 100
            if row["Forecast today (kWh)"]
            else 0
        )
        inverter_status = (
            "Healthy"
            if row["Online inverters"] == row["Total inverters"]
            else "Attention required"
        )
        card.markdown(
            f"""
            <div class="live-card">
              <div class="live-card-top">
                <span class="site-name">{row["Plant"]}</span>
                <span class="status-dot">● {inverter_status}</span>
              </div>
              <div class="site-location">{plant["location"]} · {plant["type"]}</div>
              <div class="live-power">{row["Current power (kW)"]:,.0f} kW</div>
              <div class="live-detail">{row["Weather icon"]} {row["Weather"]} · {row["Temperature (°C)"]}°C · {row["Cloud cover (%)"]}% cloud</div>
              <div class="live-detail">{row["Irradiance (W/m²)"]} W/m² irradiance · {row["Availability (%)"]:.1f}% available</div>
              <div class="live-detail">{row["Energy today (kWh)"]:,.0f} kWh today · {today_performance:.1f}% of forecast</div>
              <div class="live-detail">{row["Online inverters"]}/{row["Total inverters"]} inverters online · {plant["capacity_kw"]:,} kWp</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    chart_col, irradiance_col = st.columns(2)
    with chart_col:
        st.markdown('<div class="section-label">Plant output · now</div>', unsafe_allow_html=True)
        power_chart = sites.set_index("Plant")[["Current power (kW)"]]
        st.bar_chart(power_chart, height=230, use_container_width=True)
    with irradiance_col:
        st.markdown('<div class="section-label">Solar resource · now</div>', unsafe_allow_html=True)
        irradiance_chart = sites.set_index("Plant")[["Irradiance (W/m²)"]]
        st.bar_chart(irradiance_chart, height=230, use_container_width=True)

    inverter_col, alarm_col = st.columns([1.25, 1])
    with inverter_col:
        st.markdown('<div class="section-label">Inverter fleet</div>', unsafe_allow_html=True)
        st.dataframe(
            inverters[["Plant", "Inverter", "Status", "AC output (kW)"]],
            hide_index=True,
            use_container_width=True,
            height=230,
        )
    with alarm_col:
        st.markdown('<div class="section-label">Active alarms</div>', unsafe_allow_html=True)
        if alarms.empty:
            st.success("No active alarms across selected plants.")
        else:
            st.dataframe(
                alarms,
                hide_index=True,
                use_container_width=True,
                height=230,
            )
    st.caption(
        "Weather, inverter state, and live power values are generated demo telemetry. "
        "Connect authenticated site gateways and weather services for production monitoring."
    )


render_live_operations(selected_sites, data)

st.write("")
st.markdown('<div class="section-label">Plant status</div>', unsafe_allow_html=True)
cards = st.columns(len(selected_sites))
for card, plant_name in zip(cards, selected_sites):
    plant_data = selected[selected["plant"] == plant_name]
    plant = PLANTS[plant_name]
    generation = plant_data["generation_kwh"].sum()
    forecast = plant_data["forecast_kwh"].sum()
    achievement = generation / forecast * 100 if forecast else 0
    card.markdown(
        f"""
        <div class="site-card">
          <div class="status-dot">● Reporting</div>
          <div class="site-name">{plant_name}</div>
          <div class="site-location">{plant["type"]} · {plant["location"]}</div>
          <div class="site-value">{generation / 1000:,.0f} MWh</div>
          <div class="site-meta">{plant["capacity_kw"]:,} kWp · {achievement:.1f}% of forecast</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.write("")
chart_col, compare_col = st.columns([1.7, 1])
with chart_col:
    st.markdown('<div class="section-label">Daily energy performance</div>', unsafe_allow_html=True)
    daily = (
        selected.groupby(["date", "plant"], as_index=False)[["generation_kwh", "forecast_kwh"]]
        .sum()
        .pivot(index="date", columns="plant", values="generation_kwh")
    )
    st.line_chart(daily, height=300, use_container_width=True)
    st.caption("Daily generation by plant · kWh")

with compare_col:
    st.markdown('<div class="section-label">Generation vs. forecast</div>', unsafe_allow_html=True)
    comparison = selected.groupby("plant")[["generation_kwh", "forecast_kwh"]].sum()
    comparison.columns = ["Generated", "Forecast"]
    st.bar_chart(comparison, height=300, use_container_width=True)
    st.caption(f"Selected period total · {days_in_period} days")

st.write("")
st.markdown(
    """
    <div class="sim-banner">
      <div class="eyebrow">Planning workspace</div>
      <div class="sim-title">What-if performance &amp; returns</div>
      <div class="sim-subtitle">Adjust operating and investment assumptions to see their impact on production, cash flow, and ROIC.</div>
    </div>
    """,
    unsafe_allow_html=True,
)

simulation_site_options = ["Portfolio"] + selected_sites
simulation_scope = st.selectbox("Simulation scope", simulation_site_options)
simulation_sites = selected_sites if simulation_scope == "Portfolio" else [simulation_scope]

with st.expander("Scenario assumptions", expanded=True):
    assumption_cols = st.columns(5)
    resource_change_pct = assumption_cols[0].slider(
        "Solar resource", -20, 20, 0, 1, format="%d%%",
        help="Change in energy yield from weather, irradiance, or operating conditions.",
    )
    tariff_change_pct = assumption_cols[1].slider(
        "Energy tariff", -30, 30, 0, 1, format="%d%%",
        help="Relative change to the assumed selling or avoided-cost tariff.",
    )
    om_change_pct = assumption_cols[2].slider(
        "Annual O&M", -50, 50, 0, 1, format="%d%%",
        help="Relative change in annual operating and maintenance costs.",
    )
    capex_change_pct = assumption_cols[3].slider(
        "Invested capital", -30, 30, 0, 1, format="%d%%",
        help="Relative change to the assumed project capital cost.",
    )
    degradation_pct = assumption_cols[4].slider(
        "Annual degradation", 0.0, 2.0, 0.5, 0.1, format="%.1f%%",
        help="Annual reduction in production after the first modeled year.",
    )
    projection_years = st.slider("Projection horizon", 1, 25, 10, 1, format="%d years")

base_capex = sum(PLANTS[name]["capex_php"] for name in simulation_sites)
scenario_capex = base_capex * (1 + capex_change_pct / 100)
base_annual_revenue = 0.0
scenario_annual_revenue = 0.0
base_annual_om = sum(PLANTS[name]["annual_om_php"] for name in simulation_sites)
scenario_annual_om = base_annual_om * (1 + om_change_pct / 100)
base_annual_generation = 0.0
scenario_annual_generation = 0.0

for plant_name in simulation_sites:
    plant = PLANTS[plant_name]
    plant_data = selected[selected["plant"] == plant_name]
    observed_daily_generation = (
        plant_data["generation_kwh"].mean() if not plant_data.empty else 0.0
    )
    annual_generation = observed_daily_generation * 365
    base_annual_generation += annual_generation
    base_annual_revenue += annual_generation * plant["tariff_php_kwh"]
    scenario_generation = annual_generation * (1 + resource_change_pct / 100)
    scenario_annual_generation += scenario_generation
    scenario_annual_revenue += (
        scenario_generation
        * plant["tariff_php_kwh"]
        * (1 + tariff_change_pct / 100)
    )

base_net_return = base_annual_revenue - base_annual_om
scenario_net_return = scenario_annual_revenue - scenario_annual_om
base_roic = base_net_return / base_capex * 100 if base_capex else 0
scenario_roic = scenario_net_return / scenario_capex * 100 if scenario_capex else 0

base_cumulative_cash = -base_capex
scenario_cumulative_cash = -scenario_capex
projection_rows = [
    {
        "Year": 0,
        "Base case": base_cumulative_cash / 1_000_000,
        "Scenario": scenario_cumulative_cash / 1_000_000,
    }
]
payback_year = None
for year in range(1, projection_years + 1):
    scenario_year_revenue = scenario_annual_revenue * (
        1 - degradation_pct / 100
    ) ** (year - 1)
    base_cumulative_cash += base_net_return
    scenario_year_net_return = scenario_year_revenue - scenario_annual_om
    scenario_cumulative_cash += scenario_year_net_return
    if payback_year is None and scenario_cumulative_cash >= 0:
        payback_year = year
    projection_rows.append(
        {
            "Year": year,
            "Base case": base_cumulative_cash / 1_000_000,
            "Scenario": scenario_cumulative_cash / 1_000_000,
        }
    )

sim_metric_cols = st.columns(4)
sim_metric_cols[0].metric(
    "Scenario generation",
    f"{scenario_annual_generation / 1_000_000:.2f} GWh / yr",
    f"{(scenario_annual_generation / base_annual_generation - 1) * 100:+.1f}% vs. base"
    if base_annual_generation
    else "No generation in period",
)
sim_metric_cols[1].metric(
    "Year 1 net return",
    php(scenario_net_return, compact=True),
    f"{scenario_net_return - base_net_return:+,.0f} vs. base",
)
sim_metric_cols[2].metric(
    "Scenario ROIC",
    f"{scenario_roic:.1f}%",
    f"{scenario_roic - base_roic:+.1f} pts vs. base",
)
sim_metric_cols[3].metric(
    "Simple payback",
    f"Year {payback_year}" if payback_year is not None else f">{projection_years} years",
    "based on cumulative net operating return",
)

projection_col, summary_col = st.columns([1.7, 1])
with projection_col:
    st.markdown('<div class="section-label">Cumulative cash flow</div>', unsafe_allow_html=True)
    projection = pd.DataFrame(projection_rows).set_index("Year")
    st.line_chart(projection, height=270, use_container_width=True)
    st.caption("PHP millions · before financing, tax, replacement capex, and discounting")
with summary_col:
    st.markdown('<div class="section-label">Scenario summary</div>', unsafe_allow_html=True)
    st.metric("Year 1 revenue", php(scenario_annual_revenue, compact=True))
    st.metric("Modeled capital", php(scenario_capex, compact=True))
    st.metric("Annual O&M", php(scenario_annual_om, compact=True))
    st.caption(
        f"{simulation_scope} · {projection_years}-year projection · "
        f"{degradation_pct:.1f}% annual degradation"
    )

st.markdown(
    '<div class="notice">Simulation is a directional, unlevered estimate based on selected-period average generation and the demo assumptions below. '
    'It excludes taxes, debt, inflation, curtailment, inverter replacement, working capital, and discounting. '
    'Use verified site and finance data for investment decisions.</div>',
    unsafe_allow_html=True,
)

st.write("")
st.markdown('<div class="section-label">ROIC monitoring</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="notice">Annualized estimate = (average daily generation × 365 × plant tariff − annual O&M) ÷ invested capital. '
    'Generation is extrapolated from the selected period; this is an operational estimate, not audited financial reporting.</div>',
    unsafe_allow_html=True,
)
st.write("")

roic_rows = []
for plant_name in selected_sites:
    plant = PLANTS[plant_name]
    plant_data = selected[selected["plant"] == plant_name]
    daily_generation = plant_data["generation_kwh"].mean() if not plant_data.empty else 0
    annual_generation = daily_generation * 365
    revenue = annual_generation * plant["tariff_php_kwh"]
    net_return = revenue - plant["annual_om_php"]
    roic = net_return / plant["capex_php"] * 100
    roic_rows.append(
        {
            "Plant": plant_name,
            "Site type": plant["type"],
            "Annualized generation": f"{annual_generation / 1_000_000:.2f} GWh",
            "Revenue estimate": php(revenue, compact=True),
            "Annual O&M": php(plant["annual_om_php"], compact=True),
            "Invested capital": php(plant["capex_php"], compact=True),
            "ROIC": f"{roic:.1f}%",
        }
    )

roic_col, finance_col = st.columns([1.55, 1])
with roic_col:
    st.dataframe(
        pd.DataFrame(roic_rows),
        hide_index=True,
        use_container_width=True,
        height=180,
    )
with finance_col:
    st.markdown('<div class="section-label">Portfolio economics</div>', unsafe_allow_html=True)
    finance_a, finance_b = st.columns(2)
    finance_a.metric("Annual revenue", php(annual_revenue, compact=True))
    finance_b.metric("Invested capital", php(portfolio_capex, compact=True))
    finance_a.metric("Net operating return", php(annual_net_operating_return, compact=True))
    finance_b.metric("Annual O&M", php(sum(PLANTS[name]["annual_om_php"] for name in selected_sites), compact=True))

st.write("")
st.markdown(
    '<div class="subtle">Data shown is synthetic demo data for dashboard prototyping. Connect a plant telemetry source and verified tariff, O&M, and capex inputs before operational or investment use.</div>',
    unsafe_allow_html=True,
)
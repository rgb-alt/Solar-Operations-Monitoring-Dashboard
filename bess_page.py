"""BESS operations page: state of charge, dispatch, health, racks, cells and degradation."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import bess
from solar_ui import ACCENT, AMBER, CYAN, RED, kpi, layout, section, status_pill


def render(scope: list[str], now: datetime) -> None:
    today = now.date()
    st.markdown(
        "<div class='eyebrow'>Battery energy storage</div>"
        "<div class='hero'>BESS operations</div>"
        f"<div class='muted'>{len(scope)} battery system(s) · LFP chemistry · simulated telemetry. "
        "Charging follows the midday solar surplus; discharge covers the evening peak.</div>",
        unsafe_allow_html=True,
    )
    st.write("")

    section("Battery fleet", "bolt")
    fleet = []
    for name in scope:
        live = bess.live_state(name, now)
        spec = bess.spec(name)
        fleet.append({
            "Plant": name,
            "Rating (MW / MWh)": f"{spec['mw']:.0f} / {spec['mwh']:.0f}",
            "Mode": live["mode"],
            "Power (MW)": round(live["power_mw"], 2),
            "SOC (%)": round(live["soc_pct"], 1),
            "SOH (%)": live["SOH (%)"],
            "Temp (°C)": live["temp_c"],
            "Status": live["status"],
        })
    st.dataframe(pd.DataFrame(fleet), width="stretch", hide_index=True)

    site = st.selectbox("BESS plant", scope, key="bess_site")
    s = bess.live_state(site, now)
    k = st.columns(5)
    k[0].markdown(kpi("State of charge", f"{s['soc_pct']:.1f} %",
                      f"{s['available_mwh']:.2f} of {s['usable_mwh']:.2f} MWh usable", "cyan"), unsafe_allow_html=True)
    k[1].markdown(kpi("Power", f"{s['power_mw']:+.2f} MW",
                      f"{s['mode']} · rating {s['power_rating_mw']:.0f} MW",
                      "amber" if s["mode"] != "Standby" else ""), unsafe_allow_html=True)
    k[2].markdown(kpi("State of health", f"{s['SOH (%)']:.2f} %", f"{s['Cycle count']:,} cycles to date", "cyan"),
                  unsafe_allow_html=True)
    temp_tone = "red" if s["temp_c"] > 45 else "amber" if s["temp_c"] > 40 else ""
    k[3].markdown(kpi("Battery temperature", f"{s['temp_c']:.1f} °C",
                      f"cell imbalance {s['cell_imbalance_mv']:.1f} mV", temp_tone), unsafe_allow_html=True)
    k[4].markdown(kpi("Round-trip efficiency", f"{s['rte_pct']:.1f} %", f"status {s['status']}"),
                  unsafe_allow_html=True)

    section("Charge & discharge · today")
    prof = bess.day_profile(site, today)
    fig = go.Figure()
    fig.add_bar(x=prof["Time"], y=prof["Power (MW)"], name="Power (MW, + discharge)",
                marker_color=[AMBER if p > 0 else CYAN for p in prof["Power (MW)"]])
    fig.add_scatter(x=prof["Time"], y=prof["SOC (%)"], name="SOC (%)", yaxis="y2",
                    line=dict(color=ACCENT, width=2))
    fig.add_vline(x=now.replace(tzinfo=None), line_color=RED, line_dash="dash")
    fig.update_layout(title="Battery power and state of charge · 5-minute intervals",
                      yaxis2=dict(overlaying="y", side="right", range=[0, 100], title="SOC %"))
    st.plotly_chart(layout(fig, 340), width="stretch")

    a = bess.analytics(site, today)
    section("Battery analytics · today")
    k = st.columns(4)
    k[0].markdown(kpi("Equivalent cycles", f"{a['equivalent_cycles']:.2f}",
                      f"{a['energy_discharged_mwh']:.2f} MWh discharged"), unsafe_allow_html=True)
    k[1].markdown(kpi("Peak shaving", f"{a['peak_shaved_mw']:.2f} MW", "evening peak 18:00–21:00", "amber"),
                  unsafe_allow_html=True)
    k[2].markdown(kpi("Arbitrage margin", f"₱{a['arbitrage_php']:,.0f}",
                      "peak sale less midday charging cost", "cyan"), unsafe_allow_html=True)
    k[3].markdown(kpi("Load shifted", f"{a['load_shifted_mwh']:.2f} MWh", "stored at midday, used at peak"),
                  unsafe_allow_html=True)
    st.markdown("**Grid support events**")
    events = a["grid_support_events"]
    if events.empty:
        st.caption("No grid-support events recorded today.")
    else:
        st.dataframe(events, width="stretch", hide_index=True)

    section("Health & degradation")
    health = {
        "Chemistry": bess.spec(site)["chemistry"],
        "Rated capacity (MWh)": bess.spec(site)["mwh"],
        "Usable capacity (MWh)": s["usable_mwh"],
        "SOH (%)": s["SOH (%)"],
        "Cycle count": s["Cycle count"],
        "Remaining cycles (est.)": s["Remaining cycles (est.)"],
        "Remaining useful life (yrs)": s["Remaining useful life (yrs)"],
        "Days in service": s["Days in service"],
        "Racks": bess.racks(site),
    }
    h1, h2 = st.columns([1, 1.4])
    with h1:
        st.dataframe(pd.DataFrame(list(health.items()), columns=["Metric", "Value"]).astype({"Value": str}),
                     width="stretch", hide_index=True)
    with h2:
        proj = bess.degradation_projection(site)
        fig = go.Figure()
        fig.add_scatter(x=proj["Year"], y=proj["Expected SOH (%)"], mode="lines+markers",
                        name="Expected SOH (%)", line=dict(color=ACCENT))
        fig.add_hline(y=80, line_dash="dot", line_color=RED, annotation_text="end of life (80 %)")
        fig.update_layout(title="Degradation projection · SOH over design life", xaxis_title="Year")
        st.plotly_chart(layout(fig, 300), width="stretch")

    section("Rack & cell monitoring")
    racks_df = bess.racks_table(site, now)
    not_online = int((racks_df["Status"] != "Online").sum())
    st.caption(f"{len(racks_df)} racks · {not_online} not online · {bess.CELL_COUNT_PER_RACK} cells per rack")
    c1, c2 = st.columns([1.3, 1])
    with c1:
        st.dataframe(racks_df, width="stretch", hide_index=True, height=360)
    with c2:
        cells = bess.cell_sample(site, now)
        flags = bess.imbalance_flags(cells)
        st.markdown(
            f"Cell voltage spread **{flags['spread_mv']} mV** · flagged cells **{flags['flagged_cells']}** "
            f"· status {status_pill(flags['status'])}",
            unsafe_allow_html=True,
        )
        fig = go.Figure(go.Scatter(x=cells["Cell"], y=cells["Voltage (V)"], mode="markers",
                                   marker=dict(size=6, color=cells["Temp (°C)"], colorscale="RdYlGn_r",
                                               showscale=True, colorbar=dict(title="°C"))))
        fig.add_hline(y=3.30, line_dash="dot", line_color=AMBER)
        fig.update_layout(title="Cell voltage sample (V) · colour = temperature", xaxis_title="Cell")
        st.plotly_chart(layout(fig, 300), width="stretch")

    section("BESS alarms · this plant")
    alarms = bess.bess_alarms(site, now)
    if alarms:
        st.dataframe(pd.DataFrame(alarms), width="stretch", hide_index=True)
    else:
        st.success("No BESS alarms for this plant at this time.")
    st.caption("Acknowledge and track these alarms in the Alarm center.")

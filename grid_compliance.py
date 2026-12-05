"""Grid compliance panel for the PPC page.

Simulated point-of-connection (POI) measurements and illustrative grid-code limits.
Only 'Fixed power' is simulated in dispatch; the other control modes are stored as
configuration and are not modelled.
"""

from __future__ import annotations

import random
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ppc
from solar_ui import ACCENT, AMBER, CYAN, gauge, layout, section

NOMINAL_HZ = 60.0
FREQ_BAND_HZ = 0.5
NOMINAL_KV = 115.0
VOLT_BAND_PCT = 5.0
PASS_THRESHOLD_PCT = 98.0
CONTROL_MODES = ["Fixed power", "Power factor", "Voltage (Volt-VAr)", "Reactive power", "AGC (frequency)"]


def _poi_series(site: str, day: date, n: int) -> tuple[list[float], list[float]]:
    r = random.Random(f"{site}|grid|{day.isoformat()}")
    freq = [round(NOMINAL_HZ + r.gauss(0, 0.06), 3) for _ in range(n)]
    volt = [round(NOMINAL_KV * (1 + r.gauss(0, 0.012)), 2) for _ in range(n)]
    return freq, volt


def render(site: str, df: pd.DataFrame, cfg: dict, now, cap: float, ramp_limit: float) -> None:
    section("Grid compliance · today")
    cfg.setdefault("control", "Fixed power")
    n = len(df)
    freq, volt = _poi_series(site, now.date(), n)
    f_s, v_s = pd.Series(freq), pd.Series(volt)

    freq_ok = float(((f_s - NOMINAL_HZ).abs() <= FREQ_BAND_HZ).mean() * 100)
    volt_ok = float(((v_s / NOMINAL_KV - 1).abs() * 100 <= VOLT_BAND_PCT).mean() * 100)
    actual = df["Actual (MW)"].reset_index(drop=True)
    available = df["Available (MW)"].reset_index(drop=True)
    export_ok = float((actual <= available + 0.01).mean() * 100)
    ramp_ok = float((actual.diff().abs().fillna(0) <= ramp_limit + 1e-9).mean() * 100)
    dispatch_ok = float(ppc.deadband_compliance(df, site))

    g = st.columns(5)
    g[0].plotly_chart(gauge(freq_ok, "Frequency in band", vmin=0, vmax=100), width="stretch")
    g[1].plotly_chart(gauge(volt_ok, "Voltage in band", vmin=0, vmax=100), width="stretch")
    g[2].plotly_chart(gauge(export_ok, "Export ≤ available", vmin=0, vmax=100), width="stretch")
    g[3].plotly_chart(gauge(ramp_ok, "Ramp-rate limit", vmin=0, vmax=100), width="stretch")
    g[4].plotly_chart(gauge(dispatch_ok, "Dispatch deadband", vmin=0, vmax=100), width="stretch")

    rows = [
        {"Requirement": f"Frequency {NOMINAL_HZ:.0f} ± {FREQ_BAND_HZ} Hz", "Compliance (%)": round(freq_ok, 1)},
        {"Requirement": f"Voltage {NOMINAL_KV:.0f} kV ± {VOLT_BAND_PCT:.0f} %", "Compliance (%)": round(volt_ok, 1)},
        {"Requirement": "Export not above available capacity", "Compliance (%)": round(export_ok, 1)},
        {"Requirement": f"Ramp rate ≤ {ramp_limit:.2f} MW per {ppc.STEP_MIN} min", "Compliance (%)": round(ramp_ok, 1)},
        {"Requirement": "Output within dispatch deadband", "Compliance (%)": round(dispatch_ok, 1)},
    ]
    table = pd.DataFrame(rows)
    table["Status"] = table["Compliance (%)"].map(lambda v: "Pass" if v >= PASS_THRESHOLD_PCT else "Review")
    st.dataframe(table, width="stretch", hide_index=True)
    st.caption(f"Pass threshold {PASS_THRESHOLD_PCT:.0f} % of intervals. Limits are illustrative, not a grid-code study.")

    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure()
        fig.add_scatter(x=df["Time"], y=freq, name="Frequency (Hz)", line=dict(color=CYAN))
        fig.add_hline(y=NOMINAL_HZ + FREQ_BAND_HZ, line_dash="dot", line_color=AMBER)
        fig.add_hline(y=NOMINAL_HZ - FREQ_BAND_HZ, line_dash="dot", line_color=AMBER)
        fig.update_layout(title="POI frequency (Hz)")
        st.plotly_chart(layout(fig, 260), width="stretch")
    with c2:
        fig = go.Figure()
        fig.add_scatter(x=df["Time"], y=volt, name="Voltage (kV)", line=dict(color=ACCENT))
        fig.add_hline(y=NOMINAL_KV * (1 + VOLT_BAND_PCT / 100), line_dash="dot", line_color=AMBER)
        fig.add_hline(y=NOMINAL_KV * (1 - VOLT_BAND_PCT / 100), line_dash="dot", line_color=AMBER)
        fig.update_layout(title="POI voltage (kV)")
        st.plotly_chart(layout(fig, 260), width="stretch")

    mode = st.selectbox("Grid control mode", CONTROL_MODES,
                        index=CONTROL_MODES.index(cfg["control"]), key=f"ctrl_mode_{site}")
    cfg["control"] = mode
    st.caption(
        "Fixed power is the mode simulated in dispatch. The other modes are stored as controller "
        "configuration only; their control loops are not modelled."
    )

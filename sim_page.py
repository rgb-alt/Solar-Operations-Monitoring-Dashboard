"""Simulation Center page (demonstration only).

This module is presentation only. Every value shown comes from the shared
SimState in st.session_state, and every control calls the engine. The page
never reads historical plant data and never sends commands to equipment.
"""

from __future__ import annotations

import time

import plotly.graph_objects as go
import streamlit as st

import sim_alarms as al
import sim_bess as bs
import sim_engine as E
import sim_inverters as iv
import sim_ppc as pc
import sim_solar as sol
from solar_ui import ACCENT, AMBER, CYAN, RED, kpi, layout as chart_layout, section

SIM_KEY = "sim_state"
GEN_KEY = "sim_generation"          # bumped on reset/scenario so form widgets reload their values
FLASH_KEY = "sim_flash"
BANNER = "Simulation Mode - Demonstration Only"

STATUS_STYLE = {
    iv.NORMAL: ("#16a34a", "Normal"),
    iv.DERATED: ("#ca8a04", "Derated"),
    iv.RECOVERING: ("#ca8a04", "Recovering"),
    iv.TRIPPED: ("#dc2626", "Tripped"),
    iv.COMMS: ("#64748b", "Comms failure"),
}
SEVERITY_STYLE = {al.CRITICAL: "#dc2626", al.WARNING: "#ca8a04", al.INFO: "#2563eb"}


# ----------------------------------------------------------------------------
# State and callbacks
# ----------------------------------------------------------------------------
def _state() -> E.SimState:
    if SIM_KEY not in st.session_state:
        st.session_state[SIM_KEY] = E.new_state()
    return st.session_state[SIM_KEY]


def _generation() -> int:
    return st.session_state.setdefault(GEN_KEY, 0)


def _flash(kind: str, text: str) -> None:
    st.session_state[FLASH_KEY] = (kind, text)


def _run(action: dict) -> None:
    """Apply one operator action and show the engine's message or validation error."""
    try:
        message = E.apply_action(_state(), action)
        _flash("success", message)
    except ValueError as exc:
        _flash("error", str(exc))


def _cb_toggle() -> None:
    state = _state()
    E.set_running(state, not state.running, time.monotonic())


def _cb_step() -> None:
    state = _state()
    if state.running:
        _flash("error", "Pause the simulation before stepping manually.")
        return
    E.step_once(state)
    _flash("success", f"Stepped to {state.sim_time:%H:%M}.")


def _cb_reset() -> None:
    st.session_state[SIM_KEY] = E.new_state()
    st.session_state[GEN_KEY] = _generation() + 1
    _flash("success", "Simulation reset to its initial state.")


def _cb_speed() -> None:
    try:
        E.set_speed(_state(), st.session_state["sim_speed"])
    except ValueError as exc:
        _flash("error", str(exc))


def _cb_scenario() -> None:
    name = st.session_state.get("sim_scenario", "Normal Operation")
    st.session_state[SIM_KEY] = E.build_scenario(name, time.monotonic())
    st.session_state[GEN_KEY] = _generation() + 1
    _flash("success", f"Scenario '{name}' loaded and running.")


def _cb_unit_action(kind: str) -> None:
    unit = int(st.session_state.get("sim_unit", 1))
    if kind == "derate":
        pct = int(st.session_state.get("sim_derate", 100))
        _run({"type": "derate", "unit": unit, "fraction": pct / 100.0})
    else:
        _run({"type": kind, "unit": unit})


def _cb_ack_selected() -> None:
    picks = st.session_state.get("sim_ack_pick", [])
    state = _state()
    done, errors = 0, []
    for record_id in picks:
        try:
            E.apply_action(state, {"type": "ack", "id": record_id})
            done += 1
        except ValueError as exc:
            errors.append(str(exc))
    st.session_state["sim_ack_pick"] = []
    if errors and not done:
        _flash("error", errors[0])
    else:
        _flash("success", f"{done} alarm(s) acknowledged. Faults remain active until their conditions clear.")


def _cb_ack_all() -> None:
    st.session_state["sim_ack_pick"] = []
    _run({"type": "ack_all"})


# Parameter form: (config key, label, min, max, step, display scale)
FORM_FIELDS = [
    ("capacity_mwp", "Plant DC capacity (MWp)", 5.0, 200.0, 1.0, 1.0),
    ("peak_irradiance", "Peak clear-sky irradiance (W/m²)", 0.0, 1200.0, 25.0, 1.0),
    ("cloud_cover", "Cloud cover (%)", 0.0, 100.0, 5.0, 100.0),
    ("module_temp_c", "Module temperature (°C)", -10.0, 85.0, 1.0, 1.0),
    ("ramp_mw_per_min", "PPC ramp limit (MW/min)", 0.1, 10.0, 0.1, 1.0),
    ("ppc_mode", "PPC mode", None, None, None, None),
    ("grid_limit_mw", "Auto dispatch limit (MW)", 0.0, None, 0.5, 1.0),
    ("manual_setpoint_mw", "Manual active-power setpoint (MW)", 0.0, None, 0.5, 1.0),
    ("bess.capacity_mwh", "Battery capacity (MWh)", 1.0, 200.0, 1.0, 1.0),
    ("bess.max_charge_mw", "Max charge power (MW)", 0.1, 100.0, 0.5, 1.0),
    ("bess.max_discharge_mw", "Max discharge power (MW)", 0.1, 100.0, 0.5, 1.0),
    ("bess.soc_min_pct", "Minimum SOC (%)", 0.0, 50.0, 1.0, 1.0),
    ("bess.soc_max_pct", "Maximum SOC (%)", 50.0, 100.0, 1.0, 1.0),
    ("bess.rte", "Round-trip efficiency (%)", 60.0, 98.0, 1.0, 100.0),
    ("bess.mode", "Battery mode", None, None, None, None),
    ("bess.peak_limit_mw", "Peak-shaving export limit (MW)", 0.0, None, 0.5, 1.0),
    ("bess.manual_mw", "Manual battery power (MW, + discharge / − charge)", -100.0, 100.0, 0.5, 1.0),
    ("bess.smoothing_tau_min", "Smoothing time constant (min)", 1.0, 60.0, 1.0, 1.0),
]


def _current_value(cfg: E.SimConfig, key: str):
    if key.startswith("bess."):
        return getattr(cfg.bess, key.split(".", 1)[1])
    return getattr(cfg, key)


def _cb_apply_params() -> None:
    """Collect changed form fields and apply them together. Display scale is per field."""
    state = _state()
    gen = _generation()
    changes = {}
    for key, _label, _lo, _hi, _step, scale in FORM_FIELDS:
        widget = st.session_state.get(f"p{gen}_{key}")
        if widget is None:
            continue
        if key in ("ppc_mode", "bess.mode"):
            if widget != _current_value(state.config, key):
                changes[key] = widget
            continue
        new = float(widget) / scale
        current = float(_current_value(state.config, key))
        if abs(new - current) > 1e-9:
            changes[key] = new
    try:
        message = E.apply_config(state, changes)
        _flash("success", message if changes else "No parameters changed.")
    except ValueError as exc:
        _flash("error", str(exc))


# ----------------------------------------------------------------------------
# Presentation helpers
# ----------------------------------------------------------------------------
def _banner() -> None:
    st.markdown(
        f"<div style='border:1px solid #ca8a04;border-left:4px solid #ca8a04;border-radius:6px;"
        f"padding:8px 12px;margin-bottom:10px;'>"
        f"<div style='font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;'>{BANNER}</div>"
        f"<div style='font-size:12px;opacity:.85;'>Values on this page are simulated and are not plant data. "
        f"Controls change this model only. No commands are sent to real equipment.</div></div>",
        unsafe_allow_html=True,
    )


def _status_chip(status: str) -> str:
    color, label = STATUS_STYLE.get(status, ("#64748b", status))
    return (f"<span style='display:inline-block;padding:2px 8px;border-radius:4px;font-size:11px;"
            f"font-weight:600;color:#fff;background:{color};'>{label}</span>")


def _overview_html(state: E.SimState, row: dict) -> str:
    tiles = []
    for unit in row["_units"]:
        color, _ = STATUS_STYLE.get(unit["Status"], ("#64748b", unit["Status"]))
        tiles.append(
            f"<div title='{unit['Inverter']}: {unit['Status']}, {unit['Output (MW)']:.2f} MW' "
            f"style='width:34px;height:26px;border-radius:4px;background:{color};color:#fff;"
            f"font-size:10px;font-weight:600;display:flex;align-items:center;justify-content:center;'>"
            f"{unit['Inverter'][-2:]}</div>"
        )
    cfg = state.config
    bess = state.bess
    if row["Battery (MW)"] > 1e-6:
        bmode = "Discharging"
    elif row["Battery (MW)"] < -1e-6:
        bmode = "Charging"
    else:
        bmode = "Idle"
    box = ("border:1px solid #d1d5db;border-radius:6px;padding:8px 10px;font-size:12px;"
           "min-width:150px;background:transparent;")
    arrow = "<div style='align-self:center;opacity:.6;'>&rarr;</div>"
    return (
        "<div style='display:flex;gap:8px;flex-wrap:wrap;align-items:stretch;margin-bottom:6px;'>"
        f"<div style='{box}'><b>PV array</b><br>Irradiance {row['Irradiance (W/m²)']:.0f} W/m²<br>"
        f"Cloud {row['Cloud cover (%)']:.0f}%<br>Module {row['Module temp (°C)']:.0f} °C<br>"
        f"Available {row['Available (MW)']:.2f} MW</div>{arrow}"
        f"<div style='{box}'><b>Inverters</b> ({len(row['_units'])})<br>"
        f"<div style='display:flex;flex-wrap:wrap;gap:4px;margin-top:6px;max-width:300px;'>{''.join(tiles)}</div>"
        f"Availability {row['Availability (%)']:.0f}%</div>{arrow}"
        f"<div style='{box}'><b>PPC</b> ({cfg.ppc_mode})<br>Setpoint {row['Setpoint (MW)']:.2f} MW<br>"
        f"Output {row['PPC output (MW)']:.2f} MW<br>Curtailed {row['Curtailed (MW)']:.2f} MW</div>{arrow}"
        f"<div style='{box}'><b>Grid export</b><br><span style='font-size:18px;'>{row['Grid export (MW)']:.2f} MW</span>"
        f"<br>PPC + battery</div>"
        f"<div style='{box}'><b>BESS</b> ({cfg.bess.mode})<br>"
        f"{bmode}: {row['Battery (MW)']:+.2f} MW<br>SOC {row['SOC (%)']:.1f}%<br>"
        f"Stored {bess.energy_mwh:.2f} MWh</div>"
        "</div>"
    )


def _kpis(row: dict) -> None:
    cols = st.columns(4)
    cols[0].markdown(kpi("PPC output (measured)", f"{row['PPC output (MW)']:.2f} MW",
                         f"expected {row['Expected (MW)']:.2f} MW"), unsafe_allow_html=True)
    cols[1].markdown(kpi("Available solar", f"{row['Available (MW)']:.2f} MW",
                         f"fault loss {row['Fault loss (MW)']:.2f} MW", "cyan"), unsafe_allow_html=True)
    cols[2].markdown(kpi("Curtailed", f"{row['Curtailed (MW)']:.2f} MW",
                         f"setpoint {row['Setpoint (MW)']:.2f} MW", "amber"), unsafe_allow_html=True)
    cols[3].markdown(kpi("Grid export", f"{row['Grid export (MW)']:.2f} MW",
                         f"solar {row['PPC output (MW)']:.2f} + battery {row['Battery (MW)']:+.2f}"),
                     unsafe_allow_html=True)
    cols = st.columns(4)
    cols[0].markdown(kpi("Battery power", f"{row['Battery (MW)']:+.2f} MW",
                         "+ discharge / − charge", "cyan"), unsafe_allow_html=True)
    cols[1].markdown(kpi("State of charge", f"{row['SOC (%)']:.1f} %",
                         f"{row['Stored energy (MWh)']:.2f} MWh stored", "cyan"), unsafe_allow_html=True)
    cols[2].markdown(kpi("Inverter availability", f"{row['Availability (%)']:.1f} %",
                         f"{sum(1 for u in row['_units'] if u['Status'] != iv.COMMS and u['Status'] != iv.TRIPPED)} of "
                         f"{len(row['_units'])} controllable"), unsafe_allow_html=True)
    active = len(state_alarms().active_records())
    cols[3].markdown(kpi("Active alarms", str(active), "acknowledged alarms stay active until cleared",
                         "red" if active else ""), unsafe_allow_html=True)


def state_alarms() -> al.AlarmBook:
    return _state().alarms


def _charts(state: E.SimState) -> None:
    hist = E.history_frame(state)
    if hist.empty:
        st.info("No committed steps yet. Press Start or Step to run the simulation.")
        return
    x = hist["Time"]

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=hist["Expected (MW)"], name="Expected", line=dict(color="#94a3b8", dash="dot")))
    fig.add_trace(go.Scatter(x=x, y=hist["Available (MW)"], name="Available", line=dict(color=CYAN)))
    fig.add_trace(go.Scatter(x=x, y=hist["PPC output (MW)"], name="PPC output", line=dict(color=ACCENT, width=2)))
    fig.add_trace(go.Scatter(x=x, y=hist["Setpoint (MW)"], name="Setpoint", line=dict(color=AMBER, dash="dash")))
    fig.update_layout(title="Generation: expected vs simulated (MW)", yaxis_title="MW")
    st.plotly_chart(chart_layout(fig, 300), width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x, y=hist["Irradiance (W/m²)"], name="Irradiance (W/m²)", line=dict(color=AMBER)))
        fig.add_trace(go.Scatter(x=x, y=hist["Cloud cover (%)"], name="Cloud cover (%)", yaxis="y2",
                                 line=dict(color="#94a3b8", dash="dot")))
        fig.update_layout(title="Irradiance and cloud cover",
                          yaxis=dict(title="W/m²"), yaxis2=dict(title="%", overlaying="y", side="right", range=[0, 100]))
        st.plotly_chart(chart_layout(fig, 260), width="stretch")
    with c2:
        fig = go.Figure()
        fig.add_trace(go.Bar(x=x, y=hist["Curtailed (MW)"], name="Curtailed", marker_color=AMBER))
        fig.add_trace(go.Bar(x=x, y=hist["Fault loss (MW)"], name="Fault loss", marker_color=RED))
        fig.update_layout(title="Curtailment and fault loss (MW)", barmode="stack")
        st.plotly_chart(chart_layout(fig, 260), width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        fig = go.Figure()
        fig.add_trace(go.Bar(x=x, y=hist["Battery (MW)"], name="Battery (+ discharge)", marker_color=CYAN))
        fig.add_trace(go.Scatter(x=x, y=hist["Grid export (MW)"], name="Grid export", line=dict(color=ACCENT)))
        fig.update_layout(title="Battery power and grid export (MW)")
        st.plotly_chart(chart_layout(fig, 260), width="stretch")
    with c4:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x, y=hist["SOC (%)"], name="SOC (%)", line=dict(color=ACCENT)))
        fig.add_trace(go.Scatter(x=x, y=hist["Stored energy (MWh)"], name="Stored (MWh)", yaxis="y2",
                                 line=dict(color="#94a3b8", dash="dot")))
        fig.update_layout(title="Battery state of charge",
                          yaxis=dict(title="%", range=[0, 100]),
                          yaxis2=dict(title="MWh", overlaying="y", side="right"))
        st.plotly_chart(chart_layout(fig, 260), width="stretch")


def _inverter_panel(state: E.SimState, row: dict) -> None:
    section("Inverter fleet")
    st.markdown(
        " ".join(_status_chip(s) for s in (iv.NORMAL, iv.DERATED, iv.RECOVERING, iv.TRIPPED, iv.COMMS)),
        unsafe_allow_html=True,
    )
    st.dataframe(row["_units"], width="stretch", hide_index=True, height=260)
    c1, c2, c3 = st.columns([1.2, 1, 2])
    c1.selectbox("Inverter", list(range(1, iv.N_INVERTERS + 1)), key="sim_unit",
                 format_func=lambda u: f"INV-{u:02d}")
    with c2:
        st.write("")
        st.button("Trip", key="sim_trip", on_click=_cb_unit_action, args=("trip",), width="stretch")
        st.button("Recover", key="sim_recover", on_click=_cb_unit_action, args=("recover",), width="stretch")
    with c3:
        st.button("Comms loss", key="sim_comms_loss", on_click=_cb_unit_action, args=("comms_loss",))
        st.button("Comms restore", key="sim_comms_restore", on_click=_cb_unit_action, args=("comms_restore",))
        st.slider("Derate limit (%)", 10, 100, 100, key="sim_derate")
        st.button("Apply derate", key="sim_apply_derate", on_click=_cb_unit_action, args=("derate",))
    st.caption("Trip and derate are equipment faults that raise alarms. Comms loss is a telemetry fault: "
               "the unit is excluded from measurements and control but is not tripped, and comms "
               "restore needs no reset.")


def _alarm_panel(state: E.SimState) -> None:
    section("Alarms")
    book = state.alarms
    active = book.active_records()
    unacked = [r for r in active if not r.acknowledged]
    valid_ids = {r.record_id for r in unacked}
    # Drop selections that no longer refer to an open alarm, so the widget never holds stale values.
    st.session_state["sim_ack_pick"] = [i for i in st.session_state.get("sim_ack_pick", []) if i in valid_ids]
    c1, c2 = st.columns([3, 1])
    with c1:
        st.multiselect(
            "Select active alarms to acknowledge", [r.record_id for r in unacked], key="sim_ack_pick",
            format_func=lambda i: next(f"#{r.record_id} {r.equipment} · {r.description}" for r in unacked
                                       if r.record_id == i),
        )
        st.button("Acknowledge selected", key="sim_ack_sel", on_click=_cb_ack_selected)
    with c2:
        st.write("")
        st.button("Acknowledge all active", key="sim_ack_all", on_click=_cb_ack_all,
                  disabled=not unacked)
    frame = book.to_frame()
    if frame.empty:
        st.success("No alarms raised in this simulation run.")
    else:
        st.dataframe(frame.sort_values("ID", ascending=False), width="stretch", hide_index=True, height=260)
    st.caption("Acknowledging an alarm records that an operator has seen it. It does not clear the fault. "
               "An alarm clears only when its condition is no longer true.")


def _event_panel(state: E.SimState) -> None:
    section("Event history")
    events = E.event_frame(state)
    if events.empty:
        st.caption("No events yet.")
        return
    st.dataframe(events.iloc[::-1].head(200), width="stretch", hide_index=True, height=280)


def _parameter_form(state: E.SimState) -> None:
    gen = _generation()
    ac = sol.ac_rating_mw(state.config.capacity_mwp)
    with st.expander("Manual parameters (validated as one configuration)", expanded=False):
        with st.form(f"sim_params_form_{gen}"):
            cols = st.columns(3)
            for i, (key, label, lo, hi, step, scale) in enumerate(FORM_FIELDS):
                col = cols[i % 3]
                widget_key = f"p{gen}_{key}"
                current = _current_value(state.config, key)
                if key == "ppc_mode":
                    col.radio(label, list(pc.MODES), index=list(pc.MODES).index(current),
                              key=widget_key, horizontal=True)
                elif key == "bess.mode":
                    col.selectbox(label, list(bs.MODES), index=list(bs.MODES).index(current), key=widget_key)
                else:
                    top = hi if hi is not None else ac
                    col.number_input(label, min_value=float(lo), max_value=float(top),
                                     value=float(current) * scale, step=float(step), key=widget_key)
            st.caption(f"AC rating {ac:.2f} MW. Initial SOC is set when the simulation is reset or a "
                       "scenario is loaded, not while it runs.")
            st.form_submit_button("Apply parameters", on_click=_cb_apply_params)


def _controls(state: E.SimState) -> None:
    c1, c2, c3, c4 = st.columns([1, 1, 1, 1.4])
    c1.button("Pause" if state.running else "Start", key="sim_toggle", on_click=_cb_toggle,
              type="primary", width="stretch")
    c2.button("Step", key="sim_step", on_click=_cb_step, disabled=state.running, width="stretch")
    c3.button("Reset", key="sim_reset", on_click=_cb_reset, width="stretch")
    c4.selectbox("Speed (steps per second)", list(E.SPEEDS), index=list(E.SPEEDS).index(state.speed),
                 key="sim_speed", on_change=_cb_speed)
    s1, s2 = st.columns([3, 1])
    s1.selectbox("Predefined scenario", list(E.SCENARIOS), key="sim_scenario",
                 help=" | ".join(f"{k}: {v['description']}" for k, v in E.SCENARIOS.items()))
    s2.write("")
    s2.button("Load and start", key="sim_load_scenario", on_click=_cb_scenario, width="stretch")
    st.caption(E.SCENARIOS[st.session_state.get("sim_scenario", "Normal Operation")]["description"])


def _body() -> None:
    state = _state()
    E.advance_clock(state, time.monotonic())     # consumes elapsed time only; safe on every rerun

    _banner()
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        kind, text = flash
        (st.success if kind == "success" else st.error)(text)

    status = ("Running" if state.running else "Paused")
    st.markdown(
        f"<div class='muted'>Simulated clock <b>{state.sim_time:%a %d %b %Y · %H:%M}</b> · "
        f"step {state.step_index} · {status} · scenario <b>{state.scenario}</b> · "
        f"{state.speed:g} step/s</div>",
        unsafe_allow_html=True,
    )
    _controls(state)
    _parameter_form(state)

    row = state.latest
    section("Plant overview")
    st.markdown(_overview_html(state, row), unsafe_allow_html=True)
    _kpis(row)

    section("Generation and control")
    _charts(state)

    left, right = st.columns([1.25, 1])
    with left:
        _inverter_panel(state, row)
    with right:
        section("PPC control")
        st.markdown(
            f"Mode <b>{state.config.ppc_mode}</b> · setpoint <b>{row['Setpoint (MW)']:.2f} MW</b> · "
            f"ramp limit <b>{state.config.ramp_mw_per_min:.2f} MW/min</b> · "
            f"tracking <b>{min(row['Setpoint (MW)'], row['Available (MW)']):.2f} MW</b> (capped at available)",
            unsafe_allow_html=True,
        )
        st.caption("PPC output never exceeds available solar output. Ramp limits apply to commanded "
                   "changes; cloud or trips reduce output immediately.")
        section("Battery (BESS)")
        st.markdown(
            f"Mode <b>{state.config.bess.mode}</b> · power <b>{row['Battery (MW)']:+.2f} MW</b> · "
            f"SOC <b>{row['SOC (%)']:.1f}%</b> (window {state.config.bess.soc_min_pct:.0f}–"
            f"{state.config.bess.soc_max_pct:.0f}%) · available energy "
            f"<b>{row['Available energy (MWh)']:.2f} MWh</b>",
            unsafe_allow_html=True,
        )
        if state.bess.limit_hit:
            st.warning("Battery request clamped by SOC or power limits on the last step.")

    _alarm_panel(state)
    _event_panel(state)
    st.caption("Simulation only. Models are simplified and not validated against plant data or a digital twin. "
               "Simulated values are not actual plant data.")


def render() -> None:
    _state()
    st.fragment(run_every="1s")(_body)()

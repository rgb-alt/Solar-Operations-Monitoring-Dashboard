"""Simulation engine for the Simulation Center (demonstration only).

One shared SimState holds the plant configuration, inverter fleet, PPC and battery
state, alarms, event log and per-step history. The solar, inverter, PPC, BESS and
alarm models are pure functions; this module wires them together in a fixed order:

  1. scheduled scenario actions due at the new sim time
  2. inverter recovery timers
  3. solar irradiance -> DC power -> per-inverter AC output
  4. PPC dispatch (setpoint, ramp limit, available-power cap)
  5. BESS dispatch (mode request, then SOC and power limits)
  6. grid export = PPC output + battery power
  7. alarm evaluation and history record

Clock: sim time advances only by whole 5-minute steps. Wall-clock time is converted
to steps by advance_clock(), which consumes the time it converts, so Streamlit
reruns cannot count the same elapsed time twice. Nothing here uses randomness.

Rule: a "preview" (commit=False) recomputes the current step without changing state
history or ramp/energy memory. Operator actions use previews so alarms and KPIs
update immediately; only step_once() commits.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

import pandas as pd

import sim_alarms as al
import sim_bess as bs
import sim_inverters as iv
import sim_ppc as pc
import sim_solar as sol

STEP_MIN = 5
SIM_START = datetime(2026, 6, 1, 6, 0)   # fixed start so runs are reproducible
SPEEDS = (0.5, 1.0, 2.0, 4.0)            # simulated steps per real second
MAX_CATCHUP_STEPS = 12                   # cap on steps caught up after a long pause
HISTORY_LIMIT = 2000
EVENT_LIMIT = 500
LOW_GEN_FRACTION = 0.5
LOW_GEN_MIN_EXPECTED_MW = 1.0
SOC_LOW_MARGIN_PCT = 10.0
SOC_HIGH_MARGIN_PCT = 5.0

SET_RANGES = {
    "capacity_mwp": (5.0, 200.0, "Plant capacity", "MWp"),
    "peak_irradiance": (0.0, 1200.0, "Peak clear-sky irradiance", "W/m2"),
    "cloud_cover": (0.0, 1.0, "Cloud cover", "fraction"),
    "module_temp_c": (-10.0, 85.0, "Module temperature", "degC"),
}
SET_KEYS = tuple(SET_RANGES) + ("ramp_mw_per_min", "ppc_mode", "grid_limit_mw", "manual_setpoint_mw")


@dataclass
class SimConfig:
    capacity_mwp: float = 30.0
    peak_irradiance: float = 1000.0
    cloud_cover: float = 0.0
    module_temp_c: float = 45.0
    ramp_mw_per_min: float = 2.0
    ppc_mode: str = pc.AUTO
    grid_limit_mw: float = 22.0
    manual_setpoint_mw: float = 20.0
    bess: bs.BessConfig = field(default_factory=bs.BessConfig)


@dataclass
class ScheduledAction:
    at: datetime
    action: dict


@dataclass
class SimState:
    config: SimConfig
    sim_time: datetime
    inverters: list
    alarms: al.AlarmBook
    bess: bs.BessState
    step_index: int = 0
    running: bool = False
    speed: float = 1.0
    last_wall: float | None = None
    scenario: str = "Manual"
    schedule: list = field(default_factory=list)
    events: list = field(default_factory=list)
    history: list = field(default_factory=list)
    ppc_output_mw: float = 0.0
    latest: dict | None = None


# ----------------------------------------------------------------------------
# Construction and validation
# ----------------------------------------------------------------------------
def validate_config(cfg: SimConfig) -> None:
    for key, (lo, hi, label, unit) in SET_RANGES.items():
        value = getattr(cfg, key)
        if not (isinstance(value, (int, float)) and math.isfinite(value) and lo <= value <= hi):
            raise ValueError(f"{label} must be between {lo:g} and {hi:g} {unit}.")
    pc.validate_ramp(cfg.ramp_mw_per_min)
    if cfg.ppc_mode not in pc.MODES:
        raise ValueError(f"PPC mode must be one of {', '.join(pc.MODES)}.")
    ac = sol.ac_rating_mw(cfg.capacity_mwp)
    pc.validate_setpoint(cfg.grid_limit_mw, ac)
    pc.validate_setpoint(cfg.manual_setpoint_mw, ac)
    bs.validate(cfg.bess, ac)


def new_state() -> SimState:
    cfg = SimConfig()
    bess_state = bs.BessState(energy_mwh=cfg.bess.capacity_mwh * cfg.bess.initial_soc_pct / 100.0)
    state = SimState(config=cfg, sim_time=SIM_START, inverters=iv.make_fleet(),
                     alarms=al.AlarmBook(), bess=bess_state)
    _compute(state, commit=False)
    return state


def _log(state: SimState, source: str, message: str) -> None:
    state.events.append({"Time": state.sim_time.strftime("%H:%M"), "Source": source, "Event": message})
    del state.events[:-EVENT_LIMIT]


def _with_value(cfg: SimConfig, key: str, value) -> SimConfig:
    """Return a copy of cfg with one parameter changed (no validation across fields)."""
    ac = sol.ac_rating_mw(cfg.capacity_mwp)
    if key.startswith("bess."):
        field_name = key.split(".", 1)[1]
        if field_name not in bs.BessConfig.__dataclass_fields__:
            raise ValueError(f"Unknown battery parameter '{field_name}'.")
        if field_name == "mode":
            value = str(value)
        else:
            value = float(value)
        return replace(cfg, bess=replace(cfg.bess, **{field_name: value}))
    if key == "ppc_mode":
        return replace(cfg, ppc_mode=str(value))
    if key == "ramp_mw_per_min":
        return replace(cfg, ramp_mw_per_min=pc.validate_ramp(value))
    if key in ("grid_limit_mw", "manual_setpoint_mw"):
        return replace(cfg, **{key: pc.validate_setpoint(value, ac)})
    if key in SET_RANGES:
        return replace(cfg, **{key: float(value)})
    raise ValueError(f"Unknown simulation parameter '{key}'.")


def _set_value(state: SimState, key: str, value) -> str:
    candidate = _with_value(state.config, key, value)
    validate_config(candidate)
    state.config = candidate
    return f"{key} set to {value}."


def apply_config(state: SimState, changes: dict) -> str:
    """Apply several parameter changes together, validated as one configuration."""
    if not changes:
        return "No parameters changed."
    candidate = state.config
    for key, value in changes.items():
        candidate = _with_value(candidate, key, value)
    validate_config(candidate)
    state.config = candidate
    summary = ", ".join(f"{k}={v}" for k, v in changes.items())
    _log(state, "Operator", f"Parameters updated: {summary}")
    row = _compute(state, commit=False)
    _evaluate_alarms(state, row)
    return f"Updated {len(changes)} parameter(s)."


# ----------------------------------------------------------------------------
# Actions (operator or scheduled)
# ----------------------------------------------------------------------------
def apply_action(state: SimState, action: dict, source: str = "Operator") -> str:
    """Validate and apply one action, log it, and refresh the current-step preview.

    Raises ValueError with an operator-readable message if the action is invalid.
    """
    kind = action.get("type")
    if kind == "set":
        message = _set_value(state, action["key"], action["value"])
    elif kind == "trip":
        message = iv.trip(state.inverters, action["unit"])
    elif kind == "recover":
        message = iv.recover(state.inverters, action["unit"])
    elif kind == "derate":
        message = iv.set_derate(state.inverters, action["unit"], float(action["fraction"]))
    elif kind == "comms_loss":
        message = iv.comms_loss(state.inverters, action["unit"])
    elif kind == "comms_restore":
        message = iv.comms_restore(state.inverters, action["unit"])
    elif kind == "ack":
        message = state.alarms.acknowledge(int(action["id"]), state.sim_time)
    elif kind == "ack_all":
        n = state.alarms.acknowledge_all_active(state.sim_time)
        message = f"{n} active alarm(s) acknowledged. Faults remain active until their conditions clear."
    else:
        raise ValueError(f"Unknown action '{kind}'.")
    _log(state, source, message)
    row = _compute(state, commit=False)
    _evaluate_alarms(state, row)
    return message


def _apply_safely(state: SimState, action: dict, source: str) -> str:
    """apply_action, but non-numeric values become ValueError with a readable message."""
    try:
        return apply_action(state, action, source)
    except TypeError as exc:
        raise ValueError("Enter a numeric value.") from exc


# ----------------------------------------------------------------------------
# Physics and control step
# ----------------------------------------------------------------------------
def _compute(state: SimState, commit: bool) -> dict:
    cfg = state.config
    ac = sol.ac_rating_mw(cfg.capacity_mwp)
    hour = state.sim_time.hour + state.sim_time.minute / 60.0
    clear = sol.clear_sky_irradiance(cfg.peak_irradiance, hour)
    irradiance = clear * sol.cloud_factor(cfg.cloud_cover)
    dc = sol.dc_power_mw(cfg.capacity_mwp, irradiance, cfg.module_temp_c)
    expected = sol.expected_power_mw(cfg.capacity_mwp, clear)
    fleet = iv.fleet_output(state.inverters, dc, ac)

    setpoint = pc.active_setpoint(cfg.ppc_mode, cfg.grid_limit_mw, cfg.manual_setpoint_mw, ac)
    ppc = pc.dispatch(setpoint, fleet.available_mw, state.ppc_output_mw,
                      cfg.ramp_mw_per_min * STEP_MIN)

    request, ref = bs.requested_power(cfg.bess, ppc.output_mw, hour, state.bess.smoothing_ref_mw, STEP_MIN)
    battery, energy, hit = bs.apply_limits(request, ppc.output_mw, state.bess.energy_mwh,
                                           cfg.bess, STEP_MIN / 60.0)
    grid_export = ppc.output_mw + battery
    soc = bs.soc_pct(energy, cfg.bess)

    row = {
        "Time": state.sim_time,
        "Step": state.step_index,
        "Clear-sky irradiance (W/m²)": round(clear, 1),
        "Irradiance (W/m²)": round(irradiance, 1),
        "Cloud cover (%)": round(cfg.cloud_cover * 100, 1),
        "Module temp (°C)": cfg.module_temp_c,
        "Expected (MW)": round(expected, 3),
        "Healthy DC-limited (MW)": round(fleet.ideal_mw, 3),
        "Available (MW)": round(fleet.available_mw, 3),
        "Fault loss (MW)": round(max(0.0, fleet.ideal_mw - fleet.available_mw), 3),
        "Setpoint (MW)": round(setpoint, 3),
        "PPC output (MW)": round(ppc.output_mw, 3),
        "Curtailed (MW)": round(ppc.curtailed_mw, 3),
        "Battery (MW)": round(battery, 3),
        "SOC (%)": round(soc, 2),
        "Stored energy (MWh)": round(energy, 3),
        "Grid export (MW)": round(grid_export, 3),
        "Availability (%)": round(fleet.availability_pct, 1),
        "Limit hit": hit,
        "Available energy (MWh)": round(bs.stored_energy_available_mwh(energy, cfg.bess), 3),
        "_units": fleet.units,
    }
    if commit:
        state.ppc_output_mw = ppc.output_mw
        state.bess = bs.BessState(energy_mwh=energy, power_mw=battery, limit_hit=hit,
                                  smoothing_ref_mw=ref)
        state.history.append({k: v for k, v in row.items() if not k.startswith("_")})
        del state.history[:-HISTORY_LIMIT]
    state.latest = row
    return row


def _evaluate_alarms(state: SimState, row: dict) -> None:
    cfg = state.config
    conds: dict[str, al.Condition] = {}
    for inv in state.inverters:
        conds[f"trip|{inv.name}"] = al.Condition(
            inv.tripped, al.CRITICAL, "Inverter trip", inv.name,
            "Tripped on fault; output held at zero")
        conds[f"derate|{inv.name}"] = al.Condition(
            inv.derate < 1.0 and not inv.tripped, al.WARNING, "Inverter derating", inv.name,
            f"Derated to {inv.derate:.0%} of rated AC")
        conds[f"comms|{inv.name}"] = al.Condition(
            not inv.comms_ok, al.WARNING, "Communication failure", inv.name,
            "Telemetry and control link lost; unit excluded from plant output")

    expected = row["Expected (MW)"]
    available = row["Available (MW)"]
    conds["lowgen|plant"] = al.Condition(
        expected > LOW_GEN_MIN_EXPECTED_MW and available < LOW_GEN_FRACTION * expected,
        al.WARNING, "Low generation", "Plant",
        f"Available {available:.2f} MW below {LOW_GEN_FRACTION:.0%} of expected {expected:.2f} MW")
    curtailed = row["Curtailed (MW)"]
    conds["curtail|ppc"] = al.Condition(
        curtailed > pc.CURTAILMENT_ALARM_MW, al.INFO, "PPC curtailment", "PPC",
        f"Curtailing {curtailed:.2f} MW to follow setpoint {row['Setpoint (MW)']:.2f} MW")
    soc = row["SOC (%)"]
    conds["soc_low|bess"] = al.Condition(
        soc < cfg.bess.soc_min_pct + SOC_LOW_MARGIN_PCT, al.WARNING, "Low battery SOC", "BESS",
        f"SOC {soc:.1f}% near minimum {cfg.bess.soc_min_pct:.0f}%")
    conds["soc_high|bess"] = al.Condition(
        soc > cfg.bess.soc_max_pct - SOC_HIGH_MARGIN_PCT, al.WARNING, "High battery SOC", "BESS",
        f"SOC {soc:.1f}% near maximum {cfg.bess.soc_max_pct:.0f}%")
    conds["bess_limit|bess"] = al.Condition(
        bool(row["Limit hit"]), al.WARNING, "Battery operating limit", "BESS",
        "Requested battery power clamped by SOC or power limit")

    for message in state.alarms.evaluate(state.sim_time, conds):
        _log(state, "Alarm", message)


# ----------------------------------------------------------------------------
# Clock and step control
# ----------------------------------------------------------------------------
def step_once(state: SimState) -> dict:
    """Advance the simulation by exactly one step and commit it."""
    state.step_index += 1
    state.sim_time += timedelta(minutes=STEP_MIN)
    due = [s for s in state.schedule if s.at <= state.sim_time]
    state.schedule = [s for s in state.schedule if s.at > state.sim_time]
    for item in due:
        try:
            _apply_safely(state, item.action, source="Scenario")
        except ValueError as exc:
            _log(state, "Scenario", f"Scheduled action failed: {exc}")
    for message in iv.tick(state.inverters):
        _log(state, "Inverter", message)
    row = _compute(state, commit=True)
    _evaluate_alarms(state, row)
    return row


def set_running(state: SimState, running: bool, now: float) -> None:
    if running and not state.running:
        state.last_wall = now
    if not running:
        state.last_wall = None
    state.running = running
    _log(state, "Operator", "Simulation started." if running else "Simulation paused.")


def set_speed(state: SimState, speed: float) -> None:
    if speed not in SPEEDS:
        raise ValueError(f"Speed must be one of {', '.join(str(s) for s in SPEEDS)} steps per second.")
    state.speed = float(speed)


def advance_clock(state: SimState, now: float) -> int:
    """Convert elapsed wall time into whole steps. Returns the number of steps run.

    Consumes exactly the time it converts, so calling this twice with the same
    `now` returns 0 the second time.
    """
    if not state.running:
        return 0
    if state.last_wall is None:
        state.last_wall = now
        return 0
    elapsed = max(0.0, now - state.last_wall)
    due = elapsed * state.speed
    n = int(due)
    if n > MAX_CATCHUP_STEPS:
        n = MAX_CATCHUP_STEPS
        state.last_wall = now          # drop the backlog rather than fast-forward a long pause
    else:
        state.last_wall += n / state.speed
    for _ in range(n):
        step_once(state)
    return n


# ----------------------------------------------------------------------------
# Scenarios
# ----------------------------------------------------------------------------
def _at(hour: int, minute: int = 0) -> datetime:
    return SIM_START.replace(hour=hour, minute=minute)


SCENARIOS: dict[str, dict] = {
    "Normal Operation": {
        "description": "Clear sky, healthy fleet, PPC follows the grid dispatch limit.",
        "set": {},
        "schedule": [],
    },
    "Cloud Coverage": {
        "description": "A 85% cloud band passes over the plant from 10:00 to 11:00.",
        "set": {},
        "schedule": [
            (10, 0, {"type": "set", "key": "cloud_cover", "value": 0.85}),
            (11, 0, {"type": "set", "key": "cloud_cover", "value": 0.0}),
        ],
    },
    "Single Inverter Trip": {
        "description": "INV-05 trips at 11:00 and stays tripped until an operator recovers it.",
        "set": {},
        "schedule": [(11, 0, {"type": "trip", "unit": 5})],
    },
    "Multiple Inverter Trips": {
        "description": "Two trips, one comms failure and one derate between 10:30 and 12:00.",
        "set": {},
        "schedule": [
            (10, 30, {"type": "trip", "unit": 3}),
            (11, 0, {"type": "trip", "unit": 11}),
            (11, 30, {"type": "comms_loss", "unit": 8}),
            (12, 0, {"type": "derate", "unit": 14, "fraction": 0.6}),
        ],
    },
    "PPC Curtailment": {
        "description": "The grid dispatch limit drops to 12 MW from 09:30 to 13:00.",
        "set": {},
        "schedule": [
            (9, 30, {"type": "set", "key": "grid_limit_mw", "value": 12.0}),
            (13, 0, {"type": "set", "key": "grid_limit_mw", "value": 22.0}),
        ],
    },
    "BESS Peak Shaving": {
        "description": "Export capped at 18 MW. Midday surplus charges the battery; evening support discharges it.",
        "set": {"bess.mode": bs.MODE_PEAK, "bess.peak_limit_mw": 18.0, "bess.initial_soc_pct": 40.0},
        "schedule": [
            (10, 0, {"type": "set", "key": "cloud_cover", "value": 0.4}),
            (11, 0, {"type": "set", "key": "cloud_cover", "value": 0.0}),
        ],
    },
}


def build_scenario(name: str, now: float) -> SimState:
    """Fresh state with a predefined scenario loaded, then started."""
    if name not in SCENARIOS:
        raise ValueError(f"Unknown scenario '{name}'.")
    spec = SCENARIOS[name]
    state = new_state()
    for key, value in spec["set"].items():
        _set_value(state, key, value)
    # The starting battery charge comes from the scenario config, so re-derive it here.
    state.bess = bs.BessState(energy_mwh=state.config.bess.capacity_mwh
                              * state.config.bess.initial_soc_pct / 100.0)
    _compute(state, commit=False)
    state.scenario = name
    state.schedule = [ScheduledAction(_at(h, m), action) for h, m, action in spec["schedule"]]
    _log(state, "Scenario", f"Loaded '{name}': {spec['description']}")
    set_running(state, True, now)
    return state


# ----------------------------------------------------------------------------
# Views of the state for the UI
# ----------------------------------------------------------------------------
HISTORY_COLUMNS_FOR_CHARTS = [
    "Time", "Clear-sky irradiance (W/m²)", "Irradiance (W/m²)", "Cloud cover (%)", "Expected (MW)",
    "Available (MW)", "Setpoint (MW)", "PPC output (MW)", "Curtailed (MW)", "Battery (MW)",
    "SOC (%)", "Grid export (MW)", "Stored energy (MWh)", "Fault loss (MW)",
]


def history_frame(state: SimState) -> pd.DataFrame:
    if not state.history:
        return pd.DataFrame(columns=HISTORY_COLUMNS_FOR_CHARTS)
    return pd.DataFrame(state.history)[HISTORY_COLUMNS_FOR_CHARTS]


def event_frame(state: SimState) -> pd.DataFrame:
    return pd.DataFrame(state.events, columns=["Time", "Source", "Event"])

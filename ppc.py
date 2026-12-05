"""Power Plant Controller (PPC) simulation.

Models the plant-level control loop a utility EMS uses:
  - grid dispatch setpoint (with curtailment windows)
  - active-power tracking with a ramp-rate limit and a tracking deadband
  - reactive-power (power factor) setpoint
  - communication health and controller state
  - command validation (Local/Remote mode, comms, range)

Commands are simulated: they change this model's state and are logged in the
UI. Nothing here talks to real plant equipment.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime

import pandas as pd

import solar_data as sd
from solar_data import SITES

PPC_FIRMWARE = "PPC-EMS 4.2.1"
RAMP_FRACTION_PER_MIN = 0.10   # max change of output: 10% of rated MWp per minute
DEADBAND_FRACTION = 0.02       # tracking tolerance: 2% of rated MWp
STEP_MIN = 5                   # control interval, minutes (matches intraday profile)
PF_MIN, PF_MAX = 0.90, 1.00    # accepted lagging power-factor range for commands
PF_DEFAULT = 0.98
MODES = ("Remote", "Local")


def _curtailment_window(site: str, day: date) -> tuple[float, float, float] | None:
    """Optional grid-dispatch curtailment window: (start_h, end_h, limit_fraction)."""
    r = random.Random(f"{site}|curtail|{day}")
    if r.random() < 0.4:
        start = r.uniform(9.5, 12.0)
        return start, start + r.uniform(2.0, 3.5), r.uniform(0.5, 0.7)
    return None


def dispatch_setpoint_mw(site: str, day: date, hour: float) -> float:
    """Grid-operator dispatch limit for a given hour, in MW."""
    cap = SITES[site]["capacity_mwp"]
    fraction = 0.92 + 0.05 * math.sin(2 * math.pi * (hour - 6) / 24)
    window = _curtailment_window(site, day)
    if window and window[0] <= hour < window[1]:
        fraction = min(fraction, window[2])
    return round(cap * fraction, 2)


def _q_setpoint(p_mw: float, pf: float) -> float:
    """Reactive power (MVAr, lagging) for an active-power level and PF setpoint."""
    if p_mw <= 0:
        return 0.0
    return p_mw * math.tan(math.acos(pf))


def intraday(site: str, day: date, override_mw: float | None = None, pf: float = PF_DEFAULT) -> pd.DataFrame:
    """Full-day control-loop simulation at 5-minute steps."""
    cap = SITES[site]["capacity_mwp"]
    profile = sd.intraday_profile(site, day)
    max_step = RAMP_FRACTION_PER_MIN * cap * STEP_MIN
    rng = random.Random(f"{site}|ppc|{day}")
    actual = 0.0
    rows = []
    for _, row in profile.iterrows():
        hour = row["Time"].hour + row["Time"].minute / 60
        available = float(row["AC output (MW)"])
        setpoint = override_mw if override_mw is not None else dispatch_setpoint_mw(site, day, hour)
        setpoint = min(max(setpoint, 0.0), cap)
        target = min(available, setpoint)
        delta = max(-max_step, min(max_step, target - actual))
        actual = max(0.0, actual + delta)
        q_set = _q_setpoint(setpoint, pf)
        q_actual = _q_setpoint(actual, pf) * (1 + rng.gauss(0, 0.01)) if actual > 0 else 0.0
        rows.append(
            {
                "Time": row["Time"],
                "Available (MW)": round(available, 2),
                "Setpoint (MW)": round(setpoint, 2),
                "Actual (MW)": round(actual, 2),
                "Tracking error (MW)": round(actual - target, 2),
                "Q setpoint (MVAr)": round(q_set, 2),
                "Q actual (MVAr)": round(q_actual, 2),
            }
        )
    return pd.DataFrame(rows)


def deadband_compliance(df: pd.DataFrame, site: str) -> float:
    """Share of curtailed steps (setpoint below available) tracked within the deadband."""
    cap = SITES[site]["capacity_mwp"]
    curtailed = df[df["Setpoint (MW)"] < df["Available (MW)"]]
    if curtailed.empty:
        return 100.0
    within = curtailed["Tracking error (MW)"].abs() <= DEADBAND_FRACTION * cap
    return float(within.mean() * 100)


def live_state(site: str, now: datetime, mode: str, override_mw: float | None, pf: float) -> dict:
    """Controller snapshot at the current 5-minute step."""
    cap = SITES[site]["capacity_mwp"]
    day = now.date()
    df = intraday(site, day, override_mw, pf)
    step = min(int((now.hour * 60 + now.minute) // STEP_MIN), len(df) - 1)
    row = df.iloc[step]
    comm_ok = sd.comm_link_ok(site, day)
    hb_rng = random.Random(f"{site}|hb|{int(now.timestamp() // 5)}")
    heartbeat = round(hb_rng.uniform(0.4, 4.5), 1) if comm_ok else None
    setpoint = float(row["Setpoint (MW)"])
    target = min(float(row["Available (MW)"]), setpoint)
    actual = float(row["Actual (MW)"])

    if mode == "Local":
        state = "Local control (remote setpoints blocked)"
    elif not comm_ok:
        state = "Comms lost: holding last setpoint"
    elif row["Available (MW)"] < 0.02 * cap:
        state = "Standby (no irradiance)"
    elif abs(actual - target) > DEADBAND_FRACTION * cap:
        state = "Ramp limited"
    elif setpoint < float(row["Available (MW)"]):
        state = "Curtailing to setpoint"
    else:
        state = "Tracking (unconstrained)"

    return {
        "mode": mode,
        "comm_ok": comm_ok,
        "heartbeat_s": heartbeat,
        "state": state,
        "setpoint_mw": setpoint,
        "available_mw": float(row["Available (MW)"]),
        "actual_mw": actual,
        "tracking_error_mw": float(row["Tracking error (MW)"]),
        "pf_setpoint": pf,
        "q_setpoint": float(row["Q setpoint (MVAr)"]),
        "q_actual": float(row["Q actual (MVAr)"]),
        "ramp_limit_mw": round(RAMP_FRACTION_PER_MIN * cap * STEP_MIN, 2),
        "override_mw": override_mw,
        "firmware": PPC_FIRMWARE,
        "df": df,
    }


def validate_command(site: str, kind: str, value: float, mode: str, comm_ok: bool) -> tuple[bool, str]:
    """Return (accepted, reason) for a command before it is applied."""
    if mode != "Remote":
        return False, "PPC is in Local mode. Switch to Remote to accept commands."
    if not comm_ok:
        return False, "No communication to the PPC. Command not delivered."
    if kind == "active":
        cap = SITES[site]["capacity_mwp"]
        if not 0 <= value <= cap:
            return False, f"Setpoint must be between 0 and {cap:.1f} MW."
        return True, "Accepted. Ramp-rate limit applies."
    if kind == "pf":
        if not PF_MIN <= value <= PF_MAX:
            return False, f"Power factor must be between {PF_MIN:.2f} and {PF_MAX:.2f} (lagging)."
        return True, "Accepted."
    return False, "Unknown command type."

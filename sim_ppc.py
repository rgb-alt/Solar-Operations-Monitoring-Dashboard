"""Power Plant Controller model for the Simulation Center (demonstration only).

Sign and unit conventions: all values in MW. The PPC never commands more than the
available solar output, and output changes toward the setpoint at a bounded rate.

Two modes:
  - Auto:   setpoint = grid dispatch limit (operator-configured).
  - Manual: setpoint = operator-entered active power setpoint.

Physical availability can drop instantly (cloud, trip), so the output is capped
by available power immediately. The ramp limit applies only to changes the
PPC commands toward a higher or lower setpoint.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

AUTO = "Auto"
MANUAL = "Manual"
MODES = (AUTO, MANUAL)
RAMP_MIN, RAMP_MAX = 0.1, 10.0      # MW per minute
CURTAILMENT_ALARM_MW = 0.5          # curtailment above this raises an alarm


@dataclass(frozen=True)
class PpcResult:
    output_mw: float
    curtailed_mw: float
    target_mw: float


def validate_setpoint(value: float, ac_rated_mw: float) -> float:
    """Return the setpoint as a float, or raise ValueError if out of range."""
    try:
        sp = float(value)
    except (TypeError, ValueError):
        raise ValueError("Setpoint must be a number.") from None
    if not math.isfinite(sp):
        raise ValueError("Setpoint must be a finite number.")
    if sp < 0 or sp > ac_rated_mw:
        raise ValueError(f"Setpoint must be between 0 and {ac_rated_mw:.2f} MW (AC rating).")
    return sp


def validate_ramp(value: float) -> float:
    try:
        r = float(value)
    except (TypeError, ValueError):
        raise ValueError("Ramp rate must be a number.") from None
    if not (RAMP_MIN <= r <= RAMP_MAX):
        raise ValueError(f"Ramp rate must be between {RAMP_MIN} and {RAMP_MAX} MW/min.")
    return r


def active_setpoint(mode: str, grid_limit_mw: float, manual_setpoint_mw: float, ac_rated_mw: float) -> float:
    raw = grid_limit_mw if mode == AUTO else manual_setpoint_mw
    return min(max(raw, 0.0), ac_rated_mw)


def dispatch(setpoint_mw: float, available_mw: float, previous_mw: float,
             ramp_mw_per_step: float) -> PpcResult:
    """One control step: move toward the setpoint within the ramp limit, capped by availability."""
    target = min(setpoint_mw, available_mw)               # never command more than is available
    delta = max(-ramp_mw_per_step, min(ramp_mw_per_step, target - previous_mw))
    output = max(0.0, min(available_mw, previous_mw + delta))
    curtailed = max(0.0, available_mw - output)
    return PpcResult(output_mw=output, curtailed_mw=curtailed, target_mw=target)

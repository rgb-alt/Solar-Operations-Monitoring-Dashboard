"""Battery energy storage model for the Simulation Center (demonstration only).

Power-flow convention (plant point of interconnection, MW):
  - Solar output (PPC) is positive generation.
  - Battery power is positive when discharging to the grid, negative when charging.
  - Grid export = solar output + battery power.
  - The battery charges only from plant output, never from the grid.

Energy: SOC changes by |P| * dt / efficiency when discharging and by |P| * dt *
efficiency when charging, with one-way efficiency = sqrt(round-trip efficiency).
Power is clamped so that SOC stays inside [soc_min, soc_max].
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MODE_STANDBY = "Standby"
MODE_MANUAL = "Manual"
MODE_SMOOTHING = "Smoothing"
MODE_PEAK = "Peak shaving"
MODES = (MODE_STANDBY, MODE_MANUAL, MODE_SMOOTHING, MODE_PEAK)
PEAK_WINDOW_H = (17.0, 21.0)     # evening window in which peak shaving may discharge


@dataclass
class BessConfig:
    capacity_mwh: float = 20.0
    max_charge_mw: float = 5.0
    max_discharge_mw: float = 5.0
    soc_min_pct: float = 10.0
    soc_max_pct: float = 95.0
    initial_soc_pct: float = 50.0
    rte: float = 0.88
    mode: str = MODE_PEAK
    peak_limit_mw: float = 20.0      # grid export limit used by peak shaving
    manual_mw: float = 0.0           # positive discharge, negative charge
    smoothing_tau_min: float = 15.0


@dataclass
class BessState:
    energy_mwh: float
    power_mw: float = 0.0
    limit_hit: bool = False
    smoothing_ref_mw: float | None = None


def validate(cfg: BessConfig, ac_rated_mw: float) -> None:
    """Raise ValueError describing the first invalid battery parameter."""
    checks = [
        (cfg.capacity_mwh >= 1 and cfg.capacity_mwh <= 200, "Battery capacity must be 1-200 MWh."),
        (cfg.max_charge_mw >= 0.1 and cfg.max_charge_mw <= 100, "Max charge power must be 0.1-100 MW."),
        (cfg.max_discharge_mw >= 0.1 and cfg.max_discharge_mw <= 100, "Max discharge power must be 0.1-100 MW."),
        (0 <= cfg.soc_min_pct <= 50, "Minimum SOC must be 0-50%."),
        (50 <= cfg.soc_max_pct <= 100, "Maximum SOC must be 50-100%."),
        (cfg.soc_max_pct - cfg.soc_min_pct >= 10, "SOC window must be at least 10 percentage points."),
        (cfg.soc_min_pct <= cfg.initial_soc_pct <= cfg.soc_max_pct, "Initial SOC must lie inside the SOC window."),
        (0.6 <= cfg.rte <= 0.98, "Round-trip efficiency must be 60-98%."),
        (cfg.mode in MODES, f"Battery mode must be one of {', '.join(MODES)}."),
        (0 <= cfg.peak_limit_mw <= ac_rated_mw, f"Peak-shaving limit must be 0-{ac_rated_mw:.2f} MW."),
        (-cfg.max_charge_mw <= cfg.manual_mw <= cfg.max_discharge_mw,
         "Manual battery power must be within the charge and discharge limits."),
        (1 <= cfg.smoothing_tau_min <= 60, "Smoothing time constant must be 1-60 minutes."),
    ]
    for ok, message in checks:
        if not ok:
            raise ValueError(message)


def one_way_efficiency(cfg: BessConfig) -> float:
    return math.sqrt(cfg.rte)


def soc_pct(energy_mwh: float, cfg: BessConfig) -> float:
    return 100.0 * energy_mwh / cfg.capacity_mwh


def stored_energy_available_mwh(energy_mwh: float, cfg: BessConfig) -> float:
    """Energy that can still be discharged down to the minimum SOC (MWh, at the battery)."""
    return max(0.0, energy_mwh - cfg.capacity_mwh * cfg.soc_min_pct / 100.0)


def requested_power(cfg: BessConfig, plant_mw: float, hour: float,
                    smoothing_ref_mw: float | None, step_min: float) -> tuple[float, float]:
    """Dispatch request before SOC and power limits. Returns (request_mw, new_smoothing_ref_mw)."""
    mode = cfg.mode
    if mode == MODE_STANDBY:
        return 0.0, smoothing_ref_mw
    if mode == MODE_MANUAL:
        return cfg.manual_mw, smoothing_ref_mw
    if mode == MODE_SMOOTHING:
        if smoothing_ref_mw is None:
            smoothing_ref_mw = plant_mw
        alpha = min(1.0, step_min / cfg.smoothing_tau_min)
        smoothing_ref_mw = smoothing_ref_mw + alpha * (plant_mw - smoothing_ref_mw)
        return smoothing_ref_mw - plant_mw, smoothing_ref_mw
    # Peak shaving: keep grid export at or below the limit.
    if plant_mw > cfg.peak_limit_mw:
        return -min(plant_mw - cfg.peak_limit_mw, cfg.max_charge_mw), smoothing_ref_mw
    lo, hi = PEAK_WINDOW_H
    if lo <= hour < hi and plant_mw < cfg.peak_limit_mw:
        return min(cfg.peak_limit_mw - plant_mw, cfg.max_discharge_mw), smoothing_ref_mw
    return 0.0, smoothing_ref_mw


def apply_limits(request_mw: float, plant_mw: float, energy_mwh: float, cfg: BessConfig,
                 dt_h: float) -> tuple[float, float, bool]:
    """Clamp the request to power, SOC and solar-availability limits.

    Returns (battery_mw, new_energy_mwh, limit_hit).
    """
    eta = one_way_efficiency(cfg)
    e_min = cfg.capacity_mwh * cfg.soc_min_pct / 100.0
    e_max = cfg.capacity_mwh * cfg.soc_max_pct / 100.0
    p = request_mw
    if p > 0:
        # Discharging removes p * dt / eta from the stored energy.
        limit = min(cfg.max_discharge_mw, max(0.0, (energy_mwh - e_min) * eta / dt_h))
        p = min(p, limit)
    elif p < 0:
        # Charging adds |p| * dt * eta, and can only use plant output.
        limit = min(cfg.max_charge_mw, max(0.0, (e_max - energy_mwh) / (dt_h * eta)), max(0.0, plant_mw))
        p = max(p, -limit)
    hit = abs(p - request_mw) > 1e-9
    if p > 0:
        energy_mwh -= p * dt_h / eta
    elif p < 0:
        energy_mwh += -p * dt_h * eta
    energy_mwh = min(max(energy_mwh, e_min), e_max)
    return p, energy_mwh, hit

"""Battery Energy Storage System (BESS) simulation, one battery per plant.

Models state of charge, power dispatch (charge on midday surplus, discharge in the
evening peak), health (SOH, cycles, remaining life), round-trip efficiency, rack and
cell monitoring, and the analytics the operations team uses (peak shaving,
arbitrage, load shifting, grid support, degradation). Simulated only.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta

import pandas as pd

from solar_data import now_pht

BESS = {
    "Central Operations Center": {"mw": 5.0, "mwh": 10.0, "lat": 15.50, "lon": 120.66, "chemistry": "LFP"},
    "Remote Plant A": {"mw": 20.0, "mwh": 40.0, "lat": 15.62, "lon": 121.02, "chemistry": "LFP"},
    "Remote Plant B": {"mw": 10.0, "mwh": 20.0, "lat": 10.70, "lon": 122.99, "chemistry": "LFP"},
}
RACK_MWH = 0.5
CELL_COUNT_PER_RACK = 416          # LFP cells in series per rack (illustrative)
STEP_MIN = 5
PRICE_OFFPEAK = 4.2                # PHP/kWh, illustrative WESM-style spread
PRICE_PEAK = 9.6
PRICE_SHOULDER = 6.0
DESIGN_LIFE_YEARS = 15
CYCLE_LIFE = 6000                  # cycles to end of life at 80% SOH


def _rng(*parts) -> random.Random:
    return random.Random("|".join(str(p) for p in parts))


def spec(site: str) -> dict:
    return BESS[site]


def racks(site: str) -> int:
    return max(1, math.ceil(BESS[site]["mwh"] / RACK_MWH))


def price_php(hour: float) -> float:
    if 18 <= hour < 22:
        return PRICE_PEAK
    if 0 <= hour < 6:
        return PRICE_OFFPEAK
    if 10 <= hour < 15:
        return PRICE_SHOULDER - 1.0
    return PRICE_SHOULDER


def _health(site: str, day: date) -> dict:
    """Stable health numbers for a battery on a given day."""
    r = _rng(site, "bess-health")
    days_in_service = r.randint(700, 1500)
    cycles = int(days_in_service * r.uniform(0.7, 1.05))
    # SOH falls 20 points at end of cycle life, plus 0.8 points per year of calendar ageing.
    soh = round(max(80.0, min(100.0, 100 - (cycles / CYCLE_LIFE) * 20 - days_in_service / 365 * 0.8)), 2)
    remaining_cycles = max(0, int(CYCLE_LIFE * (soh - 80) / 20))
    remaining_years = round(max(0.0, DESIGN_LIFE_YEARS - days_in_service / 365), 1)
    return {
        "SOH (%)": soh,
        "Cycle count": cycles,
        "Remaining cycles (est.)": remaining_cycles,
        "Remaining useful life (yrs)": remaining_years,
        "Days in service": days_in_service,
    }


def day_profile(site: str, day: date) -> pd.DataFrame:
    """5-minute charge/discharge and SOC profile for one day."""
    s = BESS[site]
    health = _health(site, day)
    r = _rng(site, "bess-day", day)
    usable = s["mwh"] * health["SOH (%)"] / 100
    rte = r.uniform(0.86, 0.90)
    eff = math.sqrt(rte)
    soc = 0.35 + r.uniform(0, 0.1)
    rows = []
    for step in range(24 * 60 // STEP_MIN):
        t = datetime.combine(day, datetime.min.time()) + timedelta(minutes=step * STEP_MIN)
        hour = step * STEP_MIN / 60
        power = 0.0  # +MW discharge, -MW charge
        if 10 <= hour < 15 and soc < 0.95:
            power = -min(s["mw"], (0.95 - soc) * usable / (STEP_MIN / 60) / eff)
        elif 18 <= hour < 21 and soc > 0.12:
            power = min(s["mw"], (soc - 0.12) * usable / (STEP_MIN / 60) * eff)
        energy = power * (STEP_MIN / 60)
        if power < 0:
            soc += (-energy * eff) / usable
        elif power > 0:
            soc -= (energy / eff) / usable
        soc = min(max(soc, 0.05), 1.0)
        rows.append({
            "Time": t,
            "Power (MW)": round(power, 2),
            "SOC (%)": round(soc * 100, 2),
            "Price (PHP/kWh)": price_php(hour),
        })
    df = pd.DataFrame(rows)
    df.attrs["usable_mwh"] = round(usable, 2)
    df.attrs["rte_pct"] = round(rte * 100, 1)
    return df


def live_state(site: str, now: datetime) -> dict:
    day = now.date()
    df = day_profile(site, day)
    step = min(int((now.hour * 60 + now.minute) // STEP_MIN), len(df) - 1)
    row = df.iloc[step]
    power = float(row["Power (MW)"])
    mode = "Discharging" if power > 0.05 else "Charging" if power < -0.05 else "Standby"
    h = _health(site, day)
    rng = _rng(site, "bess-live", int(now.timestamp() // 60))
    temp = round(27 + abs(power) * 0.9 + rng.uniform(-0.8, 1.2), 1)
    cell_imbalance = round(rng.uniform(4, 42), 1)
    status = "Online"
    if temp > 45 or cell_imbalance > 35 or h["SOH (%)"] < 84:
        status = "Warning"
    if temp > 50:
        status = "Critical"
    return {
        "mode": mode,
        "power_mw": power,
        "soc_pct": float(row["SOC (%)"]),
        "capacity_mwh": spec(site)["mwh"],
        "available_mwh": round(spec(site)["mwh"] * h["SOH (%)"] / 100 * float(row["SOC (%)"]) / 100, 2),
        "usable_mwh": round(spec(site)["mwh"] * h["SOH (%)"] / 100, 2),
        "power_rating_mw": spec(site)["mw"],
        "temp_c": temp,
        "cell_imbalance_mv": cell_imbalance,
        "availability_pct": 100.0 if status != "Critical" else 96.0,
        "rte_pct": df.attrs["rte_pct"],
        "status": status,
        **h,
    }


def racks_table(site: str, now: datetime) -> pd.DataFrame:
    rng = _rng(site, "racks", int(now.timestamp() // 300))
    rows = []
    for i in range(1, racks(site) + 1):
        temp = round(rng.uniform(26, 38), 1)
        soc = round(rng.uniform(20, 95), 1)
        status = "Online"
        if temp > 36 or rng.random() < 0.03:
            status = "Warning"
        if rng.random() < 0.005:
            status = "Critical"
        rows.append({
            "Rack": f"RK-{i:02d}",
            "SOC (%)": soc,
            "Avg cell temp (°C)": temp,
            "Max cell temp (°C)": round(temp + rng.uniform(0.5, 3.0), 1),
            "String voltage (V)": round(CELL_COUNT_PER_RACK * rng.uniform(3.15, 3.42), 1),
            "Status": status,
        })
    return pd.DataFrame(rows)


def cell_sample(site: str, now: datetime, n: int = 64) -> pd.DataFrame:
    """Cell-level voltage and temperature sample across the battery."""
    rng = _rng(site, "cells", int(now.timestamp() // 300))
    rows = []
    for i in range(n):
        v = round(rng.gauss(3.30, 0.012), 4)
        t = round(rng.gauss(31, 1.8), 2)
        rows.append({"Cell": i + 1, "Voltage (V)": v, "Temp (°C)": t,
                     "Imbalance (mV)": round(abs(v - 3.30) * 1000, 1)})
    return pd.DataFrame(rows)


def imbalance_flags(cells: pd.DataFrame) -> dict:
    spread = (cells["Voltage (V)"].max() - cells["Voltage (V)"].min()) * 1000
    return {
        "spread_mv": round(spread, 1),
        "flagged_cells": int((cells["Imbalance (mV)"] > 25).sum()),
        "status": "Warning" if spread > 35 else "Online",
    }


def analytics(site: str, day: date) -> dict:
    """Daily cycles, peak shaving, arbitrage, load shifting and grid support."""
    df = day_profile(site, day)
    usable = df.attrs["usable_mwh"]
    dt = STEP_MIN / 60
    discharged = float(df.loc[df["Power (MW)"] > 0, "Power (MW)"].sum() * dt)
    charged = float(-df.loc[df["Power (MW)"] < 0, "Power (MW)"].sum() * dt)
    peak_mask = df["Time"].dt.hour.between(18, 20)
    peak_shaved_mw = float(df.loc[peak_mask, "Power (MW)"].clip(lower=0).max())
    # Revenue from peak discharge minus the cost of midday charging (kWh × PHP/kWh).
    arbitrage = discharged * 1000 * PRICE_PEAK - charged * 1000 * (PRICE_SHOULDER - 1)
    events = []
    r = _rng(site, "grid-support", day)
    for _ in range(r.randint(0, 2)):
        hour = r.randint(8, 20)
        events.append({
            "Time": f"{hour:02d}:{r.randint(0, 59):02d}",
            "Event": r.choice(["Frequency response (under-frequency)", "Voltage support (Q)", "Ramp support"]),
            "Duration (min)": r.randint(3, 25),
            "Energy (MWh)": round(r.uniform(0.02, 0.4), 3),
        })
    return {
        "usable_mwh": usable,
        "rte_pct": df.attrs["rte_pct"],
        "energy_charged_mwh": round(charged, 2),
        "energy_discharged_mwh": round(discharged, 2),
        "equivalent_cycles": round(discharged / usable, 3) if usable else 0.0,
        "peak_shaved_mw": round(peak_shaved_mw, 2),
        "arbitrage_php": round(arbitrage, 0),
        "load_shifted_mwh": round(min(charged, discharged), 2),
        "grid_support_events": pd.DataFrame(events),
    }


def degradation_projection(site: str, years: int = 15) -> pd.DataFrame:
    """Expected SOH over the design life, assuming one cycle a day and calendar ageing."""
    h = _health(site, now_pht().date())
    rows = []
    for y in range(0, years + 1):
        cycles = h["Cycle count"] + 365 * y
        calendar_loss = 0.8 * (h["Days in service"] + 365 * y) / 365 * 0.5
        cycle_loss = (cycles / CYCLE_LIFE) * 20
        soh = max(70.0, round(100 - calendar_loss - cycle_loss, 2))
        rows.append({"Year": y, "Expected SOH (%)": soh, "Projected cycles": cycles})
    return pd.DataFrame(rows)


def bess_alarms(site: str, now: datetime) -> list[dict]:
    st_ = live_state(site, now)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    out = []
    if st_["temp_c"] > 45:
        out.append({"Time": stamp, "Site": site, "Severity": "Warning" if st_["temp_c"] <= 50 else "Critical",
                    "Category": "BESS", "Message": f"Battery temperature {st_['temp_c']} °C", "Asset": "BESS container"})
    if st_["cell_imbalance_mv"] > 35:
        out.append({"Time": stamp, "Site": site, "Severity": "Warning", "Category": "BESS",
                    "Message": f"Cell imbalance {st_['cell_imbalance_mv']} mV", "Asset": "Battery strings"})
    if st_["soc_pct"] < 12:
        out.append({"Time": stamp, "Site": site, "Severity": "Warning", "Category": "BESS",
                    "Message": "SOC below minimum reserve", "Asset": "BESS controller"})
    return out

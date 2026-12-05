"""Simulated SCADA / EMS data layer for the Philippine solar portfolio.

Everything here is deterministic illustrative telemetry. Each function is the
single place to swap in a real source (MQTT / IEC 104 gateway, TimescaleDB,
weather API) later without touching the Streamlit pages.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta, timezone

import pandas as pd

import opcua_source

PHT = timezone(timedelta(hours=8))

# ----------------------------------------------------------------------------
# Portfolio definition (from the project scenario)
# ----------------------------------------------------------------------------
SITES: dict[str, dict] = {
    "Central Operations Center": {
        "short": "Central",
        "role": "Operations Center + Central Solar Plant",
        "location": "Tarlac, Central Luzon",
        "region": "Central Luzon",
        "grid": "Luzon",
        "lat": 15.48,
        "lon": 120.60,
        "capacity_mwp": 30.0,
        "tariff_php_kwh": 5.20,
        "capex_php_m_per_mwp": 55.0,
        "om_php_m_per_mwp": 1.00,
        "emission_factor_kg_kwh": 0.62,
        "color": [34, 197, 94],
    },
    "Remote Plant A": {
        "short": "Remote A",
        "role": "Utility Solar Farm",
        "location": "Nueva Ecija",
        "region": "Central Luzon",
        "grid": "Luzon",
        "lat": 15.58,
        "lon": 120.97,
        "capacity_mwp": 60.0,
        "tariff_php_kwh": 5.45,
        "capex_php_m_per_mwp": 52.0,
        "om_php_m_per_mwp": 0.95,
        "emission_factor_kg_kwh": 0.62,
        "color": [56, 189, 248],
    },
    "Remote Plant B": {
        "short": "Remote B",
        "role": "Utility Solar Farm",
        "location": "Negros Occidental",
        "region": "Western Visayas",
        "grid": "Visayas",
        "lat": 10.67,
        "lon": 122.95,
        "capacity_mwp": 40.0,
        "tariff_php_kwh": 5.00,
        "capex_php_m_per_mwp": 54.0,
        "om_php_m_per_mwp": 1.10,
        "emission_factor_kg_kwh": 0.70,
        "color": [245, 158, 11],
    },
}
SITE_NAMES = list(SITES)

STATUS_COLORS = {
    "Online": "#22c55e",
    "Warning": "#facc15",
    "Critical": "#ef4444",
    "Offline": "#64748b",
}

INVERTER_KW = 1000  # one 1 MWac string inverter block per 1,000 kWp
PR_DESIGN = 0.80
CO2_PER_TREE_KG_YR = 21.8
HOUSEHOLD_KWH_YR = 1800  # ~150 kWh/month average Philippine household (assumption)
GRID_CURTAILMENT_FACTOR = 0.012

TRANSMISSION_LINES = [
    # (name, from_lat, from_lon, to_lat, to_lon, voltage kV)
    ("Tarlac 115 kV tie", 15.48, 120.60, 15.58, 120.97, 115),
    ("Luzon–Visayas HVDC link (illustrative)", 15.58, 120.97, 10.67, 122.95, 230),
    ("Negros 69 kV feeder", 10.67, 122.95, 10.52, 122.92, 69),
]


def now_pht() -> datetime:
    return datetime.now(PHT)


def _rng(*parts) -> random.Random:
    return random.Random("|".join(str(p) for p in parts))


def sun_factor(hour: float) -> float:
    """0..1 daylight curve, sunrise 06:00, sunset 18:00 PHT."""
    return max(0.0, math.sin(math.pi * (hour - 6) / 12))


# ----------------------------------------------------------------------------
# Live snapshot (minute-bucketed, changes as the app refreshes)
# ----------------------------------------------------------------------------
def live_weather(site: str, now: datetime) -> dict:
    bucket = int(now.timestamp() // 60)
    r = _rng(site, "wx", bucket)
    hour = now.hour + now.minute / 60
    sun = sun_factor(hour)
    cloud = r.randint(8, 92)
    rain_mm_h = round(r.uniform(0.5, 9.0), 1) if cloud > 82 and r.random() < 0.45 else 0.0
    ghi = 1050 * sun ** 1.2 * (1 - 0.75 * cloud / 100)
    dhi = ghi * (0.25 + 0.4 * cloud / 100)
    dni = max(0.0, (ghi - dhi)) * 1.1
    poa = ghi * 1.12 if sun > 0 else 0.0
    ambient = 26 + 6 * sun - 2 * cloud / 100 + r.uniform(-0.5, 0.5)
    module = ambient + 0.035 * poa
    humidity = min(99, 62 + cloud * 0.28 + (8 if rain_mm_h else 0) + r.uniform(-3, 3))
    if rain_mm_h > 0:
        condition = "Rain showers"
    elif cloud >= 76:
        condition = "Overcast"
    elif cloud >= 48:
        condition = "Cloudy"
    elif cloud >= 25:
        condition = "Partly cloudy"
    else:
        condition = "Sunny"
    return {
        "condition": condition,
        "cloud_pct": cloud,
        "ambient_c": round(ambient, 1),
        "module_c": round(module, 1),
        "ghi": round(max(ghi, 0)),
        "poa": round(max(poa, 0)),
        "dni": round(dni),
        "dhi": round(max(dhi, 0)),
        "wind_ms": round(r.uniform(1.5, 8.5), 1),
        "wind_dir_deg": r.randint(0, 359),
        "humidity_pct": round(humidity),
        "rain_mm_h": rain_mm_h,
        "pressure_hpa": round(r.uniform(1006, 1014), 1),
    }


def inverter_fleet(site: str, day: date) -> pd.DataFrame:
    """Inverter list for a site. Health is stable for a given day."""
    spec = SITES[site]
    count = math.ceil(spec["capacity_mwp"] * 1000 / INVERTER_KW)
    r = _rng(site, "inv", day)
    rows = []
    for n in range(1, count + 1):
        roll = r.random()
        if roll < 0.02:
            status, fault = "Offline", r.choice(["F-104 Comms timeout", "F-220 DC overvoltage"])
        elif roll < 0.08:
            status, fault = "Derated", r.choice(["W-310 High temperature", "W-412 String fault", "None"])
        else:
            status, fault = "Online", "None"
        rating = INVERTER_KW
        rows.append(
            {
                "Inverter": f"INV-{n:03d}",
                "Block": f"B{(n - 1) // 10 + 1:02d}",
                "Status": status,
                "Fault code": fault,
                "Efficiency (%)": round(r.uniform(97.4, 98.6) if status != "Offline" else 0, 2),
                "Temperature (°C)": round(r.uniform(38, 58) if status != "Offline" else 30, 1),
                "Strings available": r.choice([16, 16, 16, 15, 14]) if status != "Offline" else 0,
                "Strings total": 16,
                "Runtime (h)": round(r.uniform(4200, 8700)),
                "Rating (kW)": rating,
                "Performance score": round(r.uniform(92, 99.5) if status == "Online" else r.uniform(60, 85), 1),
            }
        )
    return pd.DataFrame(rows)


def live_power(site: str, now: datetime, weather: dict, fleet: pd.DataFrame) -> dict:
    """Live plant output from the fleet and irradiance."""
    spec = SITES[site]
    online = fleet[fleet["Status"] == "Online"]["Rating (kW)"].sum()
    derated = fleet[fleet["Status"] == "Derated"]["Rating (kW)"].sum() * 0.65
    available_kw = online + derated
    temp_factor = 1 - 0.0035 * max(weather["module_c"] - 25, 0)
    ac_kw = available_kw * (weather["poa"] / 1000) * PR_DESIGN / 0.80 * temp_factor
    ac_kw = max(0.0, ac_kw)
    dc_kw = ac_kw / 0.985
    rng = _rng(site, "q", int(now.timestamp() // 60))
    reactive = ac_kw * rng.uniform(-0.08, 0.12) / 1000
    curtail = ac_kw * GRID_CURTAILMENT_FACTOR if weather["poa"] > 700 and rng.random() < 0.3 else 0.0
    avail_pct = (available_kw / (spec["capacity_mwp"] * 1000)) * 100
    pr_live = (ac_kw / (spec["capacity_mwp"] * 1000)) / (weather["poa"] / 1000) * 100 if weather["poa"] > 50 else None
    return {
        "ac_mw": round(ac_kw / 1000, 2),
        "dc_mw": round(dc_kw / 1000, 2),
        "reactive_mvar": round(reactive, 2),
        "grid_export_mw": round(max(ac_kw - curtail, 0) / 1000, 2),
        "curtailed_mw": round(curtail / 1000, 2),
        "availability_pct": round(avail_pct, 1),
        "pr_live_pct": round(pr_live, 1) if pr_live else None,
        "online_inverters": int((fleet["Status"] == "Online").sum()),
        "total_inverters": len(fleet),
    }


def site_status(fleet: pd.DataFrame, weather: dict, comm_ok: bool) -> str:
    offline_share = (fleet["Status"] == "Offline").mean()
    if not comm_ok:
        return "Offline"
    if offline_share > 0.05:
        return "Critical"
    if offline_share > 0 or (fleet["Status"] == "Derated").mean() > 0.06 or weather["rain_mm_h"] > 6:
        return "Warning"
    return "Online"


def comm_link_ok(site: str, day: date) -> bool:
    # Remote sites occasionally lose the telemetry link; the central site never does.
    if SITES[site]["role"].startswith("Operations"):
        return True
    return _rng(site, "comm", day).random() > 0.04


def portfolio_snapshot(now: datetime | None = None) -> pd.DataFrame:
    now = now or now_pht()
    # Optional OPC UA overrides (read-only). Fields missing from the server stay simulated.
    live, source = opcua_source.read_points({n: s["capacity_mwp"] for n, s in SITES.items()})
    rows = []
    for name, spec in SITES.items():
        wx = live_weather(name, now)
        fleet = inverter_fleet(name, now.date())
        point = live.get(name, {})
        comm = bool(point.get("comm_ok", comm_link_ok(name, now.date())))
        pw = live_power(name, now, wx, fleet)
        if "output_mw" in point:
            pw["ac_mw"] = round(float(point["output_mw"]), 2)
        if "availability_pct" in point:
            pw["availability_pct"] = round(float(point["availability_pct"]), 1)
        status = site_status(fleet, wx, comm)
        rows.append(
            {
                "Site": name,
                "Short": spec["short"],
                "Location": spec["location"],
                "Lat": spec["lat"],
                "Lon": spec["lon"],
                "Capacity (MWp)": spec["capacity_mwp"],
                "Status": status,
                "Output (MW)": pw["ac_mw"],
                "Availability (%)": pw["availability_pct"],
                "Weather": wx["condition"],
                "Temp (°C)": wx["ambient_c"],
                "Irradiance (W/m²)": wx["poa"],
                "Inverters online": f"{pw['online_inverters']}/{pw['total_inverters']}",
                "Color": spec["color"],
                "Radius": max(spec["capacity_mwp"] * 1200, 9000),
            }
        )
    df = pd.DataFrame(rows)
    df.attrs["source"] = source
    return df


def intraday_profile(site: str, day: date) -> pd.DataFrame:
    """5-minute AC output and POA for a full day (PHT)."""
    spec = SITES[site]
    r = _rng(site, "day", day, "profile")
    rows = []
    base_cloud = r.randint(10, 70)
    for step in range(24 * 12):
        hour = step / 12
        sun = sun_factor(hour)
        cloud = min(100, max(0, base_cloud + r.gauss(0, 10)))
        poa = 1050 * sun ** 1.2 * (1 - 0.75 * cloud / 100) * 1.12
        ac = spec["capacity_mwp"] * (poa / 1000) * PR_DESIGN / 0.80 * 0.97
        rows.append(
            {
                "Time": datetime.combine(day, datetime.min.time()) + timedelta(minutes=step * 5),
                "POA (W/m²)": round(poa),
                "AC output (MW)": round(max(ac, 0), 2),
                "Cloud (%)": round(cloud),
            }
        )
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------
# History, forecasts and financials
# ----------------------------------------------------------------------------
def _seasonal_psh(day: date) -> float:
    """Peak sun hours: higher in Mar–May, lower in the wet season (Jun–Oct)."""
    doy = day.timetuple().tm_yday
    return 4.9 + 0.9 * math.cos((doy - 110) * 2 * math.pi / 365) - 0.4 * (day.month in (7, 8, 9))


def _seasonal_pr(day: date) -> float:
    return 0.82 - (0.03 if day.month in (6, 7, 8, 9, 10) else 0.0)


def daily_history(days: int = 365, end: date | None = None) -> pd.DataFrame:
    end = end or now_pht().date()
    start = end - timedelta(days=days - 1)
    rows = []
    for name, spec in SITES.items():
        for i in range(days):
            day = start + timedelta(days=i)
            r = _rng(name, "hist", day)
            psh = max(2.5, _seasonal_psh(day) * r.uniform(0.75, 1.08))
            pr = min(0.90, max(0.66, _seasonal_pr(day) + r.gauss(0, 0.025)))
            plant_mwp = spec["capacity_mwp"]
            yield_mwh = plant_mwp * psh * pr
            forecast_mwh = plant_mwp * _seasonal_psh(day) * _seasonal_pr(day) * 0.99
            avail = min(100.0, max(90.0, r.gauss(98.6, 0.9)))
            curtail = yield_mwh * GRID_CURTAILMENT_FACTOR * r.random() * 2
            rows.append(
                {
                    "Date": pd.Timestamp(day),
                    "Site": name,
                    "Yield (MWh)": round(yield_mwh * avail / 100, 1),
                    "Target (MWh)": round(forecast_mwh, 1),
                    "PSH (kWh/m²)": round(psh, 2),
                    "PR (%)": round(pr * 100, 1),
                    "Availability (%)": round(avail, 2),
                    "Equipment availability (%)": round(min(100, avail + r.uniform(0.2, 1.0)), 2),
                    "Curtailed (MWh)": round(curtail, 2),
                    "Losses (MWh)": round(yield_mwh * (1 - pr / PR_DESIGN) * 0.5, 1),
                    "Downtime (h)": round((100 - avail) / 100 * 24, 2),
                    "Forced outage": avail < 96.5,
                    "Rain (mm)": round(max(0, r.gauss(4 if day.month in range(6, 11) else 0.8, 3)), 1),
                    "Avg temp (°C)": round(26.5 + 2.5 * (day.month in (3, 4, 5)) + r.gauss(0, 0.8), 1),
                    "Avg wind (m/s)": round(r.uniform(2, 6.5), 1),
                }
            )
    df = pd.DataFrame(rows)
    capacity = df["Site"].map(lambda s: SITES[s]["capacity_mwp"])
    # kWh per kWp: MWh * 1000 kWh/MWh / (MWp * 1000 kWp/MWp)
    df["Specific yield (kWh/kWp)"] = (df["Yield (MWh)"] / capacity).round(2)
    emission = df["Site"].map(lambda s: SITES[s]["emission_factor_kg_kwh"])
    df["CO₂ avoided (t)"] = (df["Yield (MWh)"] * 1000 * emission / 1000).round(1)  # kWh × kg/kWh → kg → t
    return df


def forecast_72h(site: str, now: datetime) -> pd.DataFrame:
    """Hourly 72-hour outlook (Open-Meteo-style layout; simulated)."""
    rows = []
    start = now.replace(minute=0, second=0, microsecond=0)
    for h in range(72):
        t = start + timedelta(hours=h)
        r = _rng(site, "fc", t.strftime("%Y%m%d%H"))
        s = sun_factor(t.hour + 0.5)
        cloud = r.randint(10, 95)
        rain_p = round(max(0, min(100, cloud - 40 + r.randint(-10, 15))))
        rows.append(
            {
                "Time": t,
                "GHI (W/m²)": round(1000 * s ** 1.2 * (1 - 0.7 * cloud / 100)),
                "Cloud (%)": cloud,
                "Rain probability (%)": rain_p,
                "Rain (mm)": round(r.uniform(0, 12) if rain_p > 70 and r.random() < 0.5 else 0, 1),
                "Temp (°C)": round(24 + 6 * s - cloud / 100 * 2 + r.uniform(-1, 1), 1),
                "Wind (m/s)": round(r.uniform(1.5, 9), 1),
            }
        )
    return pd.DataFrame(rows)


def alarms_snapshot(now: datetime) -> pd.DataFrame:
    """Active alarm list built from the live fleet and weather."""
    rows = []
    stamp = now.strftime("%Y-%m-%d %H:%M")
    for name in SITE_NAMES:
        wx = live_weather(name, now)
        fleet = inverter_fleet(name, now.date())
        if not comm_link_ok(name, now.date()):
            rows.append({"Time": stamp, "Site": name, "Severity": "Critical", "Category": "Communication", "Message": "Telemetry link lost — gateway not responding", "Asset": "Site gateway"})
        for _, inv in fleet[fleet["Status"] != "Online"].iterrows():
            sev = "Critical" if inv["Status"] == "Offline" else "Warning"
            rows.append({"Time": stamp, "Site": name, "Severity": sev, "Category": "Inverter", "Message": f"{inv['Status']} — {inv['Fault code']}", "Asset": inv["Inverter"]})
        if wx["rain_mm_h"] > 6:
            rows.append({"Time": stamp, "Site": name, "Severity": "Warning", "Category": "Weather", "Message": f"Heavy rain {wx['rain_mm_h']} mm/h — output may drop", "Asset": "Weather station"})
    return pd.DataFrame(rows, columns=["Time", "Site", "Severity", "Category", "Message", "Asset"])


def event_history(days: int = 30, end: date | None = None) -> pd.DataFrame:
    end = end or now_pht().date()
    rows = []
    kinds = [
        ("Inverter", "Inverter trip — DC overvoltage", "Critical"),
        ("Inverter", "Derate — high module temperature", "Warning"),
        ("Communication", "Gateway reconnected", "Normal"),
        ("Combiner box", "String current imbalance", "Warning"),
        ("Grid", "Curtailment — grid dispatch limit", "Warning"),
        ("Weather", "Typhoon signal #1 precaution", "Warning"),
        ("Transformer", "Oil temperature high alarm", "Warning"),
    ]
    for name in SITE_NAMES:
        for i in range(days):
            day = end - timedelta(days=i)
            r = _rng(name, "events", day)
            for _ in range(r.randint(0, 2)):
                cat, msg, sev = r.choice(kinds)
                rows.append({"Date": pd.Timestamp(day), "Time": f"{r.randint(0, 23):02d}:{r.randint(0, 59):02d}", "Site": name, "Category": cat, "Severity": sev, "Event": msg, "Duration (min)": r.randint(3, 240)})
    return pd.DataFrame(rows).sort_values(["Date", "Time"], ascending=False).reset_index(drop=True)


ASSET_CLASSES = ["Combiner boxes", "Weather stations", "Transformers", "Circuit breakers", "Switchgear", "Revenue meters", "Communication equipment", "UPS systems"]


def asset_health() -> pd.DataFrame:
    rows = []
    for name in SITE_NAMES:
        for cls in ASSET_CLASSES:
            r = _rng(name, "asset", cls)
            count = r.randint(4, 40)
            health = round(r.uniform(72, 99.5), 1)
            if health >= 90:
                state = "Healthy"
            elif health >= 80:
                state = "Monitor"
            else:
                state = "Needs service"
            rows.append({"Site": name, "Asset class": cls, "Units": count, "Health score": health, "State": state, "Open work orders": r.randint(0, 3)})
    return pd.DataFrame(rows)


def maintenance_schedule(today: date | None = None) -> pd.DataFrame:
    today = today or now_pht().date()
    tasks = [
        ("Inverter firmware update", "Preventive", 14),
        ("IR thermography — combiner boxes", "Predictive", 21),
        ("Transformer oil sampling", "Predictive", 30),
        ("Module cleaning (soiling)", "Preventive", 10),
        ("UPS battery load test", "Preventive", 45),
        ("Revenue meter calibration", "Compliance", 60),
        ("Vegetation control", "Preventive", 7),
    ]
    rows = []
    for name in SITE_NAMES:
        for task, kind, offset in tasks:
            r = _rng(name, "maint", task)
            due = today + timedelta(days=offset + r.randint(-9, 9))
            if due < today - timedelta(days=0):
                status = "Overdue"
            elif due <= today + timedelta(days=3):
                status = "In progress" if r.random() < 0.5 else "Scheduled"
            else:
                status = "Scheduled"
            rows.append({"Site": name, "Task": task, "Type": kind, "Due": pd.Timestamp(due), "Status": status, "Crew": r.choice(["Crew A", "Crew B", "OEM contractor"])})
    return pd.DataFrame(rows).sort_values("Due").reset_index(drop=True)


def financials(site_names: list[str], hist: pd.DataFrame) -> dict:
    """Annualised economics from the trailing history."""
    capex = sum(SITES[s]["capex_php_m_per_mwp"] * SITES[s]["capacity_mwp"] for s in site_names) * 1e6
    om = sum(SITES[s]["om_php_m_per_mwp"] * SITES[s]["capacity_mwp"] for s in site_names) * 1e6
    h = hist[hist["Site"].isin(site_names)]
    revenue = 0.0
    for s in site_names:
        yearly_mwh = h[h["Site"] == s]["Yield (MWh)"].mean() * 365 if not h[h["Site"] == s].empty else 0
        revenue += yearly_mwh * 1000 * SITES[s]["tariff_php_kwh"]
    net = revenue - om
    return {
        "revenue": revenue,
        "om": om,
        "capex": capex,
        "net": net,
        "roic": net / capex * 100 if capex else 0,
        "payback_years": capex / net if net > 0 else float("inf"),
    }


def predictive_indicators(site: str, day: date) -> pd.DataFrame:
    fleet = inverter_fleet(site, day)
    r = _rng(site, "pdm", day)
    rows = []
    for _, inv in fleet.head(20).iterrows():
        temp_trend = r.gauss(0.05, 0.25)
        fan_wear = r.uniform(10, 95)
        risk = "High" if fan_wear > 85 or temp_trend > 0.4 else "Medium" if fan_wear > 65 else "Low"
        rows.append({"Inverter": inv["Inverter"], "Temp trend (°C/week)": round(temp_trend, 2), "Fan wear (%)": round(fan_wear), "Capacitor health (%)": round(r.uniform(70, 99)), "Failure risk": risk})
    return pd.DataFrame(rows)

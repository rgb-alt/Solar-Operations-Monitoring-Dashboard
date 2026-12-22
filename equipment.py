"""Plant equipment and network model (simulated).

Covers the PV array, inverters, step-up transformers, breakers, switchgear,
combiner boxes, weather stations, revenue meter, UPS and the telemetry network.
Status vocabulary matches the rest of the app: Online / Warning / Critical / Offline.
Everything is deterministic per plant and day, so refreshes are stable.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime

import pandas as pd
import plotly.graph_objects as go

import solar_data as sd
from solar_data import SITES, STATUS_COLORS
from solar_ui import layout

MODULE_WP = 550          # rated module power, Wp
MODULES_PER_STRING = 24
TX_MAX_MW_EACH = 30.0    # one step-up transformer per ~30 MWp


def _grid_kv(site: str) -> int:
    """Point-of-connection voltage: 115 kV on the Luzon grid, 69 kV on Visayas."""
    return 115 if SITES[site]["grid"] == "Luzon" else 69


def _rng(*parts) -> random.Random:
    return random.Random("|".join(str(p) for p in parts))


def _pick_status(r: random.Random, critical: float, warning: float, offline: float = 0.0) -> str:
    x = r.random()
    if x < offline:
        return "Offline"
    if x < offline + critical:
        return "Critical"
    if x < offline + critical + warning:
        return "Warning"
    return "Online"


def _hex_to_rgba(color: str, alpha: float) -> str:
    """'#rrggbb' → 'rgba(r,g,b,a)'. Plotly rejects 8-digit hex with alpha appended."""
    h = color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def _worst(statuses) -> str:
    order = {"Critical": 0, "Offline": 1, "Warning": 2, "Online": 3}
    statuses = list(statuses)
    if not statuses:
        return "Online"
    return min(statuses, key=lambda s: order.get(s, 9))


def _transformer_count(site: str) -> int:
    return max(1, math.ceil(SITES[site]["capacity_mwp"] / TX_MAX_MW_EACH))


def _feeder_count(site: str, day: date) -> int:
    inverters = len(sd.inverter_fleet(site, day))
    return max(2, math.ceil(inverters / 10))


def _combiner_blocks(site: str, day: date) -> int:
    """Inverter blocks (10 inverters each); one combiner set per block."""
    return max(1, math.ceil(len(sd.inverter_fleet(site, day)) / 10))


def _inverter_status(fleet: pd.DataFrame) -> str:
    """Fleet-level inverter status, shared by the health summary and the SLD."""
    counts = fleet["Status"].value_counts()
    if counts.get("Offline", 0) > 0.05 * len(fleet):
        return "Critical"
    if counts.get("Offline", 0) > 0 or counts.get("Derated", 0) > 0:
        return "Warning"
    return "Online"


# ----------------------------------------------------------------------------
# Solar array
# ----------------------------------------------------------------------------
def array_summary(site: str, day: date) -> dict:
    cap = SITES[site]["capacity_mwp"]
    modules = round(cap * 1e6 / MODULE_WP)
    strings = round(modules / MODULES_PER_STRING)
    r = _rng(site, "array", day)
    soiling = round(r.uniform(0.8, 4.8), 1)
    hotspots = int(modules * r.uniform(0.0001, 0.0006))
    string_faults = int(strings * r.uniform(0.001, 0.012))
    mismatch = round(r.uniform(0.3, 1.4), 2)
    status = "Warning" if soiling > 3.5 or string_faults > strings * 0.008 else "Online"
    return {
        "modules": modules,
        "strings": strings,
        "module_wp": MODULE_WP,
        "modules_per_string": MODULES_PER_STRING,
        "soiling_loss_pct": soiling,
        "hotspot_modules": hotspots,
        "string_faults": string_faults,
        "mismatch_loss_pct": mismatch,
        "status": status,
    }


def string_table(site: str, day: date) -> pd.DataFrame:
    """Per inverter block string availability."""
    fleet = sd.inverter_fleet(site, day)
    rows = []
    for _, inv in fleet.iterrows():
        status = {"Online": "Online", "Derated": "Warning", "Offline": "Offline"}[inv["Status"]]
        rows.append({
            "Block": inv["Block"],
            "Inverter": inv["Inverter"],
            "Strings available": inv["Strings available"],
            "Strings total": inv["Strings total"],
            "Availability (%)": round(inv["Strings available"] / inv["Strings total"] * 100, 1)
            if inv["Strings total"] else 0.0,
            "Status": status,
        })
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------
# Transformers, breakers, switchgear
# ----------------------------------------------------------------------------
def transformers(site: str, day: date, ac_mw: float) -> pd.DataFrame:
    n = _transformer_count(site)
    cap = SITES[site]["capacity_mwp"]
    rating = round(max(5.0, cap / n * 1.1), 1)
    rows = []
    for i in range(1, n + 1):
        r = _rng(site, "tx", i, day)
        load_pct = min(100.0, ac_mw / n / rating * 100)
        oil = round(34 + load_pct * 0.32 + r.uniform(-2, 3), 1)
        winding = round(oil + 8 + load_pct * 0.1, 1)
        dga = r.random() < 0.04
        if r.random() < 0.01 or oil > 80:
            status = "Critical"
        elif dga or oil > 70:
            status = "Warning"
        else:
            status = "Online"
        rows.append({
            "Unit": f"TX-{i:02d}",
            "Type": f"Step-up 34.5/{_grid_kv(site)} kV",
            "Rating (MVA)": rating,
            "Load (%)": round(load_pct, 1),
            "Oil temp (°C)": oil,
            "Winding temp (°C)": winding,
            "Tap position": r.randint(7, 11),
            "DGA flag": "Yes" if dga else "No",
            "Status": status,
        })
    return pd.DataFrame(rows)


def breakers(site: str, day: date) -> pd.DataFrame:
    grid_kv = 115 if SITES[site]["grid"] == "Luzon" else 69
    rows = [{"Breaker": "CB-GRID-01", "Role": "Grid incomer", "Voltage": f"{grid_kv} kV",
             "Position": "Closed", "Status": "Online", "Operations (yr)": _rng(site, "cbg", day).randint(4, 20),
             "Last operated": "—"}]
    units = [("Transformer", f"CB-TX-{i:02d}", "34.5 kV") for i in range(1, _transformer_count(site) + 1)]
    units += [("Feeder", f"CB-FDR-{j:02d}", "34.5 kV") for j in range(1, _feeder_count(site, day) + 1)]
    units += [("Auxiliary", "CB-AUX-01", "0.4 kV")]
    for role, name, volt in units:
        r = _rng(site, "cb", name, day)
        x = r.random()
        if x < 0.02:
            position, status = "Tripped", "Critical"
        elif x < 0.05:
            position, status = "Open", "Offline"
        elif x < 0.07:
            position, status = "Racked out", "Warning"
        else:
            position, status = "Closed", "Online"
        rows.append({
            "Breaker": name, "Role": role, "Voltage": volt, "Position": position, "Status": status,
            "Operations (yr)": r.randint(20, 400),
            "Last operated": f"{r.randint(1, 90)} days ago",
        })
    return pd.DataFrame(rows)


def switchgear(site: str, day: date) -> pd.DataFrame:
    bb = breakers(site, day)
    rows = []
    for bus in ("MV bus A", "MV bus B"):
        r = _rng(site, "bus", bus, day)
        volts = round(r.uniform(33.6, 35.4), 2) if "34.5" in " ".join(bb["Voltage"]) else 0
        status = _pick_status(r, critical=0.01, warning=0.04)
        rows.append({
            "Bus": bus, "Nominal (kV)": 34.5, "Measured (kV)": volts,
            "Breakers on bus": int((bb["Voltage"] == "34.5 kV").sum()) // 2,
            "Tie breaker": "Closed" if status == "Online" else "Open", "Status": status,
        })
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------
# Other equipment
# ----------------------------------------------------------------------------
def other_equipment(site: str, day: date) -> pd.DataFrame:
    classes = [
        ("Combiner box", _combiner_blocks(site, day) * 6, 0.02, 0.05),
        ("Weather station", 2, 0.0, 0.03),
        ("Revenue meter", 2, 0.0, 0.02),
        ("Protection relay", _transformer_count(site) * 2 + _feeder_count(site, day), 0.01, 0.03),
        ("Communication switch", 4, 0.0, 0.06),
        ("UPS system", 2, 0.01, 0.04),
    ]
    rows = []
    for name, count, crit, warn in classes:
        r = _rng(site, "other", name, day)
        statuses = [_pick_status(r, crit, warn) for _ in range(count)]
        rows.append({
            "Equipment class": name,
            "Units": count,
            "Online": statuses.count("Online"),
            "Warning": statuses.count("Warning"),
            "Critical": statuses.count("Critical"),
            "Offline": statuses.count("Offline"),
            "Status": _worst(statuses),
        })
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------
# Network and grid connection
# ----------------------------------------------------------------------------
def network(site: str, now: datetime) -> pd.DataFrame:
    day = now.date()
    ok = sd.comm_link_ok(site, day)
    r = _rng(site, "net", now.strftime("%Y%m%d%H%M")[:-1])
    ups_battery = round(r.uniform(88, 100), 1)
    rows = [
        {"Device": "Site gateway (RTU)", "Type": "IEC 60870-5-104", "Status": "Online" if ok else "Offline",
         "Latency (ms)": round(r.uniform(12, 35), 1) if ok else None,
         "Packet loss (%)": round(r.uniform(0, 0.3), 2) if ok else 100.0,
         "Last seen (s)": round(r.uniform(0.5, 4)) if ok else None},
        {"Device": "Fiber / OPGW backbone", "Type": "Primary WAN", "Status": "Online" if ok else "Offline",
         "Latency (ms)": round(r.uniform(3, 9), 1) if ok else None,
         "Packet loss (%)": 0.0 if ok else 100.0, "Last seen (s)": round(r.uniform(0.5, 3)) if ok else None},
        {"Device": "LTE backup link", "Type": "Cellular failover",
         "Status": "Online", "Latency (ms)": round(r.uniform(40, 90), 1),
         "Packet loss (%)": round(r.uniform(0, 1.2), 2),
         "Last seen (s)": round(r.uniform(0.5, 5))},
        {"Device": "PPC controller", "Type": "EMS / MQTT", "Status": "Online" if ok else "Warning",
         "Latency (ms)": round(r.uniform(8, 20), 1) if ok else None,
         "Packet loss (%)": round(r.uniform(0, 0.2), 2) if ok else None,
         "Last seen (s)": round(r.uniform(0.4, 4)) if ok else None},
        {"Device": "SCADA historian", "Type": "TimescaleDB ingest", "Status": "Online" if ok else "Warning",
         "Latency (ms)": round(r.uniform(5, 15), 1) if ok else None,
         "Packet loss (%)": 0.0 if ok else None, "Last seen (s)": round(r.uniform(0.5, 6)) if ok else None},
        {"Device": "Ethernet switch (MV)", "Type": "Managed L2", "Status": _pick_status(r, 0.0, 0.06),
         "Latency (ms)": round(r.uniform(0.1, 0.6), 2), "Packet loss (%)": 0.0, "Last seen (s)": 1},
        {"Device": "Revenue meter (grid)", "Type": "Class 0.2S", "Status": "Online",
         "Latency (ms)": round(r.uniform(20, 40), 1), "Packet loss (%)": 0.0, "Last seen (s)": round(r.uniform(0.5, 3))},
        {"Device": "UPS (comms cabinet)", "Type": f"Battery {ups_battery}%",
         "Status": "Online" if ups_battery >= 90 else "Warning",
         "Latency (ms)": None, "Packet loss (%)": None, "Last seen (s)": 1},
    ]
    return pd.DataFrame(rows)


def grid_connection(site: str, now: datetime, export_mw: float) -> dict:
    grid_kv = 115 if SITES[site]["grid"] == "Luzon" else 69
    r = _rng(site, "grid", now.strftime("%Y%m%d%H%M")[:-1])
    voltage = round(grid_kv * r.uniform(0.985, 1.015), 2)
    return {
        "Point of connection": f"{grid_kv} kV {SITES[site]['grid']} grid",
        "Voltage (kV)": voltage,
        "Frequency (Hz)": round(r.uniform(59.92, 60.06), 3),
        "Power factor": round(r.uniform(0.975, 0.995), 3),
        "Export (MW)": round(export_mw, 2),
        "Status": "Online" if sd.comm_link_ok(site, now.date()) else "Warning",
    }


# ----------------------------------------------------------------------------
# Summaries and single-line diagram
# ----------------------------------------------------------------------------
def health_summary(site: str, now: datetime, inverter_status: str, ac_mw: float) -> dict:
    day = now.date()
    arr = array_summary(site, day)
    inv_fleet = sd.inverter_fleet(site, day)
    inv_status = _inverter_status(inv_fleet)
    tx = transformers(site, day, ac_mw)
    cb = breakers(site, day)
    other = other_equipment(site, day)
    net = network(site, now)
    rows = {
        "Solar array": arr["status"],
        "Inverters": inv_status,
        "Transformers": _worst(tx["Status"]),
        "Breakers": _worst(cb["Status"]),
        "Switchgear": _worst(switchgear(site, day)["Status"]),
        "Other equipment": _worst(other["Status"]),
        "Network": _worst(net["Status"]),
    }
    rows["Overall"] = _worst(rows.values())
    return rows


def sld_figure(site: str, now: datetime, ac_mw: float) -> go.Figure:
    """Single-line diagram: PV array → inverters → step-up TX → MV bus → grid."""
    day = now.date()
    grid_kv = _grid_kv(site)
    arr = array_summary(site, day)
    inv = sd.inverter_fleet(site, day)
    inv_online = int((inv["Status"] == "Online").sum())
    inv_status = _inverter_status(inv)
    tx = transformers(site, day, ac_mw)
    cb = breakers(site, day)
    other = other_equipment(site, day)
    comb_status = other.loc[other["Equipment class"] == "Combiner box", "Status"].iloc[0]
    sw_bus_status = _worst(switchgear(site, day)["Status"])
    grid_cb = cb[cb["Breaker"] == "CB-GRID-01"].iloc[0]

    fig = go.Figure()
    shapes, notes = [], []

    def box(x0, y0, x1, y1, status, title, body=""):
        color = STATUS_COLORS.get(status, "#64748b")
        shapes.append(dict(type="rect", x0=x0, y0=y0, x1=x1, y1=y1, line=dict(color=color, width=2),
                           fillcolor=_hex_to_rgba(color, 0.12)))
        if title or body:
            notes.append(dict(x=(x0 + x1) / 2, y=(y0 + y1) / 2,
                              text=f"<b>{title}</b><br>{body}" if body else f"<b>{title}</b>",
                              showarrow=False, font=dict(size=11)))

    def line(x0, y0, x1, y1, color="#94a3b8"):
        shapes.append(dict(type="line", x0=x0, y0=y0, x1=x1, y1=y1, line=dict(color=color, width=2)))

    def square(x0, y0, x1, y1, status):
        color = STATUS_COLORS.get(status, "#64748b")
        shapes.append(dict(type="rect", x0=x0, y0=y0, x1=x1, y1=y1, line=dict(color=color, width=1.5),
                           fillcolor=color))

    # Column 1: PV array
    box(0.2, 1.4, 2.0, 2.6, arr["status"], "PV array",
        f"{arr['modules']:,} modules<br>{arr['strings']:,} strings<br>{SITES[site]['capacity_mwp']:.0f} MWp")
    line(2.0, 2.0, 2.6, 2.0)
    # Column 2: combiner boxes (same block count as the equipment table)
    box(2.6, 1.4, 4.2, 2.6, comb_status, "Combiner boxes", f"{_combiner_blocks(site, day)} blocks")
    line(4.2, 2.0, 4.8, 2.0)
    # Column 3: inverters
    box(4.8, 1.4, 6.6, 2.6, inv_status, "Inverters", f"{inv_online}/{len(inv)} online<br>{ac_mw:.2f} MW AC")
    # Column 4: step-up transformers, stacked and evenly spaced so boxes never overlap
    n_tx = len(tx)
    pitch = min(1.0, 2.4 / max(n_tx - 1, 1))
    box_h = pitch * 0.75
    tx_centers = [3.0 - i * pitch for i in range(n_tx)]
    line(6.6, 2.0, 6.8, 2.0)
    if tx_centers:
        line(6.8, min(2.0, min(tx_centers)), 6.8, max(2.0, max(tx_centers)))
    for i, row in tx.iterrows():
        yc = tx_centers[i]
        box(7.0, yc - box_h / 2, 8.4, yc + box_h / 2, str(row["Status"]), str(row["Unit"]),
            f"{float(row['Load (%)']):.0f}% load")
        line(6.8, yc, 7.0, yc)
        line(8.4, yc, 8.9, yc)
    # Column 5: MV bus. Each transformer and feeder breaker sits on the bus.
    box(8.9, 0.6, 9.3, 3.4, sw_bus_status, "", "")
    notes.append(dict(x=9.1, y=0.42, text="<b>MV bus</b>", showarrow=False, font=dict(size=10)))
    feeders = cb[cb["Role"].isin(["Feeder", "Transformer"])].reset_index(drop=True)
    for i, row in feeders.iterrows():
        y = 0.9 + i * (2.4 / max(len(feeders) - 1, 1))
        color = STATUS_COLORS.get(row["Status"], "#64748b")
        line(9.3, y, 9.5, y, color=color)
        square(9.5, y - 0.09, 9.7, y + 0.09, row["Status"])
        notes.append(dict(x=9.8, y=y, text=f"{row['Breaker']}<br>{row['Position']}", showarrow=False,
                          xanchor="left", font=dict(size=9, color=color)))
    # Grid incomer: bus top -> up and across -> down into the grid box
    gcolor = STATUS_COLORS.get(grid_cb["Status"], "#64748b")
    grid_x = 12.4
    line(9.1, 3.4, 9.1, 3.8)
    line(9.1, 3.8, grid_x, 3.8)
    line(grid_x, 3.8, grid_x, 2.6)
    square(grid_x - 0.1, 3.15, grid_x + 0.1, 3.35, grid_cb["Status"])
    notes.append(dict(x=grid_x + 0.15, y=3.25, text=grid_cb["Breaker"], showarrow=False,
                      xanchor="left", font=dict(size=9, color=gcolor)))
    box(11.4, 1.4, 13.4, 2.6, grid_cb["Status"], f"Grid {grid_kv} kV",
        f"{grid_cb['Position']}<br>{SITES[site]['grid']} grid")

    fig.update_layout(shapes=shapes, annotations=notes)
    fig.update_xaxes(visible=False, range=[-0.1, 13.6])
    fig.update_yaxes(visible=False, range=[0.2, 4.0])
    return layout(fig, 430)

"""Single-line diagram (SLD) for the Overview page.

One renderer draws a plant from a plain model dict, using conventional single-line
symbols: PV array, inverter groups, circuit breakers (closed = filled, open = hollow
with a blade), step-up transformer (two interlocked circles), busbars, the PPC and BESS
control blocks, and the grid connection.

Two adapters build that model:
  - telemetry_model(): the plant's operating data from the existing equipment and
    solar_data modules (the default, unchanged data source).
  - simulation_model(): the shared Simulation Center state. Breaker positions, unit
    statuses and measurements come from the simulation, so tripping an inverter in the
    Simulation Center opens its group breaker and changes the diagram.

Status colours follow solar_data.STATUS_COLORS: Online green, Warning yellow,
Critical red, Offline grey.
"""

from __future__ import annotations

from datetime import datetime

import plotly.graph_objects as go

from solar_data import STATUS_COLORS
from solar_ui import layout

GREY = "#64748b"
LINE = "#94a3b8"
GROUP_SIZE = 5          # inverters per drawn group (20 units -> 4 groups)
N_GROUPS = 4
SYMBOL_PITCH = 1.05     # vertical spacing between inverter groups
CANVAS_W, CANVAS_H = 9.7, 5.25


def _col(status: str) -> str:
    return STATUS_COLORS.get(status, GREY)


def _rgba(color: str, alpha: float) -> str:
    rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({rgb[0]},{rgb[1]},{rgb[2]},{alpha})"


class _Canvas:
    def __init__(self) -> None:
        self.shapes: list[dict] = []
        self.notes: list[dict] = []

    def line(self, x0: float, y0: float, x1: float, y1: float, color: str = LINE,
             width: float = 2.0, dash: str | None = None) -> None:
        if color != LINE and not dash:
            self.shapes.append(dict(type="line", x0=x0, y0=y0, x1=x1, y1=y1,
                                    line=dict(color=_rgba(color, 0.18), width=width + 5)))
        style = dict(color=color, width=width)
        if dash:
            style["dash"] = dash
        self.shapes.append(dict(type="line", x0=x0, y0=y0, x1=x1, y1=y1, line=style))

    def text(self, x: float, y: float, s: str, size: int = 11, color: str | None = None,
             anchor: str = "center") -> None:
        self.notes.append(dict(x=x, y=y, text=s, showarrow=False, xanchor=anchor,
                               font=dict(size=size, color=color or LINE)))

    def flow_arrow(self, x0: float, x1: float, y: float, color: str) -> None:
        self.notes.append(dict(
            x=x1, y=y, ax=x0, ay=y, xref="x", yref="y", axref="x", ayref="y",
            text="", showarrow=True, arrowhead=3, arrowsize=0.8, arrowwidth=1.5,
            arrowcolor=_rgba(color, 0.9),
        ))

    def box(self, x0: float, y0: float, x1: float, y1: float, status: str, title: str, body: str = "") -> None:
        color = _col(status)
        self.shapes.append(dict(type="rect", x0=x0, y0=y0, x1=x1, y1=y1,
                                line=dict(color=color, width=2), fillcolor=_rgba(color, 0.08)))
        self.text((x0 + x1) / 2, (y0 + y1) / 2 + (0.1 if body else 0),
                  f"<b>{title}</b>" + (f"<br><span style='font-size:10px'>{body}</span>" if body else ""),
                  size=11, color=color)

    def breaker(self, x: float, y: float, closed: bool, status: str, label: str,
                short: bool = False) -> None:
        """Breaker symbol centred on a line. Open breakers show a blade across the gap.

        short=True labels the symbol with a single token (used for the crowded group breakers).
        """
        color = _col(status) if closed else GREY
        self.shapes.append(dict(type="rect", x0=x - 0.07, y0=y - 0.07, x1=x + 0.07, y1=y + 0.07,
                                line=dict(color=color, width=1.5),
                                fillcolor=color if closed else "rgba(0,0,0,0)"))
        if not closed:
            self.line(x - 0.07, y - 0.07, x + 0.07, y + 0.07, color=color, width=1.5)
        state = "CLOSED" if closed else "OPEN"
        if short:
            self.text(x - 0.12, y, label, size=9, color=color, anchor="right")
        else:
            self.text(x, y - 0.24, f"{label}<br>{state}", size=9, color=color)

    def transformer(self, x: float, y: float, status: str, label: str) -> None:
        color = _col(status)
        r = 0.2
        for cx in (x - 0.13, x + 0.13):
            self.shapes.append(dict(type="circle", x0=cx - r, y0=y - r, x1=cx + r, y1=y + r,
                                    line=dict(color=color, width=2), fillcolor=_rgba(color, 0.08)))
        self.text(x, y - 0.42, label, size=10, color=color)

    def grid_symbol(self, x: float, y: float, status: str) -> None:
        color = _col(status)
        r = 0.32
        self.shapes.append(dict(type="circle", x0=x - r, y0=y - r, x1=x + r, y1=y + r,
                                line=dict(color=color, width=2), fillcolor=_rgba(color, 0.08)))
        self.text(x, y, "~", size=16, color=color)

    def pv_symbol(self, x0: float, y0: float, x1: float, y1: float, status: str, title: str, body: str) -> None:
        color = _col(status)
        self.shapes.append(dict(type="rect", x0=x0, y0=y0, x1=x1, y1=y1,
                                line=dict(color=color, width=2), fillcolor=_rgba(color, 0.06)))
        # Panel hatching: three diagonal lines suggest a module array.
        for k in (1, 2, 3):
            t = k / 4
            self.line(x0 + t * (x1 - x0), y0 + 0.08, x0 + t * (x1 - x0) + 0.25, y1 - 0.08,
                      color=color, width=1)
        self.text((x0 + x1) / 2, y1 + 0.18, f"<b>{title}</b>", size=11, color=color)
        self.text((x0 + x1) / 2, y0 - 0.18, body, size=10, color=LINE)

    def figure(self, height: int) -> go.Figure:
        fig = go.Figure()
        fig.update_layout(shapes=self.shapes, annotations=self.notes)
        # Keep equipment symbols proportional while fitting the schematic to its chart.
        fig.update_xaxes(visible=False, range=[-0.1, CANVAS_W], fixedrange=True)
        fig.update_yaxes(visible=False, range=[-0.35, CANVAS_H], fixedrange=True,
                         scaleanchor="x", scaleratio=1, constrain="domain")
        fig.update_layout(margin=dict(l=4, r=4, t=4, b=4))
        return layout(fig, height)


def draw_sld(model: dict, height: int = 400) -> go.Figure:
    """Draw a plant from the model dict. See the adapters for the expected keys."""
    c = _Canvas()
    pv = model["pv"]
    groups = model["groups"]
    grid = model["grid"]
    tx = model["tx"]

    # PV array and DC bus
    c.pv_symbol(0.2, 2.25, 1.9, 3.15, pv["status"], "PV array", pv["label"])
    c.line(1.9, 2.7, 2.1, 2.7, color=_col(pv["status"]))
    c.line(2.1, 1.1, 2.1, 4.45, color=_col(pv["status"]), width=3)

    # Inverter groups (status = worst unit in group) and the AC collection bus
    main_y = 2.7
    bus_status = _worst([grp["status"] for grp in groups])
    c.line(4.4, 1.1, 4.4, 4.45, color=_col(bus_status), width=3)
    for g, grp in enumerate(groups):
        yc = 4.35 - g * SYMBOL_PITCH
        c.line(2.1, yc, 2.5, yc, color=_col(grp["status"]))
        c.box(2.5, yc - 0.4, 4.0, yc + 0.4, grp["status"], grp["title"], grp["body"])
        c.line(4.0, yc, 4.4, yc, color=_col(grp["status"]))
        if grp.get("breaker") is not None:
            # Group breaker sits on the DC-side link into the group.
            c.breaker(2.3, yc, grp["breaker"]["closed"], grp["status"], grp["breaker"]["label"], short=True)

    # Main path: AC bus -> LV breaker -> step-up transformer -> MV bus
    lv = model["lv_breaker"]
    c.line(4.4, main_y, lv["x"] - 0.07, main_y, color=_col(bus_status))
    c.breaker(lv["x"], main_y, lv["closed"], lv["status"], lv["label"])
    c.line(lv["x"] + 0.07, main_y, 5.28, main_y, color=_col(lv["status"]))
    c.transformer(5.6, main_y, tx["status"], tx["label"])
    c.line(6.07, main_y, 7.0, main_y, color=_col(tx["status"]))
    c.line(7.0, 1.1, 7.0, 4.45, color=_col(tx["status"]), width=4)     # MV busbar
    c.text(7.0, 4.62, "MV bus", size=9)

    # Grid breaker and grid connection
    gb = grid["breaker"]
    c.line(7.0, main_y, gb["x"] - 0.07, main_y, color=_col(grid["status"]))
    c.breaker(gb["x"], main_y, gb["closed"], grid["status"], gb["label"])
    c.line(gb["x"] + 0.07, main_y, 8.58, main_y, color=_col(grid["status"]))
    c.grid_symbol(8.9, main_y, grid["status"])
    if gb["closed"] and grid["status"] == "Online":
        grid_color = _col(grid["status"])
        c.flow_arrow(4.88, 5.18, main_y, grid_color)
        c.flow_arrow(6.3, 6.78, main_y, grid_color)
        c.flow_arrow(7.12, 7.5, main_y, grid_color)
    c.text(8.9, main_y + 0.72, grid["title"], size=11, color=_col(grid["status"]))
    c.text(8.9, main_y - 0.72, grid["body"], size=10, color=LINE)

    # PPC control block (dashed control link to the step-up transformer)
    if model.get("ppc"):
        p = model["ppc"]
        c.box(4.7, 4.05, 6.5, 4.9, p["status"], "PPC", p["body"])
        c.line(5.6, 4.05, 5.6, 2.92, dash="dot")

    # BESS on the AC collection bus through its own breaker
    if model.get("bess"):
        b = model["bess"]
        c.box(2.5, 0.0, 4.0, 0.55, b["status"], "BESS", b["body"])
        c.line(4.0, 0.28, 4.4, 0.28, color=_col(b["status"]))
        c.breaker(4.2, 0.28, b["breaker"]["closed"], b["status"], b["breaker"]["label"], short=True)
    return c.figure(height)


# ----------------------------------------------------------------------------
# Adapters
# ----------------------------------------------------------------------------
def _worst(statuses: list[str]) -> str:
    order = ["Critical", "Offline", "Warning", "Online"]
    present = [s for s in order if s in statuses]
    return present[0] if present else "Online"


def telemetry_model(site: str, now: datetime, ac_mw: float) -> dict:
    """Model from the plant's telemetry (equipment and solar_data modules)."""
    import equipment as eq
    import solar_data as sd

    day = now.date()
    fleet = sd.inverter_fleet(site, day)
    arr = eq.array_summary(site, day)
    tx = eq.transformers(site, day, ac_mw)
    cb = eq.breakers(site, day)
    grid_row = cb[cb["Breaker"] == "CB-GRID-01"].iloc[0]
    tx_status = _worst(tx["Status"].tolist())
    tx_load = float(tx["Load (%)"].mean())

    groups = []
    statuses = fleet["Status"].tolist()
    for g in range(N_GROUPS):
        chunk = fleet.iloc[g * GROUP_SIZE:(g + 1) * GROUP_SIZE]
        if chunk.empty:
            continue
        mapped = ["Offline" if s == "Offline" else "Warning" if s != "Online" else "Online"
                  for s in chunk["Status"]]
        online = sum(1 for s in chunk["Status"] if s == "Online")
        group_status = _worst(mapped)
        groups.append({
            "status": group_status,
            "title": f"INV {g * GROUP_SIZE + 1:02d}–{g * GROUP_SIZE + len(chunk):02d}",
            "body": f"{online}/{len(chunk)} online",
            "breaker": {"closed": group_status != "Offline", "label": f"G{g + 1}"},
        })
    return {
        "pv": {"status": arr["status"], "label": f"{arr['modules']:,} modules"},
        "groups": groups,
        "lv_breaker": {"x": 4.75, "closed": True, "status": "Online", "label": "CB-LV"},
        "tx": {"status": tx_status, "label": f"TX · {tx_load:.0f}% load"},
        "grid": {
            "status": "Online" if grid_row["Position"] == "Closed" else "Offline",
            "title": f"Grid {grid_row.get('Voltage', '')}".strip(),
            "body": f"Export {ac_mw:.2f} MW",
            "breaker": {"x": 7.7, "closed": grid_row["Position"] == "Closed", "label": "CB-GRID"},
        },
        "ppc": None,
        "bess": None,
    }


def simulation_model(state) -> dict:
    """Model from the shared Simulation Center state (demonstration only)."""
    import sim_inverters as iv

    row = state.latest
    units = row["_units"]
    groups = []
    for g in range(N_GROUPS):
        chunk = units[g * GROUP_SIZE:(g + 1) * GROUP_SIZE]
        if not chunk:
            continue
        inv = state.inverters[g * GROUP_SIZE:(g + 1) * GROUP_SIZE]
        mapped = []
        for unit in inv:
            if unit.tripped:
                mapped.append("Critical")
            elif not unit.comms_ok:
                mapped.append("Offline")
            elif unit.status != iv.NORMAL:
                mapped.append("Warning")
            else:
                mapped.append("Online")
        available = sum(1 for unit in inv if unit.controllable)
        group_out = sum(u["Output (MW)"] for u in chunk)
        groups.append({
            "status": _worst(mapped),
            "title": f"INV {g * GROUP_SIZE + 1:02d}–{g * GROUP_SIZE + len(chunk):02d}",
            "body": f"{available}/{len(chunk)} avail · {group_out:.2f} MW",
            "breaker": {"closed": available > 0, "label": f"G{g + 1}"},
        })
    any_closed = any(g["breaker"]["closed"] for g in groups)
    avail = row["Available (MW)"]
    grid_export = row["Grid export (MW)"]
    ppc_status = "Warning" if row["Curtailed (MW)"] > 0.5 else "Online"
    bess_status = "Warning" if state.bess.limit_hit else "Online"
    tripped = sum(1 for u in state.inverters if u.tripped)
    lv_closed = any_closed
    return {
        "pv": {"status": "Warning" if row["Fault loss (MW)"] > 0.05 else "Online",
               "label": f"{row['Irradiance (W/m²)']:.0f} W/m² · {avail:.2f} MW"},
        "groups": groups,
        "lv_breaker": {"x": 4.75, "closed": lv_closed, "status": "Online" if lv_closed else "Offline", "label": "CB-LV"},
        "tx": {"status": "Critical" if tripped >= 10 else ("Warning" if tripped else "Online"),
               "label": f"TX · {row['PPC output (MW)']:.2f} MW"},
        "grid": {
            "status": "Online" if grid_export > 0.01 else "Warning",
            "title": "Grid 115 kV",
            "body": f"Export {grid_export:.2f} MW",
            "breaker": {"x": 7.7, "closed": grid_export > 0.01, "label": "CB-GRID"},
        },
        "ppc": {"status": ppc_status,
                "body": f"SP {row['Setpoint (MW)']:.2f} · out {row['PPC output (MW)']:.2f} MW"},
        "bess": {"status": bess_status,
                 "body": f"{row['Battery (MW)']:+.2f} MW · SOC {row['SOC (%)']:.0f}%",
                 "breaker": {"closed": True, "label": "CB-BESS"}},
    }

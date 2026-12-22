"""PyDeck map of the Philippine solar portfolio.

Layers (bottom → top):
  1. Country outline (bundled GeoJSON, works offline)
  2. Cloud-cover weather overlay (optional)
  3. Output halo, scaled by live MW, coloured by site status
  4. Transmission lines, drawn as a glow + core pair
  5. Clickable site markers (the only pickable layer)
  6. Site labels and regional labels
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

import bess
from solar_data import SITES, STATUS_COLORS, TRANSMISSION_LINES, live_weather, now_pht
from solar_ui import current_theme

OUTLINE_PATH = Path(__file__).parent / "assets" / "philippines.geojson"
OVERVIEW_VIEW = {"latitude": 12.6, "longitude": 122.3, "zoom": 5.1, "pitch": 0, "bearing": 0}
BASEMAP_DARK = "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json"
BASEMAP_LIGHT = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"

REGION_LABELS = [
    {"text": "LUZON", "lon": 121.0, "lat": 16.6},
    {"text": "VISAYAS", "lon": 123.4, "lat": 10.6},
    {"text": "MINDANAO", "lon": 125.0, "lat": 7.8},
]


def _hex_to_rgb(hex_color: str) -> list[int]:
    return [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]


@st.cache_data(show_spinner=False)
def load_outline() -> list[list[list[float]]]:
    """Outer rings of every landmass in the Philippines polygon."""
    if not OUTLINE_PATH.exists():
        return []
    geo = json.loads(OUTLINE_PATH.read_text(encoding="utf-8"))
    rings: list[list[list[float]]] = []
    for feature in geo.get("features", []):
        geom = feature.get("geometry", {})
        if geom.get("type") == "MultiPolygon":
            rings.extend(poly[0] for poly in geom["coordinates"])
        elif geom.get("type") == "Polygon":
            rings.append(geom["coordinates"][0])
    return rings


def _grid_paths() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"name": name, "voltage": volt, "path": [[lo1, la1], [lo2, la2]]}
            for name, la1, lo1, la2, lo2, volt in TRANSMISSION_LINES
        ]
    )


def _site_frame(snap: pd.DataFrame) -> pd.DataFrame:
    df = snap.copy()
    df["fill"] = df["Status"].map(lambda s: _hex_to_rgb(STATUS_COLORS[s]) + [255])
    df["halo_fill"] = df["Status"].map(lambda s: _hex_to_rgb(STATUS_COLORS[s]) + [70])
    # Halo radius in screen pixels: metre-based radii blew up to cover the whole canvas.
    df["halo_px"] = 10 + df["Output (MW)"].clip(lower=0.5) * 1.6
    df["label"] = df.apply(lambda r: f"{r['Short']} {r['Output (MW)']:.1f} MW", axis=1)
    df["Cloud (%)"] = df["Site"].map(lambda s: live_weather(s, now_pht())["cloud_pct"])
    now = now_pht()
    bess_live = {s: bess.live_state(s, now) for s in df["Site"]}
    df["BESS lon"] = df["Site"].map(lambda s: bess.spec(s)["lon"])
    df["BESS lat"] = df["Site"].map(lambda s: bess.spec(s)["lat"])
    df["BESS summary"] = df["Site"].map(
        lambda s: (
            f"{bess_live[s]['mode']} · SOC {bess_live[s]['soc_pct']:.0f} % · "
            f"{bess_live[s]['power_mw']:+.1f} MW · {bess.spec(s)['mwh']:.0f} MWh"
        )
    )
    return df


def build_deck(
    snap: pd.DataFrame,
    *,
    focus: str | None = None,
    show_grid: bool = True,
    show_halo: bool = True,
    show_weather: bool = False,
    show_bess: bool = True,
) -> pdk.Deck:
    t = current_theme()
    sites = _site_frame(snap)
    layers: list[pdk.Layer] = []

    outline = load_outline()
    if outline:
        layers.append(
            pdk.Layer(
                "PolygonLayer",
                id="outline",
                data=[{"polygon": ring} for ring in outline],
                get_polygon="polygon",
                get_fill_color=t["map_outline_fill"],
                get_line_color=t["map_outline_line"],
                line_width_min_pixels=1.2,
                stroked=True,
                filled=True,
                pickable=False,
            )
        )

    if show_weather:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                id="cloud",
                data=sites,
                get_position=["Lon", "Lat"],
                get_fill_color=[203, 213, 225, 60],
                get_radius="Cloud (%)",
                radius_scale=2600,
                radius_min_pixels=20,
                radius_units='"meters"',  # quoted: pydeck would otherwise send an unquoted JS identifier
                pickable=False,
            )
        )

    if show_grid:
        grid = _grid_paths()
        layers.append(
            pdk.Layer(
                "PathLayer",
                id="grid-glow",
                data=grid,
                get_path="path",
                get_color=t["map_grid_glow"],
                get_width=10,
                width_min_pixels=6,
                pickable=False,
            )
        )
        layers.append(
            pdk.Layer(
                "PathLayer",
                id="grid",
                data=grid,
                get_path="path",
                get_color=t["map_grid_core"],
                get_width=2,
                width_min_pixels=1.5,
                pickable=True,
                auto_highlight=True,
            )
        )

    if show_halo:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                id="output-halo",
                data=sites,
                get_position=["Lon", "Lat"],
                get_fill_color="halo_fill",
                get_radius="halo_px",
                radius_units='"pixels"',
                pickable=False,
            )
        )

    if show_bess:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                id="bess",
                data=sites,
                get_position=["BESS lon", "BESS lat"],
                get_fill_color=[56, 189, 248, 235],
                get_line_color=t["map_marker_stroke"],
                line_width_min_pixels=1.5,
                stroked=True,
                get_radius=7,
                radius_units='"pixels"',
                radius_min_pixels=7,
                radius_max_pixels=11,
                pickable=True,
            )
        )

    layers.append(
        pdk.Layer(
            "ScatterplotLayer",
            id="sites",
            data=sites,
            get_position=["Lon", "Lat"],
            get_fill_color="fill",
            get_line_color=t["map_marker_stroke"],
            line_width_min_pixels=2,
            stroked=True,
            get_radius=9,
            radius_units='"pixels"',
            radius_min_pixels=9,
            radius_max_pixels=14,
            pickable=True,
            auto_highlight=True,
            highlight_color=[255, 255, 255, 90],
        )
    )


    if focus and focus in SITES:
        spec = SITES[focus]
        view = pdk.ViewState(latitude=spec["lat"], longitude=spec["lon"], zoom=8.6, pitch=35, bearing=0)
    else:
        view = pdk.ViewState(**OVERVIEW_VIEW)

    tooltip = {
        "html": (
            "<div style='font-family:Inter,system-ui,sans-serif;min-width:200px'>"
            "<div style='font-weight:700;font-size:13px'>{Site}</div>"
            "<div style='color:#8ea3b8;font-size:11px;margin-bottom:6px'>{Location} · {Capacity (MWp)} MWp</div>"
            "<table style='font-size:12px;width:100%'>"
            "<tr><td>Status</td><td style='text-align:right'><b>{Status}</b></td></tr>"
            "<tr><td>Output</td><td style='text-align:right'>{Output (MW)} MW</td></tr>"
            "<tr><td>Availability</td><td style='text-align:right'>{Availability (%)}%</td></tr>"
            "<tr><td>Inverters</td><td style='text-align:right'>{Inverters online}</td></tr>"
            "<tr><td>Weather</td><td style='text-align:right'>{Weather}, {Temp (°C)}°C</td></tr>"
            "<tr><td>BESS</td><td style='text-align:right'>{BESS summary}</td></tr>"
            "</table></div>"
        ),
        "style": {
            "backgroundColor": t["tooltip_bg"],
            "color": t["ink"],
            "border": f"1px solid {_rgb_css(t['map_outline_line'])}",
            "borderRadius": "8px",
            "padding": "10px",
        },
    }

    # deck.gl clear colour is 0..1 floats; this paints the map background for the theme.
    clear = [c / 255 for c in t["map_bg"]] + [1.0]
    return pdk.Deck(
        layers=layers,
        initial_view_state=view,
        map_style=BASEMAP_DARK if t["name"] == "Dark" else BASEMAP_LIGHT,
        tooltip=tooltip,
        parameters={"clearColor": clear},
    )


def _rgb_css(rgba: list[int]) -> str:
    r, g, b = rgba[:3]
    return f"rgb({r},{g},{b})"


def picked_site(map_state) -> str | None:
    """Return the site name for a clicked marker, from the pydeck selection state."""
    if not map_state:
        return None
    selection = map_state.get("selection", {}) if isinstance(map_state, dict) else getattr(map_state, "selection", {})
    objects = selection.get("objects", {}) if isinstance(selection, dict) else {}
    for items in objects.values():
        for item in items or []:
            name = item.get("Site") if isinstance(item, dict) else None
            if name in SITES:
                return name
    return None

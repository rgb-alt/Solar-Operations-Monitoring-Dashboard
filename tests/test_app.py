"""Smoke and unit tests. Run from the project root:  python -m pytest -q"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import equipment as eq  # noqa: E402
import opcua_source as opc  # noqa: E402
import solar_data as sd  # noqa: E402

VIEWS = [
    "Executive overview", "Philippines asset map", "Solar operations", "BESS operations",
    "PPC control center", "Inverter analytics", "Alarm center", "Reports & downloads",
    "Simulation Center",
]


@pytest.mark.parametrize("site", sd.SITE_NAMES)
def test_sld_builds_for_every_plant(site: str) -> None:
    fig = eq.sld_figure(site, datetime(2026, 6, 1, 12, 0), 10.0)
    assert len(fig.layout.shapes) > 0
    assert any(site_grid_label(site) in (a.text or "") for a in fig.layout.annotations)


def site_grid_label(site: str) -> str:
    return "Grid 115 kV" if sd.SITES[site]["grid"] == "Luzon" else "Grid 69 kV"


def test_combiner_block_count_matches_equipment_table() -> None:
    day = datetime(2026, 6, 1).date()
    for site in sd.SITE_NAMES:
        expected = eq._combiner_blocks(site, day) * 6
        row = eq.other_equipment(site, day)
        assert int(row.loc[row["Equipment class"] == "Combiner box", "Units"].iloc[0]) == expected


def test_opcua_validation_drops_implausible_values() -> None:
    clean = opc._validate("X", {"output_mw": 999, "availability_pct": 97.5, "comm_ok": True}, capacity_mwp=30)
    assert "output_mw" not in clean
    assert clean["availability_pct"] == 97.5
    assert clean["comm_ok"] is True


def test_opcua_validation_rejects_nan_and_strings() -> None:
    clean = opc._validate("X", {"output_mw": float("nan"), "availability_pct": "high", "comm_ok": 1}, 30)
    assert clean == {}


def test_opcua_disabled_by_default(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(opc, "CONFIG_PATH", tmp_path / "missing.json")
    points, source = opc.read_points({"X": 30.0})
    assert points == {}
    assert source.startswith("Simulated")


@pytest.mark.parametrize("view", VIEWS)
def test_every_view_renders_without_exceptions(view: str) -> None:
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "Solar.py"), default_timeout=240)
    at.run()
    at.session_state["nav"] = view
    at.run()
    assert not at.exception, [e.value for e in at.exception]

"""Unit tests for the Simulation Center models and engine (demonstration only).

Run from the project root:  python -m pytest -q
"""

from __future__ import annotations

import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sim_alarms as al  # noqa: E402
import sim_bess as bs  # noqa: E402
import sim_engine as E  # noqa: E402
import sim_inverters as iv  # noqa: E402
import sim_ppc as pc  # noqa: E402
import sim_solar as sol  # noqa: E402


# ----------------------------------------------------------------------------
# Solar model
# ----------------------------------------------------------------------------
def test_irradiance_change_changes_dc_power() -> None:
    low = sol.dc_power_mw(30.0, 400.0, 25.0)
    high = sol.dc_power_mw(30.0, 800.0, 25.0)
    assert high == pytest.approx(2 * low)


def test_cloud_cover_reduces_effective_irradiance_but_not_expected() -> None:
    clear = sol.clear_sky_irradiance(1000.0, 12.0)
    overcast = clear * sol.cloud_factor(1.0)
    assert overcast == pytest.approx(clear * (1 - sol.CLOUD_MAX_ATTENUATION))
    assert sol.expected_power_mw(30.0, clear) == pytest.approx(30.0 * 0.85)


def test_hotter_modules_produce_less() -> None:
    cool = sol.dc_power_mw(30.0, 1000.0, 25.0)
    hot = sol.dc_power_mw(30.0, 1000.0, 65.0)
    assert hot < cool
    assert hot / cool == pytest.approx(1 + sol.TEMP_COEFF * 40)


def test_sun_shape_is_zero_at_night_and_one_at_noon() -> None:
    assert float(sol.sun_shape(3.0)) == 0.0
    assert float(sol.sun_shape(18.5)) == 0.0
    assert float(sol.sun_shape(12.0)) == pytest.approx(1.0)


# ----------------------------------------------------------------------------
# Inverter model
# ----------------------------------------------------------------------------
def test_trip_sets_output_to_zero_and_reduces_fleet_output() -> None:
    fleet = iv.make_fleet()
    before = iv.fleet_output(fleet, 25.0, 25.0).available_mw
    iv.trip(fleet, 4)
    after = iv.fleet_output(fleet, 25.0, 25.0)
    assert fleet[3].status == iv.TRIPPED
    assert after.available_mw == pytest.approx(before - 1.25)
    assert next(u for u in after.units if u["Inverter"] == "INV-04")["Output (MW)"] == 0.0


def test_comms_failure_is_distinct_from_trip() -> None:
    fleet = iv.make_fleet()
    iv.comms_loss(fleet, 7)
    assert fleet[6].status == iv.COMMS
    assert fleet[6].tripped is False
    with pytest.raises(ValueError):
        iv.recover(fleet, 7)          # nothing to recover: this is not an equipment trip
    iv.comms_restore(fleet, 7)
    assert fleet[6].status == iv.NORMAL


def test_recovery_ramps_then_returns_to_normal() -> None:
    fleet = iv.make_fleet()
    iv.trip(fleet, 2)
    iv.recover(fleet, 2)
    assert fleet[1].status == iv.RECOVERING
    for _ in range(iv.RECOVERY_STEPS):
        iv.tick(fleet)
    assert fleet[1].status == iv.NORMAL


def test_derate_limits_unit_output() -> None:
    fleet = iv.make_fleet()
    iv.set_derate(fleet, 1, 0.5)
    out = fleet[0].ac_output(dc_share_mw=5.0, rated_ac_mw=1.25)
    assert out == pytest.approx(0.625)
    with pytest.raises(ValueError):
        iv.set_derate(fleet, 1, 0.0)


# ----------------------------------------------------------------------------
# PPC model
# ----------------------------------------------------------------------------
def test_ppc_never_commands_more_than_available() -> None:
    res = pc.dispatch(setpoint_mw=25.0, available_mw=10.0, previous_mw=10.0, ramp_mw_per_step=50.0)
    assert res.target_mw == 10.0
    assert res.output_mw <= 10.0


def test_ppc_respects_ramp_limit() -> None:
    res = pc.dispatch(setpoint_mw=20.0, available_mw=25.0, previous_mw=5.0, ramp_mw_per_step=2.0)
    assert res.output_mw == pytest.approx(7.0)


def test_curtailed_power_is_available_minus_output() -> None:
    res = pc.dispatch(setpoint_mw=12.0, available_mw=20.0, previous_mw=12.0, ramp_mw_per_step=50.0)
    assert res.output_mw == pytest.approx(12.0)
    assert res.curtailed_mw == pytest.approx(8.0)


def test_availability_drop_caps_output_immediately() -> None:
    res = pc.dispatch(setpoint_mw=25.0, available_mw=4.0, previous_mw=20.0, ramp_mw_per_step=1.0)
    assert res.output_mw == pytest.approx(4.0)


def test_ppc_setpoint_validation() -> None:
    with pytest.raises(ValueError):
        pc.validate_setpoint(-1, 25.0)
    with pytest.raises(ValueError):
        pc.validate_setpoint(26.0, 25.0)
    with pytest.raises(ValueError):
        pc.validate_setpoint(float("nan"), 25.0)
    with pytest.raises(ValueError):
        pc.validate_ramp(0.0)


# ----------------------------------------------------------------------------
# BESS model
# ----------------------------------------------------------------------------
def test_discharge_updates_soc_with_efficiency() -> None:
    cfg = bs.BessConfig(capacity_mwh=20.0, max_discharge_mw=5.0, rte=0.81, initial_soc_pct=50.0)
    energy = 10.0
    battery, new_energy, hit = bs.apply_limits(4.0, 0.0, energy, cfg, dt_h=1.0)
    assert battery == pytest.approx(4.0)
    assert not hit
    assert new_energy == pytest.approx(10.0 - 4.0 / 0.9)    # sqrt(0.81) = 0.9


def test_charge_updates_soc_and_is_limited_by_plant_output() -> None:
    cfg = bs.BessConfig(capacity_mwh=20.0, max_charge_mw=5.0, rte=0.81)
    battery, new_energy, hit = bs.apply_limits(-5.0, 2.0, 10.0, cfg, dt_h=1.0)
    assert battery == pytest.approx(-2.0)           # cannot charge more than the plant produces
    assert hit
    assert new_energy == pytest.approx(10.0 + 2.0 * 0.9)


def test_soc_never_exceeds_limits() -> None:
    cfg = bs.BessConfig(capacity_mwh=10.0, soc_min_pct=10.0, soc_max_pct=90.0, max_discharge_mw=50.0,
                        max_charge_mw=50.0, rte=0.9)
    _, energy, hit = bs.apply_limits(50.0, 0.0, 1.0, cfg, dt_h=1.0)
    assert energy >= 10.0 * 0.10 - 1e-9
    assert hit
    _, energy, hit = bs.apply_limits(-50.0, 50.0, 9.5, cfg, dt_h=1.0)
    assert energy <= 10.0 * 0.90 + 1e-9
    assert hit


def test_battery_config_validation() -> None:
    with pytest.raises(ValueError):
        bs.validate(bs.BessConfig(soc_min_pct=60.0), 25.0)
    with pytest.raises(ValueError):
        bs.validate(bs.BessConfig(initial_soc_pct=5.0, soc_min_pct=10.0), 25.0)
    with pytest.raises(ValueError):
        bs.validate(bs.BessConfig(rte=1.2), 25.0)


def test_smoothing_request_moves_toward_average() -> None:
    cfg = bs.BessConfig(mode=bs.MODE_SMOOTHING, smoothing_tau_min=15.0)
    req, ref = bs.requested_power(cfg, plant_mw=10.0, hour=12.0, smoothing_ref_mw=20.0, step_min=5.0)
    expected_ref = 20.0 + (10.0 - 20.0) * (5.0 / 15.0)
    assert ref == pytest.approx(expected_ref)
    assert req == pytest.approx(expected_ref - 10.0)  # discharge to lift output toward the average


# ----------------------------------------------------------------------------
# Alarms
# ----------------------------------------------------------------------------
def test_alarm_raised_and_cleared_by_condition() -> None:
    book = al.AlarmBook()
    t0 = datetime(2026, 6, 1, 12, 0)
    on = {"k": al.Condition(True, al.CRITICAL, "Inverter trip", "INV-01", "tripped")}
    off = {"k": al.Condition(False, al.CRITICAL, "Inverter trip", "INV-01", "tripped")}
    assert len(book.evaluate(t0, on)) == 1
    assert len(book.evaluate(t0, on)) == 0          # no duplicate while still active
    book.evaluate(t0, off)
    assert not book.records[0].active


def test_acknowledging_does_not_clear_active_fault() -> None:
    book = al.AlarmBook()
    t0 = datetime(2026, 6, 1, 12, 0)
    book.evaluate(t0, {"k": al.Condition(True, al.WARNING, "Inverter derating", "INV-02", "derated")})
    rid = book.records[0].record_id
    book.acknowledge(rid, t0)
    assert book.records[0].acknowledged
    assert book.records[0].active


# ----------------------------------------------------------------------------
# Engine: integration of the shared state
# ----------------------------------------------------------------------------
def test_irradiance_change_updates_available_solar() -> None:
    state = E.new_state()
    state.sim_time = state.sim_time.replace(hour=12)
    E.apply_action(state, {"type": "set", "key": "peak_irradiance", "value": 1000.0})
    high = state.latest["Available (MW)"]
    E.apply_action(state, {"type": "set", "key": "peak_irradiance", "value": 500.0})
    assert state.latest["Available (MW)"] < high


def test_trip_reduces_available_and_raises_alarm_immediately() -> None:
    state = E.new_state()
    state.sim_time = state.sim_time.replace(hour=12)
    E.apply_action(state, {"type": "set", "key": "cloud_cover", "value": 0.0})   # refresh preview at 12:00
    before = state.latest["Available (MW)"]
    assert before > 0
    E.apply_action(state, {"type": "trip", "unit": 6})
    assert state.latest["Available (MW)"] < before
    active = state.alarms.active_records()
    assert any(r.category == "Inverter trip" and r.equipment == "INV-06" for r in active)
    assert any("INV-06" in e["Event"] for e in state.events)


def test_alarm_ack_keeps_fault_active_and_recovery_clears_it() -> None:
    state = E.new_state()
    E.apply_action(state, {"type": "trip", "unit": 2})
    record = state.alarms.active_records()[0]
    E.apply_action(state, {"type": "ack", "id": record.record_id})
    assert record.active and record.acknowledged
    E.apply_action(state, {"type": "recover", "unit": 2})
    E.step_once(state)
    assert not record.active


def test_reset_restores_initial_state() -> None:
    state = E.build_scenario("Multiple Inverter Trips", now=0.0)
    while state.sim_time.hour < 13:
        E.step_once(state)
    fresh = E.new_state()
    assert fresh.step_index == 0
    assert fresh.history == []
    assert fresh.config == E.SimConfig()
    assert fresh.bess.energy_mwh == pytest.approx(E.SimConfig().bess.capacity_mwh * 0.5)
    assert all(inv.status == iv.NORMAL for inv in fresh.inverters)


def test_grid_export_equals_solar_plus_battery_every_step() -> None:
    state = E.build_scenario("BESS Peak Shaving", now=0.0)
    for _ in range(100):
        E.step_once(state)
    for row in state.history:
        assert row["Grid export (MW)"] == pytest.approx(row["PPC output (MW)"] + row["Battery (MW)"], abs=1e-6)
        assert row["PPC output (MW)"] <= row["Available (MW)"] + 1e-9
        assert 0.0 <= row["SOC (%)"] <= 100.0


def test_simulation_is_deterministic() -> None:
    def run() -> list:
        s = E.build_scenario("Multiple Inverter Trips", now=0.0)
        for _ in range(120):
            E.step_once(s)
        return [(r["PPC output (MW)"], r["SOC (%)"], r["Grid export (MW)"]) for r in s.history]

    assert run() == run()


def test_wall_clock_is_not_double_counted() -> None:
    state = E.new_state()
    state.running = True
    state.last_wall = 0.0
    assert E.advance_clock(state, 10.0) == 10            # 10 s at 1 step/s
    assert E.advance_clock(state, 10.0) == 0             # same instant, rerun: nothing more
    assert state.step_index == 10


def test_long_pause_catch_up_is_capped() -> None:
    state = E.new_state()
    state.running = True
    state.last_wall = 0.0
    assert E.advance_clock(state, 10_000.0) == E.MAX_CATCHUP_STEPS


def test_paused_simulation_does_not_advance() -> None:
    state = E.new_state()
    assert E.advance_clock(state, 100.0) == 0
    assert state.step_index == 0


def test_scheduled_trip_fires_at_its_time() -> None:
    state = E.build_scenario("Single Inverter Trip", now=0.0)
    while state.sim_time < E.SIM_START.replace(hour=11, minute=0):
        E.step_once(state)
    assert state.inverters[4].tripped
    assert any(r.category == "Inverter trip" for r in state.alarms.records)


def test_ppc_setpoint_change_affects_output() -> None:
    state = E.new_state()
    state.sim_time = state.sim_time.replace(hour=12)
    for _ in range(12):
        E.step_once(state)
    before = state.ppc_output_mw
    E.apply_action(state, {"type": "set", "key": "ppc_mode", "value": "Manual"})
    E.apply_action(state, {"type": "set", "key": "manual_setpoint_mw", "value": 5.0})
    for _ in range(10):
        E.step_once(state)
    assert before > 5.0
    assert state.ppc_output_mw == pytest.approx(5.0)   # ramp (10 MW/step) reaches the 5 MW setpoint in one step


def test_invalid_inputs_are_rejected_with_messages() -> None:
    state = E.new_state()
    with pytest.raises(ValueError, match="Cloud cover"):
        E.apply_action(state, {"type": "set", "key": "cloud_cover", "value": 2.0})
    with pytest.raises(ValueError):
        E.apply_action(state, {"type": "set", "key": "manual_setpoint_mw", "value": 999.0})
    with pytest.raises(ValueError, match="already tripped"):
        E.apply_action(state, {"type": "trip", "unit": 1})
        E.apply_action(state, {"type": "trip", "unit": 1})
    with pytest.raises(ValueError):
        E.apply_action(state, {"type": "set", "key": "bess.soc_min_pct", "value": 99.0})
    assert state.config.bess.soc_min_pct == E.SimConfig().bess.soc_min_pct   # rejected, not partly applied


def test_batch_config_update_is_validated_as_one() -> None:
    state = E.new_state()
    with pytest.raises(ValueError):
        # Each value is valid alone, but the combination inverts the SOC window.
        E.apply_config(state, {"bess.soc_min_pct": 45.0, "bess.soc_max_pct": 50.0})
    E.apply_config(state, {"bess.soc_min_pct": 20.0, "bess.soc_max_pct": 80.0})
    assert state.config.bess.soc_min_pct == 20.0


def test_scenarios_build_and_run() -> None:
    for name in E.SCENARIOS:
        state = E.build_scenario(name, now=0.0)
        assert state.running
        for _ in range(60):
            E.step_once(state)
        assert state.history, name


def test_cloud_scenario_reduces_generation() -> None:
    state = E.build_scenario("Cloud Coverage", now=0.0)
    while state.sim_time < E.SIM_START.replace(hour=10, minute=30):
        E.step_once(state)
    cloudy = state.latest["Available (MW)"]
    while state.sim_time < E.SIM_START.replace(hour=11, minute=30):
        E.step_once(state)
    assert state.latest["Available (MW)"] > cloudy

# ----------------------------------------------------------------------------
# Single-line diagram adapters
# ----------------------------------------------------------------------------
def test_sld_simulation_trip_opens_group_breaker() -> None:
    import sim_sld
    state = E.new_state()
    state.sim_time = state.sim_time.replace(hour=12)
    E.apply_action(state, {"type": "set", "key": "cloud_cover", "value": 0.0})
    closed_before = sim_sld.simulation_model(state)["groups"][0]["breaker"]["closed"]
    for unit in (1, 2, 3, 4, 5):
        E.apply_action(state, {"type": "trip", "unit": unit})
    model = sim_sld.simulation_model(state)
    assert closed_before is True
    assert model["groups"][0]["breaker"]["closed"] is False
    assert model["groups"][0]["status"] == "Critical"
    assert model["groups"][1]["breaker"]["closed"] is True


def test_sld_simulation_comms_loss_is_offline_not_critical() -> None:
    import sim_sld
    state = E.new_state()
    E.apply_action(state, {"type": "comms_loss", "unit": 1})
    group = sim_sld.simulation_model(state)["groups"][0]
    assert group["status"] == "Offline"


def test_sld_draws_for_every_plant_and_simulation() -> None:
    import sim_sld
    import solar_data as sd
    from datetime import datetime as _dt
    for site in sd.SITE_NAMES:
        model = sim_sld.telemetry_model(site, _dt(2026, 6, 1, 12, 0), 10.0)
        fig = sim_sld.draw_sld(model)
        assert len(fig.layout.shapes) > 0
    state = E.build_scenario("Multiple Inverter Trips", now=0.0)
    for _ in range(30):
        E.step_once(state)
    fig = sim_sld.draw_sld(sim_sld.simulation_model(state))
    assert len(fig.layout.shapes) > 0

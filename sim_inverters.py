"""Inverter fault model for the Simulation Center (demonstration only).

Each inverter has three independent conditions:
  - tripped:   equipment fault. Output is zero until an operator recovers it.
  - comms_ok:  communication link. Output is excluded from plant measurements
               and from PPC control, but the unit is not faulted and needs no reset.
  - derate:    output limited to a fraction of its rated AC power.
A recovering unit runs at RECOVERY_FACTOR of its limit for RECOVERY_STEPS steps.

Status priority for display: Tripped > Comms failure > Recovering > Derated > Normal.
"""

from __future__ import annotations

from dataclasses import dataclass

N_INVERTERS = 20
RECOVERY_STEPS = 3
RECOVERY_FACTOR = 0.5
MIN_DERATE = 0.1

NORMAL = "Normal"
DERATED = "Derated"
RECOVERING = "Recovering"
TRIPPED = "Tripped"
COMMS = "Comms failure"
STATUSES = (NORMAL, DERATED, RECOVERING, TRIPPED, COMMS)


@dataclass
class Inverter:
    unit_id: int
    tripped: bool = False
    comms_ok: bool = True
    derate: float = 1.0
    recovery_left: int = 0

    @property
    def name(self) -> str:
        return f"INV-{self.unit_id:02d}"

    @property
    def status(self) -> str:
        if self.tripped:
            return TRIPPED
        if not self.comms_ok:
            return COMMS
        if self.recovery_left > 0:
            return RECOVERING
        if self.derate < 1.0:
            return DERATED
        return NORMAL

    @property
    def controllable(self) -> bool:
        """True when the unit is online and visible to the PPC."""
        return not self.tripped and self.comms_ok

    def ac_output(self, dc_share_mw: float, rated_ac_mw: float) -> float:
        """AC output (MW) for this unit's share of DC power, after limits."""
        if not self.controllable:
            return 0.0
        limit = rated_ac_mw * self.derate
        if self.recovery_left > 0:
            limit *= RECOVERY_FACTOR
        return max(0.0, min(dc_share_mw, limit))


def make_fleet(n: int = N_INVERTERS) -> list[Inverter]:
    return [Inverter(unit_id=i + 1) for i in range(n)]


def _unit(fleet: list[Inverter], unit_id: int) -> Inverter:
    for inv in fleet:
        if inv.unit_id == unit_id:
            return inv
    raise ValueError(f"No inverter INV-{unit_id:02d} in this plant.")


def trip(fleet: list[Inverter], unit_id: int) -> str:
    inv = _unit(fleet, unit_id)
    if inv.tripped:
        raise ValueError(f"{inv.name} is already tripped.")
    inv.tripped = True
    inv.recovery_left = 0
    return f"{inv.name} tripped: output set to zero."


def recover(fleet: list[Inverter], unit_id: int) -> str:
    inv = _unit(fleet, unit_id)
    if not inv.tripped:
        raise ValueError(f"{inv.name} is not tripped, so there is nothing to recover.")
    inv.tripped = False
    inv.recovery_left = RECOVERY_STEPS
    return f"{inv.name} recovery started: ramping at {RECOVERY_FACTOR:.0%} for {RECOVERY_STEPS} steps."


def set_derate(fleet: list[Inverter], unit_id: int, fraction: float) -> str:
    if not (MIN_DERATE <= fraction <= 1.0):
        raise ValueError(f"Derate fraction must be between {MIN_DERATE:.0%} and 100%.")
    inv = _unit(fleet, unit_id)
    inv.derate = float(fraction)
    if fraction >= 1.0:
        return f"{inv.name} derate cleared."
    return f"{inv.name} derated to {fraction:.0%} of rated AC power."


def comms_loss(fleet: list[Inverter], unit_id: int) -> str:
    inv = _unit(fleet, unit_id)
    if not inv.comms_ok:
        raise ValueError(f"{inv.name} communication is already lost.")
    inv.comms_ok = False
    return f"{inv.name} communication failure: excluded from PPC and plant measurements."


def comms_restore(fleet: list[Inverter], unit_id: int) -> str:
    inv = _unit(fleet, unit_id)
    if inv.comms_ok:
        raise ValueError(f"{inv.name} communication is already healthy.")
    inv.comms_ok = True
    return f"{inv.name} communication restored (no equipment reset required)."


def tick(fleet: list[Inverter]) -> list[str]:
    """Advance recovery timers by one step. Returns messages for finished recoveries."""
    done = []
    for inv in fleet:
        if inv.recovery_left > 0 and not inv.tripped:
            inv.recovery_left -= 1
            if inv.recovery_left == 0:
                done.append(f"{inv.name} recovered to normal operation.")
    return done


@dataclass
class FleetOutput:
    available_mw: float      # measured, controllable output after faults and derates
    ideal_mw: float          # output if every unit were healthy and undrated
    units: list[dict]        # one row per inverter for the UI
    availability_pct: float  # rated capacity of controllable units / total rated


def fleet_output(fleet: list[Inverter], dc_total_mw: float, ac_rated_mw: float) -> FleetOutput:
    """Split DC power equally across units and apply each unit's limits."""
    n = len(fleet)
    dc_share = dc_total_mw / n
    rated = ac_rated_mw / n
    rows, available, ideal, controllable_rated = [], 0.0, 0.0, 0.0
    for inv in fleet:
        out = inv.ac_output(dc_share, rated)
        ideal_unit = min(dc_share, rated)
        available += out
        ideal += ideal_unit
        if inv.controllable:
            controllable_rated += rated
        rows.append({
            "Inverter": inv.name,
            "Status": inv.status,
            "Output (MW)": round(out, 3),
            "Rated AC (MW)": round(rated, 3),
            "Derate (%)": round(inv.derate * 100, 0),
            "Comms": "OK" if inv.comms_ok else "Lost",
        })
    availability = 100.0 * controllable_rated / ac_rated_mw if ac_rated_mw > 0 else 0.0
    return FleetOutput(available_mw=available, ideal_mw=ideal, units=rows, availability_pct=availability)

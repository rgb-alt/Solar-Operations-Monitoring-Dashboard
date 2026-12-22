"""SCADA-style alarm book for the Simulation Center (demonstration only).

An alarm is raised when its condition becomes true and cleared when the condition
becomes false. Acknowledging an alarm only records that an operator has seen it;
it never clears the condition. Every raise and clear is kept in the record list
so the full history stays visible.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pandas as pd

CRITICAL = "Critical"
WARNING = "Warning"
INFO = "Info"
SEVERITY_RANK = {CRITICAL: 0, WARNING: 1, INFO: 2}


@dataclass
class AlarmRecord:
    record_id: int
    key: str
    category: str
    equipment: str
    severity: str
    description: str
    raised_at: datetime
    active: bool = True
    cleared_at: datetime | None = None
    acknowledged: bool = False
    acknowledged_at: datetime | None = None


@dataclass(frozen=True)
class Condition:
    active: bool
    severity: str
    category: str
    equipment: str
    description: str


class AlarmBook:
    def __init__(self) -> None:
        self.records: list[AlarmRecord] = []
        self._active: dict[str, AlarmRecord] = {}
        self._next_id = 1

    def evaluate(self, now: datetime, conditions: dict[str, Condition]) -> list[str]:
        """Raise and clear alarms to match the conditions. Returns transition messages."""
        messages: list[str] = []
        for key, cond in conditions.items():
            current = self._active.get(key)
            if cond.active and current is None:
                record = AlarmRecord(self._next_id, key, cond.category, cond.equipment,
                                     cond.severity, cond.description, now)
                self._next_id += 1
                self.records.append(record)
                self._active[key] = record
                messages.append(f"ALARM {cond.severity}: {cond.equipment} · {cond.description}")
            elif not cond.active and current is not None:
                current.active = False
                current.cleared_at = now
                del self._active[key]
                messages.append(f"Cleared: {cond.equipment} · {cond.description}")
        return messages

    def acknowledge(self, record_id: int, now: datetime) -> str:
        for record in self.records:
            if record.record_id == record_id:
                if record.acknowledged:
                    raise ValueError(f"Alarm #{record_id} is already acknowledged.")
                record.acknowledged = True
                record.acknowledged_at = now
                state = "active" if record.active else "cleared"
                return f"Alarm #{record_id} acknowledged. It is still {state}; the fault was not cleared."
        raise ValueError(f"No alarm #{record_id}.")

    def acknowledge_all_active(self, now: datetime) -> int:
        count = 0
        for record in self.records:
            if record.active and not record.acknowledged:
                record.acknowledged = True
                record.acknowledged_at = now
                count += 1
        return count

    def active_records(self) -> list[AlarmRecord]:
        recs = [r for r in self.records if r.active]
        return sorted(recs, key=lambda r: (SEVERITY_RANK.get(r.severity, 9), r.raised_at))

    def to_frame(self) -> pd.DataFrame:
        cols = ["ID", "Raised", "Severity", "Category", "Equipment", "Description",
                "Status", "Acknowledged", "Cleared"]
        rows = [
            {
                "ID": r.record_id,
                "Raised": r.raised_at.strftime("%H:%M"),
                "Severity": r.severity,
                "Category": r.category,
                "Equipment": r.equipment,
                "Description": r.description,
                "Status": "Active" if r.active else "Cleared",
                "Acknowledged": "Yes" if r.acknowledged else "No",
                "Cleared": r.cleared_at.strftime("%H:%M") if r.cleared_at else "",
            }
            for r in self.records
        ]
        return pd.DataFrame(rows, columns=cols)

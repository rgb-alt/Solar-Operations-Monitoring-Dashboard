"""Optional read-only OPC UA telemetry source.

Configured by opcua_config.json next to this file. When "enabled" is false (the
default) or the server cannot be reached, the app keeps using simulated data and
reports the source in the sidebar. Only reads are performed; this module never
writes to the server.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).with_name("opcua_config.json")
_CACHE_TTL_S = 10.0
_log = logging.getLogger(__name__)
_cache: dict[str, Any] = {"at": None, "points": {}, "source": "Simulated SCADA telemetry"}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {"enabled": False}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))


def _as_float(value: Any) -> float | None:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _validate(site: str, fields: dict[str, Any], capacity_mwp: float) -> dict[str, float | bool]:
    """Keep only plausible values. Anything out of range is dropped and the simulator is used for it."""
    clean: dict[str, float | bool] = {}
    out = _as_float(fields.get("output_mw"))
    if out is not None and 0.0 <= out <= capacity_mwp * 1.1:
        clean["output_mw"] = out
    else:
        if out is not None:
            _log.warning("OPC UA output for %s out of range: %s MW", site, out)
    avail = _as_float(fields.get("availability_pct"))
    if avail is not None and 0.0 <= avail <= 100.0:
        clean["availability_pct"] = avail
    if isinstance(fields.get("comm_ok"), bool):
        clean["comm_ok"] = fields["comm_ok"]
    return clean


async def _read_all(cfg: dict) -> dict[str, dict[str, Any]]:
    from asyncua import Client

    timeout = float(cfg.get("timeout_s", 3))
    result: dict[str, dict[str, Any]] = {}
    async with Client(url=cfg["endpoint"], timeout=timeout) as client:
        if cfg.get("username"):
            client.set_user(cfg["username"])
            client.set_password(cfg.get("password", ""))
        for site, nodes in cfg.get("sites", {}).items():
            fields: dict[str, Any] = {}
            for field, node_id in nodes.items():
                fields[field] = await client.get_node(node_id).read_value()
            result[site] = fields
    return result


def read_points(capacities: dict[str, float]) -> tuple[dict[str, dict], str]:
    """Return ({site: {field: value}}, source label). Cached for a few seconds."""
    cfg = load_config()
    if not cfg.get("enabled"):
        return {}, "Simulated SCADA telemetry"

    now = time.monotonic()
    if _cache["at"] is not None and now - _cache["at"] < _CACHE_TTL_S:
        return _cache["points"], _cache["source"]

    try:
        raw = asyncio.run(asyncio.wait_for(_read_all(cfg), timeout=float(cfg.get("timeout_s", 3)) * 2))
        points = {
            site: _validate(site, fields, capacities.get(site, 0.0))
            for site, fields in raw.items() if site in capacities
        }
        source = f"OPC UA live · {cfg['endpoint']}"
    except Exception as exc:  # network, certificate, bad node id, timeout: fall back, never crash the page
        _log.warning("OPC UA read failed, using simulated data: %s", exc)
        points = {}
        source = f"Simulated (OPC UA unavailable: {type(exc).__name__})"

    _cache.update(at=now, points=points, source=source)
    return points, source

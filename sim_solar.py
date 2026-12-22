"""Solar generation model for the Simulation Center (demonstration only).

DC power scales linearly with irradiance and is reduced by a temperature
coefficient. One lumped performance-ratio factor stands in for soiling, wiring,
mismatch and conversion losses. Cloud cover attenuates irradiance linearly.

Assumptions and limits:
  - Clear-sky irradiance follows a half-sine between sunrise and sunset.
  - Module temperature is an operator input, not a thermal model.
  - Not a validated irradiance, transposition or PV yield model.
"""

from __future__ import annotations

import numpy as np

REF_IRRADIANCE = 1000.0        # W/m2, standard test conditions
REF_TEMP_C = 25.0              # degC, standard test conditions
TEMP_COEFF = -0.0035           # 1/degC, typical crystalline-silicon power coefficient
PR_SYSTEM = 0.85               # lumped system losses (assumption)
DC_AC_RATIO = 1.2              # DC nameplate / AC nameplate (assumption)
CLOUD_MAX_ATTENUATION = 0.8    # fully overcast sky removes 80% of clear-sky irradiance
SUNRISE_H = 6.0
SUNSET_H = 18.0


def sun_shape(hours: np.ndarray | float) -> np.ndarray:
    """Normalised clear-sky shape in [0, 1]: 0 at sunrise/sunset, 1 at solar noon."""
    h = np.asarray(hours, dtype=float)
    shape = np.sin(np.pi * (h - SUNRISE_H) / (SUNSET_H - SUNRISE_H))
    return np.where((h > SUNRISE_H) & (h < SUNSET_H), shape, 0.0)


def clear_sky_irradiance(peak_w_m2: float, hour: float) -> float:
    """Clear-sky plane-of-array irradiance (W/m2) at a clock hour."""
    return float(peak_w_m2 * sun_shape(hour))


def cloud_factor(cover: float) -> float:
    """Irradiance multiplier for a cloud cover fraction in [0, 1]."""
    return 1.0 - CLOUD_MAX_ATTENUATION * cover


def dc_power_mw(capacity_mwp: float, irradiance_w_m2: float, module_temp_c: float) -> float:
    """Net DC power (MW) at the given irradiance and module temperature."""
    temp_factor = max(0.0, 1.0 + TEMP_COEFF * (module_temp_c - REF_TEMP_C))
    return capacity_mwp * (irradiance_w_m2 / REF_IRRADIANCE) * temp_factor * PR_SYSTEM


def expected_power_mw(capacity_mwp: float, clear_irradiance_w_m2: float) -> float:
    """Reference output: clear sky, 25 degC module, no faults or curtailment."""
    return capacity_mwp * (clear_irradiance_w_m2 / REF_IRRADIANCE) * PR_SYSTEM


def ac_rating_mw(capacity_mwp: float) -> float:
    """Inverter AC nameplate (MW) for a plant DC capacity (MWp)."""
    return capacity_mwp / DC_AC_RATIO

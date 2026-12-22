# Solar Operations Control Center

A Streamlit dashboard for a simulated Philippine solar portfolio: plant status,
performance, weather, BESS, PPC control, inverters, alarms, equipment and
single-line diagrams, and reports.

> **Personal project.** This is an independent portfolio project built for learning and
> demonstration. It is not affiliated with any solar operator, utility or grid
> authority, and it is not connected to real plant equipment. All plant data is
> simulated, and the tariffs, capex and O&M figures are placeholders.

## Run

Tested with Python 3.13.

```bash
pip install -r requirements.txt
streamlit run Solar.py
```

Optional: copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY` to enable
AI alarm summaries.

## Data sources

- **Simulated** (default): all values come from `solar_data.py`.
- **OPC UA (read-only, optional)**: set `"enabled": true` in `opcua_config.json`
  and point it at your server's endpoint and node IDs. If the server is
  unreachable or a value is out of range, the app falls back to simulated data
  and shows the source in the sidebar footer.

To try OPC UA locally:

```bash
python opcua_sim_server.py      # serves simulated values on opc.tcp://localhost:4850
```

Then set `"enabled": true` in `opcua_config.json` and start the dashboard.

## Simulation Center

The **Simulation Center** page is a demonstration model, separate from the historical
dataset and from the live plant views. It is labelled "Simulation Mode - Demonstration
Only" and never sends commands to equipment.

What it covers (one shared simulation state drives all of it):

- **Solar generation:** clear-sky irradiance, peak irradiance, cloud cover, module
  temperature and plant DC capacity. Expected output is compared with simulated output.
- **Inverter faults:** 20 inverters with normal, derated, tripped, recovering and
  communication-failure states. A trip reduces available output and raises an alarm.
  A communication failure is a separate telemetry fault: the unit is excluded from
  measurements and control, but it is not tripped and needs no reset.
- **PPC:** Auto mode (grid dispatch limit) or Manual mode (active-power setpoint), a
  configurable ramp limit, and curtailment. The PPC never commands more than available
  output.
- **BESS:** capacity, power limits, SOC window, round-trip efficiency, and modes:
  standby, manual, smoothing, and peak shaving.
- **Alarms and events:** severity, timestamp, equipment, active or cleared status, and
  acknowledgement. Acknowledging an alarm does not clear its fault. A chronological
  event log records operator actions, scenario steps, and alarm transitions.

Controls: Start, Pause, Step, Reset, speed (0.5–4 steps per second), manual parameter
changes (validated as one configuration), inverter actions, and six predefined
scenarios: Normal Operation, Cloud Coverage, Single Inverter Trip, Multiple Inverter
Trips, PPC Curtailment, and BESS Peak Shaving.

**Conventions:** power in MW, energy in MWh, irradiance in W/m², temperature in °C,
SOC in %. Solar output and battery power are positive toward the grid, so
grid export = PPC output + battery power. The battery charges only from plant output.

**Determinism:** there is no random number generation. The clock starts at a fixed
time, and wall-clock time is converted to whole 5-minute steps. Each conversion consumes
the time it uses, so Streamlit reruns cannot advance the clock twice.

**Modules:** `sim_engine.py` (shared state, clock, actions, scenarios), `sim_solar.py`,
`sim_inverters.py`, `sim_ppc.py`, `sim_bess.py`, `sim_alarms.py`, and `sim_page.py`
(presentation only).

**Limitations:** this is a simplified model, not a validated digital twin or a
production power-system model. Irradiance is a half-sine shape with a single cloud
factor. Module temperature is an input, not a thermal model. Losses are one lumped
performance-ratio factor. Inverters share DC power equally. In the Simulation Center,
battery degradation, reactive power, grid frequency and tariffs are not modelled (the
separate BESS operations page does include a degradation projection). The starting
battery charge applies on reset or scenario load, not during a run.

## Tests

```bash
pip install pytest
python -m pytest -q
```

## Limits

- Control commands on the PPC page are simulated and are never sent to plant equipment.
- OPC UA support uses anonymous or username/password login only; certificate
  security is not configured.
- Tariffs, capex, O&M and other finance inputs are placeholders.

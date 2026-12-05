# Solar Operations Control Center
https://solar-operations-monitoring-dashboard.streamlit.app/


A Streamlit dashboard for a simulated Philippine solar portfolio: plant status,
performance, weather, BESS, PPC control, inverters, alarms, equipment and
single-line diagrams, and reports.

## Run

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

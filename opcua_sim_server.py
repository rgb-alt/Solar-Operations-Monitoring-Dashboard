"""Local OPC UA test server for opcua_config.json.

Publishes the simulated plant values (solar_data.portfolio_snapshot) under the
node IDs the dashboard expects. Run it in a separate terminal:

    python opcua_sim_server.py

then set "enabled": true in opcua_config.json and start the dashboard.
Values are read-only to clients and bound to localhost by default.
"""

import asyncio

from asyncua import Server, ua

import solar_data as sd

ENDPOINT = "opc.tcp://localhost:4850/solar/"
NAMESPACE_URI = "urn:solar:simulator"
UPDATE_S = 5
FOLDER_NAMES = {"Central Operations Center": "Central", "Remote Plant A": "RemoteA", "Remote Plant B": "RemoteB"}


async def main() -> None:
    server = Server()
    await server.init()
    server.set_endpoint(ENDPOINT)
    server.set_server_name("Solar simulator (test)")
    idx = await server.register_namespace(NAMESPACE_URI)
    objects = server.get_objects_node()
    sites = await objects.add_folder(ua.NodeId("Sites", idx), "Sites")

    variables: dict[str, dict[str, ua.Node]] = {}
    for site, short in FOLDER_NAMES.items():
        folder = await sites.add_folder(ua.NodeId(f"Sites/{short}", idx), short)
        variables[site] = {
            "output_mw": await folder.add_variable(ua.NodeId(f"Sites/{short}/OutputMW", idx), "OutputMW", 0.0, varianttype=ua.VariantType.Double),
            "availability_pct": await folder.add_variable(ua.NodeId(f"Sites/{short}/AvailabilityPct", idx), "AvailabilityPct", 0.0, varianttype=ua.VariantType.Double),
            "comm_ok": await folder.add_variable(ua.NodeId(f"Sites/{short}/CommOK", idx), "CommOK", True, varianttype=ua.VariantType.Boolean),
        }

    print(f"OPC UA simulator running at {ENDPOINT} (Ctrl+C to stop)")
    async with server:
        while True:
            snap = sd.portfolio_snapshot()
            for _, row in snap.iterrows():
                nodes = variables.get(row["Site"])
                if not nodes:
                    continue
                await nodes["output_mw"].write_value(float(row["Output (MW)"]))
                await nodes["availability_pct"].write_value(float(row["Availability (%)"]))
                await nodes["comm_ok"].write_value(row["Status"] != "Offline")
            await asyncio.sleep(UPDATE_S)


if __name__ == "__main__":
    asyncio.run(main())


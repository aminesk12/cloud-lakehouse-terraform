"""Where the raw data comes from: the live Vélib' feed, or a synthetic one."""
import json
from datetime import datetime

import requests

BASE = "https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole"
FEEDS = ("station_information", "station_status")


def live() -> dict[str, str]:
    """Raw text, exactly as received."""
    result = {}
    for feed in FEEDS:
        r = requests.get(f"{BASE}/{feed}.json", timeout=30)
        r.raise_for_status()
        if not r.json().get("data", {}).get("stations"):
            raise ValueError(f"{feed}: no stations in the answer")
        result[feed] = r.text
    return result


def synthetic(run_at: datetime, broken: bool = False) -> dict[str, str]:
    """40 invented stations with a known answer, for demos and tests.

    Stations SIM-0, 10, 20, 30 are always empty; SIM-1, 11, 21, 31 are always
    full; the others hold 10 bikes (4 electric) out of 20, 12 in the second
    half of each hour. `broken` simulates an outage: only 10 stations answer.
    """
    count = 10 if broken else 40
    info, status = [], []
    for n in range(count):
        bikes = {0: 0, 1: 20}.get(n % 10, 12 if run_at.minute >= 30 else 10)
        electric = min(4, bikes)
        info.append({"station_id": f"SIM-{n}", "stationCode": str(n), "name": f"Simulated {n}",
                     "lat": 48.85, "lon": 2.35, "capacity": 20})
        status.append({"station_id": f"SIM-{n}", "num_bikes_available": bikes,
                       "num_bikes_available_types": [{"mechanical": bikes - electric}, {"ebike": electric}],
                       "num_docks_available": 20 - bikes, "is_installed": 1, "is_renting": 1,
                       "last_reported": int(run_at.timestamp()) - 60})
    return {"station_information": json.dumps({"data": {"stations": info}}),
            "station_status": json.dumps({"data": {"stations": status}})}

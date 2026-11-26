#!/usr/bin/env python3
"""Extract the largest faithful public SMAT2022-LVHM_E layout (FULL).

This does not destroy data/reduced/ (SMAT2022-LVHM_E-R6).

Source: the only public workbook in data/SMAT2022,
General Data/dataset 4/SMAT_2022_Model_Data_-_LVHM_E.xlsx

The workbook has 500 OHTs, not 1000. This extract keeps every intra-bay
(A1–A20, B1–B20), all three spines (InterBay1/2/3), all process and
stocker EQPPorts, and every source vehicle. Track buffers are omitted
as in R6. No vehicles are invented for bays that have none in the
workbook (A19, A20, B19, B20).

No all-pairs shortest-path cache is written here; that step is memory
heavy (2858 nodes) and is left to a larger machine or to lazy Dijkstra.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
XLSX = ROOT / "data/SMAT2022/General Data/dataset 4/SMAT_2022_Model_Data_-_LVHM_E.xlsx"
OUT = ROOT / "data/lvhm_e_full"
REPO_COMMIT = "a6df7fef99745fa49cf347306abaeb4b19002169"


def euclid(x1, y1, x2, y2) -> float:
    return math.hypot(x1 - x2, y1 - y2)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    bay = pd.read_excel(XLSX, sheet_name="Bay")
    rail = pd.read_excel(XLSX, sheet_name="Rail")
    addr = pd.read_excel(XLSX, sheet_name="Address")
    eqp = pd.read_excel(XLSX, sheet_name="Equipment")
    port = pd.read_excel(XLSX, sheet_name="Port")
    ptype = pd.read_excel(XLSX, sheet_name="PortType")
    veh = pd.read_excel(XLSX, sheet_name="Vehicle")
    vtype = pd.read_excel(XLSX, sheet_name="VehicleType")

    intra = sorted(bay.loc[bay["TYPE"] == "INTRABAY", "NAME"].astype(str))
    spines = sorted(bay.loc[bay["TYPE"] == "INTERBAY", "NAME"].astype(str))
    keep_bays = intra + spines

    xy = addr.set_index("NAME")[["POSITION_X", "POSITION_Y"]]
    rail = rail.copy()
    rail["LENGTH_MM"] = [
        euclid(
            xy.loc[r.FROM_NODE, "POSITION_X"],
            xy.loc[r.FROM_NODE, "POSITION_Y"],
            xy.loc[r.TO_NODE, "POSITION_X"],
            xy.loc[r.TO_NODE, "POSITION_Y"],
        )
        if r.FROM_NODE in xy.index and r.TO_NODE in xy.index
        else float("nan")
        for r in rail.itertuples()
    ]

    rails_keep = rail[rail["BAY_NAME"].isin(keep_bays)].copy()
    nodes_used = set(rails_keep["FROM_NODE"]).union(rails_keep["TO_NODE"])
    nodes_keep = addr[addr["NAME"].isin(nodes_used)].copy()
    bays_keep = bay[bay["NAME"].isin(keep_bays)].copy()
    eqp_keep = eqp.copy()  # includes COMMIT/COMPLETE on InterBay1/3
    eqp_names = set(eqp_keep["NAME"].astype(str))

    port = port.copy()
    eqp_ports = port[
        (port["PORT_TYPE"] == "EQPPort")
        & (port["EQP_NAME"].astype(str).isin(eqp_names))
        & port["RAILLINE_NAME"].isin(rails_keep["NAME"])
    ].copy()
    io_ports = port[
        port["PORT_TYPE"].isin(["COMMIT", "COMPLETE"])
        & port["RAILLINE_NAME"].isin(rails_keep["NAME"])
    ].copy()
    ports_keep = pd.concat([eqp_ports, io_ports], ignore_index=True)

    veh = veh.copy()
    veh["BAY"] = veh["RAILLINE_NAME"].map(rail.set_index("NAME")["BAY_NAME"])
    if veh["BAY"].isna().any():
        missing = veh.loc[veh["BAY"].isna(), "NAME"].tolist()
        raise SystemExit(f"Unmapped initial rails for vehicles: {missing}")
    veh_keep = veh.copy()
    missing_rails = veh_keep.loc[~veh_keep["RAILLINE_NAME"].isin(rails_keep["NAME"]), "NAME"]
    if len(missing_rails):
        raise SystemExit(f"Initial rails dropped for vehicles: {list(missing_rails)}")

    nodes_keep.to_csv(OUT / "nodes.csv", index=False)
    rails_keep.to_csv(OUT / "rails.csv", index=False)
    bays_keep.to_csv(OUT / "bays.csv", index=False)
    eqp_keep.to_csv(OUT / "equipment.csv", index=False)
    ports_keep.to_csv(OUT / "ports.csv", index=False)
    veh_keep.to_csv(OUT / "vehicles.csv", index=False)
    vtype.to_csv(OUT / "vehicle_types.csv", index=False)
    ptype.to_csv(OUT / "port_types.csv", index=False)

    und = {}
    for r in rails_keep.itertuples():
        und.setdefault(r.FROM_NODE, set()).add(r.TO_NODE)
        und.setdefault(r.TO_NODE, set()).add(r.FROM_NODE)
    seen = set()
    stack = [next(iter(und))]
    while stack:
        u = stack.pop()
        if u in seen:
            continue
        seen.add(u)
        stack.extend(und[u] - seen)
    weakly = len(seen) == len(und)

    port_by_type = ports_keep["PORT_TYPE"].value_counts().to_dict()
    eqp_by_bay = eqp_keep.groupby("BAY").size().to_dict()
    stk_by_bay = (
        eqp_keep[eqp_keep["TOOL_GROUP"] == "STOCKER"].groupby("BAY").size().to_dict()
    )
    veh_by_bay = veh_keep.groupby("BAY").size().to_dict()
    rails_by_bay = rails_keep.groupby("BAY_NAME").size().to_dict()
    intra_no_vehicles = [b for b in intra if veh_by_bay.get(b, 0) == 0]

    manifest = {
        "instance_name": "SMAT2022-LVHM_E-FULL",
        "source_repo": "https://github.com/kwoo-lee/SMAT2022",
        "source_commit": REPO_COMMIT,
        "source_excel": str(XLSX.relative_to(ROOT)),
        "source_model": "dataset 4 / LVHM_E (the only model file present in the public repo)",
        "intra_bays": intra,
        "spines": spines,
        "scaling_rule": (
            "All intra-bays, all three InterBay spines, and every Vehicle row "
            "in the public LVHM_E workbook. Fleet size is the workbook count "
            "(500), not a scaled or invented 1000-OHT fab. Bays with zero "
            "source vehicles are kept as layout but are not given invented OHTs."
        ),
        "counts": {
            "nodes": int(len(nodes_keep)),
            "rails": int(len(rails_keep)),
            "rails_by_bay": {k: int(v) for k, v in rails_by_bay.items()},
            "equipment": int(len(eqp_keep)),
            "equipment_by_bay": {k: int(v) for k, v in eqp_by_bay.items()},
            "stockers_by_bay": {k: int(v) for k, v in stk_by_bay.items()},
            "ports": int(len(ports_keep)),
            "ports_by_type": {k: int(v) for k, v in port_by_type.items()},
            "vehicles": int(len(veh_keep)),
            "vehicles_by_home_bay": {k: int(v) for k, v in veh_by_bay.items()},
            "intra_bays_with_zero_source_vehicles": intra_no_vehicles,
        },
        "graph_weakly_connected": weakly,
        "units": {
            "coordinates": "millimetres (VehicleType MAX_SPEED documented as mm/s)",
            "vehicle_max_speed_mm_s": int(vtype.iloc[0]["MAX_SPEED"]),
            "vehicle_acceleration_mm_s2": int(vtype.iloc[0]["ACCELERATION"]),
            "vehicle_deceleration_mm_s2": int(vtype.iloc[0]["DECELERATION"]),
            "vehicle_size_mm": int(vtype.iloc[0]["SIZE"]),
            "min_distance_mm": int(vtype.iloc[0]["MIN_DISTANCE"]),
        },
        "omitted_from_source_file": {
            "track_buffers": "All LSTB/RSTB/UTB ports (same omission as R6).",
            "sp_cache": "No all-pairs shortest-path pickle is written; use lazy Dijkstra or build the cache on a machine with more RAM.",
        },
        "does_not_claim": (
            "This is the largest faithful extract of the public LVHM_E workbook. "
            "It is not a 1000-OHT fab; the workbook contains 500 vehicles."
        ),
        "repo_gaps": [
            "Only dataset 4 (LVHM_E) Excel is in the public GitHub repository.",
            "SMT2020 process, route, and release tables are not in the repository.",
            "Pinokio_Demo.exe / PinokioGuide named in README.md are not in the repository.",
        ],
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({
        "instance": manifest["instance_name"],
        "nodes": manifest["counts"]["nodes"],
        "rails": manifest["counts"]["rails"],
        "equipment": manifest["counts"]["equipment"],
        "ports": manifest["counts"]["ports"],
        "ports_by_type": manifest["counts"]["ports_by_type"],
        "vehicles": manifest["counts"]["vehicles"],
        "intra_bays": len(intra),
        "spines": spines,
        "zero_vehicle_bays": intra_no_vehicles,
        "weakly_connected": weakly,
        "out": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()

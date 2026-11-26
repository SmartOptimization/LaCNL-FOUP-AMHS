#!/usr/bin/env python3
"""Extract a reduced SMAT2022-LVHM_E layout for the CSCWD 2027 bay-lending study.

Source: data/SMAT2022 (git clone of https://github.com/kwoo-lee/SMAT2022),
Excel: General Data/dataset 4/SMAT_2022_Model_Data_-_LVHM_E.xlsx
The public repo (inspected 2026-11-11) contains only this dataset-4 workbook,
not the other three models, not SMT2020 process tables, and not Pinokio.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
XLSX = ROOT / "data/SMAT2022/General Data/dataset 4/SMAT_2022_Model_Data_-_LVHM_E.xlsx"
OUT = ROOT / "data/reduced"
REPO_COMMIT = "a6df7fef99745fa49cf347306abaeb4b19002169"

INTRA_BAYS = ["A1", "A2", "A3", "B1", "B2", "B3"]
SPINE = "InterBay2"
KEEP_BAYS = INTRA_BAYS + [SPINE]
VEHICLES_PER_BAY = 5  # 30 OHTs total; original has 15 on most of these bays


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

    rails_keep = rail[rail["BAY_NAME"].isin(KEEP_BAYS)].copy()
    nodes_used = set(rails_keep["FROM_NODE"]).union(rails_keep["TO_NODE"])
    nodes_keep = addr[addr["NAME"].isin(nodes_used)].copy()

    bays_keep = bay[bay["NAME"].isin(KEEP_BAYS)].copy()
    eqp_keep = eqp[eqp["BAY"].isin(INTRA_BAYS)].copy()  # no process tools sit on InterBay2
    eqp_names = set(eqp_keep["NAME"].astype(str))

    rail_by_name = rails_keep.set_index("NAME")
    port = port.copy()
    port["ON_REDUCED_RAIL"] = port["RAILLINE_NAME"].isin(rail_by_name.index)

    # Keep all equipment / stocker ports whose equipment is in the six intra-bays
    # and that dock on a retained rail. Track buffers (LSTB/RSTB/UTB) are numerous
    # (148 of each type per intra-bay in the source file); we keep only those
    # whose rail is in the six intra-bays and that sit on a rail that also
    # hosts an equipment port, as a small junction-buffer set, plus any buffer
    # on a rail incident to a node shared with InterBay2.
    node_bays = {}
    for r in rail.itertuples():
        node_bays.setdefault(r.FROM_NODE, set()).add(r.BAY_NAME)
        node_bays.setdefault(r.TO_NODE, set()).add(r.BAY_NAME)
    junction_nodes = {
        n
        for n, bs in node_bays.items()
        if SPINE in bs and (set(INTRA_BAYS) & bs)
    }
    junction_rails = set(
        rails_keep.loc[
            rails_keep["FROM_NODE"].isin(junction_nodes)
            | rails_keep["TO_NODE"].isin(junction_nodes),
            "NAME",
        ]
    )

    eqp_ports = port[
        (port["PORT_TYPE"] == "EQPPort")
        & (port["EQP_NAME"].astype(str).isin(eqp_names))
        & port["ON_REDUCED_RAIL"]
    ].copy()
    buffer_ports = port[
        port["PORT_TYPE"].isin(["LSTB", "RSTB", "UTB"])
        & port["RAILLINE_NAME"].isin(junction_rails)
        & port["RAILLINE_NAME"].isin(
            rails_keep.loc[rails_keep["BAY_NAME"].isin(INTRA_BAYS), "NAME"]
        )
    ].copy()
    ports_keep = pd.concat([eqp_ports, buffer_ports], ignore_index=True)

    # Vehicles: first VEHICLES_PER_BAY source vehicles whose initial rail is in each intra-bay.
    veh = veh.copy()
    veh["BAY"] = veh["RAILLINE_NAME"].map(rail.set_index("NAME")["BAY_NAME"])
    picked = []
    for b in INTRA_BAYS:
        sub = veh[veh["BAY"] == b].sort_values("NAME")
        if len(sub) < VEHICLES_PER_BAY:
            raise SystemExit(f"Bay {b} has only {len(sub)} source vehicles")
        picked.append(sub.head(VEHICLES_PER_BAY))
    veh_keep = pd.concat(picked, ignore_index=True)
    # keep only vehicles whose initial rail survived (all should)
    missing = veh_keep.loc[~veh_keep["RAILLINE_NAME"].isin(rails_keep["NAME"]), "NAME"]
    if len(missing):
        raise SystemExit(f"Initial rails dropped for vehicles: {list(missing)}")

    nodes_keep.to_csv(OUT / "nodes.csv", index=False)
    rails_keep.to_csv(OUT / "rails.csv", index=False)
    bays_keep.to_csv(OUT / "bays.csv", index=False)
    eqp_keep.to_csv(OUT / "equipment.csv", index=False)
    ports_keep.to_csv(OUT / "ports.csv", index=False)
    veh_keep.to_csv(OUT / "vehicles.csv", index=False)
    vtype.to_csv(OUT / "vehicle_types.csv", index=False)
    ptype.to_csv(OUT / "port_types.csv", index=False)

    # connectivity sanity
    adj = {}
    for r in rails_keep.itertuples():
        adj.setdefault(r.FROM_NODE, []).append(r.TO_NODE)
    # weak connectivity via undirected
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

    manifest = {
        "source_repo": "https://github.com/kwoo-lee/SMAT2022",
        "source_commit": REPO_COMMIT,
        "source_excel": str(XLSX.relative_to(ROOT)),
        "source_model": "dataset 4 / LVHM_E (the only model file present in the public repo on 2026-11-11)",
        "intra_bays": INTRA_BAYS,
        "spine": SPINE,
        "vehicles_per_intra_bay": VEHICLES_PER_BAY,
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
        },
        "graph_weakly_connected": weakly,
        "units": {
            "coordinates": "millimetres (inferred from VehicleType MAX_SPEED documented as mm/s and node spans of ~62.5e3 mm intra-bay / ~300e3 mm interbay)",
            "vehicle_max_speed_mm_s": int(vtype.iloc[0]["MAX_SPEED"]),
            "vehicle_acceleration_mm_s2": int(vtype.iloc[0]["ACCELERATION"]),
            "vehicle_deceleration_mm_s2": int(vtype.iloc[0]["DECELERATION"]),
            "vehicle_size_mm": int(vtype.iloc[0]["SIZE"]),
            "min_distance_mm": int(vtype.iloc[0]["MIN_DISTANCE"]),
        },
        "omitted_from_source_file": {
            "intra_bays": [b for b in sorted(bay.loc[bay["TYPE"] == "INTRABAY", "NAME"]) if b not in INTRA_BAYS],
            "interbays": ["InterBay1", "InterBay3"],
            "track_buffers": "LSTB/RSTB/UTB not on a junction rail of a kept intra-bay",
            "vehicles": "remaining source vehicles in the six bays, and all vehicles in other bays",
        },
        "repo_gaps": [
            "Only dataset 4 (LVHM_E) Excel is in the GitHub repository; HVLM, LVHM, and HVLM_E workbooks named in README.md are absent.",
            "SMT2020 process, route, and release tables are not in the repository.",
            "Pinokio_Demo.exe / PinokioGuide named in README.md are not in the repository.",
        ],
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest["counts"], indent=2))
    print("weakly_connected", weakly)
    print("wrote", OUT)


if __name__ == "__main__":
    main()

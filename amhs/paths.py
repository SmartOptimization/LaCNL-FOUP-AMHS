"""Shortest-path reconstruction and rail capacities for the reduced layout.

Capacities use VehicleType.SIZE and MIN_DISTANCE from the SMAT2022 workbook
(784 mm and 125 mm). A rail of length L holds max(1, floor(L / (SIZE+MIN_DISTANCE)))
vehicles.
"""
from __future__ import annotations

import math

# Workbook VehicleType values (OHTV0).
VEHICLE_SIZE_MM = 784.0
VEHICLE_MIN_DISTANCE_MM = 125.0
FOOTPRINT_MM = VEHICLE_SIZE_MM + VEHICLE_MIN_DISTANCE_MM


def rail_capacity(length_mm: float) -> int:
    return max(1, int(length_mm // FOOTPRINT_MM))


def reconstruct_node_rails(pred, src, dst):
    """Return rail names on a stored shortest path from node src to node dst.

    pred[src][v] is (predecessor_node, rail_name) or None at the source.
    Empty list if src == dst. None if unreachable.
    """
    if src == dst:
        return []
    pr = pred.get(src)
    if not pr or dst not in pr:
        return None
    rails = []
    cur = dst
    seen = set()
    while cur != src:
        if cur in seen:
            return None
        seen.add(cur)
        step = pr.get(cur)
        if step is None:
            return None
        u, name = step
        rails.append(name)
        cur = u
    rails.reverse()
    return rails


def port_segments(layout, src_port: str, dst_port: str):
    """Free-flow segments from src_port to dst_port.

    Each segment is a dict: rail, start_dist, end_dist, time (seconds).
    Times sum to the static point-to-point travel time, or the list is empty
    if the destination is unreachable.
    """
    ports, rails, pred = layout["ports"], layout["rails"], layout["pred"]
    pa, pb = ports[src_port], ports[dst_port]
    sr, dr = rails[pa["rail"]], rails[pb["rail"]]
    segs = []
    if pa["rail"] == pb["rail"] and pb["dist"] >= pa["dist"] - 1e-6:
        t = max(0.0, (pb["dist"] - pa["dist"]) / sr["speed"])
        segs.append({"rail": pa["rail"], "start": pa["dist"], "end": pb["dist"], "time": t})
        return segs
    # Remainder of the origin rail, then a node path, then the prefix of the dest rail.
    t_end = (sr["length"] - pa["dist"]) / sr["speed"]
    segs.append({"rail": pa["rail"], "start": pa["dist"], "end": sr["length"], "time": t_end})
    mid = reconstruct_node_rails(pred, sr["to"], dr["frm"])
    if mid is None:
        return []
    for rn in mid:
        r = rails[rn]
        segs.append({"rail": rn, "start": 0.0, "end": r["length"], "time": r["time"]})
    t_dst = pb["dist"] / dr["speed"]
    segs.append({"rail": pb["rail"], "start": 0.0, "end": pb["dist"], "time": t_dst})
    return segs


def segments_time(segs) -> float:
    if not segs:
        return math.inf
    return sum(s["time"] for s in segs)

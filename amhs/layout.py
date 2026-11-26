"""Load a SMAT2022 layout extract and cache static shortest-path times.

Travel times and reconstructed rail paths on the directed rail graph.

The static model uses these free-flow times only. A separate rail-capacity
queueing model (see amhs.railsim) can add blocking delay on the same paths.

Default get_layout() still reads data/reduced (SMAT2022-LVHM_E-R6) and the
existing sp_cache.pkl, so official det_sweep scripts stay reproducible.

A larger extract (data/lvhm_e_full) can be loaded with
get_layout(layout_dir=...). That graph has 2858 nodes; an eager all-pairs
Python dict would be too large for a memory-tight box, so the full extract
uses lazy Dijkstra unless a cache file already exists.
"""
from __future__ import annotations

import hashlib
import heapq
import math
import pickle
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REDUCED = ROOT / "data/reduced"
CACHE = REDUCED / "sp_cache.pkl"

# Workbook + documentation: VehicleType.MAX_SPEED is 1500 mm/s.
STRAIGHT_SPEED_MM_S = 1500.0
# Assumption: Excel has CURVE flags but no curve speed (Rail.MAX_SPEED is all 1).
CURVE_SPEED_MM_S = 1000.0

CACHE_VERSION = 2

# Official default layout (R6) is cached by resolved path.
_LAYOUTS: dict[str, dict] = {}


def load_tables(layout_dir: Path | None = None):
    import csv

    d = Path(layout_dir) if layout_dir is not None else REDUCED
    nodes = {}
    with (d / "nodes.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            nodes[row["NAME"]] = (float(row["POSITION_X"]), float(row["POSITION_Y"]))
    rails = {}
    out_edges = defaultdict(list)
    for row in csv.DictReader((d / "rails.csv").open(newline="", encoding="utf-8")):
        length = float(row["LENGTH_MM"])
        curve = int(float(row["CURVE"]))
        speed = CURVE_SPEED_MM_S if curve else STRAIGHT_SPEED_MM_S
        t = length / speed
        rails[row["NAME"]] = {
            "bay": row["BAY_NAME"],
            "frm": row["FROM_NODE"],
            "to": row["TO_NODE"],
            "length": length,
            "curve": curve,
            "speed": speed,
            "time": t,
        }
        out_edges[row["FROM_NODE"]].append((row["TO_NODE"], row["NAME"], t, length))
    ports = {}
    for row in csv.DictReader((d / "ports.csv").open(newline="", encoding="utf-8")):
        rn = row["RAILLINE_NAME"]
        if rn not in rails:
            continue
        r = rails[rn]
        ports[row["NAME"]] = {
            "type": row["PORT_TYPE"],
            "eqp": row.get("EQP_NAME") or "",
            "rail": rn,
            "bay": r["bay"],
            "dist": float(row["DISTANCE"]),
            "from": r["frm"],
            "to": r["to"],
            "speed": r["speed"],
            "is_stocker": "STOCKER" in str(row.get("EQP_NAME") or ""),
        }
    vehicles = []
    for row in csv.DictReader((d / "vehicles.csv").open(newline="", encoding="utf-8")):
        vehicles.append(
            {
                "name": row["NAME"],
                "home": row["BAY"],
                "rail": row["RAILLINE_NAME"],
                "dist": float(row["DISTANCE"]),
            }
        )
    return nodes, rails, out_edges, ports, vehicles


def _dijkstra_times_and_pred(out_edges, sources):
    result = {}
    pred = {}
    for s in sources:
        dist = {s: 0.0}
        pr = {s: None}
        pq = [(0.0, s)]
        while pq:
            d, u = heapq.heappop(pq)
            if d != dist.get(u, math.inf):
                continue
            for v, name, t, _L in out_edges.get(u, ()):
                nd = d + t
                if nd < dist.get(v, math.inf):
                    dist[v] = nd
                    pr[v] = (u, name)
                    heapq.heappush(pq, (nd, v))
        result[s] = dist
        pred[s] = pr
    return result, pred


def _cache_key(out_edges):
    h = hashlib.sha256()
    h.update(f"{STRAIGHT_SPEED_MM_S},{CURVE_SPEED_MM_S}".encode())
    for u in sorted(out_edges):
        for v, name, t, L in out_edges[u]:
            h.update(f"{u}|{v}|{name}|{t:.6f}|{L:.3f};".encode())
    return h.hexdigest()


class LazyShortestPaths:
    """On-demand Dijkstra with the same sp[src][dst] / .get semantics as the eager map."""

    def __init__(self, out_edges):
        self.out_edges = out_edges
        self._sp: dict = {}
        self._pred: dict = {}

    def _ensure(self, src: str) -> None:
        if src in self._sp:
            return
        sp, pred = _dijkstra_times_and_pred(self.out_edges, [src])
        self._sp[src] = sp[src]
        self._pred[src] = pred[src]

    def __getitem__(self, src: str):
        self._ensure(src)
        return self._sp[src]

    def __contains__(self, src: object) -> bool:
        return isinstance(src, str)

    def get(self, src: str, default=None):
        if src in self:
            return self[src]
        return default


class LazyPredecessors:
    def __init__(self, dist_map: LazyShortestPaths):
        self._dist_map = dist_map

    def __getitem__(self, src: str):
        self._dist_map._ensure(src)
        return self._dist_map._pred[src]

    def __contains__(self, src: object) -> bool:
        return src in self._dist_map

    def get(self, src: str, default=None):
        if src in self:
            return self[src]
        return default


def shortest_paths(out_edges, cache_path: Path | None = None, *, write_cache: bool | None = None):
    """Load or build all-pairs times. Official R6 default writes/loads data/reduced/sp_cache.pkl."""
    cache_path = Path(cache_path) if cache_path is not None else CACHE
    if write_cache is None:
        write_cache = cache_path.resolve() == CACHE.resolve()
    key = _cache_key(out_edges)
    if cache_path.exists():
        try:
            blob = pickle.loads(cache_path.read_bytes())
            if blob.get("key") == key and blob.get("version") == CACHE_VERSION and "pred" in blob:
                return blob["sp"], blob["pred"]
        except Exception:
            pass
    sources = set(out_edges) | {v for lst in out_edges.values() for v, *_ in lst}
    sp, pred = _dijkstra_times_and_pred(out_edges, sources)
    if write_cache:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(
            pickle.dumps({"key": key, "version": CACHE_VERSION, "sp": sp, "pred": pred}, protocol=5)
        )
    return sp, pred


def point_to_point_time(sp, rails, src_rail, src_dist, dst_rail, dst_dist) -> float:
    sr, dr = rails[src_rail], rails[dst_rail]
    if src_rail == dst_rail and dst_dist >= src_dist - 1e-6:
        return max(0.0, (dst_dist - src_dist) / sr["speed"])
    to_end = (sr["length"] - src_dist) / sr["speed"]
    along_dst = dst_dist / dr["speed"]
    mid = sp[sr["to"]].get(dr["frm"], math.inf)
    return to_end + mid + along_dst


def port_time(sp, rails, ports, a, b) -> float:
    pa, pb = ports[a], ports[b]
    return point_to_point_time(sp, rails, pa["rail"], pa["dist"], pb["rail"], pb["dist"])


def get_layout(layout_dir: str | Path | None = None, *, build_sp_cache: bool | None = None) -> dict:
    """Load a layout directory.

    Default (no arguments) is data/reduced and the existing R6 cache, which is
    the official det_sweep path. Other directories default to lazy shortest
    paths unless a cache already exists on disk. This function never writes a
    new cache except for the official R6 directory when its cache is missing
    or stale.
    """
    d = Path(layout_dir) if layout_dir is not None else REDUCED
    d = d.resolve()
    key = str(d)
    if key in _LAYOUTS:
        return _LAYOUTS[key]

    nodes, rails, out_edges, ports, vehicles = load_tables(d)
    cache_path = d / "sp_cache.pkl"
    is_official_r6 = d == REDUCED.resolve()
    if build_sp_cache is None:
        build_sp_cache = is_official_r6 or cache_path.exists()

    if cache_path.exists() or (build_sp_cache and is_official_r6):
        sp, pred = shortest_paths(
            out_edges,
            cache_path=cache_path,
            write_cache=is_official_r6,
        )
        lazy = False
    else:
        sp = LazyShortestPaths(out_edges)
        pred = LazyPredecessors(sp)
        lazy = True

    layout = {
        "dir": d,
        "nodes": nodes,
        "rails": rails,
        "out_edges": out_edges,
        "ports": ports,
        "vehicles": vehicles,
        "sp": sp,
        "pred": pred,
        "lazy_sp": lazy,
    }
    _LAYOUTS[key] = layout
    return layout

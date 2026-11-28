#!/usr/bin/env python3
"""t30u review experiments. Writes only results/review_r6_* and
results/review_full_ablation_*. Never overwrites protected prefixes.
Reuses official request streams by the same seed, rate, horizon, warmup,
and layout as det_sweep (R6) and full_reprobe (FULL).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import resource
import statistics as st
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_skeleton import run_one, write_table  # noqa: E402

FORBIDDEN = (
    "det_sweep_",
    "sweep_",
    "ablation_",
    "zcu_sweep_",
    "full_phase0_",
    "full_proto_",
    "full_reprobe_",
    "full_reprobe.",
)

HORIZON = 3600.0
WARMUP = 300.0
R6_LAYOUT = ROOT / "data" / "reduced"
FULL_LAYOUT = ROOT / "data" / "lvhm_e_full"
SEEDS = [1, 2, 3, 4, 5]


def mem_available_kib() -> int:
    with open("/proc/meminfo", encoding="utf-8") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    raise RuntimeError("MemAvailable not found")


def rss_kib() -> int:
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def assert_prefix(path: Path, prefix: str) -> Path:
    name = path.name
    if not name.startswith(prefix):
        raise SystemExit(f"refusing to write {path}: prefix must start with {prefix}")
    for bad in FORBIDDEN:
        if name.startswith(bad):
            raise SystemExit(f"refusing to write protected {path}")
    return path


def flush_json(path: Path, rows: list) -> None:
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")


def run_grid(cells, prefix: str, layout_dir: Path, min_avail_kib: int) -> list:
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    raw_path = assert_prefix(out_dir / f"{prefix}_raw.json", prefix)
    meta_path = assert_prefix(out_dir / f"{prefix}_meta.json", prefix)
    log_path = assert_prefix(out_dir / f"{prefix}_memlog.tsv", prefix)
    rows = []
    if raw_path.exists():
        rows = json.loads(raw_path.read_text())
    done = {
        (r["policy"], r["travel_mode"], float(r["rate_per_min"]), int(r["seed"]))
        for r in rows
    }
    t0 = time.perf_counter()
    n_todo = sum(1 for c in cells if c not in done)
    print(f"{prefix}: {len(done)} already done, {n_todo} to run, {len(cells)} total", flush=True)
    with log_path.open("a", encoding="utf-8") as log:
        if log_path.stat().st_size == 0:
            log.write("event\ttravel\trate\tseed\tpolicy\twall_s\trss_kib\tavail_kib\n")
        for i, (pol, travel, rate, seed) in enumerate(cells, 1):
            key = (pol, travel, float(rate), int(seed))
            if key in done:
                continue
            avail = mem_available_kib()
            if avail < min_avail_kib:
                raise SystemExit(f"abort: MemAvailable {avail} KiB < {min_avail_kib}")
            print(
                f"  [{i}/{len(cells)}] {travel} rate={rate} seed={seed} {pol} avail={avail}",
                flush=True,
            )
            row = run_one(
                pol,
                HORIZON,
                WARMUP,
                float(rate),
                int(seed),
                travel_mode=travel,
                layout_dir=str(layout_dir),
            )
            rows.append(row)
            done.add(key)
            flush_json(raw_path, rows)
            log.write(
                f"done\t{travel}\t{rate}\t{seed}\t{pol}\t{row['wall_s']:.4f}\t"
                f"{rss_kib()}\t{mem_available_kib()}\n"
            )
            log.flush()
            print(
                f"    pickup={row['mean_pickup_s']:.3f} unfin={row['n_unfinished_in_window']} "
                f"loans={row['loan_count']} wall={row['wall_s']:.2f}s",
                flush=True,
            )
    meta = {
        "prefix": prefix,
        "layout_dir": str(layout_dir),
        "horizon_s": HORIZON,
        "warmup_s": WARMUP,
        "n_cells_written": len(rows),
        "elapsed_s": time.perf_counter() - t0,
        "raw_sha256": sha256(raw_path) if raw_path.exists() else None,
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"wrote {raw_path} n={len(rows)} sha={meta['raw_sha256']}", flush=True)
    return rows


def cmd_check(args):
    """One-cell consistency check vs det_sweep / full_reprobe. Writes nothing protected."""
    from copy import copy

    det = json.loads((ROOT / "results" / "det_sweep_raw.json").read_text())
    want = next(
        r
        for r in det
        if r["policy"] == "lend_lookahead"
        and r["travel_mode"] == "static"
        and float(r["rate_per_min"]) == 10
        and int(r["seed"]) == 1
    )
    got = run_one(
        "lend_lookahead",
        HORIZON,
        WARMUP,
        10.0,
        1,
        travel_mode="static",
        layout_dir=str(R6_LAYOUT),
    )
    d = got["mean_pickup_s"] - want["mean_pickup_s"]
    print(
        f"R6 lend_lookahead static rate10 seed1: "
        f"new={got['mean_pickup_s']:.12f} official={want['mean_pickup_s']:.12f} "
        f"delta={d:.3e} loans {got['loan_count']} vs {want['loan_count']}"
    )
    if abs(d) > 1e-9 or got["loan_count"] != want["loan_count"]:
        raise SystemExit("consistency check FAILED")
    print("consistency check OK")


def cmd_r6(args):
    rates = [int(x) for x in args.rates.split(",") if x.strip()]
    policies = [x.strip() for x in args.policies.split(",") if x.strip()]
    travels = [x.strip() for x in args.travels.split(",") if x.strip()]
    cells = [
        (pol, travel, rate, seed)
        for travel in travels
        for rate in rates
        for seed in SEEDS
        for pol in policies
    ]
    run_grid(cells, "review_r6", R6_LAYOUT, args.min_avail_kib)


def cmd_full(args):
    rates = [int(x) for x in args.rates.split(",") if x.strip()]
    policies = [x.strip() for x in args.policies.split(",") if x.strip()]
    cells = [
        (pol, "static", rate, seed)
        for rate in rates
        for seed in SEEDS
        for pol in policies
    ]
    run_grid(cells, "review_full_ablation", FULL_LAYOUT, args.min_avail_kib)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p0 = sub.add_parser("check")
    p0.set_defaults(func=cmd_check)
    p1 = sub.add_parser("r6")
    p1.add_argument("--rates", default="8,10,12")
    p1.add_argument(
        "--policies", default="lend_demand,lend_demand_rigid,lend_demand_nf"
    )
    p1.add_argument("--travels", default="static,rail_capacity")
    p1.add_argument("--min-avail-kib", type=int, default=int(1.5 * 1024 * 1024))
    p1.set_defaults(func=cmd_r6)
    p2 = sub.add_parser("full")
    p2.add_argument("--rates", default="60,80,100")
    p2.add_argument("--policies", default="lend_demand_rigid,lend_demand_nf")
    p2.add_argument("--min-avail-kib", type=int, default=int(1.5 * 1024 * 1024))
    p2.set_defaults(func=cmd_full)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

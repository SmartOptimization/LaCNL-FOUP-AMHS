#!/usr/bin/env python3
"""Tiny hold-and-wait ZCU smoke test. Not a paper result. Not a 5x5 sweep.

Writes only results/zcu_smoke.json and results/zcu_smoke.tsv.
Does not touch sweep_*.json/tsv or obsolete_v1/.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_skeleton import run_one, write_table  # noqa: E402

POLICY = "lend_lookahead"
SEED = 1
RATE = 10.0
HORIZON = 3600.0
WARMUP = 300.0
MIN_AVAIL_GB = 2.0
OUT_PREFIX = "zcu_smoke"


def available_gb() -> float:
    # MemAvailable from /proc/meminfo, kB
    info = {}
    with open("/proc/meminfo", encoding="utf-8") as f:
        for line in f:
            k, _, rest = line.partition(":")
            info[k] = rest.strip()
    kb = info.get("MemAvailable") or info.get("MemFree")
    return float(kb.split()[0]) / (1024.0 * 1024.0)


def main():
    avail = available_gb()
    print(f"MemAvailable={avail:.2f} GiB", flush=True)
    if avail < MIN_AVAIL_GB:
        print(f"SKIP smoke: available RAM {avail:.2f} GiB < {MIN_AVAIL_GB} GiB")
        raise SystemExit(3)
    rows = []
    for mode in ("rail_capacity", "zcu"):
        print(f"\n--- {mode} policy={POLICY} rate={RATE} seed={SEED} ---", flush=True)
        t0 = time.perf_counter()
        row = run_one(POLICY, HORIZON, WARMUP, RATE, SEED, travel_mode=mode)
        print(f"finished {mode} wall={time.perf_counter()-t0:.3f}s", flush=True)
        rows.append(row)
        for k in (
            "policy",
            "travel_mode",
            "travel_model",
            "n_requests_in_window",
            "n_completed_after_warmup",
            "n_unfinished_in_window",
            "mean_pickup_s",
            "mean_delivery_s",
            "mean_block_wait_s",
            "n_rail_waits",
            "total_block_s",
            "loan_count",
            "return_violations",
            "n_cycle_guard",
            "cycle_guard_wait_s",
            "n_hold_while_wait",
            "n_early_release_violations",
            "n_double_hold_violations",
            "zcu_invariants_ok",
            "filled_cycle_at_start",
            "deadlock",
            "deadlock_detail",
            "wall_s",
        ):
            print(f"  {k}: {row.get(k)}", flush=True)
    out_dir = ROOT / "results"
    out_json = out_dir / f"{OUT_PREFIX}.json"
    out_tsv = out_dir / f"{OUT_PREFIX}.tsv"
    # Refuse to clobber sweep/ablation files if the prefix is ever changed badly.
    forbidden = ("sweep_", "ablation_")
    for path in (out_json, out_tsv):
        if path.name.startswith(forbidden):
            raise SystemExit(f"refusing to write {path}")
    out_json.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    write_table(
        rows,
        out_tsv,
        [
            "policy",
            "travel_mode",
            "rate_per_min",
            "seed",
            "n_requests_in_window",
            "n_completed_after_warmup",
            "n_unfinished_in_window",
            "mean_pickup_s",
            "mean_delivery_s",
            "mean_block_wait_s",
            "n_rail_waits",
            "loan_count",
            "return_violations",
            "n_cycle_guard",
            "cycle_guard_wait_s",
            "n_hold_while_wait",
            "n_early_release_violations",
            "deadlock",
            "wall_s",
        ],
    )
    print("\nwrote", out_json)
    print("wrote", out_tsv)
    if any(r.get("deadlock") for r in rows):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

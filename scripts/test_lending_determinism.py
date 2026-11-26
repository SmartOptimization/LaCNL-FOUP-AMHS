#!/usr/bin/env python3
"""Smoke check: lend_lookahead pickup and loan counts are hash-seed invariant.

Runs the same stream (rate 10, seed 1, horizon 3600, warmup 300) in two
child processes with different PYTHONHASHSEED values. If pickup or loan
counts differ, exit 1 and do not proceed to a full sweep.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "bin" / "python"
CHILD = r"""
import json, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1] if False else Path(sys.argv[1])
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "scripts"))
from run_skeleton import run_one
policy = sys.argv[2]
horizon = float(sys.argv[3])
warmup = float(sys.argv[4])
rate = float(sys.argv[5])
seed = int(sys.argv[6])
travel = sys.argv[7]
row = run_one(policy, horizon, warmup, rate, seed, travel_mode=travel)
keep = (
    "policy", "travel_mode", "mean_pickup_s", "loan_count",
    "n_completed_after_warmup", "n_unfinished_in_window",
    "return_violations", "mean_delivery_s", "n_rail_waits",
    "mean_block_wait_s", "n_cycle_guard", "deadlock",
)
print(json.dumps({k: row[k] for k in keep}))
"""


def run_child(hashseed: str, travel: str, policy: str, horizon: float, warmup: float, rate: float, seed: int) -> dict:
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = hashseed
    proc = subprocess.run(
        [
            str(PY),
            "-c",
            CHILD,
            str(ROOT),
            policy,
            str(horizon),
            str(warmup),
            str(rate),
            str(seed),
            travel,
        ],
        cwd=str(ROOT),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    # Last line is the JSON payload; child may print deadlock lines to stdout.
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    if not lines:
        raise RuntimeError(f"no JSON from hashseed={hashseed} travel={travel}: {proc.stdout!r} {proc.stderr!r}")
    return json.loads(lines[-1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--travels", default="static,rail_capacity,zcu")
    ap.add_argument("--policy", default="lend_lookahead")
    ap.add_argument("--rate", type=float, default=10.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--horizon", type=float, default=3600.0)
    ap.add_argument("--warmup", type=float, default=300.0)
    ap.add_argument("--hashseeds", default="0,1")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    travels = [t.strip() for t in args.travels.split(",") if t.strip()]
    seeds = [s.strip() for s in args.hashseeds.split(",") if s.strip()]
    if len(seeds) < 2:
        print("need at least two PYTHONHASHSEED values", file=sys.stderr)
        return 2

    report = {
        "policy": args.policy,
        "rate_per_min": args.rate,
        "seed": args.seed,
        "horizon_s": args.horizon,
        "warmup_s": args.warmup,
        "hashseeds": seeds,
        "travels": travels,
        "cells": [],
        "ok": True,
        "mismatches": [],
    }
    compare_keys = ("mean_pickup_s", "loan_count", "n_completed_after_warmup", "return_violations", "deadlock")
    for travel in travels:
        rows = {}
        for hs in seeds:
            row = run_child(hs, travel, args.policy, args.horizon, args.warmup, args.rate, args.seed)
            rows[hs] = row
            print(
                f"PYTHONHASHSEED={hs} travel={travel} "
                f"pickup={row['mean_pickup_s']:.10f} loans={row['loan_count']} "
                f"done={row['n_completed_after_warmup']}",
                flush=True,
            )
        base = rows[seeds[0]]
        cell = {"travel_mode": travel, "by_hashseed": rows, "match": True, "diffs": []}
        for hs in seeds[1:]:
            other = rows[hs]
            for k in compare_keys:
                if base.get(k) != other.get(k):
                    cell["match"] = False
                    cell["diffs"].append({"key": k, "hashseed_a": seeds[0], "a": base.get(k), "hashseed_b": hs, "b": other.get(k)})
        report["cells"].append(cell)
        if not cell["match"]:
            report["ok"] = False
            report["mismatches"].append(cell)
            print(f"MISMATCH travel={travel}: {cell['diffs']}", flush=True)
        else:
            print(f"OK travel={travel}: pickup and loans identical across hash seeds", flush=True)

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("wrote", out)

    if not report["ok"]:
        print("Determinism check FAILED; do not start the full rerun.", file=sys.stderr)
        return 1
    print("Determinism check PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

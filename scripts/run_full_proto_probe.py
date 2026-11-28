#!/usr/bin/env python3
"""Unofficial protocol probe. Refuses protected result prefixes.

Default FULL static seed-1 grid matches Phase 0 (horizon 3600, warmup 300,
rates 20/40/60/80/100). Do not treat output as official paper numbers.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_skeleton import run_one, write_table  # noqa: E402

PROTECTED_PREFIXES = ("det_sweep", "ablation_", "zcu_sweep", "sweep_", "full_phase0")
DEFAULT_POLICIES = "nearest_idle,lend_lookahead,lend_flex,lend_demand"


def mem_avail_kib() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1])
    return 0


def rss_kib() -> int:
    # VmRSS in kB
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=float, default=3600.0)
    ap.add_argument("--warmup", type=float, default=300.0)
    ap.add_argument("--rates", default="20,40,60,80,100")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--travel", default="static")
    ap.add_argument("--policies", default=DEFAULT_POLICIES)
    ap.add_argument("--layout-dir", default=str(ROOT / "data" / "lvhm_e_full"))
    ap.add_argument("--out-prefix", default="full_proto")
    ap.add_argument("--abort-rss-kib", type=int, default=8 * 1024 * 1024)
    ap.add_argument("--abort-avail-kib", type=int, default=1500 * 1024)
    args = ap.parse_args()
    prefix = Path(args.out_prefix).name
    if any(prefix.startswith(p) for p in PROTECTED_PREFIXES):
        raise SystemExit(f"refusing to write protected prefix: {prefix}")
    policies = [p.strip() for p in args.policies.split(",") if p.strip()]
    rates = [float(x) for x in args.rates.split(",") if x.strip()]
    layout_dir = args.layout_dir
    cache = Path(layout_dir) / "sp_cache.pkl"
    if Path(layout_dir).resolve() == (ROOT / "data" / "lvhm_e_full").resolve() and not cache.exists():
        raise SystemExit(f"FULL cache missing: {cache}")
    rows = []
    t0 = time.perf_counter()
    peak_rss = rss_kib()
    min_avail = mem_avail_kib()
    print(
        f"start mem_avail_kib={min_avail} rss_kib={peak_rss} cache={cache.exists()} {cache}",
        flush=True,
    )
    aborted = None
    for rate in rates:
        for pol in policies:
            avail = mem_avail_kib()
            rss = rss_kib()
            peak_rss = max(peak_rss, rss)
            min_avail = min(min_avail, avail)
            if rss >= args.abort_rss_kib or avail <= args.abort_avail_kib:
                aborted = f"memory abort before {pol} rate={rate}: rss={rss} avail={avail}"
                print(aborted, flush=True)
                break
            print(f"PROBE {pol} rate={rate} seed={args.seed} avail_kib={avail}", flush=True)
            row = run_one(
                pol,
                args.horizon,
                args.warmup,
                rate,
                args.seed,
                travel_mode=args.travel,
                layout_dir=layout_dir,
            )
            rows.append(row)
            peak_rss = max(peak_rss, rss_kib())
            min_avail = min(min_avail, mem_avail_kib())
            print(
                f"  pickup={row.get('mean_pickup_s')} unfin={row.get('n_unfinished_in_window')} "
                f"loans={row.get('loan_count')} viol={row.get('return_violations')} "
                f"wall={row.get('wall_s')} rss={peak_rss}",
                flush=True,
            )
        if aborted:
            break
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    json_path = out_dir / f"{prefix}.json"
    tsv_path = out_dir / f"{prefix}.summary.tsv"
    meta_path = out_dir / f"{prefix}.meta.json"
    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    cols = [
        "policy",
        "rate_per_min",
        "seed",
        "n_requests_in_window",
        "n_completed_after_warmup",
        "n_unfinished_in_window",
        "mean_pickup_s",
        "mean_delivery_s",
        "loan_count",
        "return_violations",
        "n_return_violation_events",
        "wall_s",
        "layout_dir",
    ]
    write_table(rows, tsv_path, cols)
    meta = {
        "unofficial": True,
        "not_paper_official": True,
        "horizon_s": args.horizon,
        "warmup_s": args.warmup,
        "seed": args.seed,
        "travel": args.travel,
        "rates": rates,
        "policies": policies,
        "layout_dir": layout_dir,
        "n_runs_finished": len(rows),
        "n_runs_planned": len(rates) * len(policies),
        "aborted": aborted,
        "wall_s": time.perf_counter() - t0,
        "peak_rss_kib": peak_rss,
        "mem_available_min_kib": min_avail,
        "cache_bytes": cache.stat().st_size if cache.exists() else None,
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("wrote", json_path)
    print("wrote", tsv_path)
    print("wrote", meta_path)
    print(tsv_path.read_text(encoding="utf-8"))
    if aborted:
        raise SystemExit(3)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Tiny unofficial protocol smoke on official R6. Not an official sweep.

Refuses to write det_sweep_* / ablation_* / zcu_sweep_* / sweep_* names.
Do not copy these numbers into the paper.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_skeleton import run_one, write_table  # noqa: E402

PROTECTED_PREFIXES = ("det_sweep", "ablation_", "zcu_sweep", "sweep_")
DEFAULT_POLICIES = "nearest_idle,nearest_idle_return,lend_lookahead,lend_flex"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=float, default=600.0)
    ap.add_argument("--warmup", type=float, default=60.0)
    ap.add_argument("--rate", type=float, default=10.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--travel", default="static")
    ap.add_argument("--policies", default=DEFAULT_POLICIES)
    ap.add_argument("--layout-dir", default=None)
    ap.add_argument("--q-weights", default=None)
    ap.add_argument("--out-prefix", default="smoke_protocol_r6")
    args = ap.parse_args()
    prefix = Path(args.out_prefix).name
    if any(prefix.startswith(p) for p in PROTECTED_PREFIXES):
        raise SystemExit(f"refusing to write protected prefix: {prefix}")
    policies = [p.strip() for p in args.policies.split(",") if p.strip()]
    rows = []
    for p in policies:
        print(f"SMOKE {p} ...", flush=True)
        row = run_one(
            p,
            args.horizon,
            args.warmup,
            args.rate,
            args.seed,
            travel_mode=args.travel,
            layout_dir=args.layout_dir,
            q_weights=args.q_weights,
        )
        rows.append(row)
        print(
            f"  pickup={row.get('mean_pickup_s')} loans={row.get('loan_count')} wall={row.get('wall_s')}",
            flush=True,
        )
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    json_path = out_dir / f"{prefix}.json"
    tsv_path = out_dir / f"{prefix}.tsv"
    import json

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
        "mean_decision_ms",
        "wall_s",
        "layout_dir",
    ]
    write_table(rows, tsv_path, cols)
    print("wrote", json_path)
    print("wrote", tsv_path)


if __name__ == "__main__":
    main()

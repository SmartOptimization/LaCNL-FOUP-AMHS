#!/usr/bin/env python3
"""Tiny unofficial trainer for the Hong-inspired Q-learning prototype.

Writes weights under results/ or a path you pass. Does not overwrite
det_sweep_* files. Numbers from this script are unofficial and must not
be written into the paper or treated as Hong et al. 2022 published results.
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

from amhs.hong2022_ql import HongQLAllocator  # noqa: E402
from run_skeleton import Simulator  # noqa: E402


PROTECTED_PREFIXES = ("det_sweep", "ablation_", "zcu_sweep", "sweep_")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", type=int, default=3)
    ap.add_argument("--horizon", type=float, default=400.0)
    ap.add_argument("--warmup", type=float, default=40.0)
    ap.add_argument("--rate", type=float, default=10.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--travel", default="static")
    ap.add_argument("--layout-dir", default=None)
    ap.add_argument("--out", default=str(ROOT / "results" / "smoke_hong2022_ql_r6_weights.json"))
    args = ap.parse_args()
    out = Path(args.out)
    if any(out.name.startswith(p) for p in PROTECTED_PREFIXES):
        raise SystemExit(f"refusing to write protected prefix: {out.name}")
    alloc = HongQLAllocator.load(None, rng_seed=args.seed, trainable=True)
    rows = []
    t0 = time.perf_counter()
    for ep in range(args.episodes):
        sim = Simulator(
            "qlearn_assign",
            args.horizon,
            args.warmup,
            args.rate,
            args.seed + ep,
            travel_mode=args.travel,
            layout_dir=args.layout_dir,
        )
        sim.hong = alloc
        alloc.trainable = True
        row = sim.run()
        rows.append(
            {
                "episode": ep,
                "seed": args.seed + ep,
                "mean_pickup_s": row.get("mean_pickup_s"),
                "n_completed_after_warmup": row.get("n_completed_after_warmup"),
                "n_updates": alloc.n_updates,
                "wall_s": row.get("wall_s") if "wall_s" in row else None,
            }
        )
        print(f"episode {ep}: pickup={row.get('mean_pickup_s')} completed={row.get('n_completed_after_warmup')} updates={alloc.n_updates}", flush=True)
    alloc.trainable = False
    alloc.dump(out)
    meta = out.with_suffix(".train.json")
    meta.write_text(
        json.dumps(
            {
                "unofficial": True,
                "not_hong2022_published_results": True,
                "episodes": args.episodes,
                "horizon": args.horizon,
                "warmup": args.warmup,
                "rate": args.rate,
                "seed0": args.seed,
                "travel": args.travel,
                "layout_dir": args.layout_dir or "data/reduced",
                "wall_s": time.perf_counter() - t0,
                "n_updates": alloc.n_updates,
                "episodes_log": rows,
                "weights_path": str(out),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("wrote", out)
    print("wrote", meta)


if __name__ == "__main__":
    main()

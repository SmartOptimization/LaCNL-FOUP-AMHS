#!/usr/bin/env python3
"""Rail-capacity congestion sweep, same demand streams as the static sweep."""
from __future__ import annotations

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_skeleton import run_one, write_table  # noqa: E402
from run_sweep import agg_rows, mean, stdev  # noqa: E402

RATES = [4, 6, 8, 10, 12]
SEEDS = [1, 2, 3, 4, 5]
POLICIES = ["nearest_idle", "no_lending", "lookahead_no_lending", "lend_lookahead"]
HORIZON = 3600.0
WARMUP = 300.0
TRAVEL = "rail_capacity"


def main():
    raw = []
    t_all = time.perf_counter()
    for rate in RATES:
        for seed in SEEDS:
            for policy in POLICIES:
                row = run_one(policy, HORIZON, WARMUP, float(rate), seed, travel_mode=TRAVEL)
                raw.append(row)
                print(
                    f"rate={rate} seed={seed} {policy:22s} "
                    f"done={row['n_completed_after_warmup']:4d} "
                    f"unfin={row['n_unfinished_in_window']:3d} "
                    f"pick={row['mean_pickup_s']:8.2f} "
                    f"del={row['mean_delivery_s']:8.2f} "
                    f"loans={row['loan_count']:3d} "
                    f"viol={row['return_violations']:3d} "
                    f"block={row['mean_block_wait_s']:7.2f} "
                    f"waits={row['n_rail_waits']:5d} "
                    f"wall={row['wall_s']:.3f}s",
                    flush=True,
                )
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "sweep_congestion_raw.json").write_text(json.dumps(raw, indent=2), encoding="utf-8")
    keys = [
        "n_completed_after_warmup",
        "n_unfinished_in_window",
        "mean_pickup_s",
        "mean_delivery_s",
        "p95_delivery_s",
        "loan_count",
        "return_violations",
        "mean_loan_overlap_wait_s",
        "n_waited_during_outbound_loan",
        "mean_block_wait_s",
        "n_rail_waits",
        "mean_decision_ms",
    ]
    summary = agg_rows(raw, keys)
    (out_dir / "sweep_congestion_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_table(
        summary,
        out_dir / "sweep_congestion_summary.tsv",
        [
            "policy",
            "rate_per_min",
            "n_seeds",
            "n_completed_after_warmup_mean",
            "n_unfinished_in_window_mean",
            "mean_pickup_s_mean",
            "mean_pickup_s_std",
            "mean_delivery_s_mean",
            "mean_delivery_s_std",
            "loan_count_mean",
            "return_violations_mean",
            "mean_block_wait_s_mean",
            "mean_block_wait_s_std",
            "n_rail_waits_mean",
        ],
    )

    # Paired contrast, same streams
    pairs = []
    by_key = {(r["policy"], r["rate_per_min"], r["seed"]): r for r in raw}
    for rate in RATES:
        for seed in SEEDS:
            ab = by_key[("lookahead_no_lending", float(rate), seed)]
            ln = by_key[("lend_lookahead", float(rate), seed)]
            nl = by_key[("no_lending", float(rate), seed)]
            niv = by_key[("nearest_idle", float(rate), seed)]
            rec = {
                "rate_per_min": rate,
                "seed": seed,
                "pickup_lend_minus_ablation_s": ln["mean_pickup_s"] - ab["mean_pickup_s"],
                "delivery_lend_minus_ablation_s": ln["mean_delivery_s"] - ab["mean_delivery_s"],
                "pickup_lend_minus_nolend_s": ln["mean_pickup_s"] - nl["mean_pickup_s"],
                "pickup_lend_minus_niv_s": ln["mean_pickup_s"] - niv["mean_pickup_s"],
                "pickup_ablation_minus_nolend_s": ab["mean_pickup_s"] - nl["mean_pickup_s"],
                "loan_count": ln["loan_count"],
                "return_violations": ln["return_violations"],
                "mean_block_wait_lend_s": ln["mean_block_wait_s"],
                "mean_block_wait_niv_s": niv["mean_block_wait_s"],
                "n_unfinished_lend": ln["n_unfinished_in_window"],
            }
            pairs.append(rec)
    (out_dir / "sweep_congestion_paired.json").write_text(json.dumps(pairs, indent=2), encoding="utf-8")
    g = defaultdict(list)
    for rec in pairs:
        g[rec["rate_per_min"]].append(rec)
    pair_summary = []
    pkeys = [
        "pickup_lend_minus_ablation_s",
        "pickup_lend_minus_nolend_s",
        "pickup_lend_minus_niv_s",
        "pickup_ablation_minus_nolend_s",
        "loan_count",
        "return_violations",
        "mean_block_wait_lend_s",
        "mean_block_wait_niv_s",
        "n_unfinished_lend",
    ]
    for rate in RATES:
        rs = g[rate]
        row = {"rate_per_min": rate, "n_seeds": len(rs)}
        for k in pkeys:
            xs = [r[k] for r in rs]
            row[f"{k}_mean"] = mean(xs)
            row[f"{k}_std"] = stdev(xs)
        pair_summary.append(row)
    (out_dir / "sweep_congestion_paired_summary.json").write_text(
        json.dumps(pair_summary, indent=2), encoding="utf-8"
    )
    write_table(
        pair_summary,
        out_dir / "sweep_congestion_paired_summary.tsv",
        [
            "rate_per_min",
            "n_seeds",
            "pickup_lend_minus_ablation_s_mean",
            "pickup_lend_minus_ablation_s_std",
            "pickup_lend_minus_niv_s_mean",
            "pickup_lend_minus_niv_s_std",
            "pickup_ablation_minus_nolend_s_mean",
            "loan_count_mean",
            "return_violations_mean",
            "mean_block_wait_lend_s_mean",
        ],
    )

    def f(x, d=1):
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return "nan"
        return f"{x:.{d}f}"

    lines = [
        "# Rail-capacity congestion sweep",
        "",
        "Travel model: each directed rail is a FIFO resource with capacity",
        "max(1, floor(L / (SIZE+MIN_DISTANCE))) from the SMAT2022 vehicle table",
        "(SIZE=784 mm, MIN_DISTANCE=125 mm). Vehicles release the current rail",
        "before waiting for the next (no hold-and-wait, not full ZCU, not CFR).",
        "Assignment still uses static shortest-path eta; reported pickup/delivery",
        "include queueing delay.",
        "",
        f"Horizon {HORIZON:.0f} s, warmup {WARMUP:.0f} s, rates {RATES}, seeds {SEEDS}.",
        "Times in seconds, mean (sample std) over seeds.",
        "",
        "| rate | policy | completed | unfinished | pickup s | delivery s | loans | return viol. | block wait s |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rec in summary:
        lines.append(
            "| {rate:g} | {pol} | {c} | {u} | {p} ({ps}) | {d} ({ds}) | {l} | {v} | {b} ({bs}) |".format(
                rate=rec["rate_per_min"],
                pol=rec["policy"],
                c=f(rec["n_completed_after_warmup_mean"], 1),
                u=f(rec["n_unfinished_in_window_mean"], 1),
                p=f(rec["mean_pickup_s_mean"], 1),
                ps=f(rec["mean_pickup_s_std"], 1),
                d=f(rec["mean_delivery_s_mean"], 1),
                ds=f(rec["mean_delivery_s_std"], 1),
                l=f(rec["loan_count_mean"], 1),
                v=f(rec["return_violations_mean"], 1),
                b=f(rec["mean_block_wait_s_mean"], 2),
                bs=f(rec["mean_block_wait_s_std"], 2),
            )
        )
    lines += [
        "",
        "## Paired contrast (same request stream)",
        "",
        "Delta = lend_lookahead minus lookahead_no_lending. Negative pickup favours lending.",
        "",
        "| rate | pickup lend-ablation | pickup lend-NIV | pickup ablation-nolend | loans | return viol. | block wait (lend) |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rec in pair_summary:
        lines.append(
            "| {rate:g} | {p} ({ps}) | {n} ({ns}) | {a} | {l} | {v} | {b} |".format(
                rate=rec["rate_per_min"],
                p=f(rec["pickup_lend_minus_ablation_s_mean"], 1),
                ps=f(rec["pickup_lend_minus_ablation_s_std"], 1),
                n=f(rec["pickup_lend_minus_niv_s_mean"], 1),
                ns=f(rec["pickup_lend_minus_niv_s_std"], 1),
                a=f(rec["pickup_ablation_minus_nolend_s_mean"], 1),
                l=f(rec["loan_count_mean"], 1),
                v=f(rec["return_violations_mean"], 1),
                b=f(rec["mean_block_wait_lend_s_mean"], 2),
            )
        )
    (out_dir / "sweep_congestion_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines))
    print(f"\nSweep wall {time.perf_counter() - t_all:.1f}s")


if __name__ == "__main__":
    main()

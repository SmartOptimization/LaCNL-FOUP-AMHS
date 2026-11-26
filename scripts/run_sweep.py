#!/usr/bin/env python3
"""Multi-rate, multi-seed sweep for the five assignment policies.

Travel model: static shortest paths, no ZCU/blocking. Label results accordingly.
"""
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

from run_skeleton import DEFAULT_POLICIES, run_one, write_table  # noqa: E402

RATES = [4, 6, 8, 10, 12]
SEEDS = [1, 2, 3, 4, 5]
HORIZON = 3600.0
WARMUP = 300.0


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def stdev(xs):
    if len(xs) < 2:
        return float("nan")
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def agg_rows(rows, keys):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["policy"], r["rate_per_min"])].append(r)
    out = []
    for (policy, rate), rs in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        rec = {
            "policy": policy,
            "rate_per_min": rate,
            "n_seeds": len(rs),
        }
        for k in keys:
            xs = [r[k] for r in rs if isinstance(r.get(k), (int, float)) and not (isinstance(r[k], float) and math.isnan(r[k]))]
            rec[f"{k}_mean"] = mean(xs)
            rec[f"{k}_std"] = stdev(xs)
            rec[f"{k}_min"] = min(xs) if xs else float("nan")
            rec[f"{k}_max"] = max(xs) if xs else float("nan")
        out.append(rec)
    return out


def main():
    policies = [p.strip() for p in DEFAULT_POLICIES.split(",") if p.strip()]
    raw = []
    t_all = time.perf_counter()
    for rate in RATES:
        for seed in SEEDS:
            for policy in policies:
                row = run_one(policy, HORIZON, WARMUP, float(rate), seed)
                raw.append(row)
                print(
                    f"rate={rate} seed={seed} {policy:22s} "
                    f"done={row['n_completed_after_warmup']:4d} "
                    f"unfin={row['n_unfinished_in_window']:3d} "
                    f"pick={row['mean_pickup_s']:8.2f} "
                    f"del={row['mean_delivery_s']:8.2f} "
                    f"loans={row['loan_count']:3d} "
                    f"viol={row['return_violations']:3d} "
                    f"extra={row['lender_extra_wait_s'] if isinstance(row['lender_extra_wait_s'], float) else float('nan'):8.2f} "
                    f"wall={row['wall_s']:.3f}s",
                    flush=True,
                )
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "sweep_raw.json").write_text(json.dumps(raw, indent=2), encoding="utf-8")
    metric_keys = [
        "n_completed_after_warmup",
        "n_unfinished_in_window",
        "mean_pickup_s",
        "mean_delivery_s",
        "p95_delivery_s",
        "util_balance_std",
        "loan_count",
        "loan_attempts",
        "return_violations",
        "n_exposed_to_loan",
        "mean_pickup_exposed_s",
        "mean_pickup_unexposed_s",
        "lender_extra_wait_s",
        "n_waited_during_outbound_loan",
        "mean_loan_overlap_wait_s",
        "mean_decision_ms",
    ]
    summary = agg_rows(raw, metric_keys)
    (out_dir / "sweep_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    # Compact mean±std table for the paper
    cols = [
        "policy",
        "rate_per_min",
        "n_seeds",
        "n_completed_after_warmup_mean",
        "n_completed_after_warmup_std",
        "n_unfinished_in_window_mean",
        "mean_pickup_s_mean",
        "mean_pickup_s_std",
        "mean_delivery_s_mean",
        "mean_delivery_s_std",
        "loan_count_mean",
        "loan_count_std",
        "return_violations_mean",
        "lender_extra_wait_s_mean",
        "lender_extra_wait_s_std",
        "n_waited_during_outbound_loan_mean",
        "mean_loan_overlap_wait_s_mean",
        "mean_loan_overlap_wait_s_std",
        "n_exposed_to_loan_mean",
        "util_balance_std_mean",
    ]
    write_table(summary, out_dir / "sweep_summary.tsv", cols)

    # Paired contrast on the same (rate, seed) stream: lending vs look-ahead ablation.
    # Negative pickup delta means lending reduced mean pickup relative to look-ahead alone.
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
                "mean_loan_overlap_wait_s": ln["mean_loan_overlap_wait_s"],
                "n_waited_during_outbound_loan": ln["n_waited_during_outbound_loan"],
                "bay_pickup_lend_minus_ablation": {
                    b: ln["pickup_by_origin_bay"].get(b, float("nan"))
                    - ab["pickup_by_origin_bay"].get(b, float("nan"))
                    for b in sorted(set(ln["pickup_by_origin_bay"]) | set(ab["pickup_by_origin_bay"]))
                },
            }
            pairs.append(rec)
    (out_dir / "sweep_paired.json").write_text(json.dumps(pairs, indent=2), encoding="utf-8")
    pair_keys = [
        "pickup_lend_minus_ablation_s",
        "delivery_lend_minus_ablation_s",
        "pickup_lend_minus_nolend_s",
        "pickup_lend_minus_niv_s",
        "pickup_ablation_minus_nolend_s",
        "loan_count",
        "return_violations",
        "mean_loan_overlap_wait_s",
        "n_waited_during_outbound_loan",
    ]
    pair_summary = []
    from collections import defaultdict as _dd
    g = _dd(list)
    for rec in pairs:
        g[rec["rate_per_min"]].append(rec)
    for rate in RATES:
        rs = g[rate]
        row = {"rate_per_min": rate, "n_seeds": len(rs)}
        for k in pair_keys:
            xs = [r[k] for r in rs]
            row[f"{k}_mean"] = mean(xs)
            row[f"{k}_std"] = stdev(xs)
        # Bay-level mean delta
        bays = sorted(rs[0]["bay_pickup_lend_minus_ablation"])
        row["bay_pickup_delta_mean"] = {
            b: mean([r["bay_pickup_lend_minus_ablation"][b] for r in rs]) for b in bays
        }
        pair_summary.append(row)
    (out_dir / "sweep_paired_summary.json").write_text(json.dumps(pair_summary, indent=2), encoding="utf-8")
    write_table(
        pair_summary,
        out_dir / "sweep_paired_summary.tsv",
        [
            "rate_per_min",
            "n_seeds",
            "pickup_lend_minus_ablation_s_mean",
            "pickup_lend_minus_ablation_s_std",
            "delivery_lend_minus_ablation_s_mean",
            "pickup_lend_minus_nolend_s_mean",
            "pickup_ablation_minus_nolend_s_mean",
            "pickup_lend_minus_niv_s_mean",
            "loan_count_mean",
            "return_violations_mean",
            "mean_loan_overlap_wait_s_mean",
            "n_waited_during_outbound_loan_mean",
        ],
    )

    # Also a human-readable markdown table
    lines = [
        "# Sweep results (static shortest-path travel, no ZCU/blocking)",
        "",
        f"Horizon {HORIZON:.0f} s, warmup {WARMUP:.0f} s, rates {RATES}, seeds {SEEDS}.",
        "Times are seconds. Values are mean (sample std) over seeds.",
        "Travel times omit congestion; do not interpret as fab-floor cycle times.",
        "The previous 10 req/min skeleton gap (about 62 s vs 171 s pickup) is not used:",
        "it was inflated by concurrent missions on the same OHT under look-ahead.",
        "After a single-reservation fix, numbers are as below.",
        "",
        "Policies: `nearest_idle` and `longest_wait` are fab-wide shared fleets (no home-bay",
        "constraint, no mandatory return). They are strong operating-model baselines, not",
        "ablations of the lending protocol. The protocol ablation is `lookahead_no_lending`.",
        "",
        "| rate | policy | completed | unfinished | pickup s | delivery s | loans | return viol. | loan-overlap wait s | n waited in loan |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    def f(x, d=1):
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return "nan"
        return f"{x:.{d}f}"
    for rec in summary:
        lines.append(
            "| {rate:g} | {pol} | {c} ({cs}) | {u} | {p} ({ps}) | {d} ({ds}) | {l} ({ls}) | {v} | {e} ({es}) | {x} |".format(
                rate=rec["rate_per_min"],
                pol=rec["policy"],
                c=f(rec["n_completed_after_warmup_mean"], 1),
                cs=f(rec["n_completed_after_warmup_std"], 1),
                u=f(rec["n_unfinished_in_window_mean"], 1),
                p=f(rec["mean_pickup_s_mean"], 1),
                ps=f(rec["mean_pickup_s_std"], 1),
                d=f(rec["mean_delivery_s_mean"], 1),
                ds=f(rec["mean_delivery_s_std"], 1),
                l=f(rec["loan_count_mean"], 1),
                ls=f(rec["loan_count_std"], 1),
                v=f(rec["return_violations_mean"], 1),
                e=f(rec["mean_loan_overlap_wait_s_mean"], 2),
                es=f(rec["mean_loan_overlap_wait_s_std"], 2),
                x=f(rec["n_waited_during_outbound_loan_mean"], 1),
            )
        )
    lines += [
        "",
        "## Paired contrast on the same request stream",
        "",
        "Delta = lend_lookahead minus lookahead_no_lending (same rate, seed, arrivals).",
        "Negative pickup delta means the lending protocol reduced mean pickup after look-ahead is held fixed.",
        "Also shown: look-ahead ablation minus myopic no_lending (isolates look-ahead), and",
        "lending minus nearest_idle (gap remaining to a shared fleet with no return-home rule).",
        "",
        "| rate | pickup lend-ablation | delivery lend-ablation | pickup ablation-nolend | pickup lend-NIV | loans | overlap wait s |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rec in pair_summary:
        lines.append(
            "| {rate:g} | {p} ({ps}) | {d} | {a} | {n} | {l} | {o} |".format(
                rate=rec["rate_per_min"],
                p=f(rec["pickup_lend_minus_ablation_s_mean"], 1),
                ps=f(rec["pickup_lend_minus_ablation_s_std"], 1),
                d=f(rec["delivery_lend_minus_ablation_s_mean"], 1),
                a=f(rec["pickup_ablation_minus_nolend_s_mean"], 1),
                n=f(rec["pickup_lend_minus_niv_s_mean"], 1),
                l=f(rec["loan_count_mean"], 1),
                o=f(rec["mean_loan_overlap_wait_s_mean"], 2),
            )
        )
    lines += [
        "",
        "Bay-level mean pickup delta (lend minus ablation), seconds:",
        "",
        "| rate | " + " | ".join(pair_summary[0]["bay_pickup_delta_mean"].keys()) + " |",
        "|---:|" + "|".join(["---:" for _ in pair_summary[0]["bay_pickup_delta_mean"]]) + "|",
    ]
    for rec in pair_summary:
        cells = " | ".join(f(v, 1) for v in rec["bay_pickup_delta_mean"].values())
        lines.append(f"| {rec['rate_per_min']:g} | {cells} |")
    (out_dir / "sweep_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines))
    print(f"\nSweep wall {time.perf_counter() - t_all:.1f}s, wrote results/sweep_summary.tsv")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Deterministic same-stream sweep for static, rail_capacity, and zcu.

Writes only results/<prefix>_*. Default prefix is det_sweep. Does not
overwrite results/sweep_*, results/ablation_*, or results/zcu_sweep_*.
This script does not edit paper/paper.tex.

Abort cleanly if MemAvailable falls below 1.5 GiB (1572864 KiB).
Leave other box processes (including PID 1505789) untouched.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import resource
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
TRAVELS_DEFAULT = ["static", "rail_capacity", "zcu"]
DEFAULT_PREFIX = "det_sweep"
# 1.5 GiB in KiB, matching /proc/meminfo kB units on this Linux box.
MIN_AVAIL_KIB = 1.5 * 1024 * 1024  # 1572864
FORBIDDEN_PREFIXES = ("sweep_", "ablation_", "zcu_sweep_")
PROTECTED_GLOBS = (
    "sweep_*.json",
    "sweep_*.tsv",
    "sweep_*.md",
    "ablation_*",
    "zcu_sweep_*",
)


def mem_available_kib() -> int:
    with open("/proc/meminfo", encoding="utf-8") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    raise RuntimeError("MemAvailable not found in /proc/meminfo")


def rss_kib() -> int:
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def assert_safe_path(path: Path, prefix: str) -> Path:
    name = path.name
    if name.startswith(FORBIDDEN_PREFIXES):
        raise SystemExit(f"refusing to write {path}")
    if not name.startswith(prefix):
        raise SystemExit(f"refusing to write {path}: prefix must be {prefix}")
    # Never clobber a protected historical table even if names somehow overlap.
    for pat in PROTECTED_GLOBS:
        if path.match(pat) and not name.startswith(prefix + "_") and name.startswith(pat.split("*")[0]):
            raise SystemExit(f"refusing to clobber protected {path}")
    return path


def hash_protected(out_dir: Path) -> dict[str, str]:
    import hashlib

    out: dict[str, str] = {}
    seen: set[Path] = set()
    for pat in PROTECTED_GLOBS:
        for p in sorted(out_dir.glob(pat)):
            if not p.is_file():
                continue
            key = p.resolve()
            if key in seen:
                continue
            seen.add(key)
            out[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    paper = ROOT / "paper"
    for p in (paper / "paper.tex", paper / "paper.pdf"):
        if p.is_file():
            out[f"paper/{p.name}"] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def dumps_rows(raw: list[dict]) -> str:
    return json.dumps(raw, indent=2)


def agg_by_travel(raw: list[dict], keys: list[str]) -> list[dict]:
    groups = defaultdict(list)
    for r in raw:
        groups[(r["travel_mode"], r["policy"], r["rate_per_min"])].append(r)
    out = []
    for (travel, policy, rate), rs in sorted(
        groups.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][1])
    ):
        rec = {
            "travel_mode": travel,
            "policy": policy,
            "rate_per_min": rate,
            "n_seeds": len(rs),
        }
        for k in keys:
            xs = [
                r[k]
                for r in rs
                if isinstance(r.get(k), (int, float))
                and not (isinstance(r[k], float) and math.isnan(r[k]))
            ]
            rec[f"{k}_mean"] = mean(xs)
            rec[f"{k}_std"] = stdev(xs)
            rec[f"{k}_min"] = min(xs) if xs else float("nan")
            rec[f"{k}_max"] = max(xs) if xs else float("nan")
        out.append(rec)
    return out


def write_outputs(out_dir: Path, prefix: str, raw: list[dict], meta: dict) -> None:
    def sp(name: str) -> Path:
        return assert_safe_path(out_dir / name, prefix)

    raw_path = sp(f"{prefix}_raw.json")
    raw_path.write_text(dumps_rows(raw), encoding="utf-8")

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
        "total_block_s",
        "n_rail_waits",
        "n_cycle_guard",
        "cycle_guard_wait_s",
        "n_hold_while_wait",
        "n_early_release_violations",
        "n_double_hold_violations",
        "deadlock",
        "mean_decision_ms",
        "wall_s",
    ]
    summary = agg_by_travel(raw, keys) if raw else []
    sp(f"{prefix}_summary.json").write_text(dumps_rows(summary), encoding="utf-8")
    if summary:
        write_table(
            summary,
            sp(f"{prefix}_summary.tsv"),
            [
                "travel_mode",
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
                "deadlock_mean",
                "n_cycle_guard_mean",
                "n_hold_while_wait_mean",
                "n_rail_waits_mean",
                "mean_block_wait_s_mean",
                "mean_block_wait_s_std",
                "total_block_s_mean",
            ],
        )

    pairs = []
    by_key = {(r["travel_mode"], r["policy"], r["rate_per_min"], r["seed"]): r for r in raw}
    travels_present = sorted({r["travel_mode"] for r in raw})
    rates_present = sorted({int(r["rate_per_min"]) for r in raw})
    for travel in travels_present:
        for rate in rates_present:
            for seed in SEEDS:
                needed = [
                    (travel, "lookahead_no_lending", float(rate), seed),
                    (travel, "lend_lookahead", float(rate), seed),
                    (travel, "no_lending", float(rate), seed),
                    (travel, "nearest_idle", float(rate), seed),
                ]
                if any(k not in by_key for k in needed):
                    continue
                ab, ln, nl, niv = (by_key[k] for k in needed)
                pairs.append(
                    {
                        "travel_mode": travel,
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
                        "total_block_lend_s": ln["total_block_s"],
                        "n_rail_waits_lend": ln["n_rail_waits"],
                        "n_hold_while_wait_lend": ln["n_hold_while_wait"],
                        "n_cycle_guard_lend": ln["n_cycle_guard"],
                        "n_cycle_guard_all4": (
                            niv["n_cycle_guard"]
                            + nl["n_cycle_guard"]
                            + ab["n_cycle_guard"]
                            + ln["n_cycle_guard"]
                        ),
                        "n_unfinished_lend": ln["n_unfinished_in_window"],
                        "n_unfinished_all4": (
                            niv["n_unfinished_in_window"]
                            + nl["n_unfinished_in_window"]
                            + ab["n_unfinished_in_window"]
                            + ln["n_unfinished_in_window"]
                        ),
                        "deadlock_lend": int(bool(ln["deadlock"])),
                        "deadlock_any": int(
                            bool(niv["deadlock"] or nl["deadlock"] or ab["deadlock"] or ln["deadlock"])
                        ),
                        "n_completed_lend": ln["n_completed_after_warmup"],
                    }
                )
    sp(f"{prefix}_paired.json").write_text(dumps_rows(pairs), encoding="utf-8")
    g = defaultdict(list)
    for rec in pairs:
        g[(rec["travel_mode"], rec["rate_per_min"])].append(rec)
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
        "total_block_lend_s",
        "n_rail_waits_lend",
        "n_hold_while_wait_lend",
        "n_cycle_guard_lend",
        "n_cycle_guard_all4",
        "n_unfinished_lend",
        "n_unfinished_all4",
        "deadlock_lend",
        "deadlock_any",
        "n_completed_lend",
    ]
    for travel, rate in sorted(g):
        rs = g[(travel, rate)]
        row = {"travel_mode": travel, "rate_per_min": rate, "n_seeds": len(rs)}
        for k in pkeys:
            xs = [
                r[k]
                for r in rs
                if isinstance(r.get(k), (int, float))
                and not (isinstance(r[k], float) and math.isnan(r[k]))
            ]
            row[f"{k}_mean"] = mean(xs)
            row[f"{k}_std"] = stdev(xs)
        pair_summary.append(row)
    sp(f"{prefix}_paired_summary.json").write_text(dumps_rows(pair_summary), encoding="utf-8")
    if pair_summary:
        write_table(
            pair_summary,
            sp(f"{prefix}_paired_summary.tsv"),
            [
                "travel_mode",
                "rate_per_min",
                "n_seeds",
                "pickup_lend_minus_ablation_s_mean",
                "pickup_lend_minus_ablation_s_std",
                "pickup_lend_minus_niv_s_mean",
                "pickup_lend_minus_niv_s_std",
                "pickup_ablation_minus_nolend_s_mean",
                "loan_count_mean",
                "return_violations_mean",
                "deadlock_any_mean",
                "n_cycle_guard_all4_mean",
                "n_hold_while_wait_lend_mean",
                "n_rail_waits_lend_mean",
                "mean_block_wait_lend_s_mean",
                "total_block_lend_s_mean",
                "n_unfinished_all4_mean",
            ],
        )

    def f(x, d=1):
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return "nan"
        return f"{x:.{d}f}"

    abort_note = ""
    if meta.get("aborted"):
        abort_note = (
            f"\n**ABORTED** after {meta.get('n_runs_finished', len(raw))} of "
            f"{meta.get('n_runs_planned', '?')} runs: {meta.get('abort_reason', '')}\n"
        )
    lines = [
        "# Deterministic travel-model sweep",
        "",
        "Coordinator iteration and equal-bid ties are in sorted bay-name order",
        "(then vehicle name). Demand streams are the same as the earlier",
        "sweeps (rates 4,6,8,10,12; seeds 1-5; horizon 3600 s; warmup 300 s;",
        "policies nearest_idle, no_lending, lookahead_no_lending, lend_lookahead).",
        "Travel models: static, rail_capacity, and zcu. Written only under",
        f"`results/{prefix}_*`. Historical `results/sweep_*`,",
        "`results/ablation_*`, and `results/zcu_sweep_*` were not overwritten.",
        "This file does not edit the manuscript.",
        "",
        abort_note,
        f"Horizon {HORIZON:.0f} s, warmup {WARMUP:.0f} s, rates {RATES}, seeds {SEEDS}.",
        f"Runs finished: {len(raw)} / {meta.get('n_runs_planned', len(raw))}.",
        f"Wall {meta.get('wall_s', float('nan')):.3f} s, peak RSS {meta.get('peak_rss_kib', 'n/a')} KiB.",
        f"MemAvailable min {meta.get('mem_available_min_kib', 'n/a')} KiB.",
        "",
        "## Mean (sample std) pickup and loans",
        "",
        "| travel | rate | policy | completed | unfinished | pickup s | loans | return viol. | deadlocks | n_cycle_guard | block wait s |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rec in summary:
        lines.append(
            f"| {rec['travel_mode']} | {int(rec['rate_per_min'])} | {rec['policy']} | "
            f"{f(rec['n_completed_after_warmup_mean'], 3)} | "
            f"{f(rec['n_unfinished_in_window_mean'], 3)} | "
            f"{f(rec['mean_pickup_s_mean'], 3)} ({f(rec['mean_pickup_s_std'], 3)}) | "
            f"{f(rec['loan_count_mean'], 3)} | "
            f"{f(rec['return_violations_mean'], 3)} | "
            f"{f(rec['deadlock_mean'], 3)} | "
            f"{f(rec['n_cycle_guard_mean'], 3)} | "
            f"{f(rec['mean_block_wait_s_mean'], 3)} |"
        )
    lines += [
        "",
        "## Paired contrasts (lend minus ablation / NIV)",
        "",
        "| travel | rate | lend-ablation s | lend-NIV s | ablation-nolend s | loans |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for rec in pair_summary:
        lines.append(
            f"| {rec['travel_mode']} | {int(rec['rate_per_min'])} | "
            f"{f(rec['pickup_lend_minus_ablation_s_mean'], 3)} "
            f"({f(rec['pickup_lend_minus_ablation_s_std'], 3)}) | "
            f"{f(rec['pickup_lend_minus_niv_s_mean'], 3)} "
            f"({f(rec['pickup_lend_minus_niv_s_std'], 3)}) | "
            f"{f(rec['pickup_ablation_minus_nolend_s_mean'], 3)} | "
            f"{f(rec['loan_count_mean'], 3)} |"
        )
    lines.append("")
    sp(f"{prefix}_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    sp(f"{prefix}_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-prefix", default=DEFAULT_PREFIX, help="output file prefix under results/")
    ap.add_argument(
        "--travels",
        default=",".join(TRAVELS_DEFAULT),
        help="comma-separated travel models (default: static,rail_capacity,zcu)",
    )
    args = ap.parse_args()
    prefix = args.out_prefix
    if prefix.startswith(FORBIDDEN_PREFIXES) or prefix in ("sweep", "ablation", "zcu_sweep"):
        raise SystemExit(f"refusing prefix {prefix!r}: would collide with protected tables")
    travels = [t.strip() for t in args.travels.split(",") if t.strip()]
    for t in travels:
        if t not in ("static", "rail_capacity", "zcu"):
            raise SystemExit(f"unknown travel mode {t}")

    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    hashes_before = hash_protected(out_dir)
    assert_safe_path(out_dir / f"{prefix}_protected_hashes_before.json", prefix).write_text(
        json.dumps(hashes_before, indent=2), encoding="utf-8"
    )

    mem0 = mem_available_kib()
    print(
        f"start MemAvailable={mem0} KiB ({mem0 / (1024 * 1024):.3f} GiB) "
        f"threshold={MIN_AVAIL_KIB:.0f} KiB load={os.getloadavg()} "
        f"nice={os.nice(0)} prefix={prefix} travels={travels}",
        flush=True,
    )
    planned = [
        (travel, rate, seed, policy)
        for travel in travels
        for rate in RATES
        for seed in SEEDS
        for policy in POLICIES
    ]
    n_planned = len(planned)
    if mem0 < MIN_AVAIL_KIB:
        meta = {
            "aborted": True,
            "abort_reason": f"MemAvailable {mem0} KiB below {MIN_AVAIL_KIB:.0f} KiB before first run",
            "wall_s": 0.0,
            "mem_available_start_kib": mem0,
            "mem_available_min_kib": mem0,
            "mem_available_min_gib": mem0 / (1024 * 1024),
            "peak_rss_kib": rss_kib(),
            "n_runs_finished": 0,
            "n_runs_planned": n_planned,
            "travels": travels,
            "hashes_before": hashes_before,
        }
        write_outputs(out_dir, prefix, [], meta)
        print("ABORT before first run: MemAvailable below threshold", flush=True)
        return 3

    raw: list[dict] = []
    mem_log = [("event", "travel", "rate", "seed", "policy", "mem_available_kib", "rss_max_kib", "t_s")]
    mem_min = mem0
    mem_log.append(("start", "", "", "", "", str(mem0), str(rss_kib()), "0.000"))
    t_all = time.perf_counter()
    aborted = False
    abort_reason = ""

    for travel, rate, seed, policy in planned:
        mem = mem_available_kib()
        if mem < mem_min:
            mem_min = mem
        mem_log.append(
            (
                "pre_run",
                travel,
                str(rate),
                str(seed),
                policy,
                str(mem),
                str(rss_kib()),
                f"{time.perf_counter() - t_all:.3f}",
            )
        )
        if mem < MIN_AVAIL_KIB:
            aborted = True
            abort_reason = (
                f"MemAvailable {mem} KiB below {MIN_AVAIL_KIB:.0f} KiB "
                f"before travel={travel} rate={rate} seed={seed} policy={policy}; "
                f"finished {len(raw)}/{n_planned} runs"
            )
            print(f"ABORT: {abort_reason}", flush=True)
            break

        row = run_one(policy, HORIZON, WARMUP, float(rate), seed, travel_mode=travel)
        raw.append(row)
        mem_after = mem_available_kib()
        if mem_after < mem_min:
            mem_min = mem_after
        print(
            f"travel={travel:14s} rate={rate} seed={seed} {policy:22s} "
            f"done={row['n_completed_after_warmup']:4d} "
            f"unfin={row['n_unfinished_in_window']:3d} "
            f"pick={row['mean_pickup_s']:8.2f} "
            f"del={row['mean_delivery_s']:8.2f} "
            f"loans={row['loan_count']:3d} "
            f"viol={row['return_violations']:3d} "
            f"block={row['mean_block_wait_s']:7.4f} "
            f"waits={row['n_rail_waits']:5d} "
            f"guard={row['n_cycle_guard']:3d} "
            f"dead={int(bool(row['deadlock']))} "
            f"wall={row['wall_s']:.3f}s "
            f"mem={mem_after}KiB",
            flush=True,
        )
        if len(raw) % 5 == 0 or row.get("deadlock"):
            assert_safe_path(out_dir / f"{prefix}_raw.json", prefix).write_text(
                dumps_rows(raw), encoding="utf-8"
            )

    wall = time.perf_counter() - t_all
    mem_end = mem_available_kib()
    if mem_end < mem_min:
        mem_min = mem_end
    peak = rss_kib()
    mem_log.append(("end", "", "", "", "", str(mem_end), str(peak), f"{wall:.3f}"))
    assert_safe_path(out_dir / f"{prefix}_memlog.tsv", prefix).write_text(
        "\n".join("\t".join(r) for r in mem_log) + "\n", encoding="utf-8"
    )

    hashes_after = hash_protected(out_dir)
    changed = {
        name: {"before": hashes_before.get(name), "after": hashes_after.get(name)}
        for name in sorted(set(hashes_before) | set(hashes_after))
        if hashes_before.get(name) != hashes_after.get(name)
    }
    meta = {
        "aborted": aborted,
        "abort_reason": abort_reason,
        "wall_s": wall,
        "mem_available_start_kib": mem0,
        "mem_available_end_kib": mem_end,
        "mem_available_min_kib": mem_min,
        "mem_available_min_gib": mem_min / (1024 * 1024),
        "peak_rss_kib": peak,
        "n_runs_finished": len(raw),
        "n_runs_planned": n_planned,
        "travels": travels,
        "horizon_s": HORIZON,
        "warmup_s": WARMUP,
        "rates": RATES,
        "seeds": SEEDS,
        "policies": POLICIES,
        "command": f"nice -n 15 .venv/bin/python scripts/run_det_sweep.py --out-prefix {prefix}",
        "protected_hash_changes": changed,
        "hashes_after": hashes_after,
        "n_deadlocks": sum(1 for r in raw if r.get("deadlock")),
        "n_unfinished_runs": sum(1 for r in raw if (r.get("n_unfinished_in_window") or 0) > 0),
        "n_cycle_guard_total": sum(int(r.get("n_cycle_guard") or 0) for r in raw),
        "n_hold_while_wait_total": sum(int(r.get("n_hold_while_wait") or 0) for r in raw),
        "pid_1505789_note": "this runner does not signal, kill, or renice other processes",
    }
    write_outputs(out_dir, prefix, raw, meta)
    if changed:
        print("ERROR: protected hashes changed:", changed, flush=True)
        return 4
    print("\n" + (out_dir / f"{prefix}_summary.md").read_text(encoding="utf-8"))
    print(f"\nSweep wall {wall:.1f}s  mem_min={mem_min} KiB  peak_rss={peak} KiB")
    if aborted:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

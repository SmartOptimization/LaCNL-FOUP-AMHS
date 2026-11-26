#!/usr/bin/env python3
"""Hold-and-wait ZCU sweep, same demand streams as the congestion sweep.

Writes only results/zcu_sweep_*. Does not touch results/sweep_* or
results/ablation_*. This script does not edit paper/paper.tex.

Abort cleanly if MemAvailable falls below 1.5 GiB (1572864 KiB).
"""
from __future__ import annotations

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
TRAVEL = "zcu"
OUT_PREFIX = "zcu_sweep"
# 1.5 GiB in KiB, matching /proc/meminfo kB units on this Linux box.
MIN_AVAIL_KIB = 1.5 * 1024 * 1024  # 1572864
FORBIDDEN_PREFIXES = ("sweep_", "ablation_")
PROTECTED_GLOBS = (
    "sweep_*.json",
    "sweep_*.tsv",
    "sweep_*.md",
    "ablation_*",
)


def mem_available_kib() -> int:
    with open("/proc/meminfo", encoding="utf-8") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    raise RuntimeError("MemAvailable not found in /proc/meminfo")


def rss_kib() -> int:
    # Linux ru_maxrss is in kilobytes.
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def assert_safe_path(path: Path) -> Path:
    name = path.name
    if name.startswith(FORBIDDEN_PREFIXES):
        raise SystemExit(f"refusing to write {path}")
    if not name.startswith(OUT_PREFIX):
        raise SystemExit(f"refusing to write {path}: prefix must be {OUT_PREFIX}")
    return path


def hash_protected(out_dir: Path) -> dict[str, str]:
    import hashlib

    out: dict[str, str] = {}
    for pat in PROTECTED_GLOBS:
        for p in sorted(out_dir.glob(pat)):
            if p.name.startswith(OUT_PREFIX):
                continue
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            out[p.name] = digest
    return out


def dumps_rows(raw: list[dict]) -> str:
    # JSON cannot encode NaN; keep the same indent style as other sweeps
    # by using allow_nan (default) only if needed — Python json allows NaN
    # by default, matching existing sweep files.
    return json.dumps(raw, indent=2)


def write_outputs(out_dir: Path, raw: list[dict], pair_ok: bool, meta: dict) -> None:
    raw_path = assert_safe_path(out_dir / f"{OUT_PREFIX}_raw.json")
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
    summary = agg_rows(raw, keys) if raw else []
    (assert_safe_path(out_dir / f"{OUT_PREFIX}_summary.json")).write_text(
        dumps_rows(summary), encoding="utf-8"
    )
    if summary:
        write_table(
            summary,
            assert_safe_path(out_dir / f"{OUT_PREFIX}_summary.tsv"),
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
                "deadlock_mean",
                "n_cycle_guard_mean",
                "n_cycle_guard_std",
                "n_hold_while_wait_mean",
                "n_rail_waits_mean",
                "mean_block_wait_s_mean",
                "mean_block_wait_s_std",
                "total_block_s_mean",
                "total_block_s_std",
            ],
        )

    pairs = []
    by_key = {(r["policy"], r["rate_per_min"], r["seed"]): r for r in raw}
    rates_present = sorted({int(r["rate_per_min"]) for r in raw})
    if pair_ok:
        for rate in rates_present:
            for seed in SEEDS:
                needed = [
                    ("lookahead_no_lending", float(rate), seed),
                    ("lend_lookahead", float(rate), seed),
                    ("no_lending", float(rate), seed),
                    ("nearest_idle", float(rate), seed),
                ]
                if any(k not in by_key for k in needed):
                    continue
                ab = by_key[needed[0]]
                ln = by_key[needed[1]]
                nl = by_key[needed[2]]
                niv = by_key[needed[3]]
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
                pairs.append(rec)
    (assert_safe_path(out_dir / f"{OUT_PREFIX}_paired.json")).write_text(
        dumps_rows(pairs), encoding="utf-8"
    )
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
    for rate in rates_present:
        rs = g.get(rate, [])
        if not rs:
            continue
        row = {"rate_per_min": rate, "n_seeds": len(rs)}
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
    (assert_safe_path(out_dir / f"{OUT_PREFIX}_paired_summary.json")).write_text(
        dumps_rows(pair_summary), encoding="utf-8"
    )
    if pair_summary:
        write_table(
            pair_summary,
            assert_safe_path(out_dir / f"{OUT_PREFIX}_paired_summary.tsv"),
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
            f"\n**ABORTED** after {len(raw)} of 100 runs: {meta.get('abort_reason', '')}\n"
        )
    lines = [
        "# Hold-and-wait ZCU sweep",
        "",
        "Travel model: `--travel zcu` hold-and-wait in `amhs/zcusim.py`.",
        "Each directed rail is a zone with capacity",
        "max(1, floor(L / (SIZE+MIN_DISTANCE))) from the SMAT2022 vehicle table",
        "(SIZE=784 mm, MIN_DISTANCE=125 mm). A vehicle keeps its current zone",
        "until a slot on the next zone is granted (hold-and-wait). Assignment",
        "still uses static shortest-path eta; reported pickup/delivery include",
        "zone-wait delay. Zone = one directed rail; not a multi-rail ZCU map,",
        "not STOP/RESET junction mutex, not CFR.",
        "",
        f"Horizon {HORIZON:.0f} s, warmup {WARMUP:.0f} s, rates {RATES}, seeds {SEEDS}.",
        "Times in seconds, mean (sample std) over seeds that finished.",
        "This file is a lab record, not a manuscript claim.",
        abort_note,
        f"Wall {meta.get('wall_s', float('nan')):.1f} s, "
        f"MemAvailable min {meta.get('mem_available_min_kib', 'n/a')} KiB "
        f"({meta.get('mem_available_min_gib', float('nan')):.3f} GiB), "
        f"peak RSS {meta.get('peak_rss_kib', 'n/a')} KiB, "
        f"runs finished {len(raw)}/100.",
        "",
        "| rate | policy | completed | unfinished | pickup s | delivery s | loans | return viol. | deadlocks | n_cycle_guard | n_hold_while_wait | rail waits | block wait s | total block s |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rec in summary:
        lines.append(
            "| {rate:g} | {pol} | {c} | {u} | {p} ({ps}) | {d} ({ds}) | {l} | {v} | {dk} | {cg} | {hw} | {rw} | {b} ({bs}) | {tb} |".format(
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
                dk=f(rec["deadlock_mean"], 2),
                cg=f(rec["n_cycle_guard_mean"], 2),
                hw=f(rec["n_hold_while_wait_mean"], 1),
                rw=f(rec["n_rail_waits_mean"], 1),
                b=f(rec["mean_block_wait_s_mean"], 3),
                bs=f(rec["mean_block_wait_s_std"], 3),
                tb=f(rec["total_block_s_mean"], 2),
            )
        )
    lines += [
        "",
        "## Paired contrast (same request stream)",
        "",
        "Delta = lend_lookahead minus lookahead_no_lending. Negative pickup favours lending.",
        "lend-NIV = lend_lookahead minus nearest_idle (shared-fleet bound).",
        "",
        "| rate | n_seeds | pickup lend-ablation | pickup lend-NIV | pickup ablation-nolend | loans | return viol. | deadlock any | n_cycle_guard (all 4) | n_hold_while_wait (lend) | rail waits (lend) | block wait (lend) | total block (lend) | unfinished (all 4) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rec in pair_summary:
        lines.append(
            "| {rate:g} | {ns} | {p} ({ps}) | {n} ({nsd}) | {a} | {l} | {v} | {dk} | {cg} | {hw} | {rw} | {b} | {tb} | {u} |".format(
                rate=rec["rate_per_min"],
                ns=rec["n_seeds"],
                p=f(rec["pickup_lend_minus_ablation_s_mean"], 1),
                ps=f(rec["pickup_lend_minus_ablation_s_std"], 1),
                n=f(rec["pickup_lend_minus_niv_s_mean"], 1),
                nsd=f(rec["pickup_lend_minus_niv_s_std"], 1),
                a=f(rec["pickup_ablation_minus_nolend_s_mean"], 1),
                l=f(rec["loan_count_mean"], 1),
                v=f(rec["return_violations_mean"], 1),
                dk=f(rec["deadlock_any_mean"], 2),
                cg=f(rec["n_cycle_guard_all4_mean"], 2),
                hw=f(rec["n_hold_while_wait_lend_mean"], 1),
                rw=f(rec["n_rail_waits_lend_mean"], 1),
                b=f(rec["mean_block_wait_lend_s_mean"], 3),
                tb=f(rec["total_block_lend_s_mean"], 2),
                u=f(rec["n_unfinished_all4_mean"], 2),
            )
        )

    deadlocks = [r for r in raw if r.get("deadlock")]
    unfinished = [
        r
        for r in raw
        if (r.get("n_unfinished_in_window") or 0) > 0 or r.get("deadlock")
    ]
    lines += ["", "## Deadlocks and unfinished jobs", ""]
    if not deadlocks and not unfinished:
        lines.append("No deadlocks and no unfinished jobs in the finished runs.")
    else:
        if deadlocks:
            lines.append(f"Deadlocks: {len(deadlocks)} run(s).")
            for r in deadlocks:
                lines.append(
                    f"- rate={r['rate_per_min']:g} seed={r['seed']} policy={r['policy']} "
                    f"completed={r['n_completed_after_warmup']} unfinished={r['n_unfinished_in_window']} "
                    f"detail={r.get('deadlock_detail', '')}"
                )
        else:
            lines.append("No DeadlockError in the finished runs.")
        leftover = [r for r in unfinished if not r.get("deadlock")]
        if leftover:
            lines.append(f"Unfinished (no deadlock flag): {len(leftover)} run(s).")
            for r in leftover:
                lines.append(
                    f"- rate={r['rate_per_min']:g} seed={r['seed']} policy={r['policy']} "
                    f"completed={r['n_completed_after_warmup']} unfinished={r['n_unfinished_in_window']}"
                )
    guard_fires = [r for r in raw if (r.get("n_cycle_guard") or 0) > 0]
    lines += ["", "## Cycle guard", ""]
    if not guard_fires:
        lines.append(
            "The cycle guard never fired in the finished runs (`n_cycle_guard = 0` for every policy/seed)."
        )
    else:
        lines.append(f"Cycle guard fired in {len(guard_fires)} run(s):")
        for r in guard_fires:
            lines.append(
                f"- rate={r['rate_per_min']:g} seed={r['seed']} policy={r['policy']} "
                f"n_cycle_guard={r['n_cycle_guard']} cycle_guard_wait_s={r['cycle_guard_wait_s']}"
            )

    (assert_safe_path(out_dir / f"{OUT_PREFIX}_summary.md")).write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    (assert_safe_path(out_dir / f"{OUT_PREFIX}_meta.json")).write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )


def main() -> int:
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    hashes_before = hash_protected(out_dir)
    (assert_safe_path(out_dir / f"{OUT_PREFIX}_protected_hashes_before.json")).write_text(
        json.dumps(hashes_before, indent=2), encoding="utf-8"
    )

    mem0 = mem_available_kib()
    print(
        f"start MemAvailable={mem0} KiB ({mem0 / (1024 * 1024):.3f} GiB) "
        f"threshold={MIN_AVAIL_KIB:.0f} KiB load={os.getloadavg()} "
        f"nice={os.nice(0)}",
        flush=True,
    )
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
            "travel_mode": TRAVEL,
            "hashes_before": hashes_before,
        }
        write_outputs(out_dir, [], pair_ok=False, meta=meta)
        print("ABORT before first run: MemAvailable below threshold", flush=True)
        return 3

    raw: list[dict] = []
    mem_log = [("event", "rate", "seed", "policy", "mem_available_kib", "rss_max_kib", "t_s")]
    mem_min = mem0
    mem_log.append(("start", "", "", "", str(mem0), str(rss_kib()), "0.000"))
    t_all = time.perf_counter()
    aborted = False
    abort_reason = ""
    planned = [(rate, seed, policy) for rate in RATES for seed in SEEDS for policy in POLICIES]

    for rate, seed, policy in planned:
        mem = mem_available_kib()
        if mem < mem_min:
            mem_min = mem
        mem_log.append(
            (
                "pre_run",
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
                f"before rate={rate} seed={seed} policy={policy}; "
                f"finished {len(raw)}/100 runs"
            )
            print(f"ABORT: {abort_reason}", flush=True)
            break

        row = run_one(policy, HORIZON, WARMUP, float(rate), seed, travel_mode=TRAVEL)
        raw.append(row)
        mem_after = mem_available_kib()
        if mem_after < mem_min:
            mem_min = mem_after
        print(
            f"rate={rate} seed={seed} {policy:22s} "
            f"done={row['n_completed_after_warmup']:4d} "
            f"unfin={row['n_unfinished_in_window']:3d} "
            f"pick={row['mean_pickup_s']:8.2f} "
            f"del={row['mean_delivery_s']:8.2f} "
            f"loans={row['loan_count']:3d} "
            f"viol={row['return_violations']:3d} "
            f"block={row['mean_block_wait_s']:7.4f} "
            f"tblock={row['total_block_s']:8.2f} "
            f"waits={row['n_rail_waits']:5d} "
            f"guard={row['n_cycle_guard']:3d} "
            f"hww={row['n_hold_while_wait']:5d} "
            f"dead={int(bool(row['deadlock']))} "
            f"wall={row['wall_s']:.3f}s "
            f"mem={mem_after}KiB",
            flush=True,
        )
        # Incremental raw dump so an abort still leaves partial results.
        if len(raw) % 5 == 0 or row.get("deadlock"):
            (assert_safe_path(out_dir / f"{OUT_PREFIX}_raw.json")).write_text(
                dumps_rows(raw), encoding="utf-8"
            )

    wall = time.perf_counter() - t_all
    mem_end = mem_available_kib()
    if mem_end < mem_min:
        mem_min = mem_end
    peak = rss_kib()
    mem_log.append(("end", "", "", "", str(mem_end), str(peak), f"{wall:.3f}"))
    (assert_safe_path(out_dir / f"{OUT_PREFIX}_memlog.tsv")).write_text(
        "\n".join("\t".join(r) for r in mem_log) + "\n", encoding="utf-8"
    )

    hashes_after = hash_protected(out_dir)
    changed = {
        name: {"before": hashes_before[name], "after": hashes_after[name]}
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
        "n_runs_planned": len(planned),
        "travel_mode": TRAVEL,
        "horizon_s": HORIZON,
        "warmup_s": WARMUP,
        "rates": RATES,
        "seeds": SEEDS,
        "policies": POLICIES,
        "command": "nice -n 15 .venv/bin/python scripts/run_zcu_sweep.py",
        "protected_hash_changes": changed,
        "hashes_after": hashes_after,
        "n_deadlocks": sum(1 for r in raw if r.get("deadlock")),
        "n_unfinished_runs": sum(1 for r in raw if (r.get("n_unfinished_in_window") or 0) > 0),
        "n_cycle_guard_total": sum(int(r.get("n_cycle_guard") or 0) for r in raw),
        "n_hold_while_wait_total": sum(int(r.get("n_hold_while_wait") or 0) for r in raw),
    }
    # Only form paired contrasts for rates where all 5 seeds x 4 policies exist.
    write_outputs(out_dir, raw, pair_ok=True, meta=meta)
    if changed:
        print("ERROR: protected sweep/ablation hashes changed:", changed, flush=True)
        return 4
    print("\n" + (out_dir / f"{OUT_PREFIX}_summary.md").read_text(encoding="utf-8"))
    print(f"\nSweep wall {wall:.1f}s  mem_min={mem_min} KiB  peak_rss={peak} KiB")
    if aborted:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

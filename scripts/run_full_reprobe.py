#!/usr/bin/env python3
"""Unofficial 5-seed FULL static re-probe. Flushes each cell. Not paper tables.

Refuses protected prefixes, including prior unofficial full_phase0 / full_proto /
probe_proto outputs. Official lend_lookahead defaults are not touched here.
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

PROTECTED_PREFIXES = (
    "det_sweep",
    "ablation_",
    "zcu_sweep",
    "sweep_",
    "full_phase0",
    "full_proto",
    "probe_proto",
)
DEFAULT_POLICIES = "nearest_idle,lend_lookahead,lend_flex,lend_demand"
COLS = [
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
    "deadlock",
    "wall_s",
    "layout_dir",
    "cache_reused",
    "rss_kib_after",
    "mem_available_kib",
]


def mem_avail_kib() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1])
    return 0


def rss_kib() -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return 0


def flush(rows, json_path: Path, tsv_path: Path, meta: dict, meta_path: Path) -> None:
    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    write_table(rows, tsv_path, COLS)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def load_prior_seed1(path: Path) -> dict:
    """Load prior seed-1 cells. Prefer JSON (full precision). A .summary.tsv
    is rounded to 3 decimals by write_table and is not used for pickup checks
    if the sibling .json exists.
    """
    path = Path(path)
    if path.suffix == ".tsv":
        sibling = path.with_name(path.name.replace(".summary.tsv", ".json"))
        if not sibling.exists() and path.name.endswith(".tsv"):
            sibling = path.with_name(path.name.replace(".tsv", "").replace(".summary", "") + ".json")
        # results/full_proto.summary.tsv -> results/full_proto.json
        if not sibling.exists():
            sibling = path.with_name(path.name.replace(".summary.tsv", ".json"))
        if sibling.exists():
            path = sibling
    prior = {}
    if path.suffix == ".json" or path.name.endswith(".json"):
        for row in json.loads(path.read_text(encoding="utf-8")):
            key = (row["policy"], float(row["rate_per_min"]), int(row["seed"]))
            prior[key] = {
                "n_requests_in_window": int(row["n_requests_in_window"]),
                "n_completed_after_warmup": int(row["n_completed_after_warmup"]),
                "n_unfinished_in_window": int(row["n_unfinished_in_window"]),
                "mean_pickup_s": float(row["mean_pickup_s"]),
                "loan_count": int(row["loan_count"]),
                "return_violations": int(row["return_violations"]),
            }
        return prior
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        if not line.strip():
            continue
        parts = line.split("\t")
        key = (parts[0], float(parts[1]), int(parts[2]))
        prior[key] = {
            "n_requests_in_window": int(float(parts[3])),
            "n_completed_after_warmup": int(float(parts[4])),
            "n_unfinished_in_window": int(float(parts[5])),
            "mean_pickup_s": float(parts[6]),
            "loan_count": int(float(parts[8])),
            "return_violations": int(float(parts[9])),
        }
    return prior


def compare_seed1(row: dict, prior: dict, atol: float = 1e-6) -> str | None:
    key = (row["policy"], float(row["rate_per_min"]), int(row["seed"]))
    if key not in prior:
        return f"no prior seed-1 cell for {key}"
    exp = prior[key]
    for field in (
        "n_requests_in_window",
        "n_completed_after_warmup",
        "n_unfinished_in_window",
        "loan_count",
        "return_violations",
    ):
        if int(row[field]) != int(exp[field]):
            return f"{key} {field} mismatch: got {row[field]} expected {exp[field]}"
    got = float(row["mean_pickup_s"])
    want = float(exp["mean_pickup_s"])
    if abs(got - want) > atol:
        return f"{key} mean_pickup_s mismatch: got {got} expected {want} delta={got-want}"
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=float, default=3600.0)
    ap.add_argument("--warmup", type=float, default=300.0)
    ap.add_argument("--rates", default="20,40,60,80,100")
    ap.add_argument("--seeds", default="1,2,3,4,5")
    ap.add_argument("--travel", default="static")
    ap.add_argument("--policies", default=DEFAULT_POLICIES)
    ap.add_argument("--layout-dir", default=str(ROOT / "data" / "lvhm_e_full"))
    ap.add_argument("--out-prefix", default="full_reprobe")
    ap.add_argument("--prior-seed1", default=str(ROOT / "results" / "full_proto.json"))
    ap.add_argument("--pickup-atol", type=float, default=1e-6)
    ap.add_argument("--abort-rss-kib", type=int, default=8 * 1024 * 1024)
    ap.add_argument("--abort-avail-kib", type=int, default=int(1.5 * 1024 * 1024))
    ap.add_argument("--cell-wall-limit-s", type=float, default=20 * 60)
    args = ap.parse_args()
    prefix = Path(args.out_prefix).name
    if any(prefix.startswith(p) for p in PROTECTED_PREFIXES):
        raise SystemExit(f"refusing to write protected prefix: {prefix}")
    policies = [p.strip() for p in args.policies.split(",") if p.strip()]
    rates = [float(x) for x in args.rates.split(",") if x.strip()]
    seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
    layout_dir = Path(args.layout_dir)
    cache = layout_dir / "sp_cache.pkl"
    if not cache.exists():
        raise SystemExit(f"FULL cache missing: {cache}")
    cache_bytes = cache.stat().st_size
    cache_mtime = cache.stat().st_mtime
    prior = load_prior_seed1(Path(args.prior_seed1)) if 1 in seeds else {}

    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    json_path = out_dir / f"{prefix}.json"
    tsv_path = out_dir / f"{prefix}.summary.tsv"
    meta_path = out_dir / f"{prefix}.meta.json"
    memlog_path = out_dir / f"{prefix}.memlog.tsv"
    memlog_path.write_text(
        "seq\tpolicy\trate_per_min\tseed\twall_s\trss_kib\tmem_available_kib\tpeak_rss_kib\tmin_avail_kib\n",
        encoding="utf-8",
    )

    planned = len(rates) * len(policies) * len(seeds)
    rows: list[dict] = []
    t0 = time.perf_counter()
    peak_rss = rss_kib()
    min_avail = mem_avail_kib()
    aborted = None
    seed1_ok = None
    cache_reused = True
    print(
        f"start mem_avail_kib={min_avail} rss_kib={peak_rss} "
        f"cache_bytes={cache_bytes} cache={cache}",
        flush=True,
    )
    meta = {
        "unofficial": True,
        "not_paper_official": True,
        "horizon_s": args.horizon,
        "warmup_s": args.warmup,
        "travel": args.travel,
        "rates": rates,
        "policies": policies,
        "seeds": seeds,
        "layout_dir": str(layout_dir),
        "cache_path": str(cache),
        "cache_bytes_start": cache_bytes,
        "cache_reused": True,
        "n_runs_planned": planned,
        "n_runs_finished": 0,
        "aborted": None,
        "seed1_match": None,
        "seed1_mismatch": None,
        "peak_rss_kib": peak_rss,
        "mem_available_start_kib": min_avail,
        "mem_available_min_kib": min_avail,
        "cell_wall_limit_s": args.cell_wall_limit_s,
    }
    flush(rows, json_path, tsv_path, meta, meta_path)

    # Seed 1 first so a mismatch can stop the run before seeds 2-5.
    ordered_seeds = [s for s in seeds if s == 1] + [s for s in seeds if s != 1]
    seq = 0
    for seed in ordered_seeds:
        for rate in rates:
            if aborted:
                break
            for pol in policies:
                avail = mem_avail_kib()
                rss = rss_kib()
                peak_rss = max(peak_rss, rss)
                min_avail = min(min_avail, avail)
                if rss >= args.abort_rss_kib or avail <= args.abort_avail_kib:
                    aborted = (
                        f"memory abort before {pol} rate={rate} seed={seed}: "
                        f"rss={rss} avail={avail}"
                    )
                    print(aborted, flush=True)
                    break
                print(
                    f"REPROBE {pol} rate={rate} seed={seed} avail_kib={avail}",
                    flush=True,
                )
                row = run_one(
                    pol,
                    args.horizon,
                    args.warmup,
                    rate,
                    seed,
                    travel_mode=args.travel,
                    layout_dir=str(layout_dir),
                )
                wall = float(row.get("wall_s") or 0.0)
                if wall > args.cell_wall_limit_s:
                    aborted = (
                        f"cell wall abort after {pol} rate={rate} seed={seed}: "
                        f"wall_s={wall} limit={args.cell_wall_limit_s}"
                    )
                    print(aborted, flush=True)
                after_rss = rss_kib()
                after_avail = mem_avail_kib()
                peak_rss = max(peak_rss, after_rss)
                min_avail = min(min_avail, after_avail)
                # Cache must not have been rewritten.
                st = cache.stat()
                if st.st_size != cache_bytes or st.st_mtime != cache_mtime:
                    cache_reused = False
                    aborted = (
                        f"cache file changed during run: size {st.st_size} "
                        f"(was {cache_bytes}), mtime {st.st_mtime}"
                    )
                    print(aborted, flush=True)
                row["cache_reused"] = cache_reused and cache.exists()
                row["rss_kib_after"] = after_rss
                row["mem_available_kib"] = after_avail
                rows.append(row)
                seq += 1
                with memlog_path.open("a", encoding="utf-8") as fh:
                    fh.write(
                        f"{seq}\t{pol}\t{rate}\t{seed}\t{wall:.6f}\t"
                        f"{after_rss}\t{after_avail}\t{peak_rss}\t{min_avail}\n"
                    )
                meta.update(
                    {
                        "n_runs_finished": len(rows),
                        "aborted": aborted,
                        "cache_reused": cache_reused,
                        "cache_bytes_end": st.st_size,
                        "peak_rss_kib": peak_rss,
                        "mem_available_min_kib": min_avail,
                        "wall_s": time.perf_counter() - t0,
                    }
                )
                flush(rows, json_path, tsv_path, meta, meta_path)
                print(
                    f"  pickup={row.get('mean_pickup_s')} "
                    f"unfin={row.get('n_unfinished_in_window')} "
                    f"loans={row.get('loan_count')} viol={row.get('return_violations')} "
                    f"deadlock={row.get('deadlock')} wall={wall} rss={after_rss}",
                    flush=True,
                )
                if seed == 1:
                    mismatch = compare_seed1(row, prior, atol=args.pickup_atol)
                    if mismatch:
                        seed1_ok = False
                        aborted = f"seed-1 mismatch vs {args.prior_seed1}: {mismatch}"
                        meta["seed1_match"] = False
                        meta["seed1_mismatch"] = mismatch
                        flush(rows, json_path, tsv_path, meta, meta_path)
                        print(aborted, flush=True)
                        break
                if aborted:
                    break
            if aborted:
                break
        if aborted:
            break
        if seed == 1 and seed1_ok is not False:
            seed1_ok = True
            meta["seed1_match"] = True
            meta["seed1_mismatch"] = None
            flush(rows, json_path, tsv_path, meta, meta_path)
            print("seed-1 matched prior full_proto.summary.tsv", flush=True)

    meta.update(
        {
            "n_runs_finished": len(rows),
            "aborted": aborted,
            "seed1_match": seed1_ok,
            "cache_reused": cache_reused,
            "peak_rss_kib": peak_rss,
            "mem_available_min_kib": min_avail,
            "wall_s": time.perf_counter() - t0,
            "n_deadlocks": sum(1 for r in rows if r.get("deadlock")),
        }
    )
    flush(rows, json_path, tsv_path, meta, meta_path)
    print("wrote", json_path)
    print("wrote", tsv_path)
    print("wrote", meta_path)
    print("wrote", memlog_path)
    if aborted:
        raise SystemExit(3)


if __name__ == "__main__":
    main()

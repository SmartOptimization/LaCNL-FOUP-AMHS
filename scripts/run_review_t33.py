#!/usr/bin/env python3
"""t33u experiments. Writes only results/review_t33_*. Never overwrites
protected prefixes. Official policy restats must match protected pickups.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_skeleton import (  # noqa: E402
    HOTSPOT_SWITCH_S,
    generate_hotspot_requests,
    generate_requests,
    run_one,
)

FORBIDDEN = (
    "det_sweep_",
    "sweep_",
    "ablation_",
    "zcu_sweep_",
    "full_phase0_",
    "full_proto_",
    "full_reprobe_",
    "full_reprobe.",
    "review_r6_",
    "review_full_ablation_",
)

HORIZON = 3600.0
WARMUP = 300.0
FULL_LAYOUT = ROOT / "data" / "lvhm_e_full"
SEEDS = [1, 2, 3, 4, 5]
OFFICIAL = {
    "nearest_idle": "full_reprobe",
    "lend_lookahead": "full_reprobe",
    "lend_demand": "full_reprobe",
    "lend_demand_rigid": "ablation",
    "lend_demand_nf": "ablation",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def assert_prefix(path: Path, prefix: str) -> Path:
    name = path.name
    if not name.startswith(prefix):
        raise SystemExit(f"refusing to write {path}: prefix must start with {prefix}")
    for bad in FORBIDDEN:
        if name.startswith(bad):
            raise SystemExit(f"refusing to write protected {path}")
    return path


def flush_json(path: Path, rows: list) -> None:
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")


def load_index(path: Path):
    rows = json.loads(path.read_text())
    idx = {}
    for r in rows:
        idx[(r["policy"], r.get("travel_mode", "static"), float(r["rate_per_min"]), int(r["seed"]))] = r
    return idx


def check_official(got, want, tag):
    keys = [
        "mean_pickup_s",
        "loan_count",
        "n_unfinished_in_window",
        "return_violations",
    ]
    diffs = []
    for k in keys:
        if k not in want:
            continue
        a, b = got[k], want[k]
        if isinstance(a, int) or isinstance(b, int):
            if a != b:
                diffs.append(f"{k} {a} != {b}")
        elif abs(float(a) - float(b)) > 1e-9:
            diffs.append(f"{k} {a} != {b}")
    if diffs:
        raise SystemExit(f"IDENTITY FAIL {tag}: " + "; ".join(diffs))


def run_cells(cells, prefix, layout_dir, identity=None, request_mode="default"):
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    raw_path = assert_prefix(out_dir / f"{prefix}_raw.json", prefix)
    meta_path = assert_prefix(out_dir / f"{prefix}_meta.json", prefix)
    log_path = assert_prefix(out_dir / f"{prefix}_memlog.tsv", prefix)
    rows = []
    if raw_path.exists():
        rows = json.loads(raw_path.read_text())
    done = {
        (r["policy"], r.get("travel_mode", "static"), float(r["rate_per_min"]), int(r["seed"]), r.get("request_mode", "default"))
        for r in rows
    }
    stream_cache = {}
    with log_path.open("a", encoding="utf-8") as log:
        if log_path.stat().st_size == 0:
            log.write("event\ttravel\trate\tseed\tpolicy\tmode\twall_s\n")
        t_all = time.perf_counter()
        for pol, travel, rate, seed in cells:
            key = (pol, travel, float(rate), int(seed), request_mode)
            if key in done:
                print(f"skip {key}", flush=True)
                continue
            reqs = None
            if request_mode == "hotspot":
                ck = (float(rate), int(seed))
                if ck not in stream_cache:
                    n_req = int(rate * (HORIZON / 60.0) * 2) + 50
                    stream_cache[ck] = [
                        r
                        for r in generate_hotspot_requests(
                            # build via a dummy run_one? cheaper: generate from layout ports
                            _ports(),
                            n_req,
                            rate,
                            seed,
                            switch_s=HOTSPOT_SWITCH_S,
                        )
                        if r.t_arrive <= HORIZON
                    ]
                reqs = stream_cache[ck]
            t0 = time.perf_counter()
            row = run_one(
                pol,
                HORIZON,
                WARMUP,
                float(rate),
                int(seed),
                travel_mode=travel,
                layout_dir=layout_dir,
                requests=reqs,
                request_mode=request_mode,
            )
            wall = time.perf_counter() - t0
            if identity is not None and (pol, travel, float(rate), int(seed)) in identity:
                check_official(row, identity[(pol, travel, float(rate), int(seed))], key)
                row["identity_ok"] = True
            rows.append(row)
            done.add(key)
            flush_json(raw_path, rows)
            log.write(f"done\t{travel}\t{rate}\t{seed}\t{pol}\t{request_mode}\t{wall:.3f}\n")
            log.flush()
            pu = row["mean_pickup_s"]
            un = row["n_unfinished_in_window"]
            print(
                f"  {pol} {travel} r{rate} s{seed} {request_mode}: "
                f"pickup={pu:.3f} unfin={un} wall={wall:.1f}s",
                flush=True,
            )
        meta = {
            "prefix": prefix,
            "n_rows": len(rows),
            "elapsed_s": time.perf_counter() - t_all,
            "sha256": sha256(raw_path) if raw_path.exists() else None,
        }
        flush_json(meta_path, [meta])
    return rows


_PORTS = None


def _ports():
    global _PORTS
    if _PORTS is None:
        from amhs.layout import get_layout

        _PORTS = get_layout(FULL_LAYOUT)["ports"]
    return _PORTS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--phase",
        default="all",
        choices=["all", "restat", "variants", "hotspot", "smoke"],
    )
    args = ap.parse_args()

    reprobe = load_index(ROOT / "results" / "full_reprobe.json")
    ablation = load_index(ROOT / "results" / "review_full_ablation_raw.json")
    identity = {}
    # prefer ablation for fields such as empty_travel when both exist
    for src in (reprobe, ablation):
        for k, r in src.items():
            if k[0] in OFFICIAL:
                identity[k] = r

    if args.phase in ("all", "smoke", "restat"):
        restat_pols = ["nearest_idle", "lend_demand_rigid", "lend_demand", "lend_demand_nf"]
        cells = [(p, "static", 100, s) for s in SEEDS for p in restat_pols]
        if args.phase == "smoke":
            cells = [("lend_demand", "static", 100, 1)]
        print(f"PHASE restat {len(cells)} cells", flush=True)
        run_cells(cells, "review_t33_full_restat", FULL_LAYOUT, identity=identity)

    if args.phase in ("all", "variants"):
        pols = ["lend_demand_r", "lend_demand_c", "shared_lookahead"]
        cells = [(p, "static", rate, s) for rate in (60, 80, 100) for s in SEEDS for p in pols]
        print(f"PHASE variants {len(cells)} cells", flush=True)
        run_cells(cells, "review_t33_full_variants", FULL_LAYOUT)

    if args.phase in ("all", "hotspot"):
        # Four main policies at 80 and 100; new variants at 100 only first,
        # then 80 if we still want them (included here; cheap enough).
        main_pols = ["nearest_idle", "lend_demand_rigid", "lend_demand", "lend_demand_nf"]
        extra = ["lend_demand_r", "lend_demand_c", "shared_lookahead"]
        cells = []
        for rate in (100, 80):
            for s in SEEDS:
                for p in main_pols + extra:
                    cells.append((p, "static", rate, s))
        print(f"PHASE hotspot {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t33_hotspot",
            FULL_LAYOUT,
            request_mode="hotspot",
        )
    print("DONE", args.phase, flush=True)


if __name__ == "__main__":
    main()

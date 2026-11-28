#!/usr/bin/env python3
"""t35u experiments. Writes only results/review_t35_*. Never overwrites
protected or t33 prefixes. Official-policy restats must match frozen
pickups with identity diff 0.0; otherwise stop.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from run_skeleton import (  # noqa: E402
    HOTSPOT_SWITCH_S,
    generate_hotspot_requests,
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
    "review_t33_",
)

HORIZON = 3600.0
WARMUP = 300.0
FULL_LAYOUT = ROOT / "data" / "lvhm_e_full"
R6_LAYOUT = ROOT / "data" / "reduced"
SEEDS = [1, 2, 3, 4, 5]
HOTSPOT_OFFICIAL = [
    "nearest_idle",
    "lend_demand_rigid",
    "lend_demand",
    "lend_demand_nf",
    "lend_demand_r",
    "lend_demand_c",
    "shared_lookahead",
]
IDENTITY_KEYS = [
    "mean_pickup_s",
    "loan_count",
    "n_unfinished_in_window",
    "return_violations",
    "n_commanded_recalls",
    "n_loaded_recalls",
    "n_empty_returns_cmd",
    "n_late_recalls",
    "empty_travel_ratio",
]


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
    if not name.startswith("review_t35_"):
        raise SystemExit(f"refusing to write {path}: must start with review_t35_")
    return path


def flush_json(path: Path, rows: list) -> None:
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")


def load_index(path: Path, request_mode=None):
    rows = json.loads(path.read_text())
    idx = {}
    for r in rows:
        mode = r.get("request_mode", "default")
        if request_mode is not None and mode != request_mode and "request_mode" in r:
            # t33 hotspot rows may omit request_mode; allow either
            pass
        key = (
            r["policy"],
            r.get("travel_mode", "static"),
            float(r["rate_per_min"]),
            int(r["seed"]),
            r.get("request_mode", "default"),
        )
        idx[key] = r
        # also index without request_mode for official/t33 matching
        idx[(r["policy"], r.get("travel_mode", "static"), float(r["rate_per_min"]), int(r["seed"]))] = r
    return idx


def check_official(got, want, tag):
    diffs = []
    for k in IDENTITY_KEYS:
        if k not in want:
            continue
        if k not in got:
            diffs.append(f"{k} missing in new row")
            continue
        a, b = got[k], want[k]
        if a is None or b is None:
            if a != b:
                diffs.append(f"{k} {a} != {b}")
            continue
        if isinstance(a, int) or isinstance(b, int):
            if int(a) != int(b):
                diffs.append(f"{k} {a} != {b}")
        elif abs(float(a) - float(b)) > 1e-9:
            diffs.append(f"{k} {a} != {b}")
    if diffs:
        raise SystemExit(f"IDENTITY FAIL {tag}: " + "; ".join(diffs))


def run_cells(
    cells,
    prefix,
    layout_dir,
    identity=None,
    request_mode="default",
):
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    raw_path = assert_prefix(out_dir / f"{prefix}_raw.json", prefix)
    meta_path = assert_prefix(out_dir / f"{prefix}_meta.json", prefix)
    log_path = assert_prefix(out_dir / f"{prefix}_memlog.tsv", prefix)
    rows = []
    if raw_path.exists():
        rows = json.loads(raw_path.read_text())
    done = {
        (
            r["policy"],
            r.get("travel_mode", "static"),
            float(r["rate_per_min"]),
            int(r["seed"]),
            r.get("request_mode", "default"),
        )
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
            ident_key = (pol, travel, float(rate), int(seed))
            ident_key_mode = (pol, travel, float(rate), int(seed), request_mode)
            if identity is not None:
                want = identity.get(ident_key_mode) or identity.get(ident_key)
                if want is not None:
                    check_official(row, want, key)
                    row["identity_ok"] = True
            rows.append(row)
            done.add(key)
            flush_json(raw_path, rows)
            log.write(f"done\t{travel}\t{rate}\t{seed}\t{pol}\t{request_mode}\t{wall:.3f}\n")
            log.flush()
            pu = row["mean_pickup_s"]
            un = row["n_unfinished_in_window"]
            cmd = row.get("n_commanded_recalls")
            late = row.get("n_late_recalls")
            print(
                f"  {pol} {travel} r{rate} s{seed} {request_mode}: "
                f"pickup={pu:.3f} unfin={un} cmd={cmd} late={late} wall={wall:.1f}s",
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
        choices=["all", "smoke", "pr_stationary", "hotspot", "r6"],
    )
    args = ap.parse_args()

    reprobe = load_index(ROOT / "results" / "full_reprobe.json")
    ablation = load_index(ROOT / "results" / "review_full_ablation_raw.json")
    official_id = {}
    for src in (reprobe, ablation):
        for k, r in src.items():
            official_id[k] = r

    t33_hot = load_index(ROOT / "results" / "review_t33_hotspot_raw.json")

    if args.phase in ("all", "smoke"):
        # Official demand-driven identity, then a DD-PR smoke on the same cell.
        print("PHASE smoke official lend_demand static 100 seed 1", flush=True)
        run_cells(
            [("lend_demand", "static", 100, 1)],
            "review_t35_smoke",
            FULL_LAYOUT,
            identity=official_id,
        )
        print("PHASE smoke lend_demand_pr static 100 seed 1", flush=True)
        run_cells(
            [("lend_demand_pr", "static", 100, 1)],
            "review_t35_smoke",
            FULL_LAYOUT,
        )

    if args.phase in ("all", "pr_stationary"):
        cells = [
            (p, "static", rate, s)
            for rate in (60, 80, 100)
            for s in SEEDS
            for p in ("lend_demand_pr",)
        ]
        print(f"PHASE pr_stationary {len(cells)} cells", flush=True)
        run_cells(cells, "review_t35_pr_stationary", FULL_LAYOUT)

    if args.phase in ("all", "hotspot"):
        pols = HOTSPOT_OFFICIAL + ["lend_demand_pr"]
        cells = [
            (p, "static", rate, s)
            for rate in (100, 80)
            for s in SEEDS
            for p in pols
        ]
        print(f"PHASE hotspot {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t35_hotspot",
            FULL_LAYOUT,
            identity=t33_hot,
            request_mode="hotspot",
        )

    if args.phase in ("all", "r6"):
        r6_id = load_index(ROOT / "results" / "review_r6_raw.json")
        cells = []
        for travel in ("static", "rail_capacity"):
            for rate in (4, 6, 8, 10, 12):
                for s in SEEDS:
                    for p in ("lend_demand", "lend_demand_rigid", "lend_demand_nf"):
                        cells.append((p, travel, rate, s))
        print(f"PHASE r6 {len(cells)} cells", flush=True)
        run_cells(cells, "review_t35_r6", R6_LAYOUT, identity=r6_id)

    print("DONE", args.phase, flush=True)


if __name__ == "__main__":
    main()

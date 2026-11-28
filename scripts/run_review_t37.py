#!/usr/bin/env python3
"""t37u recall-window re-aggregation. Writes only results/review_t37_*.
Never overwrites protected, t33, t35, or t36 prefixes. Official pickups and
recall counters must match the t36 audit identity keys (diff 0.0).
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
    "review_t35_",
    "review_t36_",
)

HORIZON = 3600.0
WARMUP = 300.0
FULL_LAYOUT = ROOT / "data" / "lvhm_e_full"
R6_LAYOUT = ROOT / "data" / "reduced"
SEEDS = [1, 2, 3, 4, 5]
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
    if not name.startswith("review_t37_"):
        raise SystemExit(f"refusing to write {path}: must start with review_t37_")
    return path


def flush_json(path: Path, rows: list) -> None:
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")


def load_index(path: Path):
    rows = json.loads(path.read_text())
    if isinstance(rows, dict):
        for k in ("rows", "results", "data", "runs", "raw"):
            if k in rows and isinstance(rows[k], list):
                rows = rows[k]
                break
        else:
            raise SystemExit(f"cannot index {path}")
    idx = {}
    for r in rows:
        key = (
            r["policy"],
            r.get("travel_mode", "static"),
            float(r["rate_per_min"]),
            int(r["seed"]),
            r.get("request_mode", "default"),
        )
        idx[key] = r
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
        try:
            fa, fb = float(a), float(b)
        except (TypeError, ValueError):
            if a != b:
                diffs.append(f"{k} {a} != {b}")
            continue
        if abs(fa - fb) > 1e-9:
            diffs.append(f"{k} {a} != {b}")
    if diffs:
        raise SystemExit(f"IDENTITY FAIL {tag}: " + "; ".join(diffs))


def _cell_job(args):
    pol, travel, rate, seed, request_mode, frac, layout_dir = args
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_skeleton import generate_hotspot_requests, run_one, HOTSPOT_SWITCH_S
    from pathlib import Path as P

    layout_dir = P(layout_dir)
    reqs = None
    if request_mode in ("hotspot", "hotspot_fixed_a", "hotspot_fixed_b"):
        n_req = int(rate * (HORIZON / 60.0) * 2) + 50
        from amhs.layout import get_layout

        ports = get_layout(layout_dir)["ports"]
        fixed = None
        if request_mode == "hotspot_fixed_a":
            fixed = "A"
        elif request_mode == "hotspot_fixed_b":
            fixed = "B"
        reqs = [
            r
            for r in generate_hotspot_requests(
                ports, n_req, rate, seed, switch_s=HOTSPOT_SWITCH_S, fixed=fixed
            )
            if r.t_arrive <= HORIZON
        ]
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
        future_request_frac=float(frac),
    )
    row["wall_s_cell"] = time.perf_counter() - t0
    return row


def run_cells(cells, prefix, layout_dir, identity=None, request_mode="default", future_request_frac=1.0, workers=1):
    from concurrent.futures import ProcessPoolExecutor, as_completed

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
            float(r.get("future_request_frac", 1.0)),
        )
        for r in rows
    }
    pending = []
    for item in cells:
        if len(item) == 4:
            pol, travel, rate, seed = item
            mode, frac = request_mode, future_request_frac
        else:
            pol, travel, rate, seed, mode, frac = item
        key = (pol, travel, float(rate), int(seed), mode, float(frac))
        if key in done:
            print(f"skip {key}", flush=True)
            continue
        pending.append((pol, travel, float(rate), int(seed), mode, float(frac), str(layout_dir)))

    t_all = time.perf_counter()
    if not log_path.exists():
        log_path.write_text("event\ttravel\trate\tseed\tpolicy\tmode\tfrac\twall_s\n", encoding="utf-8")

    def accept(row):
        if identity is not None:
            key5 = (
                row["policy"],
                row.get("travel_mode", "static"),
                float(row["rate_per_min"]),
                int(row["seed"]),
                row.get("request_mode", "default"),
            )
            key4 = (
                row["policy"],
                row.get("travel_mode", "static"),
                float(row["rate_per_min"]),
                int(row["seed"]),
            )
            want = identity.get(key5) or identity.get(key4)
            if want is None:
                raise SystemExit(f"IDENTITY missing frozen row for {key5}")
            check_official(row, want, key5)
            row["identity_ok"] = True
        rows.append(row)
        flush_json(raw_path, rows)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(
                "\t".join(
                    [
                        "done",
                        str(row.get("travel_mode")),
                        str(row.get("rate_per_min")),
                        str(row.get("seed")),
                        str(row.get("policy")),
                        str(row.get("request_mode")),
                        str(row.get("future_request_frac")),
                        f"{row.get('wall_s_cell', 0):.3f}",
                    ]
                )
                + "\n"
            )

    if workers <= 1 or len(pending) <= 1:
        for args in pending:
            print("run", args[:6], flush=True)
            accept(_cell_job(args))
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_cell_job, args): args for args in pending}
            for fut in as_completed(futs):
                args = futs[fut]
                print("done", args[:6], flush=True)
                accept(fut.result())

    meta = [
        {
            "prefix": prefix,
            "n_rows": len(rows),
            "elapsed_s": time.perf_counter() - t_all,
            "sha256": sha256(raw_path) if raw_path.exists() else None,
        }
    ]
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"WROTE {raw_path} n={len(rows)} elapsed={meta[0]['elapsed_s']:.1f}s", flush=True)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--phase",
        default="audit",
        choices=["audit", "audit_hotspot", "audit_stationary", "audit_r6"],
    )
    ap.add_argument("--workers", type=int, default=7)
    args = ap.parse_args()
    workers = max(1, args.workers)
    deadline_pols = ("lend_demand", "lend_demand_c", "lend_demand_pr", "lend_demand_rigid")

    if args.phase in ("audit", "audit_hotspot"):
        ident = load_index(ROOT / "results" / "review_t36_audit_hotspot_raw.json")
        cells = [
            (p, "static", rate, s)
            for rate in (100, 80)
            for s in SEEDS
            for p in deadline_pols
        ]
        print(f"PHASE audit_hotspot {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t37_audit_hotspot",
            FULL_LAYOUT,
            identity=ident,
            request_mode="hotspot",
            workers=workers,
        )

    if args.phase in ("audit", "audit_stationary"):
        ident = load_index(ROOT / "results" / "review_t36_audit_stationary_raw.json")
        cells = [
            (p, "static", rate, s)
            for rate in (60, 80, 100)
            for s in SEEDS
            for p in deadline_pols
        ]
        print(f"PHASE audit_stationary {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t37_audit_stationary",
            FULL_LAYOUT,
            identity=ident,
            request_mode="default",
            workers=workers,
        )

    if args.phase in ("audit", "audit_r6"):
        ident = load_index(ROOT / "results" / "review_t36_audit_r6_raw.json")
        cells = [
            (p, travel, rate, s)
            for travel in ("static", "rail_capacity")
            for rate in (4, 6, 8, 10, 12)
            for s in SEEDS
            for p in ("lend_demand", "lend_demand_rigid")
        ]
        print(f"PHASE audit_r6 {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t37_audit_r6",
            R6_LAYOUT,
            identity=ident,
            request_mode="default",
            workers=workers,
        )

    print("DONE", args.phase, flush=True)


if __name__ == "__main__":
    main()

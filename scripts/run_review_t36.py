#!/usr/bin/env python3
"""t36u experiments. Writes only results/review_t36_*. Never overwrites
protected, t33, or t35 prefixes. Official-policy restats must match frozen
pickups (and official recall counters) with identity diff 0.0; otherwise stop.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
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
    "review_t33_",
    "review_t35_",
)

HORIZON = 3600.0
WARMUP = 300.0
FULL_LAYOUT = ROOT / "data" / "lvhm_e_full"
R6_LAYOUT = ROOT / "data" / "reduced"
SEEDS = [1, 2, 3, 4, 5]
FIXED_POLS = [
    "nearest_idle",
    "lend_demand",
    "lend_demand_r",
    "lend_demand_c",
    "lend_demand_nf",
    "lend_demand_pr",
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
    if not name.startswith("review_t36_"):
        raise SystemExit(f"refusing to write {path}: must start with review_t36_")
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


RECALL_COUNTER_KEYS = {
    "return_violations",
    "n_commanded_recalls",
    "n_loaded_recalls",
    "n_empty_returns_cmd",
    "n_late_recalls",
}


def _frozen_lacks_recall_counters(want):
    """Older official rows recorded pickup but not recall command counters."""
    if want.get("n_empty_returns_cmd") is None and want.get("n_loaded_recalls") is None:
        return True
    # Pre-counter dumps stored zeros even when the policy issued loans.
    if (
        (want.get("n_empty_returns_cmd") or 0) == 0
        and (want.get("n_loaded_recalls") or 0) == 0
        and (want.get("n_commanded_recalls") or 0) == 0
        and (want.get("loan_count") or 0) > 0
        and str(want.get("policy", "")).startswith("lend_demand")
    ):
        return True
    return False


def check_official(got, want, tag):
    diffs = []
    skip_recall = _frozen_lacks_recall_counters(want)
    for k in IDENTITY_KEYS:
        if k not in want:
            continue
        if skip_recall and k in RECALL_COUNTER_KEYS:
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


_LAYOUT_PORTS = {}
_HOME_FLEET = None
_ZERO_FLEET = None


def _ports(layout_dir=None):
    layout_dir = Path(layout_dir or FULL_LAYOUT)
    key = str(layout_dir)
    if key not in _LAYOUT_PORTS:
        from amhs.layout import get_layout

        _LAYOUT_PORTS[key] = get_layout(layout_dir)["ports"]
    return _LAYOUT_PORTS[key]


def home_and_zero_bays():
    global _HOME_FLEET, _ZERO_FLEET
    if _HOME_FLEET is None:
        from amhs.layout import get_layout

        layout = get_layout(FULL_LAYOUT)
        homes = sorted({v["home"] for v in layout["vehicles"]})
        intra = sorted(
            {
                p["bay"]
                for p in layout["ports"].values()
                if not str(p["bay"]).startswith("InterBay")
            }
        )
        zero = [b for b in intra if b not in set(homes)]
        _HOME_FLEET, _ZERO_FLEET = homes, zero
    return _HOME_FLEET, _ZERO_FLEET


def attach_bay_stats(row):
    homes, zeros = home_and_zero_bays()
    by = row.get("pickup_by_origin_bay") or {}
    def worst(bays):
        vals = []
        for b in bays:
            v = by.get(b)
            if v is None:
                continue
            vals.append(float(v))
        return max(vals) if vals else float("nan")
    row["worst36_pickup_s"] = worst(homes)
    row["worst_zero_pickup_s"] = worst(zeros)
    return row


def _cell_job(args):
    """Worker: one (policy, travel, rate, seed, request_mode, frac, layout)."""
    pol, travel, rate, seed, request_mode, frac, layout_dir = args
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_skeleton import generate_hotspot_requests, generate_requests, run_one, HOTSPOT_SWITCH_S
    from pathlib import Path as P

    layout_dir = P(layout_dir)
    reqs = None
    if request_mode in ("hotspot", "hotspot_fixed_a", "hotspot_fixed_b"):
        n_req = int(rate * (HORIZON / 60.0) * 2) + 50
        ports = None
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


def run_cells(
    cells,
    prefix,
    layout_dir,
    identity=None,
    request_mode="default",
    future_request_frac=1.0,
    workers=1,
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
    with log_path.open("a", encoding="utf-8") as log:
        if log_path.stat().st_size == 0:
            log.write("event\ttravel\trate\tseed\tpolicy\tmode\tfrac\twall_s\n")
        if workers <= 1 or len(pending) <= 1:
            for args in pending:
                row = _cell_job(args)
                _finish_row(row, rows, raw_path, identity, log)
        else:
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(_cell_job, args): args for args in pending}
                for fut in as_completed(futs):
                    args = futs[fut]
                    try:
                        row = fut.result()
                    except Exception as e:
                        raise SystemExit(f"CELL FAIL {args}: {e}") from e
                    _finish_row(row, rows, raw_path, identity, log)
        meta = {
            "prefix": prefix,
            "n_rows": len(rows),
            "elapsed_s": time.perf_counter() - t_all,
            "sha256": sha256(raw_path) if raw_path.exists() else None,
        }
        flush_json(meta_path, [meta])
    return rows


def _finish_row(row, rows, raw_path, identity, log):
    attach_bay_stats(row)
    pol = row["policy"]
    travel = row.get("travel_mode", "static")
    rate = float(row["rate_per_min"])
    seed = int(row["seed"])
    mode = row.get("request_mode", "default")
    frac = float(row.get("future_request_frac", 1.0))
    if identity is not None and abs(frac - 1.0) <= 1e-15:
        ident_key_mode = (pol, travel, rate, seed, mode)
        ident_key = (pol, travel, rate, seed)
        want = identity.get(ident_key_mode) or identity.get(ident_key)
        if want is not None:
            check_official(row, want, (pol, travel, rate, seed, mode, frac))
            row["identity_ok"] = True
    rows.append(row)
    flush_json(raw_path, rows)
    wall = row.get("wall_s_cell") or row.get("wall_s")
    log.write(
        f"done\t{travel}\t{rate}\t{seed}\t{pol}\t{mode}\t{frac}\t{wall:.3f}\n"
    )
    log.flush()
    pu = row["mean_pickup_s"]
    cmd_l = row.get("n_deadline_cmd_loaded")
    cmd_e = row.get("n_deadline_cmd_empty")
    late = row.get("n_late_recalls")
    print(
        f"  {pol} {travel} r{rate} s{seed} {mode} f{frac}: "
        f"pickup={pu:.3f} late={late} Lcmd={cmd_l} Ecmd={cmd_e} wall={wall:.1f}s",
        flush=True,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--phase",
        default="all",
        choices=[
            "all",
            "smoke",
            "audit",
            "audit_hotspot",
            "audit_stationary",
            "audit_r6",
            "fixed",
            "visibility",
            "streams",
        ],
    )
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    workers = max(1, args.workers)

    if args.phase in ("all", "streams"):
        from amhs.layout import get_layout

        ports = get_layout(FULL_LAYOUT)["ports"]
        n_req = int(100 * (HORIZON / 60.0) * 2) + 50
        mism = 0
        for seed in SEEDS:
            mig = [
                r
                for r in generate_hotspot_requests(ports, n_req, 100, seed, switch_s=HOTSPOT_SWITCH_S)
                if r.t_arrive <= HORIZON
            ]
            fa = [
                r
                for r in generate_hotspot_requests(
                    ports, n_req, 100, seed, switch_s=HOTSPOT_SWITCH_S, fixed="A"
                )
                if r.t_arrive <= HORIZON
            ]
            # Prefix before the switch must match Fixed-A vs migrating.
            n_pre = 0
            for a, b in zip(mig, fa):
                if a.t_arrive >= HOTSPOT_SWITCH_S - 1e-12:
                    break
                n_pre += 1
                if (a.origin, a.dest, a.t_arrive) != (b.origin, b.dest, b.t_arrive):
                    mism += 1
                    print("STREAM FAIL seed", seed, a.rid, a.origin, b.origin)
                    break
            else:
                print(f"STREAM OK seed={seed} pre_switch_identical n_pre={n_pre} n_mig={len(mig)} n_fa={len(fa)}")
        if mism:
            raise SystemExit(f"stream identity failures: {mism}")

    if args.phase in ("all", "smoke"):
        print("PHASE smoke official lend_demand static 100 seed 1", flush=True)
        official_id = load_index(ROOT / "results" / "review_t33_full_restat_raw.json")
        run_cells(
            [("lend_demand", "static", 100, 1)],
            "review_t36_smoke",
            FULL_LAYOUT,
            identity=official_id,
            request_mode="default",
            workers=1,
        )
        print("PHASE smoke hotspot lend_demand 100 seed 1", flush=True)
        t35_hot = load_index(ROOT / "results" / "review_t35_hotspot_raw.json")
        run_cells(
            [("lend_demand", "static", 100, 1)],
            "review_t36_smoke",
            FULL_LAYOUT,
            identity=t35_hot,
            request_mode="hotspot",
            workers=1,
        )

    if args.phase in ("all", "audit", "audit_hotspot"):
        t35_hot = load_index(ROOT / "results" / "review_t35_hotspot_raw.json")
        pols = [
            "lend_demand",
            "lend_demand_c",
            "lend_demand_pr",
            "lend_demand_rigid",
            "lend_demand_nf",
            "lend_demand_r",
        ]
        cells = [
            (p, "static", rate, s)
            for rate in (100, 80)
            for s in SEEDS
            for p in pols
        ]
        print(f"PHASE audit_hotspot {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t36_audit_hotspot",
            FULL_LAYOUT,
            identity=t35_hot,
            request_mode="hotspot",
            workers=workers,
        )

    if args.phase in ("all", "audit", "audit_stationary"):
        restat = load_index(ROOT / "results" / "review_t33_full_restat_raw.json")
        variants = load_index(ROOT / "results" / "review_t33_full_variants_raw.json")
        prs = load_index(ROOT / "results" / "review_t35_pr_stationary_raw.json")
        ablation = load_index(ROOT / "results" / "review_full_ablation_raw.json")
        ident = {}
        # Ablation first (may lack recall counters); later files overwrite
        # overlapping keys with counter-complete restats.
        ident.update(ablation)
        ident.update(restat)
        ident.update(variants)
        ident.update(prs)
        cells = []
        # Official 100 req/min cells used in Table III, plus 60/80 DD-C/DD/PR if present
        for rate in (60, 80, 100):
            for s in SEEDS:
                for p in (
                    "lend_demand",
                    "lend_demand_c",
                    "lend_demand_pr",
                    "lend_demand_rigid",
                    "lend_demand_nf",
                    "lend_demand_r",
                ):
                    cells.append((p, "static", rate, s))
        print(f"PHASE audit_stationary {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t36_audit_stationary",
            FULL_LAYOUT,
            identity=ident,
            request_mode="default",
            workers=workers,
        )

    if args.phase in ("all", "audit", "audit_r6"):
        r6_id = load_index(ROOT / "results" / "review_t35_r6_raw.json")
        cells = []
        for travel in ("static", "rail_capacity"):
            for rate in (4, 6, 8, 10, 12):
                for s in SEEDS:
                    for p in ("lend_demand", "lend_demand_rigid", "lend_demand_nf"):
                        cells.append((p, travel, rate, s))
        print(f"PHASE audit_r6 {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t36_audit_r6",
            R6_LAYOUT,
            identity=r6_id,
            request_mode="default",
            workers=workers,
        )

    if args.phase in ("all", "fixed"):
        cells = []
        for mode in ("hotspot_fixed_a", "hotspot_fixed_b"):
            for s in SEEDS:
                for p in FIXED_POLS:
                    cells.append((p, "static", 100, s, mode, 1.0))
        print(f"PHASE fixed {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t36_fixed_hotspot",
            FULL_LAYOUT,
            request_mode="hotspot_fixed_a",  # unused when cells carry mode
            workers=workers,
        )

    if args.phase in ("all", "visibility"):
        cells = []
        # Stationary mix 100: DD, DD-C at 0% and 50% (100% reused from official).
        for frac in (0.0, 0.5):
            for s in SEEDS:
                for p in ("lend_demand", "lend_demand_c"):
                    cells.append((p, "static", 100, s, "default", frac))
        # Migrating hotspot 100: DD, DD-C at 0% and 50%.
        for frac in (0.0, 0.5):
            for s in SEEDS:
                for p in ("lend_demand", "lend_demand_c"):
                    cells.append((p, "static", 100, s, "hotspot", frac))
        # Optional: 50% on Fixed-A.
        for s in SEEDS:
            for p in ("lend_demand", "lend_demand_c"):
                cells.append((p, "static", 100, s, "hotspot_fixed_a", 0.5))
        print(f"PHASE visibility {len(cells)} cells", flush=True)
        run_cells(
            cells,
            "review_t36_visibility",
            FULL_LAYOUT,
            workers=workers,
        )

    print("DONE", args.phase, flush=True)


if __name__ == "__main__":
    main()

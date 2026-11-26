# Hold-and-wait zone-control (ZCU) travel model (20 Nov 2026, Asia/Shanghai)

This note documents the `--travel zcu` model. It is **not** a paper result
and the smoke numbers below must not be cited in `paper/paper.tex`. Existing
static and rail-capacity sweep tables under `results/sweep_*.json/tsv` and
`results/ablation_*` were not regenerated.

## Model

A vehicle follows the same static shortest-path rail sequence as
`--travel rail_capacity`. Each directed rail is a zone with capacity

```
max(1, floor(length_mm / (SIZE + MIN_DISTANCE)))
```

using the SMAT2022 `VehicleType` values already in `amhs/paths.py`
(SIZE = 784 mm, MIN_DISTANCE = 125 mm).

**Hold-and-wait.** The vehicle keeps its current zone until a slot on the
next zone is granted. The handoff occupies the next zone and only then
releases the current one, atomically (no SimPy yield in between). A vehicle
is therefore never recorded on two zones, and it never releases early in
order to wait. The destination zone remains held during load, unload, and
parking, as in the rail-capacity model.

**Contrast with `--travel rail_capacity`.** That model releases the current
rail *before* waiting for the next, to avoid deadlock. It understates
bumper-to-bumper spillback. `--travel static` and `--travel rail_capacity`
are unchanged.

**Assignment.** The dispatcher’s \(t_\eta\) is still the static shortest-path
time. No online blocking estimate is used. A defensible estimate would have
to be computed from the *current* holds and wait queues; this implementation
does not pretend the dispatcher has future blocking knowledge. Recorded
pickup and delivery include realised zone-wait delay.

Code: `amhs/zcusim.py`, `scripts/run_skeleton.py --travel zcu`,
`scripts/test_zcu_unit.py`, `scripts/run_zcu_smoke.py`.

## Zone definition (what the workbook actually contains)

The SMAT2022 LVHM-E workbook was inspected, not assumed from the WSC paper
alone.

- Sheet `ZCU` has 734 rows and only two columns: `NAME`, `FAB_NAME`. There
  is no rail list, no capacity, and no membership map.
- Sheet `Address` has `ZCU_NAME` and `ZCU_TYPE` (values `STOP`, `RESET`,
  `NONE`). The generic documentation says ZCUs sit at junctions: a vehicle
  arriving at a STOP may be held until it has passed to a RESET, so that a
  second vehicle does not enter the junction at the same time.
- Sheet `Rail` has no ZCU column. No table lists the rails that belong to a
  zone.
- The reduced extract already copies `ZCU_NAME` / `ZCU_TYPE` into
  `data/reduced/nodes.csv`, but that is still a node-level STOP/RESET label,
  not a rail-to-zone map.

Because the workbook does not define multi-rail zones, this model sets

**zone = one directed rail.**

A multi-rail zone map was not invented from STOP/RESET paths. Reconstructing
junction-mutex regions (STOP until RESET) is possible in principle but was
not implemented. Multi-rail zones and SMAT-style junction mutex remain
limitations.

## Deadlock rule

The rail graph is unidirectional and cyclic (intra-bay loops and many
InterBay2 / bay–spine cycles). Retreat is not modelled.

**Prevention invariant.** After the atomic handoff, no directed cycle of
zones may be at capacity. If every slot on a directed cycle is occupied and
every occupant needs the next zone on that cycle, hold-and-wait deadlocks.
A vehicle may therefore take a slot that fills a zone only if that zone does
not close a cycle of otherwise-full zones. A vehicle already on such a cycle
may still rotate: releasing its current zone leaves a hole, so the cycle is
not full after the handoff.

The check is a reachability search on the live subgraph of zones that would
be full after the handoff. All simple cycles are not precomputed (the full
reduced graph has well over 10,000 simple cycles, many longer than 80 rails;
the shortest observed cycle capacity in a bounded enumeration was 36 slots,
which already exceeds the 30-OHT fleet).

**Admission order.** Waiters who fail only the cycle invariant do not block a
later waiter who can legally take the slot (for example a rotator already on
the cycle). Among waiters who pass the invariant, a free slot is granted in
FIFO order.

**Initial placement.** Bootstrap occupies the layout’s start rails without
the cycle invariant (those positions are data). If a start state already
fills a cycle, `filled_cycle_at_start` is set and a deadlock is raised when
those vehicles first try to move. On the reduced 30-OHT extract this did not
happen.

**Detection and failure.** If every waiter is blocked and every occupant of
a needed zone is itself a waiter, the run raises `DeadlockError` with the
wait-for table (who holds what, who waits for what). A parked idle vehicle
is not treated as deadlock, because it may later be assigned a job. The
simulator also bounds `env.run` with a finite until-time, so a missed
detection cannot hang the process. Guard firings are counted in
`n_cycle_guard` and `cycle_guard_wait_s`.

Toy-graph tests in `scripts/test_zcu_unit.py` (not paper results): two
vehicles rotate on a 3-cycle of capacity-1 rails; three vehicles already on
that cycle deadlock with a clear error; an outsider is held on an entry rail
while two insiders rotate (`n_cycle_guard >= 1`); after an insider exits,
the outsider is admitted.

## What is and is not implemented

Implemented:

- `--travel zcu` hold-and-wait, zone = one directed rail
- cycle-fill prevention, deadlock detection, guard counters
- return-deadline accounting unchanged (deadline still uses static eta plus
  slack; the check is on the realised return time)
- `--travel static` and `--travel rail_capacity` left intact

Not implemented:

- Multi-rail zones, or a STOP/RESET junction mutex
- Online blocking in \(t_\eta\)
- Conflict-free routing, reroute, or retreat
- Track buffers
- A full 5×5×4-policy ZCU sweep (not run)

## Smoke test (do not cite)

Command, after `python3 -m venv .venv` and `.venv/bin/pip install simpy`
(SimPy 4.1.2):

```bash
.venv/bin/python scripts/test_zcu_unit.py
.venv/bin/python scripts/run_zcu_smoke.py
```

The smoke runner takes `lend_lookahead`, seed 1, 10 requests/min, horizon
3600 s, warmup 300 s, and runs `--travel rail_capacity` then `--travel zcu`
on that same stream, sequentially. It writes only `results/zcu_smoke.json`
and `results/zcu_smoke.tsv`. It does not write `results/sweep_*` or
`results/ablation_*`. Available RAM at the start of the run was 6.92 GiB
(the skip threshold is 2 GiB). Time stamps are Asia/Shanghai.

Both runs terminated. No deadlock. Return violations 0 in both. ZCU
invariants held: `n_early_release_violations = 0`,
`n_double_hold_violations = 0`, `zcu_invariants_ok = True`,
`filled_cycle_at_start = False`. ZCU recorded `n_hold_while_wait = 382`
(current zone still held while waiting for the next, including same-instant
grants); rail-capacity recorded 0, as expected for release-before-wait.
The cycle guard did not fire (`n_cycle_guard = 0`).

| field | rail_capacity | zcu |
| --- | ---: | ---: |
| n_requests_in_window | 562 | 562 |
| n_completed_after_warmup | 562 | 562 |
| n_unfinished_in_window | 0 | 0 |
| mean_pickup_s | 275.4264514801026 | 275.4264514801026 |
| mean_delivery_s | 381.32115643953523 | 381.32115643953523 |
| mean_block_wait_s | 0.19500251897108264 | 0.19500251897108506 |
| n_rail_waits | 302 | 302 |
| total_block_s | 116.02002750418947 | 116.02002750418947 |
| loan_count | 24 | 24 |
| return_violations | 0 | 0 |
| n_cycle_guard | 0 | 0 |
| n_hold_while_wait | 0 | 382 |
| n_early_release_violations | 0 | 0 |
| deadlock | False | False |
| wall_s (sim.run only) | 0.220 | 0.942 |

On this one stream the realised pickup, delivery, and block-wait totals
matched to ordinary floating-point noise. That is a sanity check on a sparse
30-OHT / 978-rail extract whose shortest enumerated cycle capacity (36) is
already larger than the fleet, so the cycle guard had nothing to refuse and
spillback was not forced. The toy tests are what show the two models
diverging on a tight cycle. **Do not treat the matching means as evidence
that hold-and-wait will not change sweep rankings, and do not cite this
smoke test in the paper.**

## Estimated cost of a full ZCU sweep

A full sweep on the same streams as `scripts/run_congestion_sweep.py` is
5 rates × 5 seeds × 4 policies = 100 runs, horizon 3600 s, warmup 300 s,
sequential (one process).

From the smoke test, one rate-10 `lend_lookahead` ZCU run took 0.942 s
wall after the layout cache was warm, versus 0.220 s for rail-capacity on
the same stream (about 4.3×). A linear scale of 100 × 0.942 s is about
94 s. Allowing slower high-rate streams and first-run cache load, a
sequential ZCU sweep on this box should be on the order of **2–5 minutes**
and well under 1 GiB RSS (the layout cache is 18 MB; the smoke pair
finished in about 1.5 s end-to-end without a noticeable RAM spike). Do
**not** point `run_congestion_sweep.py` at `zcu`: that script overwrites
`results/sweep_congestion_*`, which are the paper’s current rail-capacity
numbers. A future ZCU sweep should write a new prefix such as
`results/zcu_sweep_*`.

The smoke itself was a single sequential process and is complete.

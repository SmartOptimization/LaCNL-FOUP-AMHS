# Intermediate rail-capacity queueing model (11 Nov 2026, Asia/Shanghai)

## What was implemented

Each directed rail is a SimPy FIFO resource. Capacity is
`max(1, floor(length_mm / (SIZE + MIN_DISTANCE)))` with SIZE = 784 mm and
MIN_DISTANCE = 125 mm from the SMAT2022 `VehicleType` sheet. On the reduced
layout this yields 698 capacity-1 rails out of 978, and up to capacity 15 on
the longest InterBay2 segments. A vehicle must obtain a slot before traversing
a rail and keeps the destination rail during load, unload, and parking.

To avoid deadlock on the cyclic bay graph, a vehicle **releases its current
rail before waiting for the next**. This is not hold-and-wait zone control and
not a conflict-free reservation protocol. It understates bumper-to-bumper
spillback. Assignment still uses static shortest-path eta; recorded pickup and
delivery include queueing delay.

Code: `amhs/paths.py`, `amhs/railsim.py`, `scripts/run_skeleton.py --travel rail_capacity`,
`scripts/run_congestion_sweep.py`.

## Sweep

Same rates (4, 6, 8, 10, 12), seeds (1–5), and request streams as the static
sweep; four policies (longest-wait omitted because it coincides with nearest
idle). 100 runs, about 13 s wall time. Tables:
`results/sweep_congestion_summary.md`, `results/sweep_congestion_paired_summary.tsv`.

## What the runs show versus static shortest path

Mean rail-queueing delay is small: about 0.02–0.20 s per completed request
even at 12 req/min. With 30 OHTs on 978 rails, and without spillback, this
extract is not a dense blocking regime. The check is limited.

Qualitative comparisons do **not** reverse:

- Look-ahead without lending is still slightly worse than myopic no-lending.
- Lending still reduces pickup versus the look-ahead ablation. Paired means:
  −3.7, −20.1, −37.2, −49.2, −27.8 s at the five rates (static: −3.8, −19.6,
  −39.0, −60.9, −32.0). The largest benefit shrinks from 60.9 s to 49.2 s
  (rate 10).
- A shared fleet (NIV, no return-home) is still better. The gap widens at
  high load: lending minus NIV is +80.8 s at rate 10 and +36.5 s at rate 12
  (static: +60.5 and +11.4).
- Return violations remain 0.

A hold-and-wait ZCU model could still change rankings. Do not read the modest
block waits as evidence that fab-floor congestion is unimportant.

# Recall time-window audit (t37u)

Date: 2026-11-28. Source: side-effect-free command logs in
`scripts/run_skeleton.py`, rerun under prefix `review_t37_audit_*`.
Frozen official JSON and `review_t36_*` files were read only, never
overwritten. Official pickups and official recall counters matched the
t36 audit identity keys in every cell (diff 0.0). No command was left
unchecked at the end of the drain in any audited cell.

## Official scoring (unchanged in the simulator)

A deadline is armed when an empty return *starts* (demand-stay) or when
a matched-rigid loaned delivery is committed (mandatory empty return).
Official Late/Cmd uses `n_late_recalls / n_empty_returns_cmd`.

- Demand-stay loaded recalls: lateness is planned `t_pick` versus the
  deadline, gated by the *assignment* instant `now >= warmup`.
- Demand-stay empty returns: lateness is *actual* arrival versus the
  deadline, gated by `now >= warmup`.
- Matched rigid: lateness is actual arrival versus the deadline, gated
  by the *loaned job's arrival* `t_arrive >= warmup` (not the check
  instant).
- The official denominator includes commands armed during warmup.
- Official counters therefore mix windows: a warmup-armed command is
  always in the denominator, but a late check during warmup is dropped
  from the numerator.

This is a *deadline-check* metric, not a physical return-overdue rate.
Loaded-recall official lateness uses planned pickup; empty-return
lateness uses actual arrival. Actual loaded-recall misses (pickup
arrival versus the same deadline) remain larger on static travel
(migrating 100 req/min: DD 68 vs 26 planned, DD-C 185 vs 58, DD-PR 72
vs 21; R6 static 53 vs 17). Under rail-capacity, official R6 planned
misses can exceed actual (24 planned vs 11 actual). Official table
metrics are not replaced by actual counts.

## Chosen rule (used in the paper)

**Only deadline-bearing commands armed at or after warmup, tracked
through the fulfillment check.** Unchecked drain leftovers would be
reported separately and not treated as on time; none occurred.

This matches the pickup scoring window (events that start after
warmup) and removes both inconsistencies: warmup-checked lates are
excluded with their commands, and warmup-armed commands that are
checked after warmup no longer sit in the denominator of a
post-warmup rate.

## Where the official window was inconsistent

Warmup-checked lates (in the official denominator, dropped from the
official numerator):

| Setting | Official | Rule A (all, incl. warmup checks) | Rule B (armed after warmup) | Rule C (check after warmup) |
|---|---|---|---|---|
| Stationary DD-C, 100 req/min | 3/4412 | 4/4412 | 3/4401 | 3/4408 |
| R6 DD static, 25 cells | 17/514 | 18/514 | 17/512 | 17/513 |
| R6 DD rail-capacity, 25 cells | 24/507 | 25/507 | 24/505 | 24/506 |

Each is a single warmup-armed, warmup-checked converted loaded recall
(R6: rate 12, seed 4; stationary DD-C: rate 100, seed 3). Official
event logs did not record these as `return_violation_events`.

Warmup-armed, post-warmup-checked lates (in both official numerator
and denominator; excluded under Rule B):

| Setting | Official | Rule B |
|---|---|---|
| Stationary DD, 60 req/min | 1/1023 | 0/1019 |
| Stationary DD-C, 60 req/min | 1/1705 | 0/1701 |
| Stationary DD-PR, 60 req/min | 1/339 | 0/335 |

These three are the same converted loaded recall (vehicle SMT_oht_493,
seed 4, assignment at 307.7 s, planned overshoot 6.755 s). That event
is the previously quoted maximum lateness in the 25 demand-driven
stationary cells. Under Rule B the remaining miss in those cells is
the rate-100 seed-5 event (planned overshoot 4.796 s).

No audited cell had a warmup-checked late *and* a warmup-armed
post-checked late in a way that would change a hotspot Late/Cmd
numerator.

## New Late/Cmd fractions (Rule B) versus official

Totals are five-seed sums, or 25 cells for R6. Unchecked = 0.

### Migrating hotspot, 500-OHT, static

| Policy | Rate | Official | Rule B | Converted (Rule B) |
|---|---:|---|---|---|
| DD | 80 | 6/1329 | 6/1327 | 6/39 |
| DD | 100 | 26/1577 | 26/1560 | 26/76 |
| DD-C | 80 | 29/2882 | 29/2880 | 29/90 |
| DD-C | 100 | 58/4285 | 58/4268 | 58/232 |
| DD-PR | 80 | 13/951 | 13/949 | 13/51 |
| DD-PR | 100 | 21/1218 | 21/1209 | 21/85 |
| MR | 80 | 0/13182 | 0/12364 | — |
| MR | 100 | 0/14924 | 0/13827 | — |

### Stationary 500-OHT, static

| Policy | Rate | Official | Rule B | Converted (Rule B) |
|---|---:|---|---|---|
| DD | 60 | 1/1023 | 0/1019 | 0/2 |
| DD | 80 | 0/1372 | 0/1362 | 0/12 |
| DD | 100 | 1/1258 | 1/1255 | 1/15 |
| DD-C | 60 | 1/1705 | 0/1701 | 0/6 |
| DD-C | 80 | 0/2976 | 0/2966 | 0/22 |
| DD-C | 100 | 3/4412 | 3/4401 | 3/86 |
| DD-PR | 60 | 1/339 | 0/335 | 0/3 |
| DD-PR | 80 | 0/578 | 0/570 | 0/5 |
| DD-PR | 100 | 0/697 | 0/695 | 0/10 |
| MR | 100 | 0/14475 | 0/13632 | — |

Rates 20 and 40 were not re-logged under t37. Official late counts
there are 0 (full_reprobe). Their Rule-B denominators are not
reported.

### R6 30-OHT, 25 cells

| Policy | Travel | Official | Rule B | Converted (Rule B) |
|---|---|---|---|---|
| DD | static | 17/514 | 17/512 | 17/77 |
| DD | rail-capacity | 24/507 | 24/505 | 24/78 |
| MR | static | 0/2876 | 0/2617 | — |
| MR | rail-capacity | 0/2745 | 0/2486 | — |

## Implications for DD vs DD-C vs DD-PR

On the migrating hotspot at 100 req/min the comparison is unchanged in
substance: DD 26/1560 ≈ 1.67%, DD-C 58/4268 ≈ 1.36%, DD-PR 21/1209 ≈
1.74%. DD-C still issues about 2.7 times as many post-warmup
deadline-bearing commands, with more absolute deadline-check misses
and a slightly lower rate. All deadline-check misses remain converted
loaded recalls; completed empty returns were on time. The converted
subset rates are much higher (DD 26/76 ≈ 34.2%, DD-C 58/232 ≈ 25.0%,
DD-PR 21/85 ≈ 24.7%). Official planned deadline-check fulfillment
still does not justify switching the proposed method to DD-C or DD-PR.

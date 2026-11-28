# Recall Late/Cmd statistical audit (t36u)

Date: 2026-11-28. Source: `scripts/run_skeleton.py` plus identity-checked
reruns under prefix `review_t36_audit_*`. Frozen official JSON files were
read only, never overwritten. New four-count fields were added as
side-effect-free instrumentation; official counters and pickups were
required to match frozen t33/t35 values (identity diff 0.0).

## Event rule (from the simulator, not from the PDF)

Demand-driven stay-and-recall policies (`lend_demand`, `lend_demand_c`,
`lend_demand_pr`, and the NF/R siblings) arm a fulfillment deadline only
when an empty return *starts* (travel time to a home stocker plus slack
`σ=60` s). `n_empty_returns_cmd` counts those starts;
`n_commanded_recalls` equals that count in every official demand-family
cell we inspected.

A vehicle already on an open loan (`loan_from` set) may later be assigned
a *home-bay* transport job. That assignment is a loaded recall and closes
the loan. Two disjoint classes exist:

1. **Opportunistic loaded recall.** No deadline has been armed yet
   (`loan_deadline is None`). Counted in `n_loaded_recalls` only. Not a
   deadline-bearing command. Cannot be late.
2. **Converted loaded recall.** An empty return has already started and
   armed a deadline, and a home job is then assigned to that vehicle
   (typically mid-return, because look-ahead still sees a stale
   `free_at`). The command is counted once, in its *final* class
   (loaded). The previously armed deadline is kept for fulfillment.
   Official lateness is a *planned* pickup instant `t_pick` (static
   shortest-path ETA at assignment) versus that deadline. Kind in the
   event log: `loaded_recall`.

If the empty return completes without conversion, lateness is *actual*
arrival at the home stocker versus the same deadline. Kind:
`demand_empty_return`.

Matched rigid return (`lend_demand_rigid`) never converts: every loaned
delivery is followed by a mandatory empty return, the deadline is armed
at that command, `n_loaded_recalls=0`, and official Late/Cmd uses
`n_late_recalls / n_empty_returns_cmd`. The new four-count fields were
wired only on the demand-stay empty-return path, so their `N_cmd^E` is
0 for rigid even though `n_empty_returns_cmd` is the correct
deadline-bearing empty count. Use the official empty-return counter for
rigid.

The paper sentence “during an empty return the vehicle is marked busy so
that it is not offered mid-trip” is incorrect given the current
look-ahead test (`reserved==0` and `free_at` soon). We did **not**
change official `lend_demand` defaults to close that path; conversion is
the event that produces deadline-bearing loaded recalls.

## Official Late/Cmd fractions

Unified rate, no double counting:

    R_late = (N_late^L + N_late^E) / (N_cmd^L + N_cmd^E)

with `N_cmd^L + N_cmd^E = n_empty_returns_cmd` (every deadline is armed
at empty-return start; conversions are moved into `N_cmd^L`). Official
`n_late_recalls` equals `N_late^L` (planned) + `N_late^E` in every
demand-stay cell below. Therefore the previously published fractions
`26/1577`, `58/4285`, `21/1218`, `6/1329`, `13/951`, `1/1258`, `0/697`,
`3/4412`, `17/514`, `24/507`, `0/14475`, `0/14924` **remain numerically
valid**. They were **mislabeled**: the denominator is not “empty returns
as a class disjoint from loaded recalls,” it is the set of
deadline-bearing commands, some of which later converted to loaded
recalls. All official late events were converted loaded-recall planned
misses; completed empty returns were on time (`N_late^E=0`).

Lateness reported in the paper is **planned pickup vs deadline** for
loaded recalls (and actual arrival vs deadline for empty returns, of
which there were none). Under static travel, planned and actual coincide
for unconverted empty returns, but converted mid-return loaded recalls
can have a later *actual* pickup than the planned `t_pick` used in the
official metric, because the empty-return timeout still runs and the
queued home job then applies the travel time computed from a stale
start port. We **do not** silently rewrite official Late/Cmd to actual
arrival; actual counts are recorded only on the new prefix and are
larger. Under rail-capacity, official R6 numbers likewise use planned
(static-ETA) pickup, not rail-delayed actual arrival.

Opportunistic loaded recalls are excluded from the denominator. A policy
that armed no deadline-bearing command (DD-R, DD-NF, NIV, SL) is N/A,
not a zero late rate.

## Four-count tables (five-seed totals)

Identity-checked pickups and official recall counters against frozen
t35/t33 JSON. `N_late^L` below is planned (official). `N_late^L_act` is
informational only.

### Migrating hotspot, 500-OHT, static (review_t36_audit_hotspot)

| Policy | Rate | N_cmd^L | N_cmd^E | N_late^L | N_late^E | Official Late/Cmd | Opp. loaded | N_late^L_act |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| DD | 80 | 40 | 1289 | 6 | 0 | 6/1329 | 1553 | 29 |
| DD | 100 | 79 | 1498 | 26 | 0 | 26/1577 | 2327 | 68 |
| DD-C | 80 | 91 | 2791 | 29 | 0 | 29/2882 | 1141 | 70 |
| DD-C | 100 | 235 | 4050 | 58 | 0 | 58/4285 | 1745 | 185 |
| DD-PR | 80 | 52 | 899 | 13 | 0 | 13/951 | 1589 | 39 |
| DD-PR | 100 | 87 | 1131 | 21 | 0 | 21/1218 | 2328 | 72 |
| DD-R | 80/100 | 0 | 0 | 0 | 0 | N/A | 1930 / 2830 | 0 |
| DD-NF | 80/100 | 0 | 0 | 0 | 0 | N/A | 1976 / 2982 | 0 |
| MR | 80 | 0 | 13182* | 0 | 0 | 0/13182 | 0 | — |
| MR | 100 | 0 | 14924* | 0 | 0 | 0/14924 | 0 | — |

\* Matched rigid: `N_cmd^E` taken from `n_empty_returns_cmd` (mandatory
empty returns; no conversion). The new demand-stay four-count fields are
0 for this policy.

### Stationary 500-OHT (review_t36_audit_stationary; 90/90 identity-ok)

| Policy | Rate | N_cmd^L | N_cmd^E | N_late^L | N_late^E | Official Late/Cmd | Opp. loaded |
|---|---:|---:|---:|---:|---:|---|---:|
| DD | 60 | 4 | 1019 | 1 | 0 | 1/1023 | 363 |
| DD | 80 | 14 | 1358 | 0 | 0 | 0/1372 | (loaded-14) |
| DD | 100 | 15 | 1243 | 1 | 0 | 1/1258 | 1053 |
| DD-C | 60 | 8 | 1697 | 1 | 0 | 1/1705 | 329 |
| DD-C | 80 | 25 | 2951 | 0 | 0 | 0/2976 |  |
| DD-C | 100 | 88 | 4324 | 3 | 0 | 3/4412 |  |
| DD-PR | 60 | 5 | 334 | 1 | 0 | 1/339 | 372 |
| DD-PR | 80 | 6 | 572 | 0 | 0 | 0/578 |  |
| DD-PR | 100 | 10 | 687 | 0 | 0 | 0/697 |  |
| MR | 100 | 0 | 14475* | 0 | 0 | 0/14475 | 0 |

The two misses in the 25 official demand-driven stationary cells are the
rate-60 and rate-100 events (max planned lateness 6.755 s).

### R6 30-OHT, 25 cells (review_t36_audit_r6; 150/150 identity-ok)

| Policy | Travel | N_cmd^L | N_cmd^E | N_late^L plan | N_late^E | Official Late/Cmd | N_late^L actual |
|---|---|---:|---:|---:|---:|---|---:|
| DD | static | 78 | 436 | 17 | 0 | 17/514 | 53 |
| DD | rail-capacity | 79 | 428 | 24 | 0 | 24/507 | 11 |
| MR | static | 0 | 2876* | 0 | 0 | 0/2876 | — |
| MR | rail-capacity | 0 | 2745* | 0 | 0 | 0/2745 | — |
| DD-NF | both | 0 | 0 | 0 | 0 | N/A | 0 |

Under rail-capacity, official Late/Cmd remains planned (static-ETA)
pickup versus the deadline, not rail-delayed actual arrival. Actual
loaded-recall lateness can differ (11 vs 24 planned on rail-capacity;
53 vs 17 on static, where mid-return conversion makes actual later).
Official published fractions are not rewritten.

## Implications for DD vs DD-C vs DD-PR

The command-count comparison that supports keeping demand-driven as the
proposed method is unchanged: at the migrating hotspot, 100 req/min,
DD-C still issues about 2.7 times as many deadline-bearing commands
(4285 vs 1577) and more absolute late events (58 vs 26), with a slightly
lower late *rate* (1.35% vs 1.65%). DD-PR reduces commands (1218) and
has pickup 63.290 vs DD 63.043 (difference 0.247 s; seed std 2.502 vs
1.830), with late rate 21/1218 ≈ 1.72%. Official planned-arrival
fulfillment therefore still does not give a reason to switch the
proposed method to DD-C or DD-PR. The justification remains a tradeoff,
not a claim that DD minimizes mean pickup.


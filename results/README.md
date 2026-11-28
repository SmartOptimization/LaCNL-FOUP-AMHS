# Experimental results (updated 11 Nov 2026, Asia/Shanghai)

Travel model in every run: **static shortest paths on the directed rail graph, no ZCU, no blocking, no conflict-free reservation**. Pickup and delivery times omit congestion delay and must not be read as fab-floor cycle times.

Horizon 3600 s, warmup 300 s, reduced layout SMAT2022-LVHM_E-R6 (6 intra-bays, InterBay2 spine, 30 OHTs). Load/unload 15 s (assumption). Look-ahead horizon 90 s, lending penalty 40 s, reserve R = 1, at most one concurrent outbound loan per bay, no bid if the lender queue is non-empty, mandatory empty return to a home-bay stocker, return deadline = delivery + return travel + 60 s slack.

## Do not use the first skeleton numbers

The first 10 req/min skeleton (now under `obsolete_v1/`) reported mean pickup of about 62 s for `lend_lookahead` versus 171 s for nearest idle. That gap was **invalid**. Look-ahead could reserve a busy OHT while the previous mission process still marked the vehicle idle at completion, so two missions could overlap on the same vehicle. After the fix, a vehicle may have at most one reserved next job; empty travel of that job starts from the port at which the current job ends.

## Policies

| Policy | Meaning |
| --- | --- |
| `nearest_idle` | Fab-wide shared fleet, myopic idle OHT, no home-bay constraint, no mandatory return. |
| `longest_wait` | Same assignment as nearest idle; when several requests wait, serve the oldest first. In this dispatcher the global queue is already arrival-ordered, so the two policies coincide on every run below. They are an **operating-model baseline**, not an ablation of lending. |
| `no_lending` | Myopic, home-bay vehicles only. |
| `lookahead_no_lending` | Same look-ahead assignment as the proposal, home bay only. **This is the protocol ablation.** |
| `lend_lookahead` | Look-ahead over the home bay, plus contract-net lending when no home vehicle is currently idle. |

## Seed-1 confirmation (same settings as the first skeleton)

See `ablation_rate4_seed1.tsv` and `ablation_rate10_seed1.tsv`. After the reservation fix, seed 1 at 10 req/min is:

| policy | completed | unfinished | mean pickup s | mean delivery s | loans | return viol. | loan-overlap wait s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| nearest_idle | 562 | 0 | 180.343 | 286.136 | 0 | 0 | 0 |
| no_lending | 562 | 0 | 326.492 | 432.286 | 0 | 0 | 0 |
| lookahead_no_lending | 562 | 0 | 332.203 | 437.997 | 0 | 0 | 0 |
| lend_lookahead | 562 | 0 | 273.556 | 379.350 | 26 | 0 | 0.989 |

Completed counts include in-window arrivals that finish after the horizon (the simulator drains 1800 s). All four policies finish the same 562 seed-1 requests.

## Multi-rate, multi-seed sweep

Rates 4, 6, 8, 10, 12 requests/min; seeds 1–5; 125 runs. Canonical files:

- `sweep_raw.json` — one record per run
- `sweep_summary.tsv`, `sweep_summary.json`, `sweep_summary.md` — mean and sample standard deviation over seeds
- `sweep_paired.json`, `sweep_paired_summary.tsv` — paired deltas on the same (rate, seed) request stream

Mean (sample std) pickup time in seconds:

| rate | nearest_idle | no_lending | lookahead_no_lending | lend_lookahead | loans (lend) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 23.5 (1.7) | 69.3 (3.4) | 74.4 (4.1) | 70.6 (1.9) | 3.4 (1.9) |
| 6 | 27.3 (2.1) | 85.6 (6.6) | 91.2 (6.7) | 71.6 (1.3) | 26.0 (7.3) |
| 8 | 33.3 (2.1) | 121.1 (21.3) | 127.8 (21.3) | 88.8 (8.6) | 45.2 (6.3) |
| 10 | 130.4 (45.1) | 245.8 (50.1) | 251.8 (51.2) | 190.9 (38.7) | 30.8 (4.5) |
| 12 | 475.8 (77.3) | 521.4 (73.9) | 519.2 (74.3) | 487.2 (69.1) | 18.8 (3.1) |

Delivery means equal pickup plus a nearly constant loaded travel + 30 s load/unload under static paths, so delivery deltas match pickup deltas.

### What the ablation shows

1. **Look-ahead alone does not explain earlier improvements.** Paired pickup of `lookahead_no_lending` minus `no_lending` is about +5 to +7 s at rates 4–10, and about −2 s at rate 12. In this static-travel model, committing a soon-free home OHT is slightly worse than waiting for the next idle home OHT.
2. **The lending protocol does reduce pickup once look-ahead is held fixed.** Paired pickup of `lend_lookahead` minus `lookahead_no_lending`: −3.8 (2.2), −19.6 (6.1), −39.0 (13.6), −60.9 (13.8), −32.0 (13.1) s at rates 4, 6, 8, 10, 12. The largest mean benefit is at 10 req/min. Loan counts peak at 8 req/min (45.2) and fall at 12 req/min (18.8) as surplus idle vehicles become scarce.
3. **A shared fleet with no return-home rule remains better at light and moderate load.** `lend_lookahead` pickup is still about 47, 44, 56, 60, and 11 s higher than nearest idle at the five rates. That gap is an operating-model difference (jurisdiction + mandatory empty return), not evidence that look-ahead caused the lending gain.
4. **Rates 10 and 12 are near or past saturation** (high pickup, large seed-to-seed spread). Means should be reported with spread; a single seed is not enough.

### Lender-bay harm

Reserve, empty-queue refusal, a cap of one outbound loan, and mandatory return are all on.

- Return violations: **0** in every sweep run.
- **Loan-overlap wait** (intersection of a request’s [arrival, assign] interval with an outbound loan from its origin bay), mean over all completed requests: 0.00, 0.09, 1.49, 2.55, 0.87 s at the five rates. Few requests wait while a home vehicle is away, because a bay with a non-empty queue is not allowed to bid.
- Exposed-versus-unexposed pickup (`lender_extra_wait_s`) is **not** a reliable harm metric: loans are issued only when the lender has surplus idle vehicles, so “exposed” arrivals are selected from slack periods and can look *faster*. Prefer overlap wait and the paired bay-level pickup deltas.
- Bay-level mean pickup of lending minus ablation is negative (improvement) in almost every bay and rate. The only mean deterioration in the sweep is B3 at 12 req/min, about +5.5 s.

## What was not done in this pass

Track buffers were not restored (optional, deferred so the ablation was not delayed). Shortest-path times are cached in `data/reduced/sp_cache.pkl`.


## Rail-capacity congestion sweep (same streams)

See `notes/05-congestion-model.md` and `sweep_congestion_summary.md`.

This is an intermediate model (rail FIFO resources, no hold-and-wait spillback, not full ZCU). Mean block wait stays below 0.2 s. Lending-versus-ablation remains favourable (largest paired mean reduction 49.2 s at 10 req/min, versus 60.9 s static). The shared-fleet bound remains tighter, and the NIV gap widens at rates 10 and 12. Look-ahead alone still does not help. No return violations. These runs do not close the congestion risk of a true zone-control model.

## ZCU hold-and-wait smoke (not a paper result)

`zcu_smoke.json` and `zcu_smoke.tsv` are a single-stream sanity check of
`--travel zcu` (lend_lookahead, seed 1, 10 req/min). They must not be cited
in the paper and are not a substitute for a 5×5 sweep. See
`notes/06-zcu-model.md`. Existing `sweep_*` and `ablation_*` tables were not
modified when this file was added.

## Current paper sources (added 2026-11-28)

The 6-page official draft uses, in addition to the historical `det_sweep_*` R6 files:

- `full_reprobe.json` — Table I (500-OHT)
- `review_full_ablation_raw.json`, `review_t33_*`, `review_t35_pr_stationary_raw.json` — Table II and matched-return / lookahead ablations
- `review_r6_raw.json` and `review_t37_audit_r6_raw.json` — Table III demand-driven family and Rule-B Late/Cmd
- `review_t35_hotspot_raw.json` and `review_t37_audit_hotspot_raw.json` — Table IV
- `review_t36_fixed_hotspot_raw.json`, `review_t36_visibility_raw.json` — fixed-hotspot and preview-visibility controls

Do not overwrite these files or `det_sweep_*`. See the repository README for the full mapping.

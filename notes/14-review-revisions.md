# t30u review revisions (2026-11-27, Asia/Shanghai)

Writing-only and experiment plan after Junwen's 17:29 review (ChatGPT 6.2).
Do not overwrite protected result files. No AutoDL, no git push, no EasyChair.

## Recovered from existing official logs (no new runs)

Source: `results/full_reprobe.json` (100 cells: 4 policies x 5 rates x 5 seeds, static).
Reported paper comparison is 3 policies (NIV, historical rigid-return, demand-driven) = 75 cells.
The fourth policy in the JSON is `lend_flex` (25 cells) and is **not** used in paper tables.

### Empty-travel time or ratio
**Cannot recover.** Per-job `empty` / `loaded` / `ret` travel exists only in memory during a run.
The saved JSON has no empty-travel aggregate. Skip unless recomputed from new-prefix runs.

### Dispatch decision time (`mean_decision_ms`, sample std over 5 seeds)
| rate | NIV | rigid-return | demand-driven |
| 20 | 0.387 (0.020) | 0.064 (0.004) | 1.675 (0.062) |
| 40 | 0.329 (0.013) | 0.043 (0.003) | 1.424 (0.055) |
| 60 | 0.302 (0.021) | 0.050 (0.007) | 1.257 (0.048) |
| 80 | 0.265 (0.020) | 0.046 (0.002) | 1.074 (0.025) |
| 100 | 0.215 (0.010) | 0.040 (0.002) | 0.979 (0.026) |
Units: milliseconds. Mean n_decisions for NIV/demand equals in-window demand (~1210 to 6002).
Rigid-return n_decisions inflates at 60+ (retrying a growing unfinished queue).

### Return / recall violations (`return_violations`)
- NIV: 0 / 25 cells.
- Historical rigid-return: 0 / 25 cells, 8456 loans.
- Demand-driven: **2** / 25 cells, 70206 loans (rate 2.85e-5 per loan).
  - rate 60, seed 4, SMT_oht_493 (home A18), kind `loaded_recall`, late 6.755 s
    (t_pick 375.037, deadline 368.282).
  - rate 100, seed 5, SMT_oht_68 (home B5), kind `loaded_recall`, late 4.796 s
    (t_pick 2238.632, deadline 2233.836).
Cannot report violations *per recall*: recall counts are not stored in the official JSON.

### Worst-bay mean pickup, 36 home-fleet bays vs 4 zero-fleet bays
Per seed, take the max (or the unweighted mean) of per-bay mean pickup over bays that have
completed in-window jobs; then mean (sample std) over 5 seeds. Zero-fleet: A19, A20, B19, B20.
At 80/100, rigid-return unfinished jobs shrink the completed-job set (selection bias),
especially on the 4 zero-fleet bays.

Demand-driven / NIV / rigid, rate 100:
- worst of 36: 38.868 (5.688) / 32.605 (6.789) / 546.718 (105.286)
- worst of 4:  42.175 (7.331) / 37.157 (8.470) / 3177.520 (891.873)  [rigid biased]
- mean of 36:  23.215 (0.837) / 18.958 (1.289) / 157.090 (3.769)
- mean of 4:   34.526 (4.795) / 28.763 (4.723) / 1766.242 (403.520) [rigid biased]
Full rate table is computed in the t30u working notes / paper if space allows.
Zero-fleet bays are slower under every policy, including NIV (they have no home vehicles).

## Runtime estimates (box, venv-amhs, static SP cache already on disk)

Observed official walls (serial, this box class):
- R6 det_sweep: typically 0.05–0.3 s/cell (rail_capacity ~0.2 s at rate 12).
- FULL static lend_demand: ~6.0 / 7.2 / 8.6 s mean at 60 / 80 / 100 req/min.
- FULL static total of the existing 100 cells: ~0.09 h serial.

### Priority 1 — R6 demand-driven congestion (start)
Design: rates 8, 10, 12; seeds 1–5; travel static and rail_capacity;
policies `lend_demand`, `lend_demand_rigid`, `lend_demand_nf`.
90 cells. Estimate 90 x 1–3 s pad = **2–10 minutes**. Feasible.
Reuse official R6 streams by the same seed/rate/horizon/layout (`data/reduced`).
Reuse existing NIV / historical rigid-return numbers from `det_sweep_*` after a
one-cell consistency check that the current simulator still matches those pickups.
Write only to `results/review_r6_*`.

If leftover after 8/10/12, also run rates 4 and 6 (cheap) for a complete table.

### Priority 2 — 500-OHT static ablation (start; clearly <= 8 h)
`lend_demand_rigid` and `lend_demand_nf` at 60, 80, 100 x seeds 1–5, static,
layout `data/lvhm_e_full`, same streams as `full_reprobe`.
30 cells x ~8–15 s pad = **about 5–15 minutes**. Start on the box, serial
(cache is large; MemAvailable is ~6 GiB). Reuse existing NIV / rigid-return /
demand-driven cells from `full_reprobe.json`. Write only to
`results/review_full_ablation_*`.

### Deferred
- Dynamic hotspot, Shared-fleet Look-ahead (SL), prediction-error sweep (15/30/60 s).
- 500-OHT rail-capacity / ZCU (no official 500-OHT rail/ZCU unless newly run;
  not leftover-priority until R6 and static ablation finish).
- Bottlenecked-capacity scenario.
- No 1000-OHT fleet.

## New protocol variants (do not change lend_demand or lend_lookahead defaults)

- `lend_demand_rigid` (Matched Rigid LaCNL): same bid, adaptive λ_eff / R_eff,
  loan trigger, no L_max=1; the intended sole difference is mandatory empty
  return after a completed loan delivery. Follow-on state differences from
  that return rule may remain (no stay-abroad continuation, no loaded recall
  of a staying loan).
- `lend_demand_nf` (DD-NF): demand-driven stay/recall, but future FOUP-request
  lookahead is disabled (`soon_home_demand_horizon` not used in R_eff or
  shortage). Soon-free vehicle ETAs (T_la residual work) remain.

## Writing fixes (independent of new runs)
NIV wording: reference policy / benchmark, not a theoretical bound.
Soften "isolates the return rule". Reduce "official"/"locked". Formalize
shortage n_k from the existing `demand_n_to_recall` rule (do not invent D_k/S_k).
Fix "100 cells" (it counted lend_flex; reported comparison is 75 cells).
Fix Fig. 3(h) title/axis overlap. Do not rewrite the abstract, title, or
contribution 3 as if new experiments already exist (only wording corrections).

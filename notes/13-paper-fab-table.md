# Paper revision: demand-driven LaCNL + official FULL static table

Date: 2026-11-27 (Asia/Shanghai). Junwen approved updating the CSCWD draft
so `lend_demand` is the proposed protocol and the finished 5-seed FULL
static 100-cell grid is the official fab-scale table, with official rigid-return
LaCNL (`lend_lookahead`) as the protocol baseline/ablation.

## Official result files (not overwritten)

The paper table is computed from these existing files (not retyped from memory):

- `results/full_reprobe.summary.tsv`
- `results/full_reprobe.json`
- meta: `results/full_reprobe.meta.json`

Those files were written as an unofficial re-probe (`unofficial: true`,
`not_paper_official: true` in the meta). They were **not** edited in this pass.
By the 2026-11-27 approval they are the official fab-scale static table
for the paper. Seed 1 matches `results/full_proto.json` exactly
(max |Δ mean_pickup_s| = 0).

Grid: SMAT2022-LVHM_E-FULL, 500 OHTs, static travel, horizon 3600 s,
warmup 300 s, seeds 1–5, rates 20/40/60/80/100, 100/100 cells. Pickup is
the mean ± sample standard deviation (ddof=1) of per-seed `mean_pickup_s`.

Recomputed from `full_reprobe.json` (3-decimal means as printed):

| rate | NIV              | rigid-return LaCNL | lend_demand      | unfin. rigid / demand | demand−NIV |
|-----:|------------------|--------------------|------------------|-----------------------|------------|
| 20   | 11.527 (1.296)   | 40.140 (2.013)     | 11.437 (1.057)   | 0 / 0                 | −0.089 s   |
| 40   | 13.133 (1.415)   | 74.913 (1.396)     | 14.329 (1.303)   | 0 / 0                 | +1.196 s   |
| 60   | 14.726 (1.325)   | 121.964 (10.341)   | 17.793 (1.712)   | 0 / 0                 | +3.067 s   |
| 80   | 17.058 (1.370)   | 199.927 (7.673)    | 21.037 (1.275)   | 423 / 0               | +3.978 s   |
| 100  | 20.048 (1.521)   | 217.916 (7.418)    | 24.454 (1.172)   | 1512 / 0              | +4.405 s   |

Rigid-return unfinished per-seed: 72, 95, 110, 70, 76 (total 423) at rate 80;
292, 317, 329, 296, 278 (total 1512) at rate 100. Every seed unfinished at 80 and 100.
Demand-driven unfinished: 0 on all 25 cells.

Demand-driven mean loans: 735.8, 1745.2, 2762.8, 3824.0, 4973.4.

Two real loaded-recall deadline misses (not the earlier `lend_flex` counter bug):

- rate 60, seed 4, SMT_oht_493 (home A18), late 6.755 s
- rate 100, seed 5, SMT_oht_68 (home B5), late 4.796 s

`lend_flex` is omitted from official tables because of the documented false-positive
return-violation counter (`notes/12-protocol-improve.md`).

Existing official R6 `results/det_sweep_*` remain official for the compact 30-OHT
congestion check (59.8 s / 49.5 s lending-vs-ablation at 10 req/min). Obsolete
`sweep_*` / `zcu_sweep_*` are not cited as official. No new official sweeps,
no rail-capacity/ZCU or Phase A, no EasyChair, no GitHub push, no AutoDL login.

Protected hashes (`notes/protected_hashes_before_revision.txt`): 43/43 unchanged.

## Honesty constraints used in the paper

- Title has no “(LaCNL)”. LaCNL is the method family; the proposed protocol is
  demand-driven return (`lend_demand`). Official `lend_lookahead` is the rigid-return
  baseline (L_max=1, mandatory empty return after one loan).
- NIV is a centralized never-return shared-fleet bound, not a jurisdiction-preserving
  protocol. Rate-20 0.089 s edge is a tie inside ~1.1 s seed scatter, not a NIV beat.
  Residual gap at 40–100 req/min is 1.2–4.4 s and grows with rate (~97–98% of the
  official LaCNL–NIV gap closed). Do not claim dominance over NIV; do not promise
  that further tweaks will beat NIV. The leftover gap is the cost of demand-driven
  recall/return (and home reserve) on a fab-length spine.
- Do not claim zero return violations.
- Fab-scale table is static travel only. No official 500-OHT rail-capacity or ZCU
  results exist. The public FULL extract has 500 vehicles, not 1000. A19/A20/B19/B20
  have 0 source vehicles; none were invented.
- Source URL kept: `https://github.com/SmartOptimization/LaCNL-FOUP-AMHS`.
  No “CSCWD” wording, no commit IDs, no new citations in this pass.
- Author block unchanged (Ding Junwen, HUST).

## Page-budget cuts

To stay at most 6 letter IEEEtran pages with no Overfull:

- Official R6 2×4 Fig. 2 (`policy_views.pdf`) and the old official R6 Tables I–III
  were dropped. R6 remains as a compact paragraph in §V-D with the official
  `det_sweep_*` 59.8 s / 49.5 s figures, labelled as a 30-OHT limited check that
  used rigid-return LaCNL, not demand-driven return.
- Last-page columns are split by `\vfill\newpage` before the bibliography
  (pbalance[safe] could not balance the IEEEtran bibliography; residual last-page
  column-length gap is about 0.5 in, right column slightly longer).

## Compile artifact

`bash paper/compile.sh` (three pdflatex passes). `paper/paper.pdf` is the working
copy; a dated archive is stored beside it under `paper/`.

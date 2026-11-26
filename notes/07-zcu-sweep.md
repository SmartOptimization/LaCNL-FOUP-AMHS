# Hold-and-wait ZCU 5×5×4 sweep (20 Nov 2026, Asia/Shanghai)

Lab record of the same-stream sweep requested after the 11-20 resume.
**Not a paper result.** Do not cite these numbers in `paper/paper.tex` until
coordinator iteration order is made deterministic and the contrast is rerun.
This note does not edit the manuscript. Existing static and rail-capacity
tables under `results/sweep_*` and `results/ablation_*` were read, not
rewritten. `results/obsolete_v1/` was not cited or regenerated.

## Command and machine

Workspace: `/workspace/amhs-cscwd-bay-lending`.

```bash
nice -n 15 .venv/bin/python scripts/run_zcu_sweep.py
```

Started 2026-11-20 13:51:22 Asia/Shanghai, finished 13:52:30 Asia/Shanghai.
Wall time **67.6557 s** (`results/zcu_sweep_meta.json`: 67.65573256200878).
Peak RSS **154352 KiB** (150.7 MiB). Sequential, one SimPy job at a time,
process nice 15. No memory abort.

MemAvailable (from `/proc/meminfo`):

- start: 6695184 KiB (6.385 GiB)
- minimum during the sweep: 6140432 KiB (5.856 GiB)
- end: 6774680 KiB
- abort threshold: 1572864 KiB (1.5 GiB)

PID 1505789 (DAC 3793 `repair_writeback`, nice 0, ~5177932 KiB RSS) was left
untouched: not killed, reniced, or signalled. It was still running after the
sweep.

New runner: `scripts/run_zcu_sweep.py`, adapted from
`scripts/run_congestion_sweep.py` / `scripts/run_zcu_smoke.py`.
`run_congestion_sweep.py` was not retargeted. Travel model: `--travel zcu`
(`amhs/zcusim.py` hold-and-wait, zone = one directed rail). Horizon 3600 s,
warmup 300 s, rates 4, 6, 8, 10, 12, seeds 1–5, policies nearest_idle,
no_lending, lookahead_no_lending, lend_lookahead (100 runs).

## Protected file hashes (unchanged)

SHA-256 of all 18 `results/sweep_*` and `results/ablation_*` files was
recorded before the sweep in `results/zcu_sweep_protected_hashes_before.json`
and checked again after. All 18 matched the pre-sweep hashes and the
independent `/tmp/pre_sweep_hashes.txt` copy taken before the runner existed.
`paper/paper.tex` and `paper/paper.pdf` were not edited.

## Official sweep outputs (what that process wrote)

Files:

- `results/zcu_sweep_raw.json`
- `results/zcu_sweep_summary.json`
- `results/zcu_sweep_summary.tsv`
- `results/zcu_sweep_summary.md`
- `results/zcu_sweep_paired.json`
- `results/zcu_sweep_paired_summary.json`
- `results/zcu_sweep_paired_summary.tsv`
- `results/zcu_sweep_meta.json`
- `results/zcu_sweep_memlog.tsv`
- `results/zcu_sweep_protected_hashes_before.json`

100/100 runs finished. Deadlocks 0, unfinished jobs 0, return violations 0,
`n_cycle_guard` 0 (and `cycle_guard_wait_s` 0), `n_early_release_violations` 0,
`n_double_hold_violations` 0, `zcu_invariants_ok` true, `filled_cycle_at_start`
false on every run. `n_hold_while_wait` total 19829 (current zone still held
while waiting for the next, including same-instant grants). Mean block wait
stayed below 0.2 s at every rate (lending means 0.061, 0.106, 0.150, 0.174,
0.179 s at 4–12 req/min).

Copied from `results/zcu_sweep_summary.tsv` / `_paired_summary.tsv` (values
as written, 3 decimal places in the TSV formatter):

### Mean (sample std) over 5 seeds

| rate | policy | completed | unfinished | pickup s | loans | return viol. | deadlocks | n_cycle_guard | n_hold_while_wait | rail waits | block wait s | total block s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | nearest_idle | 215.400 | 0.000 | 23.521 (1.734) | 0.000 | 0.000 | 0.000 | 0.000 | 17.200 | 15.400 | 0.025 (0.007) | 5.820 |
| 4 | no_lending | 215.400 | 0.000 | 69.347 (3.395) | 0.000 | 0.000 | 0.000 | 0.000 | 47.200 | 37.400 | 0.070 (0.014) | 15.397 |
| 4 | lookahead_no_lending | 215.400 | 0.000 | 75.090 (4.245) | 0.000 | 0.000 | 0.000 | 0.000 | 41.000 | 37.000 | 0.067 (0.012) | 14.821 |
| 4 | lend_lookahead | 215.400 | 0.000 | 71.344 (2.235) | 3.600 | 0.000 | 0.000 | 0.000 | 37.400 | 33.600 | 0.061 (0.006) | 13.369 |
| 6 | nearest_idle | 331.600 | 0.000 | 27.284 (2.141) | 0.000 | 0.000 | 0.000 | 0.000 | 55.000 | 43.400 | 0.048 (0.009) | 17.218 |
| 6 | no_lending | 331.600 | 0.000 | 85.692 (6.643) | 0.000 | 0.000 | 0.000 | 0.000 | 105.000 | 89.400 | 0.098 (0.011) | 34.192 |
| 6 | lookahead_no_lending | 331.600 | 0.000 | 93.423 (6.939) | 0.000 | 0.000 | 0.000 | 0.000 | 106.200 | 89.400 | 0.108 (0.026) | 36.832 |
| 6 | lend_lookahead | 331.600 | 0.000 | 73.336 (2.775) | 25.600 | 0.000 | 0.000 | 0.000 | 109.200 | 91.600 | 0.106 (0.018) | 36.511 |
| 8 | nearest_idle | 440.400 | 0.000 | 33.481 (2.211) | 0.000 | 0.000 | 0.000 | 0.000 | 103.400 | 80.800 | 0.072 (0.011) | 34.214 |
| 8 | no_lending | 440.400 | 0.000 | 121.511 (21.303) | 0.000 | 0.000 | 0.000 | 0.000 | 198.600 | 167.200 | 0.142 (0.007) | 65.294 |
| 8 | lookahead_no_lending | 440.400 | 0.000 | 130.856 (20.641) | 0.000 | 0.000 | 0.000 | 0.000 | 218.800 | 179.200 | 0.159 (0.024) | 73.017 |
| 8 | lend_lookahead | 440.400 | 0.000 | 92.360 (10.267) | 44.600 | 0.000 | 0.000 | 0.000 | 199.800 | 167.000 | 0.150 (0.016) | 69.713 |
| 10 | nearest_idle | 553.000 | 0.000 | 127.231 (32.580) | 0.000 | 0.000 | 0.000 | 0.000 | 315.200 | 260.400 | 0.182 (0.023) | 104.832 |
| 10 | no_lending | 553.000 | 0.000 | 246.239 (49.841) | 0.000 | 0.000 | 0.000 | 0.000 | 288.800 | 234.800 | 0.169 (0.024) | 96.299 |
| 10 | lookahead_no_lending | 553.000 | 0.000 | 257.241 (50.639) | 0.000 | 0.000 | 0.000 | 0.000 | 302.800 | 250.600 | 0.175 (0.021) | 100.671 |
| 10 | lend_lookahead | 553.000 | 0.000 | 203.966 (43.515) | 26.400 | 0.000 | 0.000 | 0.000 | 311.400 | 254.000 | 0.174 (0.011) | 99.984 |
| 12 | nearest_idle | 668.000 | 0.000 | 464.503 (74.890) | 0.000 | 0.000 | 0.000 | 0.000 | 402.400 | 334.200 | 0.195 (0.020) | 137.328 |
| 12 | no_lending | 668.000 | 0.000 | 520.355 (73.938) | 0.000 | 0.000 | 0.000 | 0.000 | 368.600 | 310.400 | 0.175 (0.024) | 123.048 |
| 12 | lookahead_no_lending | 668.000 | 0.000 | 528.848 (73.751) | 0.000 | 0.000 | 0.000 | 0.000 | 363.000 | 305.000 | 0.176 (0.010) | 122.453 |
| 12 | lend_lookahead | 668.000 | 0.000 | 496.363 (74.110) | 18.000 | 0.000 | 0.000 | 0.000 | 374.800 | 318.000 | 0.179 (0.014) | 124.735 |

Exact means from `results/zcu_sweep_summary.json` (pickup mean / sample std):

- rate 4: NIV 23.5209941886 (1.7343662519); no_lending 69.3469957924 (3.3947694267); lookahead 75.0896925969 (4.2447478313); lend 71.3442888074 (2.2349240232)
- rate 6: NIV 27.2841747477 (2.1410357490); no_lending 85.6918409613 (6.6434130367); lookahead 93.4232538786 (6.9391856790); lend 73.3362459800 (2.7749959329)
- rate 8: NIV 33.4810689805 (2.2107985476); no_lending 121.5110763776 (21.3034874716); lookahead 130.8556721109 (20.6414020941); lend 92.3598849579 (10.2666651781)
- rate 10: NIV 127.2311355375 (32.5797847063); no_lending 246.2388890009 (49.8408582611); lookahead 257.2412667495 (50.6389880119); lend 203.9660348719 (43.5151283884)
- rate 12: NIV 464.5027026395 (74.8898854425); no_lending 520.3545419987 (73.9379965925); lookahead 528.8482203099 (73.7514899734); lend 496.3625745858 (74.1095799628)

### Paired contrast from this sweep process

From `results/zcu_sweep_paired_summary.json` (mean and sample std over 5 seeds).
Negative lend−ablation favours lending. lend−NIV is lending minus nearest_idle.

| rate | pickup lend−ablation | pickup lend−NIV | pickup ablation−nolend | loans | return viol. | deadlock | n_cycle_guard (all 4) | n_hold_while_wait (lend) | rail waits (lend) | block wait (lend) | total block (lend) | unfinished (all 4) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | -3.7454037896 (2.1316224215) | 47.8232946187 (2.6618551822) | 5.7426968045 | 3.6 | 0 | 0 | 0 | 37.4 | 33.6 | 0.0605406733 | 13.369 | 0 |
| 6 | -20.0870078986 (5.5756290030) | 46.0520712323 (2.5418084930) | 7.7314129173 | 25.6 | 0 | 0 | 0 | 109.2 | 91.6 | 0.1063398918 | 36.511 | 0 |
| 8 | -38.4957871530 (13.1401941777) | 58.8788159774 (8.1136816017) | 9.3445957332 | 44.6 | 0 | 0 | 0 | 199.8 | 167.0 | 0.1504540823 | 69.713 | 0 |
| 10 | -53.2752318776 (11.1718980199) | 76.7348993345 (34.1552938444) | 11.0023777486 | 26.4 | 0 | 0 | 0 | 311.4 | 254.0 | 0.1742571532 | 99.984 | 0 |
| 12 | -32.4856457241 (5.3582353739) | 31.8598719463 (16.5497446488) | 8.4936783112 | 18.0 | 0 | 0 | 0 | 374.8 | 318.0 | 0.1786550127 | 124.735 | 0 |

## Comparison to existing static and rail-capacity tables (read only)

From `results/sweep_paired_summary.json` (static) and
`results/sweep_congestion_paired_summary.json` (rail_capacity). Not recomputed,
not overwritten.

Paired lend−ablation mean (sample std):

| rate | this ZCU sweep | frozen rail_capacity | frozen static |
|---:|---:|---:|---:|
| 4 | -3.7454037896 (2.1316224215) | -3.7454037896 (2.1316224215) exact match | -3.7851477428 (2.2214259493) |
| 6 | -20.0870078986 (5.5756290030) | -20.0870078986 (5.5756290030) exact match | -19.6134172244 (6.0722634074) |
| 8 | -38.4957871530 (13.1401941777) | -37.1650881541 (13.8675750749) | -38.9912855817 (13.6270093739) |
| 10 | -53.2752318776 (11.1718980199) | -49.1939776609 (12.6055284521) | -60.8879194102 (13.8077379767) |
| 12 | -32.4856457241 (5.3582353739) | -27.8084099250 (4.1160757524) | -31.9837519904 (13.0817719236) |

Paired lend−NIV:

| rate | this ZCU sweep | frozen rail_capacity | frozen static |
|---:|---:|---:|---:|
| 4 | 47.8232946187 (2.6618551822) | 47.8232946187 (2.6618551822) exact match | 47.1185860987 (2.3628230449) |
| 6 | 46.0520712323 (2.5418084930) | 46.0520712323 (2.5418084930) exact match | 44.3295874773 (1.8711961459) |
| 8 | 58.8788159774 (8.1136816017) | 60.2095149763 (7.1054728586) | 55.4921025143 (6.6182293095) |
| 10 | 76.7348993345 (34.1552938444) | 80.8161535512 (33.8781613408) | 60.5093385587 (40.4438671847) |
| 12 | 31.8598719463 (16.5497446488) | 36.5371077454 (12.4940307551) | 11.3826587571 (25.0882593454) |

Bit-for-bit vs the frozen rail-capacity *summary* (pickup mean, loans, block
wait, completed, unfinished): all four policies at 4 and 6 req/min, and
nearest_idle / no_lending / lookahead_no_lending at 8, 10, and 12 req/min.
Only `lend_lookahead` at 8, 10, and 12 differs from those frozen files.
`pickup_ablation_minus_nolend` also matches the rail-capacity table at every
rate, because those two policies matched.

**This difference at 8–12 req/min is not a verified hold-and-wait effect.**
See the anomaly section. Do not treat the larger lend−ablation cuts (−38.5,
−53.3, −32.5 vs rail −37.2, −49.2, −27.8) as a ZCU result.

On the reproducible cells (non-lending at all rates, and lending at 4–6),
look-ahead alone still does not beat myopic no-lending (ablation−nolend is
positive), and lending still trails NIV by about 47–48 s at 4–6 req/min, same
as the rail-capacity table.

## Anomaly: lend_lookahead at 8–12 req/min is not reproducible across processes

Diagnostic files (not paper tables; prefix still `zcu_sweep_*`):

- `results/zcu_sweep_repro_rate10_seed1.json`
- `results/zcu_sweep_repro_prefix.json`
- `results/zcu_sweep_repro_hashseed.json`

A fresh-process replay of the same 100-run sequence matched the official
sweep bit-for-bit on all 85 non-lending runs and on all 10 lending runs at
4 and 6 req/min (0 pickup difference, 0 loan difference). All 15 lending
runs at 8, 10, and 12 req/min mismatched (pickup and usually loan count).

Cause, demonstrated rather than guessed: `Simulator` builds

```python
self.coordinators = {b: Coordinator(b, self.vehicles) for b in {v.home for v in self.vehicles}}
```

and `choose()` walks `self.coordinators.items()` with a strict `<` on loan
bid cost, so the first equal bid wins. The set of bay names is hashed in an
order that depends on `PYTHONHASHSEED` (unset by default). Isolated
`lend_lookahead` rate 10 seed 1, horizon 3600, warmup 300, `--travel zcu`,
varying only `PYTHONHASHSEED`, produced many distinct pickups, including
values already seen in other records:

| PYTHONHASHSEED | coordinator key order | mean_pickup_s | loans |
|---|---|---:|---:|
| 0 | A1, A3, A2, B3, B1, B2 | 279.010546650699 | 24 |
| 1 | A1, A2, B3, A3, B1, B2 | 279.010546650699 | 24 |
| 2 | B1, B3, B2, A3, A2, A1 | 286.29752004670934 | 27 |
| 3 | A2, B2, B1, A3, A1, B3 | 267.57466422154965 | 27 |
| 5 | A1, B1, B2, A2, B3, A3 | 275.4264514801026 | 24 |
| 14 | B2, A3, B3, B1, A1, A2 | 280.2441866457698 | 25 |
| 15 | A1, B1, B2, B3, A2, A3 | 275.5826120318822 | 24 |
| (this probe's random) | A3, A2, B3, B1, A1, B2 | 275.4953030249124 | 23 |

- 275.4264514801026 / 24 loans is the 10:15 Asia/Shanghai smoke test
  (`results/zcu_smoke.json`).
- 280.2441866457698 / 25 loans is the frozen rail-capacity table for this
  same stream (`results/sweep_congestion_raw.json`).
- 275.4953030249124 / 23 loans is this official ZCU sweep's rate-10 seed-1
  lending row.
- 275.5826120318822 / 24 loans is the fresh-process replay of the 100-run
  sequence at that cell.

When ZCU and rail_capacity were run back-to-back in one process (same hash
seed, isolated rate-10 seed-1), pickup matched exactly (279.010546650699;
block-wait differed only at ~1e-15; `n_hold_while_wait` was 359 vs 0). The
earlier single-seed smoke also matched the two travel models to floating-point
noise — but that was one hash-seed draw, not evidence that a 100-run contrast
is stable, and not a paper result.

The cycle guard still never fired in the official 100 runs. Mean block wait
remained < 0.2 s. This extract may still not be a dense blocking regime; that
check is limited (zone = one directed rail, no multi-rail ZCU map, no
STOP/RESET junction mutex, assignment still uses static eta).

Recommended next step, not done here: make coordinator iteration
deterministic (e.g. `for b in sorted({v.home ...})`), then rerun ZCU and a
rail-capacity contrast into new `results/zcu_sweep_*` / a new rail prefix,
without overwriting the existing `results/sweep_*` tables. Until that is
done, do not add ZCU claims to the manuscript, and do not treat the 8–12
req/min lend−ablation / lend−NIV deltas from this sweep as a travel-model
result. The existing frozen static and rail-capacity *lending* numbers at
those rates may themselves be one hash-seed draw; that is flagged, not
recomputed.

## Conservative reading

The sweep completed cleanly (100/100, no deadlock, no unfinished jobs, no
return violations, no cycle-guard firings, no memory abort) and the
non-lending policies plus low-rate lending are reproducible and identical to
the existing rail-capacity tables. That supports, as a limited check only,
that hold-and-wait on this 30-OHT / one-rail-zone extract does not change
those cells, and that look-ahead alone still does not beat myopic no-lending.
It does **not** support a claim that hold-and-wait changes high-rate lending
pickup or the paired lend−ablation / lend−NIV gaps, nor that factory
congestion can be ignored. The cycle guard never firing and sub-0.2 s mean
block waits are consistent with a still-sparse extract, not with a finished
ZCU study.

# Deterministic coordinator tie-break and 3-model rerun (20 Nov 2026, Asia/Shanghai)

Lab record after fixing hash-order loan ties. Numbers below are copied from
files the processes wrote. **This note does not edit the manuscript.**
`results/obsolete_v1/` was not cited or regenerated. Historical tables under
`results/sweep_*`, `results/ablation_*`, and `results/zcu_sweep_*` were read,
not rewritten.

## What was fixed

In `scripts/run_skeleton.py`, `self.coordinators` was built from
`{v.home for v in self.vehicles}` (a set). Loan bids walked
`coordinators.items()` with a strict `<` on cost, so the first equal bid
won in `PYTHONHASHSEED` order. The same dict order also controlled
same-time bay dispatch in `try_dispatch`.

Changes (protocol economics unchanged: reserve, return deadline, λ,
look-ahead cost, `LENDING_COST_S` are the same):

- Coordinators are built in **sorted bay-name order**.
- Loan bids iterate `sorted(self.coordinators.items())`. Equal bids use
  the documented secondary key `(cost, bay name, vehicle name)`.
- `try_dispatch` serves bay queues in the same sorted bay-name order.

Other walks audited (not hash-order deciders; left unchanged except comments):

- `generate_requests` and `home_return_port` walk `ports.items()`. Ports
  are filled from CSV in `amhs/layout.py`, so this is insertion order, not
  hash order. Those lists were **not** re-sorted, because `rng.choice` on
  port lists would change the demand streams.
- Vehicle parking and intra-bay `min(...)` for *local* (non-loan)
  assignment already used the CSV vehicle/port list order, which is stable
  across hash seeds.
- `amhs/layout.py` shortest-path `sources` is a set, but each source is an
  independent Dijkstra; neighbor order follows CSV edges. Not an assignment
  decider.
- `amhs/railsim.py` / `amhs/zcusim.py` build resources and `out_by_node`
  from the CSV-ordered rails dict. ZCU admission walks wait queues in
  first-wait insertion order, not hash order.

## Determinism check (before the full rerun)

Command:

```bash
nice -n 15 .venv/bin/python scripts/test_lending_determinism.py \
  --out results/det_sweep_determinism_check.json
```

Fixed stream: `lend_lookahead`, rate 10, seed 1, horizon 3600 s, warmup 300 s.
Two child processes, `PYTHONHASHSEED=0` and `1`, all three travel models.
Finished 2026-11-20 14:08:36 Asia/Shanghai. Pickup and loan counts matched
exactly. Written values:

| travel | pickup s | loans | completed |
|---|---:|---:|---:|
| static | 251.9016347017 | 23 | 562 |
| rail_capacity | 276.2091514821 | 23 | 562 |
| zcu | 276.2091514821 | 23 | 562 |

The check would have stopped the rerun on a mismatch. It passed, so the
full suite was started.

## Sweep command and machine

```bash
nice -n 15 .venv/bin/python scripts/run_det_sweep.py --out-prefix det_sweep
```

New runner: `scripts/run_det_sweep.py`. It does not retarget
`run_sweep.py`, `run_congestion_sweep.py`, or `run_zcu_sweep.py` (those
scripts still have their historical default paths and were not executed).
Default output prefix is `det_sweep`. Horizon 3600 s, warmup 300 s, rates
4, 6, 8, 10, 12, seeds 1–5, policies nearest_idle, no_lending,
lookahead_no_lending, lend_lookahead, travel models static, rail_capacity,
and zcu (300 runs). Sequential, one SimPy job at a time, process nice 15.

Finished 2026-11-20 14:10:11 Asia/Shanghai.
Wall time **85.42700097800116 s** (`results/det_sweep_meta.json`).
Peak RSS **154280 KiB** (150.7 MiB). No memory abort. 300/300 runs finished.

MemAvailable (from `/proc/meminfo`, recorded in the meta file):

- start: 6754336 KiB (6.441 GiB)
- minimum during the sweep: 6416428 KiB (6.119 GiB)
- end: 6761568 KiB
- abort threshold: 1572864 KiB (1.5 GiB)

PID 1505789 (DAC 3793 `repair_writeback`, nice 0, ~5177932 KiB RSS) was
left untouched: not killed, reniced, or signalled. It was still running
after the sweep and the spot-check, same RSS and nice.

## Protected file hashes (unchanged)

SHA-256 of all `results/sweep_*`, `results/ablation_*`, and
`results/zcu_sweep_*` files, plus `paper/paper.tex` and `paper/paper.pdf`,
was recorded before the sweep in
`results/det_sweep_protected_hashes_before.json` and in an independent
copy at `/tmp/det_sweep_protected_hashes_before_independent.json`. After
the sweep and the spot-check, all 33 snapshot keys matched. The manuscript
was not edited. `meta.protected_hash_changes` is `{}`.

## Official sweep outputs (what that process wrote)

- `results/det_sweep_raw.json`
- `results/det_sweep_summary.json`
- `results/det_sweep_summary.tsv`
- `results/det_sweep_summary.md`
- `results/det_sweep_paired.json`
- `results/det_sweep_paired_summary.json`
- `results/det_sweep_paired_summary.tsv`
- `results/det_sweep_meta.json`
- `results/det_sweep_memlog.tsv`
- `results/det_sweep_protected_hashes_before.json`
- `results/det_sweep_determinism_check.json` (pre-sweep check)
- `results/det_sweep_repro_spotcheck.json` (post-sweep check)

300/300 runs finished. Deadlocks 0, unfinished jobs 0, return violations 0,
`n_cycle_guard` 0, `n_early_release_violations` 0, `n_double_hold_violations`
0. `n_hold_while_wait` is 0 under rail_capacity (release-before-wait) and
19699 under zcu (hold-and-wait). Mean block wait stayed below 0.2 s at
every rate (lending means 0.061, 0.106, 0.153, 0.169, 0.178 s at 4–12
req/min, rail_capacity and zcu).

Copied from `results/det_sweep_summary.tsv` / `_paired_summary.tsv`
(3 decimal places in the TSV formatter). NIV = nearest_idle, NL = no_lending,
AB = lookahead_no_lending, L = lend_lookahead.

### Mean (sample std) pickup over 5 seeds

| travel | rate | NIV | NL | AB | L | L loans |
|---|---:|---:|---:|---:|---:|---:|
| static | 4 | 23.519 (1.735) | 69.308 (3.394) | 74.423 (4.132) | 70.638 (1.926) | 3.400 |
| static | 6 | 27.274 (2.140) | 85.610 (6.636) | 91.217 (6.679) | 71.604 (1.308) | 26.000 |
| static | 8 | 33.344 (2.128) | 121.087 (21.310) | 127.828 (21.278) | 88.511 (8.167) | 45.600 |
| static | 10 | 130.385 (45.109) | 245.752 (50.144) | 251.782 (51.198) | 191.997 (41.291) | 28.200 |
| static | 12 | 475.809 (77.343) | 521.367 (73.922) | 519.176 (74.324) | 488.393 (72.091) | 18.000 |
| rail_capacity | 4 | 23.521 (1.734) | 69.347 (3.395) | 75.090 (4.245) | 71.344 (2.235) | 3.600 |
| rail_capacity | 6 | 27.284 (2.141) | 85.692 (6.643) | 93.423 (6.939) | 73.336 (2.775) | 25.600 |
| rail_capacity | 8 | 33.481 (2.211) | 121.511 (21.303) | 130.856 (20.641) | 93.533 (10.215) | 45.400 |
| rail_capacity | 10 | 127.231 (32.580) | 246.239 (49.841) | 257.241 (50.639) | 207.746 (42.143) | 27.400 |
| rail_capacity | 12 | 464.503 (74.890) | 520.355 (73.938) | 528.848 (73.751) | 495.391 (70.739) | 17.200 |
| zcu | 4 | 23.521 (1.734) | 69.347 (3.395) | 75.090 (4.245) | 71.344 (2.235) | 3.600 |
| zcu | 6 | 27.284 (2.141) | 85.692 (6.643) | 93.423 (6.939) | 73.336 (2.775) | 25.600 |
| zcu | 8 | 33.481 (2.211) | 121.511 (21.303) | 130.856 (20.641) | 93.533 (10.215) | 45.400 |
| zcu | 10 | 127.231 (32.580) | 246.239 (49.841) | 257.241 (50.639) | 207.746 (42.143) | 27.400 |
| zcu | 12 | 464.503 (74.890) | 520.355 (73.938) | 528.848 (73.751) | 495.391 (70.739) | 17.200 |

Return violations, deadlocks, unfinished jobs, and `n_cycle_guard` are 0
in every cell.

### Paired lend−ablation and lend−NIV (mean over 5 seeds)

| travel | rate | L−AB s | L−NIV s | AB−NL s | L loans |
|---|---:|---:|---:|---:|---:|
| static | 4 | -3.785 (2.221) | 47.119 (2.363) | 5.115 | 3.400 |
| static | 6 | -19.613 (6.072) | 44.330 (1.871) | 5.608 | 26.000 |
| static | 8 | -39.317 (13.998) | 55.166 (6.237) | 6.740 | 45.600 |
| static | 10 | -59.786 (15.988) | 61.612 (37.346) | 6.031 | 28.200 |
| static | 12 | -30.782 (8.862) | 12.584 (28.128) | -2.192 | 18.000 |
| rail_capacity | 4 | -3.745 (2.132) | 47.823 (2.662) | 5.743 | 3.600 |
| rail_capacity | 6 | -20.087 (5.576) | 46.052 (2.542) | 7.731 | 25.600 |
| rail_capacity | 8 | -37.323 (12.278) | 60.052 (8.203) | 9.345 | 45.400 |
| rail_capacity | 10 | -49.495 (13.894) | 80.515 (31.726) | 11.002 | 27.400 |
| rail_capacity | 12 | -33.457 (10.252) | 30.888 (19.044) | 8.494 | 17.200 |
| zcu | 4 | -3.745 (2.132) | 47.823 (2.662) | 5.743 | 3.600 |
| zcu | 6 | -20.087 (5.576) | 46.052 (2.542) | 7.731 | 25.600 |
| zcu | 8 | -37.323 (12.278) | 60.052 (8.203) | 9.345 | 45.400 |
| zcu | 10 | -49.495 (13.894) | 80.515 (31.726) | 11.002 | 27.400 |
| zcu | 12 | -33.457 (10.252) | 30.888 (19.044) | 8.494 | 17.200 |

On the 100 same-stream zcu vs rail_capacity cells, pickup, loans, delivery,
completed counts, rail-wait counts, and `total_block_s` matched exactly.
`mean_block_wait_s` differed only at ~1e-15 (a mean of per-request waits;
the totals matched). `n_hold_while_wait` differed on all 100 cells, as
expected (zcu holds the current zone while waiting; rail_capacity releases
first). That is not evidence of a travel-model effect on pickup.

## How much the frozen draft lending figures at 8–12 would move

Non-lending policies (NIV, NL, AB) matched the frozen tables bit-for-bit
in all 75 cells per travel model (225/225). Lending at rates 4 and 6 also
matched exactly (5/5 seeds, all three models). Only high-rate lending
moved, which is where equal-bid hash order had been observed.

Mean pickup (new − frozen), from the JSON means (TSV 3-decimal in
parentheses):

| travel | rate | new L pickup | frozen L pickup | delta s | new L−AB | frozen L−AB | d(L−AB) | new L−NIV | frozen L−NIV |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| static | 8 | 88.511 (was 88.836) | 88.836 | -0.326 | -39.317 | -38.991 | -0.326 | 55.166 | 55.492 |
| static | 10 | 191.997 (was 190.895) | 190.895 | +1.102 | -59.786 | -60.888 | +1.102 | 61.612 | 60.509 |
| static | 12 | 488.393 (was 487.192) | 487.192 | +1.202 | -30.782 | -31.984 | +1.202 | 12.584 | 11.383 |
| rail_capacity | 8 | 93.533 (was 93.691) | 93.691 | -0.158 | -37.323 | -37.165 | -0.158 | 60.052 | 60.210 |
| rail_capacity | 10 | 207.746 (was 208.047) | 208.047 | -0.301 | -49.495 | -49.194 | -0.301 | 80.515 | 80.816 |
| rail_capacity | 12 | 495.391 (was 501.040) | 501.040 | -5.649 | -33.457 | -27.808 | -5.649 | 30.888 | 36.537 |
| zcu (not in the frozen draft tables; vs `zcu_sweep_*`) | 8 | 93.533 (was 92.360) | 92.360 | +1.173 | -37.323 | -38.496 | +1.173 | 60.052 | 58.879 |
| zcu | 10 | 207.746 (was 203.966) | 203.966 | +3.780 | -49.495 | -53.275 | +3.780 | 80.515 | 76.735 |
| zcu | 12 | 495.391 (was 496.363) | 496.363 | -0.972 | -33.457 | -32.486 | -0.972 | 30.888 | 31.860 |

The largest move among the frozen *draft* (static / rail-capacity) lending
cells is rail_capacity at 12 req/min: mean pickup 5.649 s lower than the
historical table. No qualitative ranking flips at any rate.

## Rankings (no qualitative flip vs the frozen tables)

- Lending still beats ablation at every travel × rate cell.
- Lending still does not beat NIV at any cell (closest is static rate 12:
  L−NIV = +12.584 s).
- Look-ahead alone still fails to beat myopic no-lending at 14 of 15
  travel × rate cells. The one exception is **static rate 12**, where
  AB−NL = -2.192 s. That same -2.1915882861 s gap is already in the
  frozen `results/sweep_paired_summary.json`; it is not a new effect of
  the tie-break. Per-seed (static rate 12) the sign is mixed (ablation
  lower on seeds 1–4, higher on seed 5). Under rail_capacity and zcu at
  rate 12, look-ahead alone remains slower than myopic no-lending
  (+8.494 s).

## Post-sweep reproducibility spot-check

Reran `lend_lookahead` at rate 10, seed 1, under `PYTHONHASHSEED=0` and
`7`, for all three travel models, and compared against
`results/det_sweep_raw.json`. Also reran the full rate-10 five-seed
lending cell (seeds 1–5, all three travels) under `PYTHONHASHSEED=0`.
Pickup, loans, completed counts, delivery, rail waits, block wait, cycle
guard, and deadlock matched the official sweep cells exactly (0 mismatches).
Recorded in `results/det_sweep_repro_spotcheck.json` at 14:10:51
Asia/Shanghai.

## Anomalies

- Static rate 12 AB vs NL is slightly negative, already present in the
  frozen static tables (see Rankings).
- After the deterministic tie-break, zcu and rail_capacity are identical
  on pickup and loans in all 100 cells. Previously reported high-rate
  zcu-vs-rail lending gaps were hash-order artifacts, not a verified
  travel-model effect.
- The cycle guard still never fired. Mean block wait remained < 0.2 s.
  This extract may still not be a dense blocking regime (zone = one
  directed rail, no multi-rail ZCU map, no STOP/RESET junction mutex,
  assignment still uses static eta).

## Conservative reading

The coordinator order is now deterministic: two processes with different
`PYTHONHASHSEED` values produce the same `lend_lookahead` pickup and loan
counts, and the official 300-run tables are reproducible on the rate-10
lending spot-check. Non-lending cells and low-rate lending match the
frozen draft tables bit-for-bit. High-rate lending means move by at most
about 1.2 s (static) and 5.6 s (rail_capacity at 12 req/min) versus those
frozen tables, without changing the qualitative ranking: look-ahead alone
does not beat myopic no-lending except for the already-present static
rate-12 mean, lending still beats ablation, and the shared-fleet NIV bound
is still tighter.

Even though deterministic zcu now matches rail_capacity on pickup and
loans, **do not add ZCU dominance claims to the manuscript.** The cycle
guard never fired, mean block wait was < 0.2 s, and `n_hold_while_wait` is
an occupancy-accounting difference, not a pickup-time difference. This
30-OHT / one-rail-zone extract may still not be a dense blocking regime.
Demand is still synthetic. The historical `results/sweep_*` and
`results/zcu_sweep_*` files should be kept as a hash-order-affected
record; new claims, if any, should use `results/det_sweep_*`.

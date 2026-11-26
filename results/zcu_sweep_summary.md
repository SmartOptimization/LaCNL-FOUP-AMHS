# Hold-and-wait ZCU sweep

Travel model: `--travel zcu` hold-and-wait in `amhs/zcusim.py`.
Each directed rail is a zone with capacity
max(1, floor(L / (SIZE+MIN_DISTANCE))) from the SMAT2022 vehicle table
(SIZE=784 mm, MIN_DISTANCE=125 mm). A vehicle keeps its current zone
until a slot on the next zone is granted (hold-and-wait). Assignment
still uses static shortest-path eta; reported pickup/delivery include
zone-wait delay. Zone = one directed rail; not a multi-rail ZCU map,
not STOP/RESET junction mutex, not CFR.

Horizon 3600 s, warmup 300 s, rates [4, 6, 8, 10, 12], seeds [1, 2, 3, 4, 5].
Times in seconds, mean (sample std) over seeds that finished.
This file is a lab record, not a manuscript claim.

Wall 67.7 s, MemAvailable min 6140432 KiB (5.856 GiB), peak RSS 154352 KiB, runs finished 100/100.

| rate | policy | completed | unfinished | pickup s | delivery s | loans | return viol. | deadlocks | n_cycle_guard | n_hold_while_wait | rail waits | block wait s | total block s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | lend_lookahead | 215.4 | 0.0 | 71.3 (2.2) | 176.0 (3.4) | 3.6 | 0.0 | 0.00 | 0.00 | 37.4 | 33.6 | 0.061 (0.006) | 13.37 |
| 4 | lookahead_no_lending | 215.4 | 0.0 | 75.1 (4.2) | 179.8 (5.2) | 0.0 | 0.0 | 0.00 | 0.00 | 41.0 | 37.0 | 0.067 (0.012) | 14.82 |
| 4 | nearest_idle | 215.4 | 0.0 | 23.5 (1.7) | 128.2 (4.1) | 0.0 | 0.0 | 0.00 | 0.00 | 17.2 | 15.4 | 0.025 (0.007) | 5.82 |
| 4 | no_lending | 215.4 | 0.0 | 69.3 (3.4) | 174.0 (4.9) | 0.0 | 0.0 | 0.00 | 0.00 | 47.2 | 37.4 | 0.070 (0.014) | 15.40 |
| 6 | lend_lookahead | 331.6 | 0.0 | 73.3 (2.8) | 178.2 (3.9) | 25.6 | 0.0 | 0.00 | 0.00 | 109.2 | 91.6 | 0.106 (0.018) | 36.51 |
| 6 | lookahead_no_lending | 331.6 | 0.0 | 93.4 (6.9) | 198.3 (9.3) | 0.0 | 0.0 | 0.00 | 0.00 | 106.2 | 89.4 | 0.108 (0.026) | 36.83 |
| 6 | nearest_idle | 331.6 | 0.0 | 27.3 (2.1) | 132.1 (4.9) | 0.0 | 0.0 | 0.00 | 0.00 | 55.0 | 43.4 | 0.048 (0.009) | 17.22 |
| 6 | no_lending | 331.6 | 0.0 | 85.7 (6.6) | 190.5 (9.5) | 0.0 | 0.0 | 0.00 | 0.00 | 105.0 | 89.4 | 0.098 (0.011) | 34.19 |
| 8 | lend_lookahead | 440.4 | 0.0 | 92.4 (10.3) | 197.5 (12.2) | 44.6 | 0.0 | 0.00 | 0.00 | 199.8 | 167.0 | 0.150 (0.016) | 69.71 |
| 8 | lookahead_no_lending | 440.4 | 0.0 | 130.9 (20.6) | 236.0 (23.2) | 0.0 | 0.0 | 0.00 | 0.00 | 218.8 | 179.2 | 0.159 (0.024) | 73.02 |
| 8 | nearest_idle | 440.4 | 0.0 | 33.5 (2.2) | 138.6 (4.3) | 0.0 | 0.0 | 0.00 | 0.00 | 103.4 | 80.8 | 0.072 (0.011) | 34.21 |
| 8 | no_lending | 440.4 | 0.0 | 121.5 (21.3) | 226.7 (23.7) | 0.0 | 0.0 | 0.00 | 0.00 | 198.6 | 167.2 | 0.142 (0.007) | 65.29 |
| 10 | lend_lookahead | 553.0 | 0.0 | 204.0 (43.5) | 308.7 (44.8) | 26.4 | 0.0 | 0.00 | 0.00 | 311.4 | 254.0 | 0.174 (0.011) | 99.98 |
| 10 | lookahead_no_lending | 553.0 | 0.0 | 257.2 (50.6) | 362.0 (52.2) | 0.0 | 0.0 | 0.00 | 0.00 | 302.8 | 250.6 | 0.175 (0.021) | 100.67 |
| 10 | nearest_idle | 553.0 | 0.0 | 127.2 (32.6) | 232.0 (32.0) | 0.0 | 0.0 | 0.00 | 0.00 | 315.2 | 260.4 | 0.182 (0.023) | 104.83 |
| 10 | no_lending | 553.0 | 0.0 | 246.2 (49.8) | 351.0 (51.2) | 0.0 | 0.0 | 0.00 | 0.00 | 288.8 | 234.8 | 0.169 (0.024) | 96.30 |
| 12 | lend_lookahead | 668.0 | 0.0 | 496.4 (74.1) | 601.3 (74.6) | 18.0 | 0.0 | 0.00 | 0.00 | 374.8 | 318.0 | 0.179 (0.014) | 124.74 |
| 12 | lookahead_no_lending | 668.0 | 0.0 | 528.8 (73.8) | 633.8 (74.2) | 0.0 | 0.0 | 0.00 | 0.00 | 363.0 | 305.0 | 0.176 (0.010) | 122.45 |
| 12 | nearest_idle | 668.0 | 0.0 | 464.5 (74.9) | 569.4 (75.4) | 0.0 | 0.0 | 0.00 | 0.00 | 402.4 | 334.2 | 0.195 (0.020) | 137.33 |
| 12 | no_lending | 668.0 | 0.0 | 520.4 (73.9) | 625.3 (74.4) | 0.0 | 0.0 | 0.00 | 0.00 | 368.6 | 310.4 | 0.175 (0.024) | 123.05 |

## Paired contrast (same request stream)

Delta = lend_lookahead minus lookahead_no_lending. Negative pickup favours lending.
lend-NIV = lend_lookahead minus nearest_idle (shared-fleet bound).

| rate | n_seeds | pickup lend-ablation | pickup lend-NIV | pickup ablation-nolend | loans | return viol. | deadlock any | n_cycle_guard (all 4) | n_hold_while_wait (lend) | rail waits (lend) | block wait (lend) | total block (lend) | unfinished (all 4) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 5 | -3.7 (2.1) | 47.8 (2.7) | 5.7 | 3.6 | 0.0 | 0.00 | 0.00 | 37.4 | 33.6 | 0.061 | 13.37 | 0.00 |
| 6 | 5 | -20.1 (5.6) | 46.1 (2.5) | 7.7 | 25.6 | 0.0 | 0.00 | 0.00 | 109.2 | 91.6 | 0.106 | 36.51 | 0.00 |
| 8 | 5 | -38.5 (13.1) | 58.9 (8.1) | 9.3 | 44.6 | 0.0 | 0.00 | 0.00 | 199.8 | 167.0 | 0.150 | 69.71 | 0.00 |
| 10 | 5 | -53.3 (11.2) | 76.7 (34.2) | 11.0 | 26.4 | 0.0 | 0.00 | 0.00 | 311.4 | 254.0 | 0.174 | 99.98 | 0.00 |
| 12 | 5 | -32.5 (5.4) | 31.9 (16.5) | 8.5 | 18.0 | 0.0 | 0.00 | 0.00 | 374.8 | 318.0 | 0.179 | 124.74 | 0.00 |

## Deadlocks and unfinished jobs

No deadlocks and no unfinished jobs in the finished runs.

## Cycle guard

The cycle guard never fired in the finished runs (`n_cycle_guard = 0` for every policy/seed).

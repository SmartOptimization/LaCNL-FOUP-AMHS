# Rail-capacity congestion sweep

Travel model: each directed rail is a FIFO resource with capacity
max(1, floor(L / (SIZE+MIN_DISTANCE))) from the SMAT2022 vehicle table
(SIZE=784 mm, MIN_DISTANCE=125 mm). Vehicles release the current rail
before waiting for the next (no hold-and-wait, not full ZCU, not CFR).
Assignment still uses static shortest-path eta; reported pickup/delivery
include queueing delay.

Horizon 3600 s, warmup 300 s, rates [4, 6, 8, 10, 12], seeds [1, 2, 3, 4, 5].
Times in seconds, mean (sample std) over seeds.

| rate | policy | completed | unfinished | pickup s | delivery s | loans | return viol. | block wait s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 4 | lend_lookahead | 215.4 | 0.0 | 71.3 (2.2) | 176.0 (3.4) | 3.6 | 0.0 | 0.06 (0.01) |
| 4 | lookahead_no_lending | 215.4 | 0.0 | 75.1 (4.2) | 179.8 (5.2) | 0.0 | 0.0 | 0.07 (0.01) |
| 4 | nearest_idle | 215.4 | 0.0 | 23.5 (1.7) | 128.2 (4.1) | 0.0 | 0.0 | 0.02 (0.01) |
| 4 | no_lending | 215.4 | 0.0 | 69.3 (3.4) | 174.0 (4.9) | 0.0 | 0.0 | 0.07 (0.01) |
| 6 | lend_lookahead | 331.6 | 0.0 | 73.3 (2.8) | 178.2 (3.9) | 25.6 | 0.0 | 0.11 (0.02) |
| 6 | lookahead_no_lending | 331.6 | 0.0 | 93.4 (6.9) | 198.3 (9.3) | 0.0 | 0.0 | 0.11 (0.03) |
| 6 | nearest_idle | 331.6 | 0.0 | 27.3 (2.1) | 132.1 (4.9) | 0.0 | 0.0 | 0.05 (0.01) |
| 6 | no_lending | 331.6 | 0.0 | 85.7 (6.6) | 190.5 (9.5) | 0.0 | 0.0 | 0.10 (0.01) |
| 8 | lend_lookahead | 440.4 | 0.0 | 93.7 (9.2) | 198.9 (11.2) | 43.2 | 0.0 | 0.14 (0.03) |
| 8 | lookahead_no_lending | 440.4 | 0.0 | 130.9 (20.6) | 236.0 (23.2) | 0.0 | 0.0 | 0.16 (0.02) |
| 8 | nearest_idle | 440.4 | 0.0 | 33.5 (2.2) | 138.6 (4.3) | 0.0 | 0.0 | 0.07 (0.01) |
| 8 | no_lending | 440.4 | 0.0 | 121.5 (21.3) | 226.7 (23.7) | 0.0 | 0.0 | 0.14 (0.01) |
| 10 | lend_lookahead | 553.0 | 0.0 | 208.0 (42.7) | 312.8 (44.0) | 29.0 | 0.0 | 0.18 (0.02) |
| 10 | lookahead_no_lending | 553.0 | 0.0 | 257.2 (50.6) | 362.0 (52.2) | 0.0 | 0.0 | 0.17 (0.02) |
| 10 | nearest_idle | 553.0 | 0.0 | 127.2 (32.6) | 232.0 (32.0) | 0.0 | 0.0 | 0.18 (0.02) |
| 10 | no_lending | 553.0 | 0.0 | 246.2 (49.8) | 351.0 (51.2) | 0.0 | 0.0 | 0.17 (0.02) |
| 12 | lend_lookahead | 668.0 | 0.0 | 501.0 (74.3) | 606.0 (74.8) | 18.8 | 0.0 | 0.19 (0.01) |
| 12 | lookahead_no_lending | 668.0 | 0.0 | 528.8 (73.8) | 633.8 (74.2) | 0.0 | 0.0 | 0.18 (0.01) |
| 12 | nearest_idle | 668.0 | 0.0 | 464.5 (74.9) | 569.4 (75.4) | 0.0 | 0.0 | 0.20 (0.02) |
| 12 | no_lending | 668.0 | 0.0 | 520.4 (73.9) | 625.3 (74.4) | 0.0 | 0.0 | 0.17 (0.02) |

## Paired contrast (same request stream)

Delta = lend_lookahead minus lookahead_no_lending. Negative pickup favours lending.

| rate | pickup lend-ablation | pickup lend-NIV | pickup ablation-nolend | loans | return viol. | block wait (lend) |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | -3.7 (2.1) | 47.8 (2.7) | 5.7 | 3.6 | 0.0 | 0.06 |
| 6 | -20.1 (5.6) | 46.1 (2.5) | 7.7 | 25.6 | 0.0 | 0.11 |
| 8 | -37.2 (13.9) | 60.2 (7.1) | 9.3 | 43.2 | 0.0 | 0.14 |
| 10 | -49.2 (12.6) | 80.8 (33.9) | 11.0 | 29.0 | 0.0 | 0.18 |
| 12 | -27.8 (4.1) | 36.5 (12.5) | 8.5 | 18.8 | 0.0 | 0.19 |

# Sweep results (static shortest-path travel, no ZCU/blocking)

Horizon 3600 s, warmup 300 s, rates [4, 6, 8, 10, 12], seeds [1, 2, 3, 4, 5].
Times are seconds. Values are mean (sample std) over seeds.
Travel times omit congestion; do not interpret as fab-floor cycle times.
The previous 10 req/min skeleton gap (about 62 s vs 171 s pickup) is not used:
it was inflated by concurrent missions on the same OHT under look-ahead.
After a single-reservation fix, numbers are as below.

Policies: `nearest_idle` and `longest_wait` are fab-wide shared fleets (no home-bay
constraint, no mandatory return). They are strong operating-model baselines, not
ablations of the lending protocol. The protocol ablation is `lookahead_no_lending`.

| rate | policy | completed | unfinished | pickup s | delivery s | loans | return viol. | loan-overlap wait s | n waited in loan |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | lend_lookahead | 215.4 (18.3) | 0.0 | 70.6 (1.9) | 175.3 (3.4) | 3.4 (1.9) | 0.0 | 0.00 (0.00) | 0.0 |
| 4 | longest_wait | 215.4 (18.3) | 0.0 | 23.5 (1.7) | 128.2 (4.0) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 4 | lookahead_no_lending | 215.4 (18.3) | 0.0 | 74.4 (4.1) | 179.1 (5.2) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 4 | nearest_idle | 215.4 (18.3) | 0.0 | 23.5 (1.7) | 128.2 (4.0) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 4 | no_lending | 215.4 (18.3) | 0.0 | 69.3 (3.4) | 174.0 (4.9) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 6 | lend_lookahead | 331.6 (18.0) | 0.0 | 71.6 (1.3) | 176.4 (3.4) | 26.0 (7.3) | 0.0 | 0.09 (0.15) | 1.4 |
| 6 | longest_wait | 331.6 (18.0) | 0.0 | 27.3 (2.1) | 132.1 (4.9) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 6 | lookahead_no_lending | 331.6 (18.0) | 0.0 | 91.2 (6.7) | 196.0 (9.4) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 6 | nearest_idle | 331.6 (18.0) | 0.0 | 27.3 (2.1) | 132.1 (4.9) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 6 | no_lending | 331.6 (18.0) | 0.0 | 85.6 (6.6) | 190.4 (9.5) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 8 | lend_lookahead | 440.4 (12.2) | 0.0 | 88.8 (8.6) | 193.9 (10.8) | 45.2 (6.3) | 0.0 | 1.49 (1.24) | 23.0 |
| 8 | longest_wait | 440.4 (12.2) | 0.0 | 33.3 (2.1) | 138.4 (4.2) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 8 | lookahead_no_lending | 440.4 (12.2) | 0.0 | 127.8 (21.3) | 232.9 (23.6) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 8 | nearest_idle | 440.4 (12.2) | 0.0 | 33.3 (2.1) | 138.4 (4.2) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 8 | no_lending | 440.4 (12.2) | 0.0 | 121.1 (21.3) | 226.2 (23.7) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 10 | lend_lookahead | 553.0 (12.9) | 0.0 | 190.9 (38.7) | 295.6 (40.2) | 30.8 (4.5) | 0.0 | 2.55 (1.30) | 37.2 |
| 10 | longest_wait | 553.0 (12.9) | 0.0 | 130.4 (45.1) | 235.1 (44.6) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 10 | lookahead_no_lending | 553.0 (12.9) | 0.0 | 251.8 (51.2) | 356.4 (52.7) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 10 | nearest_idle | 553.0 (12.9) | 0.0 | 130.4 (45.1) | 235.1 (44.6) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 10 | no_lending | 553.0 (12.9) | 0.0 | 245.8 (50.1) | 350.4 (51.6) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 12 | lend_lookahead | 668.0 (19.4) | 0.0 | 487.2 (69.1) | 592.0 (69.6) | 18.8 (3.1) | 0.0 | 0.87 (0.57) | 15.6 |
| 12 | longest_wait | 668.0 (19.4) | 0.0 | 475.8 (77.3) | 580.6 (77.6) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 12 | lookahead_no_lending | 668.0 (19.4) | 0.0 | 519.2 (74.3) | 624.0 (74.9) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 12 | nearest_idle | 668.0 (19.4) | 0.0 | 475.8 (77.3) | 580.6 (77.6) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |
| 12 | no_lending | 668.0 (19.4) | 0.0 | 521.4 (73.9) | 626.2 (74.4) | 0.0 (0.0) | 0.0 | 0.00 (0.00) | 0.0 |

## Paired contrast on the same request stream

Delta = lend_lookahead minus lookahead_no_lending (same rate, seed, arrivals).
Negative pickup delta means the lending protocol reduced mean pickup after look-ahead is held fixed.
Also shown: look-ahead ablation minus myopic no_lending (isolates look-ahead), and
lending minus nearest_idle (gap remaining to a shared fleet with no return-home rule).

| rate | pickup lend-ablation | delivery lend-ablation | pickup ablation-nolend | pickup lend-NIV | loans | overlap wait s |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | -3.8 (2.2) | -3.8 | 5.1 | 47.1 | 3.4 | 0.00 |
| 6 | -19.6 (6.1) | -19.6 | 5.6 | 44.3 | 26.0 | 0.09 |
| 8 | -39.0 (13.6) | -39.0 | 6.7 | 55.5 | 45.2 | 1.49 |
| 10 | -60.9 (13.8) | -60.9 | 6.0 | 60.5 | 30.8 | 2.55 |
| 12 | -32.0 (13.1) | -32.0 | -2.2 | 11.4 | 18.8 | 0.87 |

Bay-level mean pickup delta (lend minus ablation), seconds:

| rate | A1 | A2 | A3 | B1 | B2 | B3 |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | -4.4 | -5.1 | -2.5 | -1.5 | -5.7 | -2.5 |
| 6 | -25.1 | -21.4 | -16.7 | -16.8 | -18.3 | -17.3 |
| 8 | -48.3 | -47.3 | -25.5 | -29.6 | -28.6 | -46.3 |
| 10 | -129.8 | -33.7 | -43.0 | -68.3 | -62.8 | -13.4 |
| 12 | -52.1 | -5.0 | -53.6 | -55.1 | -23.0 | 5.5 |

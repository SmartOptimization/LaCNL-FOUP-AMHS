# Experimental protocol variants (not official det_sweep policies)

Date: 2026-11-26 (Asia/Shanghai).

Official `lend_lookahead` defaults are unchanged: T_la = 90 s, R = 1,
λ = 40 s, L_max = 1, empty-queue bidding, CFP only when no currently idle
home vehicle, immediate empty return to the first home stocker, slack 60 s,
lex bid (cost, bay, name). Do not overwrite `results/det_sweep_*`.
Do not put unofficial smoke numbers in the paper.

## `nearest_idle_return`

A shared-fleet baseline with home return, so the paper can separate
"centralized sharing" from "never return home."

- Assignment: same as official `nearest_idle` (any currently idle OHT, global
  pool, myopic cost = ETA − arrival).
- After every delivery, the vehicle empty-returns to the first home-bay
  stocker (the same home-port rule as a LaCNL loan return) before it is idle
  again. This is not a loan; loan counters stay at zero.

## `lend_flex`

An explicit LaCNL variant aimed at the official gap versus NIV (mandatory
empty return, L_max = 1, R = 1, empty-queue bidding, λ = 40 s). Official
`lend_lookahead` is not modified.

Rules:

1. Local look-ahead is the official T_la = 90 s rule, plus: a vehicle that is
   still away on an open loan may be assigned a *home-bay* request (recall
   with work). That recall closes the outbound-loan slot at commit.
2. CFP still opens only when the local look-ahead set has no currently idle
   home vehicle (same trigger as official LaCNL).
3. L_max = 2 concurrent *new* outbound loans per lender bay. A vehicle
   already away may take another loaned request without consuming an extra
   slot (continuation).
4. Adaptive reserve: R_eff = 0 if the lender has at least 3 currently idle
   home vehicles; otherwise R_eff = 1. A new loan is refused if
   n_idle_home − R_eff < 1.
5. Adaptive λ: λ_eff = 0 if n_idle_home − R_eff ≥ 2, else λ_eff = 40 s
   (the official λ). Bid cost is ETA − arrival + λ_eff.
6. Empty-queue rule is kept for *new* loans (a lender with a non-empty home
   queue does not bid a new home vehicle). An already-away idle vehicle may
   still be bid.
7. Delayed / on-demand return: after a loaned delivery the vehicle stays at
   the destination, remains counted as one outbound loan, and is idle there.
   If no new job is committed within T_stay = 90 s, it empty-returns home
   and the loan closes. A new loan continuation or a home recall cancels the
   stay.
8. Soon-arriving demand protection: a *new* loan from a lender is refused if
   a still-future request in the pre-generated stream has origin in that bay
   and arrival time in (now, now + 90 s], and lending would leave
   n_idle_home − 1 − R_eff < 1. This uses the synthetic Poisson stream that
   the skeleton already generates in full before the run (documented as
   known arrivals of this experiment, not unpublished process routes).
9. Bids still use lex (cost, bay, name) in sorted bay-name order, and a loan
   is accepted only if bid cost is strictly below the best local cost.

## Official policies

`nearest_idle`, `no_lending`, `lookahead_no_lending`, and `lend_lookahead`
keep their official rules and parameters.

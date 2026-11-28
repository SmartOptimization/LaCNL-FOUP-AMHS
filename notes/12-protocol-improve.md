# lend_demand: demand-driven return (protocol improvement)

Date: 2026-11-27 (Asia/Shanghai).

This note describes an experimental policy `lend_demand`. It is not official
LaCNL (`lend_lookahead`) and does not replace `lend_flex`. Official
`lend_lookahead` defaults remain T_la = 90 s, R = 1, λ = 40 s, L_max = 1,
empty-queue bidding, immediate empty return, slack 60 s. Do not copy probe
numbers from this work into the paper as official results.

## Why lend_flex records return-deadline violations

Official LaCNL counts a violation if an immediate empty return after a single
loan arrives after `t_del + return + 60 s`, and only for requests that arrived
after warmup.

`lend_flex` instead stays at the destination for a rigid T_stay = 90 s, then
*always* empty-returns, and sets the deadline at each loan commit to
`t_del + 90 + planned_return + 60`. The delayed-return path then counts a
violation whenever `env.now > loan_deadline`, **without** the official warmup
filter.

The empty-return path counts a violation with
`if env.now > (veh.loan_deadline or 0)`. The unofficial FULL re-probe
(`results/full_proto.json`) logged those events: **every stored flex
violation had `loan_deadline is None`**, so the test reduced to
`env.now > 0` and the recorded "overshoot" was just the simulation clock
(hundreds to thousands of seconds). These are false positives, not missed
60 s slacks.

How the deadline becomes None mid-return: during the uninterruptible empty
return the vehicle still looks `currently_idle` (`processing` is false). A
home recall (or other commit that closes the loan) can clear
`loan_from` and `loan_deadline` while the travel timeout is still running.
When the travel finishes, the return path still increments the counter
against a now-missing deadline.

The same path also has no warmup filter (unlike official LaCNL). In the
logged events the clock was already past warmup, so the warmup hole was not
the reason these cells were non-zero.

The rigid 90 s stay-then-return, even when the home bay is not short, is a
separate performance problem (empty spine trips) and is why `lend_flex`
stays far behind NIV.

Phase 0 (unofficial, seed 1) had 2 / 15 / 30 / 38 / 3 violations at
20–100 req/min, peaking at mid-high load where stay-then-return is common
and dropping at 100 req/min, where vehicles more often take another job
within 90 s and rarely complete an empty return (so the counter is barely
exercised). The re-probe reproduced those counts exactly.

## Policy name

`lend_demand` — demand-driven contract-net lending with home recall.

## Rules

1. **Jurisdiction is kept.** Every vehicle has a home bay. Assignment is by
   bay coordinators and a contract-net loan, not a global shared pool.
   Vehicles of a short home bay are not offered to a foreign CFP.

2. **Local look-ahead** uses T_la = 90 s, including an away home vehicle
   (loaded recall).

3. **CFP / bids.** Lender bids are considered even when the borrower has a
   local vehicle. A loan is accepted only if its bid cost is strictly below
   the best local cost. Bid cost is ETA − arrival + λ_eff, with λ_eff = 0
   when the lender has at least two currently idle at-home vehicles, else
   λ = 20 s. A slack neighbour that is genuinely closer can be borrowed; a
   local vehicle is preferred unless the saving beats λ. This is not NIV:
   NIV has no λ, no reserve, and never returns.

4. **New loans and reserve.** There is no L_max cap. A *new* at-home loan is
   allowed only if the lender is not short and at least R_eff idle at-home
   vehicles would remain. R_eff = 1 if the lender has a home queue or a
   still-future request in the pre-generated stream within 90 s; otherwise
   R_eff = 0. An already-away vehicle may take further borrower work only
   if its home is not short and it has not been recalled.

5. **When a home bay is short.** The home needs `max(0, queue − at-home
   look-ahead vehicles)` vehicles back, at least one if the queue is
   non-empty and no at-home vehicle is currently idle, and one if there is
   soon home demand and no at-home idle or soon-free vehicle.

6. **Demand-driven return, not a timed stay.** After a loaned delivery the
   vehicle stays at the destination and remains an outbound loan. It does
   not empty-return on a clock. If the home is short, the nearest idle away
   vehicles are recalled: they either take a home request (loaded recall,
   loan closes at commit) or empty-return to the first home stocker.
   `processing` is true during the empty return so the vehicle is not
   offered mid-trip.

7. **Return deadline.** A deadline is armed only when a return is
   *commanded*: `now + travel_home + 60 s`. Staying abroad while the home
   is not short is not a violation. A violation is counted only if the
   commanded empty return (or a loaded-recall pickup) misses that deadline
   after warmup.

Zero-fleet bays (A19, A20, B19, B20) still have no source vehicles and can
only borrow.

## What this is not

It is not official LaCNL and not NIV. Home membership, reserve, λ, and
recall remain. It is not a silent edit of `lend_flex`.

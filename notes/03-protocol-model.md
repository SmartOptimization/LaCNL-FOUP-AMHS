# Protocol and model note — Direction 1 (6-page slice)

Working language: English. Target venue: CSCWD 2027, 6 IEEE pages.  
Slice: cross-bay collaborative vehicle lending and FOUP task assignment.  
Out of scope for the main contribution: fab-wide conflict-free routing, and any MARL training.

## Entities

- **FOUP transport request** `r = (o, d, t_arr)`: move one FOUP from an equipment or stocker port `o` to a port `d`. The origin bay `B(o)` is the bay of the rail that hosts `o`.
- **OHT** `v` with a **home bay** `H(v)` (the intra-bay of its source initial rail). At any time `v` is idle at a port, or busy on a mission, or returning from a loan.
- **Bay coordinator** `C_b` for each intra-bay `b ∈ {A1,A2,A3,B1,B2,B3}`:
  - a FIFO (or priority) queue of unassigned requests with `B(o) = b`;
  - the pool of home vehicles `H(v) = b`, plus any vehicles currently loaned *into* `b`;
  - a reserve rule: do not lend if doing so would leave fewer than `R` idle home vehicles (`R = 1` in the skeleton).

InterBay2 has no coordinator. It is only a transit spine.

## Lower layer: look-ahead assignment on an available set

When coordinator `C_b` is allowed to assign request `r`, it builds a candidate set `V(r)`:

1. Idle vehicles already under `C_b`.
2. Look-ahead: home vehicles that will become idle at a known port at time `t_free ≤ t_now + T_la` (`T_la = 90` s in the skeleton), as in the spirit of Benzoni, Yugma, and Bect (IEEE TSM 2023): use soon-available vehicles, not only currently idle ones.

For each candidate `v`, the assignment cost is

    c(v, r) = t_eta(v, o) − t_arr + λ * 1[v is a loan]

where `t_eta` is empty-travel time on the static shortest path from `v`’s current (or future free) port to `o`, plus waiting for `v` to become free, and `λ = 40` s is the inter-bay lending penalty in the skeleton. The lowest-cost finite candidate is chosen. Paths are computed on the directed SMAT2022 rail graph; this is a travel-time estimator, not a conflict-free router.

## Upper layer: contract-net lending / return

If `C_b` has no idle home vehicle (and, in the skeleton, therefore issues a call), it broadcasts a **call for proposals** to the other five coordinators:

- Each `C_k` may bid a home idle vehicle only if `idle_k − R ≥ 1`.
- The bid is `(v, c(v, r) + λ)`.
- `C_b` awards the loan if the best bid is strictly cheaper than the best local look-ahead cost (including waiting for a soon-free local vehicle).
- The loan contract records lender `k`, borrower `b`, vehicle `v`, and a **return deadline** `t_free_of_mission + slack` (`slack = 60` s).
- After unloading at `d`, a loaned vehicle makes an empty **return** to a stocker port of `H(v)`. If the mission overruns the deadline, a **return violation** is counted.

This is deliberately a protocol (who may lend, when a bid is legal, when the vehicle must return, how the borrower is charged), not a learned multi-agent policy. It is the CSCWD hook: design of collaboration methods, processes, mechanisms, and protocols among bay coordinators, and it can be discussed against SS9 (adaptive multi-agent systems with feedback) without claiming a special-session CFP that was not posted in full.

## Harm to the lender bay

The reserve `R`, the additive lending cost `λ`, and the mandatory return after the mission are the first protections. Later revisions may add: a cap on concurrent outbound loans; a bid rejection when the lender’s own queue is non-empty; and a tighter deadline tied to the lender’s next predicted request.

## Baselines (implemented in the skeleton)

1. **Nearest idle vehicle (NIV)** — global pool, no home-bay constraint, assign the idle OHT with smallest empty-travel time to the request’s origin.
2. **Longest wait (LW)** — global pool; when several requests are queued, serve the oldest first, still with nearest idle.
3. **Per-bay jurisdiction, no lending** — a request originating in `b` may only be assigned a vehicle with `H(v) = b`.

The proposed policy is **look-ahead + contract-net lending** (`lend_lookahead`).

## Demand (labelled synthetic)

SMT2020 process tables are not in the public SMAT2022 repo. Requests are generated as a Poisson process on the reduced port set, with a mixture of A↔B (etch–litho) moves, intra-bay moves, and same-row inter-bay moves, plus a small fraction of destinations at stocker ports. This is synthetic demand on a real layout, and will be described as such in the paper.

## Metrics

Mean request-to-pickup time; mean request-to-delivery time (load and unload included); standard deviation of per-bay vehicle utilisation (balance); loan count; return violations; mean assignment decision time.

## Tightened reserve / return rules (11 Nov 2026)

Implemented in the current simulator, in addition to R = 1 and the mandatory empty return:

- A lender may bid only if its own request queue is empty.
- At most one concurrent outbound loan per lender bay (`MAX_OUTBOUND_LOANS = 1`).
- The return deadline is `t_delivery + empty_return + slack` (slack = 60 s). A return violation is counted if the vehicle completes the return after that deadline, and only for requests that arrived after warmup.
- Look-ahead may reserve at most one next job on a vehicle. Empty travel of a reserved job is computed from the port at which the current job will end, not from the vehicle’s port at assignment time. A vehicle never runs two missions concurrently. (The first skeleton violated this and is not to be cited.)

## Ablation and harm metrics

- **Protocol ablation:** `lookahead_no_lending` uses the same local look-ahead candidate set and cost (without λ) but never issues a call for proposals.
- **Loan-overlap wait:** for each completed request, the length of the intersection between `[t_arrive, t_assign]` and outbound-loan intervals of the origin bay. This is the measurable lender-bay extra wait. Do not use exposed-versus-unexposed mean pickup as a causal harm figure; it is confounded by the surplus-idle bid rule.
- **Paired contrast:** on the same (rate, seed) request stream, mean pickup of `lend_lookahead` minus `lookahead_no_lending` isolates the protocol. Bay-level pickup deltas are also recorded.

## Demand (unchanged)

SMT2020 process tables are not in the public SMAT2022 repo. Requests remain a labelled synthetic Poisson process on the reduced port set.

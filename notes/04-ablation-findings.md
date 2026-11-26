# Ablation findings (11 Nov 2026, Asia/Shanghai)

See `results/README.md` for the tables. Short interpretation only.

- The first skeleton’s 10 req/min pickup gap (about 62 s vs 171 s) was a reservation bug, not a lending effect. Do not cite it.
- After the fix, look-ahead without lending is slightly *worse* than myopic no-lending at rates 4–10 (about 5–7 s more pickup). The lending gain versus no-lending is therefore not an artefact of look-ahead; if anything, look-ahead is a small handicap in this static-travel model.
- Holding look-ahead fixed, contract-net lending reduces mean pickup, with the largest paired mean reduction at 10 req/min (−60.9 s, sample std 13.8 s over five seeds). Loan activity peaks at 8 req/min and shrinks under global saturation at 12 req/min.
- Nearest idle (shared fleet, no return) remains the best policy until saturation, as expected. The paper should present it as a bound, not as the jurisdiction model the protocol is meant to improve.
- Lender harm under the tightened rules is small: zero return violations; mean loan-overlap wait at most about 2.6 s (rate 10).

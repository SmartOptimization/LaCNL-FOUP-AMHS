# Demand-Driven Contract-Net Lending for Cooperative OHT Dispatching in Semiconductor AMHS

Reproduction package for the paper *Demand-Driven Contract-Net Lending for Cooperative OHT Dispatching in Semiconductor AMHS* (LaCNL).

Repository: https://github.com/SmartOptimization/LaCNL-FOUP-AMHS

The current 6-page official draft (IEEE letter, 28 November 2026, Asia/Shanghai) is `paper/paper.pdf` and `paper/paper.tex`, also archived as `paper/paper-official-2026-11-28-2124.pdf` and `.tex`. Compile with `paper/compile.sh` (three `pdflatex` passes, vendored IEEEtran, `pbalance`).

## Proposed method

The proposed protocol is **demand-driven** Look-ahead Contract-Net Lending (`lend_demand` in `scripts/run_skeleton.py`). Local work is assigned by look-ahead, loans are awarded through a contract-net, and a borrowed vehicle may keep serving the borrower until the home bay would otherwise go short, when a loaded recall or an empty return is commanded.

Related policies used in the paper (all implemented in `scripts/run_skeleton.py`; official `lend_demand` and `lend_lookahead` defaults are left unchanged):

- `nearest_idle` — nearest-idle shared fleet (NIV)
- `lend_lookahead` — historical rigid-return LaCNL
- `lend_demand_rigid` — matched-rigid sibling of `lend_demand` (return rule only)
- `lend_demand_r` / `lend_demand_c` / `lend_demand_nf` — future-request lookahead used only for reserve \(R_{\mathrm{eff}}\), only for shortage count \(n_k\), or not at all (DD-R, DD-C, DD-NF)
- `lend_demand_pr` — demand-driven pending-recall (DD-PR)
- `shared_lookahead` — shared-fleet look-ahead (SL)

`lend_flex` remains in the simulator for development history but is **not** used in the paper.

## Official result files

Do not overwrite the frozen official JSON listed below, or `results/det_sweep_*`.

| Paper tables / claims | Source files |
| --- | --- |
| Table I (500-OHT static pickup, NIV / historical rigid / demand-driven) | `results/full_reprobe.json` |
| Table II and 60/80/100 matched-rigid and DD-NF pickups | `results/review_full_ablation_raw.json`, `results/review_t33_full_restat_raw.json`, `results/review_t33_full_variants_raw.json`, `results/review_t35_pr_stationary_raw.json` |
| Table III (30-OHT R6 static and rail-capacity) | `results/det_sweep_raw.json` (NIV, historical rigid), `results/review_r6_raw.json` (matched rigid, demand-driven, DD-NF) |
| Table III Late/Cmd under Rule B (commands armed after warmup) | `results/review_t37_audit_r6_raw.json`, `notes/16-recall-window-audit.md` |
| Table IV and 80 req/min migrating-hotspot metrics | `results/review_t35_hotspot_raw.json` |
| Table IV Late/Cmd under Rule B | `results/review_t37_audit_hotspot_raw.json`, `notes/16-recall-window-audit.md` |
| Fixed-A / Fixed-B controls, including DD-R and DD-NF | `results/review_t36_fixed_hotspot_raw.json` |
| 50% and 0% future-request visibility | `results/review_t36_visibility_raw.json` |
| Hold-and-wait matched rail capacity (19,699 events) | `results/det_sweep_raw.json` (`travel_mode=zcu` vs `rail_capacity`) |

`results/obsolete_v1/` is invalid and must not be cited. Short `results/smoke_*` runs are unofficial.

Recall Late/Cmd in the paper uses **Rule B**: deadline-bearing commands armed at or after warmup, tracked through the fulfillment check. See `notes/15-recall-stat-audit.md` and `notes/16-recall-window-audit.md`.

## Layout extracts

- `data/reduced/`: official SMAT2022-LVHM_E-R6 extract (30 OHTs, 6 intra-bays). `sp_cache.pkl` holds cached static shortest-path times for this extract.
- `data/lvhm_e_full/`: largest faithful public extract (SMAT2022-LVHM_E-FULL). **500 OHTs**, 40 intra-bays (A1–A20, B1–B20), InterBay1/2/3, 2858 nodes, 3424 rails. A19, A20, B19, and B20 have zero source vehicles (a workbook fact; no vehicles were invented). No all-pairs `sp_cache.pkl` is included; `get_layout(layout_dir=...)` uses lazy Dijkstra.
- `data/SMAT2022/`: public source files needed for reproduction, taken from the SMAT2022 dataset of Lee, Song, Chang, and Park, [https://github.com/kwoo-lee/SMAT2022](https://github.com/kwoo-lee/SMAT2022) (dataset 4 / LVHM_E workbook and generic documentation). The public workbook contains 500 vehicles, not 1000.

## How to run

```bash
python3 -m venv venv-amhs
./venv-amhs/bin/pip install -r requirements.txt
# R6 example (historical rigid-return LaCNL)
./venv-amhs/bin/python scripts/run_skeleton.py --travel static --policies lend_lookahead --horizon 3600 --warmup 300 --rate 10 --seed 1
# proposed demand-driven protocol on the same extract
./venv-amhs/bin/python scripts/run_skeleton.py --travel static --policies lend_demand --horizon 3600 --warmup 300 --rate 10 --seed 1
# full extract (layout load / lazy paths; a full-fab official sweep needs a larger machine)
./venv-amhs/bin/python -c "from amhs.layout import get_layout; L=get_layout('data/lvhm_e_full'); print(len(L['vehicles']), L['lazy_sp'])"
```

Regeneration entry points for the review campaigns are `scripts/run_full_reprobe.py` and `scripts/run_review_t33.py` through `scripts/run_review_t37.py`. Re-running them is not required to read the paper; the official JSON listed above is already in `results/`.

Dependencies: Python 3.11+ and `requirements.txt` (`simpy`, `pandas`, `openpyxl`, `numpy`). This is a CPU discrete-event simulator, not a GPU job.

## Notes

Protocol and audit notes `notes/12-protocol-improve.md` through `notes/16-recall-window-audit.md` document the demand-driven family, fab-scale tables, and the Late/Cmd window used in the draft.

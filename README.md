# Look-ahead Contract-Net Lending for FOUP Dispatching in Semiconductor AMHS

Reproduction package for the paper *Look-ahead Contract-Net Lending for FOUP Dispatching in Semiconductor AMHS* (LaCNL).

Repository: https://github.com/SmartOptimization/LaCNL-FOUP-AMHS

## Official versus unofficial results

- Official published numbers are `results/det_sweep_*` only (300 runs on SMAT2022-LVHM_E-R6: 6 intra-bays, InterBay2, 30 OHTs). Those files must not be overwritten.
- Earlier `results/sweep_*`, `results/ablation_*`, and `results/zcu_sweep_*` tables are retained for traceability. The official contrast uses `det_sweep_*`.
- `results/obsolete_v1/` is invalid and must not be cited.
- `results/smoke_protocol_r6.*`, `results/smoke_qlearn_r6.*`, and `results/smoke_hong2022_ql_r6_weights*` are unofficial short smokes (horizon 600 s or training 400 s, one seed). They must not be copied into the paper or treated as official results, or as published numbers from Hong, Hwang, and Jang (IEEE TSM, 2022).

## Layout extracts

- `data/reduced/`: official SMAT2022-LVHM_E-R6 extract (30 OHTs, 6 intra-bays). `sp_cache.pkl` holds cached static shortest-path times for this extract.
- `data/lvhm_e_full/`: largest faithful public extract (SMAT2022-LVHM_E-FULL). **500 OHTs**, 40 intra-bays (A1–A20, B1–B20), InterBay1/2/3, 2858 nodes, 3424 rails, 4360 kept ports (4352 EQPPort + 4 COMMIT + 4 COMPLETE). A19, A20, B19, and B20 have zero source vehicles (a workbook fact; no vehicles were invented). No all-pairs `sp_cache.pkl` is included; `get_layout(layout_dir=...)` uses lazy Dijkstra.
- `data/SMAT2022/`: public source files needed for reproduction, taken from the SMAT2022 dataset of Lee, Song, Chang, and Park, [https://github.com/kwoo-lee/SMAT2022](https://github.com/kwoo-lee/SMAT2022) (dataset 4 / LVHM_E workbook and generic documentation). The public workbook contains 500 vehicles, not 1000.

## How to run

```bash
python3 -m venv venv-amhs
./venv-amhs/bin/pip install -r requirements.txt
# official default is R6
./venv-amhs/bin/python scripts/run_skeleton.py --travel static --policies lend_lookahead --horizon 3600 --warmup 300 --rate 10 --seed 1
# unofficial protocol smoke (writes results/smoke_*; refuses det_sweep_* names)
./venv-amhs/bin/python scripts/run_smoke_protocol.py
# full extract (layout load / lazy paths; a full-fab official sweep needs a larger machine)
./venv-amhs/bin/python -c "from amhs.layout import get_layout; L=get_layout('data/lvhm_e_full'); print(len(L['vehicles']), L['lazy_sp'])"
```

Dependencies: Python 3.11+ and `requirements.txt` (`simpy`, `pandas`, `openpyxl`, `numpy`). This is a CPU discrete-event simulator, not a GPU job.

## Experimental policies beyond the official `det_sweep` set

See `notes/10-protocol-variants.md` and `notes/11-hong2022-ql.md`.

- Official `lend_lookahead` defaults are unchanged (`T_la=90` s, `R=1`, `λ=40` s, `L_max=1`, empty-queue bidding, immediate empty return).
- `nearest_idle_return`: NIV assignment plus mandatory empty return to the first home stocker.
- `lend_flex`: delayed return, `L_max=2`, adaptive reserve and `λ`, soon-arriving demand protection.
- `qlearn_assign`: prototype linear Q-learning assignment inspired by Hong, Hwang, and Jang (2022). Assignment only; their route-guidance, layout, and published numbers are not reproduced.

## Paper typography

`paper/compile.sh` (three `pdflatex` passes, letter IEEEtran, `pbalance`).

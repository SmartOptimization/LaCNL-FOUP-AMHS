# SMAT2022-LVHM_E-FULL extract

Date: 2026-11-26 (Asia/Shanghai).

## What was built

A new extract prefix, `data/lvhm_e_full/`, produced by
`scripts/extract_full_layout.py`. The official R6 extract
`data/reduced/` (SMAT2022-LVHM_E-R6) is untouched.

Source: the only public workbook in `data/SMAT2022`,
`General Data/dataset 4/SMAT_2022_Model_Data_-_LVHM_E.xlsx`, from
https://github.com/kwoo-lee/SMAT2022 at commit
`a6df7fef99745fa49cf347306abaeb4b19002169`.

## Actual counts (workbook facts, not invented scale)

The public LVHM_E workbook contains **500 vehicles**, not 1000.
This extract is the largest faithful public layout:

- 40 intra-bays: A1–A20, B1–B20
- 3 spines: InterBay1, InterBay2, InterBay3
- 2858 nodes, 3424 rails (weakly connected)
- 1116 equipment
- 4360 kept ports: 4352 EQPPort + 4 COMMIT + 4 COMPLETE
- 500 OHTs on their workbook initial rails and home bays

Vehicle home counts follow the workbook initial rail:

- 15 vehicles each: A1–A13, B1–B15
- 10 vehicles each: A14–A18, B16–B18
- **0 vehicles:** A19, A20, B19, B20 (rails and tools exist; no source vehicles were invented)

Track buffers (LSTB/RSTB/UTB) are omitted, as in R6.

No all-pairs `sp_cache.pkl` is written for this extract. Official R6 travel
times use the existing cache. The full graph uses lazy Dijkstra in
`amhs.layout.get_layout(layout_dir=...)`. Eager all-pairs maps on 2858 nodes
should be built only on a machine with more than about 15 GiB of RAM (and preferably with swap, or 16–32 GiB).

## Simulator notes

- Default `get_layout()` remains R6, so official `det_sweep` scripts stay
  reproducible.
- Demand generation skips every `InterBay*` bay (COMMIT/COMPLETE ports on
  InterBay1/3 are not FOUP origins).
- Coordinators are created for every intra-bay that has ports, including the
  four zero-fleet bays, so those bays can borrow. On R6 this set equals the
  six vehicle-home bays, so official bay order is unchanged.

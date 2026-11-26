# SMAT2022 public data inventory (inspected 2026-11-11, Asia/Shanghai)

Source repository: https://github.com/kwoo-lee/SMAT2022  
Cloned commit: `a6df7fef99745fa49cf347306abaeb4b19002169`  
WSC 2022 paper: Lee, Song, Chang, Park, "A New AMHS Testbed for Semiconductor Manufacturing", https://informs-sim.org/wsc22papers/339.pdf, DOI 10.1109/WSC57314.2022.10015476.

## What is actually in the public repo

The clone contains:

- `README.md` and `README/SMAT2022FAB.png`
- `SMAT_2022_generic.docx` (Release 0.1, 11/2022) — table and ZCU documentation
- `SMAT_2022_PINOKIO_documentation.docx` — incomplete/stub documentation
- `General Data/dataset 4/SMAT_2022_Model_Data_-_LVHM_E.xlsx` (1,051,571 bytes)
- a Visual Studio `.vs/slnx.sqlite` file (ignored for science)

The Excel workbook has nine AMHS sheets: Address (2,858 nodes), ZCU (734), Rail (3,424 links), Bay (43: 40 INTRABAY + 3 INTERBAY), Equipment (1,116), PortType (6), Port (22,120), VehicleType (1), Vehicle (500).

These facts come from the files, not from the paper alone:

- Intra-bays are two rows, `A1`–`A20` and `B1`–`B20`. Spines are `InterBay1` (south, neighbors all B), `InterBay2` (middle, neighbors all A and B), `InterBay3` (north, neighbors all A).
- Each intra-bay has exactly one equipment row with `TOOL_GROUP = STOCKER` (e.g. `STOCKER_A1`) and two `EQPPort`s on that stocker.
- Port types in the workbook are `COMMIT`, `COMPLETE`, `EQPPort`, `LSTB`, `RSTB`, `UTB`. Track buffers (`LSTB`/`RSTB`/`UTB`) have no equipment name (the `EQP_NAME` field is `,`).
- `VehicleType.MAX_SPEED` is documented in `SMAT_2022_generic.docx` as millimetres per second. The workbook value is 1500 mm/s (1.5 m/s), with acceleration 2000 mm/s² and deceleration 3000 mm/s². The WSC 2022 paper quotes 5.0 m/s straight and 1.0 m/s on curves for an S-company specification. This skeleton uses the workbook + docx units (mm, 1500 mm/s) and states a 1000 mm/s curve speed as an assumption, because the Excel `Rail.MAX_SPEED` column is identically 1 and no curve speed column exists.
- Node coordinates are consistent with millimetres: a typical intra-bay y-span is 62,500 mm (62.5 m; the paper said 60 m) and InterBay2 x-span is 300,328 mm (≈300 m; the paper said 360 m). Those paper numbers are not overwritten; they simply do not match this Excel release exactly.
- `Port.DISTANCE` never exceeds the Euclidean length of its `RAILLINE`.

## What the repo does not contain (do not invent)

- The other three models named in README.md (`HVLM`, `LVHM`, `HVLM_E`) are not in the clone.
- No `SMT2020` folder and no process-step, bill-of-process, or lot-release tables. Lot demand in this project is therefore synthetic traffic on the SMAT2022 layout, not SMT2020 routes.
- No `Pinokio_Demo.exe` and no `PinokioGuide`. The WSC paper's original runs used commercial Pinokio; we do not use it.
- The paper's promised `Instruction for AMHS.pdf` is not in the repo; `SMAT_2022_generic.docx` is the available specification.

B1–B9 are marked `RETICLE = 1` in the Bay sheet (lithography-side in this extract). A-side tool groups in A1–A3 are dry-etch (`DE_BE_*`); B1–B3 are lithography (`Litho_*`). That process split is why this reduced slice is useful for cross-bay lending.

# Reduced layout SMAT2022-LVHM_E-R6

Instance name: `SMAT2022-LVHM_E-R6`  
Extractor: `scripts/extract_reduced_layout.py`  
Output: `data/reduced/` (CSV + `manifest.json`)

## What was kept, and why

From the only public SMAT2022 workbook (dataset 4, LVHM_E):

| Item | Kept | Why |
| --- | --- | --- |
| Intra-bays | A1, A2, A3, B1, B2, B3 | Six contiguous bays at the west end of the fab. A1–A3 are dry-etch tool groups (`DE_BE_*`); B1–B3 are lithography (`Litho_*`). That gives genuine cross-row, cross-process FOUP moves. B1–B3 also have `RETICLE = 1` in the Bay sheet. Each of the six bays has one `STOCKER`. |
| Spine | Full `InterBay2` (744 rails,  the middle spine) | Every kept intra-bay shares two nodes with InterBay2, so A-row and B-row can reach each other without InterBay1 or InterBay3. The full spine is retained rather than a cropped x-slice, because InterBay2 is a fab-length directed corridor; cutting it would risk breaking unidirectional return paths. Shortest-path routing still uses the short west segment for A1–A3 / B1–B3 traffic. |
| Equipment | All 145 tools in the six intra-bays, including 6 stockers | Keeps tool-port and stocker semantics. InterBay2 has no process equipment in the source file. |
| Ports | All 568 `EQPPort`s of those tools (including 2 stocker ports per bay) | Demand pickup/drop locations. |
| Vehicles | 5 OHTs per intra-bay, 30 total | “Tens of OHTs”, not the source 500. Taken as the first five source vehicle names whose initial rail already lies in that bay. No vehicles start on InterBay2 in the source file. |

The extracted directed graph is weakly connected (checked by the extractor).

## What was left out

- Intra-bays A4–A20 and B4–B20, and spines InterBay1 and InterBay3.
- The remaining 10 source vehicles in each of A1–A3 and B1–B3 (those bays have 15 vehicles in the workbook).
- Track buffers `LSTB` / `RSTB` / `UTB`. The source file has 148 of each type on every intra-bay. A junction-rail filter was applied in the extractor and yielded zero buffer ports on the kept intra-bay / InterBay2 interface; stocker ports are the storage interface in this slice. This is a layout fact of the extract, not a claim that the fab has no track buffers.
- COMMIT/COMPLETE ports (they sit on InterBay1/InterBay3 only).

## Units and travel-time assumptions (labelled)

- Coordinates and `DISTANCE` are treated as millimetres, following `SMAT_2022_generic.docx` (`VehicleType.MAX_SPEED` in mm/s).
- Straight-rail speed = 1500 mm/s (workbook).
- Curve-rail speed = 1000 mm/s. This is an assumption: the Excel has `CURVE ∈ {0,1}` but no curve speed, and every `Rail.MAX_SPEED` is 1. The WSC 2022 paper’s 5.0 / 1.0 m/s figures are not used as Excel values.
- Load and unload time = 15 s each. Not present in the workbook; labelled as a modelling assumption.
- The first skeleton uses static shortest-path travel times. It does not model ZCU merging, blocking, or conflict-free reservations.

## Counts (from `data/reduced/manifest.json`)

- 852 nodes, 978 rails (A1 37, A2 40, A3 40, B1 37, B2 40, B3 40, InterBay2 744)
- 145 equipment, 568 ports, 30 vehicles (5 per home bay)

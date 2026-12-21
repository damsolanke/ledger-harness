### Conveyance Study Summary for Solicitation FA4610-26-R-0031
**Project**: Pacific Crest Space Force Annex (PCSFA), Los Angeles County, California  
**Deliverable Path**: `/filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/submission.zip` (mirrored at `/filesystem/output/submission.zip`)  
**Package Contents**: `conveyance_study.xlsx` and `conveyance_study_report.md` (at zip root)

---

### Response to Reviewer's Comment
*Defect Correction*: The placeholder Segments polyline noted by the reviewer (`(1050,2100) -> ...`) was an initial provisional stub; all segment polylines have been fully updated to the precise site survey and engineering coordinates from C-101 and E-101: C01 now originates at SS-1 F1 duct stub-out `(280.0, 640.0)`, avoids the 20-ft tree protection zone of oak T-201 at `(520.0, 655.0)`, crosses Mission Drive via Jack-and-Bore from `(740.0, 710.0)` to `(810.0, 710.0)`, and terminates at MB-1 MSG-A entry zone `(1100.0, 730.0)`.

---

### Key Recommendations & Findings

1. **Recommended Conveyance per Item**:
   - **C01 (SS-1 F1 to MB-1 MSG-A)**: Concrete-Encased Ductbank (`CEDB`), 2 sets of 3-1/c 750 kcmil Al in 6" EB-20 ductbank (2x2, 2 spare ducts = 50% spares), with 70 LF Jack-and-Bore (`JB`) under Mission Drive. Route length: 910 ft. Total project cost: **$247,590.91** ($272.08/LF).
   - **C02 (SS-1 F2 to MB-1 MSG-B)**: Concrete-Encased Ductbank (`CEDB`), 2 sets of 3-1/c 750 kcmil Al in 6" EB-20 ductbank (2x2, 2 spare ducts), with 70 LF Jack-and-Bore under Mission Drive. Maintains $>290$ ft separation from C01 (exceeding 20 ft redundancy rule). Route length: 1,150 ft. Total project cost: **$297,391.24** ($258.60/LF).
   - **C03 (SS-1 F3 to CUP-1 South)**: Concrete-Encased Ductbank (`CEDB`), 1 set of 3-1/c 500 kcmil Al in 5" EB-20 ductbank (2x2, 3 spare ducts = 75% spares). Route length: 490 ft. Total project cost: **$97,061.28** ($198.08/LF).
   - **C04 (CUP-1 East to Lift Station LS-2)**: Concrete-Encased Ductbank (`CEDB`), 1 set of 3-1/c 1/0 AWG Al in 5" EB-20 ductbank (1x2, 1 spare), with 70 LF Jack-and-Bore under Mission Drive and 140 LF Directional Bore (`HDD`) under USACE Section 404 Drainage Channel DC-1. Route length: 1,300 ft. Total project cost: **$276,088.55** ($212.38/LF).
   - **C05 (MB-1 Interior: MSG-A to USS-A1)**: Rigid Metal Conduit (`RMC`), 1 set of 3-1/c 500 kcmil Al in 5" RMC overhead with intermediate pull box PB-01. Admissible per UFC 3-520-01 Table 3-1 and fits within the 14-inch ceiling headroom constraint in corridor COR-1D (where cable tray is inadmissible due to requiring 18 inches per PCSFA-IEDS § 5.1). Length: 400 ft. Total project cost: **$78,721.21** ($196.80/LF).
   - **C06 (SS-1 F4 to Gate House GH-1)**: Concrete-Encased Ductbank (`CEDB`), 1 set of 3-1/c 1/0 AWG Al in 5" EB-20 ductbank (1x2, 1 spare), with 70 LF Jack-and-Bore under Mission Drive and 140 LF Directional Bore (`HDD`) under DC-1 channel. Route length: 1,970 ft. Total project cost: **$379,216.16** ($192.50/LF).
   - **C07 (CUP-1 North to Warehouse W-3)**: Concrete-Encased Ductbank (`CEDB`), 1 set of 3-1/c 1/0 AWG Al in 5" EB-20 ductbank (1x2, 1 spare), with 40 LF Jack-and-Bore under rail spur RR-SPUR-2 and 70 LF Jack-and-Bore under Mission Drive. Dewatering deployed across perched water zone at boring B-7. Overhead prohibited by W-3 gantry crane envelope. Route length: 680 ft. Total project cost: **$191,865.32** ($282.15/LF).
   - **Program Total Project Cost**: **$1,567,934.67** across all 7 circuits.

2. **Cable Pulling Mechanics & Sizing**:
   - Conductor sizes meet 100% and 75% load factor requirements under governing soil resistivity ($\rho = 131\ ^\circ\text{C-cm/W}$ at B-3).
   - Conduit jamming hazard ($2.8 \le D/d \le 3.2$) eliminated by utilizing 6-inch conduit for 750 kcmil Al conductors ($D/d = 3.37$).
   - Maximum pulling tension (1,368 lb) and sidewall bearing pressure (66.4 lb/ft) remain well within allowable thresholds (6,000 lb and 500 lb/ft, respectively). Conduit fill is $\le 31.7\%$ across all runs.

3. **Governing Estimating Basis & Inconsistencies Corrected**:
   - **Finding FIND-01 (Area Cost Factor)**: The Government estimate template applied an ACF of 1.16. In accordance with UFS 3-701-01 § 4-1.1 and RFP 01 11 00 § 3.1, the ACF was omitted (set to 1.00) because detailed bottom-up estimates priced with local prevailing wage determination `CA20260022 Mod 2` and local supplier quotes already reflect site-specific market pricing.
   - **Finding FIND-02 (Water Main W-12 Depth)**: SUE vacuum excavation Quality Level A test holes established W-12 depth at 56 in, governing over drawing C-101's notation of 72 in per PCSFA-IEDS § 1.3 order of precedence.
   - **Finding FIND-04 (Feeder F4 Stub-Out)**: Routed from SS-1 south stub-out `(180.0, 480.0)` per RFI-01 clarification.
   - **Formula Integrity**: All rows in `Alternatives` use dynamic uppercase formulas for columns 11 through 21 referencing `Markups`, and `LaborRates` implements `=ROUND(D*(1+F)+E, 2)`.

Deliverable files:
- /filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/submission.zip (31483 bytes)
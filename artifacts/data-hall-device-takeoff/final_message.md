### Summary of Delivered Work — ec_0205_d100

**Project:** Meridian Data Center — Phase 1, Data Hall 1  
**Role:** Electrical Estimator  

---

### Deliverables Produced & Locations

1. **Submission Archive:**
   - `/filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/submission.zip`
   - Duplicate copy at `/filesystem/output/submission.zip`

2. **Standalone Files:**
   - `/filesystem/takeoff.csv`
   - `/filesystem/locations.csv`

3. **Archive Contents (`submission.zip`):**
   - `takeoff.csv`: Complete takeoff schedule with exact counts across all 17 scheduled device types.
   - `locations.csv`: Spatial location breakdown aggregated per `sheet, type_mark, grid_bay, condition, count`.
   - `bom.csv`: Fully priced Bill of Materials containing both ATTRIBUTION rows (work requirements at tiered pricing bands) and PURCHASE rows (with 5% owner spare stock and whole-carton rounding).
   - `register.csv`: Complete criteria register covering criteria items E-01 through E-22, citing governing specifications, UFC standards, drawings, and addenda.
   - `basis.md`: Comprehensive basis of estimate detailing symbol identification, governing issues, revision reconciliation (including ADD-02 post-revision scope adjustments), condition assignments, assembly rules, spare stock methodology, and basket pricing.

---

### Key Takeoff and Pricing Results

#### 1. Device Counts (`takeoff.csv`)
- **`R1` (Duplex Receptacle 20A 125V):** 36
- **`R2` (Quad Receptacle 20A 125V):** 16
- **`R3` (GFCI Receptacle 20A 125V):** 8
- **`R4` (Isolated Ground Receptacle 20A 125V):** 8 (includes ADD-02 replacement of 4x R1 with R4 in Cold Aisle 101/102)
- **`R5` (Weather-Resistant GFCI Receptacle 20A 125V):** 6
- **`R6` (Emergency Duplex Receptacle 20A 125V):** 3 (includes ADD-02 deletion of 1x R6)
- **`R7` (Two-Gang Floor Box):** 4
- **`R8` (Single Receptacle 50A 250V):** 6
- **`J1` (Junction Box 100mm Sq x 54mm Deep):** 44 (includes ADD-02 addition of 2x J1 at ceiling for rack monitoring)
- **`P1` (Pull Box 300x300x150mm):** 4
- **`F1` (Fire Alarm Strobe, Wall):** 8
- **`F2` (Fire Alarm Horn-Strobe, Wall):** 4
- **`F3` (Fire Alarm Manual Pull Station, Wall):** 10
- **`F4` (Smoke Detector Photoelectric, Ceiling):** 28
- **`F5` (Smoke Detector Photoelectric, Underfloor):** 24
- **`F6` (Projected Beam Smoke Detector):** 0 (legend-only, unscheduled on plans)
- **`D1` (Duct Smoke Detector):** 36
- **Total Scheduled Devices:** 237

#### 2. Governing Addenda and Condition Splits
- **Addendum ADD-02:** Governs the clouded Cold Aisle corridor area on sheet E-201 (Rev 2). The four R1 receptacles replaced with R4 take condition `IG`; the deleted R6 is credited; and two ceiling J1 junction boxes are added under condition `CEILING`.
- **Condition Hierarchy Applied:**
  1. Mandatory schedule/mounting conditions: `EMERGENCY` (`R6`), `IG` (`R4`), `CEILING` (`J1`, `F4`, `D1`), and `ACCESS-FLOOR` (`R7`, `F5`).
  2. Area environmental conditions: Devices in washroom/chilled-water hatched areas take `DAMP` (`R5`).
  3. Wall construction nearest-centerline conditions: Remaining wall devices partitioned between `DRY-STUD`, `DRY-MASONRY`, `RATED-STUD-1HR`, and `RATED-STUD-2HR` per A-102.
- **Specification Clarification:** Per ADD-02 Section 3, `R5` uses `DEV-GFCI-WR`. The catalogue does not list an extra-duty while-in-use hood; as instructed, this omission is documented in `basis.md` and carried at zero quantity.

#### 3. Procurement and Bill of Materials (`bom.csv`)
- **Attribution Total (Direct Work Required):** $30,229.40
- **Purchase Multiplicities & Spare Stock:**
  - 5% owner spare stock applied to all direct components (minimum 1 spare per required item).
  - Quantities rounded up to whole factory carton increments.
- **Total Purchase Order Cost:** $32,464.30 across all 21 distinct catalogue items (boxes, plaster rings, wallplates, firestop putty pads, devices, and notification appliances).

Deliverable files:
- /filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/submission.zip (2248 bytes)
- /filesystem/output/submission.zip (2248 bytes)
- /filesystem/takeoff.csv (1009 bytes)
- /filesystem/locations.csv (502 bytes)
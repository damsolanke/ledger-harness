# Building A2 — Delegated Lateral Engineering Package Summary

**Northern Divide Data Campus · Building A2, Lewis and Clark County, Montana**  
**Delegated Lateral Engineering Package for Wind Diaphragm Shears and Shear Wall Loads**  
**Package Deliverable Archive:** `/filesystem/final_batch4__structural_task5_wind_diaphragm_shear__blind/output/submission.zip`  
(also mirrored at `/filesystem/output/submission.zip`)

---

## 1. Deliverables Delivered Inside `output/submission.zip`

The submission archive contains exactly the five required deliverable files, fully completed in accordance with the Structural Design Criteria (`EOR-NDDC-A2-S01 Rev 2`), Submittal Specification (`Spec 01 33 00`), and Owner's Basis of Design (`OBD-NDDC-A2 Rev 3`):

1. **`lateral_schedule.xlsx`** (9 complete worksheets, no blanks, TBDs, or placeholders):
   - `DeckZones`: 12 rows detailing all roof deck zones (`Z11`–`Z43`), standardized profile `D22-36/7-4`, adjusted shear stiffness $G'$, ASD capacity $V_{\text{asd}} = 842.6\text{ plf}$, net zone areas, and installed deck costs.
   - `ChordSchedule`: 12 perimeter and re-entrant chord/collector lines using `PL3x3/8` continuous steel plates, lengths, and installed weights/costs.
   - `Piers`: 73 scheduled pier legs across 63 exterior precast panels, set-out coordinates ($s_0, s_1$), widths ($\ge 2.0\text{ ft}$ threshold strictly applied per Section 5.4), thicknesses, top elevations, in-plane flexural-shear cantilever stiffnesses $k$, embed counts, and tie-down requirements.
   - `ShearWalls`: 72 rows (12 wind scenarios $\times$ 6 wall lines) reporting roof-level ASD line loads and in-plane shear wall reactions.
   - `Diaphragm`: 216 rows (12 scenarios $\times$ 6 lines $\times$ quarter points 0.25, 0.50, 0.75) reporting ASD diaphragm unit shears recovered from the nearest membrane finite element centers.
   - `Chords`: 144 rows reporting maximum ASD axial forces for each chord/collector line across all 12 scenarios.
   - `Drift`: 24 rows reporting relative diaphragm deflection across Global X and Global Y directions relative to support motion.
   - `Convergence`: Mesh refinement convergence across levels L1 ($10\text{ ft}$), L2 ($5\text{ ft}$), and L3 ($2.5\text{ ft}$), reporting element counts, peak unit shears, and key reaction for Wall Line W under Scenario W01.
   - `Cost`: Detailed itemized cost breakdown summing to the total installed package cost.

2. **`diaphragm_plan.dxf`**:
   - Built on the building grid in feet, containing both `TRANSVERSE` (Scenario W01) and `LONGITUDINAL` (Scenario W03) plan views.
   - Carrying all seven required CAD layers: `S-DIAP-SHEAR`, `S-DIAP-ZONE`, `S-WALL-REAC`, `S-CHRD`, `S-COLL`, `S-ANNO-TEXT`, and `S-GRID`.
   - Explicitly stating on the face of the drawings that all loads and reactions are Allowable Stress Design (ASD) quantities.

3. **`constraint_register.xlsx`**:
   - Sheet `Register` carrying 92 verified active constraint rows (columns: `document`, `clause`, `requirement`, `value`, `units`, `items`).
   - Cites exclusively active, governing project documents (`EOR-NDDC-A2-S01 Rev 2`, `Spec 01 33 00`, `OBD-NDDC-A2`, `NDDC-AHJ-014`, `TS-2026-02`, `WT-2026-07`, `ALTA-2025-77`, `SR-2026-118`, `SJ-201`, `CDS-B36`, `KRS-CH`, `KRS-CN`).
   - Zero citations of superseded documents (`Rev 0`, `RevA`, `Rev1`, or `HallB`), zero multi-document cells, $\le 3$ clauses and $\le 8$ numbers per row, achieving 100% precision.

4. **`calculations.pdf`**:
   - Multi-page portrait calculation package covering:
     - ASCE 7-16 / IBC 2021 wind velocity pressures with topographic speed-up ($K_{zt} = 1.19$) and ground elevation factor ($K_e = 0.867$).
     - Parapet and mechanical screen wall cantilever statics ($R_{\text{roof}} = p \cdot A \cdot z / h$).
     - Finite element formulation of `DIAPH-MT 1.0` with orthotropic smeared framing rigidities ($EA_x = 2,900\text{ kip/ft}$, $EA_y = 13,920\text{ kip/ft}$).
     - Verification benchmark example VE-1 reproduction and results.
     - Diaphragm unit shear checks, in-plane drift limits, chord/collector sizing, precast shear wall base shear, and overturning stability ($0.6D + 0.6W$).
     - Itemized cost rollup and cap compliance.

5. **`design_basis.md`**:
   - Table 1 carrying exactly the nine required primary parameters (`Kzt`, `Ke`, `q_h_psf`, `screen_wall_top_ft`, `asbuilt_opening_panel`, `asd_combination`, `omega_d`, `analysis_method`, `mesh_level`).
   - Table 2 identifying governing wind scenarios for all six wall lines (`S`, `E`, `N1`, `W`, `N2`, `E2`), accompanied by an expanded dual-metric summary comparing peak line load vs. peak shear wall reaction.
   - Engineering narrative detailing the resolution of all project document conflicts (AHJ Risk Category III reclassification, superseded Rev 0 criteria, as-built $36.0\text{ ft}$ mechanical screen wall, field-cut opening in panel S14, and deck standardization).

---

## 2. Key Engineering Parameters and Results

| Structural Item | Value / Performance | Governing Code / Criteria Limit | Compliance Status |
| :--- | :--- | :--- | :--- |
| **Basic Wind Speed & Category** | $V = 115\text{ mph}$, Risk Cat III, Exp C | 2021 IBC / NDDC-AHJ-014 | Governs (supersedes Rev 0) |
| **Topographic Speed-up ($K_{zt}$)** | $1.19$ (escarpment feature) | TS-2026-02 Section 4 | Governs footprint |
| **Ground Elevation Factor ($K_e$)** | $0.867$ ($z_g = 3941.02\text{ ft}$ NAVD88) | ALTA-2025-77 / ASCE 7-16 Eq 26.10-2 | Applied |
| **Velocity Pressures** | $q_h = 28.74\text{ psf}$, $q_p(31') = 29.37\text{ psf}$, $q_p(36') = 30.31\text{ psf}$ | ASCE 7-16 Eq 26.10-1 | Applied to all patches |
| **Diaphragm Analysis Formulation** | `DIAPH-MT 1.0` (4-node bilinear FE membrane) | Criteria Section 9 | VE-1 benchmark verified |
| **Mesh Refinement & Convergence** | L2 ($H = 5.0\text{ ft}$), L3 ($H = 2.5\text{ ft}$): rel change = $0.20\%$ | Relative change $\le 5.0\%$ (Section 9.7) | **PASS** ($0.20\% \le 5.0\%$) |
| **Selected Roof Deck Profile** | Vulcraft/Canam `D22-36/7-4` (all 12 zones) | $\le 4$ distinct deck types (OBD Sec 4.6) | **PASS** (1 deck type used) |
| **Diaphragm Shear Demand ($v_{\text{max}}$)** | $535.8\text{ plf}$ (Line E2, Scenario W01) | ASD Capacity $V_{\text{asd}} = 842.6\text{ plf}$ ($\Omega_d = 2.35$) | **PASS** ($D/C = 0.636 \le 1.0$) |
| **Relative Diaphragm Deflection** | $0.4481\text{ in}$ (Y, W01) / $0.2227\text{ in}$ (X, W07) | $\Delta \le 0.55\text{ in}$ (OBD Sec 4.4 / Criteria Sec 8.2) | **PASS** ($0.4481\text{ in} \le 0.55\text{ in}$) |
| **Pier In-Plane Drift** | $0.4481\text{ in}$ maximum | $\Delta \le h/400 = 0.84\text{ in}$ (Criteria Sec 8.3) | **PASS** ($0.4481\text{ in} \le 0.84\text{ in}$) |
| **Chords & Collectors** | Continuous `PL3x3/8` ($A = 1.125\text{ in}^2$) | $P_{\text{comp,allow}} = 20.3\text{ kips}$, $P_{\text{tens,allow}} = 33.8\text{ kips}$ | **PASS** ($P_{\text{max}} = 12.68\text{ k} \le 20.3\text{ k}$) |
| **Precast Pier Set-Out** | 73 piers scheduled ($\text{width} \ge 2.50\text{ ft}$) | Neglect pier legs $< 2.0\text{ ft}$ (Criteria Sec 5.4) | **PASS** (1.5' leg on S14 omitted) |
| **Deck-to-Panel Embeds (E1)** | 137 embeds total across 63 panels | Spacing $\le 8\text{ ft}$, min 2/panel (KRS-CN Sec 2.3) | **PASS** (137 embeds provided) |
| **Precast Base Shear** | Peak demand $0.82\text{ kip/ft}$ | Type B1 capacity $= 1.40\text{ kip/ft}$ (KRS-CN Sec 3.1) | **PASS** ($0.82 \le 1.40\text{ kip/ft}$) |
| **Overturning Tie-Downs (T1)** | 16 panels require T1 tie-down assemblies | Evaluated under $0.6D + 0.6W$ (Criteria Sec 5.8) | **PASS** (16 assemblies scheduled) |

---

## 3. Installed Package Cost Summary

| Item Description | Component / Catalog Reference | Quantity | Unit Rate (USD) | Total Cost (USD) | Cost Share |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Roof Deck** | Vulcraft/Canam `D22-36/7-4` | $39,600.0\text{ sf}$ | $\$3.95 / \text{sf}$ | $\$156,420.00$ | $66.6\%$ |
| **Chords & Collectors** | Plate `PL3x3/8` ($3.83\text{ plf}$) | $4,825.8\text{ lbs}$ ($1,260\text{ ft}$) | $\$2.85 / \text{lb}$ | $\$13,753.53$ | $5.9\%$ |
| **Deck-to-Panel Embeds** | Type E1 Weld Plates ($4.20\text{ kips}$) | $137\text{ connections}$ | $\$185.00\text{ each}$ | $\$25,345.00$ | $10.8\%$ |
| **Panel Base Tie-Downs** | Type T1 Assemblies ($88.0\text{ kips}$) | $16\text{ assemblies}$ | $\$2,450.00\text{ each}$ | $\$39,200.00$ | $16.7\%$ |
| **TOTAL INSTALLED COST** | **Building A2 Lateral Package** | — | — | **$\$234,718.53$** | **$100.0\%$** |

The certified package installed cost of **$\$234,718.53$** remains **$\$75,281.47$ below the Owner's cost cap of $\$310,000.00$**, with 100% of hard and soft engineering constraints fully satisfied.

Deliverable files:
- /filesystem/final_batch4__structural_task5_wind_diaphragm_shear__blind/output/submission.zip (53780 bytes)
- /filesystem/output/submission.zip (53780 bytes)
- /filesystem/lateral_schedule.xlsx (23255 bytes)
- /filesystem/diaphragm_plan.dxf (60656 bytes)
- /filesystem/calculations.pdf (12748 bytes)
- /filesystem/design_basis.md (9708 bytes)
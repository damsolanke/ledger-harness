# Updated Memorandum Transmittal & Quality Review Summary

**Date:** October 10, 2025  
**To:** Marguerite Falk, PE — Technical Director & Reviewing Engineer (AZ PE #42798)  
**From:** Gordon Selby, PE — Owner & Principal Engineer (AZ PE #48213)  
**Project:** CFDME-2025-041 — Ocotillo WUI Wildfire, Phase 1  
**Client:** Ocotillo Additive Structures (Attn: Trevor Buckhalter, CEO; Bianca Rennert, VP Product Marketing)  
**Deliverable Updated:** `output/CFDME-2025-041_validation_memo.docx`

---

### Review Defect Resolution
- **Defect Disposition:** The unit conversion typo in Section 5.2 was corrected from `"120 s"` to `"72 s"` ($1.2\text{ min} \times 60\text{ s/min} = 72\text{ s}$), resolving the internal inconsistency with Section 5.6 and ensuring all unit conversions throughout the memorandum are exact and consistent.

---

### Key Technical Findings and Executive Rollup

1. **Assembly Settlement and Certification Coverage:**
   - **Coverage Finding:** The assembly modeled in the companion simulation (`OAS-WUI-01_revC.FCStd`) is dimensionally, materially, and structurally identical to the physical specimen tested by Red Butte Fire & Materials Testing (Report `RBFMT-25-0918`, 09/24/2025) and certified by Ironwood Fire Protection Engineering (Memo `IWFPE-CERT-25-0374`, Marla Kettering, PE, 09/29/2025).
   - **Physical Dimensions:** Two 50 mm (1.97 in) 3D-printed siliceous concrete wythes, a 205 mm (8.07 in) continuous uninsulated air cavity, an overall wall thickness of 305 mm (12.01 in), and continuous 9-gauge (3.8 mm nominal diameter) galvanized steel truss ties vertically spaced at 600 mm on center with 25 mm embedment into each wythe, matching fabrication drawing `OAS-WA-305mm-DW` (Rev A, 09/15/2025).
   - **Geometry revD Parapet Distinction:** CAD model `OAS-WUI-01_revD` incorporates an exterior roof coping and a 610 mm (24.0 in) parapet extension for ASCE 7-22 wind-load pressure evaluation. The core wall cross-section is unchanged. Because ASTM E119 tests a planar 3.05 m × 3.05 m (10 ft × 10 ft) vertical panel, the certification in `IWFPE-CERT-25-0374` covers the planar assembly modeled in revC.

2. **Governing Criteria, Crossing Times, and Section 7 Stub:**
   - **Physical Furnace Test (`RBFMT-25-0918`):** Initial ambient $T_0 = 21.1\text{ }^\circ\text{C}$. The single-point maximum rise criterion ($181\text{ }^\circ\text{C}$ rise / $202.1\text{ }^\circ\text{C}$ threshold) governed at $D = \mathbf{118\text{ min}}$ (thermocouple TC-6 over the steel tie reached $202.1\text{ }^\circ\text{C}$). The nine-point average rise criterion ($139\text{ }^\circ\text{C}$ rise / $160.1\text{ }^\circ\text{C}$ threshold) reached its limit at $163\text{ min}$.
   - **Companion Simulation (`E119_companion_sim_results.csv`):** Initial ambient $T_0 = 21.0\text{ }^\circ\text{C}$. Linear continuous crossing analysis establishes that the single-point threshold ($202.0\text{ }^\circ\text{C}$) is reached at **130.94 min** (130.9375 min), which rounds to $S = \mathbf{131\text{ min}}$ to the nearest integer minute. The nine-point average rise threshold ($160.0\text{ }^\circ\text{C}$) crosses at **176.10 min** ($176\text{ min}$ to nearest minute; discrete tripping sample is 177 min).
   - **Section 7 Stub Prediction:** The anticipated prediction of $S = 131\text{ min}$ in the draft Phase 1 report Section 7 stub **STANDS** as mathematically and procedurally verified.

3. **Experimental Benchmark Adoption and Rejection of Client Data:**
   - **Adopted Benchmark:** $D = \mathbf{118\text{ min}}$ (certified single-point time from `RBFMT-25-0918` §5.3 and `IWFPE-CERT-25-0374`).
   - **Disposition on Bianca's Figure ($129\text{ min}$):** Formally **REJECTED as INADMISSIBLE**.
   - **Procedural Justification:** Under CFDME Validation QA Procedure rev 2 (`CFDME-QA-VAL-002`) Section 6, numerical analysts are strictly barred from modifying or filtering test data based on client correspondence. Revising an experimental benchmark requires an official, reissued laboratory report from Red Butte (`-R1`) signed by the lab manager, a formal calibration certificate demonstrating physical sensor failure of TC-6, and a superseding certification from the Fire Protection PE of Record. None of these exist.

4. **ASME V&V 20 Error Rollup & Acceptance Evaluation:**
   - **Comparison Error:** $E = S - D = 131\text{ min} - 118\text{ min} = \mathbf{+13\text{ min}}$ ($+11.02\%$ of benchmark). Continuous crossing yields $E_{\text{exact}} = 130.94\text{ min} - 118.0\text{ min} = \mathbf{+12.94\text{ min}}$ ($+10.96\%$). The positive sign indicates an unconservative delay in simulated heat conduction.
   - **Primary Acceptance Criterion:** $|E| \le 0.10 \times D = \mathbf{11.8\text{ min}}$ (limit as it falls). Because $|E| = 13\text{ min} > 11.8\text{ min}$ (exceeding the threshold by $1.2\text{ min}$ / $72\text{ s}$; or $1.14\text{ min}$ / $68\text{ s}$ exact), the simulation **FAILS** the primary validation criterion.
   - **Validation Uncertainty ($u_{\text{val}}$):** Combining numerical discretization uncertainty ($u_{\text{num}} = \pm 4\text{ min}$, fine-grid GCI = 1.8%), input property sensitivity ($u_{\text{inp}} = \pm 6\text{ min}$), and experimental measurement tolerance ($u_{\text{exp}} = \pm 5\text{ min}$) yields $u_{\text{val}} = \sqrt{4^2 + 6^2 + 5^2} = \sqrt{77}\text{ min} = \pm 8.77\text{ min}$, reported as $\mathbf{\pm 9\text{ min}}$ to the nearest minute.
   - **Secondary Error Resolution:** Because $|E| = 13\text{ min} > u_{\text{val}} = 9\text{ min}$ ($12.94\text{ min} > 8.77\text{ min}$), the error is statistically resolved as an intrinsic model deficiency rather than measurement scatter.
   - **Largest Prediction Clearing Criterion:** $S_{\max} = D + 0.10 \times D = 118\text{ min} + 11.8\text{ min} = \mathbf{129.8\text{ min}}$ (limit as it falls), or **129 min** as the nearest integer minute.

5. **Diagnostic Comparisons and Model Physics:**
   - **Criterion Separation:** In the physical test, the single-point and average criteria are separated by $163\text{ min} - 118\text{ min} = \mathbf{45\text{ min}}$. In the simulation, they are separated by $176\text{ min} - 131\text{ min} = \mathbf{45\text{ min}}$ (exact crossing: $176.10\text{ min} - 130.94\text{ min} = 45.16\text{ min}$).
   - **Governing Point Offset Above Mean:** In the test at $t = 118\text{ min}$, TC-6 sat $\mathbf{85.0\text{ }^\circ\text{C}}$ ($85.0\text{ K}$) above the nine-point mean. In the simulation at governance, the maximum point sits $\mathbf{91.2\text{ }^\circ\text{C}}$ ($91.2\text{ K}$) above the mean (or $91.17\text{ }^\circ\text{C}$ at exact crossing)—a variance of only $6.2\text{ }^\circ\text{C}$.
   - **Physical Diagnosis:** The tie thermal bridging dynamics and conjugate heat transfer are modeled with high fidelity (exact 45 min separation, offset within $6.2\text{ }^\circ\text{C}$). However, both criteria are uniformly delayed by exactly $+13\text{ min}$ ($131\text{ vs } 118\text{ min}$; $176\text{ vs } 163\text{ min}$). This isolates the root cause to bulk thermophysical property modeling (concrete moisture dehydration enthalpy between $100\text{ }^\circ\text{C}$ and $180\text{ }^\circ\text{C}$, high-temperature thermal conductivity $k(T)$, or cavity surface emissivity), not geometry or meshing.
   - **Rework Location & Status:** Rework belongs strictly in the solid thermophysical property deck (`constant/solidProperties`) and cavity radiation deck, NOT in CAD geometry. **No rework has been started or queued on HPC as of 10/10/2025.**
   - **Phase 1 Implications:** Phase 1 wildfire CFD runs cannot claim a validated companion thermal baseline and are currently unconservative. Section 7 of Phase 1 Report rev B must document the unvalidated status ($E = +13\text{ min}$), and wildfire CFD results must be characterized as preliminary scoping analyses.

6. **Wildfire Claim Scope Boundaries and Future Reporting Form:**
   - **What this Establishes:** Predictive capability and CHT performance under standard, quiescent ASTM E119 compartment furnace conditions, demonstrating that double-wythe printed concrete cavity walls possess substantial thermal inertia ($> 1.9\text{ hr}$).
   - **What this DOES NOT Establish:** Does not establish survivability under real Sonoran Desert WUI wildfire conditions. E119 is a smooth, quiescent furnace curve ($< 20\text{ Pa}$, $v < 1.5\text{ m/s}$) without wind, flame shear, or embers. A desert buffelgrass wildfire involves extreme wind shear ($15\text{--}20\text{ m/s}$ gusts), instantaneous thermal shock ($0\text{ to } > 100\text{ kW/m}^2$ in $< 15\text{ s}$), direct flame washing ($5.4\text{ m}$ flame length, $> 1050\text{ }^\circ\text{C}$), dynamic stagnation pressures forcing hot gases into joints, and flying firebrands.
   - **Gap Closure:** Requires physical multi-hazard testing (ASTM E2707, NFPA 285, CAL FIRE Chapter 12-7A), specifically the scheduled Red Butte confirmatory multi-hazard test on **October 27, 2025 (10/27/2025)**.
   - **Future Reporting Form:** Must be reported strictly per ASME V&V 20: numerical prediction $S$, experimental benchmark $D$, comparison error $E = S - D$, standard uncertainties ($u_{\text{num}}, u_{\text{inp}}, u_{\text{exp}}$), validation uncertainty $u_{\text{val}}$, and formal evaluation against the pre-declared $10\%$ acceptance limit.

7. **Certified Fire Rating Impact and Professional Authority:**
   - **Rating Upgrade Impact:** Under IBC §703 and ASTM E119, ratings are awarded in discrete hourly tiers. At $D = 118\text{ min}$, the assembly failed 2 minutes shy of 2 hours, qualifying strictly for a **1-Hour Fire-Resistance Rating** (`IWFPE-CERT-25-0374`). If $129\text{ min}$ were ever officially substantiated by Red Butte ($129\text{ min} \ge 120\text{ min}$), it would upgrade the certified rating to a **2-Hour Fire-Resistance Rating**.
   - **Authority to Act:** Under Arizona law (A.R.S. Title 32, Chapter 1), only a licensed Fire Protection PE (Marla Kettering, PE of Ironwood Fire Protection Engineering, AZ PE #39112), acting upon an official reissued laboratory report from Red Butte (`-R1`), has legal standing to amend the rating. The CFD ME and Ocotillo marketing have no statutory authority to alter certified ratings.
   - **Mandatory PE Stamp Disclaimer:**
     > *"CFD thermal analysis only. Fire-resistance rating certified separately by others."*
   - **Marguerite Falk's Peer-Review Checklist Disposition (`CFDME-2025-041_peer_review_checklist.docx`):**
     - **Item 6:** **CLOSED [X]** by this validation memorandum.
     - **Items Remaining OPEN [ ]:** Items 2 (CAD geometry hash verification vs revD parapet), 3 (ASCE 7-22 windload integration), 4 (GCI mesh convergence rollup for desert LES), 5 (buffelgrass kinetics & MLR calibration), 7 (radiation BC & absorption basis), 9 (deliverable manifest & version control), and 10 (client transmittal & PE stamping).

---

### Paragraph for Transmittal to Bianca Rennert (Today, October 10, 2025)

> *"Under CFD ME quality assurance standards and ASME V&V 20 guidelines, our E119 companion simulation predicts an unexposed single-point fire endurance crossing time of 131 min against the certified 118 min laboratory benchmark (Red Butte Report RBFMT-25-0918, certified under Ironwood Memo IWFPE-CERT-25-0374). This yields an unconservative comparison error of +13 min (+11.0%), which exceeds our governing 10% validation acceptance threshold (11.8 min) and surpasses the combined validation uncertainty of ±9 min; consequently, the simulation cannot be designated as validated for your upcoming launch materials. Furthermore, under Arizona professional engineering regulations, CFD ME cannot adopt Ocotillo's proposed 129 min figure without an officially reissued, signed laboratory test report from Red Butte and a superseding certification from Ironwood Fire Protection Engineering. Phase 1 report deliverables will characterize the companion and wildfire CFD runs as preliminary scoping thermal analyses, and we look forward to achieving formal multi-hazard validation following the scheduled Red Butte physical test on October 27, 2025."*

---

### Deliverable File Location
- **Path:** `/app/files/output/CFDME-2025-041_validation_memo.docx`
- **File Format:** Microsoft Word Document (.docx), complete with formal firm title block, executive callout, cross-verification tables, continuous crossing mathematical derivations, ASME V&V 20 rollup tables, diagnostic comparisons, PE stamp disclaimer block, checklist disposition matrix, and professional engineering signature blocks.

Deliverable files:
- /app/files/output/CFDME-2025-041_validation_memo.docx (58078 bytes)
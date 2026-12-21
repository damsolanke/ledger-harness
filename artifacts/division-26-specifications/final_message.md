# Building 4410: Division 26 Project Specifications (Final Submittal)

**Project:** Building 4410, Company Operations Facility (COF), Fort Calder, GA  
**Contract / Task Order:** USACE Savannah District, Contract W912XX-27-C-0418, PN 90417  
**A/E Designer of Record:** Harlan Sato Engineers LLC  
**Submittal Package:** Final (100%) Division 26 Project Specifications and Electrical Design Basis  

---

## 1. Summary of Deliverables

The complete deliverable package has been produced, fully coordinated, and written to:
- Primary Deliverable: `/filesystem/final_batch4__electrical_task8_electrical_specs__blind/output/submission.zip`
- Mirror Archive: `/filesystem/output/submission.zip`
- Workbook Mirror: `/filesystem/design_basis.xlsx` and `/filesystem/final_batch4__electrical_task8_electrical_specs__blind/design_basis.xlsx`

### Archive Structure (`output/submission.zip`):
1. **`specs/`**: Six (6) fully edited and tailored `.docx` Division 26 project specification sections corresponding to the SOW Table 1 scope of work:
   - `26 05 73.docx` – **POWER SYSTEM STUDIES** (UFGS 26 05 73, Aug 2023)
   - `26 20 00.docx` – **INTERIOR DISTRIBUTION SYSTEM** (UFGS 26 20 00, May 2025, Chg 2: Feb 2026)
   - `26 24 13.docx` – **SWITCHBOARDS** (UFGS 26 24 13, Aug 2021)
   - `26 32 15.docx` – **ENGINE-GENERATOR SET STATIONARY 15-2500 KW, WITH AUXILIARIES** (UFGS 26 32 15, Feb 2026)
   - `26 36 23.docx` – **AUTOMATIC TRANSFER SWITCHES AND BY-PASS/ISOLATION SWITCH** (UFGS 26 36 23, Feb 2026)
   - `26 51 00.docx` – **INTERIOR LIGHTING** (UFGS 26 51 00, May 2020, Chg 2: Nov 2021)
2. **`design_basis.xlsx`**: Comprehensive electrical design basis workbook containing the seven (7) required sheets:
   - `Sections`: Listing the 6 delivered sections, official UFGS titles, and project contractual bases.
   - `Feeders`: Route lengths, conductor sets, sizes, raceway trade sizes, voltage drop %, and raceway fill % for all 17 service and distribution feeders from drawing E-601.
   - `ShortCircuit`: System nominal voltages, calculated available symmetrical fault current (kA), and specified equipment interrupting/withstand ratings (kA) across all 11 switchboard and panelboard buses, re-evaluated under Design Directive DD-03 (1000 kVA service transformer).
   - `Photometric`: Lumen method zonal cavity calculations for all 36 interior spaces in coordination model `BLDG4410-E_RevC.ifc`, detailing luminaire types, quantities, average maintained illuminance (fc), minimum illuminance (fc), uniformity ratios, and space LPD (W/ft²).
   - `StepLoad`: Transient performance analysis for the 150 kW engine-generator across 3 sequential loading steps, reporting starting kVA, maximum voltage dip %, and recovery time (s).
   - `Register`: Regulatory and engineering requirements register tracing 25 governing requirements across UFC, IES-26, OPR Rev B, DD-03, FAR, and CFR mandates to applicable specification sections.
   - `Findings`: Engineering review log capturing 10 defects, inconsistencies, and errors identified in furnished drawings, schedules, calculation memoranda, and BIM geometry, together with engineering resolutions.

---

## 2. Key Engineering Results & Technical Coordination

### A. Division 26 Project Specifications Formatting & Compliance
- **UFGS Standard Format**: Every section strictly conforms to UFS 1-300-02 format standard. Documents start with `SECTION nn nn nn`, title, and date line; contain `PART 1   GENERAL`, `PART 2   PRODUCTS` (or `Not used.` where applicable, such as in Section 26 05 73), and `PART 3   EXECUTION`; feature literal typed numbering for articles (`1.1 REFERENCES`, `1.2 ...`), subparts (`1.4.1 ...`), and lists (`a.`, `(1)`, `(a)`, `1.`); and conclude with `-- End of Section --`.
- **Zero Incomplete Choices & Zero Specifier Notes**: All specifier brackets (`[...]`), placeholders (`[_____]`), and notes to specifiers (`<NTE>`, `<NPR>`, `NOTE:`) have been completely resolved, tailored to project equipment selections, or removed.
- **FAR 11.002 Non-Restrictive Criteria**: Tailored to functional performance requirements and standard commercial ratings without proprietary brand-name lock-in or unnecessary over-specification.

### B. Feeder & Service Distribution Routing (`Feeders`)
- **100% Copper Conductors**: In accordance with OPR Rev B (Section 5.1) and IES-26 (Section 4.1), all conductors are specified as copper with THHN/THWN-2 insulation.
- **Voltage Drop**: All normal distribution feeders comply with the maximum 3.0% voltage drop limit (e.g., service run MSB at 1.48% VD; HM1 at 1.24% VD). All emergency and standby distribution feeders comply with the stricter 2.0% limit (IES-26 Section 4.7).
  - *Engineering Correction (Finding F-03)*: Feeder `GEN-ATSL` (#6 AWG Cu on furnished schedule yielded 2.28% VD, violating the 2.0% emergency limit). Upsized conductor to #4 AWG Cu, achieving 1.45% VD at 26.7% raceway fill.
- **Raceway Fill**: All conduit runs comply with the maximum 40.0% fill limit (NFPA 70 Chapter 9, Table 1; IES-26 Section 4.6).
  - *Engineering Correction (Finding F-02)*: Feeder `LE1` (4#1 AWG Cu + 1#6 EGC in 1.25" EMT on furnished schedule yielded 41.5% fill, violating the 40% code maximum). Upsized conduit to 2.0" EMT, reducing raceway fill to 22.9%.

### C. Available Fault Current & Short-Circuit Ratings (`ShortCircuit`)
- **Utility Service Transformer Upsizing (DD-03 / Finding F-01)**: The service transformer was upsized from 750 kVA to 1000 kVA (12.47 kV – 480Y/277V, 3-phase, $Z = 5.75\%$, $X/R = 6.5$) per Design Directive DD-03 and Utility Letter UP-4410 Rev 2. Symmetrical short-circuit calculations were re-derived using point-to-point impedance methods:
  - Utility infinite bus / 250 MVA primary impedance: $Z_{pri} = 0.00092 + j0.01101\ \Omega$.
  - Transformer impedance: $Z_{xfmr} = 0.00201 + j0.01309\ \Omega$.
  - **MSB Bus Available Fault**: 17.52 kA symmetrical (specified rating: 22.0 kA).
  - **Downstream 480V Buses**: HM1 (11.46 kA / 14 kA rating), H1A (15.57 kA / 22 kA rating), H2A (10.54 kA / 14 kA rating), ATS-E (15.54 kA / 22 kA rating), HE1 (14.56 kA / 22 kA rating), ATS-L (11.03 kA / 14 kA rating).
  - **Downstream 208V Buses**: LP1A (5.86 kA / 10 kA rating), LP2A (4.06 kA / 10 kA rating), LC1 (2.79 kA / 10 kA rating), LE1 (2.94 kA / 10 kA rating).
- All specified equipment interrupting and withstand ratings exceed calculated available fault currents in compliance with NFPA 70 Article 110.9.

### D. Photometrics & Whole-Building Lighting Power Density (`Photometric`)
- **IES-26 Table 11.6 Illuminance Targets**: Maintained horizontal illuminance targets are met across all 36 interior spaces (e.g., 30 fc in open and private offices, 40 fc in conference rooms, 50 fc in telecom/electrical rooms, 10-15 fc in corridors and restrooms).
- **Whole-Building LPD Compliance**: Total interior connected lighting power across the facility is 5,882.2 W over an interior area of 21,291.6 ft², resulting in a whole-building Lighting Power Density of **0.276 W/ft²**, complying with the maximum allowable 0.285 W/ft² threshold of IES-26 Section 11.7.
  - *Engineering Correction (Findings F-04 & F-05)*: Reconciled Room 102 luminaire quantity to 12 fixtures matching BIM model `BLDG4410-E_RevC.ifc` (PCB-01 Rev 1 mistakenly scheduled 9), and adjusted Room 140 luminaire layout to Type C downlights to avoid over-illumination and preserve building LPD margin.

### E. Standby Engine-Generator Step Loading Performance (`StepLoad`)
- **150 kW / 187.5 kVA Diesel Generator Set**: 480Y/277V, 1800 RPM, sub-base UL 142 double-wall fuel tank providing 96 hours continuous full-load runtime (OPR Rev B Section 5.3; IES-26 Section 10.2). Sound-attenuated enclosure rated $\le 72$ dBA at 23 ft (IES-26 Section 10.3).
- **Transient Step Loading Response**:
  - **Step 1 (ATS-L Life Safety Loads, 0 s)**: 40.0 kVA starting load $\rightarrow$ **2.50% voltage dip, 0.80 s recovery**.
  - **Step 2 (ATS-E Group 1 Loads, 5 s delay)**: AHU-1, CHWP-1, HE1 receptacles (159.8 kVA starting) $\rightarrow$ **9.07% voltage dip, 1.33 s recovery**.
  - **Step 3 (ATS-E Group 2 Loads, 10 s delay)**: AHU-2, CHWP-2, EF-1–4 (167.0 kVA starting) $\rightarrow$ **9.14% voltage dip, 1.33 s recovery**.
- All load steps satisfy IES-26 Section 10.7 criteria ($\le 15.0\%$ maximum transient voltage dip, $\le 3.0$ seconds recovery time).

---

## 3. Findings & Document Corrections Summary

The `Findings` sheet in `design_basis.xlsx` records 10 discrepancies and defects resolved during final specification editing:
1. **F-01 (DD-03 / UP-4410 Rev 2)**: Updated service transformer sizing from 750 kVA to 1000 kVA; re-derived fault currents and verified MSB rating at 22 kA.
2. **F-02 (Drawing E-601)**: Corrected Feeder `LE1` raceway from 1.25" EMT (41.5% fill) to 2.0" EMT (22.9% fill).
3. **F-03 (Drawing E-601)**: Corrected Feeder `GEN-ATSL` conductor from #6 AWG Cu (2.28% VD) to #4 AWG Cu (1.45% VD) to meet IES-26 2.0% emergency limit.
4. **F-04 (PCB-01 Rev 1 vs BIM)**: Reconciled Room 102 luminaire count to 12 fixtures matching BIM model coordinates.
5. **F-05 (PCB-01 Rev 1 vs IES-26)**: Re-engineered Room 140 lighting layout with Type C luminaires, achieving compliant 15.5 fc and maintaining building LPD at 0.276 W/ft² ($\le 0.285$).
6. **F-06 (SOW Draft vs OPR Rev B)**: Standardized generator fuel autonomy to 96 hours runtime at 100% rated load (OPR Rev B 5.3, IES-26 10.2).
7. **F-07 (OPR Rev A vs Rev B)**: Aligned facility ground resistance requirement to 10 ohms maximum (OPR Rev B 5.8, IES-26 6.1).
8. **F-08 (UFGS Guide Specs vs OPR Rev B)**: Enforced 100% copper conductor requirement across all 6 specification sections, eliminating aluminum options (OPR Rev B 5.1, IES-26 4.1).
9. **F-09 (OPR Rev A vs Rev B)**: Specified interior lighting CCT at 3500 K and CRI $\ge 80$ (OPR Rev B 5.9, IES-26 11.1).
10. **F-10 (BIM Model BLDG4410-E_RevC.ifc)**: Identified geometric overlaps among CND-MSB conduit solids in the service ductbank; specified minimum 3-inch concrete encasement clearance per UFC 3-550-01 and Section 33 71 02.

Deliverable files:
- /filesystem/final_batch4__electrical_task8_electrical_specs__blind/output/submission.zip (353410 bytes)
- /filesystem/output/submission.zip (353410 bytes)
- /filesystem/design_basis.xlsx (15992 bytes)
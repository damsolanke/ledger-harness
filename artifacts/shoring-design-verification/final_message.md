### Executive Summary of Verification Review

**To:** Rachel Marlbeck, University Program Director, Thornbury State University  
**From:** Adrian Vance, PE, Project Engineer (Structural / Geotechnical), Thelbridge Project Management Services  
**Date:** July 20, 2026 (07/20/2026)  
**Subject:** Verification Memorandum — Item 048: Block B Plant-Room Support of Excavation Design (Submittal 31-SH-B Rev.1 as Supplemented by Rev.2 / Letter KE-L-2026-0713)  
**Deliverable File Issued:** `/filesystem/Thelbridge_Verification_Memo_Item048_BlockB.docx`  

Acting as Owner’s Representative for Package A of the Birchwood Village Project, Thelbridge Project Management Services has completed an exhaustive technical verification audit of **Register Item 048** (Submittal 31-SH-B Rev.1 sealed June 11, 2026, as supplemented by Rev.2 transmitted under Kesterline Engineering letter KE-L-2026-0713 dated July 13, 2026). The delegated shoring design governs the 24.0-ft deep plant-room excavation at Block B (grids H–L / 3–5, cut from working grade El. 750.0 ft to subgrade El. 726.0 ft).

**Verification Determination:** **REVISE AND RESUBMIT / REJECTED AS SUBMITTED (NOT VERIFIED)**.  
The shoring design fails governing project standards, misrepresents hydrogeologic boundary conditions, threatens catastrophic excavation base blowout, and would inflict severe, irreversible structural damage on permanent works already constructed at Block B. The contractual excavation hold-point remains locked; the Contractor’s planned **August 10, 2026 excavation start cannot proceed** and must be rescheduled.

---

### 1. Basis of Review Applied

The verification audit evaluated Submittal 31-SH-B Rev.2 against twenty-one (21) baseline project records, governing design criteria, and logged subsurface conditions:
* **Governing Engineering Standards:** AISC 360-16 ASD, ASCE 7-16 (Chapter 2 & §2.4.1), ACI 318-19, IBC 2021, and Design Basis Memorandum Rev.2 §6.2 (*Counteracting Structural Dead Load Load Combination: $0.9D + 1.6H_w$, requiring a minimum Factor of Safety $\text{FS} \ge 1.50$ against hydraulic uplift and base heave*).
* **Site Stratigraphy & Material Properties (GIR KGI-2024-0417 Rev.2 & Logs B-01–B-09):**
  * **Unit 1 (Engineered Structural Fill):** El. 750.0 to 738.0 ft (12.0 ft thick; $\gamma = 118\text{ pcf}$, $\phi' = 32^\circ$, $c' = 0$). Placed October–November 2025.
  * **Unit 2 (Native CL Lean Clay Aquitard):** El. 738.0 to 720.0 ft (18.0 ft thick; saturated $\gamma_{\text{sat}} = 120\text{ pcf}$, undrained shear strength $s_u = 1,400\text{ psf}$, drained $\phi' = 26^\circ$, $c' = 100\text{ psf}$). Normally consolidated ($e_0 = 0.92$, $C_c = 0.28$, $C_r = 0.045$, $\sigma'_{v0} = 1,850\text{ psf}$, $\sigma'_p = 1,900\text{ psf}$, $\text{OCR} \approx 1.03$).
  * **Unit 3 (Basal SW-GW Sand & Gravel Confined Aquifer):** Below El. 720.0 ft (dense to very dense; saturated $\gamma_{\text{sat}} = 130\text{ pcf}$, $\phi' = 38^\circ$, $c' = 0$).
* **Logged Hydrogeologic Regimes (Field Observation Report KGI-FO-2026-0528):**
  * **Phreatic Water Table:** Established at **El. 742.0 ft** (8.0 ft below working grade).
  * **Confined Artesian Piezometric Head:** Confirmed by deep vibrating-wire piezometers B-04 and B-08 at **El. 738.0 ft** (acting directly at the base of the confining clay aquitard at El. 720.0 ft, representing **18.0 ft of artesian head** above the aquifer boundary and **12.0 ft of artesian head** above the final plant-room subgrade El. 726.0 ft).
* **Plant-Room Cut Geometry:** 68 ft $\times$ 44 ft plan area (2,992 sq ft, 224 ft perimeter); subgrade El. 726.0 ft ($H = 24.0\text{ ft}$ cut); residual clay plug thickness $t_{\text{plug}} = 726.0 - 720.0 = \mathbf{6.0\text{ ft}}$.

---

### 2. Engineering Findings & Mathematical Working

#### Finding 1: Unacceptable Base-Heave Safety Factor and Flawed Active Depressurization
1. **Natural (Unpumped) Hydrostatic Uplift at Base of Clay Plug (El. 720.0 ft):**
   $$\Delta h_w = 738.0\text{ ft} - 720.0\text{ ft} = 18.0\text{ ft of artesian water head}$$
   $$u_{\text{uplift}} = \gamma_w \times \Delta h_w = 62.4\text{ pcf} \times 18.0\text{ ft} = \mathbf{1,123.2\text{ psf}}\quad (1.12\text{ ksf})$$
2. **Resisting Gravity Dead Weight of Residual Clay Plug ($t_{\text{plug}} = 6.0\text{ ft}$):**
   $$W_{\text{nominal}} = \gamma_{\text{sat}} \times t_{\text{plug}} = 120.0\text{ pcf} \times 6.0\text{ ft} = \mathbf{720.0\text{ psf}}$$
   $$W_{\text{factored}} = 0.9 \times W_{\text{nominal}} = 0.9 \times 720.0\text{ psf} = \mathbf{648.0\text{ psf}}\quad (\text{per DBM Rev.2 §6.2})$$
3. **Calculated Base-Heave Factor of Safety:**
   $$\text{FS}_{\text{factored}} = \frac{W_{\text{factored}}}{u_{\text{uplift}}} = \frac{648.0\text{ psf}}{1,123.2\text{ psf}} = \mathbf{0.577 \approx 0.58} \ll \mathbf{1.50\text{ required}}$$
   $$\text{FS}_{\text{unfactored}} = \frac{W_{\text{nominal}}}{u_{\text{uplift}}} = \frac{720.0\text{ psf}}{1,123.2\text{ psf}} = \mathbf{0.641 \approx 0.64} \ll \mathbf{1.50\text{ required}}$$
   *Under natural site conditions, upward artesian pore pressure exceeds downward soil weight by $403.2\text{ psf}$, guaranteeing violent hydraulic blowout and pit inundation.*
4. **Critique of Kesterline's Proposed Relief Wells (RW-B1 to RW-B4 drawing head to El. 726.5 ft):**
   * **Submittal Violation:** Directly violates Register Item 006, which mandates cutoff enclosure toed at El. 722.0 ft with *no active dewatering in Block B*. Approved Dewatering Plan 31-DW-A Rev.1 is strictly for Block A shallow wellpoints.
   * **Severe Consolidation & Downdrag:** Drawing piezometric head down by $\Delta h = 11.5\text{ ft}$ relieves pore pressure by $\Delta u = 11.5 \times 62.4 = \mathbf{717.6\text{ psf}}$ across the entire 18-ft normally consolidated clay aquitard ($\sigma'_{v0} = 1,850\text{ psf}$, $\sigma'_p = 1,900\text{ psf}$, overconsolidation margin only 50 psf). An effective stress increase of 718 psf forces the clay into virgin consolidation along $C_c = 0.28$, inducing massive primary consolidation settlement and severe negative skin friction (downdrag) on all 48 permanent driven piles.
   * **Single Point of Failure:** Stability relies 100% on continuous mechanical pumping with zero standby power, zero backup pumps, and zero overflow relief; an electrical trip triggers catastrophic base blowout within minutes. Lacks any 3D hydrogeologic modeling or Ohio EPA discharge permitting.

#### Finding 2: Direct Breach of Confining Aquitard and Flawed Passive Resistance
* **Aquitard Breach:** Lowering the PZ-35 sheet pile toe to **El. 719.5 ft** ($D = 6.5\text{ ft}$) drives the piles 0.5 ft into the SW-GW confined aquifer, directly violating GIR Rev.2 §9.6 (*"The confined-aquifer condition and the aquitard behavior of the CL clay must be preserved... penetrations must be sealed"*). Driving 224 linear feet of sheet piles creates 224 ft of disturbed steel interlocks, forming a direct piping conduit that will short-circuit artesian water into the excavation.
* **Invalid Passive Resistance:** Kesterline applied a cohesive formula ($p_n = 4s_u - \sigma_{v0} = 2,494\text{ psf}$) uniformly over the full 6.5 ft embedment. This is fundamentally flawed: the lower 0.5 ft is cohesionless sand/gravel ($c' = 0$), and upward seepage gradients reduce effective confining stresses and passive resistance toward zero.

#### Finding 3: Physical Clash of Tieback Anchors with 48 Permanent Pipe Piles
* Rev.2 proposes 49-ft long tiebacks at El. 745.5 ft, inclined at $20^\circ$, at 6.0 ft spacing.
* **Geometry:** Horizontal reach $= 49.0 \times \cos(20^\circ) = \mathbf{46.04\text{ ft}}$; vertical drop $= 49.0 \times \sin(20^\circ) = 16.76\text{ ft}$ (tip at El. 728.7 ft).
* **Clash:** The tiebacks project directly through the field of **48 permanent driven steel pipe piles** (16" OD, 0.500" wall, ASTM A252 Gr.3, driven in November 2025; cutoffs El. 733.5–748.0 ft, tips El. 686.0–690.0 ft). Rotary anchor drilling would physically strike, puncture, or shear the production piles, fracture concrete cores, and destroy column foundations.

#### Finding 4: Global Stability & Bending Inconsistencies
* Rev.2 claims Section 8 (Global Stability) of Rev.1 *"remains in force without modification"*. However, Rev.1 assumed completely dry conditions ($P_w = 0$). Rev.2 introduced a 16-ft differential hydrostatic head below El. 742.0 ft, which adds $P_w = 7,987\text{ lb/ft}$ of lateral water thrust and $M_{D,w} = 113,152\text{ ft-lb/ft}$ of driving moment—a **68.7% increase in active thrust** and a **91.1% increase in overturning moment**. Claiming Rev.1 stability checks remain valid is an indefensible internal contradiction.
* Calculated moment demand ($M_{\text{max}} = 62.4\text{ kip-ft/ft}$) is derived from understated tieback reactions and an invalid passive toe; it must be completely re-analyzed under internal bracing.

---

### 3. Classification of Design Checks (Carried Forward vs. Rejected)

| Design Element / Check | Submittal Ref. | Rev.2 Proposal | Determination | Technical Justification & Required Action |
| :--- | :--- | :--- | :--- | :--- |
| **PZ-35 Structural Capacity** | Rev.2 R2.6 / Rev.1 §10 | PZ-35 Gr. 50 ($S_x = 48.5\text{ in}^3/\text{ft}$, $M_{\text{allow}} = 121.25\text{ k-ft/ft}$) | **CARRIED FORWARD AS IT STANDS** | Valid baseline section capacity under AISC 360-16 ASD. Available for re-analysis. |
| **Construction Surcharge** | Rev.2 Tab. 2 / Rev.1 §4.2 | Uniform $q = 250\text{ psf}$ applied from ground surface El. 750.0 ft | **CARRIED FORWARD AS IT STANDS** | Conforms to S-101 / G-101 Note 3 and DBM Rev.2 §5.2. Valid staging load. |
| **Upper Soil Shear Parameters** | Rev.2 Tab. 2 / Rev.1 §4.1 | Fill: $\gamma=118$, $\phi'=32^\circ$; Clay: $\gamma=120$, $s_u=1,400$, $\phi'=26^\circ$ | **CARRIED FORWARD AS IT STANDS** | Accurately reflects GIR Rev.2 Table 6-1 baseline properties above subgrade. |
| **Double MC 12x50 Wale Properties** | Rev.1 §11.3 (Rev.2 Tab. 1) | Double MC 12x50 structural steel channels ($S_x = 71.0\text{ in}^3$) | **CARRIED FORWARD AS IT STANDS** | Valid section properties; spans and stiffeners must be re-checked for strut loads. |
| **General Instrumentation Types** | Rev.2 R2.7 / Rev.1 §14 | Optical survey prisms, inclinometers, and piezometers | **CARRIED FORWARD AS IT STANDS** | Instrument types conform to standards; layout and trigger levels must be revised for internal bracing. |
| **Active Relief-Well Scheme** | Rev.2 R2.1 / Tab. 3 | 4 wells pumped to draw confined aquifer from El. 738.0 to 726.5 ft | **CANNOT CARRY FORWARD (REJECTED)** | Violates Item 006; induces massive clay consolidation and pile downdrag; unpermitted. |
| **Base-Heave Safety Factor** | Rev.2 R2.2 / Tab. 3 | Claims $\text{FS} = 1.60$ against pumped uplift; $\text{FS} = 1.25$ under partial drawdown | **CANNOT CARRY FORWARD (REJECTED)** | Fails DBM Rev.2 §6.2 ($\text{FS} = 0.58$ unpumped vs. 1.50 required); relies on mechanical pumping. |
| **Global Overturning & Sliding** | Rev.2 Tab. 1 / Rev.1 §8 | Asserts Rev.1 dry stability checks remain in force unmodified | **CANNOT CARRY FORWARD (REJECTED)** | Ignores 16 ft hydrostatic head added in Rev.2 (+91% moment demand). Must be recalculated. |
| **Sheet-Pile Toe at El. 719.5 ft** | Rev.2 R2.1 / Tab. 3 | PZ-35 toe driven into SW-GW aquifer ($D = 6.5\text{ ft}$) | **CANNOT CARRY FORWARD (REJECTED)** | Direct breach of aquitard (§9.6 violation); creates 224 ft of interlocked piping conduits. |
| **Passive Soil Formulation** | Rev.2 R2.4 / Tab. 3 | Applies $p_n = 4s_u - \sigma_{v0} = 2,494\text{ psf}$ over $D = 6.5\text{ ft}$ | **CANNOT CARRY FORWARD (REJECTED)** | Applies cohesive formula to SW-GW sand/gravel; ignores upward seepage degradation. |
| **Tieback Ground Anchor Layout** | Rev.2 R2.5 / Tab. 3 | 49 ft long tiebacks at $20^\circ$, 6 ft spacing, $T_{\text{des}} = 56.2\text{ k}$ | **CANNOT CARRY FORWARD (REJECTED)** | Direct physical clash with 48 permanent driven pipe piles; understated anchor load. |
| **Bending Moment Demand** | Rev.2 R2.6 / Tab. 3 | Calculates $M_{\text{max}} = 62.4\text{ k-ft/ft}$ | **CANNOT CARRY FORWARD (REJECTED)** | Decoupled from true boundary conditions. Must be recalculated under internal bracing. |
| **Deflection & Piezometer Trigger** | Rev.2 R2.7 / Tab. 3 | Predicts $\Delta = 1.3\text{ in}$; stop-work trigger at $>$ El. 727.0 ft | **CANNOT CARRY FORWARD (REJECTED)** | Relies on unapproved, damaging dewatering scheme and unverified tieback stiffness. |

---

### 4. Impacts of Releasing Excavation on Permanent Works Already Built at Block B

Between October 2025 and June 2026, substantial permanent work was constructed at Block B: (1) 12 ft of compacted structural fill; (2) 48 driven steel pipe piles (16" OD, 0.500" wall, 62 ft long, tips El. 686–690 in SW-GW); (3) reinforced concrete pile caps and grade beams; (4) a 3.0-ft thick basement mat (top El. 734.5, bottom El. 731.5); (5) perimeter basement retaining walls; and (6) Level-1 and Level-2 concrete framing. Releasing the excavation under Rev.2 would cause:
1. **Severe Pile Downdrag and Geotechnical Overload:** Drawing piezometric head down 11.5 ft relieves pore pressure by 718 psf across the 18-ft normally consolidated clay aquitard, triggering virgin consolidation settlement. In Calculation CB-GEO-004, the 48 production piles were designed for 180 kips service load (240 kips allowable, $\text{FS} = 2.0$ on $Q_{\text{ult}} = 480\text{ kips}$), crediting positive shaft resistance through the upper fill and clay ($Q_{s,\text{upper}} \approx 85\text{ kips}$). Clay consolidation reverses this into negative skin friction (dragload of 80 to 100 kips/pile) while stripping positive shaft capacity. Total axial demand surges to **260–280 kips/pile**, exceeding the 240-kip allowable capacity and causing severe foundation overstress and building settlement.
2. **Direct Structural Destruction of Production Piles by Tiebacks:** Drilling 49-ft tiebacks at a $20^\circ$ angle (46 ft horizontal reach) directly through the pile field will strike, puncture, or sever the 16-inch steel pipe piles, fracturing concrete cores and causing structural failure of column supports.
3. **Lateral Destressing, Soil Translation, and Pile Bending:** Unloading 24 ft of overburden stress adjacent to piles combined with shoring wall movement induces lateral soil translation, subjecting vertical pile shafts to unanalyzed shear and bending stresses.
4. **Piping and Undermining of Pile End-Bearing Stratum:** Breaching the aquitard at El. 719.5 ft or base heave blowout will cause violent sand boiling and piping of the SW-GW stratum, undermining the primary tip-bearing zone ($Q_p = 260\text{ kips/pile}$) of the 48 production piles.
5. **Basement Mat Differential Settlement and Waterproofing Rupture:** Differential settlement will tear below-grade sheet waterproofing membranes and rupture PVC waterstops at construction joints B-2, F-2, and K-5 (Sheet A-501 Rev.3 and RFI 104), resulting in chronic basement flooding.
6. **Acceleration of Settlement at Adjacent Block C Footings:** Depressurization of the SW-GW aquifer will propagate radially to Block C, accelerating settlement of shallow footings that have already accumulated 0.61 inches of consolidation settlement past their 1.0-inch structural limit.

---

### 5. Mandatory Pre-Excavation Submittals and Responsible Entities

Before the excavation hold-point can be released, the following deliverables must be produced and verified:
1. **Submittal 31-SH-B Rev.3 (Sealed Internal Bracing SOE Package):**  
   *Responsible Party:* **Kesterline Engineering, PC (Byron A. Halvard, PE) via Rowan Bay Constructors, Inc.**  
   *Scope:* Convert lateral support to an internal structural steel bracing system (struts, walers, corner braces, or rakers) or top-down framing, completely eliminating ground tiebacks; re-establish sheet-pile toe within clay aquitard (e.g., El. 722.0 ft per Item 006), maintaining $\ge 2.0\text{ ft}$ of impermeable clay plug; recalculate passive resistance with seepage gradients; recalculate flexure/struts under full water head (El. 742.0) and 250 psf surcharge; provide 3D BIM coordination drawings demonstrating $\ge 12\text{ in}$ clearance to all 48 permanent piles and pile caps.
2. **Block B Groundwater Control Plan (Dedicated Submittal 31-DW-B):**  
   *Responsible Party:* **Rowan Bay Constructors, Inc. / Dewatering Specialty Subcontractor.**  
   *Scope:* Comprehensive base-heave mitigation eliminating unapproved regional drawdown; calibrated 3D hydrogeologic numerical model; consolidation settlement/downdrag analysis for Block B piles and Block C footings; 100% standby power generation, dual redundant pump units, automatic transfer switch; Ohio EPA NPDES water discharge permit.
3. **Structural Coordination & Pile Capacity Concurrence:**  
   *Responsible Party:* **Calloway Braddock Structural Engineers, LLC (Gregory Nash, PE — SEOR).**  
   *Scope:* Formal structural review and written concurrence accepting internal bracing layout; certification of zero pile/mat clash; engineering re-evaluation of Block B pile capacities confirming piles maintain $\text{FS} \ge 2.0$ under residual downdrag (reconciling Calculation CB-GEO-004); review of basement mat under excavation unloading.
4. **Geotechnical Review & Base Heave Concurrence:**  
   *Responsible Party:* **Kelbrook Geotechnical, Inc. (Patrick Kelbrook, PE — Geotechnical Consultant).**  
   *Scope:* Independent geotechnical review and written concurrence validating base-heave safety factor ($\text{FS} \ge 1.50$ under DBM Rev.2 §6.2 load combination $0.9D$); concurrence on aquitard preservation; approval of real-time piezometer/inclinometer monitoring plan.
5. **Owner’s Representative Verification & Register Closure:**  
   *Responsible Party:* **Thelbridge Project Management Services (Adrian Vance, PE / Rahul Nimkar, PE).**  
   *Scope:* Technical audit of conforming resubmittals and engineer concurrences; formal written verification memo to Owner; administrative closure of Register Item 048.

---

### 6. Schedule Impact on the Planned August 10, 2026 Excavation Start

* **Excavation Hold-Point Remains Active:** The planned excavation start date of **August 10, 2026 CANNOT PROCEED** and is hereby suspended. In accordance with the Owner Directive of July 6, 2026 and Progress Meeting Minutes No. 026, the contractual hold-point on the Block B plant-room excavation remains in full effect. Mobilization, sheet-pile driving, or excavation at Block B on August 10, 2026 is strictly prohibited.
* **Rescheduling Directive:** Formulating Submittal 31-SH-B Rev.3 (internal bracing and 3D pile coordination), preparing the dedicated Block B dewatering plan and hydrogeologic model, obtaining formal written concurrences from Calloway Braddock (SEOR) and Kelbrook Geotechnical, and completing Thelbridge's verification audit will require approximately **4 to 6 weeks** following receipt of a complete resubmittal package. Consequently, the Block B plant-room excavation must be **RESCHEDULED to mid-to-late September 2026 at the earliest**. Rowan Bay Constructors is directed to update the Package A Master Construction Schedule and present an updated recovery plan at Progress Meeting No. 027 on July 23, 2026.

---

### 7. Verification Register Response Entry

In accordance with Package A quality management procedures, the exact entry recorded under Adrian Vance on July 20, 2026 in `Thelbridge_Verification_Register_PkgA.xlsx` (Row 50 / Item 048) is:

* **Item #:** `048`
* **Discipline:** `Geotechnical / Structural`
* **Category:** `Design / Delegated SOE`
* **Verification Thread:** `Item 048 — Block B Plant-Room Support of Excavation`
* **Reference Document:** `KGI-2024-0417 Rev.2; Boring Logs B-01 to B-09; Submittal 31-SH-B Rev.1 & Rev.2 (KE-L-2026-0713); Submittal 31-DW-A Rev.1; CB-DBM-001 Rev.2; Sheet S-101 Rev.4; Field Observation Report KGI-FO-2026-0528; CB-GEO-004 Rev.0; RBC-BB-PIR-2025.`
* **Comment / Question:** `Verify the Block B plant-room shoring design (Kesterline Rev.1 sealed 06/11/2026 as supplemented by Rev.2 letter KE-L-2026-0713) against logged site groundwater and subsurface conditions for Package A.`
* **Raised By / Date:** `R. Nimkar (Thelbridge) / 07/10/2026`
* **Response / Disposition:**  
  > **REVISE AND RESUBMIT / REJECTED AS SUBMITTED.** Submittal 31-SH-B Rev.1 as supplemented by Rev.2 (letter KE-L-2026-0713) is **NOT VERIFIED** against logged groundwater and subsurface conditions. The design relies on unapproved active depressurization of the confined aquifer (violating Register Item 006 and risking severe consolidation settlement and downdrag on the 48 permanent driven piles), breaches the clay aquitard at toe El. 719.5 (violating Geotech Report §9.6), exhibits a base heave FS of only 0.58 under natural artesian head (violating DBM Rev.2 §6.2 FS >= 1.50 requirement), proposes tieback anchors that physically clash with permanent pipe piles, and contains invalid passive resistance and moment calculations. A completely revised, sealed SOE design package (utilizing internal bracing and an unbreached aquitard toe), a dedicated Block B dewatering plan with hydrogeologic modeling, and formal concurrence from the SEOR (Calloway Braddock) and Geotechnical Consultant (Kelbrook) must be submitted and verified. The Block B plant-room excavation hold-point remains in full effect; the planned 08/10/2026 excavation start cannot proceed and must be rescheduled. Detailed Verification Memorandum issued to Owner on 07/20/2026.
* **Response By / Date:** `A. Vance (Thelbridge) / 07/20/2026`
* **Status:** **Open** *(Closed only upon verification of conforming resubmittals)*
* **Verification Date:** `—`

---

### 8. Deliverable Confirmation

The formal verification memorandum has been fully prepared on the project template form, populated across all five required sections, and saved directly to the designated path:
* **Path:** `/filesystem/Thelbridge_Verification_Memo_Item048_BlockB.docx`
* **Format:** Microsoft Word Document (.docx), 17 pages, 7,805 words, 10 styled tables/callout boxes, complete with professional engineering sign-off block for Adrian Vance, PE, dated July 20, 2026.

Deliverable files:
- /filesystem/Thelbridge_Verification_Memo_Item048_BlockB.docx (33352 bytes)
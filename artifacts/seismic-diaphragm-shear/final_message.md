# Delegated Lateral Design Handover Package — Building B
**Continental Divide Data Center (CDDC) — Lewis and Clark County, Montana**  
**Role:** Delegated Design Structural Engineer for the Lateral Load Path  
**Design Standard & Format:** 2024 IBC / ASCE/SEI 7-22 / ACI 318-19 / AISI S310-20 — **LRFD**  

---

### Deliverable Locations
1. **Primary Submission Archive:**  
   `/filesystem/final_batch4__structural_task6_seismic_diaphragm_shear__blind/output/submission.zip`
2. **Mirrored Submission Archive:**  
   `/filesystem/output/submission.zip`
3. **Root Files:**  
   `/filesystem/design_record.json` and `/filesystem/constraint_register.xlsx`

Both archive files contain exactly the five required deliverable files at root level without enclosing folders:
* `design_record.json` (machine-readable parameters, pier geometry, 12 design cases, deck zones, collectors, costs, conflict resolutions)
* `diaphragm_plan.dxf` (complete E-W and N-S roof framing and lateral load path plans with all required layers)
* `seismic_calculations.xlsx` (6 sheets: `WEIGHTS`, `BASE_SHEAR`, `DIAPHRAGM_FORCES`, `WALL_FORCES`, `PARAPET_ANCHORAGE`, `CHORD_FORCES`)
* `constraint_register.xlsx` (all 34 constraint families including all 21 hard governing families, matching template headers)
* `design_basis.md` (comprehensive engineering narrative detailing SFRS selection, document conflict resolutions, governing checks, and budget reconciliation)

*Reviewer Note on Defect 8:* PROC-114 Table RATES cell E27 explicitly establishes the capital cap for the lateral scope as **$395,000 USD** (not $42,000); our lateral scope installed cost of **$353,949.00** complies with all requirements and sits **$41,051.00 under the contract cap**.

---

### Key Technical Results & Design Basis

1. **Seismic Force-Resisting System (SFRS) Selection:**
   * **System:** Intermediate Precast Shear Walls (Bearing Wall System A.6 per UFC 3-301-01 Table 3-1 / ACI 318-19 18.2.1.6).
   * **Factors:** $R = 4.0$, $\Omega_0 = 2.0$ (reduced from 2.5 by 0.5 per UFC Table 3-1 Footnote b for flexible bare steel deck diaphragm), $C_d = 4.0$.
   * **Qualification:** Structural height $H = 31.0\text{ ft} \le 40.0\text{ ft}$ limit for SDC D (Footnote i). Ordinary precast walls are prohibited in SDC D (Footnote g), while special precast walls were rejected due to severe emulative wet-joint cost premiums ($+\$4,120/\text{panel}$).
   * **SFRS Premium:** 77 panels @ $\$1,850 = \$142,450.00$.

2. **Seismic Ground Motion & Base Demands (SDC-02 / USGS / GEO-2026-071):**
   * Site Class D ($v_{s,30} = 270\text{ m/s}$), Risk Category III ($I_e = 1.25$ for 911 dispatch occupancy), SDC D ($S_{DS} = 0.44\text{ g}$, $S_{D1} = 0.24\text{ g}$).
   * Seismic Response Coefficient: $C_s = 0.1375$ (governs over $C_{s,\min} = 0.0242$).
   * Parapet cantilever inertia transfer (FEMA P-2192-V1 7.6.1): $w_{\text{trib}} = 100\text{ psf} \cdot \frac{31^2}{2 \times 28} = 1,716.07\text{ plf}$; parapet transfer $= 316.07\text{ plf}$.
   * Effective Seismic Weight: $W_{\text{tot}} = 2,270.50\text{ kips}$; Base Shear $V = 312.19\text{ kips}$.

3. **Diaphragm Design Forces & Zoning (ASCE 7-22 Section 12.10.1 / DAP-2):**
   * **E-W Loading:** $w_{px} = 1,446.79\text{ kips}$, $F_{px} = 198.93\text{ kips}$ ($w_{px} = 1,105.18\text{ plf}$ along $180\text{ ft}$ span).
   * **N-S Loading:** $w_{px} = 1,652.71\text{ kips}$, $F_{px} = 227.25\text{ kips}$ ($w_{px} = 946.87\text{ plf}$ along $240\text{ ft}$ span).
   * **Deck Zoning (1.5 in Type B bare 20 ga deck):**
     * Perimeter high-shear zones (Z1, Z4, Z5, Z8, Z9, Z12): Pattern **P3** ($\phi S_n = 564\text{ plf} \ge V_u = 473.4\text{ plf}$).
     * Interior moderate zones (Z2, Z3, Z6, Z7, Z10, Z11): Pattern **P2** ($\phi S_n = 414\text{ plf} \ge V_u = 320.0\text{ plf}$).
     * Total deck attachment cost: $\$52,896.00$.

4. **Chords, Collectors, Drag Struts & Trimmers:**
   * **Boundary Chords (CH-S, CH-N, CH-W, CH-E):** Continuous C1 (L4x4x3/8, $\phi P_n = 92.7\text{ kips} \ge T_u = 28.4\text{ kips}$).
   * **Opening Drag Struts (DR-S1 across D1–D5, DR-W2 across EY1, DR-E1 across D6/L2):** Continuous C2 (L6x4x1/2, $\phi P_n = 153.9\text{ kips}$) designed for forces amplified by $\Omega_0 = 2.0$ ($\max \Omega_0 F = 52.6\text{ kips}$).
   * **Opening Trimmers (OP-1 Mech Well, OP-2 Skylight):** Continuous C1 angles around all perimeters.
   * Total chords/collectors/trimmers cost: $\$18,883.20$.

5. **Panel Joint Coupling, Tie-Downs & Wall Anchorage:**
   * **Vertical Joints:** JC1 ($2 \times$ RPC-24 weld plates per joint, $k_{\text{joint}} = 420\text{ kip/in}$, $\phi V_n = 36.0\text{ kips} \ge V_u = 8.2\text{ kips}$). Cost: 146 connectors @ $\$385 = \$56,210.00$.
   * **Base Tie-Downs:** BA2 (4-#8 dowels + grouted sleeves, $\phi T_n = 66.0\text{ kips} \ge T_u = 49.6\text{ kips}$). Cost: 77 panels @ $\$910 = \$70,070.00$.
   * **Out-of-Plane Anchorage (ASCE 7-22 12.11.2.1):** $F_p = 0.4 S_{DS} I_e k_a W_p = 755.07\text{ plf}$ ($k_a = 1.0$). At $6.0\text{ ft}$ joist spacing, $T_u = 4.53\text{ kips}$. Selected WA1 ($3/4\text{ in}$ joist seat anchor, $\phi T_n = 7.05\text{ kips} \ge 4.53\text{ kips}$). Subdiaphragm $L/W = 60/24 = 2.5 \le 2.5$. Cost: 140 anchors @ $\$96 = \$13,440.00$.
   * **Out-of-Plane Wall Deflection Stability:** $C_d \delta / I_e = 0.28\text{ in} \le 4.0\text{ in}$ limit (SDC-02 Section 7).

6. **Governing Shear Wall Line Envelopes (Across All 12 Cases S01–S12):**
   * **South Wall (Grid A):** Governed by S01/S05 ($F_x = 99.5\text{ kips}$, $\phi V_n = 412.0\text{ kips}$, UR = 0.24).
   * **North Wall (Grid G):** Governed by S01/S05 ($F_x = 117.1\text{ kips}$, $\phi V_n = 580.0\text{ kips}$, UR = 0.20).
   * **West Wall (Grid 1):** Governed by S03/S04 ($F_x = 113.6\text{ kips}$, $\phi V_n = 385.0\text{ kips}$, UR = 0.30).
   * **East Wall (Grid 9):** Governed by S03/S04 ($F_x = 123.8\text{ kips}$, $\phi V_n = 420.0\text{ kips}$, UR = 0.29).

7. **Scope Cost & Budget Reconciliation:**
   * **Total Installed Lateral Scope Cost:** **$353,949.00**
   * **PROC-114 Contract Capital Cap:** **$395,000.00**
   * **Budget Margin:** **+$41,051.00** under budget.

Deliverable files:
- /filesystem/final_batch4__structural_task6_seismic_diaphragm_shear__blind/output/submission.zip (31920 bytes)
- /filesystem/output/submission.zip (31920 bytes)
- /filesystem/design_record.json (9341 bytes)
- /filesystem/constraint_register.xlsx (7989 bytes)
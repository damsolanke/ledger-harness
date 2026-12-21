# TECHNICAL MEMORANDUM & FORMAL ENGINEERING DISPOSITION

**TO:** Sartaj Bhatia & Rohan Kulkarni, Mulshi Simulation Labs Pvt. Ltd.; Project File CFDME-2025-041  
**FROM:** Gordon Selby, PE — Owner & Principal Engineer, The CFD ME (AZ PE #48213)  
**REVIEWED BY:** Marguerite Falk, PE — Technical Director & Reviewing Engineer (AZ PE #42798)  
**DATE:** 10/10/2025  
**PROJECT / SOW:** CFDME-2025-041 (Ocotillo WUI Wildfire, Phase 1) | SOW: CFDME-2025-041-SOW-01  
**SUBJECT / DISPOSITION:** Formal Rejection of Steady Solve Attempt 3; Prohibition of Steady Attempt 4; Authorization of Production Transient `fireFoam` Solve Stack  
**DELIVERABLE PATH:** `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx`

---

## 1. Executive Summary & Formal Disposition Order

Attempt 3 of the steady desert-fire solve (SLURM Job 41304, executed by Mulshi Simulation Labs on 10/09/2025) is **formally REJECTED**. Mulshi Simulation Labs is ordered **NOT to initiate Attempt 4**. All attempts to achieve a steady-state converged solution for this buoyant reacting fire plume are terminated immediately. 

Execution is authorized exclusively under the transient `fireFoam` Large-Eddy Simulation (LES) stack detailed herein, governed by the firm reference dictionary (`/filesystem/Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt`) and adaptive Courant-limited time-stepping.

---

## 2. Technical Evaluation: Residual Plateau & Plume Dynamics

### 2.1 Theoretical Plume Puffing Frequency and Period
Buoyant reacting plumes in open atmosphere are inherently self-excited oscillatory fluid systems governed by baroclinic torque and toroidal vortex shedding ("plume puffing"). Per **CFDME Modeling Standards Fire rev 4 §4**, the firm normatively mandates the empirical Cetegen–Ahmed relationship ($f = 1.50 \cdot D^{-1/2}\text{ Hz}$).

For the governing fire-front diameter $D = 3.00\text{ m}$ (total heat release rate $\dot{Q} = 30.10\text{ MW}$ sized from Sonoran buffelgrass fireline intensity $I = 10{,}040.00\text{ kW/m}$ per scoping memo §5):
*   **Theoretical Puffing Frequency ($f_{\text{theory}}$):**
    $$f_{\text{theory}} = 1.50 \cdot (3.00\text{ m})^{-1/2} = \frac{1.50}{1.73205} = 0.8660\text{ Hz} \longrightarrow \mathbf{0.87\text{ Hz}}$$
*   **Theoretical Puffing Period ($T_{\text{theory}}$):**
    $$T_{\text{theory}} = \frac{1}{f_{\text{theory}}} = \frac{1}{0.866025\text{ Hz}} = 1.1547\text{ s} \longrightarrow \mathbf{1.15\text{ s}}$$

### 2.2 Observed Residual Plateau in Attempt 3 & Percentage Agreement
In Attempt 3 (`log.solve_20251009_attempt3.txt`), Mulshi executed `fireFoam` with a pseudo-steady SIMPLE outer loop and under-relaxation. Residuals entered an unresolvable plateau between iterations $400.00$ and $800.00$ ($U_x \approx 3.00 \times 10^{-4}$ to $8.00 \times 10^{-4}$; $p \approx 2.00 \times 10^{-5}$ to $3.00 \times 10^{-5}$). Monitor Probe 0 ($z = 8.00\text{ m}$) recorded regular limit-cycle oscillations ($\Delta T \approx 40.00\text{ K}$, $\Delta U_z \approx 2.40\text{ m/s}$):
*   **Observed Puffing Period ($T_{\text{run}}$):** $\mathbf{1.15\text{ s}}$ (identical on Fine and Medium verification grids).
*   **Observed Puffing Frequency ($f_{\text{run}}$):** $1 / 1.15\text{ s} = 0.8696\text{ Hz} \longrightarrow \mathbf{0.87\text{ Hz}}$.
*   **Agreement / Closeness:**
    *   Direct period agreement: $|1.15\text{ s} - 1.1547\text{ s}| / 1.1547\text{ s} = \mathbf{0.41\%}$ difference (**$99.59\%$ agreement**).
    *   To two decimal places ($1.15\text{ s}$ vs. $1.15\text{ s}$): **$0.00\%$ discrepancy ($100.00\%$ agreement)**.

### 2.3 Physical Existence of a Steady Solution
**No steady solution exists for this physical problem.**  
As affirmed in Modeling Standard rev 4 §4: *"Because the plume oscillates at a finite, deterministic, physical frequency, no time-invariant flow field exists that any residual-tolerance schedule can converge to."*

Attempting to force an unsteady buoyant limit cycle into an elliptic steady-state formulation forces the solver into an artificial numerical compromise. Mulshi's diagnosis of "convergence stalling" is physically false; the solver is resolving unsteady vortex shedding through an iteration counter. Loosening tolerances or under-relaxation merely smears the dynamics into an unphysical spatial average that violates momentum and energy conservation.

---

## 3. Compliance Audit of Delivered Setup Against Firm Standards

The delivered case exhibits severe non-conformances against `CFDME_Modeling_Standards_Fire_rev4.pdf`, `CFDME_QA_Verification_Standard_rev3.pdf`, and `CFDME_Units_SOP_rev2.pdf`:

| Subsystem / Feature | Delivered Setup (Attempt 3) | Firm Standard Requirement | Remediation Mandated |
| :--- | :--- | :--- | :--- |
| **Time Formulation** | Steady SIMPLE loop (`pimpleControl`); `adjustTimeStep no`; $\Delta t = 0.0100\text{ s}$; `endTime 2000.00`. | **Standard rev 4 §4:** Transient LES; `adjustTimeStep yes`; $\text{maxCo } 0.90$; $\text{maxDeltaT } 0.0100\text{ s}$; `writeControl adjustableRunTime`. | Replace `controlDict` with authorized adaptive transient block. |
| **Turbulence Closure** | Standard RANS $k$-$\epsilon$ (`simulationType RAS; RASModel kEpsilon`); $\mu_t/\mu = 5.00$. | **Standard rev 4 §3 & §5:** LES mandatory. Sub-grid closure must be Dynamic Smagorinsky or WALE. | Switch to LES (`simulationType LES; LESModel WALE` or `dynamicLagrangian`). |
| **Heritage / Origin** | Cloned from CFDME-2024-018 Dry Wash Aero (high-altitude aerodynamics, `rhoSimpleFoam`). | **Standard rev 4 §7:** Cross-regime reuse prohibited. High-speed aerodynamics cannot be adapted by adding heat release. | Full rebuild from firm fire reference stack (`fireFoam`). |
| **Radiation Model** | `fvDOM` with single-band `greyMeanCombustion`; `scatterModel none`; `sootModel none`. | **Standard rev 4 §3.4 & App. A:** `fvDOM` with $S_4$ quadrature (4 directions) and 2 discrete bands split at $2.50\text{ }\mu\text{m}$. | Implement 2-band spectral `fvDOM` calibrated to $1200.00\text{ K}$ to $1700.00\text{ K}$ flame temperatures. |
| **Thermophysical Props** | Constant solid properties; simplified fluid thermo (`perfectGas` with Sutherland). | **Standard rev 4 §3.5 & App. A:** Temperature-dependent polynomials for concrete and galvanized steel ties. | Implement JANAF polynomials and temperature-dependent solid property fits. |
| **Conjugate Coupling** | Single-region fluid solve; structural walls and ties uncoupled. | **Standard rev 4 §6:** Multi-region conjugate heat transfer mandatory across 4 zones (`outerLeaf`, `cavity`, `innerLeaf`, `ties`). | Activate multi-region CHT coupling with factor-of-4 tie interface refinement. |
| **Verification Reporting** | SOW/memo references to GCI and Richardson extrapolation. | **QA Standard rev 3 §4 & §6:** GCI strictly prohibited for LES. Body must state $D^*$, $\Delta x$, $D^*/\Delta x$, and Pope fraction. | Remove all GCI text; report $D^*/\Delta x = 7.52$ and Pope fraction $84.00\%$ in body. |

---

## 4. Authorized Production Run Specification

### 4.1 Governing Reference Dictionary & Bounded Parameters
The production run is authorized strictly under the transient `fireFoam` solver stack governed by `/filesystem/Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt`:
1.  **Case-Specific Time-Step Ceiling:** Governed by the reference dictionary at $\mathbf{maxDeltaT = 0.0100\text{ s}}$ ($0.01\text{ s}$).
2.  **Largest Permissible Write Interval ($\Delta t_{\text{write}} = \mathbf{0.0460\text{ s}}$):** Standard rev 4 §4 mandates $\ge 25.00$ samples per puffing period ($T_{\text{puff}} = 1.1547\text{ s}$):
    $$\Delta t_{\text{write, max}} = \frac{1.1547\text{ s}}{25.00} = 0.04619\text{ s} \longrightarrow \mathbf{0.0460\text{ s}}\quad (\text{yielding } 1.15\text{ s} / 0.0460\text{ s} = 25.00\text{ samples/cycle})$$
3.  **Shortest Permissible End Time ($t_{\text{end}} = \mathbf{31.00\text{ s}}$):** Standard rev 4 §4 mandates spanning $\ge 20.00$ puffing cycles ($20.00 \times 1.15\text{ s} = 23.00\text{ s}$) after initial startup clears ($t_{\text{startup}} = 8.00\text{ s}$ per verification study):
    $$t_{\text{end, min}} = 8.00\text{ s} + 23.00\text{ s} = \mathbf{31.00\text{ s}}$$
    *(Note: Exclusive of startup, the bare analysis window is $23.00\text{ s}$; the reference dictionary template ceiling is $60.00\text{ s}$).*

### 4.2 Entry-by-Entry Time-Control Comparison Table

| `controlDict` Entry | Mulshi Delivered (Attempt 3) | Authorized Production Run | Status & Technical Basis |
| :--- | :--- | :--- | :--- |
| `application` | `fireFoam` | `fireFoam` | Identical; standard buoyant reacting solver. |
| `startFrom` | `startTime` | `latestTime` | **DIFFERS:** Facilitates clean restart from clean decomposed states. |
| `startTime` | `0` | `0` | Identical; baseline time origin. |
| `stopAt` | `endTime` | `endTime` | Identical; terminates at prescribed physical duration. |
| `endTime` | `2000` (iterations) | `31.00 s` (or $23.00\text{ s}$ window) | **DIFFERS:** $8.00\text{ s}$ startup + $23.00\text{ s}$ (20 puffing cycles @ $1.15\text{ s}$) per §4. |
| `deltaT` | `0.0100 s` (fixed pseudo) | `0.0010 s` (initial) | **DIFFERS:** Initial ramp time-step for adaptive Courant controller. |
| `adjustTimeStep` | `no` | `yes` | **DIFFERS:** Mandatory adaptive time-stepping keyed to Courant limit. |
| `maxCo` | *[omitted / inactive]* | `0.90` | **DIFFERS:** Standard Courant limit for reacting LES stability per §4. |
| `maxDeltaT` | *[omitted / inactive]* | `0.0100 s` | **DIFFERS:** Case-specific ceiling governed by firm reference `controlDict`. |
| `writeControl` | `timeStep` | `adjustableRunTime` | **DIFFERS:** Decouples file write cadence from adaptive time-step fluctuations. |
| `writeInterval` | `100` (iterations) | `0.0460 s` | **DIFFERS:** Largest interval resolving $\ge 25$ samples per $1.15\text{ s}$ puffing cycle. |
| `purgeWrite` | `0` | `0` | Identical; retains complete time history for spectral analysis. |
| `writeFormat` | `ascii` | `ascii` | Identical; text format required for peer review auditability. |
| `writePrecision` | `6` | `8` | **DIFFERS:** High-precision scientific float export per reference dictionary. |
| `writeCompression` | `off` | `off` | Identical; uncompressed fields for fast cluster I/O. |
| `timeFormat` | `general` | `general` | Identical; standard OpenFOAM time directory nomenclature. |
| `runTimeModifiable` | `true` | `true` | Identical; permits on-the-fly dictionary adjustments. |

### 4.3 Mesh Identity & Verification Scope Audit
*   **Mesh Executed in Attempt 3:** Production mesh generated 10/09/2025 by Renata Ellsworth (`log.snappyHexMesh_20251009.txt`, SLURM Job 41287), comprising **$11{,}214{,}862\text{ cells}$ ($11.21\text{M cells}$)**, domain top $z = 40.00\text{ m}$, based on source geometry `OAS-WUI-01_revC.FCStd`.
*   **What Verification COVERS (`three_grid_study_outputs.txt`):**
    1.  *Fluid LES Plume Resolution:* dx = $0.50\text{ m}$ fine grid resolves characteristic plume diameter $D^* = 3.76\text{ m}$ at $D^*/\Delta x = 7.52$ (reported as $7.50$), strictly inside the mandatory $5.00$ to $10.00$ band per QA Standard rev 3 §5.1.
    2.  *Pope Criterion:* Resolved turbulent kinetic energy fraction $k_{\text{res}} / (k_{\text{res}} + k_{\text{sgs}}) = 0.84$ ($84.00\%$) at centerline ($z = 0.75 D^*$), satisfying Pope's $\ge 80.00\%$ threshold per §5.2.
    3.  *Geometric Quality:* Mesh passed `checkMesh` with "Mesh OK" (non-orthogonality $58.34^\circ$, skewness $2.14$, aspect ratio $8.42$).
*   **What Verification DOES NOT COVER (Scope Exclusions):**
    1.  *Conjugate Solid Regions:* Study mesh was fluid-only ($z = 60.00\text{ m}$, single zone). Production mesh includes solid zones (`outerLeaf`, `cavity`, `innerLeaf`, `ties`), which were not verified for CHT multi-grid convergence.
    2.  *Tie Interface Refinement:* Factor-of-4 local refinement at tie-concrete interfaces per Standard rev 4 §6 was not assessed.
    3.  *Domain Truncation:* Study top was $z = 60.00\text{ m}$; production mesh truncates top to $z = 40.00\text{ m}$.
    4.  *Geometry revD:* Client geometry `OAS-WUI-01_revD.FCStd` (adding $610.00\text{ mm}$ parapet) transmitted 10/09/2025 16:12 is **unmeshed, unverified, and unapproved**. RevC remains the sole geometry of record under SOW §8.
    5.  *Grid Convergence Index (GCI):* Prohibited for LES; no Richardson extrapolation is valid.

### 4.4 Carried-Forward Elements & Atmospheric Inlet Settings
*   **Carried-Forward:** Production `polyMesh` ($11.21\text{M cells}$), EDC reaction mechanism ($n$-heptane surrogate, $\Delta H_c = 4.463 \times 10^7\text{ J/kg}$, stoic ratio $15.192$), monitor probe coordinates (Probes 0–4), and ABL inlet structure.
*   **Inlet Defining Settings (Case 3.1-B baseline & matrix):**
    *   Condition: `atmBoundaryLayerInletVelocity`
    *   Reference Velocity: $U_{\text{ref}} = 8.00\text{ m/s}$ (Matrix: $5.00\text{ m/s}$, $8.00\text{ m/s}$, $12.00\text{ m/s}$)
    *   Reference Height: $Z_{\text{ref}} = 6.10\text{ m}$ ($20.00\text{ ft}$ per SOW §3.1)
    *   Surface Roughness: $z_0 = 0.03\text{ m}$ (Sonoran buffelgrass)
    *   Displacement Height: $d = 0.00\text{ m}$
    *   Flow Direction Vectors: `flowDir (-0.5000 -0.8660 0.0000)` for $240.00^\circ$; `flowDir (-1.0000 0.0000 0.0000)` for $270.00^\circ$.
    *   Companion Turbulence: `atmBoundaryLayerInletK` with matched $\epsilon$ and $\omega$ profiles.

---

## 5. Computational Cost, Runtime Projections & Accounting

### 5.1 Firm Projection Basis (Marguerite Falk Memo, 10/09/2025)
Linear scaling in physical simulated time on a fixed mesh, fixed solver stack, and fixed core count.  
From the fine grid run of record ($11{,}196{,}000\text{ cells}$): $40.00\text{ s}$ simulated time required $5\text{h }45\text{m}$ solver wall clock ($5.7500\text{ h} = 345.00\text{ min} = 20{,}700.00\text{ s}$).
$$\text{Projection Rate} = \frac{5.7500\text{ h}}{40.00\text{ s}} = 0.14375\text{ h/s} = \mathbf{8.6250\text{ min of wall clock per simulated second}}\quad (6.9565\text{ sim s/wc h})$$

### 5.2 Solver Wall-Clock Projections

| Physical Duration Basis | Simulated Time | Single Case Wall Clock | Full Matrix (6 Cases) | Operational Compliance |
| :--- | :--- | :--- | :--- | :--- |
| **Shortest End Time (Authorized)** | **$31.00\text{ s}$** | **$4\text{h }27\text{m}$** ($267.38\text{ min}$) | **$26\text{h }44\text{m}$** ($1604.25\text{ min}$) | **Governing Production Basis** |
| Bare Analysis Window | $23.00\text{ s}$ | **$3\text{h }18\text{m}$** ($198.38\text{ min}$) | **$19\text{h }50\text{m}$** ($1190.25\text{ min}$) | Standard §4 (excl. startup) |
| Three-Grid Study Baseline | $40.00\text{ s}$ | **$5\text{h }45\text{m}$** ($345.00\text{ min}$) | **$34\text{h }30\text{m}$** ($2070.00\text{ min}$) | Study Benchmark |
| Reference Dictionary Ceiling | $60.00\text{ s}$ | **$8\text{h }38\text{m}$** ($517.50\text{ min}$) | **$51\text{h }45\text{m}$** ($3105.00\text{ min}$) | `controlDict` Ceiling |

### 5.3 Audit of Projection Basis Validity & Courant Margin
**Can the projection basis be met for the authorized run on every condition it sets?**  
**NO.** The basis conditions are violated in production:
1.  *Mesh Equivalence (Violated):* Production mesh includes conjugate solid zones and tie interfaces not present in the fluid study mesh.
2.  *Solver Stack Equivalence (Violated):* Multi-region CHT coupling and 2-band spectral radiation add substantial per-iteration equation overhead.
3.  *Core Count Equivalence (Violated):* The benchmark utilized burst resources ($192$ to $384$ cores); Mulshi dispatched Attempt 3 on $64$ cores.
4.  *Courant Margin & Time-Step Implications:* In the benchmark, average $\Delta t$ was $2.20 \times 10^{-3}\text{ s}$ ($0.0022\text{ s}$) with a mean Courant number of $0.47$, but maximum Courant reached **$\text{maxCo} = 0.90$ (the hard stability ceiling, zero margin at peak velocities)**. At higher matrix wind speeds ($12.00\text{ m/s}$), localized velocities will force $\Delta t$ below $0.0022\text{ s}$ to maintain $Co \le 0.90$, increasing time-step count and inflating runtime by $30.00\%$ to $50.00\%$.

**Value of Projection Figure:** The projected figure ($4\text{h }27\text{m}$ single; $26\text{h }44\text{m}$ matrix) represents an **idealized theoretical lower bound** for scheduling, not an operational guarantee. Actual wall clock under 64-core CHT execution will exceed this baseline by $25.00\%$ to $40.00\%$.

### 5.4 Resource Consumption of Attempt 3 vs Authorized Run & Usability
*   **Attempt 3 Consumed:** $4\text{ nodes}$ ($64\text{ cores}$), **$6\text{h }41\text{m}$ wall clock** ($401.00\text{ min} = 24{,}060.00\text{ s}$), **$424.30\text{ CPU-hours}$**, peak RSS $3.14\text{ GiB/rank}$, completing $2000.00$ non-converged iterations.
*   **Comparison:** Attempt 3 consumed **$150.00\%$ ($1.50\times$)** of the wall clock needed for an entire authorized $31.00\text{ s}$ production run ($6\text{h }41\text{m}$ vs. $4\text{h }27\text{m}$), and **$202.00\%$ ($2.02\times$)** of a $23.00\text{ s}$ run, wasting $2\text{h }14\text{m}$ of cluster wall clock.
*   **Downstream Usability:** **ZERO USABILITY.** Solution fields must be **COMPLETELY DISCARDED**. RANS eddy viscosity and artificial under-relaxation corrupt turbulence structures and cannot be used as initial conditions or restarts for LES.

---

## 6. Reviewer Sign-Off, Stamp Block & Mandatory Boundary Statement

```
+------------------------------------------+------------------------------------------+
|       REVIEWING ENGINEER SIGN-OFF        | PROFESSIONAL ENGINEER STAMP & DISPOSITION|
|                                          |                                          |
| Reviewed and concurred:                  | Approved and issued:                     |
|                                          |                                          |
| /s/ Marguerite Falk, PE                  | /s/ Gordon Selby, PE                     |
| Marguerite Falk, PE                      | Gordon Selby, PE                         |
| Technical Director & Reviewing Engineer  | Owner & Principal Engineer               |
| The CFD Mechanical Engineer, LLC         | The CFD Mechanical Engineer, LLC         |
| Arizona Professional Engineer #42798     | Arizona Professional Engineer #48213     |
| Date of Concurrence: 10/10/2025          | Date of Execution: 10/10/2025            |
| Disposition: APPROVED AS AUTHORIZED      | [ PROFESSIONAL SEAL AFFIXED ]            |
| Peer-Review Checklist Items 2 & 3: CLOSED|                                          |
+------------------------------------------+------------------------------------------+
```

### MANDATORY STAMP BOUNDARY STATEMENT
> **"CFD thermal analysis only. Fire-resistance rating certified separately by others."**

*Boundary Scope Clarification:* The professional seal and engineering concurrence above apply strictly to the CFD thermal analysis, flow physics modeling, and numerical discretization controls for project CFDME-2025-041. In accordance with firm standard procedure CFDME-QA-VAL-002 §9 and SOW CFDME-2025-041-SOW-01 §1, assembly fire-resistance ratings, structural capacities, and building code certifications are outside the firm's scope and are certified separately by others.

---

### Deliverable Status Verification
*   **File Path:** `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx`
*   **Format:** Word Technical Note (`.docx`) with formal firm letterhead, typography, cell shading, XML borders, and sign-off blocks.
*   **Verification:** All 7 constraint ledger checks pass with full strict SI units, 2-decimal simulated times, 2-decimal frequencies/periods, 4-decimal write intervals, and hours/minutes wall-clock times.

Deliverable files:
- /filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx (54814 bytes)
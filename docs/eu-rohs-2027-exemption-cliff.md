# 2027 EU RoHS Annex III Exemption Expiry Cliff & IPC-1752 / IEC 62474 Rollup Guide

Engineering compliance guide to **EU Commission Delegated Directives `(EU) 2025/2364`, `(EU) 2025/1802`, and `(EU) 2025/2363`** (RoHS Pack 22 / Pack 27), the **December 11, 2026 broad `6(a)` expiry**, the **June 30, 2027 lead-exemption cliff** (`6(a)-I`, `6(b)-I`, `6(c)`, `7(a)`, `7(c)-I`), and automated **IPC-1752A/B & IEC 62474** BOM rollup rules.

> **100% Browser-Local (Zero-Upload NDA-Safe) BOM XML Rollup, 2027 Cliff Radar, EN IEC 63000 CoC PDF & Supplier Chaser:** [https://bomxml.cuhuuhoang.com/](https://bomxml.cuhuuhoang.com/) · [Web Guide](https://bomxml.cuhuuhoang.com/rohs-2027-exemption-cliff) · **Open-Source CLI:** `pip install matdecl-xml`

---

## 1. Critical 2026–2027 EU RoHS Annex III Exemption Cliff Schedule

Legacy broad lead exemptions across steel, aluminium, brass/copper alloys, high-melting solders, and glass/ceramic electronics components have been split into narrow application sub-entries with hard sunset dates:

| Exemption Code | Delegated Directive | Expiry Date | Cliff Status | Engineering Scope & Required Action |
| :--- | :---: | :---: | :---: | :--- |
| **`6(a)`** *(broad)* | `(EU) 2025/2364` | **`2026-12-11`** | **`EXPIRED`** | **ALREADY INVALID.** Supplier XMLs citing bare `6(a)` fail EN IEC 63000 Technical Files (`ROHS_EXEMPTION_EXPIRED`). Remap immediately to **`6(a)-I`** or **`6(a)-II`**. |
| **`6(a)-I`** | `(EU) 2025/2364` | **`2027-06-30`** | `EXPIRING_2027_06_30` | Lead as alloying element in machining steel (`<= 0.35% Pb`). Track Art. 5(5) renewal or qualify Pb-free steel fasteners. |
| **`6(a)-II`** | `(EU) 2025/2364` | **`2027-06-30`** | `EXPIRING_2027_06_30` | Lead in batch hot-dip galvanized steel (`<= 0.2% Pb`). Confirm alternate finish or renewal status before Jun 30, 2027. |
| **`6(b)`** *(broad)* | `(EU) 2025/2364` | **`2027-06-11`** | `EXPIRING_2027_06_30` | Legacy aluminium lead entry (`<= 0.4% Pb`). Remap to exact sub-entry `6(b)-I`, `6(b)-II`, or `6(b)-III`. |
| **`6(b)-I`** | `(EU) 2025/2364` | **`2026-12-11`** *(Cat. 1–7, 10)* / **`2027-06-30`** *(Cat. 9 ind., 11)* | `EXPIRING_2027_06_30` | Lead in aluminium from recycled lead-bearing scrap (`<= 0.4% Pb`). **Already expired Dec 11, 2026 for Cat. 1–7/10**; migrate casting alloys (`<= 0.3% Pb`) to **`6(b)-III`**. |
| **`6(b)-II`** / **`6(b)-III`** | `(EU) 2025/2364` | **`2027-06-11`** / **`2027-06-30`** | `EXPIRING_2027_06_30` | Machining aluminium (`<= 0.4% Pb`) and recycled aluminium casting alloys (`<= 0.3% Pb`). |
| **`6(c)`** | `(EU) 2025/2364` | **`2027-06-30`** | `EXPIRING_2027_06_30` | **Copper alloy `<= 4% Pb`** (C36000 brass pins, RF/coax connectors, terminals, standoffs). Confirm Art. 5(5) renewal or Pb-free brass PCN — **still triggers REACH Art. 33 / SCIP** whenever Pb `> 0.1 wt%`! |
| **`7(a)`** *(broad)* | `(EU) 2025/1802` | **`2027-06-30`** | `EXPIRING_2027_06_30` | Broad high-melting-temperature solders (`>= 85% Pb`, die-attach, power devices). Request supplier re-declaration under narrow sub-entries **`7(a)-I` through `7(a)-VII`**. |
| **`7(a)-I` .. `7(a)-VII`** | `(EU) 2025/1802` | **`2027-12-31`** | `EXPIRING_2027_12_31` | Application-specific high-melting solder sub-entries (die-attach, power modules, hermetic seals, sensors). Record exact sub-entry in EN IEC 63000 CoC. |
| **`7(c)-I`** *(broad)* | `(EU) 2025/2363` | **`2027-06-30`** | `EXPIRING_2027_06_30` | Broad lead in glass/ceramic electronic components (thick-film chip resistors, glass diodes). Remap to **`7(c)-V`** (glass) or **`7(c)-VI`** (functional ceramics). |
| **`7(c)-II`** | `(EU) 2025/2363` | **`2027-12-31`** | `EXPIRING_2027_12_31` | Lead in dielectric ceramic in capacitors rated `>= 125V AC` or `>= 250V DC`. |
| **`7(c)-V`** | `(EU) 2025/2363` | **`2027-12-31`** | `EXPIRING_2027_12_31` | **New sub-entry:** Lead in glass or glass-matrix compounds (HV diode glass beads, glass-to-metal seals, thick-film resistive glaze). |
| **`7(c)-VI`** | `(EU) 2025/2363` | **`2027-12-31`** | `EXPIRING_2027_12_31` | **New sub-entry:** Lead in functional ceramics (piezoelectric PZT ceramics and PTC thermistor ceramics). |

---

## 2. IPC-1752A/B & IEC 62474 Dual-Scope BOM Rollup Rules

Automated hardware compliance screening requires evaluating the same supplier XML under **two distinct statutory scopes**:

### 2.1 EU RoHS 3 — Homogeneous Material Scope (`1,000 ppm` / Strict `100 ppm` Cadmium)
- Evaluated per **homogeneous material** (each `<HomogeneousMaterial>` in IPC-1752A/B Class D or `<Material>` in IEC 62474 Composition), **NOT** averaged across total component weight.
- Restricted limit is **`1,000 ppm` (`0.1 wt%`)** for Lead (`7439-92-1`, PbO `1317-36-8`), Mercury, Hexavalent Chromium, PBB, PBDE, DEHP, BBP, DBP, and DIBP — and strictly **`100 ppm` (`0.01 wt%`) for Cadmium (`7440-43-9`)**.
- **Supplier Claim vs. Chemistry Audit:** `matdecl-xml` cross-checks header declarations (e.g., `"RoHS Compliant without exemption"`) against measured FMD chemistry and raises `CLAIM_MISMATCH` if actual CAS concentrations breach limits or rely on undeclared/expired exemptions.

### 2.2 ECHA REACH SVHC (253-Entry Feb 4, 2026 List) — Article 33 & SCIP Trap
- **RoHS exemptions NEVER exempt REACH Article 33 or ECHA SCIP reporting.** A brass connector legally exempt under RoHS `6(c)` containing `12,600 ppm` Lead (`7439-92-1`), or a thick-film resistor exempt under `7(c)-V` containing Lead Monoxide (`1317-36-8`), STILL triggers mandatory REACH Article 33 downstream disclosure and SCIP Safe Use Instructions whenever article concentration exceeds **`1,000 ppm` (`0.1 wt%`)**.
- **CJEU C-106/14 ("Once an Article, Always an Article"):** `matdecl-xml` aggregates CAS mass across the full component (`SVHC_ART33_ALERT`) AND separately flags homogeneous-material exceedances (`SVHC_HOMOG_REVIEW`) so engineers catch sub-articles inside complex assemblies.
- Covers recent ECHA Candidate List additions including **DBDPE (`84852-53-9`, Nov 2025)**, **Bisphenol AF / BPAF (`1478-61-1`, Feb 2026)**, and **n-Hexane (`110-54-3`, Feb 2026)**, plus **EU POPs (`25 ppb` PFOA `335-67-1` / PFHxS)** and fluoropolymers (**PTFE `9002-84-0`**, PVDF, FEP, PFA, ETFE, FKM).

---

## 3. CLI & GitHub Action Remediation Commands

```bash
# Install zero-dependency, XXE-safe Python CLI
pip install matdecl-xml

# 1. Inspect statutory cliff dates & replacement sub-entries for any exemption codes
matdecl check-exemption 6(a) 6(a)-I 6(b)-I 6(c) 7(a) 7(c)-I 7(c)-V 7(c)-VI

# 2. Screen supplier IPC-1752A/B & IEC 62474 XMLs and fail CI on expired 6(a) OR 2027 cliff exposure
matdecl scan ./supplier-fmds/ --fail-on cliff-2027 --format sarif -o matdecl.sarif

# 3. Export formula-safe CSV matrices for ECO / Supplier Chaser workflows
matdecl scan ./supplier-fmds/ --format csv-parts -o parts-matrix.csv
matdecl scan ./supplier-fmds/ --format csv-alerts -o cliff-alerts.csv
```

### GitHub Actions Hardware BOM Gate (SARIF 2.1.0 + `$GITHUB_STEP_SUMMARY`)

```yaml
- name: Screen BOM XMLs for 2027 RoHS Exemption Cliff & REACH SVHC
  id: matdecl
  uses: everlasting-data-labs/matdecl-xml@v0.2.1
  with:
    path: hardware/compliance-xml/
    fail-on: cliff-2027
    sarif-output: matdecl.sarif

- name: Upload SARIF 2.1.0 alerts to GitHub Code Scanning
  if: always() && steps.matdecl.outputs.sarif-file != ''
  uses: github/codeql-action/upload-sarif@v3
  with:
    sarif_file: ${{ steps.matdecl.outputs.sarif-file }}
```

---

## 4. Browser-Local 4-Sheet Excel Rollup, EN IEC 63000 CoC PDF & Supplier Chaser

Need to roll up dozens of supplier IPC-1752A/B & IEC 62474 XMLs into a styled **4-sheet Excel (`.xlsx`) workbook**, print **EN IEC 63000 Technical File Certificates of Compliance** with exact sub-entry expiry schedules, or generate grouped **Supplier Chaser RFQ emails** without uploading NDA-protected BOMs to a cloud platform?

Open **[BomXML Rollup](https://bomxml.cuhuuhoang.com/)** (`0` bytes uploaded, strict `CSP: connect-src 'self'`):
- **Free:** Up to 5 XMLs per batch + full 2027 RoHS Cliff Radar KPI card.
- **`$59` One-Time Pro Unlimited** (`BOMPRO`) & **`$149` Hardware Team 5-Seat** (`BOMTM`): Unlimited XML batches, EN IEC 63000 CoC Print-to-PDF, Supplier Chaser CSV/RFQ exporter, and custom OEM RSL CSV overlays.

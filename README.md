# matdecl-xml

**Zero-dependency, XXE-safe Python 3.10+ parser and hardware compliance screener for IPC-1752A, IPC-1752B (+ SCIP), and IEC 62474 Material Declaration XML files.**

Screen supplier Full Material Declarations (FMDs) and compliance XMLs directly in your terminal or hardware CI/CD pipeline against **EU RoHS 3 + 2027 Annex III Exemption Expiry Cliff Radar (`(EU) 2025/2364`, `(EU) 2025/1802`, `(EU) 2025/2363`)**, **ECHA REACH SVHC (aligned through the Feb 4, 2026 253-entry Candidate List)**, **EU PFAS / EU POPs**, and optional **Custom OEM RSL CSV watchlists** — 100% locally with **zero external packages** and **zero network calls**.

> **Need multi-sheet Excel (`.xlsx`) BOM Rollups, EN IEC 63000 CoC PDFs, or Supplier Chaser RFQ exports without installing Python?**  
> Try **[BomXML Rollup](https://bomxml.cuhuuhoang.com)** — a 100% browser-local (zero-upload NDA-safe) web tool built on the same screening engine (`Free` up to 5 XMLs, `$59` Pro Unlimited, `$149` Hardware Team 5-seat packs). See also the **[2027 EU RoHS Exemption Cliff Engineering Guide](docs/eu-rohs-2027-exemption-cliff.md)** and **[Web Cliff Radar Guide](https://bomxml.cuhuuhoang.com/rohs-2027-exemption-cliff)**.

---

## Key Features

- **Unified Standards Support:**
  - **IPC-1752A** — Class D (Full Material Disclosure / `<HomogeneousMaterialList>`) and Class C (`<QueryList>` + `<SubstanceCategoryList>`)
  - **IPC-1752B** — Class D/C including ECHA SCIP `<ArticleCategoryList>` and `<SafeUseList>` metadata
  - **IEC 62474** — `<CompositionDeclaration>` (`<Material>`/`<Substance>`) and `<ComplianceDeclaration>` (`<DSList>`/`<DS>`)
- **Hardened XXE-Safe XML Parsing (Pure Stdlib):**
  - Explicitly rejects `<!DOCTYPE>`, `<!ENTITY>`, `<!ELEMENT>`, `<!ATTLIST>`, and `<!NOTATION>` declarations before parsing, plus parser-level `expat` handler guards, 25 MiB size limit, nesting depth cap (`64`), and element count cap (`250,000`).
- **Dual-Scope Compliance Engine & 2027 RoHS Cliff Radar (`v0.2.0`):**
  - **EU RoHS 3 (`2011/65/EU` + `2015/863`) + `(EU) 2025/2364`, `(EU) 2025/1802`, `(EU) 2025/2363`:** Evaluates homogeneous-material concentration against `1,000 ppm` (`100 ppm` strict threshold for Cadmium!) and tracks **27 Annex III exemptions** with exact statutory expiry dates and cliff statuses:
    - Broad **`6(a)`** (`EXPIRED 2026-12-11`) → emits `CRITICAL` **`ROHS_EXEMPTION_EXPIRED`** (fails CI exit `1`; remap to `6(a)-I` / `6(a)-II`).
    - **`6(a)-I`, `6(a)-II`, `6(b)*`, `6(c)`, `7(a)`, `7(c)-I`** → **`EXPIRING_2027_06_30`** (June 30, 2027 cliff).
    - **`7(a)-I..VII`, `7(c)-II`, `7(c)-V`, `7(c)-VI`** → **`EXPIRING_2027_12_31`** (December 31, 2027 sub-entries).
  - **ECHA REACH SVHC (Feb 4, 2026, 253-entry Candidate List):** Aggregates mass per CAS across the full article for **Article 33 / SCIP** (`>1,000 ppm` / `0.1 wt%`) while separately flagging homogeneous-material exceedances for CJEU C-106/14 sub-article review. Covers recent additions including **n-Hexane**, **Bisphenol AF (Feb 2026)**, and **DBDPE (Nov 2025)**.
  - **EU PFAS & EU POPs:** Flags ultra-strict trace limits (`25 ppb` / `0.025 ppm` for PFOA, PFHxS, PFHxA, C9–C14 PFCAs) plus electronics fluoropolymers (PTFE, PVDF, FEP, PFA, ETFE, FKM) for US EPA TSCA 8(a)(7) & EU Universal PFAS tracking.
  - **Supplier Claim vs. Chemistry Audit:** Automatically catches declarations claiming `"RoHS Compliant"` whose actual FMD chemistry exceeds limits or relies on undeclared exemptions.
- **CAS Normalization & Check-Digit Verification:** Normalizes noisy supplier strings (`CAS 007439-92-1` → `7439-92-1`) and validates standard CAS Registry Number check digits.
- **CI/CD & GitHub Action Ready:** Structured `table`, `json`, `sarif` (SARIF 2.1.0 for GitHub Code Scanning), `markdown` (`$GITHUB_STEP_SUMMARY`), `csv-parts`, `csv-substances`, and `csv-alerts` (RFC 4180 formula-injection-neutralized) outputs with deterministic exit codes (`0` pass, `1` compliance fail, `2` parse/XXE error).

---

## Installation

### Option A: Python (`pip`)

Requires **Python 3.10+** (zero third-party runtime dependencies):

```bash
pip install matdecl-xml
```

Installs both the `matdecl` and `matdecl-xml` CLI commands. Source repository: [`everlasting-data-labs/matdecl-xml`](https://github.com/everlasting-data-labs/matdecl-xml).

Or run directly from source without installing anything:

```bash
PYTHONPATH=src python3 -m matdecl demo
```

### Option B: Zero-Install Hardened Docker / GHCR (Air-Gapped OEMs & EMS Factories)

For electronics OEMs, EMS factories, and regulated hardware CI environments that **ban `pip install` or outbound internet access**, run the minimal multi-arch (`linux/amd64`, `linux/arm64`) `python:3.12-alpine` image (`USER 65534:65534`, `pip` stripped, `--network=none --read-only --cap-drop=ALL`):

```bash
# Scan local supplier XMLs completely offline (mount read-only)
docker run --rm --network=none --read-only --cap-drop=ALL \
  -v "$PWD/supplier-fmds:/work:ro" \
  ghcr.io/everlasting-data-labs/matdecl-xml:latest \
  scan /work --fail-on cliff-2027

# Export SARIF 2.1.0 or JSON via stdout (no container write access required)
docker run --rm --network=none --read-only --cap-drop=ALL \
  -v "$PWD/supplier-fmds:/work:ro" \
  ghcr.io/everlasting-data-labs/matdecl-xml:latest \
  scan /work --format json --include-substances > bom-compliance-audit.json

# Run built-in 3-fixture demo or check 2027 RoHS Annex III cliff dates offline
docker run --rm --network=none --read-only --cap-drop=ALL \
  ghcr.io/everlasting-data-labs/matdecl-xml:latest \
  check-exemption 6(a) 6(c) 7(a) 7(c)-I 7(c)-V 7(c)-VI
```

#### Copy-Paste CI/CD 1-Liners (GitLab CI, Jenkins, Azure DevOps)

- **GitLab CI (`.gitlab-ci.yml`):**
  ```yaml
  bom_compliance_gate:
    image:
      name: ghcr.io/everlasting-data-labs/matdecl-xml:latest
      entrypoint: [""]
    script:
      - matdecl scan ./hardware/compliance-xml --fail-on cliff-2027 --format json -o bom-audit.json
    artifacts:
      when: always
      paths: [bom-audit.json]
  ```
- **Jenkins (`Jenkinsfile`):**
  ```groovy
  sh 'docker run --rm --network=none --read-only --cap-drop=ALL -v "$WORKSPACE/compliance-xml:/work:ro" ghcr.io/everlasting-data-labs/matdecl-xml:latest scan /work --fail-on cliff-2027'
  ```
- **Azure DevOps (`azure-pipelines.yml`):**
  ```yaml
  - script: |
      docker run --rm --network=none --read-only --cap-drop=ALL \
        -v "$(Build.SourcesDirectory)/compliance-xml:/work:ro" \
        ghcr.io/everlasting-data-labs/matdecl-xml:latest \
        scan /work --fail-on cliff-2027 --format json > "$(Build.ArtifactStagingDirectory)/bom-audit.json"
    displayName: "Screen IPC-1752A/B & IEC 62474 BOM XMLs (Offline)"
  ```

---

## Quickstart

### 1. Try the 3 Bundled Synthetic Fixtures (Zero Setup)

```bash
matdecl demo
```

Runs three clean-room fixtures covering:
1. `HVRC-2512-1M0F_IPC1752A_ClassD.xml` — IPC-1752A Class D thick-film resistor with PbO (`1317-36-8`) under Annex III **`7(c)-I`** (`EXEMPT_AUDIT`) and B2O3 homogeneous review.
2. `PWR-HD40-12P_IPC1752B_SVHC.xml` — IPC-1752B + SCIP connector flagging Lead `6(c)` (`12,600 ppm` article) and Nov 2025 SVHC **DBDPE** (`84852-53-9`, `45,000 ppm` article → **`SVHC_ART33_ALERT`**) plus **PTFE** (`9002-84-0`, `PFAS_FLUOROPOLYMER`).
3. `CGA3E2X7R1H104K_IEC62474.xml` — Clean automotive MLCC capacitor (**`COMPLIANT`**).

### 2. Scan Supplier Declarations (Files or Directory)

```bash
# Scan a directory recursively with terminal summary table
matdecl scan ./supplier-fmds/

# Output machine-readable JSON audit report (with SHA-256 evidence hashes)
matdecl scan ./supplier-fmds/ --format json --include-substances -o compliance-audit.json

# Export formula-safe CSV matrices
matdecl scan ./supplier-fmds/ --format csv-parts -o parts.csv
matdecl scan ./supplier-fmds/ --format csv-substances -o substances.csv
matdecl scan ./supplier-fmds/ --format csv-alerts -o alerts.csv

# Overlay a Custom OEM RSL / SVHC CSV watchlist (cas,name,list,threshold_ppm,notes)
matdecl scan ./supplier-fmds/ --rsl ./oem-rsl.csv
```

### 3. Validate CAS Numbers & Check 2027 RoHS Annex III Exemption Cliffs

```bash
matdecl check-cas "CAS 007439-92-1" 84852-53-9 7440-43-9 9002-84-0
matdecl check-exemption 6(a) 6(c) 7(c)-I 7(c)-V 7(a)-I
```

### 4. GitHub Action — Hardware BOM Compliance Gate + SARIF Code Scanning

Add `everlasting-data-labs/matdecl-xml` directly to any hardware repository to screen supplier IPC-1752A/B & IEC 62474 XML declarations on every push or pull request — with **zero PyPI/network installs** (runs pure stdlib directly from the Action repo), automatic **`$GITHUB_STEP_SUMMARY`** Markdown reports, and **SARIF 2.1.0** annotations in the GitHub Security tab:

```yaml
name: BOM Material Compliance Gate
on: [push, pull_request]

permissions:
  contents: read
  security-events: write

jobs:
  bom-compliance:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Screen IPC-1752A/B & IEC 62474 XMLs (RoHS 2027 Cliff + REACH SVHC)
        id: matdecl
        uses: everlasting-data-labs/matdecl-xml@v0.2.1
        with:
          path: hardware/compliance-xml/
          fail-on: cliff-2027          # action-required | rohs | svhc | cliff-2027 | any | none
          sarif-output: matdecl.sarif
          json-output: matdecl-audit.json

      - name: Upload SARIF 2.1.0 findings to GitHub Code Scanning
        if: always() && steps.matdecl.outputs.sarif-file != ''
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: ${{ steps.matdecl.outputs.sarif-file }}
          category: matdecl-xml
```

#### Action Inputs

| Input | Default | Description |
| :--- | :--- | :--- |
| `files` | `""` | XML file path(s), glob pattern(s), or directory (space- or newline-separated). Overrides `path` when set. |
| `path` | `.` | Directory or XML file path to scan when `files` is not provided. |
| `fail-on` | `action-required` | Gate policy: `action-required`, `rohs` / `rohs-only`, `svhc`, `cliff-2027`, `any` / `strict`, or `none`. |
| `rsl` | `""` | Optional Custom OEM RSL / SVHC CSV watchlist path (`cas,name,list,threshold_ppm,notes`). |
| `recursive` | `true` | Recursively discover `*.xml` files inside directories (`true` / `false`). |
| `sarif-output` | `""` | Output path for a SARIF 2.1.0 report (`github/codeql-action/upload-sarif@v3` compatible). |
| `json-output` | `""` | Output path for a full JSON audit report with SHA-256 declaration digests. |
| `summary` | `true` | Append an executive compliance Markdown table to `$GITHUB_STEP_SUMMARY`. |
| `python-version` | `3.12` | Python 3.10+ version configured via `actions/setup-python`. |

#### Action Outputs

| Output | Description |
| :--- | :--- |
| `verdict` | Overall BOM verdict (`COMPLIANT`, `WATCHLIST_REVIEW`, `EXEMPT_AUDIT`, `ACTION_REQUIRED`, or `ERROR`). |
| `expired-exemptions` | Count of parts citing expired EU RoHS Annex III exemptions (e.g., broad `6(a)` expired `2026-12-11`). |
| `cliff-2027-count` | Count of parts relying on EU RoHS Annex III exemptions expiring in 2027 (`2027-06-30` or `2027-12-31`). |
| `svhc-count` | Count of parts with ECHA REACH SVHC Article 33 (`>0.1 wt%` / `1,000 ppm`) alerts. |
| `sarif-file` | Path to generated SARIF 2.1.0 file (empty if `sarif-output` was unset). |
| `json-file` | Path to generated JSON audit file (empty if `json-output` was unset). |
| `rohs-fail-count` | Count of parts failing EU RoHS 3 (unexempted exceedance or expired exemption). |
| `total-parts` | Total number of parts screened across all matched XML declarations. |

#### CLI `--fail-on` Policies

`matdecl scan` exits with `0` on pass, `1` on compliance failure, and `2` on malformed/XXE XML:
- `action-required` *(default)* — fails (`1`) on RoHS 3 FAIL / expired **`6(a)`** (`ROHS_EXEMPTION_EXPIRED`), REACH SVHC Art. 33 (`>1,000 ppm`), EU PFAS/POPs restricted exceedance, Custom RSL hit, or Supplier Claim Mismatch.
- `rohs` / `rohs-only` — fails (`1`) on unexempted RoHS 3 exceedances or expired exemptions (`6(a)`).
- `svhc` — fails (`1`) on ECHA REACH SVHC Article 33 (`>1,000 ppm` article) alerts.
- `cliff-2027` — fails (`1`) on any `action-required` finding OR any part exposed to the 2027 RoHS expiry cliff (`EXPIRING_2027_06_30` / `EXPIRING_2027_12_31`).
- `any` / `strict` — fails (`1`) on any non-`COMPLIANT` verdict (including RoHS Annex III exemptions, SVHC homogeneous reviews, and PFAS fluoropolymer watchlist hits).
- `none` — always exits `0` on valid XML (useful for reporting pipelines).

Need a visual **4-sheet Excel (`.xlsx`) BOM Rollup, EN IEC 63000 CoC PDF, or Supplier Chaser RFQ export**? Open **[bomxml.cuhuuhoang.com](https://bomxml.cuhuuhoang.com/)** (100% browser-local, zero file upload).

---

## Python Library API

```python
from matdecl import (
    parse_material_declaration_file,
    screen_bom_declarations,
    export_audit_json,
)

decl = parse_material_declaration_file("supplier_part.xml")
rollup = screen_bom_declarations([decl])

print(rollup.parts[0].part_number, rollup.parts[0].overall_verdict)
for alert in rollup.alerts:
    print(alert.severity, alert.rule_engine, alert.cas_number, alert.measured_ppm)
```

---

## Excel (`.xlsx`) Batch BOM Rollup & Team Packs

For hardware, EMS, medical-device, and automotive teams who want a visual, NDA-safe workspace without scripting — including a formatted **4-sheet Excel (`.xlsx`) BOM Rollup workbook** (`1_Executive_BOM_Summary`, `2_Part_Compliance_Matrix`, `3_All_Substances_CAS`, `4_Flagged_SVHC_RoHS_Alerts`), interactive filters, and custom RSL uploads — use **[BomXML Rollup](https://bomxml.cuhuuhoang.com)**:

- **100% browser-local:** strict `CSP: connect-src 'self'` with zero server file uploads.
- **Free tier:** up to 5 XML declarations per batch.
- **Pro Unlimited (`$59` one-time)** & **Hardware Team 5-Seat (`$149` one-time)** offline license packs.

---

## Regulatory Disclaimer

`matdecl-xml` is a technical engineering screening utility aligned with public EU RoHS 3 (`2011/65/EU`, `2015/863`), ECHA REACH Candidate List (`253` entries through Feb 4, 2026), and EU POPs / PFAS references. It does not constitute legal advice; verify Annex III exemption expiration dates and sub-article boundaries against official ECHA / Official Journal publications for conformity assessment.

## License

MIT License — Copyright (c) 2026 Everlasting Data Labs.

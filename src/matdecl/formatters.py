"""Output formatters for matdecl: ASCII/UTF-8 terminal tables, formula-safe CSV, and JSON."""

from __future__ import annotations

from dataclasses import asdict
import json
import re
from typing import Any

from .screener import BomRollupResult

_CSV_FORMULA_PREFIX_RE = re.compile(r"^[=+\-@\t\r]")


def _csv_cell(val: Any) -> str:
    if val is None:
        return ""
    s = str(val)
    if _CSV_FORMULA_PREFIX_RE.match(s):
        s = "'" + s
    if any(ch in s for ch in ('"', ",", "\r", "\n")):
        return '"' + s.replace('"', '""') + '"'
    return s


def _to_csv(headers: list[str], rows: list[list[Any]]) -> str:
    lines = [",".join(_csv_cell(h) for h in headers)]
    for row in rows:
        lines.append(",".join(_csv_cell(cell) for cell in row))
    return "\r\n".join(lines) + "\r\n"


def export_part_matrix_csv(rollup: BomRollupResult) -> str:
    """Export part-level compliance rollup matrix as formula-safe RFC 4180 CSV."""
    headers = [
        "File Name",
        "Standard",
        "Supplier",
        "Effective Date",
        "Part Number (MPN)",
        "Part Name",
        "Effective Mass (mg)",
        "Materials",
        "Substances",
        "RoHS 3 Status",
        "RoHS Exemptions",
        "2027 RoHS Cliff Status",
        "Earliest Exemption Expiry",
        "REACH SVHC Status",
        "Max SVHC Article (ppm)",
        "EU PFAS / POPs",
        "Supplier RoHS Claim",
        "Claim Mismatch",
        "Overall Verdict",
        "Input SHA-256",
    ]
    rows = [
        [
            p.file_name,
            p.standard,
            p.supplier_name,
            p.effective_date,
            p.part_number,
            p.part_name,
            p.effective_mass_mg,
            p.material_count,
            p.substance_count,
            p.rohs_status,
            "; ".join(p.rohs_exemptions),
            p.rohs_cliff_status,
            p.earliest_exemption_expiry,
            p.svhc_status,
            p.max_svhc_article_ppm,
            p.pfas_status,
            p.supplier_rohs_claim,
            "MISMATCH" if p.claim_mismatch else "NO",
            p.overall_verdict,
            p.sha256,
        ]
        for p in rollup.parts
    ]
    return _to_csv(headers, rows)


def export_all_substances_csv(rollup: BomRollupResult) -> str:
    """Export full substance-level CAS breakdown as formula-safe RFC 4180 CSV."""
    headers = [
        "File Name",
        "Standard",
        "Supplier",
        "Part Number",
        "Sub-Item",
        "Homogeneous Material",
        "Material Mass (mg)",
        "Substance Category",
        "Substance Name",
        "CAS Number",
        "Substance Mass (mg)",
        "Homog. ppm",
        "Homog. wt%",
        "Article ppm",
        "Article wt%",
        "Exemptions",
        "RoHS 3 Flag",
        "2027 RoHS Cliff Status",
        "RoHS Expiry Date",
        "REACH SVHC Flag",
        "EU PFAS / POPs Flag",
        "Custom RSL Flag",
    ]
    rows = [
        [
            s.file_name,
            s.standard,
            s.supplier_name,
            s.part_number,
            s.sub_item_path,
            s.material_name,
            round(s.material_mass_mg, 4) if s.material_mass_mg is not None else "",
            s.substance_category,
            s.substance_name,
            s.cas_number,
            round(s.substance_mass_mg, 4) if s.substance_mass_mg is not None else "",
            round(s.homogeneous_ppm, 2) if s.homogeneous_ppm is not None else "",
            round(s.homogeneous_wt_pct, 4) if s.homogeneous_wt_pct is not None else "",
            round(s.article_ppm, 2) if s.article_ppm is not None else "",
            round(s.article_wt_pct, 4) if s.article_wt_pct is not None else "",
            "; ".join(s.exemptions),
            s.rohs_flag,
            s.rohs_cliff_status,
            s.rohs_expiry_date,
            s.svhc_flag,
            s.pfas_flag,
            s.custom_flag,
        ]
        for s in rollup.substances
    ]
    return _to_csv(headers, rows)


def export_alerts_csv(rollup: BomRollupResult) -> str:
    """Export flagged RoHS / 2027 Cliff / SVHC / PFAS / Custom RSL alerts as formula-safe RFC 4180 CSV."""
    headers = [
        "Severity",
        "Finding Code",
        "Rule Engine",
        "File Name",
        "Supplier",
        "Part Number",
        "Material",
        "Substance",
        "CAS Number",
        "Scope",
        "Threshold (ppm)",
        "Measured (ppm)",
        "Exemption Code",
        "RoHS Expiry Date",
        "2027 RoHS Cliff Status",
        "Directive",
        "Details",
        "Recommended Action",
    ]
    rows = [
        [
            a.severity,
            a.finding_code,
            a.rule_engine,
            a.file_name,
            a.supplier_name,
            a.part_number,
            a.material_name,
            a.substance_name,
            a.cas_number,
            a.scope,
            a.threshold_ppm,
            a.measured_ppm,
            a.exemption_code,
            a.exemption_expiry_date,
            a.exemption_cliff_status,
            a.exemption_directive,
            a.exemption_note,
            a.recommended_action,
        ]
        for a in rollup.alerts
    ]
    return _to_csv(headers, rows)


def _fmt_limit_ppm(val: float | None) -> str:
    if val is None:
        return "—"
    if val >= 1 and val == int(val):
        return f"{int(val):,} ppm"
    return f"{val:g} ppm"


def export_audit_json(rollup: BomRollupResult, *, include_substances: bool = False) -> str:
    """Export machine-readable compliance audit report as formatted JSON."""
    payload: dict[str, Any] = {
        "schema": "matdecl-audit-v1.2",
        "generator": "matdecl-xml (Everlasting Data Labs — https://bomxml.cuhuuhoang.com)",
        "privacy_guarantee": "100% local offline execution — zero XML bytes uploaded",
        "executive": asdict(rollup.executive),
        "parts": [asdict(p) for p in rollup.parts],
        "alerts": [asdict(a) for a in rollup.alerts],
        "substances_count": len(rollup.substances),
        "warnings": list(rollup.warnings),
    }
    if include_substances:
        payload["substances"] = [asdict(s) for s in rollup.substances]
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _render_table(headers: list[str], rows: list[list[str]], max_col_width: int = 44) -> str:
    def _clip(text: str) -> str:
        clean = " ".join(text.split())
        if len(clean) <= max_col_width:
            return clean
        return clean[: max_col_width - 1] + "…"

    clipped_headers = [_clip(h) for h in headers]
    clipped_rows = [[_clip(cell) for cell in row] for row in rows]
    widths = [len(h) for h in clipped_headers]
    for row in clipped_rows:
        for i, cell in enumerate(row):
            if len(cell) > widths[i]:
                widths[i] = len(cell)

    def _fmt_line(cells: list[str]) -> str:
        return " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells))

    sep = "-+-".join("-" * w for w in widths)
    out = [_fmt_line(clipped_headers), sep]
    for row in clipped_rows:
        out.append(_fmt_line(row))
    return "\n".join(out)


def format_summary_table(rollup: BomRollupResult, *, quiet: bool = False) -> str:
    """Render a crisp, human-readable terminal compliance table for CLI / CI logs."""
    ex = rollup.executive
    lines: list[str] = []

    if not quiet:
        lines.append("matdecl-xml — IPC-1752A/B & IEC 62474 Hardware Compliance Report")
        lines.append("=" * 72)
        lines.append(
            f"Files: {ex.total_files} | Parts: {ex.total_parts} | Materials: {ex.total_materials} "
            f"| Substance Rows: {ex.total_substance_rows} | Unique CAS: {ex.unique_cas_count} "
            f"| Mass: {ex.total_bom_mass_grams:.4f} g"
        )
        lines.append(
            f"RoHS 3: {ex.rohs_compliant_parts} compliant, {ex.rohs_exempt_parts} exempt, "
            f"{ex.rohs_fail_parts} FAIL | "
            f"REACH SVHC: {ex.svhc_art33_alert_parts} Art.33 alert, "
            f"{ex.svhc_homog_review_parts} homog. review | "
            f"PFAS/POPs: {ex.pfas_flagged_parts} flagged"
        )
        lines.append(
            f"2027 RoHS Cliff Radar ((EU) 2025/2364, 1802, 2363): "
            f"{ex.rohs_expired_parts} EXPIRED (6(a) Dec 2026) | "
            f"{ex.rohs_cliff_2027_jun_parts} Jun 30, 2027 cliff | "
            f"{ex.rohs_cliff_2027_dec_parts} Dec 31, 2027 sub-entries"
        )
        lines.append("")

    part_headers = [
        "Part Number",
        "Standard",
        "RoHS 3",
        "Exemptions",
        "2027 Cliff",
        "REACH SVHC",
        "PFAS / POPs",
        "Verdict",
    ]
    part_rows = [
        [
            p.part_number,
            p.standard,
            p.rohs_status,
            ", ".join(p.rohs_exemptions) or "—",
            f"{p.rohs_cliff_status} ({p.earliest_exemption_expiry})"
            if p.earliest_exemption_expiry
            else p.rohs_cliff_status,
            p.svhc_status,
            p.pfas_status,
            p.overall_verdict,
        ]
        for p in rollup.parts
    ]
    lines.append(_render_table(part_headers, part_rows))

    if rollup.alerts:
        lines.append("")
        lines.append(
            f"Compliance Alerts ({ex.total_alerts} total: "
            f"{ex.critical_alerts} CRITICAL, {ex.high_alerts} HIGH, {ex.warning_alerts} WARNING)"
        )
        alert_headers = [
            "Severity",
            "Finding",
            "Part",
            "CAS",
            "Substance",
            "Measured",
            "Exemption",
            "Cliff / Expiry",
        ]
        alert_rows = [
            [
                a.severity,
                a.finding_code,
                a.part_number,
                a.cas_number,
                a.substance_name,
                f"{a.measured_ppm:,.2f} ppm" if a.measured_ppm is not None else "—",
                a.exemption_code,
                f"{a.exemption_cliff_status} {a.exemption_expiry_date}".strip() or "—",
            ]
            for a in rollup.alerts
        ]
        lines.append(_render_table(alert_headers, alert_rows, max_col_width=34))

    if rollup.warnings:
        lines.append("")
        lines.append("Parser Warnings:")
        for w in rollup.warnings:
            lines.append(f"  - {w}")

    if not quiet:
        lines.append("")
        lines.append(
            "Need a 100% browser-local 4-sheet Excel (.xlsx) BOM Rollup workbook & team packs? "
            "https://bomxml.cuhuuhoang.com"
        )

    return "\n".join(lines) + "\n"


def _md_cell(val: Any) -> str:
    """Escape cell values cleanly for GitHub-Flavored Markdown tables."""
    if val is None:
        return "—"
    s = " ".join(str(val).split())
    if not s:
        return "—"
    return s.replace("|", "\\|").replace("`", "'")


def compute_overall_verdict(rollup: BomRollupResult) -> str:
    """Compute a single roll-up BOM verdict across all screened parts."""
    if any(p.overall_verdict == "ACTION_REQUIRED" for p in rollup.parts):
        return "ACTION_REQUIRED"
    if any(p.overall_verdict == "EXEMPT_AUDIT" for p in rollup.parts):
        return "EXEMPT_AUDIT"
    if any(p.overall_verdict == "WATCHLIST_REVIEW" for p in rollup.parts):
        return "WATCHLIST_REVIEW"
    return "COMPLIANT"


def export_markdown_summary(
    rollup: BomRollupResult,
    *,
    fail_on: str | None = None,
    failed: bool | None = None,
    max_alerts: int = 50,
) -> str:
    """Render a crisp GitHub Step Summary Markdown report for BOM compliance gates."""
    ex = rollup.executive
    verdict = compute_overall_verdict(rollup)
    verdict_badge = {
        "COMPLIANT": "✅ COMPLIANT",
        "WATCHLIST_REVIEW": "⚠️ WATCHLIST_REVIEW",
        "EXEMPT_AUDIT": "⚠️ EXEMPT_AUDIT",
        "ACTION_REQUIRED": "❌ ACTION_REQUIRED",
    }.get(verdict, verdict)

    lines: list[str] = [
        "## 🛡️ matdecl-xml — BOM Compliance & EU RoHS 2027 Cliff Summary",
        "",
    ]

    meta_parts = [
        f"**Verdict:** {verdict_badge}",
        f"**Files:** `{ex.total_files}`",
        f"**Parts:** `{ex.total_parts}`",
        f"**Unique CAS:** `{ex.unique_cas_count}`",
    ]
    if fail_on is not None:
        gate_label = (
            "FAILED" if failed is True else ("PASSED" if failed is False else "EVALUATED")
        )
        meta_parts.append(f"**Gate (`fail-on: {fail_on}`):** `{gate_label}`")
    lines.append(" | ".join(meta_parts))
    lines.append("")

    # Executive KPI table
    lines.extend(
        [
            "| Compliance Radar | Status / Count | Scope & Reference |",
            "| :--- | :---: | :--- |",
            (
                f"| **EU RoHS 3** | `{ex.rohs_compliant_parts}` Compliant · "
                f"`{ex.rohs_exempt_parts}` Exempt · **`{ex.rohs_fail_parts}` Fail** | "
                "Homogeneous material (`1,000 ppm`; Cd `100 ppm`) |"
            ),
            (
                f"| **Expired Exemptions (`6(a)` Dec 11, 2026)** | "
                f"**`{ex.rohs_expired_parts}` EXPIRED** | "
                "Broad `6(a)` expired under `(EU) 2025/2364` — remap to `6(a)-I/II` |"
            ),
            (
                f"| **`2027-06-30` RoHS Exemption Cliff** | "
                f"**`{ex.rohs_cliff_2027_jun_parts}` parts** | "
                "`6(a)-I/II`, `6(b)*`, `6(c)`, `7(a)`, `7(c)-I` (`(EU) 2025/2364`, `2025/2363`) |"
            ),
            (
                f"| **`2027-12-31` RoHS Sub-Entries** | "
                f"`{ex.rohs_cliff_2027_dec_parts}` parts | "
                "`7(a)-I..VII`, `7(c)-II`, `7(c)-V`, `7(c)-VI` |"
            ),
            (
                f"| **ECHA REACH SVHC** | **`{ex.svhc_art33_alert_parts}` Art. 33 Alert** · "
                f"`{ex.svhc_homog_review_parts}` Homog. Review | "
                "Feb 4, 2026 Candidate List (`253` entries, `>1,000 ppm` / SCIP) |"
            ),
            (
                f"| **EU PFAS / EU POPs** | `{ex.pfas_flagged_parts}` Flagged | "
                "Trace POPs (`25 ppb`) & fluoropolymer watchlist (`PTFE`, `PVDF`, `FEP`) |"
            ),
            (
                f"| **Claim Mismatch / Alerts** | `{ex.claim_mismatch_parts}` Mismatch · "
                f"`{ex.total_alerts}` Alerts (`{ex.critical_alerts}` CRIT / `{ex.high_alerts}` HIGH) | "
                "Header compliance claim vs. measured FMD chemistry |"
            ),
            "",
        ]
    )

    # Part Matrix Table
    lines.extend(
        [
            "### Part Compliance Matrix",
            "",
            "| Part Number | Standard | RoHS 3 | Exemptions | 2027 Cliff | REACH SVHC | PFAS / POPs | Verdict |",
            "| :--- | :--- | :---: | :--- | :--- | :---: | :---: | :---: |",
        ]
    )
    for p in rollup.parts:
        cliff_cell = (
            f"{p.rohs_cliff_status} ({p.earliest_exemption_expiry})"
            if p.earliest_exemption_expiry
            else p.rohs_cliff_status
        )
        lines.append(
            f"| `{_md_cell(p.part_number)}` | {_md_cell(p.standard)} | `{_md_cell(p.rohs_status)}` | "
            f"{_md_cell(', '.join(p.rohs_exemptions) if p.rohs_exemptions else '—')} | "
            f"{_md_cell(cliff_cell)} | `{_md_cell(p.svhc_status)}` | `{_md_cell(p.pfas_status)}` | "
            f"**`{_md_cell(p.overall_verdict)}`** |"
        )
    lines.append("")

    # Top Alerts Table
    if rollup.alerts:
        shown = rollup.alerts[:max_alerts]
        lines.extend(
            [
                f"### Flagged Alerts ({ex.total_alerts} total)",
                "",
                "| Severity | Finding | Part | CAS | Substance | Measured | Exemption / Expiry |",
                "| :---: | :--- | :--- | :---: | :--- | ---: | :--- |",
            ]
        )
        for a in shown:
            measured = f"{a.measured_ppm:,.2f} ppm" if a.measured_ppm is not None else "—"
            ex_info = a.exemption_code
            if a.exemption_expiry_date:
                ex_info = f"{ex_info} ({a.exemption_expiry_date})"
            lines.append(
                f"| **`{_md_cell(a.severity)}`** | `{_md_cell(a.finding_code)}` | "
                f"`{_md_cell(a.part_number)}` | `{_md_cell(a.cas_number)}` | "
                f"{_md_cell(a.substance_name)} | {measured} | {_md_cell(ex_info)} |"
            )
        if len(rollup.alerts) > max_alerts:
            lines.append("")
            lines.append(
                f"_…and {len(rollup.alerts) - max_alerts} additional alerts (see JSON/SARIF output for full details)._"
            )
        lines.append("")

    if rollup.warnings:
        lines.append("### Parser Warnings")
        lines.append("")
        for w in rollup.warnings:
            lines.append(f"- {_md_cell(w)}")
        lines.append("")

    lines.append(
        "> **Need a 100% browser-local (zero-upload NDA-safe) 4-sheet Excel (`.xlsx`) BOM Rollup, "
        "EN IEC 63000 CoC PDF, or Supplier Chaser RFQ export?** "
        "Open **[BomXML Rollup](https://bomxml.cuhuuhoang.com/)** · "
        "[2027 EU RoHS Exemption Cliff Guide](https://bomxml.cuhuuhoang.com/rohs-2027-exemption-cliff)"
    )
    return "\n".join(lines) + "\n"

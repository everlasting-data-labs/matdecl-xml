"""SARIF 2.1.0 exporter for matdecl-xml (GitHub Code Scanning compatible, pure stdlib)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ._version import __version__
from .screener import BomRollupResult, ComplianceAlert

SARIF_SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_VERSION = "2.1.0"
WEB_URL = "https://bomxml.cuhuuhoang.com"
ROHS_CLIFF_GUIDE_URL = "https://bomxml.cuhuuhoang.com/rohs-2027-exemption-cliff"

_SEVERITY_TO_LEVEL: dict[str, str] = {
    "CRITICAL": "error",
    "HIGH": "error",
    "WARNING": "warning",
    "INFO": "note",
}

_RULE_CATALOG: list[dict[str, Any]] = [
    {
        "id": "ROHS_EXEMPTION_EXPIRED",
        "name": "RohsExemptionExpired",
        "shortDescription": {
            "text": "Expired EU RoHS Annex III exemption cited (e.g., broad 6(a) expired 2026-12-11)."
        },
        "fullDescription": {
            "text": (
                "A declared EU RoHS Annex III exemption has passed its statutory expiration date "
                "under Commission Delegated Directives (EU) 2025/2364, (EU) 2025/1802, or (EU) 2025/2363 "
                "and is no longer valid for EU Declaration of Conformity placement."
            )
        },
        "helpUri": ROHS_CLIFF_GUIDE_URL,
        "help": {
            "text": (
                "Broad EU RoHS Annex III exemption 6(a) expired on 2026-12-11 under (EU) 2025/2364. "
                "Request a revised supplier FMD citing a valid sub-entry (e.g., 6(a)-I or 6(a)-II) "
                "or qualify a Pb-free alternate before EU shipment."
            ),
            "markdown": (
                "**Expired EU RoHS Annex III Exemption**\n\n"
                "Broad exemption `6(a)` expired on **2026-12-11** under `(EU) 2025/2364`. "
                "Block EU DoC acceptance until the supplier re-declares a valid sub-entry "
                "(`6(a)-I` / `6(a)-II`) or provides a Pb-free alternate.\n\n"
                f"Reference: [2027 EU RoHS Exemption Cliff Guide]({ROHS_CLIFF_GUIDE_URL})"
            ),
        },
        "defaultConfiguration": {"level": "error"},
        "properties": {
            "tags": ["compliance", "hardware", "rohs", "rohs-2027-cliff", "ipc-1752", "iec-62474"],
            "precision": "very-high",
            "problem.severity": "error",
            "security-severity": "9.0",
        },
    },
    {
        "id": "ROHS_FAIL",
        "name": "RohsRestrictedSubstanceExceedance",
        "shortDescription": {
            "text": "EU RoHS 3 restricted substance exceeds homogeneous material limit without exemption."
        },
        "fullDescription": {
            "text": (
                "A restricted substance under EU RoHS 3 (2011/65/EU + (EU) 2015/863) exceeds "
                "1,000 ppm (or 100 ppm for Cadmium) in a homogeneous material with no Annex III exemption declared."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": (
                "EU RoHS 3 limits restricted substances to 1,000 ppm (100 ppm for Cadmium) per homogeneous "
                "material. Block EU shipment or request a corrected FMD, valid Annex III exemption, or alternate part."
            ),
            "markdown": (
                "**EU RoHS 3 Limit Exceeded (Unexempted)**\n\n"
                "Restricted substance exceeds the EU RoHS 3 homogeneous material limit (`1,000 ppm`; "
                "Cadmium `100 ppm`) with no Annex III exemption declared. Block EU shipment or obtain "
                "a corrected supplier declaration.\n\n"
                f"Batch Excel BOM rollup & EN IEC 63000 CoC: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "error"},
        "properties": {
            "tags": ["compliance", "hardware", "rohs", "ipc-1752", "iec-62474"],
            "precision": "very-high",
            "problem.severity": "error",
            "security-severity": "9.0",
        },
    },
    {
        "id": "ROHS_CLIFF_2027_06_30",
        "name": "RohsExemptionCliff2027Jun30",
        "shortDescription": {
            "text": "EU RoHS Annex III exemption expires on June 30, 2027 ((EU) 2025/2364 / 2025/2363)."
        },
        "fullDescription": {
            "text": (
                "Component relies on an EU RoHS Annex III exemption (such as 6(a)-I/II, 6(b)*, 6(c), "
                "7(a), or 7(c)-I) scheduled to expire on 2027-06-30."
            )
        },
        "helpUri": ROHS_CLIFF_GUIDE_URL,
        "help": {
            "text": (
                "Verify supplier transition to sub-entries (7(a)-I..VII, 7(c)-V/VI), Article 5(5) "
                "renewal status, or Pb-free alternates well before the 2027-06-30 cliff."
            ),
            "markdown": (
                "**June 30, 2027 EU RoHS Exemption Cliff**\n\n"
                "This component cites an Annex III exemption expiring **2027-06-30** under "
                "`(EU) 2025/2364` / `(EU) 2025/2363`. Qualify Pb-free alternates or confirm supplier "
                "migration to applicable 2027-12-31 sub-entries.\n\n"
                f"Reference: [2027 EU RoHS Exemption Cliff Guide]({ROHS_CLIFF_GUIDE_URL})"
            ),
        },
        "defaultConfiguration": {"level": "warning"},
        "properties": {
            "tags": ["compliance", "hardware", "rohs", "rohs-2027-cliff", "ipc-1752", "iec-62474"],
            "precision": "very-high",
            "problem.severity": "warning",
            "security-severity": "5.5",
        },
    },
    {
        "id": "ROHS_CLIFF_2027_12_31",
        "name": "RohsExemptionCliff2027Dec31",
        "shortDescription": {
            "text": "EU RoHS Annex III sub-entry exemption expires on December 31, 2027."
        },
        "fullDescription": {
            "text": (
                "Component relies on an EU RoHS Annex III sub-entry exemption (e.g., 7(a)-I..VII, "
                "7(c)-II, 7(c)-V, 7(c)-VI) scheduled to expire on 2027-12-31."
            )
        },
        "helpUri": ROHS_CLIFF_GUIDE_URL,
        "help": {
            "text": (
                "Track the 2027-12-31 exemption expiration date in your EN IEC 63000 Technical File "
                "and schedule renewal verification before Q4 2027."
            ),
            "markdown": (
                "**December 31, 2027 EU RoHS Sub-Entry Expiry**\n\n"
                "Track this Annex III exemption in your **EN IEC 63000** Technical File and verify "
                "Article 5(5) renewal applications ahead of `2027-12-31`.\n\n"
                f"Reference: [2027 EU RoHS Exemption Cliff Guide]({ROHS_CLIFF_GUIDE_URL})"
            ),
        },
        "defaultConfiguration": {"level": "warning"},
        "properties": {
            "tags": ["compliance", "hardware", "rohs", "rohs-2027-cliff", "ipc-1752", "iec-62474"],
            "precision": "high",
            "problem.severity": "warning",
            "security-severity": "4.5",
        },
    },
    {
        "id": "ROHS_EXEMPT",
        "name": "RohsExemptionAudit",
        "shortDescription": {
            "text": "Component relies on an EU RoHS Annex III exemption requiring Technical File audit."
        },
        "fullDescription": {
            "text": (
                "A restricted RoHS 3 substance exceeds the homogeneous material threshold and is "
                "covered by a supplier-claimed EU RoHS Annex III exemption."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": (
                "Verify Annex III exemption validity and retain supplier material declaration evidence "
                "in your EN IEC 63000 Technical File."
            ),
            "markdown": (
                "**EU RoHS Annex III Exemption Declared**\n\n"
                "Confirm the cited exemption applies to the component's EEE category and retain the "
                "supplier FMD in your EN IEC 63000 Technical File.\n\n"
                f"Tooling: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "warning"},
        "properties": {
            "tags": ["compliance", "hardware", "rohs", "ipc-1752", "iec-62474"],
            "precision": "high",
            "problem.severity": "warning",
            "security-severity": "4.0",
        },
    },
    {
        "id": "SVHC_ART33_ALERT",
        "name": "ReachSvhcArticle33Alert",
        "shortDescription": {
            "text": "ECHA REACH SVHC exceeds 0.1 wt% (1,000 ppm) across article (Art. 33 / SCIP required)."
        },
        "fullDescription": {
            "text": (
                "Aggregated substance concentration across the article exceeds the ECHA REACH Candidate "
                "List 0.1% w/w (1,000 ppm) threshold, triggering mandatory Article 33 customer "
                "communication and EU ECHA SCIP notification. Note: RoHS exemptions do not exempt REACH."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": (
                "Mandatory EU REACH Article 33 customer disclosure and ECHA SCIP database notification "
                "with Safe Use Instructions."
            ),
            "markdown": (
                "**ECHA REACH SVHC Article 33 / SCIP Trigger (>1,000 ppm)**\n\n"
                "Aggregated article concentration exceeds `0.1 wt%` (`1,000 ppm`). RoHS exemptions "
                "do **not** waive REACH Article 33 customer notification or ECHA SCIP dossier duties.\n\n"
                f"Tooling: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "error"},
        "properties": {
            "tags": ["compliance", "hardware", "reach", "svhc", "scip", "ipc-1752", "iec-62474"],
            "precision": "very-high",
            "problem.severity": "error",
            "security-severity": "7.5",
        },
    },
    {
        "id": "SVHC_HOMOG_REVIEW",
        "name": "ReachSvhcHomogeneousReview",
        "shortDescription": {
            "text": "ECHA REACH SVHC exceeds 1,000 ppm in a homogeneous material (CJEU C-106/14 review)."
        },
        "fullDescription": {
            "text": (
                "Substance exceeds 0.1% w/w (1,000 ppm) in an individual homogeneous material while "
                "diluted below 1,000 ppm across the full declared product. Verify sub-article boundaries "
                "under CJEU C-106/14 ('Once an Article, Always an Article')."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": (
                "Verify whether the homogeneous material belongs to a distinct sub-article under "
                "CJEU C-106/14 that independently triggers REACH Article 33 / SCIP."
            ),
            "markdown": (
                "**ECHA REACH SVHC Homogeneous Material Review (CJEU C-106/14)**\n\n"
                "Exceeds `1,000 ppm` in a homogeneous material. Confirm whether the sub-component "
                "constitutes a distinct article under EU REACH *Once an Article, Always an Article*.\n\n"
                f"Tooling: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "warning"},
        "properties": {
            "tags": ["compliance", "hardware", "reach", "svhc", "ipc-1752", "iec-62474"],
            "precision": "medium",
            "problem.severity": "warning",
            "security-severity": "5.0",
        },
    },
    {
        "id": "PFAS_POPS_EXCEED",
        "name": "EuPfasPopsRestrictionExceedance",
        "shortDescription": {
            "text": "Substance exceeds EU POPs / REACH Annex XVII PFAS restriction threshold."
        },
        "fullDescription": {
            "text": (
                "Detected concentration exceeds ultra-strict EU POPs Regulation (EU) 2019/1021 or "
                "REACH Annex XVII PFAS thresholds (e.g., 25 ppb for PFOA, PFHxS, PFHxA, C9-C14 PFCAs)."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": (
                "Initiate immediate supplier investigation — measured concentration exceeds EU POPs "
                "or REACH Annex XVII PFAS restriction limits."
            ),
            "markdown": (
                "**EU POPs / REACH Annex XVII PFAS Limit Exceeded**\n\n"
                "Concentration exceeds EU POPs (`(EU) 2019/1021`) or REACH Annex XVII PFAS limits. "
                "Escalate immediately with the supplier.\n\n"
                f"Tooling: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "error"},
        "properties": {
            "tags": ["compliance", "hardware", "pfas", "pops", "ipc-1752", "iec-62474"],
            "precision": "very-high",
            "problem.severity": "error",
            "security-severity": "8.5",
        },
    },
    {
        "id": "PFAS_FLUOROPOLYMER",
        "name": "PfasFluoropolymerWatchlist",
        "shortDescription": {
            "text": "Fluoropolymer PFAS detected (US EPA TSCA 8(a)(7) & EU Universal PFAS watchlist)."
        },
        "fullDescription": {
            "text": (
                "Declared material contains an electronics fluoropolymer (e.g., PTFE, PVDF, FEP, PFA, "
                "ETFE, FKM) tracked for US EPA TSCA 8(a)(7) reporting and EU Universal PFAS proposals."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": (
                "Log fluoropolymer mass for US EPA TSCA 8(a)(7) PFAS reporting and EU Universal "
                "PFAS derogation tracking."
            ),
            "markdown": (
                "**Fluoropolymer PFAS Watchlist Hit**\n\n"
                "Record mass for US EPA TSCA 8(a)(7) PFAS reporting and EU Universal PFAS tracking.\n\n"
                f"Tooling: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "warning"},
        "properties": {
            "tags": ["compliance", "hardware", "pfas", "tsca", "ipc-1752", "iec-62474"],
            "precision": "high",
            "problem.severity": "warning",
            "security-severity": "4.0",
        },
    },
    {
        "id": "CUSTOM_RSL",
        "name": "CustomOemRslWatchlistHit",
        "shortDescription": {
            "text": "Substance matched Custom OEM Restricted Substance List (RSL) watchlist."
        },
        "fullDescription": {
            "text": (
                "Declared substance exceeds the threshold configured in the supplied Custom OEM RSL "
                "or customer watchlist CSV."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": "Review component declaration against your internal OEM RSL policy.",
            "markdown": (
                "**Custom OEM RSL Watchlist Match**\n\n"
                "Substance exceeded your configured OEM RSL CSV watchlist threshold.\n\n"
                f"Tooling: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "error"},
        "properties": {
            "tags": ["compliance", "hardware", "rsl", "ipc-1752", "iec-62474"],
            "precision": "high",
            "problem.severity": "error",
            "security-severity": "7.0",
        },
    },
    {
        "id": "CLAIM_MISMATCH",
        "name": "SupplierComplianceClaimMismatch",
        "shortDescription": {
            "text": "Supplier RoHS compliance header claim contradicts measured FMD chemistry."
        },
        "fullDescription": {
            "text": (
                "The supplier declaration header claims RoHS compliance (or compliance without exemption), "
                "but measured Full Material Disclosure chemistry fails RoHS limits, uses an expired "
                "exemption, or requires an unstated Annex III exemption."
            )
        },
        "helpUri": WEB_URL,
        "help": {
            "text": (
                "Audit the discrepancy between supplier header statements and declared substance "
                "chemistry before accepting the compliance certificate."
            ),
            "markdown": (
                "**Supplier Claim vs. Measured Chemistry Mismatch**\n\n"
                "Supplier header statement conflicts with measured FMD chemistry. Audit with supplier "
                "compliance engineering before accepting the certificate.\n\n"
                f"Tooling: [BomXML Rollup]({WEB_URL})"
            ),
        },
        "defaultConfiguration": {"level": "error"},
        "properties": {
            "tags": ["compliance", "hardware", "rohs", "audit", "ipc-1752", "iec-62474"],
            "precision": "very-high",
            "problem.severity": "error",
            "security-severity": "7.5",
        },
    },
]


def _normalize_artifact_uri(raw_path: str, base_dir: Path) -> str:
    """Convert a local file path or filename into a POSIX relative RFC 3986 URI for SARIF."""
    candidate = raw_path.strip()
    if not candidate or candidate == "<stdin>.xml":
        return "stdin.xml"

    path_obj = Path(candidate)
    rel_posix = ""
    try:
        resolved_base = base_dir.resolve()
        resolved_file = path_obj.resolve() if path_obj.exists() else (resolved_base / path_obj).resolve()
        rel_posix = resolved_file.relative_to(resolved_base).as_posix()
    except ValueError:
        rel_posix = path_obj.as_posix()
    except OSError:
        rel_posix = candidate.replace("\\", "/")

    rel_posix = rel_posix.lstrip("/")
    while rel_posix.startswith("./"):
        rel_posix = rel_posix[2:]
    if not rel_posix:
        rel_posix = "declaration.xml"
    return quote(rel_posix, safe="/-_.~()")


def _find_alert_line(lines: list[str] | None, alert: ComplianceAlert) -> int:
    """Locate the best 1-based XML line number for an alert (falls back to 1)."""
    if not lines:
        return 1

    cas = (alert.cas_number or "").strip()
    if cas and cas != "—":
        for idx, line in enumerate(lines, start=1):
            if cas in line:
                return idx

    ex_code = (alert.exemption_code or "").split(",")[0].strip()
    if ex_code and ex_code not in {"NONE", "—", "Watchlist", "Restricted"}:
        for idx, line in enumerate(lines, start=1):
            if ex_code in line:
                return idx

    part = (alert.part_number or "").strip()
    if part:
        for idx, line in enumerate(lines, start=1):
            if part in line:
                return idx

    return 1


def _build_alert_message(alert: ComplianceAlert) -> str:
    parts: list[str] = [
        f"[{alert.severity}] {alert.rule_engine} ({alert.finding_code}) on part {alert.part_number}: "
        f"{alert.substance_name}"
    ]
    if alert.cas_number and alert.cas_number != "—":
        parts[0] += f" (CAS {alert.cas_number})"
    if alert.measured_ppm is not None and alert.threshold_ppm is not None:
        parts.append(
            f"measured {alert.measured_ppm:,.2f} ppm vs limit {alert.threshold_ppm:g} ppm ({alert.scope})"
        )
    elif alert.measured_ppm is not None:
        parts.append(f"measured {alert.measured_ppm:,.2f} ppm ({alert.scope})")
    if alert.exemption_code and alert.exemption_code not in {"NONE", "—"}:
        ex_str = f"exemption {alert.exemption_code}"
        if alert.exemption_expiry_date:
            ex_str += f" (expiry {alert.exemption_expiry_date})"
        parts.append(ex_str)
    if alert.exemption_note:
        parts.append(alert.exemption_note)
    if alert.recommended_action:
        parts.append(f"Action: {alert.recommended_action}")
    return " — ".join(parts)


def _fingerprint(uri: str, alert: ComplianceAlert) -> str:
    raw = "|".join(
        [
            uri,
            alert.finding_code,
            alert.part_number,
            alert.cas_number,
            alert.material_name,
            alert.exemption_code,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def build_sarif_log(
    rollup: BomRollupResult,
    *,
    base_dir: str | Path | None = None,
    tool_version: str | None = None,
) -> dict[str, Any]:
    """Build a SARIF 2.1.0 dictionary compatible with GitHub Code Scanning."""
    root_dir = Path(base_dir) if base_dir is not None else Path.cwd()
    version = tool_version or __version__

    rules: list[dict[str, Any]] = [dict(r) for r in _RULE_CATALOG]
    rule_index_by_id: dict[str, int] = {r["id"]: i for i, r in enumerate(rules)}

    # Map file names and (file_name, part_number) to source paths & cached XML lines
    source_by_part_file: dict[tuple[str, str], str] = {}
    source_by_file_name: dict[str, str] = {}
    artifacts: list[dict[str, Any]] = []
    seen_artifact_uris: set[str] = set()

    for f in rollup.files:
        raw_src = f.source_path or f.file_name
        source_by_file_name.setdefault(f.file_name, raw_src)
        for prod in f.products:
            source_by_part_file[(f.file_name, prod.part_number)] = raw_src

        uri = _normalize_artifact_uri(raw_src, root_dir)
        if uri not in seen_artifact_uris:
            seen_artifact_uris.add(uri)
            artifacts.append(
                {
                    "location": {"uri": uri},
                    "mimeType": "application/xml",
                    "hashes": {"sha-256": f.sha256},
                }
            )

    lines_cache: dict[str, list[str] | None] = {}

    def _get_lines(raw_src: str) -> list[str] | None:
        if raw_src in lines_cache:
            return lines_cache[raw_src]
        try:
            p = Path(raw_src)
            if p.is_file():
                lines_cache[raw_src] = p.read_text(encoding="utf-8", errors="ignore").splitlines()
            else:
                lines_cache[raw_src] = None
        except OSError:
            lines_cache[raw_src] = None
        return lines_cache[raw_src]

    results: list[dict[str, Any]] = []
    for alert in rollup.alerts:
        rule_id = alert.finding_code or "MATDECL_ALERT"
        if rule_id not in rule_index_by_id:
            rule_index_by_id[rule_id] = len(rules)
            rules.append(
                {
                    "id": rule_id,
                    "name": rule_id,
                    "shortDescription": {"text": f"{alert.rule_engine} finding ({rule_id})"},
                    "helpUri": WEB_URL,
                    "defaultConfiguration": {
                        "level": _SEVERITY_TO_LEVEL.get(alert.severity, "warning")
                    },
                    "properties": {"tags": ["compliance", "hardware", "ipc-1752", "iec-62474"]},
                }
            )

        raw_src = source_by_part_file.get(
            (alert.file_name, alert.part_number),
            source_by_file_name.get(alert.file_name, alert.file_name),
        )
        uri = _normalize_artifact_uri(raw_src, root_dir)
        start_line = _find_alert_line(_get_lines(raw_src), alert)
        level = _SEVERITY_TO_LEVEL.get(alert.severity, "warning")

        result_entry: dict[str, Any] = {
            "ruleId": rule_id,
            "ruleIndex": rule_index_by_id[rule_id],
            "level": level,
            "message": {"text": _build_alert_message(alert)},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": uri},
                        "region": {"startLine": start_line},
                    }
                }
            ],
            "partialFingerprints": {
                "primaryLocationLineHash": _fingerprint(uri, alert),
            },
            "properties": {
                "severity": alert.severity,
                "ruleEngine": alert.rule_engine,
                "partNumber": alert.part_number,
                "supplier": alert.supplier_name,
                "material": alert.material_name,
                "substance": alert.substance_name,
                "casNumber": alert.cas_number,
                "measuredPpm": alert.measured_ppm,
                "thresholdPpm": alert.threshold_ppm,
                "exemptionCode": alert.exemption_code,
                "exemptionCliffStatus": alert.exemption_cliff_status,
                "exemptionExpiryDate": alert.exemption_expiry_date,
                "exemptionDirective": alert.exemption_directive,
                "recommendedAction": alert.recommended_action,
            },
        }
        results.append(result_entry)

    return {
        "$schema": SARIF_SCHEMA_URI,
        "version": SARIF_VERSION,
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "matdecl-xml",
                        "fullName": (
                            "matdecl-xml — IPC-1752A/B, IEC 62474 & EU RoHS 2027 Cliff Compliance Screener"
                        ),
                        "organization": "Everlasting Data Labs",
                        "version": version,
                        "semanticVersion": version,
                        "informationUri": WEB_URL,
                        "rules": rules,
                    }
                },
                "automationDetails": {
                    "id": "matdecl-xml/bom-compliance",
                },
                "artifacts": artifacts,
                "results": results,
            }
        ],
    }


def export_sarif_json(
    rollup: BomRollupResult,
    *,
    base_dir: str | Path | None = None,
    tool_version: str | None = None,
) -> str:
    """Serialize compliance screening findings as a formatted SARIF 2.1.0 JSON string."""
    log = build_sarif_log(rollup, base_dir=base_dir, tool_version=tool_version)
    return json.dumps(log, indent=2, ensure_ascii=False) + "\n"

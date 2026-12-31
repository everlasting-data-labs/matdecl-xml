"""Hardware Compliance Screener & Multi-Supplier BOM Rollup Engine.

Evaluates every parsed substance across IPC-1752A/B & IEC 62474 declarations:
- RoHS 3 (EU 2015/863) + 2027 Annex III Exemption Cliff Radar ((EU) 2025/2364, 2025/1802, 2025/2363):
    * Broad 6(a) EXPIRED 2026-12-11 -> CRITICAL ROHS_EXEMPTION_EXPIRED (invalid citation)
    * 6(a)-I, 6(a)-II, 6(b)*, 6(c), 7(a), 7(c)-I -> EXPIRING_2027_06_30 cliff
    * 7(a)-I..VII, 7(c)-II, 7(c)-V, 7(c)-VI -> EXPIRING_2027_12_31
- ECHA REACH SVHC (Feb 4, 2026 253-entry Candidate List): Article-aggregated >1,000 ppm (0.1 wt%)
  for Article 33 / SCIP, plus homogeneous-material >1,000 ppm CJEU C-106/14 review alerts.
- EU PFAS & EU POPs: Ultra-strict trace limits (25 ppb PFOA/PFHxS/PFHxA) + fluoropolymer watchlist.
- Custom OEM RSL / SVHC CSV watchlist overlay.
- Supplier Claim vs. Measured Chemistry mismatch detection.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .parser import ParsedDeclarationFile, ParsedProduct
from .substances import (
    PFAS_POPS_BY_CAS,
    REFERENCE_METADATA,
    ROHS3_BY_CAS,
    SVHC_BY_CAS,
    CustomWatchEntry,
    RohsExemptionInfo,
    compare_cliff_severity,
    get_rohs_exemption_info,
    normalize_cas,
)

_SEVERITY_ORDER: dict[str, int] = {
    "CRITICAL": 0,
    "HIGH": 1,
    "WARNING": 2,
    "INFO": 3,
}


@dataclass
class ScreenedSubstanceRow:
    file_name: str
    standard: str
    supplier_name: str
    effective_date: str
    part_number: str
    part_name: str
    sub_item_path: str
    material_name: str
    material_class: str
    material_mass_mg: float | None
    substance_category: str
    substance_name: str
    cas_number: str
    raw_amount_value: float | None
    raw_amount_unit: str
    substance_mass_mg: float | None
    homogeneous_ppm: float | None
    homogeneous_wt_pct: float | None
    article_ppm: float | None
    article_wt_pct: float | None
    exemptions: list[str]
    above_threshold_declared: bool | None
    notes: str
    rohs_flag: str
    rohs_group: str
    rohs_threshold_ppm: float | None
    rohs_cliff_status: str
    rohs_expiry_date: str
    rohs_directive: str
    svhc_flag: str
    svhc_name: str
    svhc_added_date: str
    pfas_flag: str
    pfas_regulation: str
    custom_flag: str


@dataclass
class ComplianceAlert:
    severity: str  # CRITICAL | HIGH | WARNING | INFO
    finding_code: str
    rule_engine: str
    file_name: str
    supplier_name: str
    part_number: str
    part_name: str
    material_name: str
    substance_name: str
    cas_number: str
    threshold_ppm: float | None
    measured_ppm: float | None
    scope: str
    exemption_code: str
    exemption_expiry_date: str
    exemption_cliff_status: str
    exemption_directive: str
    exemption_note: str
    recommended_action: str


@dataclass
class PartComplianceSummary:
    file_name: str
    sha256: str
    standard: str
    supplier_name: str
    effective_date: str
    part_number: str
    part_name: str
    declared_mass_mg: float | None
    effective_mass_mg: float | None
    material_count: int
    substance_count: int
    unique_cas_count: int
    rohs_status: str  # FAIL | EXEMPT | COMPLIANT
    rohs_exemptions: list[str]
    rohs_cliff_status: str  # EXPIRED | EXPIRING_2027_06_30 | EXPIRING_2027_12_31 | ACTIVE | NONE
    earliest_exemption_expiry: str
    svhc_status: str  # ART33_ALERT | HOMOG_REVIEW | CLEAR
    max_svhc_article_ppm: float
    svhc_count_over_1000: int
    pfas_status: str  # RESTRICTED_FAIL | FLUOROPOLYMER_WATCH | CLEAR
    pfas_hits: list[str]
    custom_hits: int
    supplier_rohs_claim: str
    claim_mismatch: bool
    overall_verdict: str  # ACTION_REQUIRED | EXEMPT_AUDIT | WATCHLIST_REVIEW | COMPLIANT


@dataclass
class ExecutiveRollupSummary:
    generated_at_iso: str
    total_files: int
    standards_breakdown: dict[str, int]
    total_parts: int
    total_materials: int
    total_substance_rows: int
    unique_cas_count: int
    total_bom_mass_grams: float
    rohs_fail_parts: int
    rohs_exempt_parts: int
    rohs_compliant_parts: int
    rohs_expired_parts: int
    rohs_cliff_2027_jun_parts: int
    rohs_cliff_2027_dec_parts: int
    rohs_cliff_exposed_parts: int
    svhc_art33_alert_parts: int
    svhc_homog_review_parts: int
    pfas_flagged_parts: int
    claim_mismatch_parts: int
    total_alerts: int
    critical_alerts: int
    high_alerts: int
    warning_alerts: int
    custom_watchlist_count: int
    references: dict[str, str] = field(default_factory=lambda: dict(REFERENCE_METADATA))


@dataclass
class BomRollupResult:
    executive: ExecutiveRollupSummary
    files: list[ParsedDeclarationFile]
    parts: list[PartComplianceSummary]
    substances: list[ScreenedSubstanceRow]
    alerts: list[ComplianceAlert]
    warnings: list[str]


def _round2(n: float) -> float:
    return round(n, 2)


def _round4(n: float) -> float:
    return round(n, 4)


def _evaluate_exemption_list(
    exemptions: list[str],
) -> tuple[list[RohsExemptionInfo], bool, bool, str, str, RohsExemptionInfo | None]:
    if not exemptions:
        return [], False, False, "NONE", "", None

    infos: list[RohsExemptionInfo] = []
    expired_count = 0
    valid_or_unknown_count = 0
    worst_status = "NONE"
    earliest_expiry = ""

    for code in exemptions:
        info = get_rohs_exemption_info(code)
        if info is not None:
            infos.append(info)
            if info.cliff_status == "EXPIRED":
                expired_count += 1
            else:
                valid_or_unknown_count += 1
            if worst_status == "NONE" or compare_cliff_severity(info.cliff_status, worst_status) < 0:
                worst_status = info.cliff_status
            if info.expiry_date and (not earliest_expiry or info.expiry_date < earliest_expiry):
                earliest_expiry = info.expiry_date
        else:
            valid_or_unknown_count += 1
            if worst_status == "NONE":
                worst_status = "ACTIVE"

    sorted_infos = sorted(infos, key=lambda x: compare_cliff_severity(x.cliff_status, "ACTIVE"))
    primary = sorted_infos[0] if sorted_infos else None
    has_expired = expired_count > 0
    all_expired = expired_count > 0 and valid_or_unknown_count == 0
    return sorted_infos, has_expired, all_expired, worst_status, earliest_expiry, primary


def _screen_single_product(
    file_obj: ParsedDeclarationFile,
    prod: ParsedProduct,
    custom_map: dict[str, CustomWatchEntry],
) -> tuple[PartComplianceSummary, list[ScreenedSubstanceRow], list[ComplianceAlert]]:
    screened_rows: list[ScreenedSubstanceRow] = []
    alerts: list[ComplianceAlert] = []
    part_unique_cas: set[str] = set()
    part_exemptions: list[str] = []
    part_exemptions_seen: set[str] = set()
    pfas_hits: list[str] = []
    pfas_hits_seen: set[str] = set()

    has_rohs_fail = False
    has_rohs_exempt = False
    part_worst_cliff = "NONE"
    part_earliest_expiry = ""
    has_svhc_art33 = False
    has_svhc_homog = False
    max_svhc_article_ppm = 0.0
    svhc_count_over_1000 = 0
    has_pfas_fail = False
    has_pfas_watch = False
    custom_hits = 0

    # Aggregate mass per CAS across entire article for REACH Article 33 (>0.1% w/w) accuracy
    article_mass_by_cas: dict[str, float] = {}
    for s in prod.substances:
        norm_cas = normalize_cas(s.cas_number)
        if norm_cas and s.substance_mass_mg is not None:
            article_mass_by_cas[norm_cas] = (
                article_mass_by_cas.get(norm_cas, 0.0) + s.substance_mass_mg
            )
    alerted_article_svhc_cas: set[str] = set()

    for s in prod.substances:
        cas = normalize_cas(s.cas_number)
        if cas:
            part_unique_cas.add(cas)
        for ex in s.exemptions:
            if ex not in part_exemptions_seen:
                part_exemptions_seen.add(ex)
                part_exemptions.append(ex)

        (
            _infos,
            has_expired,
            all_expired,
            row_worst_cliff,
            row_earliest_expiry,
            primary_info,
        ) = _evaluate_exemption_list(s.exemptions)
        if row_worst_cliff != "NONE":
            if part_worst_cliff == "NONE" or compare_cliff_severity(row_worst_cliff, part_worst_cliff) < 0:
                part_worst_cliff = row_worst_cliff
        if row_earliest_expiry and (
            not part_earliest_expiry or row_earliest_expiry < part_earliest_expiry
        ):
            part_earliest_expiry = row_earliest_expiry

        homog_ppm = s.homogeneous_ppm
        total_cas_mass = article_mass_by_cas.get(cas) if cas else None
        if (
            total_cas_mass is not None
            and prod.effective_product_mass_mg
            and prod.effective_product_mass_mg > 0
        ):
            aggregated_article_ppm: float | None = (
                total_cas_mass / prod.effective_product_mass_mg
            ) * 1_000_000.0
        else:
            aggregated_article_ppm = s.article_ppm

        # 1. RoHS 3 (Homogeneous Material: 1,000 ppm; Cadmium: 100 ppm) + 2027 Cliff Radar
        rohs = ROHS3_BY_CAS.get(cas) if cas else None
        rohs_flag = "NONE"
        row_cliff_status = row_worst_cliff
        row_expiry_date = row_earliest_expiry
        row_directive = primary_info.directive if primary_info else ""

        if rohs is not None:
            exceeds = (homog_ppm is not None and homog_ppm > rohs.threshold_ppm) or (
                homog_ppm is None and s.above_threshold_declared is True
            )
            if exceeds:
                if s.exemptions:
                    ex_code = ", ".join(s.exemptions)
                    if all_expired:
                        rohs_flag = "ROHS_EXEMPTION_EXPIRED"
                        has_rohs_fail = True
                        exp_date = (
                            primary_info.expiry_date
                            if primary_info and primary_info.expiry_date
                            else "2026-12-11"
                        )
                        directive = primary_info.directive if primary_info else "(EU) 2025/2364"
                        ex_note = (
                            f"ROHS_EXEMPTION_EXPIRED — {primary_info.code} expired {exp_date} "
                            f"under {directive}: {primary_info.status}"
                            if primary_info is not None
                            else f"ROHS_EXEMPTION_EXPIRED — Declared exemption {ex_code} is expired under EU RoHS Annex III."
                        )
                        action = (
                            primary_info.replacement_hint
                            if primary_info and primary_info.replacement_hint
                            else "BLOCK EU DoC acceptance until supplier re-declares valid sub-entry (e.g., 6(a)-I / 6(a)-II) or Pb-free alternate."
                        )
                        alerts.append(
                            ComplianceAlert(
                                severity="CRITICAL",
                                finding_code="ROHS_EXEMPTION_EXPIRED",
                                rule_engine="RoHS 3",
                                file_name=file_obj.file_name,
                                supplier_name=file_obj.metadata.supplier_name,
                                part_number=prod.part_number,
                                part_name=prod.part_name,
                                material_name=s.material_name,
                                substance_name=s.substance_name or rohs.name,
                                cas_number=cas,
                                threshold_ppm=rohs.threshold_ppm,
                                measured_ppm=_round2(homog_ppm) if homog_ppm is not None else None,
                                scope="Homogeneous Material",
                                exemption_code=ex_code,
                                exemption_expiry_date=exp_date,
                                exemption_cliff_status="EXPIRED",
                                exemption_directive=directive,
                                exemption_note=ex_note,
                                recommended_action=action,
                            )
                        )
                    else:
                        rohs_flag = "ROHS_EXEMPT"
                        has_rohs_exempt = True
                        cliff = "ACTIVE" if row_worst_cliff == "NONE" else row_worst_cliff
                        if has_expired:
                            finding_code = "ROHS_EXEMPTION_EXPIRED"
                            severity = "HIGH"
                        elif cliff == "EXPIRING_2027_06_30":
                            finding_code = "ROHS_CLIFF_2027_06_30"
                            severity = "WARNING"
                        elif cliff == "EXPIRING_2027_12_31":
                            finding_code = "ROHS_CLIFF_2027_12_31"
                            severity = "WARNING"
                        else:
                            finding_code = "ROHS_EXEMPT"
                            severity = "WARNING"

                        exp_display = (
                            primary_info.expiry_date
                            if primary_info and primary_info.expiry_date
                            else ""
                        )
                        dir_display = (
                            primary_info.directive if primary_info else "2011/65/EU Annex III"
                        )
                        ex_note = (
                            f"{primary_info.scope} ({primary_info.status})"
                            if primary_info is not None
                            else "Supplier-claimed RoHS exemption — verify EU Annex III validity."
                        )
                        if has_expired:
                            action = (
                                f"Remove expired legacy exemption ({primary_info.code if primary_info else ex_code}) "
                                "and retain only valid sub-entry in supplier FMD."
                            )
                        elif cliff == "EXPIRING_2027_06_30":
                            hint = (
                                primary_info.replacement_hint
                                if primary_info and primary_info.replacement_hint
                                else f"Verify Art. 5(5) renewal or qualify Pb-free replacement before {exp_display}."
                            )
                            action = f"2027-06-30 CLIFF ({dir_display}): {hint}"
                        elif cliff == "EXPIRING_2027_12_31":
                            action = (
                                f"Track 2027-12-31 expiry ({dir_display}) in EN IEC 63000 "
                                "Technical File and schedule Q3 2027 renewal audit."
                            )
                        else:
                            action = (
                                f"Verify EU RoHS Annex III exemption {ex_code} renewal status "
                                "and retain declaration in Technical File."
                            )

                        alerts.append(
                            ComplianceAlert(
                                severity=severity,
                                finding_code=finding_code,
                                rule_engine="RoHS 3",
                                file_name=file_obj.file_name,
                                supplier_name=file_obj.metadata.supplier_name,
                                part_number=prod.part_number,
                                part_name=prod.part_name,
                                material_name=s.material_name,
                                substance_name=s.substance_name or rohs.name,
                                cas_number=cas,
                                threshold_ppm=rohs.threshold_ppm,
                                measured_ppm=_round2(homog_ppm) if homog_ppm is not None else None,
                                scope="Homogeneous Material",
                                exemption_code=ex_code,
                                exemption_expiry_date=exp_display,
                                exemption_cliff_status=cliff,
                                exemption_directive=dir_display,
                                exemption_note=ex_note,
                                recommended_action=action,
                            )
                        )
                else:
                    rohs_flag = "ROHS_FAIL"
                    has_rohs_fail = True
                    row_cliff_status = "NONE"
                    row_expiry_date = ""
                    row_directive = ""
                    alerts.append(
                        ComplianceAlert(
                            severity="CRITICAL",
                            finding_code="ROHS_FAIL",
                            rule_engine="RoHS 3",
                            file_name=file_obj.file_name,
                            supplier_name=file_obj.metadata.supplier_name,
                            part_number=prod.part_number,
                            part_name=prod.part_name,
                            material_name=s.material_name,
                            substance_name=s.substance_name or rohs.name,
                            cas_number=cas,
                            threshold_ppm=rohs.threshold_ppm,
                            measured_ppm=_round2(homog_ppm) if homog_ppm is not None else None,
                            scope="Homogeneous Material",
                            exemption_code="NONE",
                            exemption_expiry_date="",
                            exemption_cliff_status="",
                            exemption_directive="",
                            exemption_note=(
                                f"Exceeds {rohs.group} limit ({rohs.threshold_ppm:,.0f} ppm) "
                                "with NO Annex III exemption declared."
                            ),
                            recommended_action=(
                                "BLOCK EU shipment or request corrected FMD / Annex III exemption / "
                                "alternate RoHS-compliant part."
                            ),
                        )
                    )
            else:
                rohs_flag = "ROHS_TRACE_OK"

        # 2. ECHA REACH SVHC Candidate List (>0.1% w/w = >1,000 ppm)
        svhc = SVHC_BY_CAS.get(cas) if cas else None
        svhc_flag = "NONE"
        if svhc is not None:
            art_over = (
                aggregated_article_ppm is not None and aggregated_article_ppm > svhc.threshold_ppm
            ) or (aggregated_article_ppm is None and s.above_threshold_declared is True)
            homog_over = homog_ppm is not None and homog_ppm > svhc.threshold_ppm

            if aggregated_article_ppm is not None and aggregated_article_ppm > max_svhc_article_ppm:
                max_svhc_article_ppm = aggregated_article_ppm

            if art_over:
                svhc_flag = "SVHC_ART33_ALERT"
                has_svhc_art33 = True
                if cas not in alerted_article_svhc_cas:
                    alerted_article_svhc_cas.add(cas)
                    svhc_count_over_1000 += 1
                    alerts.append(
                        ComplianceAlert(
                            severity="HIGH",
                            finding_code="SVHC_ART33_ALERT",
                            rule_engine="REACH SVHC (Art. 33)",
                            file_name=file_obj.file_name,
                            supplier_name=file_obj.metadata.supplier_name,
                            part_number=prod.part_number,
                            part_name=prod.part_name,
                            material_name=s.material_name,
                            substance_name=svhc.name,
                            cas_number=cas,
                            threshold_ppm=svhc.threshold_ppm,
                            measured_ppm=(
                                _round2(aggregated_article_ppm)
                                if aggregated_article_ppm is not None
                                else None
                            ),
                            scope="Article / Product",
                            exemption_code=", ".join(s.exemptions)
                            or "N/A (REACH has no RoHS exemption)",
                            exemption_expiry_date="",
                            exemption_cliff_status="",
                            exemption_directive="",
                            exemption_note=(
                                f"Added {svhc.added_date} — {svhc.reason}. "
                                "Note: RoHS exemptions do NOT exempt REACH Art. 33 / SCIP reporting!"
                            ),
                            recommended_action=(
                                "Mandatory EU REACH Article 33 customer notification & ECHA SCIP "
                                "database submission (Safe Use Instructions required)."
                            ),
                        )
                    )
            elif homog_over:
                svhc_flag = "SVHC_HOMOG_REVIEW"
                has_svhc_homog = True
                art_display = (
                    f"{_round2(aggregated_article_ppm)}"
                    if aggregated_article_ppm is not None
                    else "N/A"
                )
                alerts.append(
                    ComplianceAlert(
                        severity="WARNING",
                        finding_code="SVHC_HOMOG_REVIEW",
                        rule_engine="REACH SVHC (Homog. Review)",
                        file_name=file_obj.file_name,
                        supplier_name=file_obj.metadata.supplier_name,
                        part_number=prod.part_number,
                        part_name=prod.part_name,
                        material_name=s.material_name,
                        substance_name=svhc.name,
                        cas_number=cas,
                        threshold_ppm=svhc.threshold_ppm,
                        measured_ppm=_round2(homog_ppm) if homog_ppm is not None else None,
                        scope="Homogeneous Material",
                        exemption_code=", ".join(s.exemptions) or "—",
                        exemption_expiry_date="",
                        exemption_cliff_status="",
                        exemption_directive="",
                        exemption_note=(
                            f"Exceeds 1,000 ppm in material '{s.material_name}', though diluted to "
                            f"{art_display} ppm across whole component. Check CJEU C-106/14 sub-article boundary!"
                        ),
                        recommended_action=(
                            "Verify whether this sub-component constitutes a distinct 'article' "
                            "under REACH (Once an Article, Always an Article)."
                        ),
                    )
                )
            else:
                svhc_flag = "SVHC_TRACE_OK"

        # 3. EU PFAS & EU POPs
        pfas = PFAS_POPS_BY_CAS.get(cas) if cas else None
        pfas_flag = "NONE"
        if pfas is not None:
            check_ppm = homog_ppm if homog_ppm is not None else aggregated_article_ppm
            exceeds = (check_ppm is not None and check_ppm > pfas.threshold_ppm) or (
                check_ppm is None and s.above_threshold_declared is not False
            )
            if exceeds:
                hit_label = f"{pfas.name} ({cas})"
                if hit_label not in pfas_hits_seen:
                    pfas_hits_seen.add(hit_label)
                    pfas_hits.append(hit_label)
                if pfas.category == "EU_PFAS_FLUOROPOLYMER":
                    pfas_flag = "PFAS_FLUOROPOLYMER"
                    has_pfas_watch = True
                    alerts.append(
                        ComplianceAlert(
                            severity="WARNING",
                            finding_code="PFAS_FLUOROPOLYMER",
                            rule_engine="EU PFAS / POPs",
                            file_name=file_obj.file_name,
                            supplier_name=file_obj.metadata.supplier_name,
                            part_number=prod.part_number,
                            part_name=prod.part_name,
                            material_name=s.material_name,
                            substance_name=pfas.name,
                            cas_number=cas,
                            threshold_ppm=pfas.threshold_ppm,
                            measured_ppm=_round2(check_ppm) if check_ppm is not None else None,
                            scope="Homogeneous Material",
                            exemption_code="Watchlist",
                            exemption_expiry_date="",
                            exemption_cliff_status="",
                            exemption_directive="",
                            exemption_note=f"{pfas.regulation}: {pfas.note}",
                            recommended_action=(
                                "Log fluoropolymer mass for US EPA TSCA 8(a)(7) PFAS reporting & "
                                "EU Universal PFAS derogation tracking."
                            ),
                        )
                    )
                else:
                    pfas_flag = "PFAS_POPS_EXCEED"
                    has_pfas_fail = True
                    alerts.append(
                        ComplianceAlert(
                            severity="CRITICAL",
                            finding_code="PFAS_POPS_EXCEED",
                            rule_engine="EU PFAS / POPs",
                            file_name=file_obj.file_name,
                            supplier_name=file_obj.metadata.supplier_name,
                            part_number=prod.part_number,
                            part_name=prod.part_name,
                            material_name=s.material_name,
                            substance_name=pfas.name,
                            cas_number=cas,
                            threshold_ppm=pfas.threshold_ppm,
                            measured_ppm=_round2(check_ppm) if check_ppm is not None else None,
                            scope="Homogeneous Material",
                            exemption_code="Restricted",
                            exemption_expiry_date="",
                            exemption_cliff_status="",
                            exemption_directive="",
                            exemption_note=f"{pfas.regulation}: {pfas.note}",
                            recommended_action=(
                                "Immediate supplier inquiry — exceeds EU POPs / REACH Annex XVII "
                                "PFAS restriction limit."
                            ),
                        )
                    )
            else:
                pfas_flag = "PFAS_TRACE_OK"

        # 4. Custom OEM RSL / SVHC CSV Watchlist
        custom = custom_map.get(cas) if cas else None
        custom_flag = ""
        if custom is not None:
            check_ppm = homog_ppm if homog_ppm is not None else aggregated_article_ppm
            exceeds = check_ppm is None or check_ppm > custom.threshold_ppm
            if exceeds:
                custom_hits += 1
                custom_flag = f"{custom.list_name} (>{custom.threshold_ppm:g} ppm)"
                alerts.append(
                    ComplianceAlert(
                        severity="HIGH",
                        finding_code="CUSTOM_RSL",
                        rule_engine="Custom RSL",
                        file_name=file_obj.file_name,
                        supplier_name=file_obj.metadata.supplier_name,
                        part_number=prod.part_number,
                        part_name=prod.part_name,
                        material_name=s.material_name,
                        substance_name=custom.name or s.substance_name,
                        cas_number=cas,
                        threshold_ppm=custom.threshold_ppm,
                        measured_ppm=_round2(check_ppm) if check_ppm is not None else None,
                        scope="Homogeneous Material",
                        exemption_code=", ".join(s.exemptions) or "—",
                        exemption_expiry_date="",
                        exemption_cliff_status="",
                        exemption_directive="",
                        exemption_note=custom.notes
                        or f"Matched custom uploaded watchlist '{custom.list_name}'.",
                        recommended_action=(
                            f"Review against internal OEM RSL policy '{custom.list_name}'."
                        ),
                    )
                )

        screened_rows.append(
            ScreenedSubstanceRow(
                file_name=file_obj.file_name,
                standard=file_obj.metadata.standard,
                supplier_name=file_obj.metadata.supplier_name,
                effective_date=file_obj.metadata.effective_date,
                part_number=prod.part_number,
                part_name=prod.part_name,
                sub_item_path=s.sub_item_path,
                material_name=s.material_name,
                material_class=s.material_class,
                material_mass_mg=s.material_mass_mg,
                substance_category=s.substance_category,
                substance_name=s.substance_name,
                cas_number=cas,
                raw_amount_value=s.raw_amount_value,
                raw_amount_unit=s.raw_amount_unit,
                substance_mass_mg=s.substance_mass_mg,
                homogeneous_ppm=s.homogeneous_ppm,
                homogeneous_wt_pct=s.homogeneous_wt_pct,
                article_ppm=s.article_ppm,
                article_wt_pct=s.article_wt_pct,
                exemptions=list(s.exemptions),
                above_threshold_declared=s.above_threshold_declared,
                notes=s.notes,
                rohs_flag=rohs_flag,
                rohs_group=rohs.group if rohs else "",
                rohs_threshold_ppm=rohs.threshold_ppm if rohs else None,
                rohs_cliff_status=row_cliff_status,
                rohs_expiry_date=row_expiry_date,
                rohs_directive=row_directive,
                svhc_flag=svhc_flag,
                svhc_name=svhc.name if svhc else "",
                svhc_added_date=svhc.added_date if svhc else "",
                pfas_flag=pfas_flag,
                pfas_regulation=pfas.regulation if pfas else "",
                custom_flag=custom_flag,
            )
        )

    rohs_status = "FAIL" if has_rohs_fail else ("EXEMPT" if has_rohs_exempt else "COMPLIANT")
    svhc_status = (
        "ART33_ALERT" if has_svhc_art33 else ("HOMOG_REVIEW" if has_svhc_homog else "CLEAR")
    )
    pfas_status = (
        "RESTRICTED_FAIL"
        if has_pfas_fail
        else ("FLUOROPOLYMER_WATCH" if has_pfas_watch else "CLEAR")
    )

    # Supplier Claim vs. Measured Chemistry Mismatch
    claim_lower = file_obj.metadata.rohs_claim.lower()
    claimed_clean_no_exempt = (
        "compliant" in claim_lower and "non" not in claim_lower and "exempt" not in claim_lower
    )
    claim_mismatch = (claimed_clean_no_exempt and rohs_status in {"FAIL", "EXEMPT"}) or (
        "compliant" in claim_lower and "non" not in claim_lower and rohs_status == "FAIL"
    )
    if claim_mismatch:
        alerts.append(
            ComplianceAlert(
                severity="HIGH",
                finding_code="CLAIM_MISMATCH",
                rule_engine="Claim Mismatch",
                file_name=file_obj.file_name,
                supplier_name=file_obj.metadata.supplier_name,
                part_number=prod.part_number,
                part_name=prod.part_name,
                material_name="Declaration Header vs. FMD Chemistry",
                substance_name="RoHS Compliance Claim Discrepancy",
                cas_number="—",
                threshold_ppm=None,
                measured_ppm=None,
                scope="Declaration",
                exemption_code=", ".join(part_exemptions) or "NONE",
                exemption_expiry_date=part_earliest_expiry,
                exemption_cliff_status="" if part_worst_cliff == "NONE" else part_worst_cliff,
                exemption_directive="",
                exemption_note=(
                    f"Supplier declared '{file_obj.metadata.rohs_claim}', but measured FMD "
                    f"chemistry evaluated as RoHS {rohs_status}"
                    f"{' (expired Annex III exemption)' if part_worst_cliff == 'EXPIRED' else ''}."
                ),
                recommended_action=(
                    "Audit discrepancy with supplier compliance contact before accepting certificate."
                ),
            )
        )

    if (
        rohs_status == "FAIL"
        or part_worst_cliff == "EXPIRED"
        or pfas_status == "RESTRICTED_FAIL"
        or svhc_status == "ART33_ALERT"
        or claim_mismatch
        or custom_hits > 0
    ):
        overall_verdict = "ACTION_REQUIRED"
    elif rohs_status == "EXEMPT":
        overall_verdict = "EXEMPT_AUDIT"
    elif svhc_status == "HOMOG_REVIEW" or pfas_status == "FLUOROPOLYMER_WATCH":
        overall_verdict = "WATCHLIST_REVIEW"
    else:
        overall_verdict = "COMPLIANT"

    summary = PartComplianceSummary(
        file_name=file_obj.file_name,
        sha256=file_obj.sha256,
        standard=file_obj.metadata.standard,
        supplier_name=file_obj.metadata.supplier_name,
        effective_date=file_obj.metadata.effective_date,
        part_number=prod.part_number,
        part_name=prod.part_name,
        declared_mass_mg=(
            _round4(prod.declared_product_mass_mg)
            if prod.declared_product_mass_mg is not None
            else None
        ),
        effective_mass_mg=(
            _round4(prod.effective_product_mass_mg)
            if prod.effective_product_mass_mg is not None
            else None
        ),
        material_count=prod.material_count,
        substance_count=len(prod.substances),
        unique_cas_count=len(part_unique_cas),
        rohs_status=rohs_status,
        rohs_exemptions=part_exemptions,
        rohs_cliff_status=part_worst_cliff,
        earliest_exemption_expiry=part_earliest_expiry,
        svhc_status=svhc_status,
        max_svhc_article_ppm=_round2(max_svhc_article_ppm),
        svhc_count_over_1000=svhc_count_over_1000,
        pfas_status=pfas_status,
        pfas_hits=pfas_hits,
        custom_hits=custom_hits,
        supplier_rohs_claim=file_obj.metadata.rohs_claim or "Not Stated",
        claim_mismatch=claim_mismatch,
        overall_verdict=overall_verdict,
    )
    return summary, screened_rows, alerts


def screen_bom_declarations(
    files: list[ParsedDeclarationFile],
    *,
    custom_watchlist: list[CustomWatchEntry] | None = None,
    bom_quantities: dict[str, int] | None = None,
) -> BomRollupResult:
    """Screen a batch of parsed material declarations against RoHS 3, 2027 Cliff, SVHC, PFAS/POPs, and RSL."""
    custom_map: dict[str, CustomWatchEntry] = {}
    for entry in custom_watchlist or []:
        cas = normalize_cas(entry.cas)
        if cas:
            custom_map[cas] = CustomWatchEntry(
                cas=cas,
                name=entry.name,
                list_name=entry.list_name,
                threshold_ppm=entry.threshold_ppm,
                notes=entry.notes,
            )

    all_parts: list[PartComplianceSummary] = []
    all_substances: list[ScreenedSubstanceRow] = []
    all_alerts: list[ComplianceAlert] = []
    all_warnings: list[str] = []
    global_unique_cas: set[str] = set()
    standards_breakdown: dict[str, int] = {}

    total_materials = 0
    total_bom_mass_mg = 0.0

    for file_obj in files:
        std = file_obj.metadata.standard
        standards_breakdown[std] = standards_breakdown.get(std, 0) + 1
        for w in file_obj.warnings:
            all_warnings.append(f"{file_obj.file_name}: {w}")

        for prod in file_obj.products:
            part_summary, part_subs, part_alerts = _screen_single_product(
                file_obj, prod, custom_map
            )
            all_parts.append(part_summary)
            all_substances.extend(part_subs)
            all_alerts.extend(part_alerts)
            total_materials += prod.material_count

            qty = max(1, (bom_quantities or {}).get(prod.part_number, 1))
            if prod.effective_product_mass_mg is not None:
                total_bom_mass_mg += prod.effective_product_mass_mg * qty
            for s in prod.substances:
                if s.cas_number:
                    global_unique_cas.add(s.cas_number)

    all_alerts.sort(
        key=lambda a: (_SEVERITY_ORDER.get(a.severity, 99), a.part_number, a.cas_number)
    )

    rohs_expired_parts = sum(1 for p in all_parts if p.rohs_cliff_status == "EXPIRED")
    rohs_cliff_2027_jun_parts = sum(
        1 for p in all_parts if p.rohs_cliff_status == "EXPIRING_2027_06_30"
    )
    rohs_cliff_2027_dec_parts = sum(
        1 for p in all_parts if p.rohs_cliff_status == "EXPIRING_2027_12_31"
    )
    rohs_cliff_exposed_parts = (
        rohs_expired_parts + rohs_cliff_2027_jun_parts + rohs_cliff_2027_dec_parts
    )

    executive = ExecutiveRollupSummary(
        generated_at_iso=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        total_files=len(files),
        standards_breakdown=standards_breakdown,
        total_parts=len(all_parts),
        total_materials=total_materials,
        total_substance_rows=len(all_substances),
        unique_cas_count=len(global_unique_cas),
        total_bom_mass_grams=_round4(total_bom_mass_mg / 1000.0),
        rohs_fail_parts=sum(1 for p in all_parts if p.rohs_status == "FAIL"),
        rohs_exempt_parts=sum(1 for p in all_parts if p.rohs_status == "EXEMPT"),
        rohs_compliant_parts=sum(1 for p in all_parts if p.rohs_status == "COMPLIANT"),
        rohs_expired_parts=rohs_expired_parts,
        rohs_cliff_2027_jun_parts=rohs_cliff_2027_jun_parts,
        rohs_cliff_2027_dec_parts=rohs_cliff_2027_dec_parts,
        rohs_cliff_exposed_parts=rohs_cliff_exposed_parts,
        svhc_art33_alert_parts=sum(1 for p in all_parts if p.svhc_status == "ART33_ALERT"),
        svhc_homog_review_parts=sum(1 for p in all_parts if p.svhc_status == "HOMOG_REVIEW"),
        pfas_flagged_parts=sum(1 for p in all_parts if p.pfas_status != "CLEAR"),
        claim_mismatch_parts=sum(1 for p in all_parts if p.claim_mismatch),
        total_alerts=len(all_alerts),
        critical_alerts=sum(1 for a in all_alerts if a.severity == "CRITICAL"),
        high_alerts=sum(1 for a in all_alerts if a.severity == "HIGH"),
        warning_alerts=sum(1 for a in all_alerts if a.severity == "WARNING"),
        custom_watchlist_count=len(custom_map),
        references=dict(REFERENCE_METADATA),
    )

    return BomRollupResult(
        executive=executive,
        files=files,
        parts=all_parts,
        substances=all_substances,
        alerts=all_alerts,
        warnings=all_warnings,
    )

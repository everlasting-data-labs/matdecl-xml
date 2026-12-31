"""Curated Hardware Compliance Substance Reference Engine.

Aligned with BomXML Rollup (`https://bomxml.cuhuuhoang.com`):
- RoHS 3 (Directive 2011/65/EU + EU 2015/863): 10 restricted substance groups
  (1,000 ppm / 0.1 wt% per homogeneous material; 100 ppm / 0.01 wt% for Cadmium)
  plus 16 common Annex III exemptions.
- ECHA REACH SVHC Candidate List (253 entries as of Feb 4, 2026): curated electronics,
  electromechanical, polymer, glass, battery, and industrial CAS index
  (0.1 wt% / 1,000 ppm Article 33 & ECHA SCIP threshold).
- EU PFAS & EU POPs (Reg. EU 2019/1021 + REACH Annex XVII PFHxA EU 2024/2462 +
  ECHA Universal PFAS proposal fluoropolymer watchlist).
- Custom OEM RSL / SVHC CSV parser for internal compliance watchlists.

Clean-room public regulatory reference data — zero proprietary/copyrighted schemas.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import math
import re


@dataclass(frozen=True)
class RohsEntry:
    cas: str
    name: str
    group: str
    threshold_ppm: float
    regulation: str


@dataclass(frozen=True)
class SvhcEntry:
    cas: str
    ec: str
    name: str
    added_date: str
    reason: str
    threshold_ppm: float = 1000.0


@dataclass(frozen=True)
class PfasPopsEntry:
    cas: str
    name: str
    category: str  # EU_PFAS_RESTRICTED | EU_PFAS_FLUOROPOLYMER | EU_POPS
    threshold_ppm: float
    regulation: str
    note: str


@dataclass(frozen=True)
class CustomWatchEntry:
    cas: str
    name: str
    list_name: str
    threshold_ppm: float
    notes: str


@dataclass(frozen=True)
class RohsExemptionInfo:
    code: str
    scope: str
    status: str
    expiry_date: str | None = None
    directive: str = "2011/65/EU Annex III"
    cliff_status: str = "ACTIVE"  # EXPIRED | EXPIRING_2027_06_30 | EXPIRING_2027_12_31 | ACTIVE
    replacement_hint: str = ""


REFERENCE_METADATA: dict[str, str] = {
    "rohs_version": "EU RoHS 3 (2011/65/EU + 2015/863 + (EU) 2025/2364, 2025/1802, 2025/2363)",
    "svhc_version": "ECHA REACH Candidate List (253 entries, Feb 4, 2026)",
    "pfas_version": (
        "EU POPs 2019/1021 + REACH Annex XVII PFHxA (EU 2024/2462) + ECHA PFAS Watchlist"
    ),
}

_CAS_PREFIX_RE = re.compile(r"^cas\s*[:#-]?\s*", re.IGNORECASE)
_CAS_DASH_RE = re.compile(r"[–—−]")
_CAS_PARTS_RE = re.compile(r"^0*(\d{2,7})-(\d{2})-(\d)$")
_CAS_EXACT_RE = re.compile(r"^(\d{2,7})-(\d{2})-(\d)$")

_EX_ROHS_PREFIX_RE = re.compile(
    r"^(?:eu\s*)?rohs(?:\s*3|\s*2)?\s*(?:annex\s*iii)?\s*[:#-]?\s*", re.IGNORECASE
)
_EX_WORD_PREFIX_RE = re.compile(r"^exemption\s*[:#-]?\s*", re.IGNORECASE)
_EX_PAREN_ROMAN_RE = re.compile(r"^(\d+)\(([a-z])\s*-\s*([IVX]+)\)$", re.IGNORECASE)
_EX_COMPACT_RE = re.compile(r"^(\d+)([a-z])(?:\s*-\s*([IVX]+))?$", re.IGNORECASE)
_EX_STD_RE = re.compile(r"^(\d+)\(([a-z])\)(?:\s*-\s*([ivx]+))?$", re.IGNORECASE)

_CLIFF_PRIORITY: dict[str, int] = {
    "EXPIRED": 0,
    "EXPIRING_2027_06_30": 1,
    "EXPIRING_2027_12_31": 2,
    "ACTIVE": 3,
}


def compare_cliff_severity(a: str, b: str) -> int:
    """Compare RoHS cliff urgency (negative means `a` is more urgent than `b`)."""
    return _CLIFF_PRIORITY.get(a, 99) - _CLIFF_PRIORITY.get(b, 99)


def get_rohs_exemption_info(raw_code: str | None) -> RohsExemptionInfo | None:
    """Return normalized RoHS Annex III exemption metadata including 2026-2027 cliff status."""
    norm = normalize_exemption_code(raw_code)
    return ROHS_EXEMPTIONS.get(norm)


def normalize_cas(raw: str | None) -> str:
    """Normalize CAS strings like 'CAS 007439-92-1' or '7439–92–1' -> '7439-92-1'."""
    if not raw:
        return ""
    cleaned = _CAS_PREFIX_RE.sub("", raw.strip())
    cleaned = _CAS_DASH_RE.sub("-", cleaned)
    cleaned = re.sub(r"\s+", "", cleaned)
    m = _CAS_PARTS_RE.match(cleaned)
    if not m:
        return cleaned
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def is_valid_cas_number(raw: str | None) -> bool:
    """Validate standard CAS Registry Number syntax and check digit."""
    cas = normalize_cas(raw)
    m = _CAS_EXACT_RE.match(cas)
    if not m:
        return False
    digits = list(reversed(m.group(1) + m.group(2)))
    total = sum(int(d) * (idx + 1) for idx, d in enumerate(digits))
    return (total % 10) == int(m.group(3))


def normalize_exemption_code(raw: str | None) -> str:
    """Normalize RoHS Annex III codes: '7(c-I)' -> '7(c)-I', '6c' -> '6(c)', 'EU RoHS 7(a)' -> '7(a)'."""
    if not raw:
        return ""
    s = _EX_ROHS_PREFIX_RE.sub("", raw.strip())
    s = _EX_WORD_PREFIX_RE.sub("", s).strip()

    m = _EX_PAREN_ROMAN_RE.match(s)
    if m:
        return f"{m.group(1)}({m.group(2).lower()})-{m.group(3).upper()}"

    m = _EX_COMPACT_RE.match(s)
    if m:
        if m.group(3):
            return f"{m.group(1)}({m.group(2).lower()})-{m.group(3).upper()}"
        return f"{m.group(1)}({m.group(2).lower()})"

    m = _EX_STD_RE.match(s)
    if m:
        if m.group(3):
            return f"{m.group(1)}({m.group(2).lower()})-{m.group(3).upper()}"
        return f"{m.group(1)}({m.group(2).lower()})"

    return s


ROHS_EXEMPTIONS: dict[str, RohsExemptionInfo] = {
    # --- Series 6: Lead in Steel, Aluminium & Copper Alloys — Delegated Directive (EU) 2025/2364 ---
    "6(a)": RohsExemptionInfo(
        code="6(a)",
        scope="Legacy broad entry: Lead as an alloying element in steel for machining purposes & galvanized steel (<=0.35% Pb)",
        status="EXPIRED 2026-12-11 under (EU) 2025/2364 — invalid broad citation; remap immediately to 6(a)-I or 6(a)-II",
        expiry_date="2026-12-11",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRED",
        replacement_hint="Remap to 6(a)-I (machining steel <=0.35% Pb) or 6(a)-II (batch hot-dip galvanized steel <=0.2% Pb), valid until 2027-06-30.",
    ),
    "6(a)-I": RohsExemptionInfo(
        code="6(a)-I",
        scope="Lead as an alloying element in steel for machining purposes containing up to 0.35% lead by weight",
        status="Expires 2027-06-30 (all categories) under (EU) 2025/2364 — track Art. 5(5) renewal or lead-free steel qualification",
        expiry_date="2027-06-30",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Confirm supplier lead-free steel PCN or monitor EU Commission Art. 5(5) renewal status before 2027-06-30.",
    ),
    "6(a)-II": RohsExemptionInfo(
        code="6(a)-II",
        scope="Lead as an alloying element in batch hot-dip galvanized steel components containing up to 0.2% lead by weight",
        status="Expires 2027-06-30 (all categories) under (EU) 2025/2364 — confirm Art. 5(5) renewal or alternate finish",
        expiry_date="2027-06-30",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Verify hot-dip galvanized steel compliance timeline before the 2027-06-30 cliff.",
    ),
    "6(b)": RohsExemptionInfo(
        code="6(b)",
        scope="Legacy broad entry: Lead as an alloying element in aluminium (<=0.4% Pb)",
        status="Superseded / expires 2027-06-11 under (EU) 2025/2364 — remap to 6(b)-I, 6(b)-II, or 6(b)-III",
        expiry_date="2027-06-11",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Remap legacy 6(b) to exact sub-entry 6(b)-I (recycled scrap), 6(b)-II (machining Al), or 6(b)-III (casting alloys <=0.3% Pb).",
    ),
    "6(b)-I": RohsExemptionInfo(
        code="6(b)-I",
        scope="Lead in aluminium from lead-bearing aluminium scrap recycling (<=0.4% Pb)",
        status="Expires 2026-12-11 (Cat. 1-7, 10) / 2027-06-30 (Cat. 9 ind., 11) under (EU) 2025/2364 — verify EEE category & 6(b)-III migration",
        expiry_date="2027-06-30",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Check EEE category (expired 2026-12-11 for Cat. 1-7/10); transition casting alloys to 6(b)-III (<=0.3% Pb).",
    ),
    "6(b)-II": RohsExemptionInfo(
        code="6(b)-II",
        scope="Lead in aluminium for machining purposes (<=0.4% Pb)",
        status="Expires 2027-06-11 (Cat. 1-7, 10) / 2027-06-30 (Cat. 9 ind., 11) under (EU) 2025/2364",
        expiry_date="2027-06-11",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Qualify lead-free machining aluminium alloys ahead of June 2027 expiry.",
    ),
    "6(b)-III": RohsExemptionInfo(
        code="6(b)-III",
        scope="Lead in aluminium casting alloys (<=0.3% Pb) stemming from lead-bearing aluminium scrap recycling",
        status="Expires 2027-06-30 under (EU) 2025/2364",
        expiry_date="2027-06-30",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Track 2027-06-30 expiry and child mouthing restriction for consumer EEE.",
    ),
    "6(c)": RohsExemptionInfo(
        code="6(c)",
        scope="Copper alloy containing up to 4% lead by weight (brass terminals, connectors, contacts)",
        status="June 30, 2027 cliff under (EU) 2025/2364 — high-volume brass alloy; confirm Art. 5(5) renewal or lead-free brass PCN",
        expiry_date="2027-06-30",
        directive="(EU) 2025/2364",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Request supplier 2027-06-30 roadmap / lead-free copper alloy alternate and verify REACH Art. 33 SCIP reporting (>0.1% Pb).",
    ),
    # --- Series 7(a): High-Melting-Temperature Solders (>=85% Pb) — Delegated Directive (EU) 2025/1802 ---
    "7(a)": RohsExemptionInfo(
        code="7(a)",
        scope="Broad legacy entry: Lead in high melting temperature type solders (>=85% Pb by weight, e.g., die-attach)",
        status="June 30, 2027 cliff under (EU) 2025/1802 — broad 7(a) splits into narrow sub-entries 7(a)-I through 7(a)-VII (valid to 2027-12-31)",
        expiry_date="2027-06-30",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Request supplier remapping from broad 7(a) to exact application sub-entry 7(a)-I..VII (valid until 2027-12-31).",
    ),
    "7(a)-I": RohsExemptionInfo(
        code="7(a)-I",
        scope="High melting temperature solders (>=85% Pb) for internal semiconductor die-attach interconnections",
        status="Narrow sub-entry under (EU) 2025/1802 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(a)-II": RohsExemptionInfo(
        code="7(a)-II",
        scope="High melting temperature solders (>=85% Pb) for integral connections in power semiconductor assemblies",
        status="Narrow sub-entry under (EU) 2025/1802 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(a)-III": RohsExemptionInfo(
        code="7(a)-III",
        scope="High melting temperature solders (>=85% Pb) for first-level hermetic / ceramic-metal solder joints",
        status="Narrow sub-entry under (EU) 2025/1802 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(a)-IV": RohsExemptionInfo(
        code="7(a)-IV",
        scope="High melting temperature solders (>=85% Pb) for high-voltage / high-current power modules & assemblies",
        status="Narrow sub-entry under (EU) 2025/1802 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(a)-V": RohsExemptionInfo(
        code="7(a)-V",
        scope="High melting temperature solders (>=85% Pb) for high-reliability sensors, transducers & thermal junctions",
        status="Narrow sub-entry under (EU) 2025/1802 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(a)-VI": RohsExemptionInfo(
        code="7(a)-VI",
        scope="High melting temperature solders (>=85% Pb) for high-temperature discrete component & lamp terminations",
        status="Narrow sub-entry under (EU) 2025/1802 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(a)-VII": RohsExemptionInfo(
        code="7(a)-VII",
        scope="High melting temperature solders (>=85% Pb) for specialized high-melting assemblies defined in (EU) 2025/1802",
        status="Narrow sub-entry under (EU) 2025/1802 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/1802",
        cliff_status="EXPIRING_2027_12_31",
    ),
    # --- Series 7(c): Lead in Glass & Ceramic Components — Delegated Directive (EU) 2025/2363 ---
    "7(c)-I": RohsExemptionInfo(
        code="7(c)-I",
        scope="Electrical & electronic components containing lead in glass or ceramic other than dielectric ceramic in capacitors (e.g., thick-film resistors, glass seals, piezo devices)",
        status="June 30, 2027 cliff under (EU) 2025/2363 — broad 7(c)-I phases into narrow sub-entries 7(c)-V (glass) & 7(c)-VI (functional ceramics) valid to 2027-12-31",
        expiry_date="2027-06-30",
        directive="(EU) 2025/2363",
        cliff_status="EXPIRING_2027_06_30",
        replacement_hint="Request updated supplier FMD remapping 7(c)-I to 7(c)-V (glass/glass-matrix) or 7(c)-VI (PZT/PTC ceramics), valid until 2027-12-31.",
    ),
    "7(c)-II": RohsExemptionInfo(
        code="7(c)-II",
        scope="Lead in dielectric ceramic in capacitors for rated voltage >=125V AC or >=250V DC",
        status="Renewed until 2027-12-31 under (EU) 2025/2363",
        expiry_date="2027-12-31",
        directive="(EU) 2025/2363",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(c)-IV": RohsExemptionInfo(
        code="7(c)-IV",
        scope="Lead in PZT-based dielectric ceramic materials for capacitors in integrated circuits / discrete semiconductors",
        status="Annex III — Expired for Cat. 1-7/10; confirm Cat. 8/9/11 scope",
        expiry_date=None,
        directive="2011/65/EU Annex III",
        cliff_status="ACTIVE",
    ),
    "7(c)-V": RohsExemptionInfo(
        code="7(c)-V",
        scope="Lead in glass or glass-matrix compounds (HV diode glass beads, glass-to-metal seals, low-temp sealing glass, resistive glaze)",
        status="New sub-entry under (EU) 2025/2363 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/2363",
        cliff_status="EXPIRING_2027_12_31",
    ),
    "7(c)-VI": RohsExemptionInfo(
        code="7(c)-VI",
        scope="Lead in functional ceramics: piezoelectric lead zirconium titanate (PZT) ceramics and PTC thermistor ceramics",
        status="New sub-entry under (EU) 2025/2363 — expires 2027-12-31",
        expiry_date="2027-12-31",
        directive="(EU) 2025/2363",
        cliff_status="EXPIRING_2027_12_31",
    ),
    # --- Other Common Annex III Exemptions ---
    "8(b)": RohsExemptionInfo(
        code="8(b)",
        scope="Cadmium and its compounds in electrical contacts",
        status="Annex III — Transitioned to 8(b)-I for specific circuit breakers/relays",
        expiry_date=None,
        directive="2011/65/EU Annex III",
        cliff_status="ACTIVE",
    ),
    "8(b)-I": RohsExemptionInfo(
        code="8(b)-I",
        scope="Cadmium and its compounds in electrical contacts for circuit breakers, thermal sensing controls, relays",
        status="Annex III — Active under renewal review",
        expiry_date=None,
        directive="2011/65/EU Annex III",
        cliff_status="ACTIVE",
    ),
    "15": RohsExemptionInfo(
        code="15",
        scope="Lead in solders to complete a viable electrical connection between semiconductor die and carrier (Flip Chip)",
        status="Annex III — Narrowed to 15(a) for large die / high-reliability packages",
        expiry_date=None,
        directive="2011/65/EU Annex III",
        cliff_status="ACTIVE",
    ),
    "15(a)": RohsExemptionInfo(
        code="15(a)",
        scope="Lead in solders for Flip Chip semiconductor die-to-carrier where specific technical criteria apply",
        status="Annex III — Active under renewal review",
        expiry_date=None,
        directive="2011/65/EU Annex III",
        cliff_status="ACTIVE",
    ),
    "29": RohsExemptionInfo(
        code="29",
        scope="Lead bound in crystal glass (Annex I Directive 69/493/EEC)",
        status="Annex III — Active",
        expiry_date=None,
        directive="2011/65/EU Annex III",
        cliff_status="ACTIVE",
    ),
    "34": RohsExemptionInfo(
        code="34",
        scope="Lead in cermet-based trimmer potentiometer elements",
        status="Annex III — Active under renewal review",
        expiry_date=None,
        directive="2011/65/EU Annex III",
        cliff_status="ACTIVE",
    ),
}


ROHS3_LIST: tuple[RohsEntry, ...] = (
    # 1. Lead (Pb) & major electronics compounds — 1,000 ppm
    RohsEntry("7439-92-1", "Lead", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("1317-36-8", "Lead monoxide (PbO)", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("1309-60-0", "Lead dioxide (PbO2)", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("1314-41-6", "Orange lead / Lead tetroxide (Pb3O4)", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("12626-81-2", "Lead titanium zirconium oxide (PZT)", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("12060-00-3", "Lead titanium trioxide", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7446-14-2", "Lead(II) sulfate", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("10099-74-8", "Lead dinitrate", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7758-97-6", "Lead chromate", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("12036-76-9", "Lead oxide sulfate", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("12202-17-4", "Tetralead trioxide sulfate", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("12578-12-0", "Dioxobis(stearato)trilead", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("68784-75-8", "Silicic acid, lead salt (lead glass frit)", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("1319-46-6", "Lead carbonate hydroxide", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("13814-96-5", "Lead bis(tetrafluoroborate)", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("301-04-2", "Lead diacetate", "Lead (Pb)", 1000, "EU 2011/65/EU Annex II"),
    # 2. Mercury (Hg) — 1,000 ppm
    RohsEntry("7439-97-6", "Mercury", "Mercury (Hg)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("21908-53-2", "Mercury(II) oxide", "Mercury (Hg)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7487-94-7", "Mercury(II) chloride", "Mercury (Hg)", 1000, "EU 2011/65/EU Annex II"),
    # 3. Cadmium (Cd) — 100 ppm (0.01 wt% — 10x stricter!)
    RohsEntry("7440-43-9", "Cadmium", "Cadmium (Cd)", 100, "EU 2011/65/EU Annex II (0.01 wt%)"),
    RohsEntry("1306-19-0", "Cadmium oxide", "Cadmium (Cd)", 100, "EU 2011/65/EU Annex II (0.01 wt%)"),
    RohsEntry("1306-23-6", "Cadmium sulfide", "Cadmium (Cd)", 100, "EU 2011/65/EU Annex II (0.01 wt%)"),
    RohsEntry("10124-36-4", "Cadmium sulfate", "Cadmium (Cd)", 100, "EU 2011/65/EU Annex II (0.01 wt%)"),
    RohsEntry("10108-64-2", "Cadmium chloride", "Cadmium (Cd)", 100, "EU 2011/65/EU Annex II (0.01 wt%)"),
    RohsEntry("10325-94-7", "Cadmium nitrate", "Cadmium (Cd)", 100, "EU 2011/65/EU Annex II (0.01 wt%)"),
    # 4. Hexavalent Chromium (Cr VI) — 1,000 ppm
    RohsEntry("18540-29-9", "Chromium (VI)", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("1333-82-0", "Chromium trioxide", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7778-50-9", "Potassium dichromate", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("10588-01-9", "Sodium dichromate", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7789-00-6", "Potassium chromate", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7775-11-3", "Sodium chromate", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7789-09-5", "Ammonium dichromate", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("13530-65-9", "Zinc chromate", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("7789-06-2", "Strontium chromate", "Hexavalent Chromium (Cr VI)", 1000, "EU 2011/65/EU Annex II"),
    # 5. PBBs — 1,000 ppm
    RohsEntry("59536-65-1", "Polybrominated biphenyls (PBB)", "PBBs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("36355-01-8", "Hexabromobiphenyl", "PBBs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("13654-09-6", "Decabromobiphenyl", "PBBs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("27858-07-7", "Octabromobiphenyl", "PBBs", 1000, "EU 2011/65/EU Annex II"),
    # 6. PBDEs — 1,000 ppm
    RohsEntry("1163-19-5", "Decabromodiphenyl ether (DecaBDE)", "PBDEs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("32536-52-0", "Octabromodiphenyl ether (OctaBDE)", "PBDEs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("32534-81-9", "Pentabromodiphenyl ether (PentaBDE)", "PBDEs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("40088-47-9", "Tetrabromodiphenyl ether (TetraBDE)", "PBDEs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("36483-60-0", "Hexabromodiphenyl ether (HexaBDE)", "PBDEs", 1000, "EU 2011/65/EU Annex II"),
    RohsEntry("68928-80-3", "Heptabromodiphenyl ether (HeptaBDE)", "PBDEs", 1000, "EU 2011/65/EU Annex II"),
    # 7-10. RoHS 3 Phthalates (EU 2015/863) — 1,000 ppm
    RohsEntry("117-81-7", "Bis(2-ethylhexyl) phthalate (DEHP)", "DEHP", 1000, "EU 2015/863 (RoHS 3)"),
    RohsEntry("85-68-7", "Butyl benzyl phthalate (BBP)", "BBP", 1000, "EU 2015/863 (RoHS 3)"),
    RohsEntry("84-74-2", "Dibutyl phthalate (DBP)", "DBP", 1000, "EU 2015/863 (RoHS 3)"),
    RohsEntry("84-69-5", "Diisobutyl phthalate (DIBP)", "DIBP", 1000, "EU 2015/863 (RoHS 3)"),
)


REACH_SVHC_LIST: tuple[SvhcEntry, ...] = (
    # --- 2026 Additions (Feb 4, 2026 — Candidate List #252-#253) ---
    SvhcEntry("110-54-3", "203-777-6", "n-Hexane", "2026-02-04", "STOT RE (Art. 57f - human health)"),
    SvhcEntry("1478-61-1", "216-036-7", "Bisphenol AF (4,4'-[2,2,2-trifluoro-1-(trifluoromethyl)ethylidene]diphenol)", "2026-02-04", "Toxic for reproduction (Art. 57c)"),
    # --- 2025 Additions (Jan / Jun / Nov 2025 — #243-#251) ---
    SvhcEntry("84852-53-9", "284-366-9", "1,1'-(ethane-1,2-diyl)bis[pentabromobenzene] (DBDPE)", "2025-11-05", "vPvB (Art. 57e) — brominated flame retardant"),
    SvhcEntry("17928-28-8", "241-867-7", "1,1,1,3,5,5,5-heptamethyl-3-[(trimethylsilyl)oxy]trisiloxane", "2025-06-25", "vPvB (Art. 57e)"),
    SvhcEntry("141-62-8", "205-491-7", "Decamethyltetrasiloxane (L4)", "2025-06-25", "vPvB (Art. 57e)"),
    SvhcEntry("597-82-0", "209-909-9", "O,O,O-triphenyl phosphorothioate", "2025-01-21", "PBT (Art. 57d)"),
    SvhcEntry("107-51-7", "203-497-4", "Octamethyltrisiloxane (L3)", "2025-01-21", "vPvB (Art. 57e)"),
    SvhcEntry("338-83-0", "206-420-2", "Perfluamine", "2025-01-21", "vPvB (Art. 57e)"),
    SvhcEntry("192268-65-8", "421-820-9", "Reaction mass of triphenylthiophosphate and tertiary butylated phenyl derivatives", "2025-01-21", "PBT (Art. 57d)"),
    SvhcEntry("2156592-54-8", "948-845-2", "6-[(C10-C13)-alkyl-(branched, unsaturated)-2,5-dioxopyrrolidin-1-yl]hexanoic acid", "2025-01-21", "Toxic for reproduction (Art. 57c)"),
    # --- 2023-2024 Additions (Critical Electronics FRs, Plasticizers, UV Stabilizers) ---
    SvhcEntry("115-86-6", "204-112-2", "Triphenyl phosphate (TPP)", "2024-11-07", "Endocrine disrupting properties (Art. 57f)"),
    SvhcEntry("80-43-3", "201-279-3", "Bis(alpha,alpha-dimethylbenzyl) peroxide (Dicumyl peroxide)", "2024-06-27", "Toxic for reproduction (Art. 57c) — wire/cable crosslinker"),
    SvhcEntry("3147-75-9", "221-573-5", "2-(2H-benzotriazol-2-yl)-4-(1,1,3,3-tetramethylbutyl)phenol (UV-329)", "2024-01-23", "vPvB (Art. 57e) — UV stabilizer"),
    SvhcEntry("3896-11-5", "223-445-4", "Bumetrizole (UV-326)", "2024-01-23", "vPvB (Art. 57e) — UV stabilizer"),
    SvhcEntry("36437-37-3", "253-037-1", "2-(2H-benzotriazol-2-yl)-4-(tert-butyl)-6-(sec-butyl)phenol (UV-350)", "2015-12-17", "vPvB (Art. 57e)"),
    SvhcEntry("119345-01-6", "601-600-0", "Oligomerisation and alkylation reaction products of 2-phenylpropene and phenol", "2024-01-23", "vPvB (Art. 57e)"),
    SvhcEntry("75980-60-8", "278-355-8", "Diphenyl(2,4,6-trimethylbenzoyl)phosphine oxide (TPO)", "2023-06-14", "Toxic for reproduction (Art. 57c) — UV-curable inks/solder mask"),
    SvhcEntry("79-94-7", "201-236-9", "2,2',6,6'-tetrabromo-4,4'-isopropylidenediphenol (TBBPA)", "2023-01-17", "Carcinogenic (Art. 57a) — FR-4 PCB & epoxy flame retardant"),
    SvhcEntry("108-78-1", "203-615-4", "Melamine", "2023-01-17", "Equivalent level of concern (Art. 57f) — housings/connectors/FR"),
    SvhcEntry("80-09-1", "201-250-5", "4,4'-sulphonyldiphenol (Bisphenol S / BPS)", "2023-01-17", "Toxic for reproduction / ED (Art. 57c, 57f)"),
    SvhcEntry("26040-51-7", "247-426-5", "Bis(2-ethylhexyl) tetrabromophthalate (TBPH)", "2023-01-17", "vPvB (Art. 57e) — PVC/wire flame retardant"),
    SvhcEntry("218768-84-4", "606-864-0", "Reaction mass of 2,2,3,3,5,5,6,6-octafluoro-4-(1,1,1,2,3,3,3-heptafluoropropan-2-yl)morpholine", "2023-01-17", "vPvB (Art. 57e)"),
    SvhcEntry("375-01-9", "206-783-7", "Perfluoroheptanoic acid (PFHpA) salts/isomers (see 375-85-9)", "2023-01-17", "PBT/vPvB/Repr"),
    SvhcEntry("375-85-9", "206-798-9", "Perfluoroheptanoic acid (PFHpA)", "2023-01-17", "Toxic for reproduction / PBT / vPvB (Art. 57c,d,e)"),
    SvhcEntry("13701-59-2", "237-222-4", "Barium diboron tetraoxide", "2023-01-17", "Toxic for reproduction (Art. 57c)"),
    # --- Lead & Lead Compounds ---
    SvhcEntry("7439-92-1", "231-100-4", "Lead", "2018-06-27", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("1317-36-8", "215-267-0", "Lead monoxide (lead oxide)", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("1314-41-6", "215-235-6", "Orange lead (lead tetroxide)", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12626-81-2", "235-727-4", "Lead titanium zirconium oxide (PZT)", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12060-00-3", "235-038-9", "Lead titanium trioxide", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12036-76-9", "234-853-7", "Lead oxide sulfate", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12202-17-4", "235-380-9", "Tetralead trioxide sulfate", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12141-20-7", "235-252-2", "Trilead dioxide phosphonate", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12578-12-0", "235-702-8", "Dioxobis(stearato)trilead", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("68784-75-8", "272-271-5", "Silicic acid, lead salt", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("10099-74-8", "233-245-9", "Lead dinitrate", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("1319-46-6", "215-290-6", "Trilead bis(carbonate) dihydroxide", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("13814-96-5", "237-486-0", "Lead bis(tetrafluoroborate)", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("17570-76-2", "401-750-5", "Lead(II) bis(methanesulfonate)", "2012-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("301-04-2", "206-104-4", "Lead di(acetate)", "2013-12-16", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("7758-97-6", "231-846-0", "Lead chromate", "2010-01-13", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("1344-37-2", "215-693-7", "Lead sulfochromate yellow (C.I. Pigment Yellow 34)", "2010-01-13", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("12656-85-8", "235-759-9", "Lead chromate molybdate sulphate red", "2010-01-13", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("12065-90-6", "235-067-7", "Pentalead tetraoxide sulphate", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("62229-08-7", "263-467-1", "Sulfurous acid, lead salt, dibasic", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("51404-69-4", "257-175-3", "Acetic acid, lead salt, basic", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    # --- Boron Compounds ---
    SvhcEntry("1303-86-2", "215-125-8", "Diboron trioxide (B2O3)", "2012-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("10043-35-3", "233-139-2", "Boric acid", "2010-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("1303-96-4", "215-540-4", "Disodium tetraborate decahydrate (Borax)", "2010-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("1330-43-4", "215-540-4", "Disodium tetraborate, anhydrous", "2010-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12179-04-3", "215-540-4", "Disodium tetraborate pentahydrate", "2010-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("12267-73-1", "235-541-3", "Tetraboron disodium heptaoxide, hydrate", "2010-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("13840-56-7", "237-560-2", "Orthoboric acid, sodium salt", "2021-07-08", "Toxic for reproduction (Art. 57c)"),
    # --- Cadmium, Chromium(VI), Cobalt, Arsenic Compounds ---
    SvhcEntry("7440-43-9", "231-152-8", "Cadmium", "2013-06-20", "Carcinogenic / STOT RE (Art. 57a, 57f)"),
    SvhcEntry("1306-19-0", "215-146-2", "Cadmium oxide", "2013-06-20", "Carcinogenic / STOT RE (Art. 57a, 57f)"),
    SvhcEntry("1306-23-6", "215-147-8", "Cadmium sulphide", "2013-12-16", "Carcinogenic / STOT RE (Art. 57a, 57f)"),
    SvhcEntry("10108-64-2", "233-296-7", "Cadmium chloride", "2014-06-16", "CMR / STOT RE (Art. 57a,b,c,f)"),
    SvhcEntry("10124-36-4", "233-331-6", "Cadmium sulphate", "2014-12-17", "CMR / STOT RE (Art. 57a,b,c,f)"),
    SvhcEntry("10325-94-7", "233-710-6", "Cadmium nitrate", "2018-01-15", "Carcinogenic / Mutagenic / STOT RE"),
    SvhcEntry("513-78-0", "208-168-9", "Cadmium carbonate", "2018-01-15", "Carcinogenic / Mutagenic / STOT RE"),
    SvhcEntry("21041-95-2", "244-168-5", "Cadmium hydroxide", "2018-01-15", "Carcinogenic / Mutagenic / STOT RE"),
    SvhcEntry("1333-82-0", "215-607-8", "Chromium trioxide", "2010-12-15", "Carcinogenic / Mutagenic (Art. 57a, 57b)"),
    SvhcEntry("7778-50-9", "231-906-6", "Potassium dichromate", "2010-06-18", "CMR (Art. 57a,b,c)"),
    SvhcEntry("10588-01-9", "234-190-3", "Sodium dichromate", "2008-10-28", "CMR (Art. 57a,b,c)"),
    SvhcEntry("7789-00-6", "232-140-5", "Potassium chromate", "2010-06-18", "Carcinogenic / Mutagenic (Art. 57a, 57b)"),
    SvhcEntry("7775-11-3", "231-889-5", "Sodium chromate", "2010-06-18", "CMR (Art. 57a,b,c)"),
    SvhcEntry("7789-09-5", "232-143-1", "Ammonium dichromate", "2010-06-18", "CMR (Art. 57a,b,c)"),
    SvhcEntry("7789-06-2", "232-142-6", "Strontium chromate", "2011-06-20", "Carcinogenic (Art. 57a)"),
    SvhcEntry("13530-65-9", "236-878-9", "Zinc chromate", "2011-12-19", "Carcinogenic (Art. 57a)"),
    SvhcEntry("49663-84-5", "256-418-0", "Pentazinc chromate octahydroxide", "2011-12-19", "Carcinogenic (Art. 57a)"),
    SvhcEntry("11103-86-9", "234-329-8", "Potassium hydroxyoctaoxodizincatedichromate", "2011-12-19", "Carcinogenic (Art. 57a)"),
    SvhcEntry("7646-79-9", "231-589-4", "Cobalt dichloride", "2008-10-28", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("10124-43-3", "233-334-2", "Cobalt(II) sulphate", "2010-12-15", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("10141-05-6", "233-402-1", "Cobalt(II) dinitrate", "2010-12-15", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("513-79-1", "208-169-4", "Cobalt(II) carbonate", "2010-12-15", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("71-48-7", "200-755-8", "Cobalt(II) diacetate", "2010-12-15", "Carcinogenic / Repr (Art. 57a, 57c)"),
    SvhcEntry("1327-53-3", "215-481-4", "Diarsenic trioxide", "2008-10-28", "Carcinogenic (Art. 57a)"),
    SvhcEntry("1303-28-2", "215-116-9", "Diarsenic pentaoxide", "2008-10-28", "Carcinogenic (Art. 57a)"),
    SvhcEntry("7778-39-4", "231-901-9", "Arsenic acid", "2011-12-19", "Carcinogenic (Art. 57a)"),
    # --- Phthalates ---
    SvhcEntry("117-81-7", "204-211-0", "Bis(2-ethylhexyl) phthalate (DEHP)", "2008-10-28", "Toxic for reproduction / ED (Art. 57c, 57f)"),
    SvhcEntry("85-68-7", "201-622-7", "Benzyl butyl phthalate (BBP)", "2008-10-28", "Toxic for reproduction / ED (Art. 57c, 57f)"),
    SvhcEntry("84-74-2", "201-557-4", "Dibutyl phthalate (DBP)", "2008-10-28", "Toxic for reproduction / ED (Art. 57c, 57f)"),
    SvhcEntry("84-69-5", "201-553-2", "Diisobutyl phthalate (DIBP)", "2010-01-13", "Toxic for reproduction / ED (Art. 57c, 57f)"),
    SvhcEntry("84-75-3", "201-559-5", "Dihexyl phthalate (DnHP)", "2013-12-16", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("84-61-7", "201-545-9", "Dicyclohexyl phthalate (DCHP)", "2018-06-27", "Toxic for reproduction / ED (Art. 57c, 57f)"),
    SvhcEntry("131-18-0", "205-017-9", "Dipentyl phthalate (DPP)", "2013-06-20", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("605-50-5", "210-088-4", "Diisopentyl phthalate", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("117-82-8", "204-212-6", "Bis(2-methoxyethyl) phthalate (DMEP)", "2011-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("71888-89-6", "276-158-1", "1,2-Benzenedicarboxylic acid, di-C6-8-branched alkyl esters, C7-rich (DIHP)", "2011-06-20", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("68515-42-4", "271-084-6", "1,2-Benzenedicarboxylic acid, di-C7-11-branched and linear alkyl esters (DHNUP)", "2011-06-20", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("68515-50-4", "271-093-5", "1,2-Benzenedicarboxylic acid, dihexyl ester, branched and linear", "2014-06-16", "Toxic for reproduction (Art. 57c)"),
    # --- Flame Retardants, Epoxy Hardeners, Adhesives, Plastics, Siloxanes ---
    SvhcEntry("13560-89-9", "236-948-9", "Dechlorane Plus (1,6,7,8,9,14,15,16,17,17,18,18-dodecachloropentacyclo...)", "2018-01-15", "vPvB (Art. 57e) — wire/cable/connector FR"),
    SvhcEntry("1163-19-5", "214-604-9", "Bis(pentabromophenyl) ether (DecaBDE)", "2012-12-19", "PBT / vPvB (Art. 57d, 57e)"),
    SvhcEntry("115-96-8", "204-118-5", "Tris(2-chloroethyl) phosphate (TCEP)", "2010-01-13", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("25637-99-4", "247-148-4", "Hexabromocyclododecane (HBCDD)", "2008-10-28", "PBT (Art. 57d)"),
    SvhcEntry("3194-55-6", "221-695-9", "1,2,5,6,9,10-hexabromocyclododecane (HBCDD)", "2008-10-28", "PBT (Art. 57d)"),
    SvhcEntry("85535-84-8", "287-476-5", "Alkanes, C10-13, chloro (SCCPs)", "2008-10-28", "PBT / vPvB (Art. 57d, 57e) — PVC jackets"),
    SvhcEntry("85535-85-9", "287-477-0", "Medium-chain chlorinated paraffins (MCCPs, C14-17)", "2021-07-08", "PBT / vPvB (Art. 57d, 57e) — PVC cables"),
    SvhcEntry("80-05-7", "201-245-8", "4,4'-isopropylidenediphenol (Bisphenol A / BPA)", "2017-01-12", "Toxic for reproduction / ED (Art. 57c, 57f)"),
    SvhcEntry("556-67-2", "209-136-7", "Octamethylcyclotetrasiloxane (D4)", "2018-06-27", "PBT / vPvB (Art. 57d, 57e) — silicone potting"),
    SvhcEntry("541-02-6", "208-764-9", "Decamethylcyclopentasiloxane (D5)", "2018-06-27", "PBT / vPvB (Art. 57d, 57e) — silicone"),
    SvhcEntry("540-97-6", "208-762-8", "Dodecamethylcyclohexasiloxane (D6)", "2018-06-27", "PBT / vPvB (Art. 57d, 57e) — silicone"),
    SvhcEntry("2451-62-9", "219-514-3", "1,3,5-Tris(oxiran-2-ylmethyl)-1,3,5-triazine-2,4,6-trione (TGIC)", "2012-06-18", "Mutagenic (Art. 57b) — solder mask/powder coat"),
    SvhcEntry("59653-74-6", "423-400-0", "Beta-TGIC", "2012-06-18", "Mutagenic (Art. 57b)"),
    SvhcEntry("85-42-7", "201-604-9", "Cyclohexane-1,2-dicarboxylic anhydride (HHPA)", "2012-12-19", "Respiratory sensitising (Art. 57f) — epoxy/LED"),
    SvhcEntry("25550-51-0", "247-094-1", "Hexahydromethylphthalic anhydride (MHHPA)", "2012-12-19", "Respiratory sensitising (Art. 57f) — LED encapsulant"),
    SvhcEntry("19438-60-9", "243-072-0", "Hexahydro-4-methylphthalic anhydride", "2012-12-19", "Respiratory sensitising (Art. 57f)"),
    SvhcEntry("552-30-7", "209-008-0", "Benzene-1,2,4-tricarboxylic acid 1,2 anhydride (TMA)", "2018-06-27", "Respiratory sensitising (Art. 57f) — wire enamel"),
    SvhcEntry("693-98-1", "211-765-7", "2-Methylimidazole", "2020-06-25", "Toxic for reproduction (Art. 57c) — epoxy curing agent"),
    SvhcEntry("1072-63-5", "214-012-0", "1-Vinylimidazole", "2020-06-25", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("77-58-7", "201-039-8", "Dibutyltin dilaurate (DBTL)", "2021-01-19", "Toxic for reproduction (Art. 57c) — silicone/PU catalyst"),
    SvhcEntry("22673-19-4", "245-152-0", "Dibutylbis(pentane-2,4-dionato-O,O')tin", "2020-06-25", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("683-18-1", "211-670-0", "Dibutyltin dichloride (DBTC)", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("56-35-9", "200-268-0", "Bis(tributyltin) oxide (TBTO)", "2008-10-28", "PBT (Art. 57d)"),
    SvhcEntry("15571-58-1", "239-622-4", "2-ethylhexyl 10-ethyl-4,4-dioctyl-7-oxo-8-oxa-3,5-dithia-4-stannatetradecanoate (DOTE)", "2014-12-17", "Toxic for reproduction (Art. 57c) — PVC heat stabilizer"),
    SvhcEntry("119-47-1", "204-327-1", "6,6'-di-tert-butyl-2,2'-methylenedi-p-cresol (DBMC)", "2022-01-17", "Toxic for reproduction (Art. 57c) — rubber/adhesive antioxidant"),
    SvhcEntry("98-54-4", "202-679-0", "4-tert-butylphenol", "2019-07-16", "Endocrine disrupting properties (Art. 57f)"),
    SvhcEntry("140-66-9", "205-426-2", "4-(1,1,3,3-tetramethylbutyl)phenol (4-tert-octylphenol)", "2011-12-19", "Endocrine disrupting properties (Art. 57f)"),
    SvhcEntry("25154-52-3", "246-672-0", "Nonylphenol", "2012-12-19", "Endocrine disrupting properties (Art. 57f)"),
    SvhcEntry("104-40-5", "203-199-4", "4-Nonylphenol", "2012-12-19", "Endocrine disrupting properties (Art. 57f)"),
    SvhcEntry("119313-12-1", "404-360-3", "2-benzyl-2-dimethylamino-4'-morpholinobutyrophenone", "2020-01-16", "Toxic for reproduction (Art. 57c) — photoinitiator"),
    SvhcEntry("71868-10-5", "400-600-6", "2-methyl-1-(4-methylthiophenyl)-2-morpholinopropan-1-one", "2020-01-16", "Toxic for reproduction (Art. 57c) — photoinitiator"),
    SvhcEntry("3846-71-7", "223-346-6", "2-benzotriazol-2-yl-4,6-di-tert-butylphenol (UV-320)", "2014-12-17", "PBT / vPvB (Art. 57d, 57e)"),
    SvhcEntry("3864-99-1", "223-383-8", "2,4-di-tert-butyl-6-(5-chlorobenzotriazol-2-yl)phenol (UV-327)", "2015-12-17", "vPvB (Art. 57e)"),
    SvhcEntry("25973-55-1", "247-384-8", "2-(2H-benzotriazol-2-yl)-4,6-ditertpentylphenol (UV-328)", "2014-12-17", "PBT / vPvB (Art. 57d, 57e)"),
    SvhcEntry("123-77-3", "204-650-8", "Diazene-1,2-dicarboxamide (ADCA)", "2012-12-19", "Respiratory sensitising (Art. 57f)"),
    SvhcEntry("61788-32-7", "262-967-7", "Terphenyl, hydrogenated", "2018-06-27", "vPvB (Art. 57e)"),
    SvhcEntry("96-45-7", "202-506-9", "Imidazolidine-2-thione (ETU)", "2013-12-16", "Toxic for reproduction (Art. 57c) — neoprene rubber"),
    SvhcEntry("101-77-9", "202-974-4", "4,4'-Diaminodiphenylmethane (MDA)", "2008-10-28", "Carcinogenic (Art. 57a) — epoxy hardener"),
    SvhcEntry("101-14-4", "202-918-9", "2,2'-dichloro-4,4'-methylenedianiline (MOCA)", "2011-12-19", "Carcinogenic (Art. 57a)"),
    # --- Battery Electrolytes & Semiconductor Solvents ---
    SvhcEntry("110-71-4", "203-794-9", "1,2-Dimethoxyethane (EGDME)", "2012-06-18", "Toxic for reproduction (Art. 57c) — Li coin-cell electrolyte"),
    SvhcEntry("112-49-2", "203-977-3", "1,2-Bis(2-methoxyethoxy)ethane (TEGDME)", "2012-06-18", "Toxic for reproduction (Art. 57c) — Li battery electrolyte"),
    SvhcEntry("111-96-6", "203-924-4", "Bis(2-methoxyethyl) ether (Diglyme)", "2011-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("629-14-1", "211-076-1", "1,2-Diethoxyethane", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("872-50-4", "212-828-1", "1-Methyl-2-pyrrolidone (NMP)", "2011-06-20", "Toxic for reproduction (Art. 57c) — Li-ion cathode solvent"),
    SvhcEntry("68-12-2", "200-679-5", "N,N-Dimethylformamide (DMF)", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("127-19-5", "204-826-4", "N,N-Dimethylacetamide (DMAC)", "2011-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("109-86-4", "203-713-7", "2-Methoxyethanol", "2010-12-15", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("110-80-5", "203-804-1", "2-Ethoxyethanol", "2010-12-15", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("111-15-9", "203-839-2", "2-Ethoxyethyl acetate", "2011-06-20", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("123-91-1", "204-661-8", "1,4-Dioxane", "2021-07-08", "Carcinogenic / Equivalent concern (Art. 57a, 57f)"),
    SvhcEntry("79-01-6", "201-167-4", "Trichloroethylene", "2010-06-18", "Carcinogenic (Art. 57a)"),
    SvhcEntry("106-94-5", "203-445-0", "1-Bromopropane (n-propyl bromide)", "2012-12-19", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("75-12-7", "200-842-0", "Formamide", "2012-06-18", "Toxic for reproduction (Art. 57c)"),
    SvhcEntry("79-06-1", "201-173-7", "Acrylamide", "2010-03-30", "Carcinogenic / Mutagenic (Art. 57a, 57b)"),
    SvhcEntry("75-56-9", "200-879-2", "Methyloxirane (Propylene oxide)", "2012-12-19", "Carcinogenic / Mutagenic (Art. 57a, 57b)"),
    SvhcEntry("107-06-2", "203-458-1", "1,2-Dichloroethane", "2011-12-19", "Carcinogenic (Art. 57a)"),
    # --- PFAS SVHCs on ECHA Candidate List ---
    SvhcEntry("335-67-1", "206-397-9", "Pentadecafluorooctanoic acid (PFOA)", "2013-06-20", "Toxic for reproduction / PBT (Art. 57c, 57d)"),
    SvhcEntry("3825-26-1", "223-320-4", "Ammonium pentadecafluorooctanoate (APFO)", "2013-06-20", "Toxic for reproduction / PBT (Art. 57c, 57d)"),
    SvhcEntry("375-95-1", "206-801-3", "Perfluorononan-1-oic acid (PFNA)", "2015-12-17", "Toxic for reproduction / PBT (Art. 57c, 57d)"),
    SvhcEntry("335-76-2", "206-400-3", "Nonadecafluorodecanoic acid (PFDA)", "2017-01-12", "Toxic for reproduction / PBT (Art. 57c, 57d)"),
    SvhcEntry("2058-94-8", "218-165-4", "Henicosafluoroundecanoic acid (PFUnDA)", "2012-12-19", "vPvB (Art. 57e)"),
    SvhcEntry("307-55-1", "206-203-2", "Tricosafluorododecanoic acid (PFDoDA)", "2012-12-19", "vPvB (Art. 57e)"),
    SvhcEntry("72629-94-8", "276-745-2", "Pentacosafluorotridecanoic acid (PFTrDA)", "2012-12-19", "vPvB (Art. 57e)"),
    SvhcEntry("376-06-7", "206-803-4", "Heptacosafluorotetradecanoic acid (PFTeDA)", "2012-12-19", "vPvB (Art. 57e)"),
    SvhcEntry("355-46-4", "206-587-1", "Perfluorohexane-1-sulphonic acid (PFHxS)", "2017-07-07", "vPvB (Art. 57e)"),
    SvhcEntry("375-73-5", "206-793-1", "Perfluorobutane sulfonic acid (PFBS)", "2020-01-16", "Equivalent level of concern (Art. 57f)"),
    SvhcEntry("29420-49-3", "249-616-3", "Potassium nonafluorobutane-1-sulphonate (PFBS-K)", "2020-01-16", "Equivalent level of concern (Art. 57f)"),
    SvhcEntry("13252-13-6", "236-236-8", "2,3,3,3-tetrafluoro-2-(heptafluoropropoxy)propionic acid (HFPO-DA / GenX)", "2019-07-16", "Equivalent level of concern (Art. 57f)"),
    # --- PAHs ---
    SvhcEntry("50-32-8", "200-028-5", "Benzo[a]pyrene", "2016-06-20", "CMR / PBT / vPvB"),
    SvhcEntry("56-55-3", "200-280-6", "Benz[a]anthracene", "2018-01-15", "Carcinogenic / PBT / vPvB"),
    SvhcEntry("218-01-9", "205-923-4", "Chrysene", "2018-01-15", "Carcinogenic / PBT / vPvB"),
    SvhcEntry("206-44-0", "205-912-4", "Fluoranthene", "2019-01-15", "PBT / vPvB"),
    SvhcEntry("129-00-0", "204-927-3", "Pyrene", "2019-01-15", "PBT / vPvB"),
    SvhcEntry("85-01-8", "201-581-5", "Phenanthrene", "2019-01-15", "vPvB (Art. 57e)"),
    SvhcEntry("120-12-7", "204-371-1", "Anthracene", "2008-10-28", "PBT (Art. 57d)"),
    SvhcEntry("302-01-2", "206-114-9", "Hydrazine", "2011-06-20", "Carcinogenic (Art. 57a)"),
    SvhcEntry("7803-57-8", "206-114-9", "Hydrazine monohydrate", "2011-06-20", "Carcinogenic (Art. 57a)"),
)


EU_PFAS_POPS_LIST: tuple[PfasPopsEntry, ...] = (
    # EU POPs (Reg. EU 2019/1021) PFAS — ultra-strict trace limits (25 ppb = 0.025 ppm!)
    PfasPopsEntry("335-67-1", "PFOA (Perfluorooctanoic acid)", "EU_PFAS_RESTRICTED", 0.025, "EU POPs (2019/1021) — 25 ppb", "Banned under EU POPs >0.025 ppm (25 ppb) in substances/articles"),
    PfasPopsEntry("3825-26-1", "APFO (PFOA ammonium salt)", "EU_PFAS_RESTRICTED", 0.025, "EU POPs (2019/1021) — 25 ppb", "PFOA salt restricted under EU POPs"),
    PfasPopsEntry("1763-23-1", "PFOS (Perfluorooctane sulfonic acid)", "EU_PFAS_RESTRICTED", 10.0, "EU POPs (2019/1021)", "Restricted under EU POPs Annex I"),
    PfasPopsEntry("355-46-4", "PFHxS (Perfluorohexane sulfonic acid)", "EU_PFAS_RESTRICTED", 0.025, "EU POPs (2023/1608) — 25 ppb", "Banned under EU POPs >0.025 ppm (25 ppb)"),
    PfasPopsEntry("307-24-4", "PFHxA (Undecafluorohexanoic acid)", "EU_PFAS_RESTRICTED", 0.025, "EU REACH Annex XVII (EU 2024/2462)", "Restricted under EU 2024/2462 (25 ppb PFHxA / 1,000 ppb related)"),
    PfasPopsEntry("375-95-1", "PFNA (C9 PFCA)", "EU_PFAS_RESTRICTED", 0.025, "EU REACH Annex XVII Entry 68 (C9-C14 PFCAs)", "25 ppb sum limit for C9-C14 PFCAs"),
    PfasPopsEntry("335-76-2", "PFDA (C10 PFCA)", "EU_PFAS_RESTRICTED", 0.025, "EU REACH Annex XVII Entry 68", "25 ppb sum limit for C9-C14 PFCAs"),
    PfasPopsEntry("2058-94-8", "PFUnDA (C11 PFCA)", "EU_PFAS_RESTRICTED", 0.025, "EU REACH Annex XVII Entry 68", "25 ppb sum limit for C9-C14 PFCAs"),
    PfasPopsEntry("307-55-1", "PFDoDA (C12 PFCA)", "EU_PFAS_RESTRICTED", 0.025, "EU REACH Annex XVII Entry 68", "25 ppb sum limit for C9-C14 PFCAs"),
    PfasPopsEntry("72629-94-8", "PFTrDA (C13 PFCA)", "EU_PFAS_RESTRICTED", 0.025, "EU REACH Annex XVII Entry 68", "25 ppb sum limit for C9-C14 PFCAs"),
    PfasPopsEntry("376-06-7", "PFTeDA (C14 PFCA)", "EU_PFAS_RESTRICTED", 0.025, "EU REACH Annex XVII Entry 68", "25 ppb sum limit for C9-C14 PFCAs"),
    PfasPopsEntry("375-73-5", "PFBS (Perfluorobutane sulfonic acid)", "EU_PFAS_RESTRICTED", 1000.0, "ECHA Universal PFAS / SVHC", "Short-chain PFAS under EU regulatory scrutiny"),
    PfasPopsEntry("13252-13-6", "HFPO-DA (GenX)", "EU_PFAS_RESTRICTED", 1000.0, "ECHA Universal PFAS / SVHC", "Fluoropolymer processing aid on REACH Candidate List"),
    PfasPopsEntry("338-83-0", "Perfluamine", "EU_PFAS_RESTRICTED", 1000.0, "ECHA PFAS / SVHC (Jan 2025)", "Dielectric coolant PFAS added to SVHC Jan 2025"),
    PfasPopsEntry("1478-61-1", "Bisphenol AF (BPAF)", "EU_PFAS_RESTRICTED", 1000.0, "ECHA PFAS / SVHC (Feb 2026)", "Fluoroelastomer curing agent; PFAS + Feb 2026 SVHC"),
    PfasPopsEntry("678-39-7", "8:2 Fluorotelomer alcohol (8:2 FTOH)", "EU_PFAS_RESTRICTED", 1.0, "EU POPs PFOA-related (1,000 ppb)", "PFOA-related substance restricted at 1 ppm (1,000 ppb)"),
    PfasPopsEntry("647-42-7", "6:2 Fluorotelomer alcohol (6:2 FTOH)", "EU_PFAS_RESTRICTED", 1.0, "EU 2024/2462 PFHxA-related", "PFHxA-related substance restricted at 1 ppm"),
    PfasPopsEntry("375-85-9", "PFHpA (Perfluoroheptanoic acid)", "EU_PFAS_RESTRICTED", 1000.0, "ECHA PFAS / SVHC", "C7 PFCA on REACH SVHC Candidate List"),
    PfasPopsEntry("375-22-4", "PFBA (Perfluorobutanoic acid)", "EU_PFAS_RESTRICTED", 1000.0, "ECHA Universal PFAS Watchlist", "Ultra-short-chain PFAS — track for TSCA 8(a)(7) & EU PFAS"),
    PfasPopsEntry("2706-90-3", "PFPeA (Perfluoropentanoic acid)", "EU_PFAS_RESTRICTED", 1000.0, "ECHA Universal PFAS Watchlist", "Short-chain PFAS — track for TSCA 8(a)(7) & EU PFAS"),
    PfasPopsEntry("335-77-3", "PFDS (Perfluorodecane sulfonic acid)", "EU_PFAS_RESTRICTED", 1000.0, "ECHA Universal PFAS Watchlist", "Long-chain PFSA"),
    # Fluoropolymers widely used in electronics
    PfasPopsEntry("9002-84-0", "PTFE (Polytetrafluoroethylene)", "EU_PFAS_FLUOROPOLYMER", 1000.0, "ECHA Universal PFAS Watchlist / US TSCA 8(a)(7)", "Fluoropolymer insulation/seals/tapes — flag for PFAS phase-out & TSCA 8(a)(7) reporting"),
    PfasPopsEntry("24937-79-9", "PVDF (Polyvinylidene fluoride)", "EU_PFAS_FLUOROPOLYMER", 1000.0, "ECHA Universal PFAS Watchlist / US TSCA 8(a)(7)", "Fluoropolymer wire jacket / Li-ion binder — track PFAS reporting"),
    PfasPopsEntry("25067-11-2", "FEP (Fluorinated ethylene propylene)", "EU_PFAS_FLUOROPOLYMER", 1000.0, "ECHA Universal PFAS Watchlist / US TSCA 8(a)(7)", "Fluoropolymer coax/wire insulation"),
    PfasPopsEntry("26655-00-5", "PFA (Perfluoroalkoxy alkane)", "EU_PFAS_FLUOROPOLYMER", 1000.0, "ECHA Universal PFAS Watchlist / US TSCA 8(a)(7)", "Fluoropolymer tubing/insulation"),
    PfasPopsEntry("25038-71-5", "ETFE (Ethylene tetrafluoroethylene)", "EU_PFAS_FLUOROPOLYMER", 1000.0, "ECHA Universal PFAS Watchlist / US TSCA 8(a)(7)", "Fluoropolymer wire wrap / aerospace insulation"),
    PfasPopsEntry("9011-17-0", "FKM / Viton (Fluoroelastomer)", "EU_PFAS_FLUOROPOLYMER", 1000.0, "ECHA Universal PFAS Watchlist / US TSCA 8(a)(7)", "Fluoroelastomer O-rings/seals — track PFAS transition"),
    # EU POPs Non-PFAS Electronics Watchlist (Reg. EU 2019/1021)
    PfasPopsEntry("1163-19-5", "DecaBDE", "EU_POPS", 500.0, "EU POPs (2019/1021) — 500 ppm sum PBDE", "Stricter 500 ppm EU POPs UTC limit vs 1,000 ppm RoHS!"),
    PfasPopsEntry("85535-84-8", "SCCPs (C10-C13 chloroalkanes)", "EU_POPS", 1500.0, "EU POPs (2019/1021) — 0.15% in articles", "Banned in articles >=1,500 ppm (0.15 wt%)"),
    PfasPopsEntry("13560-89-9", "Dechlorane Plus", "EU_POPS", 1000.0, "Stockholm Convention / EU POPs", "Flame retardant listed as global POP; strict phase-out"),
    PfasPopsEntry("25637-99-4", "HBCDD", "EU_POPS", 100.0, "EU POPs (2019/1021) — 100 ppm UTC", "Restricted at 100 ppm under EU POPs"),
    PfasPopsEntry("3194-55-6", "HBCDD (1,2,5,6,9,10-isomer)", "EU_POPS", 100.0, "EU POPs (2019/1021) — 100 ppm UTC", "Restricted at 100 ppm under EU POPs"),
    PfasPopsEntry("25973-55-1", "UV-328", "EU_POPS", 1000.0, "Stockholm Convention / EU POPs", "UV stabilizer added to Stockholm POPs Annex A"),
    PfasPopsEntry("87-68-3", "Hexachlorobutadiene (HCBD)", "EU_POPS", 100.0, "EU POPs (2019/1021)", "Prohibited POP substance"),
)


ROHS3_BY_CAS: dict[str, RohsEntry] = {normalize_cas(e.cas): e for e in ROHS3_LIST}
SVHC_BY_CAS: dict[str, SvhcEntry] = {normalize_cas(e.cas): e for e in REACH_SVHC_LIST}
PFAS_POPS_BY_CAS: dict[str, PfasPopsEntry] = {normalize_cas(e.cas): e for e in EU_PFAS_POPS_LIST}

DATABASE_STATS: dict[str, int] = {
    "rohs_cas_count": len(ROHS3_BY_CAS),
    "rohs_group_count": 10,
    "svhc_cas_count": len(SVHC_BY_CAS),
    "svhc_official_candidate_entries": 253,
    "pfas_pops_cas_count": len(PFAS_POPS_BY_CAS),
    "exemption_count": len(ROHS_EXEMPTIONS),
}


def parse_custom_watchlist_csv(csv_text: str) -> tuple[list[CustomWatchEntry], int]:
    """Parse a Custom SVHC / OEM RSL CSV watchlist.

    Expected columns (header optional, case-insensitive):
        cas,name,list,threshold_ppm,notes
    Also accepts simple 1-column (CAS only) or 2-column (CAS, Name) lists.
    Returns (entries, skipped_rows).
    """
    entries: list[CustomWatchEntry] = []
    skipped_rows = 0
    seen: set[str] = set()

    text = csv_text[1:] if csv_text.startswith("\ufeff") else csv_text
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    for idx, raw_line in enumerate(lines):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        row = next(csv.reader(io.StringIO(stripped)))
        if not row:
            continue

        first_lower = re.sub(r"[^a-z0-9]", "", row[0].lower())
        if idx == 0 and first_lower in {"cas", "casnumber", "casno", "casrn"}:
            continue

        cas = normalize_cas(row[0])
        if not _CAS_EXACT_RE.match(cas):
            skipped_rows += 1
            continue
        if cas in seen:
            continue
        seen.add(cas)

        name = row[1].strip() if len(row) > 1 and row[1].strip() else f"Custom Substance {cas}"
        list_name = row[2].strip() if len(row) > 2 and row[2].strip() else "Custom RSL"
        threshold_ppm = 1000.0
        if len(row) > 3 and row[3].strip():
            try:
                parsed_num = float(row[3].strip())
                if math.isfinite(parsed_num) and parsed_num >= 0:
                    threshold_ppm = parsed_num
            except ValueError:
                threshold_ppm = 1000.0
        notes = row[4].strip() if len(row) > 4 else ""

        entries.append(
            CustomWatchEntry(
                cas=cas,
                name=name,
                list_name=list_name,
                threshold_ppm=threshold_ppm,
                notes=notes,
            )
        )

    return entries, skipped_rows

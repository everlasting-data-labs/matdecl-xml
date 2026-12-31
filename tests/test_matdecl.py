"""Comprehensive pure-stdlib unittest suite for matdecl-xml.

Runs cleanly inside read-only, network-disabled python:3.12-alpine containers!
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import unittest

from matdecl import (
    DATABASE_STATS,
    DEMO_XML_FIXTURES,
    SAMPLE_CUSTOM_RSL_CSV,
    SVHC_BY_CAS,
    UnsafeXmlError,
    XmlParseError,
    convert_to_milligrams,
    convert_to_ppm,
    export_alerts_csv,
    export_all_substances_csv,
    export_audit_json,
    export_part_matrix_csv,
    get_rohs_exemption_info,
    is_valid_cas_number,
    normalize_cas,
    normalize_exemption_code,
    parse_custom_watchlist_csv,
    parse_material_declaration_file,
    parse_material_declaration_xml,
    parse_xml_safe,
    screen_bom_declarations,
)
from matdecl.cli import main as cli_main

CLI_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

CADMIUM_FAIL_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Declaration xmlns="http://std.iec.ch/iec62474" version="08.10">
  <BusinessInfo mode="Distribute">
    <SupplyCompany name="Faulty Contacts Ltd"/>
    <DeclarationInfo rohsStatement="Compliant" effectiveDate="2026-12-20"/>
  </BusinessInfo>
  <Product>
    <ProductID itemNumber="CD-FAIL-100" itemName="=HYPERLINK(&quot;http://bad.example&quot;,&quot;Relay&quot;)">
      <Amount UOM="g" value="2.0"/>
    </ProductID>
    <ComplianceDeclaration>
      <DSList>
        <DS name="Cadmium" cas="7440-43-9" aboveThresholdLevel="true">
          <Concentration value="150" UOM="ppm"/>
        </DS>
        <DS name="PFOA Trace" cas="335-67-1" aboveThresholdLevel="true">
          <Concentration value="50" UOM="ppb"/>
        </DS>
      </DSList>
    </ComplianceDeclaration>
  </Product>
</Declaration>
"""

IPC1752A_CLASS_C_XML = """<?xml version="1.0" encoding="UTF-8"?>
<MainDeclaration xmlns="http://www.ipc.org/3001">
  <BusinessInfo mode="Distribute">
    <Response date="2026-12-15">
      <SupplyCompany name="ClassC Supplier"/>
    </Response>
  </BusinessInfo>
  <Product>
    <ProductID itemNumber="CC-99" itemName="Class C Diode"><Amount UOM="mg" value="100"/></ProductID>
    <QueryList><Query statement="EU RoHS 2015/863 Compliant" response="True"/></QueryList>
    <SubstanceCategoryList>
      <SubstanceCategory name="Lead/Lead Compounds">
        <Exemption identity="7(a)"/>
        <Substance name="Lead">
          <SubstanceID authority="CAS" identity="7439-92-1"/>
          <Amount UOM="mg" value="2"/>
        </Substance>
      </SubstanceCategory>
    </SubstanceCategoryList>
  </Product>
</MainDeclaration>
"""

EXPIRED_6A_XML = """<?xml version="1.0" encoding="UTF-8"?>
<MainDeclaration xmlns="http://www.ipc.org/3001" version="1.1">
  <BusinessInfo mode="Distribute">
    <Response date="2026-08-15">
      <SupplyCompany name="Helios Precision Fasteners Co."/>
    </Response>
    <DeclarationInfo rohsStatement="Compliant with Exemption 6(a)" effectiveDate="2026-08-15"/>
  </BusinessInfo>
  <Product unitType="Each">
    <ProductID itemNumber="STDF-M3X10-STL" itemName="Machined Steel Standoff">
      <Amount UOM="mg" value="1200.0"/>
    </ProductID>
    <HomogeneousMaterialList>
      <HomogeneousMaterial name="12L14 Steel Body">
        <Amount UOM="mg" value="1200.0"/>
        <SubstanceCategoryList>
          <SubstanceCategory name="Lead/Lead Compounds">
            <SubstanceCatExemptionList><Exemption identity="6(a)"/></SubstanceCatExemptionList>
            <Substance name="Lead">
              <SubstanceID authority="CAS" identity="7439-92-1"/>
              <Amount UOM="mg" value="3.6"/>
            </Substance>
          </SubstanceCategory>
        </SubstanceCategoryList>
      </HomogeneousMaterial>
    </HomogeneousMaterialList>
  </Product>
</MainDeclaration>
"""

SUBENTRY_7CV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<MainDeclaration xmlns="http://www.ipc.org/3001" version="1.1">
  <BusinessInfo mode="Distribute">
    <Response date="2026-12-20"><SupplyCompany name="GlassDiode AG"/></Response>
  </BusinessInfo>
  <Product>
    <ProductID itemNumber="HV-DIODE-7CV" itemName="HV Glass Bead Diode"><Amount UOM="mg" value="50"/></ProductID>
    <HomogeneousMaterialList>
      <HomogeneousMaterial name="Glass Bead"><Amount UOM="mg" value="10"/>
        <Substance name="Lead Monoxide">
          <SubstanceID authority="CAS" identity="1317-36-8"/>
          <Amount UOM="mg" value="0.5"/>
          <Exemption identity="7(c)-V"/>
        </Substance>
      </HomogeneousMaterial>
    </HomogeneousMaterialList>
  </Product>
</MainDeclaration>
"""

XXE_BOMB_XML = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE lolz [
  <!ENTITY xxe SYSTEM "file:///etc/passwd">
  <!ENTITY lol "lol">
  <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
]>
<MainDeclaration xmlns="http://www.ipc.org/3001">
  <Product>
    <ProductID itemNumber="XXE-1" itemName="Attack &xxe;"/>
  </Product>
</MainDeclaration>
"""


def _run_cli(argv: list[str], stdin_bytes: bytes | None = None) -> tuple[int, str, str]:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()

    class _FakeStdin:
        def __init__(self, payload: bytes) -> None:
            self.buffer = io.BytesIO(payload)

    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        if stdin_bytes is not None:
            import sys

            orig_stdin = sys.stdin
            sys.stdin = _FakeStdin(stdin_bytes)  # type: ignore[assignment]
            try:
                code = cli_main(argv)
            finally:
                sys.stdin = orig_stdin
        else:
            code = cli_main(argv)
    return code, stdout_buf.getvalue(), stderr_buf.getvalue()


class TestUnitsCasAndDb(unittest.TestCase):
    def test_unit_conversions(self) -> None:
        self.assertEqual(convert_to_milligrams(1, "kg"), 1_000_000.0)
        self.assertEqual(convert_to_milligrams(2.5, "g"), 2500.0)
        self.assertEqual(convert_to_milligrams(58.5, "mg"), 58.5)
        self.assertEqual(convert_to_milligrams(500, "ug"), 0.5)
        self.assertEqual(convert_to_milligrams(500, "µg"), 0.5)
        self.assertIsNone(convert_to_milligrams(1000, "ppm"))

        self.assertEqual(convert_to_ppm(0.1, "%"), 1000.0)
        self.assertEqual(convert_to_ppm(0.15, "wt%"), 1500.0)
        self.assertEqual(convert_to_ppm(1250, "ppm"), 1250.0)
        self.assertAlmostEqual(convert_to_ppm(25, "ppb") or 0.0, 0.025)

    def test_cas_and_exemption_normalization(self) -> None:
        self.assertEqual(normalize_cas("CAS 007439-92-1"), "7439-92-1")
        self.assertEqual(normalize_cas(" 84852–53–9 "), "84852-53-9")
        self.assertTrue(is_valid_cas_number("7439-92-1"))
        self.assertTrue(is_valid_cas_number("84852-53-9"))
        self.assertTrue(is_valid_cas_number("1478-61-1"))
        self.assertFalse(is_valid_cas_number("7439-92-9"))
        self.assertFalse(is_valid_cas_number("not-a-cas"))

        self.assertEqual(normalize_exemption_code("7(c-I)"), "7(c)-I")
        self.assertEqual(normalize_exemption_code("6c"), "6(c)")
        self.assertEqual(normalize_exemption_code("EU RoHS Annex III 7(a)"), "7(a)")

    def test_embedded_database_alignment(self) -> None:
        self.assertEqual(DATABASE_STATS["rohs_cas_count"], 48)
        self.assertEqual(DATABASE_STATS["rohs_group_count"], 10)
        self.assertEqual(DATABASE_STATS["exemption_count"], 27)
        self.assertEqual(DATABASE_STATS["pfas_pops_cas_count"], 34)
        self.assertEqual(DATABASE_STATS["svhc_official_candidate_entries"], 253)
        self.assertIn("110-54-3", SVHC_BY_CAS)  # Feb 4, 2026 n-Hexane
        self.assertIn("1478-61-1", SVHC_BY_CAS)  # Feb 4, 2026 Bisphenol AF
        self.assertIn("84852-53-9", SVHC_BY_CAS)  # Nov 2025 DBDPE
        self.assertNotIn("107-64-2", SVHC_BY_CAS)  # Placeholder excluded

        ex6a = get_rohs_exemption_info("6(a)")
        self.assertIsNotNone(ex6a)
        assert ex6a is not None
        self.assertEqual(ex6a.cliff_status, "EXPIRED")
        self.assertEqual(ex6a.expiry_date, "2026-12-11")
        self.assertEqual(ex6a.directive, "(EU) 2025/2364")

        for code in ("6(a)-I", "6(a)-II", "6(c)", "7(a)", "7(c)-I"):
            info = get_rohs_exemption_info(code)
            self.assertIsNotNone(info, code)
            assert info is not None
            self.assertEqual(info.cliff_status, "EXPIRING_2027_06_30", code)
            self.assertEqual(info.expiry_date, "2027-06-30", code)

        for code in (
            "7(a)-I",
            "7(a)-II",
            "7(a)-III",
            "7(a)-IV",
            "7(a)-V",
            "7(a)-VI",
            "7(a)-VII",
            "7(c)-V",
            "7(c)-VI",
        ):
            info = get_rohs_exemption_info(code)
            self.assertIsNotNone(info, code)
            assert info is not None
            self.assertEqual(info.cliff_status, "EXPIRING_2027_12_31", code)
            self.assertEqual(info.expiry_date, "2027-12-31", code)


class TestXmlSecurity(unittest.TestCase):
    def test_xxe_doctype_entity_bomb_explicitly_rejected(self) -> None:
        with self.assertRaises(UnsafeXmlError) as ctx:
            parse_material_declaration_xml(XXE_BOMB_XML, "xxe_bomb.xml")
        self.assertIn("DOCTYPE", str(ctx.exception).upper())

    def test_entity_only_rejected(self) -> None:
        bad = '<?xml version="1.0"?><!ENTITY x "y"><Root/>'
        with self.assertRaises(UnsafeXmlError):
            parse_xml_safe(bad)

    def test_nul_bytes_and_excessive_depth_rejected(self) -> None:
        with self.assertRaises(UnsafeXmlError):
            parse_xml_safe("<Root>\x00</Root>")
        deep = "<a>" * 70 + "</a>" * 70
        with self.assertRaises(UnsafeXmlError):
            parse_xml_safe(deep, max_depth=64)

    def test_malformed_and_empty_xml_raise_parse_error(self) -> None:
        with self.assertRaises(XmlParseError):
            parse_xml_safe("   ")
        with self.assertRaises(XmlParseError):
            parse_xml_safe("<MainDeclaration><Unclosed></MainDeclaration>")

    def test_doctype_inside_comment_does_not_false_positive(self) -> None:
        benign = '<?xml version="1.0"?><!-- note: <!DOCTYPE> disabled --><MainDeclaration/>'
        node = parse_xml_safe(benign)
        self.assertEqual(node.local_name, "maindeclaration")


class TestBundledFixturesAndScreener(unittest.TestCase):
    def test_fixture_1_ipc1752a_class_d_resistor(self) -> None:
        f1 = parse_material_declaration_file(
            FIXTURES_DIR / "HVRC-2512-1M0F_IPC1752A_ClassD.xml"
        )
        self.assertEqual(f1.metadata.standard, "IPC-1752A (Class D)")
        self.assertEqual(f1.metadata.supplier_name, "Kestrel Passive Components Corp.")
        self.assertEqual(f1.metadata.effective_date, "2026-11-18")
        self.assertEqual(len(f1.products), 1)
        self.assertEqual(f1.products[0].part_number, "HVRC-2512-1M0F")
        self.assertEqual(f1.products[0].declared_product_mass_mg, 58.5)
        self.assertEqual(f1.products[0].material_count, 3)

        rollup = screen_bom_declarations([f1])
        part = rollup.parts[0]
        self.assertEqual(part.rohs_status, "EXEMPT")
        self.assertEqual(part.rohs_exemptions, ["7(c)-I"])
        self.assertEqual(part.svhc_status, "HOMOG_REVIEW")
        self.assertFalse(part.claim_mismatch)
        self.assertEqual(part.overall_verdict, "EXEMPT_AUDIT")

        pbo = next(s for s in rollup.substances if s.cas_number == "1317-36-8")
        self.assertEqual(round(pbo.homogeneous_ppm or 0), 32000)
        self.assertEqual(pbo.rohs_flag, "ROHS_EXEMPT")
        self.assertEqual(pbo.svhc_flag, "SVHC_HOMOG_REVIEW")

    def test_fixture_2_ipc1752b_scip_connector(self) -> None:
        f2 = parse_material_declaration_file(
            FIXTURES_DIR / "PWR-HD40-12P_IPC1752B_SVHC.xml"
        )
        self.assertEqual(f2.metadata.standard, "IPC-1752B (Class D)")
        self.assertEqual(f2.metadata.supplier_name, "Nordic Interconnect Systems GmbH")
        self.assertEqual(len(f2.metadata.scip_safe_use), 1)
        self.assertEqual(len(f2.metadata.article_categories), 1)
        self.assertEqual(f2.products[0].declared_product_mass_mg, 10_000.0)

        rollup = screen_bom_declarations([f2])
        part = rollup.parts[0]
        self.assertEqual(part.rohs_status, "EXEMPT")
        self.assertIn("6(c)", part.rohs_exemptions)
        self.assertEqual(part.svhc_status, "ART33_ALERT")
        self.assertEqual(part.svhc_count_over_1000, 2)  # Lead 12,600 ppm + DBDPE 45,000 ppm
        self.assertEqual(part.pfas_status, "FLUOROPOLYMER_WATCH")
        self.assertEqual(part.overall_verdict, "ACTION_REQUIRED")

        dbdpe = next(s for s in rollup.substances if s.cas_number == "84852-53-9")
        self.assertEqual(round(dbdpe.article_ppm or 0), 45000)
        self.assertEqual(dbdpe.svhc_flag, "SVHC_ART33_ALERT")

        ptfe = next(s for s in rollup.substances if s.cas_number == "9002-84-0")
        self.assertEqual(ptfe.pfas_flag, "PFAS_FLUOROPOLYMER")

    def test_fixture_3_iec62474_clean_mlcc(self) -> None:
        f3 = parse_material_declaration_file(
            FIXTURES_DIR / "CGA3E2X7R1H104K_IEC62474.xml"
        )
        self.assertEqual(f3.metadata.standard, "IEC 62474 (Composition)")
        self.assertEqual(f3.metadata.supplier_name, "Aoba Ceramics & Capacitors Ltd.")
        self.assertEqual(f3.products[0].part_number, "CGA3E2X7R1H104K")
        self.assertEqual(f3.products[0].material_count, 3)
        self.assertEqual(len(f3.products[0].substances), 6)

        rollup = screen_bom_declarations([f3])
        part = rollup.parts[0]
        self.assertEqual(part.rohs_status, "COMPLIANT")
        self.assertEqual(part.svhc_status, "CLEAR")
        self.assertEqual(part.pfas_status, "CLEAR")
        self.assertEqual(part.overall_verdict, "COMPLIANT")
        self.assertEqual(len(rollup.alerts), 0)

    def test_cadmium_over_100ppm_fail_pfoa_pops_and_formula_neutralization(self) -> None:
        parsed_cd = parse_material_declaration_xml(CADMIUM_FAIL_XML, "cd_fail_iec62474.xml")
        self.assertEqual(parsed_cd.metadata.standard, "IEC 62474 (Compliance)")

        rollup = screen_bom_declarations([parsed_cd])
        part = rollup.parts[0]
        self.assertEqual(part.rohs_status, "FAIL")
        self.assertEqual(part.pfas_status, "RESTRICTED_FAIL")
        self.assertTrue(part.claim_mismatch)
        self.assertEqual(part.overall_verdict, "ACTION_REQUIRED")

        parts_csv = export_part_matrix_csv(rollup)
        self.assertIn("'=HYPERLINK", parts_csv)
        self.assertIn("CD-FAIL-100", parts_csv)
        self.assertIn("7440-43-9", export_all_substances_csv(rollup))
        self.assertIn("CRITICAL", export_alerts_csv(rollup))
        audit = json.loads(export_audit_json(rollup, include_substances=True))
        self.assertEqual(audit["executive"]["rohs_fail_parts"], 1)
        self.assertEqual(len(audit["substances"]), 2)

    def test_ipc1752a_class_c_and_custom_rsl_overlay(self) -> None:
        p = parse_material_declaration_xml(IPC1752A_CLASS_C_XML, "class_c.xml")
        self.assertEqual(p.metadata.standard, "IPC-1752A (Class C)")
        self.assertEqual(p.metadata.rohs_claim, "Compliant")
        r = screen_bom_declarations([p])
        self.assertEqual(r.parts[0].rohs_status, "EXEMPT")
        self.assertEqual(r.parts[0].rohs_exemptions, ["7(a)"])
        self.assertTrue(r.parts[0].claim_mismatch)

        entries, skipped = parse_custom_watchlist_csv(SAMPLE_CUSTOM_RSL_CSV)
        self.assertEqual(len(entries), 3)
        self.assertEqual(skipped, 0)
        parsed_demo = [
            parse_material_declaration_xml(fx.xml, fx.file_name) for fx in DEMO_XML_FIXTURES
        ]
        rollup = screen_bom_declarations(parsed_demo, custom_watchlist=entries)
        custom_alerts = [a for a in rollup.alerts if a.rule_engine == "Custom RSL"]
        self.assertGreaterEqual(len(custom_alerts), 2)

    def test_rohs_2027_cliff_expired_6a_and_subentry_7cv(self) -> None:
        p6a = parse_material_declaration_xml(EXPIRED_6A_XML, "expired_6a.xml")
        p7cv = parse_material_declaration_xml(SUBENTRY_7CV_XML, "subentry_7cv.xml")
        f1 = parse_material_declaration_file(FIXTURES_DIR / "HVRC-2512-1M0F_IPC1752A_ClassD.xml")

        rollup = screen_bom_declarations([f1, p6a, p7cv])
        part6a = next(p for p in rollup.parts if p.part_number == "STDF-M3X10-STL")
        self.assertEqual(part6a.rohs_status, "FAIL")
        self.assertEqual(part6a.rohs_cliff_status, "EXPIRED")
        self.assertEqual(part6a.earliest_exemption_expiry, "2026-12-11")
        self.assertEqual(part6a.overall_verdict, "ACTION_REQUIRED")

        expired_alert = next(
            a for a in rollup.alerts if a.finding_code == "ROHS_EXEMPTION_EXPIRED"
        )
        self.assertEqual(expired_alert.severity, "CRITICAL")
        self.assertEqual(expired_alert.exemption_expiry_date, "2026-12-11")
        self.assertEqual(expired_alert.exemption_directive, "(EU) 2025/2364")

        part7cv = next(p for p in rollup.parts if p.part_number == "HV-DIODE-7CV")
        self.assertEqual(part7cv.rohs_status, "EXEMPT")
        self.assertEqual(part7cv.rohs_cliff_status, "EXPIRING_2027_12_31")
        self.assertEqual(part7cv.earliest_exemption_expiry, "2027-12-31")

        self.assertEqual(rollup.executive.rohs_expired_parts, 1)
        self.assertEqual(rollup.executive.rohs_cliff_2027_jun_parts, 1)
        self.assertEqual(rollup.executive.rohs_cliff_2027_dec_parts, 1)
        self.assertEqual(rollup.executive.rohs_cliff_exposed_parts, 3)

        self.assertIn("ROHS_EXEMPTION_EXPIRED", export_alerts_csv(rollup))
        self.assertIn("2026-12-11", export_part_matrix_csv(rollup))


class TestCliBehaviorAndExitCodes(unittest.TestCase):
    def test_cli_demo_exits_0_and_links_bomxml(self) -> None:
        code, out, err = _run_cli(["demo"])
        self.assertEqual(code, 0, err)
        self.assertIn("HVRC-2512-1M0F", out)
        self.assertIn("PWR-HD40-12P", out)
        self.assertIn("CGA3E2X7R1H104K", out)
        self.assertIn("https://bomxml.cuhuuhoang.com", out)

    def test_cli_scan_exit_codes_for_ci_cd(self) -> None:
        # Clean MLCC -> exit 0
        code, out, err = _run_cli(
            ["scan", str(FIXTURES_DIR / "CGA3E2X7R1H104K_IEC62474.xml"), "--format", "json"]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["parts"][0]["overall_verdict"], "COMPLIANT")

        # Resistor with 7(c)-I exemption -> exit 0 default, exit 1 with --strict
        code_default, _, _ = _run_cli(
            ["scan", str(FIXTURES_DIR / "HVRC-2512-1M0F_IPC1752A_ClassD.xml")]
        )
        self.assertEqual(code_default, 0)
        code_strict, _, _ = _run_cli(
            [
                "scan",
                str(FIXTURES_DIR / "HVRC-2512-1M0F_IPC1752A_ClassD.xml"),
                "--fail-on",
                "strict",
            ]
        )
        self.assertEqual(code_strict, 1)

        # Connector with DBDPE SVHC Art. 33 >0.1% -> exit 1 default, exit 0 with --fail-on rohs-only
        code_svhc, _, _ = _run_cli(
            ["scan", str(FIXTURES_DIR / "PWR-HD40-12P_IPC1752B_SVHC.xml")]
        )
        self.assertEqual(code_svhc, 1)
        code_rohs_only, _, _ = _run_cli(
            [
                "scan",
                str(FIXTURES_DIR / "PWR-HD40-12P_IPC1752B_SVHC.xml"),
                "--fail-on",
                "rohs-only",
            ]
        )
        self.assertEqual(code_rohs_only, 0)

        # Directory scan across all 3 fixtures -> exit 1 (Connector SVHC Art. 33)
        code_dir, out_dir, _ = _run_cli(["scan", str(FIXTURES_DIR), "--format", "csv-parts"])
        self.assertEqual(code_dir, 1)
        self.assertIn("PWR-HD40-12P", out_dir)
        self.assertIn("HVRC-2512-1M0F", out_dir)
        self.assertIn("CGA3E2X7R1H104K", out_dir)

    def test_cli_stdin_cadmium_fail_and_xxe_rejection(self) -> None:
        # Cadmium 150 ppm via stdin -> exit 1 (RoHS FAIL)
        code_cd, out_cd, err_cd = _run_cli(
            ["scan", "-", "--format", "json"], stdin_bytes=CADMIUM_FAIL_XML.encode("utf-8")
        )
        self.assertEqual(code_cd, 1, err_cd)
        self.assertEqual(json.loads(out_cd)["parts"][0]["rohs_status"], "FAIL")

        # XXE bomb via stdin -> exit 2 (blocked!)
        code_xxe, _, err_xxe = _run_cli(
            ["scan", "-"], stdin_bytes=XXE_BOMB_XML.encode("utf-8")
        )
        self.assertEqual(code_xxe, 2)
        self.assertIn("DOCTYPE", err_xxe.upper())

    def test_cli_check_cas_and_info(self) -> None:
        code_cas, out_cas, _ = _run_cli(
            ["check-cas", "CAS 007439-92-1", "84852-53-9", "--format", "json"]
        )
        self.assertEqual(code_cas, 0)
        parsed = json.loads(out_cas)
        self.assertEqual(parsed[0]["cas"], "7439-92-1")
        self.assertTrue(parsed[0]["valid_check_digit"])
        self.assertIsNotNone(parsed[0]["rohs3"])
        self.assertIsNotNone(parsed[1]["reach_svhc"])

        code_info, out_info, _ = _run_cli(["info"])
        self.assertEqual(code_info, 0)
        self.assertIn("Feb 4, 2026", out_info)
        self.assertIn("2025/2364", out_info)
        self.assertIn("https://bomxml.cuhuuhoang.com", out_info)

    def test_cli_expired_6a_and_check_exemption_subcommand(self) -> None:
        # Expired 6(a) via stdin -> exit 1 under default and rohs-only
        code_exp, out_exp, err_exp = _run_cli(
            ["scan", "-", "--format", "json"], stdin_bytes=EXPIRED_6A_XML.encode("utf-8")
        )
        self.assertEqual(code_exp, 1, err_exp)
        data = json.loads(out_exp)
        self.assertEqual(data["executive"]["rohs_expired_parts"], 1)
        self.assertEqual(data["parts"][0]["rohs_cliff_status"], "EXPIRED")

        # Resistor with 7(c)-I Jun 30 2027 cliff -> exit 1 under --fail-on cliff-2027
        code_cliff, _, _ = _run_cli(
            [
                "scan",
                str(FIXTURES_DIR / "HVRC-2512-1M0F_IPC1752A_ClassD.xml"),
                "--fail-on",
                "cliff-2027",
            ]
        )
        self.assertEqual(code_cliff, 1)

        # check-exemption subcommand
        code_ex, out_ex, _ = _run_cli(
            ["check-exemption", "6(a)", "6(c)", "7(c)-I", "7(c)-V", "--format", "json"]
        )
        self.assertEqual(code_ex, 0)
        ex_list = json.loads(out_ex)
        self.assertEqual(ex_list[0]["cliff_status"], "EXPIRED")
        self.assertEqual(ex_list[1]["expiry_date"], "2027-06-30")
        self.assertEqual(ex_list[2]["cliff_status"], "EXPIRING_2027_06_30")
        self.assertEqual(ex_list[3]["cliff_status"], "EXPIRING_2027_12_31")

        # --fail-expired exits 1 on broad 6(a)
        code_ex_fail, _, _ = _run_cli(["check-exemption", "6(a)", "--fail-expired"])
        self.assertEqual(code_ex_fail, 1)

    def test_zero_pii_clean_room_audit(self) -> None:
        forbidden = [
            re.compile(r"@gmail\.com", re.IGNORECASE),
        ]
        for path in CLI_ROOT.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {".git", "__pycache__", ".venv", "dist", "build"} for part in path.parts):
                continue
            if path.name == "test_matdecl.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for rx in forbidden:
                self.assertIsNone(
                    rx.search(text),
                    f"Forbidden PII pattern {rx.pattern!r} found in {path}",
                )


if __name__ == "__main__":
    unittest.main()

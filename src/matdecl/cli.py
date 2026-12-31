"""Command-line interface for matdecl-xml (`matdecl`)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from ._version import __version__
from .fixtures import DEMO_XML_FIXTURES
from .formatters import (
    export_alerts_csv,
    export_all_substances_csv,
    export_audit_json,
    export_markdown_summary,
    export_part_matrix_csv,
    format_summary_table,
)
from .sarif import export_sarif_json
from .parser import (
    ParsedDeclarationFile,
    parse_material_declaration_file,
    parse_material_declaration_xml,
)
from .screener import BomRollupResult, screen_bom_declarations
from .substances import (
    DATABASE_STATS,
    PFAS_POPS_BY_CAS,
    REFERENCE_METADATA,
    ROHS3_BY_CAS,
    ROHS_EXEMPTIONS,
    SVHC_BY_CAS,
    CustomWatchEntry,
    get_rohs_exemption_info,
    is_valid_cas_number,
    normalize_cas,
    normalize_exemption_code,
    parse_custom_watchlist_csv,
)
from .xml_safe import UnsafeXmlError, XmlParseError

WEB_URL = "https://bomxml.cuhuuhoang.com"

_CLI_EPILOG = (
    "Exit codes (for hardware CI/CD):\n"
    "  0  All scanned declarations passed the selected compliance policy\n"
    "  1  Compliance failure detected (RoHS 3 FAIL, REACH SVHC Art. 33 >0.1%,\n"
    "     EU PFAS/POPs restriction exceedance, Custom RSL hit, or Claim Mismatch)\n"
    "  2  Invalid input, missing files, malformed XML, or blocked XXE/DOCTYPE payload\n\n"
    f"Browser-local 4-sheet Excel (.xlsx) BOM Rollup & Hardware Team packs: {WEB_URL}"
)


def _discover_xml_files(paths: Sequence[str], *, recursive: bool = True) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()

    for raw in paths:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Path not found: {raw}")
        if p.is_file():
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                found.append(p)
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.glob("*")
            xml_candidates = sorted(
                (item for item in iterator if item.is_file() and item.suffix.lower() == ".xml"),
                key=lambda item: str(item),
            )
            for item in xml_candidates:
                resolved = item.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    found.append(item)
        else:
            raise FileNotFoundError(f"Unsupported path type: {raw}")

    return found


def _load_custom_rsl(rsl_path: str | None) -> list[CustomWatchEntry]:
    if not rsl_path:
        return []
    csv_text = Path(rsl_path).read_text(encoding="utf-8")
    entries, _skipped = parse_custom_watchlist_csv(csv_text)
    return entries


FAIL_ON_POLICIES: tuple[str, ...] = (
    "action-required",
    "rohs",
    "rohs-only",
    "svhc",
    "cliff-2027",
    "any",
    "strict",
    "none",
)


def evaluate_fail_policy(rollup: BomRollupResult, fail_on: str) -> bool:
    """Evaluate whether a BOM rollup fails the chosen CI compliance gate policy."""
    policy = fail_on.strip().lower()
    if policy == "none":
        return False
    if policy in {"rohs", "rohs-only"}:
        return rollup.executive.rohs_fail_parts > 0 or rollup.executive.rohs_expired_parts > 0
    if policy == "svhc":
        return rollup.executive.svhc_art33_alert_parts > 0
    if policy == "cliff-2027":
        return (
            rollup.executive.rohs_fail_parts > 0
            or rollup.executive.rohs_cliff_exposed_parts > 0
            or any(p.overall_verdict == "ACTION_REQUIRED" for p in rollup.parts)
        )
    if policy in {"any", "strict"}:
        return any(p.overall_verdict != "COMPLIANT" for p in rollup.parts)
    if policy == "action-required":
        return any(p.overall_verdict == "ACTION_REQUIRED" for p in rollup.parts)
    raise ValueError(
        f"Unsupported fail-on policy {fail_on!r}. Expected one of: {', '.join(FAIL_ON_POLICIES)}"
    )


def _should_fail(rollup: BomRollupResult, fail_on: str) -> bool:
    return evaluate_fail_policy(rollup, fail_on)


def _render_output(
    rollup: BomRollupResult,
    *,
    fmt: str,
    include_substances: bool,
    quiet: bool,
    fail_on: str | None = None,
    failed: bool | None = None,
) -> str:
    if fmt == "json":
        return export_audit_json(rollup, include_substances=include_substances)
    if fmt == "sarif":
        return export_sarif_json(rollup)
    if fmt == "markdown":
        return export_markdown_summary(rollup, fail_on=fail_on, failed=failed)
    if fmt == "csv-parts":
        return export_part_matrix_csv(rollup)
    if fmt == "csv-substances":
        return export_all_substances_csv(rollup)
    if fmt == "csv-alerts":
        return export_alerts_csv(rollup)
    return format_summary_table(rollup, quiet=quiet)


def _emit_output(text: str, output_path: str | None) -> None:
    if output_path:
        Path(output_path).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _cmd_scan(args: argparse.Namespace) -> int:
    try:
        custom_rsl = _load_custom_rsl(args.rsl)
    except OSError as exc:
        sys.stderr.write(f"error: failed to read RSL CSV '{args.rsl}': {exc}\n")
        return 2

    parsed_files: list[ParsedDeclarationFile] = []

    if len(args.paths) == 1 and args.paths[0] == "-":
        raw_stdin = sys.stdin.buffer.read()
        try:
            parsed_files.append(parse_material_declaration_xml(raw_stdin, file_name="<stdin>.xml"))
        except (UnsafeXmlError, XmlParseError) as exc:
            sys.stderr.write(f"error: <stdin>: {exc}\n")
            return 2
    else:
        try:
            xml_paths = _discover_xml_files(args.paths, recursive=not args.no_recursive)
        except FileNotFoundError as exc:
            sys.stderr.write(f"error: {exc}\n")
            return 2

        if not xml_paths:
            sys.stderr.write("error: no .xml declaration files found in the specified paths.\n")
            return 2

        for fp in xml_paths:
            try:
                parsed_files.append(parse_material_declaration_file(fp))
            except (UnsafeXmlError, XmlParseError, OSError, UnicodeDecodeError) as exc:
                sys.stderr.write(f"error: {fp}: {exc}\n")
                return 2

    rollup = screen_bom_declarations(parsed_files, custom_watchlist=custom_rsl)
    failed = _should_fail(rollup, args.fail_on)
    rendered = _render_output(
        rollup,
        fmt=args.format,
        include_substances=args.include_substances,
        quiet=args.quiet,
        fail_on=args.fail_on,
        failed=failed,
    )
    try:
        _emit_output(rendered, args.output)
    except OSError as exc:
        sys.stderr.write(f"error: failed to write output '{args.output}': {exc}\n")
        return 2

    return 1 if failed else 0


def _cmd_demo(args: argparse.Namespace) -> int:
    try:
        custom_rsl = _load_custom_rsl(args.rsl)
    except OSError as exc:
        sys.stderr.write(f"error: failed to read RSL CSV '{args.rsl}': {exc}\n")
        return 2

    if args.write_fixtures:
        target_dir = Path(args.write_fixtures)
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            for fx in DEMO_XML_FIXTURES:
                (target_dir / fx.file_name).write_text(fx.xml, encoding="utf-8")
        except OSError as exc:
            sys.stderr.write(f"error: failed to write demo fixtures: {exc}\n")
            return 2
        if not args.quiet:
            sys.stderr.write(
                f"Wrote {len(DEMO_XML_FIXTURES)} synthetic XML declarations to {target_dir}\n"
            )

    parsed_files = [
        parse_material_declaration_xml(fx.xml, file_name=fx.file_name)
        for fx in DEMO_XML_FIXTURES
    ]
    rollup = screen_bom_declarations(parsed_files, custom_watchlist=custom_rsl)
    failed = _should_fail(rollup, args.fail_on)
    rendered = _render_output(
        rollup,
        fmt=args.format,
        include_substances=args.include_substances,
        quiet=args.quiet,
        fail_on=args.fail_on,
        failed=failed,
    )
    try:
        _emit_output(rendered, args.output)
    except OSError as exc:
        sys.stderr.write(f"error: failed to write output '{args.output}': {exc}\n")
        return 2

    return 1 if failed else 0


def _cmd_check_cas(args: argparse.Namespace) -> int:
    results = []
    for raw in args.cas_numbers:
        cas = normalize_cas(raw)
        valid = is_valid_cas_number(cas)
        rohs = ROHS3_BY_CAS.get(cas)
        svhc = SVHC_BY_CAS.get(cas)
        pfas = PFAS_POPS_BY_CAS.get(cas)
        results.append(
            {
                "input": raw,
                "cas": cas,
                "valid_check_digit": valid,
                "rohs3": (
                    {
                        "name": rohs.name,
                        "group": rohs.group,
                        "threshold_ppm": rohs.threshold_ppm,
                        "regulation": rohs.regulation,
                    }
                    if rohs
                    else None
                ),
                "reach_svhc": (
                    {
                        "name": svhc.name,
                        "ec": svhc.ec,
                        "added_date": svhc.added_date,
                        "reason": svhc.reason,
                        "threshold_ppm": svhc.threshold_ppm,
                    }
                    if svhc
                    else None
                ),
                "eu_pfas_pops": (
                    {
                        "name": pfas.name,
                        "category": pfas.category,
                        "threshold_ppm": pfas.threshold_ppm,
                        "regulation": pfas.regulation,
                    }
                    if pfas
                    else None
                ),
            }
        )

    if args.format == "json":
        sys.stdout.write(json.dumps(results, indent=2) + "\n")
    else:
        for item in results:
            flags = []
            if item["rohs3"]:
                flags.append(
                    f"RoHS 3 ({item['rohs3']['group']}, {item['rohs3']['threshold_ppm']:g} ppm)"
                )
            if item["reach_svhc"]:
                flags.append(
                    f"REACH SVHC ({item['reach_svhc']['added_date']}: {item['reach_svhc']['name']})"
                )
            if item["eu_pfas_pops"]:
                flags.append(
                    f"{item['eu_pfas_pops']['category']} ({item['eu_pfas_pops']['threshold_ppm']:g} ppm)"
                )
            status = "; ".join(flags) if flags else "Not listed in embedded watchlists"
            check_str = "valid" if item["valid_check_digit"] else "INVALID check-digit"
            sys.stdout.write(f"{item['cas']} [{check_str}] -> {status}\n")
    return 0


def _cmd_check_exemption(args: argparse.Namespace) -> int:
    results = []
    has_expired = False
    for raw in args.codes:
        norm = normalize_exemption_code(raw)
        info = get_rohs_exemption_info(norm)
        if info is not None:
            if info.cliff_status == "EXPIRED":
                has_expired = True
            results.append(
                {
                    "input": raw,
                    "code": info.code,
                    "known": True,
                    "cliff_status": info.cliff_status,
                    "expiry_date": info.expiry_date,
                    "directive": info.directive,
                    "scope": info.scope,
                    "status": info.status,
                    "replacement_hint": info.replacement_hint,
                }
            )
        else:
            results.append(
                {
                    "input": raw,
                    "code": norm,
                    "known": False,
                    "cliff_status": "UNKNOWN",
                    "expiry_date": None,
                    "directive": "",
                    "scope": "",
                    "status": "Not in embedded Annex III reference table — verify against Official Journal.",
                    "replacement_hint": "",
                }
            )

    if args.format == "json":
        sys.stdout.write(json.dumps(results, indent=2) + "\n")
    else:
        for item in results:
            if item["known"]:
                exp = item["expiry_date"] or "Active"
                sys.stdout.write(
                    f"{item['code']} [{item['cliff_status']} | expiry={exp} | {item['directive']}] -> {item['status']}\n"
                )
            else:
                sys.stdout.write(f"{item['code']} [UNKNOWN] -> {item['status']}\n")
    return 1 if (args.fail_expired and has_expired) else 0


def _cmd_info(args: argparse.Namespace) -> int:
    cliff_counts = {
        "expired": sum(1 for e in ROHS_EXEMPTIONS.values() if e.cliff_status == "EXPIRED"),
        "expiring_2027_06_30": sum(
            1 for e in ROHS_EXEMPTIONS.values() if e.cliff_status == "EXPIRING_2027_06_30"
        ),
        "expiring_2027_12_31": sum(
            1 for e in ROHS_EXEMPTIONS.values() if e.cliff_status == "EXPIRING_2027_12_31"
        ),
        "active": sum(1 for e in ROHS_EXEMPTIONS.values() if e.cliff_status == "ACTIVE"),
    }
    payload = {
        "package": "matdecl-xml",
        "version": __version__,
        "license": "MIT",
        "references": REFERENCE_METADATA,
        "database_stats": DATABASE_STATS,
        "rohs_cliff_radar": cliff_counts,
        "web_xlsx_rollup": WEB_URL,
    }
    if args.format == "json":
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    else:
        sys.stdout.write(
            f"matdecl-xml v{__version__} (MIT, zero dependencies, XXE-safe pure stdlib)\n"
            f"  RoHS 3 Reference : {REFERENCE_METADATA['rohs_version']} "
            f"({DATABASE_STATS['rohs_cas_count']} CAS across {DATABASE_STATS['rohs_group_count']} groups, "
            f"{DATABASE_STATS['exemption_count']} Annex III exemptions)\n"
            f"  2027 Cliff Radar : {cliff_counts['expired']} EXPIRED (6(a) Dec 2026) | "
            f"{cliff_counts['expiring_2027_06_30']} Jun 30, 2027 | "
            f"{cliff_counts['expiring_2027_12_31']} Dec 31, 2027 | "
            f"{cliff_counts['active']} Active\n"
            f"  REACH SVHC Index : {REFERENCE_METADATA['svhc_version']} "
            f"({DATABASE_STATS['svhc_cas_count']} electronics CAS indexed)\n"
            f"  EU PFAS / POPs   : {REFERENCE_METADATA['pfas_version']} "
            f"({DATABASE_STATS['pfas_pops_cas_count']} CAS)\n"
            f"  Web .xlsx Rollup : {WEB_URL} (100% browser-local batch Excel BOM rollup & EN IEC 63000 CoC)\n"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="matdecl",
        description=(
            "Zero-dependency, XXE-safe IPC-1752A/B & IEC 62474 Material Declaration XML parser "
            "and RoHS 3 / REACH SVHC (Feb 2026) / EU PFAS & POPs compliance screener."
        ),
        epilog=_CLI_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version", action="version", version=f"matdecl-xml {__version__}"
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # `matdecl scan`
    p_scan = subparsers.add_parser(
        "scan",
        help="Parse and screen one or more IPC-1752A/B or IEC 62474 XML files or directories",
    )
    p_scan.add_argument(
        "paths",
        nargs="+",
        help="XML file paths, directories to scan for *.xml, or '-' for stdin",
    )
    p_scan.add_argument(
        "-f",
        "--format",
        choices=("table", "json", "sarif", "markdown", "csv-parts", "csv-substances", "csv-alerts"),
        default="table",
        help="Output format (default: table)",
    )
    p_scan.add_argument(
        "-o",
        "--output",
        help="Write output report to file instead of stdout",
    )
    p_scan.add_argument(
        "--rsl",
        help="Path to optional Custom OEM RSL / SVHC CSV watchlist (cas,name,list,threshold_ppm,notes)",
    )
    p_scan.add_argument(
        "--fail-on",
        choices=FAIL_ON_POLICIES,
        default="action-required",
        help=(
            "CI failure policy controlling exit code 1 "
            "(default: action-required — fails on RoHS FAIL / EXPIRED 6(a), SVHC Art.33 >0.1%%, "
            "PFAS/POPs restricted fail, Custom RSL, or Claim Mismatch; rohs/rohs-only, svhc, "
            "cliff-2027, any/strict, none)"
        ),
    )
    p_scan.add_argument(
        "--include-substances",
        action="store_true",
        help="Include full substance-level rows in JSON output",
    )
    p_scan.add_argument(
        "--no-recursive",
        action="store_true",
        help="Do not recurse into subdirectories when scanning directories",
    )
    p_scan.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress header/footer banners in table output",
    )
    p_scan.set_defaults(func=_cmd_scan)

    # `matdecl demo`
    p_demo = subparsers.add_parser(
        "demo",
        help="Run bundled clean-room synthetic IPC-1752A, IPC-1752B + SCIP, and IEC 62474 fixtures",
    )
    p_demo.add_argument(
        "-f",
        "--format",
        choices=("table", "json", "sarif", "markdown", "csv-parts", "csv-substances", "csv-alerts"),
        default="table",
        help="Output format (default: table)",
    )
    p_demo.add_argument(
        "-o",
        "--output",
        help="Write output report to file instead of stdout",
    )
    p_demo.add_argument(
        "--rsl",
        help="Optional Custom OEM RSL / SVHC CSV watchlist to overlay on the demo fixtures",
    )
    p_demo.add_argument(
        "--write-fixtures",
        metavar="DIR",
        help="Write the 3 bundled synthetic XML fixture files to DIR before scanning",
    )
    p_demo.add_argument(
        "--fail-on",
        choices=("none", "action-required", "rohs", "rohs-only", "svhc", "cliff-2027", "any", "strict"),
        default="none",
        help="Exit-code policy for demo run (default: none so demo exits 0; set action-required or cliff-2027 to test CI exit 1)",
    )
    p_demo.add_argument(
        "--include-substances",
        action="store_true",
        help="Include full substance-level rows in JSON output",
    )
    p_demo.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress header/footer banners in table output",
    )
    p_demo.set_defaults(func=_cmd_demo)

    # `matdecl check-cas`
    p_cas = subparsers.add_parser(
        "check-cas",
        help="Validate CAS check digits and query embedded RoHS 3 / REACH SVHC / EU PFAS lists",
    )
    p_cas.add_argument("cas_numbers", nargs="+", help="One or more CAS Registry Numbers")
    p_cas.add_argument(
        "-f",
        "--format",
        choices=("table", "json"),
        default="table",
        help="Output format (default: table)",
    )
    p_cas.set_defaults(func=_cmd_check_cas)

    # `matdecl check-exemption`
    p_ex = subparsers.add_parser(
        "check-exemption",
        help="Inspect EU RoHS Annex III exemption expiry dates & 2027 cliff status ((EU) 2025/2364, 2025/1802, 2025/2363)",
    )
    p_ex.add_argument("codes", nargs="+", help="One or more RoHS Annex III codes (e.g., 6(a) 6(c) 7(c)-I 7(c)-V)")
    p_ex.add_argument(
        "-f",
        "--format",
        choices=("table", "json"),
        default="table",
        help="Output format (default: table)",
    )
    p_ex.add_argument(
        "--fail-expired",
        action="store_true",
        help="Exit with code 1 if any queried exemption is EXPIRED (e.g., broad 6(a))",
    )
    p_ex.set_defaults(func=_cmd_check_exemption)

    # `matdecl info`
    p_info = subparsers.add_parser(
        "info",
        help="Display embedded regulatory reference versions and database counts",
    )
    p_info.add_argument(
        "-f",
        "--format",
        choices=("table", "json"),
        default="table",
        help="Output format (default: table)",
    )
    p_info.set_defaults(func=_cmd_info)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))

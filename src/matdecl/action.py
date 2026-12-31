"""GitHub Action entrypoint for matdecl-xml (zero external dependencies, pure stdlib)."""

from __future__ import annotations

import glob
import os
from pathlib import Path
import shlex
import sys
from typing import Mapping

from .cli import FAIL_ON_POLICIES, _discover_xml_files, _load_custom_rsl, evaluate_fail_policy
from .formatters import (
    compute_overall_verdict,
    export_audit_json,
    export_markdown_summary,
    format_summary_table,
)
from .parser import ParsedDeclarationFile, parse_material_declaration_file
from .sarif import export_sarif_json
from .screener import screen_bom_declarations
from .xml_safe import UnsafeXmlError, XmlParseError


def _parse_bool(raw: str | None, *, default: bool = True) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _split_input_paths(raw: str) -> list[str]:
    text = raw.strip()
    if not text:
        return ["."]
    if "\n" in text:
        return [line.strip() for line in text.splitlines() if line.strip()]
    # Preserve a single existing path containing spaces
    if Path(text).exists():
        return [text]
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    return [t for t in tokens if t]


def _resolve_xml_targets(raw_targets: list[str], *, recursive: bool) -> list[Path]:
    expanded: list[str] = []
    for token in raw_targets:
        if any(ch in token for ch in ("*", "?", "[")):
            matches = sorted(glob.glob(token, recursive=True))
            if not matches:
                raise FileNotFoundError(f"Glob pattern matched no files: {token}")
            expanded.extend(matches)
        else:
            expanded.append(token)
    return _discover_xml_files(expanded, recursive=recursive)


def _write_github_output(output_file: str | None, values: dict[str, str]) -> None:
    if not output_file:
        return
    out_path = Path(output_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("a", encoding="utf-8") as fh:
        for key, val in values.items():
            clean_val = str(val)
            if "\n" in clean_val or "\r" in clean_val:
                delimiter = "MATDECL_EOF_8F2A9C"
                fh.write(f"{key}<<{delimiter}\n{clean_val}\n{delimiter}\n")
            else:
                fh.write(f"{key}={clean_val}\n")


def _write_step_summary(summary_file: str | None, markdown: str) -> None:
    if not summary_file:
        return
    path = Path(summary_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(markdown)
        if not markdown.endswith("\n"):
            fh.write("\n")


def _write_text_file(path_str: str, content: str) -> Path:
    target = Path(path_str)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _emit_error(
    message: str,
    *,
    github_output: str | None,
    github_step_summary: str | None,
    write_summary: bool,
) -> int:
    sys.stderr.write(f"error: {message}\n")
    _write_github_output(
        github_output,
        {
            "verdict": "ERROR",
            "expired-exemptions": "0",
            "cliff-2027-count": "0",
            "svhc-count": "0",
            "sarif-file": "",
            "json-file": "",
            "rohs-fail-count": "0",
            "total-parts": "0",
        },
    )
    if write_summary and github_step_summary:
        _write_step_summary(
            github_step_summary,
            (
                "## 🛡️ matdecl-xml — BOM Compliance Gate Error\n\n"
                f"❌ **Error:** `{message}`\n\n"
                "> Need a 100% browser-local Excel (`.xlsx`) BOM Rollup & EN IEC 63000 CoC? "
                "Open **[BomXML Rollup](https://bomxml.cuhuuhoang.com/)**.\n"
            ),
        )
    return 2


def run_action(
    env: Mapping[str, str] | None = None,
    *,
    base_dir: str | Path | None = None,
) -> int:
    """Execute the matdecl-xml GitHub Action using environment inputs."""
    source_env = os.environ if env is None else env
    work_dir = Path(base_dir) if base_dir is not None else Path.cwd()

    files_input = (source_env.get("INPUT_FILES") or "").strip()
    path_input = (source_env.get("INPUT_PATH") or "").strip()
    raw_target = files_input or path_input or "."

    fail_on = (source_env.get("INPUT_FAIL_ON") or "action-required").strip().lower()
    rsl_path = (source_env.get("INPUT_RSL") or "").strip() or None
    recursive = _parse_bool(source_env.get("INPUT_RECURSIVE"), default=True)
    sarif_output = (source_env.get("INPUT_SARIF_OUTPUT") or "").strip()
    json_output = (source_env.get("INPUT_JSON_OUTPUT") or "").strip()
    write_summary = _parse_bool(source_env.get("INPUT_SUMMARY"), default=True)

    github_output = (source_env.get("GITHUB_OUTPUT") or "").strip() or None
    github_step_summary = (source_env.get("GITHUB_STEP_SUMMARY") or "").strip() or None

    if fail_on not in FAIL_ON_POLICIES:
        return _emit_error(
            f"Unsupported fail-on policy '{fail_on}'. Allowed: {', '.join(FAIL_ON_POLICIES)}",
            github_output=github_output,
            github_step_summary=github_step_summary,
            write_summary=write_summary,
        )

    try:
        custom_rsl = _load_custom_rsl(rsl_path)
    except OSError as exc:
        return _emit_error(
            f"Failed to read RSL CSV '{rsl_path}': {exc}",
            github_output=github_output,
            github_step_summary=github_step_summary,
            write_summary=write_summary,
        )

    try:
        target_tokens = _split_input_paths(raw_target)
        xml_paths = _resolve_xml_targets(target_tokens, recursive=recursive)
    except FileNotFoundError as exc:
        return _emit_error(
            str(exc),
            github_output=github_output,
            github_step_summary=github_step_summary,
            write_summary=write_summary,
        )

    if not xml_paths:
        return _emit_error(
            f"No .xml declaration files found for target: {raw_target}",
            github_output=github_output,
            github_step_summary=github_step_summary,
            write_summary=write_summary,
        )

    parsed_files: list[ParsedDeclarationFile] = []
    for fp in xml_paths:
        try:
            parsed_files.append(parse_material_declaration_file(fp))
        except (UnsafeXmlError, XmlParseError, OSError, UnicodeDecodeError) as exc:
            return _emit_error(
                f"{fp}: {exc}",
                github_output=github_output,
                github_step_summary=github_step_summary,
                write_summary=write_summary,
            )

    rollup = screen_bom_declarations(parsed_files, custom_watchlist=custom_rsl)
    failed = evaluate_fail_policy(rollup, fail_on)
    verdict = compute_overall_verdict(rollup)
    ex = rollup.executive
    cliff_2027_count = ex.rohs_cliff_2027_jun_parts + ex.rohs_cliff_2027_dec_parts

    # Emit terminal table to action log
    sys.stdout.write(format_summary_table(rollup))

    sarif_written = ""
    if sarif_output:
        try:
            sarif_text = export_sarif_json(rollup, base_dir=work_dir)
            _write_text_file(sarif_output, sarif_text)
            sarif_written = sarif_output
        except OSError as exc:
            return _emit_error(
                f"Failed to write SARIF report '{sarif_output}': {exc}",
                github_output=github_output,
                github_step_summary=github_step_summary,
                write_summary=write_summary,
            )

    json_written = ""
    if json_output:
        try:
            json_text = export_audit_json(rollup, include_substances=True)
            _write_text_file(json_output, json_text)
            json_written = json_output
        except OSError as exc:
            return _emit_error(
                f"Failed to write JSON audit report '{json_output}': {exc}",
                github_output=github_output,
                github_step_summary=github_step_summary,
                write_summary=write_summary,
            )

    if write_summary and github_step_summary:
        md = export_markdown_summary(rollup, fail_on=fail_on, failed=failed)
        _write_step_summary(github_step_summary, md)

    _write_github_output(
        github_output,
        {
            "verdict": verdict,
            "expired-exemptions": str(ex.rohs_expired_parts),
            "cliff-2027-count": str(cliff_2027_count),
            "svhc-count": str(ex.svhc_art33_alert_parts),
            "sarif-file": sarif_written,
            "json-file": json_written,
            "rohs-fail-count": str(ex.rohs_fail_parts),
            "total-parts": str(ex.total_parts),
        },
    )

    if failed:
        sys.stderr.write(
            f"matdecl-xml gate failed under fail-on='{fail_on}' "
            f"(verdict={verdict}, rohs_fail={ex.rohs_fail_parts}, "
            f"expired_exemptions={ex.rohs_expired_parts}, "
            f"cliff_2027={cliff_2027_count}, svhc_art33={ex.svhc_art33_alert_parts}).\n"
        )
        return 1
    return 0


def main() -> int:
    return run_action()


if __name__ == "__main__":
    raise SystemExit(main())

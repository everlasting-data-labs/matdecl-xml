"""Unified IPC-1752A (Class C & D), IPC-1752B (+ SCIP), and IEC 62474 XML parser.

Normalizes mass and concentration units into homogeneous-material ppm and
article-level ppm/wt% for RoHS 3, REACH Article 33 / SCIP, and EU PFAS/POPs screening.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
from pathlib import Path
import re

from .substances import normalize_cas, normalize_exemption_code
from .xml_safe import (
    XmlNode,
    child_text,
    direct_children,
    find_all,
    find_first,
    first_direct_child,
    get_attr,
    parse_xml_safe,
)

_CAS_EXACT_RE = re.compile(r"^\d{2,7}-\d{2}-\d$")
_TRUE_RE = re.compile(r"^(?:true|yes|1)$", re.IGNORECASE)
_TRUTHY_COMPLIANT_RE = re.compile(r"^(?:true|yes|compliant|pass|1)$", re.IGNORECASE)
_FALSY_COMPLIANT_RE = re.compile(r"^(?:false|no|non[- ]?compliant|fail|0)$", re.IGNORECASE)
_NO_EXEMPTION_RE = re.compile(r"^(?:none|n/a|na|false|no|0)$", re.IGNORECASE)
_VER_1752B_RE = re.compile(r"^(?:2\.|3\.)")


@dataclass
class QueryStatement:
    statement: str
    response: str


@dataclass
class DeclarationMetadata:
    standard: str
    schema_version: str
    supplier_name: str
    supplier_id: str
    contact_name: str
    contact_email: str
    effective_date: str
    mode: str
    rohs_claim: str
    reach_claim: str
    scip_safe_use: list[str] = field(default_factory=list)
    article_categories: list[str] = field(default_factory=list)
    query_statements: list[QueryStatement] = field(default_factory=list)


@dataclass
class ParsedSubstanceRow:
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
    exemptions: list[str] = field(default_factory=list)
    above_threshold_declared: bool | None = None
    notes: str = ""


@dataclass
class ParsedProduct:
    part_number: str
    part_name: str
    requester_part_number: str
    version: str
    manufacturing_site: str
    unit_type: str
    declared_product_mass_mg: float | None
    computed_materials_mass_mg: float
    effective_product_mass_mg: float | None
    material_count: int
    substances: list[ParsedSubstanceRow] = field(default_factory=list)


@dataclass
class ParsedDeclarationFile:
    file_name: str
    file_size_bytes: int
    sha256: str
    metadata: DeclarationMetadata
    products: list[ParsedProduct] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_path: str = ""


def sha256_hex(data: str | bytes) -> str:
    """Compute SHA-256 hex digest over UTF-8 XML bytes for compliance audit traceability."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def convert_to_milligrams(value: float, uom_raw: str) -> float | None:
    """Convert a mass value + unit into milligrams (mg). Returns None for non-mass units."""
    if not math.isfinite(value) or value < 0:
        return None
    uom = re.sub(r"\s+", "", uom_raw.strip().lower())
    mapping: dict[str, float] = {
        "mg": 1.0,
        "milligram": 1.0,
        "milligrams": 1.0,
        "g": 1000.0,
        "gm": 1000.0,
        "gram": 1000.0,
        "grams": 1000.0,
        "kg": 1_000_000.0,
        "kilogram": 1_000_000.0,
        "kilograms": 1_000_000.0,
        "ug": 0.001,
        "µg": 0.001,
        "μg": 0.001,
        "mcg": 0.001,
        "microgram": 0.001,
        "micrograms": 0.001,
        "ng": 0.000001,
        "nanogram": 0.000001,
        "nanograms": 0.000001,
        "lb": 453_592.37,
        "lbs": 453_592.37,
        "pound": 453_592.37,
        "pounds": 453_592.37,
        "oz": 28_349.523125,
        "ounce": 28_349.523125,
        "ounces": 28_349.523125,
    }
    factor = mapping.get(uom)
    return value * factor if factor is not None else None


def convert_to_ppm(value: float, uom_raw: str) -> float | None:
    """Convert a concentration value + unit into ppm (1 wt% = 10,000 ppm; 1 ppb = 0.001 ppm)."""
    if not math.isfinite(value) or value < 0:
        return None
    uom = re.sub(r"\s+", "", uom_raw.strip().lower())
    mapping: dict[str, float] = {
        "ppm": 1.0,
        "mg/kg": 1.0,
        "ug/g": 1.0,
        "µg/g": 1.0,
        "ppb": 0.001,
        "ug/kg": 0.001,
        "µg/kg": 0.001,
        "%": 10_000.0,
        "wt%": 10_000.0,
        "%w/w": 10_000.0,
        "w/w%": 10_000.0,
        "percent": 10_000.0,
        "masspercent": 10_000.0,
        "pct": 10_000.0,
    }
    factor = mapping.get(uom)
    return value * factor if factor is not None else None


def _parse_num(raw: str | None) -> float | None:
    if not raw:
        return None
    cleaned = raw.strip().replace(",", "")
    if not cleaned:
        return None
    try:
        n = float(cleaned)
    except ValueError:
        return None
    return n if math.isfinite(n) else None


@dataclass
class _ExtractedMeasure:
    mass_mg: float | None = None
    ppm: float | None = None
    raw_value: float | None = None
    raw_unit: str = ""


def _extract_measure(node: XmlNode) -> _ExtractedMeasure:
    mass_mg: float | None = None
    ppm: float | None = None
    raw_value: float | None = None
    raw_unit = ""

    # 1. Direct <Amount>, <Mass>, <Concentration>, <MassPercent>, <Weight>
    amount_nodes = direct_children(
        node, "amount", "mass", "concentration", "masspercent", "weight"
    )
    for a in amount_nodes:
        ln = a.local_name
        if ln == "masspercent":
            v = _parse_num(get_attr(a, "value", "masspercent") or a.text)
            if v is not None:
                ppm = v * 10_000.0
                if raw_value is None:
                    raw_value = v
                    raw_unit = "%"
            continue

        v = _parse_num(get_attr(a, "value", "mass", "amount", "concentration") or a.text)
        if v is None:
            continue
        uom = get_attr(a, "uom", "unit", "unitofmeasure", "massuom", "massunitofmeasure")
        if not uom and ln == "mass":
            uom = child_text(node, "massunitofmeasure", "unitofmeasure", "uom") or "g"
        if not uom and ln == "concentration":
            uom = "ppm"
        if not uom:
            uom = "mg"

        as_mg = convert_to_milligrams(v, uom)
        as_ppm = convert_to_ppm(v, uom)
        if as_mg is not None and mass_mg is None:
            mass_mg = as_mg
            if raw_value is None:
                raw_value = v
                raw_unit = uom
        if as_ppm is not None and ppm is None:
            ppm = as_ppm
            if raw_value is None:
                raw_value = v
                raw_unit = uom

    # 2. Attributes directly on the node
    if mass_mg is None:
        attr_mass = _parse_num(get_attr(node, "mass", "weight", "amount"))
        if attr_mass is not None:
            uom = (
                get_attr(node, "massuom", "uom", "unit", "unitofmeasure", "massunitofmeasure")
                or "mg"
            )
            as_mg = convert_to_milligrams(attr_mass, uom)
            if as_mg is not None:
                mass_mg = as_mg
                if raw_value is None:
                    raw_value = attr_mass
                    raw_unit = uom

    if ppm is None:
        attr_pct = _parse_num(get_attr(node, "masspercent", "wtpercent", "percent"))
        if attr_pct is not None:
            ppm = attr_pct * 10_000.0
            if raw_value is None:
                raw_value = attr_pct
                raw_unit = "%"
        else:
            attr_conc = _parse_num(get_attr(node, "concentration", "ppm"))
            if attr_conc is not None:
                uom = get_attr(node, "concentrationuom", "concuom") or "ppm"
                as_ppm = convert_to_ppm(attr_conc, uom)
                if as_ppm is not None:
                    ppm = as_ppm
                    if raw_value is None:
                        raw_value = attr_conc
                        raw_unit = uom

    # 3. Check nested <Concentration> or <Percentage>
    if ppm is None:
        nested_pct = first_direct_child(node, "concentration", "percentage")
        if nested_pct is not None:
            v = _parse_num(get_attr(nested_pct, "value") or nested_pct.text)
            uom = get_attr(nested_pct, "uom", "unit") or "%"
            if v is not None:
                as_ppm = convert_to_ppm(v, uom)
                if as_ppm is not None:
                    ppm = as_ppm

    return _ExtractedMeasure(mass_mg=mass_mg, ppm=ppm, raw_value=raw_value, raw_unit=raw_unit)


def _extract_exemptions(node: XmlNode, inherited: list[str] | None = None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()

    def _add(code: str) -> None:
        if code and code not in seen:
            seen.add(code)
            out.append(code)

    for code in inherited or []:
        _add(code)

    def _push_raw(raw: str) -> None:
        if not raw:
            return
        for part in re.split(r"[;,|]+", raw):
            norm = normalize_exemption_code(part)
            if norm and not _NO_EXEMPTION_RE.match(norm):
                _add(norm)

    _push_raw(get_attr(node, "exemption", "exemptionid", "exemptioncode", "rohsexemption"))

    direct_ex_nodes = direct_children(
        node,
        "exemption",
        "exemptionref",
        "substanceexemption",
        "exemptionlist",
        "exemptions",
        "substancecatexemptionlist",
    )
    for ex_node in direct_ex_nodes:
        if ex_node.local_name in {"exemptionlist", "exemptions", "substancecatexemptionlist"}:
            inner = find_all(ex_node, "exemption", "exemptionref", "substanceexemption", "id", "code")
            for item in inner:
                _push_raw(get_attr(item, "identity", "id", "code", "name", "value") or item.text)
            if not inner and ex_node.text.strip():
                _push_raw(ex_node.text)
        else:
            _push_raw(get_attr(ex_node, "identity", "id", "code", "name", "value") or ex_node.text)

    return out


def _detect_standard(root: XmlNode) -> tuple[str, str]:
    ns_parts: list[str] = list(root.namespaces)
    if root.namespace:
        ns_parts.append(root.namespace)
    for k, v in root.attrs.items():
        kl = k.lower()
        if kl.startswith("xmlns") or "schemalocation" in kl:
            ns_parts.append(v)
    xmlns_all = " ".join(ns_parts).lower()
    root_ver = get_attr(root, "version", "schemadatabaseversion", "schemaversion")

    has_homog_mat = find_first(root, "homogeneousmateriallist", "homogeneousmaterial") is not None
    has_iec_mat = find_first(root, "material", "compositiondeclaration", "composition") is not None
    has_iec_signals = (
        root.local_name in {"iec62474declaration", "declaration"}
        or "iec62474" in xmlns_all
        or "std.iec.ch" in xmlns_all
        or find_first(
            root,
            "compositiondeclaration",
            "compliancedeclaration",
            "dslist",
            "dsl",
            "materialclasscode",
        )
        is not None
    )

    if has_iec_signals:
        is_comp = (
            find_first(
                root, "compositiondeclaration", "composition", "material", "homogeneousmaterial"
            )
            is not None
        )
        return (
            "IEC 62474 (Composition)" if is_comp else "IEC 62474 (Compliance)",
            root_ver or "IEC 62474",
        )

    is_1752b = (
        "1752b" in xmlns_all
        or find_first(
            root, "ipc-1752b", "ipc1752b", "articlecategorylist", "safeuselist", "substanceexemption"
        )
        is not None
        or (root.local_name == "maindeclaration" and bool(_VER_1752B_RE.match(root_ver)))
    )
    if is_1752b:
        return (
            "IPC-1752B (Class D)" if (has_homog_mat or has_iec_mat) else "IPC-1752B (Class C)",
            root_ver or "IPC-1752B",
        )

    is_1752a = (
        root.local_name in {"maindeclaration", "ipc1752a"}
        or "1752a" in xmlns_all
        or "ipc.org/3001" in xmlns_all
        or has_homog_mat
        or find_first(root, "substancecategorylist") is not None
    )
    if is_1752a:
        return (
            "IPC-1752A (Class D)" if has_homog_mat else "IPC-1752A (Class C)",
            root_ver or "IPC-1752A",
        )

    return "Generic Material XML", root_ver or "Unknown"


def _extract_metadata(root: XmlNode) -> DeclarationMetadata:
    standard, schema_version = _detect_standard(root)

    biz_info = find_first(root, "businessinfo", "documentinfo", "declarationinfo")
    decl_info = find_first(root, "declarationinfo")
    response_node = find_first(root, "response")
    supply_co = find_first(root, "supplycompany", "supplier", "responder", "company")
    contact_node = find_first(root, "contact", "authorizer")
    email_node = find_first(contact_node or biz_info or root, "email")

    supplier_name = (
        get_attr(supply_co, "name", "companyname")
        or child_text(supply_co, "companyname", "name")
        or get_attr(decl_info, "suppliername", "supplier", "companyname")
        or child_text(decl_info, "suppliername", "supplier", "companyname")
        or "Unspecified Supplier"
    )

    company_id_node = find_first(supply_co or biz_info or root, "companyid", "uniqueid")
    supplier_id = get_attr(company_id_node, "identity", "id", "value") or (
        company_id_node.text.strip() if company_id_node is not None else ""
    )

    contact_name = (
        get_attr(contact_node, "name")
        or child_text(contact_node, "name")
        or get_attr(decl_info, "contact", "contactname", "authorizer")
        or child_text(decl_info, "contact", "contactname")
        or ""
    )

    contact_email = (
        get_attr(email_node, "address", "email", "value")
        or (email_node.text.strip() if email_node is not None else "")
        or get_attr(contact_node, "email")
        or get_attr(decl_info, "email", "contactemail")
        or child_text(decl_info, "email", "contactemail")
        or ""
    )

    effective_date = (
        get_attr(response_node, "date", "effectivedate")
        or get_attr(decl_info, "effectivedate", "date", "declarationdate")
        or child_text(decl_info, "effectivedate", "date")
        or child_text(biz_info, "date", "effectivedate")
        or get_attr(find_first(root, "productid"), "effectivedate")
        or ""
    )

    mode = (
        get_attr(biz_info, "mode")
        or child_text(biz_info, "mode")
        or get_attr(decl_info, "class", "declarationclass")
        or "Distribute"
    )

    query_statements: list[QueryStatement] = []
    for q in find_all(root, "query", "querystatement", "statement"):
        stmt = get_attr(q, "statement", "name", "identity", "description") or child_text(
            q, "statement", "description"
        )
        resp = (
            get_attr(q, "response", "value", "answer")
            or child_text(q, "response", "value")
            or q.text.strip()
        )
        if stmt or resp:
            query_statements.append(QueryStatement(statement=stmt or "Statement", response=resp))

    rohs_claim = (
        get_attr(decl_info, "rohsstatement", "rohscompliance", "rohsstatus")
        or child_text(decl_info, "rohsstatement", "rohscompliance", "rohsstatus")
        or ""
    )
    reach_claim = (
        get_attr(decl_info, "reachstatement", "reachcompliance", "svhcstatus")
        or child_text(decl_info, "reachstatement", "reachcompliance", "svhcstatus")
        or ""
    )

    if not rohs_claim:
        for q in query_statements:
            if re.search(r"rohs|2011/65|2015/863", q.statement, re.IGNORECASE):
                r = q.response.lower()
                if "exempt" in r:
                    rohs_claim = "Compliant with Exemption"
                elif _TRUTHY_COMPLIANT_RE.match(r):
                    rohs_claim = "Compliant"
                elif _FALSY_COMPLIANT_RE.match(r):
                    rohs_claim = "Non-Compliant"
                else:
                    rohs_claim = q.response
                break

    if not reach_claim:
        for q in query_statements:
            if re.search(r"reach|svhc|candidate", q.statement, re.IGNORECASE):
                reach_claim = q.response
                break

    scip_safe_use: list[str] = []
    for su in find_all(root, "safeuse", "safeuseinstruction"):
        txt = get_attr(su, "instruction", "statement", "description", "value") or su.text.strip()
        if txt:
            scip_safe_use.append(txt)

    article_categories: list[str] = []
    for ac in find_all(root, "articlecategory"):
        parts = [
            p
            for p in (
                get_attr(ac, "identity", "code"),
                get_attr(ac, "name", "description") or ac.text.strip(),
            )
            if p
        ]
        if parts:
            article_categories.append(" — ".join(parts))

    return DeclarationMetadata(
        standard=standard,
        schema_version=schema_version,
        supplier_name=supplier_name,
        supplier_id=supplier_id,
        contact_name=contact_name,
        contact_email=contact_email,
        effective_date=effective_date,
        mode=mode,
        rohs_claim=rohs_claim,
        reach_claim=reach_claim,
        scip_safe_use=scip_safe_use,
        article_categories=article_categories,
        query_statements=query_statements,
    )


def _extract_substance_cas_and_name(sub_node: XmlNode) -> tuple[str, str]:
    name = (
        get_attr(sub_node, "name", "substancename")
        or child_text(sub_node, "substancename", "name")
        or "Unnamed Substance"
    )
    cas = get_attr(sub_node, "cas", "casnumber", "casrn", "identity") or child_text(
        sub_node, "casnumber", "cas", "casrn"
    )

    if not cas:
        id_nodes = direct_children(sub_node, "substanceid", "id", "uniqueid", "identifier")
        cas_node = next(
            (n for n in id_nodes if re.search(r"cas", get_attr(n, "authority", "type", "system"), re.IGNORECASE)),
            id_nodes[0] if id_nodes else None,
        )
        if cas_node is not None:
            cas = get_attr(cas_node, "identity", "id", "value", "number") or cas_node.text.strip()

    return normalize_cas(cas), name


@dataclass
class _ParseContext:
    sub_item_path: str
    material_name: str
    material_class: str
    material_mass_mg: float | None
    category_name: str
    inherited_exemptions: list[str]


def _parse_substances_from_container(
    container: XmlNode,
    context: _ParseContext,
    out_rows: list[ParsedSubstanceRow],
) -> None:
    # 1. Direct <Substance> children
    for sub in direct_children(container, "substance"):
        cas, name = _extract_substance_cas_and_name(sub)
        measure = _extract_measure(sub)
        group_from_child = child_text(sub, "substancegroup", "category") or get_attr(
            sub, "substancegroup", "category"
        )
        exemptions = _extract_exemptions(sub, context.inherited_exemptions)
        above_raw = get_attr(sub, "abovethresholdlevel", "abovethreshold", "present") or child_text(
            sub, "abovethresholdlevel"
        )
        above_declared = bool(_TRUE_RE.match(above_raw)) if above_raw else None
        notes = get_attr(sub, "comment", "notes", "description") or child_text(
            sub, "comment", "notes"
        )

        substance_mass_mg = measure.mass_mg
        homogeneous_ppm = measure.ppm

        if (
            homogeneous_ppm is None
            and substance_mass_mg is not None
            and context.material_mass_mg is not None
            and context.material_mass_mg > 0
        ):
            homogeneous_ppm = (substance_mass_mg / context.material_mass_mg) * 1_000_000.0
        elif (
            substance_mass_mg is None
            and homogeneous_ppm is not None
            and context.material_mass_mg is not None
            and context.material_mass_mg > 0
        ):
            substance_mass_mg = context.material_mass_mg * (homogeneous_ppm / 1_000_000.0)

        homogeneous_wt_pct = homogeneous_ppm / 10_000.0 if homogeneous_ppm is not None else None

        out_rows.append(
            ParsedSubstanceRow(
                sub_item_path=context.sub_item_path,
                material_name=context.material_name,
                material_class=context.material_class,
                material_mass_mg=context.material_mass_mg,
                substance_category=group_from_child or context.category_name or "General",
                substance_name=name,
                cas_number=cas,
                raw_amount_value=measure.raw_value,
                raw_amount_unit=measure.raw_unit,
                substance_mass_mg=substance_mass_mg,
                homogeneous_ppm=homogeneous_ppm,
                homogeneous_wt_pct=homogeneous_wt_pct,
                article_ppm=None,
                article_wt_pct=None,
                exemptions=exemptions,
                above_threshold_declared=above_declared,
                notes=notes,
            )
        )

    # 2. Category / DSL containers
    cat_containers = direct_children(
        container,
        "substancecategorylist",
        "substancecategory",
        "substancegroup",
        "substancegrouplist",
        "dslist",
        "dsl",
        "compliance",
        "compliancedeclaration",
    )
    for cc in cat_containers:
        ln = cc.local_name
        if ln in {"substancecategory", "substancegroup"}:
            cat_name = (
                get_attr(cc, "name", "description", "identity")
                or child_text(cc, "name", "substancegroupname")
                or context.category_name
            )
            cat_exemptions = _extract_exemptions(cc, context.inherited_exemptions)
            before_count = len(out_rows)
            _parse_substances_from_container(
                cc,
                _ParseContext(
                    sub_item_path=context.sub_item_path,
                    material_name=context.material_name,
                    material_class=context.material_class,
                    material_mass_mg=context.material_mass_mg,
                    category_name=cat_name,
                    inherited_exemptions=cat_exemptions,
                ),
                out_rows,
            )
            if len(out_rows) == before_count:
                measure = _extract_measure(cc)
                above_raw = get_attr(
                    cc, "abovethresholdlevel", "abovethreshold", "present"
                ) or child_text(cc, "abovethresholdlevel")
                cas_attr = normalize_cas(get_attr(cc, "cas", "casnumber", "identity"))
                if (
                    measure.mass_mg is not None
                    or measure.ppm is not None
                    or bool(_TRUE_RE.match(above_raw))
                ):
                    sub_mass_mg = measure.mass_mg
                    homog_ppm = measure.ppm
                    if (
                        homog_ppm is None
                        and sub_mass_mg is not None
                        and context.material_mass_mg
                        and context.material_mass_mg > 0
                    ):
                        homog_ppm = (sub_mass_mg / context.material_mass_mg) * 1_000_000.0
                    out_rows.append(
                        ParsedSubstanceRow(
                            sub_item_path=context.sub_item_path,
                            material_name=context.material_name,
                            material_class=context.material_class,
                            material_mass_mg=context.material_mass_mg,
                            substance_category=cat_name or "Declared Category",
                            substance_name=cat_name or "Category Declaration",
                            cas_number=cas_attr if _CAS_EXACT_RE.match(cas_attr) else "",
                            raw_amount_value=measure.raw_value,
                            raw_amount_unit=measure.raw_unit,
                            substance_mass_mg=sub_mass_mg,
                            homogeneous_ppm=homog_ppm,
                            homogeneous_wt_pct=homog_ppm / 10_000.0 if homog_ppm is not None else None,
                            article_ppm=None,
                            article_wt_pct=None,
                            exemptions=cat_exemptions,
                            above_threshold_declared=bool(_TRUE_RE.match(above_raw)) if above_raw else None,
                            notes="Category-level declaration (Class C / DSL)",
                        )
                    )
        elif ln in {"dslist", "dsl"}:
            for ds in direct_children(cc, "ds", "declarablesubstance", "substance", "substancegroup"):
                if ds.local_name in {"substancegroup", "substance"}:
                    _parse_substances_from_container(cc, context, out_rows)
                    break
                cas, name = _extract_substance_cas_and_name(ds)
                measure = _extract_measure(ds)
                exemptions = _extract_exemptions(ds, context.inherited_exemptions)
                above_raw = get_attr(
                    ds, "abovethresholdlevel", "abovethreshold", "present"
                ) or child_text(ds, "abovethresholdlevel")
                is_above = bool(_TRUE_RE.match(above_raw)) if above_raw else None
                if is_above is False and measure.mass_mg is None and measure.ppm is None:
                    continue
                homog_ppm = measure.ppm
                if (
                    homog_ppm is None
                    and measure.mass_mg is not None
                    and context.material_mass_mg
                    and context.material_mass_mg > 0
                ):
                    homog_ppm = (measure.mass_mg / context.material_mass_mg) * 1_000_000.0
                out_rows.append(
                    ParsedSubstanceRow(
                        sub_item_path=context.sub_item_path,
                        material_name=context.material_name,
                        material_class=context.material_class,
                        material_mass_mg=context.material_mass_mg,
                        substance_category=get_attr(ds, "substancegroup", "group")
                        or "IEC 62474 DSList",
                        substance_name=name,
                        cas_number=cas,
                        raw_amount_value=measure.raw_value,
                        raw_amount_unit=measure.raw_unit,
                        substance_mass_mg=measure.mass_mg,
                        homogeneous_ppm=homog_ppm,
                        homogeneous_wt_pct=homog_ppm / 10_000.0 if homog_ppm is not None else None,
                        article_ppm=None,
                        article_wt_pct=None,
                        exemptions=exemptions,
                        above_threshold_declared=is_above,
                        notes="IEC 62474 DSList entry",
                    )
                )
        else:
            _parse_substances_from_container(cc, context, out_rows)


def _parse_material_node(
    mat_node: XmlNode,
    sub_item_path: str,
    out_rows: list[ParsedSubstanceRow],
) -> float:
    mat_name = (
        get_attr(mat_node, "name", "materialname")
        or child_text(mat_node, "materialname", "name")
        or "Unnamed Material"
    )
    mat_class = (
        get_attr(mat_node, "materialgroupname", "materialclass", "classcode")
        or child_text(mat_node, "materialclasscode", "materialclass")
        or ""
    )
    measure = _extract_measure(mat_node)
    mat_exemptions = _extract_exemptions(mat_node)

    before_len = len(out_rows)
    _parse_substances_from_container(
        mat_node,
        _ParseContext(
            sub_item_path=sub_item_path,
            material_name=mat_name,
            material_class=mat_class,
            material_mass_mg=measure.mass_mg,
            category_name="",
            inherited_exemptions=mat_exemptions,
        ),
        out_rows,
    )

    effective_mat_mass = measure.mass_mg
    if effective_mat_mass is None:
        sum_sub = 0.0
        has_any = False
        for row in out_rows[before_len:]:
            if row.substance_mass_mg is not None:
                sum_sub += row.substance_mass_mg
                has_any = True
        if has_any and sum_sub > 0:
            effective_mat_mass = sum_sub
            for row in out_rows[before_len:]:
                row.material_mass_mg = effective_mat_mass
                if row.homogeneous_ppm is None and row.substance_mass_mg is not None:
                    row.homogeneous_ppm = (row.substance_mass_mg / effective_mat_mass) * 1_000_000.0
                    row.homogeneous_wt_pct = row.homogeneous_ppm / 10_000.0

    return effective_mat_mass if effective_mat_mass is not None else 0.0


@dataclass
class _WalkState:
    substances: list[ParsedSubstanceRow]
    material_count: int = 0
    sum_materials_mass_mg: float = 0.0
    declared_product_mass_mg: float | None = None


def _walk_product_hierarchy(node: XmlNode, path_prefix: str, state: _WalkState) -> None:
    for child in node.children:
        ln = child.local_name
        if ln in {"homogeneousmaterial", "material"}:
            state.material_count += 1
            mat_mass = _parse_material_node(child, path_prefix, state.substances)
            state.sum_materials_mass_mg += mat_mass
        elif ln in {
            "homogeneousmateriallist",
            "materialgroup",
            "materiallist",
            "materialcomposition",
            "composition",
            "compositiondeclaration",
        }:
            grp_name = get_attr(child, "name", "description")
            next_path = (
                f"{path_prefix} > {grp_name}" if (grp_name and path_prefix) else (grp_name or path_prefix)
            )
            _walk_product_hierarchy(child, next_path, state)
        elif ln in {"subitem", "subproduct", "productpart", "part"}:
            pid = first_direct_child(child, "productid")
            sub_name = (
                get_attr(pid, "itemname", "itemnumber")
                or get_attr(child, "name", "itemname", "itemnumber")
                or child_text(child, "productname", "name")
                or "Sub-Item"
            )
            next_path = f"{path_prefix} > {sub_name}" if path_prefix else sub_name
            _walk_product_hierarchy(child, next_path, state)
        elif ln in {
            "substancecategorylist",
            "dslist",
            "dsl",
            "compliance",
            "compliancedeclaration",
        }:
            before = len(state.substances)
            _parse_substances_from_container(
                node,
                _ParseContext(
                    sub_item_path=path_prefix,
                    material_name="Declared Part (Class C / Compliance)",
                    material_class="Product-Level",
                    material_mass_mg=state.declared_product_mass_mg,
                    category_name="",
                    inherited_exemptions=_extract_exemptions(node),
                ),
                state.substances,
            )
            if len(state.substances) > before:
                break


def _parse_single_product(prod_node: XmlNode, fallback_index: int) -> ParsedProduct:
    pid = first_direct_child(prod_node, "productid")

    part_number = (
        get_attr(pid, "itemnumber", "partnumber", "identity", "mpn")
        or get_attr(prod_node, "itemnumber", "partnumber", "id")
        or child_text(prod_node, "productitemnumber", "itemnumber", "partnumber", "mpn")
        or f"PART-{fallback_index + 1}"
    )
    part_name = (
        get_attr(pid, "itemname", "description", "name")
        or get_attr(prod_node, "itemname", "name", "description")
        or child_text(prod_node, "productname", "itemname", "description", "name")
        or part_number
    )
    requester_part_number = (
        get_attr(pid, "requesteritemnumber", "customerpartnumber")
        or child_text(prod_node, "requesteritemnumber")
        or ""
    )
    version = get_attr(pid, "version", "revision") or get_attr(prod_node, "version") or ""
    manufacturing_site = (
        get_attr(pid, "manufacturingsite", "site")
        or child_text(prod_node, "manufacturingsite")
        or ""
    )
    unit_type = get_attr(prod_node, "unittype") or get_attr(pid, "unittype") or "Each"

    pid_measure = _extract_measure(pid) if pid is not None else _ExtractedMeasure()
    prod_measure = _extract_measure(prod_node)
    declared_product_mass_mg = (
        pid_measure.mass_mg if pid_measure.mass_mg is not None else prod_measure.mass_mg
    )

    state = _WalkState(substances=[], declared_product_mass_mg=declared_product_mass_mg)
    _walk_product_hierarchy(prod_node, "", state)

    if not state.substances:
        _parse_substances_from_container(
            prod_node,
            _ParseContext(
                sub_item_path="",
                material_name="Declared Product",
                material_class="",
                material_mass_mg=declared_product_mass_mg,
                category_name="",
                inherited_exemptions=_extract_exemptions(prod_node),
            ),
            state.substances,
        )

    if declared_product_mass_mg is not None and declared_product_mass_mg > 0:
        effective_product_mass_mg: float | None = declared_product_mass_mg
    elif state.sum_materials_mass_mg > 0:
        effective_product_mass_mg = state.sum_materials_mass_mg
    else:
        effective_product_mass_mg = None

    for row in state.substances:
        if effective_product_mass_mg is not None and effective_product_mass_mg > 0:
            if row.substance_mass_mg is not None:
                row.article_ppm = (row.substance_mass_mg / effective_product_mass_mg) * 1_000_000.0
                row.article_wt_pct = row.article_ppm / 10_000.0
            elif row.homogeneous_ppm is not None and row.material_mass_mg is not None:
                derived_mass = row.material_mass_mg * (row.homogeneous_ppm / 1_000_000.0)
                row.substance_mass_mg = derived_mass
                row.article_ppm = (derived_mass / effective_product_mass_mg) * 1_000_000.0
                row.article_wt_pct = row.article_ppm / 10_000.0
            elif row.homogeneous_ppm is not None and state.material_count <= 1:
                row.article_ppm = row.homogeneous_ppm
                row.article_wt_pct = row.homogeneous_wt_pct
        elif row.homogeneous_ppm is not None and state.material_count <= 1:
            row.article_ppm = row.homogeneous_ppm
            row.article_wt_pct = row.homogeneous_wt_pct

    return ParsedProduct(
        part_number=part_number,
        part_name=part_name,
        requester_part_number=requester_part_number,
        version=version,
        manufacturing_site=manufacturing_site,
        unit_type=unit_type,
        declared_product_mass_mg=declared_product_mass_mg,
        computed_materials_mass_mg=state.sum_materials_mass_mg,
        effective_product_mass_mg=effective_product_mass_mg,
        material_count=max(state.material_count, 1 if state.substances else 0),
        substances=state.substances,
    )


def parse_material_declaration_xml(
    xml_input: str | bytes,
    file_name: str = "declaration.xml",
    *,
    source_path: str = "",
) -> ParsedDeclarationFile:
    """Parse a single IPC-1752A, IPC-1752B, or IEC 62474 XML declaration."""
    warnings: list[str] = []
    root = parse_xml_safe(xml_input)
    metadata = _extract_metadata(root)

    raw_bytes = xml_input.encode("utf-8") if isinstance(xml_input, str) else xml_input
    digest = sha256_hex(raw_bytes)
    file_size_bytes = len(raw_bytes)

    product_nodes: list[XmlNode] = []

    def _collect_top_products(node: XmlNode) -> None:
        for ch in node.children:
            if ch.local_name == "product":
                product_nodes.append(ch)
            else:
                _collect_top_products(ch)

    if root.local_name == "product":
        product_nodes.append(root)
    else:
        _collect_top_products(root)

    products: list[ParsedProduct] = []
    if product_nodes:
        for idx, p_node in enumerate(product_nodes):
            products.append(_parse_single_product(p_node, idx))
    else:
        synthetic_prod = _parse_single_product(root, 0)
        if synthetic_prod.substances:
            stem = re.sub(r"\.xml$", "", file_name, flags=re.IGNORECASE)
            synthetic_prod.part_number = stem
            synthetic_prod.part_name = stem
            products.append(synthetic_prod)
            warnings.append(
                "No <Product> element found; extracted materials directly from root declaration."
            )
        else:
            warnings.append("No <Product> or <Substance> declarations detected in this XML file.")

    for p in products:
        if (
            p.declared_product_mass_mg is not None
            and p.declared_product_mass_mg > 0
            and p.computed_materials_mass_mg > 0
        ):
            ratio = p.computed_materials_mass_mg / p.declared_product_mass_mg
            if ratio < 0.85 or ratio > 1.15:
                warnings.append(
                    f"Part {p.part_number}: sum of material masses ({p.computed_materials_mass_mg:.3f} mg) "
                    f"differs from declared product mass ({p.declared_product_mass_mg:.3f} mg) "
                    f"by {(ratio - 1.0) * 100.0:.1f}%."
                )

    return ParsedDeclarationFile(
        file_name=file_name,
        file_size_bytes=file_size_bytes,
        sha256=digest,
        metadata=metadata,
        products=products,
        warnings=warnings,
        source_path=source_path,
    )


def parse_material_declaration_file(path: str | Path) -> ParsedDeclarationFile:
    """Read an XML declaration file from disk and parse it safely."""
    file_path = Path(path)
    raw = file_path.read_bytes()
    return parse_material_declaration_xml(
        raw,
        file_name=file_path.name,
        source_path=str(file_path),
    )

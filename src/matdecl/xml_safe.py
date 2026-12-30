"""Hardened, XXE-safe pure-stdlib XML parser built on expat + xml.etree.ElementTree.

Defense-in-depth protections:
1. Input size limit (default 25 MiB) and NUL-byte rejection.
2. Explicit pre-parse scan (defused-style) rejecting <!DOCTYPE, <!ENTITY, <!ELEMENT,
   <!ATTLIST, and <!NOTATION outside comments/CDATA before ElementTree parses.
3. Direct expat handler hooks forbidding DOCTYPE, ENTITY, NOTATION, and external
   entity callbacks even if obfuscated.
4. Enforced caps on element count (250,000) and nesting depth (64).
5. Clean namespace-agnostic XmlNode model preserving all declared xmlns URIs.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import re
import xml.etree.ElementTree as ET
from xml.parsers import expat

MAX_XML_BYTES = 25 * 1024 * 1024
MAX_DEPTH = 64
MAX_NODES = 250_000

_NS_SEP = "}"
_COMMENT_OR_CDATA_RE = re.compile(r"<!--.*?-->|<!\[CDATA\[.*?\]\]>", re.DOTALL)
_FORBIDDEN_DTD_RE = re.compile(
    r"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)\b", re.IGNORECASE
)


class UnsafeXmlError(ValueError):
    """Raised when XML contains forbidden DTD/XXE/entity-expansion constructs or exceeds limits."""


class XmlParseError(ValueError):
    """Raised when XML is empty or structurally malformed."""


@dataclass
class XmlNode:
    """Namespace-agnostic lightweight XML DOM node."""

    tag: str
    local_name: str
    namespace: str = ""
    namespaces: list[str] = field(default_factory=list)
    attrs: dict[str, str] = field(default_factory=dict)
    attrs_lower: dict[str, str] = field(default_factory=dict)
    children: list["XmlNode"] = field(default_factory=list)
    text: str = ""


def _split_ns_name(raw_name: str) -> tuple[str, str]:
    """Split expat 'uri}LocalName', '{uri}LocalName', or 'prefix:LocalName'."""
    if _NS_SEP in raw_name:
        ns, local = raw_name.rsplit(_NS_SEP, 1)
        if ns.startswith("{"):
            ns = ns[1:]
        return ns, local
    if ":" in raw_name:
        _, local = raw_name.rsplit(":", 1)
        return "", local
    return "", raw_name


def _decode_xml_input(raw_xml: str | bytes, max_bytes: int) -> str:
    if isinstance(raw_xml, bytes):
        if len(raw_xml) > max_bytes:
            raise UnsafeXmlError(
                f"XML payload size ({len(raw_xml):,} bytes) exceeds limit ({max_bytes:,} bytes)."
            )
        if raw_xml.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw_xml.decode("utf-16")
        elif raw_xml.startswith(b"\xef\xbb\xbf"):
            text = raw_xml[3:].decode("utf-8")
        else:
            text = raw_xml.decode("utf-8")
    elif isinstance(raw_xml, str):
        encoded_len = len(raw_xml.encode("utf-8"))
        if encoded_len > max_bytes:
            raise UnsafeXmlError(
                f"XML payload size ({encoded_len:,} bytes) exceeds limit ({max_bytes:,} bytes)."
            )
        text = raw_xml[1:] if raw_xml.startswith("\ufeff") else raw_xml
    else:
        raise XmlParseError("XML input must be str or bytes.")

    if "\x00" in text:
        raise UnsafeXmlError("XML input contains illegal NUL bytes.")
    if not text.strip():
        raise XmlParseError("Empty XML input.")
    return text


def _reject_forbidden_dtd(xml_text: str) -> None:
    """Explicitly reject <!DOCTYPE / <!ENTITY / DTD declarations before ElementTree parses."""
    scrubbed = _COMMENT_OR_CDATA_RE.sub("", xml_text)
    match = _FORBIDDEN_DTD_RE.search(scrubbed)
    if match:
        token = match.group(0).strip()
        raise UnsafeXmlError(
            f"Forbidden XML construct '{token}' detected — DTD, DOCTYPE, and ENTITY declarations "
            "are rejected to prevent XXE and entity-expansion attacks."
        )


def _convert_element(
    elem: ET.Element,
    depth: int,
    counter: list[int],
    all_namespaces: list[str],
    max_depth: int,
    max_nodes: int,
) -> XmlNode:
    if depth > max_depth:
        raise UnsafeXmlError(
            f"XML exceeds maximum allowed nesting depth ({max_depth})."
        )
    counter[0] += 1
    if counter[0] > max_nodes:
        raise UnsafeXmlError(
            f"XML exceeds maximum allowed element limit ({max_nodes:,})."
        )

    ns, local = _split_ns_name(elem.tag)
    attrs: dict[str, str] = {}
    attrs_lower: dict[str, str] = {}

    for k, v in elem.attrib.items():
        _, attr_local = _split_ns_name(k)
        attrs[attr_local] = v
        attrs_lower[attr_local.lower()] = v
        attrs_lower[k.lower()] = v

    text_parts: list[str] = []
    if elem.text:
        text_parts.append(elem.text)

    children: list[XmlNode] = []
    for child in elem:
        children.append(
            _convert_element(
                child, depth + 1, counter, all_namespaces, max_depth, max_nodes
            )
        )
        if child.tail:
            text_parts.append(child.tail)

    return XmlNode(
        tag=local,
        local_name=local.lower(),
        namespace=ns,
        namespaces=all_namespaces if depth == 1 else [],
        attrs=attrs,
        attrs_lower=attrs_lower,
        children=children,
        text="".join(text_parts),
    )


def parse_xml_safe(
    raw_xml: str | bytes,
    *,
    max_bytes: int = MAX_XML_BYTES,
    max_depth: int = MAX_DEPTH,
    max_nodes: int = MAX_NODES,
) -> XmlNode:
    """Parse XML strictly rejecting XXE, DTD, ENTITY declarations, and pathological nesting."""
    xml_text = _decode_xml_input(raw_xml, max_bytes=max_bytes)

    # Layer 1: explicit defused-style pre-parse DTD/ENTITY rejection before ElementTree
    _reject_forbidden_dtd(xml_text)

    # Layer 2: hardened expat parser feeding xml.etree.ElementTree.TreeBuilder
    declared_namespaces: list[str] = []
    seen_ns: set[str] = set()
    builder = ET.TreeBuilder()
    depth_cur = 0
    nodes_cur = 0

    def _forbid_doctype(*_args: object, **_kwargs: object) -> None:
        raise UnsafeXmlError("DTD / DOCTYPE declarations are forbidden.")

    def _forbid_entity(*_args: object, **_kwargs: object) -> None:
        raise UnsafeXmlError("XML ENTITY declarations are forbidden.")

    def _forbid_notation(*_args: object, **_kwargs: object) -> None:
        raise UnsafeXmlError("XML NOTATION declarations are forbidden.")

    def _forbid_external(*_args: object, **_kwargs: object) -> int:
        raise UnsafeXmlError("External XML entity references are forbidden.")

    def _record_namespace(_prefix: str | None, uri: str | None) -> None:
        if uri and uri not in seen_ns:
            seen_ns.add(uri)
            declared_namespaces.append(uri)

    def _start_elem(name: str, attrs: dict[str, str]) -> None:
        nonlocal depth_cur, nodes_cur
        depth_cur += 1
        nodes_cur += 1
        if depth_cur > max_depth:
            raise UnsafeXmlError(
                f"XML exceeds maximum allowed nesting depth ({max_depth})."
            )
        if nodes_cur > max_nodes:
            raise UnsafeXmlError(
                f"XML exceeds maximum allowed element limit ({max_nodes:,})."
            )
        builder.start(name, attrs)

    def _end_elem(name: str) -> None:
        nonlocal depth_cur
        depth_cur -= 1
        builder.end(name)

    def _char_data(data: str) -> None:
        builder.data(data)

    expat_parser = expat.ParserCreate(encoding="utf-8", namespace_separator=_NS_SEP)
    expat_parser.buffer_text = True
    expat_parser.StartDoctypeDeclHandler = _forbid_doctype
    expat_parser.EntityDeclHandler = _forbid_entity
    expat_parser.UnparsedEntityDeclHandler = _forbid_entity
    expat_parser.NotationDeclHandler = _forbid_notation
    expat_parser.ExternalEntityRefHandler = _forbid_external
    expat_parser.StartNamespaceDeclHandler = _record_namespace
    expat_parser.StartElementHandler = _start_elem
    expat_parser.EndElementHandler = _end_elem
    expat_parser.CharacterDataHandler = _char_data
    if hasattr(expat_parser, "SetParamEntityParsing"):
        expat_parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    try:
        expat_parser.Parse(xml_text.encode("utf-8"), True)
        root_elem = builder.close()
    except UnsafeXmlError:
        raise
    except (ET.ParseError, expat.ExpatError) as exc:
        raise XmlParseError(f"Malformed XML: {exc}") from exc

    if root_elem is None:
        raise XmlParseError("No root XML element found.")

    counter = [0]
    return _convert_element(
        root_elem,
        depth=1,
        counter=counter,
        all_namespaces=declared_namespaces,
        max_depth=max_depth,
        max_nodes=max_nodes,
    )


def get_attr(node: XmlNode | None, *names: str) -> str:
    """Return the first non-empty matching attribute value (case-insensitive)."""
    if node is None:
        return ""
    for name in names:
        val = node.attrs_lower.get(name.lower())
        if val is not None and val.strip() != "":
            return val.strip()
    return ""


def direct_children(node: XmlNode | None, *local_names: str) -> list[XmlNode]:
    """Return direct child elements matching any of the given local names."""
    if node is None:
        return []
    if not local_names:
        return list(node.children)
    targets = {n.lower() for n in local_names}
    return [c for c in node.children if c.local_name in targets]


def first_direct_child(node: XmlNode | None, *local_names: str) -> XmlNode | None:
    """Return the first direct child matching any of the given local names."""
    if node is None:
        return None
    targets = {n.lower() for n in local_names}
    for child in node.children:
        if child.local_name in targets:
            return child
    return None


def find_all(node: XmlNode | None, *local_names: str) -> list[XmlNode]:
    """Depth-first search returning all descendants matching any local name."""
    if node is None:
        return []
    targets = {n.lower() for n in local_names}
    out: list[XmlNode] = []
    stack = list(reversed(node.children))
    while stack:
        cur = stack.pop()
        if cur.local_name in targets:
            out.append(cur)
        for child in reversed(cur.children):
            stack.append(child)
    return out


def find_first(node: XmlNode | None, *local_names: str) -> XmlNode | None:
    """Breadth-first search returning the first descendant matching any local name."""
    if node is None:
        return None
    targets = {n.lower() for n in local_names}
    queue: deque[XmlNode] = deque(node.children)
    while queue:
        cur = queue.popleft()
        if cur.local_name in targets:
            return cur
        queue.extend(cur.children)
    return None


def child_text(node: XmlNode | None, *local_names: str) -> str:
    """Return trimmed text of the first direct child matching any local name."""
    child = first_direct_child(node, *local_names)
    return child.text.strip() if child is not None else ""

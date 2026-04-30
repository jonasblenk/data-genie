from __future__ import annotations

from io import BytesIO
from typing import Any
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from app.connectors.common import normalize_optional_string

_XML_NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "doc_rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def build_google_sheet_range(title: str) -> str:
    escaped_title = title.replace("'", "''")
    return f"'{escaped_title}'"


def extract_google_sheet_title_from_range(range_name: str | None) -> str | None:
    normalized_range = normalize_optional_string(range_name)
    if normalized_range is None:
        return None
    if normalized_range.startswith("'"):
        closing_index = normalized_range.find("'", 1)
        if closing_index > 0:
            return normalized_range[1:closing_index].replace("''", "'")
    if "!" in normalized_range:
        return normalized_range.split("!", 1)[0]
    return normalized_range


def google_sheet_sort_key(sheet: dict[str, Any]) -> int:
    properties = sheet.get("properties")
    if not isinstance(properties, dict):
        return 0
    index = properties.get("index")
    return index if isinstance(index, int) else 0


def render_google_sheet_xlsx_export(content: bytes) -> str:
    try:
        with ZipFile(BytesIO(content)) as archive:
            shared_strings = read_xlsx_shared_strings(archive)
            sheets = read_xlsx_sheet_entries(archive)
            rendered_sheets: list[str] = []
            for title, worksheet_path in sheets:
                rendered_rows = read_xlsx_rows(
                    archive,
                    worksheet_path=worksheet_path,
                    shared_strings=shared_strings,
                )
                if rendered_rows:
                    rendered_sheets.append("\n".join([f"Sheet: {title}", *rendered_rows]))
    except (BadZipFile, ElementTree.ParseError, KeyError, ValueError) as exc:
        raise ValueError("Invalid XLSX spreadsheet export payload.") from exc

    if not rendered_sheets:
        return ""
    return "\n\n".join(rendered_sheets).strip()


def read_xlsx_shared_strings(archive: ZipFile) -> list[str]:
    try:
        payload = archive.read("xl/sharedStrings.xml")
    except KeyError:
        return []

    root = ElementTree.fromstring(payload)
    values: list[str] = []
    for node in root.findall("main:si", _XML_NS):
        text_parts = [part.text or "" for part in node.findall(".//main:t", _XML_NS)]
        values.append("".join(text_parts))
    return values


def read_xlsx_sheet_entries(archive: ZipFile) -> list[tuple[str, str]]:
    workbook_root = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    rels_root = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))

    relationship_targets: dict[str, str] = {}
    for relationship in rels_root.findall("rel:Relationship", _XML_NS):
        relationship_id = normalize_optional_string(relationship.get("Id"))
        target = normalize_optional_string(relationship.get("Target"))
        if relationship_id and target:
            relationship_targets[relationship_id] = target

    sheets: list[tuple[str, str, int]] = []
    for index, sheet in enumerate(workbook_root.findall("main:sheets/main:sheet", _XML_NS)):
        title = normalize_optional_string(sheet.get("name"))
        relationship_id = normalize_optional_string(sheet.get(f"{{{_XML_NS['doc_rel']}}}id"))
        if not title or not relationship_id:
            continue
        target = relationship_targets.get(relationship_id)
        if not target:
            continue
        worksheet_path = target.removeprefix("/xl/")
        if not worksheet_path.startswith("xl/"):
            worksheet_path = f"xl/{worksheet_path.removeprefix('/')}"
        sheets.append((title, worksheet_path, index))

    return [(title, worksheet_path) for title, worksheet_path, _ in sheets]


def read_xlsx_rows(
    archive: ZipFile,
    *,
    worksheet_path: str,
    shared_strings: list[str],
) -> list[str]:
    worksheet_root = ElementTree.fromstring(archive.read(worksheet_path))
    rendered_rows: list[str] = []
    for row in worksheet_root.findall("main:sheetData/main:row", _XML_NS):
        cells: list[str] = []
        for cell in row.findall("main:c", _XML_NS):
            cells.append(read_xlsx_cell_value(cell, shared_strings=shared_strings).strip())
        if any(cells):
            rendered_rows.append(" | ".join(cells))
    return rendered_rows


def read_xlsx_cell_value(cell: ElementTree.Element, *, shared_strings: list[str]) -> str:
    cell_type = normalize_optional_string(cell.get("t"))
    if cell_type == "inlineStr":
        text_parts = [part.text or "" for part in cell.findall(".//main:t", _XML_NS)]
        return "".join(text_parts)

    value_node = cell.find("main:v", _XML_NS)
    value = "" if value_node is None or value_node.text is None else value_node.text
    if cell_type == "s":
        index = read_google_sheet_sort_index(value, default=-1)
        if 0 <= index < len(shared_strings):
            return shared_strings[index]
        return ""
    if cell_type == "b":
        return "TRUE" if value == "1" else "FALSE"
    return value


def read_google_sheet_sort_index(value: object, *, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default
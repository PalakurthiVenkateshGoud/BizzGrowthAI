import csv
import io
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET
from typing import Iterable

MAX_FILE_BYTES_EXACT = 10 * 1024 * 1024
MAX_DATA_ROWS = 10_000
MAX_WORKSHEETS = 10
MAX_COLUMNS = 1_000
MAX_CELL_CHARS = 32_768
MAX_XLSX_XML_BYTES = 100 * 1024 * 1024


class ImportFileError(ValueError):
    pass


def validate_upload_metadata(
    *,
    filename: str,
    content_type: str | None,
    content: bytes,
) -> str:
    if len(content) > MAX_FILE_BYTES_EXACT:
        raise ImportFileError("File exceeds the 10 MB limit.")
    if not content:
        raise ImportFileError("File is empty.")

    clean_name = filename.strip().lower()
    if "/" in clean_name or "\\" in clean_name or "\x00" in clean_name:
        raise ImportFileError("Invalid file name.")
    if clean_name.endswith(".csv"):
        file_format = "csv"
        if content.startswith(b"\xef\xbb\xbf"):
            content = content[3:]
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            raise ImportFileError("CSV must be UTF-8 encoded.") from None
    elif clean_name.endswith(".xlsx"):
        file_format = "xlsx"
        if not (
            content.startswith(b"PK\x03\x04")
            or content.startswith(b"PK\x05\x06")
            or content.startswith(b"PK\x07\x08")
        ):
            raise ImportFileError("Invalid XLSX file.")
    else:
        raise ImportFileError("Only CSV and XLSX files are supported.")

    if content_type:
        expected = {
            "csv": {"text/csv", "application/csv", "application/vnd.ms-excel"},
            "xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
        }[file_format]
        if content_type.split(";", 1)[0].strip().lower() not in expected:
            raise ImportFileError("File type does not match the file format.")
    return file_format


def parse_csv(content: bytes) -> tuple[list[str], list[tuple[int, dict[str, object]]]]:
    if content.startswith(b"\xef\xbb\xbf"):
        content = content[3:]
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise ImportFileError("CSV must be UTF-8 encoded.") from None
    if "\x00" in text:
        raise ImportFileError("CSV contains invalid control characters.")

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        headers = next(reader)
    except StopIteration:
        raise ImportFileError("CSV is empty.") from None
    except csv.Error:
        raise ImportFileError("CSV is malformed.") from None
    if not headers or any(not header.strip() for header in headers):
        raise ImportFileError("CSV has missing headers.")
    if len(set(header.strip().lower() for header in headers)) != len(headers):
        raise ImportFileError("CSV has duplicate headers.")
    if len(headers) > MAX_COLUMNS:
        raise ImportFileError("CSV exceeds the column limit.")

    rows: list[tuple[int, dict[str, object]]] = []
    try:
        for source_row_number, values in enumerate(reader, start=2):
            if source_row_number - 1 > MAX_DATA_ROWS:
                raise ImportFileError("CSV exceeds 10,000 data rows.")
            if _row_is_blank(values):
                continue
            if len(values) != len(headers):
                raise ImportFileError(
                    f"CSV row {source_row_number} has a malformed column count."
                )
            row: dict[str, object] = {}
            for header, value in zip(headers, values):
                if len(value) > MAX_CELL_CHARS:
                    raise ImportFileError(
                        f"CSV row {source_row_number} contains an oversized cell."
                    )
                row[header.strip()] = value
            rows.append((source_row_number, row))
    except csv.Error:
        raise ImportFileError("CSV is malformed.") from None
    if not rows:
        raise ImportFileError("CSV contains no data rows.")
    return [header.strip() for header in headers], rows


_NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _row_is_blank(values: list[object]) -> bool:
    return all(
        value is None or isinstance(value, str) and not value.strip()
        for value in values
    )


def _xlsx_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        raw = _read_xlsx_member(archive, "xl/sharedStrings.xml")
    except KeyError:
        return []
    root = _parse_xlsx_xml(raw, "XLSX shared-string table contains malformed XML.")
    strings: list[str] = []
    for item in root.findall("main:si", _NS):
        text = "".join(node.text or "" for node in item.iter("{%s}t" % _NS["main"]))
        strings.append(text)
    return strings


def _read_xlsx_member(archive: zipfile.ZipFile, name: str) -> bytes:
    try:
        with archive.open(name, "r") as member:
            content = member.read(MAX_XLSX_XML_BYTES + 1)
    except KeyError:
        raise
    except (OSError, EOFError, RuntimeError, NotImplementedError, ValueError, zlib.error):
        raise ImportFileError("XLSX contains an invalid or unsupported package member.") from None
    if len(content) > MAX_XLSX_XML_BYTES:
        raise ImportFileError("XLSX contains an oversized package member.")
    return content


def _parse_xlsx_xml(raw: bytes, error_message: str) -> ET.Element:
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise ImportFileError("XLSX XML declarations are not supported.")
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        raise ImportFileError(error_message) from None


def _xlsx_cell_value(
    cell: ET.Element,
    *,
    shared_strings: list[str],
) -> object:
    if cell.find("main:f", _NS) is not None:
        raise ImportFileError("XLSX formulas are not supported.")

    cell_type = cell.attrib.get("t")
    value_node = cell.find("main:v", _NS)
    inline_node = cell.find("main:is", _NS)

    if cell_type == "s" and value_node is not None:
        try:
            return shared_strings[int(value_node.text or "0")]
        except (ValueError, IndexError):
            return ""
    if cell_type == "inlineStr" and inline_node is not None:
        return "".join(node.text or "" for node in inline_node.iter("{%s}t" % _NS["main"]))
    if cell_type == "b" and value_node is not None:
        return value_node.text == "1"
    if cell_type == "e":
        raise ImportFileError("XLSX contains unsupported error-valued cells.")
    if value_node is None:
        return ""

    raw_value = value_node.text or ""
    if cell_type in {"d", "str"}:
        return raw_value
    if cell_type in {None, "n"}:
        return raw_value
    raise ImportFileError(f"XLSX contains unsupported cell type: {cell_type}.")


def parse_xlsx(content: bytes) -> tuple[str, list[str], list[tuple[int, dict[str, object]]]]:
    try:
        with zipfile.ZipFile(io.BytesIO(content), "r") as archive:
            return _parse_xlsx_archive(archive)
    except zipfile.BadZipFile:
        raise ImportFileError("Invalid XLSX file.") from None


def _parse_xlsx_archive(archive: zipfile.ZipFile) -> tuple[str, list[str], list[tuple[int, dict[str, object]]]]:
    members = archive.infolist()
    if len(members) > 2_000:
        raise ImportFileError("XLSX contains too many package entries.")
    decompressed = 0
    member_names: set[str] = set()
    for member in members:
        if member.filename in member_names:
            raise ImportFileError("XLSX contains duplicate package entries.")
        member_names.add(member.filename)
        if member.flag_bits & 0x1:
            raise ImportFileError("Encrypted XLSX packages are not supported.")
        if member.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise ImportFileError("XLSX uses an unsupported compression method.")
        normalized_member_name = member.filename.replace("\\", "/").lower()
        if (
            normalized_member_name.endswith(".vba")
            or "vbaproject.bin" in normalized_member_name
            or "/vba" in normalized_member_name
            or "macro" in normalized_member_name
            or "/externallinks/" in normalized_member_name
        ):
            raise ImportFileError(
                "XLSX macros and external links are not supported."
                if "external" in normalized_member_name
                else "XLSX macros are not supported."
            )
        if member.filename.startswith("/") or ".." in member.filename.replace("\\", "/").split("/"):
            raise ImportFileError("XLSX contains an unsafe package path.")
        decompressed += member.file_size
        if member.file_size > MAX_XLSX_XML_BYTES:
            raise ImportFileError("XLSX contains an oversized package member.")
    if decompressed > MAX_XLSX_XML_BYTES:
        raise ImportFileError("XLSX decompressed package is too large.")

    try:
        workbook_raw = _read_xlsx_member(archive, "xl/workbook.xml")
        rels_raw = _read_xlsx_member(archive, "xl/_rels/workbook.xml.rels")
    except KeyError:
        raise ImportFileError("XLSX package is missing workbook metadata.") from None
    workbook = _parse_xlsx_xml(workbook_raw, "XLSX contains malformed workbook metadata.")
    relationships = _parse_xlsx_xml(rels_raw, "XLSX contains malformed workbook metadata.")
    sheets = workbook.findall("main:sheets/main:sheet", _NS)
    if len(sheets) > MAX_WORKSHEETS:
        raise ImportFileError("XLSX exceeds the worksheet limit.")
    if not sheets:
        raise ImportFileError("XLSX has no worksheets.")
    if len(sheets) > 1:
        raise ImportFileError("XLSX files with multiple worksheets are not supported.")

    rel_ns = {"rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
    rel_map = {}
    for rel in relationships.findall("rel:Relationship", rel_ns):
        rel_id = rel.attrib.get("Id")
        target = rel.attrib.get("Target")
        target_mode = rel.attrib.get("TargetMode", "").lower()
        if target_mode == "external" or (target or "").lower().startswith(("http://", "https://", "file:")):
            raise ImportFileError("XLSX external relationships are not supported.")
        if rel_id and target:
            rel_map[rel_id] = target.lstrip("/")
    sheet = sheets[0]
    sheet_name = sheet.attrib.get("name", "Sheet1").strip() or "Sheet1"
    rid = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    target = rel_map.get(rid or "")
    if not target:
        raise ImportFileError("XLSX worksheet relationship is missing.")
    worksheet_path = target if target.startswith("xl/") else "xl/" + target
    try:
        worksheet_raw = _read_xlsx_member(archive, worksheet_path)
    except KeyError:
        raise ImportFileError("XLSX worksheet part is missing.") from None
    root = _parse_xlsx_xml(worksheet_raw, "XLSX worksheet contains malformed XML.")

    worksheet_parts = worksheet_path.rsplit("/", 1)
    worksheet_rels_path = (
        f"{worksheet_parts[0]}/_rels/{worksheet_parts[1]}.rels"
        if len(worksheet_parts) == 2
        else f"_rels/{worksheet_parts[0]}.rels"
    )
    if worksheet_rels_path in archive.namelist():
        worksheet_rels = _parse_xlsx_xml(
            _read_xlsx_member(archive, worksheet_rels_path),
            "XLSX worksheet relationships are malformed.",
        )
        for rel in worksheet_rels.findall("rel:Relationship", rel_ns):
            target_mode = rel.attrib.get("TargetMode", "").lower()
            target = rel.attrib.get("Target", "")
            if target_mode == "external" or target.lower().startswith(("http://", "https://", "file:")):
                raise ImportFileError("XLSX external relationships are not supported.")

    shared_strings = _xlsx_shared_strings(archive)

    rows: list[tuple[int, dict[str, object]]] = []
    headers: list[str] = []
    for row_index, row_node in enumerate(root.findall(".//main:sheetData/main:row", _NS), start=1):
        values: list[object] = []
        for cell in row_node.findall("main:c", _NS):
            ref = cell.attrib.get("r", "")
            column_index = re.match(r"[A-Z]+", ref)
            if column_index:
                letters = column_index.group(0)
                index = 0
                for letter in letters:
                    index = index * 26 + ord(letter.upper()) - 64
                while len(values) < index - 1:
                    values.append("")
            value = _xlsx_cell_value(cell, shared_strings=shared_strings)
            if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
                raise ImportFileError("XLSX contains an oversized cell.")
            values.append(value)
        if len(values) > MAX_COLUMNS:
            raise ImportFileError("XLSX exceeds the column limit.")
        if row_index == 1:
            headers = [str(value).strip() for value in values]
            if not headers or any(not header for header in headers):
                raise ImportFileError("XLSX has missing headers.")
            if len(set(header.lower() for header in headers)) != len(headers):
                raise ImportFileError("XLSX has duplicate headers.")
        else:
            if row_index - 1 > MAX_DATA_ROWS:
                raise ImportFileError("XLSX exceeds 10,000 data rows.")
            row = {header: values[index] if index < len(values) else "" for index, header in enumerate(headers)}
            if not _row_is_blank(values):
                rows.append((row_index, row))
    if not headers:
        raise ImportFileError("XLSX is empty.")
    if not rows:
        raise ImportFileError("XLSX contains no data rows.")
    return sheet_name, headers, rows

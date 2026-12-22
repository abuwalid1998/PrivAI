"""Turns uploads into JSON-like data. Everything stays in memory; the raw file
is never written to disk or stored."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any


class ParseError(ValueError):
    pass


@dataclass
class Parsed:
    data: Any
    kind: str      # table | json | text
    label: str     # safe description, never the file name (names can be identifying)


MAX_UNZIPPED = 200 * 1024 * 1024


def _zip_guard(raw: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED or len(z.infolist()) > 5000:
                raise ParseError("This file expands to more data than is allowed.")
            if any("vbaProject" in i.filename for i in z.infolist()):
                raise ParseError("Files with macros are not accepted. Save a copy without macros.")
    except zipfile.BadZipFile as exc:
        raise ParseError("This file is damaged or is not the type its name says.") from exc


def _cell(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.date().isoformat() if isinstance(v, datetime) and not (v.hour or v.minute or v.second) else v.isoformat()
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    return v if isinstance(v, (str, int, float, bool)) or v is None else str(v)


def _table(rows: list[list], max_records: int) -> list[dict]:
    rows = [r for r in rows if any(c not in (None, "") for c in r)]
    if not rows:
        raise ParseError("The file has no data.")
    if len(rows) - 1 > max_records:
        raise ParseError(f"The file has more than {max_records:,} rows. Split it and try again.")
    head, seen = [], {}
    for i, h in enumerate(rows[0]):
        name = str(h).strip() if h not in (None, "") else f"column_{i + 1}"
        seen[name] = seen.get(name, 0) + 1
        head.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    # A first row that is itself data (headerless export) must not become unscanned keys.
    from .recognizers import find_patterns, normalize
    from .names import find_names
    risky = [h for h in rows[0] if h not in (None, "") and (
        not isinstance(h, str) or find_patterns(normalize(h)) or find_names(h, True))]
    body = rows[1:]
    if risky:
        head, body = [f"column_{i + 1}" for i in range(len(head))], rows
    width = max(len(r) for r in rows)
    head += [f"column_{i + 1}" for i in range(len(head), width)]
    if not body:
        raise ParseError("The file has a header row but no records.")
    return [{head[i]: _cell(v) for i, v in enumerate(r)} for r in body]


def parse(filename: str, raw: bytes, max_records: int = 20000) -> Parsed:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if not raw:
        raise ParseError("The file is empty.")
    fn = {"json": _json, "csv": _csv, "xlsx": _xlsx, "txt": _txt, "md": _txt, "docx": _docx, "pdf": _pdf,
          "png": _image, "jpg": _image, "jpeg": _image, "tif": _image, "tiff": _image}.get(ext)
    if not fn:
        raise ParseError("Use a JSON, CSV, XLSX, PDF, DOCX, TXT, PNG, JPG or TIFF file.")
    try:
        return fn(raw, max_records)
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("The file could not be read. Check that it opens normally and is not password-protected.") from exc


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1256"):  # cp1256: Arabic Windows exports
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _json(raw, max_records):
    data = json.loads(_decode(raw))
    if isinstance(data, list) and len(data) > max_records:
        raise ParseError(f"The file has more than {max_records:,} records. Split it and try again.")
    if isinstance(data, list) and data and all(isinstance(r, dict) for r in data):
        return Parsed(data, "table" if all(not isinstance(v, (dict, list)) for r in data for v in r.values()) else "json", "JSON file")
    return Parsed(data if isinstance(data, (dict, list)) else {"value": data}, "json", "JSON file")


def _csv(raw, max_records):
    text = _decode(raw)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return Parsed(_table([list(r) for r in csv.reader(io.StringIO(text), dialect)], max_records), "table", "CSV file")


def _xlsx(raw, max_records):
    _zip_guard(raw)
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    sheets = {}
    for ws in wb.worksheets:
        rows = []
        for r in ws.iter_rows(values_only=True):
            rows.append(list(r))
            if len(rows) > max_records + 1000:
                raise ParseError(f"The workbook has more than {max_records:,} rows. Split it and try again.")
        if any(any(c not in (None, "") for c in r) for r in rows):
            sheets[ws.title] = _table(rows, max_records)
    if not sheets:
        raise ParseError("The workbook has no data.")
    if len(sheets) == 1:
        return Parsed(next(iter(sheets.values())), "table", "Excel workbook")
    return Parsed({f"sheet_{i + 1}": rows for i, rows in enumerate(sheets.values())}, "json", "Excel workbook")


def _txt(raw, _):
    return Parsed(_decode(raw), "text", "Text file")


def _docx(raw, _):
    _zip_guard(raw)
    import docx
    d = docx.Document(io.BytesIO(raw))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        parts += [" | ".join(c.text for c in row.cells) for row in t.rows]
    for section in d.sections:
        parts += [p.text for hf in (section.header, section.footer) for p in hf.paragraphs]
    return Parsed(_need("\n".join(p for p in parts if p.strip())), "text", "Word document")


def _pdf(raw, _):
    from pypdf import PdfReader
    pages = PdfReader(io.BytesIO(raw)).pages
    if len(pages) > 500:
        raise ParseError("The PDF has more than 500 pages. Split it and try again.")
    text = [p.extract_text() or "" for p in pages]
    if sum(len(t.strip()) for t in text) < 20 * len(pages):  # scanned pages
        text = [_ocr(img.data) for p in pages for img in p.images]
    return Parsed(_need("\n".join(text)), "text", "PDF document")


def _image(raw, _):
    return Parsed(_need(_ocr(raw)), "text", "Scanned image")


def _need(text: str) -> str:
    if not text.strip():
        raise ParseError("No readable text was found in this file.")
    return text


def _ocr(raw: bytes) -> str:
    import shutil
    if not shutil.which("tesseract"):
        raise ParseError("Reading scans needs Tesseract OCR, which is not installed on this server.")
    import pytesseract
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 80_000_000
    langs = set(pytesseract.get_languages())
    return pytesseract.image_to_string(Image.open(io.BytesIO(raw)), lang="+".join(l for l in ("eng", "ara") if l in langs) or None, timeout=120)

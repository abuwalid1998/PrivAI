"""Markdown report -> HTML, PDF, DOCX, XLSX, CSV, JSON."""
from __future__ import annotations

import csv
import html
import io
import json
import re
from pathlib import Path
from typing import Any

FORMATS = {
    "md": "text/markdown; charset=utf-8", "html": "text/html; charset=utf-8", "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8", "json": "application/json"}
FONTS = Path(__file__).parent / "fonts"
_ARABIC = re.compile(r"[\u0600-\u06FF]")


def blocks(md: str) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    lines, i = md.splitlines(), 0
    while i < len(lines):
        ln = lines[i].strip()
        if m := re.match(r"(#{1,6})\s+(.*)", ln):
            out.append((f"h{min(len(m.group(1)), 3)}", _plain(m.group(2))))
        elif ln.startswith("|") and ln.count("|") >= 2:
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [_plain(c.strip()) for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c) or not any(cells):
                    rows.append(cells)
                i += 1
            width = max(map(len, rows))
            out.append(("table", [r + [""] * (width - len(r)) for r in rows]))
            continue
        elif m := re.match(r"(?:[-*+•]|\d+[.)])\s+(.*)", ln):
            out.append(("li", _plain(m.group(1))))
        elif ln and not re.fullmatch(r"[-*_=`]{3,}\w*", ln):
            out.append(("p", _plain(ln)))
        i += 1
    return out


def _plain(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), s)
    return re.sub(r"(?<!\w)\*(\S.*?)\*(?!\w)|`(.+?)`", lambda m: m.group(1) or m.group(2), s)


def _safe_cell(v: Any) -> Any:
    """A cell that starts with = + - @ would run as a formula when opened."""
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    return "'" + v if isinstance(v, str) and v.startswith(tuple("=+-@\t\r")) and not re.fullmatch(r"-?[\d.,]+", v) else v


def render(fmt: str, md: str, data: Any, meta: dict) -> bytes:
    return {"md": _md, "html": _html, "pdf": _pdf, "docx": _docx, "xlsx": _xlsx, "csv": _csv, "json": _json}[fmt](md, data, meta)


def _stamp(meta: dict) -> str:
    return f"{meta['classification']}. {meta['mode_label']}. Report {meta['id']}, {meta['date']}."


def _md(md, _, meta):
    return f"{md}\n\n---\n{_stamp(meta)}\n".encode()


def _json(md, data, meta):
    return json.dumps({"meta": meta, "report": md, "data": data}, ensure_ascii=False, indent=2).encode()


def _csv(_, data, meta):
    from ..ai_gateway.providers.builtin import rows_of
    rows = rows_of(data)
    if not rows:
        raise ValueError("CSV needs a table. This task was a document; choose another format.")
    cols = list(dict.fromkeys(k for r in rows for k in r))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(map(_safe_cell, cols))
    w.writerows([[_safe_cell(r.get(c)) for c in cols] for r in rows])
    return b"\xef\xbb\xbf" + buf.getvalue().encode()


def _html(md, _, meta):
    e, parts, in_list = html.escape, [], False
    for kind, v in blocks(md):
        if in_list and kind != "li":
            parts.append("</ul>")
            in_list = False
        if kind == "table":
            head, *body = v
            parts.append("<table><thead><tr>" + "".join(f"<th>{e(c)}</th>" for c in head) + "</tr></thead><tbody>" + "".join(
                "<tr>" + "".join(f"<td dir=auto>{e(c)}</td>" for c in r) + "</tr>" for r in body) + "</tbody></table>")
        elif kind == "li":
            parts.append(("" if in_list else "<ul>") + f"<li dir=auto>{e(v)}</li>")
            in_list = True
        else:
            parts.append(f"<{kind} dir=auto>{e(v)}</{kind}>")
    parts.append("</ul>" if in_list else "")
    return f"""<!doctype html><html lang=en><meta charset=utf-8><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{e(meta['title'])}</title><style>body{{font:16px/1.55 system-ui,sans-serif;max-width:52rem;margin:2.5rem auto;padding:0 1.25rem;color:#1a2230}}
.stamp{{border:1px solid #9aa5b5;padding:.5rem .75rem;font-size:.875rem}}table{{border-collapse:collapse;width:100%;margin:1rem 0}}
th,td{{text-align:start;padding:.4rem .6rem;border-bottom:1px solid #d5dbe4}}h2{{margin-top:2rem}}</style>
<p class=stamp>{e(_stamp(meta))}</p>{''.join(parts)}</html>""".encode()


def _shape(s: str) -> str:
    """Join and order Arabic letters for PDF, which does neither by itself."""
    if not _ARABIC.search(s):
        return s
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(s))


def _pdf(md, _, meta):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    if "DV" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DV", str(FONTS / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DVB", str(FONTS / "DejaVuSans-Bold.ttf")))
    base = ParagraphStyle("b", fontName="DV", fontSize=9.5, leading=14, spaceAfter=5)
    styles = {"p": base, "li": ParagraphStyle("li", parent=base, leftIndent=12, bulletIndent=2)}
    for k, size in (("h1", 18), ("h2", 13), ("h3", 11)):
        styles[k] = ParagraphStyle(k, parent=base, fontName="DVB", fontSize=size, leading=size * 1.35, spaceBefore=10, spaceAfter=6)
    cell = ParagraphStyle("c", parent=base, fontSize=8, leading=11, spaceAfter=0)
    esc = lambda s: html.escape(_shape(s))
    flow = []
    for kind, v in blocks(md):
        if kind == "table":
            t = Table([[Paragraph(esc(c), cell) for c in r] for r in v], repeatRows=1)
            t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), .4, colors.HexColor("#C9D1DC")),
                                   ("LINEBELOW", (0, 0), (-1, 0), 1, colors.HexColor("#1A2230")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            flow += [t, Spacer(1, 8)]
        else:
            flow.append(Paragraph(esc(v), styles[kind], bulletText="•" if kind == "li" else None))

    def page(c, doc):
        c.saveState()
        c.setFont("DV", 7.5)
        c.setFillColor(colors.HexColor("#4A5568"))
        c.drawString(50, 28, _stamp(meta))
        c.drawRightString(A4[0] - 50, 28, f"Page {doc.page}")
        c.setFillColor(colors.HexColor("#1A2230"), alpha=.05)
        c.setFont("DVB", 58)
        c.translate(A4[0] / 2, A4[1] / 2)
        c.rotate(45)
        c.drawCentredString(0, 0, meta["classification"])
        c.restoreState()
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=50, rightMargin=50, topMargin=50, bottomMargin=56, title=meta["title"],
                      author="PrivAI Guard", subject=meta["classification"]).build(flow, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


def _docx(md, _, meta):
    import docx
    d = docx.Document()
    d.core_properties.title, d.core_properties.category, d.core_properties.author = meta["title"], meta["classification"], "PrivAI Guard"
    d.sections[0].header.paragraphs[0].text = _stamp(meta)
    for kind, v in blocks(md):
        if kind == "table":
            t = d.add_table(rows=0, cols=len(v[0]), style="Light Grid Accent 1")
            for r in v:
                for c, x in zip(t.add_row().cells, r):
                    c.text = x
        elif kind[0] == "h":
            d.add_heading(v, int(kind[1]))
        else:
            d.add_paragraph(v, style="List Bullet" if kind == "li" else None)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _xlsx(md, data, meta):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from ..ai_gateway.providers.builtin import num, rows_of
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    ws.append([_stamp(meta)])
    for kind, v in blocks(md):
        if kind == "table":
            for i, r in enumerate(v):
                ws.append([n if i and (n := num(c)) is not None else _safe_cell(c) for c in r])
        else:
            ws.append([_safe_cell(v)])
            if kind[0] == "h":
                ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.column_dimensions["A"].width = 44
    if rows := rows_of(data):
        w2 = wb.create_sheet("Data")
        cols = list(dict.fromkeys(k for r in rows for k in r))
        w2.append([_safe_cell(c) for c in cols])
        for r in rows:
            w2.append([_safe_cell(r.get(c)) for c in cols])
    wb.properties.title, wb.properties.category = meta["title"], meta["classification"]
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

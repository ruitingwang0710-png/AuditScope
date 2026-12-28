"""
docx.py - A plain Word file out of headings, paragraphs and tables (V6.0)
=========================================================================
A letter about a leak is edited before it is sent, so it is a Word file. It needs little: a few
parts of XML in a zip file (ECMA-376), so no further library is installed for it.

build      blocks: ("title" | "h" | "p" | "li", text) or ("table", rows), the first row its heading
with_foot  the same file with the text for the foot of its pages, which is known only later: the
           number of the export (exports.py)

What stands in 【】 is still to be filled in and is shown in yellow. Characters that XML does not
allow are left out: Word would not open the file.
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape, unescape

BODY, FOOT = "word/document.xml", "word/footer1.xml"
_LATER = "@@FOOT@@"
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_OPEN = re.compile(r"(【[^】]*】)")
_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml."
_STYLE = ('<w:style w:type="paragraph" w:styleId="{}"><w:name w:val="{}"/><w:basedOn '
          'w:val="Normal"/><w:next w:val="Normal"/><w:pPr>{}</w:pPr><w:rPr><w:rFonts '
          'w:eastAsia="黑体"/><w:b/><w:sz w:val="{}"/></w:rPr></w:style>')
_PARTS = {
    "[Content_Types].xml":
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/{BODY}" ContentType="{_TYPE}document.main+xml"/>'
        f'<Override PartName="/word/styles.xml" ContentType="{_TYPE}styles+xml"/>'
        f'<Override PartName="/{FOOT}" ContentType="{_TYPE}footer+xml"/></Types>',
    "_rels/.rels":
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{_R}/officeDocument" Target="{BODY}"/></Relationships>',
    "word/_rels/document.xml.rels":
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{_R}/styles" Target="styles.xml"/>'
        f'<Relationship Id="rId2" Type="{_R}/footer" Target="footer1.xml"/></Relationships>',
    "word/styles.xml":
        f'<w:styles {_W}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" '
        'w:hAnsi="Times New Roman" w:cs="Times New Roman" w:eastAsia="宋体"/><w:sz w:val="22"/>'
        '<w:lang w:val="en-US" w:eastAsia="zh-CN"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
        '<w:spacing w:after="120" w:line="320" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
        '</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/></w:style>'
        + _STYLE.format("Title", "Title", '<w:spacing w:after="240"/><w:jc w:val="center"/>', 32)
        + _STYLE.format("Heading1", "heading 1", '<w:keepNext/><w:spacing w:before="240"/>'
                        '<w:outlineLvl w:val="0"/>', 24) + "</w:styles>",
    FOOT:
        f'<w:ftr {_W}><w:p><w:pPr><w:tabs><w:tab w:val="right" w:pos="9026"/></w:tabs></w:pPr>'
        f'<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve">{_LATER}</w:t></w:r>'
        '<w:r><w:tab/></w:r><w:fldSimple w:instr=" PAGE "><w:r><w:rPr><w:sz w:val="16"/></w:rPr>'
        '<w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>'}


def _clean(text) -> str:
    return escape(_NOT_XML.sub("", str(text)))


def _runs(text, bold: bool = False) -> str:
    out = []
    for part in _OPEN.split(str(text)):
        if part:
            look = "<w:b/>" * bold + '<w:highlight w:val="yellow"/>' * bool(_OPEN.fullmatch(part))
            lines = "<w:br/>".join(f'<w:t xml:space="preserve">{_clean(x)}</w:t>'
                                   for x in part.split("\n"))
            out.append(f"<w:r><w:rPr>{look}</w:rPr>{lines}</w:r>")
    return "".join(out)


def _paragraph(kind: str, text) -> str:
    look = {"title": '<w:pStyle w:val="Title"/>', "h": '<w:pStyle w:val="Heading1"/>',
            "li": '<w:ind w:left="420" w:hanging="210"/>'}.get(kind, "")
    return f"<w:p><w:pPr>{look}</w:pPr>{_runs('· ' * (kind == 'li') + str(text))}</w:p>"


def _table(rows: list[list]) -> str:
    n = max(map(len, rows))
    lines = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                    for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
    grid = f'<w:gridCol w:w="{9026 // n}"/>' * n
    out = [f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{lines}</w:tblBorders>'
           f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>']
    for i, row in enumerate(rows):
        out.append("<w:tr>" + "<w:trPr><w:tblHeader/></w:trPr>" * (not i))
        for v in [*row, *[""] * (n - len(row))]:
            out.append('<w:tc><w:tcPr/><w:p><w:pPr><w:spacing w:after="40"/></w:pPr>'
                       f'{_runs("" if v is None else v, bold=not i)}</w:p></w:tc>')
        out.append("</w:tr>")
    return "".join(out) + "</w:tbl><w:p/>"


def build(blocks: list[tuple]) -> bytes:
    body = "".join(_table(x) if kind == "table" else _paragraph(kind, x)
                   for kind, x in blocks if x)
    parts = {**_PARTS, BODY: (
        f'<w:document {_W} xmlns:r="{_R}"><w:body>{body}<w:sectPr><w:footerReference '
        'w:type="default" r:id="rId2"/><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" '
        'w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" '
        'w:gutter="0"/></w:sectPr></w:body></w:document>')}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            z.writestr(name, _HEAD + xml)
    return buf.getvalue()


def with_foot(data: bytes, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(
            buf, "w", zipfile.ZIP_DEFLATED) as new:
        for i in old.infolist():
            part = old.read(i)
            if i.filename == FOOT:
                part = part.replace(_LATER.encode(), _clean(text).encode("utf-8"))
            new.writestr(i, part)
    return buf.getvalue()


def texts(data: bytes) -> list[str]:
    """The text of each paragraph, those in tables, too."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read(BODY).decode("utf-8")
    return [unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)))
            for p in re.findall(r"<w:p>.*?</w:p>", xml, re.S)]

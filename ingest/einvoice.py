"""
ingest/einvoice.py - Read fully digital e-invoices (数电票) from their XML, V4.3
==============================================================================
Since the national rollout of 全面数字化的电子发票, an invoice is issued as
structured data; the tax platform lets the issuer and the receiver download
it as XML next to the PDF / OFD layout files. Reading the XML takes the
figures as issued, without OCR.

The element names read here are those seen in published 数电票 XML samples
(EInvoice / EInvoiceData / SellerInformation, BuyerInformation,
BasicInformation, IssuItemInformation / TaxSupervisionInfo). This is not the
tax authority's schema: each field is looked up by element name wherever it
sits, a few alternative names are accepted, and a file without an invoice
number or totals is listed as unreadable rather than guessed. PDF / OFD
layout files are not read (ask for the XML). Open-source readers such as
cninvoice (MIT) also read layout files with OCR; that is left out on purpose
(model downloads, and a printed figure is evidence of a lower order than the
issued data).

Safety: an XML with a DOCTYPE or ENTITY declaration is refused (no invoice
needs one; it is how entity-expansion attacks work), and size and member
limits apply to single files and zip archives. Nothing is written to disk.

  parse_xml(content)            one invoice -> dict (or ValueError)
  read_bundle(content, name)    an .xml or a .zip of them -> invoices + skipped

Recognition only: nothing here knows about the engagement or auditing.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from engines.unseen import UNSEEN

from .amounts import TOO_MUCH, YEARS

MAX_XML = 2 * 1024 * 1024               # one invoice file
MAX_MEMBERS = 5000                      # files in one zip
MAX_TOTAL = 200 * 1024 * 1024           # uncompressed size of one zip
TOL = 0.01

# field -> element names accepted (first found wins)
NAMES = {
    "invoice_number": ["InvoiceNumber", "EIid", "InvoiceNo"],
    "issue_time": ["IssueTime", "IssueDate", "RequestTime"],
    "invoice_type": ["LabelName", "InvoiceType"],
    "seller_name": ["SellerName"],
    "seller_tax_id": ["SellerIdNum", "SellerTaxID", "SellerTaxNo"],
    "buyer_name": ["BuyerName"],
    "buyer_tax_id": ["BuyerIdNum", "BuyerTaxID", "BuyerTaxNo"],
    "amount_ex_tax": ["TotalAmWithoutTax", "TotalAmount"],
    "tax": ["TotalTaxAm", "TotalTax"],
    "amount_inc_tax": ["TotalTax-includedAmount", "TotalAmountWithTax"],
    "original_number": ["OriginalInvoiceNumber", "BlueInvoiceNumber", "OrigInvoiceNumber"],
    "remark": ["Remark", "Note"],
}
ITEM = ["IssuItemInformation", "ItemInformation"]
ITEM_NAMES = {"name": ["ItemName"], "spec": ["SpecMod"], "unit": ["MeaUnits"],
              "quantity": ["Quantity"], "price": ["UnPrice"], "amount": ["Amount"],
              "rate": ["TaxRate"], "tax": ["ComTaxAm"]}
NUMERIC = ("amount_ex_tax", "tax", "amount_inc_tax")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el) -> str | None:
    if el is None or el.text is None:
        return None
    return UNSEEN.sub("", el.text).strip() or None


def _num(s: str | None) -> float | None:
    if s is None:
        return None
    t = unicodedata.normalize("NFKC", s).replace(",", "").replace("¥", "").strip()
    pct = t.endswith("%")
    try:
        v = float(t.rstrip("%"))
    except ValueError:
        return None
    if not abs(v) < TOO_MUCH:                 # 1E999 is read as infinity, "nan" as no number
        return None
    return v / 100 if pct else v


def _date(s: str | None) -> str | None:
    if not s:
        return None
    m = re.match(r"(\d{4})[-/年.]?(\d{1,2})[-/月.]?(\d{1,2})", s)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    try:
        return dt.date(y, mo, d).isoformat() if y in YEARS else None
    except ValueError:
        return None


def _first(index: dict[str, list], names: list[str]):
    for n in names:
        for el in index.get(n, []):
            if _text(el) is not None:
                return el
    return None


def _index(root) -> dict[str, list]:
    out: dict[str, list] = {}
    for el in root.iter():
        out.setdefault(_local(el.tag), []).append(el)
    return out


def guard(content: bytes) -> None:
    """Refuse what no invoice needs: DTDs / entities, or a file too large."""
    if len(content) > MAX_XML:
        raise ValueError(f"文件超过 {MAX_XML // 1024 // 1024} MB，不像一张发票的 XML")
    head = content.lower()
    if b"<!doctype" in head or b"<!entity" in head:
        raise ValueError("XML 含 DOCTYPE / ENTITY 声明，已拒绝读取（发票数据不需要，可能是恶意文件）")


def parse_xml(content: bytes) -> dict:
    """One invoice XML -> {field: value, "items": [...], "issues": [...]}."""
    guard(content)
    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        raise ValueError(f"不是有效的 XML：{e}") from None
    idx = _index(root)
    out: dict = {}
    for f, names in NAMES.items():
        out[f] = _text(_first(idx, names))
    issues = []
    for f in NUMERIC:
        text, out[f] = out[f], _num(out[f])
        if text and out[f] is None:
            issues.append(f"“{text[:30]}”不是合理的金额，没有读取")
    for f in ("seller_tax_id", "buyer_tax_id", "invoice_number", "original_number"):
        if out[f]:
            out[f] = unicodedata.normalize("NFKC", out[f]).replace(" ", "").upper()
    out["issue_date"] = _date(out.pop("issue_time"))
    if not out["invoice_number"]:
        raise ValueError("未找到发票号码（InvoiceNumber / EIid），不是可识别的数电票 XML")
    if out["amount_ex_tax"] is None and out["amount_inc_tax"] is None:
        raise ValueError("未找到金额合计（TotalAmWithoutTax / TotalTax-includedAmount）")
    ex, tax, inc = out["amount_ex_tax"], out["tax"], out["amount_inc_tax"]
    if ex is None and inc is not None and tax is not None:
        out["amount_ex_tax"] = ex = round(inc - tax, 2)
        issues.append("未列明不含税金额，按价税合计减税额计算")
    if inc is None and ex is not None and tax is not None:
        out["amount_inc_tax"] = inc = round(ex + tax, 2)
        issues.append("未列明价税合计，按金额加税额计算")
    if None not in (ex, tax, inc) and abs(ex + tax - inc) > TOL:
        issues.append(f"金额 {ex:,.2f} + 税额 {tax:,.2f} ≠ 价税合计 {inc:,.2f}")
    if out["issue_date"] is None:
        issues.append("未找到开票日期")
    items = []
    for name in ITEM:
        for el in idx.get(name, []):
            sub = _index(el)
            it = {k: _text(_first(sub, v)) for k, v in ITEM_NAMES.items()}
            for k in ("quantity", "price", "amount", "rate", "tax"):
                it[k] = _num(it[k])
            items.append(it)
    if items and ex is not None:
        s = round(sum(i["amount"] or 0 for i in items), 2)
        if abs(s - ex) > TOL:
            issues.append(f"明细金额合计 {s:,.2f} ≠ 发票金额 {ex:,.2f}")
    out["items"] = items
    out["is_red"] = int((ex or inc or 0) < 0)
    if out["invoice_type"] is None:
        out["invoice_type"] = "数电票"
    out["issues"] = issues
    return out


def read_bundle(content: bytes, name: str) -> dict:
    """
    An .xml file or a .zip of them -> {"invoices": [dict + "member"],
    "skipped": [{"member", "reason"}]}. Layout files (pdf / ofd) and anything
    else in an archive are listed as skipped with the reason.
    """
    low = name.lower()
    out = {"invoices": [], "skipped": []}
    if low.endswith(".xml"):
        try:
            out["invoices"].append({**parse_xml(content), "member": name})
        except ValueError as e:
            out["skipped"].append({"member": name, "reason": str(e)})
        return out
    if not low.endswith(".zip"):
        raise ValueError("请上传数电票 XML 文件或其 ZIP 压缩包（PDF / OFD 版式文件不读取）")
    try:
        z = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        raise ValueError("不是有效的 ZIP 文件") from None
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_MEMBERS:
        raise ValueError(f"压缩包内文件超过 {MAX_MEMBERS} 个，请分批上传")
    if sum(i.file_size for i in infos) > MAX_TOTAL:
        raise ValueError(f"压缩包解压后超过 {MAX_TOTAL // 1024 // 1024} MB，请分批上传")
    for i in sorted(infos, key=lambda x: x.filename):
        member = i.filename
        base = member.rsplit("/", 1)[-1]
        if member.startswith("__MACOSX/") or base.startswith("."):
            continue
        ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
        if ext != "xml":
            why = ("版式文件（PDF / OFD）不读取，请同时下载 XML" if ext in ("pdf", "ofd")
                   else "不是 XML 文件")
            out["skipped"].append({"member": member, "reason": why})
            continue
        if i.file_size > MAX_XML:
            out["skipped"].append({"member": member, "reason": "文件过大，不像一张发票的 XML"})
            continue
        try:
            out["invoices"].append({**parse_xml(z.read(i)), "member": member})
        except ValueError as e:
            out["skipped"].append({"member": member, "reason": str(e)})
    return out


def items_json(items: list[dict]) -> str:
    return json.dumps(items, ensure_ascii=False)

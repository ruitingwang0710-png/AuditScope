"""
safe_export.py - Text stays text in exported files (V4.6)
=========================================================
Exports carry text other people typed: a client's journal descriptions, the
name entered at a failed sign-in. Text starting with "=" becomes a formula
when a spreadsheet opens it (formula injection), so:

  text_only   an openpyxl workbook: every formula cell back to plain text
              (no export of this system writes a formula on purpose)
  csv_bytes   CSV has no cell types: text a spreadsheet would run gets a
              leading apostrophe
"""
from __future__ import annotations

import pandas as pd

_RISKY = ("=", "+", "-", "@", "\t", "\r")


def text_only(wb) -> None:
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"


def csv_cell(v):
    return "'" + v if isinstance(v, str) and v.startswith(_RISKY) else v


def csv_bytes(df: pd.DataFrame) -> bytes:
    out = df.copy()
    for col in out.columns:
        if not pd.api.types.is_numeric_dtype(out[col]):
            out[col] = out[col].map(csv_cell)
    return out.to_csv(index=False).encode("utf-8-sig")

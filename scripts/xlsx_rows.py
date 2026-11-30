"""Read the rows of one sheet of an .xlsx file with the standard library.

The table builders (decision 33) read rate files several states publish
only as Excel workbooks. An .xlsx file is a zip of XML parts; this reads
the shared strings and one worksheet's cell values (the cached value of
a formula cell), which is all a rate list needs. Developer tooling only:
nothing in the app reads Excel.

    from xlsx_rows import rows
    for row in rows("rates.xlsx", sheet=1):  # 1-based sheet number, or a name
        ...
"""

from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _sheet_path(book: zipfile.ZipFile, sheet) -> str:
    wb = ET.fromstring(book.read("xl/workbook.xml"))
    rels = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
    targets = {r.get("Id"): r.get("Target") for r in rels}
    sheets = wb.find("m:sheets", NS)
    for i, s in enumerate(sheets, start=1):
        if sheet == i or sheet == s.get("name"):
            target = targets[s.get(REL)].lstrip("/")
            return target if target.startswith("xl/") else "xl/" + target
    raise KeyError(f"No sheet {sheet!r}.")


def sheet_names(path) -> list:
    with zipfile.ZipFile(path) as book:
        wb = ET.fromstring(book.read("xl/workbook.xml"))
        return [s.get("name") for s in wb.find("m:sheets", NS)]


def rows(path, sheet=1):
    """Yield each row as a list of strings ("" for an empty cell)."""
    with zipfile.ZipFile(path) as book:
        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            for si in ET.fromstring(book.read("xl/sharedStrings.xml")).findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        root = ET.fromstring(book.read(_sheet_path(book, sheet)))
        for row in root.iter(f"{{{NS['m']}}}row"):
            out: list = []
            for c in row.findall("m:c", NS):
                i = _col(c.get("r"))
                kind = c.get("t")
                v = c.find("m:v", NS)
                if kind == "s" and v is not None:
                    text = shared[int(v.text)]
                elif kind == "inlineStr":
                    text = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
                else:
                    text = v.text if v is not None and v.text is not None else ""
                while len(out) < i:
                    out.append("")
                out.append(text)
            yield out

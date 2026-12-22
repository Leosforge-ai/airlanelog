"""DESNZ/DEFRA 2026 conversion-factor parser (OGL-UK-3.0).

Reads the official GOV.UK flat-format XLSX with the standard library only
(``zipfile`` + ``xml.etree``), so the package keeps its "no pandas, no
PyArrow" import contract. Each parsed row keeps the source ``ID`` cell as
``source_row_ref`` verbatim, so a reviewer can trace a factor back to the
exact spreadsheet row.

Units: the flat file gives one UOM (``tonnes``, ``litres``, ``kWh`` ...) per
row and a ``GHG/Unit`` column distinguishing the total GHG from a single
gas. The loader stores the UOM alongside the value and never rescales; the
factor set records the basis it was loaded with. Aviation turbine fuel is
published per ``tonnes`` and per ``litres``; the fuel model works in kg, so
the owner must pick the basis when composing ``dim_factor_set``. This
module keeps both and states the choice in ``docs/DATA_SOURCES.md``.
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

# The flat file's "Factors by Category" sheet header row. Columns A..J.
COLUMNS = (
    "id",
    "scope",
    "level1",
    "level2",
    "level3",
    "level4",
    "column_text",
    "uom",
    "ghg_unit",
    "value",
)

AVIATION_LEVEL2 = {"liquid fuels"}
AVIATION_LEVEL3 = {"aviation turbine fuel", "avtur (renewable)"}
FREIGHT_FLIGHTS = "freight flights"


@dataclass(frozen=True)
class Factor:
    source_row_ref: str
    excel_row: int
    scope: str
    level1: str
    level2: str
    level3: str
    level4: str
    column_text: str
    uom: str
    ghg_unit: str
    factor_2026: float


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    values = []
    for si in root.findall(f"{_NS}si"):
        values.append("".join(t.text or "" for t in si.iter(f"{_NS}t")))
    return values


def _cell_value(cell, strings: list[str]):
    value = cell.find(f"{_NS}v")
    if value is None or value.text is None:
        return None
    if cell.get("t") == "s":
        return strings[int(value.text)]
    return value.text


def _row_values(row, strings: list[str]) -> dict[str, str | None]:
    cells: dict[str, str | None] = {}
    for cell in row.findall(f"{_NS}c"):
        ref = cell.get("r") or ""
        column = re.match(r"[A-Z]+", ref)
        if column:
            cells[column.group()] = _cell_value(cell, strings)
    return cells


def _find_sheet(archive: zipfile.ZipFile) -> str:
    """Locate the 'Factors by Category' worksheet part."""
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {
        rel.get("Id"): rel.get("Target")
        for rel in rels
    }
    rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    for sheet in workbook.findall(f".//{_NS}sheet"):
        if sheet.get("name") == "Factors by Category":
            target = targets[sheet.get(f"{rel_ns}id")]
            if target.startswith("/"):
                return target.lstrip("/")
            return f"xl/{target}"
    raise ValueError("Factors by Category sheet not found")


def parse(path: Path) -> list[Factor]:
    """Parse the official flat XLSX into typed ``Factor`` rows.

    The header is located by its ``ID`` cell, so the descriptive title
    rows above it are skipped without hard-coding a row number.
    """
    with zipfile.ZipFile(path) as archive:
        strings = _shared_strings(archive)
        sheet = _find_sheet(archive)
        header_row = None
        raw_rows = []
        for index, row in _iter_sheet(archive, sheet):
            values = _row_values(row, strings)
            if header_row is None:
                if (values.get("A") or "").strip() == "ID":
                    header_row = index
                continue
            raw_rows.append((index, values))
    if header_row is None:
        raise ValueError("flat file header not found")

    factors: list[Factor] = []
    for index, values in raw_rows:
        row_id = (values.get("A") or "").strip()
        if not row_id:
            continue
        raw_value = values.get("J")
        if raw_value is None or raw_value == "":
            continue
        factors.append(
            Factor(
                source_row_ref=row_id,
                excel_row=index,
                scope=(values.get("B") or "").strip(),
                level1=(values.get("C") or "").strip(),
                level2=(values.get("D") or "").strip(),
                level3=(values.get("E") or "").strip(),
                level4=(values.get("F") or "").strip(),
                column_text=(values.get("G") or "").strip(),
                uom=(values.get("H") or "").strip(),
                ghg_unit=(values.get("I") or "").strip(),
                factor_2026=float(raw_value),
            )
        )
    return factors


def _iter_sheet(archive: zipfile.ZipFile, sheet: str):
    root = ET.fromstring(archive.read(sheet))
    for row in root.findall(f".//{_NS}sheetData/{_NS}row"):
        yield int(row.get("r")), row


def aviation_factors(factors: list[Factor]) -> list[Factor]:
    """Fuel-combustion and freight-flight factors relevant to AirLaneLog.

    Fuel rows keep the fuel in ``level3`` (e.g. "Aviation turbine fuel");
    the freight-flight rows have no level-4 value, so the fuel name sits in
    ``level2``. Both shapes are matched explicitly.
    """
    out = []
    for f in factors:
        level2 = f.level2.lower()
        level3 = f.level3.lower()
        if level2 in AVIATION_LEVEL2 and level3 in AVIATION_LEVEL3 or level2 in AVIATION_LEVEL3 or FREIGHT_FLIGHTS in {level2, level3}:
            out.append(f)
    return out


def reference_for(path: Path) -> dict:
    blob = path.read_bytes()
    return {"sha256": hashlib.sha256(blob).hexdigest(), "byte_size": len(blob)}

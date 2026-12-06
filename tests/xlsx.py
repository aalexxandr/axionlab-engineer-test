"""Synthetic workbooks for tests, written with openpyxl."""

import re
import zipfile
from pathlib import Path

from openpyxl import Workbook


def save(workbook: Workbook, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def store_formula_values(path: Path, sheet_number: int, values: dict[str, float]) -> None:
    """Write stored (cached) results into formula cells, as Excel does when it saves.

    openpyxl writes formulas without results, so the XML of the given sheet is patched.
    `sheet_number` counts from 1 in the order the sheets were created.
    """
    member = f"xl/worksheets/sheet{sheet_number}.xml"
    with zipfile.ZipFile(path) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    xml = contents[member].decode("utf-8")
    for cell, value in values.items():
        pattern = re.compile(rf'(<c r="{cell}"[^>]*>\s*<f>[^<]*</f>)\s*(?:<v\s*/>|<v></v>)')
        xml, count = pattern.subn(rf"\g<1><v>{value}</v>", xml)
        assert count == 1, f"formula cell {cell} not found in {member}"
    contents[member] = xml.encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in contents.items():
            archive.writestr(name, data)


def store_empty_text_result(path: Path, sheet_number: int, cell: str) -> None:
    """Mark a formula cell as having the stored result "" (as Excel writes `t="str"` and `<v>`)."""
    member = f"xl/worksheets/sheet{sheet_number}.xml"
    with zipfile.ZipFile(path) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    xml = contents[member].decode("utf-8")
    pattern = re.compile(rf'(<c r="{cell}")([^>]*>)(\s*<f>[^<]*</f>)\s*(?:<v\s*/>|<v></v>)')
    xml, count = pattern.subn(r'\g<1> t="str"\g<2>\g<3><v></v>', xml)
    assert count == 1, f"formula cell {cell} not found in {member}"
    contents[member] = xml.encode("utf-8")
    _rewrite(path, contents)


def replace_member(path: Path, member: str, data: bytes) -> None:
    """Replace one file inside the workbook archive."""
    with zipfile.ZipFile(path) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    contents[member] = data
    _rewrite(path, contents)


def _rewrite(path: Path, contents: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in contents.items():
            archive.writestr(name, data)

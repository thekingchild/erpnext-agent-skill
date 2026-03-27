"""
Export helpers: convert JSON lists to CSV, XLSX, and JSONL files.

Optional xlsxwriter dependency for XLSX support.
"""

import csv
import json
import importlib
from typing import List, Dict, Any


def _get_xlsx_workbook():
    try:
        module = importlib.import_module("xlsxwriter")
        return getattr(module, "Workbook", None)
    except Exception:
        return None


def json_list_to_csv(path: str, data: List[Dict[str, Any]]) -> str:
    """Export a list of dicts to CSV.

    Args:
        path: Output file path.
        data: List of row dicts.

    Returns:
        File path.
    """
    if not data:
        with open(path, "w", newline="", encoding="utf-8") as fh:
            fh.write("")
        return path

    keys = list({k for row in data for k in row.keys()})
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        for row in data:
            writer.writerow({k: row.get(k, "") for k in keys})
    return path


def json_list_to_xlsx(path: str, data: List[Dict[str, Any]]) -> str:
    """Export a list of dicts to XLSX.

    Requires xlsxwriter package.

    Args:
        path: Output file path.
        data: List of row dicts.

    Returns:
        File path.
    """
    XlsxWorkbook = _get_xlsx_workbook()
    if XlsxWorkbook is None:
        raise RuntimeError(
            "XLSX export requires xlsxwriter. Install: pip install XlsxWriter"
        )

    workbook = XlsxWorkbook(path)
    ws = workbook.add_worksheet("data")
    if not data:
        workbook.close()
        return path

    keys = list({k for row in data for k in row.keys()})
    # Write header
    for c, k in enumerate(keys):
        ws.write(0, c, k)
    # Write rows
    for r, row in enumerate(data, start=1):
        for c, k in enumerate(keys):
            val = row.get(k, "")
            ws.write(r, c, val if val is not None else "")
    workbook.close()
    return path


def json_list_to_jsonl(path: str, data: List[Dict[str, Any]]) -> str:
    """Export a list of dicts to JSONL (one JSON object per line).

    Args:
        path: Output file path.
        data: List of row dicts.

    Returns:
        File path.
    """
    with open(path, "w", encoding="utf-8") as fh:
        for row in data:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def export_data(
    data: List[Dict[str, Any]],
    path: str,
    fmt: str = "csv",
) -> str:
    """Export data in the specified format.

    Args:
        data: List of row dicts.
        path: Output file path.
        fmt: Format: "csv", "xlsx", or "jsonl".

    Returns:
        File path.
    """
    fmt = fmt.lower()
    if fmt == "csv":
        return json_list_to_csv(path, data)
    elif fmt == "xlsx":
        return json_list_to_xlsx(path, data)
    elif fmt == "jsonl":
        return json_list_to_jsonl(path, data)
    else:
        raise ValueError(f"Unsupported export format: {fmt}. Use csv, xlsx, or jsonl.")

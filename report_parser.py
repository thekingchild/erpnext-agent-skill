"""
Report parser to normalize various ERPNext report shapes into a consistent table format.

Handles:
  - Script reports: {"columns": [...], "result": [...]}
  - Query reports: {"message": {"columns": [...], "result": [...]}}
  - Reportview: {"data": [...]}
  - List of dicts
  - List of lists with separate column defs
  - Flat value lists

Output format:
  {
    "columns": [{"fieldname": str, "label": str, "fieldtype": str}, ...],
    "rows": [{field: value, ...}, ...],
    "raw": original_response,
    "summary": optional summary dict
  }
"""

from __future__ import annotations
import re
from typing import Any, Dict, List, Optional


def _derive_fieldname(label: str) -> str:
    """Convert a label to a safe fieldname: lowercase, underscores for non-alnum."""
    fn = label.strip()
    fn = re.sub(r"\s+", "_", fn)
    fn = re.sub(r"[^0-9a-zA-Z_]+", "", fn)
    return fn.lower()


def _parse_column(col: Any) -> Dict[str, str]:
    """Parse a column definition into {fieldname, label, fieldtype}.

    Supports:
      - dict: {"fieldname": "foo", "label": "Foo", "fieldtype": "Data"}
      - string: "Customer:Link/Customer:200" or "Customer"
    """
    if isinstance(col, dict):
        fieldname = col.get("fieldname") or col.get("field") or col.get("id") or ""
        label = col.get("label") or col.get("label_text") or fieldname
        fieldtype = col.get("fieldtype") or col.get("type") or "Data"
        if not fieldname and label:
            fieldname = _derive_fieldname(label)
        return {"fieldname": fieldname, "label": label, "fieldtype": fieldtype}

    if isinstance(col, str):
        parts = col.split(":")
        label = parts[0].strip()
        fieldname = _derive_fieldname(label)
        fieldtype = parts[1] if len(parts) > 1 else "Data"
        return {"fieldname": fieldname, "label": label, "fieldtype": fieldtype}

    label = str(col)
    return {"fieldname": _derive_fieldname(label), "label": label, "fieldtype": "Data"}


def _infer_columns_from_keys(data: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Infer column definitions from dict keys."""
    keys: List[str] = []
    seen = set()
    for item in data:
        if isinstance(item, dict):
            for k in item.keys():
                if k not in seen:
                    keys.append(k)
                    seen.add(k)
    return [
        {"fieldname": _derive_fieldname(k), "label": k, "fieldtype": "Data"}
        for k in keys
    ]


def _find_columns_and_result(resp: Any) -> tuple[List[Dict[str, str]], Any]:
    """Locate columns and result data in various response shapes."""
    # Direct list of dicts
    if isinstance(resp, list):
        dict_items = [r for r in resp if isinstance(r, dict)]
        if dict_items:
            return _infer_columns_from_keys(dict_items), resp
        return [], resp

    if not isinstance(resp, dict):
        return [], resp

    # Check nested containers: data > message > top-level
    for container_key in ("data", "message", None):
        container = resp if container_key is None else resp.get(container_key)
        if container is None:
            continue

        if isinstance(container, dict):
            # Has columns + result
            if "columns" in container or "result" in container:
                cols_raw = container.get("columns", [])
                result = container.get("result", [])
                parsed = [_parse_column(c) for c in cols_raw] if cols_raw else []
                return parsed, result

            # Has message as a nested report
            if "message" in container and isinstance(container["message"], dict):
                msg = container["message"]
                if "columns" in msg or "result" in msg:
                    cols_raw = msg.get("columns", [])
                    result = msg.get("result", [])
                    parsed = [_parse_column(c) for c in cols_raw] if cols_raw else []
                    return parsed, result

        # Container is a list
        if isinstance(container, list):
            dict_items = [r for r in container if isinstance(r, dict)]
            if dict_items:
                return _infer_columns_from_keys(dict_items), container
            return [], container

    return [], resp


def normalize_report(resp: Any) -> Dict[str, Any]:
    """Normalize any ERPNext report response into a consistent format.

    Returns:
        {
            "columns": [{"fieldname": ..., "label": ..., "fieldtype": ...}, ...],
            "rows": [{field: value, ...}, ...],
            "raw": original_response,
            "summary": optional dict with summary data
        }
    """
    original = resp
    cols, result = _find_columns_and_result(resp)

    # Extract summary if present
    summary: Optional[Dict[str, Any]] = None
    if isinstance(resp, dict):
        for key in ("data", "message", None):
            container = resp if key is None else resp.get(key)
            if isinstance(container, dict) and "summary" in container:
                summary = container["summary"]
                break

    rows: List[Dict[str, Any]] = []

    # Case 1: result is list of lists/tuples with columns defined
    if (
        isinstance(result, list)
        and result
        and all(isinstance(r, (list, tuple)) for r in result)
        and cols
    ):
        for row in result:
            row_dict: Dict[str, Any] = {}
            for i, val in enumerate(row):
                key = cols[i]["fieldname"] if i < len(cols) else f"col_{i}"
                row_dict[key] = val
            rows.append(row_dict)
        out: Dict[str, Any] = {"columns": cols, "rows": rows, "raw": original}
        if summary:
            out["summary"] = summary
        return out

    # Case 2: result is list of dicts
    if isinstance(result, list) and result and all(isinstance(r, dict) for r in result):
        if not cols:
            cols = _infer_columns_from_keys(result)
        for item in result:
            row: Dict[str, Any] = {}
            for col in cols:
                label = col["label"]
                fieldname = col["fieldname"]
                val = item.get(label)
                if val is None:
                    val = item.get(fieldname)
                if val is None:
                    val = item.get(label.lower())
                row[fieldname] = val
            rows.append(row)
        out = {"columns": cols, "rows": rows, "raw": original}
        if summary:
            out["summary"] = summary
        return out

    # Case 3: flat list of values
    if (
        isinstance(result, list)
        and result
        and all(not isinstance(r, (list, dict, tuple)) for r in result)
    ):
        col = {"fieldname": "value", "label": "Value", "fieldtype": "Data"}
        rows = [{"value": v} for v in result]
        out = {"columns": [col], "rows": rows, "raw": original}
        if summary:
            out["summary"] = summary
        return out

    # Fallback: empty
    out = {"columns": cols, "rows": rows, "raw": original}
    if summary:
        out["summary"] = summary
    return out


def report_to_csv_rows(normalized: Dict[str, Any]) -> tuple[List[str], List[List[Any]]]:
    """Convert normalized report to (headers, data_rows) for CSV/table output.

    Args:
        normalized: Output from normalize_report().

    Returns:
        Tuple of (header_labels, list of value-lists).
    """
    headers = [c["label"] for c in normalized.get("columns", [])]
    rows = []
    for row in normalized.get("rows", []):
        fnames = [c["fieldname"] for c in normalized.get("columns", [])]
        rows.append([row.get(f, "") for f in fnames])
    return headers, rows


def format_report_table(normalized: Dict[str, Any], max_col_width: int = 30) -> str:
    """Format a normalized report as a text table.

    Args:
        normalized: Output from normalize_report().
        max_col_width: Maximum column width before truncation.

    Returns:
        Formatted text table string.
    """
    cols = normalized.get("columns", [])
    rows = normalized.get("rows", [])

    if not cols or not rows:
        return "(no data)"

    headers = [c["label"][:max_col_width] for c in cols]
    fnames = [c["fieldname"] for c in cols]

    # Compute column widths
    widths = [len(h) for h in headers]
    str_rows: List[List[str]] = []
    for row in rows:
        vals = [str(row.get(f, ""))[:max_col_width] for f in fnames]
        str_rows.append(vals)
        for i, v in enumerate(vals):
            widths[i] = max(widths[i], len(v))

    # Build table
    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    header_line = (
        "|" + "|".join(f" {h:<{widths[i]}} " for i, h in enumerate(headers)) + "|"
    )
    lines = [sep, header_line, sep]
    for row in str_rows:
        line = "|" + "|".join(f" {v:<{widths[i]}} " for i, v in enumerate(row)) + "|"
        lines.append(line)
    lines.append(sep)

    # Add summary if present
    summary = normalized.get("summary")
    if summary:
        lines.append("")
        lines.append("Summary:")
        for k, v in summary.items():
            lines.append(f"  {k}: {v}")

    return "\n".join(lines)

"""
Report parser to normalize various ERPNext report shapes into a consistent table-like format.

Functions:
- normalize_report(response) -> dict with keys: columns (list of dicts), rows (list of dicts), raw (original)

Handles common shapes returned by ERPNext script reports and reportview:
- {"data": {"columns": [...], "result": [...]}}
- {"message": {"columns": [...], "result": [...]}}
- {"columns": [...], "result": [...]}
- return value is a list of dicts (rows)
- return value is dict with "columns" as list of strings or dicts and "result" as list of lists

Column formats supported:
- dict: {"fieldname": "foo", "label": "Foo"}
- string: "Foo:Link/DocType:200" -> derives fieldname from first token (lower, underscores)
- string label: "Foo" -> derive fieldname from label

Result formats supported:
- list of lists: map using columns order
- list of dicts: use directly
- list of tuples: convert to list

The goal is to return:
{
  "columns": [{"fieldname":"...","label":"..."}, ...],
  "rows": [{col_fieldname: value, ...}, ...],
  "raw": original_response
}

If normalization cannot find columns but response is a list of dicts, columns will be inferred from the union of keys.
"""

from typing import Any, Dict, List, Tuple


def _derive_fieldname_from_label(label: str) -> str:
    # simple normalization: lowercase, replace spaces and non-alnum with underscore
    import re
    fn = label.strip()
    # sometimes label includes newlines etc
    fn = re.sub(r"\s+", "_", fn)
    fn = re.sub(r"[^0-9a-zA-Z_]+", "", fn)
    return fn.lower()


def _parse_column(col: Any) -> Dict[str, str]:
    # Return {'fieldname':..., 'label':...}
    if isinstance(col, dict):
        fieldname = col.get("fieldname") or col.get("field") or col.get("id")
        label = col.get("label") or col.get("label_text") or fieldname
        if not fieldname and label:
            fieldname = _derive_fieldname_from_label(label)
        return {"fieldname": fieldname, "label": label}
    if isinstance(col, str):
        # ERPNext sometimes uses strings like "Customer:Link/Customer:200" or just "Customer"
        parts = col.split(":")
        label = parts[0]
        fieldname = _derive_fieldname_from_label(label)
        return {"fieldname": fieldname, "label": label}
    # Fallback
    label = str(col)
    return {"fieldname": _derive_fieldname_from_label(label), "label": label}


def _extract_columns_and_result(resp: Any) -> Tuple[List[Dict[str, str]], Any]:
    # Search known locations for columns/result
    if not isinstance(resp, dict):
        # If it's a list of dicts
        if isinstance(resp, list):
            # infer columns
            cols = []
            keys = set()
            for item in resp:
                if isinstance(item, dict):
                    keys.update(item.keys())
            cols = [{"fieldname": _derive_fieldname_from_label(k), "label": k} for k in keys]
            return cols, resp
        return [], resp

    # check nested keys
    for container_key in ("data", "message", None):
        container = resp if container_key is None else resp.get(container_key)
        if not container:
            continue
        # if container is dict and has columns/result
        if isinstance(container, dict) and ("columns" in container or "result" in container):
            columns = container.get("columns", [])
            result = container.get("result", [])
            # sometimes container has 'result' as list of dicts
            parsed_columns = [_parse_column(c) for c in columns] if columns else []
            return parsed_columns, result
        # if container itself is list
        if isinstance(container, list):
            # infer columns from keys
            keys = set()
            for item in container:
                if isinstance(item, dict):
                    keys.update(item.keys())
            cols = [{"fieldname": _derive_fieldname_from_label(k), "label": k} for k in keys]
            return cols, container
        # if container is dict but columns not present, maybe top-level keys are columns/result
    # top-level columns/result
    if "columns" in resp or "result" in resp:
        columns = resp.get("columns", [])
        result = resp.get("result", [])
        parsed_columns = [_parse_column(c) for c in columns] if columns else []
        return parsed_columns, result
    # fallback: see if resp has 'data' that's a list of dicts
    if isinstance(resp.get("data"), list):
        keys = set()
        for item in resp.get("data"):
            if isinstance(item, dict):
                keys.update(item.keys())
        cols = [{"fieldname": _derive_fieldname_from_label(k), "label": k} for k in keys]
        return cols, resp.get("data")

    return [], resp


def normalize_report(resp: Any) -> Dict[str, Any]:
    original = resp
    cols, result = _extract_columns_and_result(resp)

    rows: List[Dict[str, Any]] = []

    # If result is list of lists and we have cols, map them
    if isinstance(result, list) and result and all(isinstance(r, (list, tuple)) for r in result) and cols:
        # ensure cols length matches
        for row in result:
            row_dict = {}
            for i, val in enumerate(row):
                if i < len(cols):
                    key = cols[i].get("fieldname") or cols[i].get("label")
                else:
                    key = f"col_{i}"
                row_dict[key] = val
            rows.append(row_dict)
        return {"columns": cols, "rows": rows, "raw": original}

    # If result is list of dicts, normalize fieldnames
    if isinstance(result, list) and result and all(isinstance(r, dict) for r in result):
        # if cols empty, infer from keys
        if not cols:
            keys = set()
            for item in result:
                keys.update(item.keys())
            cols = [{"fieldname": _derive_fieldname_from_label(k), "label": k} for k in keys]
        for item in result:
            row = {}
            for col in cols:
                key = col.get("label")
                fieldname = col.get("fieldname")
                # prefer label key from item if present, else try fieldname
                if key in item:
                    row[fieldname] = item.get(key)
                elif fieldname in item:
                    row[fieldname] = item.get(fieldname)
                else:
                    # try lowercased label
                    low = key.lower()
                    if low in item:
                        row[fieldname] = item.get(low)
                    else:
                        # try original
                        row[fieldname] = item.get(key)
            rows.append(row)
        return {"columns": cols, "rows": rows, "raw": original}

    # If result is a flat list of values, wrap as rows
    if isinstance(result, list) and result and all(not isinstance(r, (list, dict, tuple)) for r in result):
        # single column
        col = {"fieldname": "value", "label": "Value"}
        for v in result:
            rows.append({"value": v})
        return {"columns": [col], "rows": rows, "raw": original}

    # If we couldn't interpret, return original in rows
    return {"columns": cols, "rows": [], "raw": original}

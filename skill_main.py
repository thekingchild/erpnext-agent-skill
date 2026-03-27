"""Main skill entrypoint for ERPNext / Frappe API operations.

Supported intents:
  test_connect, list, get, create, update, delete,
  run_report, call_method, stream_export,
  search, count, get_meta, list_doctypes
"""

from typing import Any, Dict

from erpnext_client import ERPNextClient, CredentialError
from nl_parser import parse_nl_filters
from report_parser import normalize_report
from skill_exports import export_data


def _build_filters(payload: Dict[str, Any]) -> Any:
    """Merge explicit filters with optional NL filters."""
    filters = payload.get("filters") or []
    nl = payload.get("nl_filters")
    if not nl:
        return filters or None

    field = payload.get("nl_field", "posting_date")
    nl_filters = parse_nl_filters(
        nl,
        field=field,
        fiscal_year_start=payload.get("fiscal_year_start", 1),
        week_mode=payload.get("week_mode", "to_today"),
    )
    return (filters or []) + nl_filters


def _maybe_export(
    data: Any, export_cfg: Dict[str, Any], default_name: str
) -> Dict[str, Any]:
    """Export rows to csv/xlsx/jsonl when requested."""
    fmt = export_cfg.get("format", "csv").lower()
    filename = export_cfg.get("filename") or f"{default_name}.{fmt}"

    rows = []
    if isinstance(data, dict):
        rows = data.get("rows") or data.get("data") or []
    elif isinstance(data, list):
        rows = data

    if not isinstance(rows, list):
        rows = []

    path = export_data(rows, filename, fmt=fmt)
    return {
        "path": path,
        "send_requested": bool(export_cfg.get("send", False)),
        "format": fmt,
    }


def handle_intent(
    intent_name: str, payload: Dict[str, Any], prefix: str = ""
) -> Dict[str, Any]:
    """Generic entrypoint for the skill.

    intent_name: e.g. 'test_connect', 'list', 'get', 'create', 'update', 'delete', 'run_report'
    payload: dict with intent-specific parameters
    prefix: optional env var prefix to support namespacing
    """
    try:
        client = ERPNextClient(prefix=prefix)
    except CredentialError as e:
        return {"error": str(e)}

    try:
        if intent_name == "test_connect":
            result = client.test_connect()
            return (
                result if isinstance(result, dict) else {"ok": True, "result": result}
            )

        if intent_name == "list":
            doctype = payload.get("doctype")
            if not doctype:
                return {"error": "Missing 'doctype' in payload"}

            filters = _build_filters(payload)
            result = client.get_list(
                doctype,
                fields=payload.get("fields"),
                filters=filters,
                order_by=payload.get("order_by"),
                limit_page_length=payload.get("limit", 20),
                limit_start=payload.get("start", 0),
            )

            export = payload.get("export")
            if export:
                export_result = _maybe_export(
                    result, export, f"{doctype.replace(' ', '_')}_export"
                )
                return {"ok": True, "data": result, "export": export_result}

            return {"ok": True, "data": result}

        if intent_name == "stream_export":
            doctype = payload.get("doctype")
            if not doctype:
                return {"error": "Missing 'doctype' in payload"}
            fmt = payload.get("format", "jsonl")
            filename = (
                payload.get("filename") or f"{doctype.replace(' ', '_')}_stream.{fmt}"
            )
            res = client.get_all_stream(
                doctype,
                filename,
                fields=payload.get("fields"),
                filters=payload.get("filters"),
                order_by=payload.get("order_by"),
                page_size=payload.get("page_size", 200),
                format=fmt,
            )
            return {
                "ok": True,
                "stream": res,
                "send_requested": bool(payload.get("send", False)),
            }

        if intent_name == "get":
            doctype = payload.get("doctype")
            name = payload.get("name")
            if not (doctype and name):
                return {"error": "Missing 'doctype' or 'name' in payload"}
            return {
                "ok": True,
                "data": client.get_doc(doctype, name, fields=payload.get("fields")),
            }

        if intent_name == "create":
            doctype = payload.get("doctype")
            doc = payload.get("doc")
            if not (doctype and doc):
                return {"error": "Missing 'doctype' or 'doc' in payload"}
            return {"ok": True, "data": client.create_doc(doctype, doc)}

        if intent_name == "update":
            doctype = payload.get("doctype")
            name = payload.get("name")
            changes = payload.get("changes")
            if not (doctype and name and changes):
                return {"error": "Missing 'doctype', 'name' or 'changes' in payload"}
            return {"ok": True, "data": client.update_doc(doctype, name, changes)}

        if intent_name == "delete":
            doctype = payload.get("doctype")
            name = payload.get("name")
            if not (doctype and name):
                return {"error": "Missing 'doctype' or 'name' in payload"}
            return {"ok": True, "data": client.delete_doc(doctype, name)}

        if intent_name == "run_report":
            name = payload.get("name")
            doctype = payload.get("doctype", "Report")
            if not name:
                return {"error": "Missing 'name' for report"}
            result = client.run_report(
                name,
                doctype=doctype,
                filters=payload.get("filters"),
                fields=payload.get("fields"),
                limit=payload.get("limit", 1000),
            )
            norm = normalize_report(result)

            export = payload.get("export")
            if export:
                export_result = _maybe_export(
                    norm, export, f"{name.replace(' ', '_')}_report"
                )
                return {
                    "ok": True,
                    "raw": result,
                    "normalized": norm,
                    "export": export_result,
                }

            return {"ok": True, "raw": result, "normalized": norm}

        if intent_name == "call_method":
            method_path = payload.get("method_path")
            params = payload.get("params", {})
            if not method_path:
                return {"error": "Missing 'method_path' in payload"}
            result = client.call_method(method_path, params=params)
            norm = normalize_report(result)

            export = payload.get("export")
            if export:
                export_result = _maybe_export(
                    norm, export, method_path.replace("/", "_")
                )
                return {
                    "ok": True,
                    "raw": result,
                    "normalized": norm,
                    "export": export_result,
                }

            return {"ok": True, "raw": result, "normalized": norm}

        if intent_name == "search":
            doctype = payload.get("doctype")
            text = payload.get("text")
            if not doctype or text is None:
                return {"error": "Missing 'doctype' or 'text' in payload"}
            result = client.search(
                doctype=doctype,
                text=str(text),
                filters=payload.get("filters"),
                limit=payload.get("limit", 20),
            )
            return {"ok": True, "data": result}

        if intent_name == "count":
            doctype = payload.get("doctype")
            if not doctype:
                return {"error": "Missing 'doctype' in payload"}
            filters = _build_filters(payload)
            total = client.count(doctype=doctype, filters=filters)
            return {"ok": True, "count": total}

        if intent_name == "get_meta":
            doctype = payload.get("doctype")
            if not doctype:
                return {"error": "Missing 'doctype' in payload"}
            meta = client.get_meta(doctype=doctype)
            return {"ok": True, "data": meta}

        if intent_name == "list_doctypes":
            data = client.get_doctypes(
                module=payload.get("module"), limit=payload.get("limit", 200)
            )
            return {"ok": True, "data": data}

        return {"error": f"Unsupported intent: {intent_name}"}

    except Exception as e:
        return {"error": str(e)}

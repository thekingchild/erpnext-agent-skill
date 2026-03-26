"""
Skill main entrypoint for ERPNext / Frappe API Skill

Provides a simple handle_intent function agents can call. Uses erpnext_client. Reads creds from env by default.
"""

from typing import Any, Dict
from erpnext_client import ERPNextClient, CredentialError
from nl_parser import parse_nl_filters
from skill_exports import json_list_to_csv, json_list_to_xlsx
from report_parser import normalize_report


def handle_intent(intent_name: str, payload: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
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
            user = client.test_connect()
            return {"ok": True, "user": user}

        if intent_name == "list":
            doctype = payload.get("doctype")
            if not doctype:
                return {"error": "Missing 'doctype' in payload"}

            # support natural-language date filters via 'nl_filters' and 'nl_field'
            filters = payload.get("filters") or []
            nl = payload.get("nl_filters")
            if nl:
                field = payload.get("nl_field", "posting_date")
                try:
                    nl_f = parse_nl_filters(nl, field=field, fiscal_year_start=payload.get("fiscal_year_start", 1), week_mode=payload.get("week_mode", "to_today"))
                    # merge: append nl filters (caller can still pass more in filters)
                    filters = (filters or []) + nl_f
                except Exception as e:
                    return {"error": f"Unable to parse natural-language filters: {e}"}

            result = client.get_list(doctype, fields=payload.get("fields"), filters=filters or None, order_by=payload.get("order_by"), limit_page_length=payload.get("limit", 20), limit_start=payload.get("start", 0))
            # optional export
            export = payload.get("export")
            if export:
                fmt = export.get("format", "csv")
                filename = export.get("filename") or f"{doctype.replace(' ','_')}_export.{fmt}"
                data = result.get("data", []) if isinstance(result, dict) else []
                # allow exporting normalized rows if requested
                if export.get("use_normalized") and isinstance(result, dict):
                    # try to normalize and export rows
                    norm = normalize_report(result)
                    data = norm.get("rows", [])
                if fmt == "csv":
                    path = json_list_to_csv(filename, data)
                else:
                    path = json_list_to_xlsx(filename, data)
                # Return send_request flag for the agent to handle file sending using platform tools
                return {"ok": True, "data": result, "export": {"path": path, "send_requested": bool(export.get("send", False))}}
            return {"ok": True, "data": result}

        if intent_name == "stream_export":
            # stream large dataset to disk via client.get_all_stream
            doctype = payload.get("doctype")
            if not doctype:
                return {"error": "Missing 'doctype' in payload"}
            fmt = payload.get("format", "jsonl")
            filename = payload.get("filename") or f"{doctype.replace(' ','_')}_stream.{fmt}"
            res = client.get_all_stream(doctype, filename, fields=payload.get("fields"), filters=payload.get("filters"), order_by=payload.get("order_by"), page_size=payload.get("page_size", 200), format=fmt)
            return {"ok": True, "stream": res, "send_requested": bool(payload.get("send", False))}

        if intent_name == "get":
            doctype = payload.get("doctype")
            name = payload.get("name")
            if not (doctype and name):
                return {"error": "Missing 'doctype' or 'name' in payload"}
            return {"ok": True, "data": client.get_doc(doctype, name, fields=payload.get("fields"))}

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
            result = client.run_report(name, doctype=doctype, filters=payload.get("filters"), fields=payload.get("fields"), limit=payload.get("limit", 1000))
            # normalize script report shapes automatically
            try:
                norm = normalize_report(result)
            except Exception:
                norm = {"columns": [], "rows": [], "raw": result}
            # optional export of normalized rows
            export = payload.get("export")
            if export:
                fmt = export.get("format", "csv")
                filename = export.get("filename") or f"{name.replace(' ','_')}_report.{fmt}"
                data = norm.get("rows", [])
                if fmt == "csv":
                    path = json_list_to_csv(filename, data)
                else:
                    path = json_list_to_xlsx(filename, data)
                return {"ok": True, "raw": result, "normalized": norm, "export": {"path": path, "send_requested": bool(export.get("send", False))}}
            return {"ok": True, "raw": result, "normalized": norm}

        # Fallback: call a custom method
        if intent_name == "call_method":
            method_path = payload.get("method_path")
            params = payload.get("params", {})
            if not method_path:
                return {"error": "Missing 'method_path' in payload"}
            result = client.call_method(method_path, params=params)
            try:
                norm = normalize_report(result)
            except Exception:
                norm = {"columns": [], "rows": [], "raw": result}
            # optional export
            export = payload.get("export")
            if export:
                fmt = export.get("format", "csv")
                filename = export.get("filename") or f"{method_path.replace('/','_')}.{fmt}"
                data = norm.get("rows", [])
                if fmt == "csv":
                    path = json_list_to_csv(filename, data)
                else:
                    path = json_list_to_xlsx(filename, data)
                return {"ok": True, "raw": result, "normalized": norm, "export": {"path": path, "send_requested": bool(export.get("send", False))}}
            return {"ok": True, "raw": result, "normalized": norm}

        return {"error": f"Unsupported intent: {intent_name}"}

    except Exception as e:
        return {"error": str(e)}

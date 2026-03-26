"""
ERPNext / Frappe HTTP client

Reads credentials from environment variables by default:
- ERPNEXT_SITE_URL
- ERPNEXT_API_KEY
- ERPNEXT_API_SECRET

Optional prefix may be supplied to support namespaced env vars, e.g. prefix='ALPHA_' -> ALPHA_ERPNEXT_API_KEY

Author: Nova (senior engineer)
"""

import os
import requests
import json
import time
import datetime
import threading
from typing import Any, Dict, List, Optional


class CredentialError(Exception):
    pass


def _get_credential_env(prefix: str = ""):
    """Read credentials from environment variables with optional prefix."""
    def env(name: str):
        return os.environ.get(f"{prefix}{name}") if prefix else os.environ.get(name)

    # Try a few common variants for site var names
    site = env("ERPNEXT_SITE_URL") or env("SITE_URL") or os.environ.get("ERPNEXT_SITE_URL")
    api_key = env("ERPNEXT_API_KEY") or os.environ.get("ERPNEXT_API_KEY")
    api_secret = env("ERPNEXT_API_SECRET") or os.environ.get("ERPNEXT_API_SECRET")

    if not (site and api_key and api_secret):
        raise CredentialError(
            "Missing ERPNext credentials. Set ERPNEXT_SITE_URL, ERPNEXT_API_KEY and ERPNEXT_API_SECRET environment variables (or use a prefix)."
        )
    return site.rstrip('/'), api_key, api_secret


class ERPNextClient:
    def __init__(self, site: Optional[str] = None, api_key: Optional[str] = None, api_secret: Optional[str] = None,
                 prefix: str = "", timeout: int = 30, max_retries: int = 3, rate_limit_per_sec: Optional[float] = None,
                 circuit_failure_threshold: int = 5, circuit_open_seconds: int = 60):
        # Credentials precedence:
        # 1) Explicit args
        # 2) Prefixed env vars (prefix provided)
        # 3) Global env vars
        if site and api_key and api_secret:
            self.site = site.rstrip('/')
            self.api_key = api_key
            self.api_secret = api_secret
        else:
            site_env, api_key_env, api_secret_env = _get_credential_env(prefix=prefix)
            self.site, self.api_key, self.api_secret = site_env, api_key_env, api_secret_env

        self.auth_header = {"Authorization": f"token {self.api_key}:{self.api_secret}"}
        self.timeout = timeout
        self.max_retries = max_retries

        # rate limiting and circuit breaker
        self.rate_limit_per_sec = rate_limit_per_sec
        self._min_interval = 1.0 / rate_limit_per_sec if rate_limit_per_sec and rate_limit_per_sec > 0 else None
        self._last_request_time = 0.0
        self._lock = threading.Lock()
        self._failure_count = 0
        self._failure_threshold = circuit_failure_threshold
        self._circuit_open_until = 0
        self._circuit_open_seconds = circuit_open_seconds

    def _request(self, method: str, path: str, params=None, json_body=None, files=None):
        url = f"{self.site}{path}"
        headers = dict(self.auth_header)
        if json_body is not None and files is None:
            headers["Content-Type"] = "application/json"

        # Circuit breaker: if open, fail fast
        now = time.time()
        if self._circuit_open_until and now < self._circuit_open_until:
            raise RuntimeError(f"Circuit open until {datetime.datetime.fromtimestamp(self._circuit_open_until)}")

        last_exception = None
        for attempt in range(1, self.max_retries + 1):
            try:
                # Rate limiting (simple): ensure minimum interval between requests
                if self._min_interval is not None:
                    with self._lock:
                        elapsed = time.time() - self._last_request_time
                        if elapsed < self._min_interval:
                            time.sleep(self._min_interval - elapsed)
                        self._last_request_time = time.time()

                resp = requests.request(method, url, headers=headers, params=params, json=json_body, files=files, timeout=self.timeout)
                # Retry on transient server errors
                if resp.status_code in (429, 502, 503, 504):
                    # If server sent Retry-After, respect it
                    retry_after = None
                    try:
                        retry_after = int(resp.headers.get("Retry-After")) if resp.headers.get("Retry-After") else None
                    except Exception:
                        retry_after = None
                    if retry_after and retry_after > 0:
                        time.sleep(retry_after)
                    else:
                        time.sleep(2 ** attempt)
                    last_exception = RuntimeError(f"Transient error: {resp.status_code}")
                    # increment failure count
                    self._failure_count += 1
                    if self._failure_count >= self._failure_threshold:
                        self._circuit_open_until = time.time() + self._circuit_open_seconds
                    continue

                # Raise for 4xx and other 5xx
                resp.raise_for_status()

                # On success, reset failure counter and circuit
                self._failure_count = 0
                self._circuit_open_until = 0

                # Parse JSON if possible
                try:
                    return resp.json()
                except ValueError:
                    return {"raw": resp.text}

            except requests.HTTPError as e:
                # Non-retryable HTTP errors (except 429 which is above)
                # Surface helpful message
                try:
                    body = resp.json()
                except Exception:
                    body = {"raw": resp.text if 'resp' in locals() else str(e)}
                # increment failure count
                self._failure_count += 1
                if self._failure_count >= self._failure_threshold:
                    self._circuit_open_until = time.time() + self._circuit_open_seconds
                raise RuntimeError(f"HTTP error {resp.status_code}: {body}")
            except requests.RequestException as e:
                last_exception = e
                # increment failure count
                self._failure_count += 1
                if self._failure_count >= self._failure_threshold:
                    self._circuit_open_until = time.time() + self._circuit_open_seconds
                if attempt == self.max_retries:
                    break
                time.sleep(2 ** attempt)

        # If we exit loop with failure
        raise RuntimeError(f"Request to {url} failed after {self.max_retries} attempts: {last_exception}")

    # Convenience methods
    def test_connect(self) -> str:
        res = self._request("POST", "/api/method/frappe.auth.get_logged_user", json_body={})
        # Some instances return {"message": "user"}
        if isinstance(res, dict) and "message" in res:
            return res.get("message")
        # Otherwise, try common shapes
        if isinstance(res, dict) and "data" in res:
            return res.get("data")
        return str(res)

    def get_list(self, doctype: str, fields: Optional[List[str]] = None, filters: Optional[List] = None,
                 order_by: Optional[str] = None, limit_page_length: int = 20, limit_start: int = 0) -> Dict:
        params = {}
        if fields:
            params["fields"] = json.dumps(fields)
        if filters:
            params["filters"] = json.dumps(filters)
        if order_by:
            params["order_by"] = order_by
        params["limit_page_length"] = limit_page_length
        params["limit_start"] = limit_start
        return self._request("GET", f"/api/resource/{doctype}", params=params)

    def get_all(self, doctype: str, fields: Optional[List[str]] = None, filters: Optional[List] = None,
                order_by: Optional[str] = None, page_size: int = 200) -> List[Dict]:
        results = []
        start = 0
        while True:
            r = self.get_list(doctype, fields=fields, filters=filters, order_by=order_by,
                              limit_page_length=page_size, limit_start=start)
            data = r.get("data", []) if isinstance(r, dict) else []
            results.extend(data)
            if len(data) < page_size:
                break
            start += page_size
        return results

    def get_doc(self, doctype: str, name: str, fields: Optional[List[str]] = None) -> Dict:
        params = {}
        if fields:
            params["fields"] = json.dumps(fields)
        return self._request("GET", f"/api/resource/{doctype}/{name}", params=params)

    def create_doc(self, doctype: str, doc: Dict) -> Dict:
        return self._request("POST", f"/api/resource/{doctype}", json_body=doc)

    def update_doc(self, doctype: str, name: str, changes: Dict) -> Dict:
        return self._request("PUT", f"/api/resource/{doctype}/{name}", json_body=changes)

    def delete_doc(self, doctype: str, name: str) -> Dict:
        return self._request("DELETE", f"/api/resource/{doctype}/{name}")

    def run_report(self, name: str, doctype: str = "Report", filters: Optional[List] = None, fields: Optional[List] = None, limit: int = 1000):
        """Run a report with fallbacks for different report types.

        Tries standard reportview.get, falls back to query_report.run, and finally returns report doc if execution fails.
        """
        body = {"doctype": doctype, "name": name}
        if filters:
            body["filters"] = filters
        if fields:
            body["fields"] = fields
        body["limit"] = limit
        try:
            return self._request("POST", "/api/method/frappe.desk.reportview.get", json_body=body)
        except Exception as e:
            # Fallback: try query report runner
            try:
                qr_body = {"report_name": name, "filters": filters or []}
                return self._request("POST", "/api/method/frappe.desk.query_report.run", json_body=qr_body)
            except Exception:
                # Fallback: try to fetch the Report document for diagnostics
                try:
                    report_doc = self._request("GET", f"/api/resource/Report/{name}")
                    return {"error": "report invocation failed", "report_doc": report_doc, "exception": str(e)}
                except Exception:
                    # give up and re-raise original
                    raise

    def call_method(self, method_path: str, params: Optional[Dict] = None):
        return self._request("POST", f"/api/method/{method_path}", json_body=params or {})

    def upload_file(self, file_path: str, file_field_name: str = "file"):
        with open(file_path, "rb") as fh:
            files = {file_field_name: fh}
            return self._request("POST", "/api/method/upload_file", files=files)

    def get_user_roles(self, username: str) -> List[str]:
        """Attempt to fetch roles for a user. Returns list of role names or empty list if unavailable."""
        try:
            # Try to fetch the User doc with roles
            res = self._request("GET", f"/api/resource/User/{username}", params={"fields": json.dumps(["name","roles"])})
            # roles may be a list of dicts with role names
            data = res.get("data") if isinstance(res, dict) else None
            if isinstance(data, dict):
                roles = data.get("roles") or []
                # roles may be list of dicts or strings
                out = []
                for r in roles:
                    if isinstance(r, dict):
                        out.append(r.get("role") or r.get("role_name") or r.get("role_name"))
                    elif isinstance(r, str):
                        out.append(r)
                return [r for r in out if r]
        except Exception:
            pass
        return []

    def get_all_stream(self, doctype: str, file_path: str, fields: Optional[List[str]] = None, filters: Optional[List] = None,
                       order_by: Optional[str] = None, page_size: int = 200, format: str = "jsonl") -> Dict[str, Any]:
        """Stream all results for a doctype to a local file to avoid large memory usage.

        format: 'jsonl' or 'csv' or 'xlsx'
        Returns metadata dict with 'rows' and 'file_path'.
        """
        import csv
        try:
            from xlsxwriter import Workbook as XlsxWorkbook
        except Exception:
            XlsxWorkbook = None

        start = 0
        total = 0
        headers = None
        mode = format.lower()
        if mode == "xlsx" and XlsxWorkbook is None:
            raise RuntimeError("XLSX streaming requested but xlsxwriter is not installed")

        if mode == "xlsx":
            # create workbook and write rows incrementally
            workbook = XlsxWorkbook(file_path)
            ws = workbook.add_worksheet('data')
            row_index = 0
            while True:
                r = self.get_list(doctype, fields=fields, filters=filters, order_by=order_by, limit_page_length=page_size, limit_start=start)
                data = r.get("data", []) if isinstance(r, dict) else []
                if not data:
                    break
                # determine headers
                if headers is None and isinstance(data[0], dict):
                    headers = list(data[0].keys())
                    for c, h in enumerate(headers):
                        ws.write(0, c, h)
                    row_index = 1
                for row in data:
                    for c, h in enumerate(headers):
                        ws.write(row_index, c, row.get(h, ""))
                    row_index += 1
                    total += 1
                if len(data) < page_size:
                    break
                start += page_size
            workbook.close()
            return {"rows": total, "file_path": file_path}

        # jsonl or csv
        with open(file_path, "w", newline='', encoding='utf-8') as fh:
            writer = None
            while True:
                r = self.get_list(doctype, fields=fields, filters=filters, order_by=order_by, limit_page_length=page_size, limit_start=start)
                data = r.get("data", []) if isinstance(r, dict) else []
                if not data:
                    break
                # determine headers from first row
                if headers is None and isinstance(data[0], dict):
                    headers = list(data[0].keys())
                    if mode == "csv":
                        writer = csv.DictWriter(fh, fieldnames=headers)
                        writer.writeheader()
                for row in data:
                    total += 1
                    if mode == "jsonl":
                        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                    elif mode == "csv":
                        # ensure writer
                        if writer is None:
                            headers = list(row.keys())
                            writer = csv.DictWriter(fh, fieldnames=headers)
                            writer.writeheader()
                        writer.writerow({k: (v if v is not None else "") for k, v in row.items()})
                if len(data) < page_size:
                    break
                start += page_size
        return {"rows": total, "file_path": file_path}

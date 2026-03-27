"""
ERPNext / Frappe HTTP Client

Production-grade client for Frappe Framework REST API and RPC endpoints.
Supports CRUD, search, reports, file operations, bulk ops, metadata, and more.

Auth methods: API Key/Secret (token), Username/Password (session), OAuth2 bearer.
Credentials read from env vars or passed explicitly.

Env vars:
  ERPNEXT_SITE_URL, ERPNEXT_API_KEY, ERPNEXT_API_SECRET
  FRAPPE_SITE_URL, FRAPPE_API_KEY, FRAPPE_API_SECRET
  ERPNEXT_USERNAME, ERPNEXT_PASSWORD

Optional prefix for namespacing: prefix='ALPHA_' -> ALPHA_ERPNEXT_API_KEY
"""

import os
import json
import time
import datetime
import threading
import logging
import importlib
from typing import Any, Dict, List, Optional, Union

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class ERPNextError(Exception):
    """Base exception for ERPNext client errors."""

    def __init__(self, message: str, status_code: int = 0, response_body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body


class CredentialError(ERPNextError):
    """Missing or invalid credentials."""

    pass


class AuthenticationError(ERPNextError):
    """Authentication failed (401/403)."""

    pass


class NotFoundError(ERPNextError):
    """Resource not found (404)."""

    pass


class RateLimitError(ERPNextError):
    """Rate limited (429)."""

    pass


class ServerError(ERPNextError):
    """Server-side error (5xx)."""

    pass


class ValidationError(ERPNextError):
    """Validation error from Frappe (400/417)."""

    pass


# ---------------------------------------------------------------------------
# Credential helpers
# ---------------------------------------------------------------------------


def _env(name: str, prefix: str = "") -> Optional[str]:
    """Read env var with optional prefix."""
    if prefix:
        val = os.environ.get(f"{prefix}{name}")
        if val:
            return val
    return os.environ.get(name)


def load_credentials(
    site: Optional[str] = None,
    api_key: Optional[str] = None,
    api_secret: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    prefix: str = "",
) -> Dict[str, Optional[str]]:
    """Resolve credentials from explicit args or environment variables.

    Precedence: explicit args > prefixed env > global env.
    Returns dict with 'site', 'api_key', 'api_secret', 'username', 'password'.
    """
    s = (
        site
        or _env("ERPNEXT_SITE_URL", prefix)
        or _env("FRAPPE_SITE_URL", prefix)
        or _env("SITE_URL", prefix)
    )
    k = api_key or _env("ERPNEXT_API_KEY", prefix) or _env("FRAPPE_API_KEY", prefix)
    sec = (
        api_secret
        or _env("ERPNEXT_API_SECRET", prefix)
        or _env("FRAPPE_API_SECRET", prefix)
    )
    u = username or _env("ERPNEXT_USERNAME", prefix) or _env("FRAPPE_USERNAME", prefix)
    p = password or _env("ERPNEXT_PASSWORD", prefix) or _env("FRAPPE_PASSWORD", prefix)

    if not s:
        raise CredentialError(
            "Missing site URL. Set ERPNEXT_SITE_URL or FRAPPE_SITE_URL env var."
        )

    if not (k and sec) and not (u and p):
        raise CredentialError(
            "Missing credentials. Set ERPNEXT_API_KEY + ERPNEXT_API_SECRET "
            "or ERPNEXT_USERNAME + ERPNEXT_PASSWORD env vars."
        )

    return {
        "site": s.rstrip("/"),
        "api_key": k,
        "api_secret": sec,
        "username": u,
        "password": p,
    }


def _get_credential_env(prefix: str = ""):
    """Backward-compatible credential helper returning token credentials.

    Returns:
        (site, api_key, api_secret)
    """
    creds = load_credentials(prefix=prefix)
    if not (creds.get("api_key") and creds.get("api_secret")):
        raise CredentialError(
            "Missing ERPNext API token credentials. Set ERPNEXT_API_KEY and ERPNEXT_API_SECRET."
        )
    return creds["site"], creds["api_key"], creds["api_secret"]


# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------


class _RateLimiter:
    """Token-bucket rate limiter (thread-safe)."""

    def __init__(self, rate: Optional[float] = None):
        self._rate = rate
        self._min_interval = 1.0 / rate if rate and rate > 0 else None
        self._last = 0.0
        self._lock = threading.Lock()

    def acquire(self):
        if self._min_interval is None:
            return
        with self._lock:
            elapsed = time.monotonic() - self._last
            if elapsed < self._min_interval:
                time.sleep(self._min_interval - elapsed)
            self._last = time.monotonic()


# ---------------------------------------------------------------------------
# Circuit breaker
# ---------------------------------------------------------------------------


class _CircuitBreaker:
    """Simple circuit breaker (thread-safe)."""

    def __init__(self, threshold: int = 5, reset_seconds: int = 60):
        self._threshold = threshold
        self._reset_seconds = reset_seconds
        self._failures = 0
        self._open_until = 0.0
        self._lock = threading.Lock()

    @property
    def is_open(self) -> bool:
        return time.monotonic() < self._open_until

    def record_failure(self):
        with self._lock:
            self._failures += 1
            if self._failures >= self._threshold:
                self._open_until = time.monotonic() + self._reset_seconds
                logger.warning("Circuit breaker opened for %ds", self._reset_seconds)

    def record_success(self):
        with self._lock:
            self._failures = 0
            self._open_until = 0.0


# ---------------------------------------------------------------------------
# ERPNext Client
# ---------------------------------------------------------------------------


class ERPNextClient:
    """Full-featured Frappe/ERPNext REST + RPC client.

    Usage:
        client = ERPNextClient()  # reads from env
        client = ERPNextClient(site="...", api_key="...", api_secret="...")
        client = ERPNextClient(site="...", username="...", password="...")

        # CRUD
        docs = client.list("Customer", fields=["name","customer_name"], filters=...)
        doc = client.get("Customer", "CUST-00001")
        new = client.create("Customer", {"customer_name": "Acme"})
        client.update("Customer", "CUST-00001", {"customer_name": "Acme Corp"})
        client.delete("Customer", "CUST-00001")

        # Search
        results = client.search("Customer", "acme")
        count = client.count("Customer", filters=...)

        # Reports
        report = client.run_report("Sales Analytics", filters=...)

        # Metadata
        meta = client.get_meta("Customer")
        fields = client.get_fieldnames("Customer")

        # Files
        client.upload_file("/path/to/file.pdf")
        client.download_file("/files/file.pdf", "/local/path.pdf")

        # Custom methods
        result = client.call("my_app.api.get_summary", {"year": 2024})
    """

    API_VERSIONS = ["/api", "/api/v1"]

    def __init__(
        self,
        site: Optional[str] = None,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        prefix: str = "",
        timeout: int = 30,
        max_retries: int = 3,
        rate_limit_per_sec: Optional[float] = None,
        circuit_failure_threshold: int = 5,
        circuit_open_seconds: int = 60,
        verify_ssl: bool = True,
        api_version: str = "/api",
    ):
        creds = load_credentials(site, api_key, api_secret, username, password, prefix)
        self.site = creds["site"]
        self._api_key = creds["api_key"]
        self._api_secret = creds["api_secret"]
        self._username = creds["username"]
        self._password = creds["password"]
        self._api_version = api_version
        self.timeout = timeout
        self.verify_ssl = verify_ssl

        # Build session with connection pooling and retry strategy
        self._session = requests.Session()
        retry_strategy = Retry(
            total=max_retries,
            backoff_factor=0.5,
            status_forcelist=[429, 502, 503, 504],
            allowed_methods=["GET", "HEAD", "OPTIONS", "POST", "PUT", "DELETE"],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy, pool_maxsize=10)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

        # Auth setup
        self._auth_mode = "token" if (self._api_key and self._api_secret) else "session"
        if self._auth_mode == "token":
            self._session.headers.update(
                {
                    "Authorization": f"token {self._api_key}:{self._api_secret}",
                    "Accept": "application/json",
                }
            )
        else:
            self._session.headers.update({"Accept": "application/json"})
            self._login()

        # Infra
        self._rate_limiter = _RateLimiter(rate_limit_per_sec)
        self._circuit_breaker = _CircuitBreaker(
            threshold=circuit_failure_threshold, reset_seconds=circuit_open_seconds
        )

    def _login(self):
        """Authenticate via username/password (session-based)."""
        url = f"{self.site}/api/method/login"
        resp = self._raw_request(
            "POST",
            url,
            json_body={
                "usr": self._username,
                "pwd": self._password,
            },
        )
        if resp.status_code != 200:
            raise AuthenticationError(
                f"Login failed: {resp.status_code}",
                status_code=resp.status_code,
            )

    def close(self):
        """Close the underlying session."""
        self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    # ---- Internal request machinery ----

    def _raw_request(
        self,
        method: str,
        url: str,
        params: Optional[Dict] = None,
        json_body: Any = None,
        files: Optional[Dict] = None,
        stream: bool = False,
    ) -> requests.Response:
        """Issue a raw HTTP request (used for login)."""
        return self._session.request(
            method,
            url,
            params=params,
            json=json_body,
            files=files,
            timeout=self.timeout,
            verify=self.verify_ssl,
            stream=stream,
        )

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict] = None,
        json_body: Any = None,
        files: Optional[Dict] = None,
        stream: bool = False,
    ) -> Any:
        """Issue a request with rate limiting, circuit breaker, error mapping."""
        if self._circuit_breaker.is_open:
            raise ServerError(
                "Circuit breaker is open; requests are temporarily blocked."
            )

        self._rate_limiter.acquire()

        url = f"{self.site}{path}"
        try:
            resp = self._session.request(
                method,
                url,
                params=params,
                json=json_body,
                files=files,
                timeout=self.timeout,
                verify=self.verify_ssl,
                stream=stream,
            )
        except requests.RequestException as e:
            self._circuit_breaker.record_failure()
            raise ServerError(f"Connection error: {e}") from e

        # Map status codes to exceptions
        if resp.status_code == 401:
            self._circuit_breaker.record_failure()
            raise AuthenticationError(
                "Authentication failed. Check API key/secret.",
                status_code=401,
            )
        if resp.status_code == 403:
            self._circuit_breaker.record_failure()
            raise AuthenticationError(
                "Permission denied. Insufficient API permissions.",
                status_code=403,
            )
        if resp.status_code == 404:
            raise NotFoundError(
                f"Resource not found: {path}",
                status_code=404,
            )
        if resp.status_code == 429:
            self._circuit_breaker.record_failure()
            retry_after = resp.headers.get("Retry-After")
            raise RateLimitError(
                f"Rate limited. Retry-After: {retry_after}",
                status_code=429,
            )
        if resp.status_code in (400, 417):
            body = _safe_json(resp)
            msg = _extract_error_message(body)
            raise ValidationError(msg, status_code=resp.status_code, response_body=body)
        if resp.status_code >= 500:
            self._circuit_breaker.record_failure()
            body = _safe_json(resp)
            msg = _extract_error_message(body)
            raise ServerError(msg, status_code=resp.status_code, response_body=body)

        # 2xx success
        self._circuit_breaker.record_success()

        if stream:
            return resp

        return _safe_json(resp)

    # ---- Connection test ----

    def test_connect(self) -> Dict[str, Any]:
        """Test connectivity and authentication. Returns user info dict."""
        try:
            res = self._request(
                "POST",
                f"{self._api_version}/method/frappe.auth.get_logged_user",
                json_body={},
            )
            user = res.get("message") if isinstance(res, dict) else str(res)
            return {"ok": True, "user": user, "site": self.site}
        except Exception as e:
            return {"ok": False, "error": str(e), "site": self.site}

    # ---- REST CRUD ----

    def list(
        self,
        doctype: str,
        fields: Optional[List[str]] = None,
        filters: Optional[Union[List, Dict]] = None,
        or_filters: Optional[List] = None,
        order_by: Optional[str] = None,
        group_by: Optional[str] = None,
        limit: int = 20,
        start: int = 0,
    ) -> Dict[str, Any]:
        """List documents of a doctype (GET /api/resource/{doctype}).

        Args:
            doctype: Frappe doctype name (e.g., "Customer", "Sales Order").
            fields: List of field names to return. ["*"] for all.
            filters: Frappe-style filters: [["field","op","value"], ...] or {"field":"val"}.
            or_filters: OR conditions (same format as filters).
            order_by: e.g. "creation desc", "modified asc".
            group_by: Group results by field.
            limit: Max records per page.
            start: Offset for pagination.

        Returns:
            Dict with "data" key containing list of document dicts.
        """
        params: Dict[str, Any] = {"limit_page_length": limit, "limit_start": start}
        if fields:
            params["fields"] = json.dumps(fields)
        if filters:
            params["filters"] = json.dumps(filters)
        if or_filters:
            params["or_filters"] = json.dumps(or_filters)
        if order_by:
            params["order_by"] = order_by
        if group_by:
            params["group_by"] = group_by
        return self._request(
            "GET", f"{self._api_version}/resource/{doctype}", params=params
        )

    # Backward-compatible aliases
    def get_list(
        self,
        doctype: str,
        fields: Optional[List[str]] = None,
        filters: Optional[Union[List, Dict]] = None,
        order_by: Optional[str] = None,
        limit_page_length: int = 20,
        limit_start: int = 0,
    ) -> Dict[str, Any]:
        return self.list(
            doctype=doctype,
            fields=fields,
            filters=filters,
            order_by=order_by,
            limit=limit_page_length,
            start=limit_start,
        )

    def get_all(
        self,
        doctype: str,
        fields: Optional[List[str]] = None,
        filters: Optional[Union[List, Dict]] = None,
        order_by: Optional[str] = None,
        page_size: int = 200,
        max_records: Optional[int] = None,
    ) -> List[Dict]:
        """Fetch all matching documents with automatic pagination.

        Args:
            page_size: Records per page request.
            max_records: Stop after this many total records (None = no limit).

        Returns:
            List of document dicts.
        """
        results: List[Dict] = []
        start = 0
        while True:
            r = self.list(
                doctype,
                fields=fields,
                filters=filters,
                order_by=order_by,
                limit=page_size,
                start=start,
            )
            data = r.get("data", []) if isinstance(r, dict) else []
            results.extend(data)
            if len(data) < page_size:
                break
            start += page_size
            if max_records and len(results) >= max_records:
                results = results[:max_records]
                break
        return results

    def get_all_stream(
        self,
        doctype: str,
        file_path: str,
        fields: Optional[List[str]] = None,
        filters: Optional[Union[List, Dict]] = None,
        order_by: Optional[str] = None,
        page_size: int = 200,
        format: str = "jsonl",
    ) -> Dict[str, Any]:
        return self.stream_export(
            doctype=doctype,
            file_path=file_path,
            fields=fields,
            filters=filters,
            order_by=order_by,
            page_size=page_size,
            fmt=format,
        )

    def get(
        self,
        doctype: str,
        name: str,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Get a single document by name (GET /api/resource/{doctype}/{name}).

        Args:
            doctype: Doctype name.
            name: Document name/ID.
            fields: Specific fields to return. ["*"] for all (default).

        Returns:
            Dict with "data" key containing the document.
        """
        params: Dict[str, Any] = {}
        if fields:
            params["fields"] = json.dumps(fields)
        else:
            params["fields"] = json.dumps(["*"])
        return self._request(
            "GET", f"{self._api_version}/resource/{doctype}/{name}", params=params
        )

    def get_doc(
        self,
        doctype: str,
        name: str,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        return self.get(doctype=doctype, name=name, fields=fields)

    def create(self, doctype: str, doc: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new document (POST /api/resource/{doctype}).

        Args:
            doctype: Doctype name.
            doc: Document data as dict.

        Returns:
            Dict with created document data.
        """
        return self._request(
            "POST", f"{self._api_version}/resource/{doctype}", json_body=doc
        )

    def create_doc(self, doctype: str, doc: Dict[str, Any]) -> Dict[str, Any]:
        return self.create(doctype=doctype, doc=doc)

    def update(
        self, doctype: str, name: str, changes: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Update an existing document (PUT /api/resource/{doctype}/{name}).

        Supports partial updates.

        Args:
            doctype: Doctype name.
            name: Document name/ID.
            changes: Fields to update.

        Returns:
            Dict with updated document data.
        """
        return self._request(
            "PUT", f"{self._api_version}/resource/{doctype}/{name}", json_body=changes
        )

    def update_doc(
        self, doctype: str, name: str, changes: Dict[str, Any]
    ) -> Dict[str, Any]:
        return self.update(doctype=doctype, name=name, changes=changes)

    def delete(self, doctype: str, name: str) -> Dict[str, Any]:
        """Delete a document (DELETE /api/resource/{doctype}/{name}).

        Args:
            doctype: Doctype name.
            name: Document name/ID.

        Returns:
            Dict confirming deletion.
        """
        return self._request("DELETE", f"{self._api_version}/resource/{doctype}/{name}")

    def delete_doc(self, doctype: str, name: str) -> Dict[str, Any]:
        return self.delete(doctype=doctype, name=name)

    # ---- Bulk operations ----

    def bulk_create(
        self, doctype: str, docs: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Create multiple documents sequentially.

        Returns list of result/exception for each document.
        """
        results = []
        for doc in docs:
            try:
                r = self.create(doctype, doc)
                results.append({"ok": True, "data": r})
            except Exception as e:
                results.append({"ok": False, "error": str(e), "doc": doc})
        return results

    def bulk_update(
        self,
        doctype: str,
        updates: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Update multiple documents. Each item in updates must have 'name' and update fields.

        Args:
            updates: [{"name": "ID-001", "field": "value"}, ...]

        Returns:
            List of result/exception for each update.
        """
        results = []
        for item in updates:
            name = item.pop("name", None)
            if not name:
                results.append({"ok": False, "error": "Missing 'name' in update item"})
                continue
            try:
                r = self.update(doctype, name, item)
                results.append({"ok": True, "data": r})
            except Exception as e:
                results.append({"ok": False, "error": str(e), "name": name})
        return results

    # ---- Search ----

    def search(
        self,
        doctype: str,
        text: str,
        filters: Optional[Union[List, Dict]] = None,
        limit: int = 20,
    ) -> List[Dict]:
        """Full-text / link search using frappe.search.search_link.

        Args:
            doctype: Doctype to search.
            text: Search text.
            filters: Additional filters.
            limit: Max results.

        Returns:
            List of matching document dicts.
        """
        body = {
            "doctype": doctype,
            "txt": text,
            "filters": filters or {},
            "limit": limit,
        }
        res = self._request(
            "POST",
            f"{self._api_version}/method/frappe.search.search_link",
            json_body=body,
        )
        if isinstance(res, dict) and "results" in res:
            return res["results"]
        if isinstance(res, list):
            return res
        return []

    def count(
        self,
        doctype: str,
        filters: Optional[Union[List, Dict]] = None,
    ) -> int:
        """Count documents matching filters.

        Uses the reportview API with count aggregation.
        """
        body = {
            "doctype": doctype,
            "filters": filters or [],
            "fields": ["count(*) as total_count"],
        }
        try:
            res = self._request(
                "POST",
                f"{self._api_version}/method/frappe.desk.reportview.get",
                json_body=body,
            )
            if isinstance(res, dict):
                data = res.get("data", res.get("message", {}).get("result", []))
                if isinstance(data, list) and data:
                    row = data[0]
                    if isinstance(row, dict):
                        return int(row.get("total_count", 0))
                    if isinstance(row, (list, tuple)) and row:
                        return int(row[0])
            return 0
        except Exception:
            # Fallback: fetch all and count
            return len(self.get_all(doctype, fields=["name"], filters=filters))

    # ---- Reports ----

    def run_report(
        self,
        name: str,
        doctype: str = "Report",
        filters: Optional[Union[List, Dict]] = None,
        fields: Optional[List[str]] = None,
        limit: int = 1000,
        order_by: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run an ERPNext report.

        Tries reportview.get first, then falls back to query_report.run.

        Args:
            name: Report name.
            doctype: Report doctype context.
            filters: Report filters.
            fields: Fields to return.
            limit: Max rows.
            order_by: Sort order.

        Returns:
            Raw report response dict.
        """
        # Attempt 1: reportview
        body: Dict[str, Any] = {"doctype": doctype, "name": name}
        if filters:
            body["filters"] = filters
        if fields:
            body["fields"] = fields
        body["limit"] = limit
        if order_by:
            body["order_by"] = order_by

        try:
            return self._request(
                "POST",
                f"{self._api_version}/method/frappe.desk.reportview.get",
                json_body=body,
            )
        except Exception:
            pass

        # Attempt 2: query_report.run
        qr_body: Dict[str, Any] = {"report_name": name}
        if filters:
            qr_body["filters"] = filters
        if limit:
            qr_body["limit"] = limit
        try:
            return self._request(
                "POST",
                f"{self._api_version}/method/frappe.desk.query_report.run",
                json_body=qr_body,
            )
        except Exception:
            pass

        # Attempt 3: fetch the Report document itself
        try:
            return self._request("GET", f"{self._api_version}/resource/Report/{name}")
        except Exception as e:
            raise ERPNextError(f"Failed to run report '{name}': {e}")

    # ---- Metadata / Schema ----

    def get_meta(self, doctype: str) -> Dict[str, Any]:
        """Fetch doctype metadata including fields, permissions, etc.

        Uses frappe.desk.form.load.getdoctype RPC.
        """
        try:
            res = self._request(
                "POST",
                f"{self._api_version}/method/frappe.desk.form.load.getdoctype",
                json_body={"doctype": doctype},
            )
            if isinstance(res, dict):
                docs = res.get("docs", [])
                if docs:
                    return docs[0]
            return res
        except Exception:
            # Fallback: fetch DocType document
            try:
                r = self._request(
                    "GET", f"{self._api_version}/resource/DocType/{doctype}"
                )
                return r.get("data", r)
            except Exception as e:
                raise ERPNextError(f"Failed to get metadata for '{doctype}': {e}")

    def get_fieldnames(self, doctype: str) -> List[str]:
        """Get list of field names for a doctype."""
        meta = self.get_meta(doctype)
        fields = meta.get("fields", [])
        return [
            f["fieldname"] for f in fields if isinstance(f, dict) and f.get("fieldname")
        ]

    def get_doctypes(self, module: Optional[str] = None, limit: int = 200) -> List[str]:
        """List available doctypes, optionally filtered by module."""
        filters = []
        if module:
            filters.append(["module", "=", module])
        r = self.list(
            "DocType",
            fields=["name"],
            filters=filters or None,
            limit=limit,
        )
        data = r.get("data", []) if isinstance(r, dict) else []
        return [d["name"] for d in data if isinstance(d, dict) and d.get("name")]

    # ---- Custom RPC methods ----

    def call(self, method_path: str, params: Optional[Dict] = None) -> Any:
        """Call a whitelisted server method (POST /api/method/{path}).

        Args:
            method_path: Dotted path to method, e.g. "my_app.api.get_summary".
            params: Parameters dict.

        Returns:
            Method response.
        """
        return self._request(
            "POST",
            f"{self._api_version}/method/{method_path}",
            json_body=params or {},
        )

    def call_method(self, method_path: str, params: Optional[Dict] = None) -> Any:
        return self.call(method_path=method_path, params=params)

    # ---- File operations ----

    def upload_file(
        self,
        file_path: str,
        doctype: Optional[str] = None,
        docname: Optional[str] = None,
        fieldname: Optional[str] = None,
        is_private: bool = False,
    ) -> Dict[str, Any]:
        """Upload a file to Frappe.

        Args:
            file_path: Local file path.
            doctype: Attach to this doctype.
            docname: Attach to this document.
            fieldname: File field name on the document.
            is_private: Mark file as private.

        Returns:
            File document dict.
        """
        data: Dict[str, Any] = {}
        if doctype:
            data["doctype"] = doctype
        if docname:
            data["docname"] = docname
        if fieldname:
            data["fieldname"] = fieldname
        data["is_private"] = 1 if is_private else 0

        with open(file_path, "rb") as fh:
            files = {"file": (os.path.basename(file_path), fh)}
            return self._request(
                "POST",
                f"{self._api_version}/method/upload_file",
                json_body=data,
                files=files,
            )

    def download_file(self, file_url: str, local_path: str) -> str:
        """Download a file from Frappe.

        Args:
            file_url: URL path of the file (e.g., "/files/doc.pdf").
            local_path: Local destination path.

        Returns:
            Local file path.
        """
        url = f"{self.site}{file_url}"
        resp = self._session.get(
            url, stream=True, timeout=self.timeout, verify=self.verify_ssl
        )
        resp.raise_for_status()
        with open(local_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        return local_path

    # ---- Streaming export ----

    def stream_export(
        self,
        doctype: str,
        file_path: str,
        fields: Optional[List[str]] = None,
        filters: Optional[Union[List, Dict]] = None,
        order_by: Optional[str] = None,
        page_size: int = 200,
        fmt: str = "jsonl",
    ) -> Dict[str, Any]:
        """Stream all matching documents to a local file.

        Supports JSONL, CSV, and XLSX formats.

        Args:
            doctype: Doctype name.
            file_path: Output file path.
            fields: Fields to export.
            filters: Filters to apply.
            order_by: Sort order.
            page_size: Records per page fetch.
            fmt: Output format: "jsonl", "csv", or "xlsx".

        Returns:
            Dict with "rows" count and "file_path".
        """
        import csv as csv_mod

        XlsxWorkbook = None
        xlsx_available = False
        try:
            module = importlib.import_module("xlsxwriter")
            XlsxWorkbook = getattr(module, "Workbook", None)
            xlsx_available = XlsxWorkbook is not None
        except Exception:
            XlsxWorkbook = None

        mode = fmt.lower()
        if mode == "xlsx" and not xlsx_available:
            raise ERPNextError(
                "XLSX export requires xlsxwriter. Install: pip install XlsxWriter"
            )

        start = 0
        total = 0
        headers: Optional[List[str]] = None

        if mode == "xlsx":
            if XlsxWorkbook is None:
                raise ERPNextError(
                    "XLSX export requires xlsxwriter. Install: pip install XlsxWriter"
                )
            workbook = XlsxWorkbook(file_path)
            ws = workbook.add_worksheet("data")
            row_index = 0
            while True:
                r = self.list(
                    doctype,
                    fields=fields,
                    filters=filters,
                    order_by=order_by,
                    limit=page_size,
                    start=start,
                )
                data = r.get("data", []) if isinstance(r, dict) else []
                if not data:
                    break
                if headers is None and isinstance(data[0], dict):
                    headers = list(data[0].keys())
                    for c, h in enumerate(headers):
                        ws.write(0, c, h)
                    row_index = 1
                for row in data:
                    if headers:
                        for c, h in enumerate(headers):
                            ws.write(row_index, c, row.get(h, ""))
                    row_index += 1
                    total += 1
                if len(data) < page_size:
                    break
                start += page_size
            workbook.close()
            return {"rows": total, "file_path": file_path}

        writer = None
        with open(file_path, "w", newline="", encoding="utf-8") as fh:
            while True:
                r = self.list(
                    doctype,
                    fields=fields,
                    filters=filters,
                    order_by=order_by,
                    limit=page_size,
                    start=start,
                )
                data = r.get("data", []) if isinstance(r, dict) else []
                if not data:
                    break
                if headers is None and isinstance(data[0], dict):
                    headers = list(data[0].keys())
                    if mode == "csv":
                        writer = csv_mod.DictWriter(fh, fieldnames=headers)
                        writer.writeheader()
                for row in data:
                    total += 1
                    if mode == "jsonl":
                        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                    elif mode == "csv":
                        if writer is None:
                            headers = list(row.keys())
                            writer = csv_mod.DictWriter(fh, fieldnames=headers)
                            writer.writeheader()
                        writer.writerow(
                            {k: (v if v is not None else "") for k, v in row.items()}
                        )
                if len(data) < page_size:
                    break
                start += page_size

        return {"rows": total, "file_path": file_path}


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------


def _safe_json(resp: requests.Response) -> Any:
    """Parse JSON response, falling back to raw text."""
    try:
        return resp.json()
    except (ValueError, json.JSONDecodeError):
        return {"raw": resp.text}


def _extract_error_message(body: Any) -> str:
    """Extract a human-readable error message from a Frappe error response."""
    if isinstance(body, str):
        return body
    if isinstance(body, dict):
        # Frappe error formats
        msg = body.get("message") or body.get("exc") or body.get("_server_messages")
        if isinstance(msg, list):
            try:
                inner = json.loads(msg[0]) if isinstance(msg[0], str) else msg[0]
                if isinstance(inner, dict):
                    return inner.get("message", str(inner))
                return str(inner)
            except Exception:
                return str(msg)
        if isinstance(msg, str):
            return msg
        if "raw" in body:
            return body["raw"][:500]
    return str(body)[:500]

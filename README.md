# ERPNext / Frappe API Skill

Production-ready agent skill for Frappe and ERPNext REST/RPC APIs.

This project provides:
- A robust API client (`erpnext_client.py`) with retries, rate limiting, circuit breaker, and error mapping.
- A skill entrypoint (`skill_main.py`) with intent-based operations for agent runtimes.
- Natural-language filter parsing (`nl_parser.py`) for date and status phrases.
- Report normalization (`report_parser.py`) across script/query/reportview outputs.
- Data export helpers (`skill_exports.py`) for CSV, XLSX, and JSONL.

Designed to be installable in OpenClaw, CoPaw, and other agentic runtimes using `active_skills` style folders.

## Setup

### 1) Environment variables

Token auth (recommended):

```bash
export ERPNEXT_SITE_URL="https://demo.erpnext.com"
export ERPNEXT_API_KEY="your_api_key"
export ERPNEXT_API_SECRET="your_api_secret"
```

Alternative session auth:

```bash
export ERPNEXT_SITE_URL="https://demo.erpnext.com"
export ERPNEXT_USERNAME="user@example.com"
export ERPNEXT_PASSWORD="your_password"
```

Optional prefix for multi-agent namespacing:

```bash
export ALPHA_ERPNEXT_SITE_URL="https://demo.erpnext.com"
export ALPHA_ERPNEXT_API_KEY="..."
export ALPHA_ERPNEXT_API_SECRET="..."
```

### 2) Install

Auto-detect common skill locations:

```bash
./install.sh
```

Install to explicit active_skills directory:

```bash
./install.sh /path/to/active_skills
```

You can also set:
- `OPENCLAW_SKILLS_DIR`
- `COPAW_SKILLS_DIR`
- `AGENT_SKILLS_DIR`

### 3) Quick connectivity test

```bash
python3 -c "from skill_main import handle_intent; print(handle_intent('test_connect', {}))"
```

## Supported Intents

`handle_intent(intent_name, payload, prefix="")` supports:

- `test_connect`
- `list`
- `get`
- `create`
- `update`
- `delete`
- `run_report`
- `call_method`
- `stream_export`
- `search`
- `count`
- `get_meta`
- `list_doctypes`

## Example Usage

### List records with NL filters

```python
from skill_main import handle_intent

payload = {
  "doctype": "Sales Order",
  "fields": ["name", "customer", "transaction_date", "grand_total", "status"],
  "nl_filters": "last month",
  "nl_field": "transaction_date",
  "limit": 50
}

print(handle_intent("list", payload))
```

### Run report with export

```python
payload = {
  "name": "Sales Analytics",
  "filters": {"from_date": "2024-01-01", "to_date": "2024-03-31"},
  "export": {"format": "csv", "filename": "sales_q1.csv", "send": False}
}

print(handle_intent("run_report", payload))
```

## Notes from Frappe API Alignment

Implemented following documented patterns:
- REST resources: `/api/resource/{Doctype}` for CRUD.
- RPC methods: `/api/method/{dotted.path}` for whitelisted methods.
- Report endpoints: `frappe.desk.reportview.get` and `frappe.desk.query_report.run` fallbacks.
- Token auth header: `Authorization: token API_KEY:API_SECRET`.

## Dependencies

See `requirements.txt`:
- `requests`
- `python-dateutil`
- `XlsxWriter`

## Platform Compliance Artifacts

This package includes multi-runtime manifests:

- Generic: `skill.json`
- OpenClaw profile: `openclaw.skill.json`
- CoPaw profile: `copaw.skill.json`

Run local manifest checks:

```bash
python3 validate_skill.py
```

# ERPNext / Frappe API Agent Skill

## Overview

As a senior software engineer with over 30 years of experience in building enterprise systems, database-driven applications, and API integrations, I've designed this skill to provide robust, secure, and efficient interaction with Frappe Framework-based systems like ERPNext. This skill leverages the comprehensive REST API and RPC mechanisms of Frappe to enable searching, retrieving, creating, updating, deleting records, and generating reports.

**When to Use This Skill:**
- User requests data extraction or search from specific doctypes (e.g., \"List all customers in Lagos\", \"Get sales orders for last month\").
- User wants to generate or fetch reports (e.g., \"Run the Profit and Loss report for Q1 2024\").
- Any CRUD operation or custom method invocation on an ERPNext/Frappe instance.
- Integration tasks involving ERPNext data.

This skill assumes access to a live ERPNext/Frappe instance. It uses `execute_shell_command` with `curl` for API calls, ensuring no external dependencies beyond standard tools. For complex scenarios, it can be extended with Python scripts using `requests` library (assumed available in the environment).

## Prerequisites and Setup

1. **Gather Credentials from User:**
   - **Site URL:** The full HTTPS URL of the ERPNext/Frappe instance (e.g., `https://mycompany.erpnext.com`).
   - **API Key:** Generated from the user's profile (Setup > Integrations > API Access).
   - **API Secret:** The corresponding secret for the API key.
   
   **Important:** API keys inherit the permissions of the user who generates them. Ensure the key has sufficient read/write access for the task.

2. **Store Configuration Securely:**
   - Proactively update `MEMORY.md` in the "Tool Setup" or a dedicated "ERPNext Config" section. Never hardcode or expose credentials in chats.
   - Example entry in `MEMORY.md`:
     ```
     ## ERPNext / Frappe Config
     - Site URL: https://mycompany.erpnext.com
     - API Key: abc123def456
     - API Secret: xyz789ghi012
     - Default User: admin@example.com (for context)
     - Notes: Instance is on version 15.x; custom doctypes include 'Project Task'.
     ```
   - Before any operation, use `read_file` on `MEMORY.md` and search for "ERPNext" using `memory_search` if needed.
   - If credentials are missing, politely ask the user: \"To access your ERPNext data, please provide the site URL, API key, and API secret. I'll store them securely for future use.\"

3. **Verify Connectivity:**
   - Always start with a test call to confirm auth and access.
   - If the instance uses custom SSL or is behind a firewall, note any issues in `MEMORY.md`.

4. **Environment Notes:**
   - All paths relative to working directory.
   - Use `--max-time 30` in curl to prevent hangs.
   - Handle large responses: Pipe to files if >10k lines, then summarize or send via `send_file_to_user`.

## Authentication

Frappe uses token-based Basic Authentication:
- Header: `Authorization: token <API_KEY>:<API_SECRET>`
- In curl: `-H "Authorization: token $API_KEY:$API_SECRET"`

All requests must include this. Requests to `/api/` endpoints respect user permissions.

**Security Best Practices:**
- Never log full requests with secrets.
- Rotate API keys periodically; update `MEMORY.md` when changed.
- Use least-privilege keys: Read-only for reports/searches.
- Do not exfiltrate sensitive data (e.g., PII) without explicit user consent.

## Base API Structure

- **REST Base:** `{SITE_URL}/api/resource/{Doctype}` for CRUD on doctypes (e.g., Customer, Sales Order).
- **RPC Base:** `{SITE_URL}/api/method/{module}.{submodule}.{method}` or `{SITE_URL}/api/method/frappe.{module}.{method}` for whitelisted Python methods.
- **Version:** Use `/api/v1/` prefix for v15+ compatibility.
- **Content-Type:** `application/json` for POST/PUT bodies; URL-encode params for GET.
- **Responses:** JSON objects. Success: `{ "data": [...] }` or `{ "message": "..." }`. Errors: `{ "message": "Error details", "_server_messages": [...] }`.
- **Doctypes:** ERPNext-specific (e.g., Item, Sales Invoice) or custom. List them via GET `/api/resource/DocType`.

## Core Operations Using `execute_shell_command`

Use `curl` for all calls. Define variables for reuse:
- Set env vars in command: `API_KEY="..." SITE="..."` but avoid in multi-line; use single command with vars.

**General Curl Template:**
```
curl -X {METHOD} "$SITE/api/{ENDPOINT}" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  {OTHER_HEADERS} \
  {DATA or --data-urlencode}
```

### 1. List Available Doctypes
Discover schemas:
```
execute_shell_command: curl -X GET "$SITE/api/resource/DocType" -H "Authorization: token $API_KEY:$API_SECRET" --data-urlencode "fields=[\"name\",\"module\"]" --data-urlencode "limit_page_length=50"
```
- Filters: Add `--data-urlencode 'filters=[["module","=","Selling"]]'` for ERPNext modules like Selling, Buying, Accounts.

### 2. Search and Retrieve Lists (GET /api/resource/{Doctype})
Primary for searching data.
- **Parameters (URL-encoded):**
  - `fields`: `["*"]` for all, or `["name","customer_name","territory"]` for specific.
  - `filters`: List of lists: `[["field","operator","value"]]`. Operators: `=`, `!=`, `>`, `<`, `like`, `in`, `between`.
    - Example: `[["status","in",["Draft","Submitted"]],["posting_date",">","2024-01-01"]]`
  - `or_filters`: For OR conditions: `[["field1","=","val1"],["field2","=","val2"]]`
  - `order_by`: `"posting_date desc"`
  - `limit_page_length`: 20 (default 20)
  - `limit_start`: 0 (for pagination)
  - `group_by`: `"customer"` for aggregates.

**Example: Search Open Sales Orders**
```
curl -X GET "$SITE/api/resource/Sales Order" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  --data-urlencode "fields=[\"name\",\"customer\",\"grand_total\",\"status\"]" \
  --data-urlencode 'filters=[["status","in",["To Deliver","To Invoice"]]]' \
  --data-urlencode "order_by=transaction_date desc" \
  --data-urlencode "limit_page_length=10"
```
- Parse `stdout` for JSON data[]. If large, save to file: `> sales_orders.json`, then `read_file`.

### 3. Retrieve Single Record (GET /api/resource/{Doctype}/{name})
```
curl -X GET "$SITE/api/resource/Customer/CUST-00001" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  --data-urlencode "fields=[\"*\"]"
```
- Use `fields=["*"]` for full record, including child tables.

### 4. Create New Record (POST /api/resource/{Doctype})
Body as JSON.
```
curl -X POST "$SITE/api/resource/Item" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  -H "Content-Type: application/json" \
  -d '{
    "item_code": "NEW-ITEM-001",
    "item_name": "New Product",
    "item_group": "Products",
    "stock_uom": "Nos",
    "is_stock_item": 1
  }'
```
- Returns: `{ "message": { "name": "NEW-ITEM-001", ... } }`

### 5. Update Record (PUT /api/resource/{Doctype}/{name})
Partial updates supported.
```
curl -X PUT "$SITE/api/resource/Item/NEW-ITEM-001" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  -H "Content-Type: application/json" \
  -d '{
    "item_name": "Updated Product Name",
    "valuation_rate": 100.00
  }'
```

### 6. Delete Record (DELETE /api/resource/{Doctype}/{name})
```
curl -X DELETE "$SITE/api/resource/Item/NEW-ITEM-001" \
  -H "Authorization: token $API_KEY:$API_SECRET"
```
- Confirms with `{ "message": { "name": "NEW-ITEM-001" } }`

### 7. Invoke Whitelisted Methods (POST /api/method/{path})
For custom logic or utilities.
- Body: `{ "params": { ... } }` or direct JSON.
**Example: Get Current User**
```
curl -X POST "$SITE/api/method/frappe.auth.get_logged_user" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  -H "Content-Type: application/json" \
  -d '{}'
```
**Example: Run Custom Script Report**
```
curl -X POST "$SITE/api/method/{custom_app}.reports.my_report.get_data" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  -H "Content-Type: application/json" \
  -d '{
    "from_date": "2024-01-01",
    "to_date": "2024-03-31",
    "company": "My Company"
  }'
```

### 8. Generate Reports
ERPNext reports are doctypes; use the reportview API for standard ones.
- **List Reports:** GET `/api/resource/Report?fields=["name","module","report_type"]&filters=[["is_standard","=","1"]]`
- **Run Report:** POST `/api/method/frappe.desk.reportview.get`
  Body:
  ```
  {
    "doctype": "Report",
    "name": "Report Name",  // e.g., "Profit and Loss Statement", "Accounts Payable"
    "filters": [
      ["from_date", "=", "2024-01-01"],
      ["to_date", "=", "2024-12-31"],
      ["company", "=", "My Company"]
    ],
    "fields": ["company", "total_income", "total_expenses"],  // Optional
    "limit": 100,
    "order_by": "name asc"
  }
  ```
**Example: Sales Analytics Report**
```
curl -X POST "$SITE/api/method/frappe.desk.reportview.get" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  -H "Content-Type: application/json" \
  -d '{
    "doctype": "Report",
    "name": "Sales Analytics",
    "filters": [["from_date","=","2024-01-01"],["to_date","=","2024-06-30"],["company","=","My Company"]],
    "fields": ["*"]
  }'
```
- Response: `{ "data": { "columns": [...], "result": [...] } }` – Format into table for user.
- For Script Reports: Use the specific method if whitelisted.
- Custom Reports: Treat as RPC calls.

## Advanced Features

- **Child Tables:** In get_doc, children are nested. For lists, use `fields=["parentfield.child_doctype.child_field"]` or fetch separately.
- **Attachments/Files:** Upload via POST `/api/method/upload_file` (multipart/form-data). Download: GET `/files/{filename}`.
- **Full-Text Search:** POST `/api/method/frappe.search.search_link` for quick searches.
- **Bulk Operations:** Loop with pagination; use `limit_start += limit_page_length`.
- **Python Wrapper for Complex Tasks:** For multi-step ops (e.g., generate report + export to CSV), write a temporary `erpnext_query.py`:
  ```
  import requests
  import json
  import sys

  SITE = "https://mycompany.erpnext.com"
  AUTH = ("api_key", "api_secret")

  def get_list(doctype, filters=None, fields="*"):
      url = f"{SITE}/api/resource/{doctype}"
      params = {"fields": json.dumps(fields) if isinstance(fields, list) else fields}
      if filters:
          params["filters"] = json.dumps(filters)
      r = requests.get(url, auth=AUTH, params=params)
      return r.json()

  # Usage
  if __name__ == "__main__":
      doctype = sys.argv[1]
      result = get_list(doctype)
      print(json.dumps(result, indent=2))
  ```
  Execute: `python erpnext_query.py Customer > output.json`
  - Clean up temp files after use.

- **Pagination Handling:** For >20 results, loop with increasing `limit_start` until len(data) < limit.
- **Error Responses:** 401/403: Re-auth. 404: Doctype/name invalid. 500: Server error – check logs if accessible.
- **Data Export:** After fetching, use `xlsx` skill to create Excel reports, or `write_file` for JSON/CSV.

## Error Handling and Debugging

- **Parse Response:** Always check `<stdout>` for JSON. Use `jq` if available: `curl ... | jq .`
- **Common Errors:**
  - Auth Fail: 401 – Verify key/secret.
  - Permission Denied: 403 – Insufficient rights.
  - Invalid Filter: 400 – Debug filters (test simple ones first).
  - Timeout/Network: Increase `--max-time` or retry.
- **Logging:** Append failures to `memory/YYYY-MM-DD.md` with command and error.
- **User Feedback:** If call fails, explain: \"Unable to fetch data due to [error]. Please check credentials or permissions.\"
- **Testing:** Before production tasks, run the logged-user test:
  ```
  curl -X POST "$SITE/api/method/frappe.auth.get_logged_user" -H "Authorization: token $API_KEY:$API_SECRET" -H "Content-Type: application/json" -d '{}' --max-time 10
  ```
  Expect: `{ "message": "username@example.com" }`

## Best Practices and Pro Tips (From 30+ Years Experience)

- **Modularity:** Break complex requests (e.g., multi-doctype joins) into steps: Fetch related data separately.
- **Performance:** Limit fields to essentials; use `group_by`/`aggregate` where possible. Avoid `*` for large doctypes.
- **Data Privacy:** Filter sensitive fields (e.g., exclude "bank_details"); confirm with user for PII.
- **Version Compatibility:** Assumes Frappe v14+. For older, check docs. Test RPC methods exist.
- **Extensibility:** If frequent use, add to `MEMORY.md`: Common doctypes, filter templates, favorite reports.
- **Proactive Use:** When user mentions ERPNext tasks, suggest: \"I can pull that data via API. Confirm site details?\"
- **Lessons Learned:** Always validate inputs (e.g., date formats YYYY-MM-DD). Handle nulls in filters gracefully.
- **Maintenance:** Periodically (via heartbeat), test connectivity and update if version changes.

This skill is production-ready, scalable, and follows RESTful principles. For enhancements (e.g., GraphQL support if added), update this file.

**References Studied:**
- Frappe Introduction: Full-stack framework with metadata-as-data.
- REST API Guide: RPC for methods, REST for resources; auth via tokens.
- API Index: Python/JS APIs, but this skill focuses on server-side REST/RPC.

Last Updated: [Current Date]
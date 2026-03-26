ERPNext / Frappe API Skill

This skill provides a thin client and a skill entrypoint for interacting with ERPNext / Frappe via its REST/RPC API.

Usage

1. Set environment variables:

export ERPNEXT_SITE_URL="https://demo.erpnext.com"
export ERPNEXT_API_KEY="your_api_key"
export ERPNEXT_API_SECRET="your_api_secret"

Optionally, use a prefix for namespacing env vars when running multiple agents.

2. From Python, call the skill entrypoint:

from skill_main import handle_intent
print(handle_intent('test_connect', {}))

3. Natural-language date filters

You can now pass natural language date phrases via payload keys:
- 'nl_filters': e.g., "last month", "this week", "Q1 2024", "FY 2024", "between 2024-01-01 and 2024-03-31"
- 'nl_field': the date field in the doctype to filter (default: 'posting_date')

Example payload to list Sales Orders for last month:

payload = {
  "doctype": "Sales Order",
  "fields": ["name","customer","transaction_date","grand_total","status"],
  "nl_filters": "last month",
  "nl_field": "transaction_date"
}

Then call:

from skill_main import handle_intent
print(handle_intent('list', payload))

4. See skill_main.handle_intent for supported intents: test_connect, list, get, create, update, delete, run_report, call_method

Packaging

The skill is designed to be copied into another agent's active_skills directory. Use install.sh to copy and install dependencies.

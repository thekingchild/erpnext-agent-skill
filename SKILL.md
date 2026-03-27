# ERPNext / Frappe Agent Skill

## Purpose

This skill lets an agent search, retrieve, create, update, delete, and report on ERPNext/Frappe data through official REST and RPC APIs.

It is designed for OpenClaw, CoPaw, and compatible agentic runtimes that load skills from an `active_skills` directory.

## Entrypoint

- Python entrypoint: `skill_main.handle_intent(intent_name, payload, prefix="")`

## Supported Intents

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

## Authentication

Preferred token auth:

- `ERPNEXT_SITE_URL`
- `ERPNEXT_API_KEY`
- `ERPNEXT_API_SECRET`

Alternative session auth:

- `ERPNEXT_SITE_URL`
- `ERPNEXT_USERNAME`
- `ERPNEXT_PASSWORD`

Optional prefixed env vars are supported by passing `prefix` to `handle_intent`.

## Filter Intelligence

Natural-language filters are supported via `nl_filters`, for example:

- `today`, `yesterday`
- `this week`, `last week`
- `this month`, `last month`
- `last 30 days`
- `Q1 2024`, `FY 2024`
- `between 2024-01-01 and 2024-03-31`

Status keywords are also mapped in parser logic (`open`, `closed`, `pending`, etc.).

## Export Support

Intent responses can export data to:

- `csv`
- `xlsx`
- `jsonl`

Use `export` in payload:

```json
{
  "export": {
    "format": "csv",
    "filename": "output.csv",
    "send": false
  }
}
```

## Installation

Use:

```bash
./install.sh
```

or install to a specific runtime skills directory:

```bash
./install.sh /path/to/active_skills
```

Environment overrides for auto-install:

- `OPENCLAW_SKILLS_DIR`
- `COPAW_SKILLS_DIR`
- `AGENT_SKILLS_DIR`

## Safety and Reliability

The client includes:

- HTTP retry policy for transient errors (429/502/503/504)
- request rate limiting
- circuit breaker for repeated failures
- structured exception mapping for auth/validation/server errors

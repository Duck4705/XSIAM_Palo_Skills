# MCP tools

All 21 tools use prefix `XSIAM_`. Investigation parameters include exact tenant_id and backend. Input/output schemas are discoverable over STDIO. Examples below are contracts, not live results.

| Tool | Purpose |
|---|---|
| XSIAM_list_tenants | List local tenant profiles; returns no credentials. |
| XSIAM_register_tenant | Register a local HTTPS tenant profile; does not contact XSIAM. |
| XSIAM_login | Open native local API-key or manual Browser/MFA dialog; never pass secrets as parameters. |
| XSIAM_status | Read local session expiry and per-operation verification; does not imply fresh server authentication. |
| XSIAM_health | Validate access with an authenticated read: XQL quota for Public API, reviewed session identity for Web session. |
| XSIAM_logout | Delete this tenant's local encrypted sessions and query bindings; does not revoke remote keys. |
| XSIAM_list_issues | Read bounded Issues page filtered by observation time, severity, status, detection method or asset name. |
| XSIAM_get_issue_details | Read an exact numeric Public API ID or string Web internal ID. |
| XSIAM_list_cases | Read bounded Cases page filtered by creation time, severity, status or asset name. |
| XSIAM_get_case_details | Read exact Case plus bounded artifacts and timeline; reports missing sections separately. |
| XSIAM_list_datasets | Read dataset metadata with limit/offset and session-scoped read_access; optional bounded query checks. |
| XSIAM_get_dataset_schema | Read locally imported tenant-verified field metadata; unsupported when unavailable. |
| XSIAM_check_xql | Check restricted local XQL grammar, field metadata and time policy; no server syntax validation. |
| XSIAM_search_xql | Submit a read XQL job and poll within a bounded budget; return pending ID without resubmission. |
| XSIAM_get_query_results | Poll only a query ID previously bound to this tenant and adapter. |
| XSIAM_hunt_ioc | Hunt validated IOCs across locally verified dataset mappings; report source failures and coverage. |
| XSIAM_get_indicator_details | Read indicator metadata, distinct from observed activity; requires appropriate server permission. |
| XSIAM_list_endpoints | Read paged endpoint inventory with optional exact hostname/IP filters. |
| XSIAM_get_endpoint_details | Read endpoint inventory by its exact endpoint ID. |
| XSIAM_list_assets | Read bounded asset inventory page; arbitrary unverified field filters are not accepted. |
| XSIAM_get_asset_details | Read asset details using a validated path identifier. |

## Example calls by group

```json
{
  "local": {
    "tool": "XSIAM_register_tenant",
    "arguments": {
      "tenant_id": "example",
      "console_url": "https://console.example.com",
      "api_origin": "https://api.example.com"
    }
  },
  "issues": {
    "tool": "XSIAM_list_issues",
    "arguments": {
      "tenant_id": "example",
      "limit": 10,
      "time_range": "1h"
    }
  },
  "cases": {
    "tool": "XSIAM_get_case_details",
    "arguments": {
      "tenant_id": "example",
      "case_id": 1001
    }
  },
  "xql": {
    "tool": "XSIAM_search_xql",
    "arguments": {
      "tenant_id": "example",
      "query": "dataset=verified_dataset | limit 3",
      "time_range": "1h",
      "timeout_seconds": 10
    }
  },
  "ioc": {
    "tool": "XSIAM_hunt_ioc",
    "arguments": {
      "tenant_id": "example",
      "iocs": [
        {
          "type": "ipv4",
          "value": "203.0.113.10"
        }
      ],
      "time_range": "1h"
    }
  },
  "endpoint": {
    "tool": "XSIAM_get_endpoint_details",
    "arguments": {
      "tenant_id": "example",
      "endpoint_id": "sample-id"
    }
  },
  "asset": {
    "tool": "XSIAM_get_asset_details",
    "arguments": {
      "tenant_id": "example",
      "asset_id": "sample-asset"
    }
  }
}
```

Every response follows Result: status, tenant_id/name, operation, adapter/auth_mode, capability_status/verified_at, fallback_errors, request_id, error, rows/returned, total(value,relation), is_partial, truncated, timed_out, datasets, failed_sources, warnings, query_id/time_range/language and group-specific data. Unknown totals are null/unknown. Empty success is distinct from pending, failure and partial coverage.

Web Issue lists additionally accept `exclude_categories`, `exclude_detection_methods` and `exclude_statuses`: bounded arrays of exact console values, combined with AND/NEQ. For the reviewed console, PAN NGFW source labels map to `FW`/`FIREWALL`, Vulnerability Policy to `VULNERABILITY_POLICY`, and resolved progress to `STATUS_025_RESOLVED`. These exclusions are explicitly rejected on Public API until its contract is reviewed; they are never silently ignored. Choose a small page when full issue records exceed the 512 KiB response cap.

## Dataset read-access checks

The reviewed Web catalog supplies only names/types, not an authoritative global lock field. Dataset rows now contain `read_access` with `status`, `can_read`, `checked_at`, `source`, `reason`, `query_id` and current-session scope. Status is `readable`, `permission_denied`, `license_restricted`, `unknown`, or `query_pending`. Unknown is not locked, and empty successful queries still establish query access.

`list_datasets` defaults to metadata/history only, with no query submissions. Optional parameters:

- `dataset_names`: 1..20 exact catalog names, filtering before pagination.
- `check_access`: opt in to a fresh bounded query check; default false.
- `access_check_limit`: maximum submissions, default 3, maximum 5.
- `access_timeout_seconds`: shared polling budget, default 15, maximum 60.

Each probe queries the last 5 minutes with a verified projected field and `limit 1`. No schema is fabricated; datasets lacking verified local field metadata remain unknown. Pending/ambiguous jobs retain the normal global reservation. The tool returns their IDs rather than resubmitting. Data from probe rows is not included in the catalog output. The access summary counts statuses only for the returned page.

Example MCP arguments (dataset names are placeholders):

```json
{"tenant_id":"example","backend":"web_session","dataset_names":["verified_dataset"],"check_access":true,"access_check_limit":1,"access_timeout_seconds":25}
```

Access evidence expires after 300 seconds and is scoped to tenant, adapter and login verification identity. It is not an administrative lock flag, a guarantee of all-row visibility, or a permanent entitlement. New logins invalidate older evidence. Only explicit permission/license errors produce `can_read=false`; syntax/network/schema/timeout errors do not.

Live update on 2026-11-30: a fresh real MCP process discovered the new parameters and tested the authorized tenant. Initially, one verified-schema dataset was readable and a lookup without verified schema remained unknown. After separately reviewing the RAW/LOOKUP sample schemas from authorized console intellisense, bounded probes succeeded for all three sample types. The subsequent catalog returned 152 datasets with 3 readable/149 unknown and submitted zero additional queries. No real permission/license rejection was observed; those branches were tested offline. Full suite: 162 passed; final affected-module regression: 32 passed. The running host must reconnect its MCP process to load changed Python models/code; the encrypted login session can be reused.

Local output example: `status=success, capability_status=local, data={local_session_deleted:true, remote_revoked:false}`. Read output example: `status=success, adapter=public_api, rows=[...], returned=1`. Pending XQL: `status=query_pending, query_id=..., rows=[]`. IOC data includes searched_sources, skipped_sources, query_ids and assessment=Indeterminate. Errors use `status=error, error={code,message}` without raw server exception.

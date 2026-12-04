"""Generate reviewable tool/API catalogue from installed operation contracts."""
import json
from pathlib import Path
from xsiam.tool_specs import SPECS
from xsiam.transport import CONTRACTS


def main():
    root = Path(__file__).resolve().parents[1]
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    tools = ["# MCP tools", "", "All 21 tools use prefix `XSIAM_`. Investigation parameters include exact tenant_id and backend. Input/output schemas are discoverable over STDIO. Examples below are contracts, not live results.", "", "| Tool | Purpose |", "|---|---|"]
    tools.extend(f"| XSIAM_{name} | {desc} |" for name, (_, desc) in SPECS.items())
    tools.extend(["", "## Example calls by group", "", "```json", json.dumps({
        "local": {"tool": "XSIAM_register_tenant", "arguments": {"tenant_id": "example", "console_url": "https://console.example.com", "api_origin": "https://api.example.com"}},
        "issues": {"tool": "XSIAM_list_issues", "arguments": {"tenant_id": "example", "limit": 10, "time_range": "1h"}},
        "cases": {"tool": "XSIAM_get_case_details", "arguments": {"tenant_id": "example", "case_id": 1001}},
        "xql": {"tool": "XSIAM_search_xql", "arguments": {"tenant_id": "example", "query": "dataset=verified_dataset | limit 3", "time_range": "1h", "timeout_seconds": 10}},
        "ioc": {"tool": "XSIAM_hunt_ioc", "arguments": {"tenant_id": "example", "iocs": [{"type": "ipv4", "value": "203.0.113.10"}], "time_range": "1h"}},
        "endpoint": {"tool": "XSIAM_get_endpoint_details", "arguments": {"tenant_id": "example", "endpoint_id": "sample-id"}},
        "asset": {"tool": "XSIAM_get_asset_details", "arguments": {"tenant_id": "example", "asset_id": "sample-asset"}},
    }, indent=2), "```", "", "Every response follows Result: status, tenant_id/name, operation, adapter/auth_mode, capability_status/verified_at, fallback_errors, request_id, error, rows/returned, total(value,relation), is_partial, truncated, timed_out, datasets, failed_sources, warnings, query_id/time_range/language and group-specific data. Unknown totals are null/unknown. Empty success is distinct from pending, failure and partial coverage.", "", "Local output example: `status=success, capability_status=local, data={local_session_deleted:true, remote_revoked:false}`. Read output example: `status=success, adapter=public_api, rows=[...], returned=1`. Pending XQL: `status=query_pending, query_id=..., rows=[]`. IOC data includes searched_sources, skipped_sources, query_ids and assessment=Indeterminate. Errors use `status=error, error={code,message}` without raw server exception."])
    (docs/"tools.md").write_text("\n".join(tools)+"\n", encoding="utf-8")
    api = ["# Reviewed API mapping", "", "Review date: 2026-11-29. Repository audit found README only: no old implementation plan, source, dependencies or LICENSE to reuse. Old docs-cortex URLs redirect to a new Cortex portal; use the official XSIAM-specific sources below. No XDR contract is assumed compatible.", "", "Request and response machine schemas are packaged in `src/xsiam/contracts.json`, extracted from official OpenAPI fragments. Request validation additionally forbids unknown properties and applies local budgets/policy. Response shape must include operation-specific essential fields even when the published schema omits required declarations. Nullable OpenAPI fields are adapted for JSON Schema validation.", "", "All API entries below: Standard/Advanced API auth; documented and mock-tested; live verification **not run**. Role must grant corresponding View/read component; precise entitlement depends on tenant and is not inferred from documentation. Indicators documentation requires Instance Administrator: do not automatically escalate an identity to obtain it.", "", "| Operation | Method / endpoint | Request | Response | Source version |", "|---|---|---|---|---|"]
    for name, contract in CONTRACTS.items():
        request = contract["request"]
        response = contract["response"]
        req = ", ".join(request.get("properties", {})) or request.get("$ref", "empty object")
        res = ", ".join(response.get("properties", {})) or response.get("type", "object")
        api.append(f"| {name} | `{contract['method']} {contract['route']}` | {req} | {res} | [{contract['version']}]({contract['source']}) |")
    api.extend(["", "License: Issues/Cases/Assets generally Premium, Enterprise, NG SIEM or Enterprise Plus; XQL Premium/Enterprise/NG SIEM; endpoint operations Premium/Enterprise or NG SIEM with endpoints/Cloud Runtime Security add-on. Refer to exact source for current restrictions. HTTP 402 is license_restricted and 403 permission_denied; a generic 401 cannot reliably identify expiry/revocation/signature/clock cause.", "", "Pagination: Issues/Cases/endpoint/assets/indicators use bounded offsets; Case timeline uses offsets; artifacts/dataset list have no exposed pagination. XQL results have no pagination, inline max 1000; stream endpoint documented but **not implemented** because this product hard-limits result size. Fields/schema discovery for datasets is local verified metadata only (**unsupported** without import); no generic server syntax check is asserted.", "", "Differences/decisions: use native Issues/Cases search routes rather than silently map legacy Alerts/Incidents; add actual Case artifacts/timeline, exclude all write routes from extracted contracts; keep Web adapter disabled pending live evidence. Do not copy insecure TLS examples from documentation. Raw metadata APIs do not justify inventing query fields.", "", "Authentication: [official XSIAM algorithm](https://cortex-docs.paloaltonetworks.com/xsiam-api/make-your-first-api-call). Dataset API source and indicator source were retrieved as official Markdown when web-renderer fetches failed; scripts/extract_contracts.py describes extraction. Full original pages remain outside the repository; only selected technical contracts are included.", "", "Local metadata trust: imported source/verified_at records operator-provided evidence, not live verification by this implementation. Capability status is per adapter + operation, initially documented_not_tenant_verified; only a valid authenticated read upgrades it. New-process status is historical, health is a fresh read."])
    (docs/"api-reference.md").write_text("\n".join(api)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()

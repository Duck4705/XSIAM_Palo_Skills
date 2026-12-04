# Reviewed API mapping

Review date: 2026-11-29. Repository audit found README only: no old implementation plan, source, dependencies or LICENSE to reuse. Old docs-cortex URLs redirect to a new Cortex portal; use the official XSIAM-specific sources below. No XDR contract is assumed compatible.

Request and response machine schemas are packaged in `src/xsiam/contracts.json`, extracted from official OpenAPI fragments. Request validation additionally forbids unknown properties and applies local budgets/policy. Response shape must include operation-specific essential fields even when the published schema omits required declarations. Nullable OpenAPI fields are adapted for JSON Schema validation.

All API entries below: Standard/Advanced API auth; documented and mock-tested; live verification **not run**. Role must grant corresponding View/read component; precise entitlement depends on tenant and is not inferred from documentation. Indicators documentation requires Instance Administrator: do not automatically escalate an identity to obtain it.

| Operation | Method / endpoint | Request | Response | Source version |
|---|---|---|---|---|
| cases | `POST /public_api/v1/case/search` | request_data | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cases-apis/cases) |
| case_artifacts | `GET /public_api/v1/case/artifacts/{case-id}/` | empty object | array | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cases-apis/cases) |
| case_timeline | `POST /public_api/v1/case/timeline/{case-id}/` | request_data | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cases-apis/cases) |
| assets | `POST /public_api/v1/assets` | #/components/schemas/assets_body | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/asset-inventory) |
| asset | `GET /public_api/v1/assets/{id}` | empty object | data, metadata | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/asset-inventory) |
| datasets | `POST /public_api/v1/xql/get_datasets` | request_data | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/dataset-management) |
| endpoints | `POST /public_api/v1/endpoints/get_endpoints` | empty object | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/endpoint-management) |
| endpoint | `POST /public_api/v1/endpoints/get_endpoint` | request_data | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/endpoint-management) |
| indicators | `POST /public_api/v1/indicators/get` | request_data | objects_count, objects, objects_type | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/iocs) |
| xql_start | `POST /public_api/v1/xql/start_xql_query` | request_data | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/xql-query) |
| xql_results | `POST /public_api/v1/xql/get_query_results` | request_data | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/xql-query) |
| quota | `POST /public_api/v1/xql/get_quota` | empty object | reply | [Cortex XSIAM 3.6](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/xql-query) |
| issues | `POST /public_api/v1/issue/search` | request_data | reply | [Cortex XSIAM 3.5](https://cortex-docs.paloaltonetworks.com/xsiam-api/issues-apis/issues) |

License: Issues/Cases/Assets generally Premium, Enterprise, NG SIEM or Enterprise Plus; XQL Premium/Enterprise/NG SIEM; endpoint operations Premium/Enterprise or NG SIEM with endpoints/Cloud Runtime Security add-on. Refer to exact source for current restrictions. HTTP 402 is license_restricted and 403 permission_denied; a generic 401 cannot reliably identify expiry/revocation/signature/clock cause.

Pagination: Issues/Cases/endpoint/assets/indicators use bounded offsets; Case timeline uses offsets; artifacts/dataset list have no exposed pagination. XQL results have no pagination, inline max 1000; stream endpoint documented but **not implemented** because this product hard-limits result size. Fields/schema discovery for datasets is local verified metadata only (**unsupported** without import); no generic server syntax check is asserted.

Differences/decisions: use native Issues/Cases search routes rather than silently map legacy Alerts/Incidents; add actual Case artifacts/timeline, exclude all write routes from extracted contracts; keep Web adapter disabled pending live evidence. Do not copy insecure TLS examples from documentation. Raw metadata APIs do not justify inventing query fields.

Authentication: [official XSIAM algorithm](https://cortex-docs.paloaltonetworks.com/xsiam-api/make-your-first-api-call). Dataset API source and indicator source were retrieved as official Markdown when web-renderer fetches failed; scripts/extract_contracts.py describes extraction. Full original pages remain outside the repository; only selected technical contracts are included.

Local metadata trust: imported source/verified_at records operator-provided evidence, not live verification by this implementation. Capability status is per adapter + operation, initially documented_not_tenant_verified; only a valid authenticated read upgrades it. New-process status is historical, health is a fresh read.

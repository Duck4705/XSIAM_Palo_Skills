# Tool workflows

Every investigation tool requires `tenant_id`; `backend` is auto/public_api/web_session. Auto prefers a usable Public API credential, otherwise uses the tenant-bound Web session for reviewed operations. A denied read never triggers another backend or identity. Web supports health, dataset metadata, Issue/Case/Endpoint/Asset list and exact detail, indicator value search, and bounded XQL submit/status/results. Each tenant still needs its own reviewed login verifier; live evidence applies to the tested tenant and inputs.

Results include adapter, auth mode, tenant, request ID, capability verification time, rows and coverage flags. `verified` means the current configured adapter accepted a schema-validated read; it is not a project-wide claim of live acceptance. `status` has local history, so call health for fresh access validation.

Issue exclusions are available directly on `XSIAM_list_issues` as `exclude_categories`, `exclude_detection_methods`, and `exclude_statuses` arrays. Use verified internal console values: PAN NGFW is `FW`/`FIREWALL`, Vulnerability Policy is `VULNERABILITY_POLICY`, and resolved progress is `STATUS_025_RESOLVED`. For example, a 30-minute search can use `time_range="30m"`, `exclude_categories=["IP"]`, `exclude_detection_methods=["FW","FIREWALL","VULNERABILITY_POLICY"]`, and `exclude_statuses=["STATUS_025_RESOLVED"]`. Exclusions combine with AND. If full rows exceed the response cap, reduce page size and continue by offset; preserve coverage instead of treating the first page as the full result.

Cases return actual case search data plus artifacts/timeline sections. Missing sections are failed_sources; related Issues correlation is explicitly unavailable without a reviewed filter. Do not invent relationship edges from shared strings.

On Web, Case artifacts/timeline are not reviewed and case details return `is_partial=true`. Endpoint inventory follows console defaults (connected/disconnected) unless an exact filter is supplied; preserve its scope warning. Web Issues use string internal IDs; do not convert them to numeric IDs. Dataset pages support local `limit`/`offset`. Web grid and XQL relative time windows end now; past absolute intervals are explicitly unsupported.

Web XQL shares a 512 KiB response cap with its result-view schema. Request a narrow explicit `fields` projection. Hunt projects verified IOC/time fields; it does not return a complete forensic event. No third-party enrichment is performed. Local field schemas are tenant-specific verified metadata, not a universal remote schema endpoint.

Pending XQL needs get_query_results using the existing ID. Limits are global per hunt. Unknown submission retains its reservation until reviewed by a local administrator. Never clear it just to launch more work.

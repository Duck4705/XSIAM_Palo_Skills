# Dataset mapping

Dataset availability is tenant-specific. list_datasets reads metadata; get_dataset_schema reads operator-verified local metadata. No universal endpoint/firewall/DNS/auth/cloud dataset names are assumed.

When metadata is absent, ask the operator to verify and import it locally. Explain that hunting has no coverage until mappings exist. A configured dataset name is not proof that the key can read it; failures remain coverage gaps.

`list_datasets` adds `read_access` to every row. `status=readable, can_read=true` means an authenticated query succeeded (including an empty result). `permission_denied` or `license_restricted` with `can_read=false` means that session's attempt was explicitly rejected; it does not establish a globally locked dataset. `unknown` has `can_read=null`; never translate it into locked/open. A pending probe has `query_pending` and an existing query ID to poll.

Default catalog reads create no query jobs. For an authorized access check, pass `dataset_names` (up to 20 exact names), `check_access=true`, `access_check_limit` (default 3, maximum 5) and `access_timeout_seconds` (default 15, maximum 60). Only the returned page is eligible. Probes use the last 5 minutes, one verified projected field, and limit 1; missing verified schemas remain unknown. They share the normal one-pending-job-per-tenant budget. Do not bypass schema policy to make a probe run.

Query success and explicit permission/license failures update a five-minute evidence cache scoped to tenant, adapter and login verification identity. A new login invalidates old evidence; API-role changes can invalidate conclusions sooner, so retain `checked_at` and use an explicit fresh check when needed. Absence of a catalog item, empty results, local schema availability and the metadata types SYSTEM/RAW/LOOKUP are not lock-state proof.

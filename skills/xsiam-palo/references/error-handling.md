# Errors

login_required/session_expired: request explicit user login; preserve valid old sessions on failed login. permission_denied/license_restricted: stop that source, report missing authorization, never bypass. tenant_mismatch: stop immediately.

query_pending: poll original ID. quota_exceeded/rate_limited: reduce scope or wait within budget, never duplicate uncertain submissions. query_policy_denied: use supported grammar only. dataset_not_found/field_not_found: verify metadata locally.

api_schema_changed: stop and request maintainer contract review. unsupported_capability: describe unsupported source, not an empty successful search. response_too_large: narrow scope. Never repeat raw server exceptions or secrets.

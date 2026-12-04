# XQL policy and metadata

Only one explicit dataset is permitted; the supported grammar is `dataset = NAME` followed by any of `filter`, `fields`, `sort`, `limit`. Filters support scalar comparisons (= != < > <= >=) joined by and/or, without functions/subqueries. Strings are double-quoted. Unknown syntax, comments, joins, config stages, scripts, dataset writes and response actions fail closed. Tokenization distinguishes quoted pipes from stage delimiters. This subset intentionally rejects valid XQL outside policy.

`check_xql` is local validation only. Every referenced dataset/field must be in an operator-imported schema for the exact tenant. Example metadata below is synthetic and must not be imported as production evidence:

```json
{"dataset":"sample_events","fields":{"_time":"timestamp","sample_ip":"string"},"time_field":"_time","ioc_fields":{"ipv4":["sample_ip"]},"source":"SANITIZED EXAMPLE ONLY; replace with tenant schema evidence","verified_at":"2026-11-29T00:00:00Z"}
```

The local metadata mechanism is not an automatic server schema API. Dataset listing is a real reviewed API, but supplies no field schema. No universal xdr_data/NGFW/identity/Windows/DNS fields are asserted. XDM fields and raw fields are separate namespaces.

Time ranges default to 24h, are resolved to epoch-millisecond from/to before submission, and cannot exceed 31 days. Explicit ISO start/end require timezone offsets. Result default 100/max 1000; response max 512 KiB. API result pagination/stream is intentionally not exposed; truncation is reported. Poll timeout default 60/max 120s, HTTP request max 30s. One pending or ambiguous job per tenant is shared across processes through SQLite reservation and filelock. No cross-tenant tenants array is permitted.

Pending returns original query ID and provenance. Continue get_query_results; do not resubmit. Ambiguous submission keeps its reservation. No automatic resubmission after network error. Rate limits retry only safe result/metadata reads, at most three attempts; start requests are never retried. A local administrator must reconcile an ambiguous job with Query Center before clearing state.

Hunting normalizes IPv4/IPv6/domain/URL/MD5/SHA1/SHA256, deduplicates IOC input and executes bounded templates only against verified field mappings. Each hunt has a global 120-second deadline, at most eight query submissions and one shared result limit. Skipped sources retain the budget reason. It preserves raw rows and query/source provenance; does not infer direction, host impact, first/last seen or process execution from absent fields. Issues/TI correlation is currently a separate analyst workflow, not claimed as automatic hunt coverage.

Sources: [XQL API](https://cortex-docs.paloaltonetworks.com/xsiam-api/cortex-platform/xql-query), [XQL language](https://cortex-docs.paloaltonetworks.com/xql-command-reference-guide), [XDM](https://cortex-docs.paloaltonetworks.com/xsiam-data-model-schema).

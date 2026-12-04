# Tool audit — 2026-11-29

## Inventory regression update — 2026-11-30

All four Endpoint/Asset tools were retested live on the authorized tenant. A fresh MCP process passed ten checks: endpoint list, exact-ID detail, exact hostname, each of two known IP addresses, nonexistent reserved IP, second endpoint page, asset list, exact-ID asset detail, and second asset page. Sample pages had no overlapping IDs. Matching totals remain unknown; default endpoint scope remains connected/disconnected.

This test found and fixed a real Web IP-filter bug: generic EQ returned an empty success for a known IP. The observed AGENTS_TABLE view metadata specifies ADVANCED_IP_MATCH_EXACT for its complex IP column. Both real addresses matched after using that operator; a nonexistent reserved address remained empty. The affected offline suites passed 37 tests. Existing MCP processes must reconnect to load the changed request builder. See [Web adapter](web-adapter.md) for the reviewed contract. The initial audit below did not establish every optional filter.

The server discovers **21 tools** through a fresh real MCP STDIO process. All names below have the `XSIAM_` prefix. Live reads used one explicitly authorized tenant's encrypted dedicated-browser session; no API key was available. No platform response action, entity write, key revocation, personal browser profile, or third-party IOC enrichment was used.

“Live” establishes the sampled inputs and current tenant only. Local tests do not establish remote API permissions. Login was verified interactively earlier in this session; it was not reopened just to repeat this audit. Register/logout were called through a separate real MCP process with an isolated dummy store, preserving the authenticated tenant.

| Tool suffix | Result | Evidence / boundary |
|---|---|---|
| list_tenants | Pass, local MCP | Registered profile returned without credentials |
| register_tenant | Pass, isolated MCP | Dummy HTTPS profile registered |
| login | Pass, interactive live | Manual SSO/MFA; verified session persisted; browser auto-closed |
| status | Pass, local MCP | Saved Web authentication and per-route capabilities |
| health | Pass, live MCP | Fresh authenticated identity read; raw claims withheld |
| logout | Pass, isolated MCP | Dummy tenant's local session state cleared; real tenant preserved |
| list_issues | Pass, live MCP | Bounded page returned 1 Issue |
| get_issue_details | Pass, live MCP | Exact string internal ID returned 1 matching Issue |
| list_cases | Pass, live MCP | Bounded page returned 1 Case |
| get_case_details | **Partial, live MCP** | Exact Case returned; Web artifacts/timeline routes not reviewed |
| list_datasets | Pass, live MCP | 100 metadata entries returned at default page cap; local limit/offset supported |
| get_dataset_schema | Pass, verified local metadata | Tenant-local schema with 1,273 fields verified from console intellisense |
| check_xql | Pass, local policy | Validates grammar, field metadata and time range; no server syntax check claimed |
| search_xql | Pass, live MCP | 1-hour projected query, limit 1; finished and returned 1 row |
| get_query_results | Pass, live MCP | Same locally bound query fetched again; returned 1 row |
| hunt_ioc | Pass, live MCP | Reserved test IPv4; verified dataset mapping searched; 0 rows, no failed/partial sources |
| get_indicator_details | Pass, live MCP (empty) | Exact reserved IPv4 lookup returned 0 indicators; positive-match behavior covered offline |
| list_endpoints | Pass, live MCP | 1 row; warning preserves connected/disconnected default scope |
| get_endpoint_details | Pass, live MCP | Exact endpoint identity returned 1 matching row |
| list_assets | Pass, live MCP | Bounded page returned 1 asset |
| get_asset_details | Pass, live MCP | Exact asset identity returned 1 matching row |

## Repairs

- Corrected the Web session replay bug: captured request IDs were reused, producing HTTP 408 / duplicate request 459. Requests now generate a fresh trace ID and derive CSRF headers from matching current cookies.
- Added reviewed fixed Web routes and schema normalization for inventory, issues, cases, datasets, indicators and bounded XQL. Exact identity checks reject unrelated detail rows. Web Issue IDs accept their observed string form.
- Preserved encrypted session reuse, origin scoping and original local expiry during cookie refresh. Serialized Web reads and reported server session expiry accurately.
- Bound query IDs to both tenant and adapter, bounded submitted result limits, preserved failed-result query IDs, and released completed query budgets even when result metadata exceeds the size cap. Ambiguous submissions remain reserved and are never retried automatically.
- Added local dataset pagination; preserved scope warnings alongside page warnings. Capability status lists reviewed operations instead of the obsolete blanket “Web unsupported”.
- IOC hunting ignores reserved non-dataset metadata, requires verified IOC field coverage, and projects relevant verified fields. Empty results retain an Indeterminate assessment.
- Updated Skill/backend guidance. Registered the installed virtualenv MCP server in local Codex settings and installed the Skill in the user's supported local Skill directory. A new client session must discover the newly configured tools; the audit process already discovered all 21.

## Validation

- **147 tests passed** in 24.28 seconds. Full offline suite includes real CLI/MCP process integration with synthetic fixtures, encrypted state, nonce/CSRF regression, exact-ID binding, dataset pagination, query ownership, large-result recovery and missing IOC coverage.
- `pip check`: no broken requirements. Skill validator: valid.
- Final affected-module regression after capability/partial-coverage updates: **49 passed**. A further fresh MCP readback confirmed health, dataset limit/offset, saved query results, authenticated status and verified XQL-results capability.
- Real MCP STDIO live audit and separate dummy-store register/logout: passed as specified above. One initial audit call supplied a pagination argument before it was part of the dataset schema; it was corrected and dataset listing retested successfully. Dataset pagination is now an additive supported parameter.
- Windows' default pytest temporary/cache locations denied access; the successful run used a fresh ignored runtime basetemp and disabled pytest's cache provider. No product test was skipped.

## Remaining limits

Web Case details remain partial for artifacts/timeline, with explicit failed sources. Related-Issue linkage is unavailable without a reviewed correlation route. Endpoint default scope excludes other states; not every optional filter or IOC type has been live-tested. Web grid/XQL windows must end now; historical absolute ranges are rejected explicitly.

The all-fields XQL result view includes over 1 MiB of column metadata. The 512 KiB ceiling remains enforced; use a narrow explicit `fields` projection. The projected query and IOC hunt passed live. Hunting returns projected evidence, not complete forensic events. Schema retrieval uses verified local metadata; it is not an automatic universal schema API.

Public API contracts remain documented/mock-tested rather than live-verified here. Internal Web contracts may drift with console upgrades and require review. No claim of production readiness or complete SOC investigation coverage is made.

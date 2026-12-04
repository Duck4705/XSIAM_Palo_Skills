# Reviewed Web adapter — current audit

Updated 2026-11-29 after authorized console review and bounded live reads. Web investigation routes are now enabled as listed below. See [tool audit](tool-audit.md) for current coverage; this supersedes the earlier login-only delivery.

Implemented: dedicated ephemeral Chromium, manual login/SSO/MFA waiting, cancellation, browser close detection, timeout, preservation of previous API sessions, fail-closed investigation adapter. Before navigation, the native login flow attaches a passive response verifier when that tenant has an explicitly reviewed local contract. It observes only the exact same-origin `GET /api/jwt/` without query parameters, requires HTTP 200 and the reviewed JSON schema, and never exports the raw identity response. Once validated, it returns success and closes the browser before returning. The local dialog receives that result and closes as well. The registered tenant has this contract enabled in local state; no real customer origin/identity is bundled in source. Other tenants require their own review. Waiting, redirects, HTML login pages, invalid schemas and tenant mismatches never become successful login results.

Browser login now saves the dedicated context's storage state with Store.save_secret before closing. The state is encrypted with Fernet and its key resides in the OS credential store; raw state/cookies/identity claims are never returned to the agent or written as plaintext. A fresh CLI/MCP process can decrypt the tenant-bound session. The health operation reuses only cookies matching the exact configured console origin, never follows redirects and reads only the reviewed GET /api/jwt/ route. No personal browser profile is accessed.

Live verification: browser login returned success with session_persisted=true and closed. New MCP STDIO processes discovered 21 tools, reused the session, and completed list/detail reads, projected XQL submit/results, and a reserved-address IOC hunt/indicator lookup. Registration/logout were tested separately in an isolated dummy store; the real session was preserved.

The first verifier incorrectly imposed positive timestamps/nonempty claims beyond what had been observed, causing api_schema_changed. Its schema now checks observed types; it does not assume undocumented timestamp units, positive values or a populated remote tenant ID. The configured console origin remains the verified tenant-source binding. Empty/invalid email, wrong types, redirects and login HTML cannot validate authentication.

Before enabling any route: operator authorizes a tenant-specific session; reviewer captures only relevant read requests, verifies method/route/body/response/context, removes secrets/customer data, adds immutable allowlist and schema validation plus session verifier. No HAR or cookie/token enters repository. Schema drift must disable the route. No runtime generic route registration, arbitrary fetch or browser JavaScript tool exists.

## Fixed read contracts observed in the console

| Purpose | Method/path | Selector |
|---|---|---|
| Dataset metadata | POST `/api/webapp/xql/get_available_datasets` | `reply.DATA`; local pagination |
| Issues | POST `/api/webapp/get_data` | `ALERTS_VIEW_TABLE`; string `internal_id` |
| Cases | POST `/api/webapp/get_data` | `CASE_MANAGER_TABLE`; `CASE_ID` |
| Endpoints | POST `/api/webapp/get_data` | `AGENTS_TABLE`; `AGENT_ID` |
| Assets | POST `/api/webapp/get_data` | `UNIFIED_ASSET_MANAGEMENT_AGGREGATED_ASSETS`; `xdm__asset__id` |
| Indicators | POST `/api/xti/v1/get_data` | `INDICATORS_VIEW_TABLE`; exact `value` |
| XQL submit | POST `/api/webapp/xql/start_investigation` | One tenant; no schedule/background automation |
| XQL status | POST `/api/webapp/get_single_execution_data` | Locally bound execution ID |
| XQL results | POST `/api/webapp/get_view_def` | DDS execution view; verified XQL grid |

These internal contracts were observed live rather than inferred from Public API endpoints. Callers cannot select arbitrary tables, URLs or request bodies. Internal APIs can change independently of Public APIs.

Each request now gets a fresh 32-hex trace/request token, matching console behavior. Replaying a captured token caused HTTP 408 / duplicate-request error 459. CSRF headers derive from current matching cookies. Cookie refresh remains encrypted without extending local expiry; per-tenant reads are serialized.

Web grids and query submission currently support relative ranges ending now, maximum 31 days. Unreviewed filters and past absolute windows return explicit errors. Exact details enforce returned identity. Counts with uncertain semantics remain unknown. Default endpoint scope covers connected/disconnected states, with a coverage warning.

Endpoint IP-filter correction (2026-11-30): the authorized `GET /api/webapp/get_view_def?table_name=AGENTS_TABLE&execution_id=null` metadata identifies IP as a complex IPV4_NG column and specifies `ADVANCED_IP_MATCH_EXACT` for equality. Sending generic EQ silently returned zero matches for a known endpoint. The adapter now validates one literal IP and uses the reviewed operator. Both known IPv4 addresses of the same live endpoint matched after the fix; a reserved nonexistent test address returned an empty success. IPv6 syntax is validated but was not live-tested. CIDR/wildcard ranges remain unsupported.

Case base details work, but artifacts/timeline and related-Issue linkage remain unsupported and are reported as partial. XQL result-view metadata shares the 512 KiB raw/normalized ceiling: a narrow verified `fields` projection succeeded, while the all-fields view exceeded it. Hunt projects verified IOC/time fields; it does not return complete forensic events. Failed result retrieval retains the query ID, and completed jobs release their budget without resubmission.

Field metadata was verified through console XQL intellisense and imported only into the tenant's private local store. No customer schema, identity, SOC event, cookie or real origin is bundled. Success on sampled inputs does not establish every filter, IOC type, dataset, license or tenant. Public API credentials were unavailable for this audit.

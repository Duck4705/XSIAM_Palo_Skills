# Source release review — 2026-12-13

This review covers the source repository, Agent Skill and local STDIO MCP server. It does not certify every tenant, dataset or optional filter.

## What is loaded

- The current chat exposes all 21 `XSIAM_*` operations declared in `src/xsiam/tool_specs.py`.
- Fresh isolated STDIO tests verify discovery, strict inputs, output schemas, profile persistence and rejection of unknown credential arguments without echoing their values.
- The repository Skill matches the locally installed Skill. Skill reference/tool-name validation passes.
- SOC detection/correlation rules remain in XSIAM. The server does not import, deploy or edit those rules; it reads alerts and enforces local transport, tenant, query and evidence policies.
- Dataset listing is not field-schema discovery or read authorization. XQL requires independently verified local metadata; missing schemas remain unsupported.

## Validation

- Full offline suite: **188 passed**, one upstream Pydantic settings warning, in 49.17 seconds.
- After the MCP annotation correction, affected real CLI/STDIO tests: **3 passed** in 17.56 seconds.
- `pip check`: no broken requirements.
- Valid local XQL policy check passed; a dataset-write stage was rejected with `query_policy_denied`. No query job is submitted by these policy checks.
- Fresh authenticated health returned `session_expired`. New live verification needs explicit login; this is not a new all-tools live certification.
- Windows default pytest temp/cache locations denied access. The successful run used a fresh ignored `runtime/` basetemp and disabled pytest's cache provider. No product tests were skipped.

Use a new basetemp path because pytest may clear an existing basetemp:

```powershell
python -m pytest -q -p no:cacheprovider --basetemp runtime/release-review-unique
python -m pip check
git diff --check
```

## Corrections and publication boundary

- `list_datasets` now conservatively declares `readOnlyHint=false`: optional access probes create XQL jobs and consume quota. Platform response/write actions remain unavailable.
- `/artifacts/` is ignored because investigation exports can contain customer telemetry. Machine-specific MCP config, runtime state, sessions and credentials are also ignored.
- A targeted scan of Git-visible text found no matches for the checked customer identifiers, developer home path or credential-literal patterns. This is not an exhaustive secret audit. Review the final staged diff; do not force-add ignored directories.
- New annotations require a new/restarted MCP connection. An isolated process test does not prove that the already connected desktop process reloaded.
- No LICENSE has been selected. Do not claim an MIT/open-source grant without the owner's choice. This review performs no commit, push, publication or tag.

Remaining limits: restricted XQL grammar, tenant-specific schema import, partial Web Case artifacts/timeline, response size limits and ambiguous-submit recovery. See [tool audit](tool-audit.md), [XQL](xql.md), [MCP setup](mcp.md) and [packaging](packaging.md).

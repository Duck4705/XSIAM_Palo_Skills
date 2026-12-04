# CLI contract

`xsiam --help`, `xsiam <command> --help`, `xsiam --version`. Every operation emits one JSON result; help/version are human text. Exit 0 = success or query_pending, 1 = structured operation/validation failure, 2 = argparse usage error. No credentials are accepted as arguments. Login opens a native local window.

Tool names map to CLI commands by replacing underscores with hyphens and omitting `XSIAM_`. `--tenant` maps to tenant_id. Aliases: query = search-xql, get-issue = get-issue-details, get-case = get-case-details.

Hunt accepts `--iocs '[{"type":"domain","value":"example.com"}]'` or `--ioc 203.0.113.10 --ioc-type ipv4`. Multiple IOCs share the result budget. Domain/hash/URL types must be explicit.

`import-schema --tenant example --file /path/to/metadata.json` is local operator configuration, not an MCP tool. It validates references before transactionally persisting metadata. See xql.md. It must be supported by real schema evidence, not inference from a query example.

All data operations use exactly one tenant. No implicit default exists. No fuzzy matching. API FQDN must be given separately from console URL.

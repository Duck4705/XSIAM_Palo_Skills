# Acceptance protocol

Default tests are offline and use synthetic response fixtures/MockTransport. No live tenant request is part of pytest. Mock lifecycle coverage does not prove browser SSO, actual license/RBAC or remote schema compatibility.

Authorized Web live acceptance was executed on 2026-11-29: browser login/persistence/auto-close, fresh process health, bounded Issue/Case/Endpoint/Asset list and exact detail, dataset metadata, local verified schema/policy, projected XQL submit/results, and one reserved-address IOC hunt/indicator lookup. Case artifacts/timeline remain a gap. Register/logout were exercised against an isolated dummy store. See [tool audit](tool-audit.md) for current results and limitations. Public API live acceptance still requires its own credentials and origin.

Do not infer tenant from an IOC/ID, retry another tenant, use privileged fallback or replace missing live results with mocks. Never create/update/delete entities or revoke keys during read acceptance. Initial-delivery results in delivery-report.md are historical; the current audit supersedes them.

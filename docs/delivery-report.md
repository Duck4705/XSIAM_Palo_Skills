# Báo cáo bàn giao XSIAM_Palo_Skills

Ngày kiểm tra: 2026-11-29. Phạm vi bàn giao: source, package Python, CLI, MCP STDIO, Agent Skill, mock/integration/security tests và tài liệu. **Trạng thái hiện tại: [tool audit](tool-audit.md) và [Web adapter](web-adapter.md) supersede các kết quả bàn giao lịch sử bên dưới.** Web login, session reuse và tool đọc đã được kiểm tra live trên tenant được cho phép; Public API chưa có credential để kiểm tra live. Case Web artifacts/timeline còn thiếu. Chưa tuyên bố production-ready hoặc hỗ trợ mọi tenant/filter.

## Cập nhật sau bàn giao — tự đóng Browser login

Đã quan sát một phiên Browser/SSO được người dùng cho phép vào console và trả JSON identity từ GET /api/jwt/. Đã review route/schema đọc phiên, thêm web_login.py, nối verifier trước navigation trong browser.py và bật contract cho profile tenant cục bộ. Không lưu hostname/identity khách hàng trong source. Sau response hợp lệ, browser đóng trong finally, kết quả login được chuyển về hộp thoại để tự đóng. Tests bổ sung nằm ở test_browser.py và test_web_login.py; bộ suite mới đạt **122/122 (23.12 giây)**, pip check đạt. Các số 100/100 bên dưới là kết quả bàn giao ban đầu.

Quan sát response live không đồng nghĩa đã kiểm tra các API điều tra hoặc hoàn tất live acceptance. Web investigation adapter và reusable session persistence vẫn chưa được bật. Chi tiết mức xác minh cập nhật nằm ở web-adapter.md.

### Cập nhật kiểm tra live phiên dùng lại

Đã sửa verifier loại bỏ ràng buộc giá trị chưa được quan sát, lưu storage state của browser riêng bằng mã hóa trước khi đóng, bổ sung Web session health và tính authenticated từ cả hai adapter. OS vault encryption round-trip đạt. Login live trả success/session_persisted=true và browser tự đóng. Sau đó một process MCP STDIO mới discover 21 tools, status trả authenticated=true, health qua Web session GET /api/jwt/ nhận HTTP 200 và xác minh JSON thành công. list_issues vẫn unsupported_capability vì chưa triển khai route đọc Issues qua Web. Không đọc/ghi Issue, Case hoặc telemetry trong lần kiểm tra này. Xem web-adapter.md cho phạm vi cập nhật; bảng giới hạn bên dưới là trạng thái bàn giao ban đầu.

Bộ test sau sửa phiên dùng lại: **130/130 passed (21.30 giây)**; pip check đạt. Tests gồm cookie origin scoping, encrypted persistence, new Store instance reuse, redirects/401/403/429, auto health selection và không báo login_required khi phiên Web đã có nhưng operation chưa được hỗ trợ. Schema/session/auth errors vẫn fail closed.

## 1. Khảo sát và quyết định

Repository ban đầu chỉ có README (UTF-16); không có implementation plan, module, dependency, AGENTS.md hoặc LICENSE trong repository. Đã chuyển README sang UTF-8 và triển khai tại checkout hiện tại, không tạo module rỗng. Không tạo license grant mới, không push/publish/release. Đề xuất MIT chờ chủ sở hữu xác nhận.

Đã đọc yêu cầu đầy đủ, Agent Skills Specification, tài liệu MCP/Python SDK, Codex MCP/Skills, Claude Code MCP/Skills và tài liệu XSIAM/XQL/XDM chính thức. Cổng Cortex chuyển sang cortex-docs.paloaltonetworks.com; contract Issues v3.5, Platform/Cases v3.6 được lấy từ trang XSIAM riêng, không suy từ XDR. Chi tiết nguồn/schema/method/license: [API mapping](api-reference.md).

## 2. Kiến trúc và file

`Skill → CLI/FastMCP → XSIAMClient → PublicApiAdapter/WebSessionAdapter → Transport → XSIAM`. CLI/MCP dùng cùng model input, core services, encrypted store, authentication, policy và query engine. Các module nhỏ đã gộp để tránh duplicated logic.

- Root: README.md, .gitignore, .env.example, pyproject.toml, requirements-windows-py312.lock.
- `src/xsiam`: __init__.py, models.py, config.py, errors.py, security.py, store.py, auth.py, transport.py, adapters.py, browser.py, login_ui.py, xql.py, hunting.py, client.py, tool_specs.py, cli.py, mcp_server.py, contracts.json.
- `scripts`: extract_contracts.py (maintainer extraction), render_reference.py (API/tool documentation).
- `skills/xsiam-palo`: SKILL.md, agents/openai.yaml, six references, six SOC playbooks, report-template.md và xql-templates.json.
- `docs`: cli.md, mcp.md, authentication.md, api-reference.md, xql.md, web-adapter.md, security.md, acceptance.md, tools.md, packaging.md, delivery-report.md.
- `tests`: conftest.py, test_auth.py, test_store.py, test_transport.py, test_investigation.py, test_xql.py, test_hunting.py, test_cli_mcp.py, test_browser.py, test_security.py, test_skill.py, test_failure_scenarios.py. Fixtures là dữ liệu tổng hợp trong conftest, không chứa traffic khách hàng.

## 3. Cài đặt và chạy

```bash
python -m venv .venv
# Kích hoạt virtualenv tương ứng hệ điều hành
python -m pip install -e ".[dev]"
python -m playwright install chromium
xsiam --help
xsiam --version
xsiam register-tenant --tenant example --console-url https://console.example.com --api-origin https://api.example.com
xsiam login --tenant example
xsiam health --tenant example
xsiam list-issues --tenant example --time-range 1h --limit 10
xsiam-mcp
```

Login chỉ nhận secret trong cửa sổ native; không gửi qua chat. Tk import đã kiểm tra trên runtime hiện tại. Chromium và Headless Shell đã cài; chưa đăng nhập SSO thật. OS vault thật chưa thực hiện credential round-trip; encrypted store được test bằng injected vault.

## 4. Codex, Claude Code, Skill và tools

```bash
codex mcp add XSIAM_Palo_Skills -- xsiam-mcp
claude mcp add --transport stdio XSIAM_Palo_Skills -- xsiam-mcp
```

Copy folder Skill vào `.agents/skills/` cho Codex hoặc `.claude/skills/` cho Claude Code; MCP được cài riêng. Xem cấu hình TOML/JSON, PATH và timeout tại [MCP setup](mcp.md).

21 tools: list_tenants, register_tenant, login, status, health, logout; list_issues, get_issue_details, list_cases, get_case_details; list_datasets, get_dataset_schema, check_xql, search_xql, get_query_results; hunt_ioc, get_indicator_details; list_endpoints, get_endpoint_details, list_assets, get_asset_details. Tất cả tên runtime có prefix `XSIAM_`. [Catalogue và ví dụ input/output từng nhóm](tools.md).

## 5. Trạng thái thực tế

| Hạng mục | Trạng thái và giới hạn |
|---|---|
| Python package/CLI | Implemented; installed editable; CLI entrypoints chạy thật |
| MCP 21 tools | Implemented; Integration-tested bằng MCP SDK client qua process STDIO thật |
| Tenant registry/SQLite transactions | Implemented; Mock-tested concurrent access và persistence |
| Encryption/OS vault integration | Implemented; encryption/isolation/failure Mock-tested; OS vault round-trip chưa live kiểm tra |
| Standard/Advanced auth | Implemented, Mock-tested header/signature/nonce; chưa live-verified |
| Read transport | Implemented, Mock-tested allowlist/schema/redirect/size/error/429 |
| Issues/Cases/Artifacts/Timeline | Implemented theo tài liệu, Mock-tested; chưa live-verified |
| Dataset metadata/Indicators/Endpoints/Assets | Implemented theo tài liệu, Mock-tested; chưa live-verified |
| XQL submit/poll | Implemented, Mock-tested quota/pending/provenance/truncation; chưa live-verified |
| Dataset field schema | User-verified local metadata import; Unsupported nếu chưa import; không có server schema claim |
| IOC multi-dataset hunting | Implemented/Mock-tested normalization/dedup/provenance/failed sources; chỉ mapping đã verify |
| Browser launcher/manual MFA wait | Implemented/Mock-tested cancellation/close/timeout; browser binaries installed |
| Authenticated WebSessionAdapter | Blocked/Unsupported: chưa có live-reviewed read routes/context verifier |
| Web persistence/reuse | Not implemented; chỉ ephemeral browser, không lưu raw session state |
| Server XQL syntax checker | Unsupported; check_xql chỉ kiểm tra local policy |
| Stream >1000 results | Not implemented do hard result budget; stream/truncation được báo rõ |
| Automatic Issues/TI hunt correlation | Not implemented trong hunt engine; dùng tool đọc riêng và analyst workflow |
| Legacy Alerts/Incidents mapping | Unsupported khi chưa xác minh version-specific compatibility |
| Live acceptance | Blocked: chưa có tenant được xác nhận, credentials/SSO và authorization |

## 6. Kết quả validation

Executed trên Windows / Python 3.12 trong virtualenv riêng:

- Unit/integration/security suite: **100 tests passed**, không skip. Bao gồm subprocess CLI thật, hai process MCP STDIO liên tiếp, discovery/schema/tool calls và local persistence. Xem test_cli_mcp.py.
- Skill validator tương thích của skill-creator: **Skill is valid!** (chạy với `python -X utf8` vì Windows default encoding).
- `python -m pip check`: **No broken requirements found**.
- CLI `--help` / `--version`: đạt, version 1.0.0.
- Wheel build: thành công, bao gồm contracts.json/entrypoints. Wheel cài vào virtualenv mới, không share editable site-packages; dependency lock được cài riêng; pip check và CLI version đạt. Toàn bộ suite cũng đạt **100/100 trên wheel đã cài (29.00 giây)**; xác nhận import từ site-packages của môi trường wheel, không từ src checkout. Suite editable đạt **100/100 (28.63 giây)**. Xem [packaging](packaging.md).
- Python 3.10: runtime dependency wheel resolution/download đạt; **chưa chạy tests bằng interpreter Python 3.10**. Minimum không bị nâng ngầm.
- Prompt injection: test core giữ instructions trong evidence như dữ liệu, không đổi tenant/gọi thêm action; Skill có guardrails và static scenario checks. **Chưa có LLM behavioral eval**, không tuyên bố test static chứng minh agent miễn nhiễm injection.
- Live API authentication, permission/license, Web API/SSO/MFA, live investigation: **chưa chạy**. Không dùng kết quả mock làm kết quả live.

## 7. Security boundary và blocker

Read-only enforced bằng named route allowlist, strict schemas, TLS, origin binding, validated path IDs, giới hạn timeframe/rows/bytes/concurrency và no privileged fallback. POST XQL vẫn tạo job/tiêu quota. Metadata có provenance theo tenant; unknown/pending/partial khác empty success. Auth failure không tự downgrade Standard/Advanced. HTTP 401 chung không đủ phân biệt revoked/expired/signature/clock skew; mã lỗi giữ trung thực thay vì đoán.

Audit không ghi raw query/log/credential. OS vault không có plaintext fallback. Agent có arbitrary code dưới cùng OS identity vẫn có thể tiếp cận vault/session; chưa có broker identity riêng. Xem [security boundary](security.md).

Các bước operator cần làm: xác nhận chủ sở hữu/license; chọn tenant và quyền READ-ONLY; register origin chính xác; đăng nhập local bằng API key; xác minh OS vault/ACL; import dataset/field metadata có nguồn; thực hiện [live acceptance](acceptance.md). Nếu cần Web adapter, phải cho phép discovery read-only trong dedicated browser và review route/context trước khi bổ sung. Không cần và không được gửi secret trong chat.

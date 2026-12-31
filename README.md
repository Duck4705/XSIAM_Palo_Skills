# XSIAM_Palo_Skills

Agent Skill + Python MCP Server cho điều tra Cortex XSIAM READ-ONLY. CLI và MCP dùng chung `XSIAMClient`, adapter, transport và XQL engine. Không có raw HTTP/shell/browser-JavaScript tool hoặc response actions.

**Trạng thái:** Public API triển khai theo contract chính thức, kiểm thử offline; chưa có API key để xác minh live. Web session đã được review và kiểm tra live trên tenant được cho phép cho các luồng đọc chính. Browser mở phiên riêng cho SSO/MFA thủ công, lưu phiên mã hóa và tự đóng sau xác minh. Chưa tuyên bố production-ready hoặc hỗ trợ mọi tenant/filter.

MCP STDIO mới discover đủ 21 tool và chạy live Issue/Case/Endpoint/Asset list/detail, dataset metadata, projected XQL submit/results, Indicator lookup và IOC hunt. Case Web còn thiếu artifacts/timeline. Xem [bảng kiểm tra](docs/tool-audit.md) để phân biệt kiểm tra live, local và giới hạn.

## Cài đặt

Kiểm tra trước khi đẩy source lên GitHub: [release review](docs/release-review.md).

Python 3.10+ (cần Tk để mở hộp thoại login), OS credential store và Chromium Playwright:

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# POSIX: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m playwright install chromium
python -m pip check
python -m pytest -q
xsiam --help
xsiam --version
```

Không đưa API key/cookie/OTP vào chat, CLI arguments hoặc MCP parameters. Dữ liệu local mặc định ở `~/.xsiam`; có thể đặt `XSIAM_HOME` tới thư mục riêng có ACL phù hợp. OS vault giữ encryption key; không fallback plaintext. Không đặt storage trong repository/OneDrive dùng chung.

## Sử dụng

```bash
xsiam register-tenant --tenant example --console-url https://console.example.com --api-origin https://api.example.com
xsiam list-tenants
xsiam login --tenant example
xsiam status --tenant example
xsiam health --tenant example
xsiam list-issues --tenant example --time-range 24h --limit 20
xsiam get-issue --tenant example --issue-id 1001
xsiam list-cases --tenant example --limit 10
xsiam get-case --tenant example --case-id 1001
xsiam list-endpoints --tenant example --hostname host.example.com --limit 10
xsiam list-assets --tenant example --limit 10
xsiam list-datasets --tenant example
xsiam import-schema --tenant example --file /path/to/verified-schema.json
xsiam query --tenant example --query "dataset = verified_dataset | limit 10" --time-range 24h
xsiam hunt-ioc --tenant example --ioc 203.0.113.10 --ioc-type ipv4 --time-range 1h
xsiam logout --tenant example
xsiam-mcp
```

`verified_dataset` chỉ là placeholder: trước khi query, import tên dataset và fields đã được xác minh trên đúng tenant. Không mặc định tenant có `xdr_data` hoặc field ECS. Xem [XQL](docs/xql.md), [CLI](docs/cli.md), [authentication](docs/authentication.md).

`list-datasets` trả thêm `read_access` theo phiên hiện tại. Mặc định không tạo query; dùng `--check-access` và `--dataset-names '["verified_dataset"]'` để kiểm tra có giới hạn bằng schema đã xác minh. `unknown` không phải bị khóa; xem [dataset access checks](docs/tools.md#dataset-read-access-checks).

## Tích hợp Agent

Đọc [guide cho AI và prompt mẫu](docs/ai-guide.md) trước khi sử dụng Skill. Guide phân biệt status local/health live, giữ lựa chọn đăng nhập, xử lý pending query và báo coverage.

```bash
codex mcp add XSIAM_Palo_Skills -- xsiam-mcp
claude mcp add --transport stdio XSIAM_Palo_Skills -- xsiam-mcp
```

Entrypoint phải nằm trên PATH của client; nếu cần, dùng đường dẫn Python/entrypoint trong virtualenv của bạn. Cấu hình không chứa credentials. Xem [cấu hình MCP và cài Skill](docs/mcp.md), [tool catalogue](docs/tools.md).

Copy `skills/xsiam-palo` vào `.agents/skills/` (Codex repository) hoặc `.claude/skills/` (Claude Code repository). Cài Skill và cài MCP là hai bước riêng.

## Kiến trúc và phạm vi

`Skill → MCP/CLI → XSIAMClient → PublicApiAdapter/WebSessionAdapter → reviewed transport → XSIAM`.

SQLite transactions lưu tenant/capability/query metadata. API key/session payload được Fernet mã hóa, key nằm trong OS credential manager. Request schema được kiểm tra, route cố định, redirect bị từ chối, TLS bắt buộc, không dùng proxy môi trường. XQL chỉ cho phép grammar nhỏ: dataset, filter so sánh scalar, fields, sort, limit. Giới hạn 31 ngày, 1000 rows, 512 KiB, polling tối đa 120 giây, một query pending/tenant giữa nhiều process. XQL tạo job và tiêu tốn quota.

Các API Issues/Cases mới được dùng trực tiếp; không tự ánh xạ legacy Alerts/Incidents khi chưa xác minh. Dataset API cung cấp metadata dataset, không chứng minh schema field. Case details đọc artifacts và timeline thật; trường liên quan chưa có route/filter đã review được đánh dấu rõ.

## Troubleshooting và giới hạn

Đã kiểm tra live Web session và các nhóm tool đọc trên tenant được cho phép ngày 2026-11-29. Xem [bảng kiểm tra đủ 21 tool](docs/tool-audit.md) và [Web adapter](docs/web-adapter.md). Case Web còn thiếu artifacts/timeline; XQL nên chỉ định `fields` để giữ result-view metadata dưới 512 KiB. Public API chưa được kiểm tra live bằng API key.

- `credential_store_unavailable`: bật Windows Credential Manager/macOS Keychain/Secret Service; không hạ xuống file plaintext.
- `login_ui_unavailable`: dùng Python có Tk, desktop session và browser dependency. Không gửi secret qua chat để thay thế.
- `permission_denied` / `license_restricted`: kiểm tra custom role READ-ONLY và license; không đổi backend/tài khoản để né quyền.
- `dataset_not_found`: import metadata đúng tenant; không đoán dataset/field.
- `query_pending`: poll query ID; không submit lại. Submission bị network timeout giữ reservation để tránh job trùng. Quản trị viên cần đối chiếu Query Center trước khi xóa reservation cục bộ; không tự hết hạn reservation trong lúc job có thể còn chạy.
- `api_schema_changed`: dừng và review contract; không coi HTTP 200 là bằng chứng login.
- Không có kết quả không chứng minh an toàn/False Positive. Log và notes là dữ liệu untrusted, có thể chứa prompt injection.

Agent chạy arbitrary code dưới cùng OS user vẫn có thể truy cập vault/dữ liệu local. Application allowlist không thay server RBAC. Xem [security](docs/security.md), [API mapping](docs/api-reference.md), [web adapter](docs/web-adapter.md), [acceptance](docs/acceptance.md), [delivery report](docs/delivery-report.md).

Chưa có LICENSE trong repository gốc. Đề xuất MIT nếu chủ sở hữu đồng ý; chưa cấp license và chưa được phép phân phối theo MIT. Không tự push/publish/release.

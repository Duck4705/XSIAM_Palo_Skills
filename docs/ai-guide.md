# Guide cho AI sử dụng Skill và MCP XSIAM

Đọc [quy trình đầy đủ cho AI](../skills/xsiam-palo/references/agent-guide.md). Tài liệu này được đóng cùng Skill để AI vẫn đọc được sau khi cài Skill ra ngoài repository.

Luồng chính: xác định tenant → status/health theo yêu cầu → login khi được phép → chọn tool phù hợp → kiểm tra coverage và lỗi → trả kết luận có bằng chứng. Tool nhận tham số JSON; ưu tiên gọi trực tiếp tool MCP. Fallback được phép khi tool không khả dụng, nhưng đăng nhập phải giữ cửa sổ chọn API Key/Browser, không tự mở browser bằng script thay người dùng.

## Prompt mẫu dùng ngay

```text
$xsiam-palo Trace Issue <ISSUE_ID> trên tenant ocb. Ưu tiên dùng trực tiếp các tool XSIAM_* với tham số JSON. Đọc chi tiết alert và đối chiếu telemetry liên quan trước khi kết luận TP/FP/Indeterminate. Chỉ viết XQL khi dataset và field đã xác minh. Nếu phiên hết hạn, báo để tôi đăng nhập. Trả lời bằng tiếng Việt, nêu bằng chứng, phần chưa xác minh và các tool đã sử dụng. Chỉ thực hiện thao tác đọc.
```

Đăng nhập riêng:

```text
$xsiam-palo Đăng nhập ocb bằng XSIAM_login, để tôi chọn API Key hoặc Browser + manual MFA. Sau khi hoàn tất, kiểm tra XSIAM_health và báo kết quả. Không tự chọn Browser hoặc bỏ qua cửa sổ lựa chọn.
```

Xem thêm prompt lọc Issue và liệt kê dataset trong [guide đầy đủ](../skills/xsiam-palo/references/agent-guide.md). Cài đặt/nạp lại server: [MCP setup](mcp.md). Danh mục tham số: [tools](tools.md). Giới hạn đăng nhập: [authentication](authentication.md).

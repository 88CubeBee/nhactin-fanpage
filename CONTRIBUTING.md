# Đóng góp

Cảm ơn bạn quan tâm. Quy trình ngắn gọn:

1. Fork, clone, rồi chạy `scripts\cai_hook_git.bat` để **bật chặn token khi commit**.
2. Sửa code trong `src/`. Thêm hoặc sửa test trong `tests/` nếu đổi logic.
3. Kiểm tra trước khi gửi:
   ```bash
   python scripts/check_secrets.py
   python -m unittest discover -s tests -p "test_*.py"
   ```
   Hoặc trên Windows: `scripts\chay_test.bat`. Chạy thử giao diện: `scripts\chay_thu.bat`.
4. Mở pull request. CI tự chạy kiểm tra token và test.

Quy ước:

- Phần lõi (`src/core.py`) chỉ dùng thư viện chuẩn của Python và không phụ thuộc giao diện, để test được không cần Windows.
- Thông báo cho người dùng viết bằng **tiếng Việt, ngắn, dễ hiểu**. Chi tiết kỹ thuật chỉ ghi vào nhật ký.
- **Không** commit token, `config.json`, nhật ký hay ID thật (Page ID, Chat ID). Trong test, dùng giá trị giả.
- Đổi phiên bản: sửa `APP_VERSION` trong `src/core.py` và thêm mục vào `CHANGELOG.md`.

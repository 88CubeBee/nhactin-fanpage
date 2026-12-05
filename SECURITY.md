# Bảo mật

## Không bao giờ chia sẻ token

App dùng 2 loại bí mật: **Page Token (Facebook)** và **Token bot Zalo**. Chúng chỉ nằm trên máy chạy app,
trong `%APPDATA%\NhacTinFanpage\config.json`, và **không bao giờ** có trong repo hay file exe.

- Không dán token vào issue, pull request, ảnh chụp màn hình hay file nhật ký gửi người khác.
- Lỡ để lộ token: tạo token mới ngay (Facebook: *Cài đặt API Messenger → Tạo mã truy cập*; Zalo: Zalo Bot Creator), rồi dán token mới vào app.
- Repo có `scripts/check_secrets.py` chặn token lọt vào code. Nó quét đúng nội dung sẽ được commit (bản đã `git add`), chạy ở git pre-commit hook, trong CI cho mỗi lần đẩy code hay pull request, và trước khi build Release. Nó không in ra ký tự nào của token tìm thấy.
- App không bao giờ ghi token vào nhật ký: lỗi từ Facebook/Zalo được che token, lỗi URL có ký tự lạ được thay bằng câu chung.

## Bản phát hành

- Build exe trên GitHub Actions; action ghim theo commit SHA, thư viện build ghim phiên bản + hash (`requirements-build.txt`).
- Trang Release ghi mã SHA-256 của exe và zip để kiểm tra file tải về.

## Báo lỗ hổng bảo mật

Đừng mở issue công khai. Hãy dùng **Security → Report a vulnerability** (GitHub private vulnerability reporting)
của repo này, hoặc email tác giả <quocbaoit0808@gmail.com>. Mô tả lỗi và cách tái hiện, **không kèm token thật**.

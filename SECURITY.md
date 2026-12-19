# Bảo mật

## Không bao giờ chia sẻ token

App dùng 2 loại bí mật: **Page Token (Facebook)** của từng page và **Token bot Zalo**. Chúng chỉ nằm trên máy chạy app,
trong `%APPDATA%\NhacTinFanpage\nhactin.db` (bản 1.x: `config.json` cùng thư mục), và **không bao giờ** có trong repo hay file exe.

- Không dán token vào issue, pull request, ảnh chụp màn hình hay file gửi người khác. Không gửi file `nhactin.db` hay `config.json` cho ai.
- Lỡ để lộ token: tạo token mới ngay (Facebook: *Cài đặt API Messenger → Tạo mã truy cập*; Zalo: Zalo Bot Creator), rồi dán token mới vào app (tab *Cài đặt* của page, hoặc trang *Cài đặt* cho token Zalo).
- Repo có `scripts/check_secrets.py` chặn token lọt vào code. Nó quét đúng nội dung sẽ được commit (bản đã `git add`), chạy ở git pre-commit hook, trong CI cho mỗi lần đẩy code hay pull request, và trước khi build Release. Nó không in ra ký tự nào của token tìm thấy, và chặn luôn các file dữ liệu `*.db`, bản sao lưu CSDL, `config.json`.
- App không bao giờ ghi token vào nhật ký (`nhat_ky.txt` và trang Nhật ký): token bị che trước khi ghi, kể cả dạng đã mã hoá trong URL.

## Giao diện web cục bộ

- Server chỉ nghe `127.0.0.1` (cổng 47812–47821), máy khác trong mạng không vào được.
- Mỗi lần mở giao diện, app tạo một link dùng **một lần** (sống 2 phút). Link đổi lấy cookie phiên `HttpOnly; SameSite=Strict`; phiên hết sau 12 giờ không dùng và mất hết khi app thoát.
- Mọi yêu cầu phải có Host (và Origin nếu có) đúng `127.0.0.1:<cổng>` hoặc `localhost:<cổng>` (chống DNS rebinding). Mọi lệnh thay đổi dữ liệu phải có header `X-Requested-With: nhactin`; server không trả lời preflight/OPTIONS, nên trang web lạ không gọi được API.
- CSP chặn script/style nội tuyến và mọi nguồn bên ngoài; file tĩnh phục vụ theo danh sách cố định.
- API không bao giờ trả token: page và cài đặt chỉ trả các trường được cho phép; token chỉ hiện dạng "đã đặt" + 4 ký tự cuối.
- Tên cookie có số cổng (`nt_session_<cổng>`) chỉ để hai app trên hai cổng khác nhau không đè cookie của nhau. Trình duyệt **không** tách cookie theo cổng, nên đây không phải ranh giới bảo mật.

## Giới hạn đã biết

- Token lưu **dạng rõ** trong `nhactin.db`. Ai dùng được tài khoản Windows đó (hoặc quyền quản trị máy) đều đọc được.
- Cổng khoá `127.0.0.1:47811` (giữ tương thích 1.x) ai trên máy cũng gọi được. Lệnh tắt app (`QUIT`) cần khoá riêng trong `instance.key` của người dùng. Lệnh mở giao diện (`SHOW`) không cần khoá nhưng bị giới hạn 1 lần / 5 giây. Một chương trình của **tài khoản Windows khác** trên cùng máy có thể chiếm cổng khoá trước khi app mở; khi đó app không chạy được (không lộ dữ liệu).

## Dữ liệu lưu trên máy

- `nhactin.db` bật `secure_delete`: dữ liệu xoá được ghi đè, không còn đọc lại được từ file.
- **Không lưu nội dung tin nhắn của khách.** "Khách hay hỏi gì" đọc tin trong bộ nhớ, chỉ lưu số đếm theo nhóm và các từ 1–2 chữ chưa phân loại (bỏ số, email; tự xoá sau 13 tuần). Không lưu tên hay số điện thoại khách. Tên được bỏ bằng quy tắc đoán (1–2 chữ sau "tên/là/anh/chị/em/mình/tôi/e/a/c", hoa hay thường), không chắc bắt hết mọi cách viết.
- Để đếm khách mới, app lưu **mã hội thoại Facebook** của page (`seen_conversations`, chuỗi số, không kèm tên hay nội dung tin).
- **Không dùng AI / dịch vụ ngoài.** App chỉ gọi `graph.facebook.com`, `bot-api.zaloplatforms.com` và `api.github.com` (mỗi ngày 1 lần, chỉ hỏi số phiên bản mới nhất, không gửi dữ liệu gì của bạn; tắt được ở *Cài đặt → Bản mới*).

## Bản phát hành

- Build exe trên GitHub Actions; action ghim theo commit SHA, thư viện build ghim phiên bản + hash (`requirements-build.txt`).
- Trang Release ghi mã SHA-256 của exe và zip để kiểm tra file tải về.

## Báo lỗ hổng bảo mật

Đừng mở issue công khai. Hãy dùng **Security → Report a vulnerability** (GitHub private vulnerability reporting)
của repo này, hoặc email tác giả <quocbaoit0808@gmail.com>. Mô tả lỗi và cách tái hiện, **không kèm token thật**.

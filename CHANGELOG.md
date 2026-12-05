# Changelog

## [1.0.1] – 2026-12-05

- Viết lại trang Hướng dẫn cho người không rành kỹ thuật:
  - Tab Người quản lý đi từng bước từ con số 0: đăng ký tài khoản nhà phát triển Facebook, tạo "ứng dụng Meta" (giải thích rõ đây không phải app Nhắc tin), bật quyền, lấy Page ID + Page Token, kiểm hạn token, tạo bot Zalo, cài cho nhân viên. Tên nút có kèm tiếng Anh.
  - Tab Nhân viên thêm phần "Cài app lần đầu": giải nén zip, vượt cảnh báo SmartScreen, điền thông tin, chỉnh máy không tự ngủ.
  - Link ra ngoài mở tab mới, không đè mất trang hướng dẫn; link giữa các mục tự chuyển tab và mở đúng mục.
- Thêm thông tin tác giả.

## [1.0.0] – 2026-12-05

Bản phát hành đầu tiên.

- Đếm tin chưa đọc trong ngày của fanpage qua Graph API (`/{page-id}/conversations`), chỉ lấy giờ gửi, không đọc nội dung tin.
- Đếm theo khách chờ trả lời và lượt nhắn (tin cách nhau dưới 15 phút = 1 lượt, chỉnh được); "Chờ từ" theo tin chưa đọc cũ nhất.
- Nhắc Zalo mỗi X phút (mặc định 10) khi còn tin chưa đọc, kèm lần nhắc và thời gian chờ; báo một lần khi đã đọc hết.
- Nút Đếm tin ngay (= đến hạn nhắc ngay, chu kỳ tính lại), Gửi thử Zalo, Kiểm tra Page ID + token.
- Lấy Chat ID Zalo: nghe 2 phút, hiện từng nơi vừa nhắn bot (chat riêng / từng nhóm) kèm chữ vừa gõ để tick chọn; mỗi nơi nhận có tên gợi nhớ (đổi tên / xoá / thêm tay, lưu ngay), nút Gửi thử từng nơi để nhận ra ID; tin thử và lỗi ghi theo tên.
- Đóng app khi có cài đặt chưa lưu thì hỏi Lưu / Bỏ / Quay lại.
- Chỉ chạy trong giờ làm việc (hỗ trợ ca qua đêm).
- Báo Zalo khi bắt đầu, tắt, thoát, cập nhật app, kèm tên fanpage và tên máy.
- Tắt/mở lại app trong ngày không reset "Nhắc lần": đợt nhắc lưu trong `state.json`, tin ▶️ báo rõ số lần đã nhắc trước khi app tắt.
- Mỗi máy chỉ chạy một bản; bản mới hỏi xác nhận rồi thay bản cũ.
- Tự chạy cùng Windows, tự bật theo dõi.
- Icon lá cờ ở khay góc phải (cam/đỏ/xám theo trạng thái), menu chuột phải, thu nhỏ xuống khay.
- Tự xử lý lỗi: mất mạng, Facebook giới hạn tần suất (giãn chu kỳ), token hỏng (báo Zalo tối đa 1 lần/giờ).
- Thông báo ngắn gọn tiếng Việt kèm trang hướng dẫn offline; chi tiết kỹ thuật chỉ ghi vào nhật ký.
- Hộp thoại với nút tiếng Việt, không phụ thuộc ngôn ngữ Windows.
- Tin Zalo gọn theo dòng có icon; 2 mẫu tin (🚩 còn tin chưa đọc / ✅ đã đọc hết) sửa được, có biến `{khach}`, `{luot}`, `{lan}`, `{cho_phut}`… và xem trước.
- Lưu cài đặt không gửi tin nhắc ngoài lịch.
- Build một file exe bằng uv + PyInstaller, không cần cài Python từ python.org.
- GitHub Actions: đẩy tag `vX.Y.Z` → kiểm tra token, chạy test, build exe trên Windows, tạo Release kèm exe.
- Chặn token lọt lên git: `scripts/check_secrets.py` chạy ở pre-commit hook, khi chạy test và trong CI.
- File phát hành gọn: zip chỉ gồm `NhacTinFanpage.exe` + `HUONG_DAN.html` (cùng nội dung nút Hướng dẫn trong app).
- Chuẩn open source: CI cho mỗi lần đẩy code / PR, SECURITY.md, CONTRIBUTING.md, mẫu issue/PR.
- Bảo mật: token Zalo được mã hoá trong URL và không bao giờ lọt vào nhật ký; lệnh tắt app qua cổng 47811 cần khoá riêng của người dùng; build ghim action theo SHA và thư viện theo hash; Release ghi mã SHA-256; file cài đặt/trạng thái hỏng không làm sập app.

# Changelog

## [Unreleased]

Biết ngay có bản mới, xem thay đổi và cài bằng một nút bấm; bỏ "Khách mới" để app tập trung vào nhắc tin.

- **Báo khi có bản mới, không làm phiền.** Mỗi ngày app hỏi GitHub một lần. Có bản mới: chấm nhỏ cạnh mục *Cài đặt*, dòng phiên bản ghi `v2.1.0 · có bản X` (đầu *Tổng quan* và *Cài đặt*), một dòng "🆕 Có bản mới" ở *Tổng quan*; nơi nhận Zalo nhận **1 tin** `🆕 CÓ BẢN MỚI …` cho mỗi bản, không kèm link tải (theo công tắc báo trạng thái app). Tắt kiểm tra hằng ngày ở *Cài đặt → Bản mới*. Mất mạng thì thử lại sau 1 giờ.
- **Xem thay đổi của mọi bản mới hơn.** *Cài đặt → Bản mới* có khung cuộn liệt kê từng bản mới hơn bản đang dùng (mới nhất trên cùng): câu tóm tắt, các tiêu đề thay đổi, link "Xem đủ trên GitHub".
- **Nút Kiểm tra bản mới.** Hỏi GitHub ngay, báo "Đang dùng bản mới nhất" hoặc lỗi rõ ràng; vẫn dùng được khi đã tắt kiểm tra hằng ngày.
- **Nút Tải và cài bản X** (chỉ bản exe). Bấm và xác nhận thì app tải zip từ GitHub, kiểm kích thước + SHA-256 với số GitHub công bố, thay exe tại chỗ; bản mới tự thay bản cũ, giữ nguyên cài đặt và mở giao diện trong tab mới. File sai thì không cài, app vẫn chạy bản cũ; lỗi thì có link tải tay. Thư mục không ghi được (vd `Program Files`) thì hướng dẫn tải tay. Không có gì được tải hay cài nếu chưa bấm.
- **Bỏ "Khách mới".** Bỏ tab, thẻ, API và việc nền hằng ngày của thống kê khách mới; không còn dùng quyền `read_insights`. Lý do: không phải việc chính (nhắc tin), Meta Business Suite đã có số này, và số của app thường là 0 gây hiểu lầm. Hai bảng `seen_conversations`, `daily_new_customers` vẫn giữ trong `nhactin.db` (không dùng nữa) để quay lại bản 2.1 vẫn chạy đủ. Link cũ tới thẻ Khách mới mở *Tổng quan* của page. "Khách hay hỏi gì" giữ nguyên.
- **Hướng dẫn cập nhật.** Mục *Lên bản mới* chỉ cách dùng nút Tải và cài, vẫn giữ cách tải tay; bước cài lần đầu có link tới trang tải bản mới nhất; chân trang có link các bản phát hành.

- **Khách hay hỏi gì bật sẵn cho page mới thêm.** Page đã có giữ nguyên như cũ. App chỉ đọc tin để đếm, không làm tin thành "đã xem" với khách.
- **Xem trước bản mới khi phát triển:** `scripts\xem_truoc_ban_moi.bat` dựng máy chủ GitHub giả để xem và bấm thử toàn bộ luồng bản mới trước khi phát hành.
- Thêm page thứ 2 bằng token chưa được cấp quyền với page đó: app báo đúng "chưa được cấp quyền với page này" kèm cách tick page khi bấm Kết nối, thay cho câu sai "Token không còn dùng được".

## [2.1.0] – 2026-12-19

Tập trung nhắc tin: nhiều bot Zalo và không bỏ sót tin tối qua. Lên từ 2.0 không phải cài lại.

- **Nhiều bot Zalo.** *Cài đặt → Bot Zalo* có danh sách bot: **+ Thêm bot**, Kiểm tra, Đổi token, Đổi tên, Xoá (khi bot hết nơi nhận). Mỗi chi nhánh dùng bot riêng thì danh sách nơi nhận không còn lẫn vào nhau.
- **Nơi nhận chia theo bot.** Trang *Nơi nhận Zalo* chia nhóm theo bot, mỗi bot có nút **Bắt đầu tìm** riêng. Nơi tìm được thuộc bot đã tìm ra nó, và mọi tin tới nơi đó (nhắc tin, bật/tắt/thoát, báo cáo tuần, Gửi thử) do bot đó gửi. Mỗi lúc chỉ tìm bằng một bot.
- **Nhắc cả tin chưa đọc từ tối qua.** Mỗi page mặc định bật, tới 10:00 (đổi giờ hoặc tắt ở *Cài đặt page*). Khách nhắn 23 giờ chưa ai đọc vẫn được nhắc sáng hôm sau. Tin nhắc mặc định ghi thêm "(N khách từ tối qua)"; mẫu tin tự soạn dùng biến `{tu_hom_qua}`. Tắt thì giống bản cũ.
- **Chuyển từ 2.0 tự động.** Bot đang dùng thành "bot 1", giữ nguyên mọi nơi nhận; trước khi chuyển app sao lưu `nhactin.db` thành `nhactin.db.bak-v1-<giờ>`.
- **Trang Từ khoá gọn lại.** Danh sách nhóm bên trái (kèm số cụm từ), cụm từ của nhóm đang chọn bên phải; nhóm và cụm từ xếp A–Z, cụm từ chia cột theo vần, danh sách dài cuộn trong khung; ô **Tìm cụm từ** tìm trong mọi nhóm (có dấu hay không đều ra); thêm nhiều cụm một lần bằng dấu phẩy; cụm không dấu từ 2 chữ đã có bản có dấu (vd "khau phan" bên "khẩu phần") không còn hiện, không cho thêm, và bị xoá theo khi xoá bản có dấu – app vốn đã tự hiểu khách gõ không dấu; Bấm × chỉ đưa cụm từ vào khung **Chờ xoá** (bấm × trong khung để trả về); bấm **Xác nhận xoá** app hỏi một lần rồi mới xoá thật. Excel gom vào mục **Sửa hàng loạt**. Trên điện thoại, chọn nhóm bằng ô thả xuống.
- **Bỏ chữ "Trạm".** Dòng cuối tin bật/tắt/thoát giờ chỉ là tên bạn đặt, vd `— Giám thị` (trước: `🏠 Trạm: Giám thị`). Ô ở Cài đặt chung đổi tên thành **Tên hiển thị cuối tin**; biến `{tram}` giữ nguyên.
- **Tắt cần xác nhận.** Gạt công tắc tắt theo dõi page, hoặc tắt "Khách hay hỏi gì", app hỏi lại trước; bấm Huỷ thì công tắc giữ nguyên.
- **Hộp xác nhận ngay trong trang.** Mọi câu hỏi lại (xoá page, nơi nhận, bot, cụm từ; tắt; thoát hẳn; bỏ thay đổi chưa lưu) hiện thành hộp của app thay cho hộp xám của trình duyệt: tiêu đề rõ, liệt kê thứ sắp xoá, nút đỏ cho việc không hoàn tác được và con trỏ đặt sẵn ở **Huỷ**; Esc hoặc bấm ra ngoài là huỷ.
- **Hướng dẫn ngắn và tách bạch hơn.** Mỗi mục một câu "để làm gì" và các bước đánh số, mỗi bước một dòng; mẹo tách riêng; có mục lục bấm nhảy nhanh ở đầu mỗi tab; mở từ app thì có nút **← Về giao diện app**.
- Báo lỗi token rõ hơn: token cá nhân (#298), token dán thiếu ký tự, tên quyền còn thiếu không còn bị đọc nhầm từ link trong câu lỗi của Facebook.

## [2.0.0] – 2026-12-18

Bản lớn: nhiều fanpage, giao diện web, thống kê. Lên từ 1.x không phải cài lại.

- **Nhiều fanpage trong một app**, mỗi page có nơi nhận, chu kỳ nhắc, gộp tin, giờ làm, "báo khi đọc hết" và mẫu tin (chung hoặc riêng) của nó; bật/tắt từng page.
- **App chạy ngầm + giao diện web** trên `127.0.0.1` thay cửa sổ tkinter: mở từ icon lá cờ ở khay ("Mở giao diện" / "Thoát hẳn") hoặc bấm đúp lại exe. Đóng trình duyệt app vẫn nhắc. Có nút "Thoát" trên giao diện khi không tạo được icon khay.
- **Thêm page chỉ cần dán Page Token**: app tự hỏi Facebook token thuộc page nào, báo ngay nếu thiếu quyền. Không cần gõ Page ID.
- **Nơi nhận Zalo dùng chung**: bấm một nơi nhận để xem nó nhận tin của những page nào; đổi tên, gửi thử, xoá, "Lấy ID".
- **Tên trạm** thay dòng tên máy và số phiên bản: tin bật/tắt/thoát kết thúc bằng `🏠 Trạm: <tên trạm>`; biến mới `{tram}` cho mẫu tin. Số phiên bản chỉ còn trong tin cập nhật.
- **Tin bật/tắt/thoát/cập nhật gộp theo nơi nhận**: một nơi nhận nhiều page chỉ nhận một tin. Bật/tắt một page trả lời ngay, tin báo gửi ở nền.
- **Thống kê khách mới** mỗi page: tuần này, tháng này, trung bình 4 tuần / 3 tháng, biểu đồ 12 tuần / 6 tháng; lấy số của Facebook khi có, nếu không thì app tự đếm (khách mới = hội thoại thấy lần đầu, số gần đúng), luôn ghi rõ nguồn.
- **Khách hay hỏi gì** (mặc định tắt, bật riêng từng page): đếm số khách hỏi về từng nhóm (đặt bàn, thực đơn, giá, giao hàng…) bằng bộ từ khoá quán ăn/đồ uống trên máy. Không dùng AI, không tốn phí, không lưu câu, tên hay số điện thoại của khách. Báo cáo tuần qua Zalo sáng thứ Hai; trang Từ khoá để xếp từ chưa phân loại, xuất/nhập file Excel (CSV).
- **Chuyển từ 1.x tự động**: page, token, nơi nhận (kèm tên), mẫu tin, chu kỳ, giờ làm và "Nhắc lần N" đang dở; file 1.x giữ nguyên kèm bản sao `config.v1-backup.json`. Bản 2.0 hỏi rồi thay bản 1.x đang chạy.
- Một page lỗi (token hỏng, Facebook giới hạn) không làm chậm hay dừng page khác.
- Qua 0 giờ không còn báo nhầm "đã đọc hết".
- Dữ liệu chuyển sang `nhactin.db` (SQLite) trong `%APPDATA%\NhacTinFanpage`; CSDL hỏng được cất riêng và tạo mới, có báo trên giao diện. Hai tab cùng sửa một thứ thì tab sau được báo "Bấm Tải lại" thay vì ghi đè.
- Bảo mật giao diện: chỉ nghe `127.0.0.1`, link mở dùng một lần, phiên hết sau 12 giờ không dùng, chặn Host/Origin lạ, không bao giờ trả token về trình duyệt; nhật ký che token; `check_secrets.py` chặn thêm file `*.db` và bản sao lưu CSDL.
- Trang Hướng dẫn viết lại cho bản 2.0.
- Chạy thử từ mã nguồn (`scripts\chay_thu.bat`) luôn dùng thư mục dữ liệu và cổng khoá riêng, không đụng dữ liệu thật.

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

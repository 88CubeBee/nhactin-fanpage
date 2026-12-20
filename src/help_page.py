"""Trang Hướng dẫn (HTML, mở được khi không có mạng).

Một nội dung cho 3 chỗ: trang /huong-dan của giao diện web, nút Hướng dẫn (core.help_file) và file
HUONG_DAN.html đi kèm exe (scripts/export_help.py). Viết cho người không rành kỹ thuật, ngắn và tách bạch:
mỗi mục = 1 câu "để làm gì" + các bước đánh số (mỗi bước: việc cần làm in đậm + tối đa 1 dòng giải thích).
- tab Nhân viên: cài app, dùng hằng ngày, xử lý theo "Mục" mà app báo;
- tab Người quản lý: chuẩn bị Facebook + Zalo từ con số 0, có tên nút tiếng Anh trong ngoặc.
Các thẻ ">Mục N<" và id muc-1…muc-6, b1…b7 phải giữ nguyên: app chỉ người dùng tới đúng mục (core.HELP_*).
Quy tắc cho CSP chặt của /huong-dan (máy chủ băm 2 khối này): đúng MỘT khối style và MỘT khối script,
KHÔNG có thuộc tính style= hay onclick=… (chuyển tab, nhảy mục gắn bằng addEventListener trong script).
Link ra ngoài luôn mở tab mới để không mất trang hướng dẫn.
"""

HELP_HTML = r"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hướng dẫn – Nhắc tin Fanpage</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>
*{box-sizing:border-box}
body{font-family:"Segoe UI",Arial,sans-serif;margin:0;background:#f6f7f9;color:#1f2937;line-height:1.5;font-size:15px}
.wrap{max-width:760px;margin:0 auto;padding:20px 16px 80px}
h1{font-size:21px;margin:0 0 4px}
.sub{color:#6b7280;margin:0 0 14px;font-size:14px}
.start{background:#fff7ed;border:1px solid #fdba74;border-radius:10px;padding:10px 14px;margin-bottom:14px;font-size:14px}
.start ol{margin:4px 0 0}
.tabs{display:flex;gap:8px;margin-bottom:12px;position:sticky;top:0;background:#f6f7f9;padding:6px 0;z-index:1}
.tab{flex:1;padding:10px;border:2px solid #d1d5db;border-radius:10px;background:#fff;font-size:15px;
     font-weight:600;cursor:pointer;text-align:center;line-height:1.3;font-family:inherit;color:inherit}
.tab small{display:block;font-weight:400;color:#6b7280;font-size:12px}
.tab.on{border-color:#f97316;background:#fff7ed;color:#c2410c}
.panel{display:none}.panel.on{display:block}
.toc{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px}
.toc a{background:#fff;border:1px solid #e5e7eb;border-radius:16px;padding:4px 11px;font-size:13px;color:#374151;text-decoration:none}
.toc a:hover{border-color:#f97316;color:#c2410c}
h3{font-size:14px;margin:22px 0 8px;color:#6b7280;text-transform:uppercase;letter-spacing:.03em}
details{background:#fff;border:1px solid #e5e7eb;border-radius:10px;margin-bottom:8px}
summary{cursor:pointer;padding:11px 14px;font-weight:600;list-style:none}
summary::-webkit-details-marker{display:none}
summary:before{content:"▸ ";color:#f97316}
details[open] summary:before{content:"▾ "}
details[open] summary{border-bottom:1px solid #f1f5f9}
details>div{padding:8px 16px 12px}
.why{color:#4b5563;margin:2px 0 8px}
ol.st{counter-reset:s;list-style:none;padding:0;margin:6px 0}
ol.st>li{counter-increment:s;position:relative;padding:7px 0 7px 38px;margin:0;border-bottom:1px solid #f3f4f6}
ol.st>li:last-child{border-bottom:0}
ol.st>li:before{content:counter(s);position:absolute;left:0;top:7px;width:26px;height:26px;border-radius:50%;
     background:#f97316;color:#fff;text-align:center;font-weight:700;line-height:26px;font-size:13px}
.d{display:block;color:#6b7280;font-size:13.5px}
ul{margin:6px 0;padding-left:20px}li{margin:3px 0}
.need{background:#eff6ff;border-left:3px solid #3b82f6;padding:6px 10px;margin:4px 0 8px;font-size:14px}
.tip{color:#6b7280;font-size:13.5px;margin:8px 0 2px}
.tag{display:inline-block;background:#fee2e2;color:#b91c1c;border-radius:6px;padding:0 6px;
     font-size:12px;font-weight:700;margin-right:6px}
.step{display:inline-block;background:#f97316;color:#fff;border-radius:6px;padding:0 7px;
      font-size:12px;font-weight:700;margin-right:6px}
code{background:#f3f4f6;padding:1px 5px;border-radius:4px}
b.btn{background:#eef2ff;border:1px solid #c7d2fe;border-radius:4px;padding:0 4px;font-weight:600}
.en{color:#6b7280;font-size:13px}
.msg{font-family:Consolas,monospace;background:#f9fafb;border-left:3px solid #f97316;padding:6px 10px;
     white-space:pre;font-size:13px;margin:6px 0;overflow-x:auto}
.note{color:#6b7280;font-size:13px}
.warn{background:#fef2f2;border-left:3px solid #dc2626;padding:6px 10px;margin:8px 0;font-size:14px}
.ok{background:#f0fdf4;border-left:3px solid #16a34a;padding:6px 10px;margin:8px 0;font-size:14px}
table{border-collapse:collapse;width:100%;font-size:14px}
td{padding:5px 6px;border-bottom:1px solid #f3f4f6;vertical-align:top}td:first-child{white-space:nowrap;font-weight:600;width:1%}
.foot{text-align:center;margin-top:28px;border-top:1px solid #e5e7eb;padding-top:12px}
a{color:#c2410c}
.back{position:fixed;right:16px;bottom:16px;z-index:2;background:#c2410c;color:#fff;text-decoration:none;font-weight:600;
      padding:10px 16px;border-radius:24px;box-shadow:0 2px 8px rgba(0,0,0,.2)}
.back:hover{background:#9a3412}
[hidden]{display:none!important}
</style></head><body><div class="wrap">
<a class="back" id="back" href="/" hidden>← Về giao diện app</a>
<h1>🚩 Nhắc tin Fanpage – Hướng dẫn</h1>
<p class="sub">Fanpage còn tin chưa đọc → app nhắn Zalo nhắc mọi người trả lời khách. Chạy ngầm trên máy Windows, một máy theo dõi nhiều page.</p>
<div class="start">👉 <b>Lần đầu dùng?</b>
  <ol><li><b>Người quản lý</b> làm tab <a href="#ql-tong-quan" data-go="ql-tong-quan">Người quản lý</a> (1 lần, ~30 phút).</li>
      <li><b>Nhân viên</b> làm <a href="#cai-dat" data-go="cai-dat">Cài app lần đầu</a> (~10 phút).</li></ol>
  <span class="note">Đang dùng bản cũ? Xem <a href="#len-2" data-go="len-2">Lên bản mới</a> – không phải nhập lại gì.</span></div>
<div class="tabs">
  <button type="button" class="tab on" data-tab="nv" id="t-nv">👤 Nhân viên<small>cài app, dùng hằng ngày, xử lý lỗi</small></button>
  <button type="button" class="tab" data-tab="ql" id="t-ql">🔑 Người quản lý<small>chuẩn bị Facebook + Zalo (1 lần)</small></button>
</div>

<!-- ============================================================ NHÂN VIÊN -->
<div id="nv" class="panel on">
  <nav class="toc" aria-label="Mục lục">
    <a href="#cai-dat" data-go="cai-dat">📦 Cài app</a><a href="#mo-giao-dien" data-go="mo-giao-dien">🖥 Mở / thoát</a>
    <a href="#them-page" data-go="them-page">➕ Thêm page</a><a href="#muc-4" data-go="muc-4">👥 Nơi nhận</a>
    <a href="#doc-tin" data-go="doc-tin">🔔 Đọc tin nhắc</a><a href="#hay-hoi" data-go="hay-hoi">💬 Khách hay hỏi gì</a>
    <a href="#loi" data-go="loi">🛠 App báo lỗi</a>
  </nav>

  <h3>Bắt đầu</h3>
  <details id="cai-dat"><summary>📦 Cài app lần đầu (~10 phút)</summary><div>
    <div class="need"><b>Cần có từ quản lý:</b> Page Token của từng fanpage · Token bot Zalo.
      Chưa có → nhờ quản lý làm tab <a href="#ql-tong-quan" data-go="ql-tong-quan">Người quản lý</a>.</div>
    <ol class="st">
      <li><b>Tải về</b> file <code>NhacTinFanpage-…-windows.zip</code> ở <a href="https://github.com/88CubeBee/nhactin-fanpage/releases/latest" target="_blank" rel="noopener">trang tải bản mới nhất ↗</a>.</li>
      <li><b>Giải nén</b> file <code>NhacTinFanpage-…-windows.zip</code>: chuột phải → <b>Giải nén tất cả</b> <span class="en">(Extract All)</span>.
          <span class="d">Chép thư mục vào chỗ cố định (vd <code>Tài liệu</code>), đừng để ở Tải về.</span></li>
      <li><b>Mở app:</b> bấm đúp <code>NhacTinFanpage.exe</code>.
          <span class="d">Hiện “Windows protected your PC” → <b>More info</b> → <b>Run anyway</b>. Không phải virus.</span></li>
      <li><b>Cài đặt chung → Bot Zalo:</b> dán Token bot → <b class="btn">Lưu bot</b>.
          <span class="d">Mỗi chi nhánh một bot? Bấm <b class="btn">+ Thêm bot</b> cho từng bot.</span></li>
      <li><b>Cài đặt chung:</b> đặt <a href="#tram" data-go="tram">Tên hiển thị</a>, tick <b>Tự mở cùng Windows</b> → <b class="btn">Lưu</b>.</li>
      <li><b>Nơi nhận Zalo:</b> thêm chat riêng / nhóm Zalo (<a href="#muc-4" data-go="muc-4">cách làm</a>) → <b class="btn">Gửi thử</b>.</li>
      <li><b>Tổng quan → <b class="btn">+ Thêm page</b></b> cho từng fanpage (<a href="#them-page" data-go="them-page">cách làm</a>).</li>
      <li><b>Tắt chế độ ngủ:</b> Start → Settings → System → Power → <b>Sleep</b> (khi cắm điện) = <b>Never</b>.
          <span class="d">Máy ngủ thì app không nhắc được.</span></li>
    </ol>
    <div class="ok">✅ Xong. Mở máy là app tự chạy. Đóng trình duyệt app <b>vẫn</b> nhắc.</div>
  </div></details>

  <details id="mo-giao-dien"><summary>🖥 Mở giao diện và thoát app</summary><div>
    <p class="why">App nằm ở <b>icon lá cờ</b> góc phải dưới, cạnh đồng hồ (không thấy → bấm mũi tên <b>^</b>).</p>
    <table>
      <tr><td>Mở giao diện</td><td>Chuột phải icon → <b>Mở giao diện</b> (hoặc bấm đúp icon, hoặc mở lại file exe).</td></tr>
      <tr><td>Thoát hẳn</td><td>Chuột phải icon → <b>Thoát hẳn</b>, hoặc nút <b class="btn">Thoát app</b> cuối trang Cài đặt. App thôi nhắc, Zalo được báo.</td></tr>
      <tr><td>Màu icon</td><td>🟧 đang theo dõi · 🟥 có tin chưa đọc / lỗi · ⬜ không page nào bật.</td></tr>
    </table>
    <p class="tip">💡 Mở từ dấu trang (bookmark) sẽ bị báo “mở từ icon lá cờ”: để người khác không vào được.</p>
  </div></details>

  <h3>Dùng hằng ngày</h3>
  <details id="them-page"><summary>➕ Thêm page bằng token</summary><div>
    <ol class="st">
      <li><b>Tổng quan → <b class="btn">+ Thêm page</b></b>.</li>
      <li><b>Dán Page Token</b> → <b class="btn">Kiểm tra</b>. <span class="d">App tự hiện tên page, không cần Page ID.</span></li>
      <li><b>Tick nơi nhận</b> cho page này → <b class="btn">Thêm</b>.</li>
    </ol>
    <p class="tip">💡 Báo trục trặc (vd thiếu quyền)? Gửi nguyên câu đó cho quản lý.</p>
    <p class="tip">💡 Mỗi page có cài đặt riêng: bấm tên page → <b>Cài đặt</b> (nơi nhận, chu kỳ nhắc, giờ làm, mẫu tin, <b class="btn">Đổi token</b>).
      Page này lỗi thì page khác vẫn nhắc.</p>
  </div></details>

  <details id="noi-nhan"><summary>👥 Nơi nhận dùng chung</summary><div>
    <ul>
      <li>Danh sách nơi nhận (chat riêng, nhóm Zalo) <b>dùng chung</b> cho mọi page; ở mỗi page chỉ tick ai nhận.</li>
      <li>Bấm vào một nơi nhận để: xem nó nhận tin page nào, đổi tên, <b class="btn">Gửi thử</b>, xoá.</li>
      <li>Tin bật/tắt/thoát được <b>gộp</b> thành 1 tin; tin nhắc thì gửi riêng từng page.</li>
    </ul>
    <p class="tip">💡 Cách thêm nơi nhận: xem <a href="#muc-4" data-go="muc-4">Mục 4</a>.</p>
  </div></details>

  <details id="tram"><summary>🏷 Tên hiển thị cuối tin</summary><div>
    <p class="why"><b>Tên hiển thị</b> = dòng ký tên cuối tin bật/tắt/thoát (vd <i>Giám thị</i>, <i>Quầy 1</i>), để biết tin từ máy/người nào. Sửa ở <b>Cài đặt chung</b>.</p>
    <div class="msg">▶️ BẮT ĐẦU theo dõi
🔹 Shop ABC (mỗi 10 phút)
— Giám thị</div>
    <p class="tip">💡 Mẫu tin nhắc dùng được biến <code>{tram}</code>.</p>
  </div></details>

  <details id="doc-tin"><summary>🔔 Đọc tin nhắc trên Zalo</summary><div>
    <div class="msg">🚩 Shop ABC | 09:26 (Nhắc lần 2)
🔹 Khách chờ trả lời: 2
🔹 Lượt nhắn chưa đọc: 3
🔸 Chờ từ 09:16 (10 phút)</div>
    <table>
      <tr><td>Khách chờ</td><td>Số khách đang có tin chưa đọc.</td></tr>
      <tr><td>Lượt nhắn</td><td>Khách gõ nhiều tin liền nhau chỉ tính 1 lượt.</td></tr>
      <tr><td>Chờ từ</td><td>Giờ tin chưa đọc cũ nhất = khách đã chờ bao lâu.</td></tr>
    </table>
    <p class="tip">💡 Trả lời khách trên Messenger / Meta Business Suite → app tự báo ✅ và thôi nhắc.</p>
  </div></details>

  <details id="qua-0-gio"><summary>🌙 Tin tối qua chưa đọc (qua 0 giờ)</summary><div>
    <ul>
      <li>Khách nhắn 23 giờ, chưa ai đọc → sáng hôm sau app <b>vẫn nhắc</b>, ghi thêm <i>“(N khách từ tối qua)”</i>.</li>
      <li>Mặc định nhắc tới <b>10:00</b>; sau đó tin hôm trước thôi được nhắc.</li>
      <li>Đổi giờ / tắt: page → <b>Cài đặt page</b> → <b>Tin chưa đọc từ tối qua</b>.</li>
    </ul>
    <p class="tip">💡 Giờ làm bắt đầu muộn hơn giờ này thì tin tối qua sẽ không kịp nhắc – app báo đỏ khi lưu.</p>
  </div></details>

  <details id="hay-hoi"><summary>💬 Khách hay hỏi gì</summary><div>
    <p class="why">Đếm khách hỏi chuyện gì (đặt bàn, giá, giao hàng…) bằng bộ từ khoá ngay trên máy. Miễn phí.</p>
    <ul>
      <li><b>Page mới thêm tự bật.</b> Tắt/bật riêng từng page: page → <b>Khách hay hỏi gì</b> → công tắc. <span class="d">App chỉ đọc để đếm, không làm tin thành “đã xem” với khách.</span></li>
      <li>Mỗi đêm app đếm tin của <b>hôm trước</b>. Tin hôm nay có số sau 0 giờ đêm nay.</li>
      <li>Một khách hỏi giá 3 lần trong ngày vẫn tính <b>1 khách</b>.</li>
      <li>Sáng thứ Hai: Zalo nhận báo cáo 5 nhóm hỏi nhiều nhất tuần.</li>
      <li><b>Không lưu câu khách</b>, tên hay số điện thoại – chỉ lưu số đếm.</li>
    </ul>
    <p class="tip">💡 Sửa từ khoá ở trang <b>Từ khoá</b>: chọn nhóm bên trái → thêm / bấm × xoá cụm từ (xếp A–Z).
      Ô tìm không phân biệt có dấu hay không. Có mục <b>Sửa hàng loạt bằng Excel</b>. Từ khoá mới áp dụng cho tin về sau.</p>
  </div></details>

  <details id="len-2"><summary>🔄 Lên bản mới</summary><div>
    <p class="why">Có bản mới: <b>chấm nhỏ</b> cạnh mục <b>Cài đặt</b>, dòng phiên bản ghi “v… · có bản …”, Tổng quan có dòng “🆕 Có bản mới”. Zalo nhận 1 tin “🆕 CÓ BẢN MỚI”.</p>
    <ol class="st">
      <li><b>Cài đặt → Bản mới:</b> xem thay đổi của mọi bản mới hơn (mới nhất trên cùng).
          <span class="d">Muốn hỏi ngay: bấm <b class="btn">Kiểm tra bản mới</b>.</span></li>
      <li><b>Bấm <b class="btn">Tải và cài bản …</b></b> → <b class="btn">Tải và cài</b>.
          <span class="d">App tải từ GitHub, kiểm tra file, rồi tự tắt và mở lại bằng bản mới trong tab mới. Đóng tab cũ được.</span></li>
      <li><b>Xong.</b> <span class="d">Page, token, nơi nhận, cài đặt giữ nguyên. Zalo nhận 1 tin “🔄 CẬP NHẬT”.</span></li>
    </ol>
    <p class="tip">💡 App <b>không bao giờ</b> tự tải hay cài: chỉ khi bạn bấm nút.</p>
    <p><b>Tải tay</b> (app báo lỗi, app nằm trong <code>Program Files</code>, hoặc đang dùng bản 1.x / 2.0):</p>
    <ol class="st">
      <li><b>Tải bản mới</b> ở <a href="https://github.com/88CubeBee/nhactin-fanpage/releases/latest" target="_blank" rel="noopener">trang tải bản mới nhất ↗</a>. <span class="d">Tải file <code>…-windows.zip</code>, giải nén như lần cài đầu. Không cần tắt bản cũ trước.</span></li>
      <li><b>Mở exe bản mới.</b> <span class="d">Bản cũ đang chạy → app hỏi “Thay bằng bản mới” → bấm đồng ý. Thư mục bản cũ xoá được.</span></li>
    </ol>
    <p class="tip">💡 Dữ liệu cũ được sao lưu trước khi chuyển (bản 1.x: <code>config.v1-backup.json</code>; bản 2.0: <code>nhactin.db.bak-…</code>), quay lại bản cũ được.</p>
    <p class="tip">💡 Báo “Không chuyển được cài đặt cũ”: tắt app, mở lại; vẫn lỗi → gửi quản lý file nhật ký.</p>
  </div></details>

  <h3 id="loi">App báo lỗi kèm “Mục số mấy” → mở đúng mục</h3>
  <details id="muc-1"><summary><span class="tag">Mục 1</span>Token Facebook không còn dùng được</summary><div>
    <ol class="st">
      <li><b>Báo quản lý:</b> “token page … hỏng (Mục 1)”.</li>
      <li><b>Nhận token mới</b> → bấm tên page → <b>Cài đặt</b> → <b class="btn">Đổi token</b> → dán → lưu.</li>
    </ol></div></details>
  <details id="muc-2"><summary><span class="tag">Mục 2</span>Token còn thiếu quyền</summary><div>
    <ol class="st">
      <li><b>Gửi quản lý nguyên câu báo</b> (câu báo ghi tên quyền thiếu, vd <code>pages_messaging</code>).</li>
      <li><b>Quản lý</b> bật quyền ở <a href="#b3" data-go="b3">Bước 3</a>, tạo token mới ở Bước 4 (khi <b>Kết nối</b> để tick <b>mọi</b> quyền).</li>
      <li><b>Nhận token mới</b> → page → <b>Cài đặt page</b> → <b class="btn">Đổi token</b>.</li>
    </ol>
    <p class="tip">💡 Báo “token cá nhân” = dán nhầm token tài khoản; cần Page Token (nút <b>Tạo</b> cạnh tên page ở Bước 4).</p>
    <p class="tip">💡 Báo “chưa được cấp quyền với page này” (hay gặp khi thêm page thứ 2): bấm <b>Kết nối</b> lại ở <a href="#b4" data-go="b4">Bước 4</a>, tick <b>cả page mới</b> (giữ tick page cũ), bấm tới hết rồi bấm <b>Tạo</b> token lại.</p></div></details>
  <details id="muc-3"><summary><span class="tag">Mục 3</span>Token không thuộc page này</summary><div>
    <ul><li>Xin quản lý <b>đúng token của page đó</b> → <b class="btn">Đổi token</b>.</li>
        <li>Muốn theo dõi page khác → dùng <b class="btn">+ Thêm page</b>.</li></ul></div></details>
  <details id="muc-4"><summary><span class="tag">Mục 4</span>Zalo: không gửi được / thêm nơi nhận</summary><div>
    <p><b>Thêm nơi nhận</b> (chat riêng hoặc nhóm Zalo):</p>
    <ol class="st">
      <li><b>Nhóm Zalo:</b> thêm bot vào nhóm trước (<b>Thêm thành viên</b> → tìm tên bot). Chat riêng thì bỏ qua bước này.</li>
      <li><b>Nơi nhận Zalo</b> → ở nhóm của đúng bot → <b class="btn">Bắt đầu tìm</b>. <span class="d">App nghe bot đó 2 phút.</span></li>
      <li><b>Nhắn cho bot</b> trong 2 phút đó:
          <span class="d">Chat riêng: gõ <code>toi</code> rồi gửi.</span>
          <span class="d">Nhóm: gõ <code>@</code> → <b>chọn bot trong danh sách</b> (tên chuyển xanh) → gõ <code>nhom A</code> → gửi.</span></li>
      <li><b>Đặt tên</b> cho dòng hiện ra (vd <i>Nhóm Sale</i>) → <b class="btn">Thêm</b>.</li>
    </ol>
    <p><b>Không gửi được:</b></p>
    <ol class="st">
      <li><b>Xem nơi nhận thuộc bot nào</b> (tiêu đề nhóm ở trang Nơi nhận Zalo).</li>
      <li><b>Cài đặt chung → bot đó → <b class="btn">Kiểm tra</b></b>. Lỗi → <b class="btn">Đổi token</b>, dán lại (không thừa dấu cách).</li>
      <li><b><b class="btn">Gửi thử</b></b> lại. Vẫn lỗi → báo quản lý “Mục 4”.</li>
    </ol>
    <p class="tip">💡 Mỗi nơi nhận thuộc đúng bot đã tìm ra nó; một page gửi được tới nơi nhận của nhiều bot. Xoá bot chỉ được khi bot hết nơi nhận.</p>
    <p class="tip">💡 Quên nơi nhận là chỗ nào: bấm vào nó → <b class="btn">Gửi thử</b> → xem tin hiện ở đâu.</p></div></details>
  <details id="muc-5"><summary><span class="tag">Mục 5</span>Mất mạng</summary><div>
    Không cần làm gì. App tự thử lại sau 2 phút.</div></details>
  <details id="muc-6"><summary><span class="tag">Mục 6</span>Facebook tạm giới hạn</summary><div>
    Không cần làm gì, app tự kiểm tra thưa hơn rồi trở lại bình thường. Gặp thường xuyên → báo quản lý.</div></details>
  <p class="note">Vẫn không xử lý được: xem trang <b>Nhật ký</b>, hoặc gửi quản lý file <code>nhat_ky.txt</code>
  (phím <b>Windows + R</b> → gõ <code>%APPDATA%\NhacTinFanpage</code> → Enter). File nhật ký không chứa token.</p>
</div>

<!-- ============================================================ NGƯỜI QUẢN LÝ -->
<div id="ql" class="panel">
  <nav class="toc" aria-label="Các bước">
    <a href="#b1" data-go="b1">1 · Tài khoản dev</a><a href="#b2" data-go="b2">2 · Tạo ứng dụng</a>
    <a href="#b3" data-go="b3">3 · Bật quyền</a><a href="#b4" data-go="b4">4 · Page Token</a>
    <a href="#b5" data-go="b5">5 · Kiểm tra hạn</a><a href="#b6" data-go="b6">6 · Bot Zalo</a><a href="#b7" data-go="b7">7 · Giao nhân viên</a>
  </nav>

  <details id="ql-tong-quan" open><summary>🧭 Cần chuẩn bị gì</summary><div>
    <p class="why">Làm <b>1 lần</b>, ~30 phút, bằng tài khoản Facebook là <b>admin</b> của fanpage. Miễn phí, không cần lập trình.</p>
    <table>
      <tr><td>Page Token</td><td>Mỗi fanpage 1 cái, chuỗi dài bắt đầu <code>EAA…</code>. Như <b>chìa khoá</b> để app đếm tin chưa đọc. Giữ bí mật.</td></tr>
      <tr><td>Token bot Zalo</td><td>Để app gửi tin lên Zalo qua một bot. Nhiều chi nhánh → mỗi chi nhánh 1 bot cho khỏi lẫn nơi nhận.</td></tr>
    </table>
    <div class="warn"><b>Đừng nhầm:</b> “ứng dụng Meta” tạo ở Bước 1–4 chỉ là hồ sơ để Facebook cấp token, <b>không phải</b> app Nhắc tin Fanpage.</div>
    <p class="note">Tên nút tiếng Anh ghi trong ngoặc <span class="en">(như thế này)</span>. Link mở tab mới.</p>
  </div></details>

  <details id="b1"><summary><span class="step">Bước 1</span>Đăng ký tài khoản nhà phát triển (lần đầu)</summary><div><ol class="st">
    <li><b>Mở</b> <a href="https://developers.facebook.com/" target="_blank" rel="noopener">developers.facebook.com ↗</a>, đăng nhập bằng tài khoản admin page.</li>
    <li><b>Bấm Bắt đầu</b> <span class="en">(Get Started)</span> → đồng ý điều khoản, xác minh SĐT/email, chọn vai trò bất kỳ → <b>Hoàn tất</b>.
        <span class="d">Thấy <i>Ứng dụng của tôi</i> <span class="en">(My Apps)</span> thay vì <i>Bắt đầu</i> = đã đăng ký rồi → sang Bước 2.</span></li>
  </ol><p class="tip">💡 Lỗi “Sorry, something went wrong”: thử lại trong cửa sổ ẩn danh (Ctrl + Shift + N).</p></div></details>

  <details id="b2"><summary><span class="step">Bước 2</span>Tạo “ứng dụng Meta”</summary><div><ol class="st">
    <li><b>Mở</b> <a href="https://developers.facebook.com/apps/" target="_blank" rel="noopener">developers.facebook.com/apps ↗</a> → <b>Tạo ứng dụng</b> <span class="en">(Create App)</span>.</li>
    <li><b>Tên ứng dụng:</b> bất kỳ, vd <code>Nhac tin Shop ABC</code> → <b>Tiếp</b> <span class="en">(Next)</span>.</li>
    <li><b>Trường hợp sử dụng</b> <span class="en">(Use cases)</span>: lọc <b>Nhắn tin doanh nghiệp</b> <span class="en">(Business messaging)</span> →
        chọn <b>Tương tác với khách hàng trên Messenger from Meta</b> <span class="en">(Engage with customers on Messenger from Meta)</span> → <b>Tiếp</b>.</li>
    <li><b>Doanh nghiệp:</b> chọn <b>Tôi chưa muốn kết nối hồ sơ doanh nghiệp</b> <span class="en">(I don’t want to connect a business portfolio yet)</span> → <b>Tiếp</b>.</li>
    <li><b>Bấm Tiếp</b> tới cuối → <b>Tạo ứng dụng</b> <span class="en">(Create app)</span>. <span class="d">Có thể bị hỏi lại mật khẩu.</span></li>
  </ol><p class="tip">💡 Quay lại ứng dụng sau này: mở developers.facebook.com/apps → bấm tên ứng dụng. Không cần gửi xét duyệt (App Review).</p></div></details>

  <details id="b3"><summary><span class="step">Bước 3</span>Bật quyền cho ứng dụng</summary><div><ol class="st">
    <li><b>Menu trái → Trường hợp sử dụng</b> <span class="en">(Use cases)</span> → <b>Tùy chỉnh</b> <span class="en">(Customize)</span> ở dòng Messenger.</li>
    <li><b>Quyền và tính năng</b> <span class="en">(Permissions and features)</span>: mỗi quyền dưới đây phải ghi <b>Sẵn sàng thử nghiệm</b>
        <span class="en">(Ready for testing)</span>; chưa có thì bấm <b>Thêm</b> <span class="en">(Add)</span>.
      <span class="d"><code>pages_messaging</code> · <code>pages_read_engagement</code> · <code>pages_manage_metadata</code> · <code>pages_show_list</code></span></li>
  </ol><p class="tip">💡 Thêm quyền sau → phải làm lại Bước 4 để token mới có quyền đó.</p></div></details>

  <details id="b4"><summary><span class="step">Bước 4</span>Lấy Page Token</summary><div><ol class="st">
    <li><b>Tùy chỉnh Messenger → Cài đặt API Messenger</b> <span class="en">(Messenger API Settings)</span>. <span class="d">Bỏ qua mục Webhook.</span></li>
    <li><b>Mục 2. Tạo mã truy cập</b> <span class="en">(Generate access tokens)</span> → <b>Kết nối</b> <span class="en">(Connect)</span> →
        <b>áp dụng cho riêng Trang hiện tại</b> <span class="en">(Opt in current Pages only)</span> → tick các fanpage → <b>Lưu</b>.</li>
    <li><b>Bấm Tạo</b> <span class="en">(Generate)</span> cạnh từng page → tick xác nhận → <b>Sao chép</b> <span class="en">(Copy)</span>.</li>
  </ol><div class="warn">Token <b>chỉ hiện 1 lần</b>: dán ngay vào app hoặc Notepad. Lỡ mất → bấm <b>Tạo</b> lại.</div></div></details>

  <details id="b5"><summary><span class="step">Bước 5</span>Kiểm tra token không hết hạn</summary><div><ol class="st">
    <li><b>Mở</b> <a href="https://developers.facebook.com/tools/debug/accesstoken/" target="_blank" rel="noopener">Trình gỡ lỗi mã truy cập ↗</a>
        <span class="en">(Access Token Debugger)</span> → dán token → <b>Gỡ lỗi</b> <span class="en">(Debug)</span>.</li>
    <li><b>Hết hạn</b> <span class="en">(Expires)</span> phải là <b>Không bao giờ</b> <span class="en">(Never)</span>.
        <span class="d">Ra ngày giờ cụ thể → làm lại Bước 4.</span></li>
  </ol><p class="tip">💡 Token hỏng khi: đổi mật khẩu Facebook, mất quyền admin page, gỡ ứng dụng khỏi page → app báo “Mục 1”.</p></div></details>

  <details id="b6"><summary><span class="step">Bước 6</span>Tạo bot Zalo, lấy Token bot</summary><div><ol class="st">
    <li><b>Mở Zalo</b> → tìm <b>Zalo Bot Creator</b> (hoặc <a href="https://bot.zapps.me" target="_blank" rel="noopener">bot.zapps.me ↗</a>).</li>
    <li><b>Tạo bot</b> → đặt tên (vd <i>Nhắc tin Shop ABC</i>) → làm theo màn hình.</li>
    <li><b>Sao chép Token bot</b> Zalo gửi về (dạng <code>123456789:AbC…</code>).</li>
    <li><b>Nhận trong nhóm?</b> Thêm bot vào nhóm Zalo đó.</li>
  </ol><p class="tip">💡 Nên dùng bot riêng cho app. Bot dùng chung với hệ thống khác có thể làm <b>Bắt đầu tìm</b> không thấy gì.</p></div></details>

  <details id="b7"><summary><span class="step">Bước 7</span>Giao cho nhân viên</summary><div>
    <ol class="st">
      <li><b>Đưa:</b> file zip của app + Page Token từng page + Token bot Zalo.</li>
      <li><b>Nhân viên</b> làm theo <a href="#cai-dat" data-go="cai-dat">Cài app lần đầu</a>.</li>
    </ol>
    <div class="warn">Gửi token qua tin nhắn riêng, <b>không</b> đăng vào nhóm chung hay ảnh chụp màn hình.<br>
    <b>Lộ Page Token:</b> đổi mật khẩu Facebook rồi làm lại Bước 4. <b>Lộ Token bot:</b> tạo lại token trong Zalo Bot Creator.</div>
  </div></details>

  <h3>Nhân viên báo “Mục số mấy” → quản lý làm gì</h3>
  <table>
    <tr><td>Mục 1</td><td>Token hỏng → làm lại <a href="#b4" data-go="b4">Bước 4</a>, đưa token mới.</td></tr>
    <tr><td>Mục 2</td><td>Thiếu quyền → kiểm tra <a href="#b3" data-go="b3">Bước 3</a>, rồi làm lại Bước 4.</td></tr>
    <tr><td>Mục 3</td><td>Token sai page → lấy lại đúng token ở <a href="#b4" data-go="b4">Bước 4</a>.</td></tr>
    <tr><td>Mục 4</td><td>Zalo → kiểm tra Token bot (<a href="#b6" data-go="b6">Bước 6</a>); bot phải còn trong nhóm.</td></tr>
  </table>
  <p class="note">Token chỉ quản lý tạo và đưa; app không tự tạo hay đổi. Token lưu riêng trên từng máy (<code>%APPDATA%\NhacTinFanpage</code>), không bao giờ hiện lại trên giao diện.</p>
</div>
<p class="note foot">
Nhắc tin Fanpage – miễn phí, mã nguồn mở (giấy phép MIT).<br>
Tác giả: <b>Bảo</b> · <a href="mailto:quocbaoit0808@gmail.com">quocbaoit0808@gmail.com</a> ·
<a href="https://github.com/88CubeBee/nhactin-fanpage" target="_blank" rel="noopener">GitHub ↗</a> ·
<a href="https://github.com/88CubeBee/nhactin-fanpage/releases" target="_blank" rel="noopener">Các bản phát hành ↗</a></p>
</div>
<script>
(function () {
  function show(id) {
    document.querySelectorAll('.panel').forEach(function (p) { p.classList.toggle('on', p.id === id); });
    document.querySelectorAll('.tab').forEach(function (b) { b.classList.toggle('on', b.id === 't-' + id); });
  }
  function go(id) {  /* nhảy tới 1 mục (kể cả ở tab kia) và mở nó ra */
    var el = document.getElementById(id);
    if (!el) { return; }
    var panel = el.closest('.panel');
    if (panel) { show(panel.id); }
    if (el.tagName === 'DETAILS') { el.open = true; }
    el.scrollIntoView({behavior: 'smooth', block: 'start'});
  }
  document.querySelectorAll('.tab').forEach(function (b) {
    b.addEventListener('click', function () { show(b.getAttribute('data-tab')); });
  });
  document.querySelectorAll('a[data-go]').forEach(function (a) {
    a.addEventListener('click', function (e) { e.preventDefault(); go(a.getAttribute('data-go')); });
  });
  /* Mở từ app đang chạy (http://127.0.0.1…) thì hiện nút quay về; file HUONG_DAN.html mở riêng thì ẩn. */
  if (/^https?:$/.test(location.protocol)) { document.getElementById('back').hidden = false; }
  if (location.hash.length > 1) { go(decodeURIComponent(location.hash.slice(1))); }
})();
</script>
</body></html>
"""

"""Trang Hướng dẫn (HTML, mở được khi không có mạng).

Cùng một nội dung cho nút Hướng dẫn trong app (core.help_file) và file HUONG_DAN.html đi kèm exe
(scripts/export_help.py). Viết cho người không rành kỹ thuật:
- tab Nhân viên: cài app lần đầu, dùng hằng ngày, xử lý theo "Mục" mà app báo;
- tab Người quản lý: chuẩn bị Facebook + Zalo từ con số 0, từng bước, có tên nút tiếng Anh trong ngoặc.
Các thẻ ">Mục N<" phải giữ nguyên: app chỉ người dùng tới đúng mục khi báo lỗi (core.HELP_*).
Link ra ngoài luôn mở tab mới để không mất trang hướng dẫn.
"""

HELP_HTML = r"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hướng dẫn – Nhắc tin Fanpage</title>
<style>
*{box-sizing:border-box}
body{font-family:"Segoe UI",Arial,sans-serif;margin:0;background:#f6f7f9;color:#1f2937;line-height:1.55}
.wrap{max-width:760px;margin:0 auto;padding:20px 16px 48px}
h1{font-size:21px;margin:0 0 4px}
.sub{color:#6b7280;margin:0 0 14px;font-size:14px}
.start{background:#fff7ed;border:1px solid #fdba74;border-radius:10px;padding:10px 14px;margin-bottom:14px;font-size:14px}
.tabs{display:flex;gap:8px;margin-bottom:16px;position:sticky;top:0;background:#f6f7f9;padding:6px 0;z-index:1}
.tab{flex:1;padding:10px;border:2px solid #d1d5db;border-radius:10px;background:#fff;font-size:15px;
     font-weight:600;cursor:pointer;text-align:center;line-height:1.3}
.tab small{display:block;font-weight:400;color:#6b7280;font-size:12px}
.tab.on{border-color:#f97316;background:#fff7ed;color:#c2410c}
.panel{display:none}.panel.on{display:block}
.card{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:12px 16px;margin-bottom:12px}
.card h2{font-size:16px;margin:0 0 6px}
h3{font-size:15px;margin:22px 0 8px;color:#374151}
details{background:#fff;border:1px solid #e5e7eb;border-radius:10px;margin-bottom:8px}
summary{cursor:pointer;padding:11px 14px;font-weight:600;list-style:none}
summary::-webkit-details-marker{display:none}
summary:before{content:"▸ ";color:#f97316}
details[open] summary:before{content:"▾ "}
details>div{padding:0 16px 12px 30px}
.tag{display:inline-block;background:#fee2e2;color:#b91c1c;border-radius:6px;padding:0 6px;
     font-size:12px;font-weight:700;margin-right:6px}
.step{display:inline-block;background:#f97316;color:#fff;border-radius:6px;padding:0 7px;
      font-size:12px;font-weight:700;margin-right:6px}
code{background:#f3f4f6;padding:1px 5px;border-radius:4px}
b.btn{background:#eef2ff;border:1px solid #c7d2fe;border-radius:4px;padding:0 4px;font-weight:600}
.en{color:#6b7280;font-size:13px}
ol,ul{margin:6px 0;padding-left:22px}li{margin:4px 0}
.msg{font-family:Consolas,monospace;background:#f9fafb;border-left:3px solid #f97316;padding:6px 10px;
     white-space:pre;font-size:13px;margin:6px 0;overflow-x:auto}
.note{color:#6b7280;font-size:13px}
.warn{background:#fef2f2;border-left:3px solid #dc2626;padding:6px 10px;margin:8px 0;font-size:14px}
.ok{background:#f0fdf4;border-left:3px solid #16a34a;padding:6px 10px;margin:8px 0;font-size:14px}
a{color:#c2410c}
dl{margin:6px 0}dt{font-weight:700;margin-top:6px}dd{margin:0 0 4px 16px}
</style></head><body><div class="wrap">
<h1>🚩 Nhắc tin Fanpage – Hướng dẫn</h1>
<p class="sub">App nhỏ trên máy tính Windows: khi fanpage Facebook còn tin nhắn chưa đọc, app nhắn lên Zalo để nhắc mọi người trả lời khách.</p>
<div class="start">👉 <b>Lần đầu dùng?</b> Người quản lý page làm theo tab <b>Người quản lý</b> trước (làm 1 lần, khoảng 30 phút).
Sau đó cài app trên máy nhân viên theo tab <b>Nhân viên → Cài app lần đầu</b>.</div>
<div class="tabs">
  <button class="tab on" onclick="show('nv')" id="t-nv">👤 Nhân viên<small>cài app, dùng hằng ngày, xử lý lỗi</small></button>
  <button class="tab" onclick="show('ql')" id="t-ql">🔑 Người quản lý<small>chuẩn bị Facebook + Zalo (1 lần)</small></button>
</div>

<!-- ============================================================ NHÂN VIÊN -->
<div id="nv" class="panel on">

  <details id="cai-dat"><summary>📦 Cài app lần đầu trên máy (khoảng 10 phút)</summary><div>
    <p>Cần có sẵn từ người quản lý: <b>Page ID</b>, <b>Page Token</b>, <b>Token bot Zalo</b> và <b>tên bot Zalo</b>.
    Chưa có thì nhờ quản lý làm tab <a href="#" onclick="return go('ql-tong-quan')">Người quản lý</a> trước.</p>
    <ol>
      <li><b>Giải nén:</b> bấm chuột phải vào file <code>NhacTinFanpage-…-windows.zip</code> vừa tải →
          <b>Giải nén tất cả</b> <span class="en">(Extract All)</span> → <b>Giải nén</b> <span class="en">(Extract)</span>.
          Mở thư mục <code>NhacTinFanpage</code> vừa tạo: bên trong có <code>NhacTinFanpage.exe</code> và file hướng dẫn này.
          <br><span class="note">Nên chép cả thư mục này vào chỗ cố định (ví dụ <code>Tài liệu</code>), đừng để trong thư mục Tải về rồi lỡ xoá.</span></li>
      <li><b>Mở app:</b> bấm đúp <code>NhacTinFanpage.exe</code>.
          Nếu hiện khung xanh <i>“Windows protected your PC”</i>: bấm <b>More info</b> → <b>Run anyway</b>
          (app chưa mua chữ ký số nên Windows cảnh báo, không phải virus).</li>
      <li><b>Điền Facebook:</b> dán <b>Page ID</b> và <b>Page Token</b> vào 2 ô đầu → bấm <b class="btn">Kiểm tra</b>.
          Hiện <i>“✔ … khớp nhau, dùng được”</i> kèm tên fanpage là đúng.</li>
      <li><b>Điền Zalo:</b> dán <b>Token bot Zalo</b>. Rồi thêm nơi nhận tin nhắc (chat riêng của bạn, nhóm Zalo của shop…)
          theo <a href="#" onclick="return go('muc-4')">Mục 4 → Thêm nơi nhận</a>.</li>
      <li>Bấm <b class="btn">Lưu cài đặt</b> → <b class="btn">Gửi thử Zalo</b>. Mỗi nơi nhận phải thấy 1 tin <i>“🧪 Tin thử”</i>.</li>
      <li>Tick 2 ô <b>Tự mở app khi khởi động Windows</b> và <b>Tự BẬT theo dõi khi mở app</b> → bấm <b class="btn">BẬT theo dõi</b>.</li>
      <li><b>Để máy không tự ngủ</b> trong giờ làm: <b>Start</b> → <b>Settings</b> (Cài đặt) → <b>System</b> → <b>Power</b>
          → mục <b>Sleep</b> khi cắm điện chọn <b>Never</b>. Máy ngủ thì app không nhắc được.</li>
    </ol>
    <div class="ok">Xong. Từ giờ mở máy là app tự chạy, không cần làm gì thêm.</div>
  </div></details>

  <div class="card"><h2>Mỗi ngày</h2>
    Không cần làm gì: mở máy là app tự chạy, nằm ở <b>icon lá cờ</b> góc phải dưới màn hình, cạnh đồng hồ
    (không thấy thì bấm mũi tên <b>^</b> ở đó).<br>
    🟧 đang theo dõi · 🟥 có tin chưa đọc · ⬜ đang tắt. Bấm vào icon để mở cửa sổ app.
    <br><span class="note">Bấm dấu X trên cửa sổ → chọn <b>Thu nhỏ</b> thì app vẫn chạy ngầm và vẫn nhắc.</span>
  </div>
  <div class="card"><h2>Đọc tin nhắc trên Zalo</h2>
    <div class="msg">🚩 Shop ABC | 09:26 (Nhắc lần 2)
🔹 Khách chờ trả lời: 2
🔹 Lượt nhắn chưa đọc: 3
🔸 Chờ từ 09:16 (10 phút)</div>
    <ul>
      <li><b>Khách chờ trả lời:</b> số khách đang có tin chưa đọc.</li>
      <li><b>Lượt nhắn:</b> khách gõ nhiều tin liền nhau trong 15 phút chỉ tính 1 lượt.</li>
      <li><b>Chờ từ:</b> giờ của tin chưa đọc cũ nhất, tức khách đã chờ bao lâu.</li>
    </ul>
    Mở Messenger/Meta Business Suite trả lời khách → app tự báo ✅ và thôi nhắc.
  </div>

  <h3>App báo lỗi kèm “Mục số mấy” → mở đúng mục đó</h3>
  <details id="muc-1"><summary><span class="tag">Mục 1</span>Token Facebook không còn dùng được</summary><div>
    Báo quản lý: <i>“token Facebook hỏng (Mục 1)”</i>. Nhận token mới → dán vào ô <b>Page Token</b>
    → <b class="btn">Kiểm tra</b> → <b class="btn">Lưu cài đặt</b>.
    <br><span class="note">Quản lý xem cách tạo token mới ở tab Người quản lý → Bước 4.</span></div></details>
  <details id="muc-2"><summary><span class="tag">Mục 2</span>Token còn thiếu quyền</summary><div>
    Báo quản lý: <i>“token thiếu quyền (Mục 2)”</i>. Nhận token mới → dán vào ô <b>Page Token</b>
    → <b class="btn">Kiểm tra</b> → <b class="btn">Lưu cài đặt</b>.</div></details>
  <details id="muc-3"><summary><span class="tag">Mục 3</span>Page ID không đúng</summary><div>
    Xem lại ô <b>Page ID</b>: chỉ gồm chữ số, đủ số, không thừa dấu cách. Vẫn sai → báo quản lý <i>“Mục 3”</i>.</div></details>
  <details id="muc-4"><summary><span class="tag">Mục 4</span>Zalo: không gửi được / thêm nơi nhận</summary><div>
    <b>Không gửi được:</b> bấm <b class="btn">Hiện</b> cạnh ô Token bot Zalo, xem có thừa dấu cách không → sửa →
    <b class="btn">Gửi thử Zalo</b>. Vẫn lỗi → báo quản lý <i>“Mục 4”</i>.<br><br>
    <b>Thêm nơi nhận</b> (chat riêng với bot, hoặc một nhóm Zalo):
    <ol>
      <li>Muốn nhận trong nhóm: thêm bot vào nhóm trước (trong nhóm → <b>Thêm thành viên</b> → tìm tên bot).</li>
      <li>Trong app bấm <b class="btn">Lấy ID…</b>. App nghe trong 2 phút.</li>
      <li>Trong 2 phút đó, nhắn cho bot từ mỗi nơi muốn nhận:
        <ul><li>Chat riêng: mở chat với bot, gõ <code>toi</code> rồi gửi.</li>
            <li>Trong nhóm: gõ <code>@</code> → <b>chọn bot trong danh sách hiện ra</b> (tên bot chuyển xanh) → gõ tiếp
                <code>nhom A</code> rồi gửi. Gõ tay chữ “@TênBot” mà không chọn từ danh sách thì bot không nhận được.</li></ul></li>
      <li>Mỗi nơi hiện thành 1 dòng. Sửa ô <b>Đặt tên</b> cho dễ nhớ (ví dụ <i>Nhóm Sale</i>) → tick → <b class="btn">Thêm nơi đã tick</b>. Tên được lưu ngay.</li>
    </ol>
    <b>Quên ID là nơi nào:</b> chọn dòng đó → <b class="btn">Gửi thử</b> → xem tin hiện ở đâu → <b class="btn">Đổi tên</b>.<br>
    <b>Đã có sẵn Chat ID</b> (quản lý đưa): bấm <b class="btn">Thêm tay…</b>.</div></details>
  <details id="muc-5"><summary><span class="tag">Mục 5</span>Mất mạng</summary><div>
    Không cần làm gì. App tự thử lại sau 2 phút.</div></details>
  <details id="muc-6"><summary><span class="tag">Mục 6</span>Facebook tạm giới hạn</summary><div>
    Không cần làm gì, app tự kiểm tra thưa hơn rồi trở lại bình thường. Gặp thường xuyên → báo quản lý.</div></details>
  <p class="note">Vẫn không xử lý được: gửi quản lý file <code>nhat_ky.txt</code>. Cách mở: bấm phím <b>Windows + R</b>,
  gõ <code>%APPDATA%\NhacTinFanpage</code> rồi Enter. File nhật ký không chứa token.</p>
</div>

<!-- ============================================================ NGƯỜI QUẢN LÝ -->
<div id="ql" class="panel">

  <details id="ql-tong-quan" open><summary>🧭 Tổng quan: cần chuẩn bị gì</summary><div>
    <p>Làm <b>1 lần</b> trên máy tính, khoảng 30 phút, bằng tài khoản Facebook đang là <b>quản trị viên (admin)</b> của fanpage.
    Miễn phí, không cần biết lập trình. Kết quả là 3 thông tin để dán vào app:</p>
    <dl>
      <dt>Page ID</dt><dd>Dãy số định danh fanpage (ví dụ <code>1234567890123456</code>).</dd>
      <dt>Page Token</dt><dd>Một chuỗi ký tự rất dài, bắt đầu bằng <code>EAA…</code>. Nó như <b>chìa khoá</b> cho phép app
        <b>đếm</b> tin chưa đọc của page (app không đọc nội dung tin). Giữ bí mật như mật khẩu.</dd>
      <dt>Token bot Zalo</dt><dd>Chuỗi ký tự để app gửi tin nhắc lên Zalo thông qua một “bot” (tài khoản Zalo tự động). Cũng giữ bí mật.</dd>
    </dl>
    <div class="warn"><b>Đừng nhầm:</b> ở Bước 1–4 bạn sẽ tạo một <b>“ứng dụng Meta”</b> trên trang dành cho nhà phát triển của Facebook.
    Đó chỉ là một hồ sơ để Facebook cấp Page Token, <b>không phải</b> app Nhắc tin Fanpage, và bạn không phải viết gì cả.</div>
    <p class="note">Trang của Facebook có thể hiện tiếng Việt hoặc tiếng Anh; tên tiếng Anh của nút ghi trong ngoặc <span class="en">(như thế này)</span>.
    Các link bên dưới mở ra tab mới, trang hướng dẫn này vẫn giữ nguyên.</p>
  </div></details>

  <details id="b1"><summary><span class="step">Bước 1</span>Đăng ký tài khoản nhà phát triển Facebook (chỉ lần đầu)</summary><div><ol>
    <li>Mở <a href="https://developers.facebook.com/" target="_blank" rel="noopener">developers.facebook.com ↗</a>,
        đăng nhập Facebook bằng tài khoản admin của page.</li>
    <li>Bấm <b>Bắt đầu</b> <span class="en">(Get Started)</span> góc trên bên phải → làm theo các bước: đồng ý điều khoản,
        xác minh số điện thoại hoặc email, chọn vai trò bất kỳ (ví dụ <i>Nhà phát triển</i>) → <b>Hoàn tất</b>.</li>
    <li>Không thấy nút <i>Bắt đầu</i> mà thấy <i>Ứng dụng của tôi</i> <span class="en">(My Apps)</span> là bạn đã đăng ký rồi → sang Bước 2.</li>
  </ol><span class="note">Gặp lỗi <i>“Sorry, something went wrong”</i>: thử lại trong cửa sổ ẩn danh (Ctrl + Shift + N).</span></div></details>

  <details id="b2"><summary><span class="step">Bước 2</span>Tạo “ứng dụng Meta”</summary><div><ol>
    <li>Mở <a href="https://developers.facebook.com/apps/" target="_blank" rel="noopener">developers.facebook.com/apps ↗</a>
        → bấm <b>Tạo ứng dụng</b> <span class="en">(Create App)</span>.</li>
    <li><b>Tên ứng dụng:</b> gõ tên bất kỳ, ví dụ <code>Nhac tin Shop ABC</code>; email liên hệ để sẵn → <b>Tiếp</b> <span class="en">(Next)</span>.</li>
    <li><b>Trường hợp sử dụng</b> <span class="en">(Use cases)</span>: ở bộ lọc bên trái chọn <b>Nhắn tin doanh nghiệp</b>
        <span class="en">(Business messaging)</span> → chọn <b>Tương tác với khách hàng trên Messenger from Meta</b>
        <span class="en">(Engage with customers on Messenger from Meta)</span> → <b>Tiếp</b>.</li>
    <li><b>Doanh nghiệp</b> <span class="en">(Business)</span>: chọn <b>Tôi chưa muốn kết nối hồ sơ doanh nghiệp</b>
        <span class="en">(I don’t want to connect a business portfolio yet)</span> → <b>Tiếp</b>.</li>
    <li>Các màn hình còn lại cứ bấm <b>Tiếp</b> → cuối cùng <b>Tạo ứng dụng</b> <span class="en">(Create app)</span>.
        Facebook có thể hỏi lại mật khẩu.</li>
  </ol><span class="note">Lần sau muốn quay lại ứng dụng này (ví dụ để tạo token mới): mở
  <a href="https://developers.facebook.com/apps/" target="_blank" rel="noopener">developers.facebook.com/apps ↗</a> → bấm vào tên ứng dụng.
  Không cần gửi Facebook xét duyệt (App Review) vì chỉ dùng cho page của chính bạn.</span></div></details>

  <details id="b3"><summary><span class="step">Bước 3</span>Bật đủ 4 quyền cho ứng dụng</summary><div><ol>
    <li>Trong trang ứng dụng vừa tạo, menu bên trái → <b>Trường hợp sử dụng</b> <span class="en">(Use cases)</span>
        → bấm <b>Tùy chỉnh</b> <span class="en">(Customize)</span> ở dòng Messenger.</li>
    <li>Chọn <b>Quyền và tính năng</b> <span class="en">(Permissions and features)</span>. Tìm 4 quyền dưới đây,
        mỗi quyền phải ghi <b>Sẵn sàng thử nghiệm</b> <span class="en">(Ready for testing)</span>; quyền nào chưa có thì bấm <b>Thêm</b> <span class="en">(Add)</span>:
      <ul><li><code>pages_messaging</code></li><li><code>pages_read_engagement</code></li>
          <li><code>pages_manage_metadata</code></li><li><code>pages_show_list</code></li></ul></li>
  </ol><span class="note">Quyền thêm sau chỉ có trong token <b>tạo sau đó</b>: thêm quyền xong thì làm lại Bước 4 để lấy token mới.</span></div></details>

  <details id="b4"><summary><span class="step">Bước 4</span>Lấy Page ID và Page Token</summary><div><ol>
    <li>Vẫn trong phần <b>Tùy chỉnh</b> của Messenger → chọn <b>Cài đặt API Messenger</b> <span class="en">(Messenger API Settings)</span>.
        Bỏ qua mục <i>Webhook</i> (không cần).</li>
    <li>Ở mục <b>2. Tạo mã truy cập</b> <span class="en">(Generate access tokens)</span> → bấm <b>Kết nối</b> <span class="en">(Connect)</span>
        → chọn <b>áp dụng cho riêng Trang hiện tại</b> <span class="en">(Opt in current Pages only)</span> → tick đúng fanpage của bạn → <b>Tiếp tục</b> / <b>Lưu</b>.</li>
    <li>Fanpage hiện trong bảng. <b>Dãy số dưới tên page chính là Page ID</b> → sao chép lại.
        <br><span class="note">Không dùng số trên đường link <code>facebook.com/profile.php?id=…</code>, đó là số khác.</span></li>
    <li>Bấm <b>Tạo</b> <span class="en">(Generate)</span> cạnh page → tick ô xác nhận → bấm <b>Sao chép</b> <span class="en">(Copy)</span>.
        Đây là <b>Page Token</b>.</li>
  </ol><div class="warn">Token <b>chỉ hiện 1 lần</b>. Dán ngay vào app (ô <b>Page Token</b>) hoặc tạm vào Notepad.
  Lỡ đóng mất thì bấm <b>Tạo</b> lại để lấy token mới.</div></div></details>

  <details id="b5"><summary><span class="step">Bước 5</span>Kiểm tra token không hết hạn</summary><div><ol>
    <li>Mở <a href="https://developers.facebook.com/tools/debug/accesstoken/" target="_blank" rel="noopener">Trình gỡ lỗi mã truy cập ↗</a>
        <span class="en">(Access Token Debugger)</span>.</li>
    <li>Dán Page Token vào ô → bấm <b>Gỡ lỗi</b> <span class="en">(Debug)</span>.</li>
    <li>Dòng <b>Hết hạn</b> <span class="en">(Expires)</span> phải là <b>Không bao giờ</b> <span class="en">(Never)</span>.
        Nếu ra một ngày giờ cụ thể: làm lại Bước 4 (bấm <b>Tạo</b> ở bảng page, không dùng token từ chỗ khác).</li>
  </ol><span class="note">Token sẽ hỏng nếu bạn <b>đổi mật khẩu Facebook</b>, <b>mất quyền admin page</b> hoặc gỡ ứng dụng khỏi page.
  Khi đó app báo Zalo “Mục 1” → làm lại Bước 4 và đưa token mới cho nhân viên.</span></div></details>

  <details id="b6"><summary><span class="step">Bước 6</span>Tạo bot Zalo, lấy Token bot</summary><div><ol>
    <li>Trên điện thoại, mở Zalo → ô tìm kiếm gõ <b>Zalo Bot Creator</b> → mở tài khoản đó
        (hoặc mở <a href="https://bot.zapps.me" target="_blank" rel="noopener">bot.zapps.me ↗</a> trên máy tính).</li>
    <li>Chọn <b>Tạo bot</b> → đặt tên bot (ví dụ <i>Nhắc tin Shop ABC</i>) → làm theo hướng dẫn trên màn hình.</li>
    <li>Tạo xong, Zalo gửi cho bạn <b>Token bot</b> (chuỗi dạng <code>123456789:AbC…</code>) → sao chép.</li>
    <li>Muốn nhận tin nhắc trong nhóm Zalo của shop: thêm bot vào nhóm đó (<b>Thêm thành viên</b> → tìm tên bot).</li>
  </ol><span class="note">Nên tạo <b>bot riêng</b> cho app này. Nếu bot đang dùng chung với hệ thống khác cũng đọc tin nhắn của bot,
  nút <b>Lấy ID…</b> trong app có thể không thấy gì; khi đó đưa sẵn Chat ID để nhân viên bấm <b>Thêm tay…</b>.</span></div></details>

  <details id="b7"><summary><span class="step">Bước 7</span>Cài app lên máy nhân viên</summary><div>
    Đưa cho nhân viên (hoặc tự làm): file zip của app, <b>Page ID</b>, <b>Page Token</b>, <b>Token bot Zalo</b> và tên bot.
    Rồi làm theo <a href="#" onclick="return go('cai-dat')">Nhân viên → Cài app lần đầu</a>.
    <div class="warn">Gửi token cho nhân viên qua tin nhắn riêng hoặc dán trực tiếp vào máy họ.
    Không đăng token vào nhóm chat chung, ảnh chụp màn hình hay nơi công khai. <br><b>Lỡ để lộ Page Token:</b> đổi mật khẩu Facebook
    (token cũ mất hiệu lực ngay) rồi làm lại Bước 4. <b>Lỡ lộ Token bot Zalo:</b> vào Zalo Bot Creator tạo lại token cho bot.</div>
  </div></details>

  <h3>Nhân viên báo “Mục số mấy” → quản lý làm gì</h3>
  <ul>
    <li><b>Mục 1</b> (token hỏng): làm lại <a href="#" onclick="return go('b4')">Bước 4</a>, đưa token mới.</li>
    <li><b>Mục 2</b> (thiếu quyền): kiểm tra <a href="#" onclick="return go('b3')">Bước 3</a>, rồi làm lại Bước 4 để lấy token mới.</li>
    <li><b>Mục 3</b> (Page ID sai): xem lại Page ID ở <a href="#" onclick="return go('b4')">Bước 4</a> (dãy số dưới tên page).</li>
    <li><b>Mục 4</b> (Zalo): kiểm tra Token bot ở <a href="#" onclick="return go('b6')">Bước 6</a>; bot phải đang có trong nhóm nhận tin.</li>
  </ul>
  <p class="note">Token và Page ID chỉ người quản lý tạo và đưa. App không tự tạo hay tự đổi, chỉ dùng và có nút <b>Kiểm tra</b>.
  Mỗi máy lưu token riêng trong <code>%APPDATA%\NhacTinFanpage</code>, không nằm trong file app.</p>
</div>
<p class="note" style="text-align:center;margin-top:28px;border-top:1px solid #e5e7eb;padding-top:12px">
Nhắc tin Fanpage – miễn phí, mã nguồn mở (giấy phép MIT).<br>
Tác giả: <b>Bảo</b> · <a href="mailto:quocbaoit0808@gmail.com">quocbaoit0808@gmail.com</a> ·
<a href="https://github.com/88CubeBee/nhactin-fanpage" target="_blank" rel="noopener">GitHub ↗</a></p>
</div>
<script>
function show(id){
  document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('on',p.id===id));
  document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('on',b.id==='t-'+id));
}
function go(id){  /* nhảy tới 1 mục (kể cả ở tab kia) và mở nó ra */
  var el=document.getElementById(id); if(!el) return false;
  show(el.closest('.panel').id); el.open=true; el.scrollIntoView({behavior:'smooth',block:'start'});
  return false;
}
</script>
</body></html>
"""

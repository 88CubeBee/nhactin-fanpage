"""Trang Hướng dẫn bản 2.0 (HTML, mở được khi không có mạng).

Một nội dung cho 3 chỗ: trang /huong-dan của giao diện web, nút Hướng dẫn (core.help_file) và file
HUONG_DAN.html đi kèm exe (scripts/export_help.py). Viết cho người không rành kỹ thuật:
- tab Nhân viên: mở giao diện, thêm page, nơi nhận, tên trạm, thống kê, xử lý theo "Mục" mà app báo;
- tab Người quản lý: chuẩn bị Facebook + Zalo từ con số 0, từng bước, có tên nút tiếng Anh trong ngoặc.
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
body{font-family:"Segoe UI",Arial,sans-serif;margin:0;background:#f6f7f9;color:#1f2937;line-height:1.55}
.wrap{max-width:760px;margin:0 auto;padding:20px 16px 48px}
h1{font-size:21px;margin:0 0 4px}
.sub{color:#6b7280;margin:0 0 14px;font-size:14px}
.start{background:#fff7ed;border:1px solid #fdba74;border-radius:10px;padding:10px 14px;margin-bottom:14px;font-size:14px}
.tabs{display:flex;gap:8px;margin-bottom:16px;position:sticky;top:0;background:#f6f7f9;padding:6px 0;z-index:1}
.tab{flex:1;padding:10px;border:2px solid #d1d5db;border-radius:10px;background:#fff;font-size:15px;
     font-weight:600;cursor:pointer;text-align:center;line-height:1.3;font-family:inherit;color:inherit}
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
.foot{text-align:center;margin-top:28px;border-top:1px solid #e5e7eb;padding-top:12px}
a{color:#c2410c}
dl{margin:6px 0}dt{font-weight:700;margin-top:6px}dd{margin:0 0 4px 16px}
</style></head><body><div class="wrap">
<h1>🚩 Nhắc tin Fanpage 2.0 – Hướng dẫn</h1>
<p class="sub">App chạy ngầm trên máy tính Windows: khi các fanpage Facebook còn tin nhắn chưa đọc, app nhắn lên Zalo để nhắc
mọi người trả lời khách. Một máy theo dõi được nhiều page, xem được số khách mới và khách hay hỏi gì.</p>
<div class="start">👉 <b>Lần đầu dùng?</b> Người quản lý page làm theo tab <b>Người quản lý</b> trước (làm 1 lần, khoảng 30 phút).
Sau đó cài app trên máy nhân viên theo tab <b>Nhân viên → Cài app lần đầu</b>.
<br>Đang dùng bản 1.x? Xem <a href="#len-2" data-go="len-2">Chuyển từ bản 1.x</a>: không phải nhập lại gì.</div>
<div class="tabs">
  <button type="button" class="tab on" data-tab="nv" id="t-nv">👤 Nhân viên<small>cài app, dùng hằng ngày, xử lý lỗi</small></button>
  <button type="button" class="tab" data-tab="ql" id="t-ql">🔑 Người quản lý<small>chuẩn bị Facebook + Zalo (1 lần)</small></button>
</div>

<!-- ============================================================ NHÂN VIÊN -->
<div id="nv" class="panel on">

  <details id="cai-dat"><summary>📦 Cài app lần đầu trên máy (khoảng 10 phút)</summary><div>
    <p>Cần có sẵn từ người quản lý: <b>Page Token</b> của từng fanpage, <b>Token bot Zalo</b> và <b>tên bot Zalo</b>.
    Chưa có thì nhờ quản lý làm tab <a href="#ql-tong-quan" data-go="ql-tong-quan">Người quản lý</a> trước.</p>
    <ol>
      <li><b>Giải nén:</b> bấm chuột phải vào file <code>NhacTinFanpage-…-windows.zip</code> vừa tải →
          <b>Giải nén tất cả</b> <span class="en">(Extract All)</span> → <b>Giải nén</b> <span class="en">(Extract)</span>.
          Bên trong có <code>NhacTinFanpage.exe</code> và file hướng dẫn này.
          <br><span class="note">Nên chép cả thư mục vào chỗ cố định (ví dụ <code>Tài liệu</code>), đừng để trong thư mục Tải về rồi lỡ xoá.</span></li>
      <li><b>Mở app:</b> bấm đúp <code>NhacTinFanpage.exe</code>.
          Nếu hiện khung xanh <i>“Windows protected your PC”</i>: bấm <b>More info</b> → <b>Run anyway</b>
          (app chưa mua chữ ký số nên Windows cảnh báo, không phải virus).
          App tự mở <b>giao diện</b> trong trình duyệt (Chrome, Edge…).</li>
      <li>Vào <b>Cài đặt chung</b>: dán <b>Token bot Zalo</b>, đặt <b>Tên trạm</b> (xem <a href="#tram" data-go="tram">Tên trạm</a>),
          tick <b>Tự mở cùng Windows</b> → <b class="btn">Lưu</b>.</li>
      <li>Vào <b>Nơi nhận Zalo</b>: thêm chat riêng của bạn, nhóm Zalo của shop… theo
          <a href="#muc-4" data-go="muc-4">Mục 4 → Thêm nơi nhận</a>. Bấm <b class="btn">Gửi thử</b> để chắc chắn nhận được.</li>
      <li>Về <b>Tổng quan</b> → <b class="btn">+ Thêm page</b> cho từng fanpage (xem <a href="#them-page" data-go="them-page">Thêm page</a>).</li>
      <li><b>Để máy không tự ngủ</b> trong giờ làm: <b>Start</b> → <b>Settings</b> (Cài đặt) → <b>System</b> → <b>Power</b>
          → mục <b>Sleep</b> khi cắm điện chọn <b>Never</b>. Máy ngủ thì app không nhắc được.</li>
    </ol>
    <div class="ok">Xong. Từ giờ mở máy là app tự chạy ngầm, không cần làm gì thêm. Đóng trình duyệt app VẪN nhắc.</div>
  </div></details>

  <div class="card" id="mo-giao-dien"><h2>Mở giao diện và thoát app</h2>
    App nằm ở <b>icon lá cờ</b> góc phải dưới màn hình, cạnh đồng hồ (không thấy thì bấm mũi tên <b>^</b> ở đó).
    🟧 đang theo dõi · 🟥 có tin chưa đọc hoặc có lỗi · ⬜ không page nào đang bật.
    <ul>
      <li>Bấm chuột phải vào icon → <b>Mở giao diện</b> (hoặc bấm đúp icon): trình duyệt mở trang quản lý của app.
          Mở lại file <code>NhacTinFanpage.exe</code> cũng được.</li>
      <li>Chỉ mở được từ icon hoặc từ file exe. Lưu trang vào dấu trang rồi mở lại sau sẽ bị báo
          “mở từ icon lá cờ ở khay”: đó là để người khác không vào được.</li>
      <li><b>Thoát hẳn</b> (chuột phải icon → <b>Thoát hẳn</b>, hoặc nút <b class="btn">Thoát app</b> ở cuối mục Cài đặt):
          app tắt, KHÔNG còn nhắc, nơi nhận Zalo được báo app đã thoát.
          Không thấy icon lá cờ thì dùng nút <b class="btn">Thoát app</b> ở cuối mục Cài đặt.</li>
    </ul>
  </div>

  <details id="them-page"><summary>➕ Thêm page bằng token</summary><div>
    <ol>
      <li><b>Tổng quan</b> → <b class="btn">+ Thêm page</b>.</li>
      <li>Dán <b>Page Token</b> (quản lý đưa) → <b class="btn">Kiểm tra</b>. App tự hỏi Facebook token thuộc page nào và hiện
          tên page. Không cần gõ Page ID.</li>
      <li>Nếu có dòng báo trục trặc (ví dụ thiếu quyền), gửi nguyên câu đó cho quản lý.</li>
      <li>Tick những nơi nhận sẽ được nhắc cho page này → <b class="btn">Thêm</b>.</li>
    </ol>
    Mỗi page có công tắc bật/tắt riêng và cài đặt riêng (bấm vào tên page → <b>Cài đặt</b>): nơi nhận, nhắc mỗi mấy phút,
    gộp tin, giờ làm, báo khi đọc hết, mẫu tin chung hoặc riêng. Page này lỗi thì page khác vẫn nhắc bình thường.
    <br><span class="note">Đổi token của page: vào page → <b>Cài đặt</b> → <b class="btn">Đổi token</b>.
    Token của page khác sẽ bị từ chối (báo “Token này thuộc page khác”).</span>
  </div></details>

  <details id="noi-nhan"><summary>👥 Nơi nhận dùng chung</summary><div>
    Danh sách <b>Nơi nhận</b> (chat riêng, nhóm Zalo) dùng chung cho mọi page. Ở mỗi page chỉ cần tick ai nhận tin của page đó.
    <ul>
      <li>Bấm vào một nơi nhận để xem nó đang nhận tin của những page nào; đổi tên, <b class="btn">Gửi thử</b>, xoá ở đó.</li>
      <li>Tin bật/tắt/thoát được <b>gộp</b>: một nơi nhận nhiều page chỉ nhận MỘT tin liệt kê các page.</li>
      <li>Tin nhắc và tin “đã đọc hết” vẫn gửi riêng từng page.</li>
    </ul>
  </div></details>

  <details id="tram"><summary>🏠 Tên trạm</summary><div>
    <b>Tên trạm</b> là tên của máy đang chạy app (ví dụ <i>Quầy 1</i>, <i>Máy kho</i>), để biết tin đến từ máy nào.
    Lúc cài app lấy sẵn tên máy tính; sửa ở <b>Cài đặt chung</b>. Tên trạm hiện ở dòng cuối tin bật/tắt/thoát:
    <div class="msg">▶️ BẮT ĐẦU theo dõi
🔹 Shop ABC (mỗi 10 phút)
🔹 Shop XYZ (mỗi 15 phút)
🏠 Trạm: Quầy 1</div>
    Mẫu tin nhắc cũng dùng được biến <code>{tram}</code>.
  </div></details>

  <div class="card"><h2>Đọc tin nhắc trên Zalo</h2>
    <div class="msg">🚩 Shop ABC | 09:26 (Nhắc lần 2)
🔹 Khách chờ trả lời: 2
🔹 Lượt nhắn chưa đọc: 3
🔸 Chờ từ 09:16 (10 phút)</div>
    <ul>
      <li><b>Khách chờ trả lời:</b> số khách đang có tin chưa đọc.</li>
      <li><b>Lượt nhắn:</b> khách gõ nhiều tin liền nhau (theo mục “gộp tin” của page) chỉ tính 1 lượt.</li>
      <li><b>Chờ từ:</b> giờ của tin chưa đọc cũ nhất, tức khách đã chờ bao lâu.</li>
    </ul>
    Mở Messenger/Meta Business Suite trả lời khách → app tự báo ✅ và thôi nhắc.
  </div>

  <details id="khach-moi"><summary>📈 Thống kê khách mới</summary><div>
    Bấm vào tên page → <b>Khách mới</b>: số khách mới tuần này, tháng này, trung bình 4 tuần và 3 tháng gần nhất (đã trọn),
    biểu đồ 12 tuần / 6 tháng. Tuần tính từ thứ Hai. Dòng <b>nguồn</b> cho biết số lấy từ đâu:
    <ul>
      <li><b>Facebook</b>: số Facebook tự thống kê. Facebook chia ngày theo <b>giờ Mỹ</b>, nên số của một ngày có thể lệch
          vài tiếng so với ngày Việt Nam. Page ít người thích hoặc token thiếu quyền thì Facebook không trả số.</li>
      <li><b>Tự đếm</b>: khi Facebook không có số, app tự đếm: khách mới = hội thoại app <b>thấy lần đầu</b>. Chỉ đếm từ ngày
          thêm page (hội thoại cũ không tính). Khách cũ lâu ngày nhắn lại có thể bị tính là mới: đây là số gần đúng.</li>
    </ul>
  </div></details>

  <details id="hay-hoi"><summary>💬 Khách hay hỏi gì</summary><div>
    App đếm khách hỏi về chuyện gì (đặt bàn, giá, giao hàng, giờ mở cửa…) bằng <b>bộ từ khoá ngay trên máy</b>:
    miễn phí, không gửi tin khách đi đâu ngoài Facebook.
    <ul>
      <li><b>Mặc định tắt.</b> Bật riêng từng page: vào page → <b>Khách hay hỏi gì</b> → bật công tắc
          (vì app phải đọc nội dung tin khách).</li>
      <li>Mỗi ngày app đọc tin của <b>hôm trước</b>, rồi đếm. Tin nhắn hôm nay chỉ được đếm <b>sau 0 giờ đêm nay</b>.
        Nút <b class="btn">Đọc tin ngay</b> chỉ đọc bù những ngày đã qua mà app chưa đọc (ví dụ máy tắt hôm qua).</li>
      <li>Đếm <b>theo khách mỗi ngày</b>: một khách hỏi giá 3 lần trong ngày vẫn tính 1 (“N khách hỏi về Giá”).</li>
      <li>App <b>KHÔNG lưu câu khách</b>, không lưu tên hay số điện thoại. Chỉ lưu <b>số đếm</b> và các
          <b>từ chưa phân loại</b> (1–2 chữ, tự xoá sau 13 tuần).</li>
      <li>Sáng thứ Hai, nơi nhận của page nhận báo cáo tuần trên Zalo: 5 nhóm hỏi nhiều nhất.</li>
    </ul>
    <b>Sửa từ khoá</b> (trang <b>Từ khoá</b>): thêm/bỏ cụm từ của từng nhóm. Ở <b>Từ chưa phân loại</b>, bấm
    <b class="btn">đưa vào nhóm…</b> hoặc <b class="btn">bỏ qua</b>. Sửa nhiều cùng lúc bằng Excel:
    <b class="btn">Xuất Excel</b> → sửa trong Excel → lưu → <b class="btn">Nhập Excel</b>.
    <br><span class="note">Từ khoá mới chỉ áp dụng cho tin về sau (tin cũ không được giữ lại để đếm lại).</span>
  </div></details>

  <details id="qua-0-gio"><summary>🌙 Giới hạn qua 0 giờ (ca đêm)</summary><div>
    App chỉ nhắc tin <b>trong ngày hôm nay</b> (giờ Việt Nam). Qua 0 giờ, tin chưa đọc của hôm trước <b>không còn được nhắc</b>,
    và app cũng không báo “đã đọc hết” giả. Giống bản 1.x.
    <br>Shop làm ca đêm: trước 0 giờ nên mở Messenger xem lại các tin còn chờ.
  </div></details>

  <details id="len-2"><summary>🔄 Chuyển từ bản 1.x</summary><div>
    Mở bản 2.0 là <b>tự động</b> chuyển: page, token, nơi nhận và tên, mẫu tin, chu kỳ nhắc, giờ làm, kể cả “Nhắc lần N”
    đang dở. Không phải nhập lại.
    <ul>
      <li>Nếu bản 1.x đang chạy, app hỏi <b>“Thay bằng bản 2.0”</b> → bản cũ tự tắt, bản mới chạy thay.</li>
      <li>File cài đặt cũ được <b>giữ nguyên</b> (kèm bản sao <code>config.v1-backup.json</code>), nên vẫn quay lại 1.x được.</li>
      <li>Nơi nhận Zalo nhận 1 tin “🔄 CẬP NHẬT … Bản 1.x → 2.0, cài đặt giữ nguyên”.</li>
      <li>Giao diện báo “Không chuyển được cài đặt cũ”: tắt app, mở lại; vẫn bị thì gửi quản lý file nhật ký (xem cuối trang).</li>
    </ul>
  </div></details>

  <h3>App báo lỗi kèm “Mục số mấy” → mở đúng mục đó</h3>
  <details id="muc-1"><summary><span class="tag">Mục 1</span>Token Facebook không còn dùng được</summary><div>
    Báo quản lý: <i>“token Facebook của page … hỏng (Mục 1)”</i>. Nhận token mới → giao diện → bấm vào page →
    <b>Cài đặt</b> → <b class="btn">Đổi token</b> → dán → lưu.
    <br><span class="note">Quản lý xem cách tạo token mới ở tab Người quản lý → Bước 4.</span></div></details>
  <details id="muc-2"><summary><span class="tag">Mục 2</span>Token còn thiếu quyền</summary><div>
    Báo quản lý: <i>“token thiếu quyền (Mục 2)”</i> kèm nguyên câu báo (câu báo ghi rõ thiếu quyền nào, ví dụ
    <b>pages_messaging</b>; câu gốc của Facebook có trong <b>Nhật ký</b>). Quản lý bật quyền đó ở
    <a href="#b3" data-go="b3">Bước 3</a>, rồi tạo token mới ở Bước 4 – khi bấm <b>Kết nối</b> phải để tick
    <b>mọi</b> quyền. Nếu câu báo là <i>“token cá nhân”</i>: đã dán nhầm token của tài khoản, cần
    Page Token (bấm <b>Tạo</b> cạnh tên page). Có token mới → vào page → <b>Cài đặt page</b> →
    <b class="btn">Đổi token</b> (page đã xoá thì dùng <b>+ Thêm page</b>).</div></details>
  <details id="muc-3"><summary><span class="tag">Mục 3</span>Token không thuộc page này</summary><div>
    Token đang dùng không khớp với page. Xin quản lý đúng token của page đó → <b class="btn">Đổi token</b>.
    Muốn theo dõi một page khác thì dùng <b class="btn">+ Thêm page</b>. Vẫn sai → báo quản lý <i>“Mục 3”</i>.</div></details>
  <details id="muc-4"><summary><span class="tag">Mục 4</span>Zalo: không gửi được / thêm nơi nhận</summary><div>
    <b>Không gửi được:</b> vào <b>Cài đặt chung</b> → <b class="btn">Đổi</b> token bot Zalo, dán lại (không thừa dấu cách) →
    vào <b>Nơi nhận Zalo</b> → <b class="btn">Gửi thử</b>. Vẫn lỗi → báo quản lý <i>“Mục 4”</i>.<br><br>
    <b>Thêm nơi nhận</b> (chat riêng với bot, hoặc một nhóm Zalo):
    <ol>
      <li>Muốn nhận trong nhóm: thêm bot vào nhóm trước (trong nhóm → <b>Thêm thành viên</b> → tìm tên bot).</li>
      <li>Trang <b>Nơi nhận Zalo</b> → bấm <b class="btn">Bắt đầu tìm</b>. App nghe trong 2 phút.</li>
      <li>Trong 2 phút đó, nhắn cho bot từ mỗi nơi muốn nhận:
        <ul><li>Chat riêng: mở chat với bot, gõ <code>toi</code> rồi gửi.</li>
            <li>Trong nhóm: gõ <code>@</code> → <b>chọn bot trong danh sách hiện ra</b> (tên bot chuyển xanh) → gõ tiếp
                <code>nhom A</code> rồi gửi. Gõ tay chữ “@TênBot” mà không chọn từ danh sách thì bot không nhận được.</li></ul></li>
      <li>Mỗi nơi hiện thành 1 dòng → đặt tên dễ nhớ (ví dụ <i>Nhóm Sale</i>) → <b class="btn">Thêm</b>.</li>
    </ol>
    <b>Quên nơi nhận là chỗ nào:</b> bấm vào nó → <b class="btn">Gửi thử</b> → xem tin hiện ở đâu → đổi tên.</div></details>
  <details id="muc-5"><summary><span class="tag">Mục 5</span>Mất mạng</summary><div>
    Không cần làm gì. App tự thử lại sau 2 phút.</div></details>
  <details id="muc-6"><summary><span class="tag">Mục 6</span>Facebook tạm giới hạn</summary><div>
    Không cần làm gì, app tự kiểm tra thưa hơn rồi trở lại bình thường. Gặp thường xuyên → báo quản lý.</div></details>
  <p class="note">Vẫn không xử lý được: xem trang <b>Nhật ký</b> trên giao diện, hoặc gửi quản lý file <code>nhat_ky.txt</code>.
  Cách mở: bấm phím <b>Windows + R</b>, gõ <code>%APPDATA%\NhacTinFanpage</code> rồi Enter. File nhật ký không chứa token.</p>
</div>

<!-- ============================================================ NGƯỜI QUẢN LÝ -->
<div id="ql" class="panel">

  <details id="ql-tong-quan" open><summary>🧭 Tổng quan: cần chuẩn bị gì</summary><div>
    <p>Làm <b>1 lần</b> trên máy tính, khoảng 30 phút, bằng tài khoản Facebook đang là <b>quản trị viên (admin)</b> của fanpage.
    Miễn phí, không cần biết lập trình. Kết quả là các thông tin để dán vào app:</p>
    <dl>
      <dt>Page Token (mỗi fanpage một cái)</dt><dd>Một chuỗi ký tự rất dài, bắt đầu bằng <code>EAA…</code>. Nó như <b>chìa khoá</b>
        cho phép app đếm tin chưa đọc của page (và đọc tin khách nếu bật “Khách hay hỏi gì”). Giữ bí mật như mật khẩu.
        App tự biết token thuộc page nào, không cần Page ID.</dd>
      <dt>Token bot Zalo (một cái cho cả máy)</dt><dd>Chuỗi ký tự để app gửi tin nhắc lên Zalo thông qua một “bot” (tài khoản Zalo tự động). Cũng giữ bí mật.</dd>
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

  <details id="b3"><summary><span class="step">Bước 3</span>Bật quyền cho ứng dụng</summary><div><ol>
    <li>Trong trang ứng dụng vừa tạo, menu bên trái → <b>Trường hợp sử dụng</b> <span class="en">(Use cases)</span>
        → bấm <b>Tùy chỉnh</b> <span class="en">(Customize)</span> ở dòng Messenger.</li>
    <li>Chọn <b>Quyền và tính năng</b> <span class="en">(Permissions and features)</span>. Tìm các quyền dưới đây,
        mỗi quyền phải ghi <b>Sẵn sàng thử nghiệm</b> <span class="en">(Ready for testing)</span>; quyền nào chưa có thì bấm <b>Thêm</b> <span class="en">(Add)</span>:
      <ul><li><code>pages_messaging</code></li><li><code>pages_read_engagement</code></li>
          <li><code>pages_manage_metadata</code></li><li><code>pages_show_list</code></li>
          <li><code>read_insights</code> <span class="note">(không bắt buộc: có thì số khách mới lấy từ Facebook,
              không có thì app tự đếm)</span></li></ul></li>
  </ol><span class="note">Quyền thêm sau chỉ có trong token <b>tạo sau đó</b>: thêm quyền xong thì làm lại Bước 4 để lấy token mới.</span></div></details>

  <details id="b4"><summary><span class="step">Bước 4</span>Lấy Page Token</summary><div><ol>
    <li>Vẫn trong phần <b>Tùy chỉnh</b> của Messenger → chọn <b>Cài đặt API Messenger</b> <span class="en">(Messenger API Settings)</span>.
        Bỏ qua mục <i>Webhook</i> (không cần).</li>
    <li>Ở mục <b>2. Tạo mã truy cập</b> <span class="en">(Generate access tokens)</span> → bấm <b>Kết nối</b> <span class="en">(Connect)</span>
        → chọn <b>áp dụng cho riêng Trang hiện tại</b> <span class="en">(Opt in current Pages only)</span> → tick các fanpage cần theo dõi → <b>Tiếp tục</b> / <b>Lưu</b>.</li>
    <li>Các fanpage hiện trong bảng. Bấm <b>Tạo</b> <span class="en">(Generate)</span> cạnh từng page → tick ô xác nhận →
        bấm <b>Sao chép</b> <span class="en">(Copy)</span>. Đây là <b>Page Token</b> của page đó.</li>
  </ol><div class="warn">Token <b>chỉ hiện 1 lần</b>. Dán ngay vào app (<b>+ Thêm page</b>) hoặc tạm vào Notepad.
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
  nút <b>Bắt đầu tìm</b> trong app có thể không thấy gì.</span></div></details>

  <details id="b7"><summary><span class="step">Bước 7</span>Cài app lên máy nhân viên</summary><div>
    Đưa cho nhân viên (hoặc tự làm): file zip của app, <b>Page Token</b> của từng page, <b>Token bot Zalo</b> và tên bot.
    Rồi làm theo <a href="#cai-dat" data-go="cai-dat">Nhân viên → Cài app lần đầu</a>.
    <div class="warn">Gửi token cho nhân viên qua tin nhắn riêng hoặc dán trực tiếp vào máy họ.
    Không đăng token vào nhóm chat chung, ảnh chụp màn hình hay nơi công khai. <br><b>Lỡ để lộ Page Token:</b> đổi mật khẩu Facebook
    (token cũ mất hiệu lực ngay) rồi làm lại Bước 4. <b>Lỡ lộ Token bot Zalo:</b> vào Zalo Bot Creator tạo lại token cho bot.</div>
  </div></details>

  <h3>Nhân viên báo “Mục số mấy” → quản lý làm gì</h3>
  <ul>
    <li><b>Mục 1</b> (token hỏng): làm lại <a href="#b4" data-go="b4">Bước 4</a>, đưa token mới.</li>
    <li><b>Mục 2</b> (thiếu quyền): kiểm tra <a href="#b3" data-go="b3">Bước 3</a>, rồi làm lại Bước 4 để lấy token mới.</li>
    <li><b>Mục 3</b> (token không thuộc page): lấy lại token đúng page ở <a href="#b4" data-go="b4">Bước 4</a>.</li>
    <li><b>Mục 4</b> (Zalo): kiểm tra Token bot ở <a href="#b6" data-go="b6">Bước 6</a>; bot phải đang có trong nhóm nhận tin.</li>
  </ul>
  <p class="note">Token chỉ người quản lý tạo và đưa. App không tự tạo hay tự đổi, chỉ dùng và có nút <b>Kiểm tra</b>.
  Mỗi máy lưu token riêng trong <code>%APPDATA%\NhacTinFanpage</code>, không nằm trong file app, và không bao giờ hiện lại trên giao diện.</p>
</div>
<p class="note foot">
Nhắc tin Fanpage – miễn phí, mã nguồn mở (giấy phép MIT).<br>
Tác giả: <b>Bảo</b> · <a href="mailto:quocbaoit0808@gmail.com">quocbaoit0808@gmail.com</a> ·
<a href="https://github.com/88CubeBee/nhactin-fanpage" target="_blank" rel="noopener">GitHub ↗</a></p>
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
  if (location.hash.length > 1) { go(decodeURIComponent(location.hash.slice(1))); }
})();
</script>
</body></html>
"""

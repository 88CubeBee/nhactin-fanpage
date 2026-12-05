# Nhắc tin Fanpage

Ứng dụng Windows nhỏ, báo lên **Zalo** khi fanpage Facebook có **tin nhắn chưa đọc trong ngày**,
và nhắc lại định kỳ cho tới khi có người đọc. Viết cho cửa hàng hoặc người bán hàng giao fanpage cho
nhân viên, để không bỏ sót khách.

```
🚩 Shop ABC | 09:26 (Nhắc lần 2)
🔹 Khách chờ trả lời: 2
🔹 Lượt nhắn chưa đọc: 3
🔸 Chờ từ 09:16 (10 phút)
```

**⬇️ Tải bản dùng ngay:** vào [**Releases**](../../releases/latest) → tải `NhacTinFanpage-vX.Y.Z-windows.zip` → giải nén ra **2 file** nằm cạnh nhau:

```
NhacTinFanpage/
├── NhacTinFanpage.exe   ← bấm đúp là chạy
└── HUONG_DAN.html       ← hướng dẫn (2 tab: Nhân viên / Người quản lý)
```

- Một file `.exe`, bấm đúp là chạy. Nhân viên **không cần cài Python** hay biết code.
- Phần lõi chỉ dùng thư viện chuẩn của Python (tkinter, urllib). Riêng icon ở khay góc phải dùng thêm `pystray` và `Pillow`, đã đóng gói sẵn trong exe.
- Chỉ **đếm** tin chưa đọc và lấy **giờ gửi** của tin, **không đọc nội dung** hay tên khách.

---

## Mục lục

1. [Tính năng](#tính-năng)
2. [Cách hoạt động](#cách-hoạt-động)
3. [Người quản lý: chuẩn bị Facebook và Zalo](#người-quản-lý-chuẩn-bị-facebook-và-zalo)
4. [Tải về, chạy thật và build](#tải-về-chạy-thật-và-build)
5. [Nhân viên: cài và dùng](#nhân-viên-cài-và-dùng)
6. [Cài đặt trong app](#cài-đặt-trong-app)
   - [Mẫu tin Zalo](#mẫu-tin-zalo)
7. [Giới hạn của Facebook](#giới-hạn-của-facebook)
8. [Bảo mật](#bảo-mật)
9. [Nhật ký và xử lý sự cố](#nhật-ký-và-xử-lý-sự-cố)
10. [Phát triển và phát hành](#phát-triển-và-phát-hành)
11. [Tác giả và giấy phép](#tác-giả-và-giấy-phép)

---

## Tính năng

- **Tắt/mở app không reset bộ đếm:** số lần nhắc và giờ bắt đầu được lưu vào `state.json`. Mở lại app (hoặc bấm TẮT rồi BẬT) trong cùng ngày thì app nhắc tiếp từ lần *x+1*, và tin ▶️ ghi rõ *"App mở lại khi còn tin chưa đọc: đã nhắc x lần"*. "Chờ từ" lấy giờ tin từ Facebook nên không bị ảnh hưởng khi tắt/mở app. Sang ngày mới thì đếm lại.
- **Nhắc tin chưa đọc:** mỗi *X* phút (mặc định 10) app đếm tin. Còn tin chưa đọc thì nhắc Zalo (Nhắc lần 1, 2…). Đọc hết thì báo "✅" một lần. Khách nhắn thêm giữa hai lần nhắc **không** sinh thêm tin báo, nên page đông khách cũng không bị ồn.
- **Đếm theo khách và lượt nhắn, không đếm từng dòng:** khách gõ 100 dòng liền nhau vẫn chỉ là **1 lượt**. Các tin cách nhau dưới *Y* phút (mặc định 15) gộp thành 1 lượt; chỉ tính tin trong ngày. "Chờ từ" là giờ của tin chưa đọc **cũ nhất**.
- **Đếm tin ngay:** coi như đến hạn nhắc ngay lúc bấm. App đếm thật, còn tin chưa đọc thì nhắc Zalo, rồi tính lại chu kỳ từ lúc đó.
- **Giờ làm việc:** chỉ chạy trong khung giờ đặt trước (hỗ trợ cả ca qua đêm). Ngoài giờ app không gọi Facebook.
- **Báo trạng thái app lên Zalo:** bắt đầu theo dõi ▶️, tắt ⏸️, thoát ⏹️, cập nhật phiên bản 🔄. Mỗi tin kèm tên máy.
- **Mỗi máy chỉ chạy 1 bản:** mở bản mới hơn thì app hỏi rồi thay bản cũ. Mở lại cùng bản thì chỉ đưa cửa sổ đang chạy lên.
- **Tự chạy khi mở máy**, tự bật theo dõi: app tạo lối tắt `NhacTinFanpage.cmd` trong thư mục Startup của Windows (`shell:startup`), mở app ở chế độ thu nhỏ. Lối tắt luôn trỏ vào bản app mở gần nhất.
- **Icon lá cờ ở khay góc phải** (như Unikey): 🟧 cam = đang theo dõi, 🟥 đỏ = có tin chưa đọc, ⬜ xám = đang tắt. Rê chuột xem trạng thái; bấm vào icon để mở cửa sổ; chuột phải: Mở cửa sổ / Đếm tin ngay / Bật-Tắt / Thoát. Bấm X → *Thu nhỏ* thì app ẩn xuống khay, vẫn nhắc.
- **Tự chịu lỗi:** mất mạng thì thử lại sau 2 phút. Facebook giới hạn thì giãn chu kỳ (tối đa ×4). Token hỏng thì báo Zalo, tối đa 1 lần/giờ.
- **Thông báo dễ hiểu:** chỉ hiện câu ngắn tiếng Việt kèm "Mục số mấy" trong trang hướng dẫn có sẵn (mở được khi không có mạng). Chi tiết kỹ thuật chỉ ghi vào file nhật ký.
- **Một đầu quản trị:** token và Page ID do người quản lý cung cấp. App không tự tạo hay tự đổi, chỉ có nút **Kiểm tra** để xác nhận cặp Page ID và token dùng được.

## Cách hoạt động

```
Mỗi X phút ──► Graph API (1 lệnh):
               GET /{page-id}/conversations?fields=unread_count,updated_time,messages.limit(50){created_time}
                 (mới nhất trước, dừng khi gặp hội thoại cũ hơn 0h hôm nay theo giờ Việt Nam)
           ──► khách = số hội thoại hôm nay có unread_count > 0
               lượt  = giờ các tin chưa đọc, gộp tin cách nhau < Y phút
           ──► còn tin chưa đọc (hoặc vừa đọc hết)  ──► Zalo Bot API: sendMessage
```

- Dùng **polling** (hỏi định kỳ), không dùng webhook, nên chạy được trên máy văn phòng sau NAT mà không cần server công khai.
- Một hội thoại "chưa đọc hôm nay" là hội thoại có hoạt động trong ngày và `unread_count > 0`. Khách nhắn thêm vào hội thoại cũ vẫn được tính.
- Nếu Facebook không cho lấy giờ tin, app tự chuyển sang đếm theo khách (mỗi khách = 1 lượt) và vẫn nhắc bình thường.

## Người quản lý: chuẩn bị Facebook và Zalo

Bạn cần 4 thông tin: **Page ID**, **Page Token**, **Token bot Zalo**, **Chat ID Zalo**.

### 1. Tạo app trên Meta for Developers

1. Vào <https://developers.facebook.com/apps/> → **Tạo ứng dụng**. Nếu gặp lỗi "Sorry, something went wrong", bấm *Get Started* để đăng ký developer trước, hoặc thử cửa sổ ẩn danh.
2. **Trường hợp sử dụng** → lọc *Nhắn tin doanh nghiệp* → chọn **Tương tác với khách hàng trên Messenger from Meta**.
3. **Doanh nghiệp** → chọn *"Tôi chưa muốn kết nối hồ sơ doanh nghiệp"* (fanpage cá nhân dùng được).
4. Tạo xong → **Tùy chỉnh trường hợp sử dụng** → **Quyền và tính năng**: các quyền sau phải ở trạng thái *Sẵn sàng thử nghiệm* (thiếu thì bấm **Thêm**):
   `pages_messaging`, `pages_read_engagement`, `pages_manage_metadata`, `pages_show_list`.

> App chỉ dùng cho **page của chính bạn** (bạn vừa là admin page vừa là admin app), nên mức *Standard Access* là đủ, **không cần App Review** hay xác minh doanh nghiệp.
> Đã kiểm chứng: tin của người không có vai trò gì trong app/page vẫn được đếm. Bạn có thể tự kiểm chứng ở bước 3 bên dưới.

### 2. Lấy Page Token và Page ID

1. **Cài đặt API Messenger** → bỏ qua mục *Webhook* → mục **2. Tạo mã truy cập** → **Kết nối** → chọn *"Chọn áp dụng cho riêng Trang hiện tại"* → tick đúng page.
2. Page hiện trong bảng, dãy số dưới tên page chính là **Page ID**. Không dùng số trên link `facebook.com/profile.php?id=…`.
3. Bấm **Tạo** → sao chép **Page Token**. Token chỉ hiện một lần.
4. Kiểm tra hạn: **Công cụ → Trình gỡ lỗi mã truy cập** → dán token → dòng *Hết hạn* phải là **Không bao giờ**.

> Quyền thêm vào sau chỉ có trong token **tạo sau đó**.
> Token mất hiệu lực khi chủ token đổi mật khẩu Facebook, mất quyền admin page hoặc gỡ app khỏi page. Khi đó app báo Zalo.

### 3. (Tuỳ chọn) Kiểm chứng bằng Graph API Explorer

**Công cụ → Trình khám phá API Graph** → dán Page Token vào ô *Mã truy cập* (không bấm *Generate Access Token*) → chạy:

```
GET {PAGE_ID}/conversations?fields=unread_count,updated_time
```

Nhờ một người nhắn vào page mà bạn không mở tin: kết quả phải có `"unread_count": 1`. Mở tin ra đọc rồi chạy lại: về `0`.

### 4. Zalo bot: Token bot và Chat ID nơi nhận

App cần 2 thứ ở phía Zalo, và **không cần ID của bot**:

| Thứ | Là gì | Lấy ở đâu |
|---|---|---|
| **Token bot** | "Chìa khoá" để app gửi tin dưới tên bot (bí mật) | Zalo Bot Creator |
| **Chat ID** | Địa chỉ **nơi nhận**: một người hoặc một nhóm Zalo | Bấm **Lấy ID** trong app |

**a) Tạo bot, lấy Token bot (người quản lý, làm 1 lần)**

1. Trong ứng dụng Zalo, tìm **Zalo Bot Creator** (hoặc vào <https://bot.zapps.me>) → tạo bot mới.
2. Sao chép **Token bot**. Token là bí mật: chỉ dán vào app, không gửi qua chat hay đưa lên git.

**b) Lấy Chat ID nơi nhận**

Hiểu trước 3 điều:

- **Không cần ID của bot.** Bot là "người gửi", app nhận ra bot bằng Token bot.
- **Chat ID là địa chỉ NƠI NHẬN.** Mỗi nơi có một ID riêng: chat riêng giữa bạn với bot là một ID, nhóm A là một ID, nhóm B là một ID khác.
- **Zalo không hiện Chat ID ở đâu cả.** App chỉ biết ID của một nơi khi **ở nơi đó có người nhắn cho bot**.

Ví dụ muốn nhận tin nhắc ở **chat riêng của bạn + nhóm A + nhóm B**:

1. Thêm bot vào nhóm A và nhóm B (trong nhóm: *Thêm thành viên* → tìm tên bot).
2. Trong app: điền **Token bot Zalo** → bấm **Lấy ID**. Cửa sổ *Lấy Chat ID* mở ra và **nghe trong 2 phút**.
3. Trong 2 phút đó, gửi cho bot **1 tin có chữ dễ nhận ra ở mỗi nơi**:
   - Chat riêng với bot: `toi`
   - Nhóm A: gõ `@` rồi **chọn bot trong danh sách hiện ra** (tên bot chuyển màu xanh = đã tag), gõ tiếp `nhom A` rồi gửi
   - Nhóm B: tương tự, tag bot rồi gõ `nhom B`
4. Cửa sổ hiện **mỗi nơi một dòng**, ví dụ:
   ```
   ☑ 👤 Chat riêng – Lan gõ: "toi"             (ID …000001)
   ☑ 👥 Nhóm – Lan gõ: "@TênBot nhom A"        (ID …000002)
   ☑ 👥 Nhóm – Lan gõ: "@TênBot nhom B"        (ID …000003)
   ```
   Nhìn **chữ vừa gõ** để biết dòng nào là nơi nào. Mỗi dòng có ô **Đặt tên** (gợi ý sẵn từ chữ vừa gõ) → sửa thành tên dễ nhớ, ví dụ `Nhóm Sale`, `Nhóm Kho`, `Anh Bảo` → bỏ tick nơi không muốn nhận → **Thêm nơi đã tick**.
5. **Lưu cài đặt** → **Gửi thử Zalo**: mỗi nơi nhận 1 tin thử ghi đúng tên của nơi đó (`🔹 Gửi tới: Nhóm Sale`), nên dễ đối chiếu.

Về sau quản lý ở danh sách **Nơi nhận tin Zalo**: chọn 1 dòng → **Đổi tên** (hoặc bấm đúp) / **Xoá** / **Gửi thử**. Mọi thay đổi ở danh sách này **được lưu ngay**. **Thêm tay…** dùng khi đã có sẵn Chat ID. Lỗi gửi Zalo trong nhật ký cũng ghi theo tên nơi nhận.

**Quên một ID là nơi nào?** Chọn dòng đó → **Gửi thử**. App gửi tin thử **chỉ tới nơi đó**, kèm đuôi ID. Tin hiện ở chat hay nhóm nào thì đó là nơi của ID này → **Đổi tên**.

Mẹo và lưu ý:

- Nơi nào đã có trong app thì hiện **"✔ đã có trong app"** và không bị thêm trùng.
- Muốn thêm nơi mới về sau: bấm **Lấy ID** lại rồi nhắn từ nơi mới.
- **Bot nên dùng riêng cho app này.** Nếu cùng bot đang được một hệ thống khác đọc tin (ví dụ một app khác cũng gọi `getUpdates`, hoặc bot đặt **webhook**), tin có thể bị hệ thống kia lấy trước, cửa sổ sẽ không thấy gì. Khi đó tạo bot riêng, hoặc lấy Chat ID từ hệ thống kia rồi dùng **Thêm tay…**.
- **Trong nhóm bắt buộc phải tag bot** (gõ `@` rồi chọn bot từ danh sách). Gõ tay chữ "@TênBot" mà không chọn thì bot không nhận được, cửa sổ sẽ không hiện nhóm đó.

## Tải về, chạy thật và build

| Mục đích | Dùng gì |
|---|---|
| **Chạy thật** (nhân viên, máy công ty) | File zip ở [Releases](../../releases/latest) → `NhacTinFanpage.exe` + `HUONG_DAN.html`. Bấm đúp exe là chạy, không cần Python. |
| Chạy thử từ mã nguồn (người phát triển) | `scripts\chay_thu.bat`: có cửa sổ đen hiện lỗi, tự đóng khi app thoát. |
| Chạy kiểm tra token + bộ test | `scripts\chay_test.bat` |
| Tự build trên máy mình (không bắt buộc) | `scripts\build_exe.bat` → thư mục `release\NhacTinFanpage\` có đúng 2 file như trên |

Các script `.bat` tự dùng [uv](https://docs.astral.sh/uv/). Nếu máy chưa có, script tự cài bản cho user, không cần quyền admin. uv tự tải bản Python portable có sẵn tkinter, nên không cần cài Python từ python.org.

> Không dùng bản *Windows embeddable* của python.org, vì bản đó không có tkinter.
> Exe chưa ký số nên Windows SmartScreen có thể cảnh báo: bấm *More info → Run anyway*. Muốn chắc file không bị tráo, so mã SHA-256 ghi trong trang Release với `certutil -hashfile NhacTinFanpage.exe SHA256`.

## Nhân viên: cài và dùng

Hướng dẫn đầy đủ là **`HUONG_DAN.html`** nằm cạnh exe. Đây cũng là trang mở ra khi bấm nút **Hướng dẫn** trong app, có 2 tab *Nhân viên* / *Người quản lý*, và mở được khi không có mạng. Tóm tắt:

1. Bấm đúp `NhacTinFanpage.exe`.
2. Dán 4 thông tin người quản lý đưa → **Kiểm tra** (cạnh Page ID) → **Lưu cài đặt** → **Gửi thử Zalo**.
3. Tick *Tự mở app khi khởi động Windows* và *Tự BẬT theo dõi khi mở app* → **BẬT theo dõi**.
4. Chỉnh Windows để máy **không tự ngủ** trong giờ làm.

Khi có lỗi, app hiện một câu ngắn kèm nút mở **Hướng dẫn** đúng mục cần đọc.

## Cài đặt trong app

| Ô | Ý nghĩa | Mặc định |
|---|---|---|
| Page ID | ID của page (dãy số ở mục *Tạo mã truy cập*) | – |
| Page Token | Token của page (bí mật) | – |
| Token bot Zalo | Token của bot (bí mật) | – |
| Nơi nhận tin Zalo | Danh sách người/nhóm nhận tin, mỗi nơi có **tên gợi nhớ** + Chat ID (Lấy ID… / Thêm tay… / Đổi tên / Xoá / Gửi thử), thay đổi được lưu ngay | – |
| Nhắc tin chưa đọc mỗi | Chu kỳ đếm tin và nhắc (phút) | 10 |
| Gộp tin 1 khách trong | Khách nhắn nhiều tin liên tiếp trong Y phút = 1 lượt nhắn (gõ 10 dòng liền vẫn là 1 lượt, đỡ đếm thừa) | 15 |
| Chỉ chạy trong giờ | Khung giờ làm việc, `HH:MM` | 08:00–18:00 |
| Báo Zalo khi đã đọc hết | Gửi "✅ đã đọc hết" | Bật |
| Tự BẬT theo dõi khi mở app | | Bật |
| Tự mở app khi khởi động Windows | Tạo lối tắt trong thư mục Startup | Tắt |
| Báo Zalo khi BẬT/TẮT/thoát/cập nhật | | Bật |

Cài đặt lưu tại `%APPDATA%\NhacTinFanpage\config.json`. Cập nhật app không làm mất cài đặt.

### Mẫu tin Zalo

Bấm **Mẫu tin Zalo…** để sửa 2 mẫu: *còn tin chưa đọc* và *đã đọc hết*. Có khung xem trước với số liệu mẫu và nút **Về mặc định**. Nếu để trống hoặc trùng mặc định thì app dùng mẫu mặc định.

Mẫu mặc định:

```
🚩 {page} | {gio} (Nhắc lần {lan})
🔹 Khách chờ trả lời: {khach}
🔹 Lượt nhắn chưa đọc: {luot}
🔸 Chờ từ {cho_tu} ({cho_phut} phút)
```

```
✅ {page} | {gio}
🔹 Đã đọc hết tin hôm nay
```

| Biến | Ý nghĩa |
|---|---|
| `{page}` | tên fanpage |
| `{khach}` | số khách đang chờ trả lời |
| `{luot}` | số lượt nhắn chưa đọc (tin cách nhau dưới Y phút = 1 lượt) |
| `{tin_chua_doc}` | số tin lẻ chưa đọc (khách gõ nhiều dòng = nhiều tin) |
| `{gio}` / `{ngay}` | giờ `HH:MM` / ngày `dd/mm/yyyy` |
| `{lan}` | nhắc lần thứ mấy kể từ khi có tin chưa đọc |
| `{cho_tu}` / `{cho_phut}` | giờ của tin chưa đọc cũ nhất / khách đã chờ bao nhiêu phút |
| `{may}` | tên máy chạy app |

Biến gõ sai tên sẽ hiện nguyên chữ trong tin Zalo; khi lưu, app cảnh báo trước. Tin dài hơn 2000 ký tự (giới hạn của Zalo) sẽ bị cắt.

Các tin trạng thái app (bắt đầu, tắt, thoát, cập nhật, lỗi, tin thử) dùng format cố định cùng phong cách.

## Giới hạn của Facebook

Theo tài liệu Meta *(Messenger Platform rate limits)*:

- Tối đa **200 × số người tương tác** lệnh gọi trong 24 giờ cuốn chiếu ("số người tương tác" là số người mà page có thể nhắn qua Messenger).
- Conversations API: tối đa **2 lệnh/giây** cho mỗi page.

Mỗi lần đếm thường chỉ tốn **1 lệnh**. Đếm mỗi 10 phút trong 10 giờ làm việc là khoảng 60 lệnh/ngày, còn mỗi 5 phút là khoảng 120 lệnh/ngày: dư sức kể cả với page thử nghiệm (quỹ khoảng 200–400 lệnh/ngày khi chỉ 1–2 người nhắn). Nếu vẫn chạm giới hạn, app tự giãn chu kỳ (×2, tối đa ×4) và báo Zalo.

## Bảo mật

- Token được lưu **dạng rõ** trong `%APPDATA%\NhacTinFanpage\config.json` của user Windows đang dùng. Ai dùng được tài khoản Windows đó đều đọc được file này.
- Token **không** bao giờ ghi vào nhật ký hay thông báo lỗi (được che thành `***`). Nhật ký chỉ ghi "đổi Page Token", không ghi giá trị.
- App chỉ gọi đúng 2 nơi: `graph.facebook.com` và `bot-api.zaloplatforms.com`.
- **Repo và file exe không chứa token nào.** Token chỉ nằm trong `config.json` trên từng máy dùng app. Exe được build trên máy sạch của GitHub từ mã nguồn trong `src/`.
- **Chặn token lọt lên git, 3 lớp:** `scripts/check_secrets.py` dò theo mẫu token Facebook (`EAA…`), token bot Zalo (`số:chuỗi`), token gán cứng trong code, và file `config.json` / `.env`:
  1. **Git pre-commit hook** (cài bằng `scripts\cai_hook_git.bat`): commit có token bị chặn ngay trên máy.
  2. `scripts\chay_test.bat` chạy kiểm tra này trước khi chạy test.
  3. **GitHub Actions** chạy kiểm tra trước khi build. Có token thì không build, không phát hành.
- `.gitignore` chặn sẵn `config.json`, `*.env`, nhật ký và thư mục build.
- Page Token cho phép thao tác thay page trong phạm vi quyền đã cấp. Chỉ cấp đúng các quyền ở trên, và chỉ cho page cần theo dõi.

## Nhật ký và xử lý sự cố

- `%APPDATA%\NhacTinFanpage\nhat_ky.txt`: mỗi dòng có ngày giờ và phiên bản. Ghi: mở app (mở tay hay tự khởi động), bật/tắt, đổi cài đặt (không ghi token), số tin chưa đọc khi thay đổi, mỗi lần gửi Zalo, lỗi kèm **chi tiết kỹ thuật**. Quá 1 MB thì phần cũ được cất sang `nhat_ky_cu.txt`.
- `state.json` (cùng thư mục): nhớ đợt nhắc đang dở trong ngày, gồm số lần đã nhắc, giờ bắt đầu và số tin lần trước.
- `huong_dan.html` (cùng thư mục, mở bằng nút **Hướng dẫn**): phần cho nhân viên và phần cho người quản lý.

| Hiện tượng | Nguyên nhân thường gặp |
|---|---|
| Mục 1 – Token không còn dùng được | Đổi mật khẩu Facebook, mất quyền admin, gỡ app → tạo token mới |
| Mục 2 – Token thiếu quyền | Chưa *Thêm* đủ 4 quyền, hoặc token tạo trước khi thêm quyền |
| Mục 3 – Page ID không đúng | Dùng nhầm số trên link `profile.php?id=` |
| Mục 4 – Không gửi được Zalo | Sai token bot / Chat ID, hoặc người nhận chưa từng nhắn bot |
| Tin Zalo hiện ID thay vì tên page | Token thiếu `pages_read_engagement` và hộp thư đang trống |

## Phát triển và phát hành

```
nhac-tin-fanpage/
├── src/
│   ├── core.py               # logic: Facebook, Zalo, đếm tin, vòng theo dõi (không phụ thuộc giao diện)
│   ├── help_page.py          # trang Hướng dẫn (nút Hướng dẫn trong app + HUONG_DAN.html)
│   └── fanpage_alert.pyw     # giao diện tkinter, 1 bản mỗi máy, nhật ký
├── tests/
│   └── test_core.py          # unittest cho core (có server HTTP giả lập, không cần mạng)
├── scripts/
│   ├── chay_thu.bat          # chạy thử từ mã nguồn
│   ├── chay_test.bat         # chạy test
│   ├── build_exe.bat         # build trên máy mình → release\NhacTinFanpage\ (exe + HUONG_DAN.html)
│   ├── export_help.py        # xuất trang Hướng dẫn trong app ra HUONG_DAN.html
│   ├── check_secrets.py      # chặn token lọt vào repo (hook, test, CI)
│   ├── pre-commit            # git hook gọi check_secrets.py
│   ├── cai_hook_git.bat      # cài hook vào .git/hooks
│   └── _uv.bat               # dùng chung: tìm / tự cài uv
├── .github/
│   ├── workflows/ci.yml      # mỗi lần đẩy code / PR: chặn token + test
│   ├── workflows/release.yml # đẩy tag vX.Y.Z: chặn token + test + build exe + tạo Release
│   ├── ISSUE_TEMPLATE/       # mẫu báo lỗi (nhắc không dán token)
│   └── pull_request_template.md
├── requirements-build.in    # thư viện để build exe (đầu vào)
├── requirements-build.txt   # bản ghim phiên bản + hash, dùng khi build
├── CHANGELOG.md
├── CONTRIBUTING.md           # cách đóng góp
├── SECURITY.md               # token, báo lỗ hổng
├── LICENSE                   # MIT
└── README.md
```

Chạy kiểm tra token và test (Python 3.9+, không cần tkinter):

```bash
python scripts/check_secrets.py
python tests/test_core.py
```

Sau khi clone, chạy `scripts\cai_hook_git.bat` một lần để bật chặn token khi commit. Xem thêm [CONTRIBUTING.md](CONTRIBUTING.md) và [SECURITY.md](SECURITY.md).

**Phát hành bản mới:**

1. Sửa `APP_VERSION` trong `src/core.py`, ví dụ `1.1.0`.
2. Thêm mục `## [1.1.0] – ngày` vào `CHANGELOG.md`.
3. Commit, rồi đẩy tag:
   ```bash
   git tag v1.1.0
   git push origin main v1.1.0
   ```
4. GitHub Actions tự chạy test, build `NhacTinFanpage.exe` trên Windows và tạo Release (ghi chú phát hành lấy từ CHANGELOG). Nếu tag không khớp `APP_VERSION`, build dừng lại để tránh phát hành nhầm số.

Trên máy nhân viên, mở bản exe mới thì app hỏi rồi thay bản đang chạy; cài đặt giữ nguyên.

Một bản chạy giữ cổng `127.0.0.1:47811` làm khoá. Bản mở sau gửi lệnh `VERSION`, `SHOW <bản>` hoặc `QUIT <bản> <khoá>` qua cổng này. Bản đang chạy chỉ chịu tắt khi bản mới có số phiên bản lớn hơn **và** gửi đúng khoá trong `%APPDATA%\NhacTinFanpage\instance.key` (tạo ngẫu nhiên cho từng người dùng Windows), nên chương trình hay người dùng khác trên cùng máy không tắt ngầm được app.

## Tác giả và giấy phép

Tác giả: **Bảo** · <quocbaoit0808@gmail.com>. Góp ý, báo lỗi: mở [issue](../../issues) hoặc gửi email.

Phát hành theo giấy phép **MIT**, xem [LICENSE](LICENSE). Bạn được dùng, sửa và phân phối miễn phí, kể cả cho mục đích thương mại.

Dự án không liên kết với Meta hay Zalo. Facebook, Messenger và Zalo là thương hiệu của chủ sở hữu tương ứng.

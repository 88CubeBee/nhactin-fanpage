# Nhắc tin Fanpage

Ứng dụng Windows chạy ngầm, báo lên **Zalo** khi các fanpage Facebook có **tin nhắn chưa đọc trong ngày**,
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
- App chạy ngầm, có **icon lá cờ ở khay** (góc phải, cạnh đồng hồ). Mọi cài đặt làm trên **trang web của app** mở trong trình duyệt (Chrome, Edge…). Trang này chỉ mở được trên chính máy đó.
- Đóng trình duyệt **không** làm app dừng: app vẫn nhắc tới khi bấm **Thoát hẳn**.

---

## Mục lục

1. [Có gì mới ở bản 2.1](#có-gì-mới-ở-bản-21) · [bản 2.0](#có-gì-mới-ở-bản-20)
2. [Tính năng](#tính-năng)
3. [Cách hoạt động](#cách-hoạt-động)
4. [Người quản lý: chuẩn bị Facebook và Zalo](#người-quản-lý-chuẩn-bị-facebook-và-zalo)
5. [Nhân viên: cài và dùng](#nhân-viên-cài-và-dùng)
6. [Các trang trên giao diện](#các-trang-trên-giao-diện)
7. [Khách hay hỏi gì](#khách-hay-hỏi-gì)
8. [Lên bản mới](#lên-bản-mới)
9. [Giới hạn cần biết](#giới-hạn-cần-biết)
10. [Bảo mật](#bảo-mật)
11. [Dữ liệu, nhật ký và xử lý sự cố](#dữ-liệu-nhật-ký-và-xử-lý-sự-cố)
12. [Phát triển và phát hành](#phát-triển-và-phát-hành)
13. [Tác giả và giấy phép](#tác-giả-và-giấy-phép)

---

## Có gì mới ở bản 2.1

- **Nhiều bot Zalo.** Mỗi chi nhánh một bot riêng để danh sách nơi nhận không lẫn vào nhau. Nơi nhận thuộc bot đã tìm ra nó; mọi tin tới nơi đó do bot đó gửi.
- **Nhắc cả tin chưa đọc từ tối qua** tới giờ bạn đặt (mặc định 10:00), tin nhắc ghi thêm "(N khách từ tối qua)".
- **Trang Từ khoá gọn:** nhóm bên trái, cụm từ xếp A–Z chia cột bên phải; tìm có dấu hay không dấu đều ra; bấm × chỉ đưa vào **Chờ xoá**, bấm **Xác nhận xoá** mới xoá thật.
- **Hỏi lại bằng hộp của app** (không còn hộp xám của trình duyệt) trước khi xoá, tắt, thoát hẳn.
- **Bỏ chữ "Trạm":** dòng cuối tin bật/tắt/thoát chỉ là tên hiển thị bạn đặt, vd `— Giám thị`.
- **Hướng dẫn ngắn, tách bạch**, có nút **← Về giao diện app**.
- Lên từ 2.0 tự động, sao lưu `nhactin.db` trước khi chuyển. Chi tiết: [CHANGELOG.md](CHANGELOG.md).

## Có gì mới ở bản 2.0

- **Nhiều fanpage trong một app.** Mỗi page có nơi nhận, chu kỳ nhắc, giờ làm, mẫu tin riêng; bật/tắt từng page.
- **Giao diện web** thay cửa sổ cũ: mở từ icon lá cờ ở khay. Đóng trình duyệt app vẫn chạy.
- **Thêm page chỉ cần dán token**: app tự hỏi Facebook token thuộc page nào. Không cần gõ Page ID.
- **Nơi nhận chung**: danh sách người/nhóm Zalo dùng chung, mỗi page tick nơi nào nhận tin của nó.
- **Tên hiển thị** (trước gọi là tên trạm) thay dòng tên máy cũ. Tin bật/tắt/thoát kết thúc bằng dòng ký tên `— <tên hiển thị>` (vd `— Giám thị`). Mẫu tin dùng được biến `{tram}`.
- **Tin bật/tắt/thoát gộp**: một nơi nhận nhiều page chỉ nhận một tin liệt kê các page.
- **Khách hay hỏi gì** (page mới thêm tự bật, tắt được từng page): đếm khách hỏi về giá, đặt bàn, giao hàng… bằng bộ từ khoá trên máy. Không dùng AI, không lưu câu của khách, chỉ đọc nên không làm tin thành "đã xem".
- **Lên bản 2.0 không phải cài lại**: page, token, nơi nhận, mẫu tin, "Nhắc lần N" đang dở đều được chuyển sang.

## Tính năng

- **Nhắc tin chưa đọc:** mỗi *X* phút (mặc định 10) app đếm tin của từng page. Còn tin chưa đọc thì nhắc Zalo (Nhắc lần 1, 2…). Đọc hết thì báo "✅" một lần. Khách nhắn thêm giữa hai lần nhắc **không** sinh thêm tin báo.
- **Đếm theo khách và lượt nhắn, không đếm từng dòng:** khách gõ 100 dòng liền nhau vẫn chỉ là **1 lượt**. Các tin cách nhau dưới *Y* phút (mặc định 15) gộp thành 1 lượt. "Chờ từ" là giờ của tin chưa đọc **cũ nhất**.
- **Tắt/mở app không reset bộ đếm:** mở lại app trong cùng ngày thì nhắc tiếp từ lần *x+1*. Sang ngày mới thì đếm lại.
- **Kiểm tra ngay:** nút ở đầu trang của page, coi như đến hạn nhắc ngay lúc bấm.
- **Giờ làm việc** riêng từng page. Ngoài giờ app không gọi Facebook.
- **Một page lỗi không ảnh hưởng page khác:** token một page hỏng thì page đó báo lỗi, các page còn lại vẫn nhắc đúng giờ.
- **Báo trạng thái app lên Zalo:** bắt đầu theo dõi ▶️, tắt ⏸️, thoát ⏹️, cập nhật phiên bản 🔄. Tắt được ở *Cài đặt*.
- **Mỗi máy chỉ chạy 1 bản:** mở lại file exe thì chỉ mở giao diện. Mở bản mới hơn thì app hỏi rồi thay bản cũ (kể cả bản 1.x).
- **Báo khi có bản mới, cài khi bạn bấm:** mỗi ngày app hỏi GitHub một lần, hoặc ngay khi bấm **Kiểm tra bản mới**. Có bản mới: chấm nhỏ cạnh mục *Cài đặt*, dòng phiên bản ghi "có bản X", một dòng ở *Tổng quan*, và **1 tin Zalo** `🆕 CÓ BẢN MỚI …` cho mỗi bản. *Cài đặt → Bản mới* liệt kê thay đổi của mọi bản mới hơn và có nút **Tải và cài** (chỉ bản exe). App **không bao giờ** tự tải hay cài khi bạn chưa bấm. Tắt kiểm tra hằng ngày ở *Cài đặt → Bản mới*.
- **Tự mở cùng Windows** (tick ở *Cài đặt*): app chạy ngầm khi bật máy, không tự bật trình duyệt.
- **Icon lá cờ ở khay:** 🟧 cam = đang theo dõi, 🟥 đỏ = có tin chưa đọc hoặc có page lỗi, ⬜ xám = không page nào đang bật. Chuột phải: *Mở giao diện* / *Thoát hẳn*.
- **Tự chịu lỗi:** mất mạng thì thử lại sau 2 phút. Facebook giới hạn thì giãn chu kỳ. Token hỏng thì báo Zalo, tối đa 1 lần/giờ mỗi page.
- **Thông báo dễ hiểu:** câu ngắn tiếng Việt kèm "Mục số mấy" trong trang Hướng dẫn. Chi tiết kỹ thuật chỉ ghi vào nhật ký.

## Cách hoạt động

```
Mỗi page, mỗi X phút ──► Facebook: đọc danh sách hội thoại hôm nay (số tin chưa đọc + giờ tin)
                     ──► khách = hội thoại hôm nay còn tin chưa đọc; lượt = gộp tin cách nhau < Y phút
                     ──► còn tin (hoặc vừa đọc hết) ──► Zalo: gửi tới nơi nhận của page đó
Mỗi ngày một lần     ──► nếu bật: đọc tin hôm qua để đếm "khách hay hỏi gì"; hỏi GitHub có bản mới không
```

- Dùng **hỏi định kỳ**, không cần server công khai, chạy được trên máy văn phòng bình thường.
- Mọi thứ chạy trên máy của bạn. App chỉ gọi Facebook và Zalo, không gửi dữ liệu đi đâu khác.

## Người quản lý: chuẩn bị Facebook và Zalo

Hướng dẫn từng bước có hình chữ và tên nút tiếng Anh nằm trong **`HUONG_DAN.html`**, tab *Người quản lý*. Tóm tắt:

1. **Tạo "ứng dụng Meta"** ở <https://developers.facebook.com/apps/> → *Tạo ứng dụng* → trường hợp sử dụng *Tương tác với khách hàng trên Messenger from Meta* → *chưa kết nối hồ sơ doanh nghiệp*.
2. **Bật quyền** (Quyền và tính năng → mỗi quyền phải *Sẵn sàng thử nghiệm*): `pages_messaging`, `pages_read_engagement`, `pages_manage_metadata`, `pages_show_list`.
3. **Lấy Page Token** cho từng page: *Cài đặt API Messenger* → *Tạo mã truy cập* → *Kết nối* → tick các page → bấm *Tạo* cạnh từng page → sao chép. Kiểm hạn ở *Trình gỡ lỗi mã truy cập*: dòng *Hết hạn* phải là **Không bao giờ**.
4. **Tạo bot Zalo** bằng *Zalo Bot Creator* (hoặc <https://bot.zapps.me>) → sao chép **Token bot**. Muốn nhận tin trong nhóm thì thêm bot vào nhóm.

> App chỉ dùng cho **page của chính bạn** (bạn là admin page và admin ứng dụng Meta), nên mức *Standard Access* là đủ, không cần App Review.
> Quyền thêm vào sau chỉ có trong token **tạo sau đó**. Token mất hiệu lực khi chủ token đổi mật khẩu Facebook, mất quyền admin page hoặc gỡ ứng dụng khỏi page. Khi đó app báo Zalo.

## Nhân viên: cài và dùng

1. Giải nén zip vào chỗ cố định (ví dụ *Tài liệu*) → bấm đúp `NhacTinFanpage.exe`. Windows cảnh báo thì bấm *More info → Run anyway* (app chưa mua chữ ký số).
2. Trình duyệt mở trang của app. Vào **Cài đặt** → **Bot Zalo**: dán **Token bot Zalo** → **Lưu bot** (nhiều chi nhánh: **+ Thêm bot** cho mỗi bot). Đặt **Tên hiển thị cuối tin** (ví dụ `Giám thị`), tick **Tự mở cùng Windows** → Lưu.
3. Vào **Nơi nhận Zalo** → ở nhóm của bot muốn dùng bấm **Bắt đầu tìm** → trong 2 phút nhắn cho đúng bot đó từ mỗi nơi muốn nhận (trong nhóm: gõ `@`, **chọn bot trong danh sách**, gõ thêm chữ rồi gửi) → đặt tên dễ nhớ → Thêm → **Gửi thử**.
4. Về **Tổng quan** → **+ Thêm page** → dán Page Token → **Kiểm tra** → tick nơi nhận → **Thêm**. Làm lại cho từng page.
5. Chỉnh Windows để máy **không tự ngủ** trong giờ làm (Settings → System → Power → Sleep: Never).

Mở lại giao diện về sau: chuột phải icon lá cờ → **Mở giao diện**, hoặc bấm đúp lại file exe. Link giao diện chỉ dùng được một lần, nên lưu dấu trang rồi mở lại sẽ bị báo "Mở lại từ icon lá cờ ở khay".

## Các trang trên giao diện

| Trang | Dùng để |
|---|---|
| **Tổng quan** | Dòng tóm tắt (khách đang chờ, page có tin chưa đọc) + mỗi page một thẻ: tên, trạng thái, số khách chờ, lần kiểm tra tới, công tắc bật/tắt. Nút **+ Thêm page**. Đầu trang ghi số bản đang dùng; có bản mới thì ghi "v… · có bản …" và một dòng **🆕 Có bản mới** dẫn tới *Cài đặt → Bản mới*. Nút **Thoát app** nằm ở cuối **Cài đặt**. |
| **Trang của một page** | Đầu trang: trạng thái, công tắc Theo dõi, **Kiểm tra ngay**. Tab *Tổng quan* (khách chờ, top chủ đề, nơi nhận), tab *Khách hay hỏi gì*, tab *Cài đặt page* (nơi nhận chia theo bot, chu kỳ nhắc, gộp tin nhắn liền nhau, giờ làm, nhắc cả tin chưa đọc từ tối qua tới giờ đặt, báo khi đọc hết, mẫu tin chung hay riêng kèm xem trước tin Zalo thật, đổi token). |
| **Nơi nhận Zalo** | Chia nhóm theo bot: mỗi bot một tiêu đề, các người/nhóm Zalo của bot đó (nhận tin của page nào, loại tin gì; đổi tên, **Gửi thử**, xoá) và nút **Bắt đầu tìm** riêng của bot. Nơi tìm được thuộc bot đã tìm ra nó; tin tới nơi đó luôn do bot đó gửi. |
| **Từ khoá** | Bộ từ khoá của "Khách hay hỏi gì": nhóm bên trái, cụm từ A–Z chia cột bên phải, ô tìm (có dấu hay không đều ra); thêm nhiều cụm một lần bằng dấu phẩy; × đưa vào **Chờ xoá**, **Xác nhận xoá** mới xoá thật; xếp từ chưa phân loại vào nhóm hoặc bỏ qua; *Sửa hàng loạt* bằng file Excel (CSV). Chỉ cần viết cụm có dấu: khách gõ không dấu app vẫn khớp. |
| **Cài đặt** | Danh sách bot Zalo (mỗi bot: tên, mã che, số nơi nhận, **Kiểm tra**, **Đổi token**, **Đổi tên**, **Xoá** khi hết nơi nhận) và **+ Thêm bot**, tên hiển thị cuối tin, mẫu tin chung kèm xem trước, tin báo trạng thái app (xem ví dụ bật/tắt/thoát/cập nhật), tự mở cùng Windows, **Bản mới** (công tắc tự kiểm tra mỗi ngày, **Kiểm tra bản mới**, khung cuộn thay đổi của các bản mới hơn, **Tải và cài bản X**), **Thoát app**. Có bản mới thì mục *Cài đặt* trên menu có chấm nhỏ. |
| **Nhật ký** | Những việc app vừa làm và lỗi (không có token). |
| **Hướng dẫn** | Cùng nội dung với `HUONG_DAN.html`, mở được khi không có mạng. |

Hai tab cùng sửa một thứ: tab lưu sau sẽ được báo "Đã có thay đổi ở tab khác. Bấm Tải lại." thay vì ghi đè.

### Mẫu tin Zalo

Có **mẫu chung** (ở *Cài đặt*) và mỗi page có thể dùng **mẫu riêng**. Có khung xem trước. Để trống thì dùng mẫu mặc định:

```
🚩 {page} | {gio} (Nhắc lần {lan})
🔹 Khách chờ trả lời: {khach}
🔹 Lượt nhắn chưa đọc: {luot}
🔸 Chờ từ {cho_tu} ({cho_phut} phút)
```

| Biến | Ý nghĩa |
|---|---|
| `{page}` | tên fanpage |
| `{khach}` / `{luot}` / `{tin_chua_doc}` | số khách đang chờ / số lượt nhắn chưa đọc / số tin lẻ chưa đọc |
| `{gio}` / `{ngay}` | giờ `HH:MM` / ngày `dd/mm/yyyy` |
| `{lan}` | nhắc lần thứ mấy trong đợt |
| `{cho_tu}` / `{cho_phut}` | giờ tin chưa đọc cũ nhất / khách đã chờ bao nhiêu phút |
| `{tram}` | tên hiển thị (đặt ở *Cài đặt*) |
| `{may}` | tên máy Windows chạy app |

Biến gõ sai tên sẽ hiện nguyên chữ trong tin; khi lưu, app cảnh báo trước. Tin dài hơn 2000 ký tự (giới hạn của Zalo) bị cắt.

Tin bật/tắt/thoát có dạng cố định, gộp theo nơi nhận, mỗi page một dòng (tin bật kèm chu kỳ nhắc của page), dòng cuối là `— <tên hiển thị>`.

## Khách hay hỏi gì

Mặc định **tắt**. Bật riêng từng page (tab *Khách hay hỏi gì* → công tắc), vì app phải đọc nội dung tin khách.

- Mỗi ngày app đọc tin khách của **hôm trước**, so với bộ từ khoá quán ăn/đồ uống có sẵn (đặt bàn, thực đơn, giá, giao hàng, giờ mở cửa…) và **chỉ lưu số đếm**. Bấm **Đọc tin ngay** để không phải chờ.
- Đếm theo khách mỗi ngày: một khách hỏi giá 3 lần trong ngày vẫn tính 1.
- **Không dùng AI, không tốn phí, không gửi tin khách đi đâu.** App **không lưu câu của khách**, tên hay số điện thoại. Chỉ lưu số đếm và các từ 1–2 chữ chưa phân loại (tự xoá sau 13 tuần) để bạn xếp vào nhóm ở trang *Từ khoá*.
- Tên khách được bỏ bằng quy tắc đoán (1–2 chữ sau "tên, là, anh, chị, em, mình, tôi…"), nên thỉnh thoảng một tên viết kiểu khác vẫn có thể lọt vào danh sách từ chưa phân loại; thấy thì bấm *Bỏ qua* để xoá.
- Sáng thứ Hai, nơi nhận của page nhận **báo cáo tuần** trên Zalo: 5 nhóm được hỏi nhiều nhất.
- Facebook không cho đọc nội dung tin (thiếu quyền) thì trang ghi rõ, phần nhắc tin vẫn chạy bình thường.

## Lên bản mới

- **Biết có bản mới:** chấm nhỏ cạnh mục *Cài đặt*, dòng phiên bản `v2.1.0 · có bản 2.2.0` (đầu *Tổng quan* và *Cài đặt*), một dòng "🆕 Có bản mới" ở *Tổng quan*, và tin Zalo `🆕 CÓ BẢN MỚI`.
- **Xem thay đổi:** *Cài đặt → Bản mới* có khung cuộn liệt kê thay đổi của **mọi** bản mới hơn bản đang dùng (mới nhất trên cùng, kèm link "Xem đủ trên GitHub"). Nút **Kiểm tra bản mới** hỏi GitHub ngay, không chờ lần hỏi hằng ngày.
- **Tải và cài (bản exe):** bấm **Tải và cài bản X** → app hỏi lại → app tải zip từ GitHub, kiểm **kích thước và SHA-256** với số GitHub công bố, rồi thay file exe tại chỗ. Bản mới tự mở lên, thay bản cũ không hỏi, giữ nguyên page, token, nơi nhận và cài đặt, rồi mở giao diện trong **tab mới** (tab cũ đóng được). File sai thì app không cài và vẫn chạy bản cũ.
- **Không bao giờ tự cài:** không có gì được tải hay cài nếu bạn chưa bấm nút.
- **Tải tay** khi app báo lỗi (kèm link "Tải tay ở GitHub"), khi app nằm trong thư mục không ghi được (ví dụ `Program Files`), khi chạy từ mã nguồn, hoặc khi lên từ 1.x/2.0: tải ở [Releases](../../releases/latest), giải nén, mở exe mới (không cần tắt bản cũ trước). Cài đặt nằm ở `%APPDATA%\NhacTinFanpage` nên thư mục exe cũ xoá được.
- **Từ 2.0 lên 2.1:** chép đè file exe mới rồi mở. App tự chuyển bot đang dùng thành "bot 1", giữ mọi nơi nhận, và sao lưu `nhactin.db` thành `nhactin.db.bak-v1-<giờ>` trước khi chuyển.
- **Từ 1.x:** mở bản mới khi bản 1.x đang chạy: app hỏi **Thay bằng bản mới** → bản cũ tự tắt, bản mới chạy thay.
- Lần đầu chạy, app tự chuyển **page, token, nơi nhận (kèm tên), mẫu tin, chu kỳ, giờ làm và "Nhắc lần N" đang dở** từ 1.x sang. Không phải nhập lại gì.
- File cài đặt cũ giữ nguyên, kèm bản sao `config.v1-backup.json`, nên vẫn quay lại 1.x được.
- Tên hiển thị ban đầu là tên máy; đổi ở *Cài đặt*.
- Nơi nhận nhận 1 tin `🔄 CẬP NHẬT … Bản 1.x → 2.0.0, cài đặt giữ nguyên`.
- Giao diện báo **"Không chuyển được cài đặt cũ"**: tắt app, mở lại (app tự thử lại); vẫn bị thì gửi quản lý file `nhat_ky.txt`.

## Giới hạn cần biết

- **Qua 0 giờ:** mỗi page mặc định bật *nhắc cả tin chưa đọc từ hôm qua tới 10:00* (giờ Việt Nam): khách nhắn tối qua chưa ai đọc vẫn được nhắc sáng hôm sau tới giờ đó, tin nhắc mặc định ghi thêm "(N khách từ tối qua)". Đổi giờ hoặc tắt ở *Cài đặt page*; tắt thì giống bản 1.x (qua 0 giờ thôi nhắc tin hôm trước).
- **Giới hạn gọi Facebook:** khoảng 200 × số người tương tác mỗi 24 giờ và 2 lệnh/giây mỗi page. Mỗi lần đếm thường tốn 1 lệnh, nên đếm mỗi 10 phút trong 10 giờ là khoảng 60 lệnh/ngày mỗi page. Chạm giới hạn thì app tự giãn chu kỳ và báo Zalo.
- **Máy ngủ hoặc tắt** thì app không nhắc được.

## Bảo mật

- **Giao diện chỉ mở trên chính máy đó** (`127.0.0.1`), mỗi lần mở cần link dùng một lần do app tạo. Máy khác trong mạng không vào được.
- Token lưu trên máy, trong `%APPDATA%\NhacTinFanpage\nhactin.db`, **dạng rõ**: ai dùng được tài khoản Windows đó đều đọc được. Token **không bao giờ** hiện lại trên giao diện, trong nhật ký hay thông báo lỗi.
- App chỉ gọi: `graph.facebook.com`, `bot-api.zaloplatforms.com`, `api.github.com` (mỗi ngày 1 lần hoặc khi bấm **Kiểm tra bản mới**, chỉ đọc danh sách bản phát hành, không gửi dữ liệu gì của bạn; tắt kiểm tra hằng ngày ở *Cài đặt → Bản mới*), và **chỉ khi bấm Tải và cài**: `github.com`, `release-assets.githubusercontent.com`, `objects.githubusercontent.com` (tải file zip, qua https; chuyển hướng tới nơi khác thì app dừng).
- **Repo và file exe không chứa token nào.** Exe được build trên máy sạch của GitHub từ mã nguồn trong `src/`.
- Chặn token lọt lên git: `scripts/check_secrets.py` chạy ở git pre-commit hook (`scripts\cai_hook_git.bat`), trong `scripts\chay_test.bat` và trên GitHub Actions. `.gitignore` chặn sẵn `config.json`, `*.db`, nhật ký và thư mục build.
- Chi tiết: [SECURITY.md](SECURITY.md).

## Dữ liệu, nhật ký và xử lý sự cố

Mở thư mục dữ liệu: phím **Windows + R** → gõ `%APPDATA%\NhacTinFanpage` → Enter.

| File | Là gì |
|---|---|
| `nhactin.db` | Toàn bộ dữ liệu từ bản 2.0: page, token, nơi nhận, cài đặt, số thống kê, nhật ký. Không chứa nội dung tin của khách. |
| `nhat_ky.txt` | Nhật ký chi tiết (không có token). Quá 1 MB thì phần cũ chuyển sang `nhat_ky.txt.1`. |
| `config.json`, `state.json` | File của bản 1.x, giữ nguyên sau khi chuyển. |
| `nhactin.db.broken-…` | CSDL hỏng được app cất riêng rồi tạo mới (giao diện có báo). |
| `nhactin.db.bak-…` | Bản sao lưu tự tạo trước khi lên bản mới; giữ để quay lại bản cũ, xoá được khi bản mới chạy ổn. |

| Hiện tượng | Nguyên nhân thường gặp |
|---|---|
| Mục 1 – Token không còn dùng được | Đổi mật khẩu Facebook, mất quyền admin, gỡ ứng dụng Meta → tạo token mới, dán ở tab *Cài đặt* của page |
| Mục 2 – Token thiếu quyền | Chưa *Thêm* đủ quyền, hoặc token tạo trước khi thêm quyền |
| Mục 3 – Token không thuộc page | Dán nhầm token của page khác |
| Mục 4 – Không gửi được Zalo | Sai token bot, bot không còn trong nhóm, hoặc nơi nhận chưa từng nhắn bot |
| Mở link cũ bị báo "Mở lại từ icon lá cờ ở khay" | Link chỉ dùng một lần: mở lại từ icon hoặc bấm đúp file exe |

## Phát triển và phát hành

```
nhac-tin-fanpage/
├── src/
│   ├── nhactin_app.pyw       # khung app: khoá 1 bản/máy, icon khay, mở giao diện, thoát
│   ├── app_shell_helpers.py  # dựng mọi phần (build_services), tự mở cùng Windows, thứ tự thoát
│   ├── core.py               # Facebook, Zalo, đếm tin, vòng nhắc của một page
│   ├── store.py, store_schema.py   # CSDL SQLite nhactin.db
│   ├── page_runner.py        # chạy nhiều page song song, page lỗi không kéo page khác
│   ├── app_jobs.py           # việc nền hằng ngày (đọc tin, báo cáo tuần, dọn dữ liệu)
│   ├── topic_classifier.py, topic_jobs.py, topic_words_fnb.txt   # "khách hay hỏi gì" (từ khoá, không AI)
│   ├── migrate_v1.py         # chuyển cài đặt từ bản 1.x
│   ├── app_notices.py        # tin bật/tắt/thoát/cập nhật/có bản mới gộp theo nơi nhận
│   ├── update_check.py       # hỏi GitHub Releases (mỗi ngày / nút Kiểm tra bản mới), đọc mục "Thay đổi"
│   ├── self_update.py        # nút Tải và cài: tải zip, kiểm size + SHA-256, thay exe, mở bản mới
│   ├── web_server.py, web_api.py, web_auth.py, web/   # giao diện web cục bộ
│   ├── zalo_bots.py          # danh sách bot Zalo, bot nào gửi tới nơi nhận nào
│   ├── zalo_listener.py      # nút Bắt đầu tìm (thêm nơi nhận, theo từng bot)
│   ├── app_log.py            # nhật ký (che token)
│   └── help_page.py          # trang Hướng dẫn (giao diện + HUONG_DAN.html)
├── tests/                    # unittest, Facebook/Zalo giả (fake_servers.py), không cần mạng
├── scripts/                  # chay_thu.bat, xem_truoc_ban_moi.bat, chay_test.bat, build_exe.bat, check_secrets.py, hook git…
├── .github/workflows/        # ci.yml (mỗi lần đẩy code), release.yml (đẩy tag → build exe)
├── requirements-build.in/.txt
├── CHANGELOG.md · CONTRIBUTING.md · SECURITY.md · LICENSE
└── README.md
```

| Mục đích | Dùng gì |
|---|---|
| Chạy thử từ mã nguồn | `scripts\chay_thu.bat`. Luôn dùng thư mục dữ liệu riêng `%TEMP%\nhactin-dev` và cổng khoá 47911, nên **không đụng** dữ liệu thật hay app đang chạy thật. |
| Xem trước luồng "có bản mới" | `scripts\xem_truoc_ban_moi.bat`: mở exe trong `release\` (dữ liệu riêng `%TEMP%\nhactin-preview`, cổng khoá 47911) cùng máy chủ GitHub giả ([`scripts/gia_lap_ban_moi.py`](scripts/gia_lap_ban_moi.py)) báo có bản 2.3.0, ghi chú lấy từ mục `[Unreleased]` của CHANGELOG. Thêm `build` để build exe giả số bản 2.3.0 (từ bản sao `src`), nút **Tải và cài** lên bản đó thật. |
| Kiểm tra token + bộ test | `scripts\chay_test.bat` |
| Tự build trên máy mình | `scripts\build_exe.bat` → `release\NhacTinFanpage\` (exe + HUONG_DAN.html) |

Các script `.bat` tự dùng [uv](https://docs.astral.sh/uv/) (tự cài cho user nếu chưa có, không cần quyền admin) và bản Python portable có sẵn tkinter.

Chạy kiểm tra token và test (Python 3.12, không cần Windows):

```bash
python scripts/check_secrets.py
python -m unittest discover -s tests -p "test_*.py"
```

Test luôn chạy với thư mục dữ liệu tạm (`NHACTIN_DATA_DIR`) và cổng khoá 47911 (`NHACTIN_LOCK_PORT`). Tự chạy app bằng tay thì cũng đặt 2 biến này.

Sau khi clone, chạy `scripts\cai_hook_git.bat` một lần để bật chặn token khi commit. Xem thêm [CONTRIBUTING.md](CONTRIBUTING.md).

**Phát hành bản mới:**

1. Sửa `APP_VERSION` trong `src/core.py`, ví dụ `2.1.0`.
2. Thêm mục `## [2.1.0] – ngày` vào `CHANGELOG.md`, viết theo **quy ước ghi chú phát hành** bên dưới.
3. Commit, rồi đẩy tag:
   ```bash
   git tag v2.1.0
   git push origin main v2.1.0
   ```
4. GitHub Actions tự chạy test, build `NhacTinFanpage.exe` trên Windows và tạo Release: file `NhacTinFanpage-vX.Y.Z-windows.zip` + ghi chú có mục `### Thay đổi` lấy từ CHANGELOG ([release.yml](.github/workflows/release.yml)). Tag không khớp `APP_VERSION` thì build dừng.
5. Các máy đang chạy tự thấy bản mới trong vòng một ngày, hoặc ngay khi người dùng bấm **Kiểm tra bản mới**. App bỏ qua Release nháp, pre-release và tag không đúng dạng `vX.Y.Z`. Muốn phát hành thử mà không báo mọi máy thì đánh dấu Release là pre-release. Nút **Tải và cài** chỉ hiện khi Release có đúng file zip tên trên và GitHub công bố SHA-256 (`digest`) của nó; thiếu thì người dùng chỉ thấy cách tải tay.

**Quy ước ghi chú phát hành.** App hiện mục `### Thay đổi` của từng Release trong *Cài đặt → Bản mới* ([`update_check.parse_changes`](src/update_check.py)). Giữ đúng dạng:

```markdown
### Thay đổi
Một câu tóm tắt bản này.

- **Tiêu đề ngắn.** Chi tiết…
- **Tiêu đề khác.** Chi tiết…
```

App lấy câu tóm tắt và phần **in đậm** của từng gạch đầu dòng cấp ngoài (bỏ dấu `.` cuối); gạch không in đậm chỉ hiện 120 ký tự đầu, gạch con thụt vào bị bỏ. Sửa ghi chú tay trên GitHub thì vẫn giữ tiêu đề `### Thay đổi`.

**Thử luồng Tải và cài bằng exe thật** (không đụng GitHub): đặt `NHACTIN_DATA_DIR` (thư mục dữ liệu tạm) **và** `NHACTIN_UPDATE_API=http://127.0.0.1:<cổng>` trỏ tới máy chủ giả phục vụ API releases và file zip. Thiếu `NHACTIN_DATA_DIR`, hoặc địa chỉ không phải loopback kèm cổng, thì biến này bị bỏ qua ([`self_update.apply_test_override`](src/self_update.py)).

Một bản chạy giữ cổng `127.0.0.1:47811` làm khoá (giống 1.x). Bản mở sau gửi `VERSION`, `SHOW <bản>` hoặc `QUIT <bản> <khoá>`. Bản đang chạy chỉ chịu tắt khi bản mới có số phiên bản lớn hơn **và** gửi đúng khoá trong `%APPDATA%\NhacTinFanpage\instance.key`. Giao diện web dùng cổng 47812–47821 (cổng đầu tiên còn trống).

## Tác giả và giấy phép

Tác giả: **Bảo** · <quocbaoit0808@gmail.com>. Góp ý, báo lỗi: mở [issue](../../issues) hoặc gửi email.

Phát hành theo giấy phép **MIT**, xem [LICENSE](LICENSE). Bạn được dùng, sửa và phân phối miễn phí, kể cả cho mục đích thương mại.

Dự án không liên kết với Meta hay Zalo. Facebook, Messenger và Zalo là thương hiệu của chủ sở hữu tương ứng.

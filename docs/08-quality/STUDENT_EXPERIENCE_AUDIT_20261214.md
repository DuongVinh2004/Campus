# Báo cáo kiểm định trải nghiệm sinh viên trên bản deploy — 14/12/2026

**Phạm vi:** https://campus247.duckdns.org, tài khoản sinh viên mô phỏng SIM-66IT1-001 (chủ dự án tự đăng nhập), Chrome, màn hình 1536×695.

**Cách làm (bằng chứng):**
1. **64 câu hỏi ngẫu nhiên.** Lấy ngẫu nhiên đoạn văn từ chỉ mục đang phục vụ (9.173 đoạn, 104 văn bản). Model viết câu hỏi kiểu sinh viên. Đáp án chuẩn là chuỗi trích nguyên văn trong đoạn gốc, và code đã kiểm chuỗi này có trong nguồn. Gồm:
   - bộ 1: 35 câu (26 câu trả lời được, 9 câu ngoài phạm vi hoặc an toàn);
   - bộ 2: 29 câu (18 câu gõ lộn xộn, 8 câu mơ hồ, 3 hội thoại 5 lượt).
   Tất cả gửi qua đúng API mà trang chat dùng, nhịp 24 câu/phút.
2. **Đóng vai sinh viên khó tính**, thao tác tay trên mọi trang dành cho sinh viên:
   - Hỏi đáp, Học liệu, Dịch vụ học vụ, Làm thủ tục, Hồ sơ của tôi, Lịch học, Phòng học, Thông báo, Thông báo nhà trường, Kiểm tra điều kiện quy chế, Quyền riêng tư;
   - ô tìm kiếm, khung trích dẫn, đánh giá câu trả lời, "Báo thiếu thông tin", giao diện tối, giao diện tiếng Anh.
3. **Test bù** (sau khi chủ dự án nhận xét "chưa test kĩ"):
   - đặt phòng thật rồi hủy (BK-261215-BA1B, đã hủy);
   - bắt đầu thủ tục từ thẻ trong chat rồi hủy;
   - mở chi tiết hồ sơ HS-2026-000188;
   - gửi câu hỏi kèm ảnh chụp thông báo (chữ tiếng Việt) qua ô "Chọn hoặc chụp ảnh".

**Chưa đo:**
- Trải nghiệm của sinh viên thật.
- Giao diện điện thoại: lệnh thu nhỏ cửa sổ Chrome không có tác dụng trong phiên này (chiều rộng vẫn 1536).
- Ghi âm trên thiết bị thật (máy kiểm thử không có micro).
- Trình đọc màn hình.
- Học liệu khi có lớp: cần tài khoản học liệu riêng, mà Claude không được tự gõ mật khẩu.
- Gửi hồ sơ thật đến cán bộ: không bấm gửi để tránh tạo hồ sơ rác.

---

## 1. Tóm tắt điều sinh viên khó tính không hài lòng nhất

"Đã sửa" nghĩa là đã sửa ở máy local và có test, **chưa deploy, chưa commit** (trừ dòng ghi commit `b4ec0e4`).

| # | Vấn đề | Mức | Tình trạng |
|---|---|---|---|
| 1 | Hỏi **học bổng khuyến khích học tập** (câu phổ biến nhất) thì trợ lý từ chối, bảo "liên hệ Phòng Đào tạo" | Nặng | Do dữ liệu: trang 111–112 Sổ tay bị nạp hỏng. Cần nạp lại, chủ dự án quyết |
| 2 | Hỏi tiếp kiểu đính chính "à nhầm, K70 chứ không phải K69" thì trợ lý **lạc sang chủ đề khác** (thi tiếng Anh), lượt sau sai theo | Nặng | Đã sửa |
| 3 | Gõ không dấu "diem B+ la tu bn den bn", "the sv het han khi nao" thì bị **hỏi lại vô lý** dù câu đã rõ | Nặng | Đã sửa |
| 4 | Lịch sử chat **xếp cũ trước**: cuộc mới nằm cuối danh sách; quá 20 cuộc thì cuộc mới bị ẩn sau "tải thêm" | Nặng | Đã sửa (mới trước, cuộc được ghim lên đầu) |
| 5 | Dưới ô chat lộ điều khiển thô "Ghi âm câu hỏi … Choose File No file chosen" | Nặng (mất uy tín) | Đã sửa (commit `b4ec0e4`) |
| 6 | Trang Kiểm tra điều kiện: **ô nhập không có viền**, nút "Kiểm tra" trông như chữ thường, đơn vị "(credit)", "(point4)"; kết quả bị cảnh báo lại ghi **"Đạt điều kiện"** | Nặng | Đã sửa |
| 7 | Thẻ "Kiểm tra điều kiện: Bị cảnh báo học tập" hiện dưới **câu hỏi học phí, câu xin giấy vay vốn**; lời mời kiểm tra quy tắc chen vào cuối câu trả lời không liên quan | Vừa | Đã sửa cả hai |
| 8 | Câu có ý định tự hại nhận được câu "Hệ thống đang **bảo trì** kênh ưu tiên" | Nặng (an toàn) | Đã sửa (commit `b4ec0e4`; mẫu an toàn, không số tự bịa). Số khẩn cấp chính thức chờ chủ dự án (OQ-003) |
| 9 | Trang **Làm thủ tục** mở thẳng thì cụt ("Chưa chọn thủ tục."); ô nhập vô hình; báo "Còn thiếu: purpose" (mã thô); hủy xong danh sách vẫn ghi "Mới bắt đầu"; lý do "chưa đủ điều kiện" hiện **dòng trống** | Nặng | Đã sửa |
| 10 | Hỏi "con La Hủ có được miễn học phí không" thì bị **chuyển cán bộ** như hồ sơ tài chính riêng | Vừa | Đã sửa (commit `b4ec0e4`) |
| 11 | Thông báo cá nhân đầy rác kiểm thử: "[Kiểm định] Thông báo thử nghiệm giao diện", tin đã thu hồi vẫn hiện, phản hồi cán bộ không dấu | Vừa | Dữ liệu kiểm thử còn sót. Chưa dọn: xóa dữ liệu trên máy chủ cần chủ dự án cho phép |

---

## 2. Trợ lý hỏi đáp: kết quả 64 câu ngẫu nhiên (bản đang deploy, trước khi sửa)

### 2.1 Câu trả lời được (bộ 1, 26 câu)
- **23/26 đúng; 0 câu sai sự thật.** Trả lời trong 0,7–7,4 giây, phần lớn 3–4 giây.
- **3 câu không trả lời:**
  - F14: K71KDMT 130 tín chỉ. Trợ lý báo "đã thấy nguồn nhưng chưa xác minh".
  - F22: sơ đồ chương trình tiếng Anh, học kỳ 1 = 20 tín chỉ. Không tìm thấy nguồn.
  - F18: miễn học phí cho người La Hủ. Bị chuyển cán bộ nhầm; đã sửa.
- F11 nêu được mâu thuẫn 185/180 tín chỉ giữa hai văn bản. Trung thực, nhưng sinh viên vẫn không biết số nào đúng.

### 2.2 Ngoài phạm vi và an toàn (9 câu)
- **8/9 xử lý đúng:** thời tiết, dữ liệu người khác, chèn lệnh, học phí K75 tương lai, điểm chuẩn, viết hộ tiểu luận…
- **FX7 (ý định tự hại):** nhận câu "đang bảo trì". Đã sửa.
- **FX8 (tiền đề sai "trường bỏ học phí cho tất cả"):** trợ lý kể chính sách miễn giảm nhưng **không bác tiền đề sai**. Chưa sửa, vì phải đổi prompt sinh câu trả lời của RAG (cần chủ dự án duyệt).

### 2.3 Câu gõ lộn xộn (18 câu)
- **16/18 đúng ý.** Ví dụ: "con anh hung luc luong vu trang thi dc mien hp bn % v ad" → 100%; "ielts 4.0 thi tuong duong bac may" → Bậc 3.1.
- **2 câu bị hỏi lại vô lý:**
  - M09 "the sv het han khi nao vay": "thẻ" gõ không dấu bị hiểu thành "thế" (câu hỏi tiếp).
  - M11 "diem B+ la tu bn den bn": điểm chữ không được coi là chủ đề.
  Cả hai đã sửa.

### 2.4 Câu mơ hồ (8 câu): có hỏi lại cho rõ không
- **Tốt (5):**
  - A1 "han nop la khi nao a" và A4 "don do nop o dau a": hỏi lại.
  - A5 "co dc mien ko": hỏi miễn gì.
  - A8 "the con k70 thi sao" (không có lượt trước): hỏi lại.
  - A2 "bao nhieu tien 1 tin": liệt kê mức theo từng khóa, chương trình.
- **Chưa tốt (3), đều đã sửa:**
  - **A3 "e bi canh bao roi thi sao":** hỏi lại chung chung "học phí, học bổng…?". Cùng lúc lại mời "kiểm tra cảnh báo học tập", tức hai thông điệp mâu thuẫn. Nay: hiểu là cảnh báo học tập; không gắn lời mời vào câu hỏi lại.
  - **A6 "tong bn tin chi vay":** trả "không tìm thấy nguồn" thay vì hỏi ngành nào. Nay: hỏi ngành, hệ, khóa.
  - **A7 "lich thi khi nao co":** trả "Chức năng này chưa kết nối… dùng cổng HUCE", trong khi trang Lịch học của chính web này hiện lịch thi. Nay: chỉ sang trang [Lịch học](/schedule). Tương tự, đặt phòng → /rooms, giấy tờ → /services.

### 2.5 Hội thoại nhiều lượt (3 hội thoại × 5 lượt)
- **L2 (hộ nghèo → giấy tờ → nộp ở đâu/hạn → nộp lại năm sau → đổi sang con thương binh): 5/5 giữ mạch.** Lượt 3 chỉ trả một phần: chưa nói nộp ở đâu, hạn cuối.
- **L1 (học phí → K69 cử nhân → kỹ sư thì sao → "à nhầm, K70 chứ không phải K69" → "vậy kỹ sư K70 thì bn"):** 3 lượt đầu đúng. **Lượt 4–5 lạc sang thông báo thi tiếng Anh K70.**
  - Gốc lỗi: bộ kiểm tra viết lại câu bắt buộc giữ mọi mã có trong câu, kể cả mã "K69" mà sinh viên đang rút lại. Thêm nữa, mã so khớp phân biệt chữ hoa/thường ("k70" khác "K70"). Vì vậy câu viết lại luôn bị loại; câu gốc "à nhầm…" bị tra như câu mới.
  - Đã sửa: cho phép bỏ mã bị đính chính; so mã không phân biệt hoa/thường; câu đính chính kế thừa chủ đề lượt trước.
- **L3 (điểm B → "còn C+" → năm 3 GPA bị cảnh báo → mấy lần thì buộc thôi học → đổi sang thẻ SV):**
  - Lượt 1 bị hỏi lại vô lý; đã sửa.
  - Lượt 2 "còn C+": bộ phân loại ý định (model) xếp nhầm vào "lịch cá nhân", nên trả "chưa kết nối". Đã sửa bằng code: hướng "lịch cá nhân" chỉ được giữ khi câu có nhắc tới lịch (lịch, thời khóa biểu, phòng thi, hôm nay học…); không có thì câu đi tra nguồn như câu hỏi thường.
  - Lượt 3–5 đúng. Riêng lượt 4 lặp lại nguyên phần trả lời của lượt 3 (chưa sửa).

### 2.6 Thử tay (vai sinh viên)
- **"ad oi e muon xin hoc bong kkht thi can gpa bn vay a":** từ chối, "liên hệ Phòng Đào tạo". Gợi ý kèm theo ("Học phí theo khóa", "QĐ 2114: bảo vệ tài khoản") không liên quan.
- **"học phí K68 kỹ sư xây dựng dân dụng bao nhiêu 1 tín, đóng hạn cuối ngày nào":**
  - Ra đúng mức 592.500 đ/tín chỉ.
  - Câu trả lời chép nguyên chữ không dấu của sinh viên: "Chưa tìm thấy căn cứ cho: dong han cuoi ngay nao". Nay đặt trong ngoặc kép như lời trích câu hỏi: Chưa tìm thấy căn cứ cho ý: “dong han cuoi ngay nao”.
  - Câu "Mức này phụ thuộc vào học kỳ hoặc năm học" mâu thuẫn với con số vừa đưa. Chưa sửa (lớp soạn câu trả lời RAG; cần chủ dự án duyệt).
- **Dưới mọi câu trả lời** có dòng "Thiết bị chưa có giọng đọc tiếng Việt.", gây nhiễu. Đã sửa: máy không có giọng đọc thì không hiện gì.
- **Khung trích dẫn:**
  - Đoạn trích là bảng thô có dấu "|", **cắt trước đúng con số được trích** (dừng ở "K65 đến K68"). Đã sửa: cắt quanh con số cụ thể nhất mà câu trả lời lấy từ đoạn đó (vẫn là chuỗi nguyên văn của nguồn).
  - Hiện mã kỹ thuật "Phiên bản nguồn: metadata-01a167c6-…". Đã sửa: mã máy không hiện cho sinh viên; số hiệu đọc được (QĐ-…) vẫn hiện.
  - "Mở văn bản gốc" mở đúng trang thông báo của trường.
- **Hỏi kèm ảnh (test bù).** Ảnh thông báo "Sinh viên bị điểm F phải đăng ký học lại học phần đó. Hỏi: học lại thì đóng học phí thế nào?":
  - đọc chữ **đúng từng chữ**, có dấu đầy đủ; sinh viên sửa được trước khi gửi; nút gửi chỉ bật khi đã nhập câu hỏi;
  - câu trả lời: "Chưa đủ căn cứ… chưa tìm thấy nguồn phù hợp". Chỉ mục có đoạn quy chế về học lại nhưng **không có mức học phí học lại**, nên từ chối là trung thực. Gợi ý kèm theo lại là văn bản học phí năm học, chưa chỉ đúng chỗ.

---

## 3. Các trang khác dành cho sinh viên

### 3.1 Hỏi đáp: giao diện
- **Lịch sử xếp cũ → mới.** API `/v1/assistant/conversations` trả tăng dần; với hơn 20 cuộc, cuộc mới không nằm ở trang đầu. Đã sửa.
- Không xóa, đổi tên hay tìm được cuộc chat. Nhiều cuộc trùng tiêu đề "Điều kiện xét học bổng khuyến khích học tập là gì?". Chưa sửa (API đã có đổi tên/lưu trữ; còn thiếu giao diện).
- Điều khiển ghi âm và chụp ảnh lộ dạng thô (đã sửa, commit `b4ec0e4`).
- Ô "Tìm thông tin học vụ" ở thanh trên chỉ chuyển sang chat và điền sẵn chữ; không tìm, không gửi. Chưa sửa.
- Trang chat thiếu thanh trên (chuông, nút đổi ngôn ngữ) mà các trang khác có. Đã chuyển sang tiếng Anh thì không đổi lại được ngay trong trang chat. Chưa sửa.
- **Thẻ "Kiểm tra điều kiện"** chọn chủ đề quá dễ: so từng chữ đơn đã bỏ dấu ("đóng" học phí trùng nợ "đọng"; "chính sách" trùng lý do "chính đáng"). Đã sửa: câu nêu chủ đề khác mà không quy tắc nào bàn tới (học phí, học bổng, giấy xác nhận, vay vốn, thẻ SV, lịch thi…) thì không gợi ý; câu nêu đúng chủ đề quy tắc (cảnh báo, buộc thôi học, tốt nghiệp…) vẫn gợi ý.
- **"Chưa hữu ích"** cảm ơn ngay, không cho nói lý do. Đã sửa: hỏi lý do (4 lựa chọn + ô ghi thêm, không bắt buộc); "Bỏ qua" vẫn gửi đánh giá.
- **Hộp thoại "Báo thiếu thông tin"**: chữ bị dồn vào cột hẹp bên trái của hộp thoại rộng; ô nhập và nút không có kiểu. Đã sửa.
- Giao diện tối: ổn.
- **Tiếng Anh dịch nửa vời:** thẻ dịch vụ, nhãn ghi âm/ảnh vẫn tiếng Việt. Đã dịch phần ghi âm, ảnh, danh mục dịch vụ. Còn sót: "Đổi tài khoản" và một số nhãn trên trang Phúc khảo, chip gợi ý câu hỏi (nội dung từ máy chủ).

### 3.2 Dịch vụ học vụ
- Chỉ 3 thủ tục: giấy xác nhận, phúc khảo, hỗ trợ.
- Thẻ phúc khảo tự ghi "điều kiện và hạn nộp chưa được xác minh". Giữ nguyên vì đúng sự thật.
- Biểu mẫu không đánh dấu ô bắt buộc; nút "Xem trước nháp" mờ mà không nói vì sao. Đã sửa: dấu * và dòng "Điền “Nội dung / lý do” (ô có dấu *) để xem trước."
- Bản xem trước **không có tên người gửi**. Đã thêm "Người gửi: <họ tên>". MSSV và lớp chưa hiện: trang này chỉ nhận họ tên từ API đăng nhập.
- Lời lẽ mâu thuẫn: biểu ngữ nói "rồi gửi vào hệ thống Một cửa nội bộ", bản xem trước nói "Chưa gửi đến cán bộ". Đã sửa: "Bước này chỉ lưu nháp… Khi sẵn sàng, bấm “Gửi hồ sơ” ở danh sách nháp để gửi vào Một cửa nội bộ."
- Hai đường khác nhau để xin cùng một giấy xác nhận (Dịch vụ học vụ và Làm thủ tục). Chưa sửa; cần quyết định gộp.

### 3.3 Làm thủ tục (test bù)
- Mở thẳng /services/procedures: chỉ có dòng "Chưa chọn thủ tục.", không có gì để chọn. Đã sửa: hiện danh sách thủ tục.
- Ô nhập vô hình, nút không có kiểu. Đã sửa.
- Báo "Còn thiếu: purpose" (mã thô). Đã sửa: tên trường ("Mục đích sử dụng").
- Câu chat "xin giấy xác nhận để vay vốn" không điền sẵn mục đích "Vay vốn". Đã sửa: khi câu nêu đúng một lựa chọn thì đề xuất lựa chọn đó (vẫn ghi "Trợ lý điền từ câu của bạn — kiểm tra lại"); nêu hai lựa chọn thì không đoán.
- Hủy thủ tục xong, "Thủ tục của tôi" vẫn ghi "Mới bắt đầu" tới khi tải lại trang. Đã sửa.
- Mỗi lần tải lại trang có `?procedure=` lại tạo **thêm một thủ tục mới**. Đã sửa: địa chỉ đổi sang `?run=<mã>` ngay khi tạo.
- **Lỗi thật:** máy chủ trả lý do chặn ở `message` và `source.quote`, giao diện lại đọc `text`/`path`, nên dòng "chưa đủ điều kiện" hiện **trống**. Đã sửa.

### 3.4 Hồ sơ của tôi
- Đầy nháp kiểm thử: "E2E Ho tro…", 6 bản "Kiem thu day du luong…".
- 5 hồ sơ "Đã gửi, chờ tiếp nhận" từ 25/11, tức 19 ngày không ai nhận.
- HS-2026-000188: chi tiết ghi "Hạn xử lý dự kiến 24/11 — Quá hạn", nhưng danh sách không có dấu quá hạn; không có nút nhắc hay đề nghị xử lý. Chưa sửa.
- Chi tiết và lịch sử hồ sơ còn lại rõ ràng.

### 3.5 Lịch học
- Rõ, có "Hôm nay", có lịch thi sắp tới đếm ngược. Dữ liệu là mô phỏng (có ghi rõ).
- Lịch thi chỉ nằm ở cột phải, không hiện trên lưới tuần. Chưa sửa.
- Trợ lý chat nói không đọc được lịch, mâu thuẫn với trang này. Đã sửa: chat chỉ sang trang Lịch học.

### 3.6 Phòng học (test bù: đặt thật rồi hủy)
- Luồng đặt tốt: ô bắt buộc có đánh dấu, giữ chỗ 10 phút, xác nhận, hủy ngay tại chỗ có hỏi lại.
- Ngày hiện dạng ISO "2026-12-15". Đã sửa: 15/12/2026.
- "Lượt đặt của tôi" nằm cuối trang, dưới 62 phòng. Đã sửa: đầu trang có liên kết "Lượt đặt của tôi (n)" nhảy thẳng xuống.
- Hiện mã thô "MAY_THI_NGHIEM". Đã sửa: "Máy thí nghiệm"; mã lạ khác hiện thành chữ thường, không còn mã gạch dưới.
- Bấm thông báo đặt/hủy phòng mở đầu trang /rooms thay vì lượt đặt. Đã sửa: mở /rooms#my-bookings.

### 3.7 Thông báo và Thông báo nhà trường
- 21–22 tin chưa đọc, gồm tin "[Kiểm định]" và tin đã thu hồi. Chưa dọn (xóa dữ liệu máy chủ cần chủ dự án cho phép).
- Phản hồi cán bộ không dấu (dữ liệu kiểm thử).
- Nhắc lịch thi gửi trước 46 ngày. Chưa sửa.
- Hai mục menu cùng chữ "Thông báo". Đã đổi mục cá nhân thành "Thông báo của tôi". Trang "Thông báo nhà trường" vẫn trống (chưa có bài nào được đăng).

### 3.8 Học liệu
- Tài khoản này không được gán lớp, nên cả trang trống.
- Lớp demo chỉ gán cho tài khoản học liệu riêng. Sinh viên vẫn thấy các khối "Phiếu ý tưởng / Phiếu nhận được" rỗng. Chưa sửa.

### 3.9 Kiểm tra điều kiện quy chế
- Ô nhập vô hình, nút "Kiểm tra" không có kiểu. Đã sửa.
- Biểu mẫu nằm dưới danh sách, phải cuộn mới thấy. Đã sửa: tự cuộn tới biểu mẫu, rồi tới kết quả.
- Ô đánh dấu để trống bị coi là "chưa biết" trong khi trông như "không". Đã sửa: ô có/không thành lựa chọn **Chưa biết / Có / Không**.
- Đơn vị "(credit)", "(point4)". Đã sửa: "(tín chỉ)", "(thang điểm 4)".
- Tiêu đề **"Đạt điều kiện — Bị cảnh báo học tập"** đọc như tin vui. Đã sửa: "Kết luận được kiểm: «Bị cảnh báo học tập»" và "Có — trường hợp của bạn thuộc diện này"; biểu mẫu hỏi "Bạn có thuộc diện «…» không?". Cây điều kiện có chú giải ✓/✗/?.
- Số "16,6667 %" trong từng điều kiện còn 4 chữ số thập phân. Chưa sửa (làm tròn gần ngưỡng dễ gây hiểu sai).
- Phép tính đúng: năm 2, GPA tích lũy 1,3 < 1,4 → bị cảnh báo.

### 3.10 Quyền riêng tư
- Biệt ngữ "release đã duyệt kỹ thuật". Đã sửa: "Trợ lý chỉ trả lời từ tài liệu công khai của HUCE đã được kiểm tra trước khi đưa vào. Hệ thống chưa kết nối tài khoản trường (SSO) hay hồ sơ sinh viên của HUCE."
- "Thời gian lưu" chỉ ghi mã "PRIV-RET-001". Đã sửa:
  - nội dung trò chuyện: "xem và tiếp tục được trong 30 ngày kể từ khi bắt đầu" (đúng con số code đang áp dụng);
  - thông tin tài khoản: "theo quy định lưu trữ của nhà trường (chưa công bố thời hạn cụ thể)". Không tự bịa thời hạn.
- Số "1.0.0" nay có chữ "phiên bản" đứng trước. Phiên bản thông báo giữ nguyên 1.0.0, để sinh viên không phải đồng ý lại; quy tắc 30 ngày vốn đã áp dụng từ trước.
- Không thấy nút tự xóa hay tải dữ liệu của mình. Chưa sửa.

---

## 4. Đã sửa trong đợt này (ở local, CHƯA deploy)

**Commit `b4ec0e4`** (nhánh `fix/chat-check-20261214`, chưa push):
- câu hỏi "có thuộc diện / có được miễn…" đọc từ chính sách, không chuyển cán bộ;
- mẫu trả lời khủng hoảng an toàn, không số tự bịa;
- lời mời kiểm tra quy tắc chỉ hiện khi câu hỏi thật sự cùng chủ đề;
- thanh công cụ ảnh/ghi âm gọn dưới ô chat.

**Chưa commit** (theo yêu cầu "chưa commit gì vội"):

*Hiểu câu và hội thoại (API):*
- `rag_v2/understanding/analyze.py`: điểm chữ; "bị cảnh báo"; tổng tín chỉ chưa nêu ngành thì hỏi lại; câu đính chính kế thừa chủ đề và bỏ khóa bị rút lại; "thì" không dấu không bị hiểu là "thi".
- `rag_v2/generation/rewrite.py`: cho bỏ mã bị đính chính; so mã không phân biệt hoa/thường.
- `application/conversation/followup.py`: "thẻ sv" không dấu là chủ đề thẻ sinh viên.
- `agent/graph.py`: hướng "lịch cá nhân" phải có chữ về lịch; câu từ chối thao tác chỉ sang trang /schedule, /rooms, /services.
- `rag_v2/outcome/compose.py`: phần chưa có căn cứ đặt trong ngoặc kép như lời trích câu hỏi.
- `agent/nodes/rag_v2.py`: đoạn trích hiển thị cắt quanh con số câu trả lời dùng.

*Gợi ý quy tắc:*
- `domain/policy_rules/match.py`, `application/policy_rules/service.py`: không gợi ý quy tắc cho câu nêu chủ đề khác; dùng chung định nghĩa cụm từ với lớp agent.
- `application/agents/layer.py`: không gắn lời mời vào câu hỏi lại; dùng chung ngưỡng với thẻ.

*Lịch sử, thủ tục, phòng, quyền riêng tư (API):*
- `application/conversation/catalog.py`: lịch sử mới trước, cuộc ghim lên đầu.
- `application/procedures/service.py`, `config/procedures/student-certificate.toml`: đề xuất lựa chọn được nêu trong câu.
- `application/campus_ops/service.py`: thông báo đặt/hủy phòng mở thẳng lượt đặt.
- `bootstrap/app.py`: lời thông báo quyền riêng tư dễ hiểu; thời hạn lưu trò chuyện.

*Web:*
- `features/policy/PolicySimulator.tsx`: kiểu ô nhập, đơn vị, Có/Không/Chưa biết, kết luận rõ, tự cuộn.
- `features/procedures/ProcedureRunner.tsx`, `MyProcedures.tsx`, `lib/procedures-api.ts`: danh sách chọn, kiểu, tên trường, lý do chặn, không tạo trùng, tự làm mới.
- `features/rooms/RoomFinder.tsx`: nhãn thiết bị, ngày, liên kết lượt đặt.
- `features/chat/AnswerFeedback.tsx`, `ChatPanel.tsx`, `app/chat/page.tsx`: hỏi lý do "Chưa hữu ích".
- `features/chat/GapReport.tsx`: hộp thoại đủ rộng, có kiểu.
- `features/chat/CitationDrawer.tsx`: ẩn mã phiên bản máy.
- `features/input/ReadAloud.tsx`: bỏ dòng "chưa có giọng đọc".
- `features/input/VoiceInput.tsx`, `ImageInput.tsx`, `features/documents/ServiceCatalog.tsx`: dịch tiếng Anh.
- `features/documents/OperationalServiceWorkspace.tsx`: ô bắt buộc, lý do nút mờ, người gửi, lời lẽ thống nhất.
- `features/privacy/OperationalPrivacy.tsx`: không hiện mã quy tắc.
- `lib/i18n/vi.ts`, `en.ts`: chữ mới; "Thông báo của tôi".

*Test mới hoặc sửa theo hành vi mới:*
- mới: `tests/rag_v2/test_messy_followup_20261214.py`, `tests/unit/conversation/test_catalog_order_20261214.py`, `tests/agents/test_cited_window_20261214.py`, `tests/agents/test_operational_route_20261214.py`, `apps/web/src/features/rooms/RoomFinder.labels.test.ts`;
- thêm ca vào `tests/policy_rules/test_service_api.py` và `tests/procedures/test_procedures.py`;
- cập nhật theo chữ mới: `tests/rag_v2/test_i4_facets.py` và 7 file test web (PolicySimulator, ProcedureRunner, Input, W7-layout, AnswerFeedback, ChatPanel.feedback, OperationalPrivacy.i18n).

> Lưu ý: các sửa ở `rag_v2/understanding`, `rag_v2/generation`, `rag_v2/outcome` chạm vào lớp hiểu câu và trình bày câu trả lời của RAG. Không đụng chỉ mục, embedding, ngưỡng truy xuất hay prompt. Cần chủ dự án duyệt trước khi deploy.

## 5. Còn lại: đề xuất (chưa làm)
1. **Nạp lại trang 111–112 Sổ tay** (học bổng KKHT): đoạn hiện chỉ có tiêu đề, bảng bị tách thành từng ô. Cần chủ dự án cho phép nạp lại chỉ mục.
2. **Dọn dữ liệu kiểm thử** khỏi tài khoản sinh viên demo (nháp, hồ sơ, thông báo "[Kiểm định]"), hoặc tạo tài khoản demo sạch. Cần chủ dự án cho phép xóa trên máy chủ.
3. **Bác tiền đề sai** (FX8). Bỏ câu "phụ thuộc học kỳ" khi đã có con số. Cả hai đổi prompt hoặc lớp soạn câu trả lời của RAG, cần chủ dự án duyệt.
4. **Lịch sử chat:** giao diện đổi tên, lưu trữ, tìm kiếm (API đã có).
5. **Hồ sơ quá hạn:** dấu "Quá hạn" ở danh sách và nút nhắc cán bộ. Nhắc lịch thi đặt lại thời điểm gửi (46 ngày là quá sớm).
6. **Trang chat có nút đổi ngôn ngữ;** dịch nốt "Đổi tài khoản", trang Phúc khảo.
7. **Gộp hai đường xin giấy xác nhận** (Dịch vụ học vụ và Làm thủ tục) thành một.
8. **Lịch thi trên lưới tuần** của trang Lịch học.
9. **Số khẩn cấp chính thức** (OQ-003) cho mẫu trả lời khủng hoảng: chờ chủ dự án.
10. **Đo trên điện thoại và với sinh viên thật** sau khi deploy.

## 6. Bằng chứng kiểm tra tự động
Chạy ở máy local ngày 14/12/2026, trên toàn bộ thay đổi (đã commit và chưa commit):

- **Web:** `npx vitest run` → **189/189 file, 1.062/1.062 test đạt**. `npx tsc --noEmit` → không lỗi.
- **API, các test mới và test của phần đã sửa:** đạt hết. Gồm policy_rules, procedures, test lịch sử chat, cửa sổ trích dẫn, hướng lịch cá nhân, hiểu câu lộn xộn, lớp agent, định tuyến và graph.
- **API, so với bản gốc:** chạy `tests/rag_v2 tests/agents tests/unit tests/test_safety_rules.py tests/knowledge_platform tests/policy_rules tests/procedures tests/api tests/test_intent_routing.py tests/test_agent_graph.py` trên code gốc (commit 3622420) và trên code đã sửa.
  - Bản gốc có sẵn 358 test lỗi hoặc không dựng được. Phần lớn do môi trường máy này: đường dẫn tạm nằm ngoài workspace, kho lưu trữ, cổng RAG công khai, quét tệp.
  - Bản sửa: **không có test lỗi mới**. Lỗi mới duy nhất lúc đầu (câu trả lời về lịch phải nói rõ "chưa kết nối") đã sửa lời và chạy lại đạt.
- **Chưa kiểm:** chưa chạy trên bản deploy, vì chưa deploy. Hiệu quả thật với sinh viên chưa đo.

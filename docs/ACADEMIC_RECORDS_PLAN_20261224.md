# Kế hoạch: lớp của tôi, điểm danh, sổ điểm, hồ sơ và tài khoản

Ngày lập: 24/12/2026. Trạng thái: **đợt 1 đã làm xong trên nhánh `feat/academic-records`, công tắc tắt, chưa đưa lên máy chủ**; kết quả ở mục 16. Các mục 1–15 giữ nguyên như lúc được duyệt. Gốc khảo sát: commit `5225cebd`.

Chỗ nào ghi "đề xuất" là lựa chọn của kế hoạch, chưa có văn bản của trường; chỗ nào có căn cứ thì ghi rõ điều khoản.

Viết tắt: QĐ 1486 = Quy chế đào tạo HUCE (Quyết định 1486 ngày 06/11/2023). QĐ 2114 = Quy chế an toàn thông tin (31/12/2024). ST = Sổ tay sinh viên 2026–2027. QLĐT = Phòng Quản lý đào tạo.

---

## 1. Mục tiêu

Người dùng làm được các việc sau trên bản web:

| Vai trò | Làm được |
|---|---|
| Giảng viên | Biết mình dạy lớp nào, lớp có ai (kèm mã sinh viên); điểm danh từng buổi; xử lý đơn xin nghỉ; nhập và gửi duyệt điểm |
| Sinh viên | Biết mình học lớp nào, cùng lớp có ai (kèm mã sinh viên); xem điểm danh, điểm và điểm trung bình của chính mình; gửi đơn xin nghỉ |
| Trưởng bộ môn | Đặt cơ cấu điểm của học phần; duyệt hoặc trả lại bảng điểm |
| Phòng QLĐT | Theo dõi tiến độ nhập điểm, công bố điểm, xử lý sửa điểm, tra hồ sơ sinh viên |
| Quản trị hệ thống | Tạo, sửa, khóa tài khoản và cấp lại mật khẩu mà không phải sửa tệp trên máy chủ |
| Mọi người | Có trang thông tin cá nhân và tự đổi mật khẩu |

### 1.1 Phạm vi

- **Đợt 1** (kế hoạch này mô tả đủ để làm ngay): tài khoản và mật khẩu; thông tin cá nhân; lớp của tôi; điểm danh và đơn xin nghỉ; sổ điểm và duyệt điểm; bảng điểm cá nhân; hồ sơ sinh viên cho cán bộ.
- **Đợt 2** (mục 14, mới ở mức khung): chương trình đào tạo của tôi, tiến độ và cảnh báo học tập; cố vấn học tập; bài tập; danh sách dự thi.
- **Không làm trong hai đợt này**: học phí, học bổng, điểm rèn luyện, ký túc xá, thư viện, thẻ sinh viên số, điểm danh bằng QR, khảo sát giảng viên, đồ án và thực tập, kết nối cổng sinh viên thật.

### 1.2 Giới hạn phải nói rõ với người dùng

Dự án chưa nối hệ thống của HUCE. Điểm danh, điểm và hồ sơ trong đợt này là **dữ liệu mô phỏng**, có nhãn trên màn hình, trong tệp xuất và trong câu trả lời của trợ lý. Bảng điểm trên ứng dụng không thay bảng điểm do trường cấp.

---

## 2. Hiện trạng đã kiểm

Số liệu đọc từ kho dữ liệu máy local (chỉ đọc) và từ mã nguồn ngày 24/12/2026.

| Phần | Hiện có | Còn thiếu |
|---|---|---|
| Lớp học phần | 53 lớp mở ở HK1 và 48 lớp ở HK2 năm 2026–2027, 21 giảng viên | Giảng viên không có trang danh sách lớp mình dạy |
| Ghi danh | 260 và 246 đăng ký còn hiệu lực, 41 sinh viên. Cả 41 sinh viên và 21 giảng viên đều có tài khoản | Không ai ngoài QLĐT xem được danh sách lớp |
| Thành viên lớp học liệu | API cho giảng viên xem thành viên đã chạy | Giao diện chỉ hiện cho quản trị; không có mã sinh viên |
| Buổi học | Mỗi buổi có khóa cố định `meeting_key`, không đổi khi dời lịch; buổi hủy không sinh ra | Chưa có điểm danh |
| Điểm | Không có bảng nào. Kiểm tiên quyết dùng điểm giả lập (`simulated_grades.py`) | Toàn bộ |
| Hồ sơ cá nhân | Tên, vai trò, mã | Ngày sinh, liên hệ, liên hệ khẩn cấp; trang hồ sơ |
| Tài khoản | Đọc từ ba tệp JSON; quản trị chỉ khóa và mở khóa được | Tạo, sửa, đổi mật khẩu, cấp lại mật khẩu, xem phiên đăng nhập |
| Trưởng bộ môn | Cả 6 bộ môn có lớp mở đều có trưởng bộ môn; họ cũng là giảng viên | Cần quy tắc khi trưởng bộ môn duyệt lớp của chính mình |
| Thời lượng học phần | Cột `trn_courses.hours` **trống ở cả 102 học phần** | Phải tính mẫu số 20% từ thời khóa biểu (mục 6.1) |

Mốc thời gian: HK1 2026–2027 bắt đầu 07/09/2026, dạy 15 tuần nên đã dạy xong ngày 20/12/2026 và đang ở tuần thi. HK2 bắt đầu 15/02/2027. Vì vậy dữ liệu mẫu phải có điểm danh HK1 đã hoàn tất, còn HK2 để trống cho dùng thật (mục 11).

---

## 3. Căn cứ quy chế

| Nội dung | Căn cứ | Dùng ở đâu |
|---|---|---|
| Tối thiểu 2 điểm thành phần, trừ học phần 1 tín chỉ; số lượng, hình thức, trọng số theo đề cương | QĐ 1486 Điều 9.1 | Cơ cấu điểm |
| Điểm thành phần thang 10, làm tròn 1 chữ số; điểm học phần là tổng có trọng số, làm tròn 1 chữ số | Điều 9.1 | Tính điểm |
| Vắng thi không lý do: điểm 0. Có lý do: làm đơn gửi QLĐT qua khoa, thi đợt khác, tính là lần đầu | Điều 9.2 | Trạng thái vắng thi, hoãn thi |
| Nghỉ không lý do quá 20% thời lượng thiết kế: điểm F | Điều 9.3 | Cảnh báo và đề nghị F |
| A, B+, B, C+, C, D+, D, F; P từ 5,0; I, X, R | Điều 9.4 | Điểm chữ |
| Học lại học phần trượt: lần cuối là chính thức. Học cải thiện: lần cao nhất là chính thức | Điều 9.5 | Bảng điểm |
| Tổ chức thi, chấm thi, phúc tra có quy định riêng | Điều 9.7 | Quy định đó **không có trong dự án** |
| Điểm trung bình, quy đổi thang 4, xếp loại, trình độ năm học; học phần ngoài chương trình không tính | Điều 10 | Bảng điểm |
| Phúc khảo: hạn 10 ngày làm việc từ khi công bố điểm thi; không áp dụng cho thi vấn đáp, thực hành; có lệ phí | ST tr. 61 | Phúc khảo |
| Sinh viên tra cứu được điều kiện dự thi | ST tr. 60 | Màn hình điểm danh của sinh viên |
| Trưởng bộ môn phân công giảng dạy | Điều 8.3 | Vai trò duyệt điểm (suy từ đây, xem dưới) |
| Mật khẩu tối thiểu 8 ký tự, có chữ thường, chữ hoa, số, ký tự đặc biệt | QĐ 2114 Điều 10.1 | Đổi mật khẩu |
| QLĐT lưu trữ bảng điểm gốc vĩnh viễn | QĐ 1486 Điều 21.2 | Không xóa điểm đã công bố |

**Chưa tìm thấy căn cứ** trong tài liệu dự án có: ai duyệt điểm, hạn nhập điểm, hạn sửa điểm danh, thế nào là "lý do chính đáng", đi muộn tính thế nào, mức cảnh báo sớm trước 20%. Các mục này là tham số có giá trị mặc định, sửa được mà không phải viết lại mã; danh sách ở mục 13.

---

## 4. Vai trò và quyền

### 4.1 Khóa quyền mới (`domain/access_matrix.py`)

Phạm vi: OWN = của chính mình; MEMBER = lớp mình dạy, hoặc bộ môn mình; ALL = tất cả; OTHERS = không được tự duyệt cho mình; REQUEST = chỉ khi có hồ sơ liên quan.

| Khóa | Sinh viên | Giảng viên | Trưởng bộ môn | QLĐT | Cán bộ hỗ trợ | Quản trị hệ thống |
|---|---|---|---|---|---|---|
| `classes.view` (lớp, danh sách lớp) | OWN | MEMBER | MEMBER | ALL | – | – |
| `classes.export` (xuất danh sách) | – | MEMBER | MEMBER | ALL | – | – |
| `attendance.view` | OWN | MEMBER | MEMBER | ALL | – | – |
| `attendance.record` | – | MEMBER | – | – | – | – |
| `attendance.correct` (sửa sau khi khóa) | – | – | – | ALL | – | – |
| `leave.request` | OWN | – | – | – | – | – |
| `leave.decide` | – | MEMBER | – | – | – | – |
| `grades.scheme` (cơ cấu điểm) | – | – | MEMBER | ALL | – | – |
| `grades.enter` | – | MEMBER | – | – | – | – |
| `grades.approve` | – | – | OTHERS | – | – | – |
| `grades.publish` | – | – | – | ALL | – | – |
| `grades.view_own` | OWN | – | – | – | – | – |
| `student_record.view` | – | – | – | ALL | REQUEST, không có điểm | – |
| `account.profile` | OWN | OWN | OWN | OWN | OWN | OWN |
| `account.password` (tự đổi mật khẩu) | OWN | OWN | OWN | OWN | OWN | – (mục 6.8) |
| `account.manage` | – | – | – | – | – | ALL |

Ban giám hiệu và cộng tác viên tri thức chỉ có hai khóa `account.*` của bản thân. Quản trị tri thức chỉ có `account.profile`.

Ba lựa chọn cần chú ý:

1. **Quản trị hệ thống không xem được điểm và điểm danh.** Người lo máy chủ không cần dữ liệu học tập của sinh viên. Đây là điểm khác với module đào tạo hiện tại, nơi quản trị có mọi quyền.
2. **Giảng viên không xem được bảng điểm toàn khóa** của sinh viên, chỉ điểm trong lớp mình.
3. **Trưởng bộ môn dạy lớp nào thì không duyệt được lớp đó.** Bảng điểm lớp này đi thẳng tới QLĐT. Ai đã nhập điểm, gửi, đề nghị sửa hay duyệt thì không làm bước cuối (công bố, áp dụng sửa điểm), kể cả khi sau đó đổi vai trò hoặc lớp đã đổi giảng viên. Khi mọi người QLĐT đang hoạt động đều đã tham gia (kể cả khi chỉ có một người) thì một trong số họ làm tiếp, có cảnh báo và có dòng nhật ký `sole_approver`; nhờ vậy không việc nào phải chờ một người không tồn tại.

### 4.2 Sinh viên thấy gì về bạn cùng lớp

| Thấy | Không thấy |
|---|---|
| Số thứ tự, **mã sinh viên**, họ tên, lớp hành chính | Điểm, điểm danh, đơn xin nghỉ, ngày sinh, email, điện thoại, địa chỉ |

Việc ẩn làm ở máy chủ: API của sinh viên không trả các trường đó. Có kiểm thử so đúng tập khóa của phản hồi, thêm trường mới mà quên khai báo thì kiểm thử đỏ.

### 4.3 Khi đổi giảng viên giữa kỳ

Module đào tạo đã cho đổi giảng viên từ buổi chưa dạy. Quy tắc đi theo:

- Giảng viên mới xem và sửa được toàn bộ sổ điểm danh, sổ điểm của lớp kể từ lúc đổi.
- Giảng viên cũ mất quyền sửa ngay. Sổ đã ghi giữ tên người ghi.
- Lớp đã dạy hết các buổi vẫn đổi được giảng viên: người mới nhập, gửi duyệt và sửa điểm; các buổi đã dạy giữ nguyên người dạy.
- Quyền luôn tính lại trong giao dịch ghi, nên người vừa bị đổi mà còn mở trang cũ sẽ bị từ chối khi bấm lưu.

---

## 5. Dữ liệu

### 5.1 Đặt ở đâu

Đặt trong `campus-ops.sqlite3`, cùng chỗ với lớp học phần, ghi danh, thông báo và nhật ký. Lý do: mỗi lần ghi điểm cần kiểm ghi danh, ghi nhật ký và xếp hàng thông báo **trong một giao dịch**; tách kho thì mất tính chất này. Kho đã có WAL, đã được sao lưu và đã chịu được hai tiến trình API.

Bảng mới chỉ được thêm, không sửa bảng `trn_*` hiện có. Hai tiền tố: `acc_` (tài khoản, hồ sơ) và `rec_` (lớp, điểm danh, điểm). Mỗi bảng có `created_at`, `updated_at`, `revision`; bảng nghiệp vụ có thêm `source` gồm `APP`, `SIMULATED`, `HUCE`.

### 5.2 Bảng tài khoản

| Bảng | Cột chính | Ràng buộc |
|---|---|---|
| `acc_people` | subject_id, username, role, display_name, student_code, staff_code, class_code, program_code, cohort, department_code, heads_department, status, origin (`FILE`/`APP`) | username, student_code duy nhất, không phân biệt hoa thường. Dòng `FILE` chỉ chứa phần ghi đè lên tệp JSON |
| `acc_credentials` | subject_id, salt, password_hash, must_change, temp_expires_at, changed_at, changed_by, sessions_valid_from | Không bao giờ trả ra API, không vào nhật ký, không vào tệp xuất dữ liệu cá nhân |
| `acc_sessions` | token_hash, subject_id, created_at, expires_at, thiết bị (rút gọn), địa chỉ (che bớt), revoked_at | Ghi khi đăng nhập, không ghi ở từng yêu cầu |
| `acc_profiles` | subject_id, birth_date, personal_email, phone, address, emergency_name, emergency_phone, emergency_relation | Một dòng mỗi người |
| `acc_stamp` | version | Tăng ở mỗi lần sửa tài khoản; hai tiến trình API dựa vào đây để bỏ bản nhớ cũ |

**Tệp JSON hiện có vẫn là nền.** Bảng `acc_*` chồng lên, không chuyển đổi, không chép khóa ký, không đụng tài khoản quản trị và `student-local`. Nhờ vậy lần triển khai đầu không có bước di chuyển tài khoản nào có thể hỏng.

Hệ quả phải xử lý: phần **đọc** bảng chồng (mật khẩu mới, mốc hiệu lực phiên) luôn chạy, không phụ thuộc công tắc tính năng. Nếu tắt được, mật khẩu cũ trong tệp sẽ dùng lại được. Công tắc chỉ ẩn phần quản lý.

### 5.3 Bảng điểm danh

| Bảng | Cột chính | Ràng buộc |
|---|---|---|
| `rec_attendance_sheets` | section_id, meeting_key, week, held_at, minutes, status (`OPEN`/`LOCKED`), taken_by | Duy nhất (section_id, meeting_key) |
| `rec_attendance_marks` | sheet_id, enrolment_id, student_code, state (`PRESENT`/`LATE`/`EXCUSED`/`UNEXCUSED`), minutes_missed, note, leave_id | Duy nhất (sheet_id, enrolment_id) |
| `rec_attendance_changes` | mark_id, trước, sau, lý do, người sửa, lúc sửa | Chỉ thêm |
| `rec_leave_requests` | enrolment_id, danh sách meeting_key, reason, status (`PENDING`/`APPROVED`/`REJECTED`/`CANCELLED`), decided_by, decided_at, note | Không trùng đơn đang chờ cho cùng buổi |

### 5.4 Bảng điểm

| Bảng | Cột chính | Ràng buộc |
|---|---|---|
| `rec_grade_schemes` | course_code, term_id, grading (`LETTER`/`PASS`), status, set_by | Một cơ cấu hiệu lực cho mỗi học phần, học kỳ |
| `rec_scheme_components` | scheme_id, key, label, kind (`PROCESS`/`EXAM`), weight_pct, exam_form | Tổng trọng số 100; kiểm khi lưu |
| `rec_grade_sheets` | section_id, scheme (bản chụp), status, due_at, submitted/approved/published theo người và giờ | Mỗi lớp một sổ |
| `rec_scores` | sheet_id, enrolment_id, component_key, score_x10, entered_by | Số nguyên 0–100, duy nhất theo (sổ, sinh viên, thành phần) |
| `rec_results` | sheet_id, enrolment_id, version, outcome, course_score_x10, letter, published_at, superseded_by | Sinh ra khi công bố. Không sửa, không xóa; đính chính là thêm bản mới |
| `rec_grade_changes` | sheet_id, enrolment_id, component_key, điểm cũ, điểm mới, reason, origin (`ERROR`/`APPEAL`), ticket_code, status | Bắt buộc có lý do |
| `rec_previews` | actor, session, action, payload, expect, idempotency_key, expires_at, result | Cùng khuôn với `trn_previews` |

Điểm lưu bằng số nguyên (8,5 lưu thành 85) để không sai số dấu phẩy động.

### 5.5 Thêm và gỡ

- Tạo bảng bằng `ensure_records_schema` và `ensure_accounts_schema`, chạy lại nhiều lần không đổi gì.
- `rec_*` chỉ được tạo khi API khởi động với công tắc bật, giống module đào tạo. `acc_credentials`, `acc_people`, `acc_sessions` và `acc_stamp` luôn được tạo.
- Gỡ: tắt công tắc rồi khởi động lại; bảng nằm yên, không xóa.
- **Lùi về bản mã cũ** thì mật khẩu cũ trong tệp có hiệu lực trở lại và mốc hủy phiên bị bỏ qua. Trước khi lùi phải khóa các tài khoản đã đổi hoặc cấp lại mật khẩu. Vai trò, khoa và các phiên đã đóng cũng trở lại như cũ. `deploy.py rollback` in danh sách này trước khi lùi (chỉ mã định danh).

---

## 6. Quy tắc nghiệp vụ

Toàn bộ mục này nằm ở `domain/records/`, là hàm thuần, không đọc kho dữ liệu, có kiểm thử riêng cho từng dòng.

### 6.1 Điểm danh

**Trạng thái sổ của một buổi**: chưa đến giờ → `OPEN` → `LOCKED`.

- Mở được từ giờ bắt đầu buổi học, không điểm danh trước cho buổi tương lai.
- Mặc định mọi người "có mặt"; giảng viên chỉ chạm vào người vắng hoặc muộn. Người có đơn đã duyệt được điền sẵn "vắng có phép".
- Sửa tự do trong 7 ngày (đề xuất). Sau đó đến khi gửi duyệt điểm: sửa được nhưng phải ghi lý do. Sau khi gửi duyệt điểm: chỉ QLĐT sửa.

**Tỉ lệ vắng** = số phút vắng không phép ÷ thời lượng thiết kế.

- Tử số: chỉ `UNEXCUSED`. `EXCUSED` không tính. `LATE` không tính, trừ khi giảng viên nhập số phút.
- Mẫu số: `trn_courses.hours` nếu có. Hiện trống hết, nên dùng tổng phút của mọi buổi trong thời khóa biểu gốc của lớp, **kể cả buổi sau đó bị hủy**. Màn hình ghi "tính theo thời khóa biểu".
- Tính bằng phút vì hai học kỳ đang dùng hai bộ tiết khác nhau (`DEMO_CA4` và `HUCE_15`).
- So sánh bằng số nguyên: `phút_vắng × 100 > 20 × tổng_phút`. Đúng 20% thì chưa vi phạm, vì quy chế ghi "vượt quá".

**Mức nhắc** (đề xuất): từ 10% nhắc, từ 15% cảnh báo, trên 20% báo "quá ngưỡng Điều 9.3". Mỗi mức gửi một lần cho sinh viên; giảng viên thấy trong danh sách lớp.

**Hệ thống không tự cho điểm F.** Quá 20% thì sổ điểm hiện đề nghị F, giảng viên xác nhận, trưởng bộ môn duyệt. Người xác nhận được chọn không áp dụng nhưng phải ghi lý do.

| Tình huống | Xử lý |
|---|---|
| Buổi bị hủy | Không có sổ, không ai vắng. Nếu đã điểm danh rồi mới hủy: sổ giữ lại, đánh dấu "buổi đã hủy", không tính vào tử số |
| Buổi bị dời ngày, đổi phòng | `meeting_key` không đổi nên sổ đi theo. Đổi thứ hoặc tiết của lịch tuần đã có buổi điểm danh thì QLĐT được cảnh báo. Đơn đã duyệt cũng đi theo buổi; sinh viên không đến buổi mới thì QLĐT ghi vắng không phép được |
| Sinh viên hủy đăng ký rồi đăng ký lại đúng lớp đó | Điểm danh, đơn xin nghỉ (kể cả đơn đang chờ) và điểm đã nhập trong bảng nháp của lượt trước vẫn tính |
| Số giờ của học phần đổi khi lớp đã điểm danh | Cảnh báo lúc sửa; tỉ lệ tính lại; mức nhắc mới được báo ở lần vắng kế tiếp |
| Sinh viên vào lớp muộn | Buổi trước ngày ghi danh hiện "chưa vào lớp", không tính vắng; mẫu số giữ nguyên |
| Sinh viên rút học phần | Dòng cũ giữ lại, ẩn khỏi sổ các buổi sau, không gửi cảnh báo |
| Giảng viên quên điểm danh | Buổi đã dạy mà chưa có sổ thì tính là "chưa có dữ liệu", không coi là có mặt; nhắc giảng viên |
| Hai người cùng mở một sổ | Người lưu sau nhận báo "sổ đã thay đổi", thấy chỗ khác nhau rồi mới lưu lại |

### 6.2 Đơn xin nghỉ

`PENDING` → `APPROVED` hoặc `REJECTED`; sinh viên hủy được khi còn `PENDING`.

- Chọn một hoặc nhiều buổi sắp tới, hoặc buổi đã qua trong 7 ngày.
- Duyệt thì các buổi đó chuyển thành "vắng có phép", kể cả buổi đã ghi vắng không phép. Từ chối phải có lý do.
- Ô lý do nhắc "không ghi chẩn đoán bệnh". Không nhận tệp đính kèm trong đợt 1: giấy tờ y tế là dữ liệu nhạy cảm, sinh viên đưa trực tiếp cho giảng viên.
- Đơn này là nghỉ buổi học. Nghỉ học tạm thời (Điều 14) và hoãn thi (Điều 9.2) là thủ tục khác, màn hình có liên kết sang.

### 6.3 Cơ cấu điểm

- Trưởng bộ môn đặt theo học phần và học kỳ, trước khi giảng viên nhập điểm đầu tiên. Quy chế nói trọng số nằm trong đề cương học phần nên giảng viên không tự đổi.
- Kiểm: tổng 100%; ít nhất 2 thành phần, trừ học phần 1 tín chỉ; bài thi kết thúc học phần từ 50% trở lên; phần đánh giá trực tuyến không quá 50% (Điều 9.1; ngoại lệ cho bảo vệ đồ án chưa làm trong đợt này).
- Mỗi học phần có đúng một bài thi kết thúc học phần; không chia thành nhiều phần dưới 50%.
- Đã có điểm thì không đổi được cơ cấu nữa. Muốn đổi phải do QLĐT mở lại, có lý do, và giảng viên xem lại bảng điểm. Nếu tập thành phần quá trình thay đổi thì điểm đang cho sinh viên xem được ẩn lại.
- Mẫu có sẵn cho dữ liệu mô phỏng: quá trình 40%, thi cuối kỳ 60%. Đây không phải số của HUCE.

### 6.4 Sổ điểm

```
DRAFT → SUBMITTED → APPROVED → PUBLISHED
  ↑         │           │
  └─ RETURNED ←─────────┘   (trả lại phải ghi lý do)
```

| Bước | Ai | Điều kiện |
|---|---|---|
| Nhập, lưu nháp | Giảng viên của lớp | Có cơ cấu điểm |
| Cho sinh viên xem điểm quá trình | Giảng viên của lớp | Tùy chọn, trước kỳ thi, để sinh viên kịp phản hồi |
| Gửi duyệt | Giảng viên của lớp | Mọi sinh viên có đủ điểm hoặc có trạng thái thay thế; mọi đề nghị F đã được trả lời |
| Duyệt, trả lại | Trưởng bộ môn khác người dạy | Mục 4.1 |
| Công bố | QLĐT chưa tham gia bước nào trước đó | Sổ đã duyệt |
| Sửa sau công bố | Giảng viên đề nghị → trưởng bộ môn duyệt → QLĐT áp dụng | Có lý do; sinh bản kết quả mới, giữ bản cũ |

Trạng thái thay điểm: vắng thi không lý do (điểm thi 0), hoãn thi (`I`), thiếu dữ liệu (`X`), F do nghỉ quá 20%, miễn hoặc công nhận tín chỉ (`R`, chỉ QLĐT đặt). Sau công bố, `R` đi qua luồng sửa điểm: QLĐT đề nghị, trưởng bộ môn duyệt, một chuyên viên khác áp dụng; bỏ `R` thì trả lại đúng tình trạng và lý do có trước đó; người đề nghị rút được khi chưa ai trả lời. Lý do không áp dụng điểm F được giữ qua các lần sửa điểm; bỏ điểm F của người vắng quá 20% thì lý do của đề nghị trở thành lý do đó.

Hạn nhập điểm là tham số của từng học kỳ do QLĐT đặt. Quá hạn thì nhắc giảng viên và hiện ở bảng theo dõi của QLĐT, không khóa việc nhập.

### 6.5 Tính điểm

1. Điểm thành phần: 0–10, làm tròn 1 chữ số. Nhập 8,25 thì báo "sẽ lưu 8,3" trước khi lưu.
2. Điểm học phần = Σ(trọng số × điểm), làm tròn 1 chữ số, nửa làm tròn lên. Quy chế không nói cách làm tròn nửa, đây là đề xuất.
3. Điểm chữ: A 8,5–10; B+ 8,0–8,4; B 7,0–7,9; C+ 6,5–6,9; C 5,5–6,4; D+ 5,0–5,4; D 4,0–4,9; F dưới 4,0. Học phần chỉ yêu cầu đạt: P từ 5,0.
4. Thang 4: A 4,0; B+ 3,5; B 3,0; C+ 2,5; C 2,0; D+ 1,5; D 1,0; F 0.
5. Trung bình = Σ(điểm thang 4 × tín chỉ) ÷ Σ tín chỉ, làm tròn 2 chữ số. Bỏ qua P, I, X, R, điểm F của học phần chỉ yêu cầu đạt và học phần ngoài chương trình đào tạo (chưa có chương trình của ngành đó thì coi mọi học phần là trong chương trình).
6. Lần chính thức, xét theo thứ tự thời gian: lần trước **trượt** thì lần sau thay thế; lần trước **đạt** (kể cả P, R) thì chỉ lần cao hơn mới thay.
7. Trung bình học kỳ dùng điểm của chính học kỳ đó; trung bình tích lũy dùng lần chính thức.
8. Tín chỉ tích lũy: các học phần đã đạt, mỗi học phần tính một lần, gồm cả `R`.

Ví dụ bắt buộc có trong kiểm thử:

| Ca | Kết quả đúng |
|---|---|
| Quá trình 7,0 (40%), thi 8,0 (60%) | 7,6 → B |
| 8,44 và 8,45 trước làm tròn | 8,4 → B+; 8,5 → A |
| Học lần 1 F, lần 2 D, lần 3 F | Lần 2 chính thức; lần 3 là học cải thiện nên không kéo xuống |
| Học lần 1 F, lần 2 F | Lần 2 chính thức, chỉ tính tín chỉ một lần |
| Vắng 20,0% và 20,1% | Chưa vi phạm; vi phạm |
| Học phần 1 tín chỉ có một thành phần | Hợp lệ |
| Học kỳ chỉ có học phần P | Không có trung bình, hiện "–", không hiện 0,00 |

### 6.6 Phúc khảo

Dùng lại hồ sơ `GRADE_APPEAL` đang có, thêm liên kết tới đúng kết quả học phần.

- Nút "Phúc khảo" chỉ hiện trong 10 ngày làm việc từ khi công bố, và chỉ khi hình thức thi không phải vấn đáp hay thực hành (ST tr. 61). Ngày làm việc lấy từ lịch nghỉ đã có trong `config/ops/business-calendar.json`; lịch này có đủ ngày nghỉ của năm 2027 và là lịch mô phỏng, chưa đơn vị nào duyệt.
- Lệ phí: chỉ ghi "nộp theo hướng dẫn của trường", ứng dụng không thu tiền.
- Kết quả phúc khảo đi qua luồng sửa điểm ở mục 6.4, có mã hồ sơ. Hồ sơ phải là của đúng học phần và nộp trong hạn; hạn tính từ lần công bố điểm thi, sửa thành phần khác không mở lại hạn.

### 6.7 Kiểm tiên quyết khi đăng ký

Thay `SimulatedGrades` bằng bộ đọc `rec_results`, giữ nguyên giao diện `passed()` và `attempted()`:

| Tình trạng học phần tiên quyết | Kết quả |
|---|---|
| Đã đạt | Cho đăng ký |
| Đã học, trượt | Chặn |
| Đã học, **chưa công bố điểm** | Cảnh báo, không chặn (đề xuất: đợt đăng ký thường mở trước khi có đủ điểm) |
| Chưa học | Chặn |

Trường hợp thứ ba cần một mã cảnh báo mới, vì giao diện hiện tại chỉ trả đúng hoặc sai.

### 6.8 Tài khoản và mật khẩu

- Mật khẩu mới: từ 8 ký tự, đủ chữ thường, chữ hoa, số, ký tự đặc biệt (QĐ 2114); không chứa tên đăng nhập hay mã.
- Quản trị cấp mật khẩu tạm: máy sinh, **hiện đúng một lần**, hết hạn sau 72 giờ, buộc đổi ở lần đăng nhập đầu. Phiên dùng mật khẩu tạm chỉ vào được trang đổi mật khẩu và đăng xuất; chặn ở máy chủ, không chỉ ở giao diện.
- Đổi, cấp lại mật khẩu, khóa tài khoản hoặc đổi vai trò đều hủy mọi phiên đang mở của người đó: phiên có giờ cấp trước `sessions_valid_from` bị từ chối.
- Đổi mật khẩu phải nhập mật khẩu hiện tại; nhập sai tính vào bộ đếm chống dò có sẵn.
- Ba loại tài khoản vẫn quản lý bằng tệp trên máy chủ, web không sửa và không đổi mật khẩu được: chủ kho tri thức, quản trị hệ thống, `student-local`. Đây là đường vào cuối cùng khi phần tài khoản mới gặp lỗi. Trang hồ sơ của họ ghi rõ cách đổi.
- Quản trị không tạo được tài khoản quản trị khác qua web.
- Tạo hàng loạt từ tệp: xem trước từng dòng, một dòng lỗi thì không ghi dòng nào. Không gộp hai người trùng mã.
- Không có "quên mật khẩu qua email" vì chưa có dịch vụ gửi thư. Trang đăng nhập hướng dẫn liên hệ quản trị.
- Khi nối SSO của HUCE: tài khoản SSO không có mật khẩu ở đây; trang đổi mật khẩu dẫn sang hệ thống của trường.

### 6.9 Thông tin cá nhân

| Nhóm | Trường | Ai sửa |
|---|---|---|
| Định danh | Họ tên, **mã sinh viên hoặc mã cán bộ** (ngay dưới tên, có nút sao chép), ngày sinh | Trường. Sai thì bấm "Yêu cầu sửa", đi vào luồng `CORRECTION` đã có |
| Học tập hoặc công tác | Lớp, ngành, khóa; hoặc bộ môn, chức vụ | Trường |
| Liên hệ | Email cá nhân, điện thoại, địa chỉ | Tự sửa; hiện "chưa xác minh" |
| Liên hệ khẩn cấp | Tên, quan hệ, điện thoại (chỉ sinh viên) | Tự sửa |
| Tài khoản | Đổi mật khẩu, các phiên đang đăng nhập, ngôn ngữ, giao diện | Tự sửa |

Ảnh: hiện chữ cái đầu của tên. Chưa cho tải ảnh lên vì ảnh thẻ là dữ liệu của trường. Không thu số căn cước, tài khoản ngân hàng, thông tin sức khỏe.

---

## 7. Kiến trúc và mã nguồn

### 7.1 Cổng dữ liệu

`ports/academic_records.py` khai báo hai cổng, để khi nối HUCE chỉ thay phần kết nối:

- `RecordsReader`: lớp, danh sách lớp, điểm danh, kết quả đã công bố.
- `RecordsWriter`: ghi điểm danh, điểm. Bản nối HUCE có thể không có cổng này; khi đó giao diện tự ẩn nút ghi và ghi "điểm lấy từ hệ thống của trường".

### 7.2 Tệp mới

| Lớp | Tệp |
|---|---|
| Quy tắc | `domain/records/{attendance,grading,transcript,states}.py`, `domain/accounts/passwords.py` |
| Nghiệp vụ | `application/records/{classes,attendance,leave,gradebook,publishing,transcript,student_record}.py`, `application/accounts/{service,profile}.py` |
| Kho | `infrastructure/repositories/{sqlite_records,sqlite_accounts}.py`, `infrastructure/training/recorded_grades.py` |
| Đường dẫn | `presentation/{classes,grades,account,student_records}.py` |
| Web | `apps/web/src/features/{classes,grades,account,student-records}/`, `lib/{classes,grades,account}-api.ts` |

Chia nhỏ theo việc, không dồn vào `application/training/service.py` (đã 2.824 dòng). Module mới **đọc** thời khóa biểu qua `application/training/reads.py`, không ghi vào bảng `trn_*`.

### 7.3 Cách ghi

Mọi thao tác ghi đi theo mẫu đang dùng: xem trước → xác nhận với `Idempotency-Key` → trong một giao dịch `IMMEDIATE` kiểm lại quyền, trạng thái, `revision` → ghi → nhật ký → xếp hàng thông báo.

Với điểm danh, bước xem trước là dòng tổng kết ngay trên trang ("38 có mặt, 1 muộn, 2 vắng") và nút xác nhận, không mở hộp thoại, vì giảng viên làm việc này mỗi buổi. Bấm lại do mạng chậm không ghi hai lần.

### 7.4 Đường dẫn API

| Đường dẫn | Việc |
|---|---|
| `GET /v1/classes?term_id=` | Lớp tôi dạy hoặc học |
| `GET /v1/classes/{section_id}` | Tổng quan lớp |
| `GET /v1/classes/{section_id}/students` | Danh sách; tập trường tùy vai trò |
| `GET /v1/classes/{section_id}/students:export` | Tệp danh sách |
| `GET /v1/classes/{section_id}/sessions` | Các buổi và tình trạng điểm danh |
| `GET /v1/classes/{section_id}/sessions/{meeting_key}/attendance` | Sổ một buổi |
| `GET /v1/classes/{section_id}/attendance/me` | Điểm danh của tôi và tỉ lệ |
| `GET`, `POST /v1/classes/leave-requests`, `POST …/{id}:cancel`, `:decide` | Đơn xin nghỉ |
| `GET /v1/grades/me` | Bảng điểm của tôi |
| `GET /v1/grades/sections/{section_id}` | Sổ điểm |
| `POST /v1/grades/sections/{section_id}:import-preview` | Nhập từ tệp |
| `GET /v1/grades/queue` | Sổ chờ duyệt, chờ công bố, tiến độ |
| `GET`, `PUT /v1/grades/schemes/{course_code}` | Cơ cấu điểm |
| `POST /v1/{classes,grades}/previews`, `POST …/previews/{id}:confirm` | Hai bước ghi |
| `GET`, `PATCH /v1/account/profile` | Hồ sơ của tôi |
| `POST /v1/account/password` | Đổi mật khẩu |
| `GET /v1/account/sessions`, `DELETE …/{id}`, `POST …:sign-out-others` | Phiên đăng nhập |
| `POST /v1/admin/accounts`, `PATCH …/{subject_id}`, `POST …/{subject_id}:reset-password`, `POST …:import-preview` | Quản lý tài khoản |
| `GET /v1/student-records?q=`, `GET /v1/student-records/{student_code}` | Tra hồ sơ |

Lỗi thống nhất: 403 khi vai trò không có quyền; **404 khi lớp không phải của mình** (không để lộ lớp có tồn tại); 409 khi dữ liệu đã đổi hoặc sai trạng thái; 422 khi sai quy tắc, kèm điều khoản. Phản hồi có dữ liệu cá nhân đều `Cache-Control: no-store`; service worker hiện đã bỏ qua `/v1/`.

### 7.5 Công tắc

Mặc định tắt, đúng cách làm của dự án.

| Khóa | Phụ thuộc |
|---|---|
| `classes.workspace` | `training.office` |
| `classes.attendance` (gồm đơn xin nghỉ) | `classes.workspace` |
| `grades.book` | `classes.workspace` |
| `grades.transcript` | `grades.book` |
| `grades.student_record` | `grades.transcript` |
| `account.profile`, `account.management` | – |

Thêm ba khu vực `classes`, `grades`, `account` vào `AREAS`.

---

## 8. Màn hình

### 8.1 Điều hướng

| Vai trò | Mục mới | Đường dẫn |
|---|---|---|
| Sinh viên, giảng viên | Lớp của tôi | `/classes` |
| Sinh viên | Kết quả học tập | `/grades` |
| Trưởng bộ môn, QLĐT | Duyệt điểm | `/grades/approvals` |
| QLĐT, cán bộ hỗ trợ | Hồ sơ sinh viên | `/student-records` |
| Mọi người | Thông tin cá nhân (bấm vào tên ở góc) | `/account` |
| Quản trị hệ thống | Tài khoản: thêm nút tạo, sửa, cấp lại mật khẩu | `/admin`, thẻ đã có |

Trên điện thoại, "Lớp của tôi" vào thanh dưới của sinh viên và giảng viên. Trang chủ có thêm: giảng viên thấy buổi chưa điểm danh, đơn chờ duyệt, sổ điểm sắp đến hạn; sinh viên thấy điểm mới công bố (không ghi con số) và cảnh báo vắng.

### 8.2 Từng màn hình

**Lớp của tôi.** Chọn học kỳ, mặc định kỳ hiện tại. Mỗi lớp một dòng: tên học phần, mã lớp, buổi kế tiếp, số sinh viên. Giảng viên thấy thêm số buổi chưa điểm danh và trạng thái sổ điểm.

**Chi tiết lớp** `/classes?id=…&tab=…`, có các thẻ:

| Thẻ | Giảng viên | Sinh viên |
|---|---|---|
| Sinh viên | STT, mã SV, họ tên, lớp hành chính, % vắng, cảnh báo; tìm và sắp xếp theo mã hoặc tên; xuất tệp | STT, mã SV, họ tên, lớp hành chính; tìm và sắp xếp |
| Lịch | Các buổi, phòng, lịch thi | Như giảng viên |
| Điểm danh | Lưới buổi × sinh viên; mở từng buổi để ghi | Từng buổi của mình, % vắng, còn được nghỉ bao nhiêu |
| Điểm | Bảng nhập, trạng thái sổ | Điểm của mình trong lớp |
| Học liệu, Thông báo | Liên kết sang trang đang có | Như giảng viên |

**Ghi điểm danh** làm cho điện thoại trước: mỗi sinh viên một dòng có mã và tên, bốn nút lớn, dòng tổng kết dính ở đáy.

**Bảng nhập điểm** làm cho máy tính trước: phím Enter và mũi tên để đi giữa các ô, dán được một cột từ bảng tính, ô sai đỏ kèm lý do. Trên điện thoại chuyển thành nhập từng người.

**Kết quả học tập**: trung bình học kỳ, trung bình tích lũy, tín chỉ tích lũy; bảng từng học kỳ; lần học không chính thức có ghi chú vì sao. Ghi rõ "có dữ liệu từ học kỳ …", để người dùng không hiểu nhầm là toàn khóa.

**Hồ sơ sinh viên**: tìm theo mã hoặc tên, tối thiểu 3 ký tự, tối đa 20 kết quả; không có danh sách toàn trường. Mỗi lần mở một hồ sơ ghi nhật ký.

Mọi màn hình phải có: trạng thái đang tải, trống, lỗi kèm nút thử lại, mất mạng; nhãn dữ liệu mô phỏng; dùng được bằng bàn phím; chữ tiếng Việt và tiếng Anh; bề ngang 360px không tràn. Trạng thái không chỉ phân biệt bằng màu.

### 8.3 Tệp xuất và nhập

- Thêm `openpyxl`, ghim phiên bản và checksum, cập nhật `DEPENDENCY_ALLOWLIST.md` và tệp khóa cùng lúc. Lý do: giảng viên quen Excel, và CSV mở bằng Excel làm mất số 0 ở đầu mã sinh viên.
- Xuất: ô văn bản bắt đầu bằng `=`, `+`, `-`, `@` được vô hiệu, theo hàm `_csv_safe` đang có. Mã sinh viên lưu dạng chữ.
- Nhập điểm: tối đa 1 MB và 500 dòng; giới hạn dung lượng sau giải nén; chỉ đọc giá trị, bỏ công thức, macro và liên kết ngoài; chạy ngoài luồng chính.
- **Khớp theo mã sinh viên, không bao giờ theo tên.** Mã lạ, trùng hoặc không thuộc lớp là lỗi. Tên trong tệp khác tên hệ thống thì cảnh báo.

---

## 9. Thông báo và trợ lý

### 9.1 Thông báo

| Sự kiện | Người nhận | Nội dung |
|---|---|---|
| Công bố điểm | Sinh viên trong lớp | "Đã có điểm học phần X", **không có con số** |
| Chạm mức vắng 10%, 15%, quá 20% | Sinh viên đó | Tên học phần, liên kết |
| Đơn xin nghỉ được trả lời | Sinh viên | Duyệt hoặc từ chối |
| Có đơn mới | Giảng viên của lớp | Tên học phần, số buổi |
| Sổ điểm chờ duyệt, bị trả lại, sắp đến hạn | Người phải làm bước tiếp | Mã lớp |
| Mật khẩu bị đổi hoặc cấp lại | Chủ tài khoản | Giờ thay đổi, cách báo nếu không phải mình |

Thông báo ra điện thoại chỉ có tiêu đề nên tiêu đề cũng không được chứa điểm.

### 9.2 Trợ lý

- Trả lời được "em nghỉ mấy buổi môn X", "điểm môn X của em", "trung bình tích lũy của em", và với giảng viên là "lớp X có bao nhiêu sinh viên".
- Làm như phần lịch cá nhân (`application/agents/my_schedule.py`): mã đọc dữ liệu theo người đang đăng nhập và tự viết câu trả lời. **Điểm không được gửi cho mô hình ngôn ngữ**, và lượt trả lời bị bỏ khỏi lịch sử mà mô hình đọc ở câu sau.
- Hỏi điểm người khác thì từ chối như hiện nay. Trợ lý không nhập, không sửa điểm.

---

## 10. Riêng tư và bảo mật

| Việc | Cách làm |
|---|---|
| Tệp dữ liệu cá nhân | Thêm hồ sơ, điểm danh, đơn xin nghỉ, kết quả đã công bố và danh sách phiên vào `SECTIONS`. Điểm nháp không đưa ra; ghi vào phần "không gồm" |
| Yêu cầu xóa | Xóa liên hệ và liên hệ khẩn cấp. Kết quả học tập giữ lại vì phải lưu trữ (Điều 21.2), trả lời rõ lý do |
| Nhật ký | Mọi lần ghi; mọi lần cán bộ mở hồ sơ sinh viên; mọi lần xuất danh sách. Nhật ký ghi mã, không ghi điểm, mật khẩu hay lý do nghỉ |
| Chống dò tìm | Giới hạn tần suất cho tra hồ sơ, đổi và cấp lại mật khẩu |
| Sao lưu | Kho ops nay chứa cả mã băm mật khẩu và điểm. Bản sao lưu, bản chép để thử phải giữ như tệp tài khoản: không đưa vào git, không làm bằng chứng |
| Pháp luật | Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15 và Nghị định 88/2026/NĐ-CP về dữ liệu giáo dục đang có hiệu lực. Kế hoạch **chưa đối chiếu toàn văn**; cần làm trước khi đưa dữ liệu sinh viên thật vào |

---

## 11. Dữ liệu mẫu

Kịch bản `scripts/seed_academic_records.py`, có `plan`, `apply`, `verify`, chạy lại không tạo trùng, sao lưu kho trước khi ghi. Mọi dòng `source='SIMULATED'`.

- HK1 2026–2027: điểm danh đủ các buổi đã dạy. Lớp đã qua ngày thi có kết quả công bố; lớp chưa thi mới có điểm quá trình.
- Có đủ các ca để xem: một người trên 20%, một người chạm 15%, một hoãn thi, một sổ bị trả lại, một sổ chờ công bố, một đính chính điểm.
- HK2: chỉ có cơ cấu điểm.
- Điểm sinh theo đúng hàm của `simulated_grades.py`, để kết quả kiểm tiên quyết khi đăng ký không đổi so với hiện nay.
- Ngày sinh và liên hệ là dữ liệu bịa, email dùng miền `example.invalid`.

---

## 12. Các gói việc của đợt 1

Mỗi gói là một hoặc vài commit, chạy được độc lập, đứng sau công tắc. Thứ tự đặt danh sách lớp lên trước vì đó là yêu cầu gốc và không phụ thuộc phần tài khoản.

| Gói | Nội dung | Cần trước | Cỡ |
|---|---|---|---|
| G0 | Nền: khóa quyền, công tắc, bảng, khung xem trước và xác nhận, cổng dữ liệu | – | Vừa |
| G1 | Lớp của tôi, chi tiết lớp, danh sách có mã sinh viên, xuất tệp | G0 | Vừa |
| G2 | Điểm danh, tỉ lệ vắng, cảnh báo | G1 | Lớn |
| G3 | Đơn xin nghỉ | G2 | Nhỏ |
| G4 | Cơ cấu điểm, sổ điểm, nhập từ tệp | G1, G2 | Lớn |
| G5 | Duyệt, công bố, sửa sau công bố, phúc khảo | G4 | Lớn |
| G6 | Bảng điểm cá nhân, nối kiểm tiên quyết | G5 | Vừa |
| G7 | Tài khoản, mật khẩu, phiên đăng nhập | G0 | Lớn |
| G8 | Thông tin cá nhân | G7 | Nhỏ |
| G9 | Hồ sơ sinh viên cho cán bộ | G6, G8 | Nhỏ |
| G10 | Trợ lý, tệp dữ liệu cá nhân, trợ giúp, dữ liệu mẫu | G6, G8 | Vừa |
| G11 | Nghiệm thu toàn bộ | tất cả | Vừa |

### Tiêu chí xong của từng gói

**G0**
- Khóa mới có trong ma trận; `UAM_MATRIX.md`, sổ tính năng cho web và hợp đồng OpenAPI được sinh lại.
- Tắt hết công tắc thì số đường dẫn, menu và bảng `rec_*` không đổi so với trước.
- Tạo bảng hai lần trên bản chép kho thật: lần hai không đổi gì.

**G1**
- Giảng viên thấy đúng các lớp mình dạy, sinh viên đúng các lớp mình học; đối chiếu bằng truy vấn độc lập cho cả 21 giảng viên và 41 sinh viên.
- Mã sinh viên có ở mọi chỗ hiện tên, kể cả danh sách bạn cùng lớp.
- Phản hồi cho sinh viên chỉ có đúng các trường ở mục 4.2. Lớp không phải của mình trả 404.
- Sinh viên đã rút không còn trong danh sách.

**G2**
- Đủ các ca ở bảng mục 6.1, gồm hủy, dời, vào muộn, rút, đổi giảng viên.
- 20 yêu cầu ghi cùng lúc vào một sổ cho đúng một lần thành công và không mất dữ liệu.
- Điểm danh 50 người trên màn hình 360px chỉ với số lần chạm bằng số người vắng cộng hai.

**G3**
- Duyệt đơn làm đổi đúng các buổi trong đơn và tính lại tỉ lệ. Giảng viên lớp khác bị từ chối.

**G4**
- Cơ cấu sai bị từ chối kèm điều khoản. Đủ ca tính điểm ở mục 6.5.
- Tệp nhập có mã lạ, mã trùng, thiếu cột, công thức, bom nén: không ghi gì và nêu đúng dòng sai.

**G5**
- Mỗi bước sai vai trò hoặc sai trạng thái đều bị từ chối; trưởng bộ môn không duyệt được lớp mình; một người không vừa duyệt vừa công bố.
- Sửa sau công bố giữ đủ bản cũ. Nội dung thông báo không chứa điểm (kiểm bằng mã).
- Nút phúc khảo đúng hạn 10 ngày làm việc, tính cả ngày nghỉ.

**G6**
- Trung bình và tín chỉ khớp một bản tính độc lập viết riêng trong kịch bản kiểm.
- Bộ kiểm thử đăng ký hiện có vẫn đạt sau khi thay nguồn điểm.

**G7**
- Đổi mật khẩu thì mật khẩu cũ và mọi phiên khác hết dùng được ngay, trên **cả hai** tiến trình API.
- Mật khẩu tạm hết hạn đúng giờ, chỉ hiện một lần, không có trong nhật ký, phản hồi khác hay kho dữ liệu dạng đọc được.
- Tài khoản quản trị và `student-local` không sửa được qua API; tệp JSON không đổi một byte.
- Có một lượt soát bảo mật riêng cho gói này trước khi commit cuối.

**G8, G9**
- Người dùng chỉ sửa được trường của mình; gửi kèm mã sinh viên hay vai trò thì bị từ chối.
- Mỗi lần cán bộ mở hồ sơ sinh ra đúng một dòng nhật ký. Cán bộ hỗ trợ không thấy điểm.

**G10**
- Câu hỏi về điểm được trả lời mà không có lượt gọi mô hình nào (đếm bằng bộ giả).
- Tệp dữ liệu cá nhân có đủ phần mới. Kịch bản dữ liệu mẫu chạy hai lần không đổi số dòng.

**G11**: xem mục 12.1.

### 12.1 Kiểm thử

| Loại | Nội dung |
|---|---|
| Quy tắc | Mỗi dòng ở mục 6 có ca đạt và ca vi phạm |
| Quyền | Mọi đường dẫn mới × mọi vai trò, theo mẫu `tests/training/test_route_access.py`; thêm ca "lớp người khác" |
| Tranh chấp | Ghi cùng lúc, bấm hai lần, mất quyền giữa chừng, hai tiến trình |
| Hợp đồng | OpenAPI sinh lại và soát; bảng quyền `scripts/uat/rights.py` có dòng cho từng đường dẫn mới |
| Kiến trúc | Ranh giới lớp; trang mới có trong `app-pages`; đủ chữ Việt và Anh |
| Hồi quy | Các bộ training, campus_ops, features, security, access matrix |
| Trình duyệt | Một chuỗi đủ vai: giảng viên điểm danh → sinh viên xin nghỉ → giảng viên duyệt → nhập điểm → trưởng bộ môn trả lại rồi duyệt → QLĐT công bố → sinh viên xem điểm |
| Toàn vẹn | Thêm luật vào kịch bản kiểm dữ liệu: điểm không có ghi danh, sổ không có buổi, kết quả không khớp bản tính lại |

Chạy trên kho dữ liệu tạm và nhà cung cấp mô hình giả, không gọi dịch vụ trả phí. Đo thời gian tải danh sách lớp và sổ điểm trước và sau; kho ops chỉ có một người ghi tại một thời điểm nên giao dịch ghi điểm phải ngắn.

### 12.2 Đưa lên máy chủ (chỉ khi được duyệt riêng)

1. Sao lưu, rồi thử khôi phục bản sao đó.
2. Cập nhật mã với công tắc tắt; kiểm đăng nhập của mọi vai trò.
3. Chạy dữ liệu mẫu, `verify`.
4. Bật công tắc theo thứ tự G1 → G6, khởi động lại, kiểm từng vai trò.
5. Lùi: tắt công tắc. Lùi cả mã thì làm bước khóa tài khoản ở mục 5.5 trước.

### 12.3 Nhánh

- Mã bắt đầu từ nhánh `feat/academic-records`. Nhánh hiện tại đang đi trước `main` 26 commit và PR 144 chưa merge.
- Nên merge PR 144 trước rồi tạo nhánh từ `main`. Nếu chưa merge, tạo từ commit hiện tại và chấp nhận PR sau chứa cả phần của PR 144.
- Làm trong thư mục riêng (worktree), không đụng các thay đổi dở ở thư mục chính.

---

## 13. Việc cần chủ dự án chốt

Mỗi mục có mặc định. Không có ý kiến khác thì làm theo mặc định; các số đều là tham số nên sửa sau được. Hai mục đầu ảnh hưởng tới cấu trúc nên cần chốt trước khi làm G4 và G7.

| # | Câu hỏi | Mặc định đề xuất | Căn cứ |
|---|---|---|---|
| 1 | Luồng duyệt điểm | Giảng viên → trưởng bộ môn → QLĐT công bố | Không có văn bản |
| 2 | Quản trị hệ thống có được xem điểm không | Không | Tối thiểu hóa quyền |
| 3 | Hạn nhập điểm | 10 ngày làm việc sau ngày thi; quá hạn chỉ nhắc | Không có văn bản |
| 4 | Thời gian sửa điểm danh tự do | 7 ngày, sau đó phải có lý do | Không có văn bản |
| 5 | Mức cảnh báo vắng | 10% và 15% | Chỉ có mức 20% trong quy chế |
| 6 | Đi muộn có tính vắng không | Không, trừ khi giảng viên nhập số phút | Không có văn bản |
| 7 | Tiên quyết khi chưa có điểm | Cảnh báo, không chặn | Không có văn bản |
| 8 | Cơ cấu điểm mẫu | Quá trình 40%, thi 60% | Chỉ là dữ liệu mô phỏng |
| 9 | Thêm thư viện `openpyxl` | Có | Cần cho tệp Excel |

---

## 14. Khung đợt 2

| Tính năng | Dựa trên | Điểm phải giải quyết trước |
|---|---|---|
| Chương trình đào tạo của tôi, tiến độ, cảnh báo học tập | Kết quả của G6, bộ luật `academic-warning` đã có | Chương trình mẫu K66 chỉ có 2 học kỳ nên tiến độ chưa có nghĩa; cần chương trình đầy đủ. Hệ thống chỉ cảnh báo, không ra quyết định |
| Cố vấn học tập | Tài khoản, hồ sơ sinh viên | Cần bảng phân công cố vấn theo lớp; tài liệu của trường gọi là giáo viên chủ nhiệm. Quyền xem điểm phải theo phân công |
| Bài tập | Lớp của tôi, sổ điểm | Tệp nộp phải qua quét mã độc đã có; điểm bài tập vào một thành phần của cơ cấu điểm |
| Danh sách dự thi | Lịch thi, điểm danh | Không có quy định về giám thị và số báo danh. Người quá 20% chỉ bị đánh dấu, không tự loại |

---

## 15. Rủi ro

| Rủi ro | Cách giảm |
|---|---|
| Lỗi phân quyền làm lộ điểm | Kiểm thử mọi đường dẫn × mọi vai trò; máy chủ quyết định tập trường; soát bảo mật ở G7 và G11 |
| Người dùng tưởng điểm mô phỏng là điểm thật | Nhãn ở màn hình, tệp xuất, câu trả lời của trợ lý |
| Sửa phần đăng nhập làm mọi người không vào được | Tệp JSON giữ nguyên làm nền; thử đăng nhập mọi vai trò trên bản chép trước |
| Hai tiến trình API giữ bản nhớ tài khoản cũ | `acc_stamp` kiểm ở mỗi yêu cầu, có kiểm thử hai tiến trình |
| Kho ops nghẽn khi nhiều lớp ghi cùng lúc | Giao dịch ngắn; đo trước và sau; có ngưỡng dừng |
| Quy định riêng về thi và chấm thi khác với giả định | Hạn, mức và luồng là tham số; mục 13 ghi rõ chỗ chưa có căn cứ |
| Chạy song song với phiên làm việc khác | Nhánh và thư mục riêng; không sửa tệp đang dở của người khác |

---

## 16. Kết quả đợt 1

Mã nằm ở nhánh `feat/academic-records`, gồm phần của PR 144. Chưa đẩy lên GitHub, chưa đưa lên máy chủ. Bảy công tắc ở mục 7.5 đều tắt, kể cả trong cấu hình cloud.

### 16.1 Đối chiếu tiêu chí

| Gói | Bằng chứng |
|---|---|
| G0 | Ma trận quyền, `UAM_MATRIX.md`, hợp đồng `contracts/openapi/v1/runtime.json` đã sinh lại. Bảng `rec_*` chỉ có khi bật công tắc (`tests/records/test_records_wiring.py`). Trên một bản chép kho thật ở máy này, tạo bảng lần hai không đổi bảng nào và không đổi dòng nào |
| G1 | Mọi giảng viên và sinh viên có tài khoản, so với câu SQL viết riêng: 22 giảng viên, 42 sinh viên, 607 danh sách lớp, không lệch. Sinh viên chỉ nhận bốn trường ở mục 4.2 |
| G2 | `test_attendance.py`: các ca ở mục 6.1, 20 lần ghi cùng lúc chỉ một lần thành công. Trên màn hình 360px, điểm danh 50 người mất số lần chạm bằng số người vắng cộng hai (`apps/web/e2e-ci/records.pw.ts`) |
| G3 | `test_attendance.py`: đơn được duyệt sửa đúng các buổi trong đơn, giảng viên lớp khác nhận 404 |
| G4 | `test_rules.py`, `test_grades.py`: đủ ca tính điểm ở mục 6.5; tệp có mã lạ, mã trùng, thiếu cột, công thức, bom nén đều bị từ chối và không ghi gì |
| G5 | `test_grades.py`: sai vai trò, sai trạng thái, tự duyệt, vừa duyệt vừa công bố đều bị từ chối; bản kết quả cũ được giữ; thông báo không chứa điểm; hạn phúc khảo tính cả ngày nghỉ |
| G6 | Trung bình và tín chỉ của 42 sinh viên khớp một bản tính viết riêng. Bộ kiểm thử đăng ký học phần vẫn đạt |
| G7 | `tests/accounts`: đổi hoặc cấp lại mật khẩu có hiệu lực ngay ở cả hai tiến trình; mật khẩu tạm hết hạn sau 72 giờ, hiện một lần, không nằm ở đâu ở dạng đọc được; tệp JSON không đổi. Đã đọc soát riêng phần tài khoản và phiên |
| G8, G9 | Gửi kèm mã hay vai trò bị từ chối; mỗi lần mở hồ sơ sinh một dòng nhật ký; cán bộ hỗ trợ không thấy điểm |
| G10 | `test_assistant_answers.py`: câu hỏi về điểm không gọi mô hình, ở lượt đó lẫn lượt sau. Dữ liệu mẫu chạy lần hai không thêm dòng nào |
| G11 | Mục 16.3 |

### 16.2 Chỗ làm khác kế hoạch

- Cơ cấu điểm nằm trong một bảng, các thành phần là một cột JSON; không có bảng `rec_scheme_components`. Cơ cấu luôn được đọc và ghi trọn bộ.
- Không có cổng `RecordsReader`, `RecordsWriter`. Module dùng cổng kho sẵn có. Hình dạng của cổng nên định khi biết hệ thống HUCE trả gì; hiện chưa có thông tin đó.
- Mọi thao tác ghi về lớp, điểm và tài khoản đi qua `…/previews` và `…:confirm`; đơn xin nghỉ và tài khoản không có đường dẫn ghi riêng như bảng ở mục 7.4.
- Khóa sổ điểm danh tính từ ngày dạy và trạng thái sổ điểm, không lưu thành cột.
- Giảng viên có thêm danh sách việc đang chờ ở trang chủ (`GET /v1/classes/to-do`).
- Bốn bảng `acc_credentials`, `acc_people`, `acc_sessions`, `acc_stamp` và hai bảng `acc_profiles`, `acc_previews` luôn được tạo, dù công tắc tắt.

### 16.3 Kiểm thử và số đo

Chạy ngày 24/12/2026 trên mã của nhánh, dữ liệu tạm hoặc bản chép, bộ giả thay mô hình, không gọi dịch vụ trả phí:

| Bộ | Kết quả |
|---|---|
| Backend, đúng danh sách CI chạy (686 tệp) | 9.908 đạt, 179 bỏ qua vì cần Postgres, Redis, ClamAV hoặc tài liệu lưu riêng |
| Web (vitest) | 1.734 đạt; `tsc` sạch |
| Trình duyệt, cả chuỗi đủ vai ở mục 12.1 | 10/10 |
| `mypy`, `ruff`, ranh giới lớp, hợp đồng OpenAPI, khóa phụ thuộc | Đạt |
| Kịch bản kiểm dữ liệu trên dữ liệu mẫu | 0 dòng sai |

Có 74 tệp kiểm thử cũ mà CI không chạy vì cần dữ liệu chỉ có ở máy dự án. Chạy thử với kho tài liệu công khai chép sang: 445 ca đạt, 240 ca hỏng hoặc lỗi, tất cả do thiếu tệp hoặc bản chỉ mục, không ca nào do phần mới.

Hai lỗi tìm ra ở bước nghiệm thu và đã sửa: `tests/records` và `tests/accounts` chưa có trong danh sách CI chạy; bảng điểm danh cả kỳ khi mở ra tràn khỏi khung.

Thời gian phục vụ, đo ở tầng nghiệp vụ, trung vị của 5 lần, trên máy phát triển:

| Việc | Dữ liệu hiện có (103 lớp) | 1.103 lớp, 50 người mỗi lớp |
|---|---|---|
| Danh sách lớp của một giảng viên | 1,4 ms | 11 ms |
| Mọi lớp, cho QLĐT | 9 ms | 190 ms |
| Danh sách sinh viên một lớp | 1,5 ms | 3 ms |
| Lưới điểm danh cả kỳ | 2 ms | 4 ms |
| Sổ điểm một lớp | 3 ms | 4 ms |
| Bảng chờ duyệt và tiến độ, cho QLĐT | 10 ms | 61 ms |

Kho lớn là dữ liệu sinh ra để đo: 50.514 lượt ghi danh, 654.299 dòng điểm danh, 334 MB. Bảng chờ duyệt ban đầu mất 958 ms vì đọc lại tệp tài khoản cho từng lớp; đã sửa.

Chưa đo: người dùng thật dùng có thấy dễ không; tải nhiều người cùng lúc trên máy chủ.

### 16.4 Điều cần biết khi vận hành

- **Bật:** trang quản trị, mục tính năng, theo thứ tự ở mục 7.5. `training.office` phải đang bật. Sau khi bật `classes.workspace` thì khởi động lại API; các công tắc khác có hiệu lực ngay.
- **Tài khoản:** chỉ vai trò quản trị hệ thống tạo và sửa được tài khoản. Tài khoản chủ kho tri thức (`admin`) là vai trò quản trị tri thức nên không thấy các nút này.
- **Người quản lý tài khoản có thể tự tạo một tài khoản Phòng Đào tạo rồi đọc điểm bằng tài khoản đó.** Mục 13 câu 2 chỉ chặn việc xem trực tiếp. Mỗi lần tạo hay cấp lại mật khẩu có dòng nhật ký, và chủ tài khoản được báo khi bị cấp lại mật khẩu; muốn chặn hẳn phải cần người thứ hai duyệt.
- **Dữ liệu mẫu** chưa ghi vào kho nào đang chạy. Lệnh: `python scripts/seed_academic_records.py apply`; lệnh này tự sao lưu kho trước.
- **Kiểm dữ liệu:** `python scripts/check_academic_records.py`. **Trước khi lùi mã:** thêm `--before-rollback` để lấy danh sách tài khoản phải khóa (`deploy.py rollback` tự in danh sách này).
- **Bản sao lưu có mã băm mật khẩu:** kho chính giờ chứa `acc_credentials`, nên mọi bản sao lưu và bản gửi ra ngoài máy đều có. Giữ chúng như giữ máy chủ.

### 16.5 Kiểm định lại lần hai (24/12/2026)

Cách làm: đọc lại toàn bộ mã của đợt 1 để tìm lỗi; gửi đầu vào lạ vào mọi thao tác ghi; cho các thao tác xung đột chạy cùng lúc; mở giao diện theo từng vai ở khổ 360px và 1360px, bản sáng, tối và tiếng Anh; sửa rồi soát tiếp chính phần vừa sửa. Mỗi lỗi dưới đây có ca kiểm thử giữ lại, phần lớn ở `tests/records/test_second_audit.py`.

**Lỗi đã sửa, từ nặng đến nhẹ**

| Lỗi | Hậu quả nếu bật tính năng | Cách sửa |
|---|---|---|
| Đăng ký học phần gọi nguồn điểm mới bằng sai tên tham số | Bật `grades.book` thì mọi sinh viên đăng ký học phần đều gặp lỗi hệ thống | `grades_source()` trong `recorded_grades.py`, có kiểm thử đi qua đúng đường nối này |
| QLĐT vẫn thêm, rút, chuyển sinh viên hoặc hủy lớp sau khi bảng điểm đã gửi | Bảng điểm công bố lệch với danh sách lớp | Hai luật `CLASS_GRADED` (chặn) và `CLASS_RECORDED` (cảnh báo) |
| QLĐT sửa điểm danh sau khi bảng điểm đã gửi, không ai đối chiếu lại | Công bố điểm F do nghỉ học cho người không vắng quá 20%, hoặc ngược lại | Đối chiếu lại lúc duyệt, lúc công bố và lúc áp dụng sửa điểm; giảng viên được báo |
| Trưởng bộ môn gửi bảng điểm rồi lớp đổi giảng viên | Không còn ai duyệt được bảng điểm | Người đã gửi và người đang dạy đều không duyệt; hết người thì chuyển QLĐT |
| Dữ liệu sai kiểu, tệp Excel hỏng, nửa ký tự Unicode | Lỗi 500 | Trả 422 kèm lời giải thích |
| Tên, lý do chứa ký tự ẩn hoặc ký tự đảo chiều chữ | Tên hiển thị khác tên thật | Từ chối |
| Đang tắt điểm danh mà gửi bảng điểm vẫn bị hỏi về nghỉ quá 20% | Không gửi được bảng điểm | Chỉ hỏi khi điểm danh đang bật |
| Thiếu lý do khi sửa điểm danh: con trỏ không tới ô lý do | Người dùng bàn phím không biết phải điền ở đâu | Con trỏ tới đúng ô |
| "Hôm nay" và lời nhắc vẫn đòi điểm danh lớp đã gửi bảng điểm | Giảng viên mở ra thì không ghi được | Bỏ các lớp đó khỏi danh sách |
| Sinh viên vẫn thấy nút xin nghỉ ở lớp đã gửi bảng điểm | Điền xong mới bị từ chối | Thay nút bằng lời giải thích; đơn cũ vẫn xem được |

Ngoài ra đã sửa cách đọc tệp điểm: tên cột có ngoặc, mã sinh viên bị Excel cắt số 0 ở đầu, ô kiểu ngày, số thập phân dài.

**Phần thêm**

- Công bố tối đa 40 lớp trong một lần, được hết hoặc không lớp nào; nhật ký vẫn ghi từng lớp.
- Trang bảng điểm có danh sách đề nghị sửa điểm; người gửi rút được khi chưa ai trả lời. Đề nghị đang chờ hiện ở "Hôm nay".
- Sổ điểm danh có lịch sử sửa: từ gì thành gì, ai sửa, lý do. Bảng cả kỳ tải được ra Excel; mỗi lần tải có dòng nhật ký.
- Giảng viên được nhắc về đơn xin nghỉ chưa trả lời trước khi gửi bảng điểm.
- Trợ lý hiểu thêm "xem điểm", "tra cứu điểm danh", "đi muộn mấy buổi"; từ chối câu hỏi điểm của cả lớp; chỉ đường cho giảng viên tới trang của lớp.
- Trang cá nhân ghi tên bộ môn thay cho mã.

**Số đo của lần này**

| Việc | Kết quả |
|---|---|
| Backend, đúng danh sách CI chạy | 687 tệp: 9.968 đạt, 179 bỏ qua vì cần Postgres, Redis, ClamAV hoặc tài liệu lưu riêng, 0 hỏng |
| Web (vitest), `tsc` | 1.742 đạt; `tsc` sạch |
| Trình duyệt | 10/10 chuỗi; ngoài ra một kịch bản riêng mở trình duyệt đi qua các phần mới trên dữ liệu mẫu |
| Đầu vào lạ | 1.628 biến thể cho 18 thao tác về lớp và điểm, 690 cho tài khoản: không còn lỗi 500 |
| Ghi cùng lúc | 7 cặp xung đột (gửi, duyệt và trả lại, công bố, đề nghị, rút và duyệt, áp dụng, hủy đơn và duyệt đơn): mỗi lần đúng một thao tác thành công |
| Thời gian phục vụ, 903 lớp, 524.299 dòng điểm danh | Lâu nhất 0,17 giây (mọi lớp, cho QLĐT) |

**Giới hạn còn lại**

- Phần bên trong bảng điểm, duyệt điểm và điểm danh của giảng viên chưa có bản tiếng Anh. Trang của sinh viên có đủ.
- Chưa đo với người dùng thật và chưa đo tải nhiều người cùng lúc trên máy chủ.

### 16.6 Kiểm định lại lần ba bằng đội độc lập (24 và 25/12/2026)

Sáu người soát độc lập, mỗi người một mảng, không sửa mã: quy chế, bảo mật, dữ liệu và logic, giao diện, độ chắc của kiểm thử, vận hành. Mỗi phát hiện phải kèm kịch bản chạy lại được. Người điều phối chạy lại từng kịch bản, sửa, thêm kiểm thử (phần lớn ở `tests/records/test_team_audit.py` và `test_regulation_audit.py`), rồi một nhóm khác soát lại chính bản sửa. Người soát là các tác tử AI; dữ liệu là dữ liệu tổng hợp.

**Lỗi nặng đã sửa**

| Lỗi | Hậu quả | Cách sửa |
|---|---|---|
| Lùi về bản mã cũ thì soạn, sửa, rút thông báo đều lỗi 500 | Lùi bản mà tính năng đang chạy bị hỏng | Phần dữ liệu mới nằm ở bảng riêng `ann_requests`; mã cũ ghi được như trước |
| Lùi bản thì mật khẩu, vai trò, phiên cũ có hiệu lực lại mà danh sách cảnh báo bỏ sót | Người đã bị hạ quyền lấy lại quyền cũ | `--before-rollback` liệt kê đủ; `deploy.py rollback` in danh sách trước khi lùi |
| Tệp Excel 16–48 KB làm API đứng hoặc hết bộ nhớ | Một giảng viên làm chậm cả hệ thống | Chặn theo nội dung từng phần, giới hạn số thẻ, đọc mỗi lúc một tệp |
| Trưởng bộ môn duyệt được điểm do chính mình nhập sau khi giao lớp cho người khác | Mất nguyên tắc hai người | Người đã nhập điểm không duyệt, không công bố, không áp dụng |
| Xuất Excel điểm danh không theo công tắc điểm danh | Tắt tính năng mà dữ liệu vẫn ra được | Thêm vào luật của công tắc |
| Thi lại trượt thay thế lần đã đạt (P, R); F của học phần chỉ yêu cầu đạt bị tính 0 | Sai trung bình và tín chỉ | Theo đúng Điều 9.4, 9.5, 10 |
| Sửa điểm phúc khảo nhận bất kỳ hồ sơ nào, không kiểm hạn | Sửa điểm ngoài hạn | Đúng học phần, đúng hạn |
| Giảng viên nghỉ sau buổi dạy cuối thì không ai nhập hay sửa điểm được | Lớp kẹt | Cho đổi người phụ trách (mục 4.3) |
| Sinh viên hủy đăng ký rồi đăng ký lại thì xóa được số buổi vắng của mình | Né điểm F do vắng | Điểm danh của lượt trước vẫn tính |
| Công bố rồi thì không sửa được `R` sai | Kết quả sai vĩnh viễn | Đi qua luồng sửa điểm (mục 6.4) |
| Lý do không áp dụng điểm F mất khi sửa một điểm khác | Mất căn cứ | Giữ lại |
| Đóng hộp thoại lúc đang tạo tài khoản thì không ai thấy mật khẩu tạm | Tài khoản không dùng được | Giữ hộp thoại tới khi có kết quả |
| Bấm sang trang khác khi chưa lưu điểm, điểm danh | Mất phần đã nhập, không báo | Hỏi trước khi rời trang |

**Lỗi vừa và nhẹ đã sửa:** hạn phúc khảo mở lại sau mọi lần sửa; bài thi chia thành nhiều phần; tỉ lệ sát trên 20% hiện là 20%; dữ liệu mẫu ở trang cá nhân chưa có nhãn; học phần ngoài chương trình vẫn tính vào trung bình; cơ cấu mới làm lộ điểm thi sớm; cán bộ hỗ trợ xem được điểm danh; trợ lý trả lời điểm khi công tắc bảng điểm tắt; cài lần đầu rồi lùi còn sót lệnh; mức vắng mới không được báo khi đổi số giờ; "Hôm nay" giao việc không ai làm được; bản xem trước khác bản được ghi khi có đơn vừa duyệt; tải lại sau xung đột làm mất hoặc ghi đè lựa chọn; mất vị trí con trỏ bàn phím; ô đang chọn bị thanh dưới che; bản in thiếu tên.

**Nhóm phản biện soát lại chính bản sửa và tìm thêm** (đã sửa, có kiểm thử)

| Lỗi | Cách sửa |
|---|---|
| Hai chuyên viên cùng tham gia một đề nghị thì không còn ai áp dụng được; chuyên viên duy nhất không trả lời, không rút được đề nghị của mình | Không còn người chưa tham gia thì người đã tham gia làm tiếp, có cảnh báo và nhật ký |
| Bỏ công nhận tín chỉ biến điểm F do vắng thành điểm thường, `I` thành `X` | Trả lại đúng tình trạng và lý do có trước |
| Chỉ có chương trình đào tạo của khóa khác thì tín chỉ của sinh viên về 0 | Chỉ loại học phần theo chương trình của chính khóa đó |
| Tệp nhỏ có một chuỗi rất dài dùng lại ở nhiều ô vẫn làm đầy bộ nhớ; một người gửi 50 tệp làm chậm mọi người | Mỗi ô chỉ đọc 1.000 ký tự đầu, tối đa 150.000 thẻ cho một trang; mỗi người 12 tệp một phút; chờ lượt đọc tối đa 1 giây |
| Đơn xin nghỉ đang chờ và điểm nháp mất khi sinh viên hủy rồi đăng ký lại | Nối theo sinh viên và lớp |
| Lùi bản gặp lỗi giữa chừng thì in "không có gì thay đổi" trong khi trang đang dừng | Vẫn khởi động lại trang, in rõ là lùi lỗi, chạy lại được |
| Máy tắt giữa lúc cài thì `rollback` lùi nhầm bản cũ hơn | Ghi "đã bắt đầu"; `rollback` xử lý bản dở trước, `install` từ chối khi còn bản dở |
| Máy chủ thiếu `uv` thì trang dừng mà không lùi được; mất kết nối SSH lúc kiểm tra thì bản tốt bị lùi | Dò `uv` trước khi dừng; mất cửa sổ dòng lệnh không còn dừng việc cài |
| Lùi bản xóa cả tệp người vận hành tự thêm sau đó | Chỉ xóa thứ bản cài tạo ra; cài đặt sửa sau đó được giữ riêng và nêu tên |

**Độ chắc của kiểm thử:** đổi thử 272 chỗ trong mã rủi ro cao, 92 chỗ không kiểm thử nào phát hiện (mã đúng, thiếu kiểm thử). Đã thêm kiểm thử cho các chỗ quan trọng (`tests/records/test_guards.py`, `pages.test.tsx`, một chuỗi từ điểm danh tới điểm công bố trên ứng dụng lắp ráp đủ).

**Soát lần cuối phần sửa này:** 10.417 cách ghép vai trò của 0–3 chuyên viên và 0–2 trưởng bộ môn, so với một luật viết riêng: danh sách chờ duyệt, "Hôm nay", nút trên màn hình và lệnh ghi khớp nhau, không việc nào chờ một người không tồn tại; 274 chuỗi rời lớp rồi quay lại và 302 chuỗi ghi, bỏ công nhận tín chỉ, sửa điểm, sửa điểm danh: không mất, không lẫn dữ liệu.

**Kiểm thử sau cùng:** backend theo đúng danh sách CI 690 tệp, 10.066 đạt, 179 bỏ qua, 0 hỏng; web 1.762 đạt; trình duyệt 10/10 chuỗi; ruff, mypy, `tsc` sạch.

**Đã kiểm và đúng:** 30.000 dòng bảng điểm so với một bộ tính viết riêng, không lệch; 114.800 bước ngẫu nhiên trên 328 chuỗi so với một mô hình viết riêng; 20 cặp thao tác xung đột; ngắt giữa chừng ở 815 điểm, không có dữ liệu ghi dở; 37 địa chỉ đọc và 16 thao tác ghi với 13 loại tài khoản đúng như mục 4.1.

**Chủ dự án cần biết, chưa đổi**

- Giảng viên tự ghi "hoãn thi" (Điều 9.2 cần Phòng Đào tạo cho phép). Hiện lúc công bố QLĐT được cảnh báo kèm danh sách.
- Không áp dụng điểm F khi vắng quá 20% chỉ cần lý do bằng chữ; quy chế không nói ai được cho phép.
- Nhật ký ghi lý do công nhận tín chỉ, quản trị hệ thống đọc được dòng đó. Giữ nguyên vì đây là căn cứ của việc sửa kết quả.
- Người đã ghi `R` hoặc sửa điểm danh vẫn có thể là người duyệt bảng điểm.

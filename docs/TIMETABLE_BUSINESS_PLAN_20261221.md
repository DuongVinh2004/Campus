# Kế hoạch chi tiết: Phòng Đào tạo trong Campus 24/7 (kế hoạch năm học, thời khóa biểu, phân công, đăng ký, lịch thi)

Ngày 21/12/2026, nhánh `feat/timetable-business-plan`. Bản này thay hai bản trước. Mục 12 ghi những chỗ đã sửa sau khi soát lại với mã và văn bản gốc.

## 0. Mục tiêu, phạm vi và căn cứ

**Mục tiêu.** Lịch học, lịch dạy, lịch thi, chiếm dụng phòng và lớp học liệu đều sinh ra từ nghiệp vụ đào tạo làm ngay trong ứng dụng, đúng người làm và đúng quy tắc của quy chế. Bỏ cách hiện tại:
- lịch viết cứng trong `services/api/src/campus247/infrastructure/repositories/demo_semester.py` (và `scripts/demo/campus_2026hk1.py`);
- `scripts/seed_demo_campus.py` chép lịch đó thành từng dòng trong `ops_schedule`.

**Căn cứ đã đọc.** Mỗi quy tắc ở mục 4 dẫn đúng khoản. Việc không có văn bản thì ghi **[chưa có căn cứ]** và xử lý như mục 10.

| Ký hiệu | Văn bản | Nơi đọc |
|---|---|---|
| **QĐ 1486** | Quy chế đào tạo trình độ đại học HUCE, QĐ 1486 ngày 06/11/2023: Điều 3, 6, 7, 8 | Các đoạn trong kho tri thức (`data/rag_v2_index/units.jsonl`). PDF gốc `data/huce-public-20261013/training-regulations.pdf` (26 trang) có lớp chữ hỏng mã, chỉ dùng để xác nhận cấu trúc |
| **ST** | Sổ tay sinh viên HUCE 2026–2027 | PDF gốc `data/huce-public-20261013/handbook-2026-2027.pdf`, đọc trực tiếp: kế hoạch năm học (trang PDF 22), quy trình đăng ký, nguyện vọng, rút bớt (tr. in 26–27), bảng giờ tiết (trang PDF 30) |
| **KHGD** | Kế hoạch giảng dạy của từng ngành, khóa | Danh mục `data/huce-discovery-20261020/catalog-20261021/master_control_catalog_v2.json`: 283 mục loại `curriculum`, gồm 96 PDF và 183 HTML, đều có file trong `data/huce-discovery-20261020/objects/` |

**Không tìm được.** QĐ 1486 Điều 7.3 dẫn sang Phụ lục 1 (quy trình đăng ký) và Phụ lục 2 (rút bớt). Cả hai phụ lục không có ở cả ba nơi:
- PDF gốc trong máy dừng ở trang 25 của phần thân;
- trang `huce.edu.vn/quy-che-dao-tao-dai-hoc-chinh-quy` nay trả trang 404;
- tìm trên web không thấy.

Vì vậy quy trình đăng ký và rút bớt bám ST tr. 26–27. Các chi tiết hai văn bản đó không nêu được để thành tham số do QLĐT đặt khi ra thông báo (mục 10).

**Vị trí trong kiến trúc.** Ngoài đời, thời khóa biểu thuộc hệ thống quản lý đào tạo của trường; Campus 24/7 là bên dùng. Vì vậy mô-đun mới là **"Phòng Đào tạo mô phỏng"**, đứng sau cổng `TimetableSource`:
- Các trang Lịch học, Lịch dạy, Phòng, Học liệu, phần nhắc lịch và trợ lý chỉ đọc qua cổng này.
- Khi có kết nối thật thì chỉ thay adapter.
- Dữ liệu vẫn là mô phỏng, và giao diện ghi rõ điều đó.

**Ngoài phạm vi:**
- học phí: Phòng Tài vụ, ST tr. 28. Riêng quy tắc "nộp học phí muộn thì không được đăng ký kỳ sau" (Điều 7.4) chỉ hiện thành ghi chú, vì không có dữ liệu học phí;
- điểm và bảng điểm thật;
- học cùng lúc hai chương trình;
- thực tập và đồ án tốt nghiệp (có quy trình riêng trong ST);
- phân công giám thị;
- kết nối cổng sinhvien.huce.edu.vn.

## 1. Quy trình nghiệp vụ và người làm

Mốc thời gian lấy từ kế hoạch năm học 2026–2027 thật trong ST:
- HK I bắt đầu 03/8/2026 (tuần 1); HK II bắt đầu 11/01/2027 (tuần 24); HK III là học kỳ phụ theo nguyện vọng.
- Đăng ký môn học (ĐKMH): HK I 22/6–12/7/2026; HK II 23/11–13/12/2026.
- Lớp nguyện vọng (LOPNV), lấy nguyện vọng rồi đăng ký:

| Học kỳ | Lấy nguyện vọng | Đăng ký LOPNV |
|---|---|---|
| HK I | 29/6–05/7/2026 | 20/7–26/7/2026 |
| HK II | 19/10–25/10/2026 | 09/11–15/11/2026 |
| HK III | 15/02–19/02/2027 | 15/3–21/3/2027 |

Đợt ĐKMH của HK II đóng ngày 13/12, đúng 4 tuần trước ngày học kỳ bắt đầu 11/01. Mốc này khớp Điều 6.6 (thời khóa biểu xong ít nhất 4 tuần trước học kỳ).

| # | Bước | Người làm | Kết quả | Căn cứ |
|---|---|---|---|---|
| 1 | Lập kế hoạch năm học: học kỳ, đánh số tuần trong năm, tuần học, tuần thi, các đợt (ĐKMH, lấy nguyện vọng, đăng ký LOPNV), ngày nghỉ | Phòng QLĐT | Kế hoạch năm học (nháp) | QĐ 1486 Điều 6.2, 6.5; mẫu trong ST |
| 2 | Trình và duyệt kế hoạch năm học, ít nhất 6 tuần trước năm học | QLĐT trình; **Ban giám hiệu** duyệt hoặc trả lại | Kế hoạch đã duyệt | Điều 6.5 |
| 3 | Quyết định học kỳ phụ; quyết định lịch học của học phần đặc thù, thực hành, thí nghiệm | **Hiệu trưởng** (tài khoản Ban giám hiệu) | Quyết định gắn với kế hoạch | Điều 6.2, 6.4 |
| 4 | Mở lớp học phần theo kế hoạch giảng dạy chuẩn của từng ngành, khóa, kể cả học phần học lại và cải thiện dự kiến mở | Phòng QLĐT | Danh sách lớp học phần | Điều 6.3; KHGD |
| 5 | Xếp thời khóa biểu và lịch thi; công bố trước khi mở ĐKMH và ít nhất 4 tuần trước học kỳ | Phòng QLĐT | Thời khóa biểu, lịch thi | Điều 6.3, 6.4, 6.6 |
| 6 | Phân công giảng viên cho lớp học phần | **Trưởng bộ môn**. Kỹ sư, kiến trúc sư: phối hợp với QLĐT | Lớp có giảng viên | Điều 8.3; ST tr. 27 (bước "BM phân công giảng viên") |
| 7 | Công bố kế hoạch học kỳ, hướng dẫn đăng ký | Phòng QLĐT | Sinh viên xem được thời khóa biểu | Điều 6.3, 7.1 |
| 8 | ĐKMH: xem thời khóa biểu, chọn lớp, "Lưu đăng ký" | **Sinh viên** | Đăng ký | Điều 7.2; ST tr. 26 |
| 9 | LOPNV: QLĐT thông báo; sinh viên gửi nguyện vọng; QLĐT mở và xếp lớp; bộ môn phân công; sinh viên đăng ký; giảng viên dạy | QLĐT, sinh viên, bộ môn | Lớp mở thêm | ST tr. 27 (6 bước) |
| 10 | Đóng đợt; lập danh sách sinh viên chưa đăng ký và sinh viên dưới mức tối thiểu | Phòng QLĐT | Danh sách để xử lý | Điều 7.3a, 19.5 |
| 11 | Chốt danh sách lớp; phát hành lịch học, lịch dạy, chiếm phòng; tạo lớp học liệu | Phòng QLĐT | Lịch có hiệu lực | Điều 6.6 |
| 12 | Rút bớt học phần: QLĐT thông báo điều kiện và thời gian; sinh viên gửi yêu cầu; QLĐT xử lý; QLĐT báo kết quả | Sinh viên, Phòng QLĐT | Đăng ký đã rút | Điều 7.3 (Phụ lục 2, không có bản); ST tr. 27 (4 bước) |
| 13 | Điều chỉnh thời khóa biểu trong học kỳ: đổi phòng, đổi giờ, hủy một buổi | Phòng QLĐT | Lịch mới, thông báo | Điều 6.6 |
| 14 | Giảng viên xin nghỉ hoặc dạy bù; hủy hay gộp lớp không đủ sĩ số | — | — | **[chưa có căn cứ]** |

## 2. Vai trò và quyền (UAM `services/api/src/campus247/domain/access_matrix.py`)

### 2.1 Vai trò mới

| Mã | Tên hiển thị | Cách có trong danh bạ mô phỏng | Tài khoản mẫu |
|---|---|---|---|
| `TRAINING_OFFICER` | Chuyên viên Phòng Quản lý đào tạo | `role: "TRAINING_OFFICER"` | `qldt.demo01`, `qldt.demo02` |
| `ACADEMIC_BOARD` | Ban giám hiệu | `role: "ACADEMIC_BOARD"` | `bgh.demo01` |
| `DEPARTMENT_HEAD` | Trưởng bộ môn | Tài khoản giảng viên có `department_code` và `heads_department: true`. `IdentityContext.roles` là tuple nên một phiên mang được cả (`LECTURER`, `DEPARTMENT_HEAD`); `unit_ids = (department_code,)` | 1 người cho mỗi bộ môn mô phỏng |

Phần mã phải đổi:
- `ports/identity.py` (`IdentityRole`);
- `infrastructure/identity/local_directory.py`: `_ROLES`, đọc `department_code` và `heads_department`, sinh nhiều vai trò. Hiện mỗi dòng chỉ có một `role`;
- `access_matrix.ROLES`, `ROLE_LABELS`, `scripts/uam_matrix.py`;
- `admin_accounts()` trong `scripts/knowledge_platform.py`, để quy tắc người duyệt duy nhất đếm đúng;
- web: `Role` và `inferredRole` trong `components/AppShell.tsx`, nhãn vai trò.

Thêm vào danh bạ:
- giảng viên: `department_code`;
- sinh viên: `program_code`, `cohort` (`class_code` đã có).

Chỉ thêm trường, không đổi khóa hay mật khẩu sẵn có. Mật khẩu tài khoản mới do chủ dự án đặt trên VM; ở máy local dùng tài khoản test.

### 2.2 Khóa quyền mới

| Khóa | Mô tả | Vai trò = phạm vi |
|---|---|---|
| `training.year_plan` | Soạn, trình kế hoạch năm học | TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL |
| `training.year_approve` | Duyệt hoặc trả lại kế hoạch; quyết định học kỳ phụ, lịch đặc thù | ACADEMIC_BOARD=OTHERS, SYSTEM_ADMIN=OTHERS, có `sole_approver` |
| `training.catalog` | Học phần, bộ môn, chương trình đào tạo, nhập KHGD | TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL |
| `training.schedule` | Mở lớp, xếp lịch, lịch thi, công bố, mở và đóng đợt, chốt, điều chỉnh, ghi danh theo lớp, xử lý rút bớt và nguyện vọng | TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL |
| `training.assign` | Phân công giảng viên | DEPARTMENT_HEAD=MEMBER (bộ môn mình); TRAINING_OFFICER=ALL (phối hợp với chương trình kỹ sư, kiến trúc sư, Điều 8.3); SYSTEM_ADMIN=ALL |
| `training.view_plan` | Xem kế hoạch học kỳ và thời khóa biểu đã công bố | mọi vai trò = ALL |
| `registration.enrol` | Đăng ký, hủy trong đợt, gửi rút bớt, gửi nguyện vọng | STUDENT=OWN |

Sửa khóa cũ:
- `learning.catalog` thêm TRAINING_OFFICER. Cùng lúc phải sửa `LearningService.admin()`: hàm này đang **viết cứng** `has_role("SYSTEM_ADMIN")`, nên đổi sang hỏi UAM.
- `room.view` thêm hai vai trò mới.
- `SUPPORT_OFFICER` không có khóa nào ở trên.

### 2.3 Menu

| Vai trò | Mục mới |
|---|---|
| TRAINING_OFFICER | "Phòng Đào tạo" → `/training` |
| ACADEMIC_BOARD | "Phê duyệt kế hoạch" → `/training/approvals` |
| DEPARTMENT_HEAD | "Phân công giảng dạy" → `/training/assignments` |
| STUDENT | "Đăng ký học phần" → `/registration`, chỉ hiện khi có đợt đang mở hoặc đang trong thời gian rút bớt |
| SYSTEM_ADMIN | Tất cả |

Kiểm bằng `AppShell.uam.test.tsx` (menu từng vai trò khớp UAM).

## 3. Dữ liệu (SQLite `campus-ops.sqlite3`, cùng `ops_rooms`, `ops_room_bookings`, `ops_schedule`)

Đặt chung kho ops để kiểm trùng phòng với lượt đặt phòng trong một giao dịch. `CampusOpsStore.tx()` đã dùng `BEGIN IMMEDIATE`. Mọi bảng mới có các cột:
- `created_at`, `updated_at`;
- `revision` (khóa lạc quan);
- `deleted_at` (xóa mềm, khôi phục được, theo quyết định của chủ dự án);
- `source`, một trong `TRAINING_OFFICE`, `IMPORTED_DEMO`, `KHGD_PDF`.

| Bảng | Cột chính | Ghi chú |
|---|---|---|
| `trn_years` | code, starts_on, week1_monday, status (`DRAFT`→`SUBMITTED`→`APPROVED`; trả lại thì `SUBMITTED`→`DRAFT`), submitted_by/at, decided_by/at, decision_note | Đã duyệt thì khóa. Muốn sửa phải tạo bản sửa đổi rồi trình lại |
| `trn_terms` | year_id, code (`HK1`/`HK2`/`HK3`), kind (`MAIN`/`SUMMER`), starts_on, teaching_weeks, exam_weeks, period_set, status (`PLANNING`→`PUBLISHED`→`FINALIZED`) | `SUMMER` chỉ mở lớp từ nguyện vọng (ST: "học kỳ phụ theo nguyện vọng") |
| `trn_rounds` | term_id, kind (`ENROL`/`WISH_COLLECT`/`WISH_ENROL`/`WITHDRAW`), planned_from/to, opened_at, closed_at, notice (điều kiện QLĐT công bố) | Mỗi học kỳ có nhiều đợt, đúng mẫu của ST |
| `trn_decisions` | term_id hoặc section_id, kind (`SUMMER_TERM`/`SPECIAL_SCHEDULE`), decided_by, note | Quyết định của Hiệu trưởng (Điều 6.2, 6.4) |
| `trn_period_sets` | code, no, starts, ends | `HUCE_15`: 15 tiết theo ST (trang PDF 30), giữ đúng giờ in. `DEMO_CA4`: 4 ca của dữ liệu hiện có (7:00–9:25, 9:35–11:55, 13:00–15:25, 15:35–17:55) |
| `trn_departments` | code, name, faculty_code | Bộ môn mô phỏng, có nhãn |
| `trn_courses` | code, name, credits, department_code, counts_toward_credits, hours (`{lt, th, tn}`), room_kind | `counts_toward_credits=false` cho học phần cấp chứng chỉ (Điều 3). `room_kind` theo `ops_rooms.kind` (ví dụ `lab`) |
| `trn_curricula` | program_code, cohort, degree (`CU_NHAN`/`KY_SU`/`KTS`), semesters, total_credits, source_catalog_id, source_sha256 | Chương trình đào tạo |
| `trn_curriculum_items` | curriculum_id, semester_no, course_code, credits, required (bắt buộc/tự chọn), prerequisites, priors, corequisites, source_page | Xem cách nhập ở mục 8.2 |
| `trn_sections` | term_id, course_id, section_code, capacity, delivery (`ONSITE`/`ONLINE`), concentrated (bool), target_classes, lecturer_subject_id, status (`DRAFT`/`OPEN`/`CANCELLED`), from_wishes (bool), learning_offering_id | Lớp học phần |
| `trn_meetings` | section_id, weekday, period_from, period_to, room_code, weeks, kind (`LT`/`TH`/`TN`) | Giờ học tính theo `period_set` của học kỳ |
| `trn_exams` | section_id, kind (`MIDTERM`/`FINAL`), starts_at, ends_at, rooms (`[{room_code, seats}]`), note | Giờ thi tự do, không theo tiết: dữ liệu hiện có thi lúc 7:30, 9:45, 13:30, 15:45, 18:00 |
| `trn_enrolments` | section_id, student_code, subject_id, source (`STUDENT`/`CLASS_IMPORT`/`WISH`), status (`ACTIVE`/`CANCELLED`/`WITHDRAWN`) | Mỗi sinh viên chỉ có một đăng ký `ACTIVE` cho một học phần trong một học kỳ (index duy nhất có điều kiện) |
| `trn_withdrawals` | enrolment_id, reason, status (`PENDING`/`APPROVED`/`REJECTED`), decided_by, note | |
| `trn_wishes` | term_id, course_code, student_code, status (`OPEN`/`FULFILLED`/`DECLINED`) | |
| `trn_previews` | actor, session_id, action, payload_hash, findings, expires_at, used_at | Theo mẫu `ops_booking_previews` |
| `trn_outbox` | kind (`MATERIALIZE`/`LEARNING_SYNC`/`NOTIFY`), key, payload, attempts, next_at, done_at, last_error | Mục 5 |

Đổi `ops_schedule` chỉ bằng cách thêm cột:
- Thêm `section_id`, `meeting_key`, `exam_id`, `materialized_key` (index duy nhất). Cột `deleted_at` đã có.
- `materialized_key` = hash(section_id, meeting_key hoặc exam_id, owner_key). Khóa này cố định, nên sinh lại lịch không đổi `id` dòng, nhắc lịch (`reminders.py`) và file ICS không bị nhân đôi.
- Dòng `PERSONAL` không bị chạm tới.

## 4. Quy tắc kiểm (`domain/training/rules.py`, hàm thuần, không I/O)

Mỗi phát hiện có mã, mức (`BLOCK` hoặc `WARN`), câu tiếng Việt và căn cứ. Bản xem trước hiện đủ các phát hiện; còn phát hiện `BLOCK` thì không xác nhận được. Lệnh nhập dữ liệu demo (mục 8) chạy quy tắc ở chế độ **báo cáo**: ghi phát hiện vào biên nhận và không chặn.

| Mã | Mức | Khi nào | Căn cứ |
|---|---|---|---|
| `TERM_WEEKS_TOO_FEW` | BLOCK | Học kỳ chính có < 15 tuần học hoặc < 3 tuần thi; học kỳ phụ có < 5 tuần học hoặc < 1 tuần thi | Điều 6.2 |
| `TWO_MAIN_TERMS` | BLOCK | Năm học không đủ 2 học kỳ chính | Điều 6.2 |
| `SUMMER_TERM_NEEDS_DECISION` | BLOCK | Có học kỳ phụ mà chưa có quyết định | Điều 6.2 |
| `YEAR_PLAN_LATE` | WARN | Trình kế hoạch năm học muộn hơn 6 tuần trước ngày bắt đầu | Điều 6.5 |
| `TIMETABLE_LATE` | WARN | Công bố thời khóa biểu sau khi mở ĐKMH, hoặc muộn hơn 4 tuần trước học kỳ | Điều 6.6; ST (ĐKMH đóng 4 tuần trước học kỳ) |
| `NOT_SPREAD` | WARN | Lớp không học tập trung mà các tuần học không trải đều trong học kỳ | Điều 6.4 câu 2 |
| `CONCENTRATED_LOAD` | BLOCK | Lớp học **tập trung** có > 15 giờ/tuần hoặc > 4 giờ/ngày. Giờ tính bằng thời lượng thực của các tiết | Điều 6.4 câu 3 |
| `SPECIAL_NEEDS_DECISION` | BLOCK | Buổi TH, TN hoặc học phần đặc thù xếp tập trung mà chưa có quyết định | Điều 6.4 câu 4 |
| `ONLINE_SHARE` | WARN | Tín chỉ học trực tuyến lũy kế của một chương trình vượt 30% tổng khối lượng chương trình | Điều 8.2b |
| `ROOM_CLASH` | BLOCK | Trùng phòng với buổi học khác, lịch thi hoặc lượt đặt phòng `CONFIRMED` hoặc `PENDING` (dùng lại đúng điều kiện của `_busy()`) | — (điều kiện vật lý) |
| `ROOM_TOO_SMALL` | BLOCK | Sức chứa phòng < sĩ số tối đa của lớp; số chỗ thi xếp cùng một giờ trong phòng > sức chứa | — |
| `ROOM_OUT_OF_SERVICE` | WARN | Lớp còn buổi học hoặc lịch thi ở phòng đang tạm ngừng sử dụng. Chọn phòng như vậy cho buổi mới thì bị từ chối ngay | — |
| `ROOM_KIND` | BLOCK | Buổi TN không ở phòng có `kind=lab` | — |
| `ON_DAY_OFF` | BLOCK | Buổi rơi vào ngày nghỉ trong `config/ops/business-calendar.json`. Giao diện đề nghị bỏ tuần đó khỏi danh sách tuần. Áp dụng cả cho buổi thi | — |
| `LECTURER_CLASH` | BLOCK | Giảng viên có hai buổi trùng giờ | — |
| `LECTURER_OUTSIDE_DEPARTMENT` | BLOCK | Trưởng bộ môn phân công người ngoài bộ môn, hoặc cho học phần của bộ môn khác | Điều 8.3 |
| `SECTION_UNASSIGNED` | WARN khi công bố, BLOCK khi chốt | Lớp chưa có giảng viên | Điều 8.3; ST tr. 26 (thời khóa biểu có tên giảng viên) |
| `SECTION_FULL` | BLOCK | Lớp đủ sĩ số | — (sĩ số do QLĐT đặt) |
| `STUDENT_CLASH` | BLOCK | Trùng giờ với lớp đã đăng ký | — |
| `DUPLICATE_COURSE` | BLOCK | Hai lớp cùng một học phần trong một học kỳ | Điều 7.2 |
| `CREDITS_ABOVE_MAX` | BLOCK | Tổng tín chỉ tính tích lũy > 3/2 mức trung bình một học kỳ | Điều 7.3b |
| `CREDITS_BELOW_MIN` | WARN khi đăng ký; vào danh sách khi đóng đợt | Tổng < 2/3 mức trung bình | Điều 7.3a |
| `NOT_REGISTERED` | Danh sách khi đóng đợt | Sinh viên không đăng ký. Ứng dụng chỉ lập danh sách; việc cảnh báo học tập không thuộc phạm vi | Điều 19.5 |
| `ROUND_CLOSED` | BLOCK | Thao tác ngoài đợt đang mở cùng loại | Điều 7.1; ST tr. 27 |
| `COREQUISITE_MISSING` | BLOCK | Đăng ký học phần B mà không đăng ký học phần song hành A trong cùng kỳ | Điều 3 |
| `COREQUISITE_DROP` | BLOCK | Hủy A khi còn B, ở lần học đầu. Với yêu cầu rút bớt là WARN, vì Phòng QLĐT xét từng yêu cầu | Điều 3 |
| `PREREQUISITE_MISSING` | BLOCK | Chưa **đạt** học phần tiên quyết | Điều 3. Cần kết quả học tập, làm ở GĐ7 |
| `PRIOR_MISSING` | BLOCK | Chưa **học** học phần học trước | Điều 3, GĐ7 |
| `FINAL_OUTSIDE_EXAM_WEEKS` | BLOCK | Thi cuối kỳ nằm ngoài các tuần thi | Điều 6.2. Thi giữa kỳ nằm trong tuần học nên không chịu quy tắc này |
| `EXAM_STUDENT_CLASH` | BLOCK | Một sinh viên có hai buổi thi trùng giờ | — |
| `EXAM_SEATS` | BLOCK | Tổng số chỗ thi < số sinh viên của lớp | — |
| `MEETING_OUTSIDE_TERM` | BLOCK khi xếp buổi, WARN khi dời học kỳ | Buổi học ở tuần không thuộc học kỳ (tuần học và tuần thi). Dời học kỳ hoặc tuần 1 thì bản xem trước nêu các lớp có buổi học, lịch thi không còn khớp | Điều 6.2 |
| `MIDTERM_OUTSIDE_TERM` | BLOCK | Thi giữa kỳ nằm ngoài học kỳ | Điều 6.2 |
| `EXAM_CLASS_CLASH` | WARN | Buổi thi trùng giờ buổi học của lớp khác có chung sinh viên; ghi số sinh viên | — |
| `CLASS_GRADED` | BLOCK; WARN khi duyệt rút bớt mà điểm chưa công bố | Bảng điểm của lớp đã gửi duyệt: không thêm sinh viên, sinh viên không tự hủy, không hủy lớp. Điểm đã công bố: không rút bớt | — (thêm 24/12, [kế hoạch hồ sơ học tập](ACADEMIC_RECORDS_PLAN_20261224.md)) |
| `CLASS_RECORDED` | WARN | Hủy lớp hoặc bỏ buổi học đã có điểm danh hay điểm nhập | — |

**Mức trung bình một học kỳ** = tổng tín chỉ tính tích lũy của chương trình ÷ số học kỳ của chương trình (Điều 7.3). Kiểm trên PDF KHGD ngành Khoa học máy tính K71: 9 cột học kỳ, 62 học phần, 180 tín chỉ. Trung bình là 20, nên giới hạn là **13,3 đến 30 tín chỉ** (mỗi học kỳ trong sơ đồ có 16–24 tín chỉ).

## 5. Phát hành lịch và đồng bộ (một nguồn)

1. **Chốt học kỳ** và **điều chỉnh sau chốt** ghi việc vào `trn_outbox` trong cùng giao dịch.
2. **`MATERIALIZE`** chạy ngay trên cùng kho SQLite:
   - tạo hoặc cập nhật `ops_schedule` cho sinh viên (`owner_key = student_code`) và giảng viên (`GV:<subject_id>`), loại `CLASS` hoặc `EXAM`, theo `materialized_key`;
   - buổi bị bỏ thì đánh `deleted_at`;
   - chỉ đụng buổi từ hôm nay trở đi;
   - phòng bận tự đúng, vì `_busy()` đọc `ops_schedule`.
3. **`LEARNING_SYNC`** là job nền dùng `BackgroundLeader` (`infrastructure/leader.py`), thử lại có giãn cách:
   - Gọi `LearningService` trong tiến trình: `term-create`, `course-create`, `offering-create`, `member-create`, `member-update` khi rút, `session-create`, `session-update`.
   - Lệnh học liệu bắt buộc xem trước rồi xác nhận, và bản xem trước gắn với `actor.session_id` (`verify_preview`). Vì vậy job dùng danh tính nội bộ `training-sync` có `session_id` cố định, tự gọi bước xem trước rồi bước xác nhận. Nhật ký học liệu ghi đúng người làm là `training-sync`.
   - Khóa chống trùng là `section_id` cho lớp và `meeting_key` cho buổi.
   - Lỗi thì giữ trong outbox; trang QLĐT hiện "Đang đồng bộ học liệu, còn N việc".
4. **`NOTIFY`:** `store.notify`, và Web Push cho người đã bật.
   - Chốt học kỳ: một thông báo cho mỗi người ("Lịch học HK2 đã có: 7 lớp"), không gửi theo từng buổi.
   - Điều chỉnh: một thông báo cho mỗi người bị ảnh hưởng.
5. **Cổng `TimetableSource`:** `list_schedule`, `_busy`, `reminders.py`, `proactive/providers.py`, ICS và lưới phòng trống tiếp tục đọc `ops_schedule`. Trang đăng ký và trợ lý đọc thời khóa biểu đã công bố qua cổng này.

## 6. API (`presentation/training.py`, `presentation/registration.py`)

Mọi thao tác ghi theo mẫu đặt phòng:
- `…:preview` trả hiệu ứng, phát hiện và `preview_id`;
- bước xác nhận cần `preview_id` cùng header `Idempotency-Key`; kiểm hash, hạn dùng, phiên và lần dùng;
- ghi `ops_audit` và gửi thông báo;
- giao diện có thẻ xác nhận và toast.

Lỗi trả theo problem+json: `code` là mã quy tắc ở mục 4, `detail` bằng tiếng Việt. Có giới hạn tần suất như các router hiện có.

**Phòng QLĐT:**
- Năm học: `GET|POST /v1/training/years`, `PUT|DELETE /v1/training/years/{id}`, `POST …/years/{id}:submit|amend`. Điều chỉnh (`amend`) đưa kế hoạch đã duyệt về nháp, có lý do; trong lúc chờ duyệt lại thì chưa công bố hay mở đợt mới được. Chỉ bỏ được năm học chưa từng duyệt và không còn học kỳ
- Học kỳ và đợt: `GET|POST …/years/{id}/terms`, `PUT|DELETE …/terms/{id}` (bỏ khi chưa có lớp học phần), `GET|POST …/terms/{id}/rounds`, `PUT|DELETE …/rounds/{id}` (khi đợt chưa mở), `POST …/rounds/{id}:open|close`
- Danh mục: `GET|POST …/courses`, `PUT|DELETE …/courses/{id}`, `GET|POST …/departments`
- Chương trình đào tạo: `GET …/curricula`, `POST …/curricula:import-preview|import`, `PUT …/curricula/{id}/items/{item}` (sửa tay quan hệ tiên quyết, kèm trang nguồn)
- Lớp học phần: `GET|POST …/terms/{id}/sections`, `PUT|DELETE …/sections/{id}` (DELETE = hủy lớp có lý do, chỉ trước khi chốt)
- Buổi học: `POST …/sections/{id}/meetings`, `PUT|DELETE …/meetings/{id}`
- Lưới tuần: `GET …/terms/{id}/grid?by=room|lecturer|class|course&week=`
- Gợi ý phòng: `GET …/rooms/free?term=&weekday=&from=&to=&kind=&capacity=`
- Lịch thi: `POST …/sections/{id}/exams`, `PUT|DELETE …/exams/{id}` (đến lúc thi, cả sau khi chốt: lịch cá nhân được cập nhật rồi báo cho lớp)
- Ghi danh theo lớp hành chính: `POST …/sections/{id}/enrol-class`
- Công bố, chốt: `POST …/terms/{id}:publish|finalize`
- Điều chỉnh sau chốt: `POST …/meetings/{id}/changes`
- Rút bớt: `GET …/withdrawals`, `POST …/withdrawals/{id}:decide`
- Nguyện vọng: `GET …/terms/{id}/wishes`, `POST …/terms/{id}/wishes:open-section|decline` (không mở lớp thì gửi lý do cho sinh viên)
- Danh sách khi đóng đợt (dưới mức tối thiểu, chưa đăng ký): `GET …/terms/{id}/reports/{kind}`
- Trạng thái đồng bộ: `GET …/terms/{id}/sync`

**Ban giám hiệu:**
- `GET /v1/training/approvals`
- `POST …/years/{id}:approve|return` (ghi chú ít nhất 8 ký tự)
- `POST …/decisions` (lịch đặc thù ghi theo mã lớp học phần, quyết định lúc nào cũng được; Phòng QLĐT nhận thông báo)

**Trưởng bộ môn:**
- `GET /v1/training/assignments?term=` (chỉ bộ môn của mình)
- `POST …/sections/{id}/assignment`

**Sinh viên:**
- `GET /v1/registration/current`: các đợt, lớp mở cho ngành và khóa của mình, đăng ký của mình, tổng tín chỉ và giới hạn
- `POST /v1/registration/enrolments`, `DELETE …/enrolments/{id}` (trong đợt)
- `POST|GET /v1/registration/withdrawals`, `DELETE …/withdrawals/{id}` (rút lại khi chưa được xử lý)
- `POST|GET /v1/registration/wishes`, `DELETE …/wishes/{id}` (rút lại khi chưa được xử lý)

**Mọi người:**
- `GET /v1/training/published/terms/{id}`

**Báo cho người học và giảng viên.** Từ lúc thời khóa biểu công bố, mỗi thay đổi về giờ, phòng, tuần học, hình thức học hoặc lịch thi của một lớp được báo cho sinh viên đang đăng ký và giảng viên của lớp, kèm lịch cũ và lịch mới. Khi học kỳ còn ở trạng thái chuẩn bị thì không báo ai. Phòng QLĐT được báo khi hàng đợi rút bớt đang trống và có yêu cầu đầu tiên, không báo từng yêu cầu.

## 7. Giao diện (Next.js 16: đọc `node_modules/next/dist/docs/` trước khi viết)

Mã nằm ở `apps/web/src/app/training/**`, `apps/web/src/app/registration/**`, `apps/web/src/features/training/**`.

**Phòng QLĐT, `/training`:**
1. **Tổng quan:** tiến độ 14 bước ở mục 1 cho học kỳ đang làm, hạn theo Điều 6.5 và 6.6, các đợt, tình trạng đồng bộ.
2. **Năm học:** điều chỉnh kế hoạch đã duyệt (có lý do), sửa và bỏ học kỳ nhập nhầm; form năm học, học kỳ, đánh số tuần, các đợt. Một dải lịch theo tuần hiện ngày nghỉ, giống bảng kế hoạch năm trong ST. Nút "Trình Ban giám hiệu".
3. **Học phần, bộ môn, chương trình:**
   - "Nhập từ kế hoạch giảng dạy": chọn văn bản, xem từng dòng nhập kèm trang nguồn, xác nhận;
   - sửa tay quan hệ tiên quyết, học trước, song hành, có trang nguồn.
4. **Thời khóa biểu:**
   - lưới tuần, trục dọc theo bộ tiết của học kỳ, xem theo phòng, giảng viên, lớp hoặc học phần;
   - chọn ô để thêm buổi; panel bên cạnh gợi ý phòng đúng loại, đủ chỗ và còn trống, và chọn các tuần;
   - phát hiện hiện ngay trên ô: đỏ là BLOCK, vàng là WARN, kèm căn cứ.
5. **Lớp học phần:** lọc theo học phần, bộ môn, đã hay chưa phân công, sĩ số; ghi danh theo lớp hành chính.
6. **Lịch thi:** giữa kỳ trong tuần học, cuối kỳ trong tuần thi; chọn phòng và số chỗ; kiểm trùng của từng sinh viên.
7. **Các đợt:** mở và đóng đợt (thẻ xác nhận nêu số lớp, số sinh viên), theo dõi sĩ số, hai danh sách lập khi đóng đợt.
8. **Rút bớt, nguyện vọng:** hàng đợi; mở lớp từ nguyện vọng.
9. **Chốt, điều chỉnh:** xem trước số dòng lịch sẽ sinh và số người được báo.

**Ban giám hiệu, `/training/approvals`:** tóm tắt kế hoạch và dải lịch; Duyệt hoặc Trả lại kèm ghi chú; ra quyết định học kỳ phụ và lịch đặc thù (theo mã lớp, không cần chờ kế hoạch được trình).

**Trưởng bộ môn, `/training/assignments`:** lớp học phần của bộ môn; chọn giảng viên trong bộ môn; thấy lịch bận và tổng số giờ dạy trong kỳ của từng người.

**Sinh viên, `/registration`:**
- thanh tín chỉ (hiện có / tối thiểu / tối đa);
- danh sách lớp mở cho ngành và khóa của mình, có lọc;
- lịch tuần xem thử khi thêm lớp; "Lưu đăng ký" có thẻ xác nhận;
- gửi rút bớt, gửi nguyện vọng.

Giảng viên dùng trang Lịch dạy như cũ.

Mọi màn có trạng thái tải, rỗng, lỗi. Lưới có `role="grid"` và điều khiển được bằng phím mũi tên.

## 8. Dữ liệu ban đầu và chuyển dữ liệu

### 8.1 Dữ liệu demo đang chạy (local 8015 và VM)

Lệnh `scripts/training_import_demo.py plan|import|verify`, theo nếp `seed_demo_campus.py`: sao lưu kèm SHA-256 trước khi ghi, có biên nhận, chạy lại không tạo trùng.
1. Tạo năm học 2026–2027 (`APPROVED`, `IMPORTED_DEMO`), HK1 và HK2 với bộ tiết `DEMO_CA4`, cùng học phần, bộ môn, và chương trình demo.
   - Chương trình demo gồm học phần của HK1 và HK2 trong `demo_semester` và có nhãn "mô phỏng".
   - Mức trung bình của nó chỉ tính trên 2 học kỳ này.
   - Ngày học kỳ demo (HK1 từ 07/9, HK2 từ 15/02) khác lịch thật trong ST. Giữ nguyên vì đó là dữ liệu mô phỏng đang dùng.
2. Lớp học phần lấy từ `demo_semester.sections()`, buổi từ các slot, giảng viên từ `section_instructor`, lịch thi giữa kỳ và cuối kỳ từ `EXAMS` cùng giờ thi đã sinh.
3. Ghi danh theo thành viên các lớp hành chính.
4. Gắn các dòng `ops_schedule` đang có vào section, meeting và exam (điền `section_id`, `meeting_key`, `exam_id`, `materialized_key`), **không đổi nội dung dòng**.
5. Gắn 13 lớp học liệu HK1 vào `learning_offering_id`, và **từng buổi học liệu** vào `meeting_key`, để lần đồng bộ sau không tạo trùng.
   - Ghép theo lớp, ngày và giờ bắt đầu.
   - Buổi nào không ghép được thì đưa vào biên nhận để xử lý tay.
6. `verify` sinh lịch từ các bảng mới rồi so **từng dòng** với `ops_schedule` theo (người, học phần, loại, bắt đầu, kết thúc, phòng). Hai bên phải bằng nhau tuyệt đối. Phát hiện của các quy tắc ghi vào biên nhận.

### 8.2 Chương trình đào tạo thật (KHGD)

- PDF KHGD là sơ đồ chia cột theo học kỳ. Tách các ô "mã – tín chỉ – tên" rồi xếp vào học kỳ theo tọa độ x của cột.
  - Đã thử bằng `pypdf` trên KHMT K71: 9 cụm cột, 62 học phần, 180 tín chỉ.
  - Bản nhập lưu SHA-256 của file và trang nguồn.
  - QLĐT duyệt từng dòng trước khi xác nhận.
- Kho tri thức chỉ có "mã – tín chỉ – tên" của từng dòng, không có học kỳ. Vì vậy phải đọc PDF gốc.
- Quan hệ **tiên quyết, học trước, song hành** trong sơ đồ được vẽ bằng mũi tên, không có chữ, nên **không đọc được bằng máy**. QLĐT nhập tay, kèm trang nguồn. Quy tắc chỉ chạy với các quan hệ đã nhập.
- Bản KHGD dạng HTML (183 mục) cần bộ đọc riêng; không làm trong phạm vi này.
- Kịch bản E2E cho đăng ký (GĐ4): QLĐT nhập KHGD KHMT K71, tạo năm học 2027–2028 theo mẫu lịch thật trong ST, mở lớp và xếp lịch cho học kỳ 1 của một khóa mô phỏng, rồi sinh viên đăng ký.
  - Học phần thật; giảng viên, phòng và sinh viên là mô phỏng.
  - QLĐT được mở đợt sớm hơn ngày dự kiến (có cảnh báo), để chạy kịch bản bất kỳ lúc nào.

### 8.3 Giờ tiết và cờ tính năng

- Học kỳ mới dùng `HUCE_15`, đúng giờ in trong ST. Ba tiết có độ dài khác 50 phút: tiết 3 (8h30–9h10) và tiết 9 (14h30–15h10) dài 40 phút, tiết 11 (16h20–17h05) dài 45 phút. Giữ đúng văn bản và ghi chú điều này trên giao diện.
- Dữ liệu demo giữ `DEMO_CA4`, không ép đổi.
- Cờ trong `campus247/features/registry.py`:
  - thêm vùng `training` vào `AREAS`;
  - `training.office` và `training.registration`, mặc định tắt;
  - chạy `scripts/export_feature_registry.py` để sinh lại `feature-registry.generated.ts`.
- Tắt cờ thì các trang hiện tại vẫn chạy như cũ. Rollback: tắt cờ, khôi phục bản sao SQLite nếu cần.

## 9. Giai đoạn, tiêu chí xong và kiểm thử

| GĐ | Nội dung | Xong khi |
|---|---|---|
| 1 | Bảng mới, bộ tiết, quy tắc ở mục 4 (trừ tiên quyết và học trước), cổng `TimetableSource`, lệnh nhập demo | Mỗi quy tắc có test cho ca đạt và ca vi phạm, nêu khoản. `verify` khớp tuyệt đối trên bản sao dữ liệu 8015. Các bộ test campus_ops hiện có đều đạt |
| 2 | Vai trò, UAM, danh bạ, menu, `LearningService.admin()` hỏi UAM | `test_access_matrix.py` ghim tập vai trò; test 403 cho mọi đường dẫn với từng vai trò; `AppShell.uam.test.tsx`; `UAM_MATRIX.md` sinh lại |
| 3 | Năm học và phê duyệt, quyết định, danh mục, nhập KHGD, lớp học phần, lưới, lịch thi, phân công, công bố | Test service trên SQLite tạm; test bộ đọc KHGD trên KHMT K71 (62 học phần, 180 tín chỉ, tổng từng học kỳ); vitest; E2E 8015 cho QLĐT → BGH → QLĐT → trưởng bộ môn → QLĐT |
| 4 | Các đợt; ĐKMH; hủy trong đợt; ghi danh theo lớp; LOPNV; rút bớt; danh sách khi đóng đợt | Test từng mã. 50 yêu cầu đồng thời vào lớp 40 chỗ cho đúng 40 đăng ký. E2E sinh viên trên kịch bản KHMT K71 |
| 5 | Chốt, outbox, đồng bộ học liệu, thông báo, điều chỉnh | `id` dòng giữ nguyên khi sinh lại; buổi đã qua không đổi; chạy outbox hai lần không tạo trùng; nhắc lịch không nhân đôi; Lịch học, Lịch dạy, Phòng, Học liệu khớp nhau (mở rộng `scripts/qa/audit_20261217/data_integrity.py`) |
| 6 | Trợ lý trả lời theo thời khóa biểu đã công bố | Ca hỏi "lớp X học ở đâu, khi nào" có đáp án kiểm bằng mã |
| 7 | Tiên quyết, học trước, học lại, cải thiện (cần kết quả học tập mô phỏng có nhãn) | Test `PREREQUISITE_MISSING` và `PRIOR_MISSING` |
| 8 | Triển khai VM | Chủ dự án duyệt; sao lưu; `import` và `verify` trên VM; bật cờ; kiểm health, `rag_v2.warm`, `knowledge_runtime_ack`; E2E từng vai trò trên bản chạy thật |

Mỗi giai đoạn: nhánh riêng nối tiếp, commit khi đạt, push và PR khi chủ dự án duyệt.

Lệnh kiểm:
- `npx vitest run src/features/training src/app/training src/app/registration`
- `npx tsc --noEmit -p .`
- `pytest tests/training tests/unit/test_access_matrix.py tests/campus_ops`
- `scripts/training_import_demo.py verify`

## 10. Việc chưa có căn cứ và cách xử lý

- **Phụ lục 1 và 2 của QĐ 1486** không tìm được. Bước làm theo ST tr. 26–27. Các điều kiện cụ thể là tham số QLĐT đặt khi ra thông báo của đợt (`trn_rounds.notice`): thời gian rút bớt, số tín chỉ tối thiểu còn lại sau khi rút, có cần lý do hay không.
- **"Quy trình hủy đăng ký môn học"** trong ST chỉ có tiêu đề, không có các bước. Trong đợt ĐKMH, sinh viên tự hủy rồi "Lưu đăng ký" (ST tr. 26). Ngoài đợt thì chỉ có rút bớt.
- **Nghỉ dạy, dạy bù; hủy hoặc gộp lớp không đủ sĩ số:** không có văn bản quy trình.
  - Không làm luồng riêng.
  - QLĐT điều chỉnh buổi học theo Điều 6.6.
  - Hủy lớp làm thủ công, có lý do và có thông báo; giao diện ghi rõ "chưa có quy định chi tiết".
- **Sĩ số tối thiểu để mở lớp, giới hạn tín chỉ riêng cho sinh viên bị cảnh báo:** không thấy trong các đoạn đã đọc, nên không đặt quy tắc.
- **Mức trung bình của chương trình demo** chỉ tính trên 2 học kỳ. Giao diện ghi nhãn "mô phỏng".

## 11. Rủi ro

| Rủi ro | Cách giảm |
|---|---|
| Hai kho (SQLite cho lịch, Postgres cho học liệu) không chung giao dịch | Outbox, khóa chống trùng, thử lại, hiện việc còn treo |
| Sinh lại lịch làm nhân đôi nhắc lịch, ICS hoặc buổi học liệu | `materialized_key` cố định; gắn buổi học liệu cũ với `meeting_key` ngay khi nhập |
| Dữ liệu demo trên VM | Cờ tắt mặc định; nhập chỉ thêm; `verify` khớp tuyệt đối trước khi bật; có sao lưu |
| Đăng ký đồng thời vượt sĩ số | Kiểm và ghi trong một giao dịch `BEGIN IMMEDIATE` (đã có trong `CampusOpsStore.tx`) |
| Bộ đọc KHGD sai cột ở văn bản khác KHMT K71 | QLĐT duyệt từng dòng; so tổng tín chỉ đọc được với tổng của chương trình; lệch thì không cho nhập |
| Báo cáo đồ án đang 144/150 trang | Mục mới chừng 8–12 trang, phải cắt chỗ khác. Chủ dự án quyết định lúc nào thêm |

## 12. Soát lại ngày 21/12 trước khi làm: các chỗ đã sửa

1. **Giờ học.** Dữ liệu hiện có dùng 4 ca, không theo tiết, nên bản cũ không thể khớp tuyệt đối. Đã thêm `trn_period_sets` gồm `DEMO_CA4` và `HUCE_15`.
2. **Thi giữa kỳ** nằm trong tuần học. Quy tắc tuần thi chỉ áp cho thi cuối kỳ.
3. **Giờ thi** không trùng mốc tiết. `trn_exams` lưu giờ bắt đầu và kết thúc.
4. **Điều 6.4.** Giới hạn 15 giờ/tuần và 4 giờ/ngày chỉ áp cho lớp học tập trung. Lớp bình thường phải trải đều. Đã thêm `NOT_SPREAD` và `SPECIAL_NEEDS_DECISION`.
5. **Điều 8.2b.** 30% tính trên tổng khối lượng của chương trình, lũy kế, không tính theo học kỳ.
6. **Đăng ký.** Bổ sung theo Điều 3, 7, 19.5 và lịch thật trong ST:
   - mỗi học kỳ có nhiều đợt (ĐKMH, lấy nguyện vọng, đăng ký LOPNV, rút bớt): `trn_rounds`;
   - học kỳ phụ chỉ mở lớp từ nguyện vọng;
   - thêm quy tắc song hành; thêm danh sách sinh viên chưa đăng ký;
   - học phần cấp chứng chỉ không tính vào tín chỉ.
7. **Đồng bộ học liệu.** `LearningService.admin()` viết cứng SYSTEM_ADMIN, và bản xem trước gắn với phiên. Đã ghi cách xử lý (mục 2.2, mục 5), cùng việc gắn buổi học liệu cũ khi nhập.
8. **Chương trình đào tạo.** Kho tri thức không có học kỳ; tiên quyết là mũi tên trong sơ đồ. Đổi sang đọc PDF gốc theo cột (đã thử trên KHMT K71) và nhập tay các quan hệ tiên quyết.
9. **Nhập dữ liệu demo** chạy quy tắc ở chế độ báo cáo, không chặn.
10. **Cờ tính năng.** Ghi đúng nơi khai báo và lệnh sinh lại cho web.
11. **Căn cứ.** Ghi rõ Phụ lục 1, 2 không có. Bỏ một trích dẫn phụ lục chưa kiểm ở mục ngoài phạm vi. Sửa số văn bản KHGD theo danh mục (283 mục).

Sau các sửa đổi trên, không còn quyết định nào chặn việc bắt đầu GĐ1.

## 13. Trạng thái triển khai (21/12/2026, nhánh `feat/training-office`, chưa push)

Đã làm đủ GĐ1–GĐ7 theo §9. Cờ `training.office` và `training.registration` mặc định tắt. Router và bảng `trn_*` chỉ được nối khi API khởi động với cờ bật; bật cờ khi API đang chạy thì báo "cần khởi động lại".

**Bằng chứng (chạy trong ngày 21/12):**

- Kiểm thử tự động:
  - pytest: 440 test trên các bộ training, campus_ops, features, access matrix, architecture, agents (1 bỏ qua).
  - pytest riêng `tests/training`: 138 test.
  - vitest: 1319 test.
  - `tsc` sạch.
- Bảng kiểm quyền `tests/training/test_route_access.py`: 65 đường dẫn × 9 nhóm vai trò, khớp `access_matrix.allows`.
- E2E qua API trên bản chép dữ liệu của 8015: 268 PASS / 0 FAIL ở lần chạy sạch. Chuỗi kiểm: QLĐT → BGH → trưởng bộ môn → QLĐT → sinh viên → chốt → điều chỉnh buổi, kèm chặn sai vai trò ở từng bước.
- E2E trên trình duyệt thật (Playwright, chỉ thao tác giao diện) theo đủ các vai trò:
  - Web và API khớp nhau; không có lỗi 4xx/5xx ngoài 403 cố ý.
  - Các lỗi giao diện tìm được đã sửa trong commit `318b8476`.
- Nhập dữ liệu demo trên bản chép:
  - 96 lớp học phần, 112 buổi trong tuần, khớp 10.796/10.796 dòng lịch đã phát hành.
  - Gắn 48 lớp và 840 buổi học liệu.
  - Phát hiện 8 vấn đề có sẵn trong dữ liệu demo đang chạy: 6 ROOM_CLASH (lịch thi chồng lớp học) và 2 LECTURER_OUTSIDE_DEPARTMENT. Chưa sửa vì sửa sẽ đổi dữ liệu demo đang dùng.
- Bộ đọc KHGD:
  - Nhận 13/96 PDF có tổng khớp số in.
  - Từ chối 83 PDF, mỗi file có lý do cụ thể. Phần lớn do chính PDF tự mâu thuẫn (tổng cột khác số in, mã học phần in sai). Danh sách lý do chạy bằng `scripts/qa/khgd_coverage.py`.

**Chưa làm hoặc cố ý để lại:**

- Đổi giảng viên sau khi chốt học kỳ: làm được từ 23/12/2026, từ buổi chưa dạy trở đi, bắt buộc ghi lý do. Quy chế không nói riêng về việc này, nên người phân công vẫn là trưởng bộ môn hoặc Phòng QLĐT (Điều 8.3). Buổi đã dạy giữ tên người đã dạy; lịch, lớp học liệu và thông báo đi theo như khi điều chỉnh buổi. Giờ chuẩn trên trang phân công tính buổi đã dạy cho người đã dạy, buổi còn lại cho người nhận lớp.
- `target_classes` chỉ dùng để lập kế hoạch, không giới hạn đăng ký; sinh viên lọc theo học phần trong chương trình của mình.
- Ngày nghỉ chỉ có trong `config/ops/business-calendar.json` cho năm 2026–2027. Năm sau phải bổ sung lịch nghỉ trước khi xếp lịch.
- Kết quả học tập dùng cho tiên quyết là bản mô phỏng có nhãn: học phần đã đăng ký ở học kỳ đã chốt trước đó được coi là đã học, khoảng 90% là đạt. Chưa nối bảng điểm thật.
- Chưa triển khai lên VM; cần duyệt push, PR và deploy.

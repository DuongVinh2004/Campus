# Kế hoạch chi tiết: Phòng Đào tạo trong Campus 24/7 (kế hoạch năm học, thời khóa biểu, phân công, đăng ký, lịch thi)

Ngày 21/12/2026, nhánh `feat/timetable-business-plan`. Tài liệu này thay bản kế hoạch rút gọn trước đó.

## 0. Mục tiêu, phạm vi và căn cứ

**Mục tiêu.** Lịch học, lịch dạy, lịch thi, chiếm dụng phòng và lớp học liệu đều sinh ra từ nghiệp vụ đào tạo làm ngay
trong ứng dụng, đúng người làm và đúng quy tắc của quy chế. Bỏ cách hiện tại: lịch viết cứng trong
`services/api/src/campus247/infrastructure/repositories/demo_semester.py` (và `scripts/demo/campus_2026hk1.py`), rồi
`scripts/seed_demo_campus.py` chép thành từng dòng trong `ops_schedule`.

**Căn cứ.** Đều có trong kho tri thức của ứng dụng (`data/rag_v2_index/units.jsonl`):
- **QĐ 1486:** Quy chế đào tạo HUCE, Quyết định 1486 ngày 06/11/2023, Điều 3, 6, 7, 8.
- **ST:** Sổ tay sinh viên HUCE 2026–2027, trang 26–28 (quy trình đăng ký, mở lớp nguyện vọng, rút bớt) và bảng giờ tiết học.
- **KHGD:** 79 văn bản "Kế hoạch giảng dạy …" (chương trình đào tạo theo ngành, khóa: học phần theo học kỳ, tín chỉ, học phần tiên quyết).

Mỗi quy tắc dưới đây ghi khoản làm căn cứ. Việc nào kho chưa có văn bản thì ghi **[chưa có căn cứ]** và xử lý như mục 10.

**Vị trí trong kiến trúc.** Ngoài đời, thời khóa biểu thuộc hệ thống quản lý đào tạo của trường; Campus 24/7 là bên dùng.
Vì vậy mô-đun mới là **"Phòng Đào tạo mô phỏng"**, đứng sau cổng `TimetableSource`:
- Các trang Lịch học, Lịch dạy, Phòng, Học liệu, nhắc lịch, trợ lý chỉ đọc qua cổng đó.
- Sau này có kết nối thật thì chỉ thay adapter.
- Dữ liệu vẫn là mô phỏng và giao diện ghi rõ điều đó.

**Ngoài phạm vi.** Học phí (Phòng Tài vụ, ST tr. 28); điểm và bảng điểm thật; học cùng lúc hai chương trình (QĐ 1486 Phụ lục 11);
phân công giám thị; kết nối cổng sinhvien.huce.edu.vn.

## 1. Quy trình nghiệp vụ và người làm

| # | Bước | Người làm | Kết quả | Căn cứ |
|---|---|---|---|---|
| 1 | Lập kế hoạch năm học: các học kỳ, tuần học, tuần thi, đợt đăng ký, hạn rút bớt, ngày nghỉ | Phòng QLĐT | Kế hoạch năm học (nháp) | QĐ 1486 Điều 6.2, 6.5 |
| 2 | Trình và phê duyệt kế hoạch năm học, ít nhất 6 tuần trước năm học | QLĐT trình, **Ban giám hiệu** duyệt hoặc trả lại | Kế hoạch đã duyệt | Điều 6.5 |
| 3 | Quyết định học kỳ phụ, và lịch tập trung của học phần đặc thù, thực hành, thí nghiệm | **Hiệu trưởng** (Ban giám hiệu) | Quyết định kèm kế hoạch | Điều 6.2, 6.4 |
| 4 | Mở lớp học phần cho học kỳ theo kế hoạch giảng dạy chuẩn của từng ngành, khóa | Phòng QLĐT | Danh sách lớp học phần | Điều 6.3; KHGD |
| 5 | Xếp thời khóa biểu (thứ, tiết, phòng, tuần) và lịch thi, xong ít nhất 4 tuần trước học kỳ | Phòng QLĐT | Thời khóa biểu, lịch thi | Điều 6.3, 6.4, 6.6 |
| 6 | Phân công giảng viên cho lớp học phần, căn cứ thời khóa biểu | **Trưởng bộ môn** (đơn vị chuyên môn). Kỹ sư, kiến trúc sư: phối hợp QLĐT | Lớp có giảng viên | Điều 8.3; ST tr. 27 |
| 7 | Công bố kế hoạch học kỳ và hướng dẫn đăng ký | Phòng QLĐT | Sinh viên xem được thời khóa biểu | Điều 6.3, 7.1 |
| 8 | Đăng ký học tập: học phần mới, học lại, cải thiện; xem thời khóa biểu, chọn lớp, "Lưu đăng ký" | **Sinh viên** | Đăng ký | Điều 7.2; ST tr. 26 |
| 9 | Mở lớp theo nguyện vọng (học lại): thông báo, sinh viên gửi nguyện vọng, QLĐT mở và xếp lớp, bộ môn phân công, sinh viên đăng ký | QLĐT, sinh viên, bộ môn | Lớp mở thêm | ST tr. 27 |
| 10 | Chốt danh sách lớp; phát hành lịch học, lịch dạy, chiếm phòng; tạo lớp học liệu | Phòng QLĐT | Lịch có hiệu lực | Điều 6.6 |
| 11 | Rút bớt học phần: QLĐT thông báo điều kiện và hạn, sinh viên gửi yêu cầu, QLĐT xử lý và báo kết quả | Sinh viên, Phòng QLĐT | Đăng ký đã rút | Điều 7.3 (Phụ lục 2); ST tr. 27 |
| 12 | Điều chỉnh thời khóa biểu trong học kỳ: đổi phòng, đổi giờ, hủy một buổi | Phòng QLĐT (quản lý thời khóa biểu) | Lịch mới và thông báo | Điều 6.6 |
| 13 | Giảng viên xin nghỉ hoặc dạy bù; hủy hay gộp lớp không đủ sĩ số | — | — | **[chưa có căn cứ]** |
| 14 | Giảng dạy, học theo lịch | Giảng viên, sinh viên | — | ST tr. 27 |

## 2. Vai trò và quyền (UAM `services/api/src/campus247/domain/access_matrix.py`)

### 2.1 Vai trò mới

| Mã | Tên hiển thị | Cách có trong danh bạ mô phỏng | Tài khoản mẫu |
|---|---|---|---|
| `TRAINING_OFFICER` | Chuyên viên Phòng Quản lý đào tạo | `role: "TRAINING_OFFICER"` trong `local_directory` | `qldt.demo01`, `qldt.demo02` (hai người, để duyệt chéo được) |
| `ACADEMIC_BOARD` | Ban giám hiệu | `role: "ACADEMIC_BOARD"` | `bgh.demo01` |
| `DEPARTMENT_HEAD` | Trưởng bộ môn | Không là dòng riêng: tài khoản giảng viên có `department_code` và `heads_department: true`. Phiên đăng nhập mang vai trò (`LECTURER`, `DEPARTMENT_HEAD`) và `unit_ids = (department_code,)` | 1 trưởng bộ môn cho mỗi bộ môn mô phỏng |

Phần mã phải đổi để có vai trò mới:
- `ports/identity.py` (`IdentityRole`);
- `infrastructure/identity/local_directory.py` (`_ROLES`, kiểm `staff_code`, đọc `department_code` và `heads_department`);
- `access_matrix.ROLES` và `ROLE_LABELS`;
- web: `Role` và `inferredRole` trong `components/AppShell.tsx`, nhãn vai trò, `scripts/uam_matrix.py`.

Danh bạ thêm thông tin:
- giảng viên: `department_code`;
- sinh viên: `program_code` (ngành), `cohort` (khóa), `class_code` (đã có).

### 2.2 Khóa quyền mới

| Khóa | Mô tả | Vai trò và phạm vi |
|---|---|---|
| `training.year_plan` | Soạn, trình kế hoạch năm học | TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL |
| `training.year_approve` | Duyệt hoặc trả lại kế hoạch năm học; quyết định học kỳ phụ và lịch tập trung | ACADEMIC_BOARD=OTHERS, SYSTEM_ADMIN=OTHERS (quy tắc người duyệt duy nhất `sole_approver`) |
| `training.catalog` | Học phần, chương trình đào tạo (nhập từ KHGD) | TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL |
| `training.schedule` | Mở lớp học phần, xếp thời khóa biểu, lịch thi, công bố, mở và đóng đăng ký, chốt, điều chỉnh, ghi danh theo lớp, xử lý rút bớt và nguyện vọng | TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL |
| `training.assign` | Phân công giảng viên | DEPARTMENT_HEAD=MEMBER (bộ môn mình), TRAINING_OFFICER=ALL (chương trình kỹ sư, kiến trúc sư phối hợp, Điều 8.3), SYSTEM_ADMIN=ALL |
| `training.view_plan` | Xem kế hoạch học kỳ và thời khóa biểu đã công bố | mọi vai trò = ALL |
| `registration.enrol` | Đăng ký, hủy trong đợt, gửi rút bớt, gửi nguyện vọng | STUDENT=OWN |
| `schedule.view` (đã có) | Lịch học, lịch dạy của mình | không đổi |

Sửa khóa cũ:
- `learning.catalog` thêm TRAINING_OFFICER, vì Phòng QLĐT tạo lớp học phần.
- `room.view` thêm hai vai trò mới.
- Cán bộ phòng ban (`SUPPORT_OFFICER`) **không** có quyền nào ở trên.

### 2.3 Menu

| Vai trò | Mục mới |
|---|---|
| TRAINING_OFFICER | "Phòng Đào tạo" → `/training` (Năm học, Học phần, Học kỳ, Thời khóa biểu, Lịch thi, Đăng ký và rút bớt, Nguyện vọng) |
| ACADEMIC_BOARD | "Phê duyệt kế hoạch" → `/training/approvals` |
| DEPARTMENT_HEAD | "Phân công giảng dạy" → `/training/assignments` |
| STUDENT | "Đăng ký học phần" → `/registration`, chỉ hiện khi có đợt mở hoặc đang trong hạn rút bớt |
| SYSTEM_ADMIN | Tất cả các mục trên |

Kiểm bằng `AppShell.uam.test.tsx`: menu của mỗi vai trò khớp đúng UAM.

## 3. Dữ liệu

Các bảng mới nằm trong `campus-ops.sqlite3`, cùng `ops_rooms`, `ops_room_bookings`, `ops_schedule`. Nhờ vậy kiểm trùng phòng
với lượt đặt phòng chạy trong một giao dịch. Mọi bảng có `created_at`, `updated_at`, `revision` (khóa lạc quan), `deleted_at`
(xóa mềm), và nguồn `source` (`TRAINING_OFFICE` hoặc `IMPORTED_DEMO`).

| Bảng | Cột chính | Ghi chú |
|---|---|---|
| `trn_years` | id, code (`2026-2027`), starts_on, ends_on, status (`DRAFT`→`SUBMITTED`→`APPROVED`, `SUBMITTED`→`DRAFT` khi trả lại), submitted_by, decided_by, decision_note | Đã duyệt thì khóa; muốn đổi phải tạo bản sửa đổi rồi trình lại |
| `trn_terms` | id, year_id, code (`HK1`, `HK2`, `HKP`), kind (`MAIN`/`SUMMER`), starts_on (thứ Hai), teaching_weeks, exam_weeks, registration_opens_at/closes_at, withdrawal_closes_at, status (`PLANNING`→`PUBLISHED`→`REGISTRATION_OPEN`→`REGISTRATION_CLOSED`→`FINALIZED`), published_at | Ngày nghỉ lấy từ `config/ops/business-calendar.json` |
| `trn_periods` | no (1–15), starts, ends | Lấy theo bảng giờ trong Sổ tay: tiết 1 6h30–7h20 … tiết 15 20h05–20h55. Tiết 3 (8h30–9h10) và tiết 9 (14h30–15h10) dài 40 phút đúng như văn bản ghi |
| `trn_departments` | code, name, faculty_code | Bộ môn mô phỏng |
| `trn_courses` | id, code, name, credits, department_code, hours (`{lt, th, tn, da}`), room_kind_needed | Học phần |
| `trn_curricula` | id, program_code, cohort, total_credits, source_unit_ids | Chương trình đào tạo (KHGD) |
| `trn_curriculum_items` | curriculum_id, semester_no, course_code, credits, prerequisite_codes, corequisite_codes, prior_codes | Từ KHGD, giữ đoạn nguồn để đối chiếu |
| `trn_sections` | id, term_id, course_id, section_code (`IT3090-66IT1`), capacity, delivery (`ONSITE`/`ONLINE`), target_classes, lecturer_subject_id, assignment_status (`UNASSIGNED`/`ASSIGNED`), status (`DRAFT`/`OPEN`/`CANCELLED`), learning_offering_id | Lớp học phần |
| `trn_meetings` | id, section_id, weekday (0–6), period_from, period_to, room_code, weeks (danh sách tuần học), kind (`LT`/`TH`/`TN`) | Buổi theo tuần |
| `trn_exams` | id, section_id hoặc course_id, date, period_from, period_to, rooms (`[{room_code, seats}]`) | Lịch thi trong tuần thi |
| `trn_enrolments` | id, section_id, student_code, subject_id, source (`STUDENT`/`CLASS_IMPORT`/`WISH`), status (`ACTIVE`/`CANCELLED`/`WITHDRAWN`), created_at | Ràng buộc: một đăng ký đang hiệu lực cho mỗi (sinh viên, học phần, học kỳ) |
| `trn_withdrawals` | id, enrolment_id, reason, status (`PENDING`/`APPROVED`/`REJECTED`), decided_by, note | Rút bớt sau đợt đăng ký |
| `trn_wishes` | id, term_id, course_code, student_code, status | Nguyện vọng mở lớp |
| `trn_previews` | id, actor, action, payload, payload_hash, findings, expires_at, used_at | Xem trước có mã ràng buộc, giống `ops_booking_previews` |
| `trn_outbox` | id, kind (`MATERIALIZE`/`LEARNING_SYNC`/`NOTIFY`), payload, attempts, done_at, last_error | Việc chạy sau, xem mục 5 |

Đổi `ops_schedule` theo kiểu chỉ thêm cột:
- `section_id`, `meeting_key` (meeting_id + ngày), `exam_id`, `materialized_key` UNIQUE.
- Khóa `materialized_key` = hash(section_id, meeting_key, owner_key) cố định. Nhờ vậy sinh lại lịch không đổi `id` dòng, nhắc lịch (`reminders.py`) và lịch xuất ICS không bị nhân đôi.
- Dòng sự kiện cá nhân (`PERSONAL`) không bị chạm tới.

## 4. Quy tắc kiểm (mã xác định trong `domain/training/rules.py`, không có I/O)

Mỗi quy tắc trả về một phát hiện gồm mã, mức (`BLOCK` hoặc `WARN`), câu tiếng Việt và căn cứ. Phần xem trước hiện đủ các phát hiện;
còn phát hiện `BLOCK` thì không xác nhận được.

| Mã | Mức | Khi nào | Căn cứ |
|---|---|---|---|
| `TERM_WEEKS_TOO_FEW` | BLOCK | Học kỳ chính < 15 tuần học hoặc < 3 tuần thi; học kỳ phụ < 5 hoặc < 1 | Điều 6.2 |
| `TWO_MAIN_TERMS` | BLOCK | Năm học không đủ 2 học kỳ chính | Điều 6.2 |
| `YEAR_PLAN_LATE` | WARN | Trình kế hoạch năm học muộn hơn 6 tuần trước ngày bắt đầu | Điều 6.5 |
| `TIMETABLE_LATE` | WARN | Công bố thời khóa biểu muộn hơn 4 tuần trước học kỳ | Điều 6.6 |
| `SUMMER_TERM_NEEDS_DECISION` | BLOCK | Có học kỳ phụ mà chưa có quyết định của Ban giám hiệu | Điều 6.2 |
| `CONCENTRATED_LOAD` | BLOCK, trừ khi có quyết định | Một học phần > 15 giờ/tuần hoặc > 4 giờ/ngày. Đếm "giờ giảng" theo số tiết (cách hiểu được ghi trên giao diện). Học phần TH, TN, đặc thù cần quyết định của Hiệu trưởng | Điều 6.4 |
| `ONLINE_SHARE` | WARN | Tổng tín chỉ lớp trực tuyến của một chương trình vượt 30% tổng tín chỉ chương trình | Điều 8.2b |
| `ROOM_CLASH` | BLOCK | Trùng phòng với buổi học khác, lịch thi hoặc lượt đặt phòng đã duyệt | — (điều kiện vật lý; văn bản không nêu) |
| `ROOM_TOO_SMALL` | BLOCK | Sức chứa phòng < sĩ số tối đa của lớp | — (điều kiện vật lý) |
| `ROOM_KIND` | BLOCK | Buổi TN không ở phòng thí nghiệm; buổi LT ở phòng tự học | — |
| `ROOM_CLOSED` | BLOCK | Buổi rơi vào ngày nghỉ trong lịch nghiệp vụ; buổi đó được bỏ khỏi danh sách tuần | `business-calendar.json` |
| `LECTURER_CLASH` | BLOCK | Giảng viên có hai buổi cùng thời gian (gồm cả lịch thi coi chính lớp mình nếu có) | — |
| `LECTURER_OUTSIDE_DEPARTMENT` | BLOCK | Trưởng bộ môn phân công người ngoài bộ môn, hoặc cho học phần của bộ môn khác | Điều 8.3 |
| `SECTION_UNASSIGNED` | WARN khi công bố, BLOCK khi chốt | Lớp chưa có giảng viên | Điều 8.3; ST tr. 26 (thời khóa biểu hiện tên giảng viên) |
| `SECTION_FULL` | BLOCK | Lớp đã đủ sĩ số | — (văn bản không nêu; sĩ số do QLĐT đặt khi mở lớp) |
| `STUDENT_CLASH` | BLOCK | Trùng tiết với lớp đã đăng ký | — (văn bản không nêu; một người không học hai nơi cùng lúc) |
| `DUPLICATE_COURSE` | BLOCK | Đăng ký hai lớp cùng học phần trong một học kỳ | Điều 7.2 |
| `CREDITS_ABOVE_MAX` | BLOCK | Tổng tín chỉ > 3/2 khối lượng trung bình một học kỳ theo kế hoạch chuẩn của ngành, khóa | Điều 7.3b |
| `CREDITS_BELOW_MIN` | WARN khi đăng ký; QLĐT nhận danh sách khi đóng đợt | Tổng < 2/3 mức trung bình | Điều 7.3a |
| `REGISTRATION_WINDOW` | BLOCK | Ngoài đợt đăng ký (hoặc ngoài hạn rút bớt) | Điều 7.1; ST tr. 27 |
| `PREREQUISITE_MISSING` | BLOCK | Chưa đạt học phần tiên quyết hoặc học trước | Điều 3; KHGD. Cần kết quả học tập, xem giai đoạn 7 |
| `EXAM_OUTSIDE_WEEKS` | BLOCK | Lịch thi ngoài tuần thi của học kỳ | Điều 6.2 |
| `EXAM_STUDENT_CLASH` | BLOCK | Một sinh viên có hai môn thi trùng giờ | — |
| `EXAM_SEATS` | BLOCK | Tổng chỗ các phòng thi < số sinh viên của lớp | — |

"Mức trung bình một học kỳ" = tổng tín chỉ chương trình ÷ số học kỳ trong KHGD của ngành, khóa sinh viên. Với chương trình mô phỏng
chỉ có 2 học kỳ thì lấy trung bình của 2 kỳ đó, và ghi rõ là mô phỏng.

## 5. Phát hành lịch và đồng bộ (một nguồn, không chép tay)

1. **Chốt học kỳ** (`FINALIZED`, sau khi đóng đăng ký) và **điều chỉnh sau chốt** đều ghi việc vào `trn_outbox` trong cùng giao dịch.
2. **`MATERIALIZE`** (chạy ngay trong tiến trình, cùng kho SQLite):
   - Tạo hoặc cập nhật dòng `ops_schedule` cho từng sinh viên đang ghi danh (`owner_key = student_code`) và giảng viên (`GV:<subject_id>`), loại `CLASS` hoặc `EXAM`, theo `materialized_key`.
   - Buổi đã bỏ thì đánh `deleted_at`. Chỉ đụng các buổi **từ nay về sau**; buổi đã qua giữ nguyên.
   - Phòng bận tự đúng, vì `_busy()` đọc `ops_schedule`.
3. **`LEARNING_SYNC`** (job nền với leader lock sẵn có; thử lại theo lũy tiến):
   - Gọi dịch vụ học liệu trong tiến trình để tạo hoặc cập nhật học kỳ, học phần, lớp học phần (`offering-create`), thành viên (`member-create`, `member-update` khi rút) và buổi học (`session-create`/`session-update`) theo buổi của thời khóa biểu.
   - Người thực hiện là danh tính hệ thống `training-sync`, được ghi nhật ký.
   - Lỗi thì giữ trong outbox và hiện trạng thái "Đang đồng bộ học liệu, còn N việc" trên trang QLĐT.
   - Học liệu nằm trên Postgres nên không chung giao dịch với SQLite. Outbox bảo đảm chạy lại không tạo trùng (khóa theo `section_id`).
4. **`NOTIFY`:** `store.notify`, và web push nếu bật, gửi tới sinh viên và giảng viên bị ảnh hưởng. Ví dụ: "IT3090 · 66IT1: buổi thứ Ba 13/01 chuyển sang phòng H3-301".
5. **Cổng `TimetableSource`:** `list_schedule`, `_busy`, `reminders.py`, `proactive/providers.py`, ICS, lưới phòng trống tiếp tục đọc `ops_schedule`, nên không phải viết lại. Phần đọc thời khóa biểu đã công bố (trang đăng ký, trợ lý) đi qua cổng này.

## 6. API (FastAPI, `presentation/training.py`, `presentation/registration.py`)

Mọi thao tác ghi đều theo mẫu đang dùng cho đặt phòng (`preview_booking` / `confirm_booking`):
- `…:preview` trả về hiệu ứng, phát hiện và `preview_id`;
- xác nhận cần `preview_id` cùng header `Idempotency-Key`; kiểm hash nội dung, hạn dùng và lần dùng;
- ghi `ops_audit`, gửi thông báo; giao diện có thẻ xác nhận và toast.

**Phòng QLĐT** (`training.year_plan`, `training.catalog`, `training.schedule`):
- `GET|POST /v1/training/years`, `PUT /v1/training/years/{id}`, `POST /v1/training/years/{id}:submit`
- `GET|POST /v1/training/years/{id}/terms`, `PUT /v1/training/terms/{id}`
- `GET|POST /v1/training/courses`, `PUT|DELETE /v1/training/courses/{id}`
- `GET /v1/training/curricula`, `POST /v1/training/curricula:import-preview|import` (từ KHGD trong kho, kèm đoạn nguồn)
- `GET|POST /v1/training/terms/{id}/sections` (`:preview`), `PUT|DELETE /v1/training/sections/{id}` (xóa = hủy lớp có lý do, chỉ khi chưa chốt)
- `POST /v1/training/sections/{id}/meetings:preview|` , `DELETE /v1/training/meetings/{id}`
- `GET /v1/training/terms/{id}/grid?by=room|lecturer|class|course&week=` (lưới tuần)
- `GET /v1/training/rooms/free?term=&weekday=&from=&to=&kind=&capacity=` (gợi ý phòng)
- `POST /v1/training/terms/{id}/exams:preview|`, `DELETE /v1/training/exams/{id}`
- `POST /v1/training/sections/{id}/enrol-class:preview|` (ghi danh theo lớp hành chính)
- `POST /v1/training/terms/{id}:publish|open-registration|close-registration|finalize` (mỗi lệnh có `:preview`)
- `POST /v1/training/meetings/{id}/changes:preview|` (đổi phòng, đổi giờ, hủy một buổi sau chốt)
- `GET /v1/training/withdrawals`, `POST /v1/training/withdrawals/{id}:decide`
- `GET /v1/training/terms/{id}/wishes`, `POST /v1/training/terms/{id}/wishes:open-section` (mở lớp từ nguyện vọng)
- `GET /v1/training/terms/{id}/sync` (tình trạng outbox)

**Ban giám hiệu** (`training.year_approve`):
- `GET /v1/training/approvals`, `POST /v1/training/years/{id}:approve|return` (ghi chú ≥ 8 ký tự)
- `POST /v1/training/terms/{id}/decisions` (học kỳ phụ, lịch tập trung)

**Trưởng bộ môn** (`training.assign`):
- `GET /v1/training/assignments?term=` (chỉ lớp của bộ môn mình)
- `POST /v1/training/sections/{id}/assignment:preview|`

**Sinh viên** (`registration.enrol`):
- `GET /v1/registration/current`: đợt đang mở, lớp mở theo kế hoạch chuẩn của mình, đăng ký của mình, tổng tín chỉ và giới hạn
- `POST /v1/registration/enrolments:preview|`, `DELETE /v1/registration/enrolments/{id}` (trong đợt)
- `POST /v1/registration/withdrawals:preview|` (sau đợt, trong hạn), `GET /v1/registration/withdrawals`
- `POST /v1/registration/wishes`, `GET /v1/registration/wishes`

**Mọi người** (`training.view_plan`):
- `GET /v1/training/published/terms/{id}`: thời khóa biểu đã công bố, dùng cho trang tra cứu và cho trợ lý trả lời "lớp X học ở đâu".

Lỗi trả theo problem+json với `code` là mã quy tắc ở mục 4 và `detail` tiếng Việt. Mọi thao tác ghi có giới hạn tần suất như các router hiện có.

## 7. Giao diện (Next.js 16, `apps/web/src/app/training/**`, `apps/web/src/features/training/**`)

**Phòng QLĐT, `/training`:**
1. **Tổng quan:** học kỳ đang làm, trạng thái từng bước của mục 1 (đủ hay còn thiếu), cảnh báo hạn (Điều 6.5, 6.6), tình trạng đồng bộ học liệu.
2. **Năm học:** form năm học và các học kỳ (ngày, số tuần, tuần thi, đợt đăng ký, hạn rút). Lịch trực quan có ngày nghỉ. Nút "Trình Ban giám hiệu".
3. **Học phần và chương trình:**
   - bảng học phần (mã, tên, tín chỉ, bộ môn, loại giờ);
   - "Nhập từ kế hoạch giảng dạy": chọn văn bản, xem trước các dòng nhập kèm đoạn nguồn, xác nhận.
4. **Thời khóa biểu:**
   - Lưới tuần, trục ngang thứ Hai–Chủ nhật, trục dọc tiết 1–15. Xem theo phòng, giảng viên, lớp hành chính hoặc học phần.
   - Thêm buổi bằng cách chọn ô. Panel bên phải gồm: học phần hay lớp; phòng gợi ý (đúng loại, đủ chỗ, còn trống); các tuần áp dụng.
   - Phát hiện hiện ngay trên ô: đỏ là BLOCK, vàng là WARN, kèm căn cứ.
5. **Lớp học phần:** danh sách có lọc (học phần, bộ môn, đã hay chưa phân công, sĩ số), ghi danh theo lớp hành chính.
6. **Lịch thi:** lưới các tuần thi, chọn phòng và số chỗ, kiểm trùng của sinh viên.
7. **Đăng ký:** mở hoặc đóng đợt (thẻ xác nhận nêu số lớp, số sinh viên); theo dõi sĩ số; danh sách sinh viên dưới mức tối thiểu.
8. **Rút bớt, nguyện vọng:** hàng đợi xử lý; mở lớp từ nguyện vọng.
9. **Chốt và điều chỉnh:**
   - "Chốt học kỳ" có xem trước số dòng lịch sẽ sinh, số sinh viên, giảng viên và thông báo.
   - Điều chỉnh một buổi gồm đổi phòng, đổi giờ, hủy, có lý do. Xem trước nêu ai bị ảnh hưởng.

**Ban giám hiệu, `/training/approvals`:** kế hoạch chờ duyệt hiển thị dạng tóm tắt và lịch; nút Duyệt hoặc Trả lại kèm ghi chú.
Quyết định học kỳ phụ và lịch tập trung.

**Trưởng bộ môn, `/training/assignments`:** lớp học phần của bộ môn; chọn giảng viên trong bộ môn. Thấy ngay lịch bận của
giảng viên và số giờ dạy trong học kỳ.

**Sinh viên, `/registration`:**
- Thanh tín chỉ (hiện có / tối thiểu / tối đa); các lớp mở theo kế hoạch chuẩn, lọc theo học phần.
- Xem trước lịch tuần khi thêm lớp; nút "Lưu đăng ký" có thẻ xác nhận.
- Gửi rút bớt, gửi nguyện vọng.
- Sau khi chốt, trang Lịch học hiện lịch thật của các lớp đã đăng ký.

Giảng viên: trang Lịch dạy không đổi cách dùng.

Mọi màn có trạng thái tải, rỗng, lỗi; nhãn tiếng Việt; dùng các thẻ đã có kiểu nền; dùng được bằng bàn phím
(lưới có `role="grid"`, phím mũi tên).

## 8. Chuyển dữ liệu đang chạy (local 8015 và VM)

Lệnh `scripts/training_import_demo.py plan|import|verify`, theo nếp của `seed_demo_campus.py`: sao lưu kèm SHA-256 trước khi ghi, có biên nhận, chạy lại không tạo trùng.
1. Tạo năm học 2026–2027 (trạng thái `APPROVED`, nguồn `IMPORTED_DEMO`), HK1, HK2, học phần, bộ môn.
2. Tạo lớp học phần từ `demo_semester.sections()`, buổi từ các slot, giảng viên từ `section_instructor`, lịch thi từ `EXAMS`.
3. Ghi danh từ thành viên các lớp hành chính.
4. Gắn các dòng `ops_schedule` đang có vào section và meeting (điền `section_id`, `meeting_key`, `materialized_key`), **không đổi nội dung dòng**.
5. Gắn 13 lớp học liệu HK1 vào `learning_offering_id` tương ứng.
6. Bước `verify`: sinh lịch từ bảng mới, so **từng dòng** (người, học phần, bắt đầu, kết thúc, phòng, loại) với `ops_schedule`; phải bằng nhau tuyệt đối.

Danh bạ: thêm tài khoản QLĐT, Ban giám hiệu; thêm `department_code` và `heads_department` cho giảng viên; thêm `program_code` và `cohort` cho sinh viên.
Chỉ thêm trường, không đổi khóa hay mật khẩu sẵn có.

Đổi giờ học mô phỏng từ 4 ca sang tiết 1–15 là một bước riêng, có thông báo, sau khi luồng mới chạy ổn (giai đoạn 6):
- ca 1 → tiết 1–3, ca 2 → tiết 4–6, ca 3 → tiết 7–9, ca 4 → tiết 10–12;
- chỉ áp cho các buổi từ ngày đổi trở đi.

Cờ tính năng: `training.office` (mặc định tắt) và `training.registration` (mặc định tắt).
- Tắt cờ thì các trang hiện nay vẫn chạy như cũ, vì vẫn đọc `ops_schedule`.
- Rollback = tắt cờ, rồi khôi phục bản sao lưu SQLite nếu cần.

## 9. Giai đoạn, tiêu chí xong và kiểm thử

| GĐ | Nội dung | Xong khi (kiểm bằng gì) |
|---|---|---|
| 1 | Bảng, quy tắc mục 4 (trừ tiên quyết), cổng `TimetableSource`, lệnh nhập dữ liệu demo | Mỗi quy tắc có test đơn vị nêu khoản (ca đúng và ca vi phạm). `verify` khớp tuyệt đối trên bản sao dữ liệu 8015. Bộ test hiện có đạt |
| 2 | Vai trò mới, UAM, danh bạ, menu | `test_access_matrix.py` ghim role set; test API 403 cho từng vai trò ở mọi đường dẫn; `AppShell.uam.test.tsx` cho 3 vai trò mới; `UAM_MATRIX.md` sinh lại |
| 3 | Năm học và phê duyệt; học phần; nhập KHGD; lớp học phần; lưới thời khóa biểu; lịch thi; phân công; công bố | Test service (SQLite tạm) cho từng lệnh; vitest cho lưới, form, thẻ xác nhận; E2E trên trình duyệt 8015: QLĐT lập kế hoạch, BGH duyệt, QLĐT xếp lớp và lịch thi, trưởng bộ môn phân công, QLĐT công bố |
| 4 | Đăng ký của sinh viên, hủy trong đợt, ghi danh theo lớp, đóng đợt, rút bớt, nguyện vọng | Test từng mã chặn hoặc cảnh báo; tải đồng thời 50 sinh viên vào một lớp sĩ số 40: đúng 40 đăng ký, không vượt (khóa giao dịch); E2E sinh viên |
| 5 | Chốt, phát hành, outbox, đồng bộ học liệu, thông báo, điều chỉnh sau chốt | Sinh lại không đổi `id` dòng; buổi đã qua không đổi; chạy outbox hai lần không tạo trùng lớp hay buổi học liệu; nhắc lịch không nhân đôi; trang Lịch học, Lịch dạy, Phòng, Học liệu khớp nhau (mở rộng `scripts/qa/audit_20261217/data_integrity.py`) |
| 6 | Đổi giờ mô phỏng sang tiết 1–15; đổi 1–2 ngành sang học phần thật từ KHGD | Lịch hiện đúng giờ tiết theo Sổ tay; trợ lý trả lời về chương trình học khớp trang lịch |
| 7 | Kiểm tiên quyết và học trước (cần kết quả học tập mô phỏng, có nhãn) | Test `PREREQUISITE_MISSING` |
| 8 | Triển khai VM | Chủ dự án duyệt; sao lưu; chạy `import`, `verify` trên VM; bật cờ; kiểm health, `rag_v2.warm`, `knowledge_runtime_ack`; E2E từng vai trò trên bản chạy thật |

Mỗi giai đoạn: nhánh riêng tách từ nhánh trước, commit khi đạt, push và PR khi chủ dự án duyệt.

Lệnh kiểm:
- `npx vitest run src/features/training src/app/training`
- `npx tsc --noEmit -p .`
- `pytest tests/training tests/unit/test_access_matrix.py tests/campus_ops`
- `scripts/training_import_demo.py verify`

## 10. Việc chưa có căn cứ và cách xử lý

- **Nghỉ dạy, dạy bù do giảng viên đề nghị; hủy hoặc gộp lớp không đủ sĩ số:** kho chưa có văn bản quy trình. Không làm luồng riêng cho đến khi có văn bản của trường.
  - Trong lúc chờ, QLĐT điều chỉnh buổi học theo Điều 6.6 (mục 1 bước 12).
  - Hủy lớp làm thủ công, có lý do, có thông báo, ghi rõ trên giao diện là "chưa có quy định chi tiết trong kho".
- **Phân công giám thị:** ngoài phạm vi.
- **"Giờ giảng" trong Điều 6.4:** tính theo số tiết. Cách hiểu này ghi trên màn hình kiểm.

## 11. Rủi ro

| Rủi ro | Cách giảm |
|---|---|
| Hai kho (SQLite cho lịch, Postgres cho học liệu) không chung giao dịch | Outbox, khóa theo `section_id`, thử lại, hiển thị việc còn treo |
| Sinh lại lịch làm nhân đôi nhắc lịch hoặc ICS | `materialized_key` cố định, giữ `id` dòng |
| Dữ liệu trên VM đang dùng để demo | Cờ tắt mặc định; nhập chỉ thêm; `verify` khớp tuyệt đối trước khi bật; có sao lưu |
| Đăng ký đồng thời vượt sĩ số | Kiểm sĩ số và ghi trong cùng giao dịch SQLite (`BEGIN IMMEDIATE`) |
| Báo cáo đồ án (đã xong) chưa mô tả mô-đun này | Thêm một mục sau GĐ5; chủ dự án quyết định thời điểm |

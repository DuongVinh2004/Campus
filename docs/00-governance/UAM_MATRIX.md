# Ma trận phân quyền (UAM) — Campus 24/7

Bản đọc của bảng quyền trong `services/api/src/campus247/domain/access_matrix.py`. Bảng trong code là nguồn
chuẩn; tệp này được sinh bằng `python scripts/uam_matrix.py`, đừng sửa tay. `tests/unit/test_access_matrix.py`
kiểm các tập vai trong code khớp bảng.

## Vai

- **Sinh viên** (`STUDENT`)
- **Giảng viên** (`LECTURER`)
- **Cán bộ phòng ban** (`SUPPORT_OFFICER`)
- **Cộng tác viên tri thức** (`KNOWLEDGE_CONTRIBUTOR`)
- **Quản trị tri thức** (`KNOWLEDGE_ADMIN`)
- **Quản trị hệ thống** (`SYSTEM_ADMIN`)
- **Chuyên viên Phòng Quản lý đào tạo** (`TRAINING_OFFICER`)
- **Ban giám hiệu** (`ACADEMIC_BOARD`)
- **Trưởng bộ môn** (`DEPARTMENT_HEAD`)

Trưởng bộ môn không đứng riêng: danh bạ gán vai này cho giảng viên phụ trách một bộ môn, cùng vai Giảng viên; cột của vai chỉ ghi phần thêm cho trưởng bộ môn.

## Phạm vi

- **✔** — Toàn bộ
- **Của mình** — Của mình
- **Lớp mình** — Lớp mình
- **Yêu cầu** — Gửi yêu cầu, chờ duyệt
- **Người khác** — Của người khác (không tự duyệt)
- **—** — không có quyền

Phòng tự học, phòng họp nhóm: meeting, study (xác nhận ngay). Giảng đường, phòng thí nghiệm, xưởng, hội trường: hall, lab, lecture, studio (gửi yêu cầu, cán bộ duyệt).


## Trợ lý học vụ

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Hỏi trợ lý [1] | `chat.ask` | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | — |
| Báo câu trả lời thiếu thông tin | `chat.gap_report` | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | — |

## Thủ tục một cửa

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Gửi yêu cầu thủ tục, theo dõi, nhắc, hủy, mở lại | `service.submit` | Của mình | — | — | — | — | — | — | — | — |
| Hàng đợi, nhận xử lý, trả lời, chuyển đơn vị, ghi chú, mẫu trả lời [2] | `service.handle` | — | — | ✔ | — | — | ✔ | — | — | — |
| Tóm tắt hồ sơ bằng AI cho người xử lý | `service.case_brief` | — | — | ✔ | — | ✔ | ✔ | — | — | — |

## Lịch

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xem lịch học, lịch dạy, lịch thi; xuất ICS [3] | `schedule.view` | Của mình | Của mình | — | — | — | — | — | — | — |
| Thêm, sửa, xóa sự kiện cá nhân | `schedule.personal_event` | Của mình | Của mình | — | — | — | — | — | — | — |

## Phòng

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xem danh sách phòng và lịch trống | `room.view` | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Đặt phòng tự học, phòng họp nhóm (xác nhận ngay) | `room.book_self_service` | Của mình | Của mình | Của mình | — | — | Của mình | — | — | — |
| Yêu cầu giảng đường, phòng thí nghiệm, xưởng, hội trường [4] | `room.request_teaching` | — | Yêu cầu | Yêu cầu | — | — | Yêu cầu | — | — | — |
| Duyệt hoặc từ chối yêu cầu phòng | `room.approve` | — | — | Người khác | — | — | Người khác | — | — | — |
| Hủy lượt đặt hoặc yêu cầu phòng [5] | `room.cancel` | Của mình | Của mình | ✔ | — | — | ✔ | — | — | — |
| Báo phòng bảo trì, mở lại phòng [6] | `room.maintain` | — | — | ✔ | — | — | ✔ | — | — | — |

## Học liệu

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Tạo học kỳ, học phần, lớp học phần; xếp giảng viên và sinh viên vào lớp | `learning.catalog` | — | — | — | — | — | ✔ | ✔ | — | — |
| Tạo buổi học, tải và công bố học liệu, gắn học liệu vào buổi, trả lời câu hỏi lớp [7] | `learning.teach` | — | Lớp mình | — | — | — | — | — | — | — |
| Đọc học liệu đã công bố, ghi chú, đánh dấu, hỏi trong lớp | `learning.read` | Lớp mình | Lớp mình | — | — | — | — | — | — | — |
| Thẻ ý chính và luyện tập | `learning.idea_cards` | Lớp mình | — | — | — | — | — | — | — | — |
| Hỏi trợ giảng AI trên bài giảng (trích dẫn trang, kiểm chứng nguồn) [8] | `learning.study_assistant` | Lớp mình | Lớp mình | — | — | — | — | — | — | — |
| Bật, tắt trợ giảng AI cho học liệu; xem trang sinh viên hay hỏi [9] | `learning.study_assistant_manage` | — | Lớp mình | — | — | — | — | — | — | — |

## Đào tạo

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Soạn, trình kế hoạch năm học | `training.year_plan` | — | — | — | — | — | ✔ | ✔ | — | — |
| Duyệt hoặc trả lại kế hoạch năm học; quyết định học kỳ phụ, lịch đặc thù [10] | `training.year_approve` | — | — | — | — | — | Người khác | — | Người khác | — |
| Học phần, bộ môn, chương trình đào tạo; nhập kế hoạch giảng dạy | `training.catalog` | — | — | — | — | — | ✔ | ✔ | — | — |
| Mở lớp, xếp lịch, lịch thi, công bố; mở và đóng đợt, chốt, điều chỉnh; ghi danh theo lớp; xử lý rút bớt, nguyện vọng | `training.schedule` | — | — | — | — | — | ✔ | ✔ | — | — |
| Phân công giảng viên cho lớp học phần [11] | `training.assign` | — | — | — | — | — | ✔ | ✔ | — | Lớp mình |
| Xem kế hoạch học kỳ và thời khóa biểu đã công bố | `training.view_plan` | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Đăng ký học phần, hủy trong đợt, gửi rút bớt, gửi nguyện vọng | `registration.enrol` | Của mình | — | — | — | — | — | — | — | — |

## Lớp học

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xem lớp học phần và danh sách lớp [12] | `classes.view` | Của mình | Lớp mình | — | — | — | — | ✔ | — | Lớp mình |
| Xuất danh sách lớp ra tệp | `classes.export` | — | Lớp mình | — | — | — | — | ✔ | — | Lớp mình |
| Xem điểm danh và tỉ lệ vắng | `attendance.view` | Của mình | Lớp mình | — | — | — | — | ✔ | — | Lớp mình |
| Ghi và sửa điểm danh lớp mình dạy [13] | `attendance.record` | — | Lớp mình | — | — | — | — | — | — | — |
| Sửa điểm danh sau khi bảng điểm đã gửi duyệt [14] | `attendance.correct` | — | — | — | — | — | — | ✔ | — | — |
| Gửi và hủy đơn xin nghỉ buổi học | `leave.request` | Của mình | — | — | — | — | — | — | — | — |
| Duyệt hoặc từ chối đơn xin nghỉ của lớp mình dạy | `leave.decide` | — | Lớp mình | — | — | — | — | — | — | — |

## Điểm

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Đặt cơ cấu điểm của học phần trong học kỳ [15] | `grades.scheme` | — | — | — | — | — | — | ✔ | — | Lớp mình |
| Nhập điểm, gửi duyệt, đề nghị sửa điểm của lớp mình dạy [16] | `grades.enter` | — | Lớp mình | — | — | — | — | — | — | — |
| Duyệt hoặc trả lại bảng điểm và đề nghị sửa điểm, phân công người chấm phúc khảo của bộ môn mình [17] | `grades.approve` | — | — | — | — | — | — | — | — | Người khác |
| Công bố điểm, áp dụng sửa điểm, đặt hạn nhập điểm [18] | `grades.publish` | — | — | — | — | — | — | ✔ | — | — |
| Xem bảng điểm của mình | `grades.view_own` | Của mình | — | — | — | — | — | — | — | — |

## Hồ sơ sinh viên

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Tra hồ sơ một sinh viên [19] | `student_record.view` | — | — | Yêu cầu | — | — | — | ✔ | — | — |

## Cố vấn học tập

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xem tình hình học tập của lớp hành chính và hồ sơ học tập từng sinh viên [20] | `advising.view` | — | Lớp mình | — | — | — | — | ✔ | — | — |
| Phân công và thôi phân công cố vấn học tập | `advising.assign` | — | — | — | — | — | — | ✔ | — | — |

## Lớp học

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Giao bài tập, chấm, trả bài của lớp mình dạy | `assignments.manage` | — | Lớp mình | — | — | — | — | — | — | — |
| Xem đề, nộp bài tập, xem điểm bài đã trả | `assignments.submit` | Của mình | — | — | — | — | — | — | — | — |

## Thi

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Chia phòng, đánh số báo danh, phân công giám thị, công bố danh sách dự thi | `exams.arrange` | — | — | — | — | — | — | ✔ | — | — |
| Xem danh sách phòng mình coi thi, ghi người vắng thi [21] | `exams.invigilate` | — | Lớp mình | — | — | — | — | — | — | — |
| Xem số báo danh và phòng thi của mình | `exams.view_own` | Của mình | — | — | — | — | — | — | — | — |
| Gửi và hủy đơn xin hoãn thi | `exams.defer_request` | Của mình | — | — | — | — | — | — | — | — |
| Cho hoặc không cho hoãn thi [22] | `exams.defer_decide` | — | — | — | — | — | — | ✔ | — | — |

## Tình hình tuần

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xem số liệu tổng hợp về dạy, học, thi, điểm và hồ sơ (không có tên sinh viên) | `overview.view` | — | — | — | — | — | — | ✔ | ✔ | — |

## Đào tạo

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xin nghỉ dạy một buổi và đề xuất buổi dạy bù [23] | `teaching.request` | — | Lớp mình | — | — | — | — | — | — | — |

## Tài khoản

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xem thông tin cá nhân, sửa liên hệ, xem và đóng phiên đăng nhập | `account.profile` | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | — |
| Tự đổi mật khẩu [24] | `account.password` | Của mình | Của mình | Của mình | Của mình | — | — | Của mình | Của mình | — |
| Bật, đổi, tắt xác thực hai bước của mình [25] | `account.second_step` | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | — |
| Tạo, sửa tài khoản, cấp mật khẩu tạm, gỡ xác thực hai bước khi mất điện thoại | `account.manage` | — | — | — | — | — | ✔ | — | — | — |

## Thông báo

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Đọc thông báo gửi tới mình | `announcement.read` | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | — |
| Soạn và gửi thông báo (có xem trước, xác nhận) [26] | `announcement.compose` | — | Của mình | Của mình | — | ✔ | ✔ | — | — | — |
| Duyệt thông báo cần người thứ hai duyệt (gửi diện rộng, khẩn) [27] | `announcement.approve` | — | — | Người khác | — | Người khác | Người khác | — | — | — |
| Phân công người trực được gửi ngay thông báo khẩn [28] | `announcement.duty` | — | — | — | — | ✔ | ✔ | — | — | — |

## Tri thức

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Thêm tài liệu nguồn cho trợ lý [29] | `knowledge.add_document` | — | — | — | Yêu cầu | ✔ | ✔ | — | — | — |
| Duyệt, công bố, gỡ tài liệu nguồn; quản lý nguồn thu thập | `knowledge.publish` | — | — | — | — | Người khác | Người khác | — | — | — |
| Soạn luật chính sách (bản nháp) | `policy.author` | — | — | — | Của mình | ✔ | ✔ | — | — | — |
| Duyệt luật chính sách [30] | `policy.review` | — | — | — | — | Người khác | Người khác | — | — | — |

## Quy chế

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Kiểm tra điều kiện theo quy chế (nhập số liệu, xem điều khoản căn cứ) [31] | `policy.simulate` | Của mình | Của mình | Của mình | — | Của mình | Của mình | — | — | — |

## Dữ liệu cá nhân

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Xem thông báo quyền riêng tư, đồng ý, yêu cầu tải hoặc xóa dữ liệu của mình | `privacy.own_data` | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | Của mình | — |
| Xử lý yêu cầu nhận, sửa hoặc xóa dữ liệu cá nhân [32] | `privacy.process` | — | — | — | — | — | Người khác | — | — | — |

## Quản trị

| Quyền | Mã | Sinh viên | Giảng viên | Cán bộ phòng ban | Cộng tác viên tri thức | Quản trị tri thức | Quản trị hệ thống | Chuyên viên Phòng Quản lý đào tạo | Ban giám hiệu | Trưởng bộ môn |
|---|---|---|---|---|---|---|---|---|---|---|
| Bật, tắt tính năng | `admin.features` | — | — | — | — | ✔ | ✔ | — | — | — |
| Tổng quan vận hành, nhật ký kiểm toán, khóa tài khoản | `admin.overview` | — | — | — | — | ✔ | ✔ | — | — | — |
| Xóa mềm và khôi phục bản ghi nghiệp vụ [33] | `admin.records` | — | — | — | — | — | ✔ | — | — | — |

## Ghi chú

1. `chat.ask`: Giảng viên và cán bộ đọc cùng nguồn viết cho sinh viên, để tư vấn đúng quy định sinh viên được áp dụng. Danh sách lịch sử hội thoại hiện chỉ có cho sinh viên; tài khoản khác hỏi được nhưng chưa xem lại hội thoại cũ.
2. `service.handle`: Cán bộ của Bộ phận Một cửa làm trên mọi hồ sơ. Cán bộ được gắn với một phòng chỉ thấy hồ sơ đang ở phòng đó và hồ sơ mình đang giữ.
3. `schedule.view`: Sinh viên thấy lịch lớp mình học; giảng viên thấy các buổi mình dạy. Cùng một nguồn lịch học kỳ.
4. `room.request_teaching`: Sinh viên không đặt được các loại phòng này; cần mượn thì nhờ giảng viên hoặc đơn vị gửi yêu cầu.
5. `room.cancel`: Cán bộ hủy lượt của người khác phải ghi lý do; người đặt được báo.
6. `room.maintain`: Phòng bảo trì không nhận lượt đặt mới. Người đã đặt và Phòng Đào tạo (khi phòng có lớp hoặc lịch thi) được báo; lượt đã đặt chỉ mất khi cán bộ hủy kèm lý do.
7. `learning.teach`: Chỉ giảng viên được xếp dạy lớp học phần đó.
8. `learning.study_assistant`: Chỉ học liệu giảng viên đã bật trợ giảng; lịch sử hỏi đáp nằm trên trình duyệt, máy chủ chỉ đếm số câu mỗi ngày.
9. `learning.study_assistant_manage`: Bật cần xác nhận việc gửi đoạn bài giảng tới nhà cung cấp mô hình; thống kê chỉ hiện trang có từ 3 sinh viên hỏi.
10. `training.year_approve`: Không tự duyệt kế hoạch mình trình khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt và nhật ký ghi rõ là tự duyệt.
11. `training.assign`: Trưởng bộ môn phân công trong bộ môn mình ("Lớp mình" ở đây là lớp học phần của bộ môn); Phòng Quản lý đào tạo phân công mọi lớp để phối hợp với chương trình kỹ sư, kiến trúc sư (Điều 8.3).
12. `classes.view`: Sinh viên thấy mã, họ tên, lớp hành chính của bạn cùng lớp và không gì khác. Trưởng bộ môn: lớp của bộ môn mình.
13. `attendance.record`: Sửa tự do trong 7 ngày sau buổi học; sau đó phải ghi lý do; đã gửi duyệt điểm thì chỉ Phòng Quản lý đào tạo sửa.
14. `attendance.correct`: Phòng Quản lý đào tạo sửa thay giảng viên cả trước khi gửi duyệt, lần nào cũng phải ghi lý do.
15. `grades.scheme`: Đã có điểm thì chỉ Phòng Quản lý đào tạo mở lại được cơ cấu, kèm lý do.
16. `grades.enter`: Đơn phúc khảo do giảng viên được phân công chấm lại, không phải người đã dạy, nhập hay gửi điểm của lớp.
17. `grades.approve`: Không duyệt bảng điểm lớp mình dạy: lớp đó đi thẳng tới Phòng Quản lý đào tạo.
18. `grades.publish`: Người công bố khác người duyệt; nếu cả hệ thống chỉ còn một chuyên viên thì được làm cả hai và nhật ký ghi rõ.
19. `student_record.view`: Cán bộ phòng ban chỉ mở được khi sinh viên đó đang có hồ sơ gửi tới các phòng ban (hoặc vừa được trả lời trong 30 ngày), và không thấy điểm. Mỗi lần mở đều ghi nhật ký.
20. `advising.view`: Giảng viên chỉ mở được lớp hành chính mình đang được phân công cố vấn (giáo viên chủ nhiệm); hết phân công thì hết quyền. Mỗi lần mở đều ghi nhật ký.
21. `exams.invigilate`: "Lớp mình" ở đây là phòng thi mình được phân công trong danh sách đã công bố.
22. `exams.defer_decide`: QĐ 1486 Điều 9.2: đơn gửi Phòng Quản lý đào tạo.
23. `teaching.request`: Phòng Quản lý đào tạo quyết định (khóa Mở lớp, xếp lịch). Luồng này là đề xuất, chưa có văn bản của trường trong tài liệu dự án.
24. `account.password`: Hai loại tài khoản quản trị đổi mật khẩu bằng tệp trên máy chủ, để luôn còn một đường vào.
25. `account.second_step`: Khi công tắc Bắt buộc xác thực hai bước bật, tài khoản quản trị, người duyệt và công bố điểm phải thiết lập trước khi dùng chức năng khác.
26. `announcement.compose`: Giảng viên, cán bộ quản lý thông báo của mình; quản trị quản lý mọi thông báo.
27. `announcement.approve`: Không tự duyệt thông báo của mình khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt và nhật ký ghi rõ là tự duyệt. Người đang trực gửi thông báo khẩn trước, người thứ hai xem lại sau và có thể thu hồi.
28. `announcement.duty`: Không tự phân công cho mình; mỗi lần phân công có hạn và có nhật ký.
29. `knowledge.add_document`: Tài liệu của cộng tác viên phải được người thứ hai duyệt trước khi công bố.
30. `policy.review`: Không tự duyệt luật mình soạn hoặc sửa sau cùng khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt và nhật ký ghi rõ là tự duyệt.
31. `policy.simulate`: Sinh viên tự kiểm tra cho mình; giảng viên và cán bộ nhập số liệu của sinh viên đang tư vấn; quản trị kiểm tra luật đang chạy. Không lưu số liệu đã nhập. Cộng tác viên tri thức không cần chức năng này.
32. `privacy.process`: Không xử lý yêu cầu của chính mình khi còn một quản trị hệ thống khác. Hệ thống không tự xóa gì: người xử lý làm rồi trả lời người gửi. Quản trị tri thức không xem hồ sơ của sinh viên nên không có quyền này.
33. `admin.records`: Hồ sơ, lượt đặt phòng, phòng, thông báo, mẫu trả lời, học phần, buổi học, lịch thi. Nhật ký kiểm toán không xóa được; lịch cá nhân là dữ liệu riêng của từng người nên không nằm ở đây. Quản trị tri thức không xem hồ sơ của sinh viên nên không có quyền này.

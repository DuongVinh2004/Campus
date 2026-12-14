# Báo cáo kiểm định sau deploy — 15/12/2026

Phạm vi: đẩy toàn bộ thay đổi lên `main` và VM, kiểm định lại bản deploy mới nhất (từng trang, nút, luồng, dữ liệu, nghiệp vụ), sửa triệt để những lỗi tìm thấy.

Bằng chứng gồm bốn nguồn:

- **Dữ liệu thật trên VM.** Chạy truy vấn chỉ đọc trên bản sao SQLite của VM, với code đã deploy.
- **Crawler giao diện.** Lần lượt đăng nhập ba vai sinh viên, cán bộ, quản trị và đi qua mọi trang (`scripts/qa/ui_audit_crawl.mjs`).
- **Kịch bản nghiệp vụ.** Chạy 62 bước trên runtime 8015 bằng tài khoản test local, mỗi bước tự kiểm kết quả mong đợi (`scripts/qa/flow_audit_20261215.py`).
- **Bộ test tự động.** Bộ có sẵn cộng với test mới viết cho từng lỗi.

Khả năng dùng của người dùng thật vẫn chưa được đo.

## 1. Đẩy code và deploy

| Việc | Kết quả |
|---|---|
| PR #78 (tính năng pro) | Merge 18c1d3f, CI 6/6 xanh |
| PR #66 (audit F-series, 29 commit) | Đã giải xung đột 8 file với main (merge 0fa15ac); tsc sạch, vitest 1108/1108; merge 0db6e6c |
| Dependabot #74, #75, #76 | Đã merge (requests 2.33.0, setup-node, next 16.5.0); main = effbace, CI xanh |
| PR mở còn lại | 0 |
| VM trước deploy | Băm từng file: code runtime trùng d39efd2 |
| Backup dữ liệu VM | `/var/backups/campus247-data-before-20261215-024515` (71 sqlite + env, 219M) |
| Backup code VM | `/var/backups/campus247-code-before-20261215-024742.tar` |
| Deploy | 96 file d39efd2..effbace, frontend `frontend-knowledge-cloud-20261215-024742` |
| Sau deploy | Sẵn sàng sau 30 s; 5 dịch vụ active; 0 dòng lỗi; /login, /chat, /knowledge/documents, /staff trả 200; băm lại thấy mọi file runtime trùng effbace; migration thêm bảng và cột `unit`, 222 hồ sơ còn nguyên |

## 2. Lỗi tìm thấy và cách sửa

| # | Mức | Lỗi (bằng chứng) | Sửa | Kiểm |
|---|---|---|---|---|
| 1 | Cao | KPI "đúng hạn" trên trang quản trị hiện 0/0. Dữ liệu VM có 163/172 hồ sơ đã đóng nhưng thiếu `resolved_at`, vì các hồ sơ này đóng trước khi có cột đó | Migration bù `resolved_at` bằng lần đổi trạng thái cuối cùng (không có thì dùng `updated_at`); giá trị sẵn có được giữ nguyên | `test_cases_closed_before_resolved_at_existed_get_their_closing_time`; luồng "on-time rate counts closed cases" |
| 2 | Cao | API local không khởi động được (`ModuleNotFoundError: cryptography`), vì `knowledge_platform.py` luôn import module Web Push | Chuyển các import `cryptography` vào trong hàm, chỉ nạp khi thật sự gửi push | `test_the_push_module_loads_without_the_crypto_package` |
| 3 | Trung bình | Trang /notifications: `GET /v1/notifications/push/config` trả 404 `FEATURE_DISABLED` khi cờ `notifications.web_push` tắt, cả trên VM; đồng thời React báo lỗi hydration #418, vì phần kiểm tra trình duyệt chạy ngay lần render đầu | Toggle đọc cờ tính năng; cờ tắt thì nói rõ "Nhà trường chưa bật thông báo đẩy" và không gọi API; phần kiểm tra trình duyệt chuyển sang chạy sau khi mount | Test mới "asks the server nothing while the feature is off"; 26/26 test thông báo |
| 4 | Trung bình | Trang "Hồ sơ của tôi" hiện mã thô `GRADE_REVIEW`; VM có một hồ sơ loại cũ này | Thêm `service_label()`: loại cũ có nhãn riêng; loại lạ hiện "Yêu cầu khác", không bao giờ hiện mã | `test_a_case_of_a_retired_or_unknown_kind_is_named_in_words` |
| 5 | Trung bình | Lịch tuần không báo các mục trùng giờ. Dữ liệu VM có 43 cặp trùng, ví dụ thi XD3010 lúc 07:30 giữa ca học XD3040 07:00–09:25 | Lưới lịch gắn nhãn "Trùng giờ: …" cho cả hai mục; hai mục nối tiếp nhau không bị gắn | `WeekScheduleClashes.test.tsx` |
| 6 | Trung bình | Bộ sinh lịch demo xếp giờ thi cố định 07:30/13:30 mà không xét lịch học | Ca thi chọn khung trống đầu tiên trong 5 khung, không đè lên lịch học hay ca thi khác cùng ngày | `test_seeded_exams_never_sit_on_top_of_the_class_timetable` (8 lớp, 908 mục, 0 trùng) |
| 7 | Thấp | Nhật ký kiểm toán hiện mã thô cho 16 hành động (schedule.*, seed.*, PROCEDURE_*, ANNOUNCEMENT_*) | Thêm nhãn tiếng Việt và nhãn dự phòng theo nhóm | `AdminOverviewPanel.test.tsx` |
| 8 | Thấp | Kho tri thức hiện mã lỗi trơn làm toàn bộ nội dung cảnh báo (`PROCESSOR_DEPENDENCY_FAILURE`, `RELEASE_PREPARE_FAILED`), cùng trạng thái job `RUNNING`, `FAILED` | `knowledgeErrorLabel()` diễn giải theo họ mã và giữ mã trong ngoặc để tra log; trạng thái job có nhãn | `knowledge-errors.test.ts`; 106/106 test kho tri thức |
| 9 | Thấp | /chat khi chưa đăng nhập vừa hiện "Đang kiểm tra tài khoản…" vừa hiện "Đăng nhập để tiếp tục" | Gộp thành một câu: "Cần đăng nhập để hỏi trợ lý. Nếu bạn vừa đăng nhập, trang sẽ tự mở trong giây lát." | `route-drafts.test.tsx` |

## 3. Đã kiểm, đúng nghiệp vụ

Đây là 62 bước của `flow_audit_20261215.py`, tất cả đạt. Thủ tục (`agent.procedures`) đang tắt ở runtime local nên được bỏ qua.

- **Hồ sơ**
  - Gửi lặp cùng Idempotency-Key chỉ tạo một hồ sơ.
  - Hạn xử lý rơi vào giờ làm việc của ngày làm việc.
  - Sinh viên không vào được hàng đợi cán bộ.
  - NEED_INFO dừng đồng hồ SLA; sinh viên trả lời thì hồ sơ quay về IN_REVIEW.
  - Ghi chú nội bộ và lý do chuyển đơn vị không lộ cho sinh viên.
  - Chỉ chấm điểm được một lần; không nhắc được hồ sơ đã đóng; mở lại được ngay sau khi giải quyết.
  - Hủy được hồ sơ đang chờ, và hồ sơ đã hủy thì không nhận xử lý được.
  - Từ chối loại dịch vụ lạ và tóm tắt rỗng.
- **Cán bộ**
  - Chuyển đơn vị bắt buộc có lý do thật.
  - Bộ lọc theo đơn vị tìm thấy hồ sơ vừa chuyển.
  - Mẫu trả lời chỉ cán bộ đọc được.
- **Phòng**
  - Xác nhận hai lần chỉ đặt một lượt.
  - Đặt trùng phòng bị từ chối.
  - Từ chối đặt vào ngày lễ 01/01/2027, đặt quá 30 ngày, đặt trước giờ mở cửa, đặt quá sức chứa.
  - Hủy được lượt đặt của mình.
- **Lịch**
  - Thêm, sửa, xóa lịch cá nhân.
  - Từ chối lịch có giờ kết thúc trước giờ bắt đầu.
  - Có danh sách ngày nghỉ; xuất được tệp .ics.
  - Cán bộ không có lịch sinh viên (403).
- **Thông báo**
  - Mọi liên kết đều trong site.
  - Đánh dấu đã đọc hết thì không còn mục chưa đọc.
- **Quản trị**
  - KPI có mẫu số và có CSAT.
  - Kiểm toán ghi lại lượt chấm điểm; xuất được CSV.
  - Chỉ quản trị viên đọc được dữ liệu quản trị.
  - Danh sách tài khoản không chứa bí mật.
  - Khóa tài khoản không tồn tại bị từ chối.
- **Dữ liệu VM (chỉ đọc)**
  - Nhật ký kiểm toán: 1075 dòng, không chứa bí mật.
  - Lịch: 4760 mục; không có mục nào kết thúc trước khi bắt đầu.
  - Lượt đặt phòng đang hiệu lực: 0 cặp trùng, 0 lượt vào Chủ nhật.
  - Ngày lễ 01/01/2027 đóng phòng đúng.
  - Thủ tục: 16 lượt, không có lượt hết hạn còn mở.
- **Phân quyền giao diện:** trang quản trị và kho tri thức trả thông báo 403 rõ ràng cho sinh viên và cán bộ.

## 4. Ghi nhận, không sửa (đúng thiết kế hoặc ngoài phạm vi)

- **Lịch sử hội thoại chỉ dành cho sinh viên.** Cán bộ và quản trị mở /chat thấy "không có quyền xem danh sách hội thoại". Quy tắc này có từ d39efd2 và có test giữ nó (`test_conversation_catalog_is_owned_and_filtered`), nên tôi không nới phân quyền. Nếu muốn mọi vai có lịch sử riêng, cần chủ dự án quyết định.
- **Quản trị viên không vào hàng đợi cán bộ** (403), vì hai vai được tách riêng.
- **Một số trang không có trong snapshot frontend local**, nên local trả 404 cho /services/procedures, /announcements, /policy/simulator, /knowledge/policy-*. Trên VM các trang này đều trả 200.
- **Crawler báo "nút không tên" trên /learning, nhưng đó là báo sai.** Nút có chữ "Mở" và nằm trong khối đang thu gọn. Các ô checkbox và liên kết nội dòng nhỏ hơn 24 px đều có nhãn bấm được, nên thuộc ngoại lệ của WCAG 2.5.8.
- **43 cặp trùng giờ trong dữ liệu demo hiện có trên VM vẫn còn**, vì tôi không ghi đè dữ liệu. Giao diện nay đã gắn nhãn chúng, và lần seed sau sẽ không tạo thêm.

## 5. Quyết định của chủ dự án (chưa làm)

- Bật Web Push: đặt `CAMPUS247_WEB_PUSH_SUBJECT` và bật cờ `notifications.web_push`.
- Duyệt lịch làm việc nghiệp vụ (hiện là `DEMO_UNAPPROVED`) và bổ sung ngày lễ âm lịch.
- Chính sách mở phòng ngày Chủ nhật (`closed_weekdays` đang để trống).
- Tên đơn vị thật của HUCE (đơn vị hiện tại là dữ liệu mô phỏng).
- Chọn một đường duy nhất cho yêu cầu cấp giấy xác nhận (biểu mẫu hồ sơ hay thủ tục).
- Có cho cán bộ và quản trị viên lịch sử hội thoại riêng hay không.

## 6. Deploy lại bản sửa (PR #79, main cb2ee43) và kiểm trên VM

| Việc | Kết quả |
|---|---|
| CI PR #79 | 6/6 xanh, merge cb2ee43 |
| Backup dữ liệu | `/var/backups/campus247-data-before-20261215-032251` (71 file, 219M) |
| Backup code | `/var/backups/campus247-code-before-20261215-032425.tar` (27 file bị thay) |
| Deploy | 33 file: các file đổi từ effbace đến cb2ee43, cùng các file test web cũ lệch trên VM; frontend `frontend-knowledge-cloud-20261215-032425` |
| Sau khởi động lại | Sẵn sàng sau 25 s; 5 dịch vụ active; 0 dòng lỗi; leaders 1; /login, /chat, /knowledge/documents, /staff, /tickets, /schedule, /admin, /services/procedures, /announcements đều trả 200 |
| Băm lại | Trùng cb2ee43 với mọi file đã deploy. 4 file `scripts/*.ps1` vẫn lệch, nhưng chỉ khác ký tự xuống dòng (CRLF/LF) và không chạy trên VM |
| Dữ liệu (chỉ đọc) | 222 hồ sơ còn nguyên; hồ sơ đã đóng thiếu `resolved_at` giảm từ 163 về 0; `GRADE_REVIEW` hiện là "Phúc khảo kết quả học tập" |
| KPI đúng hạn | 172/172 (trước là 0/0). Con số 100% phản ánh đúng dữ liệu: seed demo đóng mọi hồ sơ trước hạn. Trong khi đó, 33 hồ sơ đang mở đã quá hạn và hiện ở chỉ số quá hạn. Muốn KPI này có ý nghĩa thì cần dữ liệu thật |
| Giao diện production | /chat khi chưa đăng nhập hiện đúng một câu mới. Bản build có `push-feature-off` và `schedule-conflict-` (nhãn trùng giờ) cùng nhãn kiểm toán mới |
| `/v1/notifications/push/config` | Vẫn trả 404 khi cờ tắt. Đây là cổng tính năng có chủ đích; giao diện không còn gọi endpoint này |

Chưa kiểm trực tiếp trên production các trang cần đăng nhập, vì Claude không nhập mật khẩu production. Các trang này đã được kiểm trên runtime 8015 cùng code bằng crawler và kịch bản 62 bước.

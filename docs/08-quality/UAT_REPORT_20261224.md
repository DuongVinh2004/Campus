# Báo cáo kiểm thử nghiệm thu, 24/12/2026

**Kết luận: chưa đạt nghiệm thu.** Phần quyền, dữ liệu, hồ sơ, phòng học, lịch và học liệu chạy đúng. Trợ lý còn hai lỗi mức S2 trên bản deploy, và tám vai chưa được kiểm trên bản deploy sau khi đăng nhập. Chủ dự án đã cho dừng kiểm định ở đây; phần chưa làm ghi ở mục 5.

Cách soạn ca, cách chấm và mức lỗi: [UAT_TEST_PLAN_20261224.md](UAT_TEST_PLAN_20261224.md). Các ca do mã sinh ra từ hợp đồng API hoặc do mô hình viết, và được mã chấm. Người dùng thật chưa thử, nên mức dễ dùng là chưa đo.

## 1. Kết quả

| Loại ca | Số ca | Đạt | Lỗi | Bị chặn | Chưa chạy |
|---|---:|---:|---:|---:|---:|
| Quyền theo vai | 4.400 | 4.305 | 13 | 82 | 0 |
| Dữ liệu vào | 2.802 | 2.701 | 0 | 101 | 0 |
| Giao thức | 1.020 | 1.020 | 0 | 0 | 0 |
| Nghiệp vụ | 877 | 843 | 29 | 3 | 2 |
| Nhìn từ khách | 116 | 116 | 0 | 0 | 0 |
| Bản deploy, đã đăng nhập | 61 | 53 | 8 | 0 | 0 |
| Kiểm nghiêm ngặt | 559 | 558 | 0 | 1 | 0 |
| Trang theo vai | 1.212 | 1.200 | 12 | 0 | 0 |
| Nút bấm | 1.355 | 1.339 | 4 | 12 | 0 |
| Toàn vẹn dữ liệu | 46 | 42 | 4 | 0 | 0 |
| Câu hỏi trợ lý | 250 | 229 | 8 | 13 | 0 |
| **Tổng** | 12.698 | 12.406 | 78 | 212 | 2 |

"Bị chặn" là nơi chạy không quyết được, không tính là đạt.

78 ca lỗi gom lại như sau: 69 ca thuộc 11 mục ở phần 3; 4 ca đã bác ở phần 4; 5 câu hỏi quy chế trả lời thiếu hoặc không tới đích, đã biết từ lần đo ngày 23/12.

Trong 600 câu hỏi quy chế đã ghi sẵn, mới phát lại 247 câu: 229 đạt, 5 lỗi, 13 chưa quyết. 353 câu còn lại không có trong bảng.

## 2. Bản deploy

Bản deploy chạy `main` `0d6b44b4`.

| Phần | Kết quả |
|---|---|
| Khách: 440 thao tác API, 102 lượt mở trang, 116 kiểm tra bảo mật và vận hành | 3 thao tác API trái mong đợi: hai mục mức S4 và một chức năng chưa deploy |
| Sinh viên: 306 thao tác API | 231 đúng quyền, 0 sai, 75 chưa kết luận được vì biểu mẫu trống bị từ chối trước khi xét quyền. Tại máy, với biểu mẫu đúng, các thao tác này bị từ chối |
| Sinh viên: 61 việc trên trình duyệt | 53 đạt, 8 lỗi, cả 8 đều ở trợ lý |
| Tám vai còn lại | Chưa kiểm sau khi đăng nhập |

## 3. Lỗi

| Mã | Mức | Nội dung | Trên bản deploy |
|---|---|---|---|
| L-01 | S2 | Câu hỏi về học phần, ngành, quy chế bị trả lời bằng lịch dạy của một giảng viên hoặc một lớp không liên quan. Ví dụ: "Học phần IT3080 có những lớp nào?" | Đã thấy |
| L-02 | S2 | Hỏi lịch "từ … đến …" thì trợ lý chỉ xét ngày đầu, hoặc chỉ hai đầu. Một sinh viên có bốn môn thi trong khoảng chỉ được báo một môn | Đã thấy |
| L-03 | S3 | "Tuần sau nữa" thành tuần sau; năm học nêu trong câu bị bỏ qua | Đã thấy |
| L-04 | S3 | Thẻ xác nhận đổi thứ tự buổi học liệt kê mã nội bộ thay cho tên buổi | Chưa kiểm |
| L-05 | S3 | Hết hạn mức gọi mô hình trong ngày thì người hỏi được bảo thử lại sau ít phút | Đọc từ mã, chưa chạy thử |
| L-06 | S3 | Trang trợ lý và một số trang khác không nói đây là bản mô phỏng | Đã thấy; chờ chủ dự án quyết có cần không |
| L-07 | S4 | Câu hỏi chỉ có khoảng trắng gửi thẳng vào API làm máy chủ trả 500. Trang web không gửi được câu như vậy | Đã thấy |
| L-08 | S4 | Bảy công tắc tính năng ghi "Bật" nhưng không có tác dụng | Chưa kiểm |
| L-09 | S4 | 43 lớp của học kỳ 2 năm 2026–2027 chưa có lớp học liệu đi kèm | Chưa kiểm, chỉ thấy ở dữ liệu tại máy |
| L-10 | S4 | Một số đường kiểm biểu mẫu trước khi kiểm đăng nhập, nên trả 400 hoặc 422 thay cho 401. Không lộ dữ liệu | Đã thấy |
| L-11 | S4 | Danh sách hồ sơ của mình trả rỗng cho người không phải sinh viên, trong khi ma trận quyền ghi là chỉ sinh viên | Chưa kiểm |

**Nguyên nhân L-01.** `application/agents/timetable.py` so chữ đã bỏ dấu: "có những" khớp "cô Nhung", "có đồ án" khớp "cô đó". Tên học phần "Học máy" còn khớp bên trong "Khoa học máy tính". Chạy 3.070 câu hỏi quy chế qua phần này thì 4 câu bị giành khi hỏi đầu tiên, và 13 câu khi hỏi ngay sau câu về một học phần.

**Vì sao các lần đo trước không thấy.** `evals/replay/runtime.py` tắt phần thời khóa biểu, còn bản deploy bật. Nên bật nó khi đo.

**Nguyên nhân L-02 và L-03.** `application/agents/time_phrases.py` không có dạng khoảng, không đọc "nữa" và không đọc năm học. Phần chữ không hiểu bị bỏ qua thay vì làm trợ lý hỏi lại.

## 4. Đã bác sau khi phản biện

- Sáu lượt chấm sao trên hồ sơ đã hủy và năm hồ sơ không có nhật ký: dữ liệu mẫu cũ, có trước khi quy tắc được siết.
- Công tắc "Đồ thị quy chế" không có tác dụng: đã ghi rõ là chưa nối dữ liệu.
- Nút mở tệp đang xử lý trả 404: trang hiện câu báo đúng.
- Nhật ký đăng nhập của quản trị trả 404 trên bản deploy: chức năng này chưa được deploy.

## 5. Chưa làm

- Bản deploy sau khi đăng nhập với tám vai: giảng viên, trưởng bộ môn, cán bộ phòng ban, cộng tác viên tri thức, chuyên viên Phòng QLĐT, ban giám hiệu, quản trị tri thức, quản trị hệ thống.
- 121 ca của AI trong học liệu và bộ kiểm trợ lý bài giảng: tính năng này tắt ở bản chạy tại máy, và máy chủ deploy cũng báo không có cho tài khoản sinh viên đã thử.
- 62 ca ghi thật vào kho tri thức: không gửi, để không đổi dữ liệu.
- 353 câu hỏi quy chế chưa phát lại, và 13 câu đã phát lại nhưng chưa có người đọc.
- Hai nút "Tải lại" và "Tải tệp gốc" ở trang quản trị: công cụ bấm không thấy thay đổi, chưa mở lại trình duyệt để xem (10 ca).
- Năm ca trợ lý tại máy: lượt đầu đạt, lượt sau mô hình giả trả lời quá chậm nên ba ca chưa kết luận và hai ca không chạy.
- Tải lớn và người dùng thật.

## 6. Dấu vết để lại trên bản deploy

Một lượt đặt phòng và một hồ sơ, cả hai đã hủy; vài thông báo và khoảng 15 cuộc trò chuyện thử của tài khoản mô phỏng.

## 7. Bằng chứng

Tệp Excel đủ mọi ca, sổ lỗi có bước tái hiện và ảnh chụp nằm ở `var/uat-20261224/` trên máy, không đưa vào kho mã. Cách chạy lại ở mục 5 của kế hoạch.

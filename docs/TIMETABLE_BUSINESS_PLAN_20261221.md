# Kế hoạch: lập kế hoạch học kỳ, thời khóa biểu và đăng ký học tập trong ứng dụng

Ngày 21/12/2026. Thay cho cách hiện tại: lịch học viết cứng trong `demo_semester.py` rồi seed ra `ops_schedule`.

Mọi bước dưới đây theo **Quy chế đào tạo HUCE, Quyết định 1486 ngày 06/11/2023** (Điều 3, 6, 7, 8) và **Sổ tay sinh viên
HUCE 2026–2027** (trang 26–28). Cả hai đều có trong kho tri thức của ứng dụng. Mỗi quy tắc kiểm tra ghi rõ khoản làm căn cứ.
Phần nào văn bản trong kho chưa nói tới thì ghi "chưa có căn cứ", không tự đặt ra.

Dữ liệu vẫn là mô phỏng. Chưa có kết nối với hệ thống thật của trường (cổng sinh viên, bảng điểm, học phí).

## 1. Quy trình thật và ai làm

| # | Bước | Người làm | Căn cứ |
|---|---|---|---|
| 1 | Lập **kế hoạch năm học**: 2 học kỳ chính, mỗi kỳ ≥ 15 tuần thực học + 3 tuần thi; có thể thêm học kỳ phụ ≥ 5 tuần học + 1 tuần thi. Trình ít nhất 6 tuần trước năm học | Phòng Quản lý đào tạo (QLĐT) lập, **Ban giám hiệu phê duyệt**. Học kỳ phụ do Hiệu trưởng quyết định | Điều 6 khoản 2, 5 |
| 2 | **Chương trình đào tạo / kế hoạch giảng dạy chuẩn** của từng ngành, khóa: học phần theo từng học kỳ, số tín chỉ, học phần học trước, tiên quyết, song hành | Có sẵn: các văn bản "Kế hoạch giảng dạy …" trong kho (79 văn bản) | Điều 3; Điều 7 khoản 3 |
| 3 | Lập **kế hoạch học kỳ**: mở lớp học phần, hình thức học (trực tiếp hoặc trực tuyến), lịch học, lịch thi. Xếp **thời khóa biểu** xong ít nhất 4 tuần trước học kỳ | Phòng QLĐT | Điều 6 khoản 3, 4, 6 |
| 4 | **Phân công giảng viên** cho từng lớp học phần, căn cứ thời khóa biểu | Trưởng đơn vị chuyên môn (bộ môn). Chương trình kỹ sư, kiến trúc sư: phối hợp với Phòng QLĐT | Điều 8 khoản 3 |
| 5 | **Công bố** kế hoạch học kỳ và thời khóa biểu, hướng dẫn đăng ký | Phòng QLĐT | Điều 6 khoản 3; Điều 7 khoản 1 |
| 6 | **Đăng ký học tập**: sinh viên xem thời khóa biểu, chọn lớp, bấm "Lưu đăng ký". Gồm học phần mới, học lại, cải thiện điểm | Sinh viên | Điều 7 khoản 2; Sổ tay tr. 26 |
| 7 | **Rút bớt học phần**: QLĐT thông báo điều kiện và hạn, sinh viên gửi yêu cầu, QLĐT xử lý và báo kết quả | Sinh viên gửi, Phòng QLĐT xử lý | Điều 7 khoản 3 (Phụ lục 2); Sổ tay tr. 27 |
| 8 | **Mở lớp theo nguyện vọng** (học lại): QLĐT thông báo, sinh viên đăng ký nguyện vọng, QLĐT mở lớp và xếp thời khóa biểu, bộ môn phân công giảng viên, sinh viên đăng ký | Phòng QLĐT, sinh viên, bộ môn | Sổ tay tr. 27 |
| 9 | **Giảng dạy theo thời khóa biểu**: lịch dạy của giảng viên, lịch học của sinh viên | Giảng viên, sinh viên | Sổ tay tr. 27 bước 6 |
| 10 | Thu học phí theo danh sách đăng ký | Phòng Tài vụ | Sổ tay tr. 28. **Ngoài phạm vi** |

## 2. Quy tắc máy kiểm (mã xác định, không phải mô hình AI)

- **Năm học:** mỗi học kỳ chính ≥ 15 tuần học và 3 tuần thi; học kỳ phụ ≥ 5 tuần và 1 tuần thi (Điều 6.2). Kế hoạch năm học trình muộn hơn 6 tuần trước năm học thì cảnh báo (Điều 6.5).
- **Thời khóa biểu:**
  - Hoàn tất muộn hơn 4 tuần trước học kỳ thì cảnh báo (Điều 6.6).
  - Lớp thường được rải đều các tuần. Xếp tập trung thì mỗi học phần ≤ 15 giờ/tuần và ≤ 4 giờ/ngày. Học phần thực hành, thí nghiệm, đặc thù thì cần quyết định riêng (Điều 6.4).
  - Lớp trực tuyến không quá 30% tổng khối lượng chương trình (Điều 8.2b).
- **Tài nguyên:**
  - trùng phòng (gồm cả lượt đặt phòng đã duyệt);
  - sức chứa phòng nhỏ hơn sĩ số tối đa;
  - loại phòng không hợp loại buổi (thí nghiệm cần phòng thí nghiệm);
  - giảng viên dạy hai lớp cùng giờ;
  - buổi học rơi vào ngày nghỉ trong lịch nghiệp vụ.
- **Đăng ký của sinh viên** (Điều 7.3; Điều 3):
  - lớp đã đủ sĩ số;
  - trùng giờ với lớp khác đã đăng ký;
  - tổng tín chỉ phải ≥ 2/3 và ≤ 3/2 khối lượng trung bình một học kỳ, tính từ kế hoạch giảng dạy chuẩn của ngành sinh viên đó;
  - đủ học phần học trước, tiên quyết, song hành;
  - chỉ trong thời gian đăng ký đã công bố.
- **Dữ liệu kết quả học tập:** kiểm học phần học trước và tiên quyết cần biết sinh viên đã đạt học phần nào. Chưa nối bảng điểm thật nên dùng kết quả học tập mô phỏng, và ghi rõ là mô phỏng trên giao diện.

## 3. Vai trò trong ứng dụng (thêm vào UAM `access_matrix.py`)

| Vai trò mới | Ứng với | Quyền |
|---|---|---|
| `TRAINING_OFFICER`: Chuyên viên Phòng QLĐT | bước 1, 3, 5, 7, 8 | Lập kế hoạch năm học và học kỳ, mở lớp, xếp thời khóa biểu và lịch thi, công bố, xử lý rút bớt và nguyện vọng |
| `ACADEMIC_BOARD`: Ban giám hiệu | bước 1 | Phê duyệt kế hoạch năm học, quyết định học kỳ phụ và lịch xếp tập trung của học phần đặc thù |
| `DEPARTMENT_HEAD`: Trưởng bộ môn, theo phạm vi bộ môn của mình | bước 4, 8 | Phân công giảng viên **thuộc bộ môn mình** cho lớp học phần **của bộ môn mình** |

Các vai trò sẵn có:
- **Sinh viên:** đăng ký, rút bớt, nguyện vọng, xem lịch của mình.
- **Giảng viên:** xem lịch dạy.
- **Quản trị hệ thống:** giữ mọi quyền (quyết định 21/12), có ghi nhật ký. Quy tắc tự duyệt (chỉ được tự duyệt khi là người duy nhất có quyền) áp dụng cả cho phê duyệt kế hoạch năm học.
- **Cán bộ phòng ban** (một cửa, duyệt phòng): **không** có quyền xếp lịch.

Danh bạ mô phỏng thêm: bộ môn của giảng viên và trưởng bộ môn; ngành, khóa và lớp hành chính của sinh viên; tài khoản QLĐT và Ban giám hiệu.

## 4. Dữ liệu

Bảng đặt cùng kho với phòng, lượt đặt phòng và `ops_schedule`, để kiểm trùng phòng nằm trong một giao dịch:
- **Năm học, học kỳ:** loại chính hoặc phụ, ngày, tuần học, tuần thi, đợt đăng ký, hạn rút bớt, trạng thái nháp / chờ duyệt / đã duyệt.
- **Chương trình đào tạo:** ngành, khóa, học phần theo học kỳ, quan hệ học trước, tiên quyết, song hành. Nhập từ văn bản kế hoạch giảng dạy trong kho; giữ đoạn nguồn để đối chiếu.
- **Học phần:** mã, tên, tín chỉ, bộ môn quản lý, loại giờ (lý thuyết, thực hành, thí nghiệm, đồ án).
- **Lớp học phần:** học phần, học kỳ, mã lớp, sĩ số tối đa, hình thức, giảng viên, trạng thái.
- **Buổi theo tuần:** thứ, tiết bắt đầu–kết thúc, phòng, các tuần áp dụng.
- **Lịch thi.**
- **Đăng ký, yêu cầu rút bớt, nguyện vọng mở lớp.**

Khi một lớp học phần được chốt:
- sinh ra lịch học của từng sinh viên và lịch dạy của giảng viên trong `ops_schedule`, với nguồn là lớp học phần đó;
- phòng bị chiếm tương ứng;
- khu học liệu có một lớp cùng giảng viên và sinh viên.

Đây là một nguồn duy nhất, không chép tay sang nơi khác.

## 5. Giai đoạn và tiêu chí xong

1. **Nền quy tắc và dữ liệu.**
   - Mô hình dữ liệu và bộ kiểm quy tắc ở mục 2, mỗi quy tắc có test nêu khoản quy chế.
   - Nhập chương trình đào tạo từ kho cho các ngành của dữ liệu mô phỏng.
   - Chuyển học kỳ, lớp, lịch hiện có sang bảng mới.
   - *Xong khi:* lịch sinh từ bảng mới **trùng khớp từng buổi** với lịch hiện nay. Người dùng chưa thấy gì đổi.
2. **Lập kế hoạch.**
   - QLĐT soạn kế hoạch năm học, Ban giám hiệu duyệt.
   - QLĐT mở lớp, xếp thời khóa biểu và lịch thi trên lưới tuần. Lưới gợi ý phòng trống đúng loại và đủ chỗ, báo trùng ngay khi xếp.
   - Trưởng bộ môn phân công giảng viên. QLĐT công bố.
   - Mọi bước có xem trước, thẻ xác nhận, thông báo kết quả, nhật ký.
   - *Xong khi:* đi hết luồng trên trình duyệt với từng vai trò.
3. **Đăng ký học tập.**
   - Đợt đăng ký; sinh viên xem thời khóa biểu, đăng ký, lưu.
   - Rút bớt, nguyện vọng mở lớp, QLĐT xử lý.
   - *Xong khi:* mọi quy tắc đăng ký ở mục 2 chặn đúng và báo đúng lý do kèm điều khoản.
4. **Chốt và phát hành.**
   - Chốt danh sách, sinh lịch sinh viên và giảng viên, chiếm phòng, tạo lớp học liệu và thành viên, gửi thông báo.
   - Thay đổi sau chốt chỉ tác động các buổi từ nay về sau.
   - Bỏ phụ thuộc vào `demo_semester.py` (giữ file làm dữ liệu mẫu).
   - *Xong khi:* trang Lịch học, Lịch dạy, Phòng, Học liệu đều đọc từ nguồn mới; test và kiểm tra trên trình duyệt đạt.
5. **Trong học kỳ: nghỉ dạy, dạy bù, đổi phòng; hủy hoặc gộp lớp không đủ sĩ số.**
   - **Kho chưa có văn bản quy trình** cho các việc này.
   - Cần văn bản của trường, hoặc làm theo một quy trình tạm có ghi rõ "chưa có căn cứ".

Deploy lên máy chủ cần chủ dự án duyệt riêng ở mỗi lần.

## 6. Ngoài phạm vi

Học phí (Phòng Tài vụ), điểm, kết nối cổng sinh viên thật, đăng ký học cùng lúc hai chương trình (Phụ lục 11).

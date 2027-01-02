# Báo cáo kiểm định hệ thống và nâng cấp giao diện, 01–02/01/2027

**Kết luận.** Hai vòng kiểm định tìm ra 206 điểm, trong đó một điểm mức S2, không có điểm S1. 200 điểm đã sửa; sáu điểm còn lại nằm ở phần 5, không điểm nào làm sai dữ liệu hay hở quyền. Người kiểm là các tác tử chuyên môn và máy đo; người dùng thật chưa thử, nên mức dễ dùng vẫn là chưa đo.

Mức lỗi: S1 mất dữ liệu hoặc hở quyền, S2 chặn việc chính, S3 gây hiểu sai hoặc khó làm, S4 nhỏ.

## 1. Cách làm

Chạy trên một bản sao riêng của hệ thống, dùng dịch vụ mô hình giả, không gọi dịch vụ trả phí. Mười vai được đăng nhập và đi hết các trang.

| Vòng | Người kiểm | Xem gì |
|---|---|---|
| 1 | Bảo mật | Quyền đọc và ghi chéo giữa người với người, giới hạn khi gửi nhiều yêu cầu cùng lúc, chữ gửi cho mô hình, phiên đăng nhập, mã chèn vào nội dung |
| 1 | Chức năng | Từng trang, từng nút của mỗi vai |
| 1 | Hiệu năng | Thời gian hiện, độ nhảy bố cục, độ trễ khi bấm, dung lượng |
| 1 | Giao diện | Bố cục, lời chữ, bàn phím, trình đọc màn hình, tương phản cao |
| 2 | Thẩm mỹ | Đo từng trang trên máy tính: lề, cỡ chữ, hàng lối, màu, nhịp |
| 2 | Điện thoại và lúc lỗi | Màn 320 đến 430 điểm ảnh, mạng chậm, máy chủ không trả lời |
| 2 | Luồng việc | 24 việc thật của sinh viên, giảng viên, trưởng bộ môn, Phòng Đào tạo, cán bộ, quản trị |
| 2 | Đọc mã độc lập | Toàn bộ thay đổi của nhánh |
| 2 | Chấm lại sau khi sửa | 51 trang trên máy tính, 17 trang trên điện thoại, người chấm chưa xem các lần trước |

Vòng 2 bắt đầu từ chỗ yếu của vòng 1. Vòng 1 sửa từng điểm một, nên trang nào cũng đúng nhưng các trang chưa giống nhau; xem ảnh thu nhỏ nên bỏ sót lệch vài điểm ảnh; và chỉ thử lúc mọi thứ chạy tốt. Vì vậy vòng 2 đặt một bộ số đo chung cho cả hệ thống, đo trên trang thật thay vì nhìn ảnh, và thử cả lúc hỏng.

## 2. Số điểm tìm được

| Phần | S2 | S3 | S4 | Tổng |
|---|---:|---:|---:|---:|
| Bảo mật | 0 | 1 | 3 | 4 |
| Chức năng | 0 | 2 | 3 | 5 |
| Hiệu năng | 0 | 5 | 6 | 11 |
| Giao diện và tiếp cận | 0 | 15 | 24 | 39 |
| Thẩm mỹ | 0 | 31 | 28 | 59 |
| Điện thoại và lúc lỗi | 1 | 17 | 14 | 32 |
| Luồng việc | 0 | 9 | 5 | 14 |
| Đọc mã độc lập | 0 | 6 | 4 | 10 |
| Tự đi lại và đo lại | 0 | 4 | 13 | 17 |
| Chấm lại sau khi sửa | 0 | 10 | 5 | 15 |
| **Tổng** | **1** | **100** | **105** | **206** |

Điểm S2: trên điện thoại, chỉ một lần hỏi tài khoản không được trả lời là người đã đăng nhập bị coi như khách. Nay câu hỏi đó được hỏi lại và trang nói rõ là chưa đọc được.

## 3. Đã đổi gì

**Nhìn.** Chín cỡ chữ, sáu cỡ biểu tượng, một bộ bo góc và ba khoảng cách chung cho mọi trang, lấy từ `apps/web/src/styles/tokens.css`. Một kiểu cho thẻ, hàng tab, bộ lọc, nhãn trạng thái, phần trống, khung chờ và hộp thoại. Ngày, giờ và mã không bị ngắt giữa chừng. Cỡ chữ đi theo cỡ chữ đặt trong trình duyệt.

**Đọc.** Một trạng thái có một tên ở mọi nơi. Từ viết tắt, mã nội bộ và mã lỗi tiếng Anh được thay bằng lời. Nút nói việc sẽ xảy ra.

**Làm.** Buổi học được duyệt nghỉ vẫn ở chỗ của nó trong lịch và dẫn tới buổi bù. Sửa và trả bài tập, duyệt điểm, phúc khảo, hoãn thi, mượn phòng nói rõ vì sao bị từ chối, ngay dưới ô sai. Đăng xuất thiết bị khác phải hỏi lại. Câu hỏi của người hết phiên được giữ trong thẻ trình duyệt tới khi đăng nhập lại, không đi vào địa chỉ trang.

**Lúc hỏng.** Mỗi phần không đọc được thì tự nói và có nút thử lại; phần khác vẫn dùng được. Trang không tìm thấy dữ liệu không còn mời tải lại.

**Bàn phím và trình đọc màn hình.** Tiêu điểm không rơi khi nút biến mất hay hộp thoại sang bước. Lọc và tìm báo số kết quả. Ô hỏi có lối tắt. Chế độ tương phản cao của Windows giữ đủ dấu đang chọn.

**Bảo mật.** Hạn mức gợi ý do mô hình viết được giữ chỗ trước khi gọi, nên 40 yêu cầu gửi cùng lúc vẫn chỉ nhận đủ 6 gợi ý mỗi câu và 30 lượt gọi mỗi ngày. Trợ giảng che tên và mã của người hỏi như trợ lý học vụ. Không tìm thấy chỗ đọc hay ghi được dữ liệu của người khác.

**Cân trang.** Lần chấm lại thấy nhiều trang hai cột có một cột ngắn hơn cột kia 260 đến 790 điểm ảnh. Các thẻ được xếp lại: trang đầu của sinh viên và của trưởng bộ môn nay lệch 74 và 6, trang Quyền riêng tư 94 đến 173; chỗ lệch nhiều nhất còn lại khoảng 310, ở trang Trợ giúp của Phòng Đào tạo và trang tài khoản của giảng viên. Trang đầu của Phòng Đào tạo nêu tên từng việc đang chờ thay vì chỉ có con số.

Quy ước đầy đủ ở [DESIGN.md](../../apps/web/DESIGN.md).

## 4. Số đo

**Kiểm thử tự động**, chạy trên GitHub cho bản mã của nhánh, không bài nào thất bại: 11.199 bài máy chủ, 117 bài trên PostgreSQL thật, 2.093 bài giao diện, 51 lượt đi trên trình duyệt thật với bản đóng gói. Hai bài giao diện và một bài máy chủ của nhánh chính tự hỏng từ ngày 01/01/2027 vì viết cứng ngày; đã sửa trên nhánh này.

**Tốc độ**, trung vị ba lần đo trên bản sao riêng ngày 02/01/2027. Điện thoại yếu là bộ xử lý chậm bốn lần, mạng 1,6 Mbit/giây, trễ 150 mili giây. LCP là lúc phần chính hiện ra (mức tốt: dưới 2,5 giây), INP là độ trễ khi bấm (mức tốt: dưới 200 mili giây).

| Trang | Điện thoại yếu: LCP | INP | Máy tính: LCP | INP |
|---|---:|---:|---:|---:|
| Trang đầu, khách | 3,7 giây | 120 ms | 0,4 giây | 16 ms |
| Đăng nhập | 1,3 giây | 48 ms | 0,1 giây | 24 ms |
| Trang đầu, sinh viên | 4,0 giây | 120 ms | 0,2 giây | 24 ms |
| Trợ lý học vụ | 3,5 giây | 184 ms | 0,4 giây | 24 ms |
| Lịch học | 3,9 giây | 152 ms | 0,4 giây | 16 ms |
| Học liệu | 1,2 giây | 208 ms | 0,7 giây | 40 ms |
| Hàng đợi hồ sơ | 1,3 giây | 152 ms | 0,5 giây | 40 ms |
| Phòng Đào tạo | 3,7 giây | 216 ms | 0,5 giây | 40 ms |

Không so thời gian với vòng 1, vì lúc đó một tiến trình kiểm tra bị bỏ quên chiếm một nhân của máy đo. Độ nhảy bố cục và dung lượng so được:

- **Độ nhảy bố cục** (mức tốt: dưới 0,1): trang cao nhất trên điện thoại từ 0,125 còn 0,063; trên máy tính từ 0,122 còn 0,066. Khi cố ý giữ từng câu trả lời của máy chủ 0,6 đến 1,5 giây, trang xấu nhất từ 0,76 còn 0,093.
- **Mã phải tải** (chưa nén, trên máy tính) giảm ở cả tám trang: ít nhất 5% ở trang trợ lý, từ 2.007 KB còn 1.902 KB; nhiều nhất 22% ở hàng đợi hồ sơ, từ 1.780 KB còn 1.397 KB.

## 5. Chưa xong hoặc chưa đo

- **Điện thoại yếu, mạng chậm:** nội dung riêng của người dùng hiện sau 3,5 đến 4 giây, vì trang chờ tải mã rồi mới hỏi máy chủ. Muốn nhanh hơn phải cho máy chủ vẽ sẵn trang, là thay đổi kiến trúc.
- **Độ trễ khi bấm trên điện thoại yếu** còn 208 và 216 mili giây ở hai trang Học liệu và Phòng Đào tạo, sát trên mức 200.
- **Trích dẫn Sổ tay sinh viên trang 111** hiện chữ rời dấu. Lỗi nằm ở dữ liệu tri thức, chưa sửa vì đụng tới bộ câu trả lời đã đo.
- **Dữ liệu mẫu:** điểm Tiếng Anh chuyên ngành đã công bố trước ngày thi của học phần đó.
- **Bản tiếng Anh:** trang Đăng ký học phần còn tiếng Việt. Tiếng Anh đang tắt trên bản chạy thật.
- **Lời ở vài trang nghiệp vụ:** trang Thêm tài liệu báo 27 tài liệu mà danh sách hiện 26, vì máy chủ đếm cả tài liệu không còn nguồn; trang Phòng Đào tạo nhắc căn cứ ở cả tám bước.
- Chưa có người dùng thật, người khiếm thị hay điện thoại thật nào thử.

**Điểm thẩm mỹ** do một người chấm độc lập cho: 6,8/10 trước vòng 2, 7,4/10 sau khi sửa các điểm của vòng đó. 14 trong 15 điểm của lần chấm lại được sửa sau khi có điểm 7,4, và chưa chấm thêm lần nữa.

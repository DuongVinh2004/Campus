# KẾT LUẬN

## Kết quả đạt được

Đồ án đã nghiên cứu và xây dựng Campus 24/7, một nền tảng trợ lý học vụ mô phỏng trên văn bản công khai của Trường Đại học Xây dựng Hà Nội. Hệ thống đang chạy trên Google Cloud với người dùng và hồ sơ mô phỏng. Đối chiếu với các mục tiêu nêu ở phần Mở đầu, đồ án đạt các kết quả sau.

**Về nghiên cứu.** Đồ án tổng hợp các kỹ thuật RAG, truy hồi lai, kiểm chứng trích dẫn và an toàn ứng dụng mô hình ngôn ngữ lớn, rồi vận dụng vào văn bản học vụ tiếng Việt. Bốn câu hỏi nghiên cứu đều có câu trả lời dựa trên số đo hoặc kiểm thử (mục 6.10):

- chia đoạn theo cấu trúc cùng truy hồi lai đưa câu trích chuẩn vào phần nguồn mô hình được đọc ở 96,8% và 98,2% câu hỏi của hai bộ giữ riêng; phần lớn kết quả đến từ BM25, lợi ích của các bước bổ sung mới thấy ở một trong hai bộ;
- hệ thống kiểm chứng từng câu trước khi trả lời, đúng 579 và sai 2 trên 600 câu hỏi sau khi sửa lỗi và đo lại trên cùng bộ câu hỏi, đúng 94 và sai 2 trên bộ niêm phong 100 câu chỉ chạy một lần; bước kiểm chứng bắt được phần lớn lỗi cấy về khóa, phủ định và con số nhưng còn yếu với lỗi đảo chiều so sánh;
- thao tác ghi khởi phát từ cuộc hỏi đáp và thao tác ghi của nghiệp vụ đào tạo đi qua bản xem trước, xác nhận của người dùng, khóa chống trùng và bước kiểm lại ngay trước khi ghi; mô hình ngôn ngữ không gọi được thao tác ghi;
- báo cáo thiếu thông tin chỉ được đóng bằng một bản phát hành đã thực sự phục vụ.

**Về sản phẩm.** Bốn tính năng cốt lõi hoạt động trên hệ thống triển khai:

1. trợ lý học vụ trả lời có trích dẫn tới đoạn và trang của văn bản gốc;
2. luồng từ câu hỏi tới hồ sơ thủ tục, hàng đợi cán bộ có đồng hồ SLA theo ngày làm việc;
3. vòng khép kín kho tri thức từ báo cáo của sinh viên tới bản phát hành mới;
4. trợ giảng trên bài giảng, 98,1% (53/54) trích dẫn đúng trang trên bộ câu hỏi niêm phong.

Quanh bốn tính năng này là nhóm nghiệp vụ đào tạo: kế hoạch năm học, thời khóa biểu, đăng ký học phần, điểm danh, điểm và phúc khảo, tiến độ học tập, cố vấn học tập, lịch thi. Mọi con số và kết luận ở đây do mã tính theo quy chế, có ghi điều khoản căn cứ. Giao diện có 43 trang cho chín vai trò.

**Về chất lượng kỹ thuật.** Mã nguồn có kiến trúc phân tầng với quy tắc phụ thuộc được kiểm tự động. Quy trình tích hợp liên tục chạy đạt 11.088 kiểm thử máy chủ và 2.037 kiểm thử web, không ca nào hỏng; 198 ca bị bỏ qua và 89 mục không chạy được ở đó vì cần dịch vụ hoặc dữ liệu không có trong kho mã. Đợt kiểm thử đầu cuối ngày 26–27/12/2026 tìm ra và sửa 142 lỗi, còn hai trường hợp hẹp chưa xử lý (mục 6.2.5). Sau đó hệ thống được dùng thử trên máy chủ triển khai với đủ chín vai trò. Máy chủ có sao lưu mã hóa ngoài máy, giám sát độc lập và diễn tập khôi phục.

## Hạn chế

1. **Chưa đánh giá với người dùng thật.** Mọi phép đo dùng tài khoản và câu hỏi mô phỏng. Mức hài lòng, khả năng học cách dùng và tác động tới khối lượng công việc của cán bộ chưa được đo.
2. **Dữ liệu đánh giá do mô hình viết và mô hình chấm.** Đáp án chuẩn được mã kiểm nguồn, nhưng phân bố câu hỏi có thể khác câu hỏi thật. Một phần các bộ câu hỏi đã được dùng để tìm lỗi nên không còn độc lập. Người chấm là mô hình bắt được lỗi nội dung nhưng hay bỏ sót câu thiếu ý và trích dẫn trỏ nhầm đoạn (mục 6.4.2).
3. **Chưa qua nghiệm thu đầy đủ.** Chín vai trò đã được dùng thử trên máy chủ triển khai, nhưng người thao tác là công cụ AI chứ không phải người dùng cuối. Lượt đối chiếu của hai tài khoản giảng viên chưa làm xong; điện thoại thật và trình đọc màn hình chưa được thử (mục 6.2.7).
4. **Sức tải của máy đang chạy còn thấp.** Máy 4 vCPU phục vụ khoảng 300 người đồng thời với câu hỏi lặp lại. Với trần 7.500 lời gọi mô hình và 5 USD mỗi ngày đang đặt, cả hệ thống trả lời được khoảng 1.000 câu hỏi một ngày. Mốc 1.000 người với câu hỏi khác nhau chỉ đạt trên một cấu hình thử nghiệm 16 vCPU, có phần mã chưa gộp vào nhánh chính.
5. **Chưa đo nhà cung cấp mô hình dưới tải.** Kiểm thử tải dùng nhà cung cấp giả. Giới hạn số lời gọi mỗi phút của tài khoản DeepSeek có thể là giới hạn thật của hệ thống.
6. **Một máy chủ duy nhất.** Một phần dữ liệu còn ở tệp SQLite trên máy nên chưa chạy được hai máy song song. Một máy hỏng là toàn hệ thống ngừng; sao lưu và quy trình dựng lại máy chỉ bù được một phần.
7. **Kiểm chứng và truy hồi còn điểm yếu đã biết.** Câu trả lời có thể đúng mọi con số mà sai đối tượng áp dụng, ví dụ nêu quy chế 1486 cho sinh viên trúng tuyển trước năm 2022. Hai lớp kiểm chứng chỉ bắt được 23 trên 42 lỗi đảo chiều so sánh được cấy (mục 6.4.5), và chưa có lượt chạy nào tắt hẳn bước này để so sánh. Truy hồi đầy đủ chỉ hơn BM25 đơn lẻ ở một trong hai bộ câu hỏi (mục 6.3.3). Câu hỏi chỉ có từ khóa vẫn yếu nhất: trên bộ 188 câu, phần nguồn được đọc có câu trích chuẩn ở 87,2% trường hợp, còn ba kiểu câu kia đều đạt 100%.
8. **Chưa kết nối hệ thống của nhà trường.** Hồ sơ chỉ vào hàng đợi nội bộ của Campus 24/7. Thời khóa biểu, điểm và chương trình đào tạo là dữ liệu mô phỏng hoặc nhập từ tệp. Bộ đọc kế hoạch giảng dạy đọc trọn được 13 trong 96 tệp PDF đã thử; tệp nào có dòng không đọc chắc chắn thì bị từ chối cả tệp, không nhập một phần. Một số tham số của quy tắc, như chuẩn giờ và sức chứa, là giá trị đề xuất vì chưa tìm được văn bản quy định; thứ tự trong danh sách chờ lớp cũng là quy tắc do đồ án đặt ra.
9. **Bảo vệ dữ liệu cá nhân chưa trọn vẹn.** Phép che dựa trên mẫu nên không nhận ra họ tên của người khác, tên viết thường, tên lớp hay chuyện sức khỏe người hỏi tự kể. Hội thoại hết hạn chưa được xóa tự động. Trang tổng hợp ẩn các nhóm dưới năm người, nhưng khi các nhóm còn lại cũng nhỏ thì vẫn có thể suy ra số đã ẩn.
10. **Nghiệp vụ đào tạo còn thiếu nhiều phần.** Chương trình đào tạo chưa có nhóm học phần tự chọn, mọi học phần nhập vào đều là bắt buộc. Chưa có đường đưa kết quả học tập cũ vào hệ thống, chưa xuất báo cáo theo mẫu của Bộ, bảng điểm in ra chưa có chỗ ký. Bài tập chưa cho nộp theo nhóm, chưa gia hạn riêng cho một sinh viên và không so các bài giống nhau. Đồ án tốt nghiệp, đồ án môn học, thực tập và điểm rèn luyện chưa có phân hệ.
11. **Nhận dạng giọng nói và tiếng Anh còn yếu.** Nhận dạng giọng nói sai 18,96% số từ, nên người dùng phải đọc lại câu nhận được trước khi gửi. Câu hỏi tiếng Anh chỉ tìm được đoạn đúng trong 5 kết quả đầu ở 67% trường hợp, so với 95% khi hỏi bằng tiếng Việt (mục 6.3.4). Vì vậy trợ lý chỉ trả lời bằng tiếng Việt.
12. **Còn lỗi trích chữ trong sổ tay.** Ở trang 37 và trang 111 của Sổ tay sinh viên, một số đoạn trích bị tách dấu (ví dụ "phả i đạ t yêu cầ u") hoặc mất hẳn ký tự, nên người dùng phải xem ảnh trang gốc.

## Hướng phát triển

Các hướng phát triển được sắp theo thứ tự ưu tiên:

1. **Hoàn tất nghiệm thu rồi thử nghiệm với người dùng thật.** Mời một nhóm sinh viên và cán bộ dùng thử trong một học kỳ, đo bằng bộ khảo sát SUS ở Phụ lục F cùng các chỉ số vận hành: tỉ lệ câu hữu ích, số báo cáo thiếu, thời gian xử lý hồ sơ. Câu hỏi thu được, sau khi che dữ liệu cá nhân và có sự đồng ý, sẽ thay dần bộ câu hỏi do mô hình viết.
2. **Nâng sức tải.** Gộp phần chia việc cho nhiều tiến trình nhúng, đo lại trên nhánh chính, đo nhà cung cấp mô hình thật dưới tải, rồi chọn cỡ máy và hạn mức gateway theo số đo.
3. **Chuyển dữ liệu còn ở SQLite sang PostgreSQL** để chạy được nhiều máy ứng dụng sau một bộ cân bằng tải.
4. **Tích hợp với hệ thống của nhà trường,** bắt đầu từ đăng nhập một lần (khung OIDC đã có sẵn), sau đó là hệ thống quản lý đào tạo và tiếp nhận hồ sơ.
5. **Cải thiện truy hồi.** Tăng số câu hỏi gốc để phép đo đủ sức phân biệt các cấu hình, xem lại trọng số của nhánh vector khi gộp, và xử lý câu chỉ có từ khóa bằng mở rộng truy vấn có kiểm soát hoặc hỏi lại khi ý định không rõ.
6. **Mở rộng số thủ tục mà trợ lý chuẩn bị được.** Hiện có ba thủ tục: phúc khảo, nghỉ học tạm thời và giấy xác nhận. Mỗi thủ tục là một tệp mô tả, nên thêm thủ tục mới chủ yếu là đọc quy chế và viết điều kiện.
7. **Kiểm chứng các quy tắc còn dùng giá trị đề xuất** với Phòng Quản lý đào tạo, và hoàn thiện khả năng tiếp cận với trình đọc màn hình.

## Lời kết

Bài học lớn nhất của đồ án là độ tin cậy của một hệ thống dùng mô hình ngôn ngữ phụ thuộc chủ yếu vào phần mã quanh mô hình. Đó là đoạn mã kiểm tra số trong câu trả lời có trong nguồn hay không, trích dẫn có nằm đúng trang hay không, bản phát hành có thực sự được phục vụ hay không. Bài học thứ hai là phép đo quá dễ cho kết quả sai lệch. Bộ câu hỏi lặp lại và bài giảng 6 trang đều từng cho kết quả đẹp, và chỉ khi phép đo sát thực tế hơn thì các lỗi mới lộ ra. Với một trợ lý học vụ, nơi một con số sai có thể làm sinh viên lỡ hạn nộp học phí hay mất quyền phúc khảo, cả hai điều này là điều kiện để hệ thống được dùng.

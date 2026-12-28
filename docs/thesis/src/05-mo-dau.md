# MỞ ĐẦU

## Lý do chọn đề tài

Trong một năm học, sinh viên đại học cần nhiều loại thông tin học vụ: điều kiện học vượt, cách tính điểm trung bình, học phí của từng khóa, hạn đăng ký học phần, thủ tục xin giấy xác nhận, quy trình phúc khảo. Mỗi thông tin nằm trong một văn bản, và mỗi văn bản có phạm vi áp dụng theo khóa, ngành hoặc năm học. Câu hỏi "học phí một tín chỉ là bao nhiêu" vì vậy có nhiều câu trả lời đúng, tùy sinh viên thuộc khóa nào và học chương trình nào.

Các mô hình ngôn ngữ lớn (LLM) như dòng GPT [@brown2020] hay DeepSeek [@deepseek2024] cho phép xây dựng trợ lý trả lời bằng tiếng Việt vào bất kỳ lúc nào. Khi đưa LLM vào học vụ, có ba vấn đề phải giải quyết.

Thứ nhất, LLM có thể sinh nội dung nghe hợp lý nhưng không có căn cứ, gọi là ảo giác (hallucination) [@ji2023; @huang2025]. Một con số học phí sai hay một điều kiện tốt nghiệp bị bỏ sót có thể khiến sinh viên chịu thiệt hại thật. Kỹ thuật sinh văn bản có tăng cường truy xuất (RAG) [@lewis2020] giảm vấn đề này bằng cách đưa văn bản liên quan vào ngữ cảnh của mô hình, nhưng không tự bảo đảm mọi câu trong câu trả lời đều có trong nguồn.

Thứ hai, nhiều câu hỏi của sinh viên thực chất là yêu cầu làm thủ tục. Trợ lý chỉ biết trả lời sẽ dừng ở câu "em hãy liên hệ phòng Đào tạo".

Thứ ba, văn bản thay đổi theo thời gian. Khi trợ lý không trả lời được, phải có người biết để bổ sung nguồn; nếu không, chất lượng giảm dần mà không ai nhận ra.

Đồ án chọn đề tài xây dựng nền tảng Campus 24/7 để giải quyết đồng thời ba vấn đề trên, trên các văn bản mà Trường Đại học Xây dựng Hà Nội (HUCE) đã công bố công khai. Đây là dự án độc lập, không phải dịch vụ chính thức của nhà trường.

## Mục tiêu của đồ án

Mục tiêu chung là xây dựng và triển khai một nền tảng trợ lý học vụ chạy trên môi trường đám mây, trong đó bốn tính năng cốt lõi hoạt động từ đầu đến cuối và được đánh giá bằng số đo. Các mục tiêu cụ thể:

1. Phân tích yêu cầu của sinh viên, giảng viên, cán bộ các phòng ban và người quản trị; đặc tả ca sử dụng và ma trận phân quyền.
2. Thiết kế kiến trúc phân tầng, tách lõi nghiệp vụ khỏi khung web, cơ sở dữ liệu và nhà cung cấp mô hình.
3. Xây dựng đường ống RAG cho văn bản học vụ tiếng Việt: chia đoạn theo cấu trúc, truy hồi lai, kiểm chứng tất định và kiểm chứng ngữ nghĩa.
4. Xây dựng luồng hồ sơ thủ tục có mã hồ sơ, hàng đợi cán bộ, máy trạng thái và hạn xử lý theo ngày làm việc.
5. Xây dựng quy trình thêm, duyệt, phát hành, thu hồi văn bản và vòng xử lý báo cáo thiếu thông tin.
6. Xây dựng phân hệ học liệu có trợ giảng AI trích dẫn đúng trang.
7. Mô phỏng nghiệp vụ đào tạo và hồ sơ học tập làm nguồn dữ liệu cho lịch học, điểm danh và điểm, bám theo quy chế đào tạo của Trường.
8. Kiểm thử chức năng, đánh giá chất lượng câu trả lời, kiểm thử tải và triển khai lên Google Cloud.

## Đối tượng và phạm vi nghiên cứu

**Đối tượng nghiên cứu** là kỹ thuật RAG có kiểm chứng nguồn cho văn bản học vụ tiếng Việt, và cách nối câu trả lời của trợ lý với quy trình nghiệp vụ của một trường đại học.

**Trong phạm vi:**

- kho tri thức 114 văn bản công khai của HUCE: quy chế, chương trình đào tạo, học phí, sổ tay sinh viên và thông báo;
- bốn tính năng cốt lõi, được phân tích và thiết kế sâu;
- nghiệp vụ đào tạo và hồ sơ học tập, được đặc tả ca sử dụng và thiết kế ở mức quy tắc, trạng thái, phân quyền và lược đồ dữ liệu;
- các chức năng hỗ trợ (phòng học, thông báo, tài khoản, quản trị), được đặc tả ca sử dụng và nêu những điểm thiết kế chính;
- tài khoản, lớp học phần, điểm danh và điểm là dữ liệu mô phỏng của năm học 2026–2027.

**Ngoài phạm vi:**

- kết nối với hệ thống quản lý đào tạo thật của nhà trường; hệ thống dùng bộ điều hợp (adapter) với dữ liệu mô phỏng;
- ra quyết định thay con người: trợ lý không duyệt hồ sơ, không nhập hay sửa điểm, không quyết định ngoại lệ;
- tư vấn tâm lý hoặc y tế; khi người hỏi có dấu hiệu gặp nguy hiểm, trợ lý dừng trả lời, đưa số cấp cứu 115 và số của Trạm Y tế trường;
- đồ án tốt nghiệp, đồ án môn học, thực tập và điểm rèn luyện: trợ lý trả lời được theo văn bản, nhưng hệ thống chưa có phân hệ quản lý các việc này;
- huấn luyện hay tinh chỉnh LLM; đồ án dùng mô hình qua API.

## Phương pháp và công cụ thực hiện

Đồ án theo phương pháp nghiên cứu thiết kế (design science): xác định vấn đề, xây dựng hệ thống, đo kết quả, rồi sửa và đo lại.

- **Nghiên cứu tài liệu:** tổng hợp công trình về RAG, truy hồi lai, kiểm chứng trích dẫn, tác tử AI và an toàn ứng dụng LLM; đọc quy chế và sổ tay của Trường để rút ra quy tắc nghiệp vụ.
- **Phân tích, thiết kế hướng đối tượng:** đặc tả bằng ca sử dụng UML; thiết kế bằng biểu đồ lớp, hoạt động, tuần tự, trạng thái và sơ đồ thực thể – liên kết.
- **Phát triển lặp:** mỗi thay đổi đi kèm kiểm thử tự động; mã nguồn quản lý bằng Git; quy trình tích hợp liên tục chạy kiểm thử và quét bảo mật cho mỗi yêu cầu hợp nhất.
- **Thực nghiệm định lượng:** đo truy hồi, chất lượng câu trả lời, độ trễ và khả năng chịu tải; so sánh trước và sau mỗi thay đổi trên cùng bộ câu hỏi.

**Công cụ.** Máy chủ viết bằng Python, giao diện viết bằng TypeScript; danh sách công nghệ và lý do chọn ở mục 2.9. Công cụ lập trình có AI hỗ trợ (Claude Code) được dùng khi viết mã, viết kiểm thử, soát lỗi và thao tác thử hệ thống (mục 6.2.5, 6.2.6); các thay đổi có công cụ này tham gia được ghi trong lịch sử của kho mã. Mô hình ngôn ngữ cũng được dùng để viết câu hỏi đánh giá, với đáp án được mã đối chiếu với văn bản gốc (mục 6.1).

## Đóng góp của đồ án

1. **Đường ống RAG kiểm chứng từng câu cho văn bản học vụ tiếng Việt.** Câu nào không được nguồn hỗ trợ thì bị loại hoặc dẫn tới từ chối.
2. **Cơ chế thao tác ghi tách khỏi mô hình ngôn ngữ.** Thao tác ghi khởi phát từ cuộc hỏi đáp và thao tác ghi của nghiệp vụ đào tạo đi qua phân quyền, bản xem trước, xác nhận của chính người dùng, khóa chống trùng và nhật ký kiểm toán. Mô hình không tham gia bước nào trong số đó.
3. **Vòng khép kín tri thức kiểm chứng được.** Báo cáo thiếu thông tin chỉ được đóng khi bản phát hành dựng sau báo cáo đã thực sự phục vụ người dùng.
4. **Trợ giảng trích đúng trang bài giảng.** Mỗi trích dẫn được kiểm nguyên văn trên đúng trang.
5. **Mô phỏng nghiệp vụ đào tạo có căn cứ.** Các quy tắc về tín chỉ, thời khóa biểu, điểm danh, điểm và cảnh báo học tập ghi rõ điều khoản của quy chế; chỗ quy chế không quy định thì ghi là giá trị do hệ thống đề xuất.
6. **Bộ số liệu đánh giá kiểm lại được.** Mỗi số liệu gắn với tệp kết quả và ngày đo, kể cả các kết quả không đạt.

Về ý nghĩa thực tiễn, hệ thống cho thấy một trường có thể dùng văn bản sẵn có làm nguồn cho trợ lý mà vẫn giữ quyền kiểm soát câu trả lời, quy trình và dữ liệu. Mức hữu ích với người dùng thật chưa được đo.

## Cấu trúc của báo cáo

Ngoài phần Mở đầu và Kết luận, báo cáo gồm sáu chương:

- **Chương I** trình bày nhu cầu, khảo sát các giải pháp, bài toán, câu hỏi nghiên cứu, các giả định và tiêu chuẩn áp dụng.
- **Chương II** trình bày cơ sở lý thuyết về LLM, RAG, truy hồi lai, kiểm chứng, tác tử AI, an toàn ứng dụng LLM và công nghệ sử dụng.
- **Chương III** phân tích yêu cầu: tác nhân, yêu cầu chức năng và phi chức năng, phân quyền, ca sử dụng.
- **Chương IV** trình bày thiết kế kiến trúc, bốn tính năng cốt lõi, nghiệp vụ đào tạo và hồ sơ học tập, các chức năng hỗ trợ, cơ sở dữ liệu, giao diện và bảo mật.
- **Chương V** trình bày cài đặt và triển khai.
- **Chương VI** trình bày kiểm thử, đánh giá, đối chiếu yêu cầu và tác động của hệ thống.

Mười ba phụ lục, từ A đến M, chứa phần tra cứu: bảng truy vết yêu cầu, danh mục quy tắc, ma trận phân quyền đầy đủ, từ điển dữ liệu, kịch bản kiểm thử, hướng dẫn cài đặt và hướng dẫn sử dụng.

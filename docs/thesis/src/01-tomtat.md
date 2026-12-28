# TÓM TẮT {.notoc}

= Tên đề tài: Nghiên cứu và xây dựng nền tảng trợ lý học vụ Campus 24/7 ứng dụng sinh văn bản tăng cường truy xuất có kiểm chứng nguồn

= Sinh viên thực hiện: Dương Xuân Vinh. Mã SV: 0309867. Lớp: 67PM2

Thông tin học vụ nằm rải rác trong quy chế, chương trình đào tạo, quyết định học phí, sổ tay và thông báo; mỗi văn bản lại áp dụng cho khóa, ngành hoặc năm học riêng. Chatbot dùng mô hình ngôn ngữ lớn trả lời nhanh nhưng có thể nêu quy định không có thật, và câu trả lời không nối với việc sinh viên phải làm tiếp.

Đồ án xây dựng Campus 24/7, nền tảng trợ lý học vụ mô phỏng trên văn bản công khai của Trường Đại học Xây dựng Hà Nội. Bốn tính năng cốt lõi là: trợ lý hỏi đáp trích dẫn tới đúng đoạn văn bản; luồng chuyển câu hỏi thành hồ sơ thủ tục có hàng đợi và hạn xử lý; vòng bổ sung kho tri thức khi người dùng báo thiếu thông tin; học liệu điện tử kèm trợ giảng AI. Quanh đó là nhóm nghiệp vụ đào tạo: kế hoạch năm học, thời khóa biểu, đăng ký học phần, điểm danh, điểm, chương trình đào tạo và cố vấn học tập.

Máy chủ viết bằng FastAPI theo kiến trúc phân tầng, giao diện viết bằng Next.js, hội thoại điều phối bằng LangGraph. Truy hồi kết hợp BM25 với vector bge-m3. Câu trả lời được kiểm chứng tất định (số, mã, ngày, phủ định) rồi kiểm chứng ngữ nghĩa; thiếu nguồn thì hệ thống từ chối. Mô hình chỉ hiểu câu hỏi và viết câu trả lời; phân quyền, tính điểm và mọi thao tác ghi do mã tất định thực hiện. Hệ thống chạy trên Google Cloud với dữ liệu người dùng mô phỏng.

Trên hai bộ câu hỏi soạn riêng để đánh giá, lần đo đầu đạt 257/300 và 266/300; sau khi sửa lỗi và đo lại trên chính 600 câu đó, 579 câu được trả lời đúng hoặc từ chối đúng, 2 câu sai. Trên bộ niêm phong 100 câu chỉ chạy một lần, hệ thống đúng 94 câu và sai 2 câu. Trợ giảng trích đúng trang 98,1% (53/54) trên bộ câu hỏi niêm phong. Trên quy trình tích hợp liên tục, 11.088 ca kiểm thử máy chủ và 2.037 ca kiểm thử web đạt, không ca nào hỏng. Với nhà cung cấp mô hình giả lập và 1.000 người dùng đồng thời hỏi các câu khác nhau, máy 8 vCPU không đủ, còn cấu hình thử nghiệm 16 vCPU trả lời 95% lượt hỏi trong 5,9 giây; máy đang chạy có 4 vCPU, phục vụ khoảng 300 người với câu hỏi lặp lại. Câu hỏi đánh giá do mô hình viết, đáp án được mã đối chiếu với văn bản gốc; mức hữu ích với người dùng thật chưa được đo.

**Từ khóa:** trợ lý học vụ, RAG, kiểm chứng trích dẫn, LangGraph, quản trị tri thức, quản lý đào tạo.

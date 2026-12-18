# LỜI CAM ĐOAN {.front}

Em xin cam đoan đồ án tốt nghiệp với đề tài trên là công trình do em thực hiện dưới sự hướng dẫn của giảng viên Nguyễn Đình Anh. Phần phân tích, thiết kế, mã nguồn và các số liệu đánh giá trình bày trong đồ án được em thực hiện trên hệ thống Campus 24/7. Mỗi số liệu đều ghi rõ ngày đo, phiên bản và tệp kết quả tương ứng trong kho mã. Các tài liệu, công trình và mã nguồn của người khác được sử dụng đều có trích dẫn trong danh mục tài liệu tham khảo.

Campus 24/7 là dự án độc lập phục vụ mục đích học tập và nghiên cứu, không phải dịch vụ chính thức của Trường Đại học Xây dựng Hà Nội. Dữ liệu tài khoản, lịch học và hồ sơ dùng trong đồ án là dữ liệu tổng hợp. Kho tri thức chỉ gồm các văn bản nhà trường đã công bố công khai.

Nếu có sai phạm, em xin hoàn toàn chịu trách nhiệm trước Hội đồng và Nhà trường.

\newpage

# LỜI CẢM ƠN {.front}

Em xin gửi lời cảm ơn chân thành tới giảng viên hướng dẫn Nguyễn Đình Anh, người đã định hướng đề tài, góp ý cho từng giai đoạn phân tích và thiết kế, và luôn nhắc em đặt câu hỏi "lấy gì làm bằng chứng" cho mỗi kết luận.

Em cảm ơn các thầy cô Khoa Công nghệ Thông tin, Trường Đại học Xây dựng Hà Nội, đã truyền đạt kiến thức nền về công nghệ phần mềm, cơ sở dữ liệu, mạng máy tính và trí tuệ nhân tạo trong suốt những năm học. Đó là nền tảng để em thực hiện đồ án này.

Em cũng tham khảo nhiều từ đồ án tốt nghiệp của Triệu Quốc Đạt về chatbot dùng kiến trúc RAG cho Khoa Công nghệ Thông tin, cả về hướng tiếp cận lẫn cách trình bày.

Cuối cùng, em cảm ơn gia đình và bạn bè đã động viên em trong thời gian làm đồ án.

Do thời gian và kinh nghiệm còn hạn chế, đồ án khó tránh khỏi thiếu sót. Em rất mong nhận được ý kiến đóng góp của các thầy cô.

Hà Nội, tháng 12 năm 2026

Sinh viên thực hiện

Dương Xuân Vinh

\newpage

# TÓM TẮT {.front}

Sinh viên đại học thường phải tìm thông tin học vụ trong nhiều nguồn rời rạc: quy chế đào tạo, chương trình đào tạo, quyết định học phí, sổ tay sinh viên và các thông báo. Khi cần làm thủ tục, sinh viên còn phải đến bộ phận một cửa vào giờ hành chính. Các chatbot dùng mô hình ngôn ngữ lớn (LLM) có thể trả lời nhanh, nhưng dễ "bịa" ra quy định, không chỉ được nguồn và không nối được câu trả lời với quy trình xử lý của nhà trường.

Đồ án xây dựng Campus 24/7, một nền tảng trợ lý học vụ cho sinh viên, giảng viên và cán bộ, được mô phỏng trên văn bản công khai của Trường Đại học Xây dựng Hà Nội. Hệ thống tập trung vào bốn tính năng cốt lõi:

1. trợ lý hỏi đáp học vụ dùng kỹ thuật sinh văn bản có tăng cường truy xuất (RAG), có trích dẫn tới đúng đoạn văn bản và kiểm chứng từng câu trước khi trả lời;
2. luồng chuyển câu hỏi thành hồ sơ thủ tục có mã, hàng đợi cán bộ và thời hạn xử lý (SLA) theo ngày làm việc;
3. vòng khép kín kho tri thức: người dùng báo thiếu thông tin, quản trị tri thức bổ sung văn bản và hệ thống chỉ ghi nhận "đã giải quyết" khi bản phát hành mới đã thực sự được phục vụ;
4. học liệu điện tử, trong đó sinh viên đọc bài giảng và hỏi trợ giảng AI. Mọi câu trả lời phải dẫn tới đúng trang của bài giảng.

Về kiến trúc, hệ thống chia thành giao diện web Next.js và dịch vụ API FastAPI. Dịch vụ API tổ chức theo các tầng trình bày, ứng dụng, miền, cổng và hạ tầng. Hội thoại được điều phối bằng một đồ thị trạng thái LangGraph. Trợ lý không tự thực hiện thao tác ghi; thao tác ghi diễn ra trên trang chức năng, có khóa chống trùng, và thao tác có tác động lớn còn qua bước xem trước – xác nhận. Truy hồi kết hợp BM25 với vector bge-m3 bằng phương pháp hợp nhất thứ hạng nghịch đảo (RRF). Câu trả lời đi qua hai lớp kiểm chứng: lớp tất định kiểm số, mã, ngày và phủ định; lớp ngữ nghĩa dùng mô hình. Hệ thống đã được triển khai trên Google Cloud.

Kết quả đánh giá được đo trên bộ câu hỏi do mô hình viết, với đáp án kiểm bằng mã. Truy hồi tìm được đoạn văn đúng trong 12 kết quả đầu với 98,9% câu hỏi của tập giữ lại (188 câu, đo ngày 30/11/2026). Trên bộ câu hỏi lõi, tỉ lệ câu trả lời hữu ích tăng từ 81,5% lên 95,4% sau khi sửa lỗi; trên bộ giữ kín không dùng để chỉnh hệ thống, tỉ lệ này là 79,1%; sau khi sửa, không bộ nào có câu trả lời sai. Với trợ giảng bài giảng, 97,9% trích dẫn nằm đúng trang chuẩn và không có câu trả lời bịa. Kiểm thử tải trên bản sao môi trường chạy thật với nhà cung cấp mô hình giả lập cho thấy máy 8 vCPU, 32 GB phục vụ được 1.000 người dùng đồng thời, với thời gian một lượt chat p95 là 6,2 s. Trải nghiệm của người dùng thật chưa được đo. Đồ án đề xuất bộ khảo sát SUS để thực hiện ở bước tiếp theo.

**Từ khóa:** trợ lý học vụ, RAG, kiểm chứng trích dẫn, LangGraph, quản trị tri thức, SLA, học liệu điện tử.

\newpage

# ABSTRACT {.front}

University students look for academic information across scattered sources: training regulations, curricula, tuition decisions, student handbooks and notices. Administrative procedures still require a visit to the one-stop office during working hours. Chatbots built on large language models (LLMs) answer quickly but may fabricate regulations, rarely point to their sources and are not connected to the institution's case handling.

This thesis builds Campus 24/7, an academic assistant platform for students, lecturers and staff, simulated on the public documents of Hanoi University of Civil Engineering. It focuses on four core features:

1. a retrieval-augmented generation (RAG) assistant that cites the exact passage and verifies every sentence before answering;
2. a flow that turns a question into a tracked case with a code, a staff queue and a service-level deadline counted in working days;
3. a closed knowledge loop in which users report missing information, knowledge administrators add documents, and a report is closed only after a newer release has actually been served;
4. an e-learning reader in which students ask an AI tutor about a lecture and every answer points to the right page.

The system consists of a Next.js web client and a FastAPI service. The service is organised into presentation, application, domain, port and infrastructure layers. Conversations are driven by a LangGraph state graph. The assistant never performs write actions itself; writes happen on the feature pages with idempotency keys, and high-impact actions also require a preview and an explicit confirmation. Retrieval fuses BM25 and bge-m3 vectors with reciprocal rank fusion (RRF). Answers pass two verification layers: a deterministic layer that checks numbers, codes, dates and negations, and a semantic layer that uses a model. The system is deployed on Google Cloud.

Evaluation uses model-written questions whose gold answers are checked by code. Retrieval places the correct passage in the top 12 for 98.9% of a 188-question holdout set (measured on 30 November 2026). The helpful-answer rate on the core suite rose from 81.5% to 95.4% after fixes; on the held-out suite, which was not used for tuning, it is 79.1%, and no suite has a wrong answer after the fixes. 97.9% of the lecture tutor's citations fall on the gold page, with no fabricated answers. Load tests on a copy of the production environment, using a simulated model provider, show that an 8-vCPU, 32 GB machine serves 1,000 concurrent users with a 95th-percentile chat latency of 6.2 s. Real-user experience has not been measured; a System Usability Scale study is prepared as future work.

**Keywords:** academic assistant, RAG, citation verification, LangGraph, knowledge governance, SLA, e-learning.

---
document_id: "DOC-ADR-019"
version: "1.0.0"
status: "approved"
owner: "Architecture Lead"
last_updated: "2026-12-24"
decision_status: "accepted"
---

# ADR-019: RAG v2 và các trợ lý chuyên việc

Ghi lại cách làm hiện tại. Bổ sung [ADR-005](ADR-005_HYBRID_RETRIEVAL.md) và sửa một phần [ADR-006](ADR-006_CONTROLLED_LANGGRAPH_WORKFLOW.md).

## Quyết định

- Câu hỏi về quy định đi qua một đường cố định: hiểu câu hỏi, tìm bằng từ khóa và vector, xếp hạng, viết câu trả lời theo từng ý có số nguồn, rồi kiểm lại từng ý với đoạn nguồn. Ý không có nguồn bị bỏ. Không còn ý nào thì trợ lý nói là chưa tìm thấy.
- Câu hỏi ngoài phạm vi, thiếu thông tin hoặc cố đổi hướng trợ lý được mã xác định xử lý trước khi gọi mô hình.
- Trợ lý chuyên việc (thời khóa biểu, thủ tục, tóm tắt hồ sơ cho cán bộ, tổng quan nguồn tri thức, giải thích thay đổi quy định) có danh sách công cụ riêng, đọc trong quyền của người hỏi và **chỉ đề xuất**. Ghi dữ liệu luôn cần người bấm xác nhận.
- Mô hình chạy ở nhà cung cấp bên ngoài, qua một cổng riêng giữ khóa, giới hạn độ dài, thời gian chờ và số tiền mỗi ngày. Mô hình nhúng và xếp hạng chạy trên máy của hệ thống.

## Hệ quả

- Mỗi câu hỏi tốn 4 đến 5 lượt gọi mô hình, đổi lấy việc mọi ý đều có nguồn.
- Đổi bất cứ khâu nào phải đo lại trên bộ câu hỏi có đáp án kiểm bằng mã (`evals/`) và do chủ dự án duyệt.
- Nội dung câu hỏi rời máy chủ. Trang Quyền riêng tư nói rõ điều này; bộ lọc chặn thư điện tử, số điện thoại và mã sinh viên.

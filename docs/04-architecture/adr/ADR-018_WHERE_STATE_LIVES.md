---
document_id: "DOC-ADR-018"
version: "1.0.0"
status: "approved"
owner: "Architecture Lead"
last_updated: "2026-12-24"
decision_status: "accepted"
---

# ADR-018: Dữ liệu nằm ở đâu, và đường ra

Ghi lại cách làm hiện tại. Sửa một phần [ADR-004](ADR-004_POSTGRES_PGVECTOR_REDIS_ROLES.md) và [ADR-011](ADR-011_SCOPED_CACHE_ASIDE.md).

## Quyết định

| Dữ liệu | Nơi | Vì sao |
|---|---|---|
| Kho tri thức, bản phát hành, học liệu, lớp học phần của học liệu | PostgreSQL 17 + pgvector | quan hệ nhiều, ràng buộc bằng lược đồ, có tìm theo vector |
| Hội thoại | SQLite `conversations` | ghi theo từng người, không nối với bảng khác |
| Hồ sơ, đặt phòng, đào tạo, đăng ký, thông báo, nhật ký thao tác | SQLite `campus-ops` | một giao dịch gồm cả việc và dòng nhật ký của nó |
| Đồng ý, thu hồi phiên, bộ nhớ trợ lý, khóa chống gửi trùng, xem trước hành động, cờ tính năng, nhật ký đăng nhập, biên nhận câu trả lời | mỗi loại một tệp SQLite | tách rủi ro: một tệp hỏng không kéo theo loại khác |
| Tệp gốc | ổ đĩa, tên là mã băm | đối chiếu được |
| Chỉ mục truy hồi | tệp trên ổ đĩa, dựng lại được | nạp vào bộ nhớ từng tiến trình |
| Bộ nhớ đệm | trong từng tiến trình API | hai tiến trình trên một máy, sai lệch vài giây chấp nhận được |

Không có Redis. Giới hạn tần suất dùng chung nằm trong PostgreSQL.

## Hệ quả

- Mọi tiến trình phải ở cùng một máy: SQLite không dùng qua mạng.
- Mỗi tệp SQLite có một người ghi tại một thời điểm. Chế độ WAL, giao dịch ngắn và 503 có `Retry-After` khi bận.
- Một thao tác chạm cả PostgreSQL và SQLite không có giao dịch chung. Thứ tự ghi, khóa chống gửi trùng và việc đối chiếu định kỳ thay cho nó.
- Bản sao lưu chép SQLite trước, PostgreSQL sau, tệp sau cùng: chỗ trỏ không bao giờ mới hơn chỗ được trỏ.

## Đường ra

Khi cần máy thứ hai, chuyển `campus-ops` sang PostgreSQL trước tiên, vì đó là nơi nhiều người cùng ghi. Các kho đều đứng sau một cổng trong `ports/`, nên phần nghiệp vụ không đổi.

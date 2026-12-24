---
document_id: "DOC-ADR-020"
version: "1.0.0"
status: "approved"
owner: "Architecture Lead"
last_updated: "2026-12-24"
decision_status: "accepted"
---

# ADR-020: Việc nền: một leader trong API và một worker đọc tài liệu

Ghi lại cách làm hiện tại. Thay [ADR-008](ADR-008_TRANSACTIONAL_OUTBOX_AND_SQS.md) và sửa một phần [ADR-001](ADR-001_MODULAR_MONOLITH.md).

## Quyết định

- Việc nhẹ, chạy theo giờ (nhắc lịch, thông báo hẹn giờ, đồng bộ, xóa dữ liệu hết hạn, đo chất lượng) chạy trong tiến trình API nào giữ khóa `pg_try_advisory_lock`. Tiến trình đó chết thì khóa nhả và tiến trình khác nhận.
- Việc nặng (đọc PDF, OCR, dựng chỉ mục) ở `campus247-worker`, có trần bộ nhớ riêng. Mỗi tệp được đọc trong một tiến trình con có giới hạn bộ nhớ và thời gian: tệp hỏng chỉ làm hỏng chính nó.
- Hàng đợi là bảng trong PostgreSQL. Không dùng dịch vụ hàng đợi.

## Hệ quả

- Không thêm dịch vụ nào phải trông coi.
- Một việc có thể chạy lại sau khi leader đổi. Vì vậy mỗi việc phải chạy lại được mà không sinh bản ghi thừa.
- `services/worker/.../outbox`, `.../events`, `.../ingestion` và thư mục `workers/` là khung của thiết kế cũ. Chỉ có test dùng chúng.

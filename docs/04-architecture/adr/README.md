---
document_id: "DOC-ADR-000"
version: "1.2.0"
status: "approved"
owner: "Architecture Lead"
approvers: ["Product Owner", "Security Lead", "Platform Lead"]
last_updated: "2026-12-24"
---

# Architecture Decision Record index

## 1. Usage contract

Mỗi ADR ghi một quyết định có chi phí thay đổi cao. `document status` quản lý artifact; `decision_status` trong từng ADR quản lý quyết định. ADR-001 đến ADR-016 được phê duyệt ngày 22/09/2026 cho thiết kế ban đầu. Ngày 24/12/2026 bảng dưới được sửa theo hệ thống đang chạy và thêm ADR-017 đến ADR-020.

Agent **MUST NOT**:

- tự đổi status;
- chọn phương án bị từ chối;
- dùng ADR `proposed` làm lý do mở rộng task;
- sửa ADR để khớp code đã viết;
- silently supersede quyết định.

Khi ADR mới thay ADR cũ, ADR cũ chuyển `superseded`, ghi ID thay thế và vẫn được giữ để audit.

## 2. Registry

| ADR | Decision | Current state |
|---|---|---|
| `ADR-001` | Modular monolith, ba runtime deployable | Accepted, sửa một phần bởi `ADR-020` |
| `ADR-002` | Amazon ECS/Fargate, không Kubernetes V1 | Superseded bởi `ADR-017` |
| `ADR-003` | Next.js web và FastAPI application API | Accepted |
| `ADR-004` | PostgreSQL + pgvector là truth; Redis ephemeral | Accepted, sửa một phần bởi `ADR-018` |
| `ADR-005` | Hybrid lexical/vector retrieval + rerank | Accepted |
| `ADR-006` | Controlled LangGraph workflow | Accepted, sửa một phần bởi `ADR-019` |
| `ADR-007` | Provider-neutral LLM gateway, DeepSeek first | Accepted |
| `ADR-008` | SQS at-least-once + transactional outbox | Superseded bởi `ADR-020` |
| `ADR-009` | Ports/adapters cho integration và simulation | Accepted |
| `ADR-010` | REST/JSON + SSE; không WebSocket baseline | Accepted |
| `ADR-011` | Cache-aside có scope; cấm shared personal cache | Accepted, sửa một phần bởi `ADR-018` |
| `ADR-012` | Single-region Multi-AZ, backup/restore DR | Superseded bởi `ADR-017` |
| `ADR-013` | Single institution; không multi-tenancy V1 | Accepted |
| `ADR-014` | AWS CDK TypeScript cho IaC | Superseded bởi `ADR-017` |
| `ADR-015` | Internal identity contract; mock → Entra OIDC | Accepted; đăng nhập OIDC có sẵn, đang tắt |
| `ADR-016` | Preview/confirmation/idempotency cho mọi write | Accepted |
| [`ADR-017`](ADR-017_ONE_GCP_VM.md) | Một máy ảo trên Google Cloud | Accepted, đang chạy |
| [`ADR-018`](ADR-018_WHERE_STATE_LIVES.md) | PostgreSQL cho tri thức và học liệu, SQLite cho phần còn lại | Accepted, đang chạy |
| [`ADR-019`](ADR-019_RAG_V2_AND_AGENTS.md) | RAG v2 và trợ lý chuyên việc chỉ đề xuất | Accepted, đang chạy |
| [`ADR-020`](ADR-020_BACKGROUND_JOBS.md) | Việc nền: leader trong API, worker đọc tài liệu | Accepted, đang chạy |

## 3. Approval rule

Trước khi chấp nhận một ADR, reviewer **MUST**:

1. kiểm tra alignment với `DEC-*`, requirement và security/privacy controls;
2. đánh giá ít nhất các alternative đã ghi;
3. xác nhận operational owner và acceptance evidence;
4. tạo/update task/contract downstream;
5. ghi ngày và role phê duyệt qua document control.

Nếu một ADR phụ thuộc `OQ-*` chưa đóng, có thể chấp nhận cho synthetic implementation nhưng **MUST** ghi production gate rõ; không được xóa gate.


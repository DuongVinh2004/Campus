"""Which cases and which automated tests answer for each requirement of docs/01-product/requirements.yaml (125 rows).

requirement | patterns of case ids (";" between them) | automated test files | what is still open, in Vietnamese
A requirement whose cases cannot decide it says so in the last column; an empty column means the cases decide it.
"""
from __future__ import annotations

TABLE = """
REQ-F-GOV-001 | LUUY-.* |  | Trang đăng nhập, Dịch vụ, Hồ sơ, Phòng, Lịch, Đăng ký có câu báo; trang trò chuyện và phần còn lại không có (xem sổ lỗi)
REQ-F-GOV-002 | LICH-NV-015;RIENGTU-NV-001;TROLY-NV-1\\d\\d |  |
REQ-F-AUTH-001 | AUTH-NV-00[1-26-7];KN-AUTH-.* | tests/integration/test_local_login_probing.py |
REQ-F-AUTH-002 | AUTH-NV-00[45];AUTH-NV-010;.*-GIAOTHUC-.* | tests/api/test_identity_boundary.py |
REQ-F-AUTH-003 | AUTH-NV-00[39] | tests/api/test_logout.py;tests/api/test_session_revocation.py |
REQ-F-AUTH-004 | AUTH-NV-005 | tests/unit/test_environments.py | Trên bản deploy mới kiểm từ phía khách
REQ-F-CHAT-001 | TROLY-NV-01[1-3];TROLY-NV-02[34];KN-CHAT-HISTORY-.* | tests/integration/test_conversation_schema.py |
REQ-F-CHAT-002 | TROLY-NV-00[12];HOIDAP-.* | tests/api/test_chat_sse.py |
REQ-F-CHAT-003 | TROLY-NV-00[45] | tests/api/test_citation_source.py;tests/contract/test_rag_v2_citations.py |
REQ-F-CHAT-004 | TROLY-NV-00[6-9];TROLY-NV-010 | tests/api/test_object_concealment.py |
REQ-F-CHAT-005 | HOIDAP-.* | tests/rag_v2 | Phát lại câu trả lời thật đã ghi của mô hình; không gọi mô hình mới
REQ-F-CHAT-006 | HOIDAP-.* | tests/rag_v2 | Như trên
REQ-F-CHAT-007 | TROLY-NV-02[6-9];TROLY-NV-030;KN-F3-.* | tests/api/test_answer_feedback.py |
REQ-F-RAG-001 | TROLY-NV-005;HOIDAP-.* | tests/knowledge_platform/test_version_rules_postgres.py;tests/knowledge_platform/test_effective_release_postgres.py |
REQ-F-RAG-002 | HOIDAP-.* | tests/integration/test_retrieval.py;tests/knowledge_platform/test_lexical_bm25.py |
REQ-F-RAG-003 | TROLY-NV-004;TROLY-NV-031;HOIDAP-.* | tests/rag_v2 |
REQ-F-RAG-004 | TROLY-NV-00[57] | tests/contract/test_rag_v2_citations.py |
REQ-F-RAG-005 | HOIDAP-.* | tests/knowledge_platform/test_edition_decisions.py;tests/knowledge_platform/test_version_resolver.py |
REQ-F-SCHEDULE-001 | LICH-NV-00[45];TROLY-NV-039;KN-OPS-SCHEDULE-.* | tests/api/test_schedule_me.py |
REQ-F-SCHEDULE-002 | TROLY-NV-1\\d\\d;LICH-NV-01[0-9] | tests/unit/schedule |
REQ-F-SCHEDULE-003 | LICH-NV-01[0-2];TROLY-NV-1\\d\\d | tests/unit/schedule |
REQ-F-SCHEDULE-004 |  | tests/knowledge_platform/test_schedule_transport.py;tests/unit/schedule | Không dựng lại sự cố kho lịch trong vòng này
REQ-F-TICKET-001 | HOSO-NV-00[5-9];HOSO-NV-010;HOSO-DULIEU-.* | tests/unit/ticket |
REQ-F-TICKET-002 | HOSO-NV-010;HOSO-QUYEN-.*;THUTUC-NV-014 | tests/unit/ticket |
REQ-F-TICKET-003 | THUTUC-NV-001;THUTUC-NV-004 | tests/unit/actions |
REQ-F-TICKET-004 | THUTUC-NV-01[56] | tests/security/test_action_confirmation.py |
REQ-F-TICKET-005 | HOSO-NV-00[1-4];HOSO-NV-038;KN-F2-.* | tests/api/test_ticket_write.py |
REQ-F-TICKET-006 | HOSO-NV-01[1-4] | tests/api/test_ticket_queries.py |
REQ-F-TICKET-007 | HOSO-NV-019;HOSO-NV-02[0-9] | tests/unit/ticket |
REQ-F-TICKET-008 | HOSO-NV-00[2-4];HOSO-NV-038;HOSO-NV-046;THUTUC-NV-002 | tests/integration/test_sqlite_multiprocess.py |
REQ-F-DOC-001 | KN-PROCEDURES-.*;THUTUC-NV-014 | tests/procedures |
REQ-F-DOC-002 | KN-PROCEDURES-.* | tests/api/test_document_request.py |
REQ-F-DOC-003 | THUTUC-NV-0.* | tests/procedures;tests/unit/document_request |
REQ-F-DOC-004 | THUTUC-NV-001;HOSO-NV-023 | tests/unit/document_request |
REQ-F-ROOM-001 | PHONG-NV-02[1-3];KN-OPS-ROOMS-.* | tests/api/test_rooms.py |
REQ-F-ROOM-002 | PHONG-NV-011;PHONG-QUYEN-.* | tests/api/test_rooms.py |
REQ-F-ROOM-003 | PHONG-NV-006;PHONG-NV-010 | tests/integration/test_booking_concurrency.py |
REQ-F-ROOM-004 | PHONG-NV-001;PHONG-NV-00[34] | tests/api/test_rooms.py |
REQ-F-ROOM-005 | PHONG-NV-00[12];PHONG-NV-010 | tests/integration/test_booking_concurrency.py |
REQ-F-ROOM-006 | PHONG-NV-00[6-9];PHONG-NV-010;DAOTAO-NV-021 | tests/integration/test_booking_concurrency.py |
REQ-F-ROOM-007 | PHONG-NV-01[67];PHONG-NV-024 | tests/api/test_rooms.py |
REQ-F-ROOM-008 | PHONG-NV-00[45] | tests/api/test_rooms.py |
REQ-F-HITL-001 | HOIDAP-.* | tests/unit/handover;tests/test_safety_rules.py |
REQ-F-HITL-002 | KN-F2-.* | tests/unit/handover;tests/api/test_handover_queue.py |
REQ-F-HITL-003 |  | tests/unit/handover |
REQ-F-HITL-004 | KN-F2-T.* | tests/unit/handover |
REQ-F-HITL-005 |  | tests/test_safety_rules.py;tests/unit/policy |
REQ-F-HITL-006 |  | tests/test_safety_rules.py |
REQ-F-HITL-007 |  | tests/test_safety_rules.py;tests/rag_v2 |
REQ-F-HITL-008 |  | tests/test_safety_rules.py | Danh bạ khẩn cấp do nhà trường duyệt, không xác minh được từ mã
REQ-F-HITL-009 |  | tests/unit/handover;tests/chaos |
REQ-F-STAFF-001 | HOSO-NV-014;HOSO-NV-015;HOSO-NV-034;HOSO-NV-047 | tests/api/test_handover_queue.py |
REQ-F-STAFF-002 | HOSO-NV-01[67];HOSO-NV-037 | tests/campus_ops |
REQ-F-STAFF-003 | HOSO-NV-01[89];TROLY-NV-009 | tests/api/test_handover_queue.py |
REQ-F-STAFF-004 | HOSO-NV-02[0-3];HOSO-NV-046 | tests/campus_ops |
REQ-F-STAFF-005 | HOSO-NV-1\\d\\d | tests/campus_ops |
REQ-F-STAFF-006 | QUANTRI-NV-008;KN-OPS-ADMIN-.* | tests/integration/test_controlled_write_audit.py | 5 hồ sơ mẫu tạo ngày 13/11 không có bản ghi gửi, vì nạp trước khi có nhật ký
REQ-F-STAFF-007 | HOSO-NV-03[0-2] | tests/campus_ops |
REQ-F-KNOW-001 | TRITHUC-.*;KN-KNOWLEDGE-ADMIN-.* | tests/security/test_ssrf_and_links.py;tests/knowledge_platform/test_intake.py | Luồng ghi đi qua test tự động, không ghi vào kho đang dùng
REQ-F-KNOW-002 | HOCLIEU-NV-019;HOSO-NV-042 | tests/knowledge_platform/test_upload_scan.py;tests/knowledge_platform/test_upload_scan_audit_postgres.py |
REQ-F-KNOW-003 | KN-KNOWLEDGE-ADMIN-.* | tests/knowledge_platform/test_intake.py |
REQ-F-KNOW-004 | TRANG-.*knowledge.* | tests/knowledge_platform/test_reading_notes.py |
REQ-F-KNOW-005 |  | tests/knowledge_platform/test_draft_postgres.py;tests/knowledge_platform/test_submit_idempotency.py |
REQ-F-KNOW-006 | KN-KNOWLEDGE-ADMIN-.* | tests/knowledge_platform/test_reject_own_document.py;tests/knowledge_platform/test_sole_approver_postgres.py |
REQ-F-KNOW-007 |  | tests/knowledge_platform/test_effective_release_postgres.py |
REQ-F-KNOW-008 |  | tests/knowledge_platform/test_edition_release_postgres.py;tests/knowledge_platform/test_version_rules_postgres.py |
REQ-F-KNOW-009 | HOIDAP-.* | tests/knowledge_platform/test_version_rules_postgres.py |
REQ-F-KNOW-010 |  | tests/knowledge_platform/test_version_rules_postgres.py |
REQ-F-OPS-001 | KN-OPS-ADMIN-.* | tests/api/test_admin_ops.py |
REQ-F-OPS-002 |  | tests/unit/operations |
REQ-F-OPS-003 | KN-OPS-ADMIN-.* | tests/api/test_daily_usage.py |
REQ-F-OPS-004 | KN-OPS-ADMIN-.* | tests/operations/test_alert_delivery.py |
REQ-F-OPS-005 | QUANTRI-NV-01[6-9];QUANTRI-NV-020 | tests/features | 8 công tắc không có tác dụng (xem sổ lỗi)
REQ-F-PRIV-001 | KN-PRIVACY-.* | tests/api/test_privacy_notice_consent.py |
REQ-F-PRIV-002 | RIENGTU-NV-01[2-4] | tests/integration/test_durable_consent_storage.py |
REQ-F-PRIV-003 | RIENGTU-NV-00[1-3];RIENGTU-NV-01[01] | tests/api/test_privacy_requests.py |
REQ-F-PRIV-004 | RIENGTU-NV-00[4-9] | tests/api/test_privacy_authorization.py |
REQ-NF-REL-001 |  | tests/operations/test_watchdog.py | Chưa đo được: cần theo dõi một tháng trên bản chạy thật
REQ-NF-REL-002 |  | tests/operations/test_backup_status.py | Không diễn tập lại trong vòng này; số đo gần nhất ở AUDIT_REPORT_20261224.md
REQ-NF-REL-003 |  | tests/operations/test_rehearse_restore.py | Như trên
REQ-NF-REL-004 | HOSO-NV-042 | tests/chaos;tests/api/test_health_dependency_bounds.py |
REQ-NF-REL-005 |  | tests/operations/test_backup_status.py;tests/operations/test_offsite.py | Như trên
REQ-NF-PERF-001 |  |  | Chưa đo với mô hình thật trong vòng này (tốn phí)
REQ-NF-PERF-002 | TROLY-NV-043;TRIENKHAI-UAT-.* | tests/performance |
REQ-NF-PERF-003 | KN-F2-.* | tests/performance/test_service_load.py |
REQ-NF-PERF-004 | KN-F2-.* |  |
REQ-NF-SCALE-001 |  | tests/load | Không tạo tải lên bản deploy trong vòng này; số đo gần nhất ngày 23/12
REQ-NF-SCALE-002 |  | tests/load | Như trên
REQ-NF-SCALE-003 |  | tests/performance/test_retrieval_benchmark.py | Như trên
REQ-NF-SEC-001 | TRIENKHAI-UAT-.* |  |
REQ-NF-SEC-002 |  | tests/operations/test_rotate_identity.py | Mã hóa ổ đĩa là thiết lập của nhà cung cấp máy chủ, không kiểm từ ngoài được
REQ-NF-SEC-003 | .*-QUYEN-.* | tests/security/test_authorization_matrix.py;tests/unit/test_access_matrix.py | Phần đã đăng nhập trên bản deploy chưa chạy
REQ-NF-SEC-004 | RIENGTU-NV-015;TRIENKHAI-UAT-.* | tests/security/test_no_sensitive_egress.py |
REQ-NF-SEC-005 | QUANTRI-NV-008;QUANTRI-NV-009;QUANTRI-NV-024 | tests/integration/test_controlled_write_audit.py |
REQ-NF-SEC-006 | KN-AUTH-.* | tests/api/test_abuse_limits.py;tests/api/test_shared_rate_limiter.py |
REQ-NF-SEC-007 |  | tests/release |
REQ-NF-SEC-008 | .*-DULIEU-.*;HOCLIEU-NV-01[5-9];HOSO-NV-04[12];TROLY-NV-04[12] | tests/security |
REQ-NF-PRIV-001 | KN-DULIEU-.* | tests/unit/test_demo_semester.py |
REQ-NF-PRIV-002 |  | tests/security/test_no_sensitive_egress.py;tests/unit/llm |
REQ-NF-PRIV-003 |  | tests/integration/test_unified_storage_completion.py | Hội thoại quá hạn chưa tự xóa (đã ghi trong AUDIT_REPORT_20261224.md, mục 15)
REQ-NF-PRIV-004 | TRIENKHAI-UAT-.* | tests/unit/test_environments.py;tests/unit/test_settings.py |
REQ-NF-PRIV-005 |  | tests/security/test_no_sensitive_egress.py |
REQ-NF-A11Y-001 | TRANG-.* | tests/journeys | Tự đo tên điều khiển, tương phản, trùng id; chưa có trình đọc màn hình thật
REQ-NF-A11Y-002 | BAM-.* | tests/journeys |
REQ-NF-A11Y-003 | TRANG-.*;BAM-.* |  | Chưa có trình đọc màn hình thật
REQ-NF-A11Y-004 | TRANG-.*-dien-thoai |  | Đo ở bề ngang 375 px, tương đương phóng to khoảng 360 %
REQ-NF-OBS-001 | HETHONG-NV-008 | tests/api/test_errors_and_request_ids.py |
REQ-NF-OBS-002 |  | tests/unit/observability |
REQ-NF-OBS-003 |  | tests/contracts/test_asyncapi.py |
REQ-NF-OBS-004 |  | tests/operations/test_alert_delivery.py;tests/operations/test_watchdog.py |
REQ-NF-OBS-005 | TROLY-NV-031 | tests/unit/observability |
REQ-NF-MAINT-001 |  |  | Không còn áp dụng: chủ dự án bỏ quy trình theo tài liệu ngày 13/10 (AGENTS.md)
REQ-NF-MAINT-002 |  | tests/architecture/test_import_boundaries.py |
REQ-NF-MAINT-003 |  | tests/delivery |
REQ-NF-MAINT-004 |  | tests/integration/test_migration_0009.py;tests/integration/test_migration_bootstrap.py |
REQ-NF-PORT-001 |  | tests/operations/test_cloud_kit.py;tests/operations/test_runtime_profile.py |
REQ-NF-PORT-002 |  | tests/architecture/test_import_boundaries.py |
REQ-NF-PORT-003 |  | tests/api/test_oidc_login.py | Chưa nối SSO của trường, chỉ có test với nhà cung cấp giả
REQ-NF-DATA-001 | KN-DULIEU-.* | tests/unit/test_demo_semester.py;tests/operations/test_demo_seed.py |
REQ-NF-DATA-002 | TROLY-NV-005 | tests/integration/test_embedding_index_manifest.py |
REQ-NF-DATA-003 | LICH-NV-0(08|09|1[0-279]);KN-DULIEU-.* | tests/unit/schedule |
REQ-NF-DATA-004 |  | tests/knowledge_platform/test_incremental_index.py;tests/knowledge_platform/test_worker_restart_postgres.py |
REQ-NF-COST-001 |  | tests/knowledge_platform/test_model_accounting.py;tests/api/test_gateway_sidecar.py | Khi hết hạn mức chung, câu báo cho người hỏi chưa đúng (xem sổ lỗi)
REQ-NF-COST-002 |  | tests/operations/test_alert_delivery.py |
REQ-NF-COST-003 |  | tests/api/test_daily_usage.py |
"""


def rows() -> list[dict]:
    found = []
    for line in TABLE.strip().splitlines():
        # a pattern may hold "|" inside brackets, so the cells are cut at " | " only
        cells = [cell.strip() for cell in (line + " ").split(" |")]
        name, cases, tests, note = (cells + ["", "", ""])[:4]
        found.append({"id": name, "cases": [c for c in cases.split(";") if c], "tests": [t for t in tests.split(";") if t], "note": note})
    return found

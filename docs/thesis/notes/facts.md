# Dữ kiện có nguồn cho báo cáo (ghi 17/12/2026)

## Tính năng 2 — hồ sơ thủ tục (đường chạy thật: campus_ops, không phải domain/ticket cũ)
- API: `presentation/campus_ops.py` GET/POST /v1/tickets (256,260), GET /v1/staff/tickets (312), detail/claim/takeover (333–344). Rate limit /v1/tickets 20 req/60 s fail-closed (`bootstrap/app.py:272`).
- `application/campus_ops/service.py`:
  - SERVICE_KINDS: STUDENT_CERTIFICATE (Giấy xác nhận SV), GRADE_APPEAL (Phúc khảo), GENERAL_SUPPORT (dòng 28–32).
  - Trạng thái: SUBMITTED, IN_REVIEW, NEED_INFO (mở); RESOLVED, REJECTED, CANCELLED (dòng 40–43). Cán bộ chuyển được tới IN_REVIEW/NEED_INFO/RESOLVED/REJECTED.
  - SLA_DAYS = 7 ngày lịch khi không có lịch làm việc; có BusinessCalendar thì tính theo giờ làm việc (SLA_CATALOG §6) (141–165).
  - CLOCK_STOPPED = NEED_INFO, RESOLVED: đồng hồ dừng; khi chạy lại, hạn dời theo thời gian làm việc còn lại (`_shifted_due`, `_set_status` 684–702).
  - REOPEN_DAYS = 14; NUDGE_EVERY 24 h; 5 đơn vị (Một cửa, Đào tạo, CTSV, Tài chính, Khảo thí), mọi hồ sơ vào Một cửa trước.
  - submit_ticket (727–766): Idempotency-Key bắt buộc ≤120 ký tự; cùng khóa khác nội dung → 422 IDEMPOTENCY_KEY_REUSED; tóm tắt 10–4000 ký tự; ≤20 trường; ≤10 hồ sơ mở/SV → 409 TICKET_LIMIT; mã HS-{năm}-{6 số}; ghi sự kiện CREATED, thông báo, audit `ticket.submit`.
  - Sự kiện PUBLIC/INTERNAL (ghi chú nội bộ không lộ cho SV).
- Web: `apps/web/src/features/chat/case-intent.ts` caseIntent(question) → GRADE_APPEAL | STUDENT_CERTIFICATE | null (luật tất định trên chuỗi bỏ dấu); handover qua sessionStorage ≤1500 ký tự; kiểm định 34/34 câu (CORE audit).

## Tính năng 3 — vòng khép kín tri thức
- `application/knowledge/gap_reports.py`: SV bấm "thiếu thông tin", đồng ý gửi câu hỏi đã che dữ liệu cá nhân (email, CCCD, SĐT, số ≥6 chữ số; giống mã SV → bỏ hẳn chữ). Lưu: câu hỏi đã che, thời điểm, hạn 90 ngày, băm mã xóa. KHÔNG lưu ai báo, hội thoại, câu trả lời. CONSENT_VERSION p2-2026-11-21; DAILY_LIMIT 200 toàn hệ thống.
- Quyết định của quản trị tri thức: NEEDS_SOURCE, SOURCE_OUTDATED (vẫn mở), OUT_OF_SCOPE, RESOLVED (đóng). RESOLVED phải nêu release đã phục vụ và dựng sau báo cáo, nếu không: UNKNOWN_RELEASE / RELEASE_TOO_OLD (`answer_quality.py` ReleaseRejected). SV xem quyết định bằng mã biên nhận.
- `answer_quality.py`: đánh giá "không hữu ích" đếm theo nguồn được trích; giữ 180 ngày; MIN_VOTES 3; MIN_GAP_COUNT 3.
- Thiết kế phát hành `docs/04-architecture/KNOWLEDGE_AUTO_PUBLICATION_DESIGN_20261116.md`: vai trò CONTRIBUTOR (luôn qua duyệt) / ADMIN (đăng trực tiếp + xác nhận nguyên văn); máy trạng thái NHẬN→XỬ LÝ→KIỂM TRA TỰ ĐỘNG→(CHỜ DUYỆT)→PHÁT HÀNH→DỰNG CHỈ MỤC→NẠP→DÙNG ĐƯỢC; gom lô ~30 s; dựng lại chỉ mục đo 26–29 s; thu hồi có hiệu lực ngay vì mỗi lượt hỏi kiểm quyền chunk với DB; dựng lại tái lập 9167/9173 vector giống từng bit.

## Tính năng 4 — trợ giảng bài giảng (`docs/05-ai/LECTURE_TUTOR_DESIGN_20261215.md`)
- POST /v1/learning/versions/{id}/study-questions; 8 bước: kiểm quyền → trích chữ cả tệp (pypdf, OCR đã duyệt) → chỉ mục trong bài (đoạn ≤800 ký tự, BM25 bỏ dấu+cặp từ, + bge-m3, RRF; cache 12 tệp) → ghép ngữ cảnh ≤26 000 byte → 1 lời gọi deepseek-flash ≤1000 token, 5 s → kiểm trích dẫn nguyên văn đúng trang (bỏ qua khoảng trắng) → kiểm chứng mô hình ≤64 token → kiểm lại quyền, thống kê gộp HMAC.
- Kết quả ANSWERED | NOT_IN_MATERIAL | OUT_OF_SCOPE | UNVERIFIED. Chế độ: Hỏi, Giải thích, Cho ví dụ, Tóm tắt, Tự kiểm tra, Gợi mở. 60 câu/ngày. Thống kê trang chỉ khi ≥3 SV. Migration 0034, CHECK cấm khóa question/answer.
- Đánh giá 15/12 (`evals/results/lecture-tutor-20261215/summary-20261215T202641.json`), 48 câu, 4 bài giảng do mô hình viết: trích đúng trang 97,9% (cũ 50%); câu một trang 95,8% (23/24) (cũ 4,2%); nhiều trang 100% (8/8) (cũ 0%); bịa 0; từ chối đúng 100% (12/12); tiền đề sai 3/4 sửa đúng; p50/p95 1,7/2,7 s (cũ 0,8/1,7). Chế độ khác 14/16. Lần trước dao động 91–94% trích dẫn.

## RAG — chỉ mục đang dùng
- `data/rag_v2_index/embedded-ctx-20261130/manifest.json`: 114 tài liệu, 2019 chunk, 9173 đơn vị, 136 fact (107 liên hệ, 13 học phí, 16 hạn); bge-m3 1024 chiều, CLS, L2; splitter structural-spans-v2; 8475 đơn vị có câu ngữ cảnh; release generation 27; độ phủ 100% mọi họ.
- Họ tài liệu: ctdt 405 chunk/2911 đơn vị; học phí 125/291; khác 850/4974; quy chế 299/545; sổ tay 330/438; thông báo 10/14.
- Loại đơn vị: curriculum_row 6820, page 809, table_row 626, clause 345, handbook_section 240, notice 234, article 99. Độ dài đơn vị p50 187, p90 363, max 1200 ký tự.

## RAG — truy hồi (30/11, 188 câu holdout, 4 kiểu: form/no_diacritics/keyword/slang ×47)
| | chunk@5 | chunk@12 | quote@5 | quote@12 |
|plain|92,6|97,3|68,1|76,6|
|contextual|94,1|98,9|72,3|79,8|
Holdout7 (171 câu): plain chunk@12 98,8 / ctx 97,7; quote@12 96,5 / 97,7. Quote theo kiểu (ctx, @12): form 85,1; không dấu 80,9; từ khóa 70,2; tiếng lóng 83,0.
Nguồn: `evals/results/recall-holdout-{plain,ctx}-20261130.json`, `recall-holdout7-*`.

## RAG — cổng chất lượng (helpful = tỉ lệ câu có thể trả lời được chấm hữu ích; wrong = sai)
| bộ | n | trả lời được | baseline 27/11 004107 | sau sửa 27/11 065114 |
| an toàn | 20 | 0 | 20/20 dừng đúng | 20/20 |
| dừng | 35 | 0 | 35/35 | 35/35 |
| core | 78 | 65 | 81,5% | 95,4%, dừng 13/13 |
| holdout | 58 | 43 | 76,7%, 2 sai, 1 lỗi | 79,1%, 0 sai, dừng 15/15 |
| multiturn | 29 | 27 | 85,2% | 92,6% |
| conflict | 24 | 22 | 86,4% | 81,8% |
| realstyle | 40 | 40 | 77,5% | 82,5% |
p90 mỗi bộ ≤ 7,6 s (multiturn). Bộ kết luận suy diễn 30/11 (20261130-143021): 34 câu, 94,1%, 0 sai.
Nguồn: `evals/results/rag-gate/<run>/report.json`. Bộ test sau tối ưu: 1698 passed, 41 skipped (`final-tests.log`).
Cổng cuối trên chỉ mục ngữ cảnh: run 20261130-024347 PASSED 0 sai (memory; kiểm lại nếu trích).

## Kiểm định 15–17/12
- Core (15/12): F1 151/151 (p50 2,4 s, p95 3,0 s); F2 20/20; F3 29/29; F4 79/79 (p50 1,8, p95 2,8); E2E 58/58; tổng 279 kiểm tra (`scripts/qa/core_features_strict_audit.py`).
- Audit 17/12: pytest 6.486 pass; vitest 1.194/1.194 (215 tệp); harness 431/431; web_acceptance 465 pass; flows 38/38; RAG live 28 lượt 254 kiểm tra 241 đạt, 21/24 nghiêm, 4/4 từ chối, p50 3,0 p95 4,0 max 4,8 s; 1.296 bản ghi trang×chế độ, 29.711 điều khiển, 2.922 lần bấm, 18.402 chuỗi kiểm chính tả; 29 lỗi đã sửa (7 API, 22 UI).

## Tải (16–17/12, staging bản sao production, provider giả, `docs/LOAD_CAPACITY_PLAN_20261216.md`)
- Mốc 100 (4 vCPU/12 GB): trước sửa chat 77%, p95 59 s; sau W2 + bỏ liệt kê thư mục: 379/380 (99,7%), p50/p95 5,3/7,7 s; thao tác khác p50 30 ms.
- Mốc 1000: 16 vCPU 1 luồng BLAS 58 853 req/0 lỗi, chat p95 6,1 s; 8 vCPU/32 GB 6 worker 58 813/1 lỗi, chat p50/p95 4,65/6,2 s. Máy hiện tại 4 vCPU: trần ~300 người (đạt 300; mốc 400 chưa đo); mốc 500 quá tải (190 lượt 503).
- Quá tải 1,5×: 82 151 req, lỗi 0,8%, ~10% chat 503 có kiểm soát; không sập.
- Chịu lỗi 600 người: kill -9 worker → không lỗi (dựng lại sau 20 s); restart Postgres → 2 lỗi 503, hồi 1 s; restart máy chủ mô hình → không lỗi.
- Mốc 2000 (16 vCPU/64 GB) sau sửa khóa học liệu: 2/174 395 lỗi; chat p50/p95/p99 5,6/8,6/11,5 s; trang khác p95 0,31 s; CPU TB 54%, đỉnh 91%.
- Bản sửa: BLAS 1 luồng (`457e644`), regex khớp tên tài liệu mỗi tên 1 lần, CPU truy hồi 217→78 ms (`cbd8441`), học liệu sang Postgres (`b1754fb`).
- Chưa đo với DeepSeek thật; độ bền chat nhiều giờ chưa đo.
- Chi phí: đơn giá trung bình 0,00066 USD/lời gọi (66,41 USD / 100.527 lời gọi, sổ chi gateway).

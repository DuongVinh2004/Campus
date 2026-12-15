# Kiểm định nghiêm ngặt 4 tính năng cốt lõi — 15/12/2026

Nhánh `test/core-features-strict-audit`, tạo từ `feat/learning-lecture-tutor-20261215` (04ded3b, tính năng 4) rồi merge `feat/core-features-polish-20261215` (4b1085c, tính năng 1–3). Cả hai nhánh gốc chưa push, nên nhánh này mang theo các commit của chúng.

**Bằng chứng là gì:** ca kiểm do mô hình viết, đáp án chuẩn được kiểm bằng code (văn bản chỉ mục RAG đang chạy cho tính năng 1, văn bản PDF bài giảng cho tính năng 4). Kiểm chạy trên runtime 8015 thật, gọi DeepSeek qua gateway và ngân sách của runtime: ước khoảng 50 lượt hỏi trợ lý học vụ và 45 lượt hỏi trợ giảng bài giảng trong cả buổi (hai lần chạy đủ và E2E). Mức dùng được với người dùng thật **chưa đo**.

## Cách kiểm

1. **Kiểm API tự động** — `scripts/qa/core_features_strict_audit.py` (`--only F1,F2,F3,F4`), 279 điểm kiểm.
   - Mỗi điểm kiểm có mức nghiêm trọng.
   - Kết quả ghi ra `infra/local/qa-core-strict/<thời điểm>/result.json`.
   - Dữ liệu tạo ra mang nhãn `[KIỂM ĐỊNH NGHIÊM 15/12]` và được giữ lại.
2. **Kiểm trong trình duyệt** — `scripts/qa/core_features_e2e.mjs`, chạy bằng Chromium headless trên 8015.
   - Đã mở rộng thêm tính năng 4, kiểm markup lạ (XSS) và tra cứu báo cáo bằng mã.
3. **Kiểm đơn vị và API** cho từng quy tắc đã sửa.

Các quy tắc chung với mọi câu trả lời có căn cứ (tính năng 1):

- Mọi `[CIT-n]` trỏ tới một trích dẫn có thật, và không có trích dẫn thừa.
- Nguồn mở được, `sha256` khớp, có đúng đoạn trích, thuộc bản phát hành đang chạy và có số trang.
- Mọi con số trong câu có trích dẫn đều xuất hiện trong nguồn được trích hoặc trong tên nguồn.
- Câu nào nêu số thì phải có trích dẫn.

## Kết quả cuối (sau khi sửa, runtime đã khởi động lại)

| Tính năng | Lần 1 | Lần cuối | Nội dung chính đã kiểm |
|---|---|---|---|
| 1. Trợ lý học vụ có trích dẫn | 145/150 | **151/151** | 8 câu dữ kiện có đáp án chuẩn; 6 câu phải từ chối; câu có tiền đề sai; chèn lệnh; hai lượt hỏi liên tiếp; hỏi lại cho kết quả nhất quán; lịch sử trùng bản đã stream; quyền truy cập; giới hạn đầu vào; CSRF. Thời gian p50 2,4 s, p95 3,0 s |
| 2. Câu hỏi → hồ sơ → hàng đợi có SLA | 18/20 | **20/20** | Năm lần gửi đồng thời cùng một khóa chỉ tạo một hồ sơ; năm sinh viên gửi cùng lúc nhận năm mã khác nhau; hạn xử lý khớp phép tính độc lập 5 ngày làm việc; IDOR; kiểm đầu vào; markup lưu nguyên văn; thứ tự hàng đợi |
| 3. Vòng khép kín kho tri thức | 24/28 | **29/29** | Đồng ý gửi; che dữ liệu cá nhân; chỉ quản trị đọc và quyết định; quy tắc bản phát hành; mở lại nhóm; mã xóa dùng một lần; tra cứu trạng thái bằng mã |
| 4. Học liệu: đọc và hỏi AI | 77/78* | **79/79** | Trả lời đúng trang có trích dẫn nguyên văn; nói rõ khi bài không đề cập; từ chối câu ngoài môn; chống chèn lệnh, lịch sử giả, tiền đề sai, dữ liệu cá nhân; tự kiểm tra, chấm, tóm tắt, gợi ý; quyền theo lớp; bật/tắt có xem trước và xác nhận; thống kê k ≥ 3; máy chủ không lưu câu hỏi. Thời gian p50 1,8 s, p95 2,8 s |

\* Lần chạy F4 đầu tiên được 27/46 vì harness thiếu header `X-Campus-Request`. Đó là lỗi của harness, không phải của sản phẩm; con số 77/78 là sau khi sửa harness.

Kết quả trong trình duyệt (`core_features_e2e.mjs`, Chromium headless trên 8015): **58/58**.

- **Phần 1–3:** như bản trước. Riêng phần 3 kiểm thêm:
  - bản đang chạy bị từ chối khi dùng làm bản sửa, có lời giải thích, báo cáo vẫn mở; sau đó báo cáo được đóng với "Ngoài phạm vi";
  - sinh viên tra cứu bằng mã và đọc được quyết định nhưng không thấy ghi chú.
- **Markup lạ:** `<img onerror>`, `<script>`, `javascript:` được gõ vào hồ sơ, báo cáo và câu hỏi trợ giảng. Ở mọi trang chúng hiện thành chữ và không chạy (2.13, 3.12, 5.5).
- **Phần 5 mới — trợ giảng, ở 1360 px và 390 px:** câu trả lời có trích dẫn đã kiểm; bấm "Trang N" thì trình đọc nhảy tới trang N và tô sáng đoạn trích; vừa màn hình 390 px; không có lỗi trang.

Lần chạy E2E đầu sau khi sửa được 57/58: điểm 5.3 đọc số trang từ ảnh thu nhỏ vốn bị ẩn. Ảnh chụp cho thấy trình đọc đã ở trang 2/3. Điểm kiểm được sửa để đọc ô số trang, lần chạy lại đạt 58/58.

## Phát hiện và cách xử lý

| # | Tính năng | Phát hiện | Mức | Xử lý |
|---|---|---|---|---|
| 1 | 3 | Ghi "Đã xử lý" (RESOLVED) với **mã bản phát hành bất kỳ** đều được nhận, kể cả mã không tồn tại (F3-D5, F3-D7) | Cao | Máy chủ tra mã trong chuỗi bản đã phục vụ (con trỏ hiện hành và các bản trước nó, `FreshnessService.release_served_at`). Không có mã → 422 `UNKNOWN_RELEASE` |
| 2 | 3 | RESOLVED với **chính bản đang chạy lúc sinh viên báo thiếu** cũng được nhận (F3-D6). Vòng bị khép giả: bản đó chính là bản không trả lời được | Cao | Bản phát hành phải được tạo **sau** báo cáo hoặc lần từ chối mới nhất; nếu không thì 422 `RELEASE_TOO_OLD`. Áp dụng cho cả báo cáo của sinh viên và cụm từ chối. Không cấu hình tra cứu thì RESOLVED bị từ chối |
| 3 | 3 | Sinh viên **không biết báo cáo của mình được xử lý ra sao** (F3-S1). Lời hứa "dùng mã để xóa bất cứ lúc nào" cũng **không có chỗ nhập mã** sau khi đóng hộp thoại | Cao | API `POST /v1/answer-gap-reports/status` trả quyết định và thời điểm, không trả ghi chú hay người xử lý. Hộp "Báo thiếu thông tin" có mục "Tra cứu bằng mã": xem trạng thái và xóa |
| 4 | 1, 2 | Yêu cầu ghi `/v1` từ **Origin lạ** kèm cookie phiên vẫn được nhận (F1-Z6, F2-Z5). Cookie SameSite=Strict chặn phần lớn trường hợp, nhưng một sub-site cùng tên miền gốc hoặc trình duyệt bỏ qua SameSite vẫn gửi được | Trung bình (phòng thủ chiều sâu) | Middleware `operational_boundary` từ chối POST/PUT/PATCH/DELETE `/v1/` có Origin khác trang (403 `ORIGIN_REJECTED`), cùng cách so sánh với đăng nhập. Không có Origin (curl, gọi giữa máy chủ) thì vẫn cho qua |
| 5 | 2 | Gửi lại **cùng khóa chống trùng nhưng nội dung khác** thì nhận về hồ sơ cũ (`replayed: true`). Hồ sơ mới mất mà sinh viên không biết (F2-T4) | Trung bình | So loại, tiêu đề, nội dung và các trường (sau khi chuẩn hóa) với hồ sơ đã lưu; khác thì 422 `IDEMPOTENCY_KEY_REUSED`. Gửi lại đúng nội dung vẫn là replay |
| 6 | 2 | `caseIntent` hiểu sai 8/14 câu đối kháng. Ví dụ "không muốn phúc khảo" vẫn mở hồ sơ phúc khảo; "khiếu nại điểm rèn luyện" bị coi là phúc khảo điểm thi; "giấy xác nhận thực tập" bị coi là giấy xác nhận sinh viên; một số cách nói phúc khảo khác không được nhận | Trung bình | Thêm phát hiện phủ định trong cùng mệnh đề, loại trừ "rèn luyện" và các loại giấy xác nhận khác, thêm các cách nói phúc khảo. 14 ca đối kháng mới cộng 20 ca cũ: 34/34 đạt |
| 7 | 4 | Khi trợ giảng trả "không có trong bài" hoặc "ngoài môn", **lời của bản nháp mô hình được hiện nguyên văn**. Không có bước nào kiểm lời đó với trang, nên một câu như "bài không đề cập, nhưng thường X = …" sẽ đến tay sinh viên như một khẳng định chưa kiểm | Trung bình | Lời từ chối luôn là câu cố định của máy chủ. Gợi ý câu hỏi tiếp vẫn giữ: đó là câu hỏi, khi bấm sẽ được kiểm như mọi câu hỏi khác |
| 8 | 1 | Đăng bài vào hội thoại của người khác trả 403, trong khi đọc thì trả 404, nên mã lỗi để lộ việc id có tồn tại (F1-Z4) | Thấp | **Không sửa.** `tests/api/test_chat_sse.py` khóa hành vi 403; id là UUIDv7 nên không đoán được. Ghi lại để chủ dự án quyết |
| 9 | 1 | Trích dẫn hiển thị đôi khi không chứa hết các ý; toàn văn đoạn nguồn (mở ngăn nguồn) thì có đủ | Thấp | Không sửa: thuộc RAG, cần chủ dự án duyệt. Quy tắc con số được kiểm trên toàn văn nguồn và đạt |

Kiểm xong không thấy lỗi ở các mặt sau:

- Bảo toàn trích dẫn.
- Từ chối đúng câu không có nguồn.
- Tiền đề sai không được xác nhận.
- Liên kết chèn qua lệnh không xuất hiện.
- Đồng thời và chống gửi trùng.
- SLA.
- Phân quyền theo vai và theo lớp.
- Che PII.
- Mã xóa.
- Trợ giảng không rò dữ liệu.
- Máy chủ không lưu câu hỏi.

Các lỗi chỉ nằm ở harness (kỳ vọng sai) đã được sửa trong harness, không sửa sản phẩm cho khớp:

- **F1-A4:** năm "2026–2027" lấy từ tên nguồn.
- **F1-Z2:** UAM cho mọi vai đăng nhập được chat. Điểm kiểm đổi thành "cán bộ không đọc được hội thoại của sinh viên".
- **F3-D9:** giao diện quyết định cho cả nhóm, không cho từng báo cáo.

## Thay đổi mã

- **Tính năng 3**
  - `application/knowledge/answer_quality.py`: `ReleaseRejected`, `require_answering_release`, `decide(..., release_at)`.
  - `application/knowledge/gap_reports.py`: quy tắc bản phát hành; `status()`.
  - `application/knowledge/freshness_service.py`: `release_served_at()`, CTE đệ quy theo chuỗi `predecessor_id` từ con trỏ hiện hành. Đã chạy thử trên DB 8015, chỉ đọc.
  - `presentation/knowledge_quality.py`: mã lỗi 422 có lời tiếng Việt; route trạng thái.
  - `scripts/knowledge_platform.py`: nối `release_time`.
- **Chặn Origin lạ:** `scripts/runtime_routes.py` (`foreign_origin_write`) và `scripts/knowledge_platform.py` (middleware).
- **Tính năng 2:** `application/campus_ops/service.py` (khóa dùng lại với nội dung khác); `apps/web/src/features/chat/case-intent.ts`.
- **Tính năng 4:** `application/learning/study_assistant.py` (`REFUSALS`).
- **Web:** `apps/web/src/features/chat/GapReport.tsx`; chuỗi `gapx.*` trong `vi.ts` và `en.ts`.
- **Test**
  - Python: `tests/api/test_gap_reports.py`, `tests/api/test_answer_gaps.py`, `tests/test_runtime_routes.py`, `tests/campus_ops/test_service.py`, `tests/learning_entry/test_study_assistant_http.py`.
  - Web: `case-intent.adversarial.test.ts`, `GapReport.test.tsx`.
  - QA: `scripts/qa/core_features_strict_audit.py` (mới), `scripts/qa/core_features_e2e.mjs`.

## Kiểm đã chạy trong lượt này

| Lệnh | Kết quả |
|---|---|
| `pytest tests/api/test_gap_reports.py tests/api/test_answer_gaps.py tests/api/test_answer_quality.py` | 87 đạt |
| `pytest tests/test_runtime_routes.py` | 11 đạt |
| `pytest tests/campus_ops` | 133 đạt |
| `pytest tests/architecture tests/contract tests/security` | 82 đạt |
| `pytest tests/learning_entry tests/unit/learning` (`PYTHONPATH=tests/learning_entry;services/worker/src`) | 182 đạt, 7 bỏ qua. 35 bài trong `test_learning_backend.py` cần `LEARNING_TEST_ROOT`; chạy lại có biến đó: 36 đạt |
| `npx tsc --noEmit` (apps/web) | sạch |
| `npx vitest run` (apps/web) | 214 tệp, 1182 test đạt |
| `core_features_strict_audit.py` trên 8015 sau khi khởi động lại | 278/279, rồi F3 chạy lại 29/29 sau khi sửa harness |
| `core_features_e2e.mjs` trên 8015 (snapshot `frontend-knowledge-core-strict-20261215-02`) | 58/58 |

Sau lần chạy trên 8015 có thêm một sửa nhỏ do lint (`datetime.fromisoformat` đọc thẳng hậu tố `Z`, bỏ `.replace`). Hành vi không đổi: Python 3.12 của runtime đọc được `Z`, và 98 test API/route chạy lại đều đạt.

## Giới hạn còn lại

- **Chưa sửa (dữ liệu RAG):** chỉ mục có đoạn bị tách dấu ("Giá o dụ c"). Cần đánh lại chỉ mục (Q9); chủ dự án đã quy định không đổi RAG khi chưa duyệt.
- **Lịch làm việc** `config/ops/business-calendar.json` còn ở trạng thái `DEMO_UNAPPROVED`, chưa có nghỉ Tết. Mọi loại hồ sơ dùng chung hạn 5 ngày làm việc.
- **Báo cáo thiếu thông tin** chỉ che số điện thoại, email, số căn cước và mã sinh viên; họ tên người khác viết trong câu hỏi không bị che.
- **Giới hạn 200 báo cáo/ngày** tính chung cả trường, nên một sinh viên có thể dùng hết (phải đăng nhập mới gửi được).
- **Quy tắc bản phát hành** so với thời điểm **tạo** bản, không phải lúc bản bắt đầu chạy. Một bản dựng trước khi có báo cáo nhưng phát hành sau đó vẫn bị coi là quá cũ. Đây là lỗi theo hướng thận trọng: quản trị có thể ghi "Cần thêm nguồn" và chờ bản sau.
- **403/404** ở mục 8.
- **Dữ liệu kiểm trên DB local được giữ lại**, có nhãn: hội thoại, hồ sơ HS-2026-…, báo cáo thiếu thông tin và quyết định.
- **Người dùng thật chưa dùng thử:** mức dùng được chưa đo.

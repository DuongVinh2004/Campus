# Biên bản kiểm định báo cáo ĐATN — 17/12/2026

> Bản 17–18/12/2026, giữ để tra lịch sử. Hiện trạng: [STATUS_20261228.md](STATUS_20261228.md).

Báo cáo được kiểm như một hội đồng chấm khó tính. Đợt này làm các lớp 1–7: số liệu và khẳng định kỹ thuật, tài liệu tham khảo, UML, hình thức PDF, văn phong, rủi ro đạo văn và đọc toàn bài theo góc nhìn hội đồng. Lớp 0 (thông tin hành chính) và lớp 8 (giảng viên hướng dẫn duyệt) thuộc về chủ đồ án.

Bằng chứng của từng kết luận: mã nguồn và dữ liệu trong repo, đọc trực tiếp trong đợt này. Gồm `rag_v2/`, `bootstrap/app.py`, `application/learning/study_assistant.py`, `evals/results/rag-gate/*/report.json`, `evals/results/recall-*`, `docs/LOAD_CAPACITY_PLAN_20261216.md`, `docs/08-quality/AUDIT_REPORT_20261217.md` và các commit được nêu. Văn bản pháp luật được tra trên web ngày 17/12/2026; nguồn ghi ở mục 5.

## 1. Kết quả sau sửa

| Kiểm tra | Kết quả |
|---|---|
| Số trang PDF (LibreOffice) | 144 sau bổ sung 18/12 (sau kiểm định 17/12: 135; trước: 133; giới hạn 150) |
| Tài liệu tham khảo | 60 mục, 60 mục được trích, 0 mục không được trích, 0 khóa trích thiếu |
| Tham chiếu chéo hình/bảng/công thức | 0 tham chiếu hỏng; PDF không còn `??`, `[@`, `@fig:` |
| Từ viết tắt | 0 mục khai mà không dùng; đã thêm AI, HTTPS, RAM |
| URL trong tài liệu tham khảo | 14/14 truy cập được ngày 17/12/2026; đã thêm ngày truy cập |
| Trùng lặp với đồ án tham khảo (Triệu Quốc Đạt, 06/2026) | 0,31% cụm 6 từ, 0,15% cụm 10 từ; phần trùng là bìa, tên trường, từ viết tắt và tên đồ án được trích dẫn |

Lệnh kiểm lại: xem `STATUS_20261217.md` §6 (dựng docx, dựng PDF, xuất trang).

## 2. Lỗi đã sửa

### 2.1 Sai số liệu hoặc khẳng định sai so với nguồn (mức nặng)

| Vị trí | Lỗi | Đã sửa thành | Nguồn kiểm |
|---|---|---|---|
| Tóm tắt VI/EN | "trích đúng trang ở 97,9% câu" | 97,9% **trích dẫn** nằm đúng trang chuẩn | `summary-20261215T202641.json`: `citation_page_precision` là tỉ lệ trích dẫn |
| Tóm tắt VI/EN | Đồ thị LangGraph "có điểm dừng chờ xác nhận trước mọi thao tác ghi" | Trợ lý không tự ghi; thao tác ghi ở trang chức năng, có khóa chống trùng, thao tác lớn có xem trước – xác nhận | `bootstrap/app.py:543` (`knowledge_only`); mục 7.2 hạn chế 5 |
| Tóm tắt VI/EN | Chỉ nêu bộ lõi 81,5 → 95,4% | Thêm bộ giữ kín 79,1%, 0 câu sai | `rag-gate/20261127-065114/report.json` |
| 2.1.3, 4.2.2 bước 3 | "Tổng ngữ cảnh ≤ 27.000 byte" | Phần nguồn ≤ 19.000 byte; cả yêu cầu ≤ 27.000 byte (gateway 28.000); bỏ dần nguồn hạng thấp | `rag_v2/service.py` `CONTEXT_BYTES`; `generation/generate.py` `PROVIDER_INPUT_BUDGET_BYTES` |
| 4.2.2 bước 2 | "Bốn kết quả BM25 luôn được giữ trong 12" | Được đặt vào 6 vị trí đầu mà bước ghép ngữ cảnh dùng | `retrieval/hybrid.py` `LEXICAL_PIN`, `PACK_WINDOW` |
| 6.3.2 | "12 kết quả, tức đúng số đơn vị đưa vào bước ghép ngữ cảnh" | 12 là số bước truy hồi trả về; ghép ngữ cảnh dừng ở 6 đoạn cha nên @5 sát thực tế hơn | như trên |
| 6.3.2, 6.9 RQ1 | Không nói bộ giữ riêng thứ hai | Thêm holdout7 (171 câu): chunk@12 giảm 98,8 → 97,7, quote@12 tăng 96,5 → 97,7 | `recall-holdout7-{plain,ctx}-20261130.json` |
| 6.4.2 điểm 3 | Bộ conflict "các lần khác từ 79% đến 86%" | Bốn lần chạy trung gian 27/11: 86,4–90,9% | `rag-gate/20261127-0{13947,21231,51613,60747}/report.json` |
| 6.4.2 bảng | Thiếu 13/15 dừng đúng ở holdout lần gốc | Đã thêm | `rag-gate/20261127-004107/report.json` |
| 6.4.2 | "p90 mọi bộ ≤ 7,6 s" không nói là lần nào | Lần sau khi sửa; lần gốc multiturn 8,8 s | như trên |
| 6.10 | "Cổng chạy lại những câu trượt" | Chạy lại **cả bộ** trượt; hai lần chạy trong bảng không có lần chạy lại | `evals/runners/rag_regression_gate.py`; không có tệp `.a2.` |
| 7.1 | "p95 dưới 8 s" | p90 trong cổng ≤ 7,6 s (cổng đo p90) | như trên |
| 4.1.3, 7.2 | Máy hiện tại "300–400 người" | Khoảng 300; đạt ở mốc 300, quá tải ở mốc 500; mốc 400 chưa đo | `LOAD_CAPACITY_PLAN_20261216.md` dòng 213–226 |
| 6.8 | Giá 16 vCPU "400–600 USD", ghi "chưa tra lại" trong kế hoạch tải; máy khuyến nghị 8 vCPU không có giá | e2-standard-8, asia-southeast1: khoảng 0,33 USD/giờ, khoảng 240 USD/tháng | Trang giá tổng hợp, tra 17/12/2026 (xem mục 3) |
| 6.9 RQ2, 6.11 | 6,2 s và 1.000–2.000 người không nói nhà cung cấp giả | Đã thêm "với nhà cung cấp mô hình giả lập" | `LOAD_CAPACITY_PLAN_20261216.md` |
| 2.6 | Bangor "thang tính từ… khoảng 68 điểm" (68 là của Sauro, thang tính từ là bài 2009) | Bangor 2008: hơn 2.300 phiếu, trung bình khoảng 70 (khớp Phụ lục F.3) | Bangor, Kortum, Miller (2008) |
| 2.8 bảng công nghệ | "35 bản di chuyển" | 34 | `services/api/migrations/` |
| 5.5.3 | "20/60 lần lỗi" | 9/30 lượt với 2 worker, 11/30 với 8 worker; mã mới 0/60 | commit `1a867f6` |
| 5.5.2 | API ngừng 44 s, 9.441 bản ghi: không có nguồn trong repo | Ghi rõ nguồn là nhật ký triển khai trên máy chủ; thêm số diễn tập 49 s có trong repo | commit `5e0fc6f`, `infra/cloud/rollout/load-capacity-20261216.sh` |
| NF-15 | "Giới hạn số câu hỏi mỗi người mỗi ngày" (trợ lý không có giới hạn này) | Trợ lý: 30 lượt mỗi 60 s; trợ giảng: 60 câu mỗi người mỗi ngày | `bootstrap/app.py:271`; `study_assistant.py` `DAILY_LIMIT` |

### 2.2 Văn bản pháp luật đã hết hiệu lực (mức nặng)

| Vị trí | Cũ | Mới |
|---|---|---|
| 2.5.3, NF-11, TLTK | Nghị định 13/2023/NĐ-CP | Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 (hiệu lực 01/01/2026) và Nghị định 356/2025/NĐ-CP (ban hành 31/12/2025) |
| 1.1, TLTK | Nghị định 61/2018/NĐ-CP | Nghị định 118/2025/NĐ-CP (ban hành 09/6/2025, hiệu lực 01/7/2025) |

### 2.3 Sai tham chiếu, cấu trúc, UML (mức vừa)

- 6.3.1 "(mục 2.4.3)" → 2.2.3; 6.4.1 "luật của cổng ở mục 2.8" → NF-01, NF-02 (mục 3.4).
- 3.4: các nhóm NFR đổi theo đúng đặc tính của ISO/IEC 25010:2023. Gồm: phù hợp chức năng, hiệu quả hiệu năng, linh hoạt (khả năng mở rộng), độ tin cậy, bảo mật (tính bí mật, trách nhiệm giải trình), khả năng bảo trì và khả năng tương tác. Chi phí được ghi là ràng buộc dự án, nằm ngoài ISO.
- 2.5.3 "chặn mọi yêu cầu có số điện thoại" là nói quá. Đã sửa thành bộ lọc theo mẫu, phụ thuộc cách viết (lỗ hổng N1 trong báo cáo kiểm định 17/12). Thêm hạn chế 10 ở 7.2.
- 6.4.3: giải thích 13 kiểm tra không đạt: 8 kiểm tra số trang trên nguồn web và 5 kiểm tra của R04, R15, R23.
- Biểu đồ ca sử dụng tổng quát: thêm liên kết nhà cung cấp mô hình – UC4 (tóm tắt hồ sơ bằng AI), cho khớp với biểu đồ phân rã. Đã sửa câu mô tả.
- Sơ đồ tuần tự xác nhận thao tác: tách lỗi. Sai phiên hoặc hết hạn trả 409 (`SESSION_MISMATCH`, `TOKEN_EXPIRED`); mã xác nhận sai trả 422. Bản cũ ghi tất cả là 422 (`certificates.py`).
- Đặc tả UC6: luồng thay thế đánh số "6." được sửa thành "5b", và ghi gỡ được ở INDEXING hoặc ACTIVE (khớp máy trạng thái).
- 5.2 cây thư mục: `rag_v2/` là gói ngang hàng với `application/`, không nằm bên trong.
- 1.4: thêm vai trò cộng tác viên tri thức (khớp "sáu vai trò" ở 7.1).

### 2.4 Hình thức, văn phong (mức nhẹ)

- Từ viết tắt: bỏ CI, CTSV, ERD, SSO, UAM (không dùng); thêm AI (dùng 30 lần), HTTPS, RAM.
- Tài liệu tham khảo trực tuyến: thêm "Accessed: Dec. 17, 2026."; cập nhật URL Anthropic đã chuyển hướng.
- Lời cảm ơn: "luôn nhắc em luôn" → "luôn nhắc em". 1.8: "ngoài phần mở đầu, kết luận…" mâu thuẫn với chương 7 là kết luận, đã sửa. "Tổng kết kết quả" → "tóm tắt kết quả". 4.8: "bản xem trước trước khi" → sửa.
- 6.4.1: ghi số câu của bộ core (78) và holdout (58) cho đồng bộ với các bộ khác.

## 3. Việc chờ chủ đồ án (không tự quyết)

| # | Việc | Vì sao không tự làm |
|---|---|---|
| 1 | Lớp 0: tên đề tài chính thức, học hàm học vị GVHD, ngày bìa, phiếu giao nhiệm vụ có chữ ký | Thông tin hành chính |
| 2 | Hình `erd-core` và `act-gap-loop` chữ khoảng 8,7 pt, nhỏ hơn quy định thường gặp (≥ 10 pt). [19/12] `erd-core` đã vẽ lại theo chiều ngang (`left to right direction`, cùng nội dung), in rộng 13 cm: chữ khoảng 11,8 pt; bốn ý mô tả chuyển lên trước hình để trang 68 không trống; PDF 145 trang | `act-gap-loop` vẫn 8,7 pt: cần chọn tách hình hay chấp nhận |
| 3 | Lời cảm ơn: câu trích "lấy gì làm bằng chứng" của GVHD; câu tham khảo đồ án của Đạt "cả về hướng tiếp cận lẫn cách trình bày" | Chỉ chủ đồ án xác nhận được |
| 4 | [Đã làm 19/12] 6.4.1 chưa nêu tên mô hình giám khảo. Tệp kết quả không lưu tên; runner lấy từ `NINEROUTER_MODEL` của máy chạy | Bằng chứng tìm được ngoài repo: bảng `usageHistory` của 9router (`%APPDATA%/9router/db/data.sqlite`, đọc chỉ đọc). Trong 26/11 17:53–18:11Z và 27/11 00:04–00:24Z, lúc ghi các tệp `*.judged.jsonl` của `20261127-004107` và `20261127-065114`, mọi lượt gọi đều là `gemini-3.8-flash-high`; 6.4.1 nay ghi tên này |
| 5 | "deepseek-flash" được trích tới báo cáo DeepSeek-V3 | Cần xác nhận mô hình này thuộc dòng V3 |
| 6 | Giá máy 6.8 lấy từ trang tổng hợp giá (gcloud-compute.com), không phải trang của Google | Nên đối chiếu bằng Google Cloud Pricing Calculator; trang chính thức không hiện giá E2 khi tra |
| 7 | Sửa bộ lọc số điện thoại (N1) | Chạm chính sách an toàn của gateway và RAG; chủ dự án đã dặn phải hỏi |
| 8 | Lớp 8: GVHD đọc và duyệt bản 144 trang | Ngoài phạm vi kiểm định |

## 4. Kiến nghị nội dung (hội đồng dễ hỏi, chưa sửa vì là quyết định cấu trúc)

Mục 1 và 2 đã làm ngày 18/12 theo yêu cầu của chủ đồ án, xem §6.

1. **[Đã làm 18/12] Thiếu biểu đồ lớp.** Mục 1.6 nói "phân tích – thiết kế hướng đối tượng" nhưng báo cáo không có biểu đồ lớp nào. Nên thêm một biểu đồ lớp cho miền hồ sơ hoặc kho tri thức, hoặc sửa câu ở 1.6.
2. **[Đã làm 18/12] Thiếu bảng đối chiếu NF-01…NF-15 với kết quả đo.** Mục 3.4 hứa "kết quả đo trình bày ở Chương 6", nhưng chưa có bảng gom lại. NF-14 (WCAG 2.2 AA) chưa có phép đo đầy đủ, chỉ có crawl độ tương phản. NF-05 ghi thao tác ghi p95 ≤ 2,0 s, trong khi lưu vị trí đọc ở mốc 2.000 người là 2,5 s.
3. **Hiện trạng ở 3.1.1 không có nguồn hay khảo sát.** Nên ghi rõ là quan sát của tác giả, hoặc thêm khảo sát nhỏ.
4. **Tổng quan nghiên cứu còn mỏng:** chỉ so sánh vài hệ thống. Nên thêm 2–3 công trình RAG tiếng Việt hoặc trợ lý học vụ đại học.
5. **Chương 2 lẫn số liệu cài đặt** (ngân sách byte, giới hạn tần suất). Bảng công nghệ ở 2.8 và 5.1 trùng nhau, nên giữ một.
6. **Chữ giãn rộng ở dòng có đường dẫn mã dài**, ví dụ đầu mục 6.4.1. Đây là lỗi dàn trang nhẹ, có ở nhiều chỗ.

## 5. Nguồn tra cứu ngoài repo (17/12/2026)

- Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP: thuvienphapluat.vn, luatvietnam.vn, vcci.com.vn, ey.com, pwc.com.
- Nghị định 118/2025/NĐ-CP thay Nghị định 61/2018/NĐ-CP: thuvienphapluat.vn, hatinh.gov.vn.
- Giá e2-standard-8 tại asia-southeast1: gcloud-compute.com/e2-standard-8.html, sparecores.com (khoảng 0,3307 USD/giờ theo yêu cầu).
- Đồ án tham khảo: `DATN2026-2_CNTT_CNPM_0004467_TrieuQuocDat_Baocao_20260624_v1.pdf` (72 trang). Tên đề tài, phạm vi tư vấn tuyển sinh, cross-encoder fine-tune trên dữ liệu tự gán nhãn và việc chưa có trích dẫn nguồn đều khớp với các mục 1.2.4 và 2.2.7.

## 6. Bổ sung ngày 18/12/2026 (theo yêu cầu "Thêm cả hai")

**Biểu đồ lớp (5 hình, PlantUML trong `diagrams/cls-*.puml`).** Tên lớp, thuộc tính, phương thức, bội số và quan hệ lấy từ mã nguồn đọc trực tiếp:

| Hình | Mục | Nội dung | Mã nguồn đối chiếu |
|---|---|---|---|
| cls-assistant | 4.2.4 | RagV2Node, RagV2Service, ba cổng UnitIndex/Reranker/LlmGateway, AuthorizedIndex, kiểu giá trị frozen | `agent/nodes/rag_v2.py`, `rag_v2/service.py`, `rag_v2/types.py` (6 lớp `frozen=True`, `OutcomeKind` 5 giá trị), `rag_v2/adapters/runtime.py` |
| cls-case | 4.3.6 | CampusOpsService, CampusOpsStorePort, BusinessCalendar, TicketAttachmentService, FileScanner | `application/campus_ops/service.py`, `attachments.py` (scanner None → 503) |
| cls-action | 4.3.6 | CertificateService, DocumentRequest (frozen, version+1), ConfirmationTokenService, CertificateTransaction | `application/document_request/certificates.py` (replay → validate_token → complete), `domain/document_request/model.py` |
| cls-knowledge | 4.4.3 | GapReportStore, AnswerQualityStore, ReleaseRejected, FreshnessService.release_served_at | `application/knowledge/gap_reports.py`, `answer_quality.py` (`require_answering_release` dùng chung), `freshness_service.py` |
| cls-tutor | cuối 4.5 | LearningStudyAssistant, LearningService (11 mixin), LectureIndex, Passage, hai kho SQLite/Postgres | `application/learning/study_assistant.py`, `lecture_index.py`, `bootstrap/learning.py` |

Cỡ chữ hiệu dụng trong hình in ở 15,9 cm: 8,9–10,1 pt (các hình cũ 7,1–13,3 pt). Mục 1.6 nay ghi "biểu đồ lớp".

**Bảng đối chiếu yêu cầu phi chức năng.** Mục mới 6.9 (@tbl:nfr-result); các mục cũ 6.9–6.11 thành 6.10–6.12, tham chiếu ở 3.4 và 7.1 đã đổi theo. Kết quả: 10 đạt, 5 đạt một phần (NF-05, NF-06, NF-11, NF-12, NF-14), 0 chưa đạt. Nguồn từng dòng: `evals/results/rag-gate/20261127-065114/report.json` (`hard` và `soft` rỗng; conflict 18/22, giảm 1 câu), `evals/results/lecture-tutor-20261215/`, `docs/LOAD_CAPACITY_PLAN_20261216.md` (300 người 1/13 650; 2.000 người sau sửa khóa: lưu vị trí đọc p95 0,3 s, trang khác 0,31 s; không có số lượt chat > 22 s ở các lần đo cuối), `docs/08-quality/AUDIT_REPORT_20261217.md` tiêu chí 9 (còn 2 vùng bấm < 24 px, chưa thử trình đọc màn hình), các tệp kiểm thử nêu trong bảng.

Kiến nghị §4 mục 2 cũ ghi "lưu vị trí đọc ở mốc 2.000 người là 2,5 s": đó là lần đo trước khi sửa khóa học liệu (PR #91); sau sửa là 0,3 s.

**Sửa thêm.** 6.3.2 có hai đoạn trùng nhau về bộ holdout7 (171 câu): giữ đoạn đầu, chuyển câu kết luận của đoạn sau lên, xóa đoạn sau. Kết luận chương 6 thêm một câu tóm tắt kết quả đối chiếu.

**Kiểm lại sau bổ sung.** PDF 144 trang; 0 `??`, `Error!`, `[@`, `@fig:`, `@tbl:`, `@eq:`; 0 tham chiếu chéo hỏng; 60/60 tài liệu tham khảo được trích; đã xem trực tiếp các trang chứa hình và bảng mới.

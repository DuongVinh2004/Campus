# Kiểm định và hoàn thiện 3 tính năng cốt lõi — 15/12/2026

Nhánh: `feat/core-features-polish-20261215` (gốc `main` 9cf4cd1). Tính năng 4 (học liệu: đọc và hỏi AI) do phiên khác làm, không nằm trong báo cáo này.

## Cách kiểm định

- Dùng trình duyệt thật trên runtime local, đăng nhập bằng tài khoản sinh viên, cán bộ và quản lý tri thức local. Chụp màn hình từng bước và gọi API trực tiếp để đối chiếu.
- Sau khi sửa, chạy lại cùng hành trình bằng `scripts/qa/core_features_e2e.mjs`: 38 bước kiểm tự động, gặp bất kỳ lỗi nào thì thoát với mã 1. Ngoài ra bổ sung các bài unit/API kiểm từng quy tắc.

## Tính năng 1 — Trợ lý học vụ có trích dẫn

| Phát hiện | Mức | Đã xử lý |
|---|---|---|
| Ngăn nguồn hiện vị trí thô `chars 0:2437` và lặp lại tên tài liệu | Trung bình | `readableLocator()` bỏ khoảng ký tự và tên lặp, chuẩn hóa `trang/page/tr. N` thành "Trang N", ghép "Trang N–M" từ `page_start/page_end`; dùng cho cả ngăn nguồn và thẻ trích dẫn |
| Câu trả lời tốt, trích dẫn đánh số, câu hỏi không có nguồn thì bị từ chối đúng | — | Giữ nguyên (không đổi RAG) |
| Một số đoạn trích bị tách dấu ("Giá o dụ c") | Trung bình | **Chưa sửa.** Lỗi nằm trong dữ liệu chỉ mục và cần đánh lại chỉ mục (quyết định Q9 của chủ dự án) |

## Tính năng 2 — Câu hỏi → hồ sơ điền sẵn → xem trước, xác nhận → hàng đợi cán bộ có SLA

| Phát hiện | Mức | Đã xử lý |
|---|---|---|
| Nút "Gặp cán bộ" luôn mở loại hồ sơ chung, không theo nội dung câu hỏi | Cao | `caseIntent()` nhận ra phúc khảo/khiếu nại điểm và giấy xác nhận sinh viên (đã bỏ dấu, có kiểm "không nhận nhầm"); nhận ra thì mở đúng loại hồ sơ, không nhận ra thì mở hồ sơ chung |
| Lời ghi sẵn luôn nói "chưa có câu trả lời", kể cả khi trợ lý đã trả lời | Cao | Bàn giao mang theo việc câu hỏi đã được trả lời hay chưa, lời ghi sẵn đổi theo |
| Câu trả lời về thủ tục không gợi ý tạo hồ sơ (CTA demo bị tắt trên 8015/cloud) | Cao | Thẻ "Tạo hồ sơ phúc khảo / giấy xác nhận" dưới câu trả lời. Thẻ tự ẩn khi `agent.procedures` bật để không trùng ProcedureCard |
| Biểu mẫu nằm dưới danh sách nháp và hồ sơ đã gửi | Trung bình | Biểu mẫu lên đầu trang |
| Phải xác nhận hai lần (lưu nháp, rồi gửi) | Trung bình | Màn xem trước có "Xác nhận và gửi đến Một cửa" (lưu và gửi trong một lần xác nhận) và "Chỉ lưu nháp". Ô tích "đã xem lại" vẫn bắt buộc |
| Gửi xong không thấy hạn xử lý | Trung bình | Thẻ kết quả hiện mã hồ sơ, "Hạn xử lý dự kiến" (giờ Việt Nam), ghi rõ khi hạn là tạm tính, kèm liên kết "Theo dõi hồ sơ" |
| Hàng đợi cán bộ, `due_at`, phân quyền | — | Đúng, giữ nguyên |

## Tính năng 3 — Vòng khép kín kho tri thức

| Phát hiện | Mức | Đã xử lý |
|---|---|---|
| Khi trợ lý từ chối, sinh viên không có chỗ báo thiếu thông tin | Cao | Nút "Báo thiếu thông tin" ngay dưới câu từ chối (theo cờ `chat.gap_report`) |
| Trang chất lượng hiện mã thô (`no_evidence`, …) | Trung bình | `gapReason()`: nhãn tiếng Việt, gộp các mã cùng nghĩa, mã lạ hiện "Lý do khác" |
| Nhóm ngoài phạm vi hoặc không an toàn vẫn gợi ý "Thêm nguồn" | Trung bình | Hai nhóm này không có "Thêm nguồn"; quyết định mặc định là "Ngoài phạm vi" |
| Báo cáo của sinh viên chỉ để đọc, không xử lý được | Cao | API mới `POST /v1/knowledge/gap-reports/decision` (chỉ quản lý tri thức; 401/403/404/422). Bảng `gap_report_decisions`, nhóm còn mở xếp trước, nhóm đã đóng gom vào "Đã xử lý (n)" |
| Không biết vòng lặp có chạy không | Trung bình | `GapLoopSummary`: số nhóm đang mở, số đã đóng, báo cáo và lần từ chối trong 7 ngày, kèm hướng dẫn 4 bước |
| Phải gõ tay mã bản phát hành khi đánh dấu "Đã giải quyết" | Thấp | Nút "Dùng bản đang chạy" lấy `desired.release_id`. "Đã giải quyết" bắt buộc có mã bản phát hành (cả phía máy chủ) |

## Bằng chứng

Bằng chứng gồm các bài kiểm tự động và một hành trình trình duyệt thật trên runtime local. Dữ liệu là tài khoản và câu hỏi tổng hợp; kết quả được kiểm bằng mã.

| Lệnh | Kết quả |
|---|---|
| `npx tsc --noEmit` (apps/web) | sạch |
| `npx vitest run` (apps/web) | 212 file, 1159 bài đạt |
| `pytest tests/api/test_gap_reports.py test_answer_gaps.py test_answer_quality.py test_knowledge_admin.py tests/architecture` | 87 passed |
| `node scripts/qa/core_features_e2e.mjs` với `BASE=http://127.0.0.1:8115` | **38/38 passed** |

Hành trình E2E chạy trên một runtime tách riêng (API 8115, frontend 3115) dùng chung DB local, để không làm gián đoạn phiên khác đang dùng 8015. Nội dung 38 bước:

- 1.1–1.6: có trích dẫn, câu hỏi có nguồn được trả lời, câu hỏi thông tin không gợi ý hồ sơ, ngăn nguồn ghi số trang, không còn `chars`, không lỗi trang.
- 2.1–2.12: thẻ gợi ý hồ sơ phúc khảo, mở đúng biểu mẫu, điền sẵn câu hỏi, không nói sai là "chưa có câu trả lời", biểu mẫu ở đầu trang, bắt buộc tích đã xem lại, một lần xác nhận ra mã hồ sơ và hạn xử lý, hồ sơ xuất hiện trong hàng đợi cán bộ kèm `due_at`.
- 3.1–3.11: báo thiếu thông tin ngay dưới câu từ chối và nhận biên nhận, số liệu vòng lặp, không còn mã thô, đánh dấu "Đã giải quyết" với bản đang chạy làm số đã đóng tăng thêm 1.
- 4.1–4.2: biểu mẫu hồ sơ và trang chất lượng vừa màn hình 390 px.

Mọi dữ liệu do E2E tạo đều gắn nhãn `[KIỂM ĐỊNH CORE 15/12]` (hồ sơ phúc khảo, báo cáo thiếu thông tin, quyết định "Đã giải quyết"). Không xóa dữ liệu nào.

Chạy lại:

```
BASE=http://127.0.0.1:8015 CHROMIUM_PATH=<chrome-headless-shell.exe> node scripts/qa/core_features_e2e.mjs <thư-mục-kết-quả>
```

## Giới hạn còn lại

- Đoạn trích bị tách dấu chỉ hết khi đánh lại chỉ mục (Q9, chờ chủ dự án duyệt). Phiên này không đổi RAG.
- Q7 (hai đường xin giấy xác nhận) giữ nguyên.
- Trên cloud, `agent.procedures` đang bật nên thẻ gợi ý hồ sơ tự ẩn; người dùng sẽ thấy ProcedureCard thay thế. Bàn giao từ "Gặp cán bộ" theo loại hồ sơ vẫn chạy.
- Hồ sơ chỉ vào hàng đợi Một cửa nội bộ của Campus 24/7, chưa nối hệ thống tiếp nhận thật của HUCE.
- Chưa đo với người dùng thật. Chưa deploy cloud; 8015 cần build lại sau khi merge.

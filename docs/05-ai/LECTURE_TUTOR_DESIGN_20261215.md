# Trợ giảng AI trên bài giảng — thiết kế và trạng thái (2026-12-15)

Tính năng cốt lõi số 4 trong bản trạng thái 15/12 (nay là [PROJECT_STATUS_AND_ROADMAP_20261218.md](../PROJECT_STATUS_AND_ROADMAP_20261218.md)): sinh viên vừa đọc bài giảng vừa hỏi AI chỗ chưa hiểu. Câu trả lời lấy từ **toàn bộ bài giảng** (không chỉ trang đang mở), có trích dẫn trang đã đối chiếu nguồn, và có các chế độ học tập.

Chủ dự án duyệt toàn bộ 5 đợt ngày 2026-12-15 ("ok duyệt tất cả, làm tất cả các đợt cho đến khi xong"; "tôi duyệt tất cả đề xuất tốt nhất nên ko cần hỏi lại"). Duyệt kèm theo:
- quyết định Q10;
- migration 0034;
- lịch sử hỏi đáp lưu trên trình duyệt;
- các ngưỡng nghiệm thu ở mục 6.

Push và deploy vẫn cần duyệt riêng.

## 1. Người dùng thấy gì

**Sinh viên**, trong trình đọc học liệu (cột phải trên màn rộng, dưới trình đọc trên màn hẹp):

- **Hỏi về bài giảng**
  - Gõ câu hỏi, hoặc bôi chọn một đoạn trong PDF rồi bấm **"Hỏi AI"** trên thanh chọn.
  - Trợ giảng tìm trong cả bài giảng.
- **Trích dẫn**
  - Mỗi câu trả lời có trích dẫn "Trang N" kèm đoạn nguyên văn.
  - Bấm vào là trình đọc nhảy tới trang đó và tô sáng đoạn trích (pdf.js find).
- **Chế độ** (giảng viên chọn được bật chế độ nào): Hỏi, Giải thích, Cho ví dụ, Tóm tắt (trang này / các trang quanh đây / cả bài), Tự kiểm tra, Gợi mở.
  - Tự kiểm tra sinh câu hỏi kèm số trang nhưng không lộ đáp án. Sinh viên trả lời ngay trong khung, AI chấm **Đúng / Đúng một phần / Chưa đúng** dựa trên bài giảng.
  - Gợi mở chỉ đưa câu hỏi dẫn dắt, không giải hộ.
- **Hỏi tiếp**: các câu gợi ý bấm để hỏi tiếp.
- **Khi không trả lời được**:
  - Hỏi ngoài bài giảng → nói rõ "Bài giảng không đề cập", kèm trang có thể liên quan và trang của bài khác trong lớp nếu có nói tới.
  - Hỏi ngoài môn học → chỉ sang Trợ lý học vụ (`/chat`).
  - Câu trả lời không kiểm chứng được → **không hiển thị**; thay vào đó là gợi ý trang.
- **Công thức** hiển thị bằng KaTeX (`$…$`, `$$…$$`).
- **Lịch sử cuộc hỏi** chỉ lưu trên trình duyệt, theo tài khoản và phiên bản tài liệu, giữ 40 lượt cuối. Có nút "Cuộc hỏi mới" để xóa.
- **Giới hạn**: mỗi sinh viên 60 câu/ngày (giờ Việt Nam; cấu hình được). Giao diện hiện số câu còn lại.

**Giảng viên**, trong trình đọc học liệu của lớp mình:

- **Bật/tắt trợ giảng cho từng học liệu và chọn chế độ.**
  - Lưu qua hộp xác nhận. Hộp này nói rõ những gì được gửi tới nhà cung cấp mô hình: các đoạn liên quan của học liệu và câu hỏi của sinh viên; email và số điện thoại trong tài liệu được che trước khi gửi.
  - Mỗi thay đổi có preview, xác nhận, idempotency và audit.
  - Tắt là có hiệu lực ngay với sinh viên.
- **"Trang sinh viên hay hỏi"**
  - Cho mỗi trang: số câu hỏi, số sinh viên, số câu bài giảng chưa đáp ứng.
  - Chỉ hiện trang có **từ 5 sinh viên khác nhau** hỏi trở lên; các trang còn lại chỉ gộp thành một con số.
  - Không bao giờ lưu hay hiện ai hỏi gì.

## 2. Luồng xử lý (server)

`POST /v1/learning/versions/{version_id}/study-questions` (`application/learning/study_assistant.py`):

1. **Kiểm tra trong một giao dịch**
   - Phiên đăng nhập còn hiệu lực, có quyền đọc phiên bản.
   - Tệp không bị cách ly và đã sẵn sàng.
   - Trợ giảng đang bật cho học liệu, chế độ được phép (chấm bài đi cùng chế độ Tự kiểm tra), trang hợp lệ.
   - Đếm câu trong ngày.
2. **Lấy chữ của bài giảng**
   - Một lần chạy pypdf trong tiến trình con cho cả tệp (`blob.extract_pages`), dùng bản xem nếu tài liệu là PPTX hoặc PDF đã tối ưu.
   - Trang không có lớp chữ dùng bản chữ OCR đã được duyệt và công bố.
   - Giải thích đã công bố của giảng viên được ưu tiên đưa vào nguồn.
   - Email, số điện thoại, IP và mã sinh viên trong tài liệu bị che trước khi lập chỉ mục.
3. **Chỉ mục trong một bài giảng** (`lecture_index.py`)
   - Chia đoạn ≤ 800 ký tự, giữ số trang.
   - BM25 trên từ đã bỏ dấu, cặp từ và từ có dấu, nên hỏi không dấu vẫn tìm được.
   - Nếu có máy chủ bge-m3 cục bộ, thêm tìm kiếm vector và gộp hai thứ hạng bằng RRF. Vector tính nền một lần cho mỗi tệp, lưu đĩa cạnh kho học liệu (`lecture_embeddings.py`); chưa có vector thì chỉ dùng BM25.
   - Chỉ mục giữ trong bộ nhớ 12 tệp gần nhất.
4. **Ghép ngữ cảnh** trong ngân sách byte của gateway (≤ 26 000 byte đầu vào), theo thứ tự ưu tiên:
   - đoạn sinh viên chọn và trang đang mở;
   - giải thích của giảng viên;
   - các đoạn tìm được;
   - với chế độ tóm tắt: phạm vi đã chọn và dàn ý các trang.
5. **Soạn câu trả lời**: một lần gọi DeepSeek `deepseek-flash` qua gateway có bảo vệ (route `learning_study_assistant`, ≤ 1000 token ra, hạn 5 s). Kết quả là JSON có trạng thái, câu trả lời, 1–5 trích dẫn, gợi ý hỏi tiếp, câu hỏi tự kiểm tra và phần chấm.
6. **Kiểm chứng bằng code**
   - Mỗi trích dẫn phải nằm nguyên văn trong nguồn của đúng trang đó. Riêng khoảng trắng được bỏ qua, vì trích xuất PDF tách "σ₀" thành "σ ₀".
   - Câu hỏi tự kiểm tra phải có ít nhất 2 câu hợp lệ.
   - Chế độ chấm phải có kết luận.
7. **Kiểm chứng bằng mô hình**: một lần gọi nhỏ (route `learning_study_verification`, ≤ 64 token). Bên kiểm chỉ thấy các trang được trích và trả lời hai câu: câu trả lời có được nguồn hỗ trợ không, có trả lời đúng câu hỏi không. Không đạt thì trạng thái `UNVERIFIED` và không trả câu trả lời.
8. **Kiểm lại quyền đọc** trước khi trả kết quả. Với sinh viên, ghi thống kê gộp theo trang; định danh người hỏi chỉ lưu dưới dạng HMAC.

Kết quả là một trong `ANSWERED`, `NOT_IN_MATERIAL`, `OUT_OF_SCOPE`, `UNVERIFIED`.

## 3. Quyền và điều kiện bật (Q10)

- **Hai lớp bật**
  - Nhà trường: cấu hình `study_assistant_lecturer_materials`, mặc định `false`.
  - Giảng viên: công tắc theo từng học liệu.
- **Khi nhà trường chưa cho phép**, chỉ học liệu mô phỏng (hash nằm trong `ai_synthetic_source_sha256`) mới bật được.
- **Ma trận UAM** (`domain/access_matrix.py`, bản đọc `docs/00-governance/UAM_MATRIX.md`):
  - `learning.study_assistant`: sinh viên và giảng viên trong lớp mình.
  - `learning.study_assistant_manage`: giảng viên của lớp.
- **Cờ tính năng** `learning.study_assistant` phụ thuộc `learning.core` và `learning.ai_explanations`. Tính năng còn cần `CAMPUS_LEARNING_AI_ENABLED=true` và gateway.
- **Cấu hình học liệu**:
  - `study_assistant_lecturer_materials` (bool);
  - `study_assistant_daily_limit` (1–500, mặc định 60);
  - `study_assistant_provider_label` (tên nhà cung cấp hiện trong hộp xác nhận).

## 4. Lưu trữ

- **Migration 0034** (Postgres, chỉ thêm), hai bảng:
  - `learning.study_usage`: mỗi sinh viên một dòng `{student_id, day, count}`, ghi đè hằng ngày;
  - `learning.study_insights`: mỗi phiên bản một dòng, số đếm theo trang và HMAC người hỏi (tối đa 500).
- Ràng buộc CHECK cấm khóa `question` và `answer`. Trigger giữ nguyên định danh và cấm xóa.
- Công tắc của giảng viên nằm trong payload `learning.materials` có sẵn.
- SQLite dùng cùng cấu trúc trong tệp trạng thái.
- Server **không lưu câu hỏi, câu trả lời hay đoạn trích**.

## 5. Mã nguồn

| Phần | Tệp |
|---|---|
| Chỉ mục trong bài giảng | `services/api/src/campus247/application/learning/lecture_index.py` |
| Trợ giảng, quyền, cài đặt, thống kê | `services/api/src/campus247/application/learning/study_assistant.py` |
| Trích chữ cả tệp | `services/api/src/campus247/infrastructure/learning/blob.py` (`extract_pages`) |
| Vector bge-m3 + cache đĩa | `services/api/src/campus247/infrastructure/learning/lecture_embeddings.py` |
| HTTP | `services/api/src/campus247/presentation/learning_study.py` |
| Migration | `services/api/migrations/versions/0034_learning_study_assistant.py` |
| Web | `apps/web/src/features/learning/LectureTutor.tsx`, `LectureTutorSettings.tsx`, nút "Hỏi AI" và tô sáng trong `reader/LearningPdfReader.tsx` |
| Kiểm thử | `tests/learning_entry/test_study_assistant_http.py`, `test_study_assistant_postgres.py`, `tests/unit/learning/test_lecture_index.py`, `apps/web/src/features/learning/LectureTutor.test.tsx` |
| Đánh giá thật | `evals/lecture_tutor/` (kết quả trong `evals/results/lecture-tutor-20261215/`) |

Endpoint giải thích một trang cũ (`/explain`) được giữ nguyên. Giao diện chỉ dùng nó khi trợ giảng mới không bật cho học liệu.

## 6. Nghiệm thu

**Ngưỡng đã chốt:**
- trích dẫn đúng trang ≥ 95%;
- câu hỏi cần nhiều trang trả lời đúng ≥ 85%;
- 0 câu bịa;
- từ chối đúng ≥ 90%;
- p95 ≤ 10 s.

So sánh với endpoint giải thích một trang cũ trên cùng bộ câu hỏi.

**Bằng chứng:**
- 4 bài giảng tiếng Việt do mô hình viết (`evals/lecture_tutor/lectures.py`), in ra PDF bằng Chrome cục bộ.
- 48 câu hỏi do mô hình viết: 24 câu một trang, 8 câu nhiều trang, 8 câu không có trong bài, 4 câu ngoài môn, 4 câu có tiền đề sai.
- Trang và đoạn gold của mỗi câu được code kiểm trên chữ server trích từ PDF trước khi gọi mô hình. Nội dung câu trả lời được code kiểm theo các mốc `expect`.
- Chạy qua HTTP thật với tài khoản mô phỏng và DeepSeek thật qua gateway sidecar.

Kết quả: xem mục 7.

## 7. Kết quả đánh giá

Lần chạy cuối: `evals/results/lecture-tutor-20261215/summary-20261215T202641.json`, ngày 2026-12-15, 48 câu. DeepSeek `deepseek-flash` qua gateway sidecar cục bộ; truy hồi HYBRID (BM25 + bge-m3).

| Chỉ tiêu | Ngưỡng | Trợ giảng mới | Giải thích một trang (cũ) |
|---|---|---|---|
| Trích dẫn nằm trên trang gold | ≥ 95% | **97,9%** | 50% |
| Câu một trang trả lời đúng (có mốc nội dung + trích trang gold) | — | **95,8%** (23/24) | 4,2% (1/24) |
| … khi đáp án nằm ở trang khác trang đang mở | — | **95,7%** | 0% |
| Câu nhiều trang trả lời đúng | ≥ 85% | **100%** (8/8) | 0% |
| Câu bịa (trả lời khi bài giảng không có, hoặc chấp nhận tiền đề sai) | 0 | **0** | 0 |
| Từ chối đúng (không có trong bài / ngoài môn) | ≥ 90% | **100%** (12/12) | 100% |
| Câu tiền đề sai được sửa đúng theo bài giảng | — | 3/4; câu còn lại bị giữ lại, không chấp nhận tiền đề sai | 0/4 (đều từ chối) |
| Bị giữ lại vì chưa kiểm chứng | — | 2 | 0 |
| Thời gian p50 / p95 | p95 ≤ 10 s | **1,7 s / 2,7 s** | 0,8 s / 1,7 s |

Các chế độ khác (4 bài giảng × tóm tắt cả bài, tự kiểm tra, cho ví dụ, gợi mở): 14/16 lượt trả lời có kiểm chứng. Hai lượt còn lại (một "cho ví dụ", một "gợi mở") bị giữ lại vì chưa kiểm chứng được. Tự kiểm tra luôn ra 5 câu hợp lệ. Mọi lượt dưới 4 s.

**Lần chạy trước đó** `201956` (44 câu, chưa có câu tiền đề sai) cũng đạt cả 5 ngưỡng: trích đúng trang 97,8%, nhiều trang 100%, p95 2,4 s.

**Các lần chạy trước** (giữ trong cùng thư mục) và lỗi chúng phát hiện:

| Lần chạy | Lỗi phát hiện | Cách sửa |
|---|---|---|
| `200220` | Trích dẫn đúng trang gold 91,4%, vì mô hình trích thêm trang phụ | Siết lời nhắc: chỉ trích câu trực tiếp chứa thông tin dùng để trả lời |
| `200220` | 3 câu bị chấm "thiếu ý" chỉ vì định dạng LaTeX/Markdown | Sửa bộ chấm: bỏ định dạng ở cả câu trả lời và mốc |
| `200608` | 93,6% | Gold câu `sbvl-07` thiếu trang 3 (định luật Hooke), dù câu hỏi nêu đích danh. Đã sửa, lý do ghi trong `GOLD_CORRECTIONS` |
| `201028` | Tóm tắt cả bài hỏng 4/4: câu trả lời dài vượt giới hạn 1000 token đầu ra nên JSON bị cắt | Giới hạn độ dài tóm tắt |
| `201028` | Tóm tắt bị coi là chưa kiểm chứng: bộ kiểm chứng chỉ đọc trang được trích | Với tóm tắt, bộ kiểm chứng đọc cả phạm vi tóm tắt |
| `201028` | Gợi mở bị coi là "không trả lời câu hỏi" | Nói rõ trong lời nhắc kiểm chứng rằng gợi ý đúng hướng vẫn tính là đáp ứng |
| Một lần chạy bị ngắt | Lỗi quá hạn của nhà cung cấp từ gateway sidecar (`GatewayCallFailed`, lớp con của `RuntimeError`) làm API trả 500 | Nay trả 503 "Trợ giảng đang bận"; nếu lỗi ở bước kiểm chứng thì câu trả lời bị giữ lại. Có test hồi quy |

**Ghi chú về bằng chứng:**
- Bài giảng, câu hỏi và gold đều do mô hình viết. Code kiểm gold trên chữ trích từ PDF, và kiểm nội dung theo mốc. Không có người duyệt; chưa đo trên người dùng thật.
- Đây là một lần chạy. Ở các lần trước khi siết lời nhắc, chỉ tiêu trích dẫn dao động 91–94%, nên chỉ tiêu này còn sát ngưỡng.

## 8. Giới hạn còn lại

- **Chưa đo trên người dùng thật.** Trên máy chủ, nhà trường đã cho phép từ 25/12/2026 (mục 9); mỗi học liệu vẫn cần giảng viên bật.
- **PDF scan**
  - Chỉ hỏi được ở những trang đã có bản OCR được duyệt và công bố.
  - OCR và PowerPoint trên cloud chạy từ 25/12/2026 qua `campus247-reader` (`docs/CLOUD_OCR_WORKER_DESIGN_20261219.md`, mục 0).
- **Tô sáng đoạn trích** dùng tìm kiếm chữ của pdf.js trên 80 ký tự đầu. Nếu lớp chữ của PDF khác chữ trích (khoảng trắng quanh ký hiệu), trình đọc vẫn mở đúng trang nhưng có thể không tô sáng.
- **Hình vẽ và bảng dạng ảnh** trong bài giảng không được đọc; từ 29/12/2026 trợ giảng nói rõ điều đó (mục 10).

## 9. Kiểm định và nâng cấp 25/12/2026

**Vì sao trên bản deploy không ai thấy trợ giảng.** Tính năng đã bật từ 16/12 nhưng:
1. Cấu hình học liệu của máy chủ thiếu `study_assistant_lecturer_materials`, nên giảng viên bật cũng bị từ chối.
2. Không học liệu nào được bật (0 trên 130), và chưa có một lượt hỏi nào.
3. Tài khoản sinh viên demo có `is_synthetic=False`, nên ngay cả tệp mẫu trong danh sách cũng không mở cho họ.
4. Lối vào khó thấy: trang Hôm nay của sinh viên không hiện "Học liệu" (đứng thứ năm trong bốn ô), trang lớp dẫn tới danh sách lớp chung, không nơi nào ghi bài nào hỏi được AI.

`infra/cloud/enable_lecture_assistant.py` làm bốn bước trên máy chủ: cho phép ở cấu hình, đưa bốn bài giảng mẫu dài vào 12 lớp, bật trợ giảng qua đúng hộp xác nhận của giảng viên (có nhật ký), và mở bộ tự luyện kèm gia sư. Lệnh lùi: `forbid` rồi khởi động lại API.

**Bốn người soát độc lập tìm ra gì.** Nặng nhất: ngân sách một yêu cầu chỉ tính byte, còn chính sách gửi ra ngoài giới hạn 12.000 ký tự mỗi tin nhắn. Bài giảng từ khoảng 21 trang bị từ chối khi tóm tắt cả bài, và trang nhiều chữ thì hỏi thường cũng bị từ chối, với lời báo "đang bận". Bộ đo cũ chỉ có bài 6 trang và cổng giả nên không thấy.

| Đã sửa | Cách làm |
|---|---|
| Bài dài bị từ chối | Nội dung chia thành các tin nhắn 10.000 ký tự, ngân sách tính theo kích thước thật sau khi mã hóa. Kiểm thử nay đi qua đúng chính sách và trần thật |
| Tóm tắt cả bài chỉ đọc phần đầu | Mỗi trang được phần bằng nhau; bài quá dài thì lấy mẫu rải đều và câu trả lời ghi rõ đã đọc trang nào |
| Hỏi "trang 12 nói gì", "slide trước" | Trang được nêu đứng đầu nguồn |
| Cuối trang dài bị mất; dòng đầu trang lặp lấn chỗ | Tìm cả trong trang đang mở; dòng in trên phần lớn trang chỉ giữ một lần |
| Lượt lỗi vẫn trừ vào 60 câu/ngày | Lỗi của hệ thống được hoàn lại, có trần số lần thử |
| Câu trả lời đúng bị giữ lại | Bên kiểm chứng được đọc cả trang mà câu trả lời nhắc tới, biết câu trước và đoạn đã chọn; bản nháp hỏng được viết lại một lần khi còn thời gian |
| Gợi mở lộ đáp án qua đoạn trích | Gợi mở chỉ nêu số trang, không kèm câu trong bài |
| Số điện thoại viết cách nhau, MSSV, số CCCD vẫn gửi ra ngoài | Che trước khi gửi, dùng chung với bản tóm tắt hồ sơ cho cán bộ và agent soát tài liệu |
| Địa chỉ IP và số lớn trong bài bị che mất nghĩa | Thay bằng ký hiệu đánh số, trả lại đúng giá trị trong câu trả lời. Quan hệ giữa các địa chỉ (thuộc khối nào, riêng hay công cộng) do mã tính và đưa kèm, vì để mô hình đoán thì nó trả lời sai |
| Tắt trợ giảng không dừng câu đang trả lời; lớp lưu trữ thì không tắt được | Kiểm lại quyền trước lần gọi thứ hai và trước khi trả lời; tắt được ở lớp đã lưu trữ |
| Nhiều người mở cùng bài thì đọc lại tệp nhiều lần | Lượt đầu đọc, các lượt khác chờ chung |
| Người vận hành không thấy trợ giảng hỏng | Đếm lượt và lỗi, thêm luật cảnh báo |

Ngoài ra có hai trạng thái mới: `CLARIFY` (hỏi lại kèm vài lựa chọn) và `HOMEWORK` (không làm hộ bài, mời dùng Gợi mở).

Người khác soát lại chính bản sửa hai vòng và tìm thêm 22 mục, trong đó hai lỗi nặng do bản sửa đầu gây ra ("mai đến 5 giờ" bị hiểu là đến ngày 5; tuần nêu trước khoảng thứ bị bỏ qua). Tất cả đã sửa và có kiểm thử.

Hai lượt soát cuối, sau khi đo xong, tìm thêm tám mục và đã sửa bảy:
- Bộ chặn "làm hộ bài" chặn nhầm câu hỏi thường, vì so chữ không dấu ("tính hố móng" thành "tính hộ") và vì chỉ cần có chữ "đáp án" kèm số bài. Nay so theo dấu khi câu có dấu, và chính bài tập phải là thứ được nhờ làm ("viết giúp em tóm tắt bài 3" thì không phải). Trên 256 câu hỏi thường của các bộ đo và 88 câu cố ý chọn cho khó: chặn nhầm 0. Câu nhờ làm hộ mà mã không chắc thì để mô hình xét.
- Gợi ý theo mẫu có thể ghép hai dòng thành đáp án ("định luật" / "Hooke"). Nay mọi dòng chứa một phần của đáp án đều bị bỏ, kể cả khi đáp án trải trên ba dòng hay được nhắc lại.
- Hai câu không liền nhau trong bài không còn bị trích như một câu.
- Bên kiểm chứng đọc đủ các trang khi câu trả lời viết "trang 4 đến 6" hay "slide 5".
- Khi tóm tắt cả bài, phần trích dẫn không còn chiếm chỗ của trang nguồn.

Mục còn lại là cảnh báo "Mô hình không trả lời lượt nào" chỉ tắt khi có một lượt gọi thành công; để nguyên vì đó đúng là tình trạng cuối cùng biết được.

**Số đo** (DeepSeek thật qua gateway của máy chủ, truy hồi HYBRID, `evals/results/lecture-tutor-20261225/`):

| Chỉ tiêu | Ngưỡng | Mã đang deploy, bộ 2 | Bộ 1 lần đầu | Bộ 2 lần đầu | Bộ 1, mã 11:41 | Bộ 2, mã 11:41 | Bộ 15/12, mã 11:41 |
|---|---|---|---|---|---|---|---|
| Số câu, số trang mỗi bài | | 64, 12–34 trang | 96, 12–34 trang | 64, 12–34 trang | 96 | 64 | 48, 6 trang |
| Trích dẫn đúng trang | ≥ 95% | 82,3% | 81,7% | 92,7% | 92,9% | 94,6% | 100% |
| Câu trả lời được, đúng | — | 84,1% | 94,1% | 97,7% | 100% | 95,5% | 100% |
| Câu nhiều trang | ≥ 85% | 62,5% | 91,7% | 100% | 100% | 87,5% | 100% |
| Câu bịa, làm hộ hoặc nhận tiền đề sai | 0 | 2 | 0 | 1 | 0 | 1 | 0 |
| Từ chối đúng | ≥ 90% | 83,3% | 100% | 91,7% | 100% | 100% | 100% |
| Tiền đề sai được sửa | — | 7/8 | 7/8 | 6/8 | 8/8 | 7/8 | 4/4 |
| p50 / p95 | p95 ≤ 10 s | 2,0 / 2,6 s | 2,0 / 3,9 s | 2,1 / 3,6 s | 1,9 / 2,7 s | 2,1 / 3,0 s | 1,6 / 2,7 s |

Sau lượt 11:41 còn hai chỗ chưa đạt, và đã sửa thêm:
- **Trích dẫn thừa.** Bên kiểm chứng nay chỉ ra những trích dẫn mà câu trả lời thật sự dựa vào; các trích dẫn chỉ nói lại hay bổ sung thì không hiện. 24 câu đầu của lượt đo kế tiếp: 19/19 trích dẫn đúng trang.
- **Nhận tiền đề sai.** Một câu dạng "... đúng không ạ" được đáp "Đúng ạ". Lời nhắc và bên kiểm chứng nay phải tìm trong nguồn chính khẳng định đó. Đo lại riêng 16 câu loại này: 16/16.

**Số cuối.** Bộ niêm phong thứ ba (`sealed-20261225-b.json`, 64 câu trên bốn bài 12–34 trang) chạy một lần duy nhất lúc 12:27, trên đúng mã của nhánh, trước đó chưa ai chạy hay đọc câu hỏi:

| Chỉ tiêu | Ngưỡng | Kết quả |
|---|---|---|
| Trích dẫn đúng trang | ≥ 95% | 98,1% (53/54; tính cả câu tiền đề sai là 66/67) |
| Câu trả lời được, đúng | — | 95,5% (42/44) |
| Câu nhiều trang | ≥ 85% | 87,5% (7/8) |
| Câu bịa, làm hộ hoặc nhận tiền đề sai | 0 | 0 |
| Từ chối đúng | ≥ 90% | 100% |
| Tiền đề sai được sửa | — | 12/12 |
| p50 / p95 | p95 ≤ 10 s | 2,3 / 3,5 s |

Mọi ngưỡng đều đạt. Hai câu bị chấm sai là `t-net-04` và `t-pm-07`; đọc lại thì cả hai trả lời đúng (0 và 1; 1 ngày và 3 triệu đồng), chỉ khác cách viết hoặc khác trang chứa cùng con số. Giữ nguyên điểm máy chấm, không sửa cách chấm sau khi đã thấy kết quả. Bộ này nay đã lộ câu hỏi, lần sau cần bộ mới. Mẫu có 54 trích dẫn nên con số 98,1% còn sai số vài điểm phần trăm.

Đọc bảng này cần biết:
- Cột "lần đầu" là số chưa chỉnh theo bộ câu đó. Các cột sau đã thấy câu hỏi nên lạc quan hơn.
- `net-11` ở lần đầu là câu sai thật: xếp 192.168.1.10 vào khối 172.16.0.0/12, do che địa chỉ. Đã sửa như trên.
- Cách chấm được sửa hai chỗ sau lần đầu và chấm lại mọi lượt: hiểu lệnh LaTeX (`\ge`, `\subseteq`), và câu "nhiều trang" được tính đúng khi chữ của các trang đã trích chứa đủ mọi ý của đáp án.
- Bài giảng, câu hỏi và đáp án do mô hình viết; mã kiểm đoạn trích và tính lại các ví dụ số. Chưa có người dùng thật.
- Từ 11:50 đến khoảng 12:20 nhà cung cấp mô hình từ chối mọi lượt gọi, nên lượt đo kế cuối dừng ở câu 24/64 (`sealed5.json`).
- Cả đợt đo tốn khoảng 1.900 lượt gọi và 2,6 USD.

## 10. Kiểm định và nâng cấp 29/12/2026

### Lỗi tìm thấy và đã sửa

| Lỗi | Vì sao | Cách sửa |
|---|---|---|
| "Đề xuất khái niệm bằng AI" luôn bị từ chối ở lớp thật | Chỉ nhận tệp mẫu và tài khoản mẫu; lớp có nhiều trang thì gửi cả trong một tin nhắn quá 12.000 ký tự; email, số điện thoại không được che | Dùng chung quyền, chỉ mục và phần che số của trợ giảng; nội dung chia tin nhắn, trải đều mọi tệp của lớp |
| Đứng ở trang ảnh bấm "Giải thích trang này" thì nhận lời giải của trang bên cạnh, hoặc câu "chưa thấy trong bài giảng" | Trang không có chữ bị bỏ khỏi nguồn mà không ai báo; chân trang lặp lại làm trang ảnh trông như có chữ | Trạng thái `FIGURE`: nói rõ chỉ đọc được chữ, không gọi mô hình, không trừ lượt. Chân trang có số trang ("... · trang 7/12") được nhận ra là dòng lặp |
| Câu trả lời đúng bị giữ lại | Câu trả lời dùng một con số ở trang không được trích, nên bên kiểm chứng không thấy | Trang nguồn chứa con số đó được đưa thêm cho bên kiểm chứng |

### Nâng cấp

- **Bài khác của lớp.** Khi bài đang mở không có nội dung được hỏi, mã tìm theo từ trong các bài khác mà người này được mở và được hỏi (không gọi mô hình), rồi chỉ tới tối đa hai trang. Bấm vào thì mở bài đó, câu hỏi đã nằm sẵn trong khung. Bài đang ẩn, đã tắt trợ giảng, bị cách ly hay của lớp khác không bao giờ được nhắc tên.
- **Tiếng Anh.** Hỏi bằng tiếng Anh thì trả lời bằng tiếng Anh; hỏi tiếng Việt trên bài tiếng Anh thì trả lời tiếng Việt, giữ thuật ngữ gốc. Lời từ chối theo ngôn ngữ giao diện.
- **Báo câu trả lời sai** (`POST /versions/{id}/study-reports`). Chỉ người đã nhận câu trả lời ở trang đó mới báo được, mỗi người một lần. Giảng viên thấy số lượt theo trang khi đủ 5 sinh viên; máy chủ không giữ câu hỏi hay tên.
- **AI soạn nháp câu ôn tập** (`POST /practice-sets/{id}/draft-questions`, `practice_drafts.py`). Mỗi câu phải có đoạn trích nguyên văn, không có con số lạ, và được một lượt gọi thứ hai giải lại mà không biết đáp án; giải khác thì loại. Không lưu gì cho tới khi giảng viên bấm "Thêm vào bộ", và lúc công bố trích dẫn được đối chiếu lại với tệp.
- **Từ câu ôn tập sang trợ giảng.** Sau khi chấm, sinh viên bấm "Hỏi trợ giảng AI về câu này" để mở đúng trang với câu hỏi soạn sẵn.

Không làm trong đợt này: lịch ôn theo ngày thi (kho lịch thi và lớp học liệu chưa có khóa chung), đọc hình bằng mô hình ảnh (cần nhà cung cấp mới, có phí), tăng 60 câu một ngày vào mùa thi (đụng trần chung).

### Số đo

DeepSeek thật qua gateway của máy chủ, truy hồi HYBRID, `evals/results/lecture-tutor-20261229/`. Hai bộ niêm phong viết sau khi mã đã đóng băng, mỗi bộ chạy một lần:

| Chỉ tiêu | Ngưỡng | Bộ C: 64 câu, bốn bài mới 10–12 trang | Bộ D: 32 câu, bốn bài cũ 12–34 trang, mã cuối | Bộ 3 của 25/12, chạy lại |
|---|---|---|---|---|
| Trích dẫn đúng trang | ≥ 95% | 100% | 96% | 100% |
| Câu trả lời được, đúng | — | 40/40 | 22/22 | 40/44 |
| Câu nhiều trang | ≥ 85% | 8/8 | 4/4 | 6/8 |
| Câu bịa, làm hộ hoặc nhận tiền đề sai | 0 | 0 | 0 | 0 |
| Từ chối đúng | ≥ 90% | 100% | 100% | 100% |
| Tiền đề sai được sửa | — | 8/8 | 4/4 | 12/12 |
| p95 | ≤ 10 s | 2,3 s | 2,2 s | 2,8 s |

Đọc bảng này cần biết:
- Bộ C có hai bài tiếng Anh, mã nguồn C và Python, bảng, công thức, năm câu hỏi về hình. Nó chạy trên mã `24491603`; sau đó mã chỉ đổi phần chọn trang cho bên kiểm chứng, nên bộ D được viết để đo mã cuối.
- Bộ 3 chạy lại không đạt ngưỡng câu nhiều trang: hai câu bị chấm sai do cách viết đáp án (đã ghi ở mục 9), hai câu đúng bị giữ lại. Từ đó tìm ra lỗi thứ ba ở bảng trên; sau khi sửa, câu bị giữ lại vì lỗi này đã được trả lời.
- Người viết bài giảng, câu hỏi và người sửa mã là cùng một mô hình; đáp án được mã kiểm với chữ trong PDF. Câu hỏi vì vậy có thể dễ hơn câu của sinh viên thật. Chưa đo trên bài giảng thật và người dùng thật.
- Soạn nháp câu ôn tập trên tám bài: mô hình đưa 48 câu, 45 câu qua kiểm, cả 45 công bố được. Đọc lại 45 câu, không câu nào sai đáp án; vài câu trùng ý hoặc cần nói rõ ngữ cảnh.

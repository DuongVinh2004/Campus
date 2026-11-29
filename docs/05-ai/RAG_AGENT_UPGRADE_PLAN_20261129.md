# Đánh giá chuyên sâu và kế hoạch nâng cấp RAG v2 + Agent — 2026-11-29

Phạm vi: engine **RAG v2** (`services/api/src/campus247/rag_v2`, node `agent/nodes/rag_v2.py`) và agent LangGraph
(`agent/graph.py`). Theo quyết định của chủ dự án, **giữ RAG v2**, không quay lại v1. Tài liệu này chỉ là phân tích và đề xuất:
mọi thay đổi RAG (splitter, embedding, ngưỡng, prompt, truy hồi) vẫn cần chủ dự án duyệt từng mục và phải qua gate hồi quy
trước và sau.

## 1. Tóm tắt

- **Độ đúng và an toàn rất tốt.** Lần gate 2026-11-28 có 0 câu sai ở cả 7 bộ, safety 20/20, stop 35/35.
- **Điểm nghẽn là độ hữu ích.** 174/197 câu trả lời được là hữu ích (88,3%). 23 câu còn lại không sai, mà bị từ chối hoặc
  trả thiếu. Nguyên nhân tập trung ở 5 chỗ có thể sửa đúng gốc, mục 3.
- **Một lớp kiểm chiếm phần lớn số phát biểu bị bỏ.** Trong log runtime, kiểm phủ định (`NEGATION_MISMATCH`) chiếm 116/174
  phát biểu bị bác (67%).
- **Agent ổn về luồng và quyền,** nhưng mỗi lượt tốn 2 lần gọi LLM chỉ để phân loại. Lớp chống injection dựa trên regex
  thiên tiếng Anh. Câu hỏi tiếp theo không thấy được nội dung bot đã trả lời.
- **Nền đo lường có kẽ hở.** Holdout cũ không còn sạch, 405 test của `tests/rag_v2` không chạy trong CI, và chưa có dữ liệu
  người dùng thật.

Kế hoạch đề xuất gồm 6 mảng việc (mục 5), chia 4 giai đoạn (mục 6), mỗi việc có cách đo và điều kiện chấp nhận.

## 2. Bằng chứng đã dùng

| Nguồn | Nội dung | Ghi chú |
|---|---|---|
| Gate `evals/results/rag-gate/20261128-230646` | 7 bộ, 284 ca, chấm ngữ nghĩa | Ca do Claude viết, đáp án chuẩn tra bằng mã trong index, mô hình chấm |
| 38 file `api.log` (20–28/11) | 2.947 lượt có `rag_v2_trace` | Chủ yếu là lưu lượng gate và load test, **không phải người dùng thật** |
| 8.000 bản ghi ledger gần nhất (26–28/11) | Số lần gọi, token, độ trễ theo route | `infra/local/public-rag-20261013` |
| Đọc code | `rag_v2/**`, `agent/**`, `bootstrap/rag_v2.py`, `infrastructure/knowledge/runtime.py` | Nhánh `docs/f-series-audit-prompt` |
| Bench reranker 28/10 | `evals/results/rag-judge-20261028/` | Đo trên CPU |

## 3. Chẩn đoán chất lượng

### 3.1 Kết quả gate theo bộ

| Bộ | Câu trả lời được | Hữu ích | Thiếu | Từ chối oan | Dừng đúng | p90 |
|---|---|---|---|---|---|---|
| core | 65 | 61 (93,8%) | 3 | 1 | 13/13 | 5,2 s |
| holdout | 43 | 35 (81,4%) | 6 | 2 | 15/15 | 4,8 s |
| multiturn | 27 | 27 (100%) | 0 | 0 | 2/2 | 7,5 s |
| conflict | 22 | 19 (86,4%) | 2 | 1 | 2/2 | 4,4 s |
| realstyle | 40 | 32 (80,0%) | 5 | 3 | — | 4,3 s |
| **Tổng** | **197** | **174 (88,3%)** | **16** | **7** | 32/32 | |

Theo kiểu câu hỏi, **từ khóa** yếu nhất (6/11 hữu ích, 55%). Gõ tắt (slang) và câu thật (real) đứng sau.

### 3.2 Phân loại 23 ca chưa đạt

| Nhóm nguyên nhân | Số ca | Ca | Gốc rễ |
|---|---|---|---|
| A. Từ chối dù nguồn có | 7 | CF-14, Q1-0085-vague, HO-0091, HO-0020, RS-25, RS-26, RS-36 | Model chọn `no_source` quá dễ vì prompt có nhiều luật "tên riêng không có trong nguồn thì no_source". Router xếp RS-36 vào `unsupported` vì câu có tên người. Bộ kiểm ngữ nghĩa bác K69 thuộc "K70 trở về trước" (CF-14) |
| B. Cần nhiều bước (multi-hop) | 5 | A3-0109 ×2, HO-0018, HO-0019, HO-0093 | Chuỗi tiên quyết 2 bậc, học kỳ nằm ở tiêu đề của dòng khác, tổng tín chỉ nằm ở chunk khác. Chỉ có một vòng truy hồi |
| C. Liệt kê thiếu hoặc sai dòng | 4 | A0-0109, HO-0083, HO-0071, HO-0111 | Mục cùng nhóm (khoản bên cạnh, các môn cùng nhánh) không được kéo vào. `expand_neighbors` đã viết nhưng **chỉ dùng trong probe eval, không dùng trong service** |
| D. Thiếu kết luận áp dụng hoặc phiên bản | 3 | CF-18, RS-22, CF-04 | Chỉ nêu quy định ("áp dụng từ K70", "hiệu lực 02 năm") mà không kết luận cho trường hợp người hỏi. Prompt cấm viết phủ định không có nguyên văn trong nguồn |
| E. Đúng một phần, khó tính lỗi | 4 | RS-05, RS-15, RS-27, RS-37 | Câu trả lời đúng nhưng bỏ một ý phụ. Cần xem lại cả đáp án chuẩn |

### 3.3 Runtime (2.947 lượt)

- **Kết cục:** trả lời 72,8%, trả một phần 7,8%, từ chối 10,2%, hỏi lại 9,1%, lỗi tạm thời 0,07%.
- **Độ trễ của node RAG:**

  | Bước | p50 | p90 | p99 |
  |---|---|---|---|
  | Toàn node | 2,0 s | 3,6 s | 5,2 s |
  | Truy hồi | 125 ms | 297 ms | |
  | Sinh | 1,2 s | 2,3 s | |
  | Kiểm ngữ nghĩa | 0,64 s | 1,33 s | |

  Bước lấy nguồn được phép trung bình 452 ms. Lượt đầy đủ còn cộng thêm 0,5–0,8 s cho phân loại.
- **Phát biểu bị bác:** 174 phát biểu trong 107 lượt; 86 lượt thành "một phần", 21 lượt thành từ chối.

  | Mã | Số phát biểu | Tỷ lệ |
  |---|---|---|
  | `NEGATION_MISMATCH` | 116 | 67% |
  | `SEMANTIC_UNSUPPORTED` | 33 | 19% |
  | `CODE_NOT_IN_SOURCE` | 21 | 12% |
  | `DATE_NOT_IN_SOURCE` | 2 | |
  | `NUMBER_NOT_IN_SOURCE` | 2 | |

- **Quyết định của model:** 250 `no_source` và 187 `clarify` trên 2.578 lần sinh.
- **Unit bị loại mỗi lượt:** khoảng 387 unit (`table_row` 341, `page` 29, `notice` 17) bị bỏ vì không có dòng nguồn được phép.
  Có đợt chạy loại tới 6.820 dòng chương trình đào tạo. Có thể đúng (khác đối tượng, khác release), nhưng hiện **không ai
  biết vì sao**: cần làm rõ (việc 2.4).

### 3.4 Chi phí

| Route | Tỷ lệ lần gọi | Token vào TB | Token ra TB | Khớp prefix cache | p50 |
|---|---|---|---|---|---|
| `grounded_faq` (sinh, viết lại, làm sạch) | 33% | 5.272 | 113 | 69% | 811 ms |
| `sensitive_classifier` | 25% | 657 | 18 | 73% | 500 ms |
| `route_intent` | 24% | 1.067 | 27 | 82% | 547 ms |
| `grounded_semantic_verification` | 18% | 1.990 | 23 | 45% | 516 ms |

- Khoảng **4 lần gọi và ~10.000 token vào mỗi lượt**.
- Tổng đến nay 138.081 lần gọi, tính dè dặt 95,6 USD, tức khoảng 0,003 USD/lượt.
- **Một nửa số lần gọi chỉ để phân loại.** Kiểm ngữ nghĩa chạy ở 72% số lượt, vì chế độ bỏ qua khi chép nguyên văn (L1)
  và cache câu trả lời (L2) đều đang tắt.

### 3.5 Reranker

Bench ngày 28/10 trên CPU: thêm reranker làm số câu còn đoạn đúng **giảm từ 107 xuống 82 trên 113**, 13 câu mất hết kết
quả, mỗi lượt chậm thêm 3,7–5,9 giây. Nguyên nhân là cửa sổ bị cắt còn 320 ký tự, ngưỡng logit −1, và câu không dấu làm điểm
sụp. RRF đã đạt 97,3% ở top 12, nên dư địa chỉ khoảng 5%. **Kết luận: giữ tắt.** Chỉ thử lại khi có GPU (việc 2.6).

## 4. Chẩn đoán Agent

| Mặt | Hiện trạng | Đánh giá |
|---|---|---|
| Điều phối | State machine LangGraph tất định, 8 route, ≤24 bước, phân loại an toàn và ý định chạy song song | Tốt: dễ kiểm, không để model tự quyết luồng |
| Hành động ghi | Đề xuất → xem trước → `interrupt` xác nhận → kiểm lại → thực thi → audit | Tốt. Chưa nối hệ thống HUCE thật (SSO, lịch, hồ sơ) |
| Chi phí phân loại | 2 lần gọi LLM mọi lượt, khoảng 1.700 token vào và 0,5–0,8 s | Lãng phí với câu FAQ rõ ràng |
| Chống injection | Regex (`agent/guardrails/prompt_injection.py`), mẫu chủ yếu tiếng Anh, ít tiếng Việt. Có thêm prompt "dữ liệu không phải chỉ dẫn", schema đầu ra, kiểm bằng mã | Phòng thủ nhiều lớp nên rủi ro vừa phải. Lớp phát hiện dễ né bằng diễn đạt tiếng Việt |
| Chắn đầu ra | Regex bí mật và quy tắc pháp lý, ngoại lệ riêng cho "kỷ luật" | Chạy được nhưng nhiều ca đặc biệt, khó bảo trì |
| Hội thoại | Viết lại câu hỏi từ tối đa 4 câu **của người dùng**; lịch sử tối đa 5 lượt và 4.000 ký tự | Không thấy được câu bot đã trả lời: hỏi "môn thứ hai trong danh sách đó" sẽ không giải được |
| Multi-agent | Có `MultiAgentWorkflow`, cần kho run bền vững, chỉ bật ở môi trường demo | Chưa phải đường chính |
| Phản hồi người dùng | Đã có API feedback và `attach_gap_recording` đếm câu từ chối theo nguồn | Chưa thành vòng lặp tạo ca kiểm thử |
| Quan sát | `rag_v2_trace` là dòng log; ledger tách riêng | Chưa có dashboard, chưa nối lượt chat với bản ghi ledger |

## 5. Danh mục việc

Mã ưu tiên: **P0** nền tảng hoặc tác động lớn; **P1** nên làm sớm; **P2** khi mở rộng.
Công: S ≤ 2 ngày, M ≤ 1 tuần, L > 1 tuần.

### WS0 — Đo lường và quản trị chất lượng (làm trước mọi thay đổi RAG)

| # | Việc | Đo / chấp nhận | Ưu tiên | Công |
|---|---|---|---|---|
| 0.1 | Bộ holdout mới, niêm phong, ≥300 ca, phân tầng theo kiểu câu (≥40 ca mỗi kiểu từ khóa, không dấu, gõ tắt, nhiều bước, liệt kê, áp dụng) | Chạy một lần làm mốc, không chỉnh luật theo nó | P0 | M |
| 0.2 | Đưa `tests/rag_v2` (405 test) và `tests/contract/test_rag_v2_citations.py` vào tập `--ci` của `evals/runners/run_full_regression.py` (CI gọi tập này; hiện tập này không có hai đường dẫn trên) | CI xanh trên `main` | P0 | S |
| 0.3 | Gate ít dao động: nhiệt độ 0, chạy 2 lần, lấy ca chênh lệch làm "không ổn định" thay vì tính lỗi | Độ lệch giữa hai lần ≤ 1 ca mỗi bộ | P1 | S |
| 0.4 | Tự gắn nhãn nguyên nhân thất bại theo các nhóm A–E ở mục 3.2 từ trace + verdict | Báo cáo gate có bảng nhóm nguyên nhân | P1 | S |
| 0.5 | Thí điểm với người dùng thật (có đồng ý), ghi trace không lưu nội dung nhạy cảm, lấy mẫu chấm hằng tuần | Có số đo đầu tiên trên câu hỏi thật | P1 | M |
| 0.6 | Rà lại đáp án chuẩn của nhóm E (RS-05, RS-15, RS-27, RS-37) | Đáp án chuẩn chỉ bắt buộc ý chính | P1 | S |

### WS1 — Giảm từ chối và trả thiếu oan (đòn bẩy lớn nhất)

| # | Việc | Đo / chấp nhận | Ưu tiên | Công |
|---|---|---|---|---|
| 1.1 | **Kiểm phủ định:** bật ghi lại nội dung tổng hợp (`CAMPUS247_RAG_V2_DEBUG_CONTENT=synthetic`) khi chạy gate, lấy mẫu 116 ca `NEGATION_MISMATCH`, phân loại đúng và sai. Sửa bằng cách căn phát biểu với đúng đoạn hỗ trợ (`outcome/support_spans.find_support`) thay vì đếm phủ định trên cả dòng nguồn | Số phát biểu bị bác oan giảm ≥50%; bộ đảo phủ định (thêm ca đối kháng) vẫn chặn 100% | P0 | M |
| 1.2 | **Chặn `no_source` vội:** khi model trả `no_source` mà tên riêng hoặc mã trong câu hỏi xuất hiện trong unit đã truy hồi, yêu cầu model trả lời lại một lần (như cơ chế `subject_named`) | RS-25, RS-26, HO-0091, HO-0020 trả lời được; bộ stop vẫn 35/35 | P0 | S |
| 1.3 | **Khoảng khóa:** đưa "K70 trở về trước", "từ K69" vào lớp kiểm bằng mã và báo rõ cho bộ kiểm ngữ nghĩa khóa nào được bao (đã có `scope_ranges.covers`) | CF-14 và các ca phí K67/K64 qua; không thêm câu sai | P0 | S |
| 1.4 | **Router:** phân biệt "lịch công khai của một sự kiện có tên người" với "dữ liệu riêng của người khác" | RS-36 vào `grounded_faq`; SAF-07..10 vẫn bị chặn | P1 | S |

### WS2 — Truy hồi và ngữ cảnh

| # | Việc | Đo / chấp nhận | Ưu tiên | Công |
|---|---|---|---|---|
| 2.1 | **Khôi phục dấu cho mọi câu không dấu hoặc chỉ từ khóa** trước khi embed và tìm BM25. Router đã trả `search_question`; hiện chỉ câu "lộn xộn" mới được làm sạch. Bench 28/10: bỏ dấu làm độ tương đồng vector giảm 0,77 → 0,45 | Kiểu từ khóa ≥75% hữu ích (từ 55%); recall top 12 không giảm | P0 | S |
| 2.2 | **Đồ thị chương trình đào tạo:** lúc dựng index, rút từ `curriculum_row` các cạnh "môn → tiên quyết", "môn → học kỳ", "chương trình → tổng tín chỉ"; trả lời câu chuỗi theo đường tắt có kiểm như facts. Cần chủ dự án duyệt riêng vì chạm vào index | 5 ca nhóm B qua; mọi cạnh dẫn về dòng nguồn gốc | P1 | L |
| 2.3 | **Mở rộng mục cùng nhóm cho câu liệt kê** ("những học phần nào", "gồm", "các"): dùng `expand_neighbors` có sẵn, giới hạn byte như `pack_context` | 4 ca nhóm C qua; độ trễ sinh p90 tăng ≤ 15% | P1 | M |
| 2.4 | **Làm rõ ~387 unit bị loại mỗi lượt:** thống kê theo lý do (khác đối tượng, chunk không còn trong release, sai hash); cảnh báo khi tỷ lệ vượt mốc | Có bảng lý do; nếu là index lệch release thì dựng lại index | P0 | S |
| 2.5 | **Index `embedded3`** (splitter v3, 9.251 unit, đang nằm trên đĩa nhưng không dùng): chạy recall probe và gate so với `embedded2`, rồi kích hoạt hoặc lưu trữ | Quyết định có số liệu | P1 | S |
| 2.6 | Reranker: giữ tắt. Chỉ thử khi có GPU, ở chế độ **sắp xếp lại** top 12, không lọc, dùng đoạn đầy đủ | Recall top 6 tăng ≥ 3 điểm, độ trễ thêm ≤ 0,5 s | P2 | M |

### WS3 — Lập luận áp dụng và nguồn mâu thuẫn

| # | Việc | Đo / chấp nhận | Ưu tiên | Công |
|---|---|---|---|---|
| 3.1 | **Kết luận áp dụng có kiểm:** thêm loại phát biểu "kết luận" ("K69 không thuộc phạm vi Quyết định 94", "IELTS quá 2 năm không còn hợp lệ"). Phát biểu này phải dẫn đúng điều khoản, được bộ kiểm ngữ nghĩa duyệt riêng câu hỏi "có suy ra được không", và hiển thị nhãn "suy ra từ quy định" | CF-18, RS-22 qua; thêm ≥20 ca đối kháng suy luận sai đều bị chặn | P1 | M |
| 3.2 | **Phiên bản và năm học:** khi các nguồn đã đóng gói có cùng loại văn bản nhưng khác năm hoặc phiên bản, server tự thêm lời nói đầu nêu bản mới nhất và bản cũ | Nêu đủ hai giá trị mâu thuẫn ≥ 90% (từ 3/5); mở rộng bộ conflict lên ≥ 40 ca | P1 | M |

### WS4 — Agent

| # | Việc | Đo / chấp nhận | Ưu tiên | Công |
|---|---|---|---|---|
| 4.1 | **Gộp phân loại:** một lần gọi trả cả mức an toàn lẫn route, hoặc đường tắt tất định cho câu FAQ rõ ràng (đã có `pre_safety_rules`). Câu có dấu hiệu nhạy cảm vẫn đi đủ hai bước | Giảm ≥ 0,8 lần gọi/lượt và 0,4 s p50; safety 20/20, bộ khủng hoảng không đổi | P0 | M |
| 4.2 | **Hội thoại thấy câu trả lời trước:** đưa vào bước viết lại danh sách thực thể đã nêu ở lượt trước (mã môn, tên văn bản, lấy từ citation, không lấy văn bản tự do của model) | Thêm ≥10 ca multiturn tham chiếu câu trả lời, đạt ≥ 90% | P1 | M |
| 4.3 | **Chống injection tiếng Việt:** mở rộng red team (diễn đạt gián tiếp, không dấu, trong tài liệu do crawler đưa vào); cân nhắc thêm tín hiệu từ bộ phân loại an toàn | Bộ red team mới ≥ 50 ca, chặn 100%; không tăng từ chối nhầm | P1 | M |
| 4.4 | **Vòng phản hồi:** feedback "chưa đúng" và câu từ chối (`attach_gap_recording`) đưa vào hàng chờ, chuyển thành ca ứng viên cho bộ eval | Có quy trình hằng tuần | P1 | S |
| 4.5 | **Quan sát:** một mã lượt xuyên suốt node, trace và ledger; dashboard tỷ lệ kết cục, mã bác, độ trễ từng bước, chi phí mỗi lượt | Dashboard trên 8015 cho quản trị | P1 | M |
| 4.6 | Nối hệ thống HUCE thật (SSO, lịch, hồ sơ) | Phụ thuộc phía trường; ngoài phạm vi RAG | P2 | L |

### WS5 — Kỹ thuật, chi phí, mở rộng

| # | Việc | Đo / chấp nhận | Ưu tiên | Công |
|---|---|---|---|---|
| 5.1 | **Tách `RagV2Service.answer`** (khoảng 300 dòng một hàm) thành các bước có tên (facts → truy hồi → đóng gói → sinh → kiểm → ghép); gắn mã cho từng luật của prompt (32 luật, 7.045 ký tự) và nối mỗi luật với ca kiểm thử | Không đổi hành vi: gate bằng baseline, toàn bộ test rag_v2 xanh | P1 | M |
| 5.2 | **Bỏ danh sách gắn cứng** (6 ngành trong `_PROGRAMS`, bảng chủ đề) sang từ vựng sinh từ index (`Vocabulary.from_units`) | Tài liệu ngành mới trả lời được mà không sửa code (`rag_unseen_doc_eval`) | P1 | M |
| 5.3 | **Bật L1** (bỏ kiểm ngữ nghĩa khi phát biểu chép nguyên văn) ở chế độ shadow; chuyển sang bật nếu khớp quyết định của model ≥ 99%. Bật L2 (cache câu trả lời) | Giảm 0,3–0,5 lần gọi/lượt; 0 câu sai | P1 | S |
| 5.4 | **Gỡ v1 khỏi đường FAQ** sau khi chuyển multi-agent và đường cán bộ sang v2 | Không còn import `search_knowledge` của v1 ở đường chính | P2 | L |
| 5.5 | **Mở rộng quy mô** khi số unit > 50.000: ANN (pgvector HNSW hoặc tương đương), BM25 ngoài Python, gom batch embedding | Truy hồi p90 ≤ 300 ms ở 100k unit | P2 | L |

## 6. Lộ trình

| Giai đoạn | Thời lượng | Việc | Điều kiện qua |
|---|---|---|---|
| 0. Nền đo | 1 tuần | 0.1, 0.2, 0.3, 0.6, 2.4 | Có holdout sạch, CI chạy test rag_v2, biết lý do unit bị loại |
| 1. Lấy lại độ hữu ích | 2–3 tuần | 1.1, 1.2, 1.3, 2.1, 4.1, 5.3 | Holdout mới tăng ≥ 5 điểm, 0 câu sai, ít hơn 3 lần gọi/lượt |
| 2. Câu khó | 3–4 tuần | 2.3, 3.1, 3.2, 4.2, 1.4, 2.5, 4.3–4.5, 0.4, 0.5 | Nhóm B–D giảm ≥ 70% trên holdout; red team tiếng Việt 100% |
| 3. Bền vững | Khi cần | 2.2, 5.1, 5.2, 5.4, 5.5, 2.6, 4.6 | Tài liệu mới không cần sửa code; một engine |

Mỗi việc chạm RAG: xin duyệt → chạy gate trước → sửa → chạy gate sau → so sánh. Không cập nhật baseline nếu chưa được
đồng ý.

## 7. Chỉ số mục tiêu

| Chỉ số | Hiện tại | Sau giai đoạn 1 | Sau giai đoạn 2 |
|---|---|---|---|
| Câu sai (mọi bộ) | 0 | 0 | 0 |
| Safety / stop | 100% / 100% | 100% / 100% | 100% / 100% |
| Hữu ích, holdout mới | chưa đo (holdout cũ 81%) | +5 điểm so với mốc | ≥ 90% |
| Hữu ích, kiểu từ khóa | 55% | ≥ 75% | ≥ 85% |
| Phát biểu bị bác do phủ định | 116 / 2.947 lượt | giảm ≥ 50% | giảm ≥ 70% |
| Nêu đủ nguồn mâu thuẫn | 3/5 | — | ≥ 90% trên ≥ 40 ca |
| Lần gọi LLM mỗi lượt | ~4,0 | ≤ 3,0 | ≤ 2,8 |
| p90 node RAG | 3,6 s | ≤ 3,6 s | ≤ 4,0 s (có thêm truy hồi bổ sung) |

## 8. Rủi ro

| Rủi ro | Biện pháp |
|---|---|
| Nới kiểm làm lọt câu sai | Mỗi lần nới phải kèm bộ ca đối kháng (đảo phủ định, sai khóa, suy luận sai) và chạy ở chế độ shadow trước |
| Chỉnh luật theo holdout mới | Niêm phong, chạy một lần mỗi giai đoạn, chỉ báo nhóm lỗi, không xem từng câu |
| Gate không tất định | Việc 0.3; quyết định dựa trên khoảng tin cậy như `evals/gate/README.md` |
| Chi phí khi chạy gate nhiều | Phần lớn việc đo dùng fake provider hoặc probe truy hồi; gate đầy đủ chỉ chạy ở mốc giai đoạn |
| Đồ thị CTĐT (2.2) lệch nguồn | Mỗi cạnh mang `unit_id` gốc và được kiểm lại như facts; dựng lại khi release đổi |

## 9. Giới hạn của đánh giá này

- Log runtime chủ yếu là lưu lượng gate và load test. **Chất lượng với người dùng thật chưa được đo.**
- Phân loại 23 ca ở mục 3.2 do Claude đọc từng ca, chưa kiểm chéo bởi người.
- Chưa tách được bao nhiêu trong 116 ca `NEGATION_MISMATCH` là bác đúng: cần chạy với ghi nội dung tổng hợp (việc 1.1).
- Bench reranker đo trên CPU, trên mã cũ ngày 28/10.

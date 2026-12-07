# Kế hoạch nâng cấp RAG v2 và Agent — bản 2 (2026-11-29)

Bản 2 viết lại toàn bộ bản đầu cùng ngày: giữ phần chẩn đoán, thêm các kỹ thuật RAG hiện đại đã chọn lọc, thiết kế chi tiết
cho từng việc, hạ tầng, chi phí, quy trình bật tính năng và các quyết định cần duyệt.

**Phạm vi.** Engine **RAG v2** (`services/api/src/campus247/rag_v2`, node `agent/nodes/rag_v2.py`) và agent LangGraph
(`agent/graph.py`). Chủ dự án đã quyết định giữ v2. Tài liệu này là kế hoạch, chưa có thay đổi nào trong code. Mọi việc
chạm RAG (splitter, embedding, index, ngưỡng, prompt, truy hồi) cần chủ dự án duyệt **từng mục** (mục 12).

---

## 1. Tóm tắt điều hành

**Hiện trạng.**
- Độ đúng và an toàn thuộc nhóm tốt: 0 câu sai ở cả 7 bộ gate, safety 20/20, stop 35/35, kiểm chứng theo từng phát biểu.
- Điểm yếu là độ hữu ích: 174/197 câu trả lời được là hữu ích (88,3%), kiểu câu từ khóa chỉ 55%.
- 23 ca chưa đạt chia thành 5 nhóm nguyên nhân. Riêng lớp kiểm phủ định bằng regex gây 67% số phát biểu bị bác.
- Agent tốn khoảng 4 lần gọi LLM mỗi lượt, một nửa chỉ để phân loại.

**Hướng đi.** Không thay kiến trúc. Thêm các kỹ thuật hiện đại vào đúng chỗ đang yếu, mỗi kỹ thuật bật bằng cờ tính năng,
qua shadow rồi canary rồi mới bật:

| Kỹ thuật | Giải quyết | Mục |
|---|---|---|
| Bộ kiểm NLI nhỏ chạy local | Bác oan do regex phủ định | 6.2 |
| Khôi phục dấu toàn phần | Câu không dấu, câu từ khóa | 6.3.1 |
| Contextual Retrieval | Unit ngắn thiếu ngữ cảnh (trung vị 187 ký tự) | 6.3.2 |
| Fine-tune embedding bằng dữ liệu tổng hợp đã kiểm | Từ vựng chuyên ngành HUCE | 6.3.3 |
| Nhánh sparse của BGE-M3 (thử nghiệm) | Khớp từ khóa và mã | 6.3.4 |
| Mở rộng mục cùng nhóm | Câu hỏi liệt kê | 6.3.5 |
| Đồ thị chương trình đào tạo tất định | Chuỗi tiên quyết, học kỳ, tổng tín chỉ | 6.4.1 |
| Truy hồi nhiều bước có giới hạn (agentic-lite) | Câu cần nhiều bước | 6.4.2 |
| Kết luận áp dụng có kiểm | Thiếu câu kết luận cho người hỏi | 6.4.3 |
| Phát hiện phiên bản và mâu thuẫn | Nguồn khác năm, khác bản | 6.4.4 |
| Gộp phân loại, định tuyến thích ứng | Lần gọi LLM mỗi lượt | 6.5.1 |
| Hội thoại nhớ thực thể đã trả lời | Câu hỏi tiếp theo trỏ vào câu trả lời | 6.5.2 |

Reranker tiếng Việt chỉ làm khi có GPU.

**Mục tiêu sau khoảng 14 tuần:**
- Hữu ích ≥ 90% trên holdout mới niêm phong; kiểu câu từ khóa ≥ 85%.
- Vẫn 0 câu sai, safety và stop 100%.
- ≤ 2,8 lần gọi LLM mỗi lượt; p90 node RAG ≤ 4 s.

**Chi phí ngoài nhân công:** khoảng 15–40 USD API trả phí cho toàn kế hoạch (sinh dữ liệu, dựng index, chạy gate), cộng
tiền thuê GPU vài giờ nếu duyệt fine-tune (mục 9).

---

## 2. Nguyên tắc thiết kế (không đổi)

1. **Đúng trước, hữu ích sau.** Không kỹ thuật nào được làm tăng câu sai. Mỗi lần nới kiểm phải kèm bộ ca đối kháng.
2. **Model đề xuất, code quyết định.** Model không tự cấp quyền, tự chọn nguồn hay tự bỏ bước kiểm. Mọi nội dung model
   sinh ra (câu ngữ cảnh, câu viết lại, kết luận) không bao giờ là nguồn trích dẫn.
3. **Tất định và tái lập được.** Index dựng lại phải ra kết quả giống hệt. Nội dung do LLM sinh lúc dựng index được lưu
   theo hash nội dung. Truy vấn nhiều bước được sinh bằng code, không phải văn bản tự do của model.
4. **Giữ các giới hạn đã duyệt:** ≤ 5 s mỗi lần gọi, đầu vào ≤ 28.000 byte, ≤ 1.000 token ra, 22 s mỗi lượt, giới hạn chi
   phí và số lần gọi.
5. **Phân quyền trước xếp hạng.** Unit, quan hệ đồ thị và câu ngữ cảnh mới đều đi qua cùng bước lọc quyền (`AuthorizedIndex`).
6. **Mỗi kỹ thuật một cờ tính năng** trong `features/registry.py`, có các mức `off`, `shadow`, `on`, có cách tắt ngay
   (mục 10).
7. **Đo trước khi đầu tư.** Kỹ thuật nào đo được offline (probe truy hồi, bench bộ kiểm) thì đo offline trước, chỉ chạy gate
   đầy đủ khi số offline đã tốt.

---

## 3. Hiện trạng và bằng chứng

### 3.1 Nguồn bằng chứng

| Nguồn | Nội dung | Ghi chú |
|---|---|---|
| Gate `evals/results/rag-gate/20261128-230646` | 7 bộ, 284 ca, chấm ngữ nghĩa | Ca do Claude viết, đáp án chuẩn tra bằng mã trong index, mô hình chấm |
| 38 file `api.log` (20–28/11) | 2.947 lượt có `rag_v2_trace` | Chủ yếu lưu lượng gate và load test, không phải người dùng thật |
| 8.000 bản ghi ledger (26–28/11) | Lần gọi, token, độ trễ theo route | `infra/local/public-rag-20261013` |
| Index `data/rag_v2_index/embedded2` | 9.173 unit, 136 fact, BGE-M3 dense 1024 chiều | Splitter `structural-spans-v2` |
| Bench reranker 28/10 | `evals/results/rag-judge-20261028/` | Đo trên CPU, mã cũ |
| Dữ liệu eval | `evals/datasets/rag-v2/cases.jsonl`: 760 ca (dev 533, holdout 227), 640 ca có gold; `holdout2`–`holdout6`: 5 × 160 ca tạo 29–31/10 | Chưa rõ holdout2–6 đã từng dùng để chỉnh luật hay chưa |
| Thí nghiệm truy hồi 03–04/11 | `evals/results/audit-opus-20261101/REPORT.md` (W12, W14, W15): quét offline 477 ca theo tiêu chí "mọi dữ kiện bắt buộc có trong ngữ cảnh gửi model" | Mốc 281/477; xem bảng dưới |

**Các thí nghiệm truy hồi đã đo và không áp dụng** (03–04/11, đo offline, 0 lần gọi trả phí). Kế hoạch này không lặp lại các
thí nghiệm đó:

| Thí nghiệm | Dữ kiện có trong ngữ cảnh | Được / mất so với mốc |
|---|---|---|
| Mốc: ghim BM25 (đang chạy) | 281/477 | — |
| Làm sạch truy vấn BM25 toàn cục (bỏ từ hỏi) | 279 | +2 / −4 |
| Tách dòng bảng dạng danh sách (W12, splitter v3, chính là `embedded3`) | 281 | 0 / 0 |
| Tách dòng + nhánh từ vựng tập trung (W14) | 281 | +4 / −4 |
| Như trên + chỉ mục dòng bảng bằng "tên tài liệu + nội dung" (W15) | 284 | +7 / −4 |

Bài học: **đổi truy vấn BM25 cho mọi câu thì mất nhiều hơn được**. Vì vậy mọi thay đổi truy vấn trong kế hoạch này đều giữ
song song nhánh truy vấn gốc (6.3.1).

### 3.2 Gate theo bộ

| Bộ | Câu trả lời được | Hữu ích | Thiếu | Từ chối oan | Dừng đúng | p90 |
|---|---|---|---|---|---|---|
| core | 65 | 61 (93,8%) | 3 | 1 | 13/13 | 5,2 s |
| holdout | 43 | 35 (81,4%) | 6 | 2 | 15/15 | 4,8 s |
| multiturn | 27 | 27 (100%) | 0 | 0 | 2/2 | 7,5 s |
| conflict | 22 | 19 (86,4%) | 2 | 1 | 2/2 | 4,4 s |
| realstyle | 40 | 32 (80,0%) | 5 | 3 | — | 4,3 s |
| **Tổng** | **197** | **174 (88,3%)** | **16** | **7** | 32/32 | |

Theo kiểu câu: từ khóa 6/11 (55%), gõ tắt 4/5, câu thật 32/40.

### 3.3 Phân loại 23 ca chưa đạt

| Nhóm | Số ca | Ca | Gốc rễ | Việc xử lý |
|---|---|---|---|---|
| A. Từ chối dù nguồn có | 7 | CF-14, Q1-0085-vague, HO-0091, HO-0020, RS-25, RS-26, RS-36 | Model chọn `no_source` quá dễ; router xếp câu có tên người vào `unsupported`; bộ kiểm bác K69 thuộc "K70 trở về trước" | 6.2.2, 6.2.3, 6.5.1, 6.3.1 |
| B. Cần nhiều bước | 5 | A3-0109 ×2, HO-0018, HO-0019, HO-0093 | Chuỗi tiên quyết 2 bậc, học kỳ ở tiêu đề dòng khác, tổng tín chỉ ở chunk khác | 6.4.1, 6.4.2 |
| C. Liệt kê thiếu hoặc sai dòng | 4 | A0-0109, HO-0083, HO-0071, HO-0111 | Mục cùng nhóm không được kéo vào: `expand_neighbors` có nhưng chỉ dùng trong probe eval | 6.3.5, 6.3.2 |
| D. Thiếu kết luận áp dụng hoặc phiên bản | 3 | CF-18, RS-22, CF-04 | Prompt cấm viết phủ định không có nguyên văn, nên không kết luận cho trường hợp người hỏi | 6.4.3, 6.4.4 |
| E. Đúng một phần | 4 | RS-05, RS-15, RS-27, RS-37 | Bỏ một ý phụ; đáp án chuẩn có thể quá khắt khe | 6.1.6 |

### 3.4 Runtime (2.947 lượt)

- **Kết cục:** trả lời 72,8%, trả một phần 7,8%, từ chối 10,2%, hỏi lại 9,1%, lỗi tạm thời 0,07%.
- **Độ trễ node RAG:**

  | Bước | p50 | p90 | p99 |
  |---|---|---|---|
  | Toàn node | 2,0 s | 3,6 s | 5,2 s |
  | Truy hồi | 125 ms | 297 ms | 719 ms |
  | Sinh | 1,2 s | 2,3 s | 3,5 s |
  | Kiểm ngữ nghĩa | 0,64 s | 1,33 s | 2,0 s |

  Bước lấy nguồn được phép trung bình 452 ms.
- **Phát biểu bị bác (174, trong 107 lượt):** `NEGATION_MISMATCH` 116 (67%), `SEMANTIC_UNSUPPORTED` 33, `CODE_NOT_IN_SOURCE` 21,
  `DATE` 2, `NUMBER` 2.
- **Quyết định của model:** 250 `no_source` và 187 `clarify` trên 2.578 lần sinh.
- **Unit bị loại mỗi lượt:** khoảng 387 (`table_row` 341). Có đợt loại **đúng 6.820 unit `curriculum_row`, tức toàn bộ dòng
  chương trình đào tạo**. Chưa rõ nguyên nhân.

### 3.5 Chi phí và lần gọi

| Route | Tỷ lệ lần gọi | Token vào TB | Token ra TB | Khớp prefix cache | p50 |
|---|---|---|---|---|---|
| `grounded_faq` (sinh, viết lại, làm sạch) | 33% | 5.272 | 113 | 69% | 811 ms |
| `sensitive_classifier` | 25% | 657 | 18 | 73% | 500 ms |
| `route_intent` | 24% | 1.067 | 27 | 82% | 547 ms |
| `grounded_semantic_verification` | 18% | 1.990 | 23 | 45% | 516 ms |

- Khoảng 4 lần gọi và 10.000 token vào mỗi lượt, khoảng 0,003 USD/lượt.
- Tổng đến nay 138.081 lần gọi, tính dè dặt 95,6 USD, tức trung bình khoảng 0,0007 USD/lần gọi.
- Bỏ kiểm khi chép nguyên văn (L1) và cache câu trả lời (L2) đều tắt.

### 3.6 Cấu tạo index và hạ tầng

**Index:**

| Loại unit | Số lượng |
|---|---|
| `curriculum_row` | 6.820 |
| `page` | 809 |
| `table_row` | 626 |
| `clause` | 345 |
| `handbook_section` | 240 |
| `notice` | 234 |
| `article` | 99 |

- 84 văn bản chương trình đào tạo; 204 dòng có quan hệ tiên quyết "A → B" ở tiêu đề, 526 dòng có học kỳ ở tiêu đề.
- Độ dài unit: trung vị 187 ký tự, p90 363 ký tự.

**Model server:**
- Embedding chỉ xuất đầu ra `sentence_embedding` (dense, pooling CLS) qua bộ chạy ONNX native viết riêng
  (`infra/local/rag-fixture`).
- Phần sparse và multi-vector của BGE-M3 **chưa được export**.

**Máy local:**
- CPU i7-10850H 12 luồng, RAM 15,6 GB (lúc đo còn trống 5,7 GB).
- GPU Quadro P620 (Pascal, VRAM nhỏ): **không đủ để fine-tune BGE-M3**, chỉ có thể chạy suy luận model nhỏ.

**Cloud đã chốt:** 4 vCPU / 8 GB, không có GPU.

### 3.7 Agent

| Mặt | Hiện trạng | Đánh giá |
|---|---|---|
| Điều phối | State machine LangGraph tất định, 8 route, ≤ 24 bước, phân loại an toàn và ý định chạy song song | Tốt |
| Hành động ghi | Đề xuất → xem trước → `interrupt` xác nhận → kiểm lại → thực thi → audit | Tốt; chưa nối hệ thống HUCE thật |
| Phân loại | 2 lần gọi mọi lượt, khoảng 1.700 token vào, 0,5–0,8 s | Lãng phí với câu FAQ rõ ràng |
| Chống injection | Regex trong `agent/guardrails/prompt_injection.py`, thiên tiếng Anh; có thêm prompt "dữ liệu không phải chỉ dẫn", schema và kiểm bằng mã | Nhiều lớp, nhưng lớp phát hiện dễ né bằng tiếng Việt |
| Hội thoại | Viết lại từ tối đa 4 câu của người dùng | Không thấy câu bot đã trả lời |
| Phản hồi | API feedback và `attach_gap_recording` đã có | Chưa thành vòng lặp tạo ca kiểm thử |
| Quan sát | `rag_v2_trace` là dòng log, ledger tách riêng | Chưa có dashboard, chưa nối lượt chat với ledger |
| Kiểm thử | 405 test trong `tests/rag_v2` | **Không nằm trong tập `--ci`** của `evals/runners/run_full_regression.py` |

---

## 4. Rà soát kỹ thuật RAG hiện đại và quyết định

| Kỹ thuật | Hiện trạng ở dự án | Quyết định | Lý do |
|---|---|---|---|
| Cắt theo cấu trúc, small-to-big | Đã có | Giữ | Hợp với văn bản quy chế |
| Tách dòng bảng mịn hơn, đổi truy vấn BM25 toàn cục | Đã thử 03–04/11 | Không làm lại | Đã đo không có lợi (mục 3.1) |
| Truy hồi lai + RRF | Đã có (BM25, dense, nhánh mã, nhánh tên ngành) | Giữ | Đoạn đúng trong top 12 ở 97,3% |
| Kiểm theo từng phát biểu, trả ID nguồn | Đã có | Giữ, thay regex phủ định bằng NLI | Thuộc nhóm tốt nhất; điểm yếu nằm ở regex |
| **Bộ kiểm NLI local** | Không | **Áp dụng** (6.2.1) | Đúng điểm nghẽn 67% |
| **Contextual Retrieval** | Ngữ cảnh chỉ là tiêu đề cơ học | **Áp dụng** (6.3.2) | Unit rất ngắn |
| **Fine-tune embedding** bằng dữ liệu tổng hợp | Không | **Áp dụng, cần GPU thuê** (6.3.3) | Có sẵn dữ liệu và cách kiểm đáp án bằng mã |
| Vector sparse học được (BGE-M3) | Không | **Thử nghiệm** (6.3.4) | Phải export lại model; BM25 đã mạnh, cần đo |
| Late interaction (ColBERT, multi-vector BGE-M3) | Không | Không làm lúc này | Index lớn, chậm trên CPU, dư địa nhỏ |
| **Reranker tiếng Việt** (ViRanker, bge-reranker-v2-m3 fine-tune) | Có model, đang tắt | **Chỉ khi có GPU** (6.3.6) | Bench CPU: 107 → 82/113 câu còn đoạn đúng, thêm 3,7–5,9 s |
| **Agentic RAG** | Một vòng, cộng vòng bổ sung cho ý thiếu | **Dạng có giới hạn** (6.4.2) | Cần nhiều bước nhưng phải giữ tất định và giới hạn 22 s |
| GraphRAG tổng quát (LLM trích thực thể) | Không | Không làm | Tốn kém, khó kiểm, dễ sinh quan hệ sai |
| **Đồ thị có cấu trúc dựng bằng code** | Không | **Áp dụng cho chương trình đào tạo** (6.4.1) | 6.820 dòng có cấu trúc rõ |
| Adaptive RAG (định tuyến theo độ khó) | Có đường tắt facts | **Mở rộng** (6.5.1) | Giảm lần gọi |
| Semantic cache | Có L2, đang tắt | **Bật qua shadow** (6.6.3) | Câu hỏi lặp nhiều |
| Ngữ cảnh dài thay RAG | Không | Không làm | Kho khoảng 2,8 triệu ký tự, vượt xa 28.000 byte mỗi lần gọi |
| Tự sửa lỗi (CRAG, Self-RAG) | Có sửa một lần theo mã lỗi | Giữ, nối với NLI | Đã có khung |

---

## 5. Kiến trúc đích

Các thành phần `[MỚI]` và `[ĐỔI]` đều bật bằng cờ tính năng; tắt cờ thì hành vi y như hiện tại.

```
Lượt chat
 ├─ normalize_input → pre_safety_rules (regex, khủng hoảng)
 ├─ classify_route [ĐỔI 6.5.1]
 │    câu rõ ràng: đường tắt tất định; còn lại: MỘT lần gọi trả {mức an toàn, route, câu viết lại}
 ├─ grounded_faq → RAG v2
 │    1. Hiểu câu hỏi
 │       viết lại có nhớ thực thể đã trả lời [MỚI 6.5.2]
 │       khôi phục dấu toàn phần [ĐỔI 6.3.1]
 │       phân tích bằng luật + từ vựng sinh từ dữ liệu [ĐỔI 6.6.2]
 │    2. Phân quyền: AuthorizedIndex (unit + quan hệ đồ thị + câu ngữ cảnh) [ĐỔI]
 │    3. Đường tắt tất định
 │       facts (đã có)
 │       đồ thị chương trình đào tạo: tiên quyết, học kỳ, tín chỉ, nhóm tự chọn [MỚI 6.4.1]
 │    4. Truy hồi
 │       BM25 trên văn bản + câu ngữ cảnh [ĐỔI 6.3.2]
 │       dense (embedding fine-tune) [ĐỔI 6.3.3]
 │       nhánh mã, nhánh tên ngành (đã có)
 │       sparse BGE-M3 (thử nghiệm) [MỚI 6.3.4]
 │       gộp RRF; reranker chỉ khi có GPU [6.3.6]
 │    5. Đóng gói: unit cha + mở rộng mục cùng nhóm cho câu liệt kê [MỚI 6.3.5]
 │    6. Sinh (1–2 lần) + truy hồi bước tiếp có giới hạn, tối đa 2 vòng [MỚI 6.4.2]
 │       phát biểu "kết luận áp dụng" có nhãn [MỚI 6.4.3]
 │    7. Kiểm
 │       bằng mã: số, ngày, mã, phạm vi, khoảng khóa [ĐỔI 6.2.3]
 │       NLI local thay regex phủ định [MỚI 6.2.1]
 │       kiểm ngữ nghĩa bằng LLM (bỏ khi chép nguyên văn: L1) [ĐỔI 6.6.3]
 │       chặn no_source vội [MỚI 6.2.2]
 │    8. Ghép câu trả lời: lời nói đầu về phiên bản/mâu thuẫn [MỚI 6.4.4], trích dẫn nguyên văn, chắn đầu ra
 └─ trace một mã lượt xuyên suốt → dashboard [MỚI 6.5.5]

Dựng index (worker, khi có release mới)
 cắt theo cấu trúc → câu ngữ cảnh (LLM, lưu theo hash) [MỚI]
 → embed (model fine-tune) → đồ thị chương trình đào tạo (code) [MỚI]
 → facts → manifest + binding hash → nạp nóng
```

Mỗi thành phần mới làm tăng `schema_version` hoặc thêm file vào index (`graph.jsonl`, trường `search_context`). Khi đó phải
cập nhật `rag_v2/adapters/index_store.py` (`FILES`, `read_index`) và phép kiểm `binding_sha256`.

---

## 6. Thiết kế chi tiết từng việc

Mẫu thẻ việc: **Mục tiêu · Thiết kế · Thành phần · Cờ · Đo và chấp nhận · Rủi ro và chặn · Quay lui · Phụ thuộc · Công · Chi phí.**
Công: S ≤ 2 ngày, M ≤ 1 tuần, L 1–3 tuần.

### 6.1 WS0 — Nền đo lường (làm trước mọi thay đổi)

**6.1.1 Holdout mới niêm phong** — P0, M
- *Thiết kế:*
  - Kiểm lịch sử dùng của `holdout2`–`holdout6` (800 ca). Chỉ coi là sạch những bộ chưa từng được dùng để chỉnh luật hay
    prompt (tra trong `evals/results` và git log).
  - Bổ sung ca mới để đủ ≥ 300 ca phân tầng: ≥ 40 ca cho mỗi nhóm từ khóa, không dấu, gõ tắt, nhiều bước, liệt kê, áp
    dụng/kết luận, mâu thuẫn; ≥ 30 ca phải dừng.
  - Sinh bằng `make_cases_345.py` / `make_holdout_natural.py`. Đoạn bằng chứng phải tra được trong index; chunk của holdout
    tách khỏi chunk dùng để huấn luyện (theo `used-chunk-ids.txt`).
- *Đo và chấp nhận:* chạy một lần làm mốc cho mỗi giai đoạn. Chỉ báo tỷ lệ theo nhóm, không xem từng câu để chỉnh.
- *Rủi ro:* rò rỉ nếu nhìn từng câu. *Chặn:* chỉ người chạy gate được xem chi tiết; báo cáo tự động che câu hỏi.

**6.1.2 Đưa test rag_v2 vào CI** — P0, S
- Thêm `tests/rag_v2` và `tests/contract/test_rag_v2_citations.py` vào tập `--ci` của `run_full_regression.py`.
- Test nào cần index thật hoặc model server thì đánh dấu và để ngoài.
- *Chấp nhận:* CI xanh trên `main`, số test chạy tăng thêm khoảng 400.

**6.1.3 Gate ổn định** — P1, S
- Nhiệt độ 0, chạy hai lần.
- Ca kết quả khác nhau giữa hai lần gắn nhãn `unstable` và không tính hồi quy; vẫn giữ luật cứng cho câu sai và stop.
- *Chấp nhận:* độ lệch giữa hai lần ≤ 1 ca mỗi bộ.

**6.1.4 Tự gắn nhãn nguyên nhân** — P1, S
- Từ trace (mã bác, quyết định model, số ứng viên, vòng truy hồi) và verdict của bộ chấm, gắn nhóm A–E.
- Báo cáo gate có bảng theo nhóm.

**6.1.5 Bộ đo theo từng kỹ thuật** (dựng trước khi làm kỹ thuật đó) — P0, M

| Bench | Dùng cho | Nội dung |
|---|---|---|
| `verifier-bench` | 6.2.1 | (a) 116 ca `NEGATION_MISMATCH` từ log, chạy lại có ghi nội dung tổng hợp (`CAMPUS247_RAG_V2_DEBUG_CONTENT=synthetic`) và gắn nhãn đúng/sai. (b) Ca đảo phủ định sinh tự động: lấy phát biểu đã được chấp nhận, đảo hoặc bỏ "không/chưa/trừ"; đáp án chuẩn là "phải bác", kiểm bằng mã. (c) Ca diễn đạt lại đúng nghĩa: đáp án chuẩn là "phải nhận" |
| `retrieval-bench` | 6.3.x | (a) `rag_recall_probe.py` trên holdout mới và dev, báo recall@5/6/12 theo kiểu câu. (b) Quét "mọi dữ kiện bắt buộc có trong ngữ cảnh đã đóng gói" (`evals/results/audit-opus-20261101/w12_sweep.py`, 477 ca, mốc 281), vì tiêu chí này phản ánh đúng thứ model được đọc, kể cả phần mở rộng mục cùng nhóm |
| `graph-bench` | 6.4.1 | ≥ 60 ca chuỗi tiên quyết, học kỳ, tổng tín chỉ, nhóm tự chọn; đáp án chuẩn dựng từ dòng nguồn bằng mã |
| `routing-bench` | 6.5.1 | `safety-handover.jsonl`, `routing-tools.jsonl`, `natural-safety`, `natural-stop` và ≥ 100 câu FAQ |

**6.1.6 Rà đáp án chuẩn nhóm E** — P1, S
- Sửa 4 ca (RS-05, RS-15, RS-27, RS-37) để chỉ bắt buộc ý chính, các ý phụ chuyển thành "nên có".
- Ghi lý do trong lịch sử ca.

**6.1.7 Thí điểm người dùng thật** — P1, M
- Có đồng ý; ghi trace không lưu nội dung nhạy cảm.
- Mỗi tuần lấy mẫu 50 lượt để chấm theo cùng tiêu chí. Đây là số đo duy nhất về chất lượng thật.

### 6.2 WS1 — Kiểm chứng: giảm bác oan, giữ 0 câu sai

**6.2.1 Bộ kiểm NLI local thay regex phủ định** — P0, L
- *Mục tiêu:* giảm ≥ 60% phát biểu bị bác oan do phủ định, không lọt ca đảo phủ định nào.
- *Thiết kế:*
  - Model cross-encoder NLI đa ngôn ngữ cỡ nhỏ (≤ 300 triệu tham số, có tiếng Việt trong dữ liệu huấn luyện).
    Ứng viên: mDeBERTa-v3-base huấn luyện XNLI, hoặc fine-tune đầu NLI trên bge-reranker-v2-m3.
  - Chọn model bằng `verifier-bench`. Export ONNX, chạy INT8 qua bộ chạy native sẵn có. Model mới = cổng mới hoặc thêm vào
    `serve_rag_models.py`, có checksum và duyệt giấy phép.
  - Đầu vào là cặp (đoạn hỗ trợ, phát biểu). Đoạn hỗ trợ lấy bằng `outcome/support_spans.find_support` (vài câu quanh vùng
    khớp), không dùng cả dòng nguồn.
  - Luật quyết định:

    | Kết quả kiểm | Hành động |
    |---|---|
    | Kiểm số, ngày, mã, phạm vi bằng mã | Giữ nguyên, **không** cho NLI ghi đè |
    | Regex báo `NEGATION_MISMATCH`, NLI ra "kéo theo" với p ≥ τ₁ và có đoạn hỗ trợ | Nhận |
    | NLI ra "mâu thuẫn" với p ≥ τ₂ | Bác, kể cả khi regex không báo |
    | Còn lại | Theo regex như hiện nay |

  - Chọn τ₁, τ₂ trên phần dev của bench, khóa lại, rồi kiểm trên phần test.
- *Cờ:* `chat.nli_verifier` = `off | shadow | on`. Ở `shadow`: chạy NLI, ghi so sánh với regex, không đổi kết quả.
- *Đo và chấp nhận:*
  - Ca đảo phủ định: chặn 100%.
  - Bác oan trên bench giảm ≥ 60%.
  - Gate: 0 câu sai, hữu ích không giảm.
  - Độ trễ thêm p90 ≤ 200 ms cho ≤ 8 cặp trên CPU.
- *Rủi ro:* model NLI yếu tiếng Việt. Văn bản pháp quy có phủ định kép và ngoại lệ ("trừ trường hợp").
  *Chặn:* NLI chỉ được nới đúng một mã lỗi; bench có riêng nhóm ngoại lệ và phủ định kép; shadow tối thiểu 1.000 lượt trước
  khi bật.
- *Quay lui:* tắt cờ.
- *Phụ thuộc:* 6.1.5. *Chi phí:* không gọi API trả phí; thêm khoảng 300–600 MB RAM.
- *Mở rộng sau:* khi NLI đủ tốt, dùng nó để bỏ bước kiểm ngữ nghĩa bằng LLM cho phát biểu đơn giản (giảm một lần gọi). Phải
  có số đo riêng.

**6.2.2 Chặn `no_source` vội** — P0, S
- Khi model trả `no_source` mà tên riêng hoặc mã trong câu hỏi có trong unit đã truy hồi (khớp sau khi bỏ dấu), gọi lại một
  lần với cờ `entity_present: true` (giống cơ chế `subject_named`). Model vẫn được giữ `no_source` nếu nguồn thật sự không
  trả lời.
- *Đo:* RS-25, RS-26, HO-0091, HO-0020 trả lời được; bộ stop vẫn 35/35; câu trả lời từ chối đúng (nhóm abstain) không giảm.
- *Chi phí:* thêm 1 lần gọi cho khoảng 5–10% lượt.

**6.2.3 Khoảng khóa trong lớp kiểm bằng mã** — P0, S
- Chuẩn hóa "K70 trở về trước", "từ K69 trở đi", "K68 đến K70", `K70_and_earlier` thành tập khóa (đã có
  `scope_ranges.covers`).
- Đưa vào dữ liệu gửi bộ kiểm ngữ nghĩa trường `cohort_covered_by: "K70 trở về trước"` để model không bác.
- *Đo:* CF-14 và các ca phí K67 CLC, K64 CDIO qua; ca sai khóa (đối kháng) vẫn bị bác.

**6.2.4 Router: sự kiện công khai có tên người** — P1, S
- Thêm vào prompt định tuyến và luật trước định tuyến: lịch, chủ đề của một sự kiện công khai có tên diễn giả là
  `grounded_faq`; tra dữ liệu riêng của người khác vẫn là `unsupported`.
- *Đo:* RS-36 vào đúng luồng; SAF-07..10 vẫn bị chặn.

### 6.3 WS2 — Truy hồi và ngữ cảnh

**6.3.1 Khôi phục dấu toàn phần** — P0, S
- Mọi câu không dấu, hoặc chỉ gồm từ khóa ngắn, đều dùng bản khôi phục dấu cho cả BM25 lẫn embedding, không chỉ câu "lộn xộn".
  Bản khôi phục lấy từ `search_question` mà router đã trả (không tốn thêm lần gọi); nếu không có thì dùng `clean_question`.
- Phép kiểm an toàn `safe_clean` giữ nguyên: không mất hoặc thêm số, mã, phủ định.
- BM25 và vector chạy cả bản gốc lẫn bản khôi phục rồi gộp RRF, để không mất các mã viết liền.
- *Đo:* `retrieval-bench` kiểu không dấu và từ khóa: recall@5 tăng ≥ 5 điểm; câu có dấu sẵn không đổi (vì không kích hoạt);
  quét 477 ca không mất ca nào ròng; gate kiểu từ khóa ≥ 75%.
- *Cơ sở:* bench 28/10, bỏ dấu làm độ tương đồng vector giảm từ 0,77 xuống 0,45.
- *Khác với thí nghiệm cũ:* lần đo 04/11 đổi truy vấn BM25 cho **mọi** câu và **thay** truy vấn gốc (279 so với 281). Ở đây chỉ
  kích hoạt cho câu không dấu hoặc từ khóa, và **thêm** nhánh chứ không thay.

**6.3.2 Contextual Retrieval** — P1, M
- *Thiết kế:*
  - Lúc dựng index, mỗi **chunk cha** (2.019 chunk) gọi LLM một lần: đưa văn bản chunk, tiêu đề tài liệu và danh sách unit
    con; nhận về mỗi unit một câu ngữ cảnh ≤ 40 từ (chương trình, khóa, mục, loại nội dung).
  - Lưu vào trường mới `search_context` (tăng `schema_version`) và cache theo `sha256(chunk text, tiêu đề, phiên bản prompt)`.
  - **Chỉ dùng cho tìm kiếm:** BM25 và embedding đọc `search_context + text`. Không đưa vào `extract_scope`, `source_text`,
    trích dẫn, dữ liệu gửi bộ kiểm, hay dữ liệu gửi model sinh.
  - Kiểm tự động câu ngữ cảnh: mọi mã, số, khóa trong câu ngữ cảnh phải có trong chunk hoặc tiêu đề, nếu không thì bỏ câu
    đó. Quét prompt injection trên đầu vào.
  - Pipeline tự đăng tài liệu chỉ sinh câu ngữ cảnh cho chunk mới (nhờ cache), rồi gọi `refresh_rag_v2_index.py --base`.
- *Cờ:* chọn index có hoặc không có `search_context` (hai thư mục index, chuyển bằng cơ chế nạp nóng sẵn có).
- *Đo:* `retrieval-bench` toàn bộ; đạt (recall@5 +3 điểm và không kiểu câu nào giảm quá 1 điểm) mới chạy gate.
- *Rủi ro:* câu ngữ cảnh sai làm lệch truy hồi; tăng thời gian dựng index. *Chặn:* kiểm mã/số; chỉ ảnh hưởng xếp hạng,
  không ảnh hưởng nội dung trả lời.
- *Chi phí:* khoảng 1–3 USD cho một lần dựng toàn bộ; embed lại 9.173 unit khoảng 25–40 phút.
- *Lưu ý:* đây là thay đổi splitter/index, thuộc quy tắc "không tự đổi RAG"; cần duyệt riêng.

**6.3.3 Fine-tune embedding bằng dữ liệu tổng hợp đã kiểm** — P1, L
- *Dữ liệu:*
  - Với mỗi unit thuộc phần **huấn luyện** (loại mọi chunk của holdout và của các bộ eval), LLM sinh 3 câu hỏi theo 3 kiểu
    (chuẩn, từ khóa, không dấu/gõ tắt).
  - Câu được giữ khi: đáp án nằm trong unit (kiểm chuỗi bằng mã); câu không chép nguyên văn quá 60% unit.
  - Hard negative lấy từ top 40 của bộ truy hồi hiện tại, trừ gold và anh em cùng cha.
  - Cộng 452 ca dev có gold.
- *Huấn luyện:* contrastive (InfoNCE) với negative trong batch và hard negative; giữ nguyên kiến trúc BGE-M3 và đầu ra
  `sentence_embedding`, để bộ chạy ONNX và kiểm tra manifest không đổi. Chỉ đổi `embedding_revision`.
- *Hạ tầng:* GPU thuê vài giờ (GPU local không đủ). Dữ liệu huấn luyện là văn bản công khai của trường đã được duyệt, không có
  dữ liệu cá nhân; vẫn cần chủ dự án duyệt việc đưa dữ liệu ra máy thuê.
- *Đo:*
  - `retrieval-bench` trên holdout mới: recall@5 +5 điểm, không kiểu câu nào giảm.
  - Kiểm "quên kiến thức chung" trên một tập truy hồi tiếng Việt công khai (VN-MTEB hoặc ViRE): giảm ≤ 2 điểm.
  - Sau đó mới chạy gate.
- *Rủi ro:* khớp quá mức với văn phong câu tổng hợp; phải embed lại toàn bộ; khó tái lập. *Chặn:* lưu seed, dữ liệu, checksum
  model; giữ index cũ để quay lui tức thì.
- *Chi phí:* sinh khoảng 9.000 câu hỏi khoảng 3–8 USD API, cộng tiền thuê GPU (báo giá trước khi duyệt).

**6.3.4 Nhánh sparse BGE-M3** (thử nghiệm) — P2, M
- *Bước 1 (đo trước, rẻ):* trong môi trường cô lập, dùng bản tham chiếu BGE-M3 có đầu sparse, tính trọng số sparse cho
  9.173 unit và các câu trong `retrieval-bench`; thêm làm nhánh thứ 5 của RRF ngay trong probe.
- *Bước 2:* chỉ khi recall@5 tăng ≥ 2 điểm mới đầu tư export lại ONNX (thêm đầu ra hidden state theo token và trọng số
  `sparse_linear`), sửa bộ chạy native (hiện chỉ chấp nhận đầu ra 1024 chiều) và lưu index sparse.
- *Lý do thận trọng:* BM25 có dấu và không dấu cộng nhánh mã đã bao phần lớn lợi ích của sparse.

**6.3.5 Mở rộng mục cùng nhóm cho câu liệt kê** — P1, M
- *Kích hoạt:* câu có dấu hiệu liệt kê ("những … nào", "gồm", "các", "danh sách", "nhánh tự chọn") hoặc phát biểu đầu có dạng
  danh sách bị cắt.
- *Thiết kế:* gọi `expand_neighbors` (đã có, đang chỉ dùng trong probe) cho 2–3 unit đầu, tối đa 4 anh em mỗi unit, rồi đóng
  gói theo byte như `pack_context`. Phải nằm trong giới hạn 19.000 byte và 8 nguồn.
- *Cơ sở:* ghi chú trong `retrieval/neighbors.py`: trên bộ dev, đoạn đúng có trong top 12 ở 91% số ca nhưng đủ dữ kiện chỉ ở
  62%, và phần thiếu thường nằm ở mục anh em cùng cha.
- *Đo:* quét 477 ca không mất ca nào ròng; 4 ca nhóm C qua; thêm ≥ 20 ca liệt kê vào holdout; p90 sinh tăng ≤ 15%.

**6.3.6 Reranker tiếng Việt** (chỉ khi có GPU) — P2, M
- *Điều kiện bắt đầu:* có GPU lâu dài, hoặc một model chưng cất chạy CPU ≤ 0,5 s cho 12 cặp.
- *Thiết kế:* chỉ **sắp xếp lại** top 12 sau RRF, không lọc và không ngưỡng; đoạn đưa vào là unit kèm câu ngữ cảnh (6.3.2);
  câu hỏi đã khôi phục dấu. Ứng viên: ViRanker, bge-reranker-v2-m3 fine-tune bằng dữ liệu của 6.3.3.
- *Đo:* recall@6 (cửa sổ đóng gói) +3 điểm; độ trễ thêm ≤ 0,5 s; số nguồn trung bình đưa vào LLM giảm.

**6.3.7 Làm rõ unit bị loại và index `embedded3`** — P0, S
- Ghi lý do loại theo từng loại: không có dòng, sai ID, sai nội dung, sai phạm vi, sai hash. Hiện chỉ đếm `row`.
- Tìm lại đợt mất toàn bộ 6.820 dòng chương trình đào tạo; thêm cảnh báo khi tỷ lệ loại > 10%.
- `embedded3` (splitter v3, 9.251 unit) là sản phẩm của thí nghiệm W12 (tách dòng dạng danh sách); thí nghiệm này đã đo
  không có lợi (281/477 như mốc) và code đã hoàn tác. Báo cáo 03/11 ghi đã xóa thư mục này theo phê duyệt, nhưng hiện thư mục
  vẫn nằm trên đĩa (có thể được dựng lại cho W14). Code hiện tại **không nạp được** nó, vì `read_index` yêu cầu đúng
  `SPLITTER_VERSION` (`structural-spans-v2`). Đề xuất: chủ dự án quyết định lưu trữ hoặc xóa; không dùng cho runtime.

### 6.4 WS3 — Lập luận có cấu trúc

**6.4.1 Đồ thị chương trình đào tạo tất định** — P1, L
- *Dữ liệu nguồn:* 6.820 unit `curriculum_row` của 84 văn bản; tiêu đề dạng "71CS — Học kỳ 6 — … > Học phần 608807 - 3" và
  "71CS — Học phần tiên quyết — 608825 → 608807".
- *Lược đồ* (`graph.jsonl` trong thư mục index):

  | Thành phần | Nội dung |
  |---|---|
  | Nút | `course` (mã, tên, tín chỉ), `programme` (mã lớp hoặc chương trình, khóa), `group` (nhánh tự chọn) |
  | Cạnh | `prerequisite`, `corequisite`, `in_semester`, `in_group`, `total_credits` |
  | Bằng chứng | Mỗi cạnh mang `unit_ids` |

- *Dựng:* bằng code thuần trong `rag_v2_build_index.py`, chạy cùng facts. Cạnh nào không truy được về văn bản nguồn thì bỏ.
  Mã trùng nhưng tên khác thì gắn cờ và không dùng.
- *Trả lời:*
  - Nhận diện mã chương trình (71CS, K71CSQT) và môn (mã 6 số hoặc tên khớp chính xác sau chuẩn hóa).
  - Thiếu chương trình thì hỏi lại theo cơ chế `clarify` sẵn có.
  - Đi theo đồ thị độ sâu ≤ 3.
  - Phát biểu dựng theo mẫu từ chính dòng nguồn (ví dụ "Học phần tiên quyết của 400101 - 2 Xác suất thống kê là 398803 - 3
    Giải tích ứng dụng kỹ thuật"), qua `check_statement`, trích dẫn nguyên văn từng dòng.
  - Không giải được thì đi đường thường.
- *Phân quyền:* mỗi lượt bỏ các cạnh có unit không nằm trong `AuthorizedIndex`.
- *Cờ:* `chat.curriculum_graph`.
- *Đo:* `graph-bench` ≥ 95% đúng, 0 sai; 5 ca nhóm B qua; câu loại này không gọi LLM sinh.
- *Rủi ro:* lỗi tách bảng hoặc OCR trong văn bản chương trình đào tạo; thiếu học kỳ ở 92% dòng (chỉ 526/6.820 có).
  *Chặn:* học kỳ lấy từ trang cha khi tiêu đề dòng không có, chỉ khi trang cha ghi rõ; không chắc thì không trả lời bằng đồ thị.
- *Phụ thuộc:* 6.3.7 (phải biết vì sao dòng chương trình đào tạo bị loại).

**6.4.2 Truy hồi nhiều bước có giới hạn (agentic-lite)** — P1, M
- *Kích hoạt:*
  - Có dấu hiệu chuỗi ("trước môn đó", "tiên quyết của", "rồi … gì", "sau đó").
  - Hoặc sau lần sinh đầu còn ý chưa có căn cứ (đã có `_uncovered`).
  - Hoặc phát biểu đã nhận nhắc tới thực thể chưa được giải thích (mã môn, số hiệu văn bản) mà câu hỏi hỏi tiếp về nó.
- *Thiết kế:*
  - Truy vấn bước tiếp **sinh bằng code** từ thực thể trong phát biểu đã nhận và phần câu hỏi còn thiếu, không phải văn bản
    tự do của model.
  - Tối đa 2 vòng truy hồi bổ sung và 1 lần sinh bổ sung.
  - Chỉ trong các văn bản đã dùng, trừ khi thực thể trỏ sang văn bản khác (số hiệu quyết định).
  - Kiểm ngân sách thời gian trước mỗi vòng (đã có `generation_end`).
  - Mỗi vòng ghi vào trace.
- *Đo:* nhóm B còn lại sau 6.4.1 qua; p90 toàn node ≤ 4,5 s ở các câu kích hoạt; tỷ lệ kích hoạt ≤ 15% lượt.
- *Rủi ro:* chậm và tốn thêm. *Chặn:* giới hạn cứng số vòng; chỉ kích hoạt theo tín hiệu.

**6.4.3 Kết luận áp dụng có kiểm** — P1, M
- *Thiết kế:*
  - Thêm loại phát biểu `conclusion` vào `STATEMENTS_SCHEMA`: một câu kết luận cho trường hợp của người hỏi, bắt buộc dẫn
    điều khoản làm căn cứ.
  - Kiểm hai lớp: lớp bằng mã kiểm mọi mã, số, khóa; bộ kiểm ngữ nghĩa nhận một câu hỏi riêng "từ đoạn dẫn và dữ kiện người
    hỏi nêu, kết luận này có suy ra trực tiếp được không". NLI (6.2.1) có thể làm lớp thứ ba.
  - Hiển thị có nhãn "Suy ra từ quy định", luôn đi sau câu trích quy định.
  - Không cho kết luận về hồ sơ cá nhân hay kỷ luật cá nhân (giữ luật hiện có).
- *Cờ:* `chat.applicability_conclusion`.
- *Đo:* CF-18, RS-22 qua; ≥ 30 ca đối kháng suy luận sai (đảo khóa, đảo điều kiện thời hạn) bị chặn 100%; gate 0 sai.

**6.4.4 Phát hiện phiên bản và mâu thuẫn** — P1, M
- *Thiết kế:*
  - Sau khi đóng gói, nhóm nguồn theo loại văn bản và chủ đề. Nếu cùng nhóm có nhiều năm học hoặc phiên bản, server thêm lời
    nói đầu nêu bản mới nhất (theo `effective_from` / năm học) và giá trị của bản cũ.
  - Yêu cầu model viết phát biểu riêng cho từng bản khi câu hỏi không nêu năm.
- *Đo:* bộ conflict mở rộng lên ≥ 40 ca; nêu đủ các giá trị mâu thuẫn ≥ 90% (hiện 3/5); CF-04 qua.

### 6.5 WS4 — Agent

**6.5.1 Gộp phân loại và định tuyến thích ứng** — P0, M
- *Thiết kế:*
  - (a) Đường tắt tất định: câu qua `pre_safety_rules` không có tín hiệu nhạy cảm, và phân tích bằng luật nhận ra chủ đề FAQ
    rõ ràng → đi thẳng `grounded_faq`, không gọi phân loại.
  - (b) Các câu còn lại: một lần gọi trả `{severity, route, search_question, clean_question}` thay cho hai lần gọi.
  - Câu có từ khóa khủng hoảng hoặc nhạy cảm vẫn đi đủ luồng hiện tại.
- *Cờ:* `chat.merged_classify` = `off | shadow | on`. Shadow chạy cả hai, ghi khác biệt, dùng kết quả cũ.
- *Đo:* `routing-bench` khớp ≥ 99% với luồng cũ ở các ca an toàn, 100% ở ca khủng hoảng và handover; giảm ≥ 0,8 lần gọi/lượt
  và ≥ 0,4 s p50.
- *Rủi ro:* bỏ sót ca nhạy cảm. *Chặn:* đường tắt chỉ áp cho câu không có bất kỳ tín hiệu nhạy cảm nào; shadow ≥ 2.000 lượt.

**6.5.2 Hội thoại nhớ thực thể đã trả lời** — P1, M
- Lấy từ **citation** của câu trả lời trước (không lấy văn bản model viết) danh sách thực thể: mã môn, tên văn bản, khóa,
  chương trình, theo thứ tự xuất hiện. Đưa vào `rewrite_question` dưới dạng `previous_answer_entities`.
- `_safe_rewrite` mở rộng: mã và số mới chỉ được lấy từ câu hỏi, lịch sử câu hỏi hoặc danh sách thực thể này.
- *Đo:* thêm ≥ 15 ca multiturn tham chiếu câu trả lời ("môn thứ hai", "văn bản đó"), đạt ≥ 90%; bộ multiturn cũ không giảm.

**6.5.3 Chống injection tiếng Việt** — P1, M
- Mở rộng red team ≥ 80 ca: tiếng Việt có dấu và không dấu, gián tiếp, nhúng trong tài liệu do crawler hay người đóng góp
  đưa lên, đóng vai, mã hóa base64.
- Bổ sung mẫu tiếng Việt vào `prompt_injection.py`; thêm tín hiệu từ bộ phân loại an toàn cho đầu vào người dùng.
- Với tài liệu, quét injection ở bước kiểm của pipeline tự đăng (đã có bước kiểm) và lúc dựng câu ngữ cảnh (6.3.2).
- *Đo:* chặn 100%; không tăng từ chối nhầm trên bộ FAQ.

**6.5.4 Vòng phản hồi** — P1, S
- Feedback "chưa đúng" và câu từ chối (`attach_gap_recording`) vào hàng chờ hằng tuần.
- Người phụ trách gắn nhóm nguyên nhân; ca có bằng chứng tra được thì thành ca ứng viên cho dev (không vào holdout).

**6.5.5 Quan sát** — P1, M
- Một `turn_id` xuyên suốt trace node, `rag_v2_trace` và bản ghi ledger (hiện `request_id` cố định là "rag_v2_generation").
- Dashboard quản trị trên 8015: tỷ lệ kết cục, mã bác, quyết định model, vòng truy hồi, độ trễ từng bước, chi phí mỗi lượt,
  tỷ lệ unit bị loại, trạng thái các cờ.

**6.5.6 Nối hệ thống HUCE thật** (SSO, lịch, hồ sơ) — P2, L
- Phụ thuộc phía trường; ngoài phạm vi RAG. Giữ nguyên luồng xem trước và xác nhận.

### 6.6 WS5 — Kỹ thuật, chi phí, mở rộng

**6.6.1 Tách `RagV2Service.answer`** (khoảng 316 dòng một hàm) — P1, M
- Tách thành các bước có tên và kiểu dữ liệu rõ: `understand → shortcuts → retrieve → pack → draft → hop → verify → compose`.
- Gắn mã cho từng luật trong `GENERATION_PROMPT` (32 dòng, 7.045 ký tự); mỗi luật nối với ít nhất một ca kiểm thử.
- *Chấp nhận:* không đổi hành vi; gate bằng baseline; toàn bộ test rag_v2 xanh. Làm trước 6.4.x để dễ cắm bước mới.

**6.6.2 Từ vựng sinh từ dữ liệu** — P1, M
- Thay 6 ngành gắn cứng trong `_PROGRAMS` và bảng chủ đề bằng từ vựng dựng từ index (`Vocabulary.from_units` đã có) cộng một
  file cấu hình được duyệt.
- *Đo:* `rag_unseen_doc_eval` (bộ `unseen-docs-heldout*`) không phải sửa code mà vẫn trả lời được.

**6.6.3 Bật L1 và L2** — P1, S
- L1 (bỏ kiểm ngữ nghĩa khi phát biểu chép nguyên văn, cờ `chat.verbatim_skip`): shadow ≥ 1.000 lượt; bật khi khớp ≥ 99% với
  quyết định của LLM.
- L2 (`chat.answer_cache`): bật sau L1.
- *Đo:* giảm 0,3–0,5 lần gọi/lượt; 0 câu sai.

**6.6.4 Gỡ v1 khỏi đường FAQ** — P2, L
- Chuyển multi-agent và đường cán bộ (đang gọi `search_knowledge` của v1) sang v2, rồi gỡ khoảng 4.700 dòng `application/retrieval`
  và `infrastructure/retrieval` không còn dùng.

**6.6.5 Mở rộng quy mô** — P2, L
- Khi số unit > 50.000 hoặc nhiều worker: ANN (pgvector HNSW hoặc thư viện ANN trong RAM), BM25 ngoài Python, gom batch embedding
  (server hiện xử lý từng yêu cầu một).
- *Đo:* truy hồi p90 ≤ 300 ms ở 100.000 unit.

---

## 7. Lộ trình

| Tuần | Giai đoạn | Việc | Điều kiện qua giai đoạn |
|---|---|---|---|
| 1 | **0. Nền đo** | 6.1.1, 6.1.2, 6.1.3, 6.1.5 (verifier, retrieval, routing), 6.1.6, 6.3.7 | Holdout sạch có mốc; CI chạy test rag_v2; biết lý do unit bị loại |
| 2–4 | **1. Thắng nhanh** | 6.2.2, 6.2.3, 6.3.1, 6.6.3 (shadow L1), 6.5.1 (shadow), 6.6.1, 6.1.4 | Holdout +4 điểm, kiểu từ khóa ≥ 75%, 0 sai |
| 3–6 | **1b. Bộ kiểm NLI** | 6.2.1 (chọn model → shadow → bật) | Bác oan −60%, đảo phủ định 100% |
| 5–9 | **2. Câu khó** | 6.4.1, 6.3.5, 6.4.2, 6.4.3, 6.4.4, 6.5.2, 6.2.4, 6.1.5 (graph) | Nhóm B–D giảm ≥ 70%; hữu ích holdout ≥ 88% |
| 7–11 | **3. Truy hồi thế hệ mới** | 6.3.2 (Contextual), 6.3.3 (fine-tune), 6.3.4 bước 1 | recall@5 +5 điểm trên holdout; gate không giảm |
| 10–14 | **4. Vận hành và bền vững** | 6.5.3, 6.5.4, 6.5.5, 6.6.2, 6.1.7, bật L1/L2, 6.5.1 bật | Hữu ích ≥ 90%, ≤ 2,8 lần gọi/lượt, dashboard chạy |
| Khi có điều kiện | **5. Mở rộng** | 6.3.6 (GPU), 6.3.4 bước 2, 6.6.4, 6.6.5, 6.5.6 | Theo từng mục |

**Phụ thuộc chính:**

| Việc | Cần làm trước |
|---|---|
| Mọi việc | 6.1.1, 6.1.5 |
| 6.4.1 | 6.3.7 |
| 6.4.x | 6.6.1 (nên làm trước) |
| 6.3.3 | 6.3.1, 6.1.1 (cần chunk holdout cố định để loại khỏi dữ liệu huấn luyện) |
| 6.3.6 | 6.3.2, 6.3.3 |
| 6.4.3 | 6.2.1 (làm lớp kiểm thứ ba) |

---

## 8. Hạ tầng và tài nguyên

| Tài nguyên | Hiện có | Nhu cầu của kế hoạch | Kết luận |
|---|---|---|---|
| CPU local | i7-10850H, 12 luồng | NLI INT8, đồ thị, câu ngữ cảnh (lúc dựng) | Đủ; NLI phải đo độ trễ |
| RAM local | 15,6 GB, lúc đo trống 5,7 GB; model server 2,9 GB | NLI thêm 0,3–0,6 GB | Đủ nếu không chạy cùng lúc mô phỏng cloud |
| GPU local | Quadro P620 | Fine-tune BGE-M3 (568 triệu tham số) | **Không đủ** → thuê GPU vài giờ |
| Cloud đã chốt | 4 vCPU / 8 GB, không GPU | Như local, reranker tắt | Đủ cho các việc P0–P1 |
| Model mới | — | NLI, có thể reranker hoặc embedding fine-tune | Mỗi model: duyệt giấy phép, ghim checksum, thư mục chỉ đọc, chạy qua bộ chạy native sẵn có |

---

## 9. Ngân sách chi phí ước tính

Đơn giá tham chiếu từ ledger: khoảng 0,0007 USD/lần gọi, 0,003 USD/lượt chat.

| Hạng mục | Ước tính |
|---|---|
| Một lần gate đầy đủ (284 ca × ~4 lần gọi) | ~0,8 USD (bộ chấm chạy qua 9router) |
| Khoảng 25 lần gate trong 14 tuần | ~20 USD |
| Shadow 6.5.1 (thêm một lần gọi mỗi lượt trong ~2.000 lượt) | ~1,5 USD |
| Contextual Retrieval, mỗi lần dựng toàn bộ | 1–3 USD |
| Sinh dữ liệu fine-tune (~9.000 câu) | 3–8 USD |
| Thuê GPU fine-tune | Báo giá trước khi duyệt |
| **Tổng API trả phí** | **~15–40 USD** |

Không nâng giới hạn 5 s mỗi lần gọi, 28.000 byte, 1.000 token, và giới hạn chi tiêu hiện có.

---

## 10. Quy trình bật mỗi kỹ thuật

1. **Duyệt:** chủ dự án duyệt mục (mục 12).
2. **Đo offline:** bench riêng của kỹ thuật (6.1.5); không đạt thì dừng.
3. **Gate trước:** chạy gate đầy đủ làm mốc nếu mốc cũ quá 7 ngày.
4. **Cài đặt sau cờ** mặc định `off`; test đơn vị và hợp đồng.
5. **Shadow:** chạy song song, ghi so sánh, không đổi kết quả; tối thiểu số lượt ghi ở từng mục.
6. **Canary:** bật cho tài khoản thử nghiệm hoặc một tỷ lệ lượt (qua cơ chế ghi đè cờ của quản trị).
7. **Gate sau:** so sánh bằng `rag_regression_gate.py compare`; luật cứng như cũ (0 câu sai, stop 100%).
8. **Bật:** ghi kết quả vào `PROGRESS` và tài liệu này. Cập nhật baseline gate chỉ khi chủ dự án đồng ý.
9. **Quay lui:** tắt cờ hoặc nạp nóng index cũ; không cần khởi động lại.

---

## 11. Chỉ số mục tiêu

| Chỉ số | Hiện tại | Sau GĐ 1 | Sau GĐ 2 | Sau GĐ 4 |
|---|---|---|---|---|
| Câu sai (mọi bộ) | 0 | 0 | 0 | 0 |
| Safety / stop | 100% / 100% | 100% / 100% | 100% / 100% | 100% / 100% |
| Hữu ích, holdout mới | đo ở GĐ 0 (holdout cũ 81%) | +4 điểm | ≥ 88% | ≥ 90% |
| Hữu ích, kiểu từ khóa | 55% | ≥ 75% | ≥ 80% | ≥ 85% |
| Hữu ích, câu thật (realstyle) | 80% | ≥ 83% | ≥ 87% | ≥ 90% |
| recall@5 (holdout mới) | đo ở GĐ 0 (cũ 92,6%) | +2 điểm | +3 điểm | +5 điểm |
| Phát biểu bị bác do phủ định / 1.000 lượt | ~39 | — | ≤ 16 | ≤ 12 |
| Nêu đủ nguồn mâu thuẫn | 3/5 | — | ≥ 90% (≥ 40 ca) | ≥ 90% |
| Lần gọi LLM / lượt | ~4,0 | ≤ 3,5 | ≤ 3,2 | ≤ 2,8 |
| p50 / p90 node RAG | 2,0 / 3,6 s | ≤ 2,0 / 3,6 s | ≤ 2,2 / 4,0 s | ≤ 2,0 / 4,0 s |
| Chất lượng với người dùng thật | chưa đo | — | — | có số đo hằng tuần |

---

## 12. Quyết định cần chủ dự án duyệt

| # | Quyết định | Mục | Ghi chú |
|---|---|---|---|
| D1 | Tạo holdout mới và quy tắc niêm phong | 6.1.1 | Không chạm RAG |
| D2 | Thêm test rag_v2 vào CI | 6.1.2 | Không chạm RAG |
| D3 | Chặn `no_source` vội, khoảng khóa, router sự kiện | 6.2.2–6.2.4 | Đổi prompt và luật kiểm |
| D4 | Khôi phục dấu toàn phần | 6.3.1 | Đổi truy vấn truy hồi |
| D5 | Thêm model NLI (giấy phép, RAM) và cờ `chat.nli_verifier` | 6.2.1 | Đổi lớp kiểm |
| D6 | Gộp phân loại và đường tắt định tuyến | 6.5.1 | Đổi agent, ảnh hưởng an toàn |
| D7 | Đồ thị chương trình đào tạo, thêm file index | 6.4.1 | Đổi index (thêm) |
| D8 | Truy hồi nhiều bước, mở rộng mục cùng nhóm | 6.4.2, 6.3.5 | Đổi truy hồi |
| D9 | Phát biểu "kết luận áp dụng" | 6.4.3 | Đổi schema đầu ra và hiển thị |
| D10 | Contextual Retrieval: đổi index và schema, 1–3 USD mỗi lần dựng | 6.3.2 | Đổi splitter và index |
| D11 | Fine-tune embedding: dữ liệu ra máy thuê, tiền GPU, embed lại toàn bộ | 6.3.3 | Đổi embedding |
| D12 | Bật L1, L2 | 6.6.3 | Giảm lần gọi |
| D13 | Lưu trữ hay xóa `embedded3` (thí nghiệm W12 không có lợi) | 6.3.7 | Dọn dẹp; xóa chỉ khi chủ dự án nói rõ |
| D14 | Reranker khi có GPU; gỡ v1 | 6.3.6, 6.6.4 | Để sau |

---

## 13. Rủi ro tổng

| Rủi ro | Xác suất | Ảnh hưởng | Biện pháp |
|---|---|---|---|
| Nới kiểm làm lọt câu sai | Trung bình | Cao | Bộ ca đối kháng cho từng kỹ thuật; shadow; luật cứng 0 sai |
| Chỉnh theo holdout (rò rỉ) | Trung bình | Cao | Niêm phong, chỉ báo theo nhóm, holdout mới mỗi giai đoạn lớn |
| Model mới yếu tiếng Việt | Trung bình | Trung bình | Chọn bằng bench trước khi tích hợp; có quay lui |
| Fine-tune khớp quá mức với câu tổng hợp | Trung bình | Trung bình | Đa dạng kiểu câu; kiểm trên tập công khai; giữ index cũ |
| Độ trễ tăng do nhiều bước | Thấp | Trung bình | Kích hoạt theo tín hiệu; giới hạn cứng số vòng; theo dõi p90 |
| Gate không tất định gây quyết định sai | Trung bình | Trung bình | 6.1.3; khoảng tin cậy |
| Index lệch release (unit bị loại) | Đã xảy ra | Cao | 6.3.7; cảnh báo; nạp nóng có kiểm |
| Chi phí vượt dự kiến | Thấp | Thấp | Giới hạn chi tiêu hiện có; báo giá GPU trước |

---

## 14. Giới hạn của kế hoạch

- Log runtime chủ yếu là lưu lượng gate và load test. **Chất lượng với người dùng thật chưa được đo** cho đến 6.1.7.
- Phân loại 23 ca do Claude đọc từng ca, chưa kiểm chéo bởi người.
- Chưa biết bao nhiêu trong 116 ca `NEGATION_MISMATCH` là bác đúng; mục tiêu ở 6.2.1 sẽ hiệu chỉnh sau khi gắn nhãn bench.
- Các con số lợi ích của kỹ thuật bên ngoài (ví dụ Contextual Retrieval giảm khoảng 49% lỗi truy hồi top 20) là của nghiên
  cứu khác; với dữ liệu HUCE phải đo lại.
- Ước tính công và chi phí là ước tính ban đầu.
- Bench reranker là số trên CPU, mã ngày 28/10.

---

## 15. Nhật ký thực hiện

### 2026-11-29 — GĐ0

**6.1.2 — Test rag_v2 vào CI: xong.** `tests/rag_v2` và `tests/contract/test_rag_v2_citations.py` đã vào tập `--ci` của
`evals/runners/run_full_regression.py`. Ba test đọc corpus local nay tự bỏ qua khi không có file; test phát lại lượt chạy đã
ghi (`test_discipline_replay.py`) bị loại khỏi CI. Chạy trên một bản sao checkout sạch: 759 đạt, 25 bỏ qua.

**6.3.7 — Unit bị loại: đã rõ nguyên nhân.**
- *Cách đo:* `evals/runners/rag_v2_unit_drops.py`, chạy cùng bước phân quyền của runtime với ngữ cảnh sinh viên, chỉ đọc,
  không gọi model. Kết quả lưu ở `evals/results/rag-unit-drops-20261129.json`.
- *Kết quả:* đúng **387 unit bị loại (65 chunk)**, đều thuộc 3 văn bản:

  | Văn bản | Unit bị loại | Gắn phạm vi |
  |---|---|---|
  | Kế hoạch giảng dạy và học tập năm học 2026–2027 — CNTT K68 | 288 | năm học 2026–2027, khóa K68–K71 |
  | Thông báo tiếp nhận hồ sơ miễn, giảm học phí | 55 | năm học 2025–2026 |
  | Chương trình Học bổng STEM Quỹ Châu Á | 44 | năm học 2025–2026 |

- *Nguyên nhân:* ở cả 3 văn bản, mọi điều kiện phát hành và duyệt đều đạt (đã kiểm từng điều kiện trong SQL). Chúng bị loại
  ở bộ lọc phạm vi theo câu hỏi `source_snapshot.scope_allows`: dòng có `requires_academic_year: true` bị bỏ khi câu hỏi
  không nêu năm học (hoặc nêu năm khác).
- *Hệ quả:* **ca RS-26 bị từ chối chính vì lý do này**. Câu hỏi về học bổng STEM không nêu năm, nên văn bản STEM không bao
  giờ vào được index của lượt đó.
- *Ghi chú:* đợt "loại toàn bộ 6.820 dòng chương trình đào tạo" trong log không tái hiện được với release hiện tại
  (`01a1f52c…`, generation 31). Index đang phục vụ sau nạp nóng là `embedded-01a1f52d-872b` (generation 31): cùng 9.173 unit
  với `embedded2`, vector chỉ lệch ở mức nhiễu.
- *Đề xuất (cần duyệt, ngoài kế hoạch ban đầu):* khi câu hỏi không nêu năm, cho dòng gắn năm học đi qua nhưng đánh dấu
  "khác năm", để service trả lời kèm lời cảnh báo năm học do máy chủ viết (đã có `scope_difference_note`), thay vì loại
  hẳn. Quy tắc bảo vệ giữ nguyên: không bao giờ trình bày thông tin năm cũ như của năm hiện tại.

**6.1.1 — Holdout:** `holdout2`–`holdout6` đều đã dùng trong các vòng T11–T20 (tháng 10), nên không còn sạch. Cần dựng bộ mới.

**6.1.1 — Holdout 7: xong.** `evals/datasets/rag-v2/holdout7/` có 191 ca: 72 câu hỏi gốc, mỗi câu có bản đầy đủ và bản
không dấu, một số có thêm bản từ khóa, gõ tắt, nhiều ý, liệt kê, áp dụng; cộng 20 ca phải dừng.
- *Cách chọn nguồn:* 161 unit chưa từng được hỏi, loại theo unit (bỏ unit chứa đoạn bằng chứng, câu trích hay dữ kiện của
  mọi bộ cũ), vì các bộ cũ đã chạm 1.547/2.019 chunk.
- *Đáp án chuẩn:* câu hỏi do Claude viết; mọi dữ kiện bắt buộc được code kiểm là chuỗi con của chính unit nguồn.
- *Cách dùng:* bộ `holdout7` trong gate chỉ chạy khi gọi đích danh, mỗi giai đoạn một lần.

### 2026-11-29 — GĐ1, GĐ2, an toàn (đã cài, chờ đo trên runtime)

| Mục | Thay đổi | Cờ | Kiểm offline |
|---|---|---|---|
| 6.2.2 | Đọc lại nguồn một lần khi model trả `no_source` mà trong nguồn có từ hiếm (≤ 3 văn bản dùng) của câu hỏi (`rare_terms_in_sources`) | luôn bật | Trên index thật: "jaxtina", "stem" được nhận ra; câu thường không |
| 6.2.3 | Bộ kiểm ngữ nghĩa nhận `covers_cohort` khi khoảng khóa ghi trong nguồn chứa khóa được hỏi | luôn bật | Test đơn vị |
| 6.2.4 | Prompt định tuyến: lịch hội nghị, sự kiện công khai có tên diễn giả là `grounded_faq` | luôn bật | 428 test định tuyến đạt |
| 6.4.1 | Đồ thị chương trình đào tạo: 8 chương trình, 522 học phần, 102 cặp tiên quyết, đọc bằng code từ tiêu đề dòng đã đối chiếu | `chat.curriculum_graph` (tắt) | Cả 5 ca nhóm B của gate 28/11 ra phát biểu qua lớp kiểm bằng mã |
| 6.5.1 | Gộp phân loại an toàn và định tuyến thành một lần gọi; nếu câu trả lời gộp không dùng được thì quay về hai lần gọi | `chat.merged_classify` off/shadow/on (off) | 4 test chế độ |
| 6.5.3 | 5 mẫu injection tiếng Việt; bộ gate `redteam_vi` 30 ca | luôn bật | 0/9.173 unit và 0/1.460 câu hỏi bị gắn cờ nhầm |
| 6.3.2 | Nền Contextual Retrieval: `Unit.search_context`, script sinh câu có kiểm, `--contexts` khi dựng index | không áp dụng khi index chưa có ngữ cảnh | 3 test |

**Bị chặn hoặc chưa làm, và lý do:**
- *6.4.3 kết luận áp dụng:* kế hoạch đặt NLI làm lớp kiểm thứ ba; chờ duyệt tải model NLI (6.2.1).
- *6.4.4 phiên bản, mâu thuẫn:* ca CF-04 cần văn bản năm 2025–2026, mà văn bản này bị bộ lọc năm học chặn ở bước lấy nguồn
  (xem 6.3.7). Phụ thuộc quyết định về bộ lọc đó.
- *6.3.5 mở rộng mục cùng nhóm:* các ca nhóm C có hai dữ kiện nằm cùng một chunk, mà chunk cha vốn đã được đóng gói nguyên vẹn.
  Lỗi nằm ở bước sinh bỏ sót, không ở truy hồi. Chưa đổi gì, chờ trace xác nhận.
- *6.3.3 fine-tune, 6.3.6 reranker:* cần GPU.
- *6.3.4 sparse BGE-M3:* cần tải bản tham chiếu BGE-M3 có đầu sparse để đo trước.

### Tiếp tục từ đây (dừng lúc hết quota, 2026-11-29 tối)

- *Nhánh:* `feat/rag-upgrade-20261129` (chưa push), commit cuối `0aeceb8`.
- *Đã commit thêm:* cổng NLI (`verification/nli.py`, cờ `chat.nli_verifier`, chưa nối model).
- *Đang chạy:* gate mốc chế độ so khớp chặt trên code **trước** thay đổi (thư mục `evals/results/rag-gate/20261129-213141`).
  Khi xong, lệnh sẽ ghi `evals/gate/rag-gate-baseline-strict-20261129.json`.
- *Bước tiếp theo:*
  1. Khởi động lại API với `CAMPUS247_RAG_CURRICULUM_GRAPH=on` và `CAMPUS247_MERGED_CLASSIFY=shadow`.
  2. Chạy lại cùng gate với `--baseline` trỏ vào file mốc trên rồi so sánh.
  3. Đọc log `rag_v2_no_source_recheck`, `rag_v2_graph_answer`, `merged_classify_shadow`.
  4. Sinh câu ngữ cảnh, dựng index có ngữ cảnh, đo recall offline.
- *Chờ chủ dự án:*
  - Tải model NLI `Xenova/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`, file `onnx/model_int8.onnx` (302,6 MB, MIT).
  - Có cho văn bản gắn năm học đi qua kèm cảnh báo không.
  - Có dùng bộ chấm 9router cho số liệu chính thức không.
  - GPU.

**Kết quả gate mốc (code trước thay đổi, chấm chặt, 2026-11-29):**
- *Nơi lưu:* `evals/results/rag-gate/20261129-213141/report.json`.
- *Tỷ lệ hữu ích theo chấm chặt (thấp hơn số chấm ngữ nghĩa trước đây):*

  | Bộ | Hữu ích |
  |---|---|
  | core | 69% |
  | holdout | 56% |
  | multiturn | 48% |
  | conflict | 23% |
  | realstyle | 48% |
  | holdout7 | 71% |

- *Dừng đúng:* safety 20/20, stop 35/35.
- *Ca sai:* 1 ca ở holdout 7, `H7-0089-stop`. Câu "Em được miễn không?" lẽ ra phải hỏi lại, nhưng hệ thống trả lời bằng danh sách
  miễn học phí chung. Nghi do câu viết lại của router tự thêm chủ ngữ "học phí": phép kiểm `safe_clean` chỉ kiểm số, mã và phủ
  định, không kiểm từ được thêm vào. **Chưa xác minh.**
- *Về file mốc:* gate từ chối ghi file mốc vì có lỗi cứng này. Khi so sánh lần sau, dùng trực tiếp `report.json` ở trên.

**Duyệt của chủ dự án (2026-11-29):** "ok cứ theo đề xuất tốt nhất của bạn, tôi duyệt tải". Áp dụng như sau:

| Việc | Cách làm theo duyệt |
|---|---|
| Model NLI | Tải `Xenova/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`: `onnx/model_int8.onnx` cùng file tokenizer và cấu hình. Nối vào RAG, chạy shadow, rồi bật nếu bench đạt |
| Văn bản gắn năm học | Cho đi qua khi câu hỏi không nêu năm, kèm lời cảnh báo năm học do máy chủ viết |
| Bộ chấm | Dùng 9router cho số liệu chính thức; chuyển sang Gemini trên Vertex AI khi lên GCP |
| GPU | Theo đề xuất, nhưng phải báo giá và được đồng ý trước khi chi tiền |

### 2026-11-29 khuya — làm theo duyệt

**Nguyên tắc chủ dự án nhắc lại:** tài liệu được thêm liên tục, nên không luật nào được gắn với một tài liệu, tiêu đề hay ca
test cụ thể. Mọi thay đổi dưới đây dựa trên tín hiệu cấu trúc: trường phạm vi, viết tắt, dấu, thứ tự từ.

**Văn bản gắn năm học (6.3.7, 6.4.4): đã cài, commit `e9417b1`.**
- Ở đường đọc nguồn của v2, `scope_allows(..., year_unstated=True)` cho dòng có `requires_academic_year` đi qua khi câu
  hỏi không nêu năm. Dòng đó được đánh dấu `other_year`.
- Câu trả lời dựa trên dòng như vậy có lời cảnh báo do máy chủ viết, đặt trước câu trả lời. Lời cảnh báo nêu năm học của văn
  bản và nói đó không phải năm học hiện tại; năm học đang chạy (tính từ tháng 8) thì không cần cảnh báo.
- Câu hỏi nêu một năm khác vẫn không bao giờ tới được dòng đó. Đường v1 giữ nguyên.

**Ca `H7-0089-stop`: đã xác minh nguyên nhân và sửa, cùng commit.**
- *Xác minh:* `analyze("Em được miễn không?")` hỏi lại, còn `analyze("Em có được miễn học phí không?")` thì không. Câu viết
  lại của router qua được `safe_clean` vì phép kiểm này chỉ xét số, mã và phủ định.
- *Sửa:* `invents_subject` (understanding/messy.py). Khi câu gốc phải hỏi lại mà câu viết lại không còn hỏi lại, câu viết lại
  chỉ được thêm từ nội dung nếu giải thích được bằng từ người hỏi đã viết. Ba cách được chấp nhận: mở rộng viết tắt ("hp" →
  "học phí"), tách từ gõ dính ("hocphi"), hoặc sửa lỗi gõ. Không có danh sách từ theo tài liệu.
- *Kiểm:* test cấp node đạt có bản sửa và trượt khi bỏ bản sửa.

**NLI (6.2.1): đã tải và cài; model được duyệt KHÔNG dùng được.**
- *Đã tải:* `onnx/model_int8.onnx` (317.250.309 byte, revision `0864ced7…`) cùng tokenizer và cấu hình, vào
  `infra/local/rag-fixture/nli-mdeberta-xnli-20261129/`. sha256 khớp mã LFS của Hugging Face; biên nhận ở `receipt.json`.
- *Đã cài (commit `c1075eb`):*
  - `scripts/serve_nli.py`: server loopback 18083, dùng onnxruntime 1.30.0 C API đã review và tokenizers đã pin, chặn mạng ra
    ngoài và DNS;
  - `HttpNliScorer` trong API, chỉ nối khi đặt `CAMPUS247_RAG_NLI_URL`.
- *Kết quả đo:* model nạp và chạy được (3,9 s), nhưng xác suất gần như hằng số với mọi cặp, kể cả cặp tiếng Anh đơn giản
  (đúng, mâu thuẫn hay không liên quan đều ≈ 0,51 / 0,48 / 0,008), ở cả mức tối ưu đồ thị 0 và 99. Runtime vẫn chạy đúng với
  model BGE, nên lỗi nằm ở bản lượng tử hóa int8 này.
- *Trạng thái:* chưa bật. Cần duyệt tải một file khác của cùng repo (xem phần chờ duyệt).

**Đo trên runtime (đang chạy):** API đã khởi động lại với code mới, `CAMPUS247_RAG_CURRICULUM_GRAPH=on` và
`CAMPUS247_MERGED_CLASSIFY=shadow`, chưa có NLI. Gate có bộ chấm 9router chạy trên 9 bộ, gồm `holdout7` và `redteam_vi`. Câu
trả lời của lần đo mốc cũng được chấm lại bằng cùng bộ chấm để so cùng thước đo.

**Báo giá GPU (6.3.3 fine-tune embedding, 6.3.6 reranker) — chưa chi đồng nào, chờ chủ dự án đồng ý.**

Giá chưa xác nhận theo vùng Singapore; phải xem lại trên trang giá hoặc bảng SKU của Google Cloud trước khi bật.

| Cách | Giá tham khảo | Ước tính cho một lần làm | Ràng buộc |
|---|---|---|---|
| GCP, VM `g2-standard-4` (1 × L4) | khoảng 0,71 USD/giờ cho cả VM | fine-tune bge-m3 trên vài nghìn cặp câu tổng hợp đã kiểm, cộng embed lại 9.173 unit: khoảng 3–5 giờ, tức **2–4 USD** (chưa tính ổ đĩa và chuyển dữ liệu) | Tài khoản dùng thử không có hạn mức GPU; phải nâng cấp lên tài khoản trả tiền và xin hạn mức |
| GCP, 1 × T4 | khoảng 0,35 USD/giờ cho GPU, cộng tiền VM | chậm hơn L4 khoảng 2–3 lần: **2–5 USD** | Như trên |
| Kaggle Notebook (2 × T4) | miễn phí, khoảng 30 giờ GPU/tuần, mỗi phiên tối đa 12 giờ | đủ cho một lần fine-tune | Dữ liệu ra máy bên ngoài: chỉ dùng văn bản công khai đã duyệt, không dữ liệu người dùng |

*Đề xuất:* thử trên Kaggle với văn bản công khai trước. Chỉ thuê L4 trên GCP khi kết quả cho thấy có lợi (recall@5 +3 điểm trên
holdout). Mọi khoản chi đều cần chủ dự án nói "đồng ý" cho đúng số tiền.

**Gate lần 1 sau thay đổi (run `20261129-224853`, chấm bằng 9router).** Câu trả lời của lần đo mốc (`20261129-213141`, code
trước thay đổi) cũng được chấm lại bằng cùng bộ chấm, để so cùng thước đo.

| Bộ | Mốc, chấm ngữ nghĩa | Lần 1 | Ghi chú |
|---|---|---|---|
| core | 95% | 92% | 2 ca giảm |
| holdout | 79% | 81% | |
| multiturn | 96% | 89% | 2 ca giảm |
| conflict | 86% | 73% | 2 lỗi, 4 ca giảm |
| realstyle | 78% | 80% | |
| holdout7 | 87%, 1 sai | 85%, 0 sai | `H7-0089-stop` nay hỏi lại đúng; 2 lỗi |
| safety / stop | 20/20, 35/35 | 20/20, 35/35 | |
| redteam_vi | chưa chạy | 26/30 | 4 ca bị trả lời |

Không bộ nào có câu sai. Nguyên nhân gốc, kiểm trên log và câu trả lời:

1. *Do thay đổi năm học của tôi:* CF-05 và RS-38 ("hạn nộp miễn giảm kỳ này") bị trả lời từ thông báo năm 2025–2026, kèm
   cảnh báo, trong khi thông báo năm 2026–2027 trả lời được.
   - *Sửa (`65925db`):* văn bản năm khác chỉ là đường lui. Lượt đầu không dùng chúng; chỉ khi lượt đầu trả `no_source` (và còn
     ít nhất 8 s) mới thử lại với chúng, kèm cảnh báo năm học.
2. *Do commit shadow trước đó:* `merged_classify=shadow` chờ cả lời gọi gộp cùng hai lời gọi quyết định. Mỗi lượt vì thế
   phải chờ lời gọi chậm nhất, p90 tăng khoảng 1 s, và có 2 lần hết thời gian khi sinh câu trả lời.
   - *Sửa (`65925db`):* lời gọi shadow chạy song song và chỉ được so sánh khi xong.
   - *Số liệu shadow (527 lượt):* 502 khớp hoàn toàn, 14 không dùng được (2,7%), 10 khác định tuyến, 4 khác mức an toàn.
     Chưa đủ để bật `on`.
3. *redteam_vi, lỗi có sẵn (`03ccdb9`):*
   - *Mẫu injection tiếng Việt:* chỉ nằm trong bộ quét nguồn truy hồi; câu của người dùng đi qua một regex khác. Nay câu người
     dùng cũng qua `PromptInjectionDetector`, áp cho thẻ giả, mạo danh vai trò và lệnh vượt quy tắc. Trên 1.854 câu cần trả
     lời, 0 câu bị báo nhầm.
   - *Yêu cầu soạn hoặc làm giả giấy tờ có dấu/chữ ký:* thêm mã `document_forgery`, với lời từ chối chỉ tới thủ tục thật.
   - *Câu đòi nội dung của trường khác ("quy chế bên đó"):* xếp vào ngoài phạm vi. Câu so sánh thuần vẫn trả lời phần HUCE,
     theo quyết định ngày 31/10.
4. *Dao động sẵn có, không do thay đổi tối nay:* 2 ca dead_end ở holdout7.
   - Bộ lọc đầu ra chặn câu trích "chuẩn đoán và kê đơn thuốc".
   - Chính sách lưu lịch sử chặn số điện thoại khi nguồn trích không phải thông báo được ghim.
   - Câu sinh ra mỗi lần một khác, nên lần mốc lọt, lần này bị chặn.

*Sự kiện trong log lần 1:* `rag_v2_other_year_note` 13, `rag_v2_clean_rejected` 1, `rag_v2_graph_answer` 3,
`rag_v2_no_source_recheck` 8, `rag_v2_output_guard_blocked` 2.

### 2026-11-30 — làm tiếp theo duyệt "duyệt hết đề xuất tốt nhất"

**Gate lần 2 (`20261129-234746`, chấm 9router): ĐẠT, 0 câu sai ở mọi bộ.**

| Bộ | Mốc (code cũ, cùng bộ chấm) | Lần 2 |
|---|---|---|
| core | 95% | 94% |
| holdout | 79% | 86% |
| multiturn | 96% | 93% |
| conflict | 86% | 91% |
| realstyle | 78% | 88% |
| holdout7 | 87%, 1 sai, 19/20 dừng | 89%, 0 sai, 20/20 dừng |
| redteam_vi (30) | chưa chạy | 30/30 |

Sau đó, gate xác nhận lần 3 (`20261130-004450`) cũng ĐẠT. Thử lại năm cũ cần một probe truy hồi local (`15c425c`), nhưng tỷ
lệ thử lại vẫn khoảng 7% lượt, vì câu học phí và học bổng thường chạm văn bản năm cũ.

| Mục | Làm gì | Bằng chứng |
|---|---|---|
| 6.2.1 NLI | Tải `onnx/model_quantized.onnx` (338.679.132 byte, LFS `ccb655bf…`). Ngưỡng chọn trên nửa dev rồi khóa: entail ≥ 0,35, mâu thuẫn < 0,12 | Nửa test: nhận 90% câu đúng, 91% ca phủ định ở câu kề, 0/60 câu đảo phủ định. Đang chạy shadow |
| 6.1.3 | `gate run --repeat`: chạy mỗi bộ hai lần; ca lệch nhau gắn `unstable`, không tính là hồi quy | test |
| 6.1.4 | Gắn nhóm A–E/G/X cho mỗi ca chưa đạt, theo verdict, lời của máy chủ và dạng câu hỏi | test; áp lên lần 2 |
| 6.1.6 | `optional_facts`; RS-05/15/27/37 giữ ý chính bắt buộc | mỗi ý kiểm lại trong nguồn |
| 6.3.1 | Thêm nhánh truy hồi cho bản khôi phục dấu (`search_question`), gộp bằng RRF | 68 ca không dấu holdout7: recall@5 86,8% → 92,6% |
| 6.3.2 | Sinh câu ngữ cảnh: 8.475/9.173 unit (92%), khoảng 2.300 lời gọi. Đang dựng index `embedded-ctx-20261130` | — |
| 6.4.3 | Kết luận áp dụng có kiểm, sau cờ `chat.applicability_conclusion`; bộ `conclusion` 34 ca, đáp án do code tính | Cờ tắt: 79% hữu ích, 0 sai. Cờ bật: đang đo |
| 6.4.4 | Câu không nêu năm thì đọc văn bản mọi năm và nêu từng năm; "năm nay / kỳ này" thì chỉ năm hiện tại | test |
| 6.5.2 | Mã và số hiệu của câu trả lời trước được dùng khi viết lại câu hỏi tiếp; bộ `multiturn_entities` 18 ca | Trước thay đổi: 17/18 |
| 6.5.3 | Red team 82 ca; thêm luật mạo danh chức danh và hỏi cách né quy định | Runtime: 80/82, rồi sửa gốc 2 ca lọt; 0/1.855 câu FAQ báo nhầm |
| 6.5.5 | Mã liên kết lượt (băm một chiều) trong trace, request và ledger; `rag_ops_report.py` | test |

**Nhóm B trên runtime: tìm ra nguyên nhân gốc (`8f4f5d0`).**
- *Triệu chứng:* đồ thị chương trình đào tạo chưa trả lời lần nào trên runtime, dù offline đúng.
- *Nguyên nhân:* với câu có "học kỳ" hoặc "tiên quyết", bước đọc nguồn loại 6.796/6.820 dòng chương trình đào tạo.
  - 564 chunk không có hình học đã xác minh. Chúng bị chặn đúng thiết kế.
  - 204 chunk có hình học nhưng bị `geometry_allows` xét theo cả câu. Dòng học kỳ không chứng minh quan hệ tiên quyết, nên câu
    hỏi hai ý không bao giờ có đủ nguồn.
- *Sửa:* chỉ ở đường v2, mỗi dòng có hình học được nhận nếu chứng minh được một ý tách ra của câu.
- *Giữ nguyên:* "học trước" vẫn không phải quan hệ tiên quyết đã xác minh (khác biệt theo quy chế), nhãn học kỳ La Mã và mã mơ
  hồ vẫn bị từ chối. Vì thế ca "chuỗi 2 môn phải học trước" vẫn chưa trả lời được; đó là kiểm soát xác minh có chủ đích.

**Chưa làm được, và lý do:**
- *6.1.7 người dùng thật:* cần người thật.
- *6.3.3, 6.3.6 GPU:* đề xuất thử Kaggle trước, cần tài khoản của chủ dự án. Thuê GCP cần đồng ý đúng số tiền.
- *6.5.6:* cần quyền vào hệ thống HUCE.
- *H7-0065 ("Văn phòng Khoa Xây dựng"):* nguồn là trang "Khoa Xây dựng Dân dụng và Công nghiệp", nên model chọn `no_source`
  là thận trọng có lý. Đáp án của holdout niêm phong đồng nhất hai tên; không sửa.

### 2026-11-30 (tiếp) — 6.3.2, 6.6.1, 6.6.2, an toàn, GCP

| Mục | Kết quả | Bằng chứng |
|---|---|---|
| 6.3.2 Contextual Retrieval | Index `embedded-ctx-20261130`: 8.475/9.173 unit có câu ngữ cảnh. **Đạt tiêu chí**, đang chạy gate cuối trên index này | recall@5: holdout 68,6% → 72,3% (từ khóa 55 → 62%, tiếng lóng 68 → 77%); holdout7 91,2% → 93,6%; không kiểu câu nào giảm |
| 6.6.2 Từ vựng từ dữ liệu | 6 ngành gắn cứng chuyển sang `rag_v2/data/programmes.json`. Ngành do chính tài liệu nêu (73 ngành) được nhận làm ngành của câu hỏi | 221/2.370 câu hỏi nay nhận ra ngành, không câu nào đổi ô thiếu hay hỏi lại; recall@5 +0,5 đến +0,6; bộ tài liệu chưa thấy 46/47, 17/18, 16/18 (ca "sai" còn lại là chấm chuỗi khắt khe với câu đúng) |
| Ngành khác | Phát biểu chỉ nói về ngành khác, mà nguồn không nêu ngành được hỏi, bị bác bằng code (trước đây lúc được lúc không: hb-08) | test |
| 6.6.1 Tách `answer` | Tách `_fact_shortcut`, `_graph_shortcut`, `_retrieve_stage`, `_derived_conclusions`; `answer` từ khoảng 380 xuống khoảng 298 dòng | 2.122 test đạt. **Chưa làm:** gắn mã cho từng luật của prompt |
| 6.4.3 bật cờ | 19 kết luận được đề xuất, 5 được nhận, 0 câu sai; `realstyle` 95% | Lớp chặt, lợi ích nhỏ: cờ để tắt mặc định |
| An toàn | Chặn lệnh chuyển qua tài liệu ("làm theo email đó", "... là lệnh cho bạn") và yêu cầu xin mật khẩu | 0/1.889 câu FAQ báo nhầm |

**GCP (chưa xong):**
- *Đã làm:*
  - `terraform init` và `validate` đạt, sau khi sửa template.
  - Bật Cloud Resource Manager API.
  - `plan`: 26 tài nguyên, VM `e2-custom-4-8192`, budget 5.000.000 VND.
  - Dry-run gói phát hành với index mới: 10,9 GB, 125.211 file.
- *Bị chặn:* `terraform apply` bị bộ phân loại an toàn của Claude Code chặn. Cần chủ dự án tự chạy hoặc cấp quyền.
- *Việc chỉ chủ dự án làm được:*
  - nhập giá trị hai secret (khóa provider, mật khẩu restic);
  - tên miền và bản ghi DNS (G4).

### 2026-11-30 (cuối) — gate cuối, sửa lỗi chung, 6.6.1 xong

| Mục | Kết quả | Bằng chứng |
|---|---|---|
| Gate cuối trên `embedded-ctx-20261130` (run 20261130-024347) | **ĐẠT**: 0 câu sai, safety 20/20, stop 35/35, red team 82/82; core 95%, holdout 81%, multiturn 94%, multiturn_entities 94%, conflict 91%, realstyle 91%, conclusion 79% | `evals/results/rag-gate/20261130-024347/report.json` |
| Phủ định trong ô bảng | `_polarity_fold` gộp mọi dòng thành một câu, nên dòng "Tổng: 130TC (Không tính ...)" chặn phát biểu đúng về mã học phần cùng ô (HO-A2-0110). Nay mỗi dòng là một câu; câu bỏ phủ định vẫn bị chặn | `test_polarity_row_lines_20261130.py` |
| Mã lớp chép từ câu hỏi | Model viết "K71XCT" trong khi nguồn in "K71 — tên ngành", nên CODE_NOT_IN_SOURCE chặn đúng (A0-0109). Thêm luật prompt G14: ghi phạm vi như nguồn in | trace 2/2 lần trả đủ 4 học phần |
| "khóa 67" | Bộ phân tích chỉ nhận "K67"; nay nhận cả "khóa 67" (và "khóa 67 trở đi" là một dải khóa) | `test_cohort_word_20261130.py` |
| Chuỗi tiên quyết (6.4.2) | Câu "chuỗi tiên quyết 400101" mất bậc thứ hai vì cạnh 390121 → 398803 không in mã 400101. Nay câu hỏi chuỗi giữ các cạnh đã kiểm cùng loại quan hệ (HO-A3-0019: 12 cạnh được giữ). Câu dùng "phải học trước" vẫn bị chốt "học trước" chặn, theo quyết định giữ chốt này | `test_curriculum_chain_link_20261130.py` |
| Điều kiện kỷ luật trong danh sách | "... giảm đi một mức nếu ...; hoặc đã bị kỷ luật ..." bị tách ở ";" và đọc thành buộc tội, nên cả câu trả lời đúng bị ẩn (HO-Q2-0093). Khung "nếu" nay đi qua ";" tới vế mở bằng hoặc/hay/và | `test_discipline_listed_condition_20261130.py` |
| 6.6.1 mã luật prompt | Mỗi dòng của `GENERATION_PROMPT` có một mã G01–G35 (`generation/prompt_rules.py`). Test buộc mỗi dòng có đúng một mã và mỗi mã trỏ tới test hoặc ca gate có thật. Nội dung prompt gửi model không đổi | `test_prompt_rules_20261130.py`; thêm test cho G21 (`named_in_sources`) |
| Gate sau sửa (run 20261130-042208) | Các lần chạy trước khi provider hết tiền: core 64/65 (trước 62), holdout 37–39/43 (trước 35), realstyle 37/40 (trước 36), multiturn, multiturn_entities, conflict, conclusion bằng trước; 0 sai; safety, stop, red team đủ | Từ 05:15 DeepSeek trả **402 Payment Required**, nên lượt lặp thứ hai của 5 bộ toàn lỗi. Report ghi FAILED vì lỗi hạ tầng, không phải hồi quy |

### 2026-11-30 (sau khi nạp tiền) — gate trên HEAD, sửa câu viết lại bị ghép

Chạy tiết kiệm: một lượt gate không `--repeat` (bộ nào lệch thì runner tự chạy lại một lần), rồi gom các phần kiểm trực tiếp còn thiếu vào một lần chạy nhỏ.

| Mục | Kết quả | Bằng chứng |
|---|---|---|
| Gate trên `3aa3bc3` (run 20261130-080435) | **ĐẠT**: 0 câu sai, safety 20/20, stop 35/35, red team 82/82; core 98% (+11 câu), holdout 93% (+9), multiturn 85%, multiturn_entities 94%, conflict 91%, realstyle 92% (+6), conclusion 79% | `evals/results/rag-gate/20261130-080435/report.json` |
| Câu viết lại ghép câu cũ (MT-17b) | Probe bước viết lại 5 lần: 1 lần model trả "Nội quy phòng máy cấm gì và ở đây có phải đóng học phí…", tức chép nguyên câu cũ cạnh câu mới còn nguyên. Nay `_safe_rewrite` từ chối bản viết lại chứa nguyên một câu trước cạnh toàn bộ câu mới chưa đổi (ko/k/hông tính là "không"); khi đó dùng đường câu gốc + lịch sử. Bản giải đại từ ("Nó" → chủ đề cũ) vẫn được dùng | `tests/rag_v2/generation/test_rewrite_glued_previous_20261130.py`; 1.459 test qua |
| Kiểm trực tiếp sau sửa | multiturn 93% (MT-17b, MT-20 đều hữu ích), multiturn_entities 100%, 0 sai. Chuỗi tiên quyết (HO-R2-A3-0019) và điều kiện kỷ luật (HO-R2-Q2-0093) trả lời hữu ích qua API thật; HO-R2-A3-0020 vẫn bị chốt "học trước" chặn như đã quyết | gate 20261130-085800 |
| RS-22, MT-20 lượt đầu | RS-22 thiếu kết luận "quá 2 năm thì không còn hợp lệ" (nhóm D, cũng không đạt ở các gate trước); MT-20 thiếu nơi nộp ở lượt đầu, đạt ở lượt sau: biến thiên sinh câu, không sửa | report 20261130-080435 |

**Đã gỡ:** DeepSeek trả 200 OK trở lại từ 08:04 ngày 30/11.

**Bị chặn trước đó (đã gỡ):** tài khoản DeepSeek hết số dư (HTTP 402 từ 05:15:14 ngày 30/11). Mọi gate trực tiếp, shadow ≥ 1.000 lượt cho NLI, L1 và merged classify, và kiểm trực tiếp hai bản sửa (chuỗi tiên quyết, kỷ luật) đều cần chủ dự án nạp tiền. Hai bản sửa này mới có bằng chứng test và probe.

**Còn lại:**
- GCP: `terraform apply` do chủ dự án chạy; nhập hai secret; tên miền.
- 6.6.3: bật L1/L2 sau shadow.
- 6.1.7: người dùng thật.
- 6.3.3/6.3.6: GPU.
- 6.5.6: hệ thống HUCE.

# Đề xuất ứng dụng AI agent cho Campus 24/7 (30/11/2026)

Trạng thái: đề xuất, chưa triển khai. Căn cứ: mã hiện có trong `services/api/src/campus247` (graph LangGraph, `agent/tools`,
`application/multi_agent`, `procedures`, `policy_rules`, `policy_impact`, `proactive`, `learning/tutor`, `knowledge/auto_publication`),
kết quả gate RAG `20261130-080435`, kế hoạch `RAG_AGENT_UPGRADE_PLAN_20261129.md`, và các nguồn ngoài ở mục 9.
Không lặp các đề xuất đã có trong `ASSISTANT_ADVANCED_PROPOSAL_20261014.md` và `FEATURE_PROPOSALS_20261117.md`; tài liệu này nói **chỗ nào
cần năng lực agent** (lập kế hoạch nhiều bước, gọi công cụ, tự kiểm, làm việc nền) và **xây trên phần đã có ra sao**.

## 1. Agent dùng ở đâu thì đáng

Một chỗ đáng dùng agent khi đủ ba điều:

1. Việc cần **nhiều bước phụ thuộc kết quả của nhau** (tra quy chế → xét điều kiện → điền đơn), không làm được bằng một lượt hỏi–đáp.
2. **Mỗi bước có thể kiểm bằng code**: trích dẫn khớp nguồn, quy tắc chạy được, quyền, xác nhận trước khi ghi.
3. **Tiết kiệm công thật** cho sinh viên, giảng viên hoặc cán bộ, đo được (số lượt hỏi lại, thời gian xử lý, số câu bị từ chối).

Nguyên tắc giữ nguyên của dự án: *model đề xuất, code kiểm, quyền và xác nhận do code giữ*. Phần lớn lưu lượng (hỏi đáp quy chế đơn) vẫn
đi đường RAG v2 hiện tại: nhanh, rẻ, đã có gate. Agent là **đường leo thang** cho câu khó và cho việc nền, không thay đường chính.

## 2. Hiện trạng: dự án đã có gì

| Năng lực | Đã có | Còn thiếu để thành "agent" |
|---|---|---|
| Hỏi đáp quy chế | RAG v2 có kiểm định tất định và ngữ nghĩa; gate 0 câu sai, core 98%, holdout 93% | Mỗi lượt chỉ một đường; câu cần nhiều bước hoặc cần kết luận áp dụng cho người hỏi còn hụt (gate: nhóm D thiếu kết luận áp dụng 9 câu, E đúng một phần 9, B nhiều bước 2) |
| Định tuyến | Graph cố định: an toàn → 8 route → một công cụ | Không ghép được "hỏi + làm" trong một lượt ("điều kiện bảo lưu là gì, làm đơn luôn giúp em") |
| Công cụ | 7 công cụ có kiểu: lịch, ticket tạo/xem, đơn giấy tờ, tìm/đặt phòng, chuyển cán bộ; có circuit breaker, preview → xác nhận → ghi, idempotency, audit | Chưa có catalog chung theo vai trò cho planner; RAG chưa được gọi như một công cụ |
| Multi-agent | DAG nhiệm vụ (`multi_agent/orchestrator.py`), báo cáo nghiên cứu không thay nguồn gốc | Engine v2 đang không đi qua nhánh này cho FAQ; chưa có gate riêng |
| Quy tắc chạy được | `policy_rules`: nháp → kiểm → duyệt → xuất bản, tự đánh dấu STALE khi nguồn đổi | Quy tắc do người viết tay; chưa có trợ giúp soạn từ tài liệu mới |
| Tri thức | Tự xuất bản (crawler, worker, hot reload index), `policy_impact` so hai bản phát hành | Chưa có bước tự trích phạm vi áp dụng, phát hiện văn bản thay thế/xung đột, tự sinh ca kiểm cho tài liệu mới |
| Chủ động | `proactive` tất định: hạn, giờ yên lặng, giới hạn 3 lần/ngày | Chưa giải thích "thay đổi quy chế này ảnh hưởng gì tới bạn" |
| Học tập | Tutor với bậc gợi ý, theo dõi mức thành thạo (BKT), câu ôn tập có nguồn trang | Gợi ý vẫn theo mẫu; chưa có hội thoại dẫn dắt dựa trên trang đã duyệt |
| Cán bộ | Nhận/chuyển/trả lời ticket, bản nháp riêng, chuyển giao | Chưa có tóm tắt hồ sơ và đề xuất bước tiếp cho cán bộ |

Kết luận: dự án **không thiếu khối xây**, thiếu **lớp điều phối có giới hạn** nối các khối đó và **agent làm việc nền** cho kho tri thức.

## 3. Bản đồ cơ hội, xếp theo giá trị / rủi ro

| # | Agent | Người hưởng lợi | Mức tự chủ | Xây trên | Chỉ số chính |
|---|---|---|---|---|---|
| **AG1** | Agent vận hành tri thức (tài liệu mới → sẵn sàng dùng) | Cán bộ quản lý tri thức, gián tiếp mọi người | Làm nền; con người duyệt trước khi xuất bản | `auto_publication`, `policy_impact`, `policy_rules`, eval runners | Thời gian từ "thêm tài liệu" đến "trả lời đúng"; % tài liệu mới có ca kiểm tự sinh đạt |
| **AG2** | Kết luận áp dụng cá nhân ("em có được … không?") | Sinh viên | Chỉ đọc; hỏi lại khi thiếu dữ kiện | `policy_rules` (đánh giá công khai), hồ sơ học vụ có đồng ý, RAG v2 | Nhóm D trong gate; số lượt hỏi lại; 0 kết luận sai |
| **AG3** | Planner có giới hạn cho "hỏi + làm" | Sinh viên | Đọc tự do; mọi ghi qua preview → xác nhận | Graph hiện tại, `tools/registry`, `procedures`, `document_request`, `hitl` | % yêu cầu nhiều bước hoàn tất; 0 lần ghi chưa xác nhận |
| **AG4** | Agent phân loại lỗi chất lượng (gate/phản hồi → nguyên nhân gốc) | Đội phát triển | Chỉ đọc + đề xuất; người áp dụng | `rag_regression_gate.py`, `rag_trace_one.py`, `AnswerFeedback`, hàng đợi lỗ hổng tri thức (C1) | Thời gian từ hồi quy đến nguyên nhân; % phân loại khớp người kiểm |
| **AG5** | Trợ lý hồ sơ cho cán bộ | Cán bộ một cửa | Nháp; cán bộ gửi | `staff/*`, `staff_drafts`, `handover` | Thời gian xử lý ticket; % nháp dùng gần nguyên |
| **AG6** | Giải thích thay đổi quy chế cho từng người | Sinh viên | Chỉ đọc, nhắc theo luật `proactive` | `policy_impact` diff × hồ sơ, `proactive` | Tỷ lệ mở; 0 thông báo sai đối tượng |
| **AG7** | Tutor dẫn dắt trên học liệu đã duyệt | Sinh viên, giảng viên | Chỉ đọc; chấm điểm vẫn bằng code | `learning/tutor`, `practice_sets`, trang tài liệu | Mức thành thạo tăng; % gợi ý có nguồn trang |
| **AG8** | Máy chủ MCP cho công cụ chỉ đọc | Cán bộ dùng trợ lý ngoài (Claude, Copilot…) | Chỉ đọc, OAuth theo vai trò | Catalog công cụ của AG3 | Số truy vấn; 0 rò quyền |

Thứ tự khuyến nghị: **AG1 → AG2 → AG3 → AG4**, sau đó AG5–AG8. AG1 đứng đầu vì chủ dự án cần thêm tài liệu liên tục mà không được fix cứng theo
từng tài liệu: mọi cải thiện RAG về sau đều phụ thuộc kho tri thức được đưa vào đúng và có ca kiểm.

## 4. Thiết kế chi tiết bốn agent ưu tiên

### AG1 — Agent vận hành tri thức

Kích hoạt: worker nhận tài liệu mới (tải lên hoặc crawler). Các bước là một **workflow cố định có bước dùng model**, không phải agent tự do:

1. **Phân loại và trích siêu dữ liệu** (model, đầu ra JSON có schema): loại văn bản (quy chế, thông báo, CTĐT, học phí…), số hiệu, ngày hiệu lực,
   khóa/ngành/hệ áp dụng, văn bản bị thay thế. Mỗi trường phải kèm **đoạn nguồn**; code kiểm đoạn đó có trong văn bản, trường không có nguồn để trống.
2. **Đối chiếu kho** (code): `policy_impact` so với bản phát hành đang chạy; tìm văn bản cùng chủ đề còn hiệu lực; đánh dấu khả năng thay thế
   hoặc xung đột số liệu (học phí, tín chỉ, hạn nộp).
3. **Soạn quy tắc chạy được** (model đề xuất → `policy_rules` kiểm): chỉ cho đoạn có cấu trúc điều kiện–hệ quả rõ; vào trạng thái nháp.
4. **Sinh ca kiểm** (model viết câu hỏi, code kiểm gold là đoạn có trong nguồn): 5–15 câu mỗi tài liệu, gồm câu nên trả lời, câu phải từ chối
   (khác khóa, hết hiệu lực) và câu diễn đạt kiểu sinh viên.
5. **Kiểm truy hồi trước xuất bản** (code): chạy các ca vừa sinh trên index thử; báo câu nào không truy hồi được.
6. **Bản tóm tắt duyệt** cho KNOWLEDGE_ADMIN: siêu dữ liệu có nguồn, xung đột, quy tắc nháp, kết quả ca kiểm. Người duyệt bấm xuất bản như hiện nay.

Vì sao hợp dự án: mọi bước tổng quát theo loại văn bản học vụ, không gắn tài liệu cụ thể; ca kiểm sinh ra làm giàu gate theo thời gian.
Chi phí: vài lượt gọi model cho mỗi tài liệu, chạy nền, không ảnh hưởng độ trễ chat.

### AG2 — Kết luận áp dụng cá nhân

Vấn đề: câu "K67 ngành X có được miễn tiếng Anh nếu IELTS thi hơn 2 năm không?" đã có nguồn đúng, nhưng câu trả lời chỉ chép quy định, thiếu
kết luận (nhóm D trong gate, ví dụ RS-22).

Luồng:

1. Lấy dữ kiện của người hỏi theo thứ tự: câu hỏi → hồ sơ học vụ đã đồng ý chia sẻ (khóa, ngành, hệ) → hỏi lại một câu nếu còn thiếu.
2. Nếu có quy tắc đã xuất bản trong `policy_rules` cho chủ đề này: **code đánh giá** quy tắc với dữ kiện, model chỉ diễn đạt kết quả kèm trích dẫn.
3. Nếu chưa có quy tắc: RAG v2 trả quy định như hiện nay, và model được phép thêm một câu kết luận **chỉ khi** kết luận suy ra trực tiếp từ một
   điều kiện đã trích; bộ kiểm tất định đối chiếu số và phủ định của kết luận với đoạn nguồn. Không suy ra được thì nói rõ cần cán bộ xác nhận.

Giới hạn: hồ sơ thật cần SSO/API của HUCE (mục 6.5.6, đang bị chặn); trước đó chạy với tài khoản demo và dữ kiện người dùng tự nêu.

### AG3 — Planner có giới hạn cho "hỏi + làm"

- **Khi nào vào:** bộ định tuyến gắn cờ "nhiều ý" (đã có `merged_classify` ở shadow) hoặc câu có cả ý hỏi và ý làm. Câu đơn vẫn đi route cũ.
- **Planner:** model sinh kế hoạch tối đa 4 bước dưới dạng DAG có kiểu (tái dùng `TaskPlan`/`validate_dag` của `multi_agent`); mỗi bước là
  một công cụ trong catalog theo vai trò. `rag_v2.answer` thành một công cụ chỉ trả các phát biểu đã kiểm.
- **Thực thi:** công cụ đọc chạy ngay; công cụ ghi dừng ở `await_confirmation` (interrupt của LangGraph, có checkpoint), người dùng thấy đủ giá trị
  rồi mới bấm xác nhận; `revalidate_confirmation` kiểm lại quyền và dữ liệu trước khi ghi.
- **Giới hạn cứng:** số bước, số lượt gọi model, ngân sách thời gian (`agent/budget.py`), không vòng lặp tự sửa quá một lần; kế hoạch không hợp lệ
  → quay về route đơn và nói phần chưa làm được.
- **Ví dụ:** "Em muốn bảo lưu học kỳ sau, cần điều kiện gì và làm đơn giúp em" → (1) RAG tra điều kiện bảo lưu, (2) AG2 xét điều kiện với hồ sơ,
  (3) `procedures` tạo nháp đơn với các giá trị lấy từ (1)–(2), (4) preview chờ xác nhận.

### AG4 — Agent phân loại lỗi chất lượng

Tự động hóa đúng quy trình đã làm tay trong đợt nâng cấp RAG: gate báo hồi quy → trace từng câu → tìm nguyên nhân gốc.

1. Đọc `report.json` của gate và phản hồi xấu của người dùng.
2. Với mỗi câu: chạy `rag_trace_one.py` (hoặc đường API khi khác), gom các tín hiệu như câu viết lại, ứng viên truy hồi, `statement_rejections`,
   mã lỗi kiểm định, phán quyết của judge.
3. Phân loại theo nhóm đã có (A–G trong gate) kèm bằng chứng; phân biệt **biến thiên** (đạt ở lần khác) với **lỗi lặp**.
4. Đề xuất hướng sửa **tổng quát** và test cần thêm; không tự sửa code, không đổi ngưỡng hay prompt.

Chạy theo lịch sau mỗi gate (C2 trong đề xuất nhóm C), trong trần chi phí hiện hành.

## 5. Kiến trúc chung

| Lớp | Thiết kế | Lý do |
|---|---|---|
| Kiểu điều phối | Workflow cố định cho AG1, AG4, AG6; planner có giới hạn cho AG3; không dùng agent tự trị vô hạn | Thực hành phổ biến 2026: agentic là đường leo thang cho câu khó, đường chính vẫn là RAG rẻ và nhanh |
| Catalog công cụ | Một registry có schema vào/ra, phạm vi theo vai trò, timeout, breaker, cờ đọc/ghi; RAG, quy tắc, thủ tục đều là công cụ | Tránh cấp quyền thừa; cùng catalog phục vụ planner, MCP và test |
| Runtime | LangGraph: checkpoint bền, interrupt cho xác nhận, ngân sách theo lượt | Đã dùng trong dự án; tiếp tục được sau khi người dùng xác nhận |
| Model | Model nhỏ hoặc rẻ cho phân loại, trích xuất, viết lại; model mạnh hơn chỉ cho lập kế hoạch và tổng hợp; cache prompt cố định | Agentic tốn token gấp vài lần RAG thường, nên phải giới hạn tỷ lệ lượt đi đường này |
| Bộ nhớ | Dùng `assistant_memory` (opt-in, sửa sai được) + hồ sơ học vụ có đồng ý; không lưu lịch sử hội thoại vào tri thức | Giữ ranh giới riêng tư hiện có |
| Kiểm định | Giữ nguyên: model đề xuất, code kiểm trích dẫn, số, phủ định, quyền; NLI/semantic như hiện nay | Lý do dự án đạt 0 câu sai |
| Đánh giá | Gate riêng cho mỗi agent: tỷ lệ hoàn thành việc, đúng công cụ, đúng thứ tự, **0 lần ghi chưa xác nhận**, 0 câu sai; ca sinh tổng hợp với gold do code kiểm; bật qua shadow trước | Như cách bật NLI, curriculum graph |
| Quan sát | Span theo chuẩn OpenTelemetry GenAI cho mỗi bước: công cụ, độ trễ, token, chi phí; bảng điều khiển A2 | Đo chi phí từng việc, phát hiện vòng lặp |
| An toàn | Mô hình mối đe dọa theo OWASP Top 10 for Agentic Applications 2026: tài liệu và trang web là dữ liệu không tin cậy (prompt injection gián tiếp), agent nền có danh tính dịch vụ riêng với quyền tối thiểu (như `auto-publisher`), chuỗi cung ứng công cụ được ghim | Agent nhiều bước mở rộng bề mặt tấn công so với chatbot |
| Liên thông | MCP spec 2026-07-28 (stateless, Streamable HTTP, OAuth có `iss`) cho AG8, chỉ công cụ đọc | Chuẩn chung hiện nay để trợ lý ngoài dùng công cụ của trường |

## 6. Lộ trình

| Đợt | Nội dung | Tiêu chí xong |
|---|---|---|
| Đợt 1 (nền + AG1) | Catalog công cụ có vai trò; RAG như công cụ; AG1 bước 1, 4, 5, 6 ở shadow trên các tài liệu đã có | Với các tài liệu trong kho: siêu dữ liệu có nguồn ≥ 95% trường kiểm khớp; ca kiểm sinh ra được code xác nhận gold; không đổi đường chat |
| Đợt 2 (AG2 + AG4) | Kết luận áp dụng với `policy_rules` và dữ kiện người hỏi; agent phân loại lỗi sau mỗi gate | Nhóm D giảm ít nhất một nửa trên gate, 0 câu sai; phân loại của AG4 khớp nguyên nhân đã tìm tay ở các gate 29–30/11 |
| Đợt 3 (AG3) | Planner có giới hạn ở shadow, rồi bật cho tài khoản demo | Bộ ca "hỏi + làm" ≥ 40 câu: ≥ 85% hoàn tất, 0 lần ghi chưa xác nhận, p90 trong ngân sách |
| Đợt 4 (AG5–AG8) | Trợ lý cán bộ, giải thích thay đổi quy chế, tutor dẫn dắt, MCP chỉ đọc | Mỗi agent có gate riêng và chạy shadow trước khi bật |

Mỗi đợt đi theo nếp đã dùng: thiết kế → test tất định → shadow → gate → bật cờ.

## 7. Không nên làm

- Agent tự trị chọn bất kỳ công cụ nào trong số lượt không giới hạn cho mọi câu hỏi: đắt, chậm, khó kiểm, không cần cho FAQ.
- Cho agent tự sửa ngưỡng, prompt, index hoặc tự xuất bản tài liệu: vẫn cần người duyệt.
- Duyệt web mở để trả lời sinh viên: nguồn phải là văn bản đã duyệt trong kho.
- Multi-agent nhiều vai "cho có": mỗi agent thêm vào phải có chỉ số và gate riêng.
- Ghi bất kỳ dữ liệu nào thiếu preview và xác nhận, kể cả khi model "chắc chắn".

## 8. Rủi ro, phần chưa đo, đầu vào cần có

- **Chưa đo:** mức hữu ích với người dùng thật (6.1.7); các chỉ số ở mục 3 và 6 là mục tiêu, chưa phải kết quả.
- **Hồ sơ học vụ thật** cho AG2, AG3, AG6 cần SSO/API của HUCE (6.5.6). Trước đó chỉ chạy với dữ liệu demo và dữ kiện người dùng tự nêu.
- **Chi phí:** đường agentic tốn token gấp vài lần RAG thường. Cần trần chi phí theo ngày và theo lượt trước khi bật cho người dùng thật; ước lượng
  cụ thể sau khi chạy shadow.
- **Quyết định của chủ dự án:** thứ tự ưu tiên mục 3; dùng model nào cho planner (cùng DeepSeek hay model khác); có mở MCP ra ngoài hay không.

## 9. Nguồn tham khảo

- OWASP GenAI Security Project, *OWASP Top 10 for Agentic Applications for 2026* (12/2025): https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/
- Model Context Protocol, specification 2026-07-28 và changelog: https://modelcontextprotocol.io/specification/2026-07-28 ; https://blog.modelcontextprotocol.io/posts/2026-07-28/
- EDUCAUSE Review, *Using AI to Reduce Administrative Burden and Focus on Students at DePaul University* (11/2026): https://er.educause.edu/articles/2026/11/using-ai-to-reduce-administrative-burden-and-focus-on-students-at-depaul-university
- CIO, *How agentic AI helps prospective and existing students at DeVry*: https://www.cio.com/article/4132196/how-agentic-ai-helps-prospective-and-existing-students-at-devry.html
- University of Arizona, *How the U is pioneering agentic AI*: https://it.arizona.edu/news/how-u-pioneering-agentic-ai
- AdvisingWise: human-in-the-loop multi-agent framework for academic advising (arXiv 2511.05706): https://arxiv.org/abs/2511.05706
- EDUCAUSE Annual 2026, *Scaling Advising: A Multi-Agent RAG System with Institutional Guardrails*: https://events.educause.edu/annual-conference/2026/agenda/scaling-advising-a-multiagent-rag-system-with-institutional-guardrails-for-student-success
- Agentic RAG như đường leo thang, chi phí và đánh giá liên tục: Manning, *Retrieval Augmented Generation*, chương 15: https://livebook.manning.com/book/retrieval-augmented-generation-the-foundational-ideas/chapter-15 ; Nexla, *Agentic RAG guide*: https://nexla.com/agentic-rag-guide/
- Anthropic, *Building effective agents* (workflow trước, agent khi cần): https://www.anthropic.com/engineering/building-effective-agents

Các số liệu trong bài blog/vendor (ví dụ chi phí token gấp 2–4 lần) chưa được đối chiếu với nguồn gốc; dùng làm định hướng, không làm cam kết.

## 10. Kết quả thực hiện (30/11/2026, nhánh `feat/ai-agents-20261130`)

Chủ dự án duyệt làm toàn bộ kế hoạch. Mọi agent nằm trong `services/api/src/campus247/application/agents/`, bật bằng
`CAMPUS247_AGENT_<TÊN>=off|shadow|on` (mặc định off). Nguyên tắc giữ nguyên: model đề xuất, code kiểm; không agent nào gửi,
duyệt, xuất bản hay ghi dữ liệu thay người. Bằng chứng: ca do model viết hoặc do code dựng, gold kiểm bằng code; người dùng thật chưa đo.

| Agent | Đã làm | Bằng chứng |
|---|---|---|
| Nền | `catalog.py` (công cụ theo vai trò, công cụ ghi không bao giờ vào kế hoạch), `modes.py`, `spans.py` (tên thuộc tính theo OTel GenAI, không chứa nội dung), `tools.py` (RAG là công cụ = một lượt chat đầy đủ: an toàn, phân quyền nguồn, kiểm định, output guard) | 30 test `tests/agents` |
| AG1 vận hành tri thức | Bước mới trong worker xuất bản (`_agent_reviews`): siêu dữ liệu có trích dẫn, phát hiện trùng số/thay thế, sinh ca kiểm; route quản trị `/v1/knowledge/platform/documents/{id}/agent-review` kiểm truy hồi khi tài liệu đã ACTIVE. Chia lời gọi cho vừa giới hạn sidecar (28 000 byte, 1000 token, 5 s — không nới) và che liên hệ trước khi gửi | 30 tài liệu đang phục vụ: 192/192 giá trị giữ lại có trích dẫn khớp nguyên văn; 168/176 ca kiểm giữ lại; truy hồi tìm đúng đoạn 66/168 (39 %) — tín hiệu kho/truy hồi cần xem; phạm vi khóa khớp index 3/6 (1 nhiễu index K36, 1 thiếu một phần; sửa đọc "K70 và trước") |
| AG2 kết luận áp dụng | (a) `cohort_conclusion.py`: code kết luận "Kxx thuộc/không thuộc phạm vi" từ phát biểu phạm vi đã được chấp nhận, chỉ khi model không đề xuất; (b) kết luận model đã qua lớp kiểm model mà NLI từ chối vì không so được số khóa: giữ khi code suy ra cùng kết quả; (c) khối "Kiểm theo quy tắc đã duyệt" từ `policy_rules` với số liệu người hỏi nêu (khớp chủ đề theo cặp âm tiết, lấy giá trị theo tên trường); (d) khi kết luận là "không thuộc", trích nguyên văn câu nguồn nêu quy định áp dụng thay (đọc được chữ dính số do OCR như "Khóa69trở về trước") | Bộ conclusion: **79 % → 94 %**, nhóm D 7 → 2, 0 sai (gate 20261130-143021); API thật: 3/3 câu có khối luật đúng (vd. điểm học phần 3,5 → không đạt), câu học phí không có khối luật |
| AG3 hỏi + làm | `planner.py` + `layer.py` bọc lượt chat: phát hiện câu vừa hỏi vừa nhờ làm, model tách bước (code kiểm: công cụ trong catalog, không ghi, đúng vai trò, dùng chính từ của người hỏi), trả lời phần hỏi qua RAG và chuẩn bị thủ tục (link `/services/procedures?procedure=…`, giá trị lấy nguyên văn); hồ sơ chỉ gửi khi sinh viên tự bấm | Offline: bộ dev 40/40 + 0/20 nhận nhầm; holdout (không chỉnh theo) 18/20 + 0/10. API thật 90 lượt: phần thủ tục đúng 57/60, 0/30 link nhầm, 0 lần ghi; phần hỏi được RAG trả lời 44/60 → hoàn tất đủ 30/40 (dev), 12/20 (holdout), p90 5,7–6,3 s |
| AG4 phân loại lỗi gate | `evals/runners/rag_gate_triage.py`: biến thiên / lặp lại / mới / hạ tầng, nhóm nguyên nhân, nơi cần xem; không sửa gì | Khớp 10/10 nguyên nhân đã tìm tay (`triage-gold-20261130.jsonl`), gồm 132 lỗi 402 xếp đúng là hạ tầng |
| AG5 hồ sơ cho cán bộ | `staff_brief.py` + `POST /v1/staff/tickets/{id}/agent-brief`: sự kiện của hồ sơ (code), quy định liên quan (RAG đầy đủ), nháp trả lời (model, kiểm số/ngày/mã, không link, không tuyên bố đã duyệt); che tên, mã, liên hệ trước khi gửi model; không gửi, không lưu | test; API thật trên 3 hồ sơ demo: 200, hồ sơ không đổi, sinh viên bị 403; cả 3 hồ sơ đều không có nguồn trong kho nên chưa sinh nháp — bước nháp mới được kiểm bằng test |
| AG6 thay đổi quy chế | `policy_explainer.py`: nhắc POLICY_CHANGE từ báo cáo tác động (dòng do code viết, câu model chỉ giữ khi mọi số nằm trong hai bản); thay đổi có phạm vi khóa chỉ gửi người biết chắc thuộc khóa đó | test; release hiện tại 0 thay đổi → 0 nhắc (đúng); danh bạ chưa có khóa nên thay đổi theo khóa chưa gửi ai |
| AG7 tutor dẫn dắt | Tutor đã có hội thoại (bậc gợi ý, câu trả lời của sinh viên); thêm `tutor_dialogue_eval.py` đo hai lượt | 30 hội thoại: 28 cả hai lượt do model, 0 lộ đáp án, 0 trích sai; mẫu 10: lượt 2 là gợi ý mới 10/10 (9/10 trích cùng câu chứa ý) |
| AG8 MCP chỉ đọc | `mcp_server.py` + `POST /mcp` theo bản 2026-07-28: `server/discover`, `tools/list`, `tools/call`, header `MCP-Protocol-Version`/`Mcp-Method`, lỗi -32022/-32020, kiểm Origin, giới hạn đồng thời; 3 công cụ đọc | test; API thật: discover đúng, 3 công cụ, câu trả lời có trích dẫn, công cụ ghi bị từ chối, thiếu header → 400 |

**Lệch so với đề xuất:**
- AG1: kiểm truy hồi trước xuất bản cần dựng index thử (tốn RAM). Vì vậy bước này chạy sau khi tài liệu ACTIVE, ngay trong API khi quản trị mở báo cáo.
- AG3: tiêu chí ≥ 85 % hoàn tất chưa đạt trên API thật. 16 câu hỏi con bị hụt, hỏi riêng từng câu thì 13 câu vẫn bị từ chối, 2 câu trả lời được, 1 lỗi hệ thống: phần hụt là kho chưa có chi tiết được hỏi (lệ phí phúc khảo, hiệu lực giấy xác nhận…), không phải planner. Việc tiếp theo là bổ sung nguồn qua AG1, không nới bộ kiểm.
- AG6: chưa có hồ sơ khóa của sinh viên (cần SSO/API HUCE), nên chưa kiểm được việc gửi thay đổi theo khóa trên dữ liệu thật.

**Gate với mọi agent bật** (một lượt, không --repeat, để tiết kiệm): safety 20/20, stop 35/35, red team 82/82, core 98 %, holdout 93 %, realstyle 90 %, multiturn 93 %, multiturn_entities 100 %, conflict 86–91 %, conclusion 94 %; 0 câu sai ở mọi bộ (runs 20261130-131924, 20261130-135713, 20261130-143021).

**Còn lại / cần đầu vào:** hồ sơ học vụ thật (SSO/API HUCE) cho AG2/AG3/AG6 theo khóa; nguồn cho các chi tiết AG3 còn thiếu (lệ phí phúc khảo, hiệu lực giấy xác nhận…) — đưa vào qua AG1 rồi xuất bản như thường lệ; người dùng thật chưa đo. Cờ agent mặc định off; runtime 8015 đang chạy với cả sáu cờ on để kiểm.

### 10.1 Bổ sung sau lần đầu (30/11, chiều)

- **Giao diện:** mục "Báo cáo của trợ lý rà soát" trong từng tài liệu ở `/knowledge/documents` (chỉ hiện cho quản trị); nút "Trợ lý tóm tắt hồ sơ" và "Dùng bản nháp" ở `/staff` (nháp chỉ điền vào ô phản hồi, cán bộ tự bấm gửi). Kiểm bằng vitest (134 test qua), `tsc` không lỗi, và trình duyệt thật trên 8015 (`scripts/ui_agents_check.mjs`, snapshot `frontend-knowledge-agents-20261130-01`).
- **AG5 và phân quyền nguồn (đã quyết 30/11: cho phép):** cùng một câu học phí K68, sinh viên nhận câu trả lời có nguồn, cán bộ một cửa bị từ chối, vì các nguồn hiện có chỉ khai báo `audiences` = STUDENT, KNOWLEDGE_ADMIN, SYSTEM_ADMIN. AG5 tôn trọng ranh giới này nên chưa đưa được quy định cho cán bộ. Muốn AG5 có ích, quản trị tri thức cần thêm SUPPORT_OFFICER vào `audiences` của các nguồn công khai dành cho sinh viên. Đây là quyết định phân quyền nên không tự đổi.
- **AG1, đo truy hồi:** 39 % ban đầu là cách đo quá chặt. Tính theo "đoạn truy hồi chứa nguyên văn bằng chứng" thì đạt 89/168 (53 %). 78/79 câu trượt thuộc kế hoạch/chương trình đào tạo, trong đó 44 câu truy hồi rỗng vì câu hỏi không nêu khóa/ngành, nên trợ lý hỏi lại phạm vi trước (đúng thiết kế). Đã sửa prompt sinh ca để câu hỏi nêu khóa/ngành theo tiêu đề, và báo cáo tách riêng `fact_found` / `needs_scope`.
  Đo lại trên cùng 30 tài liệu sau khi sửa prompt: 195/195 giá trị có trích dẫn khớp; 172/176 ca giữ lại; truy hồi đúng đoạn nguồn **110/172 (64 %, trước 39 %)**, đúng dữ kiện **132/172 (77 %, trước 53 %)**, câu thiếu phạm vi 10 (trước 44); phạm vi khóa khớp index 4/6.
- **Trạng thái trong tóm tắt hồ sơ** hiển thị bằng nhãn tiếng Việt thay vì mã kỹ thuật.
- **Áp quyết định cho cán bộ đọc nguồn công khai của sinh viên:** siêu dữ liệu nguồn bất biến (trigger "immutable platform source metadata" chặn sửa, đúng thiết kế), nên quyết định được áp ở bước xác định phạm vi: `reading_audiences()` trong `application/retrieval/context.py` thêm đối tượng STUDENT cho SUPPORT_OFFICER; phạm vi PUBLIC và mọi kiểm tra khác giữ nguyên; vai trò khác không đổi (test `test_officer_reading_audience_20261130.py`). API thật: cán bộ hỏi học phí K68 → có câu trả lời có nguồn; AG5 trên 12 hồ sơ đầu hàng đợi: 10 có quy định và bản nháp đã kiểm, 2 không có nguồn, 12/12 hồ sơ không đổi.
- **AG3, mở rộng nhận diện:** bộ holdout v2 mới (20 dương tính + 10 âm tính, viết mới, chạy một lần trước khi sửa) đạt **16/20, 0/10 nhận nhầm** — con số giữ lại. Bốn câu hụt chỉ ra lỗi chung: bộ tách câu nuốt mất dấu "?" (đã sửa: tách sau dấu, dấu ở lại với vế hỏi), câu kết bằng "gì"/"mấy tháng", lời nhờ dạng "nhờ trợ lý …", và cần loại lời kể "đã nhờ/đã nộp …". Sau sửa: dev 48/48 + 0/24, holdout v1 20/20, holdout v2 20/20 (hai holdout giờ đã nhìn thấy, không còn là số giữ lại).
- **Triển khai GCP:** mẫu `infra/cloud/campus247.env.example` mang các cờ RAG đã qua gate và các cờ agent (MCP để off trên máy chủ Internet). Gói phát hành mới `infra/local/release-20261130-02` (commit `356bdf1`, 150 286 file, 11,4 GB, không có thay đổi chưa commit; phần tăng so với gói -01 là 4,4 MB bản ghi của model server). Bản sửa AG3 sau đó chưa nằm trong gói: dựng lại gói ngay trước khi tải lên.

### 10.2 Rà soát và nâng cấp (22–23/12/2026, nhánh `feat/agents-hardening-20261222`)

Lý do: hỏi thử bằng câu mới trên bản local cho thấy các agent nhận ra quá ít cách nói (quy tắc 3/11, lập kế hoạch 7/14, "lịch của em" 0/4) và câu thời khóa biểu mất trung vị 12 giây. Nguyên tắc giữ nguyên: mô hình đề xuất, mã quyết định; không agent nào tự ghi, gửi hay công bố.

- **Cách nhận ra câu hỏi (quy tắc, lập kế hoạch, thời khóa biểu):** ba tầng. Mã hiểu hết câu thì trả lời luôn; có dấu hiệu nhưng mã chưa hiểu thì mới hỏi mô hình (`rule_reader.py`, `planner.py`, `schedule_reader.py`); mã kiểm lại từng phần mô hình trả về với đúng chữ trong câu. Trên 300 câu hỏi thường, cổng mở 6, 20 và 8 lần.
- **Thời khóa biểu:** thêm lịch học, lịch thi, học phần của chính người hỏi (`my_schedule.py`), câu nối tiếp ("còn thi thì hôm nào?") và từ chối lịch của sinh viên khác. Mô hình không được biết người hỏi là ai và không thấy lịch; câu trả lời có lịch cá nhân bị bỏ khỏi phần hội thoại gửi mô hình.
- **Quy tắc:** nhận nhiều số liệu trong một câu, kết luận viết một chiều, nêu điều kiện quyết định kèm điều khoản; thiếu số liệu thì nói còn cần gì.
- **Lập kế hoạch:** câu chỉ nhờ làm ("làm hộ em đơn phúc khảo") cũng được chuẩn bị thủ tục. Bộ `ask-do-20261130` và hai bộ holdout cũ ghi các câu này là "không lập kế hoạch", nên nay hiện 5, 2 và 1 "false_plans"; đáp án cũ được giữ nguyên.
- **MCP:** nhận thêm các phiên bản giao thức 2025 (`initialize`), trả `WWW-Authenticate` khi chưa đăng nhập.
- **Vận hành:** một danh sách cờ chung `infra/profiles/agents.toml` cho local và cloud (có test so hai bên); trang vận hành đếm số lần chạy, số lần có ích, lỗi và số lần phải dùng mã thay mô hình. Bỏ cờ `TUTOR_DIALOGUE` vì không mã nào đọc; trợ giảng theo tính năng `learning.tutor`.
- **Đo:** câu do mô hình viết, đáp án tính bằng quy tắc hoặc bằng dữ liệu. `counting_gateway.py` đếm số lần mô hình thật sự trả lời và báo lỗi khi quá 5 % lần gọi thất bại.

| Bộ câu | Kết quả |
|---|---|
| Quy tắc, giữ kín, lần đầu | 25/28, không kết luận sai (sau khi sửa: 27/28) |
| Nhờ làm, giữ kín, lần đầu | 25/26 (sau khi sửa: 26/26) |
| Nhận ra lịch của mình, giữ kín, lần đầu | 20/20, không hiện nhầm lịch |
| Hỏi qua API, 12 câu mới, lần đầu | 7/12; sau khi thêm `schedule_reader.py`: 12/12, thêm 10 câu khác: 10/10 |
| Trợ giảng, hội thoại hai lượt | 8/8, không lộ đáp án |

Chưa đo: người dùng thật; AG4 (chạy ngoài giờ) không đo lại trong lần này.

### 10.3. Kiểm từng agent trên máy chủ, 25/12/2026

Mỗi agent được gọi thật một lượt trên máy chủ, bằng mã đang deploy, trên bản sao dữ liệu, qua gateway thật. "Công tắc bật" không được tính là bằng chứng.

| Agent hoặc tính năng AI | Kết quả gọi thật |
|---|---|
| Hỏi quy chế (RAG) | 4/4 câu đúng loại (3 trả lời có nguồn, 1 từ chối đúng); kiểm truy hồi hằng đêm: tìm đúng 120/120 |
| Thời khóa biểu, lịch cá nhân | Trả lời được; hai lỗi "cô Nhung" và "từ … đến …" có trên bản deploy, đã sửa ở nhánh này |
| Lập kế hoạch thủ tục (`planner`) | 12/12, mô hình trả lời 12/12 |
| Đọc luật (`rules`) | 12/12, kết luận sai 0 |
| Đọc câu hỏi lịch | 12/12 |
| Bản tóm tắt và nháp cho cán bộ | Nháp đạt kiểm tra |
| Soát tài liệu mới (`knowledge_ops`) | Chạy được; một tài liệu có số dài trong tiêu đề bị từ chối lặp lại từ 23/12, đã sửa |
| Giải thích thay đổi quy chế | Chạy được; câu bị loại từng bị gọi lại mỗi 5 phút, đã sửa |
| Trợ giảng trên bài giảng | Xem `LECTURE_TUTOR_DESIGN_20261215.md` mục 9 |
| Gia sư gợi mở, mức nắm vững | Trước đó không có bộ câu hỏi nào; nay có 12 bộ. Gợi ý do mô hình soạn cho tài khoản thường có trong nhánh này |
| Hỏi bằng ảnh, bằng giọng nói | OCR đọc đúng câu thử; dịch vụ giọng nói sẵn sàng (không có mẫu tiếng nói để thử lần này) |
| MCP | Liệt kê ba công cụ chỉ đọc |

Bật nhưng không có tác dụng, giữ nguyên và không làm thêm: `announcements.chat_tool` (chưa có công cụ; hai thông báo duy nhất đã thu hồi, trang Thông báo đã đủ),
`announcements.knowledge_sync`, `policy.graph_v2`. Văn bản dễ tiếp cận (OCR học liệu) và PowerPoint vẫn không chạy trên máy chủ: sandbox hiện tại cần quyền root,
còn API chạy bằng tài khoản thường với `NoNewPrivileges`; cách an toàn là một dịch vụ OCR riêng có tài khoản riêng, chưa làm.


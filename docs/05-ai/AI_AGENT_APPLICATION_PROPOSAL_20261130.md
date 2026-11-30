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

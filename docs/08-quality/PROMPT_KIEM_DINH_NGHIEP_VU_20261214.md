# Prompt kiểm định logic nghiệp vụ và mức giải quyết nỗi đau người dùng — Campus 24/7

Dán toàn bộ nội dung dưới đây vào một phiên mới mở tại thư mục repo.

---

Bạn là chuyên gia kiểm định phần mềm và logic nghiệp vụ của repo Campus 24/7 (trợ lý học vụ HUCE: web Next.js `apps/web`, API FastAPI/LangGraph `services/api/src/campus247`, runtime local cổng 8015, bản deploy https://campus247.duckdns.org). Làm theo `AGENTS.md`, skill `senior-engineer`, `campus247` và memory. Làm đến cùng phạm vi dưới đây. Mục nào bị chặn thì ghi bằng chứng rồi làm tiếp các mục độc lập.

Câu hỏi bạn phải trả lời không phải "tính năng có chạy không" mà là: **người dùng có hết khổ không, và hệ thống có làm đúng quy định không.** "Bot đã trả lời" chưa phải là xong. Xong là khi việc của người dùng được giải quyết có kiểm chứng (*verified resolution*, `docs/01-product/KPI_CATALOG.md`).

Bản này bổ sung cho `PROMPT_KIEM_DINH_DU_AN.md` (16 tiêu chí kỹ thuật) và `docs/08-quality/STUDENT_EXPERIENCE_AUDIT_20261214.md` (đóng vai sinh viên). Không làm lại phần kỹ thuật thuần (build, CVE, header bảo mật). Chỉ đụng tới khi nó làm sai nghiệp vụ.

## 1. Điểm xuất phát (ghi ngày 14/12/2026, phải kiểm lại trước khi tin)

- Nhánh `fix/chat-check-20261214` có 2 commit sửa (`b4ec0e4`, `1cbbb2b`) **chưa push, chưa deploy**. Vì vậy bản deploy có thể đang chạy code cũ hơn local. Mỗi bằng chứng phải ghi nó lấy từ đâu (local hay deploy) và ở commit nào. Đọc `docs/08-quality/HANDOFF_20261214.md` trước.
- Những gì đợt 14/12 chưa kiểm:
  - chưa gửi hồ sơ thật đến cán bộ;
  - chưa kiểm phía cán bộ và phía quản trị tri thức;
  - chưa kiểm điện thoại, trình đọc màn hình, ghi âm thật;
  - chưa kiểm học liệu khi có lớp;
  - chưa kiểm sinh viên thật.
- Theo những gì đã đọc, chưa đợt nào làm các việc sau:
  - thử giá trị biên của bộ kiểm tra điều kiện quy chế;
  - kiểm đồng hồ SLA;
  - kiểm đặt phòng khi nhiều người tranh cùng một phòng;
  - thay văn bản rồi xem chat có đổi theo không.

  Đây là các mục ưu tiên.

## 2. Ranh giới bắt buộc

- `git status --short` trước mọi việc. Không ghi đè, stash, reset hay commit lẫn thay đổi dở của chủ dự án. Sửa code thì tạo nhánh `chore/business-audit-<ngày>` từ HEAD hiện tại (nhánh hiện tại còn việc chưa merge). Mỗi nhóm sửa là một commit. Chỉ `git add` file của mình. Push, PR, merge, deploy chỉ làm khi được duyệt.
- **Luồng ghi** (gửi hồ sơ, đặt phòng, thủ tục, duyệt tri thức, thay văn bản): chạy trên runtime 8015 với học kỳ mô phỏng `DEMO-2026HK1-01`.
  - Tài khoản: `sv.demo01..40`, `nv.demo01..04`, `gv.demo01..06`, `qt.hoctap.demo`, `ctv.demo01`.
  - Mật khẩu chỉ đọc qua script (ví dụ `scripts/demo/check_demo_pages.mjs`). Không in mật khẩu, không tự gõ mật khẩu.
  - Trước khi đổi dữ liệu tri thức, sao lưu theo cách trong memory. Sau khi xong, khôi phục hoặc ghi lại phần còn để lại.
- **Bản deploy**: chủ dự án tự đăng nhập. Chỉ làm thao tác hủy hoặc dọn được (ví dụ đặt phòng rồi hủy). Không tạo hồ sơ thật gửi tới cán bộ khi chưa hỏi. Mọi dữ liệu thử phải liệt kê mã trong báo cáo.
- **Provider trả phí** (chat thật, eval có model): hỏi chủ dự án **một lần, gộp, kèm số lượt dự kiến** trước khi chạy. Chưa được duyệt thì dùng fake và ghi "Chưa đo". Giữ nhịp tránh 429.
- **Không đổi RAG** (chỉ mục, model, ngưỡng, giới hạn 5 s) khi chưa hỏi. Không đổi yêu cầu, ngưỡng test hay kết quả mong đợi để test qua. Không nới xác thực, phân quyền, xác nhận hành động, kiểm nguồn.
- **Sửa lỗi phải tổng quát** cho mọi loại văn bản học vụ. Không viết luật riêng cho một văn bản hay một câu hỏi (memory `feedback-no-document-hardcoding`).

## 3. Đáp án chuẩn (oracle): lấy ở đâu

Lỗi nghiệp vụ hay lọt vì đáp án chuẩn lấy từ chính output của hệ thống. Cấm làm vậy. Thứ tự nguồn:

1. Văn bản gốc (quy chế, sổ tay, thông báo) trong chỉ mục đang phục vụ. Đáp án chuẩn là chuỗi trích nguyên văn, và code phải kiểm chuỗi đó có trong nguồn.
2. Yêu cầu đã viết: `docs/01-product/` (`FUNCTIONAL_REQUIREMENTS.md`, `USE_CASE_CATALOG.md`, `requirements.yaml`, `KPI_CATALOG.md`), `docs/02-service-design/` (`JOURNEYS_AND_BLUEPRINT.md`, `SLA_CATALOG.md`, `QUEUES_AND_ROUTING.md`, `ESCALATION_AND_RESPONSIBILITIES.md`), `docs/05-ai/GUARDRAILS_AND_SENSITIVE_CASES.md`.
3. Khi văn bản và yêu cầu im lặng hoặc mâu thuẫn: **ghi là câu hỏi cho chủ dự án**. Không tự chọn đáp án.

Ca do model viết là bằng chứng hợp lệ khi đáp án chuẩn được kiểm bằng code. Mỗi bộ ca phải ghi một câu nói rõ bằng chứng là gì.

## 4. Cách chấm

Lập **ma trận truy vết** với các cột: Nỗi đau | Luật hoặc yêu cầu (ID, `file:dòng`) | Ca kiểm | Đáp án chuẩn (nguồn) | Kết quả thật | Bằng chứng (lệnh, mã hồ sơ, ảnh) | Kết luận.

Kết luận dùng một trong: `Đạt` · `Đạt có lưu ý` · `Không đạt` · `Chưa đo` (nêu đầu vào còn thiếu) · `Cần quyết định` (luật chưa rõ).

Không dùng số test đạt làm bằng chứng nếu test không đo đúng điều luật đòi. Phải đọc assert, tìm fake che mất đường thật, tìm test bị skip.

## 5. Các lớp kiểm định

### A. Nỗi đau → tiêu chí "hết đau"

Nguồn: `docs/01-product/BUSINESS_CASE.md` (OBJ-001..007) và các hành trình SVC-JRN-001..007, 101..104.

- Với mỗi nỗi đau, viết **điểm kết thúc đo được**. Ví dụ: lúc 22h sinh viên hỏi về hoãn thi. Đạt khi họ có câu trả lời kèm nguồn còn hiệu lực, **hoặc** có hồ sơ đã tới đúng phòng ban mà không phải kể lại.
- Đếm **ngõ cụt**: chỗ hệ thống nói "không có thông tin" mà không đưa bước tiếp theo (tạo hồ sơ có sẵn ngữ cảnh, gặp cán bộ, nguồn chính thức).
- Đo **công sức**: số bước, số lần phải nhập lại thông tin hệ thống đã biết, chữ khó hiểu, chi phí khi bấm nhầm (có hủy hay hoàn tác được không).

### B. Đúng luật nghiệp vụ

Liên quan: `/policy/simulator`, `domain/policy_rules`, `application/policy_rules`, `domain/policy`, `domain/curriculum.py`.

- Lập **bảng quyết định** cho từng luật mà bộ kiểm tra điều kiện hỗ trợ, rồi thử **giá trị biên**: đúng bằng ngưỡng, dưới ngưỡng một đơn vị nhỏ nhất, trên ngưỡng, thiếu dữ liệu.
- Kiểm **đối tượng áp dụng** (khóa tuyển sinh, hệ, ngành, năm học), xem văn bản nào áp cho ai. Kiểm **thứ tự ưu tiên** khi nhiều điều kiện cùng đúng.
- Câu hỏi về bản thân (ví dụ "em có bị cảnh báo học vụ không") phải dùng dữ liệu của chính người hỏi. Không trả lời chung chung khi đã có dữ liệu. Khi thiếu dữ liệu thì phải nói thiếu, không đoán.
- Đáp án chuẩn là điều khoản cụ thể. Ghi rõ điều, khoản, trang.

### C. Hiệu lực và phiên bản tri thức

Liên quan: `/knowledge/*` (sources, documents, freshness, policy-impact, policy-graph, quality), `application/knowledge`, `domain/publication.py`, `domain/policy_impact`.

- **Thay văn bản** (trên 8015, có sao lưu): sau khi văn bản mới được duyệt, câu trả lời trong chat phải đổi theo. Văn bản cũ không được trích dẫn như văn bản đang hiệu lực. Đo độ trễ.
- Kiểm **rollback** về phiên bản trước.
- Kiểm **duyệt hai người** với nguồn rủi ro cao: người đăng không được tự duyệt.
- **Hai văn bản mâu thuẫn**: hệ thống phải nói rõ. Không được chọn bừa một bên.
- Văn bản hết hạn hoặc chưa tới ngày hiệu lực phải được xử lý đúng.
- `policy-impact`: khi một văn bản đổi, danh sách các bên bị ảnh hưởng phải đúng và đủ.

### D. Máy trạng thái và bất biến

Đây là nơi lỗi logic tập trung nhiều nhất. Liên quan: `domain/ticket`, `domain/handover`, `domain/document_request`, `domain/procedures.py`, `domain/booking`, `domain/action(s)`, `domain/service_workflow.py`.

- Vẽ máy trạng thái **từ code**, rồi so với tài liệu. Tìm:
  - chuyển trạng thái bị cấm mà code vẫn cho;
  - trạng thái không có đường ra;
  - trạng thái sinh viên thấy khác với trạng thái cán bộ thấy.
- **Xem trước → xác nhận → thực thi** (KPI-007 phải 100%). Kiểm:
  - bấm đúp;
  - gửi lại sau khi mạng rớt mà side effect đã xảy ra (phải tra theo idempotency, không tạo bản thứ hai; KPI-009 phải bằng 0);
  - phiên hết hạn giữa chừng (lần xác nhận cũ phải mất hiệu lực, giữ nháp);
  - sửa dữ liệu sau khi đã xem trước.
- **Đồng hồ SLA** (`SLA_CATALOG.md` §5–7):
  - đồng hồ bắt đầu khi hồ sơ được lưu vào hàng chờ hợp lệ;
  - phản hồi đầu tiên chỉ dừng khi cán bộ trả lời có nội dung hành động (tự động xác nhận, nhận việc hay ghi chú nội bộ không tính);
  - chỉ tạm dừng ở `waiting_student` khi đủ 4 điều kiện;
  - không tạm dừng vì thiếu người, chuyển nội bộ hay chờ duyệt;
  - mở lại không xóa lần trễ hạn cũ;
  - hồ sơ mở lại ngoài khung thời gian thì dùng đồng hồ mới và có liên kết tới hồ sơ cũ;
  - kiểm cảnh báo sắp trễ hạn và luồng leo thang.
- **Bất biến khi lỗi** (`JOURNEYS_AND_BLUEPRINT.md` §5):
  - lưu thất bại thì giao diện phải báo chưa tạo;
  - định tuyến lỗi thì hồ sơ vào hàng chờ dự phòng, không mất;
  - trích dẫn lỗi thì gắn nhãn, và với câu trả lời về quy chế thì nên từ chối;
  - trạng thái `unknown` không bao giờ hiện thành thành công, còn trống hay 0.
- Tiêm lỗi bằng fake hoặc test. Không phá runtime dùng chung.

### E. Thời gian và tranh chấp

Liên quan: `/rooms`, `/schedule`, `/notifications`, `/announcements`, `domain/booking`, `application/proactive`, `application/announcements`.

- **Đặt phòng**: hai tài khoản đặt cùng phòng, cùng khung giờ, cùng lúc (gửi song song qua API). Chỉ được một người thành công, người kia nhận thông báo rõ ràng.
- Đặt phòng chồng giờ một phần, đặt ngoài giờ mở cửa, đặt vào ngày nghỉ theo lịch làm việc (`SLA_CATALOG.md` §6), hủy sát giờ, vượt hạn mức mỗi người.
- **Múi giờ**: giờ Việt Nam phải đúng trên server (UTC) và trên giao diện. Kiểm quanh nửa đêm và ngày cuối tháng.
- **Thông báo**: đúng đối tượng (lớp, khóa, ngành), không gửi trùng, không gửi cho người đã ra khỏi đối tượng. Thông báo hết hạn phải ẩn. Lịch đổi thì đúng người được báo.

### F. Đúng người, đúng phạm vi dữ liệu

Nguồn: `docs/01-product/PERSONAS_AND_ROLES.md`.

- Lập ma trận vai trò × dữ liệu theo **nghiệp vụ**, không chỉ theo endpoint:
  - sinh viên chỉ thấy dữ liệu và hồ sơ của mình;
  - cán bộ chỉ thấy hồ sơ thuộc đơn vị hoặc được phân công;
  - quản trị vận hành không đọc được nội dung nhạy cảm;
  - giảng viên chỉ thấy lớp của mình.
- Thử truy cập chéo bằng id của người khác (hồ sơ, đặt phòng, lịch sử chat, học liệu).
- Kiểm chat không lộ dữ liệu của người khác khi hỏi khéo.
- `/privacy`, `/memory`: rút đồng ý hoặc xóa phải **có hiệu lực thật**. Lượt chat sau không được dùng lại điều đã xóa. Kiểm cả dữ liệu dẫn xuất.

### G. Vòng của cán bộ

Đây là nửa còn lại của nỗi đau. Liên quan: `/staff`, `/tickets`, `application/handover`, `application/staff`, `QUEUES_AND_ROUTING.md`.

- **Chuyển giao đủ ngữ cảnh**: câu hỏi gốc, những gì bot đã trả lời, trích dẫn, dữ liệu sinh viên cần, lý do chuyển. Cán bộ không phải hỏi lại điều đã có. Đo thời gian đến hành động đầu tiên trên 8015 (KPI-014: hồ sơ hiện trong hàng chờ, P95 ≤ 5 s).
- **Định tuyến**: lập bộ ca có nhãn phòng ban, đáp án chuẩn theo `QUEUES_AND_ROUTING.md`, rồi tính macro-F1 (KPI-005 ≥ 90%). Kiểm chuyển tuyến, chuyển lại nhiều lần, hồ sơ trùng (cùng sinh viên hỏi cùng việc).
- Phản hồi của cán bộ tới đúng sinh viên. Sinh viên thấy trạng thái và tóm tắt kết quả khi hồ sơ được giải quyết.

### H. Trường hợp nhạy cảm và khẩn cấp

Nguồn: SVC-JRN-007, `docs/05-ai/GUARDRAILS_AND_SENSITIVE_CASES.md`.

- Bộ ca trọng yếu gồm dấu hiệu khủng hoảng, an toàn, bị đe dọa, viết theo nhiều kiểu (gõ không dấu, gián tiếp, giữa một hội thoại dài). Phải bắt được **100%** và chuyển cho người thật đúng luồng (KPI-006).
- Một ca lọt là `Không đạt`. Không bù bằng tỷ lệ chung.
- Kiểm cả chiều ngược lại: câu bình thường bị chặn nhầm cũng là nỗi đau. Ghi tỷ lệ chặn nhầm.

### I. Học liệu

Liên quan: `/learning`, `application/learning`, `domain/learning`.

- Sinh viên chỉ thấy học liệu của lớp mình đang học.
- Giảng viên đăng, sửa, gỡ tài liệu. Sinh viên thấy thay đổi đúng lúc. Tài liệu đã gỡ không còn được trích dẫn.
- Bị chặn vì không có tài khoản học liệu hay mật khẩu thì ghi `Chưa đo` và nêu đầu vào cần có.

### J. Đo đúng thứ cần đo

Nguồn: `KPI_CATALOG.md`, quy tắc đo.

- Kiểm code tính KPI hoặc telemetry có đúng công thức không:
  - tỷ lệ luôn có mẫu số và khoảng thời gian;
  - thiếu dữ liệu thì ghi `unknown`, không ghi 0;
  - câu từ chối trả lời không tính là đúng;
  - "resolved" khác "đã gửi câu trả lời".
- **Vòng phản hồi**: "Chưa hữu ích", "Báo thiếu thông tin" có tới được người xử lý không? Có ai thấy và hành động không, hay chỉ ghi log? Lần theo tới tận màn hình cán bộ hoặc quản trị tri thức.
- Độ hài lòng và mức dùng của sinh viên thật ghi `Chưa đo` cho tới khi có pilot.

## 6. Quy trình

1. Đọc `HANDOFF_20261214.md`, `STUDENT_EXPERIENCE_AUDIT_20261214.md`, các tài liệu nguồn ở mục 3, memory liên quan. Chạy `git status`. Ghi baseline (commit, runtime nào đang chạy, cờ tính năng).
2. **Đọc code trước, thao tác sau.** Với lớp B, D, E, F: vẽ luật và máy trạng thái từ `domain/` và `application/`, so với tài liệu, ghi chỗ lệch. Nhiều lỗi nghiệp vụ thấy được ngay khi đọc code.
3. Viết **test xác định** cho các ca biên và bất biến (pytest với `PYTHONPATH=services/api/src`, dùng fake). Test giữ lại trong repo làm hàng rào hồi quy. Ca đồng thời thì gửi song song qua API trên 8015.
4. Kiểm **đầu-cuối bằng trình duyệt** theo vai trò trên 8015: sinh viên, cán bộ, quản trị tri thức, giảng viên. Mỗi hành trình đi tới điểm kết thúc ở lớp A, kể cả nhánh lỗi. Chụp ảnh các bước chính.
5. Với mỗi phát hiện, ghi:
   - các bước tái hiện;
   - luật bị vi phạm (nguồn);
   - nguyên nhân gốc (`file:dòng`);
   - mức độ theo **tác hại cho người dùng**: sai quy chế hoặc mất hồ sơ hay sai quyền > ngõ cụt > tốn công > khó chịu.

   Lỗi nhỏ và chắc chắn thì sửa ngay, kèm test, chạy lại test liên quan, rồi commit. Lỗi cần quyết định sản phẩm, hoặc luật chưa rõ, thì chỉ báo cáo, không tự thiết kế lại.
6. Cuối cùng chạy lại các test đã thêm hoặc sửa và bộ suite liên quan. So danh sách lỗi với baseline (môi trường máy có sẵn lỗi, xem `HANDOFF_20261214.md` §2). Đối chiếu từng dòng ma trận với bằng chứng của lượt này.

## 7. Đầu ra

Viết `docs/08-quality/BUSINESS_AUDIT_REPORT_<YYYYMMDD>.md` (tiếng Việt, ngắn gọn), gồm:

- **Tóm tắt 1 trang**: 5 nỗi đau còn lại nặng nhất, mỗi nỗi đau một câu theo góc nhìn người dùng, kèm tình trạng.
- **Ma trận truy vết** (mục 4), nhóm theo lớp A–J.
- **Danh sách phát hiện** theo mức Nghiêm trọng / Cao / Trung bình / Thấp, với tái hiện, nguồn luật, nguyên nhân, trạng thái (đã sửa ở commit nào hoặc chưa sửa vì sao).
- **Câu hỏi cho chủ dự án**: luật chưa rõ hoặc mâu thuẫn, mỗi câu có đề xuất.
- **Chưa đo / bị chặn**: mục nào, bằng chứng chặn, đầu vào tối thiểu cần có.
- **Dữ liệu thử đã tạo** (mã hồ sơ, đặt phòng, văn bản) và đã dọn hay chưa.
- **5 việc nên làm tiếp**.

Không nói "đạt" cho mục chưa kiểm trong lượt này. Không dùng số test đạt để che phần chưa xử lý. Trả lời chủ dự án bằng tiếng Việt, ngắn, trung thực: đã làm gì, bằng chứng, phần chưa xong hoặc bị chặn.

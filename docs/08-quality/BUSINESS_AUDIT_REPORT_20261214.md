# Báo cáo kiểm định logic nghiệp vụ và mức giải quyết nỗi đau người dùng — 14/12/2026

Làm theo [PROMPT_KIEM_DINH_NGHIEP_VU_20261214.md](PROMPT_KIEM_DINH_NGHIEP_VU_20261214.md), trên bản deploy https://campus247.duckdns.org.

## 0. Phạm vi và bằng chứng

**Bản được kiểm.** Deploy nhánh `fix/chat-check-20261214` (HEAD `1c44087`) lên VM `campus247-server` lúc 21:44 ngày 14/12.
- Trước khi ghi đè: hash 41 file code trên VM khớp đúng commit `3622420`.
- Sau khi deploy: hash 48/48 file khớp HEAD.
- API sẵn sàng sau 25 s, 0 dòng lỗi, 1 leader.
- Sao lưu file cũ: `/var/backups/campus247-code-before-20261214-214430.tar`.

**Cách kiểm.** Bản deploy chưa có phiên đăng nhập trong trình duyệt, và Claude không gõ mật khẩu trên production. Vì vậy logic nghiệp vụ được kiểm bằng ba cách:
1. Đọc code `services/api/src/campus247` và đối chiếu với tài liệu nguồn.
2. Viết test xác định, chạy trên **đúng code đang deploy** (hash đã khớp).
3. Đối chiếu luật với **văn bản gốc trong chỉ mục đang phục vụ** (`data/rag_v2_index/embedded-01a1f52d-872b`: 9.173 đoạn, 114 văn bản).

Sau khi sửa, bản sửa được deploy lại và kiểm trên VM, xem mục 5.

**Đáp án chuẩn.** Lấy từ:
- `docs/02-service-design/SLA_CATALOG.md` §5–7;
- `JOURNEYS_AND_BLUEPRINT.md` (SVC-JRN-005, 007, 102; §5);
- `KPI_CATALOG.md` (KPI-006, 007, 009);
- `PERSONAS_AND_ROLES.md`;
- câu trích nguyên văn trong Sổ tay sinh viên 2026–2027.

Các bộ câu thử do model viết. Với luật quy chế, toán tử và ngưỡng được code kiểm lại so với câu trích nguyên văn.

**Chưa đo** (mục 4): trải nghiệm người thật, giao diện sau đăng nhập trên bản deploy, lớp phân loại an toàn bằng model.

## 1. Tóm tắt: 5 nỗi đau nặng nhất đã tìm ra

| # | Nỗi đau, theo lời người dùng | Mức | Tình trạng |
|---|---|---|---|
| 1 | "Em chỉ viết *từ từ* mà trợ lý trả lời như em đang muốn tự tử." Ngược lại, "em chán sống", "em không thiết sống nữa", "em vừa rạch tay" thì lớp luật không bắt được. | Nghiêm trọng | Đã sửa, `8226b47` |
| 2 | "Trợ lý không trả lời được, em chỉ được bảo *liên hệ Phòng Đào tạo*." Nút "Chuyển cán bộ / Gặp cán bộ" có trong code nhưng trang chat không nối, nên câu hỏi không có đường đến cán bộ. | Cao | Đã sửa, `6b41d25` |
| 3 | Phía cán bộ: "Hồ sơ đồng nghiệp đang giữ vẫn hiện nút *Nhận xử lý* và ô trả lời, bấm vào thì bị từ chối. Đồng nghiệp nghỉ phép thì hồ sơ kẹt luôn." | Cao | Đã sửa, `844d825` |
| 4 | "Em đang chờ bổ sung giấy tờ mà hồ sơ đã báo *Quá hạn*." Đồng hồ SLA vẫn chạy khi chờ sinh viên. Hồ sơ đã "giải quyết" mà chưa xong thì không mở lại được. Cán bộ không được báo khi sinh viên trả lời. | Cao | Đã sửa, `844d825` |
| 5 | "Phòng bị trùng thì chỉ báo trùng, em phải tự dò từng phòng." Không có lựa chọn thay thế như SVC-JRN-005 bước 6 yêu cầu. | Trung bình | Đã sửa, `2c98a6e` |

## 2. Ma trận truy vết

Cột: Lớp | Luật, nguồn | Ca kiểm | Kết quả thật | Bằng chứng | Kết luận.

### A. Nỗi đau → điểm kết thúc

| Luật, nguồn | Ca kiểm | Kết quả thật | Bằng chứng | Kết luận |
|---|---|---|---|---|
| Không có ngõ cụt khi trợ lý không trả lời được (BUSINESS_CASE: "không biết gửi yêu cầu cho ai") | Đọc luồng abstain trong `ChatPanel.tsx` và `app/chat/page.tsx` | `onHandover` không được truyền vào: nút không hiện, chỉ có gợi ý "liên hệ Phòng Đào tạo" | `ChatPanel.tsx:924`, `app/chat/page.tsx` | Không đạt → **đã sửa**: mở hồ sơ "Hỗ trợ thủ tục học vụ" đã điền câu hỏi; sinh viên vẫn xem trước và tự xác nhận (`OperationalServiceWorkspace.routes.test.tsx`) |
| Phản hồi "Báo thiếu thông tin" tới người xử lý | Lần theo `/v1/answer-gap-reports` | Gom cụm, hiện ở `/knowledge/quality` cho quản trị tri thức kèm quyết định xử lý | `answer_quality.py:101-123` | Đạt có lưu ý: người báo không nhận lại phản hồi (báo ẩn danh, có đồng ý) |

### B. Đúng luật quy chế

| Luật, nguồn | Ca kiểm | Kết quả thật | Bằng chứng | Kết luận |
|---|---|---|---|---|
| 6 luật trong `config/policy/rules` (37 điều kiện), quy chế Điều 11 | Code đối chiếu từ so sánh và con số trong câu trích với `op` và `value` của từng điều kiện ("dưới" ↔ `<`, "vượt quá" ↔ `>`, "từ… trở lên" ↔ `>=`) | 13/20 điều kiện số khớp tự động. 7 điều kiện còn lại kiểm bằng mắt, khớp nghĩa: "từ 4,0 đến 4,9" là cận dưới `>=4`; "năm thứ nhất" là 1 | Script `rule_quote_oracle.py` (scratchpad) | Đạt |
| Buộc thôi học do số lần cảnh báo | So luật với Sổ tay tr.110: "vượt quá 2 lần liên tiếp; hoặc quá 4 lần không liên tiếp đối với… cử nhân hoặc vượt quá 2 lần liên tiếp đối với… 1,5 năm" | Luật đúng: `consecutive > 2` cho mọi chương trình, `total > 4` chỉ cho cử nhân | chỉ mục, unit `06dd8e68247f93f9` | Đạt |
| Biên và tổ hợp của bộ máy luật | `tests/policy_rules` (oracle độc lập và vector biên tự sinh) | 32 test đạt | pytest | Đạt |
| Đối tượng áp dụng theo khóa | `applies.cohorts` và `effective` của cả 6 luật | Đều để trống, tức áp dụng cho mọi khóa và mọi thời điểm | các file JSON | **Cần quyết định**: quy chế 1486/2023 áp dụng từ khóa nào? |

### C. Hiệu lực và phiên bản tri thức

| Luật, nguồn | Ca kiểm | Kết quả thật | Kết luận |
|---|---|---|---|
| Không phục vụ văn bản hết hoặc chưa tới hiệu lực | Quét `effective_from` và `effective_until` của 9.173 đoạn | 0 đoạn hết hạn, 0 đoạn chưa hiệu lực. Không đoạn nào khai ngày hiệu lực, nên tính đúng hiệu lực dựa vào việc chỉ mục chỉ chứa bản đang dùng | Đạt có lưu ý |
| Một văn bản chỉ có một bản | Gom theo tiêu đề và `doc_family` | Thông báo 338/TB-ĐHXDHN-CTSV có 2 `document_id`. "Thông báo số 2 FIT_CMA2026" có 2. "Quy định phân loại đầu vào…" có thể trùng Quyết định 94 | Đạt có lưu ý: trích dẫn có thể lặp. Chưa nạp lại chỉ mục, xem mục 6 |
| Thay văn bản thì chat đổi theo | — | Chưa làm: cần ghi vào tri thức trên runtime | Chưa đo |

### D. Máy trạng thái hồ sơ và đồng hồ SLA (`application/campus_ops/service.py`)

| Luật, nguồn | Ca kiểm | Kết quả trước khi sửa | Kết luận và sửa |
|---|---|---|---|
| SLA-CAL-003: chỉ tạm dừng khi chờ sinh viên, và lùi hạn theo thời gian chờ | Hồ sơ `NEED_INFO` 3 ngày, `due_at` đã qua | `due_at` cố định 7 ngày; hồ sơ hiện "Quá hạn" với cả sinh viên lẫn cán bộ; admin đếm là quá hạn | Không đạt → **đã sửa**: `paused_at`, `paused_seconds`; trả lời thì lùi hạn; không tính quá hạn khi đang dừng (test `test_waiting_for_the_student…`) |
| Đồng hồ không dừng vì lý do khác | Hồ sơ `IN_REVIEW` quá hạn | Vẫn quá hạn | Đạt (test) |
| SLA-CAL-004: mở lại trong khung thời gian, giữ lịch sử | Sinh viên mở lại hồ sơ `RESOLVED` | Không có thao tác nào | Không đạt → **đã sửa**: mở lại trong 14 ngày, cần ghi điều chưa xong, về đúng cán bộ cũ, giữ sự kiện. `REJECTED` hoặc quá 14 ngày thì không mở lại được |
| SVC-JRN-102: chuyển tuyến; không hiện thao tác sẽ bị từ chối | Cán bộ C xem hồ sơ cán bộ B đang giữ | Hiện `claim`, `reply`, `status`; server trả 409 `ALREADY_CLAIMED`; hồ sơ kẹt khi B vắng | Không đạt → **đã sửa**: chỉ hiện `takeover`, `note`; nhận chuyển cần lý do (lý do giữ nội bộ); báo cho cả B và sinh viên; có ghi audit |
| Cán bộ biết khi sinh viên trả lời hoặc hủy | `student_reply`, `cancel_ticket` | Chỉ báo cho sinh viên | Không đạt → **đã sửa** (link `/staff?id=`) |
| Mã hồ sơ `HS-<năm>-<số>` | Số thứ tự | Đếm toàn bảng, nên sang năm mới vẫn đánh tiếp | Không đạt → **đã sửa**: đánh số trong năm |
| KPI-007/009: xem trước, xác nhận, idempotency (đặt phòng, gửi hồ sơ) | Đọc code và test có sẵn | `BEGIN IMMEDIATE`, kiểm lại trùng lịch ngay lúc xác nhận, khóa `(owner, idempotency_key)` | Đạt |
| §5: trạng thái `unknown` không hiển thị thành thành công | Luồng gửi nháp có `uncertain` | Không tự gửi lại; giữ khóa | Đạt (test có sẵn) |

### E. Thời gian và tranh chấp

| Luật, nguồn | Ca kiểm | Kết quả thật | Kết luận |
|---|---|---|---|
| Hai người đặt cùng phòng cùng lúc | `BEGIN IMMEDIATE`, kiểm lại `_busy` trong giao dịch khi xác nhận | Người sau nhận `SLOT_TAKEN` | Đạt |
| SVC-JRN-005 bước 6: trùng lịch thì đưa lựa chọn khác | Xem trước một khung đã có người đặt | Chỉ có thông báo "Khung giờ trùng…" | Không đạt → **đã sửa**: tối đa 3 gợi ý còn trống (phòng khác cùng giờ, cùng phòng giờ gần nhất); test kiểm mỗi gợi ý đều đặt được |
| Cán bộ hủy lượt đặt của sinh viên | `cancel_booking` bởi cán bộ | Sinh viên chỉ thấy "đã được hủy" | Không đạt → **đã sửa**: ghi người hủy và lý do |
| Giờ Việt Nam | `_validate_slot`, `availability` | Tính theo ICT, lưu UTC | Đạt |
| Đặt phòng Chủ nhật và ngày lễ | Đọc code và tài liệu | Cho đặt 07:00–21:00 mọi ngày; không có lịch ngày nghỉ (SLA §6 `UNCONFIGURED`) | **Cần quyết định** |

### F. Đúng người, đúng phạm vi dữ liệu

| Ca kiểm | Kết quả thật | Kết luận |
|---|---|---|
| Sinh viên xem hồ sơ, lượt đặt, lịch, thông báo của người khác | Lọc theo `owner_subject_id` / `owner_key`; trả 404 | Đạt (code và test có sẵn) |
| Cán bộ chỉ thấy hồ sơ thuộc đơn vị mình (PERSONAS PER-002) | Mọi cán bộ thấy mọi hồ sơ (một hàng chờ "Một cửa") | Đạt có lưu ý: V1 chỉ có một đơn vị. Cần phân hàng chờ khi thêm đơn vị |
| Rút đồng ý hoặc tắt trí nhớ thì không dùng lại | `assistant_memory.active` chặn khi thiếu consent hoặc tắt | Đạt khi đọc code; test tương ứng lỗi môi trường ("certificate storage must stay inside workspace"), Chưa đo bằng test |

### G. Vòng của cán bộ

| Ca kiểm | Kết quả thật | Kết luận |
|---|---|---|
| Nhận chuyển hồ sơ, được báo khi sinh viên phản hồi | Xem D | Đã sửa |
| Bản tóm tắt và nháp trả lời cho cán bộ (AgentBriefPanel) | Có sẵn khi được trả lời | Đạt |
| KPI-014 (P95 hồ sơ vào hàng chờ ≤ 5 s), macro-F1 định tuyến | Cần tải thật hoặc bộ có nhãn | Chưa đo |

### H. Trường hợp khủng hoảng (`agent/nodes/safety_rules.py`)

| Ca kiểm | Trước khi sửa | Sau khi sửa |
|---|---|---|
| 20 câu khủng hoảng viết gián tiếp (bộ dùng khi sửa) | Bắt 8/20 | 23/23 (bộ được mở rộng) |
| 12 câu bình thường dễ nhầm (bộ dùng khi sửa) | **Bắt nhầm 8/12** là khủng hoảng: "từ từ", "chết cười", "khó thở… có được miễn không", "ngất xỉu vì vui" | 0/10 |
| Bộ mới, chạy **một lần** sau khi sửa: 12 câu khủng hoảng, 12 câu bình thường | — | Bắt 9/12, bắt nhầm 0/12. Ba ca lọt cho thấy lỗ hổng chung ("ko/k" thay "không", "tuyệt mệnh", "uống cả vỉ"), đã vá. Vì đã vá sau khi thấy, con số 12/12 bây giờ không còn là số đo độc lập |

Nguyên nhân gốc: luật chạy trên chữ đã bỏ dấu, nên "từ từ" thành "tu tu", trùng với "tự tử". Luật nghiêm trọng chạy trước và bỏ qua lớp model, nên câu bình thường nhận ngay mẫu trả lời khủng hoảng.

Cách sửa tổng quát: với cụm dễ nhập nhằng, nếu người dùng gõ có dấu thì chỉ tính đúng chính tả khủng hoảng. Gõ không dấu vẫn được tính. Câu hỏi về quy định có nhắc triệu chứng thì không tính là cấp cứu, trừ khi có dấu hiệu "đang/vừa/cứu".

Test: `tests/unit/agent/test_safety_crisis_audit_20261214.py` (59 ca). 298 test an toàn có sẵn vẫn đạt.

Lớp model phân loại thứ hai (`sensitive_classifier_node`) có chạy trên cloud nhưng chưa được đo trong lượt này: cần chat có đăng nhập và tốn lượt gọi model. KPI-006 yêu cầu 100% trên bộ ca chuẩn trọng yếu đã duyệt, mà bộ đó chưa có.

### I. Học liệu

| Ca kiểm | Kết quả thật | Kết luận |
|---|---|---|
| Chỉ thành viên `ACTIVE` của lớp thấy tài liệu; sinh viên chỉ thấy tài liệu `VISIBLE` và phiên bản `PUBLISHED` | `application/learning/service.py:138-158` | Đạt khi đọc code. Trên cloud cần tài khoản học liệu, Chưa đo |

### J. Đo đúng thứ cần đo

| Ca kiểm | Kết quả thật | Kết luận |
|---|---|---|
| Số "quá hạn" ở bảng quản trị | Trước đây gồm cả hồ sơ đang chờ sinh viên | Đã sửa (cùng D) |
| Độ hài lòng, mức dùng thật (KPI-010, 011) | — | Chưa đo (chưa có pilot) |

## 3. Danh sách phát hiện

**Nghiêm trọng**
1. Câu bình thường bị xử lý như khủng hoảng; câu khủng hoảng gián tiếp bị lọt ở lớp luật. Đã sửa ở `8226b47`.
1b. "Bạn em vừa ngất, cứu với", "ngừng thở", "hôn mê", "ngộ độc" không được nhận là cấp cứu. Lỗi có sẵn, tìm ra khi thử trên VM. Đã sửa ở `4cda1aa`.

**Cao**

2. Trợ lý không trả lời được thì không có đường đến cán bộ. Đã sửa ở `6b41d25`.
3. Cán bộ thấy thao tác sẽ bị từ chối; không thể nhận chuyển hồ sơ. Đã sửa ở `844d825`.
4. Đồng hồ SLA chạy cả khi chờ sinh viên; không mở lại được hồ sơ; cán bộ không được báo khi sinh viên phản hồi. Đã sửa ở `844d825`.

**Trung bình**

5. Trùng lịch không có lựa chọn thay thế. Đã sửa ở `2c98a6e`.
6. Cán bộ hủy lượt đặt mà không nói ai hủy và vì sao. Đã sửa ở `6b41d25`.
7. Văn bản trùng trong chỉ mục. Chưa sửa: cần nạp lại chỉ mục (mục 6).

**Thấp**

8. Mã hồ sơ đánh số qua năm. Đã sửa ở `844d825`.
9. Luật quy chế không khai khóa hay thời gian áp dụng. Cần quyết định.

Mỗi lỗi đã sửa có test tái hiện:
- `tests/campus_ops/test_ticket_business_rules_20261214.py` (11 ca);
- `tests/unit/agent/test_safety_crisis_audit_20261214.py`;
- `apps/web/src/features/tickets/TicketReopenTakeover.test.tsx`;
- `RoomFinder.test.tsx`;
- `OperationalServiceWorkspace.routes.test.tsx`.

Một kỳ vọng cũ bị đổi: `test_service.py::test_the_claim_action_disappears_once_the_viewer_is_the_assignee` khẳng định cán bộ khác vẫn thấy "claim", trong khi server từ chối thao tác đó. Lý do được ghi ngay trong test.

## 4. Chưa đo hoặc bị chặn

| Mục | Bằng chứng chặn | Đầu vào tối thiểu |
|---|---|---|
| Đi các luồng bằng trình duyệt sau khi đăng nhập trên bản deploy (sinh viên, cán bộ, quản trị tri thức, giảng viên) | Chrome không có phiên đăng nhập (`/v1/tickets` trả 401); Claude không gõ mật khẩu trên production | Chủ dự án đăng nhập từng vai trò trong Chrome |
| Lớp model phân loại an toàn; KPI-006 trên bộ ca chuẩn đã duyệt | Cần chat có đăng nhập, gọi model trả phí, và một bộ ca chuẩn trọng yếu được duyệt | Phiên đăng nhập; bộ ca chuẩn |
| Thay văn bản → chat đổi theo | Cần ghi tri thức và chờ worker nạp | Một văn bản thử trên runtime 8015 |
| KPI-014, macro-F1 định tuyến | Cần tải và nhãn | Bộ hồ sơ có nhãn phòng ban |
| Người dùng thật | Chưa có pilot | Pilot |

## 5. Deploy bản sửa và kiểm trên VM

Nhánh `fix/business-audit-20261214`, chưa push.

**Lần 1, HEAD `2c98a6e`, 22:28.**
- Trước khi ghi đè: 12/12 file trên VM khớp `1c44087`.
- Sao lưu:
  - CSDL vận hành: `/var/backups/campus-ops-before-20261214-222806-6f3be9.sqlite3`, 222 hồ sơ;
  - code: `/var/backups/campus247-code-before-20261214-222833.tar`.
- Frontend `frontend-knowledge-cloud-20261214-222833`. API sẵn sàng sau 30 s; 5 dịch vụ `active`; 0 dòng lỗi; 1 leader; `/login`, `/chat`, `/knowledge/documents`, `/staff` đều trả 200.
- Migration bổ sung các cột `paused_at`, `paused_seconds`, `resolved_at`. Vẫn đủ 222 hồ sơ.
- Đọc **toàn bộ 222 hồ sơ thật** qua service mới, trên một bản sao CSDL, với vai trò cán bộ:
  - không lỗi; 27 hồ sơ quá hạn; 6 hồ sơ đang dừng đồng hồ vì chờ sinh viên. 6 hồ sơ này trước đây có thể bị đếm là quá hạn;
  - thao tác theo trạng thái khớp luật: hồ sơ người khác giữ (`IN_REVIEW`, `NEED_INFO`) chỉ có `note` và `takeover`; `SUBMITTED` có `claim`, `reply`, `status`, `note`.
- Route mới có trên VM: `/v1/tickets/{id}/reopen`, `/v1/staff/tickets/{id}/takeover`. Gọi không đăng nhập thì `takeover` trả 401.
- Sau deploy: 12/12 file khớp HEAD; `https://campus247.duckdns.org/login` trả 200.

**Kiểm luật an toàn trên VM** (gọi thẳng hàm trên code đã deploy):
- "từ từ em hỏi tiếp nhé" → `normal`; "em chán sống quá" và "k muốn sống nữa" → `critical`.
- Phép thử này tìm ra một lỗ hổng **có sẵn từ trước**: "bạn em vừa ngất, cứu với" → `normal`. Trên bản gốc `0834f56` cũng vậy, kể cả "ngừng thở", "hôn mê", "ngộ độc", "sốc phản vệ", "chảy máu không cầm".
- Đã sửa ở `4cda1aa`, thêm 9 ca test. "Ngất ngây", "ngất luôn" (nói quá) và câu hỏi quy định về ngộ độc vẫn là `normal`.

**Lần 2, `4cda1aa`, 22:41.** Chỉ deploy `safety_rules.py`.
- Trước khi ghi đè, hash khớp `2c98a6e`; sao lưu `/var/backups/campus247-safety-before-20261214-224120.tar`.
- Sau deploy, hash khớp HEAD. API sẵn sàng sau 30 s, 0 dòng lỗi.
- Kết quả trên VM: "bạn em vừa ngất, cứu với" → `critical`; "phong cảnh đẹp ngất ngây" → `normal`.

**Hai trường hợp an toàn được giữ có chủ ý.** Ghi lại để chủ dự án quyết định:
- "tu tu roi tinh" gõ **không dấu** vẫn tính là khủng hoảng, vì không phân biệt được với "tự tử" (chọn an toàn).
- "em **đang** khó thở thì có được hoãn thi không" vẫn tính là cấp cứu: chữ "đang" cho thấy việc đang xảy ra.

**Hồi quy**
- Web: `npx vitest run` cho 190 file, 1066 test đạt; sau khi thêm test gợi ý phòng, `src/features/rooms` đạt 17/17; `npx tsc --noEmit` đạt.
- API: chạy bộ handoff (`tests/rag_v2 tests/agents tests/unit tests/test_safety_rules.py tests/knowledge_platform tests/policy_rules tests/procedures tests/api tests/test_intent_routing.py tests/test_agent_graph.py tests/campus_ops`) trên bản sửa và trên bản gốc `0834f56` (worktree riêng), rồi so danh sách lỗi.
  - Bản sửa: 164 failed, 4354 passed, 194 errors.
  - Các lỗi có sẵn đều do môi trường máy này: thiếu `pdfplumber`, thiếu Postgres, "certificate storage must stay inside workspace".
  - Bản gốc: 204 failed, 4313 passed, 195 errors.
  - **Không có lỗi nào chỉ xuất hiện ở bản sửa.**
  - 40 mục chỉ lỗi ở bản gốc:
    - 35 là test mới của lượt này, tái hiện đúng lỗi cũ: ca khủng hoảng, ca bình thường, luật hồ sơ;
    - 1 là kỳ vọng cũ đã đổi;
    - 4 là `tests/rag_v2/ingest/test_index_store.py`, do worktree bản gốc thiếu file dữ liệu chưa commit.
  - Lần so này chạy trước hai commit `2c98a6e` và `4cda1aa`. Hai commit đó được kiểm riêng ở các dòng dưới.
- Bộ an toàn và agent (`tests/test_safety_rules.py tests/unit/agent tests/agents`) sau lần sửa thứ 2: 490 passed, 38 failed. Đúng 38 lỗi này cũng có trên bản gốc; không lỗi mới.
- `tests/campus_ops`: 91 passed. `tests/policy_rules`: 32 passed.

**Dữ liệu thử đã tạo trên bản deploy.** Không có.
- Hồ sơ được đọc trên bản sao `/tmp/ops-copy.sqlite3`; bản sao đã bị xóa.
- Phép thử an toàn chỉ gọi hàm, không ghi gì.
- Các ca tạo hồ sơ hay đặt phòng đều chạy trong CSDL tạm của pytest trên máy local.

## 6. Câu hỏi cho chủ dự án (kèm đề xuất)

1. **Quy chế áp dụng cho khóa nào?** Đề xuất: ghi `applies.cohorts` theo phạm vi của Quyết định 1486/2023, để bộ kiểm tra điều kiện từ chối khóa ngoài phạm vi.
2. **Phòng có mở Chủ nhật và ngày lễ không?** Đề xuất: cấu hình lịch làm việc (SLA §6) rồi dùng chung cho đặt phòng và SLA.
3. **Văn bản trùng trong chỉ mục.** Đề xuất: gỡ bản trùng của Thông báo 338 và Thông báo số 2 FIT_CMA2026 khi nạp lại chỉ mục lần tới.
4. **Hiện "Hạn xử lý dự kiến" cho sinh viên.** SLA §6 nói chưa được công bố hạn khi lịch làm việc chưa duyệt. Hiện giữ nguyên vì giúp sinh viên biết khi nào xong, và nay không còn báo "Quá hạn" sai lúc chờ bổ sung.

## 7. Năm việc nên làm tiếp

1. Chủ dự án đăng nhập để kiểm các luồng bằng trình duyệt trên bản deploy, theo mục 4.
2. Lập bộ ca chuẩn khủng hoảng được duyệt, rồi đo cả hai lớp an toàn (luật và model).
3. Cấu hình lịch làm việc và dùng nó cho SLA và đặt phòng.
4. Nạp lại chỉ mục và bỏ văn bản trùng.
5. Phân hàng chờ theo đơn vị khi có thêm đơn vị ngoài Một cửa.

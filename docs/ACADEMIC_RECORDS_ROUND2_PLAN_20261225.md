# Kế hoạch đợt 2: chương trình đào tạo, cố vấn học tập, bài tập, danh sách dự thi

Ngày lập: 25/12/2026. Gốc: `main` 704c2418 (đợt 1 đã gộp và đã đưa lên máy chủ). Nhánh `feat/academic-records-2`. Kết quả ghi ở mục 14.

Chỗ nào ghi **đề xuất** là lựa chọn của kế hoạch, chưa có văn bản của trường. Viết tắt như kế hoạch đợt 1 (`ACADEMIC_RECORDS_PLAN_20261224.md`): QĐ 1486, ST, QLĐT.

## 1. Mục tiêu

| Vai trò | Làm được thêm |
|---|---|
| Sinh viên | Biết còn phải học gì để xong chương trình, đang ở đâu, có nguy cơ bị cảnh báo học tập không và vì sao; biết ai là cố vấn của mình; nhận đề, nộp bài, xem điểm và nhận xét; biết số báo danh, phòng thi |
| Giảng viên | Giao bài, chấm, trả bài, đưa điểm bài tập vào sổ điểm; xem danh sách phòng mình coi thi, ghi người vắng, in danh sách |
| Cố vấn học tập (giáo viên chủ nhiệm) | Xem tình hình học tập của lớp hành chính mình phụ trách, mở hồ sơ từng sinh viên |
| Phòng QLĐT | Phân công cố vấn; xem sinh viên nào chạm điều kiện cảnh báo; chia phòng, đánh số báo danh, phân công giám thị, công bố, in và xuất danh sách dự thi |

## 2. Hiện trạng đã kiểm

| Việc | Đã có | Thiếu |
|---|---|---|
| Chương trình đào tạo | `trn_curricula`, `trn_curriculum_items` theo học kỳ, bắt buộc hay tự chọn, tiên quyết. Một chương trình thật đọc từ PDF (Khoa học máy tính K71, 9 học kỳ, 180 tín chỉ) | Bốn chương trình K66 mô phỏng chỉ có 2 học kỳ. Không có màn hình cho sinh viên |
| Kết quả, tín chỉ, trung bình | `application/records/transcript.py`, `domain/records/transcript.py` | Đối chiếu với chương trình |
| Luật cảnh báo học tập | `config/policy/rules/academic-warning.json`, bộ đánh giá `domain/policy_rules/engine.py` | Lấy số liệu của sinh viên thay cho tự nhập |
| Lớp hành chính | `class_code` trong tài khoản | Ai phụ trách lớp nào |
| Quét mã độc | `ports/file_scanner.py`, `bootstrap/scanner.py`; tệp đính kèm hồ sơ đã dùng | Bài nộp |
| Lịch thi | `trn_exams`: giờ thi, phòng, số chỗ mỗi phòng | Ai ngồi phòng nào, số báo danh, giám thị, vắng thi |

## 3. Căn cứ

| Nội dung | Căn cứ | Dùng ở đâu |
|---|---|---|
| Tín chỉ không đạt trong học kỳ, tín chỉ nợ đọng, tín chỉ tích lũy | QĐ 1486 Điều 10.1 | Tiến độ, cảnh báo |
| Học phần ngoài chương trình không tính | Điều 10.3 | Tiến độ |
| Trình độ năm học theo N (tích lũy) và M (trung bình một năm của kế hoạch chuẩn) | Điều 10.5 | Ngưỡng cảnh báo |
| Cảnh báo cuối mỗi học kỳ chính: không đạt quá 50% khối lượng đăng ký, hoặc nợ đọng quá 24 tín chỉ; trung bình học kỳ dưới 0,8 (kỳ đầu) hay 1,0; tích lũy dưới 1,2 / 1,4 / 1,6 / 1,8 theo năm | Điều 11.1 | Cảnh báo |
| Buộc thôi học: quá 2 lần cảnh báo liên tiếp… | Điều 11.2 | **Không làm**: hệ thống không đếm lần cảnh báo chính thức, vì quyết định cảnh báo là của trường |
| Giáo viên chủ nhiệm cho ý kiến vào đơn của sinh viên, đánh giá rèn luyện | ST tr. 39, quy trình nhập điểm rèn luyện | Tên gọi "cố vấn học tập (giáo viên chủ nhiệm)" |
| Vắng thi không lý do: điểm 0; có lý do: thi đợt khác | Điều 9.2 | Gợi ý "vắng thi" cho sổ điểm |
| Nghỉ quá 20%: điểm F | Điều 9.3 | Đánh dấu trong danh sách dự thi |
| Điểm thành phần thang 10, một chữ số thập phân | Điều 9.1 | Điểm bài tập |

**Chưa tìm thấy văn bản** trong tài liệu dự án: cách phân công giáo viên chủ nhiệm, cách đánh số báo danh, số giám thị mỗi phòng, thời điểm công bố danh sách dự thi, quy định nộp muộn. Các mục này là đề xuất, có tham số.

## 4. Vai trò và quyền

| Khóa mới | Sinh viên | Giảng viên | QLĐT | Khác |
|---|---|---|---|---|
| `advising.view` (tình hình lớp hành chính, hồ sơ học tập từng người) | – | MEMBER: lớp đang được phân công | ALL | – |
| `advising.assign` (phân công, thôi phân công cố vấn) | – | – | ALL | – |
| `assignments.manage` (giao, chấm, trả bài) | – | MEMBER: lớp mình dạy | – | – |
| `assignments.submit` (xem đề, nộp bài) | OWN | – | – | – |
| `exams.arrange` (chia phòng, số báo danh, giám thị, công bố) | – | – | ALL | – |
| `exams.invigilate` (danh sách phòng mình coi, ghi vắng thi) | – | MEMBER: phòng mình được phân công | – | – |
| `exams.view_own` (số báo danh, phòng thi) | OWN | – | – | – |

Chương trình và cảnh báo của chính mình dùng khóa `grades.view_own` đã có. Quản trị hệ thống không có khóa nào ở đây, như đợt 1.

- **Cố vấn** không phải một vai trò tài khoản. Quyền sinh ra từ dòng phân công đang hiệu lực và được tính lại ở mỗi yêu cầu và trong mỗi giao dịch. Hết phân công thì mất quyền ngay.
- **Cố vấn thấy**: điểm đã công bố, tiến độ, tỉ lệ vắng, điện thoại và email sinh viên tự khai. **Không thấy**: điểm nháp, địa chỉ, liên hệ khẩn cấp, lý do nghỉ. Mỗi lần mở danh sách lớp và mỗi lần mở một sinh viên sinh một dòng nhật ký.
- **Giám thị** thấy số báo danh, mã, họ tên, lớp, dấu "vắng quá 20%" của phòng mình; không thấy điểm.
- Người không liên quan nhận 404 như không tồn tại; vai trò không có quyền nhận 403.

## 5. Dữ liệu

Trong `campus-ops.sqlite3`, chỉ thêm bảng `rec_*`, cùng các cột chung `created_at, updated_at, revision, source`. Không sửa bảng hay ràng buộc cũ: lùi về bản đợt 1 thì bảng mới nằm yên. Tạo khi API khởi động với `classes.workspace` bật.

| Bảng | Nội dung | Ràng buộc |
|---|---|---|
| `rec_advisors` | class_code, advisor_subject_id, starts_on, ended_at, ended_by, note, assigned_by | Mỗi lớp một người đang phụ trách |
| `rec_assignments` | section_id, title, instructions, component_key (có thể trống), weight, due_at, late_until, late_penalty_pct, max_attempts, accepts_text, accepts_files, status `DRAFT/OPEN/CLOSED/CANCELLED`, returned_at | |
| `rec_submissions` | assignment_id, enrolment_id, student_code, attempt, body, submitted_at, late_minutes | Duy nhất (bài, sinh viên, lần nộp). Không sửa, không xóa |
| `rec_submission_files` | assignment_id, owner_subject_id, submission_id (trống khi chưa nộp), filename, media_type, byte_size, sha256, storage_key, scan | |
| `rec_assignment_marks` | assignment_id, student_code, enrolment_id, score_x10, feedback, attempt, marked_by, returned_at | Duy nhất (bài, sinh viên) |
| `rec_exam_lists` | exam_id, status `DRAFT/PUBLISHED`, sort, prefix, exam_seen (giờ và phòng lúc chia), published_at, published_by | Mỗi kỳ thi một danh sách |
| `rec_exam_seats` | list_id, enrolment_id, student_code, candidate_no, room_code, seat_no, presence, note, recorded_by | Duy nhất (danh sách, sinh viên) và (danh sách, số báo danh) |
| `rec_exam_proctors` | list_id, room_code, subject_id, duty `CHIEF/ASSISTANT` | Duy nhất (danh sách, người) |

Tệp nộp nằm trong thư mục riêng `assignment-files/` cạnh `ticket-attachments/`, nên đã thuộc phạm vi sao lưu.

## 6. Quy tắc nghiệp vụ

Hàm thuần ở `domain/records/{programme,assignments,exam_rooms}.py`.

### 6.1 Chương trình và tiến độ

- Chương trình của sinh viên: đúng ngành và khóa. Không có thì nói rõ là chưa có, không lấy chương trình khóa khác thay.
- Tình trạng mỗi học phần, xét theo lần học chính thức: đã đạt; chưa đạt, cần học lại; đang chờ kết quả (I, X hoặc đang học); đã đăng ký kỳ tới; chưa học. Học phần chưa đạt hoặc chưa học ở học kỳ đã qua thì ghi "chậm so với kế hoạch".
- Đã tích lũy ÷ tổng tín chỉ của chương trình. Học phần tự chọn tách riêng khỏi bắt buộc.
- Học kỳ thứ mấy: đếm học kỳ chính từ học kỳ đầu tiên có dữ liệu trong ứng dụng (đề xuất; ứng dụng chưa có ngày nhập học).
- Khóa n nhập học năm 1955 + n (kế hoạch giảng dạy K71 bắt đầu 2026–2027). Khóa cũ hơn năm học đầu tiên trong ứng dụng thì thiếu kết quả các kỳ trước: trang nói rõ chỉ tính từ kỳ nào, không suy ra trình độ năm. Chương trình mô phỏng coi như đủ lịch sử.

### 6.2 Cảnh báo học tập

- Dùng đúng luật `academic-warning` đang chạy và bộ đánh giá sẵn có, không viết lại ngưỡng. Hồ sơ luật bị gỡ hoặc cũ thì trả lời "chưa xét được".
- Chỉ xét học kỳ chính gần nhất đã có kết quả công bố.
- Đủ kết quả mọi học phần của kỳ: kết luận "chạm điều kiện" hoặc "không chạm", kèm từng điều kiện và con số.
- Chưa đủ kết quả: chỉ kết luận "chạm" khi điều kiện đã chắc chắn dù phần còn lại đạt hết (không đạt quá 50%; nợ đọng quá 24). Còn lại ghi "chưa đủ kết quả, còn n học phần".
- Thiếu kết quả các kỳ trước hoặc thiếu chương trình: chỉ nói "chạm" khi chắc chắn, còn lại là "chưa xét được" kèm lý do. Danh sách của cố vấn dùng đúng các chữ này, không gọi ai là "bình thường" khi chưa đối chiếu.
- Chữ dùng: "chạm điều kiện cảnh báo theo Điều 11.1", không viết "bị cảnh báo". **Hệ thống không ra quyết định**, không tự gửi gì cho sinh viên về việc này.

### 6.3 Cố vấn

- Một lớp có tối đa một cố vấn đang hiệu lực; một giảng viên phụ trách được nhiều lớp. Phân công người mới thì người cũ kết thúc trong cùng giao dịch, cần lý do.
- Chỉ phân công giảng viên đang hoạt động. Tài khoản bị khóa thì lớp hiện "cần phân công lại".
- Hai bên được báo; sinh viên thấy tên cố vấn và liên hệ công việc.

### 6.4 Bài tập

`DRAFT → OPEN → CLOSED`; bài chưa ai nộp thì hủy được.

- Hạn nộp bắt buộc. Nộp muộn mặc định **không nhận**; giảng viên cho phép thì đặt hạn chót nộp muộn và mức trừ (phần trăm số điểm, trừ một lần). Đúng giờ hạn vẫn là đúng hạn; so giờ của máy chủ. Lùi hạn thì bài đã nộp cũng được tính theo hạn mới.
- Nộp lại được đến khi hết hạn, tối đa số lần đã đặt (mặc định 3). **Lần nộp sau cùng được chấm**; các lần trước giữ nguyên.
- Bài nộp có chữ, có tệp, hoặc cả hai. Tối đa 5 tệp, mỗi tệp 10 MB; nhận PDF, PNG, JPG, và DOCX, XLSX, PPTX, ZIP. Loại tệp xác định theo nội dung. Không có dịch vụ quét thì không nhận tệp. Máy chủ không giải nén, không mở tệp.
- Chấm theo thang 10 một chữ số thập phân, kèm nhận xét. Sinh viên chỉ thấy điểm khi giảng viên bấm **trả bài**; sửa điểm sau khi trả thì sinh viên được báo.
- **Vào sổ điểm**: giảng viên chọn một thành phần quá trình. Điểm thành phần = trung bình có trọng số của các bài đã trả gắn với thành phần đó. Người thiếu bài: mặc định bỏ trống để giảng viên xem, hoặc giảng viên chọn tính 0 (người vào lớp sau khi bài hết hạn thì không bị tính 0, được nêu tên). Kết quả là một bản xem trước của thao tác `grades.save` đã có, nên mọi luật của sổ điểm (trạng thái, phiên bản, người có quyền) giữ nguyên.
- Đổi giảng viên thì người mới tiếp quản toàn bộ. Sinh viên rời lớp thì bài đã nộp giữ lại; đăng ký lại thì nối lại theo mã.

### 6.5 Danh sách dự thi (đề xuất)

- Lập từ danh sách lớp hiện tại và các phòng của lịch thi. Thiếu chỗ thì không lập được và nêu số thiếu. Xếp theo tên (mặc định), theo mã, hoặc xáo trộn cố định.
- Số báo danh: tiền tố tùy chọn và số thứ tự trong danh sách, từ 001.
- Giám thị: đề nghị 2 người mỗi phòng, thiếu chỉ cảnh báo. Chặn người đang coi phòng khác cùng giờ, xét lại khi công bố và khi lập lại danh sách đã công bố; cảnh báo người có giờ dạy cùng lúc và người dạy chính lớp đó.
- Công bố rồi sinh viên và giám thị mới thấy. Lập lại sau công bố phải có lý do và báo lại mọi người.
- Người vắng quá 20% chỉ **được đánh dấu**, vẫn có số báo danh. Người mới vào lớp hoặc đã rời lớp, giờ hay phòng thi đã đổi sau khi chia: báo "danh sách cần lập lại". Phòng đã đổi thì sinh viên và giám thị không còn thấy phòng cũ; giám thị của phòng bị bỏ được báo thôi coi thi.
- Vắng thi do giám thị hoặc QLĐT ghi, từ giờ bắt đầu; giám thị sửa được trong 24 giờ, sau đó chỉ QLĐT. Khi giảng viên gửi bảng điểm, người có biên bản vắng thi mà có điểm thi lớn hơn 0 (hoặc ngược lại) được nêu trong phần cần xem; không tự đổi điểm.

## 7. API và công tắc

| Đường dẫn | Việc |
|---|---|
| `GET /v1/programme/me` | Chương trình, tiến độ, cảnh báo của tôi; cố vấn của tôi |
| `GET /v1/advising/classes`, `/classes/{class_code}`, `/students/{student_code}` | Cố vấn và QLĐT |
| `GET /v1/advising/warnings?term_id=`, `:export` | Sinh viên chạm điều kiện, theo phạm vi của người hỏi |
| `GET /v1/assignments?section_id=`, `/{id}`, `/{id}/submissions` | Bài tập |
| `POST /v1/assignments/{id}/files`, `GET /v1/assignments/files/{file_id}` | Tệp |
| `POST /v1/assignments/sections/{section_id}:marks-preview` | Đưa điểm vào sổ |
| `GET /v1/exam-lists`, `/{exam_id}`, `/{exam_id}:export`, `/me` | Danh sách dự thi |
| `POST /v1/{advising,assignments,exam-lists}/previews`, `…/{id}:confirm` | Hai bước ghi |

| Công tắc (mặc định TẮT) | Phụ thuộc |
|---|---|
| `grades.programme` | `grades.transcript` |
| `advising.workspace` | `grades.programme` |
| `classes.assignments` | `classes.workspace` |
| `exams.lists` | `classes.workspace` |

## 8. Màn hình

| Màn hình | Ai | Nội dung |
|---|---|---|
| `/programme` Chương trình của tôi | Sinh viên | Tiến độ, tình trạng Điều 11, từng học kỳ của chương trình, cố vấn |
| `/advising` Cố vấn học tập | Giảng viên có lớp; QLĐT | Lớp phụ trách → sinh viên cần chú ý trước → hồ sơ một người. QLĐT có thêm phân công và danh sách chạm điều kiện |
| Thẻ "Bài tập" trong `/classes` | Giảng viên, sinh viên | Danh sách, đề, nộp, chấm, trả |
| `/exams` Dự thi | Sinh viên, giám thị, QLĐT | Sinh viên: số báo danh, phòng. Giám thị: danh sách phòng, ghi vắng. QLĐT: lập, giám thị, công bố, in, xuất |

Mọi nơi có tên sinh viên đều có mã. Đủ trạng thái tải, trống, lỗi, mất mạng; bàn phím; 360px; nhãn mô phỏng. Phần của sinh viên có tiếng Anh.

## 9. Thông báo và trợ lý

- Báo: có bài mới, trả bài, sửa điểm bài đã trả (không ghi con số); đã có danh sách dự thi, danh sách thay đổi; được phân công cố vấn, giám thị. Nhắc sinh viên chưa nộp trước hạn 24 giờ, một lần.
- "Hôm nay": sinh viên thấy bài sắp đến hạn; giảng viên thấy số bài chờ chấm và phòng sắp coi thi.
- Trợ lý trả lời bằng mã, không gửi dữ liệu cho mô hình: "em còn bao nhiêu tín chỉ", "em có bị cảnh báo học tập không", "số báo danh của em", "bài tập nào sắp hết hạn", "cố vấn của em là ai".

## 10. Riêng tư

- Tệp dữ liệu cá nhân có thêm bài nộp, điểm bài đã trả, chỗ ngồi thi, cố vấn. Nhật ký không ghi điểm, nội dung bài hay nhận xét.
- Tệp nộp tải về với `Content-Disposition: attachment`, `nosniff`, `no-store`. Tệp tải lên mà không nộp trong 24 giờ thì dọn.
- Giới hạn tần suất cho tải tệp, và tổng dung lượng mỗi sinh viên mỗi ngày.

## 11. Dữ liệu mẫu

`scripts/seed_academic_records.py` thêm: học kỳ 3 trở đi cho bốn chương trình K66 (tên ghi "mô phỏng", nguồn `IMPORTED_DEMO`), cố vấn cho mỗi lớp hành chính, bài tập đủ trạng thái, danh sách dự thi. Không gọi là dữ liệu của HUCE. Không nạp vào máy chủ trong lượt này.

## 12. Gói việc

| Gói | Nội dung | Tiêu chí xong |
|---|---|---|
| H0 | Khóa quyền, công tắc, bảng | Tắt hết thì đường dẫn và menu không đổi; tạo bảng hai lần không đổi gì |
| H1 | Chương trình, tiến độ, cảnh báo | Khớp một bản tính viết riêng; mỗi điều kiện Điều 11.1 có ca đúng ngưỡng và quá ngưỡng |
| H2 | Cố vấn | Hết phân công thì 404 ngay; mỗi lần mở một dòng nhật ký |
| H3 | Bài tập, tệp, đưa điểm vào sổ | Đúng hạn, quá hạn, nộp lại, tệp nhiễm, không có bộ quét; điểm vào sổ khớp bản tính riêng |
| H4 | Danh sách dự thi | Không trùng số, không vượt chỗ, không ai thiếu; đánh dấu quá 20%; trùng giờ giám thị |
| H5 | Màn hình, thông báo, trợ lý, tệp cá nhân, dữ liệu mẫu | Chuỗi trình duyệt đủ vai |
| H6 | Mục được nhận sau phản biện "super app" (mục 13) | Theo từng mục |
| H7 | Đội chuyên gia, sửa, soát lại, nghiệm thu, deploy | Mục 14 |

Rủi ro chính: lộ điểm qua đường cố vấn (kiểm từng đường dẫn × từng vai trò, kể cả hết phân công); tệp độc (quét, không mở ở máy chủ); người dùng tưởng cảnh báo là quyết định (chữ dùng ở 6.2); chương trình mô phỏng bị tưởng là thật (nhãn ở tên và ở màn hình).

## 13. Còn thiếu gì so với một super app đại học

Một người phản biện độc lập (tác tử AI, chỉ đọc) đi qua mã, màn hình và API theo từng vai trò, rồi đối chiếu với trang công khai của bốn ứng dụng đại học. Một mục là **thật sự cần** khi đủ ba điều: thiếu nó thì một việc hằng tuần không làm được hoặc một luồng đã có bị cụt; làm trọn được bằng dữ liệu của dự án; không trùng thứ đã có. Từng bằng chứng đã được kiểm lại trong mã.

### 13.1 Nhận và làm trong đợt này

| Mục | Bằng chứng | Đã làm |
|---|---|---|
| Nghỉ dạy, dạy bù | Trang tổng quan đào tạo ghi "hệ thống chưa làm"; sau khi chốt học kỳ chỉ đổi được buổi trong cùng tuần | Giảng viên xin nghỉ một buổi kèm đề xuất buổi bù; QLĐT duyệt, đổi hoặc để sau; danh sách buổi chưa bù |
| Hoãn thi, phúc khảo tới đúng người | Màn hình chỉ sang thủ tục hoãn thi không tồn tại; hồ sơ phúc khảo không tới giảng viên dù giảng viên phải nhập mã hồ sơ | Đơn hoãn thi do QLĐT trả lời, giảng viên thấy trong bảng điểm. Phúc khảo hiện ở bảng điểm của lớp: sửa điểm, hoặc đề nghị giữ nguyên để QLĐT xác nhận; hồ sơ tự có trả lời và đóng |
| Tình hình tuần cho Ban giám hiệu | Vai trò này chỉ có một trang duyệt kế hoạch | Một trang chỉ đọc: buổi dạy, điểm danh, bảng điểm, thi, cảnh báo, hồ sơ; không có tên, nhóm dưới 5 sinh viên chỉ ghi "dưới 5" |

**Quy tắc của buổi bù.** Buổi bù giữ khóa của buổi nó thay, nên sổ điểm danh, lớp học liệu và mẫu số của mức 20% không đổi. Trong kho, buổi gốc ghi là đã hủy và bảng `trn_makeups` ghi nơi dạy bù: bản mã cũ đọc thành buổi đã hủy chứ không lỗi. Trùng phòng, trùng giờ giảng viên, trùng giờ sinh viên được kiểm bằng đúng bộ luật xếp lịch, thêm: trùng buổi khác của chính lớp, trùng giờ thi của sinh viên, trùng giờ giảng viên coi thi; buổi bù ngắn hơn buổi nghỉ thì nhắc; với giảng viên là lời nhắc, với QLĐT là chặn.

**Hoãn thi.** Nhận đơn tới 3 ngày sau buổi thi (đề xuất), khi bảng điểm chưa gửi. Được duyệt không tự đổi điểm: bảng điểm nhắc giảng viên ghi `I`, và cũng nhắc khi ghi `I` mà không có đơn được duyệt.

**Người chấm phúc khảo** (thêm ngày 28/12): người duyệt bảng điểm của lớp, thường là trưởng bộ môn, phân công một giảng viên không dạy lớp, không nhập và không gửi điểm của lớp. Chỉ người đó trả lời đơn; giảng viên của lớp thấy có đơn nhưng không trả lời và không biết ai chấm lại.

**Giữ nguyên điểm sau phúc khảo** cần hai người: người chấm phúc khảo đề nghị, QLĐT xác nhận. Trong lúc chờ xác nhận thì không sửa được kết quả đó, và kết quả đã đổi thì không xác nhận được. Hồ sơ chỉ tự đóng khi kết quả sửa đúng là của lớp ghi trong hồ sơ.

| Khóa mới | Ai |
|---|---|
| `teaching.request` | Giảng viên, buổi mình dạy. QLĐT quyết định bằng khóa `training.schedule` |
| `exams.defer_request`, `exams.defer_decide` | Sinh viên; QLĐT |
| `overview.view` | Ban giám hiệu, QLĐT |

Công tắc thêm, mặc định tắt: `training.teaching_changes`, `exams.deferrals` (cần `exams.lists`), `grades.appeals` (cần `grades.book`), `overview.weekly` (cần `classes.workspace`).

### 13.2 Không nhận, để sau

| Mục | Vì sao |
|---|---|
| Học phí, học bổng | Không có công nợ, không có điểm rèn luyện; cần hệ thống tài chính của trường |
| Điểm rèn luyện | Theo học kỳ, dữ liệu phải bịa; là ứng viên của đợt 3 |
| Ký túc xá, thư viện | Cần kết nối hệ thống thật |
| Thẻ sinh viên số | Có mã nhưng không nơi nào quét |
| Điểm danh QR | Trùng điểm danh đã có và dễ điểm danh hộ |
| Khảo sát giảng viên | Cuối kỳ, cần chính sách ẩn danh của trường |
| Đồ án, thực tập | Theo mùa, chưa có dữ liệu đề tài |
| Danh bạ phòng ban | Chưa có số liên hệ thật; số giả làm người ta gọi nhầm |
| Cố vấn gửi thông báo cho cả lớp | Vài lần mỗi kỳ; cố vấn đã có điện thoại và email của sinh viên |

Nguồn đối chiếu: [My HCMUTE](https://apps.apple.com/mm/app/my-hcmute/id6740624674), [báo nghỉ, báo bù của ĐH Đà Nẵng](https://hdsd.ufl.udn.vn/trang-chu/quan-tri-dai-hoc/giang-vien/huong-dan-bao-nghi-bao-bu-dang-ky-nghi), [Strathclyde](https://www.strath.ac.uk/it/mobile/), [Sussex Mobile](https://www.sussex.ac.uk/its/sussexmobile). Tần suất dùng là suy luận, chưa hỏi người dùng HUCE.

## 14. Kết quả

Người soát ở mục này là các tác tử AI độc lập, chỉ đọc và chạy thử; mỗi phát hiện có kịch bản chạy lại được. Chưa có người dùng HUCE dùng thử.

### 14.1 Đội sáu chuyên gia

| Mảng | Tìm thấy | Tiêu biểu |
|---|---|---|
| Quy chế và cách tính | 4 S2, 2 S4 | Sinh viên khóa cũ bị xét như năm thứ nhất; danh sách của cố vấn ghi "Bình thường" cho người chưa xét được |
| Bảo mật và quyền | 2 S2, 4 S3, 3 S4 | Sửa điểm ở lớp này đóng hồ sơ phúc khảo về lớp khác; công tắc phúc khảo tắt mà hồ sơ vẫn tự đóng |
| Nghiệp vụ và nhất quán dữ liệu | 8 S2, 7 S3, 1 nhóm S4 | Đổi phòng thi mà sinh viên vẫn thấy phòng cũ; một giám thị công bố ở hai phòng cùng giờ; bù một buổi đè lên buổi khác của chính lớp |
| Giao diện và khả năng tiếp cận | 1 S1, 10 S3, 3 S4 | In danh sách thi chỉ ra trang đầu, thiếu thí sinh mà không báo |
| Vận hành, deploy, lùi bản | 3 S2, 3 S3, 4 S4 | Lùi về bản cũ rồi tiến lại thì buổi bù đã hủy sống lại, lịch cá nhân mất buổi bù |
| Độ chắc của kiểm thử | 51 quy tắc chưa có kiểm thử canh | Cấy 254 lỗi, bị bắt 134; 51 lỗi lọt qua là quy tắc thật. Đã viết kiểm thử cho từng nhóm; cấy lại 24 lỗi nặng nhất thì bị bắt cả 24 |

Có bốn phát hiện trùng giữa các mảng. Mọi mục S1, S2, S3 đã sửa theo nguyên nhân gốc và có kiểm thử.

### 14.2 Đội thứ hai soát bản sửa

Hai người khác, không viết các bản sửa, chạy lại kịch bản của từng phát hiện rồi thử biến thể. Lượt đầu tìm thêm 1 S2, 6 S3 nằm cạnh các bản sửa (ví dụ: sinh viên rút hồ sơ phúc khảo thì kết quả đó không sửa được nữa; trợ lý đọc "phòng None" khi phòng thi vừa đổi; tải lại khi đang chấm xóa nhận xét người khác vừa lưu). Sửa xong, lượt sau không còn S1, S2, S3.

Nâng cấp từ bản đang chạy trên máy chủ (704c2418), lùi về bản đó và tiến lại trên dữ liệu thử: không mất dòng nào, không lỗi 500 trong hơn 1.200 lượt đọc mỗi chiều, bản cũ vẫn ghi được điểm danh, điểm và sửa điểm.

### 14.3 Kiểm thử

Chạy ngày 25/12/2026, dữ liệu tạm, bộ giả thay mô hình, không gọi dịch vụ trả phí:

| Bộ | Kết quả |
|---|---|
| Backend, đúng danh sách CI chạy (697 tệp) | 10.314 đạt, 179 bỏ qua vì cần Postgres, Redis, ClamAV hoặc tài liệu lưu riêng |
| Web (vitest) | 1.785 đạt; `tsc` sạch |
| Trình duyệt, chuỗi đủ vai của hai đợt | 17/17 |
| `mypy`, `ruff`, ma trận quyền, hợp đồng OpenAPI | Đạt |
| CI trên GitHub, PR 149 | 15/15 |
| In danh sách thi 2 phòng, 120 thí sinh | Đủ 120, mỗi phòng bắt đầu trang mới (trước khi sửa: 16 người trên một trang) |
| Trang thi của một sinh viên, kho 3.000 sinh viên | 0,11 giây, 27 truy vấn (trước khi sửa: 2,10 giây, 1.221 truy vấn) |

Chưa đo: người dùng thật, tải nhiều người cùng lúc trên máy chủ, trình đọc màn hình thật.

### 14.4 Còn để lại

- Câu máy chủ gửi cho sinh viên khi xem trước, bị từ chối đã có bản tiếng Anh cho bài tập và hoãn thi; tên học kỳ và các trang của cán bộ vẫn là tiếng Việt.
- Tệp bài tập giữ lâu dài và nằm trong mỗi bản sao lưu; mới có giới hạn 200 MB mỗi sinh viên mỗi ngày, chưa có giới hạn tổng.
- Với kho 3.000 sinh viên, trang điều kiện cảnh báo và trang tình hình tuần mất gần 3 giây (đo ở tầng nghiệp vụ, máy phát triển).
- Bản sao dữ liệu cá nhân có các mục mới để trống khi tính năng chưa bật.

### 14.5 Điều cần biết khi vận hành

- Tám công tắc đều tắt sau khi cập nhật. Thứ tự bật: `grades.programme`, `advising.workspace`, `classes.assignments`, `exams.lists`, `exams.deferrals`, `grades.appeals`, `training.teaching_changes`, `overview.weekly`. `grades.programme` cần quy tắc cảnh báo học tập đã công bố, nếu không trang ghi "chưa xét được" kèm lý do.
- Dữ liệu mẫu của đợt 2 nằm trong cùng lệnh `python scripts/seed_academic_records.py apply`; chạy lại không thêm dòng đã có.
- Lùi về bản trước đợt 2: buổi dạy bù hiện là buổi nghỉ, các bảng mới nằm yên. Tiến lại thì buổi bù trở về đúng chỗ và lịch cá nhân được viết lại khi khởi động.
- Lần cài đầu (08:01 ngày 25/12/2026) tự lùi sau 40 giây: bài kiểm sau cài đòi trang `/exams` và `/teaching` trả 200 trong khi công tắc tắt nên API cố ý trả 404. Bài kiểm nay đọc `/v1/features` rồi đòi đúng 200 hoặc 404.
- Bài nộp dạng tệp cần dịch vụ quét mã độc; không có thì chỉ nhận bài gõ chữ.

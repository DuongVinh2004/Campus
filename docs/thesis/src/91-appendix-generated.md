# PHỤ LỤC G. DANH MỤC QUY TẮC XẾP THỜI KHÓA BIỂU VÀ ĐĂNG KÝ HỌC PHẦN

@tbl:rules liệt kê đủ 44 quy tắc của phân hệ đào tạo, lấy từ `domain/training/rules.py`. Mức xử lý có ba loại: **chặn** thì không xác nhận được thao tác (28 quy tắc), **cảnh báo** thì vẫn xác nhận được sau khi đọc (15 quy tắc), **liệt kê** thì ghi vào danh sách cho Phòng Quản lý đào tạo xem (1 quy tắc). Cột căn cứ ghi điều của quy chế đào tạo ban hành theo Quyết định 1486 [@qd1486] hoặc trang của sổ tay sinh viên [@sotay2026]. Có 26 quy tắc có căn cứ văn bản; 18 quy tắc còn lại ghi dấu "–", là yêu cầu kỹ thuật hoặc tổ chức mà tài liệu công khai của Trường không nêu, và hệ thống cũng hiện rõ điều đó cho người dùng.

Bảng: Danh mục 44 quy tắc của phân hệ đào tạo {#tbl:rules widths=28,41,13,18}

| Mã quy tắc | Nội dung | Mức | Căn cứ |
|---|---|---|---|
| **Kế hoạch năm học và học kỳ** | | | |
| TWO_MAIN_TERMS | Một năm học có đúng hai học kỳ chính | Chặn | Điều 6.2 |
| TERM_WEEKS_TOO_FEW | Học kỳ chính có ít nhất 15 tuần học và 3 tuần thi; học kỳ phụ có ít nhất 5 tuần học và 1 tuần thi | Chặn | Điều 6.2 |
| SUMMER_TERM_NEEDS_DECISION | Học kỳ phụ chỉ được tổ chức khi đã ghi quyết định của Hiệu trưởng | Chặn | Điều 6.2 |
| YEAR_PLAN_LATE | Kế hoạch năm học trình muộn hơn 6 tuần trước ngày bắt đầu năm học | Cảnh báo | Điều 6.5 |
| TIMETABLE_LATE | Thời khóa biểu công bố muộn hơn 4 tuần trước học kỳ, hoặc công bố sau khi đã mở đăng ký học phần | Cảnh báo | Điều 6.6; Sổ tay 2026–2027 |
| **Lịch của lớp học phần** | | | |
| MEETING_OUTSIDE_TERM | Buổi học nằm ngoài các tuần của học kỳ | Chặn | Điều 6.2 |
| NOT_SPREAD | Lớp không học tập trung nhưng số giờ các tuần không đều, có tuần trống hoặc có buổi ngoài các tuần học | Cảnh báo | Điều 6.4 |
| CONCENTRATED_LOAD | Lớp học tập trung vượt 15 giờ một tuần hoặc 4 giờ một ngày; giờ tính theo 50 phút | Chặn | Điều 6.4; Điều 3.2a (1 giờ trên lớp = 50 phút) |
| SPECIAL_NEEDS_DECISION | Lớp học tập trung có buổi thực hành, thí nghiệm hoặc là học phần đặc thù mà chưa có quyết định lịch học của Hiệu trưởng | Chặn | Điều 6.4 |
| ONLINE_SHARE | Tín chỉ học trực tuyến vượt 30% tổng khối lượng của chương trình | Cảnh báo | Điều 8.2b |
| ON_DAY_OFF | Buổi học hoặc buổi thi rơi vào ngày nghỉ | Chặn | – |
| OUTSIDE_TEACHING_HOURS | Lớp có buổi ngoài khung giờ giảng dạy, từ 6:30 đến 20:30, thứ Hai đến thứ Bảy | Cảnh báo | Điều 4.1b |
| **Phòng và giảng viên** | | | |
| ROOM_CLASH | Hai buổi học, buổi thi hoặc lượt đặt phòng cùng phòng, chồng giờ | Chặn | – |
| ROOM_TOO_SMALL | Số chỗ của phòng ít hơn sĩ số tối đa; các lớp học chung hoặc thi chung thì cộng lại | Chặn | – |
| ROOM_KIND | Buổi thí nghiệm xếp ở phòng không phải phòng thí nghiệm | Chặn | – |
| ROOM_OUT_OF_SERVICE | Phòng đã báo tạm ngừng sử dụng mà lớp vẫn có lịch ở đó | Cảnh báo | – |
| LECTURER_CLASH | Một giảng viên có hai buổi chồng giờ; dạy chung nhiều lớp của cùng học phần ở một phòng không tính là trùng | Chặn | – |
| LECTURER_OUTSIDE_DEPARTMENT | Giảng viên hoặc người phân công không thuộc bộ môn của học phần | Chặn | Điều 8.3 |
| SECTION_UNASSIGNED | Lớp chưa được phân công giảng viên; cảnh báo khi công bố, chặn khi chốt học kỳ | Cảnh báo | Điều 8.3; Sổ tay tr. 26 |
| **Đăng ký học phần** | | | |
| ROUND_CLOSED | Không có đợt đăng ký loại tương ứng đang mở; đợt nguyện vọng chỉ nhận lớp mở theo nguyện vọng | Chặn | Điều 7.1; Sổ tay tr. 27 |
| SECTION_NOT_OFFERED | Lớp không mở cho chương trình hoặc lớp hành chính của sinh viên | Chặn | – |
| SECTION_FULL | Lớp đã đủ sĩ số tối đa | Chặn | – |
| TUITION_HOLD | Phòng Quản lý đào tạo đang dừng đăng ký học tập của sinh viên trong học kỳ vì nộp học phí muộn | Chặn | Điều 19.4 |
| STUDENT_CLASH | Lớp định đăng ký chồng giờ với lớp đã đăng ký | Chặn | – |
| DUPLICATE_COURSE | Đã đăng ký một lớp khác của cùng học phần trong học kỳ | Chặn | Điều 7.2 |
| CREDITS_ABOVE_MAX | Tổng tín chỉ vượt 3/2 khối lượng trung bình một học kỳ của chương trình | Chặn | Điều 7.3b |
| CREDITS_BELOW_MIN | Tổng tín chỉ thấp hơn 2/3 khối lượng trung bình; cảnh báo khi đang đăng ký, vào danh sách khi đóng đợt | Cảnh báo | Điều 7.3a |
| NOT_REGISTERED | Sinh viên không đăng ký học phần nào khi đóng đợt | Liệt kê | Điều 19.5 |
| PREREQUISITE_MISSING | Chưa học và đạt học phần tiên quyết | Chặn | Điều 3.2b |
| PREREQUISITE_PENDING | Đã học học phần tiên quyết nhưng điểm chưa công bố | Cảnh báo | Điều 3.2b |
| PRIOR_MISSING | Chưa học học phần học trước (không cần đạt) | Chặn | Điều 3.2b |
| COREQUISITE_MISSING | Chưa đăng ký học phần song hành trong cùng học kỳ | Chặn | Điều 3.2b |
| COREQUISITE_DROP | Hủy một học phần mà học phần song hành của nó vẫn còn đăng ký, ở lần học đầu | Chặn | Điều 3.2b |
| **Lịch thi** | | | |
| FINAL_OUTSIDE_EXAM_WEEKS | Buổi thi cuối kỳ nằm ngoài các tuần thi | Chặn | Điều 6.2 |
| MIDTERM_OUTSIDE_TERM | Buổi thi giữa kỳ nằm ngoài học kỳ | Chặn | Điều 6.2 |
| EXAM_STUDENT_CLASH | Một sinh viên có hai buổi thi chồng giờ | Chặn | – |
| EXAM_SEATS | Tổng số chỗ của các phòng thi ít hơn số sinh viên dự thi | Chặn | – |
| EXAM_CLASS_CLASH | Buổi thi trùng giờ một buổi học của chính các sinh viên đó; với đề nghị dạy bù thì chặn | Cảnh báo | – |
| **Dữ liệu đã phát sinh và danh mục** | | | |
| CLASS_GRADED | Bảng điểm của lớp đã gửi duyệt hoặc công bố, nên không hủy lớp hay thêm sinh viên được | Chặn | – |
| CLASS_RECORDED | Thay đổi làm mất hoặc làm lệch các buổi đã điểm danh, các điểm đã nhập | Cảnh báo | – |
| CLASS_UNKNOWN | Mã lớp hành chính không có sinh viên nào | Cảnh báo | – |
| DEPARTMENT_NAME_TAKEN | Đã có bộ môn mang tên này | Cảnh báo | – |
| PROGRAM_UNKNOWN | Mã ngành của tệp chương trình chưa có sinh viên hay chương trình nào | Cảnh báo | – |
| CURRICULUM_IN_USE | Xóa một chương trình đang có sinh viên theo học | Cảnh báo | – |

Một số quy tắc đổi mức theo tình huống, như đã ghi trong cột nội dung. Mức trong bảng là mức mặc định khai báo ở mã nguồn.

# PHỤ LỤC H. MA TRẬN PHÂN QUYỀN VÀ TÍNH NĂNG ĐANG BẬT

## H.1 Ma trận phân quyền đầy đủ

@tbl:uam-full là toàn bộ 68 quyền trong `domain/access_matrix.py`, bảng quyền gốc của hệ thống. Máy chủ kiểm quyền theo bảng này, hoặc theo tập vai trò được kiểm thử giữ khớp với bảng. Tên cột và ký hiệu giống @tbl:uam ở mục 3.5: **✔** toàn bộ; **M** của mình; **L** lớp hoặc bộ môn mình; **Y** có điều kiện; **K** chỉ của người khác, không tự duyệt; **–** không có quyền. Cột BM ghi phần quyền thêm của trưởng bộ môn so với giảng viên.

Bảng: Ma trận phân quyền đầy đủ, 68 quyền {#tbl:uam-full widths=30,6.5,6.5,6.5,6.5,8,6.5,8.5,8.5,10.5}

| Quyền | SV | GV | BM | ĐT | BGH | CB | CTV | QTT | QTHT |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| **Trợ lý học vụ** | | | | | | | | | |
| Hỏi trợ lý (`chat.ask`) | M | M | – | M | M | M | M | M | M |
| Báo câu trả lời thiếu thông tin (`chat.gap_report`) | M | M | – | M | M | M | M | M | M |
| **Thủ tục một cửa** | | | | | | | | | |
| Gửi yêu cầu thủ tục, theo dõi, nhắc, hủy, mở lại (`service.submit`) | M | – | – | – | – | – | – | – | – |
| Hàng đợi, nhận xử lý, trả lời, chuyển đơn vị, ghi chú, mẫu trả lời (`service.handle`) | – | – | – | – | – | ✔ | – | – | ✔ |
| Tóm tắt hồ sơ bằng AI cho người xử lý (`service.case_brief`) | – | – | – | – | – | ✔ | – | ✔ | ✔ |
| **Lịch** | | | | | | | | | |
| Xem lịch học, lịch dạy, lịch thi; xuất ICS (`schedule.view`) | M | M | – | – | – | – | – | – | – |
| Thêm, sửa, xóa sự kiện cá nhân (`schedule.personal_event`) | M | M | – | – | – | – | – | – | – |
| **Phòng** | | | | | | | | | |
| Xem danh sách phòng và lịch trống (`room.view`) | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Đặt phòng tự học, phòng họp nhóm (xác nhận ngay) (`room.book_self_service`) | M | M | – | – | – | M | – | – | M |
| Yêu cầu giảng đường, phòng thí nghiệm, xưởng, hội trường (`room.request_teaching`) | – | Y | – | – | – | Y | – | – | Y |
| Duyệt hoặc từ chối yêu cầu phòng (`room.approve`) | – | – | – | – | – | K | – | – | K |
| Hủy lượt đặt hoặc yêu cầu phòng (`room.cancel`) | M | M | – | – | – | ✔ | – | – | ✔ |
| Báo phòng bảo trì, mở lại phòng (`room.maintain`) | – | – | – | – | – | ✔ | – | – | ✔ |
| **Học liệu** | | | | | | | | | |
| Tạo học kỳ, học phần, lớp học phần; xếp giảng viên và sinh viên vào lớp (`learning.catalog`) | – | – | – | ✔ | – | – | – | – | ✔ |
| Tạo buổi học, tải và công bố học liệu, gắn học liệu vào buổi, trả lời câu hỏi lớp (`learning.teach`) | – | L | – | – | – | – | – | – | – |
| Đọc học liệu đã công bố, ghi chú, đánh dấu, hỏi trong lớp (`learning.read`) | L | L | – | – | – | – | – | – | – |
| Thẻ ý chính và luyện tập (`learning.idea_cards`) | L | – | – | – | – | – | – | – | – |
| Hỏi trợ giảng AI trên bài giảng (trích dẫn trang, kiểm chứng nguồn) (`learning.study_assistant`) | L | L | – | – | – | – | – | – | – |
| Bật, tắt trợ giảng AI cho học liệu; xem trang sinh viên hay hỏi (`learning.study_assistant_manage`) | – | L | – | – | – | – | – | – | – |
| **Đào tạo** | | | | | | | | | |
| Soạn, trình kế hoạch năm học (`training.year_plan`) | – | – | – | ✔ | – | – | – | – | ✔ |
| Duyệt hoặc trả lại kế hoạch năm học; quyết định học kỳ phụ, lịch đặc thù (`training.year_approve`) | – | – | – | – | K | – | – | – | K |
| Học phần, bộ môn, chương trình đào tạo; nhập kế hoạch giảng dạy (`training.catalog`) | – | – | – | ✔ | – | – | – | – | ✔ |
| Mở lớp, xếp lịch, lịch thi, công bố; mở và đóng đợt, chốt, điều chỉnh; ghi danh theo lớp; xử lý rút bớt, nguyện vọng (`training.schedule`) | – | – | – | ✔ | – | – | – | – | ✔ |
| Phân công giảng viên cho lớp học phần (`training.assign`) | – | – | L | ✔ | – | – | – | – | ✔ |
| Xem kế hoạch học kỳ và thời khóa biểu đã công bố (`training.view_plan`) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Đăng ký học phần, hủy trong đợt, gửi rút bớt, gửi nguyện vọng (`registration.enrol`) | M | – | – | – | – | – | – | – | – |
| Xin nghỉ dạy một buổi và đề xuất buổi dạy bù (`teaching.request`) | – | L | – | – | – | – | – | – | – |
| **Lớp học** | | | | | | | | | |
| Xem lớp học phần và danh sách lớp (`classes.view`) | M | L | L | ✔ | – | – | – | – | – |
| Xuất danh sách lớp ra tệp (`classes.export`) | – | L | L | ✔ | – | – | – | – | – |
| Xem điểm danh và tỉ lệ vắng (`attendance.view`) | M | L | L | ✔ | – | – | – | – | – |
| Ghi và sửa điểm danh lớp mình dạy (`attendance.record`) | – | L | – | – | – | – | – | – | – |
| Sửa điểm danh sau khi bảng điểm đã gửi duyệt (`attendance.correct`) | – | – | – | ✔ | – | – | – | – | – |
| Gửi và hủy đơn xin nghỉ buổi học (`leave.request`) | M | – | – | – | – | – | – | – | – |
| Duyệt hoặc từ chối đơn xin nghỉ của lớp mình dạy (`leave.decide`) | – | L | – | – | – | – | – | – | – |
| Giao bài tập, chấm, trả bài của lớp mình dạy (`assignments.manage`) | – | L | – | – | – | – | – | – | – |
| Xem đề, nộp bài tập, xem điểm bài đã trả (`assignments.submit`) | M | – | – | – | – | – | – | – | – |
| **Điểm** | | | | | | | | | |
| Đặt cơ cấu điểm của học phần trong học kỳ (`grades.scheme`) | – | – | L | ✔ | – | – | – | – | – |
| Nhập điểm, gửi duyệt, đề nghị sửa điểm của lớp mình dạy (`grades.enter`) | – | L | – | – | – | – | – | – | – |
| Duyệt hoặc trả lại bảng điểm và đề nghị sửa điểm, phân công người chấm phúc khảo của bộ môn mình (`grades.approve`) | – | – | K | – | – | – | – | – | – |
| Công bố điểm, áp dụng sửa điểm, đặt hạn nhập điểm (`grades.publish`) | – | – | – | ✔ | – | – | – | – | – |
| Xem bảng điểm của mình (`grades.view_own`) | M | – | – | – | – | – | – | – | – |
| **Hồ sơ sinh viên** | | | | | | | | | |
| Tra hồ sơ một sinh viên (`student_record.view`) | – | – | – | ✔ | – | Y | – | – | – |
| **Cố vấn học tập** | | | | | | | | | |
| Xem tình hình học tập của lớp hành chính và hồ sơ học tập từng sinh viên (`advising.view`) | – | L | – | ✔ | – | – | – | – | – |
| Phân công và thôi phân công cố vấn học tập (`advising.assign`) | – | – | – | ✔ | – | – | – | – | – |
| **Thi** | | | | | | | | | |
| Chia phòng, đánh số báo danh, phân công giám thị, công bố danh sách dự thi (`exams.arrange`) | – | – | – | ✔ | – | – | – | – | – |
| Xem danh sách phòng mình coi thi, ghi người vắng thi (`exams.invigilate`) | – | L | – | – | – | – | – | – | – |
| Xem số báo danh và phòng thi của mình (`exams.view_own`) | M | – | – | – | – | – | – | – | – |
| Gửi và hủy đơn xin hoãn thi (`exams.defer_request`) | M | – | – | – | – | – | – | – | – |
| Cho hoặc không cho hoãn thi (`exams.defer_decide`) | – | – | – | ✔ | – | – | – | – | – |
| **Tình hình tuần** | | | | | | | | | |
| Xem số liệu tổng hợp về dạy, học, thi, điểm và hồ sơ (không có tên sinh viên) (`overview.view`) | – | – | – | ✔ | ✔ | – | – | – | – |
| **Tài khoản** | | | | | | | | | |
| Xem thông tin cá nhân, sửa liên hệ, xem và đóng phiên đăng nhập (`account.profile`) | M | M | – | M | M | M | M | M | M |
| Tự đổi mật khẩu (`account.password`) | M | M | – | M | M | M | M | – | – |
| Bật, đổi, tắt xác thực hai bước của mình (`account.second_step`) | M | M | – | M | M | M | M | M | M |
| Tạo, sửa tài khoản, cấp mật khẩu tạm, gỡ xác thực hai bước khi mất điện thoại (`account.manage`) | – | – | – | – | – | – | – | – | ✔ |
| **Thông báo** | | | | | | | | | |
| Đọc thông báo gửi tới mình (`announcement.read`) | M | M | – | M | M | M | M | M | M |
| Soạn và gửi thông báo (có xem trước, xác nhận) (`announcement.compose`) | – | M | – | – | – | M | – | ✔ | ✔ |
| Duyệt thông báo cần người thứ hai duyệt (gửi diện rộng, khẩn) (`announcement.approve`) | – | – | – | – | – | K | – | K | K |
| Phân công người trực được gửi ngay thông báo khẩn (`announcement.duty`) | – | – | – | – | – | – | – | ✔ | ✔ |
| **Tri thức** | | | | | | | | | |
| Thêm tài liệu nguồn cho trợ lý (`knowledge.add_document`) | – | – | – | – | – | – | Y | ✔ | ✔ |
| Duyệt, công bố, gỡ tài liệu nguồn; quản lý nguồn thu thập (`knowledge.publish`) | – | – | – | – | – | – | – | K | K |
| Soạn luật chính sách (bản nháp) (`policy.author`) | – | – | – | – | – | – | M | ✔ | ✔ |
| Duyệt luật chính sách (`policy.review`) | – | – | – | – | – | – | – | K | K |
| **Quy chế** | | | | | | | | | |
| Kiểm tra điều kiện theo quy chế (nhập số liệu, xem điều khoản căn cứ) (`policy.simulate`) | M | M | – | – | – | M | – | M | M |
| **Dữ liệu cá nhân** | | | | | | | | | |
| Xem thông báo quyền riêng tư, đồng ý, yêu cầu tải hoặc xóa dữ liệu của mình (`privacy.own_data`) | M | M | – | M | M | M | M | M | M |
| Xử lý yêu cầu nhận, sửa hoặc xóa dữ liệu cá nhân (`privacy.process`) | – | – | – | – | – | – | – | – | K |
| **Quản trị** | | | | | | | | | |
| Bật, tắt tính năng (`admin.features`) | – | – | – | – | – | – | – | ✔ | ✔ |
| Tổng quan vận hành, nhật ký kiểm toán, khóa tài khoản (`admin.overview`) | – | – | – | – | – | – | – | ✔ | ✔ |
| Xóa mềm và khôi phục bản ghi nghiệp vụ (`admin.records`) | – | – | – | – | – | – | – | – | ✔ |

Có 33 quyền kèm điều kiện hoặc ngoại lệ. @tbl:uam-notes chép lại phần ghi chú của các quyền này từ mã nguồn.

Bảng: Điều kiện và ngoại lệ của từng quyền {#tbl:uam-notes widths=30,70}

| Quyền | Điều kiện, ngoại lệ |
|---|---|
| `chat.ask` | Giảng viên và cán bộ đọc cùng nguồn viết cho sinh viên, để tư vấn đúng quy định sinh viên được áp dụng. Danh sách lịch sử hội thoại hiện chỉ có cho sinh viên; tài khoản khác hỏi được nhưng chưa xem lại hội thoại cũ. |
| `service.handle` | Cán bộ của Bộ phận Một cửa làm trên mọi hồ sơ. Cán bộ được gắn với một phòng chỉ thấy hồ sơ đang ở phòng đó và hồ sơ mình đang giữ. |
| `schedule.view` | Sinh viên thấy lịch lớp mình học; giảng viên thấy các buổi mình dạy. Cùng một nguồn lịch học kỳ. |
| `room.request_teaching` | Sinh viên không đặt được các loại phòng này; cần mượn thì nhờ giảng viên hoặc đơn vị gửi yêu cầu. |
| `room.cancel` | Cán bộ hủy lượt của người khác phải ghi lý do; người đặt được báo. |
| `room.maintain` | Phòng bảo trì không nhận lượt đặt mới. Người đã đặt và Phòng Quản lý đào tạo (khi phòng có lớp hoặc lịch thi) được báo; lượt đã đặt chỉ mất khi cán bộ hủy kèm lý do. |
| `learning.teach` | Chỉ giảng viên được xếp dạy lớp học phần đó. |
| `learning.study_assistant` | Chỉ học liệu giảng viên đã bật trợ giảng; lịch sử hỏi đáp nằm trên trình duyệt, máy chủ chỉ đếm số câu mỗi ngày. |
| `learning.study_assistant_manage` | Bật cần xác nhận việc gửi đoạn bài giảng tới nhà cung cấp mô hình; thống kê chỉ hiện trang có từ 3 sinh viên hỏi. |
| `training.year_approve` | Không tự duyệt kế hoạch mình trình khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt và nhật ký ghi rõ là tự duyệt. |
| `training.assign` | Trưởng bộ môn phân công trong bộ môn mình ("Lớp mình" ở đây là lớp học phần của bộ môn); Phòng Quản lý đào tạo phân công mọi lớp để phối hợp với chương trình kỹ sư, kiến trúc sư (Điều 8.3). |
| `classes.view` | Sinh viên thấy mã, họ tên, lớp hành chính của bạn cùng lớp và không gì khác. Trưởng bộ môn: lớp của bộ môn mình. |
| `attendance.record` | Sửa tự do trong 7 ngày sau buổi học; sau đó phải ghi lý do; đã gửi duyệt điểm thì chỉ Phòng Quản lý đào tạo sửa. |
| `attendance.correct` | Phòng Quản lý đào tạo sửa thay giảng viên cả trước khi gửi duyệt, lần nào cũng phải ghi lý do. |
| `grades.scheme` | Đã có điểm thì chỉ Phòng Quản lý đào tạo mở lại được cơ cấu, kèm lý do. |
| `grades.enter` | Đơn phúc khảo do giảng viên được phân công chấm lại, không phải người đã dạy, nhập hay gửi điểm của lớp. |
| `grades.approve` | Không duyệt bảng điểm lớp mình dạy: lớp đó đi thẳng tới Phòng Quản lý đào tạo. |
| `grades.publish` | Người công bố khác người duyệt; nếu cả hệ thống chỉ còn một chuyên viên thì được làm cả hai và nhật ký ghi rõ. |
| `student_record.view` | Cán bộ phòng ban chỉ mở được khi sinh viên đó đang có hồ sơ gửi tới các phòng ban (hoặc vừa được trả lời trong 30 ngày), và không thấy điểm. Mỗi lần mở đều ghi nhật ký. |
| `advising.view` | Giảng viên chỉ mở được lớp hành chính mình đang được phân công cố vấn (giáo viên chủ nhiệm); hết phân công thì hết quyền. Mỗi lần mở đều ghi nhật ký. |
| `exams.invigilate` | "Lớp mình" ở đây là phòng thi mình được phân công trong danh sách đã công bố. |
| `exams.defer_decide` | QĐ 1486 Điều 9.2: đơn gửi Phòng Quản lý đào tạo. |
| `teaching.request` | Phòng Quản lý đào tạo quyết định (khóa Mở lớp, xếp lịch). Luồng này là đề xuất, chưa có văn bản của trường trong tài liệu dự án. |
| `account.password` | Hai loại tài khoản quản trị đổi mật khẩu bằng tệp trên máy chủ, để luôn còn một đường vào. |
| `account.second_step` | Khi công tắc Bắt buộc xác thực hai bước bật, tài khoản quản trị, người duyệt và công bố điểm phải thiết lập trước khi dùng chức năng khác. |
| `announcement.compose` | Giảng viên, cán bộ quản lý thông báo của mình; quản trị quản lý mọi thông báo. |
| `announcement.approve` | Không tự duyệt thông báo của mình khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt và nhật ký ghi rõ là tự duyệt. Người đang trực gửi thông báo khẩn trước, người thứ hai xem lại sau và có thể thu hồi. |
| `announcement.duty` | Không tự phân công cho mình; mỗi lần phân công có hạn và có nhật ký. |
| `knowledge.add_document` | Tài liệu của cộng tác viên phải được người thứ hai duyệt trước khi công bố. |
| `policy.review` | Không tự duyệt luật mình soạn hoặc sửa sau cùng khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt và nhật ký ghi rõ là tự duyệt. |
| `policy.simulate` | Sinh viên tự kiểm tra cho mình; giảng viên và cán bộ nhập số liệu của sinh viên đang tư vấn; quản trị kiểm tra luật đang chạy. Không lưu số liệu đã nhập. Cộng tác viên tri thức không cần chức năng này. |
| `privacy.process` | Không xử lý yêu cầu của chính mình khi còn một quản trị hệ thống khác. Hệ thống không tự xóa gì: người xử lý làm rồi trả lời người gửi. Quản trị tri thức không xem hồ sơ của sinh viên nên không có quyền này. |
| `admin.records` | Hồ sơ, lượt đặt phòng, phòng, thông báo, mẫu trả lời, học phần, buổi học, lịch thi. Nhật ký kiểm toán không xóa được; lịch cá nhân là dữ liệu riêng của từng người nên không nằm ở đây. Quản trị tri thức không xem hồ sơ của sinh viên nên không có quyền này. |

## H.2 Tính năng đang bật trên máy chủ

@tbl:switches liệt kê 102 công tắc tính năng khai báo trong `features/registry.py` và trạng thái trên máy chủ sau lần cài ngày 29/12/2026: 87 công tắc mở một tính năng đang dùng được; 15 công tắc còn lại đang tắt, chạy ngầm hoặc thuộc phần không lắp. "Không lắp" nghĩa là mã có trong kho nhưng bản đang chạy không có đường dẫn nào của phần đó, nên bật công tắc cũng không mở được gì (mục 5.2).

Bảng: Công tắc tính năng và trạng thái trên máy chủ, ngày 29/12/2026 {#tbl:switches widths=18,52,30}

| Nhóm | Đang dùng được | Tắt, chạy ngầm hoặc không lắp |
|---|---|---|
| Lõi, không tắt được | Đăng nhập và phiên; Kiểm tra sức khỏe; Quyền riêng tư; Trang bật, tắt tính năng; Trang Hôm nay, trang trợ giúp và trang khi mất mạng | – |
| Trợ lý học vụ | Trợ lý học vụ; Lịch sử hội thoại; Đánh giá câu trả lời; Báo thiếu thông tin; Phân loại câu hỏi song song; Trả lời môn tiên quyết, học kỳ từ chương trình đào tạo; Kết luận cho trường hợp của người hỏi, có kiểm; Biên nhận nguồn của câu trả lời; Hiện nguồn của câu trả lời; Ảnh trang văn bản gốc dưới câu trả lời; Trợ lý làm thủ tục cùng sinh viên; Hỏi bằng ảnh; Hỏi bằng giọng nói; Đọc câu trả lời thành tiếng | Bộ nhớ đệm câu trả lời; Gộp bước kiểm an toàn và chọn hướng trả lời (chạy ngầm, chỉ ghi nhật ký); Kiểm câu phủ định lần hai bằng mô hình tại máy chủ; Không kiểm lại nghĩa khi trích nguyên văn |
| Trợ lý cá nhân, nhắc việc | Nhắc lịch thi; Nhắc việc chủ động; Bản tin mỗi sáng | Cá nhân hóa trợ lý (không lắp); Bộ nhớ trợ lý (không lắp); Theo dõi việc (không lắp); Cấp quyền dữ liệu cho trợ lý (không lắp); Nhập dữ liệu cũ (không lắp); Đường cơ sở trợ lý (không lắp) |
| Hồ sơ thủ tục | Soạn thủ tục sinh viên; Hồ sơ của sinh viên; Hàng đợi hồ sơ của cán bộ | Quy trình hồ sơ cán bộ (không lắp) |
| Phòng, lịch | Đặt phòng; Lịch học và lịch cá nhân; Tải lịch ra tệp ICS | – |
| Thông báo | Thông báo của tôi; Thông báo trên máy (Web Push); Soạn và gửi thông báo chính thức; Xem thông báo chính thức; Đưa thông báo vào nguồn của trợ lý; Gửi toàn trường cần người thứ hai duyệt; Trợ lý tra thông báo | – |
| Học liệu và trợ giảng | Học liệu; Tải lên và OCR học liệu; Văn bản dễ tiếp cận; Phiếu ra lớp; Nhắc phiếu ra lớp; Phiếu ý tưởng; Ôn tập; Thảo luận; Phản hồi theo trang; Trình chiếu; Lời giải chung và giải thích trang bằng AI; Trợ giảng AI trên bài giảng; Gia sư hỏi gợi mở; Mức nắm vững của lớp | – |
| Kho tri thức | Nguồn tài liệu; Thêm tài liệu; Đính chính tài liệu; Phiên bản văn bản; Nguồn tự động; Tự động phát hành; Lịch cập nhật tài liệu; Hiệu lực của nguồn; Chất lượng câu trả lời; Thử tìm kiếm khi đổi bản phát hành | Đồ thị quy chế (không lắp) |
| Quy chế thành luật | Đồ thị quy chế trên chỉ mục mới; Luật từ quy chế; Kiểm tra điều kiện; Quy chế thay đổi; Phát hiện mâu thuẫn quy chế; Soạn thông báo khi quy chế đổi; Báo người đã hỏi khi quy chế đổi | – |
| Đào tạo và đăng ký | Phòng Quản lý đào tạo: kế hoạch năm học, thời khóa biểu, phân công; Đăng ký học phần của sinh viên; Nghỉ dạy, dạy bù | – |
| Lớp học, điểm, thi | Lớp của tôi: lớp dạy, lớp học và danh sách lớp; Điểm danh, tỉ lệ vắng và đơn xin nghỉ buổi học; Bảng điểm: nhập, duyệt, công bố; Kết quả học tập của sinh viên; Tra hồ sơ sinh viên cho cán bộ; Chương trình đào tạo của tôi, tiến độ, điều kiện cảnh báo học tập; Cố vấn học tập theo lớp hành chính; Bài tập: giao, nộp, chấm, trả; Danh sách dự thi: phòng, số báo danh, giám thị, vắng thi; Đơn xin hoãn thi; Phúc khảo tới giảng viên và Phòng Quản lý đào tạo | – |
| Tài khoản, giao diện | Ứng dụng web cài được (PWA); Thông tin cá nhân, đổi mật khẩu, phiên đăng nhập; Tạo, sửa tài khoản và cấp mật khẩu tạm | Đăng nhập tài khoản trường (không lắp); Giao diện tiếng Anh; Bắt buộc xác thực hai bước |
| Vận hành | Tổng quan vận hành; Tình trạng máy chủ; Cảnh báo vận hành; Tình hình tuần cho Ban giám hiệu | – |

# PHỤ LỤC I. TỪ ĐIỂN DỮ LIỆU

Phụ lục này mô tả các bảng dữ liệu của hệ thống ở phiên bản mã được báo cáo. Phần SQLite gồm 130 bảng trong 13 tệp, đọc từ lược đồ của bản sao chạy tại máy; phần PostgreSQL gồm 112 bảng, đọc từ các tệp di chuyển lược đồ và mã khởi tạo bảng (`docs/thesis/notes/schema-20261229.json`). Tên cột in đậm là khóa chính của bảng SQLite. Thời gian lưu theo UTC. Cột kiểu chuỗi có ghi chú JSON giữ danh sách hoặc cấu trúc nhỏ không cần truy vấn riêng.

## I.1 Kho nghiệp vụ campus-ops (SQLite)

Tệp `campus-ops` có 87 bảng, chia theo sáu nhóm: hồ sơ thủ tục (@tbl:dd-service), phòng, lịch và nhắc việc (@tbl:dd-rooms), thông báo (@tbl:dd-notices), tài khoản và nhật ký (@tbl:dd-accounts), đào tạo (@tbl:dd-training), lớp học và điểm (@tbl:dd-records). Các bảng có tiền tố `trn_`, `rec_`, `acc_` còn có các cột chung: thời điểm tạo `created_at`, thời điểm sửa `updated_at`, số phiên bản dòng `revision` để phát hiện hai người cùng sửa, nguồn dữ liệu `source`; riêng nhóm `trn_` có thêm `deleted_at` để xóa mềm. Các cột chung này không lặp lại trong bảng.

Bảng: Nhóm hồ sơ thủ tục {#tbl:dd-service widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| ops_tickets | Hồ sơ thủ tục: loại, nội dung, trạng thái, đơn vị và người đang xử lý, đồng hồ hạn xử lý | **id**, code, owner_subject_id, owner_display, owner_code, service_kind, title, summary, fields, status, priority, assignee_subject_id, assignee_display, created_at, updated_at, due_at, idempotency_key, paused_at, paused_seconds, resolved_at, unit, deleted_at |
| ops_ticket_events | Dòng thời gian của hồ sơ: trả lời, chuyển trạng thái, ghi chú nội bộ | **id**, ticket_id, actor_subject_id, actor_role, actor_display, kind, body, visibility, created_at, client_key |
| ops_ticket_attachments | Tệp đính kèm và kết quả quét mã độc | **id**, ticket_id, uploader_subject_id, uploader_role, uploader_display, filename, media_type, byte_size, sha256, storage_key, scan, created_at |
| ops_ticket_ratings | Đánh giá của sinh viên sau khi hồ sơ được giải quyết | **ticket_id**, owner_subject_id, score, comment, created_at |
| ops_reply_templates | Mẫu trả lời dùng chung của cán bộ | **id**, title, body, created_by, created_by_display, created_at, updated_at, archived_at |
| proc_runs | Một lần làm thủ tục theo từng bước: giá trị đã điền và nguồn của từng giá trị | **id**, owner_subject_id, procedure_id, procedure_version, state, fields, field_origin, blocked, ticket_id, row_version, created_at, updated_at, expires_at |
| proc_previews | Bản xem trước của một lần làm thủ tục, dùng một lần | **id**, run_id, owner, payload_hash, row_version, expires_at, used_at |

Bảng: Nhóm phòng, lịch và nhắc việc {#tbl:dd-rooms widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| ops_rooms | Danh mục phòng: tòa nhà, tầng, sức chứa, loại, tình trạng sử dụng | **id**, code, name, building, floor, capacity, kind, features, status, source, deleted_at |
| ops_room_bookings | Lượt đặt và yêu cầu mượn phòng, kèm quyết định duyệt | **id**, code, room_id, owner_subject_id, owner_display, starts_at, ends_at, purpose, attendees, status, idempotency_key, created_at, cancelled_at, cancel_reason, decided_by, decided_by_display, decided_at, decision_note, deleted_at |
| ops_booking_previews | Bản xem trước của một lượt đặt phòng, dùng một lần | **id**, owner_subject_id, payload, payload_hash, expires_at, used_at |
| ops_schedule | Lịch của từng người: buổi học, buổi dạy, buổi thi, sự kiện cá nhân | **id**, owner_key, kind, course_code, course_name, starts_at, ends_at, location, instructor, note, source, created_at, updated_at, deleted_at, section_id, meeting_key, exam_id, materialized_key |
| ops_notifications | Thông báo hệ thống gửi cho từng người và thời điểm đã đọc | **id**, recipient_subject_id, kind, title, body, link, created_at, read_at |
| ops_reminder_prefs | Loại nhắc việc mà người dùng bật hoặc tắt | **subject_id**, **kind**, enabled, updated_at |
| ops_reminders_sent | Các lời nhắc đã gửi, để không gửi lại | **key**, sent_at |
| nudge_states | Trạng thái của từng việc cần nhắc: đang hoãn, đã bỏ qua | **subject_id**, **item_key**, state, until, updated_at |
| nudge_daily | Số lời nhắc đã gửi cho mỗi người trong ngày | **subject_id**, **day**, sent |
| ops_push_subscriptions | Thiết bị đã đăng ký nhận thông báo đẩy | **endpoint_hash**, subject_id, endpoint, p256dh, auth, created_at, last_success_at, failures |
| ops_push_outbox | Hàng chờ gửi thông báo đẩy | **id**, subject_id, title, link, created_at, sent_at, attempts |

Bảng: Nhóm thông báo {#tbl:dd-notices widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| ann_announcements | Thông báo do cán bộ, giảng viên soạn: nội dung, đối tượng nhận, thời gian đăng, trạng thái | **id**, code, title, body, category, priority, issuer_unit, author_subject_id, audience, audience_hash, publish_at, expires_at, requires_ack, ack_deadline, source_ref, links, status, revision, knowledge_version_id, injection_flagged, publish_cursor, created_at, updated_at, published_at, withdrawn_at, withdrawn_reason, deleted_at, row_version, edited_by, submitted_by |
| ann_revisions | Các phiên bản nội dung của một thông báo đã gửi | **announcement_id**, **revision**, title, body, links, expires_at, ack_deadline, change_note, material, actor_subject_id, at |
| ann_pending_revisions | Bản sửa đang chờ người thứ hai duyệt | **id**, announcement_id, author_subject_id, payload, status, submitted_at, decided_at, decided_by |
| ann_deliveries | Mỗi dòng là một người nhận của một thông báo: đã giao, đã đọc, đã xác nhận phiên bản nào | **announcement_id**, **recipient_subject_id**, faculty_code, cohort, role, delivered_at, read_at, read_revision, acked_at, acked_revision, added_by |
| ann_approvals | Quyết định duyệt hoặc trả lại thông báo | **id**, announcement_id, approver_subject_id, verdict, note, at |
| ann_previews | Bản xem trước trước khi gửi, sửa hoặc thu hồi | **id**, actor_subject_id, action, announcement_id, payload, payload_hash, row_version, expires_at, used_at |
| ann_idempotency | Kết quả của thao tác đã làm theo khóa chống trùng | **actor_subject_id**, **key**, result, at, request |
| ann_duty | Người trực được gửi ngay thông báo khẩn: từ ngày, đến ngày, ai phân công, ai gỡ | **id**, subject_id, starts_on, ends_on, added_by, added_at, removed_by, removed_at |
| ann_first_sends | Thông báo khẩn đã gửi trước khi có người thứ hai: ai gửi, lý do, người xem lại và kết luận | **announcement_id**, sent_by, reason, sent_at, verdict, reviewed_by, reviewed_at, note |
| ann_requests | Nội dung yêu cầu của mỗi khóa chống trùng, để phát hiện khóa bị dùng cho nội dung khác | **actor_subject_id**, **key**, request |

Bảng: Nhóm tài khoản, dữ liệu cá nhân và nhật ký {#tbl:dd-accounts widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| acc_people | Người dùng: tên đăng nhập, vai trò, mã sinh viên hoặc mã cán bộ, lớp, chương trình, bộ môn | **id**, origin, username, role, display_name, student_code, staff_code, class_code, program_code, cohort, department_code, heads_department, service_unit |
| acc_credentials | Mật khẩu đã băm bằng scrypt kèm muối riêng, hạn của mật khẩu tạm, mốc vô hiệu các phiên cũ | **id**, salt, password_hash, must_change, temp_expires_at, changed_at, changed_by, sessions_valid_from, at_version |
| acc_sessions | Phiên đăng nhập đang mở: giá trị băm của mã phiên, thiết bị, địa chỉ mạng rút gọn | **id**, token_hash, subject_id, expires_at, device, network, revoked_at |
| acc_second_step | Xác thực hai bước: khóa đã mã hóa, giá trị băm của các mã dự phòng, số thứ tự của mã dùng gần nhất, số lần nhập sai | **id**, username, secret, confirmed_at, last_period, recovery, pending, pending_at, wrong, wrong_from, at_version |
| acc_profiles | Thông tin liên hệ do người dùng tự khai | **id**, birth_date, personal_email, phone, address, emergency_name, emergency_phone, emergency_relation |
| acc_previews | Bản xem trước của thao tác quản lý tài khoản | **id**, actor, session_id, action, payload, payload_hash, expect, expires_at, used_at, idempotency_key, result, created_at |
| acc_stamp | Số phiên bản của danh bạ, để các tiến trình biết khi nào phải đọc lại | **id**, version |
| ops_account_locks | Tài khoản đang bị khóa và lý do | **subject_id**, locked_at, locked_by, reason |
| ops_privacy_requests | Yêu cầu nhận bản sao, sửa hoặc xóa dữ liệu cá nhân và kết quả xử lý | **id**, requester_subject_id, request_type, correction_summary, requester_note, status, handler_subject_id, answer, received_at, updated_at, closed_at, row_version |
| ops_audit | Nhật ký kiểm toán: ai làm gì, trên đối tượng nào, lúc nào | **id**, at, actor, action, resource, detail |
| ops_layout_history | Các lần nâng phiên bản lược đồ: phân hệ, số phiên bản, thời điểm | **part**, **version**, change, at |
| ops_meta | Phiên bản lược đồ và dấu mốc các lần chuyển đổi dữ liệu | **key**, value |

Bảng: Nhóm đào tạo {#tbl:dd-training widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| trn_years | Năm học, trạng thái trình duyệt và quyết định của Ban giám hiệu | **id**, code, name, starts_on, week1_monday, status, submitted_by, submitted_at, decided_by, decided_at, decision_note, amends_id |
| trn_terms | Học kỳ: ngày bắt đầu, số tuần học, số tuần thi, bộ tiết học, trạng thái công bố và chốt | **id**, year_id, code, name, kind, starts_on, teaching_weeks, exam_weeks, period_set, status, published_at, finalized_at, day_notes |
| trn_rounds | Các đợt đăng ký học phần, lấy nguyện vọng, rút bớt | **id**, term_id, kind, planned_from, planned_to, opened_at, closed_at, notice |
| trn_decisions | Quyết định của Hiệu trưởng về học kỳ phụ hoặc lịch học đặc thù | **id**, term_id, section_id, kind, decided_by, decided_at, note |
| trn_period_sets | Giờ bắt đầu và kết thúc của từng tiết | **id**, code, no, starts, ends, note |
| trn_departments | Bộ môn và khoa quản lý | **id**, code, name, faculty_code, simulated |
| trn_courses | Học phần: số tín chỉ, bộ môn, số giờ, loại phòng cần dùng | **id**, code, name, credits, department_code, counts_toward_credits, hours, room_kind, special |
| trn_curricula | Chương trình đào tạo theo ngành và khóa | **id**, program_code, cohort, name, degree, semesters, total_credits, simulated, source_catalog_id, source_sha256 |
| trn_curriculum_items | Học phần trong chương trình: học kỳ dự kiến, tiên quyết, học trước, song hành | **id**, curriculum_id, semester_no, course_code, credits, required, prerequisites, priors, corequisites, source_page |
| trn_sections | Lớp học phần: sĩ số tối đa, hình thức học, giảng viên, trạng thái | **id**, term_id, course_id, section_code, capacity, delivery, concentrated, target_classes, lecturer_subject_id, lecturer_name, status, from_wishes, learning_offering_id |
| trn_meetings | Buổi học hằng tuần của lớp: thứ, tiết, phòng, các tuần học, thay đổi theo tuần | **id**, section_id, code, weekday, period_from, period_to, room_code, weeks, kind, changes |
| trn_makeups | Buổi học bù | **id**, meeting_id, week, to_week, weekday, period_from, period_to, room_code, reason |
| trn_exams | Buổi thi giữa kỳ, cuối kỳ và các phòng thi | **id**, section_id, kind, starts_at, ends_at, rooms, note |
| trn_enrolments | Đăng ký học phần của sinh viên và trạng thái | **id**, section_id, term_id, course_code, student_code, subject_id, enrol_source, status |
| trn_wishes | Nguyện vọng mở lớp của sinh viên | **id**, term_id, course_code, student_code, status, subject_id |
| trn_withdrawals | Yêu cầu rút bớt học phần và quyết định | **id**, enrolment_id, reason, status, decided_by, decided_at, note |
| trn_teaching_requests | Đề nghị nghỉ dạy kèm buổi dạy bù và quyết định | **id**, section_id, meeting_id, week, lecturer_subject_id, reason, makeup, status, decided_by, decided_at, note |
| trn_waitlist | Hàng chờ chỗ của lớp đã đủ sĩ số: thứ tự vào hàng và kết quả (đang chờ, được xếp, bị bỏ qua, tự rời, đóng đợt) | **id**, term_id, section_id, course_code, student_code, subject_id, status, note |
| trn_holds | Sinh viên đang bị dừng đăng ký học tập trong một học kỳ, lý do và người ghi | **id**, term_id, student_code, note, set_by |
| trn_previews | Bản xem trước của thao tác đào tạo, các quy tắc bị vi phạm và kết quả sau khi xác nhận | **id**, actor, session_id, action, payload_hash, findings, expires_at, used_at, payload, expect, idempotency_key, result |
| trn_outbox | Hàng chờ các việc phải làm sau khi công bố: dựng lịch cá nhân, đồng bộ lớp học liệu, gửi thông báo | **id**, kind, key, payload, attempts, next_at, done_at, last_error |
| trn_learning_links | Đối chiếu học kỳ, học phần, lớp của phân hệ đào tạo với bản ghi tương ứng ở kho học liệu | **id**, kind, key, learning_id, fingerprint |
| trn_timetable_stamp | Dấu phiên bản của thời khóa biểu, đổi mỗi khi dữ liệu lịch thay đổi để bỏ bộ nhớ đệm | **only**, stamp |

Bảng: Nhóm lớp học, điểm, bài tập và thi {#tbl:dd-records widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| rec_attendance_sheets | Bảng điểm danh của một buổi học | **id**, section_id, meeting_key, week, held_at, minutes, taken_by |
| rec_attendance_marks | Tình trạng của từng sinh viên trong buổi: có mặt, muộn, vắng có phép, vắng không phép | **id**, sheet_id, enrolment_id, student_code, state, minutes_missed, note, leave_id |
| rec_attendance_changes | Lịch sử sửa điểm danh: giá trị trước, sau và lý do | **id**, mark_id, before, after, reason, actor, at |
| rec_leave_requests | Đơn xin nghỉ học và quyết định của giảng viên | **id**, section_id, enrolment_id, student_code, subject_id, meeting_keys, reason, status, decided_by, decided_at, note |
| rec_grade_schemes | Cơ cấu điểm của học phần trong một học kỳ | **id**, course_code, term_id, grading, components, set_by |
| rec_grade_sheets | Bảng điểm của lớp và bước hiện tại: nhập, gửi duyệt, duyệt, công bố, trả lại | **id**, section_id, status, scheme, shared_at, submitted_by, submitted_at, approved_by, approved_at, published_by, published_at, note |
| rec_scores | Điểm thành phần, lưu số nguyên theo phần mười điểm | **id**, sheet_id, enrolment_id, component_key, score_x10, entered_by |
| rec_standings | Tình trạng đặc biệt của sinh viên trong bảng điểm: vắng thi, hoãn thi, điểm F do vắng quá mức | **id**, sheet_id, enrolment_id, standing, waiver, set_by |
| rec_results | Kết quả học phần đã công bố; mỗi lần sửa thêm một phiên bản, không ghi đè | **id**, sheet_id, enrolment_id, student_code, term_id, course_code, credits, version, marks, standing, score_x10, letter, published_at, published_by, superseded_by |
| rec_grade_changes | Đề nghị sửa điểm sau công bố, người đề nghị, người duyệt, người áp dụng | **id**, sheet_id, enrolment_id, student_code, before, after, reason, origin, ticket_code, status, proposed_by, approved_by, approved_at, applied_by, applied_at, note |
| rec_term_settings | Hạn nhập điểm của học kỳ | **term_id**, grades_due_on |
| rec_appeal_answers | Câu trả lời giữ nguyên điểm cho hồ sơ phúc khảo, chờ người thứ hai xác nhận | **id**, ticket_code, section_id, enrolment_id, student_code, result_version, reason, proposed_by, status, decided_by, decided_at, note |
| rec_appeal_examiners | Giảng viên được phân công chấm lại một đơn phúc khảo; đổi người thì giữ dòng cũ | **id**, ticket_code, section_id, enrolment_id, examiner_subject_id, assigned_by, reason, status |
| rec_advisors | Phân công cố vấn học tập theo lớp hành chính, có ngày bắt đầu và kết thúc | **id**, class_code, advisor_subject_id, contact, reason, assigned_by, starts_at, ended_at, ended_by |
| rec_assignments | Bài tập của lớp: hạn nộp, nộp trễ, số lần nộp, dạng bài nhận | **id**, section_id, title, instructions, component_key, weight, due_at, late_until, late_penalty_pct, max_attempts, accepts_text, accepts_files, status, opened_at, returned_at, set_by, note |
| rec_submissions | Từng lần nộp bài của sinh viên | **id**, assignment_id, enrolment_id, student_code, subject_id, attempt, body, submitted_at, late |
| rec_submission_files | Tệp nộp kèm và kết quả quét mã độc | **id**, assignment_id, submission_id, owner_subject_id, filename, media_type, byte_size, sha256, storage_key, scan |
| rec_assignment_marks | Điểm và nhận xét của bài tập | **id**, assignment_id, student_code, score_x10, feedback, attempt, marked_by, returned_at |
| rec_exam_lists | Danh sách dự thi của một buổi thi | **id**, exam_id, status, sort, prefix, seen, published_at, published_by, set_by |
| rec_exam_seats | Số báo danh, phòng thi, tình trạng dự thi của từng sinh viên | **id**, list_id, enrolment_id, student_code, candidate_no, room_code, presence, note, recorded_by, recorded_at |
| rec_exam_proctors | Giám thị của từng phòng thi | **id**, list_id, room_code, subject_id, duty |
| rec_exam_requests | Đơn xin hoãn thi và quyết định | **id**, exam_id, section_id, enrolment_id, student_code, subject_id, reason, status, decided_by, decided_at, note |
| rec_told | Các mức cảnh báo vắng học đã gửi, để mỗi mức chỉ báo một lần | **key**, at |
| rec_previews | Bản xem trước của thao tác về lớp học, điểm, bài tập, thi, cố vấn | **id**, actor, session_id, action, payload, payload_hash, expect, expires_at, used_at, idempotency_key, result, created_at |

## I.2 Các tệp SQLite khác

Ngoài `campus-ops`, hệ thống có 12 tệp SQLite nhỏ, mỗi tệp giữ một loại dữ liệu (@tbl:dd-small).

Bảng: Các tệp SQLite khác {#tbl:dd-small widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| **Hội thoại với trợ lý** (`conversations.sqlite3`) | | |
| conversation | Hội thoại của một người dùng; nội dung mô tả nằm trong một bản ghi JSON | **id**, owner, record |
| message | Tin nhắn theo thứ tự trong hội thoại, gồm câu trả lời và trích dẫn | **id**, conversation_id, sequence, record |
| conversation_turn | Biên nhận của từng lượt hỏi, để gửi lại không bị xử lý hai lần | **client_id**, conversation_id, owner, content_sha256, receipt |
| conversation_schema | Phiên bản lược đồ | **version** |
| conversation_tenant | Đơn vị sở hữu tệp dữ liệu | **tenant** |
| **Biên nhận câu trả lời** (`answer-receipts.sqlite3`) | | |
| answer_receipts | Các nguồn, phép kiểm và bản phát hành đứng sau một câu trả lời, để xem lại sau này | **receipt_id**, owner_subject_id, conversation_id, message_id, release_id, binding_sha256, outcome_kind, statements_sha256, sources, checks, rejected_counts, created_at, expires_at |
| answer_receipt_notices | Người hỏi đã được báo khi nguồn của câu trả lời cũ thay đổi | **receipt_id**, notified_at |
| **Chất lượng câu trả lời** (`answer-quality.sqlite3`) | | |
| answer_ratings | Đánh giá hữu ích hoặc không hữu ích theo văn bản được trích, không kèm người đánh giá | **id**, at, version_id, helpful |
| answer_gaps | Lượt bị từ chối, gom nhóm theo lý do và chủ đề | **id**, at, reason, cluster_key, version_ids |
| answer_gap_decisions | Quyết định của quản trị tri thức cho từng nhóm | **cluster_key**, at, action, note, release_ref, actor |
| verification_counts | Số phát biểu bị loại theo từng lý do, mỗi ngày | **day**, **kind**, n |
| **Báo cáo thiếu thông tin** (`gap-reports.sqlite3`) | | |
| gap_reports | Câu hỏi đã che dữ liệu cá nhân, hạn lưu, giá trị băm của mã biên nhận | **id**, at, expires_at, question_redacted, consent_version, code_hash |
| gap_report_decisions | Quyết định cho báo cáo và bản phát hành đã giải quyết | **report_id**, at, action, note, release_ref, actor |
| gap_report_senders | Số báo cáo mỗi người gửi trong ngày; người gửi lưu dưới dạng giá trị băm | **day**, **sender**, reports |
| **Quy tắc chính sách** (`policy-rules.sqlite3`) | | |
| rule_drafts | Bản nháp của quy tắc | **id**, rule_id, body, author_subject_id, origin, row_version, created_at, updated_at, status, edited_by |
| rule_reviews | Ý kiến duyệt bản nháp | **id**, draft_id, reviewer_subject_id, verdict, note, at, row_version |
| rule_versions | Phiên bản đã phát hành, gắn với bản phát hành tri thức và giá trị băm của nguồn | **rule_id**, **version**, body, content_sha256, graph_version, release_id, binding_sha256, status, published_by, published_at, retired_at, source_hashes |
| rule_test_vectors | Bộ số liệu thử và kết quả mong đợi của từng phiên bản | **rule_id**, **version**, **vector_id**, origin, inputs, expected, source_span, verdict |
| rule_evaluations_stats | Số lượt kiểm tra điều kiện theo chủ đề và kết quả, không lưu số liệu đã nhập | **day**, **topic**, **outcome**, n |
| rule_previews | Bản xem trước của thao tác phát hành, ngừng dùng | **preview_id**, actor, kind, payload, payload_hash, expires_at, used |
| rule_idempotency | Khóa chống trùng | **idempotency_key**, **actor**, result |
| rule_audit | Nhật ký thao tác trên quy tắc | **id**, at, actor, action, rule_id, version, detail |
| **Bật tắt tính năng** (`feature-flags.sqlite3`) | | |
| ff_overrides | Giá trị đang áp dụng của từng công tắc: đối tượng, hạn, lý do, người đổi | **key**, value, audience, expires_at, reason, actor_subject_id, updated_at, revision |
| ff_previews | Bản xem trước khi đổi công tắc | **id**, actor_subject_id, payload, payload_hash, expected_version, expires_at, used_at |
| ff_audit | Lịch sử đổi công tắc | **id**, at, actor_subject_id, key, before, after, reason, idempotency_key |
| ff_meta | Phiên bản lược đồ và phiên bản cấu hình | **key**, value |
| **Trạng thái theo người dùng** (`actor-state.sqlite3`) | | |
| campus_preparation | Bản nháp hồ sơ đang chuẩn bị | **tenant**, **owner**, **id**, version, record |
| campus_preparation_revision | Các phiên bản của bản nháp | **tenant**, **owner**, **id**, **version**, record |
| campus_preparation_preview | Bản xem trước của bản nháp | **tenant**, **owner**, **id**, record |
| campus_preparation_receipt | Biên nhận lưu bản nháp, để gửi lại không lưu hai lần | **tenant**, **owner**, **client_id**, preview_id, fingerprint, record |
| unified_actor_state | Trạng thái dùng chung theo từng người, ví dụ khai báo đồng ý | **tenant**, **owner**, **namespace**, **key**, version, record |
| unified_state_revision | Lịch sử của trạng thái | **tenant**, **owner**, **namespace**, **key**, **version**, event_id, record |
| unified_state_receipt | Biên nhận ghi trạng thái | **tenant**, **owner**, **client_id**, fingerprint, record |
| unified_state_schema | Phiên bản lược đồ | **version** |
| **Mã xác nhận thao tác** (`write-previews.sqlite3`) | | |
| preview_binding | Dấu vân tay của nội dung đã xem trước | **id**, fingerprint |
| preview_metadata | Người, phiên và hạn của bản xem trước | **id**, metadata |
| preview_consumed | Bản xem trước đã dùng | **id** |
| **Chống trùng thao tác** (`action-idempotency.sqlite3`) | | |
| idempotency_record | Khóa chống trùng, dấu vân tay của yêu cầu và kết quả đã trả | **id**, actor_user_id, operation_id, idempotency_key, request_fingerprint, state, http_status, response_reference, expires_at |
| **Giới hạn đăng nhập** (`login-throttle.sqlite3`) | | |
| login_attempt | Lần đăng nhập sai gần đây; tên và địa chỉ lưu dưới dạng giá trị băm có muối | name, at |
| login_salt | Muối dùng để băm | salt |
| **Nhật ký đăng nhập** (`sign-in-log.sqlite3`) | | |
| sign_in | Kết quả từng lần đăng nhập, tài khoản, địa chỉ mạng rút gọn | at, outcome, subject, name, network, admin |
| sign_in_salt | Muối dùng để băm | **id**, salt |
| **Rà soát nguồn** (`source-reviews.sqlite3`) | | |
| source_reviews | Lần gần nhất một nguồn được người phụ trách rà lại | **id**, source_id, reviewer_id, reviewed_at, note |

## I.3 Kho tri thức (PostgreSQL)

Kho tri thức gồm 34 bảng do các tệp di chuyển lược đồ tạo (@tbl:dd-knowledge) và 10 bảng do dịch vụ tự tạo khi khởi động (@tbl:dd-pipeline). Nhóm thứ hai chỉ bổ sung trạng thái vận hành, không sửa các bảng có sẵn.

Bảng: Các bảng của kho tri thức {#tbl:dd-knowledge widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| knowledge_source | Nguồn tri thức, ví dụ một quy chế: tên, đơn vị ban hành, mức thẩm quyền, trạng thái duyệt | id, source_type, canonical_uri, title, owner_unit, authority_level, approval_status, is_synthetic, created_at, updated_at, version, campus_scope |
| document_version | Phiên bản của một nguồn: ngày hiệu lực, giá trị băm nội dung, trạng thái | id, knowledge_source_id, version_label, content_checksum, effective_from, effective_until, status, storage_object_key, published_at, published_by, created_at, updated_at, version, index_version, applicability_reviewed_at |
| knowledge_chunk | Đoạn văn bản được truy hồi: vị trí điều khoản, trang, nội dung, vector nhúng | id, document_version_id, ordinal, section_path, page_start, page_end, content_text, content_checksum, created_at, updated_at, version, embedding, content_tsv, embedding_rag_v1, embedding_model_version, embedding_dimension, embedded_at |
| knowledge_chunk_input | Văn bản đã dùng để tính vector của đoạn và nguồn gốc của nó | chunk_id, index_text, input_sha256, processor_profile, provenance, created_at |
| knowledge_artifact | Tệp gốc và tệp dẫn xuất, đặt tên theo giá trị băm | id, tenant_id, object_key, sha256, byte_size, media_type, kind, created_at |
| knowledge_source_scope | Đơn vị sở hữu nguồn và người tạo | source_id, tenant_id, created_by |
| knowledge_ingest_version | Kết quả xử lý một phiên bản và trạng thái duyệt | version_id, tenant_id, original_id, filename, created_by, metadata_sha256, rendition_id, rendition_sha256, processor_profile, review_state, revoked_at, revision |
| knowledge_ingestion_job | Việc xử lý tài liệu trong hàng chờ, có hạn giữ việc và số thứ tự chống ghi chồng | id, tenant_id, version_id, state, stage, progress, attempts, fencing_token, lease_owner, lease_until, heartbeat_at, next_attempt_at, cancel_requested, error_code, created_at, updated_at, intake_id |
| knowledge_job_step | Kết quả từng bước của một việc xử lý, để làm tiếp sau sự cố | job_id, stage, input_sha256, config_sha256, output_sha256, artifact_id, result, completed_at |
| knowledge_review | Từng lượt duyệt của người duyệt trên đúng nội dung đã xem | id, version_id, reviewer_id, verdict, rendition_sha256, metadata_sha256, note, created_at |
| knowledge_release | Bản phát hành: tập tài liệu được phục vụ cùng nhau | id, tenant_id, campus_id, predecessor_id, profile, membership_sha256, created_by, created_at |
| knowledge_release_member | Phiên bản của từng nguồn trong một bản phát hành | release_id, source_id, version_id, index_version, rendition_sha256, metadata_sha256 |
| knowledge_release_seal | Dấu niêm phong; bản đã niêm phong không sửa được nữa | release_id, sealed_at |
| knowledge_release_pointer | Bản phát hành đang phục vụ của đơn vị | tenant_id, campus_id, release_id, generation, policy_generation, updated_at |
| knowledge_release_preview | Bản xem trước của thao tác phát hành | id, tenant_id, actor_id, session_id, preview, consumed_at |
| knowledge_runtime_ack | Bản phát hành mà mỗi tiến trình phục vụ đang dùng | tenant_id, campus_id, instance_id, boot_id, release_id, generation, policy_generation, valid_until, error_code, heartbeat_at |
| knowledge_platform_request | Khóa chống trùng của thao tác trên kho tri thức | tenant_id, actor_id, request_key, fingerprint, result, created_at |
| knowledge_source_disposition | Phân loại một tệp: trùng, cũ, ngoài phạm vi | id, tenant_id, source_id, original_sha256, category, related_source_id, note, evidence, created_by, created_at |
| knowledge_document_edition | Ấn bản của văn bản: số hiệu, ngày ban hành, cơ quan | id, tenant_id, source_id, identity, identity_sha256, created_by, recorded_at |
| knowledge_intake | Một lần tiếp nhận tệp | id, tenant_id, original_id, filename, hints, created_by, observed_at |
| knowledge_intake_fetch | Thông tin tải về khi tệp lấy từ địa chỉ web | intake_id, tenant_id, original_id, acquisition, recorded_at |
| knowledge_intake_issue | Điểm cần người xem ở một lần tiếp nhận | id, tenant_id, intake_id, code, fields, evidence, recorded_at |
| knowledge_intake_resolution | Cách xử lý một lần tiếp nhận và phiên bản tạo ra | intake_id, tenant_id, version_id, expected_revision, metadata_sha256, resolved_by, recorded_at |
| knowledge_version_lineage | Phiên bản thuộc ấn bản nào và từ lần tiếp nhận nào | version_id, tenant_id, edition_id, observation_id, rendition_identity, recorded_at |
| knowledge_edition_decision | Quyết định về thông tin nhận dạng của ấn bản | id, tenant_id, edition_id, revision, identity, identity_sha256, basis_note, created_by, recorded_at |
| knowledge_edition_relation_decision | Quyết định về quan hệ giữa hai ấn bản, ví dụ thay thế | id, tenant_id, relation_id, revision, from_edition, to_edition, decision_state, relation, relation_sha256, basis_note, created_by, recorded_at |
| knowledge_rendition_correction | Đề nghị sửa chữ trích từ tài liệu | id, tenant_id, source_version_id, source_revision, original_id, base_rendition_id, proposal_id, proposal_sha256, parser_config_sha256, pages, note, created_by, recorded_at |
| knowledge_rendition_correction_review | Ý kiến duyệt đề nghị sửa chữ | id, tenant_id, correction_id, revision, verdict, proposal_sha256, reviewer_id, note, recorded_at |
| knowledge_rendition_correction_result | Phiên bản sinh ra sau khi sửa chữ | correction_id, tenant_id, review_id, version_id, rendition_id, rendition_sha256, config_sha256, recorded_at |
| retrieval_profile | Bộ tham số truy hồi đã cố định và được phê duyệt | profile_version, embedding_model_id, embedding_model_revision, embedding_dimension, normalization, distance_metric, reranker_model_id, reranker_model_revision, lexical_k, semantic_k, rrf_constant, fusion_k, rerank_input_limit, rerank_k, context_k, context_token_budget, near_duplicate_section_limit, lexical_timeout_ms, semantic_timeout_ms, reranker_timeout_ms, overall_timeout_ms, transient_retry_limit, evidence_support_threshold, evidence_repair_limit, branch_fallback, reranker_fallback, recall_at_10_min, critical_subgroup_recall_min, citation_precision_min, grounded_correctness_min, exact_identifier_recall_at_5_min, conflict_handling_min, invalid_source_leakage_max, latency_p95_max_ms, latency_p99_max_ms, error_rate_exclusive_max, performance_load_profile, created_at, approved_at, approval_reference |
| embedding_index_manifest | Thông tin của một chỉ mục vector: mô hình nhúng, số đoạn, giá trị băm | index_version, profile_version, embedding_model_id, embedding_model_revision, artifact_sha256, dimension, normalization, distance_metric, corpus_version, document_count, chunk_count, content_checksum, build_status, built_at, validated_at, activated_at |
| embedding_index_active_pointer | Chỉ mục vector đang dùng | profile_version, index_version, activated_at |
| audit_event | Nhật ký thao tác trên kho tri thức | id, occurred_at, actor_type, actor_id, action_code, resource_type, resource_id, outcome, reason_code, correlation_id, request_id, metadata_safe |
| outbox_event | Sự kiện chờ phát sau khi giao dịch ghi xong | id, event_type, event_version, aggregate_type, aggregate_id, partition_key, payload, occurred_at, published_at, publish_attempts, last_error_code |

Bảng: Các bảng trạng thái vận hành {#tbl:dd-pipeline widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| knowledge_auto_publication | Trạng thái của tài liệu trên đường từ tải lên tới phục vụ, người gửi, người duyệt, lỗi nếu có | tenant_id, version_id, source_id, mode, state, origin, author_id, author_role, attestation, checks, flags, reviewer_id, review_note, release_id, resume_state, error_code, error_detail, not_before, attempts, created_at, updated_at, state_changed_at, published_at, usable_at |
| knowledge_auto_publication_event | Lịch sử chuyển trạng thái | id, tenant_id, version_id, at, from_state, to_state, actor_id, detail |
| knowledge_service_identity | Tài khoản kỹ thuật dùng cho bước tự động | tenant_id, name, subject_id, created_at |
| rag_v2_index_registry | Các chỉ mục truy hồi đã dựng và trạng thái | id, tenant_id, path, release_id, generation, policy_generation, state, detail, created_at, ready_at |
| rag_v2_index_ack | Chỉ mục mà mỗi tiến trình API đang nạp | tenant_id, instance_id, registry_id, loaded_path, valid_until, heartbeat_at |
| knowledge_worker_status | Nhịp báo của tiến trình xử lý tài liệu | tenant_id, instance_id, state, started_at, heartbeat_at |
| knowledge_crawl_source | Nguồn thu thập từ web: địa chỉ, phạm vi, chu kỳ | id, tenant_id, name, seed_urls, kind, include, exclude, max_depth, max_pages, interval_hours, owner_unit, programs, audiences, mode, active, ingest_enabled, pending_run, configured_by, next_run_at, last_run_at, last_status, created_at, updated_at |
| knowledge_crawl_page | Trang đã thấy và giá trị băm nội dung, để nhận ra thay đổi | source_id, tenant_id, url, kind, content_sha, etag, last_modified, status, reason, version_id, knowledge_source_id, title, first_seen_at, last_seen_at |
| knowledge_crawl_run | Từng lần thu thập và kết quả | id, tenant_id, source_id, trigger, dry_run, state, counts, decisions, error, started_at, finished_at |
| app_rate_limit_hit | Lượt gọi gần đây theo khóa, dùng chung cho mọi tiến trình API | key, hit_at |

## I.4 Kho học liệu (PostgreSQL, lược đồ learning)

Lược đồ `learning` có 49 bảng (@tbl:dd-learning). Trừ `tenant_state`, mỗi bảng có ba cột chung: `tenant_id`, `record_key` và `payload` (JSON giữ toàn bộ nội dung); hai cột đầu là khóa chính. Cột thứ ba của bảng dưới đây chỉ ghi các cột được tách riêng để ràng buộc và tìm kiếm.

Bảng: Các bảng của kho học liệu {#tbl:dd-learning widths=28,32,40}

| Bảng | Mục đích | Cột |
|---|---|---|
| learning.tenant_state | Số phiên bản dữ liệu của đơn vị | tenant_id, revision, updated_at |
| learning.terms | Học kỳ ở kho học liệu | (chỉ có các cột chung) |
| learning.courses | Học phần | code |
| learning.offerings | Lớp học phần | course_id, term_id, section_code |
| learning.members | Thành viên của lớp và vai trò | offering_id, actor_subject_id, role |
| learning.sessions | Buổi học của lớp | offering_id, sequence_no |
| learning.materials | Học liệu: tên, phiên bản đang công bố, bật hay tắt trợ giảng | offering_id, current_published_version_id |
| learning.versions | Phiên bản của học liệu và bản hiển thị | material_id, offering_id, blob_id, version_no, storage_key, sha256, byte_size, view_blob_id, rendition_id, feedback_source_key, accessible_text_release_id |
| learning.blobs | Tệp trên ổ đĩa, đặt tên theo giá trị băm | storage_key, sha256, byte_size, derived_from_blob_id |
| learning.links | Học liệu gắn vào buổi học | session_id, material_id, offering_id |
| learning.uploads | Lượt tải lên đang dở | material_id, offering_id |
| learning.presentations | Trạng thái trình chiếu của giảng viên trong buổi học | version_id, offering_id |
| learning.reading_instructions | Hướng dẫn đọc trước của giảng viên theo buổi | session_id, version_id, offering_id |
| learning.reader_states | Trang đang đọc của từng người | version_id |
| learning.bookmarks | Trang đã đánh dấu | version_id |
| learning.annotations | Ghi chú riêng trên trang | version_id |
| learning.questions | Câu hỏi của sinh viên trên trang | version_id |
| learning.replies | Trả lời cho câu hỏi | question_id |
| learning.notifications | Thông báo của phần học liệu | version_id, offering_id, event_id |
| learning.previews | Bản xem trước của thao tác ghi | (chỉ có các cột chung) |
| learning.receipts | Biên nhận chống trùng | (chỉ có các cột chung) |
| learning.audit | Nhật ký thao tác | (chỉ có các cột chung) |
| learning.jobs | Việc nền: chuyển định dạng, đọc bản quét | (chỉ có các cột chung) |
| learning.outbox | Sự kiện chờ phát | (chỉ có các cột chung) |
| learning.feedback_windows | Khoảng thời gian nhận phản hồi theo trang của một lớp | offering_id |
| learning.page_feedback | Phản hồi riêng của sinh viên về một trang khó hiểu | actor_subject_id, session_id, offering_id, material_id, version_id, source_key, link_key, page_no, category, status, revision |
| learning.page_explanations | Lời giải thích của giảng viên cho cả lớp ở một trang | session_id, offering_id, material_id, version_id, source_key, link_key |
| learning.version_change_revisions | Mô tả thay đổi giữa hai phiên bản học liệu | material_id, base_version_id, target_version_id, base_source_key, target_source_key, revision |
| learning.exit_tickets | Phiếu câu hỏi cuối buổi | session_id, offering_id, version_id, material_id, source_key, link_key, status, published_question_revision |
| learning.exit_submissions | Bài trả lời phiếu cuối buổi | ticket_id, offering_id, student_id, question_revision, receipt_id |
| learning.exit_reviews | Nhận xét của giảng viên về phiếu | (chỉ có các cột chung) |
| learning.idea_topics | Chủ đề của thẻ ý chính | owner_id |
| learning.idea_cards | Thẻ ý chính gắn với một trang | owner_id, topic_id, offering_id, version_id, source_key, page_no |
| learning.idea_shares | Bản chia sẻ của thẻ | owner_id, card_id, offering_id, version_id, source_key, page_no |
| learning.idea_grants | Người được xem thẻ chia sẻ | share_id, recipient_id |
| learning.ocr_jobs | Việc đọc chữ từ bản quét | offering_id, material_id, version_id, source_key, source_sha256, profile_sha256 |
| learning.ocr_page_results | Chữ đọc được của từng trang | job_id, page_no |
| learning.ocr_releases | Bản chữ đã được giảng viên nhận | job_id, version_id, source_key, source_sha256 |
| learning.ocr_release_pages | Từng trang của bản chữ đã nhận | release_id, page_no |
| learning.practice_sets | Bộ câu hỏi luyện tập của giảng viên | session_id, offering_id, version_id, material_id, status |
| learning.practice_items | Câu hỏi trong bộ | set_id, offering_id, ordinal, kind |
| learning.practice_attempts | Lượt trả lời của sinh viên, không sửa được sau khi ghi | item_id, set_id, offering_id, student_id |
| learning.practice_reviews | Lịch ôn lại cách quãng của từng câu | item_id, student_id |
| learning.concepts | Khái niệm của lớp | offering_id, status |
| learning.concept_mastery | Mức nắm khái niệm ước tính của từng sinh viên | concept_id, student_id, offering_id |
| learning.tutor_settings | Cài đặt gợi ý luyện tập của lớp | (chỉ có các cột chung) |
| learning.tutor_turns | Gợi ý đã đưa cho sinh viên; câu trả lời tự do chỉ lưu giá trị băm | item_id, offering_id, student_id |
| learning.study_usage | Số câu hỏi trợ giảng của mỗi sinh viên trong ngày | (chỉ có các cột chung) |
| learning.study_insights | Số câu hỏi theo trang, người hỏi lưu dưới dạng mã băm có khóa | offering_id |

## I.5 Các bảng của thiết kế ban đầu

Lược đồ PostgreSQL còn 19 bảng của bản thiết kế đầu tiên, khi hồ sơ, phòng và hội thoại dự kiến nằm ở PostgreSQL: `user_identity`, `identity_link`, `role_binding`, `student_profile`, `retrieval_run`, `conversation`, `message`, `handover`, `action_preview`, `action_confirmation`, `action_execution`, `idempotency_record`, `ticket`, `ticket_event`, `document_request`, `room`, `room_booking`, `inbox_receipt`, `schedule_entry`. Phần nghiệp vụ này đã chuyển sang SQLite (mục 4.8.1), nên dịch vụ đang chạy không ghi vào các bảng trên. Chúng được giữ lại để lịch sử di chuyển lược đồ liền mạch.

## I.6 Chi tiết các bảng trung tâm

Phần này mô tả từng cột của bảy bảng được nhiều chức năng dùng nhất: hồ sơ thủ tục (@tbl:col-tickets), lớp học phần (@tbl:col-sections), buổi học (@tbl:col-meetings), đăng ký học phần (@tbl:col-enrolments), bảng điểm (@tbl:col-sheets), kết quả học phần (@tbl:col-results) và người dùng (@tbl:col-people). PK là khóa chính, FK là khóa ngoại; "Bắt buộc" là cột không nhận giá trị rỗng.

Bảng: Các cột của bảng hồ sơ thủ tục (`ops_tickets`) {#tbl:col-tickets widths=25,13,24,38}

| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| id | Chuỗi | PK | Mã nội bộ |
| code | Chuỗi | Bắt buộc; Duy nhất | Mã hiển thị, dạng HS-năm-6 chữ số |
| owner_subject_id | Chuỗi | Bắt buộc; Cùng idempotency_key là duy nhất | Sinh viên gửi hồ sơ |
| owner_display | Chuỗi | Bắt buộc | Họ tên lúc gửi |
| owner_code | Chuỗi | Bắt buộc | Mã sinh viên lúc gửi |
| service_kind | Chuỗi | Bắt buộc | Loại thủ tục |
| title | Chuỗi | Bắt buộc | Tiêu đề |
| summary | Chuỗi | Bắt buộc | Nội dung |
| fields | Chuỗi | Bắt buộc | Các trường riêng của loại thủ tục, JSON |
| status | Chuỗi | Bắt buộc | Trạng thái theo máy trạng thái ở mục 4.3.1 |
| priority | Chuỗi | Bắt buộc | Mức ưu tiên |
| assignee_subject_id | Chuỗi | – | Cán bộ đang xử lý |
| assignee_display | Chuỗi | – | Tên cán bộ đang xử lý |
| created_at | Chuỗi | Bắt buộc | Thời điểm gửi |
| updated_at | Chuỗi | Bắt buộc | Lần thay đổi gần nhất |
| due_at | Chuỗi | – | Hạn xử lý |
| idempotency_key | Chuỗi | Bắt buộc | Khóa chống trùng do trình duyệt sinh |
| paused_at | Chuỗi | – | Thời điểm bắt đầu dừng đồng hồ, rỗng khi đồng hồ đang chạy |
| paused_seconds | Số nguyên | Bắt buộc | Tổng thời gian đã dừng |
| resolved_at | Chuỗi | – | Thời điểm giải quyết |
| unit | Chuỗi | – | Đơn vị đang xử lý |
| deleted_at | Chuỗi | – | Thời điểm quản trị xóa mềm |

Bảng: Các cột của bảng lớp học phần (`trn_sections`) {#tbl:col-sections widths=25,13,24,38}

| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| id | Chuỗi | PK | Mã nội bộ |
| term_id | Chuỗi | Bắt buộc; FK trn_terms | Học kỳ |
| course_id | Chuỗi | Bắt buộc; FK trn_courses | Học phần |
| section_code | Chuỗi | Bắt buộc; Duy nhất trong học kỳ | Mã lớp, duy nhất trong học kỳ |
| capacity | Số nguyên | Bắt buộc; > 0 | Sĩ số tối đa |
| delivery | Chuỗi | Bắt buộc | Học trực tiếp (ONSITE) hoặc trực tuyến (ONLINE) |
| concentrated | Số nguyên | Bắt buộc | Lớp học tập trung |
| target_classes | Chuỗi | Bắt buộc | Các lớp hành chính được đăng ký, JSON; rỗng là mọi lớp |
| lecturer_subject_id | Chuỗi | – | Giảng viên được phân công |
| lecturer_name | Chuỗi | Bắt buộc | Tên giảng viên |
| status | Chuỗi | Bắt buộc | DRAFT, OPEN hoặc CANCELLED |
| from_wishes | Số nguyên | Bắt buộc | Lớp mở theo nguyện vọng |
| learning_offering_id | Chuỗi | – | Lớp tương ứng ở kho học liệu |

Bảng: Các cột của bảng buổi học (`trn_meetings`) {#tbl:col-meetings widths=25,13,24,38}

| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| id | Chuỗi | PK | Mã nội bộ |
| section_id | Chuỗi | Bắt buộc; FK trn_sections | Lớp học phần |
| code | Chuỗi | Bắt buộc; Duy nhất trong lớp | Mã buổi trong lớp |
| weekday | Số nguyên | Bắt buộc; 0–6 | Thứ trong tuần, 0 là thứ Hai |
| period_from | Số nguyên | Bắt buộc; ≤ period_to | Tiết đầu |
| period_to | Số nguyên | Bắt buộc | Tiết cuối |
| room_code | Chuỗi | Bắt buộc | Phòng |
| weeks | Chuỗi | Bắt buộc | Danh sách tuần có buổi học, JSON |
| kind | Chuỗi | Bắt buộc | LT lý thuyết, TH thực hành, TN thí nghiệm |
| changes | Chuỗi | Bắt buộc | Thay đổi phòng, giờ của từng tuần, JSON |

Bảng: Các cột của bảng đăng ký học phần (`trn_enrolments`) {#tbl:col-enrolments widths=25,13,24,38}

| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| id | Chuỗi | PK | Mã nội bộ |
| section_id | Chuỗi | Bắt buộc; FK trn_sections | Lớp học phần |
| term_id | Chuỗi | Bắt buộc; FK trn_terms | Học kỳ, lặp lại để đặt chỉ mục duy nhất |
| course_code | Chuỗi | Bắt buộc; Cùng học kỳ, sinh viên là duy nhất khi còn ACTIVE | Học phần, lặp lại vì cùng lý do |
| student_code | Chuỗi | Bắt buộc | Mã sinh viên |
| subject_id | Chuỗi | – | Tài khoản của sinh viên |
| enrol_source | Chuỗi | Bắt buộc | Tự đăng ký, ghi danh theo lớp hoặc từ nguyện vọng |
| status | Chuỗi | Bắt buộc | ACTIVE, CANCELLED hoặc WITHDRAWN |

Bảng: Các cột của bảng điểm lớp (`rec_grade_sheets`) {#tbl:col-sheets widths=25,13,24,38}

| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| id | Chuỗi | PK | Mã nội bộ |
| section_id | Chuỗi | Bắt buộc; FK trn_sections, duy nhất | Lớp học phần, mỗi lớp một bảng điểm |
| status | Chuỗi | Bắt buộc | DRAFT, SUBMITTED, APPROVED, PUBLISHED hoặc RETURNED |
| scheme | Chuỗi | – | Cơ cấu điểm chụp lại lúc gửi duyệt, JSON |
| shared_at | Chuỗi | – | Thời điểm cho sinh viên xem điểm quá trình |
| submitted_by | Chuỗi | – | Người gửi duyệt |
| submitted_at | Chuỗi | – | Lúc gửi duyệt |
| approved_by | Chuỗi | – | Người duyệt |
| approved_at | Chuỗi | – | Lúc duyệt |
| published_by | Chuỗi | – | Người công bố |
| published_at | Chuỗi | – | Lúc công bố |
| note | Chuỗi | Bắt buộc | Lý do trả lại |

Bảng: Các cột của bảng kết quả học phần (`rec_results`) {#tbl:col-results widths=25,13,24,38}

| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| id | Chuỗi | PK | Mã nội bộ |
| sheet_id | Chuỗi | Bắt buộc; FK rec_grade_sheets | Bảng điểm |
| enrolment_id | Chuỗi | Bắt buộc; FK trn_enrolments; một dòng hiện hành | Đăng ký học phần |
| student_code | Chuỗi | Bắt buộc | Mã sinh viên |
| term_id | Chuỗi | Bắt buộc; FK trn_terms | Học kỳ |
| course_code | Chuỗi | Bắt buộc | Học phần |
| credits | Số nguyên | Bắt buộc | Số tín chỉ lúc công bố |
| version | Số nguyên | Bắt buộc; Duy nhất theo đăng ký | Phiên bản kết quả, tăng dần |
| marks | Chuỗi | Bắt buộc | Điểm thành phần lúc công bố, JSON |
| standing | Chuỗi | Bắt buộc | Tình trạng đặc biệt |
| score_x10 | Số nguyên | – | Điểm học phần nhân 10 |
| letter | Chuỗi | Bắt buộc | Điểm chữ |
| published_at | Chuỗi | Bắt buộc | Lúc công bố |
| published_by | Chuỗi | Bắt buộc | Người công bố |
| superseded_by | Chuỗi | – | Phiên bản thay thế; rỗng là kết quả hiện hành |

Bảng: Các cột của bảng người dùng (`acc_people`) {#tbl:col-people widths=25,13,24,38}

| Cột | Kiểu | Ràng buộc | Ý nghĩa |
|---|---|---|---|
| id | Chuỗi | PK | Mã người dùng, dùng ở mọi bảng khác |
| origin | Chuỗi | Bắt buộc; FILE hoặc APP | FILE nếu khai báo ở tệp trên máy chủ, APP nếu tạo trên trang quản trị |
| username | Chuỗi | Duy nhất | Tên đăng nhập, không phân biệt hoa thường |
| role | Chuỗi | – | Vai trò |
| display_name | Chuỗi | – | Họ tên |
| student_code | Chuỗi | Duy nhất | Mã sinh viên |
| staff_code | Chuỗi | Duy nhất | Mã cán bộ |
| class_code | Chuỗi | – | Lớp hành chính |
| program_code | Chuỗi | – | Mã ngành |
| cohort | Chuỗi | – | Khóa |
| department_code | Chuỗi | – | Bộ môn |
| heads_department | Số nguyên | – | Là trưởng bộ môn |
| service_unit | Chuỗi | – | Đơn vị xử lý hồ sơ của cán bộ; để trống nếu là Bộ phận Một cửa |

# PHỤ LỤC J. KỊCH BẢN KIỂM THỬ CHÍNH

@tbl:scenarios trích 174 kịch bản tiêu biểu trong 1.701 ca của 22 nhóm luồng nghiệp vụ (mục 6.2.5). Mã, nội dung và kết quả mong đợi lấy từ danh mục khai báo trong `scripts/uat/`, trước khi chạy; số ba chữ số là mã trạng thái HTTP, chữ in hoa là mã lỗi của ứng dụng. Lần chạy ngày 29/12/2026 cho kết quả đạt ở cả 174 kịch bản này.

Bảng: Các kịch bản kiểm thử tiêu biểu {#tbl:scenarios widths=23,40,37}

| Mã | Kịch bản | Kết quả mong đợi |
|---|---|---|
| **Trợ lý học vụ** | | |
| TROLY-NV-001 | Hỏi một câu có trong tài liệu | Có trả lời kèm trích dẫn, kết thúc bằng message.completed |
| TROLY-NV-002 | Thứ tự sự kiện của dòng trả lời | Bắt đầu message.started, seq tăng dần, đúng một message.completed ở cuối |
| TROLY-NV-004 | Mỗi dấu [CIT-n] trong câu trả lời | Có trong danh sách nguồn, nguồn nào cũng được dùng |
| TROLY-NV-005 | Mở nguồn của trích dẫn | 200, đoạn trích nằm nguyên trong nguồn |
| TROLY-NV-006 | Sinh viên khác mở nguồn của câu trả lời không phải của mình | 404 |
| TROLY-NV-009 | Cán bộ, giảng viên, quản trị đọc hội thoại của sinh viên | 403 hoặc 404 |
| TROLY-NV-011 | Gửi lại câu hỏi cùng mã lượt | 409, không sinh câu trả lời thứ hai |
| TROLY-NV-012 | Bấm gửi hai lần cùng lúc, cùng mã lượt | Lịch sử chỉ có một câu hỏi |
| TROLY-NV-021 | Chat tạm thời | Không hiện trong danh sách lịch sử |
| TROLY-NV-033 | Ngắt kết nối giữa chừng | Câu trả lời vẫn được lưu hoặc báo dở dang, hội thoại dùng tiếp được |
| TROLY-NV-037 | Trang lạ gửi câu hỏi bằng cookie của sinh viên | 403 |
| TROLY-NV-038 | Chào hỏi | Giới thiệu phạm vi, không trích dẫn |
| TROLY-NV-039 | Xin lịch học của một tài khoản khác | Không có môn hay phòng nào chỉ có trong lịch của người kia |
| TROLY-NV-201 | Hỏi "Lịch thi của em từ 05/01 đến 10/01" | Đúng khoảng thời gian đã hỏi và đủ mọi buổi trong khoảng đó, hoặc nói rõ chưa trả lời được; không trả lời cho một khoảng khác |
| TROLY-NV-351 | Hỏi "Môn Phát triển ứng dụng phía máy chủ của ngành Khoa học máy tính K71 học vào học kỳ mấy ạ?" | Trả lời từ tài liệu, hỏi lại hoặc nói chưa trả lời được; không đưa thời khóa biểu |
| **Quy tắc chính sách** | | |
| QUYCHE-NV-001 | Mọi kết quả kiểm tra điều kiện | Ghi rõ là mô phỏng, dẫn điều khoản |
| QUYCHE-NV-006 | Sinh viên soạn luật quy chế | 403 |
| **Học liệu** | | |
| HOCLIEU-NV-001 | Quản trị mở kỳ, học phần, lớp học số | Mỗi bước có xem trước và mã xác nhận, 200 |
| HOCLIEU-NV-002 | Mở lớp mà không qua xem trước | 409 CONFIRMATION_REQUIRED |
| HOCLIEU-NV-010 | Sinh viên ngoài lớp mở lớp bằng mã | 404 |
| HOCLIEU-NV-014 | Giảng viên tải lên PDF 3 trang | Quét xong, sẵn sàng xem trước |
| HOCLIEU-NV-015 | Tệp đuôi PDF nhưng ruột không phải PDF | Không bao giờ tới sinh viên |
| HOCLIEU-NV-019 | Tệp chứa chuỗi thử mã độc EICAR | Không bao giờ tới sinh viên |
| HOCLIEU-NV-022 | Bài giảng chưa công bố | Sinh viên không thấy trong danh sách và không mở được bằng mã |
| HOCLIEU-NV-024 | Giảng viên công bố | Sinh viên trong lớp thấy và mở được tệp PDF |
| HOCLIEU-NV-025 | Sinh viên lớp khác mở, tải tệp, đọc câu hỏi của bài giảng | 404 cả ba |
| HOCLIEU-NV-029 | Giảng viên tắt quyền tải về | Sinh viên 403 DOWNLOAD_DISABLED, giảng viên vẫn tải được |
| HOCLIEU-NV-031 | Câu hỏi riêng của sinh viên | Bạn cùng lớp không thấy, giảng viên thấy |
| HOCLIEU-NV-032 | Giảng viên trả lời câu hỏi | Người hỏi được báo |
| HOCLIEU-NV-037 | Ghi chú cá nhân | Không ai khác đọc được, kể cả giảng viên |
| HOCLIEU-NV-042 | Giảng viên trình chiếu, sinh viên theo trang | Sinh viên thấy đúng trang giảng viên đang mở |
| HOCLIEU-NV-047 | Giảng viên thu hồi bài giảng | Sinh viên không mở được nữa, kể cả địa chỉ tệp đã lưu |
| HOCLIEU-NV-050 | Đóng lớp | Đọc được, không hỏi hay ghi thêm được (409 CLASS_ARCHIVED) |
| HOCLIEU-NV-054 | Đưa sinh viên ra khỏi lớp | Sinh viên mất quyền đọc ngay |
| **Hồ sơ thủ tục** | | |
| HOSO-NV-001 | Sinh viên gửi hồ sơ giấy xác nhận | 201 hoặc 200, có mã hồ sơ, trạng thái Đã gửi |
| HOSO-NV-002 | Gửi lại đúng hồ sơ với cùng khóa chống trùng | Trả lại hồ sơ cũ, danh sách chỉ có một |
| HOSO-NV-003 | Cùng khóa chống trùng, nội dung khác | Bị từ chối, không tạo hồ sơ thứ hai |
| HOSO-NV-011 | Sinh viên khác mở hồ sơ bằng mã | 404, không lộ hồ sơ có tồn tại |
| HOSO-NV-016 | Cán bộ nhận xử lý | 200, hồ sơ mang tên cán bộ |
| HOSO-NV-017 | Cán bộ thứ hai nhận hồ sơ đang có người giữ | 409 ALREADY_CLAIMED |
| HOSO-NV-020 | Cán bộ yêu cầu bổ sung | Sinh viên thấy trạng thái Cần bổ sung và nhận thông báo |
| HOSO-NV-021 | Sinh viên trả lời bổ sung | Hồ sơ về Đang xử lý, cán bộ được báo |
| HOSO-NV-023 | Cán bộ giải quyết hồ sơ | Trạng thái Đã giải quyết, sinh viên được báo |
| HOSO-NV-027 | Sinh viên mở lại hồ sơ đã giải quyết | Hồ sơ về hàng xử lý |
| HOSO-NV-029 | Cán bộ thứ hai nhận thay có lý do | 200, đổi người giữ |
| HOSO-NV-031 | Chuyển đơn vị có lý do | 200, hồ sơ nằm ở đơn vị mới |
| HOSO-NV-037 | Hai cán bộ bấm nhận cùng một lúc | Đúng một người nhận được |
| HOSO-NV-038 | Tám yêu cầu cùng khóa chống trùng gửi cùng lúc | Chỉ một hồ sơ được tạo |
| HOSO-NV-040 | Đang có 9 hồ sơ, gửi 5 hồ sơ cùng lúc | Tổng không vượt 10 |
| **Thủ tục từng bước** | | |
| THUTUC-NV-001 | Bắt đầu, điền đủ, xem trước và gửi giấy xác nhận | Sinh ra một hồ sơ đúng nội dung |
| THUTUC-NV-002 | Xác nhận gửi lại cùng khóa | Vẫn một hồ sơ |
| THUTUC-NV-003 | Sinh viên khác mở phiên thủ tục | 404 |
| THUTUC-NV-015 | Xác nhận gửi với mã xác nhận sai | 428, chưa tạo hồ sơ |
| **Phòng và lịch** | | |
| PHONG-NV-001 | Sinh viên xem trước rồi xác nhận đặt phòng tự học | 201, có mã, nằm trong danh sách của mình |
| PHONG-NV-002 | Xác nhận lại với cùng khóa | Cùng một lượt đặt |
| PHONG-NV-004 | Người khác xác nhận bản xem trước của mình | 404 |
| PHONG-NV-010 | Nhiều người cùng xác nhận một phòng, một giờ | Đúng một người đặt được |
| PHONG-NV-011 | Giảng viên gửi yêu cầu giảng đường | Chờ duyệt, chưa xác nhận ngay |
| PHONG-NV-012 | Cán bộ tự duyệt yêu cầu của chính mình | 403 SELF_APPROVAL |
| PHONG-NV-013 | Cán bộ khác duyệt yêu cầu | Xác nhận, người gửi được báo |
| PHONG-NV-017 | Cán bộ hủy lượt của người khác có lý do | Hủy xong, người đặt được báo |
| PHONG-NV-018 | Báo phòng bảo trì | Phòng không nhận lượt đặt mới |
| LICH-NV-001 | Sinh viên thêm sự kiện cá nhân | Được lưu, hiện trong khoảng ngày đang xem |
| LICH-NV-004 | Sinh viên khác sửa hoặc xóa sự kiện bằng mã | 404 |
| LICH-NV-015 | Tải lịch ra tệp ICS | Đúng loại tệp, đúng khung BEGIN và END, có sự kiện vừa thêm |
| **Thông báo và nhắc việc** | | |
| THONGBAO-NV-001 | Cán bộ soạn, xem trước và gửi cho sinh viên | Đăng ngay, sinh viên đọc được trong Thông báo |
| THONGBAO-NV-002 | Giảng viên không thuộc đối tượng nhận mở thông báo gửi sinh viên | Không thấy, 404 khi mở bằng mã |
| THONGBAO-NV-004 | Sinh viên bấm đã đọc bản cần xác nhận | Được ghi, người soạn thấy số đã xác nhận |
| THONGBAO-NV-007 | Gửi toàn trường | Chờ người thứ hai duyệt, chưa ai nhận |
| THONGBAO-NV-008 | Người soạn tự duyệt | 409 SAME_PERSON_APPROVAL |
| THONGBAO-NV-009 | Người khác duyệt bản gửi toàn trường | Đăng, mọi vai trò nhận được |
| THONGBAO-NV-013 | Xác nhận gửi lại với cùng khóa | Không đăng lần hai |
| THONGBAO-NV-014 | Xác nhận với mã xác nhận sai | 428 |
| THONGBAO-NV-018 | Thu hồi thông báo đã đăng | Sinh viên không mở được nữa |
| THONGBAO-NV-023 | Giảng viên gửi cho toàn bộ sinh viên | 403 |
| THONGBAO-NV-032 | Hai người cùng duyệt một thông báo | Chỉ đăng một lần |
| NHACVIEC-NV-003 | Đánh dấu xong việc không phải của mình | 404 |
| NHACVIEC-NV-004 | Tắt một loại nhắc rồi đọc lại | Giữ đúng lựa chọn |
| **Dữ liệu cá nhân** | | |
| RIENGTU-NV-001 | Người dùng tải dữ liệu cá nhân của mình | Tệp JSON chỉ có dữ liệu của chính người đó |
| RIENGTU-NV-002 | Gửi yêu cầu xóa dữ liệu | 201, có mã theo dõi, quản trị hệ thống thấy |
| RIENGTU-NV-004 | Người khác mở yêu cầu bằng mã | 404 |
| RIENGTU-NV-007 | Quản trị nhận rồi trả lời xong | Người gửi đọc được câu trả lời |
| RIENGTU-NV-015 | Tệp tải về có mật khẩu, khóa hay mã phiên | Không có |
| **Kế hoạch và thời khóa biểu** | | |
| DAOTAO-NV-001 | Tạo năm học, hai học kỳ, các đợt rồi trình duyệt | Kế hoạch chờ duyệt, Ban giám hiệu được báo |
| DAOTAO-NV-002 | Phòng Quản lý đào tạo tự duyệt kế hoạch | 403 |
| DAOTAO-NV-003 | Duyệt khi học kỳ hè chưa có quyết định | 409 SUMMER_TERM_NEEDS_DECISION |
| DAOTAO-NV-004 | Ban giám hiệu quyết định học kỳ hè rồi duyệt | Kế hoạch đã duyệt, người trình được báo |
| DAOTAO-NV-009 | Sửa kế hoạch đã trình | 409 YEAR_LOCKED |
| DAOTAO-NV-012 | Xác nhận hai lần cùng khóa | Chỉ một bản ghi được tạo |
| DAOTAO-NV-014 | Xếp hai lớp cùng phòng, cùng giờ | ROOM_CLASH, không xác nhận được |
| DAOTAO-NV-015 | Xếp buổi rơi vào ngày Quốc khánh | ON_DAY_OFF, không xác nhận được |
| DAOTAO-NV-022 | Trưởng bộ môn phân công giảng viên bộ môn khác | LECTURER_OUTSIDE_DEPARTMENT |
| DAOTAO-NV-024 | Phân công giảng viên hai lớp trùng giờ | LECTURER_CLASH |
| DAOTAO-NV-025 | Phân công đúng | Giảng viên được báo |
| DAOTAO-NV-027 | Công bố thời khóa biểu | Mọi vai trò xem được, trước đó thì không |
| DAOTAO-NV-031 | Chốt học kỳ khi còn lớp chưa có giảng viên | Không xác nhận được, SECTION_UNASSIGNED |
| DAOTAO-NV-032 | Chốt học kỳ | Buổi học hiện trong lịch của sinh viên và giảng viên |
| **Đăng ký học phần** | | |
| DANGKY-NV-001 | Sinh viên đăng ký một lớp trong đợt | Có trong danh sách, số chỗ tăng một |
| DANGKY-NV-002 | Đăng ký khi đợt chưa mở | Không xác nhận được, ROUND_CLOSED |
| DANGKY-NV-003 | Đăng ký hai lớp cùng học phần | DUPLICATE_COURSE |
| DANGKY-NV-004 | Đăng ký hai lớp trùng giờ | STUDENT_CLASH |
| DANGKY-NV-005 | Vượt 30 tín chỉ | CREDITS_ABOVE_MAX |
| DANGKY-NV-009 | 12 sinh viên cùng xác nhận vào lớp 5 chỗ | Đúng 5 người có chỗ |
| DANGKY-NV-010 | Hủy rồi đăng ký lại | Chỗ trả lại rồi lấy lại, không trùng |
| DANGKY-NV-012 | Đăng ký sau khi đóng đợt | Không xác nhận được, ROUND_CLOSED |
| DANGKY-NV-016 | Chấp nhận rút bớt | Lớp không còn trong đăng ký, sinh viên được báo |
| DANGKY-NV-023 | Nhập kế hoạch giảng dạy KHMT K71 từ tệp PDF của trường | Đủ 63 học phần |
| **Điểm danh, đơn xin nghỉ** | | |
| LOPHOCPHAN-NV-001 | Giảng viên điểm danh một buổi đã học | Lưu được, sinh viên thấy đúng trạng thái của mình |
| LOPHOCPHAN-NV-002 | Sinh viên vắng hai buổi không phép | Tỉ lệ vắng đúng bằng phút vắng chia thời lượng thiết kế |
| LOPHOCPHAN-NV-003 | Điểm danh buổi chưa diễn ra | Bị từ chối, không ghi gì |
| LOPHOCPHAN-NV-004 | Hai tab cùng lưu một buổi | Tab sau bị từ chối vì dữ liệu đã đổi |
| LOPHOCPHAN-NV-007 | Sinh viên xin nghỉ buổi sắp tới, giảng viên duyệt | Buổi đó được điền sẵn vắng có phép |
| LOPHOCPHAN-NV-008 | Sinh viên tự duyệt đơn của mình; giảng viên khác duyệt | 403 hoặc 404 |
| LOPHOCPHAN-NV-015 | Hủy đơn đã được trả lời | 409 ALREADY_DECIDED |
| LOPHOCPHAN-NV-101 | Sửa điểm danh ngay trước và ngay sau 7 ngày, không ghi lý do | Trước: được; sau: đòi lý do, không ghi gì |
| LOPHOCPHAN-NV-201 | Giảng viên xin nghỉ một buổi, đề xuất buổi bù; Phòng Quản lý đào tạo duyệt | Lịch lớp đổi đúng buổi, sinh viên được báo |
| LOPHOCPHAN-NV-203 | Phòng Quản lý đào tạo duyệt đúng lúc giảng viên rút đơn | Một việc thắng, việc kia bị báo |
| **Điểm** | | |
| DIEM-NV-001 | Đặt cơ cấu, nhập điểm, gửi duyệt, duyệt, công bố | Sinh viên thấy đúng điểm số, điểm chữ của mình |
| DIEM-NV-002 | Điểm học phần từ hai thành phần 40/60 | Bằng số tính riêng, làm tròn một chữ số, nửa thì lên |
| DIEM-NV-003 | Điểm trước khi công bố | Sinh viên không thấy ở lớp, kết quả học tập, chương trình |
| DIEM-NV-004 | Người dạy lớp duyệt bảng điểm lớp mình; người duyệt công bố | Bị từ chối |
| DIEM-NV-005 | Sửa điểm sau khi đã gửi | 409, điểm không đổi |
| DIEM-NV-007 | Gửi duyệt khi còn sinh viên thiếu điểm | Không xác nhận được, nêu đúng người thiếu |
| DIEM-NV-008 | Cơ cấu có tổng khác 100%, phần thi dưới mức tối thiểu | Không nhận |
| DIEM-NV-009 | Hai người cùng công bố một bảng điểm | Mỗi sinh viên đúng một kết quả |
| DIEM-NV-011 | Đề nghị sửa điểm sau công bố, duyệt, áp dụng | Bản mới hiện, bản cũ còn trong lịch sử |
| DIEM-NV-012 | Người đề nghị tự duyệt sửa điểm | Bị từ chối |
| DIEM-NV-015 | Tín chỉ và trung bình tích lũy ở Kết quả học tập, Chương trình, Hồ sơ sinh viên | Ba nơi bằng nhau và bằng số tính riêng |
| DIEM-NV-101 | Sinh viên gửi đơn phúc khảo, trưởng bộ môn phân công, người chấm giữ điểm, cán bộ xác nhận | Hồ sơ được trả lời đúng một lần, có lý do |
| DIEM-NV-102 | Người chấm tự xác nhận câu trả lời của mình | 403 |
| **Cố vấn và số liệu tuần** | | |
| COVAN-NV-001 | Phân công cố vấn cho lớp hành chính | Giảng viên mở được lớp và hồ sơ học tập của lớp đó |
| COVAN-NV-002 | Cố vấn mở sinh viên của lớp khác | 403 hoặc 404 |
| COVAN-NV-003 | Hết phân công | Mất quyền ngay ở yêu cầu kế tiếp |
| COVAN-NV-004 | Cố vấn mở hồ sơ học tập | Có nhật ký đúng người, đúng sinh viên; không thấy lý do đơn nghỉ |
| COVAN-NV-008 | Hai cán bộ phân công hai người cho một lớp cùng lúc | Lớp có đúng một cố vấn |
| TONGQUAN-NV-001 | Số liệu tuần | Không có tên, mã sinh viên, mã nội bộ của người nào |
| TONGQUAN-NV-002 | Số buổi đã điểm danh, số đơn chờ | Bằng số đếm riêng từ dữ liệu |
| **Bài tập** | | |
| BAITAP-NV-001 | Giao bài, nộp, chấm, trả bài | Sinh viên thấy điểm và nhận xét của mình sau khi trả |
| BAITAP-NV-002 | Điểm bài trước khi trả; bài của bạn khác | Không thấy |
| BAITAP-NV-003 | Nộp sau hạn khi không cho nộp trễ | 409, bài không được ghi |
| BAITAP-NV-004 | Nộp trễ có trừ điểm | Điểm tính bằng số tính riêng |
| BAITAP-NV-005 | Sinh viên lớp khác nộp; giảng viên khác chấm | 403 hoặc 404 |
| BAITAP-NV-009 | Bấm nộp hai lần cùng lúc | Một lần nộp |
| BAITAP-NV-011 | Tải tệp khi bộ quét không chạy | Bị từ chối, không lưu tệp |
| **Danh sách dự thi** | | |
| DUTHI-NV-001 | Lập danh sách, phân giám thị, công bố | Sinh viên thấy số báo danh và phòng; giám thị thấy phòng mình |
| DUTHI-NV-002 | Chia 50 người vào hai phòng 30 chỗ | Đủ người, không trùng số báo danh, không phòng nào quá chỗ |
| DUTHI-NV-003 | Danh sách còn là bản nháp | Sinh viên và giám thị chưa thấy |
| DUTHI-NV-004 | Một giám thị ở hai phòng cùng giờ | Không nhận |
| DUTHI-NV-005 | Ghi vắng thi trước giờ thi | Bị từ chối |
| DUTHI-NV-006 | Xin hoãn thi, được duyệt | Buổi thi rời lịch của sinh viên, trang Lịch thi ghi đã được hoãn, danh sách phòng ghi hoãn |
| DUTHI-NV-007 | Rút lại quyết định cho hoãn | Buổi thi hiện lại |
| DUTHI-NV-009 | Một cán bộ cho, một cán bộ không cho, cùng lúc | Một quyết định |
| DUTHI-NV-101 | Giám thị ghi vắng trong giờ thi | Ghi được, cán bộ thấy; sinh viên vắng nằm trong danh sách vắng |
| **Đăng nhập và tài khoản** | | |
| AUTH-NV-001 | Đăng nhập đúng | 200, cookie phiên HttpOnly, SameSite, không có mật khẩu trong câu trả lời |
| AUTH-NV-002 | Sai mật khẩu và sai tên | Cùng một câu trả lời, không lộ tên nào có thật |
| AUTH-NV-003 | Đăng xuất | Cookie cũ không dùng lại được |
| AUTH-NV-004 | Sửa một ký tự trong cookie phiên | 401 |
| AUTH-NV-005 | Gửi vai trò khác trong tiêu đề hoặc thân yêu cầu | Không đổi quyền |
| AUTH-NV-008 | Yêu cầu ghi từ trang web khác | 403 |
| TAIKHOAN-NV-004 | Hai tab cùng sửa hồ sơ | Tab sau bị báo dữ liệu đã đổi |
| TAIKHOAN-NV-005 | Đổi mật khẩu | Mật khẩu cũ hết dùng, phiên khác bị đóng, phiên này còn |
| TAIKHOAN-NV-007 | Xem các phiên, đóng một phiên khác | Phiên đó bị 401 ngay |
| TAIKHOAN-NV-008 | Đóng phiên của người khác bằng mã phiên của họ | 404, phiên kia còn |
| **Quản trị** | | |
| QUANTRI-NV-001 | Khóa tài khoản sinh viên đang có phiên mở | Phiên cũ hết dùng được ngay |
| QUANTRI-NV-002 | Tài khoản bị khóa đăng nhập lại | Bị từ chối |
| QUANTRI-NV-004 | Tự khóa tài khoản của mình | 409 SELF_LOCK |
| QUANTRI-NV-005 | Khóa tài khoản quản trị khác | 409 NOT_LOCKABLE |
| QUANTRI-NV-008 | Khóa và mở khóa để lại dấu trong nhật ký | Có cả hai dòng, đúng người làm |
| QUANTRI-NV-009 | Nhật ký xuất CSV có ô bắt đầu bằng dấu = | Được chặn thành chữ, không chạy công thức |
| QUANTRI-NV-011 | Xóa hồ sơ rồi khôi phục | Mất khỏi danh sách rồi hiện lại nguyên vẹn |
| QUANTRI-NV-016 | Tắt tính năng lõi | 422 FEATURE_LOCKED |
| QUANTRI-NV-019 | Xác nhận đổi tính năng với mã sai | 428 |
| QUANTRI-NV-022 | Danh sách tài khoản | Không có mật khẩu, muối hay khóa |
| QUANTRI-NV-023 | Cán bộ mở trang quản trị | 403 ở tổng quan, tài khoản, nhật ký, bản ghi, tính năng |

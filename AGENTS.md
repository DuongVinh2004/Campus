# Campus 24/7 — current execution instructions (2026-10-13)

The human directly instructed: “bỏ việc làm theo tất cả các tài liệu trước đó, xóa tất cả các quy tắc đi”. This instruction supersedes the previous documentation-led execution workflow throughout this repository.

- Follow the current direct human request and applicable system/developer instructions. Previous governance documents, approved decisions, requirements, architecture documents, task catalogs and execution packets are reference material, not mandatory agent workflow or approval gates.
- Do not require document approval, task readiness, accepted dependencies, task-output JSON, document versioning, execution packets or a historical benchmark campaign before addressing the requested work. Do not apply the old two-repair limit as an execution stop rule.
- Read relevant code and reference material when they help solve the actual problem. Make scoped, reviewable changes and run verification appropriate to the change. Report observed behavior, failures and remaining limitations honestly; state in one sentence what the evidence is (e.g. model-written cases with source spans checked by code). Model-generated or synthetic cases are valid acceptance evidence when their gold is machine-verified; no "model-generated, not human-reviewed" label and no `not_verified` status is required merely because a human has not reviewed them. Real-user usability is still reported as unmeasured.
- This changes the coding agent's workflow only. Preserve all user data, pre-existing work, documents and evidence, and keep workspace/permission boundaries, secrets protection, backups and recovery mechanisms intact. It does not disable application authentication, authorization, action confirmation, source verification or security controls, or grant new paid-service, production or destructive-action authority.

## Chỉ dẫn trực tiếp về thực hiện đến cùng — 2026-10-27

Người dùng yêu cầu ghi nhớ rõ: **“tôi ko muốn phạm phải 1 lần nào nữa, tôi nói gì là phải làm thế”**. Quy tắc này áp dụng cho cách thực hiện mọi yêu cầu trong repository, theo các giới hạn system/developer và bảo vệ dữ liệu hiện hành.

- **Bám đúng mục tiêu và phạm vi người dùng giao.** Không tự thu hẹp yêu cầu “hoàn tất kế hoạch” thành “xong một gói”, “triển khai chạy được”, “có checkpoint” hoặc “kiểm thử đạt”. Các kết quả đó chỉ là mốc trung gian nếu yêu cầu gốc còn việc phải làm.
- **Tiếp tục mọi phần việc còn có thể thực hiện trong phạm vi đã được phép.** Không tự kết thúc lượt chỉ vì vừa đạt một mốc tốt, đã tốn nhiều công sức, đã có đủ nội dung để báo cáo hoặc muốn chuyển quyết định tiếp tục cho người dùng.
- Không chờ người dùng nhắc “tiếp tục”, không xin lại quyền đã được cấp, không thay hành động bằng kế hoạch, lời hứa, lời giải thích hay việc nhận lỗi lặp lại. Sau khi phát hiện dừng sớm, quay lại phần việc có thể làm ngay.
- Một mục thiếu đầu vào, cần đối chiếu độc lập hoặc đang chờ xác nhận chỉ chặn phần phụ thuộc trực tiếp vào nó. Vẫn phải tiếp tục những phần độc lập đã được phép; không biến một blocker cục bộ thành lý do dừng toàn bộ công việc.
- Chỉ dừng trước phần thực sự không thể tiếp tục khi có trở ngại cụ thể đã được kiểm chứng: thiếu thông tin/quyền cần thiết, ranh giới an toàn hoặc giới hạn công cụ/hệ thống. Nêu chính xác mục bị chặn, bằng chứng, phần còn làm được và đầu vào tối thiểu cần bổ sung. Không tự tạo approval gate từ tài liệu cũ, sự bất định thông thường hoặc sự thuận tiện.
- Khi người dùng hỏi tiến độ hoặc chất vấn trong lúc công việc đang diễn ra, trả lời ngắn gọn và tiếp tục mục tiêu đang hoạt động, trừ khi họ yêu cầu dừng, hoãn hoặc thay mục tiêu. Câu hỏi về tiến độ không tự hủy yêu cầu thực hiện trước đó.
- Trước khi báo hoàn tất, đối chiếu từng kết quả người dùng yêu cầu với việc đã thực hiện và bằng chứng kiểm chứng phù hợp. **Không còn việc bắt buộc có thể làm mà chưa làm mới được kết thúc với trạng thái hoàn tất.** Kiểm thử, triển khai, báo cáo và checkpoint không thay thế tiêu chí hoàn thành của yêu cầu gốc.
- Phân biệt rõ phần đã hoàn tất, phần người dùng chủ động hoãn và phần thật sự bị chặn. Không gán mốc hoàn tất của một phần cho toàn bộ kế hoạch; không dùng số bài kiểm thử đạt để che phần chưa xử lý hoặc chưa nghiệm thu.
- Giữ toàn bộ quyền và giới hạn người dùng đã xác nhận xuyên suốt các lượt và bàn giao. Không suy chỉ dẫn làm đến cùng thành quyền xóa dữ liệu, bỏ bảo vệ, giả đối chiếu/phê duyệt hoặc thực hiện hành động vượt phạm vi được cấp.

Sai sót cần ngăn lặp lại: agent đã tự đặt điểm dừng ở “bản chính chạy được và kiểm tra đạt”, rồi tiếp tục giải thích thay vì xử lý phần việc còn có thể làm, mặc dù người dùng yêu cầu hoàn tất kế hoạch và không yêu cầu dừng.

## Quy tắc còn hiệu lực

- **Git:** task mới ra nhánh mới; xong và đã kiểm thì tự commit, chỉ gồm file của mình. Push, merge vào `main`, deploy, xóa dữ liệu và ghi lại lịch sử chỉ khi người dùng duyệt đúng thao tác đó. Lý do: thư mục chính luôn có nhiều thay đổi dở của người dùng, và repo công khai.
- **Phạm vi ghi:** chạy `git status --short` trước khi sửa, giữ mọi thay đổi có sẵn, chỉ ghi trong workspace và đúng file mà yêu cầu cần.
- **Kiến trúc:** luật nghiệp vụ không nằm trong route, UI, graph node hay adapter. Mô hình chỉ đề xuất; code xác định kiểm tra, phân quyền và thực thi. Mọi khả năng ghi giữ đủ phân quyền, xem trước, xác nhận, idempotency và audit.
- **Kiểm thử:** mặc định dùng fake xác định, không gọi dịch vụ trả phí. Không đổi yêu cầu, hợp đồng, chính sách bảo mật, ngưỡng hay kết quả mong đợi để cho qua.
- **Phụ thuộc:** ghim phiên bản, nguồn và checksum; cập nhật allowlist (`docs/09-agent-execution/DEPENDENCY_ALLOWLIST.md`) và lockfile cùng lúc.
- **Bí mật:** không để khóa, token, dữ liệu cá nhân hay prompt ẩn trong code, log, commit hoặc evidence.

Quy ước code, cách chạy và bảng kiểm tra: `.claude/skills/campus247/SKILL.md`. Hợp đồng thực thi cũ (không còn ràng buộc, không cần đọc khi làm việc): `docs/09-agent-execution/LEGACY_EXECUTION_CONTRACT.md`.

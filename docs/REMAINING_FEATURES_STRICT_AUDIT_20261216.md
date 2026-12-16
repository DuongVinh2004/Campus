# Kiểm định nghiêm ngặt các tính năng còn lại — 16/12/2026

Nhánh `test/remaining-features-strict-audit`, tạo từ `ed36360` (kiểm định 4 tính năng cốt lõi, đã merge vào `main` qua PR #84). Bốn tính năng cốt lõi đã kiểm ở [CORE_FEATURES_STRICT_AUDIT_20261215.md](CORE_FEATURES_STRICT_AUDIT_20261215.md); báo cáo này phủ mọi tính năng còn lại.

**Bằng chứng là gì:** điểm kiểm do mô hình viết. Mỗi điểm kiểm gửi request thật tới runtime 8015 (dữ liệu học kỳ mẫu `DEMO-2026HK1-01`) hoặc tới một host học tập cô lập. Kết quả được so bằng code với quy tắc mong đợi (mã HTTP, mã lỗi, nội dung trả về, dữ liệu của người khác không lộ).

- Không có lượt hỏi trợ lý nào; harness không gửi câu hỏi chat.
- Mọi phần đã kiểm đều chạy tất định: thủ tục, mô phỏng quy định, gợi ý tutor theo mẫu.
- Không gọi API trả phí.

Mức dùng được với người dùng thật **chưa đo**.

## Cách kiểm

1. **Harness API** `scripts/qa/remaining_features_strict_audit.py` (`--only <phần>`). Kết quả ghi ra `infra/local/qa-remaining-features/<lần chạy>/result.json`.
   - Dữ liệu tạo ra mang nhãn `[KIỂM ĐỊNH TÍNH NĂNG CÒN LẠI 16/12]` và được giữ lại.
   - Các cờ tính năng đang tắt trên 8015 được bật cho lần chạy qua API quản trị (xem trước, rồi xác nhận). Cuối lần chạy, đúng những override đó được gỡ; cờ đã được kiểm là trở về mặc định.
2. **Quét mọi route** (`SWEEP`):
   - Dựng mọi router của gói `presentation` với service giả để lấy danh mục 445 route; 383 route được mount trên 8015.
   - Gửi từng route khi chưa đăng nhập, với kiểu sai, query rác và trường dài 70 000 ký tự, dưới 4 vai trò.
   - Gửi lệnh ghi từ origin lạ.
3. **Host học tập cô lập** cho các tính năng theo lớp.
   - Trên 8015, mọi lớp đều tắt các tính năng: phiếu ý kiến trang, ghi chú phiên bản, phiếu cuối giờ, thẻ ý tưởng, bản văn bản dễ đọc, luyện tập, tutor, bản đồ nắm vững.
   - Vì vậy chúng được kiểm trên host riêng: `scripts/learning_features_rehearsal.py seed/serve`, bundle `learning-features-20261216-04`, cổng 8035, 2 PDF bài giảng thật.
4. **Test đơn vị/API** cho từng quy tắc đã sửa.

## Kết quả cuối (sau khi sửa, runtime đã khởi động lại với mã mới)

| Phần | Lần đầu | Lần cuối | Nội dung chính đã kiểm |
|---|---|---|---|
| Phòng học (`OPS-ROOMS`) | 54/54 | **54/54** | Xem trống/bận, đặt phòng theo vai trò, phòng giữ cho giảng viên, xung đột với thời khóa biểu, duyệt/từ chối có lý do, không duyệt lại |
| Thời khóa biểu (`OPS-SCHEDULE`) | 10/12 | **35/35** | Khoảng ngày sai, năm 1/9999 (trước: 500), sự kiện cá nhân, ký tự điều khiển (trước: lưu NUL), xuất ICS escape đúng, IDOR |
| Thông báo trong ứng dụng | 12/12 | **12/12** | Chỉ thấy của mình, đánh dấu đã đọc, IDOR |
| Hồ sơ hỗ trợ (`OPS-TICKETS`) | 59/61§ | **62/62** | Tạo/xem trước/xác nhận, khóa idempotency, tệp đính kèm (giới hạn 10 khi tải song song — trước: vượt), hàng đợi theo trạng thái lạ (trước: 200 im lặng), tên tệp tải về |
| Quản trị tài khoản (`OPS-ADMIN`) | 27/28 | **28/28** | Khóa/mở có xác nhận; giảng viên khóa được (trước: không); quản trị viên không khóa được nhau |
| Quét mọi route (`SWEEP`) | 1/3 | **3/3** | Không 5xx; không route riêng tư nào trả 2xx cho khách (trước: `availability` lộ số liệu vận hành); ghi từ origin lạ bị chặn |
| Thông báo của trường (`ANN`) | 50/50* | **50/50** | Đối tượng nhận, duyệt hai người, sửa đổi có xác nhận, thu hồi, xác nhận đã đọc, thống kê k ≥ 5 |
| Đọc học liệu (`LEARN`) | 45/48† | **49/49** | Quyền theo lớp, phiên bản, trang, tìm kiếm, tải về, IDOR |
| Tính năng theo lớp (`LEARNCLASS`, 8035) | 25/38 | **68/68** | Phiếu cuối giờ, phiếu ý kiến trang (năm 1/9999 trước: 500; cửa sổ 400 ngày trước: nhận), thẻ ý tưởng, luyện tập (số liệu từng câu ẩn khi < 5 người trả lời), ghi chú phiên bản, tutor (bật/tắt, gợi ý không lộ đáp án), khái niệm, bản đồ nắm vững (ẩn khi lớp < 5; CSV chặn công thức) |
| Mô phỏng quy định (`POLICY`) | 21/23 | **45/45** | Ngày `as_of` sai (trước: 500 và rớt kết nối), quyền soạn/duyệt, bản nháp sai mã hay lồng 3000 tầng (trước: lưu được/500), vectors của luật không có (trước: 200) |
| Thủ tục có hướng dẫn (`PROC`) | 25/26† | **26/26** | Bắt đầu, điền, xem trước, xác nhận thành một hồ sơ, xung đột phiên bản, chữ tự do chỉ đề xuất, chèn lệnh không gửi gì |
| Nhắc việc hằng ngày (`NUDGES`) | 12/12 | **12/12** | Chỉ của mình, tùy chọn sai 422 |
| Đăng nhập (`AUTH`) | 12/13‡ | **13/13** | Câu trả lời giống nhau cho tài khoản không có và mật khẩu sai; origin lạ; cookie HttpOnly + SameSite=Strict + 1 giờ; token giả; đăng xuất hủy token; giới hạn đoán mật khẩu (trước: vượt được, xem dưới) |
| Quyền riêng tư (`PRIVACY`) | 8/10 | **15/15** | Thông báo công khai; đồng ý và yêu cầu chỉ của mình (trước: mọi tài khoản thật bị từ chối) |
| Quản trị kho tri thức (`KNOWLEDGE-ADMIN`) | 27/27 | **27/27** | Chỉ quản trị viên; 10 loại URL nguy hiểm (http, IP nội bộ, metadata cloud, `file:`, `javascript:`, có mật khẩu, cổng lạ, tên miền giả) bị từ chối ở cả nguồn crawl lẫn URL tài liệu — chỉ gửi request bị từ chối, không tạo nguồn |
| Lịch sử hội thoại (`HISTORY`) | 10/12‡ | **14/14** | Người khác không đọc/đổi tên/xác nhận được; payload sửa sau khi xem trước bị từ chối; query sai 422 |

Tổng lần cuối: **445/445** trên 8015 (`full-02` cho các phần khác OPS, `ops-03` cho OPS sau lần sửa cuối) và **68/68** trên host học tập cô lập (`lc-05`).

\* Phần thông báo chạy lần đầu khi bản sửa đã có trong mã; các lỗi của nó (xem dưới) được tìm bằng test đơn vị và đọc mã trước đó.
† Lỗi ở lần đầu là của harness (dùng sai số thứ tự trình chiếu, chấp nhận 410), không phải của sản phẩm.
‡ Lần chạy `auth-01` dừng giữa phần AUTH vì harness đặt cookie có ký tự không phải ASCII, và AU1 so cả `request_id`; con số AUTH lấy từ `auth-02`. Hai lỗi đầu của HISTORY là của harness: `client_id` phải là UUIDv7.
§ Một trong hai lỗi là harness quá khắt khe (T13e cấm dấu nháy trong tên tệp; nay kiểm `Content-Disposition` được mã hóa phần trăm).

Số điểm kiểm của một phần thay đổi giữa các lần chạy vì tôi thêm điểm kiểm khi tìm ra lỗi mới.

## Lỗi tìm thấy và đã sửa

| # | Mức | Tính năng | Lỗi | Sửa |
|---|---|---|---|---|
| 1 | Cao | Đăng nhập | Bộ đếm "5 lần sai/phút cho mỗi tài khoản" nằm trong bộ nhớ từng tiến trình. Runtime chạy `--workers 2`, nên sau 6 lần sai mật khẩu đúng vẫn vào được; giới hạn thực tế là 5 × số worker. | `infrastructure/identity/login_throttle.py`: một bộ đếm dùng chung qua file SQLite trong thư mục identity. Tên tài khoản chỉ lưu dạng HMAC; lỗi lưu trữ thì từ chối đăng nhập. Gắn ở `LocalCampusIdentityAdapter`. |
| 2 | Cao | Quyền riêng tư | Kho đồng ý và kho yêu cầu chỉ nhận danh tính tổng hợp. Mọi tài khoản thật trên 8015 nhận 422/403 khi ghi đồng ý hay gửi yêu cầu. | Nhận mọi phiên còn hạn, đúng tenant, có session; mỗi người chỉ thấy bản ghi của mình. Thêm `GET /v1/privacy/requests` (yêu cầu của tôi). Câu "đang chờ cán bộ xác minh" sửa thành lời thật: quy trình của trường chưa nối với hệ thống. |
| 3 | Cao | Quyền riêng tư (web) | Trang cũ `ExistingPrivacyPage` (chỉ hiện khi không ở chế độ knowledge platform) bịa sẵn một yêu cầu "đã hoàn tất". Nút xóa dữ liệu gửi loại `DELETE_DATA` mà API không nhận, nuốt lỗi, rồi vẫn hiện "đang xử lý". | Chỉ hiện yêu cầu thật; gửi `DELETION`; lỗi thì báo, không giả thành công. Không bịa thông báo khi API không đọc được. Trang thật trên 8015 (`OperationalPrivacy`) không có lỗi này. |
| 4 | Cao | Trang trạng thái | `GET /v1/knowledge/platform/availability` trả cho khách chưa đăng nhập cả bộ đếm dùng mô hình và tồn đọng nguồn. | Khách và người không phải quản trị chỉ nhận `ready`, `answering_available`, `serving_documents`, `generation`, `message`, `identity`. |
| 5 | Trung bình | Lịch, đặt phòng | Ngày năm 1 hoặc 9999 làm vỡ phép tính giờ, trả 500. | Năm ngoài 2000–2200 trả 422 `INVALID_DATETIME`. |
| 6 | Trung bình | Hàng đợi hồ sơ | Lọc theo trạng thái không có trả 200 với danh sách rỗng. | 422 `INVALID_STATUS`. |
| 7 | Trung bình | Quản trị tài khoản | Không khóa được tài khoản giảng viên. | Giảng viên thuộc nhóm khóa được; quản trị viên vẫn không. |
| 8 | Trung bình | Tệp đính kèm | Nhiều lần tải cùng lúc vượt giới hạn 10 tệp mỗi hồ sơ. | Đếm lại trong transaction → 409 `ATTACHMENT_LIMIT`. |
| 9 | Trung bình | Lịch cá nhân | Lưu cả ký tự điều khiển (NUL, ESC…), rồi đi vào file xuất. | 422 `INVALID_TEXT`; tab và xuống dòng vẫn cho phép (file ICS đã escape). |
| 10 | Trung bình | Thông báo | Sửa đổi với kiểu sai (tiêu đề là số, link là chuỗi…) trả 500. Năm 1/9999 trả 500. Xác nhận đã đọc một thông báo đã thu hồi vẫn được. | 422 `ANNOUNCEMENT_INVALID`; năm ngoài 2000–2200 là `DATETIME_INVALID`; thông báo đã thu hồi trả 404. |
| 11 | Trung bình | Học liệu | Mốc thời gian năm 1/9999 trả 500. Cửa sổ phiếu ý kiến mở được tới 400 ngày, và mở rồi thì không sửa hay đóng sớm được. | 422 `INVALID_TIMESTAMP`; cửa sổ tối đa 180 ngày (`FEEDBACK_INVALID_CUTOFF`). |
| 12 | Trung bình | Luyện tập | Lớp từ 5 sinh viên trở lên vẫn hiện tỉ lệ đúng của câu chỉ 1–4 người trả lời, suy ra được kết quả cá nhân. | Câu có dưới 5 người trả lời hiện `"<5"`, không có tỉ lệ (quy tắc k ≥ 5 theo từng con số). |
| 13 | Trung bình | Bản đồ nắm vững | Nhãn khái niệm bắt đầu bằng `=` đi nguyên vào CSV, thành công thức khi mở bằng bảng tính. | Thêm `'` phía trước như file xuất nhật ký kiểm toán. |
| 14 | Trung bình | Mô phỏng quy định | `as_of` = `x`, `2026-13-01`, năm 1/9999 hoặc giờ không có múi giờ trả 500 và rớt kết nối. | 422 `DATE_INVALID` ở cả ba route. |
| 15 | Trung bình | Soạn quy định | Bản nháp có mã sai định dạng (500 ký tự, có dấu, `../`) vẫn lưu được. Biểu thức lồng 3000 tầng làm hỏng lúc lưu (`RecursionError`). | Mã theo đúng quy tắc của luật đã phát hành; độ sâu tối đa 64 (đếm không đệ quy) → 422 `RULE_DRAFT_INVALID`. |
| 16 | Thấp | Soạn quy định | Vectors của luật hoặc phiên bản không có trả 200 rỗng. | 404 `RULE_NOT_FOUND`. |

Mỗi lỗi có test đơn vị hoặc API đi kèm:

- `tests/campus_ops/test_remaining_audit_20261216.py`
- `tests/announcements/test_remaining_audit_20261216.py`
- `tests/learning_entry/test_remaining_audit_learning_20261216.py`
- `tests/learning_entry/test_practice_http.py`
- `tests/policy_rules/test_service_api.py`
- `tests/knowledge_platform/test_availability_public_part.py`
- `tests/knowledge_platform/test_shared_login_throttle.py`
- `tests/integration/test_privacy_requests_local_accounts.py`
- `tests/integration/test_durable_consent_storage.py`

Các bộ test chạy lại sau lần sửa cuối:

- `tests/api tests/knowledge_platform tests/announcements tests/campus_ops tests/policy_rules tests/unit/identity tests/contract` cùng các test lưu trữ quyền riêng tư: **1481 đạt**, 54 bỏ qua.
- `tests/learning_entry tests/unit/learning`: **223 đạt**, 7 bỏ qua.
- `tsc --noEmit` cho web: không lỗi. Vitest trang quyền riêng tư: 8 đạt.

**Thay đổi hành vi cần biết (lỗi 2):** `test_durable_consent_storage.py` trước đây khẳng định tài khoản không tổng hợp bị từ chối. Đó là quy tắc của giai đoạn chỉ có danh tính tổng hợp. Nay tài khoản local do chủ hệ thống cấp là người dùng của 8015 và cloud, và lịch sử hội thoại đã được mở cho họ từ trước. Tôi bỏ trường hợp đó khỏi danh sách "phải từ chối" và thêm test cho trường hợp tài khoản thật. Các điều kiện tenant, session, hạn phiên và trạng thái tài khoản vẫn giữ.

## Đã kiểm, đúng thiết kế (không sửa)

- **Thẻ ý tưởng chia sẻ với giảng viên của lớp:** được phép, vì đích chia sẻ là thành viên đang hoạt động của lớp.
- **50 buổi vắng trên 45 buổi** trong mô phỏng quy định: trả lời theo quy định (vắng trên 20 %). Các trường được kiểm từng cái, không đối chiếu chéo với nhau.
- **JSON lồng quá sâu** (5000 tầng) ở mọi route: framework trả 400, không 500.
- **Giới hạn theo IP** trên cloud (`AbuseLimiterMiddleware`, 20 lần / 300 s cho đăng nhập) cũng nằm trong bộ nhớ từng worker. Giới hạn theo tài khoản (lỗi 1) nay đã dùng chung, nên một tài khoản không thể bị đoán nhanh hơn 5 lần mỗi phút. Còn tổng số request từ một IP vẫn tính riêng theo từng worker.

## Chưa kiểm hoặc còn giới hạn

- **Route không mount trên 8015** (62/445). Chúng trả `404 "Chức năng này chưa kết nối dữ liệu vận hành."` trước khi kiểm origin, nên không ghi gì. Gồm:
  - service_operations, certificates, handovers, capabilities, knowledge-operations;
  - assistant_memory/state/tracking, case_workflow, baseline, staff_drafts/workspace, document-requests.
  - Chúng chỉ được kiểm "không 5xx" qua bản dựng có service giả, không kiểm nghiệp vụ.
- **Tính năng theo lớp trên 8015** đang tắt cho mọi lớp. Đã kiểm trên host cô lập cùng mã nguồn, không kiểm trên dữ liệu 8015.
- **Không có hàng đợi cán bộ cho yêu cầu quyền riêng tư.** Yêu cầu được ghi nhận và người gửi xem lại được, nhưng chưa ai xử lý trong hệ thống; biên nhận nói rõ điều này. Làm quy trình xử lý là tính năng mới, không nằm trong phạm vi sửa lỗi.
- **Ảnh/giọng nói, đọc to, web push, OIDC** đang tắt; không kiểm nghiệp vụ.
- **Kiểm trong trình duyệt:** chưa chạy lại cho các trang này. Lần thay đổi web duy nhất là trang quyền riêng tư cũ, không hiện trên 8015; đã kiểm bằng `tsc` và vitest.
- **Mức dùng được với người dùng thật:** chưa đo.

## Dữ liệu thử để lại trên 8015

Mọi bản ghi đều mang nhãn `[KIỂM ĐỊNH TÍNH NĂNG CÒN LẠI 16/12]` khi trường cho phép:

- sự kiện cá nhân, yêu cầu đặt phòng, hồ sơ hỗ trợ và tệp đính kèm;
- thông báo (đã thu hồi);
- yêu cầu quyền riêng tư của `sv.demo38`; đồng ý của nó đã được rút lại;
- vài bản nháp quy định sai định dạng, tạo trước khi sửa lỗi 15; không có route xóa bản nháp;
- lượt chạy thủ tục.

Runtime có thêm file `infra/local/knowledge-platform-20261023/login-throttle.sqlite3`, đã nằm trong `.gitignore`.

## Chạy lại

```powershell
.venv\Scripts\python -X utf8 scripts/qa/remaining_features_strict_audit.py --only OPS,SWEEP,ANN,LEARN,POLICY,PROC,AUTH,HISTORY
```

Host học tập cô lập (bundle mới mỗi lần, cần 2 PDF):

```powershell
$env:PYTHONPATH = "tests/learning_entry;services/worker/src"; .venv\Scripts\python -X utf8 scripts/learning_features_rehearsal.py seed --name <tên> --pdf a.pdf --pdf b.pdf
```

Sau đó chạy `serve --name <tên> --port 8035 --frontend-port 3035`, rồi `LEARN_BUNDLE=<tên>` với `--only LEARNCLASS`.

Bẫy khi chạy lại:

- Cờ tính năng được đệm 2 giây trong mỗi worker; harness chờ 2,5 giây sau khi bật.
- Test đọc file tạm cần `--basetemp` nằm trong workspace; script probe tiến trình còn cần thư mục tạm dưới `infra/local`.

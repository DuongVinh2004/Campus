# Trạng thái dự án và lộ trình tiếp theo — 18/12/2026, cập nhật 24/12/2026

## 0b. Cập nhật 24/12/2026 (mới nhất)

`main` `0d6b44b4` là bản đang chạy trên máy chủ từ 00:09 ngày 24/12. Đợt kiểm định và nâng cấp cùng ngày nằm ở [PR 144](https://github.com/DuongVinh2004/Campus/pull/144), chưa deploy: điểm theo 16 tiêu chí, bằng chứng, việc còn lại và hai thay đổi cần biết trước khi deploy ở [báo cáo 24/12](08-quality/AUDIT_REPORT_20261224.md).

Nhánh `feat/academic-records` (gồm cả phần của PR 144) thêm lớp của tôi, điểm danh, đơn xin nghỉ, sổ điểm, kết quả học tập, hồ sơ sinh viên, thông tin cá nhân và quản lý tài khoản. Mọi công tắc đang tắt; chưa đẩy lên GitHub, chưa deploy. Kết quả, chỗ làm khác kế hoạch và cách bật: [kế hoạch, mục 16](ACADEMIC_RECORDS_PLAN_20261224.md). Đợt 2 mới có khung ở mục 14.

## 0a. Cập nhật 22/12/2026

Mục này mới hơn mục 0 và các mục 1–7; chỗ nào khác nhau thì theo mục này. Số liệu lấy từ 08:00 đến 09:00 ngày 22/12 bằng `git`, `gh` và các lệnh chỉ đọc trên VM.

**Mã nguồn.** PR #116 (`7007f667`) và #118 (`2715aa98`) đã vào `main`. #118 nâng next 16.5.3, lucide-react 1.94.0 và @playwright/test 1.66.1. #116 gồm:
- Module Phòng Đào tạo: kế hoạch năm học, duyệt, lớp học phần, phân công, xếp thời khóa biểu, đăng ký học phần, chốt học kỳ, điều chỉnh buổi học. Phạm vi, căn cứ và phần chưa làm: [kế hoạch](TIMETABLE_BUSINESS_PLAN_20261221.md), mục 13.
- Thẻ xác nhận cho thao tác quan trọng, thông báo cho mọi thao tác ghi, rà lại quyền theo vai trò.

**Kiểm trước khi deploy.** Vitest 1.358 đạt; E2E qua API 268 đạt, 0 hỏng; E2E trên trình duyệt (Playwright) đủ vai trò đạt 14/14 bước. Các ca do mô hình viết, kiểm bằng mã, chạy trên bản sao dữ liệu local. Người dùng thật chưa được đo.

**Deploy 22/12 lúc 02:25–02:30.**
- Sao lưu dữ liệu: `/var/backups/campus247/campus247-backup-20261221T192525Z`; mã cũ: `/var/backups/campus247-code-before-20261222-022524.tar`.
- Bật `training.office`, `training.registration` trong profile cloud và `CAMPUS247_AGENT_TIMETABLE=on`. Frontend `frontend-knowledge-cloud-20261222-022753`.
- Sau khởi động lại: sẵn sàng sau 25 giây, 0 dòng lỗi, 1 leader, `rag_v2` ở `ready` và không stale.
- Nhập năm học 2026–2027 mô phỏng: 96 lớp học phần, 10.796/10.796 dòng lịch nối đúng. 48 lớp HK1 nối sang Học liệu; 0 buổi học được nối, vì kho Học liệu trên VM chưa có buổi nào cho các lớp này.
- So mã băm từng tệp: nội dung mã trên VM trùng `7007f667`. 4 script `.ps1` chỉ khác ký tự xuống dòng; 33 tệp không có trên VM là test, README, hạ tầng AWS (`infra/cdk`, `infra/specs`) và danh sách gói của ASR.

**Deploy giao diện 22/12 lúc 08:11–08:13 (#118).** Thay `apps/web/package.json` và `pnpm-lock.yaml`, dựng `frontend-knowledge-cloud-20261222-081146`, chỉ khởi động lại frontend. 11 trang và 16 tệp tĩnh của trang đăng nhập trả 200, 0 dòng lỗi. Bản cũ: `/var/backups/campus247-code-before-20261222-081146.tar`.

**Deploy gói Python 22/12 lúc 08:40–08:41 (#119, thay #117).** 8 gói của #117 và nhóm OpenTelemetry 1.46.1/0.67b1; không thêm hay bớt gói. Chỉ khởi động lại API: `rag_v2` sẵn sàng sau khoảng 36 giây, 0 dòng lỗi, 1 leader. Bản cũ: `/var/backups/campus247-code-before-20261222-084001.tar` và danh sách gói `/var/backups/campus247-venv-before-20261222-084001.txt`. Dependabot giờ nâng nhóm `opentelemetry-*` cùng lúc.

**VM sau deploy.** Lúc 06:54 bản cập nhật tự động của Ubuntu khởi động lại Postgres. API ghi lỗi kết nối, rồi một worker nhận lại vai trò leader sau khoảng 2 giây; API không phải khởi động lại. Sao lưu hằng đêm lúc 03:11 đã chạy. Máy được khởi động lại lúc 09:01 để áp dụng bản cập nhật hệ điều hành.

**Đợt sửa 22/12 (#122, `3361928b`), deploy lúc 10:45–10:51.** Danh sách thay đổi: mục Unreleased của [CHANGELOG](../CHANGELOG.md). CI thêm job "Backend API & Services Gates": trên Linux 2.366 test đạt; một test chỉ dành cho Windows giờ được bỏ qua ở đó.
- 62 tệp trên VM trùng mã băm với `main`; frontend `frontend-knowledge-cloud-20261222-104512`. Không có migration.
- API sẵn sàng sau 26 giây, `rag_v2` ở `ready` và không stale, 0 dòng lỗi, 1 leader.
- Bản cũ: `/var/backups/campus247-code-before-20261222-104512.tar` và `/var/backups/campus247-config-before-20261222-104512`; dữ liệu: `campus247-backup-20261222T033113Z`.
- Bản sao lưu đầu tiên bằng mã mới (`campus247-backup-20261222T034714Z`) gồm cả thư mục học liệu, không thiếu tệp.
- Trợ lý thời khóa biểu tắt từ 09:17, bật lại sau khi deploy.
- Chưa kiểm trên production bằng tài khoản đã đăng nhập. Nhắc phiếu cuối giờ và ôn tập đọc được kho Postgres, nhưng hôm nay kho chưa có phiếu hay bộ luyện tập nào để nhắc. Nhắc thi bắt đầu trước ca thi đầu tiên (05/01/2027) 96 giờ.
- Lần đo truy hồi đêm đầu tiên sẽ báo cần đặt mốc mới.

**Đợt làm nốt 22/12, nhánh `fix/remaining-20261222`.** Đã mở PR #124, chưa deploy. Mỗi việc một commit, có test đi kèm; danh sách thay đổi ở mục Unreleased của [CHANGELOG](../CHANGELOG.md).

| Mục cũ | Kết quả |
|---|---|
| A4 | Bốn trang ý tưởng và các trang luyện tập, ôn tập của Học liệu phải chờ khóa của người đang ghi. Giờ chúng đọc từ một bản chụp riêng. Chưa đo lại p95 trên production |
| A6 | Khi frontend khởi động lại, người dùng thấy trang chờ (503) thay vì lỗi 500; có `robots.txt` |
| B3 | Mỗi trang gửi CSP riêng: chỉ chạy script của chính nó. Workflow CodeQL quét Python, TypeScript và Actions, chạy lần đầu khi mở PR |
| B7 | Tiến trình con từ chối thư mục tạm nằm ngoài kho kiểm thử rồi thoát ngay, còn test đợi đến quá hạn. Test giờ dùng đúng thư mục và báo ngay lý do khi tiến trình con dừng |
| C1 | Trang quản trị có mục "Xóa và khôi phục bản ghi", chỉ dành cho quản trị hệ thống. Xóa được hồ sơ, lượt đặt phòng, phòng, thông báo, mẫu trả lời; khôi phục được các loại đó cùng học phần, buổi học, lịch thi. Luồng tự duyệt có test qua danh bạ và khóa tài khoản thật. Người duyệt duy nhất giờ cũng từ chối được tài liệu của chính mình |
| C3 | Hết trùng phòng thi trong dữ liệu mô phỏng: 6 vụ còn 0, đúng 4 lịch thi đổi phòng. Phần giảng viên được giữ nguyên: học kỳ nhập từ nguồn cũ giữ lịch như cũ và luật chỉ báo ra |
| C5 (một nửa) | Báo cáo thiếu thông tin che họ tên đầy đủ của người khác |
| C6 | Mỗi người gửi tối đa 10 báo cáo thiếu thông tin một ngày, nên một người không dùng hết hạn mức chung |
| D1, D2 | CHANGELOG ghi #116 và các thay đổi ngày 22/12; README nói đúng về phiên bản và máy chủ |
| D3 | Sửa các liên kết có đích đã đổi chỗ. Phần còn lại trỏ tới bằng chứng chỉ có trên máy chủ dự án, có ghi chú ở [docs/README.md](README.md) |

Bước dữ liệu của đợt này đã chạy trên VM ngày 23/12, được chủ dự án đồng ý: 4 lịch thi nhận phòng mới, cả ở lịch cá nhân (`seed_demo_campus.py align`) lẫn bảng của phòng đào tạo; `training_import_demo.py verify` báo hai nơi khớp nhau.

**Việc còn lại.** Đây là danh sách duy nhất. Số mục giữ như lần rà sáng 22/12 để dễ đối chiếu; mục đã xong được bỏ khỏi danh sách (A2, A3, A5, B1, B2 xong ở #122).

### A. Trợ lý

- **A1. Trợ lý hỏi lại ngành khi không cần.** Đã sửa ở PR #123 (chủ dự án duyệt ngày 22/12), chưa merge, chưa deploy. Trong 1.861 câu eval có đáp án, 38 câu bị hỏi lại thay vì được tra cứu; đây là nguyên nhân phép đo truy xuất đêm giảm từ 15/12.
- **C5 (nửa còn lại).** Số điện thoại viết tách nhóm trong câu hỏi mới vẫn được gửi tới nhà cung cấp mô hình. Sửa sẽ đổi câu hỏi mà trợ lý nhận được, nên cần đo eval và chủ dự án duyệt.
- **Mốc đo truy hồi đêm.** Sau lần chạy 02:30 ngày 23/12, đặt mốc bằng `nightly_retrieval.py adopt-baseline`. Chủ dự án quyết định; trước đó cảnh báo chất lượng còn mở.

### B. Hạ tầng

- **B4. Dọn GCP mặc định.** Mạng `default` mở SSH và RDP cho mọi nơi; VM không nằm trong mạng này (VM ở `campus247-vpc`, SSH chỉ qua IAP) nên chưa lộ gì. Tài khoản dịch vụ Compute mặc định có quyền Editor. VM chưa bật chống xóa nhầm.
- **B5. `orjson` 3.12.0** (cao nhất là critical) và **`pillow` 13.0.0** (mức vừa; mã dự án không dùng `ImageMath`): chưa có bản vá, chỉ theo dõi. Chi tiết: `tests/unit/dependency_resolution/SECURITY_UPDATE_20261222_PYTHON.md`.
- **B6. Dọn đĩa VM, chưa gấp** (đĩa dùng 36%). Bản lưu tay trước deploy khoảng 1,6 GB không có hạn giữ. `infra/local/rag-fixture` 11 GB, trong đó `runtime-acquisition-20261004` 4,9 GB không có tiến trình nào đang mở và không có trong tệp môi trường hay unit. Cụm Postgres `17-main` chạy song song với cụm của ứng dụng nhưng chỉ có cơ sở dữ liệu mặc định. Xóa hay tắt đều phải hỏi chủ dự án.

### C. Sản phẩm

- **C2.** Học liệu trên VM: 48 lớp HK1 đã nối nhưng chưa có buổi học nào; 48 lớp HK2 chưa có lớp học liệu. Tạo chúng là ghi dữ liệu production.
- **C4.** Chưa đổi được giảng viên sau khi chốt học kỳ ([kế hoạch](TIMETABLE_BUSINESS_PLAN_20261221.md), mục 13). Chưa có quy định nghiệp vụ để làm theo.
- **C7.** Đã làm 25/12/2026: PDF quét và PowerPoint của Học liệu chạy trên cloud qua dịch vụ cách ly `campus247-reader` ([thiết kế](CLOUD_OCR_WORKER_DESIGN_20261219.md)).

- **C8. Nhập từ kế hoạch giảng dạy trên VM luôn báo lỗi 422.** Máy chủ thiếu danh mục học phần và 96 PDF nguồn (khoảng 59 MB). Bản tách biệt có tệp thì chạy đúng; chép lên máy chủ cần chủ dự án duyệt. Chi tiết: [báo cáo kiểm định các module ngoài RAG, 22/12](08-quality/AUDIT_REPORT_MODULES_20261222.md).
- **C9. Nhỏ, từ cùng báo cáo.** 4 trang còn xô nhẹ khi tải; AI lỗi vẫn trừ một lượt hỏi trợ giảng; danh sách tính năng báo bộ nhớ trợ lý bật dù API chưa mở.

### E. Chưa đo

- Tải sau khi thêm module Phòng Đào tạo (con số 300–400 người đồng thời là của ngày 16/12).
- Quét DAST hoặc kiểm thử xâm nhập trên cloud.
- Người dùng thật, điện thoại thật (PWA, ghi âm, thông báo đẩy).

### F. Việc của chủ dự án

- **F1.** Đăng nhập production để kiểm từng vai, gồm cả Phòng Đào tạo và Ban Giám hiệu; nên xong trước kỳ thi demo 05/01/2027.
- **F2.** Đổi token bot Telegram bằng `@BotFather` (token từng lộ trong chat ngày 21/11, chưa có ghi nhận đã đổi), rồi thay cả `data/secrets/alert-telegram-token.key` ở local và `/etc/campus247/secrets/telegram-token` trên VM.
- **F3.** Quyết định nghiệp vụ: Q4 duyệt lịch làm việc; Q5 có mở phòng Chủ nhật không; Q6 tên đơn vị thật của HUCE.
- **F4.** Quyết định về trợ lý: Q9 nạp lại Sổ tay trang 111–112 và các đoạn bị tách dấu, bác tiền đề sai, số khẩn cấp chính thức, dọn mục "[Kiểm định]" trên VM; N2 và N3 (eval trả phí).
- **F5.** Quyết định khác: W12 nâng máy nếu cần 1.000 người; N8 giao diện tiếng Anh cho cán bộ và quản trị; N10 dọn ổ C; N11 seed lại dữ liệu demo local.
- **F6.** Đồ án: phần hành chính (lớp 0); hình `act-gap-loop` chữ 8,7 pt; câu trích trong lời cảm ơn; giá GCP lấy từ trang bên thứ ba; nguồn cho mục 3.1.1.

*Máy local:* thư mục làm việc chính ở nhánh `main`; runtime 8015 chạy bằng mã `main`, giao diện `frontend-knowledge-main-20261222-01`. Môi trường Python của máy local vẫn là bộ gói cũ.

## 0. Cập nhật 19/12/2026

Đợt "làm nốt, không cần hỏi" của chủ dự án (18/12 tối đến 19/12 sáng). Mục 0 này mới hơn các mục 1–7 bên dưới; chỗ nào khác nhau thì theo mục 0.

**Mã nguồn.** Merge thêm 12 PR, không còn PR mở. Tag `v0.1.0` (bản phát hành đầu tiên, xem `CHANGELOG.md`) gắn trên commit merge của #112; #113 merge sau đó.

| PR | Nội dung |
|---|---|
| #102 | N6: header trên cloud gửi mỗi loại một lần, bỏ header `Server` |
| #103 | N9: trang kho tri thức ghi trạng thái bằng chữ thay cho mã thô |
| #104 | Q3: profile cloud bật Web Push |
| #105 | N4: tiêu đề tài liệu được thêm lại khoảng trắng bị mất khi trích xuất (gây sự cố, đã sửa ở #111) |
| #106 | N1: lịch sử hội thoại không lưu số điện thoại viết tách nhóm ("0912 558 048"); số của nguồn chính thức được trích vẫn giữ |
| #107 | N7: bớt giật bố cục. CLS: `/chat` 0,199 → 0,022; `/knowledge/documents` 0,224 → 0,011; `/rooms` (cán bộ duyệt) khoảng 0,11 → 0,010 |
| #108 | Timer `campus247-compact` nén các bản ghi kế toán mô hình lúc 04:20 hằng ngày |
| #109 | Mùa thi trên trang Lịch học và trang chủ; HK2 2026–2027 trong `demo_semester.py` |
| #110 | Đồ án mục 6.4.1: ghi tên mô hình giám khảo (`gemini-3.8-flash-high`, lấy từ nhật ký gọi của 9router) |
| #111 | Sửa sự cố 19/12 (bên dưới) và lỗi tranh nhau tạo khóa VAPID |
| #112 | Phát hành 0.1.0: `CHANGELOG.md`, `SECURITY.md`, tài liệu này, thiết kế worker OCR, hình ERD của đồ án |
| #113 | Watchdog báo khi runtime tri thức không chuẩn bị được release hoặc RAG v2 warm-up chưa đạt (bài học của sự cố bên dưới) |

**Deploy 19/12 lúc 01:56–02:01** (script `deploy_20261219.sh` chạy bằng `systemd-run`, log `/var/tmp/deploy-20261219.log`):
- Sao lưu dữ liệu bằng `backup.py` (143 s), sao lưu 42 tệp mã bị thay, `campus247.env` và `Caddyfile`.
- Thay 50 tệp mã, từ `967aba0` lên `b3d3a08`. Sáu tệp lệch cũ (script `.ps1`, tài liệu GCP) vẫn để nguyên như lần trước.
- Đặt `CAMPUS247_WEB_PUSH_SUBJECT=https://campus247.duckdns.org`. `/v1/features` báo `notifications.web_push: true`; khóa VAPID được tạo với quyền 0600.
- HK2: `seed_demo_campus.py align` thêm 5.302 dòng lịch HK2. Chạy lại lần hai không thêm dòng nào; `verify` đạt.
- Caddyfile lấy từ `infra/cloud/Caddyfile.example`, qua `caddy validate`. Header của `/login`: HSTS, `nosniff`, `Referrer-Policy`, CSP, `Permissions-Policy` và `X-Frame-Options`, mỗi loại một lần; không còn `Server`.
- Timer nén chạy thử ở chế độ không ghi: lần chạy 04:20 sẽ nén khoảng 217.000 tệp. Hai thư mục mới nhất giữ 5.000 bản ghi mỗi loại.

**Sự cố 02:00–02:07.**
- *Hiện tượng.* Sau khi khởi động lại, runtime tri thức không chuẩn bị được release: `RELEASE_PREPARE_FAILED`, `rag_v2.warm: failed`, `stale: true`. Trong 7 phút trợ lý trên cloud không có dữ liệu để trả lời.
- *Nguyên nhân.* #105 thêm khoảng trắng vào tiêu đề ngay trong model metadata. Model này cũng dùng để tính lại mã băm metadata đã duyệt (`metadata_binding`). Vì vậy 8/321 phiên bản có tiêu đề bị dính chữ (đo trên DB local) không còn khớp mã băm đã duyệt và bị loại.
- *Khắc phục.* Lúc 02:07, đưa sáu tệp của #105 trên VM về bản 18/12; hệ thống chạy lại bình thường. #111 sửa tận gốc: chỉ thêm khoảng trắng khi hiển thị, giữ nguyên tiêu đề đã lưu và mã băm. Có test tái hiện lỗi: test này hỏng trên mã cũ và đạt trên mã mới.
- *Lỗi thứ hai cùng lần khởi động.* Hai worker API cùng tạo khóa VAPID nên một worker lỗi `FileExistsError` và API dừng; systemd tự khởi động lại sau 20 s. #111 sửa lỗi này.
- *Bài học.* `/health/ready` vẫn báo `ready` trong lúc runtime tri thức hỏng, nên script deploy cũ không phát hiện. Script deploy bản sửa có kiểm `rag_v2.warm`, `stale` và bảng `knowledge_runtime_ack`, và tự quay lại bản trước nếu không đạt. Watchdog kiểm các chỉ số này từ #113.

**Deploy bản sửa lúc 02:22.** Thay 7 tệp lên bằng `main` `2c2a317`, dùng script `hotfix_20261219.sh`.
- Sau khi khởi động lại: `rag_v2` ở trạng thái `ready`, `stale: false`, snapshot `complete`, generation 31; bảng ack có release, không có lỗi.
- 0 lỗi warmup, 0 dòng error/traceback, đúng 1 leader; `/login`, `/chat` và `/knowledge/documents` đều trả 200.
- Kiểm kê mã băm sau đó: mọi tệp mã trên VM trùng với `2c2a317`, chỉ còn 6 tệp lệch cũ.
- Lần chạy đầu lúc 02:19 bị script tự quay lại bản trước, dù các chỉ số đều đạt, vì mẫu so khớp trong script viết sai (`release=t` thay cho `release=true`). Đã sửa mẫu rồi chạy lại. Trong cả hai lần, mỗi lần khởi động lại làm API ngừng khoảng 30–40 giây.

**Nén bản ghi lần đầu, 04:25.** `campus247-compact` chạy thật thành công: 221.548 tệp trong 14 nhóm được nén thành tar.gz theo ngày. Mỗi tệp được kiểm trước khi xóa bản gốc. Đĩa đang dùng 35%.

**Deploy #113 lúc 10:21.** Thay 2 tệp: `infra/cloud/watchdog.py` và `presentation/health.py`. Sau khi khởi động lại:
- `rag_v2` ở trạng thái `ready`, không stale; bảng ack có release, không có lỗi.
- `/health/ready` liệt kê `knowledge-release: ready`.
- Watchdog chạy dưới user `campus247` đọc đủ 7 chỉ số, tất cả đạt. Các lượt chạy theo timer sau đó không gửi gì, và trạng thái lưu có thêm `watchdog_rag_warm` và `watchdog_knowledge_release` ở `OK`.
- Mọi tệp mã trên VM trùng với `main` `062f64f`.

**Bật Telegram cho watchdog trên VM, 15:26.** Trước đó `/etc/campus247/alerts.env` chỉ là bản mẫu, không gán biến nào, nên cảnh báo chỉ ghi vào journal. Chủ dự án đồng ý đưa token bot lên VM. Đã làm:
- Token đặt ở `/etc/campus247/secrets/telegram-token` (0600, `campus247`); thư mục `secrets` 0750 `root:campus247`.
- `alerts.env` (vẫn 0640 `root:campus247`) giờ đặt `CAMPUS247_ALERT_TELEGRAM_TOKEN_FILE` và `CAMPUS247_ALERT_TELEGRAM_CHAT_ID` (chat riêng của chủ dự án, cùng chat với bot ở local). Bản cũ lưu ở `/var/backups/alerts.env.before-telegram-20261219-152629`.
- Kiểm: chạy dưới user `campus247` với đúng tệp env mà unit watchdog nạp, notifier gồm `LogNotifier` và `TelegramNotifier`; một tin thử gửi qua kênh Telegram được Telegram trả 200. Các lượt watchdog sau đó thành công, không có dòng `alert_channel_skipped` hay `alert_send_failed`; 7 luật ở `OK`.
- Unit `campus247-alert@` (báo khi một dịch vụ rơi vào failed) nạp cùng tệp nên cũng gửi Telegram. Tiến trình API không nạp tệp này.

**Quyết định đã tự đưa ra vì chủ dự án dặn không cần hỏi:**
- Q7: giữ cả hai đường xin giấy xác nhận như hiện nay.
- Q8: lịch sử hội thoại vẫn chỉ dành cho sinh viên.
- Q3: dùng trang của hệ thống làm subject cho Web Push.
- HK2: seed lên VM bằng `align` (sau khi đã sao lưu, có biên nhận).

**Còn mở:** đã gom vào danh sách ở mục 0a.


Đây là điểm vào hiện hành để nắm toàn bộ dự án. Bản 15/12 (`PROJECT_STATUS_AND_ROADMAP_20261215.md`) chỉ nằm trên nhánh `docs/status-roadmap-20261215`, chưa từng merge; tài liệu này thay nó. Báo cáo kiểm định [17/12](08-quality/AUDIT_REPORT_20261217.md) và [bàn giao 14/12](08-quality/HANDOFF_20261214.md) giữ nguyên làm bằng chứng.

Nguồn số liệu: `git` và `gh` trên repo chính thức; log deploy `/var/tmp/deploy-20261218.log` trên VM; các lệnh chỉ đọc lên máy chủ sau deploy (`GET /login`, `/v1/features`, `/health/ready`, header của `/login`); bảng băm từng tệp trên VM so với `main`. Khả năng dùng với người dùng thật **chưa được đo**.

## 1. Tóm tắt

- **Mã nguồn.** `main` = `967aba0`. Không còn PR mở. Hôm nay merge 7 PR (#93, #94, #95, #97, #98, #99, #100) và đóng 5 PR Dependabot đã được thay thế.
- **Bản chạy thật.** https://campus247.duckdns.org chạy đúng mã của `main` (deploy 18/12 lúc 19:10). 69/71 cờ tính năng bật; chỉ tắt Web Push và SSO (OIDC).
- **GCP.** Chỉ còn VM `campus247-server`. Bốn VM đo tải đã dừng (staging và 3 máy tạo tải) cùng đĩa của chúng đã được xóa theo duyệt của chủ dự án.
- **Còn mở.** Các quyết định của chủ dự án ở mục 4.1, hai trở ngại kỹ thuật đã xác minh ở mục 4.2, và các mục chờ tác giả của báo cáo đồ án ở mục 4.3.
- **Mốc dữ liệu demo.** Buổi học cuối của HK1 là 20/12/2026, lịch thi từ 05/01 đến 16/01/2027. Cần chuyển sang mùa thi và HK2 trước 05/01 (mục 5, giai đoạn 1).

## 2. Việc đã làm ngày 18/12/2026

| PR | Nội dung | Kiểm tra |
|---|---|---|
| #94 | Vá cảnh báo Dependabot: `ws` 8.23.0 (high, chỉ dùng khi phát triển), `katex` 0.18.2 (low) | CI 6/6; vitest 1.199 đạt; ghi chép ở `tests/unit/dependency_resolution/SECURITY_UPDATE_20261218.md` |
| #93 | Lịch làm việc demo có đủ ngày nghỉ năm 2027 (Tết 04–10/02, Giỗ Tổ 16/04, nghỉ bù 03/05, 27/07, 02–03/09, 24/11); vẫn là `DEMO_UNAPPROVED` | CI 6/6 |
| #95 | Trích dẫn đọc trong vòng 3 giây sau một lần kiểm phát hành không còn dùng bằng chứng cũ khi vừa có quyết định edition hoặc quan hệ mới; trả `EDITION_DECISIONS_CHANGED` | Test Postgres thật: trên `main` cũ hỏng ở dòng 99, sau khi sửa đạt 6/6 |
| #97 | Bốn gói Python của #81 (langchain-core 1.8.5, uvicorn 0.55.0, httpx 0.29.0, openai 3.60.0), cổng phụ thuộc gắn với `uv.lock` mới (`DIRECT-HUMAN-2026-12-18-PYTHON-UPDATES-001`) | Cổng phụ thuộc đạt; 34 test của cổng đạt; CI 6/6 |
| #98 | Nhánh từ khóa của kho tri thức (tìm kiếm cho cán bộ và agent, xem trước phát hành) xếp hạng bằng BM25 thay cho `ts_rank_cd`. Trợ lý chat (RAG v2) không đổi | 188 câu có đáp án chuẩn kiểm bằng mã: tài liệu đúng lọt vào top 20 từ khóa tăng từ 0,851 lên 0,947; lọt vào 5 đoạn gửi reranker tăng từ 0,915 lên 0,936; đọc toàn kho p50 giảm từ 670 xuống 184 ms. `tests/knowledge_platform` có test Postgres thật: 574 đạt |
| #99 | Nhóm gói npm (next 16.5.1, @playwright/test 1.66.0, lucide-react 1.92.0, postcss, @types/react), cùng override để cả ứng dụng chỉ dùng một bản `katex` 0.19.1 | `tsc` sạch; vitest 215 tệp, 1.199 test đạt; `next build` đạt; `pnpm audit` không còn lỗ hổng |
| #100 | Nguồn báo cáo đồ án tốt nghiệp (`docs/thesis/`) | Chỉ thêm tệp trong `docs/thesis/` |

PR đóng vì đã có PR thay: #81 (thay bằng #97), #96 (thay bằng #99). Dependabot tự đóng #85, #86, #87.

**orjson (mục N5 của báo cáo 17/12) chưa nâng được.** `orjson` 3.12.0 dính PYSEC-2026-4403 đến 4406. OSV ghi bản cuối còn lỗi là 3.13.0, cũng là bản mới nhất trên PyPI, nên chưa có phiên bản nào gỡ được các cảnh báo này. Mã dự án không gọi `orjson`; chỉ thư viện client của `langsmith` và `langgraph-sdk` dùng nó.

### Deploy lên cloud (18/12, 19:05–19:10)

1. Sao lưu dữ liệu bằng `infra/cloud/backup.py` (giống bản sao lưu hằng đêm, 157 giây): `/var/backups/campus247/campus247-backup-20261218T120547Z`, gồm `pg_dump` và 13 kho SQLite.
2. Sao lưu 74 tệp mã sắp bị thay: `/var/backups/campus247-code-before-20261218-190546.tar`. Lưu kèm tệp môi trường (`campus247-env-before-…`) và danh sách gói Python đang dùng (`campus247-venv-before-…txt`).
3. Gửi 88 tệp mã thay đổi từ `c487b30` (bản deploy trước) đến `main`, gồm các sửa lỗi của đợt kiểm định 17/12 (PR #92) và toàn bộ PR hôm nay.
4. Build frontend mới `frontend-knowledge-cloud-20261218-190824` (`pnpm install --frozen-lockfile`).
5. `uv sync --frozen --no-dev --inexact`: đúng 4 gói Python đổi phiên bản.
6. Khởi động lại API và frontend. Sẵn sàng sau 25 giây; 0 dòng lỗi hoặc traceback; 1 lần `leader_acquired`; `/login`, `/chat`, `/schedule`, `/knowledge/documents`, `/staff`, `/learning` đều trả 200.

Kiểm sau deploy: mọi tệp mã đã đổi trên VM có mã băm trùng với `main`. Còn 6 tệp lệch từ trước, không tham gia lúc chạy: 4 tệp `scripts/*.ps1` khác kiểu xuống dòng, cùng `infra/gcp/README.md` và `infra/gcp/variables.tf`. Cách khôi phục bản trước ghi ở đầu script deploy: giải nén tar `code-before`, chạy lại `uv sync`, trả `CAMPUS247_FRONTEND_NAME` cũ về rồi khởi động lại.

**Chưa kiểm trên cloud với người đã đăng nhập:** tìm kiếm tri thức BM25, các màn hình sửa theo kiểm định 17/12. Claude không nhập mật khẩu production; chủ dự án cần tự đăng nhập để kiểm.

## 3. Trạng thái hiện tại

### 3.1 Mã nguồn và GitHub

| Mục | Trạng thái |
|---|---|
| `main` | `967aba0`. Bảo vệ nhánh: bắt buộc PR và 6 check, cấm force push; không bắt nhánh phải cập nhật trước khi merge; nhánh trên GitHub tự xóa sau khi merge |
| PR mở | Không có |
| Phát hành | Chưa có tag; `CHANGELOG.md` để mọi thứ dưới *Unreleased* |
| Nhánh và worktree cục bộ | 112 nhánh và 8 worktree phụ được giữ nguyên theo ý chủ dự án ("các nhánh cứ để lại nếu không ảnh hưởng gì") |

### 3.2 Bản chạy trên cloud

- **Máy chủ.** GCP project `campus-516213`, VM `campus247-server` (`e2-custom-4-12288`, zone `asia-southeast1-b`), chỉ mở cổng 443. SSH phải đi qua `--tunnel-through-iap`.
- **Sức chứa.** Đã đo ngày 16/12: máy hiện tại chịu khoảng 300–400 người dùng đồng thời; 1.000 người cần máy 8 vCPU/32 GB ([kế hoạch tải](LOAD_CAPACITY_PLAN_20261216.md)). Việc nâng máy chưa được duyệt.
- **Sao lưu.** Hằng đêm, có bản offsite bằng restic, snapshot đĩa hằng ngày giữ 7 ngày.
- **Tài nguyên sau deploy.** Đĩa dùng 35 % trên 96 GB. RAM còn khả dụng khoảng 5,7 GB trên 12 GB.

### 3.3 Máy local

- Runtime 8015 được bật lại ngày 18/12: Postgres 55437, máy chủ mô hình 18081/18082 (`infra/local/campus-run-20261218-01`), API và snapshot `frontend-knowledge-audit-20261217-08`. Runtime chạy từ thư mục làm việc chính, đang ở nhánh `docs/thesis-report-20261217`, tức mã `main` trước các PR của ngày 18/12.
- Ổ C: dùng 96 %, còn khoảng 16 GB (N10).
- Lỗi test có sẵn do môi trường máy, cần so với lần chạy trên bản gốc trước khi kết luận là hồi quy:
  - `test_local_preparation.py`: kiểm đường dẫn workspace.
  - `test_rendition_corrections.py`: thiếu bộ dựng ảnh xem trước, báo `PREVIEW_RENDERER_UNAVAILABLE`. Job `RUNNING` mà test này để lại giữ khóa "mỗi lúc một job nặng" trong 90 giây, làm hỏng các test Postgres chạy ngay sau nó.
  - Worker nhập liệu chờ khi RAM trống dưới 2 GB (`RESOURCE_WAIT`).

### 3.4 Dữ liệu demo theo ngày

- Tuần 1 bắt đầu 07/09/2026, 15 tuần, buổi học cuối **20/12/2026**; lịch thi 05–16/01/2027; `TERM_END` 24/01/2027 (`demo_semester.py`, một nguồn duy nhất).
- Đã rà ngày 18/12: từ 21/12, lưới tuần của trang Lịch học trống, đúng với dữ liệu kỳ nghỉ. Khung "Sắp tới" lấy 30 ngày nên vẫn hiện lịch thi từ 05/01. Kiểm định 17/12 đã chạy vitest ở 3 ngày giả lập, đạt 1.193/1.193 mỗi ngày.

## 4. Việc đang chờ

### 4.1 Quyết định của chủ dự án

Gộp từ bản 15/12 (Q) và báo cáo kiểm định 17/12 (N). Các mục đã xong được ghi cuối bảng.

| # | Quyết định | Ảnh hưởng nếu chưa quyết |
|---|---|---|
| Q3 | Bật Web Push: đặt `CAMPUS247_WEB_PUSH_SUBJECT` và bật cờ `notifications.web_push` | Chỉ có thông báo trong ứng dụng |
| Q4 | Duyệt lịch làm việc: năm 2027 đã đủ ngày nghỉ, nhưng tệp vẫn ghi `DEMO_UNAPPROVED` | Hạn xử lý hồ sơ dựa trên lịch chưa được đơn vị nào duyệt |
| Q5 | Phòng có mở Chủ nhật không (`closed_weekdays` đang trống) | Đang cho đặt phòng Chủ nhật |
| Q6 | Tên đơn vị thật của HUCE (`UNITS` trong `campus_ops/service.py`) | Đang dùng đơn vị mô phỏng |
| Q7 | Chọn một đường xin giấy xác nhận: biểu mẫu hồ sơ hay thủ tục | Hai đường song song |
| Q8 | Có mở lịch sử hội thoại cho cán bộ và quản trị viên không | Hiện chỉ sinh viên có |
| Q9 | Cho đổi RAG và dữ liệu: nạp lại Sổ tay trang 111–112, sửa lớp soạn câu trả lời, dọn mục "[Kiểm định]" trên VM, số khẩn cấp chính thức | Câu hỏi học bổng trả lời thiếu; mẫu khủng hoảng chưa có số liên hệ |
| N1 | Chuẩn hóa số điện thoại trong bộ lọc riêng tư của lịch sử hội thoại | "0912 558 048" lọt qua; câu hỏi hotline chính thức bị từ chối oan |
| N2–N4 | Xếp loại câu trả lời một phần, chuẩn hóa dấu cho câu hỏi, khoảng trắng trong tiêu đề tài liệu khi nạp | Một số câu trả lời bị đánh giá thấp hoặc bị từ chối |
| N6 | Gọn header ở Caddy: bỏ header trùng (`Server`, `Referrer-Policy`, `X-Content-Type-Options`), thêm `Permissions-Policy`, đặt `Cache-Control: no-store` cho HTML | Đã kiểm lại sau deploy 18/12: vẫn trùng |
| N7 | Chọn cách xử lý độ giật bố cục còn lại ở `/rooms` (người duyệt), `/knowledge/documents`, `/chat` | CLS 0,10–0,22 trên ba trang này |
| N8, N9 | Giao diện tiếng Anh cho trang cán bộ và quản trị; nhãn thay cho mã trạng thái thô | Khoảng 1.800 chuỗi tiếng Việt viết cứng; hiện mã DRAFT, NEEDS_REVIEW |
| N10 | Dọn ổ C (snapshot web cũ, `infra/local` cũ) | Ổ C còn khoảng 16 GB |
| N11 | Seed lại học kỳ demo sạch cho local | DB local còn dữ liệu kiểm thử |
| N12 | Cài `python-multipart` 0.0.34 vào `.venv` local | `test_image_ocr::test_http` lỗi trên máy local |
| W12 | Nâng VM lên 8 vCPU/32 GB để chịu 1.000 người đồng thời | Máy hiện tại chịu khoảng 300–400 người |

Đã xong: Q1 và Q2 (gói npm và Python, qua #99 và #97); Q10 (duyệt 15/12); N5 trừ `orjson`, vì chưa có bản sửa; N13 (deploy 18/12).

### 4.2 Trở ngại kỹ thuật đã xác minh

- **OCR và PowerPoint của Học liệu trên cloud.** Sandbox OCR hạ quyền bằng `setpriv`, mà việc này cần root, trong khi API trên cloud chạy không root với `NoNewPrivileges`. Bundle OCR lại được build cho Ubuntu 26.04 trong khi VM chạy 24.04. Cần một worker OCR có đặc quyền riêng, được chủ dự án duyệt thiết kế.
- **Thư mục kế toán mô hình trên cloud** (`infra/local/campus-run-*/models`) tăng theo mỗi lượt suy luận, chưa có giới hạn.
- **`orjson`**: chờ nhà phát triển ra bản sửa (mục 2).

### 4.3 Báo cáo đồ án (`docs/thesis/`, đã ở `main`)

PDF dày 144 trang. Danh sách đầy đủ ở [AUDIT_THESIS_20261217.md](thesis/AUDIT_THESIS_20261217.md) mục 3–4. Các mục chờ tác giả:
- Tên đề tài, chức danh người hướng dẫn, ngày trên bìa, phiếu giao nhiệm vụ.
- Hai hình `erd-core` và `act-gap-loop` có chữ khoảng 8,7 pt.
- Câu trích trong lời cảm ơn.
- Tên mô hình chấm ở mục 6.4.1.
- Một giá GCP lấy từ trang của bên thứ ba.
- Nguồn cho phần hiện trạng (3.1.1), thêm công trình liên quan, phần trùng giữa bảng công nghệ chương 2 và chương 5.

Lệnh build và nguồn của từng hình ở [STATUS_20261217.md](thesis/STATUS_20261217.md).

## 5. Lộ trình

### Giai đoạn 1 — Chuyển mùa thi và học kỳ sau (trước 05/01/2027)

1. **Mùa thi cho demo.** Khi tuần hiện tại không còn buổi học, trang Lịch học mở tuần có lịch thi gần nhất, và trang chủ ưu tiên lịch thi cùng nhắc thi.
2. **HK2 2026–2027** thêm vào chính `demo_semester.py`, seed bằng `align`. Đây là thay đổi dữ liệu trên VM, nên cần duyệt trước khi deploy.
3. **Kiểm trên production sau deploy 18/12:** chủ dự án đăng nhập các vai sinh viên, giảng viên, cán bộ và quản trị. Riêng giảng viên demo cần bật trợ giảng cho bài giảng mẫu.

### Giai đoạn 2 — Nghiệp vụ theo quyết định

Làm ngay khi có quyết định tương ứng ở mục 4.1: Q4/Q5 (lịch làm việc, Chủ nhật), Q6 (đơn vị thật), Q7 (một đường xin giấy), Q3 (Web Push, kiểm trên điện thoại thật), Q8 (lịch sử hội thoại cho cán bộ).

### Giai đoạn 3 — Chất lượng trợ lý (cần duyệt đổi RAG: Q9, N1–N4)

1. Nạp lại Sổ tay trang 111–112; lớp soạn câu trả lời bác tiền đề sai.
2. Chuẩn hóa số điện thoại trong bộ lọc riêng tư; chuẩn hóa dấu của câu hỏi.
3. Ngưỡng −1,0 của reranker trên đường kho tri thức loại mất tài liệu đúng ở 49–52 trên 188 câu, dù tài liệu đó đã nằm trong 5 đoạn được chọn (đo ngày 18/12 cùng đợt BM25). Chỉ chỉnh khi chủ dự án cho đổi ngưỡng.
4. Sau mỗi thay đổi, đo bằng bộ câu hỏi mới chọn ngẫu nhiên từ chỉ mục đang phục vụ, không dùng lại bộ cũ.

### Giai đoạn 4 — Vận hành

1. Giới hạn thư mục kế toán mô hình trên cloud.
2. Thiết kế worker OCR có đặc quyền riêng (mục 4.2).
3. Header Caddy (N6); nâng VM nếu cần 1.000 người (W12).
4. Gắn tag `v0.1.0` lên commit đang chạy trên VM, chuyển *Unreleased* trong `CHANGELOG.md` thành phiên bản. Cần duyệt vì phải push tag.

### Giai đoạn 5 — Đo với người dùng thật

Thử trên điện thoại thật (PWA, ghi âm, ảnh chụp thông báo). Cho một nhóm nhỏ sinh viên dùng, có đồng ý theo [bản nháp P2](P2_CONSENT_TEXT_DRAFT_20261121.md). Báo cáo kết quả đo tách riêng khỏi kết quả eval tổng hợp.

## 6. Ràng buộc còn hiệu lực

- Push, merge, PR và deploy chỉ khi chủ dự án duyệt. Không force push.
- Không đổi RAG (splitter, embedding, ngưỡng, prompt, truy xuất) và không nạp lại chỉ mục khi chưa hỏi. Không nâng giới hạn 5 giây của provider.
- Sửa phải tổng quát, không viết luật riêng cho từng văn bản.
- Dữ liệu học kỳ chỉ có một nguồn; sau mỗi lần đổi catalog, chạy `seed_demo_campus.py align`.
- Sao lưu trước khi ghi đè trên VM. Không xóa dữ liệu máy chủ khi chưa được phép.
- Cập nhật gói Python phải được chủ dự án duyệt và gắn vào `uv.lock` qua cổng `scripts/verify_dependencies.py`.

## 7. Cách tiếp tục trong phiên sau

1. Đọc mục 0a, chạy `git fetch`, so `main` với commit deploy gần nhất ghi ở đó.
2. Kiểm máy chủ bằng lệnh chỉ đọc: `GET /login` trả 200; `/health/ready` có `rag_v2.enabled: true`, `warm: ready` và không `stale`.
3. Chọn việc theo giai đoạn ở mục 5. Mỗi việc một nhánh mới tạo từ `main`.
4. Deploy theo cách làm ngày 18/12:
   - Kiểm kê mã băm trên VM.
   - Lấy danh sách tệp đã đổi giữa bản đang chạy và `main`, chỉ trong các thư mục mã.
   - Đóng gói bằng `git archive`.
   - Chạy script deploy bằng `systemd-run`, theo thứ tự: sao lưu, giải nén, build frontend, `uv sync`, khởi động lại.
   - Kiểm lại mã băm trên VM.

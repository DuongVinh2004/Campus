# Thiết kế worker OCR riêng cho cloud — 19/12/2026

Trạng thái: **đã làm ngày 25/12/2026 theo mục 0.** Các mục 1–5 giữ nguyên bản đề xuất ban đầu để đối chiếu. Mục tiêu là bật OCR cho PDF scan và chuyển PowerPoint của Học liệu trên cloud mà không nới sandbox đang có. Đọc chữ trong ảnh gửi vào trò chuyện đã chạy trên cloud bằng `tesseract` của apt (`CAMPUS247_INPUT_OCR_TESSERACT`), nên không thuộc phạm vi này.

## 0. Cách đã làm: `campus247-reader`

Mục tiêu và mức cách ly như đề xuất, nhưng gọn hơn và không phải mở user namespace cho `bwrap`:

- **systemd dựng vùng cách ly, không phải `bwrap`.** API nối vào `/run/campus247-reader.sock`. Mỗi kết nối là một tệp, và systemd mở cho nó một
  tiến trình riêng (`campus247-reader@.service`) với user tạm (`DynamicUser`), không mạng, không capability, lọc system call, tối đa 1 GB RAM và 130 giây.
  Vì vậy không cần user cố định, không cần profile AppArmor, và cờ `apparmor_restrict_unprivileged_userns` giữ nguyên.
- **Không có thư mục hàng đợi.** Tệp và kết quả đi thẳng qua socket. Tiến trình không thấy `/etc/campus247`, dữ liệu, log hay cơ sở dữ liệu; hai
  tệp của hai người không bao giờ ở chung một tiến trình.
- **Tự kiểm trước khi mở tệp.** `reader_job.py` đọc từ nhân hệ điều hành (uid, capability, seccomp, mạng, giới hạn bộ nhớ); thiếu một điều kiện là từ chối.
- **Chương trình từ kho Ubuntu** (`infra/cloud/install_reader.sh`), nên nhận bản vá bảo mật tự động. Mã băm và phiên bản LibreOffice được ghi theo từng bản PDF.
- API kiểm kết quả như trước: số trang, mã băm, quét mã độc bản PDF. Văn bản đọc từ ảnh quét vẫn phải được giảng viên duyệt rồi mới công bố.

## 1. Vì sao trên cloud chưa chạy được

Hiện nay một tiến trình con OCR/PPTX được bọc như sau (`ocr_supervisor.py`, `wsl_supervisor.py`):

1. `prlimit`: giới hạn bộ nhớ, CPU, kích thước tệp, số tệp mở và số tiến trình;
2. `setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs`: hạ xuống `nobody`;
3. `bwrap --unshare-all --cap-drop ALL`: không có mạng, chỉ mount chỉ-đọc thư viện, bundle và tệp nguồn; chỉ thư mục kết quả của job được ghi;
4. trước khi chạy, kiểm SHA-256 của mọi tệp trong bundle và của `/usr/bin/bwrap` theo bảng pin.

Đo trên VM `campus247-server` ngày 19/12/2026 (chỉ đọc):

| Điều kiện | Trên VM |
|---|---|
| Hệ điều hành | Ubuntu 24.04.5 LTS, glibc 2.39 |
| API | `User=campus247`, `NoNewPrivileges=yes` |
| `setpriv --reuid=65534` chạy bằng user `campus247` | `setresuid failed: Operation not permitted` |
| `/usr/bin/bwrap` | chưa cài |
| `kernel.apparmor_restrict_unprivileged_userns` | `1`: user namespace không đặc quyền chỉ được phép khi có profile AppArmor cho phép |
| Bundle OCR (Tesseract, Poppler) và LibreOffice | build cho Ubuntu 26.04, chưa chạy được trên 24.04 |

Bước 2 cần root (CAP_SETUID), mà API không có và không nên có. Bước 3 thiếu cả chương trình lẫn quyền tạo namespace.

## 2. Đề xuất

Thay vì cho API quyền root, ta tạo **một dịch vụ riêng chạy bằng một user riêng, không đặc quyền**. Dịch vụ này vốn đã là user "hạ quyền", nên bỏ được bước `setpriv`. Các giới hạn khác giữ nguyên.

### 2.1 Thành phần

- **User hệ thống `campus247-ocr`:** không shell, không home, không thuộc nhóm `campus247`. Không đọc được `/etc/campus247`, thư mục trạng thái hay khóa.
- **Thư mục hàng đợi** `/var/lib/campus247-ocr/spool/<job-id>/`:
  - API (nhóm `campus247-ocr-spool`) ghi `request.json` và tệp nguồn vào đó, rồi tạo `ready`;
  - worker ghi kết quả vào `output/` của job, rồi tạo `done` hoặc `failed.json`.
  - API kiểm lại kết quả như hiện nay: kích thước, số trang, hash, không có link.
- **Đơn vị `campus247-ocr.service`:**
  - `User=campus247-ocr`, `NoNewPrivileges=yes`, `PrivateNetwork=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`;
  - `ReadWritePaths=/var/lib/campus247-ocr/spool`, `InaccessiblePaths=/etc/campus247 /opt/campus247/infra/local`;
  - `MemoryMax`, `CPUQuota`, `TasksMax` cho cả dịch vụ;
  - `RestrictAddressFamilies=AF_UNIX`, `SystemCallFilter=@system-service`, `CapabilityBoundingSet=` (rỗng).
  - Mỗi lần chỉ chạy một job, có thời hạn; job quá hạn bị giết cả cây tiến trình (`stop_owned` đã có).
- **Sandbox từng job:**
  - giữ nguyên `prlimit` và `bwrap` như hiện nay, chỉ bỏ `setpriv` khi tiến trình đã chạy bằng `campus247-ocr`. Mã kiểm điều này bằng uid thật, không bằng biến môi trường.
  - `bwrap` cài từ gói `bubblewrap` của Ubuntu 24.04 và ghim hash như hiện nay.
  - Thêm một profile AppArmor chỉ cho chính đường dẫn `/usr/bin/bwrap` quyền `userns`. Cờ `apparmor_restrict_unprivileged_userns` vẫn là `1` cho mọi chương trình khác.
- **Bundle cho Ubuntu 24.04:**
  - build lại bundle Tesseract (`vie`, `eng`), Poppler và LibreOffice bằng cùng script, trên Ubuntu 24.04;
  - cập nhật bảng pin;
  - ghi nguồn và checksum gói vào manifest như các bundle khác.

### 2.2 Thay đổi mã

- `native_launcher` (trong `wsl_supervisor.py`): khi uid hiện tại đúng là `campus247-ocr` thì không chèn `setpriv`. Mọi trường hợp khác giữ nguyên, kể cả máy local.
- Chỗ API gọi supervisor bằng `subprocess` (OCR PDF và chuyển PPTX của Học liệu) có thêm một client hàng đợi:
  - khi có `CAMPUS247_OCR_SPOOL`, client ghi job vào đó và chờ kết quả có thời hạn;
  - khi không có, vẫn gọi trực tiếp như hiện nay.
- Một chương trình worker nhỏ đọc hàng đợi rồi gọi đúng supervisor hiện có.
- Không đổi luật kiểm nguồn, giới hạn kích thước hay danh sách lệnh được phép.

## 3. Rủi ro và cách giữ

| Rủi ro | Cách giữ |
|---|---|
| Tệp PDF/PPTX độc khai thác lỗi Tesseract, Poppler hay LibreOffice | Lỗi chỉ xảy ra trong `bwrap`: không mạng, không thấy dữ liệu khác, chạy bằng user riêng, có `prlimit`, và dịch vụ không có capability |
| Mở user namespace cho cả hệ thống | Không mở: profile AppArmor chỉ áp cho `/usr/bin/bwrap` đã ghim hash |
| Hàng đợi bị dùng để ghi tệp ra ngoài | Đường dẫn trong `request.json` phải nằm trong thư mục job (`checked`, `PPTX_SANDBOX_JOB_SCOPE_MISMATCH` đã có); job không được chứa link |
| Worker treo làm Học liệu chờ mãi | API chờ có thời hạn rồi báo lỗi có mã; worker giết cả cây tiến trình khi quá hạn |
| Thêm RAM trên VM 12 GB | `MemoryMax` cho dịch vụ; mỗi lần chỉ một job |

## 4. Nghiệm thu đề xuất

1. Trên VM:
   - OCR một PDF scan tổng hợp, chuyển một PPTX tổng hợp;
   - so kết quả với lần chạy local cùng tệp (văn bản trích ra, số trang).
2. Bằng user `campus247-ocr`:
   - không đọc được `/etc/campus247/campus247.env`;
   - không mở được kết nối mạng;
   - `unshare -U` của một chương trình khác `bwrap` vẫn bị từ chối.
3. Một job vượt giới hạn bộ nhớ hoặc thời gian thì bị dừng; API nhận lỗi có mã; dịch vụ vẫn chạy job sau.
4. `tests/operations` có test cho đơn vị systemd mới, giống các đơn vị đã có. Test supervisor có thêm trường hợp "đã chạy bằng user riêng".

## 5. Cần chủ dự án quyết

- Duyệt thêm user `campus247-ocr`, dịch vụ `campus247-ocr.service` và profile AppArmor cho `bwrap` trên VM production.
- Duyệt build lại bundle OCR và LibreOffice cho Ubuntu 24.04. Bundle OCR hiện có khoảng 168 MB; dung lượng bundle LibreOffice trên VM chưa đo.
- Hoặc chọn giữ nguyên: Học liệu trên cloud tiếp tục nhận PDF có sẵn chữ và văn bản thường; PDF scan và PPTX vẫn chưa xử lý được trên cloud như hiện nay.

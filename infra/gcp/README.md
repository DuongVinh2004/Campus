# Campus 24/7 trên Google Cloud — runbook giai đoạn 2

Hạ tầng dạng code cho **một VM Ubuntu 24.04** ở Singapore, chạy đúng bộ triển khai đã diễn tập trong `infra/cloud/`. Kế hoạch,
lịch và quyết định nằm ở `docs/04-architecture/PHASE2_GCP_PLAN_20261129.md`.

**Chưa có gì được tạo trên GCP.** Mọi bước tạo tài nguyên, tốn tiền hoặc mở dịch vụ ra internet chỉ chạy khi chủ dự án duyệt.

## Terraform tạo những gì

| Tài nguyên | Ghi chú |
|---|---|
| API: Compute, Secret Manager, IAP, Logging, Monitoring, Storage, Billing Budgets | Bật trong project `campus-516213` |
| VPC + subnet `10.20.0.0/24` | Riêng cho dự án |
| Firewall | Mở **443** cho internet. **22** chỉ mở cho dải IAP `35.235.240.0/20` (SSH qua `--tunnel-through-iap`) |
| IP tĩnh | Trỏ bản ghi A của tên miền vào đây |
| Service account của VM | Chỉ có quyền ghi log, ghi metric, đọc **đúng 2 secret**, ghi bucket backup |
| Secret Manager | `campus247-deepseek-api-key`, `campus247-restic-password`. Terraform chỉ tạo chỗ chứa; giá trị do chủ dự án tự thêm |
| Bucket `campus-516213-campus247-backups` | Chặn truy cập công khai, bật versioning, phiên bản cũ xóa sau 30 ngày; thứ gì bị xóa (kể cả bởi máy chủ) vẫn khôi phục được trong 30 ngày, và máy chủ không có quyền rút ngắn hạn này. Restic mã hóa dữ liệu trước khi gửi lên |
| VM `campus247-server` | Mặc định `e2-custom-4-8192`, ổ `pd-balanced` 100 GB, Shielded VM, OS Login, máy chạy thường (không spot), ổ được giữ lại khi xóa VM |
| Snapshot | Hằng ngày 02:00 ICT, giữ 7 ngày |
| Budget (tùy chọn) | Gửi email ở mức 50%, 80% và 100%. Chỉ tạo khi điền `billing_account_id` và `budget_amount` |
| Startup script | Cài Ops Agent; cài `campus247-fetch-secrets` đọc secret vào file 0600; xếp gateway chạy sau bước đọc secret. **Không** cài ứng dụng |

## Các bước

Ký hiệu cột "Ai": **CDA** = chủ dự án tự làm; **Claude** = tôi làm sau khi được duyệt.

| # | Bước | Ai | Lệnh hoặc cách làm |
|---|---|---|---|
| 0 | Duyệt các quyết định G1–G8 (file kế hoạch, mục 3) | CDA | — |
| 1 | Đăng nhập ADC cho Terraform (mở trình duyệt) | CDA | `gcloud auth application-default login` |
| 2 | `terraform init` (tải provider `hashicorp/google` từ registry.terraform.io), rồi `plan` | Claude | `cd infra/gcp; terraform init; terraform plan -out phase2.tfplan` |
| 3 | Xem danh sách tài nguyên và chi phí của plan, rồi duyệt `apply` | CDA → Claude | `terraform apply phase2.tfplan` |
| 4 | Thêm giá trị secret: **gõ trực tiếp, không lưu vào file, không dán vào chat** | CDA | Xem khối lệnh ngay dưới bảng |
| 5 | Trỏ DNS: bản ghi A của tên miền về `external_ip` | CDA | Ở nhà cung cấp tên miền |
| 6 | Sao lưu runtime local (cần Postgres local đang chạy) | Claude | `python infra/cloud/backup.py backup --root . --out <thư mục mới>` |
| 7 | Đóng gói bản phát hành | Claude | `python infra/gcp/make_bundle.py --dry-run`, rồi `--out <thư mục mới>`. Thêm `--extra-index <đường dẫn>` cho snapshot index mà registry đang ghi READY cho release hiện tại (`SELECT path FROM rag_v2_index_registry WHERE state='READY' ORDER BY created_at DESC LIMIT 1` trên DB local, đối chiếu với `release_id`/`generation` ở `/health/ready`). Thiếu snapshot này thì server vẫn phục vụ index lúc khởi động và log `rag_v2_reload_failed` |
| 8 | Đưa gói và backup lên VM qua bucket (tiền tố riêng `staging/`, xóa sau khi cài) | Claude | Máy local: `gcloud storage cp -r <gói> <backup> gs://campus-516213-campus247-backups/staging/`. Trên VM: tải về bằng service account của VM, đối chiếu SHA-256 với `MANIFEST.json` sau khi giải nén. Gói nặng khoảng 10,2 GB (riêng `rag-fixture` 10,1 GB: model, ONNX, bằng chứng tải về), nên IAP scp quá chậm cho việc này |
| 9 | Cài đặt | Claude | `sudo CAMPUS247_ROOT=/opt/campus247 CAMPUS247_DOMAIN=<tên miền> /opt/campus247/infra/cloud/install.sh` |
| 10 | Đọc lại secret sau khi đã có user dịch vụ | Claude | `sudo systemctl restart campus247-secrets` |
| 11 | Khôi phục dữ liệu, build frontend, khởi động | Claude | Như `infra/cloud/README.md` mục "First start" |
| 12 | Kiểm tra | Claude | Xem danh sách ngay dưới bảng |
| 13 | Backup ngoài máy | Claude | Một lần: `sudo env $(sudo cat /etc/campus247/offsite.env \| xargs) /opt/campus247/.venv/bin/python infra/cloud/offsite.py init --backups /var/backups/campus247`. Sau đó `campus247-backup` (timer hằng ngày) tự `push` và `forget` sau mỗi lần backup |
| 14 | Mở cho người dùng thử nghiệm | CDA | — |

Lệnh cho bước 4 (mỗi lệnh chờ anh/chị gõ giá trị, kết thúc bằng Ctrl+Z rồi Enter trên Windows hoặc Ctrl+D):

```powershell
gcloud secrets versions add campus247-deepseek-api-key --data-file=- --project campus-516213
```

```powershell
gcloud secrets versions add campus247-restic-password --data-file=- --project campus-516213
```

Giữ thêm một bản mật khẩu restic ở nơi an toàn ngoài máy: mất mật khẩu thì không ai đọc được backup.

Kiểm tra ở bước 12:
- `/health/ready` trả trạng thái ready; gateway `/health` trả ok; đúng một worker lấy được leader.
- Làm nóng 5–10 câu hỏi khác nhau, cho tới khi `rag_v2_vector_stats` báo `failed=0`.
- `verify_scanner.sh`.
- Chạy gate từ máy local **qua đường hầm IAP**: `powershell -ExecutionPolicy Bypass -File infra/gcp/gate_via_tunnel.ps1`
  (thêm `-Suites safety,core` để chọn bộ, `-CheckOnly` để chỉ thử đường hầm). Gate dùng tài khoản sinh viên tổng hợp.
  Qua đường hầm, API thấy client là 127.0.0.1 nên không bị giới hạn đăng nhập theo địa chỉ của người dùng web.
- Đăng nhập username + mật khẩu từ Internet: `CAMPUS247_REMOTE_PASSWORD_LOGIN=on` trong `/etc/campus247/campus247.env`
  (chủ dự án quyết định 2026-12-07, chưa có SSO). Chỉ nhận qua HTTPS, tối đa 20 lần đăng nhập mỗi địa chỉ trong 5 phút
  (cộng giới hạn theo từng tài khoản). Tắt (mặc định) thì chỉ client loopback đăng nhập được (audit 2026-11-25, mục H1).

## Chuyển sang project hoặc tài khoản khác

Sao chép nguyên ổ đĩa thay cho cài lại từ đầu; dữ liệu, tài khoản, mô hình, chỉ mục và khóa đi theo ổ đĩa.

1. Tạo hạ tầng trong project mới bằng một file `.tfvars` và một file state **riêng** (`-var-file`, `-state`), không dùng chung state với project cũ.
2. Tạo image từ ổ đĩa của máy cũ, cấp `roles/compute.imageUser` trên image đó cho tài khoản mới, rồi đặt `boot_image` là đường dẫn đầy đủ của image.
3. Chạy thử trên một máy không có IP ngoài và không có service account: máy thử không gửi cảnh báo, không thu thập trang và không ghi vào bucket cũ.
   Diễn tập ngày 2026-12-30 (ổ 100 GB, dùng 36 GB): tạo image 4 phút 20 giây, tạo máy 5 phút, dịch vụ sẵn sàng sau khi khởi động 45 giây.
4. Chuyển thật: dừng dịch vụ rồi tắt máy cũ trước khi tạo image cuối. Sau đó sửa `/etc/campus247/offsite.env` sang bucket mới và chạy `offsite.py init`.
5. Tài khoản free trial chỉ được 12 vCPU trên mọi vùng (đọc ngày 2026-12-30), nên máy thử phải tắt trước khi tạo máy chính 8 vCPU.

## Gỡ bỏ (khi hết thí điểm hoặc trước ngày thứ 91 của trial)

1. Tạo backup cuối và đẩy ra ngoài máy; tải một bản về máy local.
2. `terraform destroy`. Bucket backup có `force_destroy = false` nên sẽ **không bị xóa** nếu còn dữ liệu; ổ đĩa và snapshot cũng
   được giữ lại. Muốn xóa hẳn phải làm riêng, và chỉ khi chủ dự án nói rõ.

## Ghi chú kỹ thuật

- Gateway đọc khóa từ `/opt/campus247/.env` (`scripts/run_public_rag.py` → `settings()`); `campus247-fetch-secrets` ghi đúng file đó với quyền 0600.
- Restic ghi lên GCS bằng thông tin xác thực của VM qua metadata server (`GOOGLE_PROJECT_ID` đặt trong `offsite.env`). Cần kiểm
  bằng `offsite.py init` và `check` ở bước 13.
- Trial không cho GPU và không cho xin tăng quota. Các việc cần GPU của kế hoạch RAG phải nâng cấp tài khoản hoặc làm ở nơi khác.
- `terraform.tfvars`, state và plan nằm trong `.gitignore`. State chứa ID tài nguyên, không chứa khóa.

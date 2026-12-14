# Giai đoạn 2 trên Google Cloud và chạy song song với kế hoạch nâng cấp RAG — 2026-11-29

Liên quan:
- Bộ triển khai: `infra/cloud/` (đã diễn tập) và `infra/gcp/` (Terraform, gói phát hành, runbook).
- Kế hoạch RAG: `docs/05-ai/RAG_AGENT_UPGRADE_PLAN_20261129.md`.
- Kế hoạch rollout gốc: `docs/04-architecture/ROLLOUT_PLAN_LOCAL_THEN_CLOUD_20261115.md`.

## 1. Kết luận

**Làm song song được**, với điều kiện:
- Hai môi trường có vai trò khác nhau: máy local để phát triển và thí nghiệm; GCP để thí điểm ổn định.
- Mọi kỹ thuật mới lên cloud bằng cờ tính năng ở trạng thái tắt.
- Mỗi tuần một bản phát hành đã qua gate ở local.

Phần lớn việc Giai đoạn 0–1 của kế hoạch RAG chạy ở local và không phụ thuộc vào cloud. Ngược lại, cloud mang lại thứ kế hoạch
RAG đang thiếu nhất: **số đo với người dùng thật** (việc 6.1.7).

Có hai giới hạn thật:
1. **Credit trial** khoảng 5 triệu đồng chỉ đủ khoảng 6–7 tuần cho VM.
2. **Trial không có GPU**, nên fine-tune embedding và reranker không làm trên GCP trial được.

## 2. Hiện trạng đã kiểm (2026-11-29, chỉ đọc)

| Mục | Kết quả |
|---|---|
| Công cụ | gcloud SDK 587, Terraform 1.16.4, Docker 29.7 có sẵn trên máy |
| Tài khoản gcloud | Đang đăng nhập. Project mặc định trong cấu hình (`data-eye-510409-j5`) **không truy cập được** |
| Project dùng | `campus-516213` (tên "Campus"), đã gắn billing, **Compute Engine chưa bật**. Chưa bật hay tạo gì |
| Bộ triển khai | `infra/cloud/install.sh` cho Ubuntu 24.04, systemd, Caddy, backup, restic, ClamAV; đã diễn tập trong container 4 CPU |
| Gói phát hành (dry-run) | Khoảng 103.600 file, **10,2 GB**. `rag-fixture` chiếm 10,1 GB: model ONNX 4,3 GB và bằng chứng tải runtime 4,9 GB |
| RAM cấu hình cloud | Ước tính khoảng 7,4 GB trên 8 GB (2 API worker, model, Postgres, ClamAV, frontend, gateway, worker, dự phòng). Thêm NLI là vượt 8 GB |
| Module chưa commit | Gateway và model server import module chưa commit trong `infra/local/rag-fixture` (ví dụ `acceptance_live_20261006_18.py`), nên triển khai bằng gói file, không bằng `git clone` |

## 3. Quyết định cần chủ dự án

| # | Quyết định | Đề xuất |
|---|---|---|
| G1 | Bắt đầu giai đoạn 2 trên GCP trial, project `campus-516213`, Singapore | Đồng ý |
| G2 | Dữ liệu nào lên cloud | Chỉ tri thức công khai (DB, index, artifact) cộng **tài khoản tổng hợp mới**; không chép file credentials, mật khẩu, `.env` |
| G3 | Cỡ VM | Bắt đầu 4 vCPU / 8 GB như đã chốt. Đổi sang 4 vCPU / 12 GB (`e2-custom-4-12288`, ước tính thêm khoảng 10 USD/tháng) **khi** đưa bộ kiểm NLI lên |
| G4 | Tên miền cho HTTPS | Tên miền phụ của chủ dự án |
| G5 | Trần chi tiêu provider mỗi ngày ở gateway | Giữ 5 USD / 2.000 lần gọi trong lúc thí điểm |
| G6 | Ngưỡng cảnh báo ngân sách GCP | 5.000.000 VND, báo ở 50%, 80% và 100% |
| G7 | Ai được dùng | Chỉ nhóm thử nghiệm có tài khoản; mở rộng sau khi soak ổn |
| G8 | Sau trial (tuần 6–7) | Chọn một trong ba: nâng cấp tài khoản trả phí; chuyển sang VPS Việt Nam hoặc DigitalOcean (bộ `infra/cloud` không phụ thuộc GCP); dừng |

## 4. Lịch song song

| Tuần | Giai đoạn 2 (GCP) | Kế hoạch RAG (local) | Điểm giao |
|---|---|---|---|
| 1 | Apply Terraform, secret, DNS, backup, đóng gói, cài, khôi phục, làm nóng, kiểm tra | GĐ0: holdout mới, đưa test rag_v2 vào CI, gate ổn định, bench, làm rõ unit bị loại | Bản phát hành đầu = code hiện tại, mọi cờ mới tắt |
| 2 | Soak 72 giờ; load test fake provider; gate `--quick` trên cloud làm **mốc cloud**; backup ngoài máy | GĐ1: chặn `no_source` vội, khoảng khóa, khôi phục dấu (dev và đo ở local) | Mốc local và mốc cloud tính riêng |
| 3–4 | Mở cho nhóm thử nghiệm; bắt đầu đo người dùng thật hằng tuần; dashboard | GĐ1 xong ở local; NLI chọn model, shadow ở local | Bản phát hành tuần 3: GĐ1 sau cờ tắt → shadow trên cloud |
| 5–6 | Canary rồi bật các cờ GĐ1 đạt ngưỡng; nếu duyệt G3 thì đổi sang 12 GB | GĐ1b: NLI shadow trên cloud; GĐ2 (đồ thị, liệt kê, nhiều bước) dev ở local | Số đo người dùng thật dùng cho quyết định bật cờ |
| 6–7 | **Quyết định G8** trước khi credit cạn và trước ngày thứ 91 | Tiếp GĐ2 | Backup cuối; nếu chuyển chỗ thì khôi phục sang nơi mới |
| sau | Theo G8 | GĐ3 (Contextual Retrieval, fine-tune, cần GPU ở nơi khác) | — |

## 5. Quy tắc chạy song song

1. **Local là nơi thí nghiệm, cloud là nơi thí điểm.** Không thử nghiệm trực tiếp trên cloud; trên cloud chỉ có cờ `shadow` hoặc
   `canary` của tính năng đã qua gate ở local.
2. **Phát hành theo tuần:**
   - Gate local xanh.
   - `make_bundle.py` ghi commit và cờ `code_has_uncommitted_changes`; bản phát hành phải là `false`.
   - Chụp snapshot ổ đĩa trước khi cài.
   - Giữ gói của tuần trước trong bucket để quay lui.
3. **Cờ tính năng mặc định tắt** trên cloud; bật theo quy trình mục 10 của kế hoạch RAG.
4. **Index mới** (đồ thị chương trình đào tạo, Contextual Retrieval, embedding fine-tune):
   - Dựng và kiểm ở local, đóng gói thành thư mục index mới.
   - Trên cloud trỏ sang thư mục mới; giữ `embedded2` để quay lui.
   - Không dựng index lớn trên VM trong giờ có người dùng.
5. **Gọi provider trả phí:** gate đầy đủ chạy ở local; trên cloud chỉ chạy gate ở các mốc. Trần chi tiêu của gateway áp cho cả hai nơi.
6. **Mốc đo tách riêng:** CPU và mạng của cloud khác máy local, nên độ trễ và tỷ lệ timeout so với mốc của chính môi trường đó.
7. **Git:**
   - Bản phát hành lấy từ code đã commit.
   - Push lên GitHub và merge vào `main` chỉ khi chủ dự án duyệt; việc đóng gói không cần push.
8. **Bí mật:** khóa provider và mật khẩu restic chỉ nằm trong Secret Manager và trong file 0600 trên VM; không nằm trong gói, state
   Terraform, git hay chat.

## 6. Chi phí ước tính

Đây là ước tính theo giá niêm yết, cần kiểm lại bằng công cụ tính giá của GCP.

| Hạng mục | Mỗi tháng |
|---|---|
| VM 4 vCPU / 8 GB chạy thường, Singapore | ~95–110 USD |
| Ổ đĩa 100 GB `pd-balanced`, IP tĩnh, snapshot, bucket (gói 10 GB và backup) | ~15–20 USD |
| **Tổng GCP** | **~110–130 USD ≈ 2,9–3,4 triệu đồng** → 5 triệu đồng dùng được khoảng 6–7 tuần |
| Gọi DeepSeek (ngoài credit GCP) | ~0,003 USD mỗi lượt chat; gate nhanh trên cloud khoảng 0,4 USD mỗi lần |

Đổi sang 12 GB RAM (G3) thêm khoảng 10 USD/tháng. Dữ liệu tải lên GCP không tính phí.

## 7. Rủi ro

| Rủi ro | Biện pháp |
|---|---|
| Trial đóng (hết credit hoặc ngày thứ 91), tài nguyên bị xóa sau 30 ngày | Cảnh báo ngân sách; đặt lịch nhắc; backup ngoài máy hằng ngày; quyết định G8 ở tuần 6 |
| Hết RAM khi thêm NLI | G3; theo dõi bộ nhớ qua Ops Agent |
| Khởi động lạnh mất nhánh vector (đã đo: còn 89% thành công ngay sau boot) | Làm nóng trước khi mở cho người dùng, như `infra/cloud/README.md` |
| Gói 10,2 GB tải lên lâu | Tải qua `gcloud storage cp` (chạy song song); lần sau chỉ gửi phần code thay đổi |
| Dữ liệu người dùng thật | Có đồng ý; dùng trung tâm quyền riêng tư sẵn có; trace không lưu nội dung nhạy cảm |
| Lệch giữa local và cloud | Cùng gói, cùng commit, cùng index; manifest SHA-256 |

## 8. Việc đã chuẩn bị (nhánh `chore/gcp-phase2-infra`, chưa push)

- `infra/gcp/*.tf`: hạ tầng như README mục "Terraform tạo những gì". Đã kiểm định dạng và cú pháp offline;
  **chưa `init`/`validate`/`plan`**, vì cần tải provider từ registry và cần ADC.
- `infra/gcp/startup.sh.tftpl`: đọc secret từ Secret Manager vào file 0600; xếp gateway chạy sau bước đó.
- `infra/gcp/make_bundle.py`: đóng gói phát hành có manifest SHA-256, tự loại file bí mật; đã chạy dry-run.
- `infra/gcp/README.md`: 14 bước, ghi rõ bước nào chủ dự án làm, bước nào Claude làm.

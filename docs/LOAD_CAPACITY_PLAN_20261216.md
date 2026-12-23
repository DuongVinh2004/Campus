# Kế hoạch kiểm định và nâng sức tải bản deploy lên 1000 người dùng cùng lúc — 16/12/2026

**Mục tiêu (chủ dự án chốt 16/12):** bản deploy `campus247.duckdns.org` phục vụ ổn định **1000 người đang dùng cùng lúc**, ở mọi tính năng chứ không chỉ chat. Đi qua các mốc **100 → 300 → 1000**. Mỗi mốc phải đo đạt trên đúng loại máy sẽ chạy thật rồi mới sang mốc sau.

**Bằng chứng mà kế hoạch này sẽ tạo ra:** người dùng ảo chạy kịch bản do mô hình viết, gọi API thật, kết quả so bằng code. Câu trả lời của trợ lý dùng provider giả, trừ các bài canary có ngân sách riêng. Hành vi của người dùng thật chưa đo; mục 2 là giả định.

**Kết luận ngắn:** 1000 người cùng lúc **làm được**, nhưng không chỉ bằng cấu hình. Cần ba việc:
- sửa các kho dữ liệu ghi nhiều để không còn ghi lần lượt từng lần một (phần lớn đã có sẵn bản Postgres, chỉ cần chuyển);
- tăng phần cứng khoảng 4 lần;
- tăng ngân sách gọi mô hình (DeepSeek) lên khoảng 400–750 USD/tháng.

Mọi con số ước tính dưới đây suy từ số đo hiện có. Mốc 100 và 300 sẽ thay chúng bằng số đo thật.

## 1. Hiện trạng (đo ngày 16/12)

| Hạng mục | Giá trị |
|---|---|
| Máy | `e2-custom-4-12288`: 4 vCPU AMD EPYC 2,0 GHz, 12 GB RAM, swap 2 GB, đĩa 96 GB (đã dùng 35 %) |
| RAM lúc nhàn rỗi | đã dùng 6,0 GB, **swap đã dùng 1,2 GB**. Máy chủ mô hình 2,5 GB, ClamAV 1,0 GB, 2 API worker khoảng 0,6 GB mỗi cái, ASR 0,44 GB |
| API | 2 worker uvicorn |
| Postgres 17 | `conf.d` của cụm `campus247`: `shared_buffers=256MB`, `max_connections=40`; mỗi API worker một pool 1–5 kết nối |
| Embedding | 1 máy chủ mô hình, khóa toàn cục, mỗi lần khoảng 160 ms, tức tối đa khoảng 380 lần/phút |
| Gateway provider | đồng thời 24, **trần 5 USD và 2000 lời gọi mỗi ngày** |
| Giới hạn đăng nhập | 20 lần / 5 phút / IP (giai đoạn 0 nâng lên 300, xem W4); 5 lần/phút/tài khoản (dùng chung giữa các worker từ PR #88) |
| Bộ giới hạn tốc độ | **đã dùng chung qua Postgres** (unit API đặt `CAMPUS247_RATE_LIMIT_STORE=postgres`; bản trước của kế hoạch ghi nhầm là đếm riêng từng worker) |

Kho dữ liệu đang dùng trên VM:

| Kho | Kiểu | Kích thước | Đã có bản Postgres? |
|---|---|---|---|
| **Học liệu** `learning.sqlite3` | **cả trường trong một khối JSON** (3,99 MB). Mỗi lần ghi phải đọc, sửa rồi ghi lại toàn bộ dưới khóa độc quyền: **84 ms CPU mỗi lần ghi** (đo trên VM) | 7,8 MB, và lớn dần (audit 2403, receipts 2532…) | **Có** (`PostgresLearningRepository`: lưu theo dòng, chỉ đọc phạm vi của người dùng) |
| Hội thoại | SQLite | **210 MB**, 53.013 hội thoại, 96.206 tin | **Có** (`repositories/conversations.py`) |
| Bộ giới hạn tốc độ | Postgres | — | **Đang dùng** (`rate_limit/postgres_store.py`) |
| Campus ops (phòng, lịch, hồ sơ, thông báo) | SQLite | 4,1 MB | Không |
| Trạng thái người dùng, idempotency, xem trước | SQLite | dưới 1 MB | Không |
| Chất lượng câu trả lời, biên nhận, báo thiếu | SQLite | 1,6 MB | Không |
| Cờ tính năng, quy định, bộ đếm đăng nhập, OIDC | SQLite | nhỏ | Không |
| Ghi nhận lượt dùng mô hình | **159.279 file JSON** trong một thư mục, thêm 1 file mỗi lượt suy luận | khoảng 300 MB | Không |

Đã đo trước đây, nhưng **không phải trên VM này**, và chỉ đo chat:
- máy local: 100 người, 99,5 %, p95 khoảng 11,8 s;
- Docker giả lập 4 CPU: kịch bản B 100 %, kịch bản A 99,5 % khi đã nóng, nhưng chỉ 89 % ngay sau khởi động;
- máy local, ngày 20/11, 100 người nghĩ 2–6 s: **167 lượt/phút**, 90,5 %, 10 % lượt bị trả "đang bận".

## 2. Tải mục tiêu

Một người "đang dùng" là người đã đăng nhập và thao tác trong vòng 2 phút. Tỉ lệ các nhóm giữ nguyên qua các mốc:

| Nhóm | Tỉ lệ | Ở mốc 1000 | Hành vi (giả định) |
|---|---|---|---|
| Hỏi trợ lý | 40 % | 400 | 1 lượt chat mỗi 45–90 s (kịch bản B); bài căng thẳng: 8–25 s (kịch bản A) |
| Đọc học liệu, tutor | 25 % | 250 | lật trang mỗi 10–30 s, tải PDF, thỉnh thoảng hỏi tutor |
| Tra cứu | 20 % | 200 | thời khóa biểu, thông báo, phòng, thủ tục, quy định; 1 thao tác mỗi 5–15 s |
| Gửi hồ sơ, đặt phòng | 5 % | 50 | tạo, xem trước, xác nhận; tệp đính kèm 1–5 MB |
| Giảng viên, cán bộ | 10 % | 100 | hàng đợi hồ sơ, duyệt phòng, thông báo, bảng nắm vững |

Lưu lượng suy ra ở mốc 1000:
- **chat** khoảng 360 lượt/phút, tức khoảng 1800 lời gọi provider/phút và khoảng 45 lời gọi đồng thời;
- **đọc API** khoảng 40–60 request/giây;
- **ghi kho học liệu** khoảng 10–15 lần/giây khi đọc bình thường, và dồn tới khoảng 8 lần/giây chỉ riêng phiếu cuối giờ.

Các đợt dồn đột biến, chạy riêng từng đợt:
- **Đầu giờ:** 300 người đăng nhập trong 2 phút, chia trên 3 IP, giống 3 tòa nhà dùng chung Wi-Fi.
- **Cuối giờ:** 500 sinh viên nộp phiếu cuối giờ trong 60 s.
- **Thông báo mới:** 1000 người mở thông báo trong 60 s.

## 3. Ước lượng tài nguyên cần cho 1000 người (phải đo lại ở mốc 100 và 300)

| Tài nguyên | Cách tính | Cần |
|---|---|---|
| CPU cho chat | 360 lượt/phút × khoảng 1,1 s CPU (API 0,35–0,45; embedding 0,63; Postgres 0,1) | khoảng 6,6 lõi chạy liên tục |
| CPU cho đọc/ghi khác, frontend, Postgres | ước tính | khoảng 2–3 lõi |
| Dư cho đỉnh tải (giữ ≤ 70 %) | | **khoảng 14–16 vCPU** |
| Embedding | 360 lần/phút, trong khi 1 máy chủ tối đa khoảng 380 | **2–3 bản máy chủ mô hình** chạy song song (2,5 GB mỗi bản), hoặc INT8 (cần duyệt, vì đụng RAG) |
| RAM | 3 bản máy chủ mô hình 7,5 GB + 6–8 API worker khoảng 5 GB + Postgres 6–8 GB + ClamAV 1 GB + ASR 0,5 GB + hệ điều hành và cache | **khoảng 32 GB** (64 GB nếu muốn dư thoải mái) |
| Provider | khoảng 45 lời gọi đồng thời; hạn mức tài khoản provider phải ≥ khoảng 2000 lời gọi/phút | gateway `--concurrency` khoảng 64; kiểm hạn mức của provider |
| Chi phí gọi mô hình (DeepSeek, trả riêng, không qua GCP) | 1000 người × 5 câu/ngày × 5 lời gọi × khoảng 0,00066 USD. Đơn giá là trung bình thật từ sổ chi của gateway: 66,41 USD cho 100.527 lời gọi, gồm cả các lần chạy eval | **khoảng 16,5 USD/ngày, khoảng 360 USD/tháng** (22 ngày học). 10 câu/ngày thì khoảng 725 USD/tháng |
| Máy | Một VM khoảng 16 vCPU / 64 GB (ví dụ `e2-standard-16` hoặc `n2-standard-16`) | **khoảng 400–600 USD/tháng** (giá niêm yết, chưa tra lại hôm nay) |

## 4. Kiến trúc mục tiêu

**Đề xuất: một máy lớn (scale dọc)**, mã nguồn sẵn sàng để tách nhiều máy sau này.

```
Internet ─► Caddy (TLS, cache tĩnh) ─► frontend Next.js (2 tiến trình)
                                    └► API: 6–8 worker uvicorn, admission control, mỗi worker 1 pool Postgres
                                         ├─► máy chủ mô hình × 2–3 (API chia đều theo vòng)
                                         ├─► gateway sidecar (đồng thời khoảng 64, trần theo ngân sách)
                                         └─► Postgres 17 (cùng máy, đã chỉnh): toàn bộ dữ liệu ghi nhiều
```

So với tách nhiều máy (load balancer, Postgres riêng, file tải lên lên Cloud Storage):
- **Scale dọc:** ít việc hơn nhiều, độ trễ thấp hơn, đủ cho 1000.
- **Nhược điểm:** một máy hỏng là ngừng hết. Bù bằng: khởi động lại tự động (R1), sao lưu đang có, và quy trình dựng lại máy từ snapshot đã luyện.
- **Tách nhiều máy** chỉ cần khi mục tiêu vượt khoảng 2000–3000 người, hoặc khi chủ dự án muốn không có điểm hỏng đơn lẻ.

## 5. Việc kỹ thuật phải làm

| # | Việc | Vì sao | Cỡ | Cần duyệt? |
|---|---|---|---|---|
| W1 | **API tự lên lại khi một worker chết** (R1): `Restart=always` hoặc launcher thoát với mã lỗi khi một worker con khởi động hỏng; thêm test | Sự cố deploy 16/12 làm API ngừng 7 phút | Nhỏ | Không |
| W2 | **Kho học liệu sang Postgres:** bật `PostgresLearningRepository`, chuyển dữ liệu khối JSON sang bảng (có bản thử, kiểm đếm, quay lui được), chạy lại bộ test học liệu và harness LEARN/LEARNCLASS | 84 ms CPU mỗi lần ghi dưới khóa toàn trường; trần khoảng 12 lần ghi/giây cho cả hệ thống | Vừa | Không (giữ bản sao lưu cũ) |
| W3 | **Hội thoại sang Postgres** (đã có bản), chuyển 53.013 hội thoại | 210 MB SQLite, mỗi lượt chat đều ghi | Vừa | Không |
| W4 | **Giới hạn đăng nhập theo IP** lên 300 lần / 5 phút / IP (chủ dự án chọn 16/12); giữ 5 lần/phút/tài khoản. Bộ giới hạn tốc độ đã dùng chung qua Postgres trên cloud, không phải đổi | 20 lần / 5 phút chặn cả một tòa nhà dùng chung Wi-Fi khi vào lớp | Nhỏ | Đã duyệt |
| W5 | **Campus ops, trạng thái người dùng, idempotency, chất lượng câu trả lời, biên nhận, bộ đếm đăng nhập sang Postgres:** viết bản Postgres theo cùng port, test chạy cho cả hai bản | SQLite cho phép một người ghi một lúc; 6–8 worker sẽ tranh khóa (cùng loại với sự cố 16/12) | **Lớn** (6 kho) | Không |
| W6 | **(Đã có mã 23/12, mặc định vẫn một máy chủ: `[api] embedding_servers` trong `infra/profiles/cloud.toml`)** **Nhiều máy chủ mô hình:** khởi động 2–3 bản; adapter embedding chia đều và tránh bản đang hỏng; làm nóng trước khi báo sẵn sàng (R5) | Một bản chỉ khoảng 380 lần/phút, đúng bằng nhu cầu ở mốc 1000 | Vừa | Không (không đổi model hay index) |
| W7 | **Gateway:** đồng thời 24 → khoảng 64; trần ngày theo ngân sách; kiểm hạn mức lời gọi và token mỗi phút của tài khoản provider | Khoảng 45 lời gọi đồng thời ở mốc 1000 | Nhỏ | **Có**: ngân sách |
| W8 | **Ghi nhận lượt dùng mô hình:** gom vào file theo ngày hoặc vào Postgres; xoay vòng có giới hạn | 159.279 file và tăng mỗi lượt; ở mốc 1000 là khoảng 25.000 file/ngày | Nhỏ–vừa | Có, nếu xóa file cũ |
| W9 | **Postgres:** `shared_buffers` 6–8 GB, `max_connections` khớp tổng pool của các worker (hoặc thêm pgbouncer), `work_mem`, autovacuum; bật `pg_stat_statements` | Đang chạy cấu hình mặc định | Nhỏ | Không |
| W10 | **Frontend và Caddy:** cache dài cho `/_next/static`, nén; 2 tiến trình Next.js | Giảm CPU cho phần tĩnh khi 1000 người mở trang | Nhỏ | Không |
| W11 | **Rà trạng thái trong bộ nhớ từng worker** khác: memo, cache, khóa trong tiến trình (ví dụ `self.lock` của kho học liệu), để biết cái nào phải dùng chung khi lên 6–8 worker | Lên nhiều worker thì trạng thái riêng từng worker dễ gây sai lệch | Vừa | Không |
| W12 | **Đổi máy** lên khoảng 16 vCPU / 64 GB, chỉ sau khi mốc 300 cho số đo thật | Ước lượng ở mục 3 | Thao tác | **Có**: chi phí hằng tháng |
| W13 | **Quan sát:** công cụ lấy mẫu tài nguyên, đếm lỗi `database is locked` và traceback, p95 theo từng route, có trang hoặc log tổng hợp | Không đo được thì không biết nút cổ chai | Vừa | Không |

Không làm, trừ khi chủ dự án duyệt riêng: đổi model hoặc index, INT8, cache câu trả lời, bỏ reranker, nới bound 5 s của provider hay các bộ kiểm an toàn.

## 6. Công cụ đo

| Việc | Công cụ | Trạng thái |
|---|---|---|
| Chat | `evals/runners/rag_load_test.py` (kịch bản A/B, `--unique-questions`) | Có sẵn |
| Tải hỗn hợp theo mục 2 | `scripts/qa/load_mixed.py`: người dùng ảo async (httpx), mỗi người một tài khoản, trọng số hành vi theo bảng, p50/p95/p99 theo từng route, đối chiếu số đếm trong DB sau bài; chế độ `--burst login\|exit-ticket\|announcement` | **Phải viết** |
| Giám sát máy chủ | `scripts/qa/load_sampler.py`: mỗi 5 s ghi CPU/RSS từng tiến trình, swap, kết nối Postgres, lỗi khóa, kích thước thư mục ghi nhận mô hình | **Phải viết** (W13) |
| Máy phát tải | 1 VM `e2-standard-4` cùng vùng cho mốc 100–300; 2–3 VM cho mốc 1000, để máy phát không thành nút cổ chai | Tạo khi đo |
| Dữ liệu thử | seed 1000 tài khoản, lớp học, học liệu **trên staging**, từ catalog học kỳ mẫu (một nguồn duy nhất, `demo_semester.py`) | Phải viết bước seed quy mô lớn |

## 7. Môi trường đo

**Chỉ đo trên bản sao staging, không đo trên production:**
- Staging tạo từ snapshot đĩa production, cùng vùng, không gắn domain thật, truy cập bằng IP nội bộ hoặc qua IAP.
- Provider giả (`CAMPUS_LOADTEST_FAKE_PROVIDER=1`): 0 lời gọi trả phí, không đụng trần gateway của production.
- Mốc 100 và 300 đo trên **cùng loại máy hiện tại** (4 vCPU / 12 GB) để biết trần thật của nó.
- Mốc 1000 đo trên **loại máy dự định** (khoảng 16 vCPU / 64 GB).
- Xóa staging, máy phát tải và snapshot ngay sau mỗi đợt.

**Chi phí đo** (giá niêm yết, chưa tra lại hôm nay):

| Mốc | Chi phí |
|---|---|
| 100 + 300 (staging 4 vCPU, 1 máy phát tải, 1–2 ngày) | khoảng 5–10 USD |
| 1000 (staging 16 vCPU / 64 GB, 3 máy phát tải, 1–2 ngày) | khoảng 20–40 USD |
| Canary provider thật trên production (mục 9) | khoảng 2–5 USD |

## 8. Tiêu chí đạt (áp dụng cho từng mốc)

| Hạng mục | Ngưỡng |
|---|---|
| Thao tác đọc | p95 ≤ 1,0 s, p99 ≤ 2,5 s, lỗi < 0,5 % |
| Thao tác ghi | p95 ≤ 2,0 s, lỗi < 0,5 %, không mất hay trùng bản ghi (đối chiếu DB sau bài) |
| Chat, kịch bản B | thành công ≥ 99 %, chữ đầu tiên p95 ≤ 4 s, p95 ≤ 15 s, không lượt nào > 22 s, 503 ≤ 1 % |
| Chat, quá tải (gấp 1,5 lần mốc) | không sập, không OOM; quá tải nhận 503 "đang bận" trong ≤ 5 s |
| Đợt dồn đột biến | đăng nhập đầu giờ, phiếu cuối giờ, thông báo mới: lỗi < 1 %, p95 trong đợt ≤ 3 lần lúc bình thường |
| Tài nguyên | CPU trung bình ≤ 70 %, RAM đỉnh ≤ 85 %, swap không tăng, **0 lỗi `database is locked`**, 0 traceback |
| Chạy dài | 4 giờ ở 60 % mốc: RSS tăng < 10 %, đĩa tăng có giới hạn, p95 cuối bài không tệ hơn đầu bài quá 20 % |
| Chịu lỗi | giết 1 API worker hoặc 1 máy chủ mô hình thì dịch vụ vẫn chạy và tự lên lại trong ≤ 60 s; reboot thì tự lên lại; mất provider thì báo lỗi rõ, không treo |
| Chất lượng câu trả lời | regression gate không đổi; không chạm model, index hay bộ kiểm an toàn |

## 9. Các giai đoạn

| Giai đoạn | Nội dung | Xong khi | Ước tính công |
|---|---|---|---|
| **0. Sửa nền** | W1, W4 (sau khi chốt con số), W9, W10; viết `load_mixed.py`, `load_sampler.py`, seed quy mô lớn; deploy | Test đạt, đã deploy, công cụ chạy được ở máy local | khoảng 3–5 ngày |
| **1. Mốc 100** | Staging 4 vCPU / 12 GB; đo đủ mục 8 | Đạt mục 8 ở 100, hoặc biết rõ chỗ trượt | khoảng 1–2 ngày |
| **2. Kho dữ liệu** | W2, W3, W5, W8, W11; mỗi kho có bản chuyển dữ liệu, kiểm đếm và quay lui; chạy lại các harness kiểm định tính năng (core, remaining) trên Postgres | Mọi kho ghi nhiều ở Postgres; harness tính năng đạt như trước; deploy có sao lưu | **khoảng 2–3 tuần** |
| **3. Mốc 300** | W6, W7; đo trên staging 4 vCPU để biết trần thật của máy hiện tại, rồi suy ra đúng cỡ máy cho 1000 | Có đường cong tăng thật (100 → 300); chốt loại máy cho W12 | khoảng 2–3 ngày |
| **4. Mốc 1000** | W12 trên staging cỡ mới; đo đủ mục 8 ở 1000, quá tải ở 1500; chạy dài 4 giờ ở 600; thử chịu lỗi | Đạt mục 8 | khoảng 3–5 ngày |
| **5. Đưa lên production** | Đổi máy production (cửa sổ bảo trì, có sao lưu và đường quay lui), deploy, canary provider thật 50 người × 3 lượt, mở dần | Canary: thành công ≥ 98 %, 0 lỗi 429 từ provider, chi tiêu đúng dự toán | khoảng 1–2 ngày |

Tổng khoảng **4–6 tuần** công kỹ thuật. Phần lớn nằm ở giai đoạn 2, để không còn kho nào ghi lần lượt từng lần một. Các ước tính công là ước tính thô.

## 10. Quyết định cần chủ dự án

| # | Câu hỏi | Đề xuất |
|---|---|---|
| Q1 | Đo trên staging nhân bản (tổng khoảng 30–55 USD cho cả 3 mốc)? | **Có**, không đo trên production |
| Q2 | Giới hạn đăng nhập mới cho mỗi IP? | 300 lần / 5 phút / IP, dùng chung qua Postgres; giữ 5 lần/phút/tài khoản |
| Q3 | Ngân sách gọi mô hình khi mở cho 1000 người? | Dự toán khoảng 360 USD/tháng ở mức 5 câu/người/ngày (khoảng 725 USD ở 10 câu). Bắt đầu với trần 25 USD / 40.000 lời gọi mỗi ngày, nâng theo số thật của 2 tuần đầu. Kiểm hạn mức của tài khoản provider trước |
| Q4 | Ngân sách máy hằng tháng? | Khoảng 400–600 USD/tháng cho một máy 16 vCPU / 64 GB; chốt loại máy sau mốc 300 |
| Q5 | Một máy lớn (đề xuất) hay nhiều máy không có điểm hỏng đơn lẻ (đắt hơn, thêm khoảng 2–3 tuần công)? | Một máy lớn, kèm khởi động lại tự động và quy trình dựng lại từ snapshot |
| Q6 | Có cho chuyển các kho SQLite sang Postgres trên production (giai đoạn 2, có sao lưu và đường quay lui)? | **Có**: bắt buộc cho mốc 1000 |

Làm được ngay mà không cần chờ quyết định: giai đoạn 0 trừ W4, và phần lập trình của giai đoạn 2 trên máy local. Giai đoạn 1 cần Q1. Đổi máy cần Q4.

## 11. Giới hạn

- Hành vi của người dùng thật (tỉ lệ nhóm, nhịp hỏi, giờ cao điểm) là giả định; phải đo lại sau khi mở.
- Hạn mức lời gọi và token mỗi phút của provider ở 2000 lời gọi/phút chưa kiểm; có thể phải nâng gói tài khoản provider.
- Các con số ở mục 3 suy từ số đo trên máy khác; mốc 100 và 300 sẽ thay bằng số đo thật trước khi chốt máy và ngân sách.

## 12. Tiến độ

**16/12 — giai đoạn 0 (mã nguồn, chưa deploy).** Chủ dự án duyệt các đề xuất ở mục 10; phần trả phí DeepSeek (canary thật, nâng trần gateway) để lại tới khi nạp hạn mức, mọi lần đo dùng provider giả.
- W1: unit API `Restart=always` (test trong `test_cloud_kit.py`).
- W4: giới hạn đăng nhập theo IP 300 / 5 phút.
- W10: Caddy chuyển thẳng `/_next/static/*` sang frontend (Next đã đặt cache một năm, `immutable`); proxy trang của API dùng chung một httpx client mỗi worker thay vì tạo mới mỗi request (đo: tạo một client tốn khoảng 16 ms CPU). Caddyfile mới đã qua `caddy validate` trên VM.
- W13 và công cụ: `scripts/qa/load_mixed.py` (người dùng ảo theo tỉ lệ mục 2, đợt đăng nhập dồn), `scripts/qa/load_sampler.py` (CPU, RAM, swap từng unit qua cgroup, kết nối Postgres, đếm traceback và `database is locked`), `scripts/qa/seed_load_accounts.py` (tài khoản `lt.*` chỉ chạy được trên bản sao staging có `/etc/campus247/STAGING-LOADTEST`). Chạy thử 12 người trên runtime local: 242 request, 0 lỗi; sampler chạy chỉ đọc trên VM.
- W9 (tinh chỉnh Postgres) làm cùng lúc chọn máy, vì các con số phụ thuộc RAM của máy đích; máy hiện tại đã dùng swap lúc nhàn rỗi nên không tăng `shared_buffers` trên máy này.

**16/12 — staging và mốc 100 (provider giả, không tốn tiền DeepSeek).** Staging là bản sao đĩa production (`campus247-staging`, cùng máy `e2-custom-4-12288`), không IP ngoài, không NAT, không service account: không ra được internet, không gọi được DeepSeek hay bucket sao lưu. Gateway dùng `evals/load/fake_provider.py` (trễ như provider thật); trần ngày của gateway chỉ được nâng trên staging vì trần đếm cả lời gọi giả. Máy phát tải riêng (`campus247-loadgen`, 4 vCPU) gọi qua HTTPS với chứng chỉ thật. 1000 sinh viên `lt.sv*`, 60 cán bộ, 40 giảng viên; mỗi sinh viên có thời khóa biểu và 6 lớp học liệu của lớp mình (6297 thành viên; kho học liệu 16 MB).

Mốc 100 người, 10 phút tải đều sau 2 phút tăng dần, tỉ lệ nhóm như mục 2:

| Lần đo | Chat trả lời | Chat p50 / p95 | Thao tác khác p50 / p95 | API (2 worker) | Ghi chú |
|---|---|---|---|---|---|
| Mã hiện tại (học liệu SQLite) | 225/292 (77 %) | 25 s / 59 s | 1–2 s / 4–5 s | 2,6 lõi đỉnh, event loop nghẽn | 19 lần graph quá 22 s |
| + W2 học liệu sang Postgres | (trần gateway của staging) | — | **20–30 ms / 0,3–0,4 s** | | lưu vị trí đọc p50 25 ms |
| + bỏ liệt kê thư mục kế toán mỗi lượt chat | **379/380 (99,7 %)** | **5,3 s / 7,7 s** | 30 ms / dưới 1 s | 1,5 lõi trung bình, 3,1 đỉnh | 1 lỗi 502 trên 4443 request |

Nguyên nhân tìm được bằng đo:
1. Kho học liệu SQLite: mỗi lần đọc hoặc ghi học liệu nạp lại cả khối JSON 16 MB trong event loop; 25 người đọc tài liệu đủ làm nghẽn cả 2 worker, kéo chậm mọi request khác kể cả chat. Đã chuyển sang Postgres (W2, `b1754fb`) với đường ghi hẹp cho lưu vị trí đọc.
2. Mỗi lượt chat gọi `model_budget()`, liệt kê hàng chục nghìn file ghi nhận của máy chủ mô hình trong event loop (khoảng 1 s mỗi lần). Ở chế độ chỉ ghi nhận, kết quả không bao giờ chặn lượt chat; giờ dùng lại ảnh chụp trong 60 s (`dee7f3b`). W8 (gom file ghi nhận) vẫn cần làm.
3. Máy chủ mô hình không bao giờ khởi động lại được nếu sập đúng lúc ghi bản ghi kế toán (tìm thấy trên bản sao đĩa, `4b48651`).

**16/12 — mốc 300 trên máy hiện tại (4 vCPU / 12 GB), provider giả.**

| Lần đo | Chat trả lời | Chat p50 / p95 | Lỗi / request | CPU máy (TB / đỉnh) | Ghi chú |
|---|---|---|---|---|---|
| Sau W2 + ảnh chụp kế toán | 582/950 (61 %) | 24 s / 40 s | 376 / 12 720 | 72 % / 88 % | 143 lượt bị từ chối vì bận (503), 206 lượt quá 22 s; API 2 worker chạy gần hết 2,5 lõi |
| + 3 bản sửa CPU bên dưới | **1129/1130** | **6,4 s / 12 s** | **1 / 13 650** | 64 % / 91 % | nudges p50 3,4 s → 0,16 s; lưu vị trí đọc p50 1,3 s → 58 ms |

Ba chỗ tốn CPU tìm bằng bộ lấy mẫu stack trong tiến trình API trên staging (`CAMPUS_PROFILE_SAMPLER`, `evals/load/sitecustomize.py`):
1. `cbd8441` — truy hồi RAG chạy regex khớp tên tài liệu trên từng đơn vị (9 173) dù chỉ có vài trăm tên: giờ khớp mỗi tên một lần. Kết quả truy hồi giống hệt trên 600 câu hỏi (câu của bài tải + các bộ eval); CPU truy hồi mỗi lượt 217 → 78 ms. Không đổi mô hình, chỉ mục, ngưỡng hay luật an toàn.
2. `0cf47f1` — gợi ý hằng ngày (nudges) giải nén lại hai ảnh chụp release mỗi request; giờ giữ bản đã giải nén cho tới khi file đổi.
3. `77b74ab` — worker học liệu mở tới 3 transaction ghi toàn tenant mỗi 5 s dù không có việc; giờ đọc trước 4 collection nhỏ không khóa, chỉ mở transaction khi có việc (vẫn kiểm lại dưới khóa).

Trần thật của máy hiện tại: khoảng 300 người dùng cùng lúc với tỉ lệ nhóm của mục 2 (CPU trung bình 64 %, đỉnh 91 %); 1000 người cần máy lớn hơn (W12).

**16/12 — mốc 1000 (3 máy phát tải, mỗi máy một địa chỉ và một phần ba tài khoản: `load_mixed.py --part K/3`), provider giả.** Mỗi lần: 10 phút tăng dần + 10 phút tải đều, tỉ lệ nhóm như mục 2 (402 người chat, 250 đọc học liệu, 201 xem trang, 48 ghi, 99 cán bộ/giảng viên).

| Máy staging | Thiết lập | Request / lỗi | Chat trả lời | Chat p50 / p95 | CPU máy TB / lúc tải đều / đỉnh | API / Postgres (lõi đỉnh) |
|---|---|---|---|---|---|---|
| 16 vCPU / 64 GB | 8 worker, BLAS mặc định | 58 287 / 2 | 4960/4962 | 6,4 s / 10,5 s | 66 % / 85–96 % / 97 % | 16,5 / 2,6 |
| 16 vCPU / 64 GB | 8 worker, **1 luồng BLAS** | 58 853 / **0** | 5103/5103 | **4,6 s / 6,1 s** | 25 % / 30–44 % / 57 % | 6,5 / 3,8 |
| **8 vCPU / 32 GB** | 6 worker, 1 luồng BLAS | 58 813 / **1** | 5097/5098 | **4,65 s / 6,2 s** | 46 % / 60–76 % / 86 % | 4,4 / 2,6 |
| 4 vCPU / 12 GB (máy hiện tại), **mốc 500** | 2 worker, 1 luồng BLAS, cấu hình như production | 24 320 / 197 | 1780/1975 (190 lượt bị từ chối vì bận) | 11 s / 21 s | 65 % / 80–86 % / 93 % | 3,0 / 1,4 |

Thiết lập Postgres khi đo 8–16 vCPU (W9): `shared_buffers` 4–8 GB, `effective_cache_size` 20–40 GB, `max_connections` 150, `work_mem` 16 MB, `pg_stat_statements`. Gateway: đồng thời 64 (W7) với provider giả.

Kết luận đo được:
1. **Luồng BLAS là chỗ tốn CPU lớn nhất** (`457e644`): numpy/OpenBLAS mở một luồng quay vòng cho mỗi lõi trong mỗi worker để nhân vector truy vấn (vài ms trên một lõi). Một luồng mỗi worker: API từ 12–13 lõi xuống 3–4 lõi ở mốc 1000. Áp dụng cho cả máy hiện tại.
2. **Máy hiện tại (4 vCPU)** sau các bản sửa: khoảng 300–400 người cùng lúc. Mốc 500 quá tải (API dùng hết 2 worker, 10 % lượt chat bị từ chối vì bận).
3. **1000 người: máy 8 vCPU / 32 GB là đủ** (`e2-standard-8`), không cần 16 vCPU như ước lượng ở mục 3: 1 lỗi trên 58 813 request, chat p95 6,2 s, CPU lúc tải đều 60–76 %. Chi phí ước khoảng một nửa máy 16 vCPU (giá niêm yết, chưa tra lại hôm nay). Đổi máy production vẫn là quyết định của chủ dự án (W12). **Đính chính 23/12:** bài đo này chỉ hỏi lặp lại 12 câu nên máy chủ mô hình gần như không phải làm việc; với câu hỏi không lặp và mã hiện nay, 8 vCPU không đủ cho 1000 người (`docs/08-quality/KIEM_DINH_BAOMAT_HIEUNANG_20261223.md`).
4. Truy vấn tốn nhất của Postgres ở mốc 1000 là đọc nội dung chunk để kiểm nguồn RAG (khoảng 24 lần mỗi lượt chat, 9–18 ms mỗi lần). Có thể gộp thành ít lần đọc hơn, nhưng đó là đường kiểm nguồn của RAG: chưa sửa, cần chủ dự án đồng ý.
5. Chưa đo với DeepSeek thật (chủ dự án hoãn phần trả phí): độ trễ provider thật, hạn mức lời gọi/token mỗi phút của tài khoản và trần ngày của gateway ở mức 1000 người vẫn là việc phải làm khi có hạn mức.

**16/12 — quá tải và chịu lỗi (staging 8 vCPU / 32 GB, 6 worker, provider giả).**

- **Quá tải 1,5×** (1000 người với thời gian nghỉ còn 2/3, tương đương lượng request của khoảng 1500 người; chỉ có 1000 tài khoản sinh viên): 82 151 request, tỉ lệ lỗi 0,8 %. Khoảng 10 % lượt chat bị từ chối có kiểm soát (503 "bận", giới hạn 16 lượt mỗi worker), chat p50 12 s / p95 23 s. Các trang khác vẫn nhanh (p50 0,2 s); không tiến trình nào sập. Hệ thống hạ tải chứ không đổ.
- **Chịu lỗi dưới 600 người** (20 phút, gây lỗi theo giờ):

| Lúc | Gây lỗi | Ảnh hưởng thấy ở phía người dùng |
|---|---|---|
| phút 8 | `kill -9` một worker API | Không có lỗi: uvicorn dựng lại worker (6 worker sau 20 s) |
| phút 12 | khởi động lại Postgres | 2 lỗi 503, hồi phục sau 1 s |
| phút 16 | khởi động lại máy chủ mô hình | Không có lỗi |
| phút 18 | khởi động lại gateway | **Khoảng 60 s mọi trang trả 502**: unit API `Requires=` gateway nên systemd khởi động lại cả API |

  Sửa ở `43ffe8a` (API `Wants=` gateway, vẫn khởi động sau nó). Đo lại dưới 150 người: tiến trình API giữ nguyên, không có 502, chỉ 5 lượt chat đang chạy dở trả lỗi (đóng an toàn).

**16/12 — chạy dài 4 giờ, 600 người (staging 8 vCPU).** Không thấy rò rỉ bộ nhớ:
- API tăng khoảng 40 MB/giờ (4,57 lên 4,69 GB trong 3 giờ cuối).
- Gateway lên 3,3 GB rồi đứng yên; đó là page cache của sổ ghi.
- Bộ nhớ còn trống giảm 1,2 GB sau 4 giờ, còn 20,8 GB.

Nhưng chat chỉ chạy thật trong giờ đầu. Phiên đăng nhập hết hạn sau 1 giờ, và `chat()` của công cụ đo không đăng nhập lại như các thao tác khác, nên từ phút 60 mọi lượt chat nhận 401 rồi 429; các nhóm khác không lỗi. Đã sửa công cụ ở `f5b81b0`, có test. Kết luận độ bền của đường chat qua nhiều giờ vẫn **chưa đo**.

**16/12 — mốc 2000 người (staging 16 vCPU / 64 GB).**

Cấu hình:
- 12 worker API, gateway giả với giới hạn đồng thời 128.
- Postgres: shared_buffers 8 GB, max_connections 150.
- 2000 tài khoản sinh viên, 120 cán bộ, 80 giảng viên.
- 6 tiến trình phát tải trên 3 máy: mỗi máy dùng 8 % CPU (đỉnh 15 %), nên không phải nút nghẽn.
- Tăng dần trong 15 phút, rồi tải đều 15 phút.

| | Kết quả |
|---|---|
| Lỗi / request | 133 / 172 941 (0,08 %) |
| Chat lúc tải đều | 9905 / 9963 trả lời, khoảng 660 lượt/phút; p50 5,8 s, p95 10,6 s, p99 18 s |
| Chat 5 phút cuối | p50 5,5 s, p95 7,3 s |
| Chat cuối giai đoạn tăng tải (phút 10–20) | p95 16–20 s, 54 lượt 503 "bận" |
| Trang khác lúc tải đều | p50 0,05 s, p95 0,41 s |
| Lưu vị trí đọc | p95 2,5 s, p99 4,6 s (ở mốc 1000 là dưới 0,5 s) |
| CPU máy | trung bình khi tải đều 75–90 %, đỉnh 91 %. API khoảng 8 lõi (đỉnh 16), Postgres khoảng 3,6–4,7 lõi |

**Kết luận:**
- Máy 16 vCPU chịu được 2000 người, nhưng sát trần: CPU 75–90 % và chat chậm gấp khoảng 1,7 lần so với mốc 1000 trên 8 vCPU.
- Không đo được máy lớn hơn vì quota của dự án GCP là 32 vCPU cho tất cả các máy.

**Hai nút nghẽn kế tiếp, cả hai ở Postgres:**
1. **Đọc chunk kiểm nguồn RAG.** Khoảng 1,13 triệu lần gọi, 12 ms mỗi lần, chiếm phần lớn CPU Postgres. Gộp lại thành một truy vấn mỗi lượt sẽ giảm mạnh, nhưng việc này chạm vào kiểm nguồn nên cần chủ dự án duyệt.
2. **Khóa toàn trường của kho học liệu.** `SELECT revision FROM learning.tenant_state ... FOR UPDATE`: 106 nghìn lần, trung bình 88 ms, chủ yếu là chờ khóa.
   - Mọi giao dịch ghi học liệu, kể cả giao dịch hẹp như lưu vị trí đọc, đều giữ khóa trên dòng của cả trường cho đến khi commit.
   - Một giao dịch nạp toàn bộ kho có thể kéo dài hàng trăm ms (riêng đọc bảng audit trung bình 261 ms, 610 lần).
   - Hướng sửa: giao dịch hẹp không giữ khóa toàn trường (dùng khóa theo dòng và kiểm phiên bản của chính bản ghi), và tìm xem ai còn mở giao dịch nạp toàn bộ khi có tải. Việc này đổi cách khóa của kho nên cần thiết kế và test kỹ, chưa làm.

**Phụ:** thao tác xem trước `member-create` của admin trên Postgres mất khoảng 3 s, vì nó nạp cả kho. Thao tác này không nằm trong tải người dùng. Bước seed cho staging nay ghi trực tiếp qua giao dịch của repository (`e966a23`): 6000 thành viên trong 6 s.

**Ước lượng khi vượt 2000:** cần sửa hai điểm trên rồi đo lại, hoặc chuyển sang nhiều máy cùng Postgres riêng (Cloud SQL). Giới hạn đồng thời và độ trễ thật của DeepSeek vẫn chưa đo.

**17/12 — sửa khóa toàn trường của kho học liệu, đo lại mốc 2000** (cùng staging 16 vCPU, cùng tham số, cùng seed tải; thống kê Postgres được reset trước khi chạy).

Đính chính: số liệu `pg_stat_statements` dùng ở mục trên là số cộng dồn qua mọi lượt đo trước và bước seed qua API. Vì vậy con số "610 lần nạp toàn bộ kho" không thuộc riêng lượt đo 2000. Kết luận về khóa vẫn đúng, vì nó dựa trên code và trên p95 của thao tác lưu vị trí đọc.

Sửa ở `c1f5d4d`:
- **Giao dịch toàn trường:** giữ độc quyền khóa advisory của trường, và vẫn khóa dòng `tenant_state` như cũ.
- **Giao dịch hẹp** (lưu vị trí đọc, nộp phiếu ra lớp): giữ khóa đó ở chế độ chia sẻ cùng khóa độc quyền theo từng người, và không tăng `revision`.

Test trên Postgres thật (`tests/learning_entry/test_learning_locks_postgres.py`) cho thấy:
- Người khác nhau không chờ nhau.
- Cùng một người thì ghi lần lượt.
- Giao dịch toàn trường chờ các giao dịch hẹp đang chạy, và giao dịch hẹp chờ nó rồi thấy dữ liệu nó đã commit.

Với bản code cũ, 2 trong 6 test fail (đúng 2 test thể hiện thay đổi); 4 test về an toàn đạt trên cả hai bản. Bộ test học liệu đạt 242 passed, 1 skipped, gồm cả test Postgres thật.

| Mốc 2000, giai đoạn tải đều | Trước khi sửa | Sau khi sửa |
|---|---|---|
| Lỗi / request | 133 / 172 941 | **2 / 174 395** |
| Lưu vị trí đọc p95 / p99 | 1,7 s / 3,5 s | **0,3 s / 1,0 s** |
| Chat p50 / p95 / p99 | 5,8 / 10,6 / 18,2 s | **5,6 / 8,6 / 11,5 s** |
| Chat 503 "bận" | 14 | 1 |
| Trang khác p95 | 0,41 s | 0,31 s |
| Chat p95 ở cuối giai đoạn tăng tải (phút 10–15) | 20 s | 6,9 s |
| CPU máy cả lượt: trung bình / đỉnh | 56 % / 91 % | 54 % / 91 % |

**Truy vấn Postgres tốn nhiều nhất trong lượt đo sạch:**
1. Đọc chunk kiểm nguồn RAG: 364 nghìn lần, 12 ms mỗi lần, khoảng 2,5 lõi Postgres. Đây là việc tiếp theo, cần chủ dự án duyệt.
2. Chờ khóa chia sẻ của giao dịch hẹp: 18,8 nghìn lần, trung bình 20 ms.
3. `knowledge_release_pointer ... FOR UPDATE`: 20 nghìn lần, 5,8 ms mỗi lần.

CPU vẫn là giới hạn của máy 16 vCPU: API khoảng 8 lõi, Postgres khoảng 4 lõi khi tải đều.

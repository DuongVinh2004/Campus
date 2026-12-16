# Kế hoạch kiểm định và nâng sức tải trên bản deploy — 16/12/2026

**Mục tiêu:** bản deploy `campus247.duckdns.org` phục vụ ổn định **100 người dùng cùng lúc**, dùng mọi tính năng chứ không chỉ chat, với số đo thật trên đúng loại máy đang chạy. Chỗ nào không đạt thì nâng cấp theo thứ tự rẻ trước, đo lại sau mỗi bước.

**Bằng chứng mà kế hoạch này sẽ tạo ra:** số đo từ các người dùng ảo chạy kịch bản do mô hình viết, gọi API thật, kết quả so bằng code. Câu trả lời của trợ lý dùng provider giả, trừ một bài canary có ngân sách riêng. Hành vi của người dùng thật chưa đo; mục 2 nêu các giả định về nhịp dùng.

## 1. Hiện trạng (đo ngày 16/12)

| Hạng mục | Giá trị | Ghi chú |
|---|---|---|
| Máy | `e2-custom-4-12288`: 4 vCPU AMD EPYC 2,0 GHz, 12 GB RAM, swap 2 GB, đĩa 96 GB (đã dùng 35 %) | Thiết kế 15/11 tính cho 8 GB; nay là 12 GB |
| RAM lúc nhàn rỗi | đã dùng 6,0 GB, còn khoảng 5,9 GB; **swap đã dùng 1,2 GB** | Trong ngân sách RAM cũ không có ClamAV (1,0 GB) và ASR (0,44 GB) |
| Tiến trình lớn | máy chủ mô hình 2,5 GB, ClamAV 1,0 GB, 2 API worker khoảng 0,6 GB mỗi cái, ASR 0,44 GB, frontend 0,1 GB, gateway 0,1 GB, Postgres 17 | |
| API | `knowledge_platform.py serve --workers 2` | |
| Gateway provider | đồng thời tối đa 24, **trần 5 USD và 2000 lời gọi mỗi ngày** | Mỗi lượt chat khoảng 5 lời gọi, nên trần cho phép khoảng 400 lượt chat mỗi ngày cho toàn trường |
| Giới hạn đăng nhập theo IP | 20 lần / 5 phút / địa chỉ IP (`bootstrap/app.py:279`) | Một lớp ngồi sau cùng Wi-Fi trường sẽ dùng chung một IP |
| Giới hạn theo tài khoản | chat 30/phút, hồ sơ 20/phút, đặt phòng 10/phút, quyền riêng tư 10/phút; đoán mật khẩu 5/phút/tài khoản (dùng chung giữa các worker từ PR #88) | |

**Đã đo trước đây, nhưng không phải trên VM này** (`evals/results/cloud-sim-20261115`, `real-load-20261116`, `rag-load/e16-*`):
- **Chỉ đo chat.** Máy local, 100 người, kịch bản A: thành công 99,5 %, p95 khoảng 11,8 s.
- **Docker giả lập 4 CPU:** kịch bản B: 100 %, p95 8,3 s. Kịch bản A khi đã khởi động nóng: 99,5 %, p95 12,9 s. Ngay sau khi khởi động: **89 %**, vì nhánh vector hết giờ.
- Provider thật, 100 × 2 lượt: 99,5 %, p95 13,1 s.

**Chưa từng đo:**
- VM thật; các tính năng thêm sau 20/11 (học liệu, tutor, phòng học, hồ sơ, thông báo, thủ tục, quy định);
- đăng nhập dồn dập;
- tải lên tệp;
- chạy liên tục nhiều giờ.

**Rủi ro đã thấy, cần kiểm và xử lý:**

| # | Rủi ro | Bằng chứng |
|---|---|---|
| R1 | Một worker chết khi khởi động thì API ngừng hẳn, không tự khởi động lại: uvicorn thoát với mã 0, mà systemd chỉ khởi động lại khi thoát lỗi (`Restart=on-failure`) | Sự cố deploy 16/12, API ngừng 7 phút |
| R2 | Giới hạn đăng nhập theo IP chặn cả lớp đăng nhập cùng lúc (100 người cùng một IP thì 80 người nhận 429) | Đọc mã; chưa đo |
| R3 | Trần gateway 2000 lời gọi/ngày hết sau khoảng 400 lượt chat, rồi chat dừng cho mọi người tới hết ngày | Cấu hình unit `campus247-gateway` |
| R4 | Thiếu RAM: đã dùng swap lúc nhàn rỗi; dưới tải, máy chủ mô hình hoặc API có thể bị chậm vì swap, hoặc bị OOM | `free -m`, `swapon` |
| R5 | Ngay sau khởi động, nhánh vector hết giờ (89 % thành công trong lần giả lập) | Docker giả lập ngày 16/11 |
| R6 | Nhiều kho SQLite (campus ops, học liệu, quyền riêng tư, bộ đếm đăng nhập…) bị ghi đồng thời từ 2 worker và báo `database is locked` | Lỗi cùng loại đã xảy ra ở bộ đếm đăng nhập |
| R7 | Thư mục ghi nhận lượt dùng mô hình tăng không giới hạn: hơn 50 000 file, thêm 1 file mỗi lượt suy luận | Memory 07/12 |

## 2. Tải mục tiêu: "100 người dùng cùng lúc, mức trung bình"

100 người **đang đăng nhập và thao tác** cùng lúc, chia theo vai trò và hành vi (giả định, chưa đo từ người thật):

| Nhóm | Số người | Hành vi mỗi người |
|---|---|---|
| Sinh viên hỏi trợ lý | 40 | 1 lượt chat mỗi 45–90 s (kịch bản B); bài căng thẳng: 8–25 s (kịch bản A) |
| Sinh viên đọc học liệu, tutor | 25 | Mở bài giảng, lật trang mỗi 10–30 s, tải PDF; thỉnh thoảng hỏi tutor |
| Sinh viên tra cứu | 20 | Thời khóa biểu, thông báo, phòng trống, thủ tục, quy định; 1 thao tác mỗi 5–15 s |
| Sinh viên gửi hồ sơ / đặt phòng | 5 | Tạo, xem trước, xác nhận; tải tệp đính kèm 1–5 MB |
| Giảng viên, cán bộ | 10 | Hàng đợi hồ sơ, duyệt phòng, soạn thông báo, xem bảng nắm vững |

Các đợt dồn đột biến, chạy riêng từng đợt:
- **Đầu giờ học:** 100 người đăng nhập trong 2 phút, **từ cùng một IP**.
- **Cuối giờ:** 50 sinh viên nộp phiếu cuối giờ trong 60 s.
- **Ngay sau khi có thông báo mới:** 100 người mở thông báo trong 30 s.

## 3. Tiêu chí đạt

| Hạng mục | Ngưỡng |
|---|---|
| Thao tác đọc (trang, danh sách, tra cứu) | p95 ≤ 1,0 s, p99 ≤ 2,5 s, lỗi < 0,5 % |
| Thao tác ghi (hồ sơ, đặt phòng, phiếu) | p95 ≤ 2,0 s, lỗi < 0,5 %, không mất hay trùng bản ghi (đối chiếu số đếm trong DB sau bài) |
| Chat, kịch bản B | thành công ≥ 99 %, chữ đầu tiên p95 ≤ 4 s, p95 ≤ 15 s, không lượt nào > 22 s, 503 ≤ 1 % |
| Chat, kịch bản A (quá tải) | không sập, không OOM; lượt quá tải nhận 503 "đang bận" trong ≤ 5 s; không lượt nào treo > 22 s |
| Đăng nhập dồn từ 1 IP | 100/100 đăng nhập đúng thì thành công; đoán sai vẫn bị chặn đúng 5 lần/phút/tài khoản |
| Tải lên tệp | 5 tệp × 5 MB cùng lúc: thành công, quét virus xong, p95 ≤ 10 s |
| Tài nguyên | RAM đỉnh ≤ 85 %, swap không tăng trong trạng thái ổn định, CPU trung bình ≤ 75 %, không có `database is locked` hay traceback trong log |
| Chạy dài (2 giờ ở 50 người) | RSS mỗi tiến trình tăng < 10 %, đĩa tăng có giới hạn, p95 cuối bài không tệ hơn đầu bài quá 20 % |
| Chịu lỗi | giết 1 API worker thì dịch vụ vẫn chạy hoặc tự lên lại trong ≤ 60 s; khởi động lại cả máy thì tự lên lại; máy chủ mô hình chết thì báo lỗi rõ, không treo |
| Chất lượng câu trả lời | không đổi: không chạm model, index, bound 5 s của provider hay bộ kiểm an toàn nếu chủ dự án chưa duyệt |

## 4. Môi trường đo

**Đề xuất: không đo trên máy production.** Đo trên một **bản sao staging**:

- Tạo từ snapshot đĩa của `campus247-server`, cùng loại máy `e2-custom-4-12288`, cùng vùng.
- Không gắn domain production. Truy cập bằng IP nội bộ hoặc qua IAP.
- Bật provider giả (`CAMPUS_LOADTEST_FAKE_PROVIDER=1`), nên **0 lời gọi trả phí** và không đụng trần gateway của production.
- Seed 100 tài khoản thử và dữ liệu học kỳ mẫu **chỉ trên bản sao**.

**Máy phát tải:** một VM nhỏ `e2-standard-2` cùng vùng. Không chạy từ máy local qua Internet, vì độ trễ mạng sẽ che số đo p95 ở mức mili giây.

**Chi phí ước tính** (giá niêm yết GCP, chưa tra lại hôm nay): staging khoảng 0,15 USD/giờ, máy phát tải khoảng 0,08 USD/giờ, snapshot vài USD. Một đợt đo đầy đủ 1–2 ngày tốn **khoảng 5–10 USD**. Xóa cả hai VM ngay sau đợt đo.

Lý do không đo trên production:
- **Trần gateway:** một bài 100 người dùng provider thật tiêu khoảng 1000 lời gọi, tức nửa trần ngày, và chặn chat của người dùng thật.
- **Rủi ro vận hành:** muốn bỏ giới hạn theo tài khoản thì phải khởi động lại với cờ kiểm thử, tức là nới bảo vệ trên production.
- **Rủi ro dữ liệu:** dữ liệu thử lẫn vào dữ liệu thật.

**Ngoại lệ cuối kế hoạch:** một **canary nhỏ trên production**, chỉ đọc và chat bằng provider thật: 20 người × 3 lượt (khoảng 300 lời gọi, dưới 1 USD), làm vào giờ vắng, khi chủ dự án đã duyệt.

## 5. Công cụ

| Việc | Công cụ | Trạng thái |
|---|---|---|
| Chat | `evals/runners/rag_load_test.py` (kịch bản A/B, `--unique-questions`) | Có sẵn, đã dùng |
| Tải hỗn hợp theo bảng mục 2 | `scripts/qa/load_mixed.py`: người dùng ảo async (httpx), mỗi người một tài khoản, trọng số hành vi theo mục 2, ghi p50/p95/p99 theo từng route, mã lỗi và số đếm trong DB | **Phải viết.** Dùng lại phần đăng nhập, `uuid7` và kiểm ở biên của `remaining_features_strict_audit.py` |
| Đợt dồn đột biến | các chế độ `--burst login|exit-ticket|announcement` của `load_mixed.py` | Phải viết |
| Giám sát trên máy chủ | `scripts/qa/load_sampler.py`: mỗi 5 s ghi CPU/RSS từng tiến trình, swap, số kết nối Postgres, số dòng lỗi và `database is locked` trong journal, kích thước thư mục ghi nhận mô hình | Phải viết |
| Chịu lỗi | script shell trên staging: `kill` 1 worker, restart máy chủ mô hình, reboot | Phải viết |
| Báo cáo | `evals/results/cloud-load-2026MMDD/` gồm JSON thô, `RESULT.md` và so với ngưỡng mục 3 | |

## 6. Các giai đoạn

### Giai đoạn 0 — Sửa các rủi ro đã biết (trên máy local trước, rồi deploy)

Không cần đo tải mới biết phải sửa những mục sau:

1. **R1. API tự lên lại khi một worker chết.**
   - Đổi unit `campus247-api` sang `Restart=always` (có `RestartSec`), hoặc làm launcher trả mã lỗi khi một worker con khởi động hỏng.
   - Kiểm bằng `kill` một worker trên staging.
2. **R2. Đăng nhập theo IP.**
   - Giữ giới hạn 5 lần/phút/tài khoản (đã dùng chung giữa các worker).
   - Nâng giới hạn theo IP lên mức chứa được một lớp, ví dụ 200 lần / 5 phút, và chuyển nó sang store dùng chung Postgres (`rate_limit_store=postgres`) để không nhân theo số worker.
   - Thay đổi đụng bảo vệ đăng nhập, nên **chủ dự án duyệt con số trước** (mục 8).
3. **R5. Làm nóng trước khi mở cửa.**
   - Sau khi khởi động, chạy vài truy vấn embedding và retrieval trước khi `health/ready` báo sẵn sàng.
   - Không đổi bound hay model.
4. **R6.** Rà mọi kho SQLite ghi từ nhiều worker:
   - đủ `timeout`/`busy_timeout`, WAL bật một lần;
   - bước khởi tạo chịu được nhiều worker cùng chạy, như bản sửa PR #89;
   - thêm test nhiều tiến trình cho từng kho.
5. **R7.** Giới hạn hoặc xoay vòng thư mục ghi nhận lượt dùng mô hình. Trước đó kiểm xem có ai còn đọc các file cũ không; việc xóa dữ liệu cũ cần chủ dự án đồng ý.

**Xong khi:** từng mục có test, đã deploy, và kiểm lại được trên staging.

### Giai đoạn 1 — Dựng staging và đo mốc nền

1. Snapshot đĩa production, tạo staging và máy phát tải; seed 100 tài khoản; bật provider giả.
2. Đo từng phần riêng, mỗi bài 10 phút:
   - đọc (20 → 50 → 100 người);
   - ghi;
   - chat B;
   - chat A;
   - từng đợt dồn đột biến.
3. Ghi mốc nền vào `RESULT.md`: thành phần nào đầy trước (CPU API, máy chủ mô hình, RAM, Postgres, SQLite).

**Xong khi:** có bảng số đo cho mọi dòng của mục 3, và biết nút cổ chai thứ nhất.

### Giai đoạn 2 — Nâng cấp theo thứ tự rẻ trước, đo lại sau mỗi bước

Chỉ làm những mục mà số đo giai đoạn 1 cho thấy cần. Mỗi mục đo lại đúng bài vừa trượt, rồi chạy lại cả bộ.

| Thứ tự | Đòn bẩy | Khi nào dùng | Cần duyệt? |
|---|---|---|---|
| 1 | Chỉnh cấu hình: số lượt đang chạy tối đa mỗi worker (K), đồng thời gateway, pool Postgres, `shared_buffers` | 503 sớm hoặc chờ pool | Không |
| 2 | Cache phía đọc: header cache cho tài nguyên tĩnh, ETag cho trang học liệu, memo ngắn cho danh sách thông báo, thời khóa biểu, phòng | Đọc p95 > 1 s | Không |
| 3 | Bớt RAM: tắt dịch vụ không dùng tới (ví dụ ASR nếu giọng nói vẫn ít dùng); ClamAV chỉ nạp khi có tải lên | Dùng swap, RAM > 85 % | Có: tắt tính năng là quyết định sản phẩm |
| 4 | Thêm API worker (2 → 3) | CPU API bão hòa và RAM còn dư | Không, nếu RAM cho phép |
| 5 | Nâng máy: 4 vCPU / 16 GB, rồi 8 vCPU / 16 GB nếu CPU vẫn là nút cổ chai | RAM hoặc CPU vẫn không đạt sau các bước trên | **Có**, vì tốn thêm tiền hằng tháng |
| 6 | Cache câu trả lời lặp lại (L2 `CAMPUS247_RAG_ANSWER_CACHE`), INT8 embedding | Chat không đạt vì CPU máy chủ mô hình | **Có**, vì đụng RAG; phải qua regression gate |
| 7 | Trần gateway theo dự toán thật (mục 7) | Luôn phải chốt trước khi mở cho 100 người | **Có**, vì tốn tiền |

### Giai đoạn 3 — Chạy dài và chịu lỗi trên staging

1. Chạy 2 giờ ở mức 50 người, hỗn hợp theo mục 2.
2. Trong lúc chạy:
   - giết 1 worker;
   - khởi động lại máy chủ mô hình;
   - reboot staging ở cuối.
3. So RSS, đĩa và p95 giữa đầu và cuối bài.

**Xong khi:** đạt các dòng "Chạy dài" và "Chịu lỗi" ở mục 3.

### Giai đoạn 4 — Đưa lên production và canary

1. Deploy các thay đổi đã đạt trên staging, theo quy trình có sao lưu như thường lệ.
2. Canary chỉ đọc và chat trên production bằng provider thật, khi chủ dự án đã duyệt ngân sách:
   - 20 người × 3 lượt;
   - ngưỡng: thành công ≥ 98 %, 0 lỗi 429 từ provider, chi tiêu dưới trần.
3. Xóa VM staging, VM phát tải và snapshot. Viết báo cáo cuối với số trước và sau, chi phí thực tế, và những gì vẫn chưa đo.

## 7. Dự toán trần gateway cho 100 người (phải chốt trước khi mở rộng)

Dựa trên trần hiện tại: 5 USD cho 2000 lời gọi, tức khoảng 0,0025 USD mỗi lời gọi; khoảng 5 lời gọi cho mỗi lượt chat.

| Mức dùng | Lượt chat/ngày | Lời gọi/ngày | Chi phí/ngày | Chi phí/tháng (22 ngày học) |
|---|---|---|---|---|
| Hiện tại (trần) | khoảng 400 | 2000 | 5 USD | 110 USD |
| 100 người × 5 câu | 500 | 2500 | khoảng 6 USD | khoảng 140 USD |
| 100 người × 10 câu | 1000 | 5000 | khoảng 12,5 USD | khoảng 275 USD |

Đơn giá thật phải lấy từ ledger của gateway sau canary, không dùng ước tính này để quyết định.

## 8. Quyết định cần chủ dự án

| # | Câu hỏi | Đề xuất |
|---|---|---|
| Q1 | Đo trên staging nhân bản (khoảng 5–10 USD cho cả đợt) hay đo trên production lúc vắng? | **Staging**: không rủi ro cho người dùng thật, không tốn trần gateway |
| Q2 | Giới hạn đăng nhập theo IP mới là bao nhiêu? | 200 lần / 5 phút / IP, dùng store chung; giữ 5 lần/phút/tài khoản |
| Q3 | Trần gateway khi mở cho 100 người? | Bắt đầu 10 USD / 4000 lời gọi mỗi ngày, chỉnh lại theo số thật của 2 tuần đầu |
| Q4 | Nếu phải nâng máy, giới hạn chi phí hằng tháng là bao nhiêu? | Chỉ nâng khi số đo bắt buộc; bước đầu là 16 GB RAM (khoảng +15–20 USD/tháng, ước tính) |
| Q5 | Có được tắt tạm ASR (giọng nói) hoặc nạp ClamAV theo nhu cầu để bớt RAM không? | Quyết định sau khi có số đo RAM giai đoạn 1 |

Giai đoạn 0 bắt đầu được ngay, trừ mục R2 cần Q2. Giai đoạn 1 cần Q1, vì tạo VM là tốn tiền.

## 9. Ngoài phạm vi và giới hạn

- Hành vi người dùng thật, nhịp dùng giờ cao điểm thật và giới hạn tốc độ thật của provider ở quy mô lớn: chỉ đo được sau khi mở cho người dùng.
- Không thay model, index, bound 5 s của provider, các bộ kiểm an toàn hay xác thực chỉ để đạt số đo.
- Kiến trúc nhiều máy (load balancer, Postgres riêng) chỉ cần nếu mục tiêu vượt xa 100 người. Kế hoạch này giữ một máy.

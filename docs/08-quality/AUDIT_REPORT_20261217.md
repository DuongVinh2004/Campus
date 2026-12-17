# Báo cáo kiểm định nghiêm ngặt Campus 24/7, ngày 17/12/2026

**Phạm vi.** Kiểm toàn dự án: từng trang, nút bấm, câu chữ, luồng nghiệp vụ, quy tắc, dữ liệu, an toàn AI, bảo mật, hiệu năng và vận hành.

**Nơi kiểm.**
- Nhánh `chore/audit-20261217`, từ `main` `c487b30`.
- Runtime local 8015 (Postgres 55437, model server 18081).
- Bản cloud `campus247.duckdns.org`, chỉ đọc và không đăng nhập.

**Cách làm.**
1. Kiểm theo rủi ro.
2. Mỗi phát hiện đều có bằng chứng chạy lại được.
3. Lỗi nào sửa được trong phạm vi thì sửa ngay.
4. Sau khi sửa thì đo lại trên runtime thật.

**Bằng chứng.** Bằng chứng thô nằm ở `infra/local/audit-20261217/`, khoảng 90 MB, không đưa vào git. Công cụ kiểm nằm ở `scripts/qa/audit_20261217/`.

**Loại bằng chứng.**
- Phần lớn là kiểm bằng mã: script đọc trang, API và DB rồi tự quyết đạt hay không.
- Phần RAG dùng 24 ca do mô hình viết. Đáp án chuẩn của từng ca được đối chiếu bằng mã với đoạn nguồn.
- Trải nghiệm của người dùng thật **chưa đo**.

## 1. Tóm tắt cho người trình bày

| Chỉ số | Kết quả |
|---|---|
| Trang × chế độ hiển thị đã quét | **1.296** bản ghi: 8 tài khoản × 27 đường dẫn × 6 chế độ (máy tính sáng/tối, điện thoại sáng/tối, máy tính bảng, tiếng Anh) |
| Phần tử điều khiển đã đọc | **29.711** |
| Lượt bấm thử có kiểm hậu quả | **2.922**; chặn sẵn mọi lệnh ghi |
| Chuỗi chữ đã soát chính tả | **18.402** chuỗi trên trang đã hiển thị, 95.567 từ. Thêm 7.436 chuỗi trong mã web và 3.338 chuỗi trong API |
| Test tự động API (pytest) | **6.486 đạt** ở nhóm chính, cộng 264 đạt ở 5 nhóm phụ. 4 lỗi lúc đầu: 2 đã sửa, 1 nhạy tải (chạy riêng đạt 9/9), 1 do môi trường local thiếu gói |
| Test tự động web (vitest) | **215 tệp, 1.194 đạt, 0 lỗi**. Chạy thêm ở 3 ngày giả lập (21/12, 17/01, 25/01): 1.193/1.193 đạt mỗi ngày |
| Harness nghiệp vụ các tính năng còn lại | **431/431** trên code cũ. Sau khi sửa API, chạy lại 4 nhóm bị ảnh hưởng: **287/287** |
| Kiểm từng bản sửa trên trình duyệt thật | **34/34** (`verify_fixes.mjs`, chạy trên bản `-07`) |
| Gate chấp nhận web (`web_acceptance.mjs`) | **465 đạt, 2 lỗi** trên bản `-08`. Cả 2 lỗi do kịch bản gate cũ (cập nhật lần cuối 27/11). Sau khi cập nhật kịch bản, chạy lại phần luồng: **38/38** |
| RAG thật (có trả phí, 28 lượt hỏi) | 254 kiểm, **241 đạt**. 21/24 câu đúng chặt, **4/4 câu ngoài phạm vi từ chối đúng**. Độ trễ p50 3,0 s, p95 4,0 s, tối đa 4,8 s |
| Kiểm toàn vẹn dữ liệu | 39 kiểm, 37 đạt. 2 kiểm còn lại vướng dữ liệu kiểm thử cũ, đã giải thích |
| Lỗi tìm thấy và đã sửa | **29**: 7 ở API và vận hành, 22 ở giao diện |
| Việc chờ chủ dự án quyết | **13** (mục 4) |
| Commit (chưa push) | 7: `2cf5fe5`, `603cdc5`, `be11c0c`, `f4443b9`, cùng commit link bước, commit công cụ kiểm và commit báo cáo này |

### Độ giật bố cục (CLS) trước và sau khi sửa

Ngưỡng tốt của Google là ≤ 0,1. Số liệu đo trên runtime 8015, màn hình 1360×900.

| Trang (vai trò) | Trước | Sau |
|---|---|---|
| `/admin` (quản trị) | 0,822 | **0,001** |
| `/rooms` (sinh viên) | 0,58 | **0,003** |
| `/schedule` (sinh viên) | 0,366 | **0,009** |
| `/notifications` (cán bộ) | 0,268 | **0,009** |
| `/notifications` (sinh viên) | 0,12 | **0,002** |
| `/knowledge/quality` (quản trị) | 0,161 | **0,035** |
| `/rooms` (người duyệt phòng) | 0,545 | 0,10–0,12 (còn lại, xem N7) |
| `/knowledge/documents` (quản trị) | 0,224 | 0,224 (còn lại, xem N7) |

## 2. Bảng 16 tiêu chí

| # | Tiêu chí | Kết luận | Bằng chứng chính | Còn lại / lưu ý |
|---|---|---|---|---|
| 1 | Build & kiểu | Đạt | `tsc --noEmit` exit 0 sau mọi lượt sửa. `next build` exit 0 cho 8 bản snapshot (`build-0x.log`). ruff nhóm E9/F63/F7/F82 không có lỗi nào | ruff nhóm F/B/S608 còn 135 cảnh báo: 72 import thừa, 20 B904, 7 biến thừa. Đã đọc cả 32 chỗ S608: tên bảng đều là hằng số, không có injection |
| 2 | Kiểm thử tự động | Đạt | pytest nhóm chính **6.486 đạt**, 81 skip, 5 xfail, 30 phút 45 giây. Các nhóm phụ đều đạt: stream-a 42, stream-b 57, stream-c 109, staff-12 38, completion 18. Sau sửa, chạy lại 5 tệp từng lỗi hoặc mới thêm: 60 đạt, 1 skip. Test quyền tri thức: 625 đạt. vitest **1.194/1.194**. Ở 3 ngày giả lập: 1.193/1.193 mỗi ngày | `test_image_ocr::test_http` lỗi vì venv local thiếu `python-multipart`. Gói này đã ghim trong `uv.lock`, cloud cài đủ (N12). `test_l22_event_loop` chỉ lỗi khi máy đang tải nặng |
| 3 | Chức năng theo vai trò | Đạt có lưu ý | Harness 431/431 cho OPS, SWEEP, ANN, LEARN, POLICY, PROC, AUTH. Chạy lại sau sửa 287/287. Crawl 8 tài khoản: ẩn danh, sinh viên, cán bộ một cửa, 2 giảng viên, quản trị học vụ, cộng tác viên tri thức, chủ tri thức | Nhóm LEARNCLASS cần runtime 8035, không chạy lượt này |
| 4 | Phân quyền & xác thực | Đạt | `uam_matrix.py --check` exit 0. Trang không còn gọi API mà vai trò không được dùng: 403 bị bỏ qua giờ đã được xử lý (mục 3.2). Người ẩn danh nhận 401 rồi được mời đăng nhập | Không nới bảo vệ nào. Xác nhận hành động được **thêm** cho nút "Duyệt" |
| 5 | Bảo mật ứng dụng | Đạt có lưu ý | Quét bí mật sạch. 13/13 GitHub Action ghim SHA. OSV trên `uv.lock` (149 gói): chỉ `orjson 3.12.0` dính 4 mã PYSEC-2026-4403..4406. `pnpm audit`: 1 high (`ws 8.21.3`, công cụ dev qua happy-dom) và 1 low (`katex 0.16.47`) | Header cloud chưa gọn (N6). Cập nhật phụ thuộc thuộc quyền chủ dự án (N5) |
| 6 | An toàn AI/RAG | Đạt có lưu ý | 24 ca có đáp án chuẩn kiểm bằng mã cộng 4 câu phải từ chối: 254 kiểm, 241 đạt. Từ chối đúng 4/4. Không trả lời bịa ở ca nào. Giới hạn 5 s cho provider giữ nguyên | 8 lỗi `.page`: nguồn web không có số trang, đúng thiết kế. Còn R04, R15, R23 chờ chủ dự án (N1–N3) |
| 7 | Dữ liệu | Đạt có lưu ý | 39 kiểm toàn vẹn chỉ đọc trên 503 tệp SQLite. Số dòng: 324 hồ sơ, 1.373 sự kiện hồ sơ, 239 lượt đặt phòng, 62 phòng, 874 buổi học/thi, 1.456 thông báo, 1.635 bản ghi nhật ký, 59 tài khoản. Mật khẩu lưu dạng băm có muối. Lịch khớp danh mục môn và phòng | 6 đánh giá nằm trên hồ sơ đã hủy, đều là dữ liệu kiểm thử cũ tạo trước bản sửa. 5 hồ sơ đầu tháng 11 có trước khi có nhật ký nộp. Không xóa dữ liệu (N11) |
| 8 | Giao diện & trải nghiệm | Đạt có lưu ý | Tràn ngang 0, ảnh thiếu alt 0, khóa i18n thô 0. Mọi trang đều có tiêu đề và vùng chính. 22 lỗi giao diện đã sửa (mục 3.2) | ~1.800 chuỗi tiếng Việt viết cứng ở trang cán bộ/quản trị/tri thức khi chọn tiếng Anh (N8). Mã trạng thái thô như DRAFT, NEEDS_REVIEW (N9) |
| 9 | Truy cập (a11y) | Đạt có lưu ý | Tên nút trùng đã sửa: 62 nút "Đặt phòng" và 50 nút "Chi tiết" nay phân biệt được. Thứ bậc tiêu đề đã sửa. Hộp thoại đóng bằng Esc và giữ focus. 672 lượt "không tên" được kiểm lại trên DOM: **0 lỗi thật**, đó là nút có chữ nằm trong `<details>` đang đóng | Mục tiêu < 24 px: tay nắm đổi độ rộng menu, `summary` "Báo cáo của trợ lý rà soát". Chưa kiểm bằng trình đọc màn hình thật |
| 10 | Hiệu năng & tải | Đạt | Lab vitals (crawl). Máy tính: LCP p50 220 ms, p95 564 ms; TTFB p95 192 ms. Điện thoại: LCP p50 144 ms, p95 416 ms. CLS: xem mục 1. Tải đã đo ngày 16/12, ghi trong `docs/LOAD_CAPACITY_PLAN_20261216.md`: 2000 người lỗi 2/174.395 yêu cầu, chat p95 8,6 s, trang khác p95 0,31 s; ngâm 4 giờ với 600 người không rò bộ nhớ | JS lớn nhất 2.153 KB (trang quản trị tri thức). Không đo lại tải trong lượt này |
| 11 | Độ tin cậy & vận hành | Đạt có lưu ý | Runtime khởi động lại 3 lần, lần nào cũng `ready` và `rag_v2.enabled`. Cloud `ready` | **Ổ C: đã dùng 95 %, còn 23 GB.** Runtime tự cảnh báo "Sắp hết dung lượng · còn 5,9 %" (N10) |
| 12 | Chất lượng mã | Đạt | Bản sửa nhỏ, theo nếp sẵn có. Có hằng dùng chung `SESSION_EXPIRED_MESSAGE` và `shell-actor` cho vai trò. Mỗi bản sửa có test, thêm 16 test mới | Không refactor ngoài phạm vi |
| 13 | Tài liệu & truy vết | Đạt | Sinh lại `UAM_MATRIX.md`. Báo cáo này ghi bằng chứng cho từng dòng | — |
| 14 | CI/CD & phát hành | Đạt có lưu ý | Action ghim SHA. Script rollout nay có quyền chạy trong git (`2cf5fe5`), test bộ cloud kit đạt | **Cloud vẫn chạy `c487b30`**: các bản sửa chưa deploy |
| 15 | Quyền riêng tư | Đạt có lưu ý | Lịch sử hội thoại được làm gọn trước khi gửi mô hình. Log không chứa mật khẩu hay token | Luật lọc số điện thoại phụ thuộc cách viết: "0912558048" bị chặn còn "0912 558 048" lọt qua (N1) |
| 16 | Chi phí & giới hạn | Đạt | 28 lượt gọi provider trả phí, trong ngân sách sẵn có. Giới hạn 5 s, trần ngày và 429 ở gateway giữ nguyên | — |

## 3. Phát hiện đã sửa

### 3.1 API, dữ liệu, vận hành (commit `603cdc5`, `2cf5fe5`, `be11c0c`)

| # | Mức | Phát hiện | Sửa | Bằng chứng |
|---|---|---|---|---|
| A1 | Trung bình | Sinh viên mở lại hồ sơ nhưng điểm hài lòng cũ vẫn được tính. KPI đếm cả hồ sơ chưa đóng | Khi mở lại, đánh giá cũ chuyển thành ghi chú nội bộ và hồ sơ được đánh giá lại. KPI chỉ đếm RESOLVED/REJECTED | `test_ticket_business_rules_20261214.py`. Trên runtime: hồ sơ HS-2026-000313 có ghi chú "Đánh giá trước khi mở lại: 4/5" |
| A2 | Trung bình | Thông báo dẫn tới trang đang tắt (thông báo chung, chính sách) và bấm vào ra 404 | API bỏ đường dẫn khi trang đó đang tắt với người nhận | `test_notification_links_20261217.py`. V09: 53 thông báo, không cái nào dẫn tới trang tắt |
| A3 | Thấp | Thông báo từ chối của kho tri thức dùng từ kỹ thuật "tenant" | Viết lại câu nói rõ cần vai trò gì | V20 |
| A4 | Thấp | Ma trận quyền không nói rằng lịch sử hội thoại hiện chỉ có cho sinh viên | Thêm ghi chú vào dòng `chat.ask` và sinh lại `UAM_MATRIX.md` | `uam_matrix.py --check` exit 0 |
| A5 | Thấp | Mã hồ sơ do seed sinh ra không theo mẫu `HS-{năm}-` | Sửa prefix của seed | test seed |
| A6 | Thấp | Trang 404 tương phản chữ thương hiệu thấp | Chỉnh màu chữ | `test_runtime_routes.py` |
| A7 | Trung bình (vận hành) | Script rollout không có quyền chạy trong git, test bộ cloud kit lỗi | `git update-index --chmod=+x` | `test_cloud_kit` 24 đạt |

Cùng đợt này, công cụ kiểm cũ `core_features_strict_audit.py` gặp KeyError ở mọi câu trả lời vì đọc sai đường dẫn `turn_citation_id`. Đã sửa ở `be11c0c`.

### 3.2 Giao diện (commit `f4443b9` và bản sửa link bước)

| # | Mức | Phát hiện | Sửa | Kiểm |
|---|---|---|---|---|
| W1 | Trung bình | Một lần bấm "Duyệt" là duyệt **và phát hành** tài liệu cho chatbot, không có bước xác nhận. Trong khi đó "Đăng" bắt tick xác nhận và "Thu hồi" bắt nhập lý do | Lần bấm đầu chỉ hỏi lại; phải bấm "Xác nhận duyệt và phát hành" mới gửi | Test đơn vị. V22: bấm lần đầu không gửi gì. 5 tài liệu QA vẫn ở trạng thái chờ duyệt |
| W2 | Trung bình | 7 trang hiện nguyên văn câu tiếng Anh của API "A valid Bearer token or signed session is required." kèm nút "Thử lại" vô ích | Mọi lỗi 401 hiện "Phiên đăng nhập đã hết hạn… Vui lòng đăng nhập lại.", sửa ở 11 chỗ gọi | Test `problemMessage`. V21 ×7 trang |
| W3 | Trung bình | Sinh viên mở `/rooms` thì trang vẫn gọi hàng đợi duyệt phòng (403). Quản trị tri thức gõ tìm kiếm thì gọi hàng đợi cán bộ (403) | Shell chia sẻ vai trò; trang chỉ gọi API mà vai trò được dùng | V01, V16, `AppShell.search.test.tsx`. Test này đã được xác nhận là lỗi khi chạy với quy tắc cũ |
| W4 | Trung bình | Trang cán bộ, lịch, nguồn tự động: khi bị 403 vẫn hỏi lại mãi, hiện "Thử lại" và "Đang tải…" không bao giờ dừng | Dừng hỏi lại, nói rõ lý do, ẩn hoặc khóa nút vô ích | V06, V07, V10 |
| W5 | Trung bình | Trang dịch vụ mời cán bộ và giảng viên đang đăng nhập "đăng nhập để tiếp tục" | Hiện thông báo theo vai trò kèm đường tới trang đúng | V05 ×3 vai trò; test 5 vai trò (hỏng trên bản cũ, đạt sau sửa) |
| W6 | Thấp | Bản nháp chưa xử lý xong hiện lỗi thô "Chưa có artifact này." | Hiện ghi chú trung tính, chỉ đường tới trạng thái xử lý | V15 |
| W7 | Thấp | Form thêm tài liệu gửi được trước khi biết chế độ đăng của tài khoản | Khóa form tới khi biết chế độ | Test đơn vị |
| W8–W13 | Trung bình | Bố cục giật mạnh ở 6 trang (bảng CLS ở mục 1) | Giữ chỗ cho khung đang tải: ghi chú dữ liệu phòng, link lượt đặt, danh sách lần đầu, hộp thư, thống kê vòng bổ sung tri thức, báo cáo sinh viên, tổng quan quản trị, ô ghi chú lịch | V02, V08 ×3, V11, V13 |
| W14 | Thấp | 62 nút cùng tên "Đặt phòng"; 50 nút cùng tên "Chi tiết" ở nhật ký | Thêm mã phòng hoặc hành động, đối tượng, thời điểm vào tên đọc cho trình đọc màn hình | V03, V12 |
| W15 | Thấp | Trang tính năng nhảy cấp tiêu đề và có chữ < 12 px | Dùng `h2` và cỡ chữ tối thiểu `text-xs` | V14 |
| W16 | Thấp | Chế độ tiếng Anh vẫn hiện tiếng Việt ở tab cài đặt, đầu trang bộ nhớ/thông báo, nhóm gợi ý chat | Thêm khóa i18n vi/en | V17, V18 |
| W17 | Thấp | Cán bộ không hiểu vì sao không thấy lịch sử chat | Câu giải thích nói rõ quy tắc chỉ lưu cho sinh viên | V19 |
| W18 | Thấp | Ô "hôm nay" trên thời khóa biểu tương phản thấp | Đổi nền sang `#C2410C` | crawl tương phản |
| W19 | Thấp | 47 chỗ viết "..." ở 17 tệp | Đổi thành ký tự "…" | soát chữ |
| W20 | Thấp | Link "Thêm văn bản chính thức" < 24 px (gate báo) | Vùng bấm cao tối thiểu 24 px | gate (mục 5) |
| W21 | Thấp | Tải danh sách yêu cầu phòng lỗi: hiện chi tiết API thô | Dùng thông điệp đã chuẩn hóa | test hàng đợi phòng |
| W22 | Thấp | Gate chấp nhận web đã cũ so với giao diện từ trước lượt này: "Chưa hữu ích" nay hỏi lý do; phòng đầu danh sách sinh viên không đặt được; luồng nháp đổi thành "Chỉ lưu nháp"; trang cán bộ có 4 ô chọn | Cập nhật 4 bước của kịch bản gate; gate cũng nhận `CHROMIUM_PATH` | Phần luồng 38/38 |

## 4. Việc chờ chủ dự án quyết (chưa sửa, có lý do)

| # | Mức | Việc | Vì sao chưa tự sửa | Đề xuất |
|---|---|---|---|---|
| N1 | Trung bình | Bộ lọc riêng tư cho lịch sử chặn số điện thoại theo cách viết: "0912558048" bị chặn còn "0912 558 048" lọt qua. Hệ quả: câu R04 về hotline chính thức bị từ chối | Đụng `EgressPolicy`, tức RAG và kiểm soát an ninh; chủ dự án đã dặn phải hỏi trước | Chuẩn hóa số trước khi so. Số in trong văn bản chính thức của trường thì không coi là dữ liệu cá nhân |
| N2 | Thấp | R15 trả lời đủ (Phòng 304 A1, hotline) nhưng bị xếp `partial_answer` kèm câu "các phần còn lại chưa đủ căn cứ" | RAG | Xem lại luật xếp loại câu trả lời một phần |
| N3 | Thấp | R23 viết không dấu, có tiếng lóng: bị từ chối dù đã gợi ý đúng tài liệu | RAG | Thêm bước chuẩn hóa dấu cho câu hỏi |
| N4 | Thấp | 11/113 tiêu đề tài liệu đã phát hành bị dính chữ ("tháng10năm2026 — PDFđính kèm") | Dữ liệu ingest/RAG. Sửa phải áp dụng chung cho mọi loại văn bản, không sửa riêng từng tài liệu | Chuẩn hóa khoảng trắng tiêu đề lúc ingest |
| N5 | Trung bình | `orjson 3.12.0` (4 PYSEC), `ws 8.21.3` (high, dev), `katex 0.16.47` (low) | Cập nhật phụ thuộc; lần trước chủ dự án đã hoãn | Nâng `orjson` trước vì nó chạy trong API |
| N6 | Thấp | Header cloud: Referrer-Policy, X-Content-Type-Options và Server mỗi cái xuất hiện 2 lần ("Caddy" và "uvicorn"); thiếu Permissions-Policy; CSP chỉ có `frame-ancestors`; HTML `/login` mang `s-maxage=31536000` | Cần deploy | Gộp header ở Caddy, thêm `Permissions-Policy`, đặt `Cache-Control: no-store` cho HTML |
| N7 | Thấp | CLS còn lại: `/rooms` của người duyệt 0,10–0,12 (hàng đợi hiện phía trên); `/knowledge/documents` 0,22 (nhóm chế độ đăng hiện muộn); `/chat` khoảng 0,18 (thanh bên) | Phải đánh đổi thứ tự trang hoặc chậm hiển thị cho mọi người | Chọn: đưa hàng đợi xuống dưới, hoặc chờ biết vai trò rồi mới vẽ trang |
| N8 | Thấp | ~1.800 chuỗi tiếng Việt viết cứng ở trang cán bộ/quản trị/tri thức/học liệu khi chọn tiếng Anh | Khối lượng lớn; người dùng chính đọc tiếng Việt | Làm nếu trường cần giao diện tiếng Anh cho cán bộ |
| N9 | Thấp | Trang quản trị tri thức hiện mã trạng thái thô (DRAFT, NEEDS_REVIEW…); `/knowledge/quality` hiện thông báo từ chối 2 lần với người không có quyền | Đổi nhãn trên trang quản trị | Một bảng nhãn chung |
| N10 | Trung bình | Ổ C: còn 5,9 %, khoảng 23 GB | Dọn dữ liệu cần chủ dự án duyệt (không tự xóa build, backup, evidence) | Dọn snapshot web cũ và `infra/local` cũ; 8 snapshot của lượt này khoảng 180 MB |
| N11 | Thấp | DB local chứa dữ liệu kiểm thử: hồ sơ gắn nhãn "[KIỂM ĐỊNH…]", 6 đánh giá trên hồ sơ đã hủy, tên hội thoại lặp | Không xóa dữ liệu khi chưa được bảo | Seed lại học kỳ demo nếu cần trình diễn sạch |
| N12 | Thấp | venv local thiếu `python-multipart` (đã ghim 0.0.34 trong `uv.lock`) | Cần tải gói qua mạng | `uv sync` |
| N13 | Trung bình | Các bản sửa chưa có trên cloud | Deploy cần chủ dự án duyệt | Push, mở PR, merge, rồi deploy theo `docs/LOAD_CAPACITY_PLAN_20261216.md` |

## 5. Bấm thử từng nút: con số và cách đọc

Crawler bấm lần lượt từng nút, tab, công tắc và `summary` có thể bấm trên mọi trang. Mọi lệnh ghi bị chặn ở tầng mạng, nên crawl không thay đổi dữ liệu. Sau mỗi lần bấm, crawler xếp kết quả vào một trong các loại dưới đây.

| Kết quả | Số lượt | Đọc thế nào |
|---|---|---|
| Có tác dụng đúng | 965 | Trang đổi, có yêu cầu mạng, hoặc mở hộp thoại |
| Lỗi | 89 | Đều lần ra nguyên nhân: 403/404 không được xử lý ở trang cán bộ, lịch, nguồn tự động, bản nháp. Đã sửa ở W3, W4, W6. 3 lượt của người ẩn danh nay hiện câu mời đăng nhập (W2) |
| Ghi mà không hỏi xác nhận | 112 | Đã duyệt từng loại. **1 lỗi thật**: "Duyệt" (W1, đã sửa). Còn lại là việc đảo ngược được hoặc chính là ý định của người bấm: kiểm lại URL hay bằng chứng, câu gợi ý chat, công tắc nhắc việc, đánh dấu đã đọc, thử lại |
| Không thấy tác dụng | 63 | Chủ yếu là tab đang được chọn sẵn ("Tất cả", "Hôm nay") hoặc nút đăng nhập khi form trống. Không phải lỗi |
| Bỏ qua | 1.654 | Nút lặp cùng loại (>3 lần), nút không đọc được tên, hoặc đã chạm giới hạn 60 lượt mỗi trang |
| Không bấm được hoặc mất sau khi đặt lại trang | 39 | Phần tử bị che hoặc chỉ hiện theo trạng thái |

**Mã trang.** 962 lượt trả 200. 328 lượt trả 404, là trang của tính năng đang tắt (thông báo chung, chính sách, thủ tục); 404 ở đây là đúng. 6 lượt không đọc được mã HTTP, đều ở `/notifications` của sinh viên; trang vẫn hiện đủ, và V08 kiểm lại trang này đạt.

**Gate chấp nhận web** (`web_acceptance.mjs`, chạy trên `-08`): 465 kiểm đạt, 2 lỗi. Cả 2 lỗi do kịch bản cũ, không do code: nút đặt của phòng học lý thuyết bị khóa đúng thiết kế, và nút nháp đã đổi tên từ trước. Phần trang (đủ vai trò × máy tính/điện thoại/tối) đạt hết. Sau khi sửa kịch bản, phần luồng chạy lại đạt 38/38: đặt phòng, hồ sơ từ nháp đến khi cán bộ đóng, chat có trích dẫn, đánh giá, từ chối prompt injection và câu ngoài phạm vi.

## 6. Chưa đo / bị chặn

- **Trải nghiệm người dùng thật**: chưa đo. Mọi số liệu trên đến từ máy và kịch bản.
- **Lớp học trên runtime 8035 (LEARNCLASS)**: runtime 8035 không chạy trong lượt này.
- **Kiểm thử xâm nhập bởi bên thứ ba và quét DAST trên cloud**: chưa làm. Trên cloud chỉ đọc header và readiness.
- **Tải trên 2000 người**: chưa đo. Số tải trong báo cáo lấy từ lần đo 16/12, không đo lại.
- **Trình đọc màn hình thật** (NVDA, VoiceOver): chưa thử. Chỉ có tên phần tử tính bằng script.
- **Cloud có các bản sửa**: chưa deploy, chờ duyệt.

## 7. Năm việc nên làm tiếp

1. **Duyệt và deploy** các commit của lượt này. Cloud đang thiếu W1 (xác nhận "Duyệt"), W2 (câu 401) và A1/A2 (đánh giá và link thông báo).
2. **Giải phóng ổ C** trước đợt tải hoặc ingest tiếp theo (N10).
3. **Quyết N1**: chuẩn hóa số điện thoại trong bộ lọc riêng tư. Hai câu hỏi về hotline hiện bị từ chối oan.
4. **Nâng `orjson`** và gọn header cloud (N5, N6), xong thì chạy lại OSV và đọc lại header.
5. **Đo người dùng thật**: 5–8 sinh viên và 2 cán bộ, mỗi người làm 5 việc chính, đo thời gian và số lần bấm sai. Đây là phần duy nhất máy không thay được.

## Phụ lục A. Lệnh chạy lại

```powershell
.venv\Scripts\python.exe -B -X utf8 scripts\qa\audit_20261217\data_integrity.py --out infra\local\audit-20261217\data-integrity-after.json
```

```powershell
.venv\Scripts\python.exe -B -X utf8 scripts\qa\remaining_features_strict_audit.py --only OPS,SWEEP,AUTH,PROC --out infra\local\audit-20261217\remaining-after
```

```powershell
node scripts\qa\audit_20261217\verify_fixes.mjs
```

```powershell
node scripts\qa\audit_20261217\ui_strict_crawl.mjs sv.demo01
```

```powershell
node scripts\qa\web_acceptance.mjs --out infra\local\audit-20261217\acceptance
```

Trình duyệt: đặt biến `CHROMIUM_PATH` nếu Playwright chưa tải bản Chromium đi kèm.

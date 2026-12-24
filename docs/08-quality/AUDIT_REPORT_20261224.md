# Báo cáo kiểm định và nâng cấp, ngày 24/12/2026

**Phạm vi.** Đủ 16 tiêu chí, tại máy local, trên nhánh `chore/audit-20261224` tạo từ `main` `0d6b44b4`. Đợt này sửa các phát hiện còn mở của lần rà 129 điểm ngày 23/12, rồi chấm lại. Nhánh đã push thành [PR 144](https://github.com/DuongVinh2004/Campus/pull/144), chưa merge và chưa deploy; máy chủ thật vẫn chạy mã cũ.

**Bằng chứng.** Do script gọi API, mở trình duyệt và chạy bộ test, tự quyết đạt hay không. Dữ liệu là dữ liệu mô phỏng; câu trả lời của trợ lý trong đợt này do mô hình giả viết, nên chất lượng câu trả lời không được chấm lại. Trải nghiệm của người dùng thật chưa đo.

**Thang điểm.** Thang 5 như lần 23/12: 3 là sản phẩm vững của một nhóm nhỏ, 5 là sản phẩm thương mại xuất sắc. Điểm là đánh giá của người kiểm. Cột "Trước" chấm `main` `0d6b44b4` theo cùng thước.

## 1. Điểm và phản biện

| # | Tiêu chí | Trước | Tự chấm | Sau phản biện | Vì sao điểm bị trừ lại |
|---|---|---|---|---|---|
| 1 | Build và kiểu | 3,2 | 4,5 | **4,2** | 115 module còn trong danh sách được miễn kiểm kiểu; danh sách chỉ được ngắn đi |
| 2 | Test tự động | 3,0 | 4,3 | **4,1** | CI còn bỏ ra 91 trong 764 tệp test vì cần dữ liệu riêng (trước là 107) |
| 3 | Chức năng theo vai | 3,8 | 4,3 | **4,1** | Lượt này không bấm lại từng nút như ngày 23/12 |
| 4 | Xác thực, phân quyền | 3,5 | 4,3 | **4,0** | Người dùng chưa tự đổi được mật khẩu; chưa có lớp xác thực thứ hai cho quản trị |
| 5 | Bảo mật ứng dụng | 3,7 | 4,1 | **3,9** | Còn mục hạ tầng chờ chủ dự án duyệt; chưa có người ngoài thử xâm nhập |
| 6 | An toàn AI, RAG | 3,6 | 4,0 | **3,7** | Cổng an toàn nay chạy đúng đồ thị thật, nhưng phần đọc tài liệu chưa được sửa vì đổi RAG phải hỏi trước |
| 7 | Dữ liệu | 3,3 | 4,1 | **3,8** | Chưa dựng được máy chủ mới chỉ từ kho mã và bản sao lưu |
| 8 | Giao diện | 3,8 | 4,3 | **4,1** | Tiếng Anh chưa phủ hết trang; chưa có người dùng thật thử |
| 9 | Tiếp cận | 3,5 | 4,2 | **4,0** | Chưa kiểm bằng axe hay trình đọc màn hình thật |
| 10 | Hiệu năng, tải | 3,7 | 4,0 | **3,8** | Trên điện thoại chậm, 6 trong 12 trang có LCP 3,2 đến 3,6 giây, quá mốc 2,5 giây |
| 11 | Tin cậy, vận hành | 2,8 | 4,2 | **3,7** | Công cụ deploy và quay lui mới chạy trên máy chủ giả lập; canh từ bên ngoài chưa bật; vẫn chỉ một máy |
| 12 | Chất lượng mã | 2,5 | 3,5 | **3,2** | Hàm lắp ứng dụng dài hơn 800 dòng còn nguyên; mã không dùng chưa xóa |
| 13 | Tài liệu, truy vết | 2,5 | 4,0 | **3,5** | Thư mục `release/` ghi lượt chạy thử và phê duyệt chưa có bằng chứng đi kèm; bản clone sạch chưa chạy được đủ sản phẩm |
| 14 | CI/CD, phát hành | 2,8 | 4,2 | **3,9** | CI đã chạy thật trên GitHub, nhưng công cụ deploy và quay lui chưa chạy trên máy chủ thật |
| 15 | Riêng tư, tuân thủ | 2,7 | 4,0 | **3,5** | Thông báo đã nói thật, nhưng chưa ghi ai chịu trách nhiệm và hội thoại quá 30 ngày chưa tự xóa |
| 16 | Chi phí, giới hạn | 3,2 | 4,3 | **4,1** | Hạn mức chung của cả hệ thống vẫn có thể hết khi rất nhiều người cùng dùng |
| | **Trung bình** | **3,2** | **4,1** | **3,85** | |

Những điểm bị trừ rơi vào ba nhóm: việc cần chủ dự án duyệt (5, 6, 7, 12, 13, 15), việc chỉ kiểm được khi deploy (11, 14), và việc cần người ngoài (3, 5, 8, 9).

## 2. Kết luận theo tiêu chí

Mục 8, 9 và 10 đo trên bản dựng đầu ngày; các bản sau chỉ đổi cỡ nút, câu báo gián đoạn và mã yêu cầu. Bản dựng cuối đã chạy lại 6 hành trình trình duyệt.

| # | Tiêu chí | Kết luận | Bằng chứng của đợt này |
|---|---|---|---|
| 1 | Build và kiểu | Đạt, có lưu ý | Dựng web ba lần trong ngày, đều xong. `tsc --noEmit` sạch. `ruff check` sạch. `mypy` sạch trên 639 tệp, trong đó 115 module được miễn (`mypy.toml`) |
| 2 | Test tự động | Đạt, có lưu ý | Máy chủ, chạy hết tại máy: 10.738 đạt, 3 hỏng, 5 không chạy được vì cần PostgreSQL riêng. Ba mục hỏng: một quyền chạy của tệp cài (đã sửa, `d6ef362f`), một phép đo thời gian hỏng khi máy tải nặng (chạy riêng đạt), một lỗi cũ thuộc RAG. Trên PostgreSQL thật: 48 và 66 đạt. Web: 1.700/1.700. CI phủ 80,7% số dòng |
| 3 | Chức năng theo vai | Đạt | Cổng nghiệm thu web 493/493. 22/22 kiểm riêng cho những gì đợt này đổi. 6 hành trình trình duyệt và 21 kiểm qua API trên bản lắp như khi deploy |
| 4 | Xác thực, phân quyền | Đạt, có lưu ý | 382 route × 9 vai trên bản đang chạy, không có lỗi 500. Lượt quét đó gửi biểu mẫu rỗng, nên khoảng một phần ba route ghi từ chối vì biểu mẫu, chưa chứng tỏ có kiểm người gửi. Vì vậy thêm test điền biểu mẫu đúng cho mọi route ghi: khách bị đòi đăng nhập, sinh viên bị từ chối ở phần của các phòng ban (`tests/journeys/bodies.py`). Khóa một người có hiệu lực ngay ở yêu cầu kế tiếp |
| 5 | Bảo mật ứng dụng | Đạt, có lưu ý | 33 phép thử trên bản đang chạy, 32 đạt; mục còn lại chỉ thấy được từ chính máy chủ. 589 gói phụ thuộc, 5 lỗ hổng đã biết được chấp nhận có hạn đến 31/01/2027 (`scripts/ci/accepted_dependencies.toml`), không có giấy phép bị cấm |
| 6 | An toàn AI, RAG | Đạt phần đã kiểm | Cổng an toàn chạy trên đồ thị thật (`7d87506d`). Chất lượng với mô hình thật không đo lại |
| 7 | Dữ liệu | Đạt, có lưu ý | Sao lưu bản đang chạy hết 331 giây. Diễn tập khôi phục vào cơ sở dữ liệu mới và thư mục mới: đủ bảng, SQLite nguyên vẹn, tệp học liệu đúng mã băm, 105 giây, tự dọn. 48 test tri thức chạy trên PostgreSQL thật |
| 8 | Giao diện | Đạt | 11 vai × 33 trang × 3 cách xem (1.089 lượt): không tràn ngang, không chữ rác, chỉ có 401, 403, 404 đúng thiết kế |
| 9 | Tiếp cận | Đạt, có lưu ý | Cùng 1.089 lượt: không điều khiển thiếu tên, không trùng id, không lỗi tương phản. Vùng bấm dưới 44 px còn ở mục nhỏ trong lịch và ô chọn có nhãn đi kèm |
| 10 | Hiệu năng, tải | Đạt, có lưu ý | 40 người trong 70 giây: 373 yêu cầu, 0 lỗi; trừ chat và đăng nhập, p95 cao nhất 0,63 giây; đăng nhập 1,7 giây. Giả lập điện thoại chậm (CPU chậm 4 lần, 1,6 Mbps): FCP 1,0 đến 1,2 giây ở 12 trang; LCP 3,2 đến 3,6 giây ở 6 trang, 6 trang còn lại 1,0 đến 1,2 giây; CLS cao nhất 0,07; JS 213 đến 326 KB |
| 11 | Tin cậy, vận hành | Đạt, có lưu ý | Tắt hẳn PostgreSQL khi đang chạy: trang vẫn sống, phần cần kho dữ liệu trả 503 kèm lúc nên thử lại, bật lại thì sẵn sàng sau 0,3 giây mà không phải khởi động lại API. Công cụ deploy và quay lui: 28 test trên máy chủ giả lập |
| 12 | Chất lượng mã | Đạt, có lưu ý | Test ranh giới tầng và danh sách ngoại lệ chỉ được ngắn đi (`tests/architecture`). Hàm lắp ứng dụng trong `scripts/knowledge_platform.py` vẫn quá dài |
| 13 | Tài liệu, truy vết | Đạt, có lưu ý | `contracts/openapi/v1/runtime.json` sinh từ ứng dụng thật và so khớp trong CI. Liên kết trong tài liệu đã sửa không gãy |
| 14 | CI/CD, phát hành | Đạt phần CI, chưa đo phần deploy | Mọi mục CI của PR đạt trên GitHub ([lượt chạy 51532383740](https://github.com/DuongVinh2004/Campus/actions/runs/51532383740)). Lượt đầu lộ hai lỗi mà diễn tập tại máy không thấy, đã sửa ở mục 3. Trước đó đã diễn tập hai nửa CI trên Linux, Python 3.12 (mã `d6ef362f`): 6.250 và 3.372 test đạt, 0 hỏng |
| 15 | Riêng tư, tuân thủ | Đạt, có lưu ý | Đối chiếu các cam kết chính của thông báo với mã. Nhật ký đăng nhập không chứa mật khẩu hay tên lạ; nhật ký kỹ thuật không chứa câu hỏi |
| 16 | Chi phí, giới hạn | Đạt | Hết lượt trong ngày thì trả 429 có lời giải thích. Đợt này không gọi mô hình trả phí |

## 3. Phát hiện

Lần rà 23/12 có 129 phát hiện. Trạng thái sau đợt này:

| Mức | Tổng | Đã xong | Sửa một phần | Chưa sửa | Không đáng làm lúc này |
|---|---|---|---|---|---|
| Cao | 10 | 6 | 3 | 1 | 0 |
| Trung bình | 70 | 37 | 6 | 24 | 3 |
| Thấp | 49 | 33 | 3 | 7 | 6 |

Bảng dưới nêu những mục đáng kể. Cách tái hiện không ghi ở đây vì kho mã công khai và còn mục chưa sửa.

### Đã sửa trong đợt này

| Mức | Việc | Commit |
|---|---|---|
| Cao | Gõ sai mật khẩu từ nơi khác không còn khóa được chủ tài khoản; mỗi lần đăng nhập để lại một dòng nhật ký giữ 90 ngày; có công cụ đổi mật khẩu và khóa ký | `0fe06e87` |
| Cao | Mỗi người có số câu hỏi, ảnh và ghi âm tối đa trong ngày, đếm chung cho mọi tiến trình | `38fd9974` |
| Cao | Test cần PostgreSQL chạy được trong CI | `bbbe0745` |
| Trung bình | Cổng an toàn AI chạy đúng đồ thị trả lời người dùng; trước đây nó kiểm một bản chép của luật nên không thể đỏ | `7d87506d` |
| Trung bình | Một mã yêu cầu xuyên suốt nhật ký và lời báo lỗi; hơn 80 chỗ nuốt lỗi nay để lại dấu vết | `4a201e6c` |
| Trung bình | Cán bộ không đóng hồ sơ đè lên tin sinh viên vừa gửi; gửi lại sau lỗi mạng không tạo tin thứ hai | `4a201e6c`, `8b0d25e8` |
| Trung bình | Thời gian chờ sinh viên không tính vào hạn; khóa chống gửi trùng dùng lại cho việc khác thì bị từ chối | `0d4ee9e3` |
| Trung bình | Câu trả lời đang gõ không mất; viền ô nhập đủ tương phản; lưới thời khóa biểu dùng được bằng bàn phím | `8b0d25e8` |
| Trung bình | Một lệnh để deploy, kiểm khói và tự quay lui; canh thêm web, Caddy, bộ quét mã độc, chứng chỉ; bản sao ngoài máy được mở kiểm hằng tuần | `6ed14b5a` |
| Trung bình | ruff và mypy chạy trong CI; test ranh giới giữa các tầng; công bố đủ API đang chạy | `d2d611ef` |
| Trung bình | Trang Trợ giúp; thông báo quyền riêng tư nói câu hỏi đi đâu và giữ bao lâu; tài liệu kiến trúc khớp hệ thống đang chạy | `7dfb3bcb`, `70e19bdc` |

### Tìm thấy và sửa ngay khi kiểm bản chạy thật

| Mức | Việc | Commit |
|---|---|---|
| Trung bình | Cơ sở dữ liệu hoặc mô hình mất kết nối giữa câu trả lời thì người dùng nhận lời báo lỗi chung hoặc bị báo là quá đông người hỏi; nhật ký không ghi gì | `ee303b4d`, `c8b7bc2b` |
| Thấp | Yêu cầu bị từ chối sớm (hết phiên, quá lớn, quá nhanh) không có mã yêu cầu để tra | `c8b7bc2b` |
| Thấp | Bản mô tả API công bố nhầm route không bao giờ trả lời ở bảy địa chỉ được đăng ký hai lần, trong đó có đặt phòng và gửi hồ sơ | `49dd7502` |
| Thấp | Bản mô tả API khác nhau giữa bản FastAPI đã khóa và bản cũ hơn trên máy, nên mục kiểm trong CI hỏng | `50f31f15` |
| Thấp | Phép canh chứng chỉ của máy chủ chấp nhận cả TLS 1.0 và 1.1 | `dc16e7b9` |
| Thấp | Tên biến cấu hình gõ sai bị bỏ qua lặng lẽ; nay công cụ deploy nêu ra | `97eb891d` |
| Thấp | Các nút dưới câu trả lời và ở trang đăng nhập nhỏ hơn 44 px trên điện thoại; thông báo riêng tư thiếu thời hạn của nhật ký kỹ thuật | `70e19bdc`, `cf9a39a7` |
| Thấp | Thiếu giấy phép của phông chữ đi kèm | `1cb97d7d` |
| Thấp | Cổng nghiệm thu web còn chờ những trang đã được bật phải trả 404, và bộ quét trang chấm sai màu của chữ ẩn | `70e19bdc`, `d189c0d0` |

### Chưa sửa

| Mức | Việc | Lý do |
|---|---|---|
| Cao | `release/` ghi lượt chạy thử và phê duyệt chưa có bằng chứng đi kèm | Bỏ hay bổ sung là việc của chủ dự án |
| Trung bình | 14 tệp nguồn đang chạy thật chưa có trong git, nên chưa dựng lại được máy chủ từ kho mã | Kho công khai, chủ dự án quyết định công bố hay không |
| Trung bình | Đọc tài liệu: chỉ số trên, chữ gạch bỏ, chú thích, ô gộp; tài liệu hết hạn; quy định mới thay quy định cũ; câu đầu tiên không có nguồn làm API chậm khoảng 1,6 giây | Thuộc RAG, đổi phải hỏi trước |
| Trung bình | Bản web cũ và khoảng 16% mã API không dùng trong cấu hình đang chạy | Xóa hàng loạt, cần duyệt |
| Trung bình | Tách quyền giữa các dịch vụ trên máy chủ | Đổi cách cài máy chủ thật |
| Trung bình | Hàm lắp ứng dụng hơn 800 dòng nằm ngoài gói | Nay đã có 18 hành trình kiểm bản lắp thật, nên làm được ở đợt riêng |
| Thấp | Ảnh biểu mẫu của trường khác; dọn tệp cũ trên máy chủ; mã băm cho gói nhận giọng nói; gói khai báo mà không dùng | Cần duyệt xóa, hoặc cần tải gói về để thử |
| Thấp | `tests/rag_v2/test_audit_clarify_20261101.py::test_school_code_offline_bm25_reaches_packed_parent_context` hỏng từ trước đợt này | Thuộc RAG |

## 4. Chưa đo hoặc bị chặn

| Mục | Vì sao | Cần gì |
|---|---|---|
| Deploy, quay lui, Caddy giữ yêu cầu lúc khởi động lại, canh từ bên ngoài | Chỉ thử trên máy chủ giả lập; chưa có Caddy tại máy | Một lượt deploy có người theo dõi; tên miền và thư nhận cảnh báo |
| Chất lượng câu trả lời với mô hình thật | Tốn tiền gọi mô hình. Lần đo gần nhất 23/12: 579/600 | Duyệt chi phí |
| Lighthouse, axe | Chưa cài tại máy; tải gói cần được phép. Đã đo LCP, CLS, thời gian chặn và tương phản bằng Chromium | Cho phép cài hai gói |
| Tải 100 người trở lên với mã mới | Lần đo 1.000 người ngày 23/12 là trên mã cũ; hôm nay chỉ thử 40 người tại máy | Một máy đo trên cloud |
| Người dùng thật, trình đọc màn hình, người ngoài thử xâm nhập | Cần người | |

## 5. Rủi ro còn lại và năm việc nên làm tiếp

Rủi ro lớn nhất là chỉ có một máy chủ và một người vận hành, và máy chủ đó chưa dựng lại được từ kho mã. Kế đến là đợt thay đổi này lớn: nên deploy riêng, vào lúc vắng, có người theo dõi.

Hai thay đổi có tác dụng ngay khi deploy, cần biết trước:

- Mỗi tài khoản hỏi trợ lý tối đa 100 lượt trong 24 giờ (`infra/profiles/cloud.toml`).
- Biên nhận câu trả lời và báo cáo thiếu thông tin quá 90 ngày sẽ bị xóa, đúng như lời hứa đã có trong phần đồng ý. Trước đây chúng được giữ mãi.

Năm việc nên làm tiếp:

1. Duyệt và merge PR 144.
2. Deploy bằng `infra/cloud/deploy.py`, thử luôn lệnh quay lui.
3. Quyết định về 14 tệp nguồn, `release/`, tên người chịu trách nhiệm dữ liệu và việc tự xóa hội thoại sau 30 ngày.
4. Duyệt nhóm việc đọc tài liệu của RAG, kèm một lượt đo với mô hình thật.
5. Tách hàm lắp ứng dụng và xóa bản web cũ, dựa vào bộ hành trình mới.

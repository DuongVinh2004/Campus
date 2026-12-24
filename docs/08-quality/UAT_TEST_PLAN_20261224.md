# Kế hoạch kiểm thử nghiệm thu, 24/12/2026

**Mục tiêu.** Trả lời được câu hỏi: bản đang deploy có dùng được cho mọi vai, mọi luồng và mọi loại dữ liệu vào hay không, và chỗ nào chưa biết. Kết quả nằm ở [UAT_REPORT_20261224.md](UAT_REPORT_20261224.md).

**Phạm vi.** 440 thao tác API trong `contracts/openapi/v1/runtime.json`, 33 trang web, 10 vai (khách, sinh viên, giảng viên, trưởng bộ môn, cán bộ phòng ban, cộng tác viên tri thức, chuyên viên Phòng QLĐT, ban giám hiệu, quản trị tri thức, quản trị hệ thống), dữ liệu đang lưu, và 125 yêu cầu trong `docs/01-product/requirements.yaml`.

**Ngoài phạm vi.** Đăng nhập của trường (chưa nối), tạo tải lớn lên bản deploy, thử xâm nhập phá hoại, và gọi mô hình trả phí.

## 1. Nơi chạy

| Tên | Là gì | Được làm gì |
|---|---|---|
| Bản lắp riêng | Ứng dụng thật, dựng trong tiến trình với dữ liệu mẫu ở một thư mục tạm | Ghi, xóa, gửi đồng thời, làm hỏng thoải mái |
| Bản chạy tại máy | `127.0.0.1:8015`, đủ kho tri thức, câu trả lời do mô hình giả viết | Đọc và ghi như người dùng; không ghi vào kho tri thức |
| Bản deploy (UAT) | `https://campus247.duckdns.org` | Khách: đọc và gửi yêu cầu bị từ chối. Đã đăng nhập: chỉ sau khi chủ dự án tự đăng nhập |

Bản deploy chạy `main` `0d6b44b4`. Hai nơi còn lại chạy nhánh `chore/audit-20261224`, đi trước bản deploy, nên một lỗi thấy tại máy chưa chắc có trên bản deploy và ngược lại.

## 2. Cách soạn ca

| Loại ca | Soạn thế nào | Căn cứ để chấm |
|---|---|---|
| Quyền theo vai | Mỗi thao tác API × 10 vai, sinh từ hợp đồng API | Ma trận quyền `domain/access_matrix.py`, chép lại độc lập ở `scripts/uat/rights.py` |
| Dữ liệu vào | Từng trường: thiếu, sai kiểu, đúng biên, quá biên một đơn vị, ngoài danh sách, chuỗi SQL, HTML, NUL, Unicode | Ràng buộc ghi trong hợp đồng |
| Giao thức | Trang lạ gửi bằng cookie của người dùng, JSON hỏng, sai loại nội dung, gửi hai lần | Không bao giờ 5xx, không ghi hai lần |
| Nghiệp vụ | Viết tay, theo luồng từ đầu đến cuối và theo bảng trạng thái | Quy định trong mã nghiệp vụ và Quy chế đào tạo; riêng câu trả lời về lịch được so với chính lịch của người đó |
| Kiểm nghiêm ngặt | Bộ có sẵn `scripts/qa/*_strict_audit.py` | Từng câu mô tả trong bộ |
| Trang theo vai | Trình duyệt mở mọi trang bằng 11 tài khoản, ở máy tính, điện thoại và nền tối | Không tràn ngang, đủ tương phản, không nút thiếu tên, không chữ rác, không lỗi trình duyệt |
| Nút bấm | Bấm mọi nút trên mọi trang của từng vai, dừng ở thẻ xác nhận | Có tác dụng thấy được, không lỗi, hộp thoại đóng được bằng Escape |
| Toàn vẹn dữ liệu | Đọc trực tiếp kho dữ liệu | 46 quy tắc giữa các bảng |
| Câu hỏi trợ lý | 600 câu, phát lại câu trả lời thật đã ghi của mô hình | Kết quả đã được người đọc mù chấm ngày 22 và 23/12 |

Ưu tiên: P0 là sai thì lộ dữ liệu, mất dữ liệu hoặc hỏng luồng chính. P1 là sai thì người dùng làm nhầm hoặc không làm được việc phụ. P2 là còn lại.

## 3. Quy tắc chấm

- **Đạt**: hành vi đúng như kết quả mong đợi. **Lỗi**: trái mong đợi. **Bị chặn**: nơi chạy không quyết được, có ghi lý do. **Chưa chạy**: chưa có kết quả.
- Ca bị chặn không được tính là đạt.
- Mọi ca lỗi đi qua một vòng phản biện: chạy lại, đọc mã, và thử chứng minh rằng lỗi là do công cụ hoặc do mong đợi viết sai. Chỉ khi không bác được mới vào sổ lỗi.
- Không sửa mong đợi để cho qua. Mong đợi chỉ được sửa khi mã nghiệp vụ hoặc hợp đồng nói khác, và lần sửa đó phải có lý do trong commit.

Mức lỗi: S1 lộ hoặc mất dữ liệu, sập hệ thống. S2 hỏng một luồng chính. S3 luồng vẫn xong nhưng người dùng bị báo sai hoặc bất tiện rõ. S4 nhỏ.

**Đạt nghiệm thu** khi không còn S1, S2 mở; mọi ca P0 đã chạy; phần đã đăng nhập trên bản deploy đã được chạy ít nhất một lượt cho mỗi vai.

## 4. Dữ liệu và an toàn

Chỉ dùng tài khoản và dữ liệu mô phỏng. Mật khẩu đọc từ tệp tại máy và không in ra. Công cụ kiểm thử không nhập mật khẩu vào bản deploy. Lỗi có thể bị lợi dụng để tấn công được ghi trong sổ riêng tại máy, không đưa vào kho mã công khai.

## 5. Chạy lại

```bash
PY=infra/local/rag-fixture/.venv/Scripts/python.exe; OUT=var/uat
for n in 1 2 3 4; do $PY scripts/uat/run_generated.py --out $OUT/ban-lap --part $n/4 & done; wait
$PY scripts/uat/run_flows.py --out $OUT/cuoi --only HOSO,PHONG,LICH,QUYCHE,THONGBAO      # không cần gì đang chạy
.venv/Scripts/python.exe scripts/uat/run_flows.py --out $OUT/cuoi --only HOCLIEU          # cần pypdf
$PY scripts/uat/run_flows.py --out $OUT/may-noi-bo --only TROLY                           # cần 8015 với mô hình giả
$PY scripts/uat/run_local.py --from $OUT/ban-lap --out $OUT/may-noi-bo                    # hỏi 8015 những ca bản lắp không quyết được
$PY scripts/uat/deployment.py https://campus247.duckdns.org --out $OUT/deploy             # chỉ với tư cách khách
$PY scripts/uat/report.py $OUT                                                            # cần XlsxWriter để ra tệp Excel
```

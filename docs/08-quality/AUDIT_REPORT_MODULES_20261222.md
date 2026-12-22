# Báo cáo kiểm định các module ngoài RAG, ngày 22/12/2026

**Phạm vi.** Mọi module trừ chất lượng trả lời của RAG (một đợt kiểm khác lo phần đó): đăng nhập và phân quyền; hồ sơ, dịch vụ, phòng, lịch, thông báo; thông báo chính thức; quản trị; quản trị tri thức (quyền, giao diện, tải tệp); học liệu, lớp học, trợ giảng; luật và mô phỏng chính sách; Phòng Đào tạo và đăng ký học phần; quyền riêng tư; vận hành.

**Nơi kiểm.**

| Nơi | Mã | Dữ liệu |
|---|---|---|
| Local, cổng 8215 | nhánh `chore/audit-modules-20261222`, tạo từ `872972be` (PR 124) | bản sao tách riêng, dùng chung Postgres tri thức |
| VM, bản tách biệt | đúng mã đang deploy (`main`, PR 122) | khôi phục từ backup, mạng riêng, khóa và mật khẩu dùng một lần |
| VM, bản thật | bản đang deploy | chỉ đọc, không đăng nhập |

**Loại bằng chứng.** Script gọi API và mở trình duyệt thật, tự quyết đạt hay không bằng mã. Trải nghiệm của người dùng thật chưa đo.

## 1. Kết quả chức năng

| Nhóm | Local | VM, bản tách biệt |
|---|---|---|
| Hồ sơ, dịch vụ, phòng, lịch, quản trị | 190/190 | 190/190 |
| Thông báo chính thức, chính sách, thủ tục | 133/133 | 133/133 |
| Đăng nhập, phân quyền | 55/55 | 55/55 |
| Học liệu, lịch sử hội thoại | 63/63 | 49/49 |
| Tính năng theo lớp | 68/68 | 64/68 (a) |
| Phòng Đào tạo và đăng ký học phần | 274/274 | 272/272 (b) |
| Lõi: phòng, hồ sơ, lịch | 20/20 | 20/20 |
| Quét mọi route theo vai | 3/3, 513 route | 2/3, 510 route (c) |
| Xóa và khôi phục bản ghi | 11/11 | không có, tính năng nằm trong PR 124 |
| Tắt và bật lại một tính năng | 7/7 | chưa chạy riêng |
| Trợ giảng, hội thoại (nhà cung cấp AI giả) | hội thoại 48/48, trợ giảng 50/50 (d) | chưa chạy, bản tách biệt không có AI |

- (a) Gộp ba lượt chạy, vì dữ liệu của lượt trước làm lượt sau vướng. Bốn mục còn lại cần nhận dạng chữ cho bản dễ đọc, chưa cài trên VM.
- (b) Sau khi chép danh mục học phần và một PDF vào bản tách biệt. Thiếu các tệp đó thì 7 mục hỏng (xem D1).
- (c) Mục còn lại là gợi ý khái niệm bằng AI, trả 503 "AI chưa được bật" đúng thiết kế.
- (d) Gồm gửi trùng, quyền của người khác, dừng giữa chừng, nhà cung cấp lỗi hoặc chậm, che số điện thoại và email, 8 lượt cùng lúc, 7 chế độ trợ giảng, hạn mức ngày. Phép thử dừng giữa chừng đầu tiên viết sai, đã thay bằng phép thử ngắt kết nối thật. Không chấm chất lượng câu trả lời.

## 2. Bảng 16 tiêu chí

| # | Tiêu chí | Kết luận | Bằng chứng | Còn lại |
|---|---|---|---|---|
| 1 | Build và kiểu | Đạt | Dựng web xong, `tsc --noEmit` sạch | |
| 2 | Test tự động | Đạt | API phần dịch vụ 2446 đạt, 0 hỏng. Phần lõi 5253 đạt; 83 mục hỏng do cách chạy, chạy lại đúng cách đều đạt. Web: 232 tệp, 1389 đạt, 0 hỏng | |
| 3 | Chức năng theo vai | Đạt | Mục 1 | |
| 4 | Phân quyền, xác thực | Đạt | Quét 513 route theo vai; nhập sai 5 lần thì khóa tên 60 giây, câu trả lời không lộ tài khoản có tồn tại hay không; nguồn lạ bị 403 | |
| 5 | Bảo mật ứng dụng | Đạt, có lưu ý | CSP từng trang đạt; clamd thật chặn tệp thử EICAR; `pnpm audit` không có lỗ hổng | `orjson`, `pillow` chưa có bản vá, đã ghi trong `SECURITY_UPDATE_20261222_PYTHON.md` |
| 6 | An toàn AI | Đạt phần ngoài RAG | Trợ lý chỉ đề xuất, hành động ghi phải xác nhận | Chất lượng trả lời thuộc đợt kiểm RAG |
| 7 | Dữ liệu | Đạt trên bản thật | Bản thật: SQLite nguyên vẹn, 0 lỗi khóa ngoại. Local: 46 kiểm, 5 mục lệch đều có nguyên nhân (mục 5) | Học liệu HK2 (D2) |
| 8 | Giao diện | Đạt | 7 vai và khách, máy tính và điện thoại, sáng và tối: không tràn ngang; 25 kiểm tra trình duyệt cho các bản sửa, 23 đạt, 2 mục còn lại là độ xô trang | 4 trang còn xô nhẹ khi tải (mục 3) |
| 9 | Tiếp cận | Đạt sau khi sửa | Không lỗi tương phản; hộp thoại đặt phòng đã giữ tiêu điểm | |
| 10 | Hiệu năng | Đạt | Tải lên, quét và công bố học liệu 5–7 giây; nhận dạng chữ một ảnh 0,9 giây | Tải nhiều người không đo lại đợt này |
| 11 | Tin cậy, vận hành | Đạt | 5 timer chạy, không dịch vụ hỏng, 0 dòng lỗi từ lúc deploy, backup 22/12 kèm bản đẩy ra ngoài đều tốt, đĩa 36% | |
| 12 | Chất lượng mã | Đạt | ruff không tăng cảnh báo; diff được rà độc lập, 2 góp ý đã sửa | |
| 13 | Tài liệu | Đạt | Báo cáo này | |
| 14 | CI/CD | Chờ đẩy | PR 124: 10 mục đạt, CodeQL hỏng; đã sửa ở nhánh này | Cần đẩy nhánh |
| 15 | Riêng tư | Đạt | Nhật ký, xuất và xóa dữ liệu cá nhân nằm trong các nhóm ở mục 1 | |
| 16 | Chi phí | Đạt | Không gọi AI trả phí trong đợt kiểm này | |

## 3. Lỗi đã sửa trên nhánh này

| # | Lỗi | Cách sửa |
|---|---|---|
| 1 | Bấm vào thông báo chính thức thì ra trang 404 | Link mới `/announcements?id=…`; link cũ đã lưu được chuyển hướng |
| 2 | Hộp thoại đặt phòng mở ra nhưng bàn phím vẫn ở trang phía sau | Dùng hộp thoại chung: giữ tiêu điểm, Tab không thoát ra, Esc đóng, trả tiêu điểm về nút |
| 3 | Vai không thuộc Phòng Đào tạo mở `/training` thấy đủ 9 thẻ rồi bị từ chối | Báo rõ đây là trang của ai, không gọi API |
| 4 | Trang chủ, hội thoại, quản trị, soạn luật gọi API mà vai đó không có quyền | Chỉ gọi khi vai được phép, khớp danh sách ở máy chủ |
| 5 | Trang đào tạo, đăng ký hiện mã máy như `CREDITS_BELOW_MIN` | Hiện câu tiếng Việt |
| 6 | Trang trả 405 khi được hỏi bằng HEAD | Trang nhận HEAD; API vẫn từ chối |
| 7 | Câu báo web push tắt có tên biến môi trường | Viết lại câu |
| 8 | Cách nhận thẻ đóng script lỏng hơn trình duyệt (CodeQL) | Nhận đúng như trình duyệt, có test |
| 9 | Trang bị xô khi tải trên điện thoại | Giữ chỗ khi tải |
| 10 | Vùng bấm nhỏ ở vài link và mục mở rộng | Tối thiểu 24 px, link chính 44 px |

Độ xô bố cục trên điện thoại, ngưỡng tốt là 0,1:

| Trang | Trước | Sau |
|---|---|---|
| `/registration` | 0,151 | 0,001 |
| `/privacy` | 0,285 | 0,001 |
| `/training/assignments` | 0,175 | 0,054 |
| `/training` | 0,196 | 0,061 |
| `/services` | không sửa riêng | 0,125 |
| `/knowledge/policy-impact` (máy tính) | 0,475 | 0,126 |
| `/learning` | không sửa riêng | 0,188 |
| `/chat` | không sửa riêng | 0,189 |

Bốn trang cuối còn vượt ngưỡng tốt nhưng dưới mức kém (0,25).

## 4. Việc trên bản thật cần chủ dự án quyết

- **D1. Nhập từ kế hoạch giảng dạy luôn báo lỗi.** Máy chủ thiếu danh mục học phần và 96 PDF nguồn (khoảng 59 MB). Bản tách biệt có tệp thì chạy đúng. Cần duyệt việc chép tệp lên.
- **D2. 48 lớp học kỳ 2 chưa có lớp học liệu.** Mục C2 trong `PROJECT_STATUS_AND_ROADMAP_20261218.md`. Tạo chúng là ghi dữ liệu thật.
- **D3. Đẩy nhánh này, gộp PR 124 rồi deploy** thì các lỗi ở mục 3 mới hết trên bản thật.

## 5. Còn lại, đã biết nguyên nhân

- **Chưa kiểm:** giao diện sau đăng nhập trên `campus247.duckdns.org`, vì cần chủ tài khoản tự đăng nhập. Phần này đã kiểm trên bản local và qua API của bản tách biệt.
- **Dữ liệu local, không phải lỗi mã hiện tại:** 6 đánh giá nằm trên hồ sơ đã hủy, tạo ngày 15–16/12 trước bản sửa `603cdc55`; 5 hồ sơ mẫu ngày 14/11 có trước khi nhật ký ghi việc nộp; 118 buổi học của năm học thử; 807 buổi chưa có trang học liệu, tất cả thuộc 48 lớp học kỳ 2 ở D2.
- **Nhỏ:** mô phỏng điều kiện dự thi nhận số tiết vắng lớn hơn tổng số tiết, kết luận vẫn đúng quy chế.
- **Nhỏ:** khi AI lỗi, câu hỏi trợ giảng vẫn bị trừ vào hạn mức 60 câu mỗi ngày (đọc từ mã, chưa đo riêng).
- **Nhỏ:** danh sách tính năng báo bộ nhớ trợ lý đang bật dù bản này không mở API đó; trang `/memory` vẫn báo đúng là chưa bật. Vì vậy bộ nhớ trợ lý chỉ kiểm được bằng 57 test tự động.
- **Chưa có:** xóa hội thoại; hiện chỉ lưu trữ được.

## 6. Chạy lại

```
python -X utf8 scripts/qa/remaining_features_strict_audit.py --only OPS --out <thư mục>
python -X utf8 scripts/qa/audit_20261217/data_integrity.py
python -B evals/runners/run_full_regression.py --ci --part services --out .ci-evidence/reg-services
node scripts/qa/flag_off_check.mjs --base http://127.0.0.1:8015
```

`--out` của bộ hồi quy phải nằm trong repo, nếu không nhiều bài từ chối ghi và báo hỏng.

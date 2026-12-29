# Giới hạn bị đảo chiều, 29/12/2026

Cùng 197 câu cấy lỗi và cùng bản ghi của lượt đo `defence-20261229`, chỉ khác mã kiểm tra. Không gọi mô hình.

| Lỗi được cấy | Câu | Bị chặn trước | Bị chặn sau |
|---|---|---|---|
| `direction`: đảo chiều so sánh | 42 | 23 | 39 |
| `cohort`: đổi sang khóa khác | 28 | 25 | 25 |
| `negation`: đảo phủ định | 11 | 10 | 10 |
| `other_number`: số khác có trong cùng nguồn | 60 | 47 | 47 |
| `unchanged` | 56 | 0 | 0 |

Trên 676 câu thật đã được cho qua trong các lượt ghi ngày 22–29/12, lý do mới (`DIRECTION_MISMATCH`) không chặn câu nào. Ba câu đảo chiều còn lọt không đi kèm con số ("thời gian học tập tối đa" đổi thành "tối thiểu"), nên mã không quyết được.

Luật chỉ xét cặp từ đối nhau quanh cùng một con số (`rag_v2/verification/direction.py`), không có tên tài liệu nào. Nó được viết sau khi đã thấy 42 câu này, nên con số 39/42 là số trên bộ đã biết.

Đếm lại: `python evals/runners/rag_verify_probe.py code --requests … --store … --planted …` (bản ghi có nội dung nguồn nằm ở máy, không đưa lên kho).

# Lượt đo ngày 29/12/2026

Dữ liệu đứng sau mục 6.4.4 và 6.4.5 của báo cáo đồ án. Hệ thống trả lời là bản `ab317825` trên chỉ mục 9.420 đơn vị, với mô hình DeepSeek; mỗi câu hỏi một lần. Bộ `sealed` chưa từng được chạy trước đó. Người đọc và chấm là Claude Opus 5.6, không chấm mù.

| Tệp | Bộ câu hỏi | Câu | Đúng | Sai |
|---|---|---|---|---|
| `sealed.jsonl` | `evals/datasets/rag-v2/sealed-20261222` | 100 | 94 | 2 |
| `core.jsonl` | bộ core của cổng | 78 | 74 | 0 |
| `holdout.jsonl` | bộ holdout của cổng | 58 | 49 | 2 |
| `realstyle.jsonl` | bộ realstyle của cổng | 40 | 38 | 0 |

"Đúng" là `helpful` cộng `correct_stop`. Bốn câu có `asked_again` bị giới hạn tần suất từ chối ở lần đầu nên được hỏi lại một lần; riêng RS-22 được hỏi lại trên bản `c230dc35`, chỉ khác ở cách xử lý số điện thoại khẩn cấp. RS-01 giữ kết quả của lần đầu (không đạt), dù bản sau đã trả lời đúng.

`planted.jsonl` gồm 197 phát biểu lấy từ các câu trả lời đã qua kiểm chứng, mỗi phát biểu được cấy một lỗi (`kind`), riêng `unchanged` thì giữ nguyên. `stopped_by_code` và `stopped_by_model` cho biết lớp nào đã chặn.

| Lỗi được cấy | Câu | Lớp mã | Lớp mô hình | Ít nhất một lớp |
|---|---|---|---|---|
| `cohort`: đổi sang khóa khác | 28 | 23 | 11 | 25 |
| `negation`: đảo phủ định | 11 | 9 | 8 | 10 |
| `other_number`: số khác có trong cùng nguồn | 60 | 13 | 44 | 47 |
| `direction`: đảo chiều so sánh | 42 | 7 | 22 | 23 |
| `unchanged` | 56 | 0 | 0 | 0 |

Cách cấy lỗi và cách hỏi lại lớp mô hình: `evals/runners/rag_verify_probe.py`. Đếm lại:

```bash
python -c "import json,sys,collections;[print(f,collections.Counter(json.loads(l)['verdict'] for l in open(f,encoding='utf8'))) for f in sys.argv[1:]]" sealed.jsonl core.jsonl holdout.jsonl realstyle.jsonl
```

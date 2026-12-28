# 600 câu hỏi của ngày 22–23/12/2026: câu trả lời và kết quả chấm

Mỗi dòng là một câu hỏi: câu trả lời của hệ thống, nguồn được dẫn và kết quả chấm. Đây là dữ liệu đứng sau mục 6.4.2 của báo cáo đồ án.

| Tệp | Bộ câu hỏi | Lượt | Đúng |
|---|---|---|---|
| `broad-first.jsonl` | `evals/datasets/rag-v2/broad-20261222` | lần đo đầu | 257/300 |
| `people-first.jsonl` | `evals/datasets/rag-v2/people-20261222` | lần đo đầu | 266/300 |
| `broad-last.jsonl` | bộ rộng | sau đợt sửa | 286/300 |
| `people-last.jsonl` | bộ đời thường | sau đợt sửa | 293/300 |

`verdict` nhận các giá trị: `correct` (đúng), `correct_stop` (từ chối đúng), `guided` (hướng dẫn đúng chỗ), `incomplete` (thiếu ý), `unsupported` (kèm phát biểu nguồn không nói), `dead_end` (từ chối dù có nguồn), `wrong` (sai), `error` (lỗi khi chạy). "Đúng" là ba giá trị đầu.

Đếm lại:

```bash
python -c "import json,sys,collections;[print(f,collections.Counter(json.loads(l)['verdict'] for l in open(f,encoding='utf8'))) for f in sys.argv[1:]]" *.jsonl
```

Câu hỏi do mô hình viết, người chấm là mô hình (`judged_by`: `code` là mã so với đáp án, `reader` là mô hình đọc và chấm mù, `author` là bốn câu tác giả tự đối chiếu, không chấm mù). Bản này che một hộp thư cá nhân (ghi chú của BR-262) và tên một người (PQ-227). Số điện thoại và hộp thư còn lại là của phòng ban, có trong văn bản công khai của trường.

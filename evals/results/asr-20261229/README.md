# Nhận giọng nói trên máy chủ, 29/12/2026

20 mẫu FLEURS vi_vn (người bản ngữ đọc câu có sẵn, 259 giây) đi qua đúng `VoiceService` của bản đang chạy và dịch vụ nhận giọng trên máy chủ.

| | 29/12, máy chủ | 26/11, máy cá nhân, cùng 20 mẫu | 26/11, cả 100 mẫu |
|---|---|---|---|
| Tỉ lệ sai từ | 21,5% | 20,1% | 19,0% |
| Thời gian xử lý / độ dài, p95 | 0,88 | | |

Mẫu đầu tiên chậm nhất (1,4 lần độ dài) vì phải nạp mô hình. Tệp hỏng, tệp rỗng và sai định dạng đều bị từ chối đúng mã. Mốc thiết kế là sai không quá 20%: 20 mẫu này hơi vượt, trong khi 100 mẫu thì đạt. Tên riêng, từ mượn và số La Mã sai nhiều nhất. Người dùng luôn đọc lại và sửa chữ trước khi gửi. Câu hỏi học vụ do sinh viên nói thật chưa được đo.

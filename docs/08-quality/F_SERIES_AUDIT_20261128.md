# Kiểm định lại đợt F-series (F0–F8, G-PG): code và giao diện — 28/11/2026

Nhánh `chore/audit-fseries-20261128` (worktree từ `origin/main` = `b5fdee1`), chưa push. Môi trường cài đúng lockfile
(`uv sync --frozen`: FastAPI 0.165.0, SQLAlchemy 2.1.9, openai 3.58.0; `pnpm install --frozen-lockfile`).
Bằng chứng: test chạy lại trong lượt này; phép đo mới với gold do máy dựng, kiểm bằng code; runtime 8015 thật (API của
thư mục chính `5a4c662`, giao diện là snapshot dựng từ nhánh này) với **provider giả** (`evals/load` fake provider, không
gọi trả phí). Chưa đo với người dùng thật.

## 1. Kết luận chung

Lõi an toàn của đợt (cờ chặn route, preview → xác nhận → idempotency, IDOR 404, k ≥ 5, bộ lọc gợi ý, không lưu ảnh) **đạt**.
Kiểm định tìm ra và đã sửa: ba tiêu chí định lượng không đạt (F5 nhận diện thủ tục, F8 ảnh nghiêng, lọt đáp án F7), các
chỗ giao diện không tới được người dùng trên 8015 (khối "Việc cần làm", lý do bị chặn của thủ tục), và nhiều chỗ lộ mã thô.
Trên 8015 với giao diện của nhánh: `web_acceptance` 477/478, `f_series_check` 13/14 + giọng nói đạt khi đủ RAM,
kịch bản tắt `rooms` 7/7. **Cổng RAG đầy đủ với provider thật (chủ dự án duyệt chi phí): ĐẠT, 0 câu sai ở mọi bộ**
(`evals/results/rag-gate/20261128-230646`).

Năm rủi ro còn lại:

1. **F5 chỉ đo bằng câu do người kiểm định viết** (ba bộ, đều 100 % sau sửa; cụm từ được bổ sung sau khi thấy bộ C), nên
   lạc quan. Cần câu của sinh viên thật hoặc của người không đọc playbook.
2. **Hai sửa của bộ lọc gia sư F7** có thể làm tỉ lệ gợi ý model qua bộ lọc ngay lần đầu giảm; eval gia sư với provider thật
   (209 lượt) chưa chạy lại. Cổng RAG chạy trên API của thư mục chính (mã RAG giống `origin/main`, nhánh không đổi RAG).
3. **Tính năng còn trống phía sau cờ** (nay trang cờ đã ghi rõ): tool chat F1.8, tool thủ tục F5, đồng bộ kho tri thức F1.6,
   đồ thị v2 G-PG.2/3, OIDC bị chặn ở lớp ngoài.
4. **`origin/main` còn các lỗi cỡ chữ < 12 px ở khung trang** (chân trang, tên trường, lịch…): đã được sửa trong thay đổi dở
   chưa commit của chủ dự án (`stitch.css`, `identity.css`, `globals.css`…), nên `ui_audit` trên `origin/main` báo 62/62 trang.
5. **Bước chỉnh nghiêng F8 mới thử trên ảnh dựng**, chưa có ảnh chụp điện thoại thật.

## 2. Ma trận gói con

"8015" = kiểm lượt này trên runtime thật (giao diện của nhánh, cờ bật bằng ghi đè có hạn rồi gỡ).

| Gói | Kết luận | Code / sửa | Test, đo (lượt này) | Giao diện |
|---|---|---|---|---|
| F0.1–F0.4 | Đạt | registry, service, gate | `tests/features` 84 đạt, gồm thay đổi thấy ở tiến trình OS thứ hai ≤ 3 s | 8015: trang tắt cờ 404 (`web_acceptance`) |
| F0.5 job/tool | Đạt sau sửa | `ff749a4` worker ingest dừng tick theo cờ | `test_worker_feature_gate.py` | — |
| F0.6 API admin | Đạt | token gắn người + nội dung, hết hạn, một lần | đạt | 8015: hộp thoại giữ focus, Esc đóng, trả focus |
| F0.7 web | Đạt sau sửa | `f3b0725`, `b81939f`: ghi chú "chưa có cài đặt", lý do/nguồn/nhóm bằng chữ, nút có kiểu | vitest | 8015: không còn mã thô |
| F0.8 | Đạt sau sửa | `c2b392d` `scripts/qa/flag_off_check.mjs` | 8015: tắt `rooms.booking` 7/7 (API 404 `FEATURE_DISABLED`, trang 404, không còn liên kết, tickets vẫn 200, 62 phòng còn nguyên, ghi đè đã gỡ) | — |
| F1.1–F1.5 | Đạt | | `tests/announcements` 33 đạt | 8015: gửi thử cho 41 sinh viên, rồi thu hồi |
| F1.6 | Chưa làm | `c4b54cd`: xem trước không còn hứa đồng bộ khi chưa có adapter | đạt | — |
| F1.7 web | Đạt sau sửa | `21cb026`, `f8a57b8` thẻ "Thông báo mới"; `a6572b4` không gọi hàng chờ duyệt khi cờ tắt | vitest | 8015: thẻ hiện trên màn hình chào chat (desktop, phone) |
| F1.8 | Chưa làm | tool chat cho model | — | — |
| F2.1–F2.3, F2.5–F2.7 | Đạt | không `eval`; `policy_rules_seed.py --check` 6 luật 0 lỗi | `tests/policy_rules` 30 | 8015: trang luật, mã chủ đề hiển thị như mã |
| F2.4, F2.8 | Đạt một phần | gold do mô hình viết luật tạo; chưa có cán bộ duyệt trên giao diện | | |
| F3.1–F3.5, F3.7 | Đạt | | `tests/policy_impact` 12 | 8015: trang tác động |
| F3.6 | Chưa làm | mâu thuẫn bằng model (cần gọi model) | — | — |
| F3.8 | Đạt sau sửa | `c08206a` `POST /v1/policy-impact/announcement-draft` tạo **nháp** F1, trích nguyên văn, báo `AUDIENCE_UNRESOLVED` | 2 test mới | nút trên trang tác động (vitest); trên 8015 chưa có API này (API chạy mã thư mục chính) |
| F4 | Đạt (F4.0 thay cách khác) | | `test_answer_receipts.py`; `tests/rag_v2` 751 đạt, lỗi còn lại do dữ liệu không theo dõi | 8015: dòng "n ý đã kiểm" (`f_series_check`) |
| F5.1–F5.5 | Đạt | | `tests/procedures` 11 | 8015: gửi hồ sơ tạo đúng 1 phiếu, xác nhận lặp không tạo thêm |
| F5 tiêu chí gold | Đạt sau sửa | `b3ec147` cụm từ playbook, tách enum/`extract_pattern`, mã học phần phải có số | 3 bộ × 150 câu: trước A 62,7/0/18,6 %, B 53,3/4,8/12,1 %; sau đều 100/0/100 % (nhận diện/điền sai/điền đủ); thẻ thủ tục 49/2.062 câu hỏi thông tin (trước 642) | — |
| F5.7 web | Đạt sau sửa | `61c1f96`: hiện lý do bị chặn + căn cứ, `?procedure=` không tạo phiên mới khi tải lại, danh mục thủ tục, nhãn thay mã (`value_labels`) | vitest | 8015: "Căn cứ: “đã phải học tối thiểu 01 học kỳ ở Trường”"; tải lại giữ `?run=` |
| F6.1–F6.4 | Đạt | | `tests/proactive` 20 | — |
| F6.5 web | Đạt sau sửa | `a8ad59f` tùy chọn nhắc; `f8a57b8` "Việc cần làm" trên màn hình chào chat (trang chủ thật của 8015) và tùy chọn ở `/notifications` | vitest | 8015: hiện "Gấp · Thông báo cần xác nhận", Xong / Hoãn; tùy chọn ở `/notifications` |
| F7.1 BKT | Đạt (đo mới) | | 50 chuỗi < 1e-9; 2.000 SV mô phỏng: AUC 0,778, ECE 0,006 | — |
| F7.4 | Đạt sau sửa | `cbe44b5` số nhóm nghìn, `60f7d82` số viết bằng chữ | 14 đạt | — |
| F7.2/7.3/7.5/7.6 | Đạt một phần | thiếu xu hướng 14 ngày (cần lưu lịch sử p_known → migration mới) | `tests/learning_entry` 77 (+10 bỏ qua) | — |
| F8.1 ảnh | Đạt sau sửa | `930fd15` chỉnh nghiêng trong tiến trình riêng | 120 ảnh, engine thật: sạch 0,23 %, nghiêng/nhiễu 29,8 % → 2,2 %, phối cảnh 3,8 % | 8015: OCR đọc đúng ảnh mẫu |
| F8.2/8.3 | Đạt sau sửa | `9000146`, `7fc52d5`: bỏ "Choose File" tiếng Anh, nút ảnh/ghi âm có kiểu | vitest | 8015 phone: nút "Chọn hoặc chụp ảnh" |
| F8.4–8.6 | Đạt | | | 8015: `POST /v1/input/voice:transcribe` 200, chữ tiếng Việt (FLEURS); 503 khi RAM < 1.200 MB là đúng thiết kế |
| G-PG.1 | Đạt | | | |
| G-PG.2/3 | Chưa làm | | | |

Cổng RAG (`rag_regression_gate.py run`, provider thật, bộ chấm ngữ nghĩa qua 9router, runtime 1 worker vì RAM, 28/11):
**ĐẠT**. safety 20/20, stop 35/35; core 93,8 % (baseline 15/11: 81,5 %), holdout 81,4 % (76,7 %), multiturn 100 % (88,9 %),
conflict 86,4 % (86,4 %), realstyle 80 % (80 %); 0 câu sai, 0 lỗi; p90 2,0–7,5 s. Hai ca "regressed" đều là thiếu ý, không sai
(`HO-R2-Q2-0071-keyword`, `RS-22`); 17 ca được sửa so với baseline. Baseline **không** cập nhật.

Hồi quy: `run_full_regression.py --ci` 2.384 đạt, 0 hỏng; vitest 1.064/1.064; `tsc` sạch; `next build` đạt;
pytest các thư mục F-series đều đạt (số ở bảng).

## 3. Phát hiện và sửa

| Mức | Phát hiện | Nguyên nhân gốc | Trạng thái |
|---|---|---|---|
| Cao | F5 nhận diện 62,7 %, điền đủ 18,6 %, điền sai 4,8 % (bộ B) | đếm từ chung; mẫu mã học phần khớp "Hello" | Sửa `b3ec147` |
| Cao | Lý do không đủ điều kiện của thủ tục không hiển thị | giao diện đọc `text/path/quote`, máy chủ gửi `check/message/source.quote`; test dựng theo hình dạng của giao diện | Sửa `61c1f96` |
| Cao | Khối "Việc cần làm" (F6.5) và thẻ thông báo không người dùng nào thấy trên 8015 | snapshot thay `/` bằng chuyển hướng `/chat` (`knowledge_platform_frontend.py:31`) | Sửa `f8a57b8` |
| Cao | F8 ảnh nghiêng ±7° đọc rỗng | Tesseract không chỉnh nghiêng | Sửa `930fd15` |
| Trung bình | Tải lại `?procedure=` tạo phiên mới mỗi lần | không ghi id phiên vào địa chỉ | Sửa `61c1f96` |
| Trung bình | Thẻ thủ tục bật cho 31 % câu hỏi thông tin | chọn theo từ chung ("sinh viên") | Sửa `b3ec147` (2,4 %) |
| Trung bình | Worker ingest chạy khi cờ tắt | tiến trình riêng không đọc kho cờ | Sửa `ff749a4` |
| Trung bình | Lộ mã/chữ thô: lý do cờ, nguồn, nhóm cờ, `MILITARY` trong form và tiêu đề phiếu gửi cán bộ, "Còn thiếu: reason_kind", "Internal Server Error", "Choose File" | thiếu ánh xạ sang chữ | Sửa `f3b0725`, `b81939f`, `61c1f96`, `808723e`, `9000146` |
| Trung bình | Cờ bật được nhưng chưa có cài đặt | registry | Sửa `f3b0725` (ghi rõ trên trang) |
| Trung bình | F3.8 chưa có | | Sửa `c08206a` |
| Thấp | Lọt đáp án số nhóm nghìn / viết bằng chữ | bộ lọc | Sửa `cbe44b5`, `60f7d82` |
| Thấp | `/announcements/manage` gọi hàng chờ duyệt khi cờ tắt (404 mỗi lần) | | Sửa `a6572b4` |
| Thấp | Nút có chữ trong composer mất kiểu | `stitch.css:276` reset nút biểu tượng | Sửa `7fc52d5` |
| Thấp | `/admin` cũ (không có ops) hiện KPI cứng như thật | trang trình diễn | Sửa `3eb82df` (ghi rõ "dữ liệu minh họa") |
| Thấp | Test ghi đè `perf.json` đã commit | | Sửa (chỉ ghi khi `CAMPUS247_WRITE_EVIDENCE=1`) |
| Thấp | Liên kết <24 px trong "Thủ tục của tôi" | | Sửa `527c87d` |
| Thấp | Test phụ thuộc tệp không theo dõi (`a9-disc-replay.json`, `evals/corpus/served-chunks.jsonl`); `tests/learning_entry` cần `services/worker/src` trong `PYTHONPATH` | | Chỉ báo cáo |
| Thấp | Cán bộ mở `/chat` gọi danh sách hội thoại → 403 (giao diện đã báo đúng); khách ở `/login` 401 | đúng thiết kế | Không sửa |

## 4. Sai lệch tài liệu – code

- `PROGRESS.md` đã cập nhật theo sự thật (F1.7, F3.7, F3.8, F4.4, F5, F6.5, F7, F8, tick worker).
- Route F2/F3 dùng tiền tố riêng thay `/v1/policy/*`; chi tiết thông báo dùng `?id=`; F5 hai giao dịch: có lý do.
- F3.8: đối tượng không ước tính (§7.5 chưa làm) mà để "toàn bộ sinh viên" và báo `AUDIENCE_UNRESOLVED`.
- F6.5/F1.7: trên 8015 khối trang chủ nằm ở màn hình chào chat (vì `/` mở chat).
- F8: ảnh đo dựng bằng Pillow thay Playwright.

## 5. Chưa đo / bị chặn

- Eval gia sư với provider thật (`evals/results/tutor-*`, ~209 lượt) sau hai sửa bộ lọc: chưa chạy (chưa được duyệt riêng).
- **Cần chủ dự án quyết định**: tool chat F1.8/F5 (đổi luồng agent), F3.6 (gọi model), xu hướng 14 ngày F7 (migration mới, cần duyệt hash), G-PG.2/3, OIDC, F1.6 (nối vào luồng nhận tài liệu), commit các sửa cỡ chữ đang dở.
- Postgres học liệu opt-in, ClamAV thật (`scan_check.py`; scanner không chạy để vừa RAM): chưa chạy lượt này.
- Micro và giọng đọc trên trình duyệt thật, ảnh chụp điện thoại thật, người dùng thật: chưa đo.

## 6. Việc đã làm trên máy

- Đã đóng ứng dụng **ChatGPT desktop** để đủ RAM (theo yêu cầu dọn RAM). Không đóng Chrome, Antigravity, các phiên Claude.
- Cổng RAG: bật lại 9router (đã tắt giữa phiên) trên 127.0.0.1:20128 và để chạy như lúc đầu phiên; runtime chạy hồ sơ tạm
  `audit_1worker` (bản sao `local`, 1 worker, cổng RAM giữ nguyên), hồ sơ đã xóa; runtime, mô hình, Postgres đã dừng.
- Runtime 8015 (API, gateway, Postgres, frontend), máy chủ mô hình 18081/18082, ASR 18083: bật để kiểm, **đã dừng hết**; Postgres dừng bằng `pg_ctl stop -m fast`.
- Snapshot giao diện mới (giữ để khôi phục/so sánh, snapshot cũ còn nguyên): `infra/local/knowledge-platform-20261023/frontend-knowledge-audit-branch-20261128-01..03`.
- Cờ: 12 ghi đè (gồm 11 dòng hết hạn từ 26/11 và `proactive.nudges` lượt này) gỡ qua luồng quản trị có audit; `ff_overrides` rỗng.
- Dữ liệu thử trên runtime (tài khoản tổng hợp): hồ sơ thủ tục `HS-2026-000218`, `HS-2026-000219` (giấy xác nhận, từ `f_series_check`); một phiên nghỉ học tạm thời bị chặn rồi hủy; thông báo `01a22286-c8b9-7d9d-bf95-b984da964b80` gửi 41 sinh viên rồi **thu hồi**; nhật ký sổ giả `infra/local/audit-fake-ledger-20261128`.
- Log và ảnh: `infra/local/audit-*-20261128*.log`, `infra/local/qa-acceptance/ui-audit/`, worktree `infra/local/qa-acceptance/audit-branch-20261128/`, `.ci-evidence/audit/`.

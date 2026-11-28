# Kiểm định lại đợt F-series (F0–F8, G-PG): code và giao diện — 28/11/2026

Nhánh `chore/audit-fseries-20261128` (worktree từ `origin/main` = `b5fdee1`), chưa push. Môi trường cài đúng lockfile
(`uv sync --frozen`: FastAPI 0.165.0, SQLAlchemy 2.1.9, openai 3.58.0; `pnpm install --frozen-lockfile`).
Bằng chứng gồm test chạy lại trong lượt này, các phép đo mới với gold do máy dựng và kiểm bằng code (người dựng gold
không dùng phần cài đặt đang chấm để chọn câu), và kiểm giao diện của bản build không có API. Chưa đo với người dùng thật.

## 1. Kết luận chung

Phần lõi an toàn của đợt (cờ chặn route, preview → xác nhận → idempotency, IDOR 404, k ≥ 5, bộ lọc gợi ý, không lưu ảnh)
**đạt** trên test. Ba tiêu chí định lượng trong tài liệu chưa từng được đo nay đã đo: F7 BKT đạt ngay; F5 nhận diện
thủ tục và F8 OCR ảnh nghiêng lúc đầu không đạt, **đã sửa trong lượt này và nay đạt** (mục 3). Giao diện trên runtime 8015 **chưa đo được** lượt này vì máy thiếu RAM.

Năm rủi ro lớn nhất:

1. **F5 chỉ được đo bằng câu do tôi viết.** Sau sửa: ba bộ (A, B viết trước khi sửa, C viết sau khi sửa) đều nhận diện 100 %, điền sai 0 %, điền đủ 100 %. Cụm từ nhận diện được bổ sung sau khi đã thấy bộ C, nên con số này lạc quan; cần một bộ câu do người không đọc playbook viết, hoặc câu của sinh viên thật.
2. **Bước chỉnh nghiêng F8 mới chạy trên ảnh dựng**, chưa chạy với ảnh chụp điện thoại thật. Ảnh chụp phối cảnh CER 3,8 % (chưa có ngưỡng).
3. **Giao diện F-series chưa kiểm trên 8015 trong lượt này** (mọi vai, luồng thật, cờ bật/tắt, a11y). Bằng chứng giao diện mới nhất là của lượt 27/11.
4. **Cờ "hứa" tính năng chưa có cài đặt**: `announcements.chat_tool` (tool `announcements_lookup`), `policy.impact_announcements`, `policy.graph_v2`, tool `procedure_check`/`procedure_draft` của `agent.procedures`, `identity.oidc` (route vẫn bị chặn ở lớp ngoài). Bật được trên trang quản trị nhưng không làm gì, và trang không nói điều đó.
5. **Trang `/admin` hiện số liệu cứng** (1.248 hồ sơ, 98,5 % đúng hạn, 4,85/5 từ 412 lượt) như số thật, có từ `ac4f760`, không thuộc F-series nhưng nằm cùng trang với ô cờ tính năng.

## 2. Ma trận gói con

Ký hiệu test: số là kết quả chạy lượt này trên worktree. "Giao diện" ghi bằng chứng lượt này; 8015 bị chặn (mục 5).

| Gói | Kết luận | Code | Test (lượt này) | Giao diện |
|---|---|---|---|---|
| F0.1 registry, F0.3 store/service | Đạt | `features/registry.py`, `application/features/service.py` | `tests/features` 80 → 82 đạt (thêm test hai tiến trình OS thật: thấy thay đổi ≤ 3 s) | — |
| F0.2 sổ cờ + quét route/trang | Đạt | `tests/features/test_feature_gate.py` quét route và trang | đạt | — |
| F0.4 gate | Đạt | middleware gate trong `create_app` | ma trận tắt từng cờ đạt | Build không API: 14 trang × 2 khổ không vỡ, không tràn ngang |
| F0.5 job/tool | **Đạt sau sửa** | `scripts/knowledge_platform.py` `worker_feature_service`, `Ticks.tick` | `test_worker_feature_gate.py` (mới) | — |
| F0.6 API admin | Đạt | token HMAC `preview_id|actor|payload_hash`, hết hạn, dùng một lần, idempotency | `test_feature_admin_api.py` đạt | — |
| F0.7 web | Đạt một phần | `FeatureFlagsPanel.tsx` | vitest đạt | Không nói cờ nào chưa có cài đặt (rủi ro 4) |
| F0.8 quan sát | Đạt một phần | `summary()` | đạt | Chưa có kịch bản tắt riêng `rooms` trong `web_acceptance` |
| F1.1–F1.5 | Đạt | `application/announcements/service.py` | `tests/announcements` 33 đạt (40 bộ đối tượng trùng SQL tham chiếu; tiêm lỗi giữa lô; tự duyệt bị chặn; nhóm < 5 gộp; token hết hạn/phát lại) | — |
| F1.6 đồng bộ kho tri thức | Chưa làm (adapter chưa nối) | xem trước từng báo `knowledge_sync=true` khi cờ bật dù không có adapter → **đã sửa** `c4b54cd` | test mới đạt | — |
| F1.7 web | Đạt một phần | sửa thông báo đã gửi có (`334ea28`) | vitest đạt | Chưa có thẻ trang chủ, nút trong học liệu |
| F1.8 tool chat | Chưa làm | không có `announcements_lookup` | — | — |
| F2.1–F2.3 | Đạt | `domain/policy_rules/*` không `eval`/`exec` | `tests/policy_rules` 30 đạt; `policy_rules_seed.py --check`: 6 luật, 0 lỗi | — |
| F2.4 gold | Đạt một phần | gold 316 ca do chính mô hình viết luật tạo | đạt | Tiêu chí đòi người viết gold không thấy luật: chưa đáp ứng |
| F2.5–F2.7 | Đạt | đầu vào không lưu; trình mô phỏng nhận giá trị qua `sessionStorage`, không lên URL | đạt | — |
| F2.8 | Đạt một phần | 6 chủ đề nguyên văn | đạt | Chưa có cán bộ duyệt luật trên giao diện |
| F3.1–F3.5 | Đạt | `domain/policy_impact/*` tất định | `tests/policy_impact` 10 đạt (cần chỉ mục local) | — |
| F3.6 mâu thuẫn bằng model | Chưa làm | — | — | — |
| F3.7 báo người đã hỏi | Đạt | `bfdfec3`, chỉ chính chủ, một lần | `test_owners_are_told_once…` đạt | — |
| F3.8 soạn thông báo từ thay đổi | Chưa làm | cờ `policy.impact_announcements` rỗng | — | — |
| F4.1–F4.4 | Đạt (F4.0 thay bằng cách khác, F4.3 tô theo nguồn) | `rag_v2/outcome`, `answer_evidence` | `test_answer_receipts.py` đạt; `tests/rag_v2` 751 đạt, 2 hỏng + 23 lỗi đều do thiếu dữ liệu không theo dõi trong git | — |
| F5.1–F5.5 | Đạt | không có đường tạo phiếu thiếu preview + token gắn người và nội dung; phiếu idempotent theo `procedure-run:<id>` | `tests/procedures` 9 đạt | — |
| F5 tiêu chí gold | **Đạt sau sửa** (`b3ec147`) | `domain/procedures.py` `recognise`, `extract_candidates`; `keywords`, `extract_pattern` trong playbook | `procedure_gold_eval.py` 3 bộ × 150 câu: trước sửa A 62,7/0/18,6 %, B 53,3/4,8/12,1 % (nhận diện/điền sai/điền đủ); sau sửa A, B, C đều 100/0/100 %. Thẻ thủ tục trên chat: 49/2.062 câu hỏi thông tin (trước 642) | — |
| F5.6/F5.7 | Đạt một phần | thẻ chat, trang thủ tục; không có tool cho model | vitest đạt | Lỗi máy chủ hiện "Internal Server Error" → **đã sửa** (mục 3) |
| F6.1–F6.4 | Đạt | `application/proactive/engine.py` | `tests/proactive` 20 đạt (mô phỏng 14 ngày khớp oracle, khởi động lại mỗi phút không trùng, trần 3/ngày, giờ yên lặng, nhắc thi cũ dừng khi bật và chạy lại khi tắt) | — |
| F6.5 web | Đạt một phần | `TodayTasks.tsx` | vitest đạt | Không có giao diện tùy chọn nhắc (API `setPreferences` không được dùng); thiếu TRACKED_ITEM, POLICY_CHANGE |
| F7.1 BKT | **Đạt** (đo mới) | `domain/learning/mastery.py` | `test_bkt_measurement.py`: 50 chuỗi khớp phân số chính xác < 1e-9; 2.000 SV mô phỏng (24.916 lượt): AUC 0,778, ECE 0,006 | — |
| F7.4 bộ lọc gợi ý | **Đạt sau sửa** | `tutor_hints.leaks`, `spelled_numbers` | 14 đạt; "180 000" lọt → `cbe44b5`; số viết bằng chữ ("một trăm tám mươi") lọt → `60f7d82` | Tỉ lệ gợi ý model qua bộ lọc ngay lần đầu chưa đo lại với provider thật sau hai sửa (có thể chặn nhiều hơn) |
| F7.2/7.3/7.5/7.6 | Đạt một phần | migration 0033 | `tests/learning_entry` 77 đạt, 10 bỏ qua (Postgres opt-in không chạy lượt này) | Chưa có xu hướng 14 ngày |
| F8.1 ảnh | **Đạt sau sửa** (`930fd15`) | `input_media/deskew.py` (tiến trình riêng), `image_ocr.py` | `image_ocr_cer_eval.py` (engine thật, WSL + bubblewrap), 120 ảnh: sạch 0,23 % (≤ 5 %), nghiêng/nhiễu/sáng 29,8 % → 2,2 % (≤ 12 %), phối cảnh 3,8 %; 0 tệp tạm; `test_deskew.py` 6 đạt | Chưa thử ảnh chụp điện thoại thật |
| F8.2/F8.3 | Đạt một phần | chữ chỉ gửi sau khi bấm Gửi (vitest) | đạt | Giọng đọc `localService` chưa đo trên trình duyệt thật |
| F8.4–F8.6 giọng nói | Chưa đo lại | | `tests/input_media` 16 đạt, 2 bỏ qua (native) | Micro thật chưa đo |
| G-PG.1 | Đạt | `rag_v2_units.py` | qua test F2/F3 | — |
| G-PG.2/3 | Chưa làm | F2/F3 không phụ thuộc đồ thị (cờ phụ thuộc `knowledge.sources`) | — | Liên kết tới đồ thị ẩn khi API không trả lời; còn liên kết cứng ở `SourceOperations.tsx:54` (component không trang nào dùng) và chuyển hướng đăng nhập chế độ `CERTIFICATE_DEMO` |

Hồi quy chung: `run_full_regression.py --ci` 2.380 đạt, 2 bỏ qua, 0 hỏng (sau mọi sửa: 2.384 đạt, 0 hỏng); `verify_dependencies.py` đạt;
`tests/architecture` 3, `tests/test_runtime_routes.py` 9 đạt; `tsc --noEmit` sạch; vitest 1.053/1.053 trước sửa
client và 1.054/1.054 sau sửa; `next build` đạt. Sau các sửa đã chạy lại: `tests/features` 82, `tests/announcements` 33,
`tests/unit/learning_tutor` 13, `tests/learning_entry` 77 (+10 bỏ qua), `tests/architecture` 3, `test_runtime_routes` 9: đều đạt.
Bản build sau sửa, không có API, 14 trang × 2 khổ: 0 trang hiện "Internal Server Error", 0 lỗi console, 0 tràn ngang
(ảnh ở `infra/local/qa-acceptance/audit-fseries-20261128-offline/` của worktree).

## 3. Phát hiện

| Mức | Phát hiện | Tái hiện / nguyên nhân gốc | Trạng thái |
|---|---|---|---|
| Cao | F5 nhận diện thủ tục 62,7 %, điền đủ 18,6 % | `from_text` đếm từ chung với tiêu đề + mô tả; "kết quả", "học" có ở cả phúc khảo và nghỉ học tạm thời → hòa → không chọn; trường `semester`, `purpose`, `copies` không được tách | **Đã sửa** `b3ec147`: cụm từ riêng trong playbook (so không dấu, nguyên từ), tách enum và trường có `extract_pattern`, nhiều giá trị khác nhau thì không điền |
| Cao | F5 điền sai 4,8 % (bộ B) | pattern mã học phần `^[A-Za-z0-9]{4,12}$` khớp "Hello" | **Đã sửa** `b3ec147`: mã phải có cả chữ và số |
| Trung bình | Thẻ thủ tục bật cho 31 % câu hỏi thông tin | chọn thủ tục theo từ chung, câu có "sinh viên" bị gắn "giấy xác nhận" (389/2.062 câu eval RAG) | **Đã sửa** `b3ec147`: từ chung chỉ còn để gợi ý; nay 49/2.062 (`evals/results/procedures-card-rate-20261128`) |
| Cao | F8 OCR ảnh nghiêng | `evals/runners/image_ocr_skew_diag.py`: xoay 2–4° CER 0, 7° 0,72, −7° 1,0 (rỗng); nhiễu ≤ 1 % và độ sáng không ảnh hưởng | **Đã sửa** `930fd15`: chỉnh nghiêng trong tiến trình con riêng (API không giải mã ảnh), lỗi thì giữ ảnh gốc |
| Trung bình | Worker ingest chạy `crawl`, `auto_publication` khi cờ tắt | worker là tiến trình riêng, không đọc kho cờ | **Đã sửa** `ff749a4` |
| Trung bình | Cờ bật được nhưng chưa có cài đặt (rủi ro 4) | registry khai báo tool/cờ chưa có code | Đề xuất: đánh dấu "chưa có cài đặt" trong registry và trang cờ, hoặc gỡ khỏi registry |
| Trung bình | Lỗi không phải JSON hiện "Internal Server Error" | `lib/api/client.ts` dùng `response.statusText`; thấy ở `/policy/simulator`, `/services/procedures`, `/admin/features` khi API không trả lời | **Đã sửa** (`plainStatusDetail`, test `client.test.ts`) |
| Trung bình | `/admin` hiện số KPI cứng | `app/admin/page.tsx:189-241` | Chỉ báo cáo: tệp đang có thay đổi dở của chủ dự án |
| Thấp | Xem trước thông báo báo `knowledge_sync=true` khi không có adapter | `service.py:301` | **Đã sửa** `c4b54cd` |
| Thấp | Gợi ý gia sư lọt số phân nhóm nghìn bằng dấu cách và số viết bằng chữ | `tutor_hints.leaks` | **Đã sửa** `cbe44b5`, `60f7d82` |
| Thấp | Test lan truyền cờ chỉ dùng hai đối tượng cùng tiến trình | tài liệu đòi hai tiến trình | **Đã thêm** test tiến trình OS thật |
| Thấp | Test phụ thuộc tệp không theo dõi trong git | `tests/rag_v2/test_discipline_replay.py` (`evals/results/rag-judge-20261028/runs/a9-disc-replay.json`), `facts/test_extract.py`, `ingest/test_units.py` (`evals/corpus/served-chunks.jsonl`); `tests/learning_entry` cần `PYTHONPATH` gồm `services/worker/src` | Chỉ báo cáo |
| Thấp | Test ghi đè bằng chứng đã commit | `evals/results/{announcements,proactive}-20261126/perf.json` bị viết lại mỗi lần chạy test | Chỉ báo cáo; đã khôi phục trong worktree |

Commit trên nhánh: `ff749a4`, `c4b54cd`, `4161638` (đo F5/F7), `61d07bb` (hai tiến trình), `cbe44b5`, `2d241f5` (đo F8),
`808723e` (client), `f8c04a9` (gold F5 bộ B viết trước khi sửa), `b3ec147` (F5), `60f7d82` (F7), `930fd15` (F8) và tài liệu.

## 4. Sai lệch tài liệu – code

- `PROGRESS.md` cũ ở F1.7 (sửa thông báo đã gửi đã có), F3.7 (đã có), F4.4 (cảnh báo tăng gấp đôi đã có), tick worker: đã cập nhật.
- Route F2/F3 dùng `/v1/policy-simulator`, `/v1/policy-rules`, `/v1/policy-impact`, `/v1/policy-conflicts` thay `/v1/policy/*` (có lý do: tiền tố cờ). Chi tiết thông báo dùng `?id=` thay `[id]` (có lý do: runtime chỉ phục vụ trang tĩnh).
- F5 tạo phiếu và cập nhật phiên trong hai giao dịch (có lý do, an toàn khi lặp).
- F8 phép đo dựng ảnh bằng Pillow thay Playwright (văn bản gold như nhau).

## 5. Chưa đo / bị chặn

- **Giao diện trên 8015** (mục 6 của prompt: mọi vai, luồng thật, 403/404/409/429/503, focus, dialog, tương phản, `web_acceptance`, `f_series_check`, `ui_audit`): launcher từ chối hai lần vì RAM, "needs about 3952 MB, 1857 MB available" (hồ sơ local) và "3082 MB, 2208 MB available" (hồ sơ tạm 1 worker). Không tắt ứng dụng của người dùng, không bỏ scanner hay nới cổng RAM. Cần: khoảng 3,5 GB RAM trống (đóng bớt ứng dụng) rồi chạy lại mục 7.6.
- **Cổng RAG và mọi lệnh gọi provider trả phí**: đã hỏi chủ dự án một lần (~230 câu trả lời + ~230 lượt chấm, 1 câu của `f_series_check`); chưa có trả lời nên không chạy.
- Giọng nói thật (`CAMPUS247_ASR_NATIVE`), Postgres học liệu (`CAMPUS247_LEARNING_PG_TEST`), ClamAV (`scan_check.py`): chưa chạy lượt này (cần runtime/dịch vụ đang tắt).
- Tác dụng học tập, độ dùng được với người dùng thật: chưa đo.

## 6. Việc đã tạo trên máy

- Worktree `.claude/worktrees/audit-fseries` (nhánh `chore/audit-fseries-20261128`), `.venv`, `.tools` (uv), `node_modules`, junction `data/rag_v2_index` → chỉ mục của thư mục chính (chỉ đọc), `.ci-evidence/` (log).
- Thư mục chính (không đụng tệp được theo dõi): `infra/local/campus-run-20261128-01/`, `-02/` (trạng thái máy chủ mô hình, đã dừng), `infra/local/audit-fake-ledger-20261128/` (rỗng), log `infra/local/audit-launcher-20261128*.log`, `infra/local/campus-run-20261128-0*-models.log`, `.pytest-tmp/image-ocr-cer`, `.pytest-tmp/image-ocr-diag` (rỗng). Hồ sơ tạm `infra/profiles/audit_1worker.toml` đã xóa.
- Tiến trình: máy chủ mô hình 18081/18082 bật rồi đã dừng; `next start` 3999 đã dừng. Không bật cờ nào, không tạo dữ liệu trên runtime (runtime không khởi động được).

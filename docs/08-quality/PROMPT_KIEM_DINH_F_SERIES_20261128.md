# Prompt kiểm định lại đợt F-series (F0–F8, G-PG) — code và giao diện

Dán toàn bộ nội dung dưới đây vào một phiên mới mở tại thư mục repo.

---

Bạn là kỹ sư senior kiêm QA và security reviewer của repo Campus 24/7. Hãy kiểm định lại **mọi tính năng trong kế hoạch `docs/design-20261125/`** (F0–F8, gói nền G-PG) cùng các sửa đổi của lượt 27/11 (RAG, tính năng cốt lõi, giao diện), ở **cả code và giao diện**. Làm theo `AGENTS.md`, skill `senior-engineer`, `campus247` và memory. Làm đến cùng: mỗi gói con phải có một kết luận kèm bằng chứng của chính lượt này.

## 1. Điểm xuất phát (ghi ngày 28/11/2026, phải kiểm lại trước khi tin)

- `origin/main` = `b5fdee1`, đã gồm F-series (PR #54) và bản nâng phụ thuộc sau đó: vitest 4.1, vite 6.4, Node 22.23.5 (CI và cloud), FastAPI 0.165, SQLAlchemy 2.1, openai 3.58 (PR #56, #60).
- Thư mục repo chính đang ở nhánh cũ `feat/f-series-20261126` (đã xóa trên GitHub), có thay đổi dở **của chủ dự án**: khoảng 61 file `apps/web`, 2 file `docs/04-architecture`, 2 file `evals/results`, nhiều file untracked.
- Runtime 8015 lúc ghi không chạy. Các venv của runtime chưa được cài theo phụ thuộc mới của `main`.

## 2. Ranh giới bắt buộc

- `git status --short` trước mọi việc. Không đổi nhánh, reset, stash, clean ở thư mục chính. Không ghi đè hay commit lẫn thay đổi dở.
- Kiểm và sửa code trên **worktree riêng tạo từ `origin/main`**, nhánh `chore/audit-fseries-<ngày>`. Không `rm -rf infra/local` trong worktree (có file được theo dõi). Đặt `--out`/`--basetemp` bên trong repo.
- Giao diện chạy trên runtime 8015 từ thư mục chính, nên snapshot có thể chứa phần sửa dở. Với mỗi bằng chứng giao diện, ghi rõ commit, tên snapshot và có hay không có thay đổi dở. Lỗi nằm ở file đang sửa dở: chỉ commit phần của mình (xem memory `commit-own-hunk-in-dirty-file`) hoặc chỉ báo cáo.
- Trước khi dừng/khởi động tiến trình: đọc memory `runtime-8015-startup-gotchas`, kiểm tiến trình cha (phiên khác có thể đang dùng runtime). Giữ snapshot cũ để khôi phục.
- Gọi provider trả phí (cổng RAG, eval gia sư, `f_series_check` gửi một câu thật): hỏi chủ dự án **một lần, gộp, nêu số lượt dự kiến** trước khi chạy. Chưa được duyệt thì dùng fake và ghi "Chưa đo".
- Không đổi RAG (chỉ mục, model, ngưỡng, giới hạn 5 s, trần 28.000 byte) khi chưa hỏi. Không đổi tiêu chí, ngưỡng test hay kết quả mong đợi. Không nới xác thực, phân quyền, xác nhận hành động, kiểm nguồn. Không in bí mật hay mật khẩu tài khoản demo.
- Không chạy test `KNOWLEDGE_PLATFORM_LIVE_TESTS` vì chúng ghi vào database local đang dùng. Test Postgres học liệu chỉ tạo database tạm.
- Cờ đã bật để kiểm thì phải gỡ khi xong (`ff_overrides` rỗng). Dữ liệu thử tạo trên runtime phải liệt kê trong báo cáo.
- Push, PR, merge: chỉ khi được duyệt.

## 3. Cách chấm

Với **mỗi gói con** (F0.1 … F8.6, G-PG.1–3) và **mỗi tiêu chí trong mục "Tiêu chí xong" / "Nghiệm thu" của tài liệu thiết kế**, lần theo chuỗi: yêu cầu → code (`file:dòng`) → test (tên, kết quả chạy lượt này) → giao diện (bước thao tác, ảnh chụp) → kết luận:

`Đạt` · `Đạt một phần` · `Không đạt` · `Chưa làm` · `Chưa đo` (nêu đầu vào còn thiếu).

Không chấm dựa trên `PROGRESS.md` hay mô tả PR; đó chỉ là lời khai cần kiểm. Test xanh không chứng minh tiêu chí nếu test không đo đúng điều tiêu chí đòi: đọc test, tìm assert yếu, fake che mất đường thật, test bị skip. Khác thiết kế (tên route, phụ thuộc cờ, `?id=` thay `[id]`…) thì ghi là sai lệch có hay không có lý do.

## 4. Điểm nghi vấn đã thấy khi đọc tài liệu (kiểm trước)

1. `PROGRESS.md` có vẻ cũ so với commit: F1.7 ghi chưa có sửa thông báo đã gửi nhưng có `334ea28`; F3.8 ghi chưa báo người đã hỏi (F3.7) nhưng có `bfdfec3`; F4.4 ghi chưa có cảnh báo tăng gấp đôi nhưng `b0d1b00` nói đã có. Xác định trạng thái thật và sửa tài liệu.
2. F8 đòi 120 ảnh với ngưỡng CER từng nhóm; bằng chứng ghi lại chỉ là một ảnh 3 dòng.
3. F7 đòi BKT khớp 50 chuỗi tính tay, AUC ≥ 0,75 và ECE ≤ 0,05 trên 2.000 sinh viên mô phỏng; chưa thấy phép đo AUC/ECE trong test hay runner.
4. F5 đòi gold 50 câu mỗi thủ tục (nhận diện ≥ 95 %, điền sai ≤ 1 %, điền đủ ≥ 85 %); bằng chứng ghi lại chỉ là 9 test.
5. F1 đòi test RAG xác nhận thông báo hết hạn/thu hồi không còn được trích dẫn; F1.6 ghi chưa nối vào kho tri thức, F1.8 chưa làm. Kiểm cả cờ `announcements.knowledge_sync` và `announcements.chat_tool` có hứa điều chưa tồn tại không.
6. F2: luật chưa được cán bộ duyệt trên giao diện; gold do chính mô hình viết luật tạo, trong khi tiêu chí đòi người viết gold không thấy luật.
7. F3: mâu thuẫn bằng model (F3.6) và soạn thông báo từ thay đổi chưa làm; cờ `policy.impact_announcements`, `policy.impact_user_notices` phải khớp thực tế.
8. F0: tick `crawl` và `auto_publication` trong worker ingest không dừng theo cờ; `identity.oidc` bật được nhưng route vẫn bị chặn; chưa có kịch bản tắt `rooms`. Trang vận hành có nói đúng các giới hạn này không.
9. F5/F6: chưa có tool cho model, chưa nhắc `POLICY_CHANGE`/`TRACKED_ITEM`, chưa rõ có giao diện tùy chọn nhắc; thẻ thông báo trang chủ và xu hướng nắm vững 14 ngày chưa có.
10. G-PG.2/3 chưa làm. Kiểm F2/F3 thật sự không phụ thuộc đồ thị và không giao diện nào dẫn tới trang chết.
11. Cổng RAG dao động khoảng ±1 câu giữa các lần; chuỗi tiên quyết nhiều bậc và "K69CB" còn trượt.

## 5. Trọng tâm code theo gói

| Gói | Phải chứng minh (ngoài tiêu chí trong tài liệu) |
|---|---|
| F0 cờ | Mọi route `/v1` và trang đều thuộc một cờ; tắt từng cờ: API 404 `FEATURE_DISABLED`, mục điều hướng mất, job dừng, tool biến mất, dữ liệu còn; token xác nhận gắn người + nội dung + hết hạn + dùng một lần; ghi đè hết hạn ≤ 24 giờ; kho cờ lỗi thì hành vi an toàn |
| F1 thông báo | Đúng người nhận (đối chiếu truy vấn độc lập), không trùng/sót khi dừng giữa lô, IDOR trả 404, giảng viên chỉ gửi lớp mình, duyệt cấp hai không tự duyệt được, thống kê nhóm < 5 gộp, sửa/thu hồi qua xem trước → xác nhận, XSS trong nội dung |
| F2 luật | Ba trị không đoán, không `eval`, mọi hằng số nằm nguyên văn trong trích dẫn (`scripts/policy_rules_seed.py --check`), luật `STALE` khi nguồn đổi, đầu vào mô phỏng không lưu và không lên URL |
| F3 tác động | So khác và mâu thuẫn tất định trên fixture, chỉ quản trị gọi được, không lộ câu hỏi/danh tính, thông báo F3.7 chỉ tới chính chủ |
| F4 bằng chứng | Bật/tắt không đổi văn bản câu trả lời; biên nhận khớp nguồn đang phục vụ; người khác không đọc được biên nhận; mã lý do chỉ cho cán bộ; lỗi kho biên nhận không làm hỏng chat |
| F5 thủ tục | Không có đường tạo ticket thiếu preview + xác nhận của sinh viên; xác nhận lặp tạo đúng một phiếu; không điền giá trị không có trong câu; giới hạn 10 lần/ngày |
| F6 nhắc việc | ≤ 3 nhắc/ngày, giờ yên lặng, không trùng sau khởi động lại, hoãn/xong/tùy chọn được tôn trọng, tắt cờ không tắt nhắc thi sẵn có |
| F7 gia sư | Không lộ đáp án (thử đáp án ngắn, số dính đơn vị, "01"/1, không dấu), trích dẫn nguyên văn, giảng viên tắt theo lớp, trần chi phí, k ≥ 5 ở mọi API và CSV, migration 0033 trên database tạm |
| F8 nhập liệu | Ảnh/âm thanh không lưu; chữ không tự gửi; giới hạn kích thước, thời lượng, số lượt; sandbox OCR; ASR loopback có token, cổng RAM; đọc to chỉ giọng `localService` |
| Lượt 27/11 | Mỗi sửa RAG trong PROGRESS có test tái hiện và là sửa tổng quát, không vá theo từng câu; sửa quét ClamAV vẫn chặn file khi daemon lỗi |

Soát chung: quy tắc nghiệp vụ không nằm trong route/UI; lỗi API đúng mẫu và `no-store` cho dữ liệu cá nhân; hợp đồng OpenAPI khớp route; log không chứa dữ liệu cá nhân; tương thích phụ thuộc mới (SQLAlchemy, FastAPI, vitest).

## 6. Giao diện

Trang tối thiểu: `/admin` (ô cờ tính năng), `/admin/features`, `/announcements`, `/announcements/manage`, `/knowledge/policy-rules`, `/knowledge/policy-impact`, `/knowledge/quality`, `/policy/simulator`, `/services/procedures`, trang chủ (khối "Việc cần làm"), `/chat` (biên nhận, ngăn nguồn, thẻ điều kiện, thẻ thủ tục, ảnh, giọng nói, đọc to), `/learning` (gia sư, mức nắm vững, bản đồ lớp, khái niệm), và `/knowledge/policy-graph` khi cờ tắt.

Mỗi trang, đủ vai (sinh viên, giảng viên, cán bộ, quản trị tri thức, quản trị hệ thống), ở 1360×860 và 390×844:

- làm trọn luồng bằng trình duyệt thật, không chỉ mở trang;
- trạng thái đang tải, rỗng, lỗi (403, 404, 409, 429, 503), mất mạng; bấm đúp và tải lại giữa chừng;
- cờ tắt và cờ bật: không còn nút, liên kết hay thẻ dẫn tới thứ đang tắt;
- bàn phím, thứ tự focus, dialog (giữ focus, Esc, trả focus), tên truy cập, vùng chạm ≥ 24 px (mục tiêu 44 px), tương phản sáng/tối;
- tiếng Việt đúng dấu, không lộ khóa i18n hay mã lỗi thô, bản tiếng Anh nếu trang hỗ trợ, không tràn ngang, không vỡ bảng;
- console không lỗi, không request thất bại ngoài dự kiến;
- ảnh chụp lưu dưới `infra/local/qa-acceptance/`, tự xem lại từng ảnh, không chỉ tin script.

Micro thật, giọng đọc tiếng Việt và người dùng thật: không đo được thì ghi "Chưa đo".

## 7. Thứ tự và lệnh

1. Baseline: `git status`, đọc tài liệu và code, lập ma trận mục 3 (để trống kết quả).
2. Trên worktree `origin/main`: cài đúng lockfile; `python scripts/verify_dependencies.py`; `python evals/runners/run_full_regression.py --ci --out .ci-evidence/regression`; pytest theo **từng thư mục** `tests/{features,announcements,policy_rules,policy_impact,procedures,proactive,input_media,rag_v2,architecture,learning_entry}`, `tests/unit/learning_tutor`, `tests/test_runtime_routes.py` (chạy gộp cả `tests/` từng bị treo; phân biệt lỗi môi trường bằng cách chạy cùng lệnh ở commit gốc `6888822`).
3. Web: `pnpm --filter web exec tsc --noEmit`, `pnpm --filter web test`, `pnpm --filter web build`. Chạy lặp các test chập chờn dưới tải.
4. Opt-in: Postgres học liệu (`CAMPUS247_LEARNING_PG_TEST=1`, `PYTHONPATH=tests/learning_entry`, cluster cổng 55437); OCR (`CAMPUS247_INPUT_OCR_NATIVE=1`); giọng nói (`CAMPUS247_ASR_NATIVE=1`; máy chủ `scripts/serve_asr.py` cổng 18083 không do launcher quản lý).
5. Viết thêm phép đo còn thiếu cho các tiêu chí ở mục 4 (gold do máy sinh, đáp án kiểm bằng code, người sinh gold không đọc phần cài đặt đang chấm).
6. Runtime 8015: `node scripts/qa/web_acceptance.mjs`; `node scripts/qa/f_series_check.mjs --keep`; `node scripts/qa/ui_audit.mjs --fseries`; sau đó duyệt tay mục 6; gỡ cờ. `scripts/qa/scan_check.py` nếu ClamAV chạy.
7. Cổng RAG (`evals/runners/rag_regression_gate.py`) khi đã được duyệt chi phí; không tự cập nhật baseline.

## 8. Phát hiện và sửa

Mỗi phát hiện: mức (Nghiêm trọng/Cao/Trung bình/Thấp), bước tái hiện, nguyên nhân gốc, `file:dòng`. Sửa ngay nếu nhỏ, chắc chắn, có test tái hiện; mỗi nhóm một commit rồi chạy lại kiểm tra liên quan. Việc lớn, đổi sản phẩm, đổi RAG, đổi migration hay phụ thuộc: chỉ đề xuất.

## 9. Đầu ra

`docs/08-quality/F_SERIES_AUDIT_<ngày>.md` (tiếng Việt, ngắn):

1. Kết luận chung và 5 rủi ro lớn nhất.
2. Ma trận gói con × tiêu chí: kết luận, bằng chứng code, test, giao diện.
3. Phát hiện theo mức, trạng thái sửa (commit) hoặc lý do chưa sửa.
4. Sai lệch giữa tài liệu và code; cập nhật `PROGRESS.md` theo sự thật đã kiểm.
5. Chưa đo / bị chặn: bằng chứng chặn và đầu vào tối thiểu cần.
6. Việc đã tạo trên runtime (cờ, dữ liệu thử, tiến trình) và đã gỡ hay chưa.

Nói rõ bằng chứng là gì trong một câu (ví dụ: ca do mô hình viết, gold kiểm bằng code). Không báo "đạt" cho thứ chưa chạy trong lượt này, không dùng tổng số test đạt để che mục chưa xử lý.

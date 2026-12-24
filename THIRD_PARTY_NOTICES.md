# Thành phần bên thứ ba

Mã của dự án theo [LICENSE](LICENSE). Những phần dưới đây đi kèm trong kho hoặc trong bản web gửi tới trình duyệt và giữ giấy phép riêng.

| Thành phần | Ở đâu | Bản quyền | Giấy phép |
|---|---|---|---|
| Be Vietnam Pro 1.002 | `apps/web/public/fonts/BeVietnamPro-*.woff2` | 2021 The Be Vietnam Pro Project Authors | SIL OFL 1.1, toàn văn: [OFL.txt](apps/web/public/fonts/OFL.txt) |
| Inter 4.001 | `apps/web/public/fonts/inter-*.woff2` | 2016 The Inter Project Authors | SIL OFL 1.1, cùng tệp |

Tên, phiên bản và bản quyền phông chữ đọc từ chính tệp phông.

Các gói Python và npm được khóa trong `uv.lock` và `pnpm-lock.yaml`, cài từ nguồn gốc khi dựng và không chép vào kho. Danh sách đầy đủ và giấy phép:

```bash
python scripts/ci/dependency_report.py --sbom sbom.json   # CycloneDX, không cần mạng
python scripts/ci/dependency_report.py --licences         # đọc các gói Python đã cài
```

CI tạo lại SBOM ở mỗi lần chạy và dừng khi gặp giấy phép ràng buộc mã của dự án (GPL, AGPL, SSPL) chưa được chấp nhận trong `scripts/ci/accepted_dependencies.toml`.

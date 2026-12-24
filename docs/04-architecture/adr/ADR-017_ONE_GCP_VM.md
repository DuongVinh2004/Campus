---
document_id: "DOC-ADR-017"
version: "1.0.0"
status: "approved"
owner: "Architecture Lead"
last_updated: "2026-12-24"
decision_status: "accepted"
---

# ADR-017: Một máy ảo trên Google Cloud

Ghi lại quyết định đã thực hiện từ 30/11/2026. Thay [ADR-002](ADR-002_ECS_FARGATE_OVER_KUBERNETES.md), [ADR-012](ADR-012_SINGLE_REGION_MULTI_AZ_DR.md) và [ADR-014](ADR-014_AWS_CDK_TYPESCRIPT.md).

## Bối cảnh

Một người phát triển và vận hành. Người dùng là nhóm thử nghiệm, mục tiêu 100 người cùng lúc. Kho tri thức cần máy chủ mô hình nhúng và xếp hạng chạy cạnh API. Chi phí cố định phải thấp.

## Quyết định

- Một máy ảo ở Singapore chạy tất cả: Caddy, web, API (2 tiến trình), worker đọc tài liệu, cổng gọi mô hình, máy chủ mô hình, PostgreSQL, ClamAV. Mỗi phần là một dịch vụ systemd, sinh từ `infra/profiles/cloud.toml`.
- Máy, mạng, khóa và cảnh báo từ bên ngoài khai bằng Terraform (`infra/gcp`). Cài đặt và cập nhật bằng bộ công cụ trong `infra/cloud`.
- Chỉ mở cổng 443 ra ngoài; SSH đi qua IAP.

## Hệ quả

| Điều hứa được | Bằng gì |
|---|---|
| Mất tối đa 24 giờ dữ liệu | sao lưu mỗi ngày lúc 03:10, có thể kèm bản sao ngoài máy |
| Một dịch vụ chết thì tự chạy lại | systemd, và watchdog báo khi nó chết liên tục |
| Bản cập nhật hỏng thì tự lùi | `infra/cloud/deploy.py` |

- Máy hỏng thì cả hệ thống ngừng. Không có máy dự phòng và không có cam kết thời gian dựng lại: phần khôi phục dữ liệu được diễn tập hằng tháng, còn dựng lại trên một máy mới thì chưa đo.
- Mỗi lần cập nhật API ngừng khoảng nửa phút.
- `infra/cdk`, `infra/specs` và `docs/07-platform` mô tả phương án AWS chưa từng dựng, giữ làm tư liệu.

## Khi nào xem lại

Cần chạy liên tục khi mất một máy; quá 100 người cùng lúc mà tăng cỡ máy không đủ; hoặc trường tiếp nhận và có hạ tầng riêng.

# Tài liệu Smile Interview

Smile Interview phân tích CV so với mô tả công việc (JD), xác định kỹ năng cần bổ sung, tổ chức phỏng vấn thích ứng và hỗ trợ lập kế hoạch ôn tập.

Bộ tài liệu này mô tả mã nguồn hiện tại, được rà soát ngày **15/12/2026**.

| Tài liệu | Nội dung | Khi cần đọc |
| --- | --- | --- |
| [Cài đặt](setup.md) | Cấu hình môi trường, chạy bằng Docker, kiểm tra dịch vụ | Bắt đầu phát triển hoặc dựng máy mới |
| [Kiến trúc](architecture.md) | Các service, trách nhiệm lưu dữ liệu và luồng nghiệp vụ | Tìm nơi sửa tính năng |
| [Pipeline AI](ai-pipeline.md) | Matching, skill gap, phỏng vấn theo bằng chứng và artifact | Sửa hoặc đánh giá logic AI |
| [API](api.md) | API ứng dụng, hợp đồng phỏng vấn và API AI nội bộ | Tích hợp frontend/backend |
| [Vận hành và kiểm thử](operations.md) | Kiểm thử, xử lý lỗi, release, rollback và dữ liệu cần giữ | Xác minh thay đổi hoặc vận hành hệ thống |

Đọc lần đầu theo thứ tự **Cài đặt → Kiến trúc → Pipeline AI**. API và vận hành dùng để tra cứu khi làm việc.

## Nguồn đối chiếu

- Cách chạy local: [docker-compose.yml](../docker-compose.yml).
- Biến môi trường: [.env.example](../.env.example), [backend](../backend/.env.example), [AI](../ai-service/.env.example), [web](../web-app/.env.example).
- Database: [Flyway migrations](../backend/src/main/resources/db/migration).
- Release production: [hướng dẫn triển khai](../deploy/production/README.md) và [workflow](../.github/workflows/production.yml).

Khi đổi hành vi, cập nhật tài liệu tương ứng cùng thay đổi mã nguồn. Các báo cáo thử nghiệm theo ngày và đầu ra benchmark nên được giữ ở nơi lưu kết quả thử nghiệm, tránh làm bộ hướng dẫn sử dụng và bảo trì phình ra.

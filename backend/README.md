# Backend

## Database

Flyway initializes an empty PostgreSQL 17 database with
[`B19__consolidated_schema.sql`](src/main/resources/db/migration/B19__consolidated_schema.sql).
This baseline creates the 35 application tables and seeds the development ADMIN
account and the AI runtime configuration.

Databases with Flyway history continue from their recorded version using the
original scripts in [`legacy/`](src/main/resources/db/migration/legacy/).
Add future migrations alongside the baseline, starting at `V20__*.sql`.
Use a clean build after switching from an older revision to clear stale
migration resources from the build output.

CV and JD text is stored only in `raw_text`. Upload endpoints also accept the
legacy input names `parsed_content` and `extracted_text`, and store their values
in `raw_text`.

## Verification

With Java 21+ and an empty test PostgreSQL database, set
`SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, and
`SPRING_DATASOURCE_PASSWORD`, then run `./mvnw clean test` (`mvnw.cmd clean test` on Windows).
The tests run Flyway, validate Hibernate mappings, and check persistence and
foreign-key cleanup for the current pipeline. Use a separate test database:
Flyway creates its schema and development accounts during application startup.

## JWT signing key

Set `JWT_SECRET` in `backend/.env` for Docker Compose or in the process environment
when running Spring directly. Generate a separate key for each environment with
`openssl rand -base64 48`. Spring requires a signing key of at least 32 bytes at
startup. The test runtime generates its own key.

## Thông báo khi phân tích CV/JD hoàn tất

Chạy `node scripts/init-web-push.mjs` từ thư mục gốc để tạo một cặp khóa VAPID trong `backend/.env`. Docker Compose nạp các biến này vào backend. Khi triển khai, dùng cùng `WEB_PUSH_PUBLIC_KEY` và `WEB_PUSH_PRIVATE_KEY` trên các replica và qua các lần khởi động. Đặt `WEB_PUSH_SUBJECT` thành URI liên hệ của đơn vị vận hành, ví dụ `mailto:ops@example.org`. Chạy lại backend và web-app với bản build mới để áp dụng schema thông báo và phục vụ service worker. Khi chạy Spring ngoài Compose, truyền các biến qua môi trường của tiến trình.

Khi hệ thống nhận hồ sơ để phân tích, trang tự hỏi **Nhận thông báo khi phân tích xong?**. Chọn **Bật thông báo** để cấp quyền của trình duyệt. Chọn **Bỏ qua** để ẩn lời mời cho tài khoản này trên trình duyệt này. Người dùng vẫn có thể bật lại bằng nút **Báo cho tôi khi phân tích xong**. Một lần bật áp dụng cho các lượt phân tích tiếp theo của tài khoản trên trình duyệt đó. Nút này cũng cho phép tắt. Dùng HTTPS hoặc localhost để đăng ký service worker. Trên iPhone/iPad, dùng ứng dụng web đã thêm vào Màn hình chính nếu trình duyệt yêu cầu.

Backend ghi yêu cầu gửi thông báo trong transaction chốt kết quả. Payload được mã hóa và chỉ chứa ID của phiên và job. Bấm thông báo mở kết quả qua luồng xác thực. Worker gửi lại khi dịch vụ push tạm lỗi và xóa đăng ký khi nhà cung cấp trả 404/410.

# Backend

## Database

Flyway initializes an empty PostgreSQL 17 database with four migrations.

- [V1](src/main/resources/db/migration/V1__identity_documents_and_profiles.sql) creates accounts, documents, application profiles, CV/JD analysis, and rubrics. It seeds the development admin.
- [V2](src/main/resources/db/migration/V2__interviews_and_study_plans.sql) creates interviews, presets, evidence, and study plans.
- [V3](src/main/resources/db/migration/V3__analysis_jobs_and_operations.sql) creates analysis jobs, notifications, runtime configuration, audit logs, and relational payloads. It seeds the AI runtime configuration.
- [V4](src/main/resources/db/migration/V4__refresh_tokens.sql) creates DB-backed refresh tokens for rotation and per-session revocation.

Add future migrations starting at `V5__*.sql`. Use a clean build and an empty
database when switching to this migration history.

CV and JD text is stored only in `raw_text`. Upload endpoints also accept the
legacy input names `parsed_content` and `extracted_text`, and store their values
in `raw_text`.

## Verification

Registration requires email verification. Call `POST /api/auth/register-otp` with
`{"email":"user@example.com"}`, then `POST /api/auth/register` with `username`,
`email`, `password`, and the six-digit `otp`. The account is created only after
verification. OTPs expire after five minutes, allow five failed attempts, and can
be resent once per minute with a maximum of five requests per email per hour.
Sending again replaces the previous code. These defaults are configurable with
the `APP_REGISTRATION_*` variables in `.env.example`.

Registration uses the same `APP_MAIL_PROVIDER` and credentials as password reset.
`console` prints the code in backend logs for local development; use the existing
`resend`, `brevo`, or `smtp` configuration to deliver real email. Flyway applies
`V16__registration_otps.sql` automatically on backend startup.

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

Access JWT lifetime defaults to 1 hour (`JWT_ACCESS_EXPIRATION_MS=3600000`). Refresh
tokens are opaque 256-bit tokens stored as SHA-256 hashes in `refresh_tokens`, delivered
via an `HttpOnly` cookie (`smile_refresh_token`, default 30 days via
`JWT_REFRESH_EXPIRATION_MS=2592000000`), and rotated on `POST /api/auth/refresh`.
Set `JWT_REFRESH_COOKIE_SECURE=true` in HTTPS environments (and
`JWT_REFRESH_COOKIE_SAME_SITE=None` when frontend and backend use different sites).

## Thông báo khi phân tích CV/JD hoàn tất

Chạy `node scripts/init-web-push.mjs` từ thư mục gốc để tạo một cặp khóa VAPID trong `backend/.env`. Docker Compose nạp các biến này vào backend. Khi triển khai, dùng cùng `WEB_PUSH_PUBLIC_KEY` và `WEB_PUSH_PRIVATE_KEY` trên các replica và qua các lần khởi động. Đặt `WEB_PUSH_SUBJECT` thành URI liên hệ của đơn vị vận hành, ví dụ `mailto:ops@example.org`. Chạy lại backend và web-app với bản build mới để áp dụng schema thông báo và phục vụ service worker. Khi chạy Spring ngoài Compose, truyền các biến qua môi trường của tiến trình.

Khi hệ thống nhận hồ sơ để phân tích, trang tự hỏi **Nhận thông báo khi phân tích xong?**. Chọn **Bật thông báo** để cấp quyền của trình duyệt. Chọn **Bỏ qua** để ẩn lời mời cho tài khoản này trên trình duyệt này. Người dùng vẫn có thể bật lại bằng nút **Báo cho tôi khi phân tích xong**. Một lần bật áp dụng cho các lượt phân tích tiếp theo của tài khoản trên trình duyệt đó. Nút này cũng cho phép tắt. Dùng HTTPS hoặc localhost để đăng ký service worker. Trên iPhone/iPad, dùng ứng dụng web đã thêm vào Màn hình chính nếu trình duyệt yêu cầu.

Backend ghi yêu cầu gửi thông báo trong transaction chốt kết quả. Payload được mã hóa và chỉ chứa ID của phiên và job. Bấm thông báo mở kết quả qua luồng xác thực. Worker gửi lại khi dịch vụ push tạm lỗi và xóa đăng ký khi nhà cung cấp trả 404/410.

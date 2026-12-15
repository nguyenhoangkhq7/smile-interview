# Kiến trúc hệ thống

[Mục lục](README.md)

## Thành phần và trách nhiệm

| Thành phần | Công nghệ | Trách nhiệm chính |
| --- | --- | --- |
| `web-app/` | Next.js, React, TypeScript | Giao diện ứng viên/quản trị, trạng thái hiển thị, gọi API backend; một số request đi qua Next route proxy |
| `backend/` | Spring Boot, Java 21, Spring Security | Xác thực, phân quyền, hồ sơ ứng tuyển, hàng đợi phân tích, lưu phiên phỏng vấn, kế hoạch học tập và quản trị |
| `ai-service/` | FastAPI, DSPy, PyTorch, SBERT | Matching CV–JD, skill gap, lập blueprint, sinh câu hỏi và chấm bằng chứng |
| `code-runner/` | Python, công cụ chạy/biên dịch | Thực thi mã và kiểm tra bài coding; hỗ trợ `python`, `javascript`, `sql`, `java`, `cpp`, `go` |
| PostgreSQL | PostgreSQL 17, Flyway | Dữ liệu ứng dụng, kết quả phân tích, trạng thái phỏng vấn và job |
| Lưu file | Volume local hoặc S3 | File CV/JD và tài nguyên học tập theo cấu hình |

```mermaid
flowchart LR
    U[Trình duyệt] --> W[Web Next.js]
    U --> B[Backend Spring Boot]
    W --> B
    B --> DB[(PostgreSQL)]
    B --> F[Lưu file: local / S3]
    B --> A[AI FastAPI]
    A --> L[Nhà cung cấp LLM / STT / TTS]
    A --> M[SBERT + checkpoint GNN]
    A --> C[Code runner]
    A -->|Lấy cấu hình runtime| B
```

Backend là nơi quyết định quyền truy cập và lưu trạng thái nghiệp vụ. AI nhận input/snapshot, tính kết quả và trả snapshot/public projection; AI không sở hữu bản lưu bền vững của phiên. Frontend dùng public projection để hiển thị, không tự dựng rubric hoặc gửi snapshot thay backend.

## Luồng nghiệp vụ chính

1. Người dùng đăng ký qua OTP, đăng nhập và tạo hồ sơ nháp từ CV/JD. Văn bản nguồn được lưu ở `raw_text`; tài liệu có thể được tái sử dụng theo ID.
2. Backend tạo job phân tích. AI chạy Module 1 matching và Module 2 skill gap; backend lưu kết quả để người dùng mở lại và chuẩn bị phỏng vấn.
3. Người dùng kích hoạt hồ sơ đã phân tích. Backend tạo lần phỏng vấn đầu tiên, quản lý phiên bản phân tích và blueprint liên quan.
4. Khi bắt đầu phỏng vấn, AI lập/chọn mục tiêu và câu hỏi dựa trên JD, khoảng trống kỹ năng, mức năng lực mục tiêu và ngân sách phiên.
5. Mỗi câu trả lời được backend kiểm tra quyền và phiên bản trạng thái, gửi AI xử lý, sau đó lưu kết quả chuyển trạng thái. Bài coding được thực thi qua code runner.
6. Kết thúc hoặc hết thời gian, hệ thống lưu báo cáo theo tiêu chí. Người dùng có thể tạo lần luyện tập tiếp theo, xây dựng kế hoạch ôn tập và kiểm tra lại mục tiêu học tập.

Practice có thêm API tạo kế hoạch/hồ sơ riêng trong [PracticeProfileController](../backend/src/main/java/fit/iuh/modules/study/controller/PracticeProfileController.java). Chi tiết giao tiếp nằm trong [API](api.md).

## Ranh giới dữ liệu và bảo mật

- Access token là JWT. Refresh token được lưu dạng hash trong DB và luân chuyển qua cookie `HttpOnly`.
- Backend kiểm tra chủ sở hữu hồ sơ, tài liệu và phiên. API quản trị dùng quyền riêng.
- Giao tiếp AI nghiệp vụ dùng `X-Smile-Runtime-Token`, được suy ra từ khóa runtime dùng chung. Backend lưu cấu hình AI và cung cấp cấu hình đã mã hóa cho AI service.
- Báo cáo đang diễn ra được chiếu và che phản hồi chi tiết trước khi gửi ứng viên. Rubric và snapshot nội bộ tiếp tục do backend/AI xử lý.
- Schema DB được quản lý bằng [Flyway](../backend/src/main/resources/db/migration); Hibernate dùng `ddl-auto: validate`. Thêm migration mới khi đổi schema.

## Local và production

Root [Compose](../docker-compose.yml) dùng PostgreSQL local, publish web/backend/PostgreSQL và gọi code runner qua HTTP trên mạng nội bộ Docker.

Staging/production dùng [Compose staging](../deploy/docker-compose.staging.yml) và [override production](../deploy/production/compose.yml): Nginx nhận HTTPS, backend nối RDS, frontend phát hành trên Vercel. AI gọi controller sandbox qua Unix socket. Controller tạo container riêng cho tác vụ chạy mã, tắt mạng và áp giới hạn tài nguyên. Vì vậy kiểm tra sandbox local root Compose chưa thay thế được kiểm tra sandbox release.

## Tìm mã nguồn theo tính năng

| Cần sửa | Điểm bắt đầu |
| --- | --- |
| Giao diện ứng viên/quản trị | [web-app/src/app](../web-app/src/app), [components/features](../web-app/src/components/features) |
| Xác thực | [backend auth](../backend/src/main/java/fit/iuh/modules/auth) |
| Hồ sơ và dữ liệu CV/JD | [application](../backend/src/main/java/fit/iuh/modules/application), [session](../backend/src/main/java/fit/iuh/modules/session) |
| Phân tích bất đồng bộ | [backend skillgap](../backend/src/main/java/fit/iuh/modules/skillgap) |
| Điều phối phiên, lưu trạng thái | [backend evidence](../backend/src/main/java/fit/iuh/modules/evidence) |
| Logic matching / skill gap / phỏng vấn | [matching_cv](../ai-service/matching_cv/app), [skill_gap](../ai-service/skill_gap), [adaptive_questioning/evidence](../ai-service/adaptive_questioning/evidence) |
| Kế hoạch học tập | [backend study](../backend/src/main/java/fit/iuh/modules/study) |
| Sandbox chạy mã | [code-runner](../code-runner) |

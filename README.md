<p align="center">
  <img src="web-app/public/logo.png" width="96" alt="Logo Smile Interview">
</p>

<h1 align="center">Smile Interview</h1>

<p align="center">
  Luyện phỏng vấn theo CV và mô tả công việc, từ lần đối chiếu hồ sơ đầu tiên đến khi kiểm tra lại từng kỹ năng.
</p>

<p align="center">
  <a href="#chạy-nhanh-với-docker">Chạy nhanh</a> ·
  <a href="#thử-một-phiên-phỏng-vấn">Thử một phiên</a> ·
  <a href="docs/architecture.md">Kiến trúc</a> ·
  <a href="docs/api.md">API</a> ·
  <a href="docs/README.md">Tài liệu</a>
</p>

## Từ hồ sơ đến kế hoạch luyện tập

Smile Interview đối chiếu CV với mô tả công việc (JD), chọn câu hỏi theo yêu cầu của vị trí và dùng câu trả lời để đề xuất nội dung ôn tập.

Ví dụ, trong [bộ dữ liệu mẫu](tests/api/Smile-Interview.postman_collection.json), Alex ứng tuyển vị trí Backend Developer. CV mô tả kinh nghiệm viết REST API bằng Java và Spring Boot. JD còn yêu cầu dùng SQL để nối bảng và tổng hợp số liệu cho báo cáo vận hành.

| Giai đoạn | Ứng viên nhận được gì? |
| --- | --- |
| Đối chiếu CV và JD | Mức phù hợp của hồ sơ với vị trí và các đoạn văn bản làm căn cứ đối chiếu. |
| Xác định kỹ năng cần kiểm tra | SQL được đánh dấu **CV chưa thể hiện**. Alex có thể chọn kỹ năng này để phỏng vấn. |
| Phỏng vấn thích ứng | Hệ thống chọn câu hỏi tiếp theo dựa trên câu trả lời, tiêu chí còn thiếu và thời gian còn lại. Với bài lập trình, Alex có thể chạy thử mã trước khi nộp. |
| Xem kết quả và ôn tập | Báo cáo cho biết tiêu chí nào đã đạt, còn thiếu bằng chứng hoặc chưa được hỏi. Alex có thể ôn tập rồi kiểm tra lại mục tiêu SQL. |

**Điểm phù hợp CV–JD và kết quả phỏng vấn trả lời hai câu hỏi khác nhau.** Điểm phù hợp cho biết hồ sơ đáp ứng yêu cầu đến đâu. Kết quả phỏng vấn cho biết ứng viên đã chứng minh được gì qua câu trả lời. Alex vẫn có thể đạt tiêu chí SQL dù CV chưa đề cập đến kỹ năng này.

## Chạy nhanh với Docker

Cần Docker Engine hoặc Docker Desktop chạy Linux containers, Docker Compose v2 và kết nối Internet để tải mô hình và gọi dịch vụ AI. Các lệnh PowerShell dưới đây chạy từ thư mục gốc của dự án.

### 1. Chuẩn bị cấu hình

Tạo các tệp còn thiếu, giữ nguyên cấu hình đã có.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (-not (Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
if (-not (Test-Path ai-service/.env)) { Copy-Item ai-service/.env.example ai-service/.env }
```

| Tệp cần sửa | Cấu hình cho lần chạy đầu |
| --- | --- |
| [`.env`](.env.example) | Đổi `POSTGRES_PASSWORD`. Giữ `NEXT_PUBLIC_API_BASE_URL=http://localhost:8081` khi chạy trên máy cá nhân. |
| [`backend/.env`](backend/.env.example) | Đặt `JWT_SECRET` ngẫu nhiên ít nhất 32 byte và `ADMIN_BOOTSTRAP_PASSWORD` riêng ít nhất 12 ký tự cho cơ sở dữ liệu mới. Giữ `APP_MAIL_PROVIDER=console` để đọc OTP khi phát triển. |
| [`ai-service/.env`](ai-service/.env.example) | Điền `OPENROUTER_API_KEY` và kiểm tra tài khoản có quyền gọi các mô hình đã chọn. |

> [!IMPORTANT]
> Giữ khóa và mật khẩu trong các tệp `.env` cục bộ. Khi thử nghiệm, hãy dùng CV giả lập vì nội dung có thể được gửi đến nhà cung cấp AI và phát sinh chi phí theo lượt gọi.

### 2. Chọn cách tính điểm phù hợp

Chọn một trong hai cấu hình sau trong `ai-service/.env`. Hai chế độ dùng cách tính khác nhau, vì vậy cần giữ cùng chế độ khi so sánh kết quả.

- **Chạy thử khi chưa có trọng số GNN** — đặt `PRODUCT_MATCHING_SCORE_MODE=skill_gap_readiness` và giữ `GNN_REQUIRE_CHECKPOINT=false`. Hệ thống tính độ bao phủ có trọng số từ yêu cầu JD và bằng chứng trong CV.
- **Dùng GNN mặc định** — giữ `PRODUCT_MATCHING_SCORE_MODE=gnn`. Lấy tệp trọng số v5 từ nhóm dự án, đặt theo đường dẫn bên dưới và đối chiếu [SHA-256](deploy/gnn-v5.sha256). Tệp này được phân phối riêng.

```text
ai-service/matching_cv/data/checkpoints/paper_aligned_gnn/paper_aligned_hybrid_gnn_v5_dep_metric.pt
```

### 3. Tải mô hình và khởi động

Cả hai chế độ đều dùng SBERT. Tải trước mô hình vào bộ nhớ đệm của Docker để giảm thời gian chờ ở lần phân tích đầu tiên.

```powershell
docker compose config --quiet
docker compose build ai-service
docker compose run --rm --no-deps ai-service python -c "from matching_cv.app.core.config import settings; from matching_cv.app.core.model_loader import model_loader; model_loader.load_model(settings.STAGE3_MODEL_NAME, revision=settings.STAGE3_MODEL_REVISION)"
docker compose up -d --build --wait
docker compose ps
Invoke-RestMethod http://localhost:8081/actuator/health
```

Khi backend báo `UP`, mở [ứng dụng tại localhost:3000](http://localhost:3000). Nếu dịch vụ chưa sẵn sàng, xem `docker compose logs --tail 100 backend ai-service code-runner` và [hướng dẫn xử lý lỗi](docs/operations.md).

Để dừng hệ thống và giữ dữ liệu trong các volume, chạy `docker compose down`.

## Thử một phiên phỏng vấn

1. [Đăng ký](http://localhost:3000/register) và yêu cầu OTP. Với cấu hình `console`, chạy `docker compose logs --tail 50 backend` để xem mã vừa gửi, sau đó xác nhận và đăng nhập.
2. Mở [Tạo hồ sơ ứng tuyển](http://localhost:3000/interview/new). Tải CV dạng PDF, chọn **Dán văn bản**, nhập vị trí và nội dung JD rồi chọn **Tải lên CV & JD**.
3. Xem mức phù hợp và các kỹ năng cần kiểm tra. Chọn **Lưu hồ sơ ứng tuyển** → **Bắt đầu lượt 1**.
4. Chọn kỹ năng, thời lượng và số câu hỏi. Bắt đầu bằng phiên văn bản. Với bài lập trình, chạy thử mã rồi nộp câu trả lời. Mở lại phiên để kiểm tra lượt vừa lưu.
5. Kết thúc phiên và xem báo cáo. Trong mục **Ôn tập và bước tiếp theo**, chọn **Mở kế hoạch ôn tập**. Có thể xem lại báo cáo từ [Lịch sử phỏng vấn](http://localhost:3000/history).
6. Trong [kế hoạch ôn tập](http://localhost:3000/practice), chọn một tiêu chí cần cải thiện. Sau khi ôn xong, chọn **Đã ôn, sẵn sàng kiểm chứng** và thực hiện lượt kiểm tra lại.

Muốn chạy ví dụ Alex tự động? [Bài kiểm thử Playwright](tests/e2e/README.md) tạo PDF từ `sample_cv_text`, nhập `sample_jd_text`, chọn SQL và xác nhận câu trả lời đầu tiên được lưu sau khi mở lại phiên.

## Kiến trúc

```mermaid
flowchart LR
    User["Trình duyệt"] --> Web["Next.js"]
    User --> API["Spring Boot"]
    Web --> API
    API --> DB[("PostgreSQL")]
    API --> Files["Tệp cục bộ / S3"]
    API --> AI["FastAPI"]
    AI --> Models["SBERT / GNN"]
    AI --> Provider["Dịch vụ ngôn ngữ và giọng nói"]
    AI --> Runner["Môi trường chạy mã"]
```

| Thành phần | Trách nhiệm |
| --- | --- |
| [Web](web-app/) · Next.js, React, TypeScript | Giao diện ứng viên và quản trị, phòng phỏng vấn, trình soạn mã và báo cáo. |
| [Backend](backend/) · Spring Boot, Java 21 | Xác thực, phân quyền, điều phối tác vụ, lưu trạng thái phiên và kế hoạch học tập. |
| [AI](ai-service/) · FastAPI, Python 3.14, DSPy, PyTorch | [Đối chiếu hồ sơ](ai-service/matching_cv/app/), [phân tích kỹ năng](ai-service/skill_gap/) và [phỏng vấn theo bằng chứng](ai-service/adaptive_questioning/evidence/). |
| [Code runner](code-runner/) | Chạy và kiểm tra bài làm bằng Python, JavaScript, SQL, Java, C++ và Go. |
| [Dữ liệu](backend/src/main/resources/db/migration/) · PostgreSQL 17, Flyway | Lưu hồ sơ, kết quả phân tích, lịch sử phỏng vấn và tiến độ học tập. |

Trong [Docker Compose cục bộ](docker-compose.yml), web dùng cổng `3000`, backend dùng `8081` và PostgreSQL dùng `5432`. AI và code runner chỉ giao tiếp trong mạng Docker. Phỏng vấn giọng nói và avatar Simli cần [cấu hình bổ sung](docs/setup.md).

## Kiểm thử và triển khai

| Nhu cầu | Hướng dẫn |
| --- | --- |
| Chạy từng dịch vụ khi phát triển | [Cài đặt](docs/setup.md) · [Kiến trúc và vị trí mã nguồn](docs/architecture.md) |
| Tìm hiểu cách tính điểm và chọn câu hỏi | [Pipeline AI](docs/ai-pipeline.md) · [Hợp đồng API](docs/api.md) |
| Kiểm tra thay đổi mã nguồn | [Kiểm thử theo thành phần](docs/operations.md) · [Bộ dữ liệu kiểm thử phỏng vấn](tests/fixtures/interview/README.md) |
| Kiểm tra tích hợp và tải | [Postman](tests/api/Smile-Interview.postman_collection.json) · [Playwright](tests/e2e/README.md) · [JMeter](tests/performance/README.md) |
| Phát hành và khôi phục phiên bản | [Staging](deploy/README-staging-ec2.md) · [Production](deploy/production/README.md) · [GitHub Actions](.github/workflows/production.yml) |

Khi triển khai, dùng cấu hình dành cho môi trường đích. Production dùng cơ sở dữ liệu RDS, frontend trên Vercel và container riêng cho từng tác vụ chạy mã. Hãy kiểm tra lại luồng chạy mã trên môi trường triển khai vì cấu hình này khác với Docker Compose cục bộ.

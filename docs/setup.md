# Cài đặt và chạy local

[Mục lục](README.md)

## Yêu cầu

Đường chạy đầy đủ dùng **Docker Engine/Docker Desktop với Linux containers** và Docker Compose. Compose dựng PostgreSQL 17, backend Java 21, AI Python 3.14, code runner và web Next.js. Cần Internet để tải image, model SBERT và gọi nhà cung cấp AI.

Nếu chạy frontend bên ngoài Docker, dùng **Node.js >= 22.12.0** theo [package.json](../web-app/package.json). Nếu chạy backend bên ngoài Docker, dùng **JDK 21** và Maven Wrapper trong `backend/`.

Các lệnh PowerShell bên dưới chạy từ thư mục gốc repository, trừ khi có `Set-Location`.

## 1. Tạo cấu hình

Chỉ sao chép file mẫu khi file đích chưa tồn tại:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
if (-not (Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
if (-not (Test-Path ai-service/.env)) { Copy-Item ai-service/.env.example ai-service/.env }
```

Điền các giá trị sau trước khi khởi động:

| File | Biến cần kiểm tra |
| --- | --- |
| `.env` | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`; `NEXT_PUBLIC_API_BASE_URL=http://localhost:8081` |
| `backend/.env` | `JWT_SECRET`; `ADMIN_BOOTSTRAP_PASSWORD` mạnh cho database mới khi `APP_SECURITY_REQUIRE_HARDENED_ADMIN=true` |
| `ai-service/.env` | `OPENROUTER_API_KEY` hợp lệ và các model có quyền sử dụng |

`JWT_SECRET` cần ít nhất 32 byte. Có thể sinh giá trị bằng `openssl rand -base64 48`, sau đó điền vào cấu hình. Password bootstrap admin cần ít nhất 12 ký tự; dùng mật khẩu riêng cho môi trường của mình.

Root Compose tự đặt URL database và URL giữa các container. `SPRING_DATASOURCE_*` trong `backend/.env` chủ yếu cần điều chỉnh khi chạy Spring trực tiếp; khi dùng Compose, thông số PostgreSQL được lấy từ `.env` gốc. `APP_MAIL_PROVIDER=console` cho phép xem OTP đăng ký/đặt lại mật khẩu trong log backend khi phát triển local.

Các tích hợp có thể cấu hình sau: S3 cho lưu file trên cloud, VAPID cho web push, STT/TTS cho voice, `SIMLI_API_KEY` và `SIMLI_FACE_ID` cho avatar. Tên biến đầy đủ nằm trong các file mẫu; không đưa khóa thật vào tài liệu hoặc Git.

## 2. Chuẩn bị checkpoint và SBERT

Matching mặc định dùng `PRODUCT_MATCHING_SCORE_MODE=gnn`. Đặt checkpoint được cung cấp bởi nhóm tại:

```text
ai-service/matching_cv/data/checkpoints/paper_aligned_gnn/
  paper_aligned_hybrid_gnn_v5_dep_metric.pt
```

Có thể đặt `GNN_CHECKPOINT_DIR` trong `.env` gốc để mount một thư mục khác. Checksum release v5 nằm trong [deploy/gnn-v5.sha256](../deploy/gnn-v5.sha256); không dùng checkpoint của kiến trúc khác thay thế.

Tải trước SBERT vào volume cache để lần phân tích đầu không phải chờ tải model trong timeout của backend:

```powershell
docker compose build ai-service
docker compose run --rm --no-deps ai-service python -c "from matching_cv.app.core.config import settings; from matching_cv.app.core.model_loader import model_loader; model_loader.load_model(settings.STAGE3_MODEL_NAME, revision=settings.STAGE3_MODEL_REVISION)"
```

`HF_TOKEN` trong `ai-service/.env` là tùy chọn cho tải có xác thực. Thiếu checkpoint có thể cho phép AI khởi động ở chế độ chẩn đoán local; điều đó chưa bảo đảm có điểm matching. Production bắt buộc checkpoint. Chi tiết ở [pipeline AI](ai-pipeline.md).

## 3. Khởi động và kiểm tra

```powershell
docker compose up -d --build
docker compose ps
Invoke-RestMethod http://localhost:8081/actuator/health
docker compose exec ai-service python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
```

| Thành phần | Địa chỉ local |
| --- | --- |
| Web | `http://localhost:3000` |
| Backend | `http://localhost:8081` |
| PostgreSQL | `localhost:5432` |
| AI / code runner | Chỉ trong mạng Compose; root Compose không publish port 8000/8090 |

Backend chạy Flyway và xác thực schema Hibernate khi khởi động. Backend cũng tự cấp khóa runtime vào volume dùng chung với AI. Health endpoint chỉ xác nhận dịch vụ đang trả lời; để kiểm tra nghiệp vụ, đăng ký bằng OTP, tạo hồ sơ CV/JD, chạy phân tích và thử một lượt phỏng vấn.

## 4. Phát triển frontend riêng

Khởi động các dịch vụ phụ trợ, giữ port 3000 cho Next.js dev server. Nếu container `web-app` đang chạy, dừng nó trước:

```powershell
docker compose stop web-app
docker compose up -d --build postgres backend ai-service code-runner
if (-not (Test-Path web-app/.env.local)) { Copy-Item web-app/.env.example web-app/.env.local }
Set-Location web-app
npm ci
npm run dev
```

Đặt `NEXT_PUBLIC_API_BASE_URL=http://localhost:8081` trong `web-app/.env.local`. Nếu đổi biến này với web Docker, cần build lại vì đây là biến được nhúng lúc build.

## Chạy AI trực tiếp để phát triển

Từ `ai-service/`, cài dependencies trong virtualenv rồi chạy `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. `main.py` ở gốc AI là wrapper tương thích, không tự khởi chạy server.

API nghiệp vụ AI vẫn yêu cầu `X-Smile-Runtime-Token` hợp lệ và khóa runtime trùng với backend; cấu hình `AI_RUNTIME_BACKEND_URL=http://localhost:8081` nếu lấy AI runtime từ backend local. Chỉ bật `DEBUG=true` trong môi trường phát triển để có `/docs` và `/openapi.json`. Để chạy toàn bộ nghiệp vụ trên host, cần nối thêm backend tới AI local và cấu hình code runner; đường Compose ở trên đã nối sẵn các thành phần.

## Dừng dịch vụ

```powershell
docker compose down
```

Lệnh này giữ named volumes. `down -v` xóa cả dữ liệu PostgreSQL, file upload, cache và khóa runtime trong volumes, chỉ dùng khi chủ động muốn làm mới môi trường. Xem [vận hành](operations.md) khi gặp lỗi khởi động hoặc phân tích.

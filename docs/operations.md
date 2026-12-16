# Vận hành và kiểm thử

[Mục lục](README.md) · [Cài đặt](setup.md)

## Kiểm tra khi thay đổi mã

Chọn kiểm tra theo phần bị ảnh hưởng. Các lệnh dưới đây là hướng dẫn chạy, không phải bản ghi kết quả kiểm thử của một release.

### Frontend

Từ `web-app/`, với Node.js đúng phiên bản và dependencies đã cài:

```powershell
npm ci
npm run lint
npx tsc --noEmit
npm run build
```

Các bước này khớp [web-app CI](../.github/workflows/web-app-ci.yml). Khi thay luồng CV/JD/phỏng vấn, kiểm tra thêm trên giao diện; bài E2E hiện có ở [tests/e2e](../tests/e2e).

### Backend và database

Dùng **database test riêng** và đặt `SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME`, `SPRING_DATASOURCE_PASSWORD` trong môi trường tiến trình. Từ `backend/` chạy:

```powershell
.\mvnw.cmd test
```

Trên Linux dùng `./mvnw test`. Test tích hợp chạy Flyway và kiểm tra mapping/ràng buộc dữ liệu. Cấu hình CI tham khảo ở [backend-ci.yml](../.github/workflows/backend-ci.yml). Không trỏ kiểm thử vào database đang sử dụng.

### AI và code runner

Từ `ai-service/`, dùng virtualenv tương thích dependencies của dự án:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests_skill_gap tests_adaptive_questioning tests_voice -q
```

Kiểm tra matching riêng trong `matching_cv/tests/` và cài dependencies phát triển tương ứng khi cần. Khi sửa hợp đồng pipeline, ưu tiên thêm các bài hiện có `test_pipeline_serving_boundaries.py`, `test_pipeline_round2_contracts.py`, `test_pipeline_round3_contracts.py` trong `tests_skill_gap/` vào tập kiểm tra.

Code runner có bộ kiểm tra `code-runner/test_server.py`. Xác minh sáu ngôn ngữ và sandbox Docker thực tế bằng luồng trong [ai-deploy-ci.yml](../.github/workflows/ai-deploy-ci.yml); kiểm tra mock trên host chưa xác nhận được giới hạn tài nguyên/container.

AI image dùng `requirements-docker.lock` và cài dependencies có kiểm tra hash. Khi đổi dependency, cập nhật input/lock theo hướng dẫn ở đầu lockfile và build lại image. Benchmark/compile có gọi model thật cần credentials, có thể phát sinh chi phí và gửi dữ liệu thử nghiệm tới nhà cung cấp; tách chúng khỏi kiểm tra unit thông thường.

## Kiểm tra local nhanh

Từ thư mục gốc:

```powershell
docker compose ps
docker compose logs --tail 100 backend ai-service code-runner
Invoke-RestMethod http://localhost:8081/actuator/health
```

Sau health check, kiểm tra một lượt hoàn chỉnh: đăng nhập → tạo draft CV/JD → phân tích → kích hoạt hồ sơ → bắt đầu phiên → trả lời → dừng → mở lại báo cáo. Với thay đổi coding, thêm chạy thử mã; với voice, thêm ghi âm, phát tiếng và xác nhận chuyển lượt.

## Tra lỗi thường gặp

| Dấu hiệu | Kiểm tra và xử lý |
| --- | --- |
| Backend không khởi động | Log PostgreSQL/Flyway, `POSTGRES_PASSWORD`, `JWT_SECRET`, bootstrap admin và port 8081/5432; đối chiếu `.env` với file mẫu |
| Flyway validation lỗi | Kiểm tra schema/history trên đúng database; tạo migration bổ sung thay vì sửa migration đã áp dụng |
| AI health OK nhưng phân tích lỗi | Health chưa gọi LLM; kiểm tra credentials/model runtime, mạng ra ngoài, quota và `X-AI-Error-Code` |
| AI API trả 401 | Kiểm tra header runtime từ backend và file khóa dùng chung; endpoint AI không dùng access JWT của ứng viên |
| `AI_RUNTIME_CONFIG_UNAVAILABLE` | Kiểm tra backend, `AI_RUNTIME_BACKEND_URL`, khóa runtime và log lấy cấu hình; cache runtime có TTL/stale TTL |
| Điểm matching thiếu hoặc lỗi checkpoint | Kiểm tra file v5, checksum, mount chỉ đọc, cấu hình SBERT và `GNN_REQUIRE_CHECKPOINT`; không gán điểm giả |
| Phân tích đầu tiên quá lâu | Tải trước SBERT theo [cài đặt](setup.md); kiểm tra mạng tải model và timeout backend |
| Web gọi sai API/CORS | Kiểm tra URL truy cập được từ trình duyệt, origin backend cho phép và build lại web khi đổi `NEXT_PUBLIC_API_BASE_URL` |
| Job phân tích không xong | Đọc status qua API job, log backend và hàng đợi quản trị; phân biệt job đang chạy với `FAILED`/`SUCCEEDED` |
| Gửi câu trả lời bị xung đột | Đọc lại public state, đối chiếu `turn_id` và `state_version`; giữ request ID khi retry cùng thao tác |
| Coding không chạy | Kiểm tra health runner, công cụ ngôn ngữ, giới hạn job và đường kết nối HTTP local/Unix socket production |
| Voice/avatar lỗi nhưng text chạy | Kiểm tra cấu hình voice, quyền microphone, model STT/TTS và credentials Simli riêng |

## Release và rollback

Production được phát hành bằng [workflow production](../.github/workflows/production.yml). Hướng dẫn bootstrap hạ tầng, IAM, Parameter Store, HTTPS, ECR, Vercel và các bước diễn tập nằm trong [deploy/production/README.md](../deploy/production/README.md). Dùng tài liệu đó khi triển khai thực tế; hướng dẫn staging riêng ở [README-staging-ec2.md](../deploy/README-staging-ec2.md).

Luồng release hiện tại:

1. Kiểm tra cùng Git SHA, build/quét image và lưu image theo digest.
2. Chuẩn bị artifact, checkpoint và frontend; cập nhật EC2 qua SSM.
3. Kiểm tra backend/API, GNN và sandbox sáu ngôn ngữ trước khi chuyển frontend.
4. Khi cần rollback, chạy workflow trên `main` với `rollback_sha` đủ 40 ký tự của release đã thành công.

Rollback ứng dụng giữ dữ liệu DB và volumes. Migration cần tương thích với phiên bản backend trong cửa sổ rollback; rollback image không tự đảo ngược schema DB.

## Dữ liệu phải giữ

| Dữ liệu | Nơi lưu / yêu cầu |
| --- | --- |
| Dữ liệu ứng dụng | Volume `postgres_data` local hoặc RDS production; có backup và thử restore |
| File upload | Volume `backend_uploads` hoặc S3 theo cấu hình; giữ cùng bản ghi tham chiếu trong DB |
| Khóa runtime | Volume `ai_runtime_key`; backend và AI phải đọc cùng khóa 32 byte; sao lưu/phục hồi cùng DB vì khóa dùng giải mã credentials đã lưu |
| Model | Checkpoint GNN theo checksum và cache SBERT; giữ artifact tương ứng release |
| Artifact release | Git SHA, image digest, bundle S3, deployment Vercel và state release để rollback |

Không dùng `docker compose down -v` khi cần giữ dữ liệu. Với backup PostgreSQL/S3 và diễn tập restore, đọc script [backup-postgres-s3.sh](../scripts/backup-postgres-s3.sh), [restore-postgres-drill.sh](../scripts/restore-postgres-drill.sh) cùng hướng dẫn staging trước khi chạy. Xác minh khôi phục trên database riêng trước khi áp dụng vào môi trường đang phục vụ người dùng.

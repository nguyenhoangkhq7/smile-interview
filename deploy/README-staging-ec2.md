# Triển khai Smile Interview trên Vercel, EC2 và RDS PostgreSQL

Để triển khai tự động từ `main`, xem [runbook CD production](production/README.md).

Vercel phục vụ `web-app`. EC2 chạy Nginx, backend và AI service. Backend kết nối RDS PostgreSQL 17 trong cùng VPC, qua TLS có xác minh chứng chỉ và hostname.

## 1. Khởi tạo máy chủ EC2 (`t3a.large` hoặc `t3.large`: 2 vCPU, 8 GB RAM, 40 GB EBS gp3)

### Tạo Swap 4 GB phòng vệ OOM
```bash
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-smile-swap.conf
sudo sysctl --system
```

### Mạng và Security Group

- Cho phép `80/tcp` và `443/tcp` vào EC2 cho Nginx. Giới hạn `22/tcp` ở IP quản trị hoặc dùng AWS Systems Manager Session Manager.
- Tạo RDS ở cùng VPC, chọn **Public access = No** và cho Security Group của EC2 truy cập cổng `5432` trên Security Group của RDS. Backend `8081` và AI `8000` dùng mạng Docker. [Hướng dẫn Security Group của RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Overview.RDSSecurityGroups.html)

## 2. Cấu hình và khởi chạy trên EC2

1. Trỏ DNS của API tới EC2, thay `api-staging.example.com` trong [staging.conf](nginx/staging.conf) bằng domain thật và cấp chứng chỉ TLS cho Nginx tại `/etc/letsencrypt/live/<domain>/`.
2. Tạo database trên RDS và cấp quyền cho role của ứng dụng kết nối, tạo và cập nhật các đối tượng trong schema ứng dụng để chạy Flyway. Nếu có dữ liệu từ PostgreSQL tự host, dừng ghi vào DB cũ trong lúc chuyển dữ liệu, tạo bản `pg_dump -Fc` và dùng `pg_restore --no-owner --no-acl --exit-on-error` vào DB RDS trống bằng role của ứng dụng. Giữ volume cũ đến khi xác nhận bảng, dữ liệu và lịch sử Flyway trên RDS.
3. Tạo `.env`, `backend/.env` và `ai-service/.env` từ file mẫu tương ứng.
   - Trong `.env` gốc, đặt `RDS_ENDPOINT` thành hostname RDS, `RDS_DB_NAME` thành tên database và `APP_CORS_ALLOWED_ORIGINS` thành origin HTTPS của frontend trên Vercel.
   - Trong `backend/.env`, đặt `SPRING_DATASOURCE_USERNAME` và `SPRING_DATASOURCE_PASSWORD` của role RDS, cùng `JWT_SECRET` hợp lệ. Với database mới, đặt `ADMIN_BOOTSTRAP_PASSWORD` để đổi mật khẩu admin mặc định. Compose dựng URL JDBC từ `RDS_ENDPOINT` và `RDS_DB_NAME` với `sslmode=verify-full`.
   - Trong `ai-service/.env`, đặt `OPENROUTER_API_KEY` và cấu hình riêng của dịch vụ AI.
4. Tải CA bundle từ AWS trên EC2. Chạy từ thư mục gốc repository. Nếu lưu ở vị trí khác, đặt `RDS_CA_BUNDLE` trong `.env` gốc thành đường dẫn tuyệt đối.

   ```bash
   mkdir -p deploy/certs
   curl --fail --location --output deploy/certs/rds-global-bundle.pem \
     https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
   chmod 644 deploy/certs/rds-global-bundle.pem
   ```

   [Chứng chỉ RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html) · [TLS với RDS PostgreSQL](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html)

5. Lấy checkpoint `semantic-importance-dependency-gnn-v4` do team huấn luyện, đặt file `paper_aligned_hybrid_gnn_v4_semantic_importance.pt` vào `ai-service/matching_cv/data/checkpoints/paper_aligned_gnn/` và cấp quyền đọc cho container. Nếu dùng thư mục khác, đặt `GNN_CHECKPOINT_DIR` trong `.env` gốc thành đường dẫn tuyệt đối và thay `checkpoint_dir` bên dưới bằng đường dẫn đó. Kiểm tra file bằng [checksum của checkpoint](gnn-v4.sha256) từ thư mục gốc repository.

   ```bash
   repo_dir="$PWD"
   checkpoint_dir="$repo_dir/ai-service/matching_cv/data/checkpoints/paper_aligned_gnn"
   (cd "$checkpoint_dir" && sha256sum --check "$repo_dir/deploy/gnn-v4.sha256")
   ```

   Compose mount thư mục ở chế độ chỉ đọc. AI kiểm tra và nạp trọng số lúc khởi động. Với staging chỉ dùng chế độ chẩn đoán, tạo thư mục mount và đặt `GNN_REQUIRE_CHECKPOINT=false` trong `.env` gốc.
6. Kiểm tra Compose, tải trước trọng số SBERT vào volume `sbert_cache` và khởi chạy. Chạy từ thư mục gốc repository. Backend chạy Flyway và chỉ báo healthy khi truy vấn được database.
   ```bash
   docker compose --env-file .env -f deploy/docker-compose.staging.yml config --quiet
   docker build --target compiled -t smile-code-runner-job:staging code-runner
   docker compose --env-file .env -f deploy/docker-compose.staging.yml build
   docker compose --env-file .env -f deploy/docker-compose.staging.yml run --rm --no-deps ai-service \
     python -c "from matching_cv.app.core.config import settings; from matching_cv.app.core.model_loader import model_loader; model_loader.load_model(settings.STAGE3_MODEL_NAME, revision=settings.STAGE3_MODEL_REVISION)"
   docker compose --env-file .env -f deploy/docker-compose.staging.yml up -d --wait
   curl --fail https://api-staging.example.com/actuator/health
   ```

## 3. Triển khai frontend trên Vercel

Chọn Root Directory là `web-app`. Trong môi trường Preview hoặc Production tương ứng, đặt `NEXT_PUBLIC_API_BASE_URL` thành URL HTTPS của API qua Nginx rồi deploy lại. Đặt `APP_CORS_ALLOWED_ORIGINS` trên EC2 thành đúng origin của frontend. Một domain cố định cho staging giúp origin ổn định qua các lần deploy. [Biến môi trường trên Vercel](https://vercel.com/docs/environment-variables)

## 4. Backup và diễn tập khôi phục

Bật automated backups cho RDS với thời hạn lưu phù hợp. Khi diễn tập point-in-time recovery, khôi phục sang một RDS instance riêng và kiểm tra bảng, dữ liệu cùng kết nối backend trước khi dùng endpoint khôi phục. [Hướng dẫn khôi phục RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PIT.html)

Nếu team cần thêm bản dump logic trên S3, chạy script từ EC2 có PostgreSQL client 17, AWS CLI và quyền ghi vào bucket. Chuẩn bị `.pgpass` cho role backup với quyền file `0600` và truyền cùng CA bundle đã dùng cho backend. Nếu đã có cron backup PostgreSQL cũ, cập nhật nó sau khi xác minh luồng RDS.

```bash
RDS_ENDPOINT='your-db-instance.region.rds.amazonaws.com' \
RDS_DB_NAME=interview_practice_db RDS_CA_BUNDLE="$PWD/deploy/certs/rds-global-bundle.pem" \
PGUSER=smile_app PGPASSFILE="$HOME/.pgpass" BACKUP_S3_BUCKET='your-backup-bucket' \
  bash scripts/backup-postgres-s3.sh

bash scripts/restore-postgres-drill.sh 's3://your-backup-bucket/backups/postgres/file.dump'
```

Để dùng script với PostgreSQL tự host, truyền `COMPOSE_FILE` trỏ đến cấu hình có service `postgres` cùng tên DB và role nguồn. [Tài liệu `pg_dump`](https://www.postgresql.org/docs/17/app-pgdump.html)

## 5. Kiểm thử 2 tài khoản & đo baseline hiệu năng

```bash
# 1) Kiểm thử phân quyền 2 tài khoản (User A vs User B)
python scripts/staging-baseline-check.py --mode authz \
  --base-url https://api-staging.example.com \
  --email-a usera@example.com --pass-a '<passA>' \
  --email-b userb@example.com --pass-b '<passB>'

# 2) Mở 1 terminal trên EC2 ghi RAM/CPU mỗi 2 giây:
while true; do date -u +%T; docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}"; sleep 2; done | tee baseline-docker-stats.log

# 3) Chạy đồng thời phân tích CV/JD + đo độ trễ endpoint Voice (hoặc mở 1 phiên Voice thật song song):
python scripts/staging-baseline-check.py --mode benchmark \
  --base-url https://api-staging.example.com \
  --email-a usera@example.com --pass-a '<passA>' \
  --voice-session-id <active-voice-session-id> \
  --cv-file path/to/sample-cv.pdf --jd-file path/to/sample-jd.pdf \
  --analysis-concurrency 2
```

## 6. Thử sandbox đa ngôn ngữ trên máy phát triển

Từ thư mục gốc, khởi chạy cấu hình thử nghiệm với 1 vCPU, 1 GiB RAM và một tác vụ thực thi tại một thời điểm. Runner và máy phát tải chỉ kết nối qua mạng Docker nội bộ.

```bash
docker compose -p smile-local-sandbox -f deploy/docker-compose.local-sandbox.yml up -d --build --wait code-runner
docker compose -p smile-local-sandbox -f deploy/docker-compose.local-sandbox.yml run --rm sandbox-benchmark --scenario preview --users 200 --arrival-window 0
docker compose -p smile-local-sandbox -f deploy/docker-compose.local-sandbox.yml run --rm sandbox-benchmark --scenario preview --users 200 --arrival-window 10
docker compose -p smile-local-sandbox -f deploy/docker-compose.local-sandbox.yml run --rm sandbox-benchmark --scenario submit --users 200 --arrival-window 10
docker compose -p smile-local-sandbox -f deploy/docker-compose.local-sandbox.yml run --rm sandbox-benchmark --scenario reuse --users 200 --arrival-window 10
```

Kịch bản `preview` dùng 200 phiên giả lập độc lập. Phân biệt số lượt hoàn tất, bị từ chối vì hàng đợi đầy và hết hạn chờ. Kịch bản `submit` mô phỏng hàng chờ bài nộp và giới hạn gửi đồng thời của bốn worker chấm hiện có. Các chương trình mẫu dùng Jackson, nlohmann/json và google/uuid. Hai kịch bản đo runner, hàng đợi thực thi và chính sách nhận lượt chạy thử bằng dữ liệu giả lập. Cần một bài kiểm thử bổ sung qua Spring Boot, PostgreSQL và AI Service để đo sức chứa toàn bộ luồng phỏng vấn.

Hàng đợi Chạy thử cục bộ giữ tối đa 48 lượt đang chờ. Mỗi lượt có tối đa 55 giây để bắt đầu chạy. Nộp bài và kiểm tra lời giải mẫu có chỗ chờ riêng và được ưu tiên khi runner chọn tác vụ tiếp theo. Có thể tái lập cấu hình đo trước bằng cách đặt `LOCAL_SANDBOX_CPUS=0.5` và `LOCAL_SANDBOX_ASYNC_PREVIEWS=24` trước khi khởi chạy runner và máy phát tải.

Để thử hai worker trên Docker Desktop với mã giả lập, dùng cấu hình sau trong PowerShell. Hai worker dùng chung hàng đợi ưu tiên và bộ nhớ đệm biên dịch. Mỗi worker xử lý một tác vụ trong container runner.

```powershell
$env:LOCAL_SANDBOX_EXECUTION_WORKERS = '2'
$env:LOCAL_SANDBOX_CPUS = '2.0'
$env:LOCAL_SANDBOX_ASYNC_PREVIEWS = '88'
$env:LOCAL_SANDBOX_PIDS_LIMIT = '96'
docker compose -p smile-local-sandbox -f deploy/docker-compose.local-sandbox.yml up -d --build --wait code-runner
docker compose -p smile-local-sandbox -f deploy/docker-compose.local-sandbox.yml run --rm --no-deps sandbox-benchmark --scenario preview --users 200 --arrival-window 0
```

Kịch bản `reuse` có tối đa bốn phiên giả lập hoạt động cùng lúc. Mỗi phiên chạy thử hai ca mẫu rồi nộp đúng mã đó cho cùng phiên và lượt. Bài kiểm thử yêu cầu cả năm ca khi nộp đạt và xác nhận runner lấy bản biên dịch từ bộ nhớ đệm. Bản biên dịch có hiệu lực tối đa 5 phút với tổng bộ nhớ đệm giới hạn 64 MiB. Mỗi tác vụ vẫn nhận bản sao trong thư mục tạm riêng. Image biên dịch sẵn bộ header C++ cho mã có thứ tự include tương thích và dùng cấu hình JVM khởi động nhanh cho Java.

Để bật ba ngôn ngữ mới trong ứng dụng phát triển đầy đủ, ghép overlay vào Compose gốc.

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.compiled-sandbox.yml up -d --build code-runner ai-service backend web-app
```

Đề Java, C++ và Go dùng `stdin` và `stdout`, với thư viện đóng gói trong image. Thử nghiệm cục bộ chạy ba runtime trong container runner sẵn có, dùng tiến trình con và thư mục tạm riêng mỗi lượt. Cấu hình này dành cho dữ liệu thử nghiệm cục bộ. Trước khi mở cho ứng viên thật, cần kiểm chứng ranh giới cô lập từng tác vụ và giới hạn tài nguyên trên host triển khai.

### Thử cô lập từng lượt trên Docker Desktop

Mở PowerShell tại thư mục gốc, bật Docker Desktop ở chế độ Linux containers và dùng môi trường Python đã cài `code-runner/requirements.txt`.

```powershell
.\scripts\start-local-isolated-sandbox.ps1 -Python .\.venv\Scripts\python.exe
.\.venv\Scripts\python.exe scripts/check-local-isolated-sandbox.py
```

Runner Windows lắng nghe tại `http://127.0.0.1:18090`. AI Service chạy trực tiếp trên cùng máy dùng `CODE_RUNNER_URL=http://127.0.0.1:18090` và `CODE_RUNNER_COMPILED=true`. Compose staging dùng controller Linux và image tác vụ `smile-code-runner-job:staging`. AI Service gọi controller qua Unix socket trong volume chỉ đọc. Kiểm tra sau khi khởi động Compose staging bằng lệnh sau.

```bash
docker compose --env-file .env -f deploy/docker-compose.staging.yml exec -T ai-service \
  python - --socket /run/smile-sandbox/runner.sock < scripts/check-local-isolated-sandbox.py
```

Hai worker lấy tác vụ từ hàng đợi ưu tiên Nộp bài. Mỗi lượt tạo một container Docker với mạng `none`, phân vùng tiến trình riêng, filesystem gốc chỉ đọc và thư mục tạm riêng trong RAM. Container không được gắn Docker socket hay thư mục host. Tiến trình biên dịch và tiến trình chạy mã dùng tài khoản không đặc quyền. Mỗi lượt có tối đa 1 vCPU, 512 MiB RAM, 64 tiến trình hoặc luồng và 16 MiB mỗi tệp. Bộ đếm 55 giây thực thi bắt đầu khi tiến trình điều phối trong container khởi động. Runner tự dọn container sau mỗi lượt. Cache biên dịch do runner quản lý và được sao chép vào lượt mới khi cùng phiên, cùng câu hỏi và cùng mã.

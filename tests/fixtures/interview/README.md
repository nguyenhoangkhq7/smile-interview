# Kiểm thử Depth và Difficulty

Bộ dữ liệu tổng hợp [depth_difficulty.json](depth_difficulty.json) được dùng chung bởi Python và Java. Chạy từ một bản checkout có cả thư mục `tests`, `ai-service` và `backend`. Kiểm thử logic dùng dữ liệu giả lập. Kiểm thử lưu trữ cần PostgreSQL riêng cho test.

## PR 0 — Mốc so sánh

Mã gốc `f0f9665f` có 792 test Python đạt và 3 test bỏ qua trong hai bộ Adaptive Questioning và Skill Gap. Riêng `CompetencyProjectionTest` có 23 test đạt. Dùng Python 3.14, thư viện của AI service, Java 25 với cấu hình biên dịch của dự án và Maven Wrapper. Đây là số liệu kiểm thử logic, chưa đo độ khó của câu sinh từ mô hình thật.

- `legacy_snapshot` là phiên V2 đã đóng, có một tiêu chí Java ở L3. Không điền độ khó giả định vào dữ liệu lịch sử.
- `cases[].legacy_at` là kết quả dự kiến khi phát lại một câu trả lời đúng ở độ sâu đã cho qua logic cũ. D nằm ở dữ liệu kiểm thử bên ngoài phiên. L3-D4 và L3-D5 đều làm tiêu chí L3 đạt theo logic này. Python phát lại judgment, Java kiểm tra phép tổng hợp từ lịch sử.
- `cases[].role` là kết quả kiểm tra biến thể mới so với `target`. L3-D4 chỉ dùng cho chẩn đoán. L4-D4 thay đổi hai trục ngược hướng nên bị từ chối. Trường này chưa điều khiển chấm điểm production.
- `levels` và `jd` kiểm tra thay đổi chức danh khi giữ nguyên kỹ năng, nhiệm vụ cụ thể hoặc phạm vi cơ bản.

## PR 1 — Hợp đồng dùng thử

Trong `adaptive_questioning.evidence`, gọi `seniority.resolve_seniority` một lần cho hồ sơ. Truyền cấp đã giải quyết cho hai hàm độc lập.

- `depth_policy.resolve_depth` nhận yêu cầu đã qua `requirements_for`. Nếu planner đã xác minh minimum cho nhiệm vụ, truyền vào `task_depth`. Khi JD thiếu hành vi và chưa có cấp, dùng `InterviewPolicy.fallback_depth`.
- `difficulty.resolve_difficulty` nhận một mệnh đề JD đã tách phạm vi và các `DifficultyLimit` đã xác minh nếu có. Quy tắc tự động chỉ nhận một số mẫu giới hạn rõ. Với tín hiệu mâu thuẫn hoặc cấp chưa hỗ trợ, giữ UNKNOWN và tạm dùng D3 trong phạm vi JD.
- `calibration.read_blueprint` và `calibration.read_snapshot` nhận dictionary sau khi giải mã JSON. Bản mới có `calibration_version` bằng `v1` và quyết định `seniority`. Phiên tiếp tục dùng `schema_version` bằng 2. Không dùng bộ đọc cũ để tải dữ liệu đã hiệu chỉnh.

## PR 2 và 3 — Hồ sơ, blueprint và rubric

[calibrated_v1.json](calibrated_v1.json) mô tả chuẩn Java L3-D5 và một biến thể chẩn đoán. Python kiểm tra hợp đồng, Java kiểm tra đọc ghi đủ trường, khóa revision, recheck và rollback trên PostgreSQL. Test AI dùng provider giả lập để kiểm tra soạn, duyệt và sửa rubric theo từng mục tiêu. Cờ và giới hạn của phiên bản thử nghiệm được mô tả trong [kế hoạch triển khai](../../../docs/depth-difficulty-implementation-plan.md).

## PR 4–5

[calibrated_evidence.json](calibrated_evidence.json) có 12 ca dùng chung cho Python và Java. Hai phía đối chiếu kết luận với cùng đáp án kỳ vọng, bao gồm lượt chẩn đoán L3-D4 khi mục tiêu là L3-D5, bằng chứng có hỗ trợ và lượt mở rộng. Test Python còn kiểm tra generator, reviewer và judge bằng dữ liệu giả lập. Test PostgreSQL xác minh lưu và đọc lại cặp L/D thực tế cùng vai trò bằng chứng.

## PR 6–7

Các ca trong `test_calibrated_routing.py` kiểm tra nguyên nhân, hai ngân sách chẩn đoán, ưu tiên mở rộng, khôi phục, prewarm, practice, recheck và benchmark. `AdminInterviewAuditExportTest` kiểm tra CSV, JSONL và Excel. Chạy kiểm thử web từ thư mục `web-app`. Với kiểm thử trình duyệt, khởi động bản build bằng `npm run start -- -H 127.0.0.1 -p 3217` rồi chạy `node scripts/calibrated-result-smoke.mjs` trong cửa sổ khác. Script giả lập API, kiểm tra hiển thị 375 px và 1.280 px.

## Chạy lại các ca kiểm thử liên quan

```powershell
Push-Location ai-service
python -m pytest -q tests_adaptive_questioning tests_skill_gap
Pop-Location
Push-Location backend
.\mvnw.cmd "-Dtest=CompetencyProjectionTest,ApplicationProfileServiceTest,EvidenceServiceTest,EvidenceStoreTest" test
# Chỉ chạy khi SPRING_DATASOURCE_* đã trỏ tới PostgreSQL riêng cho kiểm thử.
.\mvnw.cmd "-Dtest=ApplicationProfilePersistenceTest,EvidencePersistenceTest,AdminInterviewAuditExportTest" test
Pop-Location
Push-Location web-app
node --test "scripts/*.test.mjs"
npm run lint
npm run build
Pop-Location
```

# API tuyển dụng HR

Tất cả hồ sơ CV/JD hiện có và hồ sơ mới được tự động nạp vào hàng đợi HR, kể cả bản nháp và hồ sơ tự luyện. Phạm vi dữ liệu gồm CV, JD, tiến độ phân tích, kết quả so khớp đã lưu và lần đánh giá phỏng vấn hoàn tất gần nhất. Hồ sơ đã xóa hoặc đang trong thùng rác được ẩn. Cài đặt hiện tại dùng một nhóm HR chung.

| Thao tác | Đường dẫn | Quyền và kết quả |
|---|---|---|
| GET, PUT | /api/v1/application-profiles/{id}/hr-submission | Tương thích với ứng dụng cũ. Chủ hồ sơ xem trạng thái nạp tự động; yêu cầu `{"shared":false}` trả 409 |
| GET | /api/v1/hr/cases?filter=OPEN&page=0 | HR; danh sách phân trang, bộ lọc ALL / OPEN / DECIDED |
| GET | /api/v1/hr/reviewers | HR; tài khoản HR đang hoạt động |
| GET | /api/v1/hr/cases/{id} | HR; hồ sơ, dữ liệu nguồn, tiến độ, bằng chứng và điểm |
| GET | /api/v1/hr/cases/{id}/ai-runs?kind=ANALYSIS&page=0 | HR; lịch sử theo hồ sơ, `kind` là `ANALYSIS` hoặc `INTERVIEW`, 10 lượt mỗi trang, mới nhất trước |
| GET | /api/v1/hr/cases/{id}/ai-runs/{runId}?kind=ANALYSIS | HR; kết quả đã lưu của một lượt, trả 404 nếu lượt không thuộc hồ sơ đang truy cập |
| PUT | /api/v1/hr/cases/{id}/findings | HR; skillId và finding SUFFICIENT / VERIFY / REANALYZE |
| PUT | /api/v1/hr/cases/{id}/assignment | HR; reviewerId hoặc null để bỏ phân công |
| PUT | /api/v1/hr/cases/{id}/decision | HR; decision NEXT_ROUND / MORE_ASSESSMENT / STOP và reason |
| GET, PUT | /api/v1/hr/cases/{id}/criteria | HR; đọc so sánh đã lưu, hoặc lưu rules với revision và apply |
| POST | /api/v1/hr/cases/{id}/comparison | HR; thử rules, trả chênh lệch và đề xuất, không ghi |

Hàng đợi và chi tiết trả `analysis.status` (WAITING, PENDING, RUNNING, FAILED, READY), cùng phase và step nếu tác vụ có ghi nhận. HR có thể xem CV/JD và phân công ngay khi có hồ sơ. Duyệt từng kỹ năng và tính thử tiêu chí mở khi kết quả phân tích sẵn sàng.

Lịch sử phân tích dùng ID tác vụ. Mỗi tác vụ lưu danh sách kỹ năng CV/JD sau bước trích xuất và kết quả `skill_gap` khi phân tích hoàn tất. Các trường có giá trị `null` khi bước chưa có dữ liệu lưu. Phân tích cũ đọc lại kết quả đã lưu và có thể thiếu danh sách kỹ năng JD. Lịch sử tạo câu hỏi dùng ID phiên và trả các câu hỏi đã ghi nhận trong phiên, gồm số thứ tự, nội dung, mục tiêu, loại câu và độ sâu nếu có.

Mỗi rule có skillId, required (1–5), weight (0–1) và whenMissing (VERIFY / NONE). Phần so sánh tính lại trên bằng chứng đã lưu của cùng một cặp CV/JD. Điểm thử là độ bao phủ theo trọng số. Điểm so khớp đã lưu và điểm mô hình GNN được báo cáo riêng. Các lần phân tích cũ thiếu dữ liệu trung gian có thể thiếu điểm thử. PUT criteria dùng revision để trả 409 khi người khác đã cập nhật. API trả 404 với hồ sơ trong thùng rác hoặc đã xóa.

## Kiểm thử cục bộ

Chạy Compose local, rồi chạy `node scripts/hr-endpoints-smoke.mjs` từ thư mục dự án. Truyền JSON với email và password của tài khoản HR local qua stdin. Bài kiểm thử tạo và dọn dữ liệu riêng trong PostgreSQL. CV/JD và kết quả chấm trong bài kiểm thử là dữ liệu giả lập.

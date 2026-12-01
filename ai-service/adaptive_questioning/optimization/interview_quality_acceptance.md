# Tiêu chí chấm benchmark phỏng vấn Text

Áp dụng khi chấm trực tiếp từng đầu ra trên bộ 8 ca chính và 12 ca mở rộng. Một mục chỉ đạt khi mọi điều kiện của mục đó đều đạt. So đề, hội thoại, CV–JD, dữ liệu đề hiển thị và bằng chứng kỳ vọng đã định trước.

| Hạng mục | Điều kiện đạt |
| --- | --- |
| Blueprint | Sinh được. Bao phủ các yêu cầu đúng JD. Tiêu chí thiết yếu đo được và giữ đúng phạm vi. Hình thức và độ sâu phù hợp. Bằng chứng kỳ vọng và mốc đạt nhất quán, chấp nhận cách làm tương đương. |
| Q1 | Sinh được. Đúng tiêu chí, nguồn và độ sâu. Có một nhiệm vụ chính. Dữ liệu và quy tắc đủ để trả lời. Thiết kế giả định được nói rõ và chi tiết gán cho ứng viên phải có căn cứ. |
| Q2 | Thỏa chuẩn của Q1. Làm rõ một phần chưa có bằng chứng, kiểm tra một tiền đề hoặc dùng tình huống mới có ích. Câu hỏi giữ cơ hội tự tìm lời giải và không tái yêu cầu toàn bộ phần việc trước. |

## Mẫu số và thời gian

- Bộ chính ghi Blueprint trên 8 ca, Q1 trên 8 ca và Q2 trên 7 ca. Ca HTTP phải kết thúc sau Q1 và giữ kết luận chưa đủ bằng chứng. Mọi ca khác trong bộ chính và bộ mở rộng cần có Q2.
- Mốc thời gian dùng trung vị chính xác từ thời điểm nộp Q1 đến lúc nhận Q2 của 6 ca chính ngoài HTTP và hành vi. Cần đủ 6 giá trị và trung vị ≤ 4,27 giây. Báo thêm p50/p95 tập đủ ca cần Q2, cỡ mẫu, lỗi và số lần sinh lại. Dùng hạng gần nhất cho p95.
- Cả 4 mốc phải đạt trong mỗi lượt của 3 lượt chính chạy liên tiếp. Ghi model cấu hình, model và tuyến thực tế theo thao tác. Cố định ca, câu trả lời, mức song song và chính sách. Nộp câu trả lời kịch bản ngay khi Q1 sẵn sàng. Báo kết quả 12 ca mới riêng.

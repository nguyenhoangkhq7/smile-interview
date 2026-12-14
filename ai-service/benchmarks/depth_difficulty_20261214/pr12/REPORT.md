# PR 10–12 · Độ sâu và độ khó câu phỏng vấn

**Chưa đạt điều kiện mở rộng.** Dữ liệu ngày 14/12/2026 được thu **trước bản sửa ngoại tuyến**. Trong 600 tình huống cố định, bản PR 10–12 phát 174 câu. Chỉ 101 câu khớp cả hai trục, giảm từ 147 ở PR 8–9. Tỷ lệ khớp cao hơn trên riêng nhóm được phát phần lớn đi kèm việc loại nhiều câu hơn.

[Chỉ số chi tiết](metrics.json) · [Bản PR 8–9](../pr89/REPORT.md)

## Ma trận cố định

Mỗi phiên bản có 10 kỹ năng × 4 mức L × 5 mức D × 3 lượt. Ba cột tỷ lệ đầu chỉ tính trên câu đã phát. Cột cuối tính cả những lượt thất bại.

| Phiên bản | Phát / 600 | Đúng L | Đúng D | Đúng cả hai | Đúng cả hai / 600 |
|---|---:|---:|---:|---:|---:|
| Gốc | 572 | 88,99% | 21,50% | 19,41% | 111 (18,50%) |
| PR 0–7 | 523 | 81,84% | 32,70% | 25,43% | 133 (22,17%) |
| PR 8–9 | 483 | 92,75% | 32,30% | 30,43% | 147 (24,50%) |
| PR 10–12 | 174 | 97,13% | 59,77% | 58,05% | 101 (16,83%) |

Trên 165 tình huống mà cả hai bản gần nhất phát được câu, tỷ lệ đúng cả hai tăng từ 55,76% lên 58,18%. Chênh lệch 2,42 điểm phần trăm có khoảng tin cậy 95% từ −2,29 đến +7,55 khi lấy mẫu lại theo kỹ năng. Chưa đủ bằng chứng để kết luận chất lượng tăng. Trên toàn bộ 600 lượt, tỷ lệ phát được câu đúng cả hai giảm 7,67 điểm phần trăm, khoảng tin cậy từ −10,67 đến −4,50.

| Cấp trong ma trận | D đích | Phát / 120 | Đúng L | Đúng D | Số câu đúng cả hai |
|---|---:|---:|---:|---:|---:|
| Intern | 1 | 26 | 100% | 69,23% | 18 |
| Fresher | 2 | 61 | 93,44% | 65,57% | 38 |
| Junior | 3 | 34 | 97,06% | 52,94% | 17 |
| Middle | 4 | 38 | 100% | 71,05% | 27 |
| Senior | 5 | 15 | 100% | 6,67% | 1 |

**Senior là nhóm yếu nhất.** Trong 15 câu phát được, 14 câu được chấm D4. Trong 58 cặp liền kề đủ dữ liệu ở mọi cấp, chỉ 30 cặp xếp đúng thứ tự, 25 hòa và 3 đảo chiều. Các mức D trên là mục tiêu của ma trận kiểm thử. Khi xử lý JD thực tế, giới hạn rõ trong JD vẫn được ưu tiên.

- Trong 426 lượt không phát được câu, cảnh báo cuối gồm 116 quá dễ, 107 quá khó, 100 sai độ sâu và 57 lặp bản nháp. Cảnh báo cuối không phản ánh hết các lần thử.
- Văn bản phát được 120/400 câu và thoại đạt 54/200. Lập trình phát được 5/40 câu, gồm 2 SQL, 2 Python và 1 JavaScript. Có 3 câu khớp cả hai. Môi trường chưa bật biên dịch Java nên 10 lượt bị chặn. Có 15 lượt gọi sửa lời giải, chỉ 1 tình huống sau đó phát được câu.
- Độ trễ p95 tăng từ 13,80 lên 33,68 giây. Chi phí sinh tính trên mỗi câu phát được tăng từ 0,000708 lên 0,005886 USD. Tải song song khác nhau giữa các đợt.

## Từ JD đến câu đầu và hội thoại

| Phiên bản | Blueprint / 40 | Phát / 40 | Đúng L và D / 40 |
|---|---:|---:|---:|
| Gốc | 33 | 32 | 12 |
| PR 0–7 | 21 | 12 | 3 |
| PR 8–9 | 36 | 26 | 11 |
| PR 10–12 | 34 | 11 | 8 |

Bốn ca JOIN và hai ca Redis dừng ở blueprint. Thêm 23 ca dừng khi tạo câu đầu. Docker L1/D1 chiếm 5 trong 8 câu đúng cả hai. Các JD khác chỉ đạt 3/35.

Bộ 15 ca mới về TLS, CSS Grid và RabbitMQ mở được 6 phiên. Mỗi phiên thử hai nhánh trả lời, 6/12 nhánh hoàn tất, 3 lỗi kết nối và 3 không tạo được câu tiếp theo. Nhóm chạy lại chỉ gồm những ca đã chọn, không cộng vào tỷ lệ chính. Đây là hội thoại mô phỏng. Chưa thể suy ra độ chính xác khi đánh giá ứng viên thật.

## Phương pháp và giới hạn

Dữ liệu lưu dùng `deepseek/deepseek-v4.1-flash-1017` để sinh và chấm lại ẩn nhãn. Dùng cùng model có thể gây thiên lệch. Đã tạo [59 đề ẩn nhãn](human_tasks.json) và [mẫu chấm](rating_template.json). Chưa có điểm của hai chuyên gia độc lập.

Lượt đầu PR 10–12 gồm 640 ca, trong đó ma trận phát 173 câu và 99 câu khớp cả hai. Sau kiểm tra Java và lập trình, thay trọn nhóm 30 ca Java và 40 ca lập trình bằng kết quả chạy lại đã lưu, kể cả thất bại. Chi phí API ghi nhận cho các lượt sinh và chấm của đợt này khoảng 1,269 USD, chưa tính hội thoại và hạ tầng. Các phiên bản cũ dùng lại dữ liệu có sẵn.

## Bản sửa ngoại tuyến sau khi đo

- Với yêu cầu áp dụng rõ ràng như JOIN, giữ L2 và xác định D độc lập. Nếu chỉ có một kết quả đã đối chiếu nguyên văn, dùng lại nguồn đó rồi duyệt rubric.
- Chấm L và D từ phần đề ứng viên thấy. Bước sau kiểm tra tiêu chí, phạm vi, tính hợp lệ và lời giải. Bước này không được thay điểm hai trục.
- Khi lệch trục, sửa trực tiếp bản nháp với bằng chứng của cả hai trục, giữ phần đã đạt, rồi kiểm tra lại. Không hạ chuẩn khi hết lượt.
- Chặn mở đầu tham chiếu mã không có trong đề. Kiểm tra lại 185 câu đã lưu phát hiện ba trường hợp `skill-1-2`, `s03-l3-r3-d3` và `collections-2-3`. Kiểm tra này không xác nhận mọi đề còn lại đều đủ dữ kiện.
- Nếu chỉ phần chạy mã bị lỗi, cho phép kiểm tra lại cùng câu dẫn với đặc tả đã sửa. Câu đã hỏi, bản lặp nguyên lỗi và câu bị loại vì rubric vẫn bị chặn.

Bản sửa được kiểm tra bằng test cục bộ và dữ liệu lưu. Chưa đo lại tỷ lệ phát câu, độ khớp L/D, độ trễ hay chi phí của bản sửa.

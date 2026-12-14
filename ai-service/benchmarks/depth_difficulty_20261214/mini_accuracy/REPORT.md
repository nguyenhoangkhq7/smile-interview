# Kiểm tra độ chính xác L và D trên mẫu nhỏ

Ngày 14/12/2026, model `deepseek/deepseek-v4.1-flash-1017` qua OpenRouter.

**Chưa đủ cơ sở phát hành.** Bộ sinh mới chỉ phát được 1/7 câu trong các ca hoàn tất. Câu đó đạt đúng độ sâu nhưng lệch một bậc độ khó khi chấm lại ẩn nhãn. Các số liệu dưới đây có trước lần sửa tiếp theo về cách đo D và định dạng đầu ra.

[Chỉ số](metrics.json) · [Nhật ký sinh câu](matrix_v1.jsonl) · [Kết quả chấm](review_deepseek.jsonl)

## Kết quả ghép cặp

Chọn trước 8 ca trong dữ liệu cũ, gồm 6 ca lỗi và 2 ca đối chứng. Có 7 ca hoàn tất. Ca Python L3/D1 `s04-l3-r2-d1` dừng khi hết ngân sách sinh, được ghi riêng và không tính là ca sai. Mẫu hoàn tất không có Intern. Không suy rộng tỷ lệ từ tập này sang toàn bộ ứng viên.

| Cùng 7 ca | Phát được | Đúng L trên câu đã phát | Đúng D trên câu đã phát | Đúng cả hai trên 7 ca |
|---|---:|---:|---:|---:|
| Bản thử trước | 2/7 | 2/2 | 1/2 | 1/7 |
| Bản đo lần này | 1/7 | 1/1 | 0/1 | 0/7 |

**Hai ca đối chứng từng phát được câu đều thất bại lần này.** Ca Python L4/D2 trước đây thất bại đã phát được câu. Đề yêu cầu tự thiết kế cách xử lý từ khóa rỗng và bảo vệ đánh đổi. Reviewer nội bộ xem đây là một trường hợp biên. Lượt chấm ẩn nhãn đánh giá quyền tự chọn chính sách ở D3. Không thay nhãn sau khi đo.

| Ca | Mục tiêu | Các cặp mà reviewer nội bộ quan sát, theo thứ tự | Kết quả |
|---|---|---|---|
| Java thoại | L1/D2 | L1/D1 ba lần | Quá dễ |
| Python thiết kế | L4/D2 | L4/D2 | Chấm lại L4/D3 |
| Redis áp dụng | L2/D3 | L2/D1 hai lần | Một lỗi JSON và hai lần quá dễ |
| Java thoại, đối chứng | L3/D3 | L3/D1 | Lỗi JSON, quá dễ, lặp bản nháp |
| Python lập trình | L2/D4 | L2/D1 rồi L2/D2 | Một lượt trượt kiểm thử mã, hai lượt quá dễ |
| Redis chẩn đoán, đối chứng | L3/D4 | L3/D3 hai lần | Quá dễ rồi lặp bản nháp |
| Python thiết kế | L4/D5 | L4/D3 ba lần | Quá dễ |

Trong 14 lượt quan sát nội bộ, cả 14 khớp L và 13 thấp hơn D đích. Các lần thử lại của cùng một đề có tương quan. Đây là thông tin chẩn đoán, không phải 14 câu được phát hay 14 lượt chấm độc lập.

## Chấm lại mẫu lưu trước đó

Chấm lại 22 câu cũ trong 4 request. Bộ chấm chỉ nhận văn bản và dữ liệu lập trình công khai, không nhận cấp, L/D đích, rubric hay phiên bản. Cùng một model được dùng để sinh và chấm, nên vẫn có thể có thiên lệch. Chưa có đánh giá của chuyên gia.

Trong [32 ca ma trận cũ](../paired_fix/matrix_v1.jsonl), 19 câu được phát. **16/19 đúng L (84,2%), 6/19 đúng D (31,6%), 5/19 đúng cả hai (26,3%).** Nếu tính cả lượt không phát được câu thì chỉ 5/32 ca đạt cả hai. Ba câu Docker khác thuộc bộ từ JD, cả ba được chấm L1/D1 đúng với mức cơ bản giới hạn trong JD, được tách khỏi bảng.

| D đích trong ma trận | Số câu chấm | Đúng L | Đúng D | Đúng cả hai |
|---|---:|---:|---:|---:|
| D1 | 7 | 7 | 2 | 2 |
| D2 | 0 | — | — | — |
| D3 | 3 | 3 | 2 | 2 |
| D4 | 7 | 4 | 2 | 1 |
| D5 | 2 | 2 | 0 | 0 |

Ở D1, năm câu cao hơn đích. Cả hai câu D5 được chấm D4. Độ khớp L/D không thay thế việc kiểm tra tiền đề kỹ thuật và mức độ đủ dữ kiện của câu hỏi.

## Ngân sách và giới hạn

Đã dùng 45/46 lượt, gồm 4 lượt chấm dữ liệu cũ, 40 lượt sinh và duyệt, 1 lượt chấm đề mới. Chi phí được lưu khoảng **0,00704 USD** cho 35 request thuộc 7 ca hoàn tất và 5 request chấm. Không có số tiền của 5 request thuộc ca bị ngắt nên đây chỉ là phần đã ghi nhận. Không gọi thêm API sau đó.

## Các thay đổi sau phép đo

- Tách bốn kiểm tra bắt buộc về trường hợp biên hoặc quyền tự quyết, kết hợp quy tắc, trạng thái tương tác dưới giới hạn và giả định hoặc xung đột quyết định đáp án. Các điều kiện có thể đồng thời đúng. Code chọn mức cao nhất có mặt. Thiếu một trường sẽ bị từ chối.
- Thu gọn đầu ra câu trả lời bằng lời. Model chỉ viết nội dung và định danh tình huống trong phần câu hỏi. Server gắn cặp đích và biến thể từ hợp đồng. Reviewer vẫn đo độc lập từ đề nhìn thấy, đề sai trục vẫn bị loại.
- Giữ giới hạn ba lượt sinh và không hạ chuẩn khi hết lượt. Chưa đo lại bằng model thật sau hai thay đổi trên. Kiểm thử ngoại tuyến chỉ xác minh quy tắc xử lý.

Từ `ai-service`, có thể tạo lại bảng và chỉ số hoàn toàn ngoại tuyến bằng `python benchmarks/depth_difficulty_20261214/compare_mini.py`.

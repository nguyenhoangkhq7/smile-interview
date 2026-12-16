# Kiểm tra bản sửa L/D và chi phí sau PR 12

**Cập nhật sau lần chạy này.** Các đề lưu trong thư mục đã được chấm ẩn nhãn trong [benchmark nhỏ tiếp theo](../mini_accuracy/REPORT.md). Các số liệu bên dưới giữ nguyên tại thời điểm dừng.

Ngày 14/12/2026. Đây là **lượt chạy dở**, dừng để tiết kiệm chi phí. Dữ liệu chỉ phản ánh bản đã tách cách đo hai trục, trước khi gộp bước lập tình huống với sinh câu và giảm số lượt thử. Không có lượt gọi chấm lại bằng API.

## Kết quả đã lưu

Mẫu dự kiến gồm 60 ca ma trận và 30 ca từ JD. Chỉ so sánh các mã đã hoàn tất, khớp JD, kênh và L/D đích trong [bộ PR 12](../pr12/REPORT.md). Mọi phản hồi đã ghi nhận dùng `deepseek/deepseek-v4.1-flash-1017`.

| Nhóm đã hoàn tất | PR 12 phát được | Bản thử phát được | Request PR 12 | Request bản thử |
|---|---:|---:|---:|---:|
| [Ma trận](matrix_v1.jsonl) | 10/32 | 19/32 | 374 | 235 |
| Từ JD | 3/3 | 3/3 | 27 | 27 |
| Tổng | 13/35 | 22/35 | 401 | 262 |

Chi phí ghi nhận ở 35 ca là **0,03859 USD**. Không có số liệu về các request đang xử lý khi dừng. Không dùng con số này làm tổng hóa đơn. Các ca chạy nhanh dễ hoàn tất trước, nên chưa thể ngoại suy sang 600 ca. Cả ba JD hoàn tất đều giới hạn kiến thức Docker cơ bản.

Trong ma trận, 5 ca cả hai bản đều phát câu, 14 ca chỉ bản thử phát được, 5 ca chỉ PR 12 phát được và 8 ca cả hai đều thất bại. Có 12/19 câu được phát ngay lần đầu và 18/19 trong ba lượt đầu. Một ca thành công ở lượt thứ tư. Giảm giới hạn thử có thể mất một số ca như vậy.

**Chưa đo lại tỷ lệ đúng L/D.** Số câu được phát chỉ cho biết đề vượt qua các bước kiểm tra nội bộ. Trong toàn bộ 32 ca, cảnh báo theo từng lần thử gồm 37 lượt quá dễ, 18 lượt sai độ sâu, 13 lượt lặp đề và 1 lượt quá khó. Một bài Python D4 trượt cả hai test lời giải trong cả năm lần sinh. Dữ liệu lưu chưa đủ xác định nguyên nhân chi tiết. Chưa có kết quả mới cho bài Java cần trình biên dịch hoặc cho JOIN từ JD thật.

## Thay đổi và kiểm tra ngoại tuyến

- Blueprint và bộ sinh cùng dùng hướng dẫn cho từng tổ hợp L1–L4 và D1–D5. Ví dụ, L4/D1 cho sẵn hai phương án, chi phí và một ưu tiên, ứng viên chọn và biện luận. L1/D5 đòi giải thích giới hạn của một cơ chế có điều kiện. Không tự đổi nhãn để được duyệt.
- Người chấm ẩn nhãn nhận phần ứng viên thấy, nhận diện dạng phản hồi và quan hệ giữa các dữ kiện. Code ánh xạ hai trường độc lập về L và D. Bước duyệt rubric không được sửa các mức đã đo.
- Sau khi dừng API, đã gộp lập tình huống và viết câu kỹ thuật mới. Luồng đạt ngay dùng 3 bước gọi model ở tầng ứng dụng thay vì 4. Tối đa 3 lượt sinh cho câu kỹ thuật v1. Số HTTP request còn phụ thuộc retry hạ tầng, sửa lời giải và bước chuẩn bị phiên.
- Kiểm tra lại văn bản 22 câu bằng mã cục bộ phát hiện 3 trường hợp cần chặn. `s00-l2-r3-d1` yêu cầu cú pháp ở kênh thoại, `s02-l1-r1-d4` dùng tiếng Anh sau phần dẫn tiếng Việt, `s00-l3-r3-d1` mô tả trạng thái danh sách mâu thuẫn với lệnh đọc. Không coi các câu còn lại là mặc nhiên đạt.
- Hai script [sinh đề](../run_matrix.py) và [chấm](../grade.py) nhận `--max-requests N` để giới hạn số lần gửi yêu cầu của từng tiến trình, tính cả retry và các luồng song song. Giá trị 0 dừng trước khi nạp khóa. Khi không truyền tham số, cách chạy cũ được giữ. Không trộn dữ liệu của các bản khác nhau vào thư mục này.

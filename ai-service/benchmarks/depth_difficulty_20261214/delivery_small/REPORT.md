# Benchmark 20 ca P3 sau thay đổi cơ chế phát câu hỏi · 14/12/2026

**20/20 ca phát được câu mở đầu.** 14 câu do LLM sinh, 6 câu dự phòng cục bộ. Chấm mù xác nhận 17 câu đúng L, 9 đúng D, 8 đúng cả hai. Chi phí cho cả lượt chạy là **0,009436161 USD với 68 request OpenRouter**.

[Kết quả theo nhóm](strata.md) · [Số liệu và đối chiếu cùng ca](metrics.json)

## So sánh các lần chạy

Mẫu số của đúng L và đúng D là số câu thực sự phát và chấm mù. Cột đúng cả hai dùng toàn bộ 20 ca, giúp thấy cả ảnh hưởng của việc không phát được câu.

| Mốc | Phát câu | Đúng L | Đúng D | Đúng cả hai / 20 | Dự phòng cục bộ | Request gồm chấm mù |
|---|---:|---:|---:|---:|---:|---:|
| [P3](../p3_small/REPORT.md) | 8/20 | 8/8 | 6/8 | 6/20 | 0 | 87 |
| [P4–P5](../p45_small/REPORT.md) | 9/20 | 9/9 | 5/9 | 5/20 | 0 | 86 |
| [P6–P7](../p67_small/REPORT.md) | 7/20 | 6/7 | 5/7 | 5/20 | 0 | 91 |
| [P8–P9](../p89_small/REPORT.md) | 8/20 | 7/8 | 5/8 | 5/20 | 0 | 88 |
| Hiện tại | **20/20** | **17/20** | **9/20** | **8/20** | **6** | **68** |

**Cùng 8 ca P8–P9 đã phát** thì cả hai bản cùng đúng L 7/8 và D 5/8. Số đúng cả hai giảm từ 5 xuống 4. SQL L1–D2 chuyển sang đúng cả hai. HTTP L2–D1 bị chấm L1–D1, JavaScript L4–D3 bị chấm L4–D4. Trong 12 ca phát thêm, 4 đúng cả hai. Như vậy phần tăng ròng là ba ca. Trên 8 ca P3 đã phát, số đúng D vẫn là 6/8, đúng L giảm từ 8 xuống 7 và đúng cả hai giảm từ 6 xuống 5.

## Tách nguồn phát và kết quả chấm mù

| Nguồn | Số câu | Đúng L | Đúng D | Đúng cả hai |
|---|---:|---:|---:|---:|
| LLM, reviewer nội bộ đo đúng L và D | 6 | 5/6 | 3/6 | 2/6 |
| LLM, reviewer nội bộ đo đúng L và lệch D một bậc | 8 | 7/8 | 5/8 | 5/8 |
| Tổng LLM | 14 | 12/14 | 8/14 | 7/14 |
| Dự phòng cục bộ | 6 | 5/6 | 1/6 | 1/6 |

Có 13 câu LLM phát được ngay lượt đầu và 1 câu sau sửa. Tám câu lệch một bậc D qua duyệt nội dung vẫn do LLM sinh. Chỉ tính dự phòng khi có sự kiện `question.local_reserve`. Không lấy điểm đo của bản nháp bị loại gán cho câu dự phòng. 14/20 lượt mở đầu cần kiểm chứng thêm theo chính sách đánh giá hiện tại, gồm 8 câu lệch D nội bộ và 6 câu dự phòng. Benchmark chỉ chạy câu đầu tiên, chưa đo số request cho các lượt kiểm chứng tiếp theo.

| Ca dự phòng | Chấm mù | Vì sao phải thay bản nháp |
|---|---|---|
| JavaScript L2–D4 | L2–D3 | Lời giải trượt kiểm thử, bản sau không khớp rubric |
| Docker L2–D5 | L1–D2 | Hai lượt đều quá dễ |
| SQL L3–D1 | L3–D2 | Hai lượt đều sai L |
| Redis L3–D2 | L3–D2 | Sai L rồi vượt giới hạn VOICE |
| Java L3–D5 | L3–D2 | Quá dễ rồi thiếu bằng chứng |
| PostgreSQL L4–D1 | L4–D4 | Hai lượt đều vượt giới hạn VOICE, lượt sau lặp câu |

## Điểm còn yếu

- 7 câu dễ hơn và 4 câu khó hơn mục tiêu. Nếu cho phép sai số một bậc D khi đọc kết quả chấm mù, 13/20 nằm trong khoảng này. Trong đó 12/20 vừa đúng L vừa cách D mục tiêu không quá một bậc.
- 6/8 câu Middle và Senior dễ hơn yêu cầu. Senior phát được 4/4, gồm hai câu LLM và hai câu dự phòng. Chỉ HTTP L4–D5 được chấm đúng cả hai. Python L1–D5 được chấm L3–D3, Docker L2–D5 được chấm L1–D2, Java L3–D5 được chấm L3–D2.
- Các mẫu dự phòng hiện chia độ khó thành hai nhóm D1–D2 và D3–D5. Ưu tiên tách mẫu theo D cho hai đầu thang. Ví dụ câu PostgreSQL cho Intern đòi hỏi cân nhắc tranh chấp và khóa, còn câu Java cho Senior chỉ cần nhận ra khóa băm thay đổi. Hai câu này đều lệch ba bậc.
- Cần phân xử thêm ranh giới L1/L2. Câu HTTP yêu cầu áp dụng thời hạn cache vào dữ liệu cụ thể nhưng lượt chấm mù xếp L1. Kết quả ở đây giữ nguyên nhãn chấm mù.

## Phương pháp và chi phí

Đã kiểm tra mã và toàn bộ nội dung 20 ca trùng khớp bốn mốc lưu trước. Dùng blueprint dựng sẵn, `technical-v1`, 10 kỹ năng, 10 TEXT, 10 VOICE, mỗi ô L×D một ca. Chạy bản hiện tại đúng một lần, không chạy bù. Chưa có mốc thật riêng cho P10–P11 nên so sánh gần nhất là P8–P9. Không thể tách riêng tác động của từng thay đổi.

Tất cả request dùng `deepseek/deepseek-v4.1-flash-1017`. Giới hạn 100 request sinh và duyệt. Thực dùng 27 lượt sinh, 23 lượt quan sát, 16 lượt duyệt nội dung và 1 lượt sửa lời giải. Chi phí cho 67 request này là 0,009106101 USD. Cả 20 câu có mã băm mới, được xáo trộn và chấm trong 1 request theo [AXES](../grade.py), chi phí 0,00033006 USD. Giữ nguyên tiêu chí chấm, tăng trần đầu ra lên 3.200 token cho lô 20 câu, thực dùng 835 token đầu ra. Tổng giảm 20 request và khoảng 39,1% chi phí so với P8–P9.

Chấm mù chỉ nhận nội dung ứng viên thấy, gồm vật liệu lập trình công khai nếu có. Không gửi nhãn đích, seniority, nguồn phát, lời giải ẩn hoặc điểm nội bộ. Cùng model sinh và chấm ở các ngữ cảnh riêng. Mẫu nhỏ, một lần chạy, chưa có chuyên gia chấm độc lập. Kết quả 100% chỉ áp dụng cho phát câu mở đầu của mẫu này.

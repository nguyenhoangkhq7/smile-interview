# P6–P7 so với P3 và P4–P5 trên 20 ca · 14/12/2026

**P6–P7 phát được 7 câu, 5 câu khớp cả hai trục.** Tỷ lệ đúng Difficulty trên số câu được phát tăng so với P4–P5, nhưng tổng số ca đạt vẫn là 5/20. P3 đạt 6/20. Cả ba mốc đều chưa phát được câu Senior.

[Phân nhóm P6–P7](strata.md) · [Chỉ số ghép cặp](metrics.json) · [P3](../p3_small/REPORT.md) · [P4–P5](../p45_small/REPORT.md)

## So sánh cùng đầu vào

| Chỉ số | P3 | P4–P5 | P6–P7 |
|---|---:|---:|---:|
| Phát được câu | 8/20 (40%) | 9/20 (45%) | 7/20 (35%) |
| Đúng L khi chấm mù | 8/8 (100%) | 9/9 (100%) | 6/7 (85,7%) |
| Đúng D khi chấm mù | 6/8 (75%) | 5/9 (55,6%) | 5/7 (71,4%) |
| Đúng cả hai trên 20 ca | 6/20 (30%) | 5/20 (25%) | 5/20 (25%) |
| Đúng cả hai trên 5 ca cả ba bản đều phát | 3/5 | 2/5 | 4/5 |
| Lượt đo liên tiếp bị mất L đã đúng | 0/11 | 3/10 | 0/16 |
| Sửa đúng D và giữ L đã đúng | 1/11 | 2/10 | 1/16 |
| Lượt cảnh báo về cấu trúc hoặc trường đầu ra | 4 | 5 | 7 |
| Request sinh, duyệt và chấm mù | 86 + 1 | 85 + 1 | 90 + 1 |

Mỗi câu được phát đều đã chấm mù. Với hai dòng về sửa câu, mẫu số chỉ gồm các cặp đo nội bộ liên tiếp có L đúng và D sai ở lần đo đầu. Có thể có lượt bị chặn giữa hai lần đo. Cách tính này loại các cặp phải sửa cả L. Cảnh báo đầu ra có thể bao gồm lỗi kiểm tra giá trị. Các phiên bản dùng bộ kiểm tra khác nhau.

### Theo cấp ứng viên

Mỗi ô ghi số câu phát được / số câu đúng cả hai trục. Mỗi cấp có 4 ca, một ca cho mỗi L.

| Cấp | P3 | P4–P5 | P6–P7 |
|---|---:|---:|---:|
| Intern · D1 | 1 / 1 | 0 / 0 | 1 / 1 |
| Fresher · D2 | 2 / 1 | 3 / 2 | 1 / 1 |
| Junior · D3 | 4 / 3 | 4 / 2 | 3 / 2 |
| Middle · D4 | 1 / 1 | 2 / 1 | 2 / 1 |
| Senior · D5 | 0 / 0 | 0 / 0 | 0 / 0 |

Trên 5 ca cùng phát ở cả ba bản, P6–P7 cải thiện SQL L1–D2 và React L3–D3 so với P4–P5. JavaScript L4–D3 và Docker L4–D4 tiếp tục đúng. Redis L1–D3 vẫn quá dễ. Nhóm này chỉ gồm các ca đã vượt qua khâu sinh ở cả ba bản.

So với P4–P5, P6–P7 lấy lại HTTP L2–D1 và chấm đúng cả hai trục. Ba ca từng đúng cả hai lại không phát được là PostgreSQL L2–D2, Git L2–D3 và Redis L3–D2. So với P3, P6–P7 cải thiện SQL L1–D2 nhưng mất PostgreSQL và Git. Câu React L1–D4 được phát thêm so với P3 nhưng sai cả hai trục.

## Hai câu lệch đều nhắm L1

| Ca | Nội bộ | Chấm mù | Dữ kiện gây bất đồng |
|---|---|---|---|
| Redis · Junior | L1–D3 | L1–D2 | Đề chỉ rõ SET, TTL và KEEPTTL. Người chấm coi việc giải thích một tùy chọn đã nêu tên là mức D2. |
| React · Middle | L1–D4 | L3–D3 | Tình huống phản hồi cũ đến sau phản hồi mới khiến người chấm hiểu nhiệm vụ là chẩn đoán lỗi đồng bộ. |

Cả hai đều qua ngay lượt đầu, chưa vào nhánh sửa D của P7. Với React, câu hỏi vừa đề cập bảo đảm của state vừa đặt mục tiêu hiển thị đúng khi phản hồi đến sai thứ tự. Đây là ca nên phân xử thêm. Tổng cộng chỉ 1/3 câu L1 khớp cả hai trục. Cả 4 câu được phát ở L2–L4 đều khớp.

## Điều gì xảy ra trong 47 lượt sinh

Có 36 lượt được đo nội bộ, gồm 7 lượt đạt, 19 quá dễ, 9 quá khó và 1 sai L. Trong 11 lượt còn lại, 4 lượt vướng giới hạn VOICE và 7 lượt không qua kiểm tra trường đầu ra. Các trường được báo là `plan.consistency_check` (3), `question.focus` (2) và `question.facts` (2). Năm ca bị chặn vì lỗi trường ở lượt cuối. Nhật ký không lưu nội dung thô nên không xác định được lỗi cụ thể của từng giá trị.

P7 không ghi nhận lần mất L nào trong 16 cặp đo bắt đầu với L đúng và D sai. Chỉ Docker L4–D4 đạt D đích sau sửa, từ D3 lên D4. Trong ba ca từng mất L ở P4–P5, HTTP L2–D1 đạt ngay lần đầu, SQL L3–D1 giữ L3 ở hai lần đo nhưng vẫn ở D2, còn Docker L2–D5 giữ L2 qua ba lần đo. Số lần đo không phản ánh các bản nháp bị loại trước khi đo.

### Senior vẫn chưa đạt D5

| Ca | Điểm D nội bộ theo thứ tự | Kết quả lượt cuối |
|---|---|---|
| Python L1 | 3,80 → 3,80 | Lỗi trường `question.focus` |
| Docker L2 | 1,90 → 2,10 → 2,90 | D3, vẫn quá dễ |
| Java L3 | 3,85 → 3,60 | Lỗi trường `question.facts` |
| HTTP L4 | 4,45 → 4,30 | Lỗi trường `question.facts` |

Trong 12 lượt sinh Senior, 9 lượt đo đều giữ L và dưới ngưỡng 4,50 của D5. Ba lượt còn lại bị chặn. Chưa thể tính độ chính xác chấm mù của Senior. Điểm HTTP đã gần ngưỡng ở lượt đầu nhưng giảm sau sửa. Docker cách xa ngưỡng ngay từ đầu.

**Ưu tiên tiếp theo** là ghi mã lỗi theo trường để phân biệt thiếu dữ liệu, vượt độ dài và yêu cầu phụ, rồi kiểm thử lại ngoại tuyến. Với D5, cần xem vì sao sửa dữ kiện chưa làm thay đổi mức suy luận cần thiết và vì sao mất điều kiện quyết định. Với L1, cần phân xử nhiệm vụ giải thích cơ chế khi đề có triệu chứng lỗi. Mẫu này chưa đủ căn cứ để thay đổi ngưỡng chấp nhận.

## Phương pháp và chi phí

Đã kiểm tra trùng khớp cả mã và nội dung của đúng 20 kịch bản P3 và P4–P5. Ma trận v1 dùng `technical-v1`, 10 kỹ năng, 10 TEXT và 10 VOICE, một ca mỗi ô L×D, tối đa ba lượt sinh. Chỉ chạy mới P6–P7. Dùng lại toàn bộ dữ liệu cũ cho hai mốc đối chứng. Không chạy lại ca thất bại ngoài ngân sách của workflow.

Mọi request dùng `deepseek/deepseek-v4.1-flash-1017`. Có 47 lượt sinh, 36 lượt đo, 7 lượt duyệt phù hợp, tổng 90 request với chi phí 0,01237114408 USD. Bảy câu có mã băm nội dung mới được xáo trộn và chấm mù trong một request theo [AXES](../grade.py), không gửi mục tiêu, seniority hay nhận xét nội bộ. Chi phí chấm mù 0,00015498 USD. Tổng **91 request, 0,01252612408 USD** theo dữ liệu usage.

Mỗi phiên bản chỉ chạy một lần. Model sinh và chấm giống nhau, dùng ngữ cảnh riêng. Điểm chấm mù chưa có xác nhận của chuyên gia. Mỗi cấp được gán một D cố định. Kết quả chưa tách được tác động riêng của P6, P7, cấp ứng viên và biến thiên của model.

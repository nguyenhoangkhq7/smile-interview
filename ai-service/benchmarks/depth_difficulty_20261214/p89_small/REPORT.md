# P8–P9 so với P3, P4–P5 và P6–P7 trên 20 ca · 14/12/2026

**P8–P9 phát được 8/20 câu. Chấm mù xác nhận 7/8 đúng Depth và 5/8 đúng Difficulty.** Có 5/20 ca đúng cả hai trục, bằng hai mốc gần nhất và ít hơn P3 một ca. Ba câu lệch đều có đích L1. Cả bốn ca Senior vẫn không phát được câu.

[Phân nhóm P8–P9](strata.md) · [Chỉ số bốn mốc](metrics.json)

## So sánh cùng đầu vào

| Chỉ số | [P3](../p3_small/REPORT.md) | [P4–P5](../p45_small/REPORT.md) | [P6–P7](../p67_small/REPORT.md) | P8–P9 |
|---|---:|---:|---:|---:|
| Phát được câu | 8/20 (40%) | 9/20 (45%) | 7/20 (35%) | 8/20 (40%) |
| Đúng Depth trên số đã phát | 8/8 (100%) | 9/9 (100%) | 6/7 (85,7%) | 7/8 (87,5%) |
| Đúng Difficulty trên số đã phát | 6/8 (75%) | 5/9 (55,6%) | 5/7 (71,4%) | 5/8 (62,5%) |
| Đúng cả hai trên toàn bộ ca | 6/20 (30%) | 5/20 (25%) | 5/20 (25%) | 5/20 (25%) |
| Đúng cả hai trên 5 ca cả bốn bản đều phát | 3/5 | 2/5 | 4/5 | 3/5 |
| Phát ngay lượt đầu | 5 | 5 | 6 | 6 |
| Lượt sinh vướng cấu trúc hoặc giá trị đầu ra | 4/47 | 5/46 | 7/47 | 6/46 |
| Lượt duyệt gặp lỗi | 0 | 1 | 0 | 1 |
| Mất L đã đúng khi sửa D | 0/11 | 3/10 | 0/16 | 0/11 |
| Sửa đúng D và giữ L theo đo nội bộ | 1/11 | 2/10 | 1/16 | 1/11 |
| Request sinh và duyệt + chấm mù | 86 + 1 | 85 + 1 | 90 + 1 | 87 + 1 |

Mọi câu phát được đều đã chấm mù. Điểm đúng yêu cầu khớp tuyệt đối. Hai dòng về sửa D chỉ tính cặp đo nội bộ liên tiếp bắt đầu với L đúng và D sai. Giữa hai lần đo có thể có lượt bị loại hoặc dựng lại. Cảnh báo cấu trúc lấy từ nhật ký lượt sinh, tách riêng lỗi duyệt. Quy tắc kiểm tra đầu ra thay đổi qua các phiên bản.

### Thay đổi theo từng ca

- **So với P6–P7**, phát thêm PostgreSQL L2–D2 đúng cả hai trục. SQL L1–D2 từ đúng chuyển thành L1–D1. Trong 7 ca cùng phát, số đúng cả hai giảm từ 5 xuống 4. Ca mới bù lại đúng một ca.
- **So với P4–P5**, lấy lại HTTP L2–D1 và cải thiện React L3–D3. Mất Git L2–D3 và Redis L3–D2. Hai ca này từng đúng cả hai trục.
- **So với P3**, cùng phát 7 ca và cùng đúng cả hai ở 5 ca trong số đó. P3 còn phát được Git L2–D3 đúng cả hai, P8–P9 phát được React L1–D4 nhưng chấm mù cho L3–D3.

### Theo cấp ứng viên

Mỗi ô ghi **số câu phát được / số câu đúng cả hai**. Mỗi cấp có 4 ca, một ca mỗi L.

| Cấp | P3 | P4–P5 | P6–P7 | P8–P9 |
|---|---:|---:|---:|---:|
| Intern · D1 | 1 / 1 | 0 / 0 | 1 / 1 | 1 / 1 |
| Fresher · D2 | 2 / 1 | 3 / 2 | 1 / 1 | 2 / 1 |
| Junior · D3 | 4 / 3 | 4 / 2 | 3 / 2 | 3 / 2 |
| Middle · D4 | 1 / 1 | 2 / 1 | 2 / 1 | 2 / 1 |
| Senior · D5 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

## Ba bất đồng khi chấm mù đều ở L1

| Ca | Đích và kết quả duyệt nội bộ | Chấm mù | Nhận xét |
|---|---|---|---|
| SQL · Fresher | L1–D2 | L1–D1 | Người chấm coi việc LEFT JOIN giữ đơn không có thanh toán là kiến thức cơ bản. |
| Redis · Junior | L1–D3 | L1–D2 | Câu hỏi chỉ xoay quanh tác động của SET lên TTL trong một tình huống quen thuộc. |
| React · Middle | L1–D4 | L3–D3 | Đề mô tả tác vụ cũ và thứ tự cleanup. Người chấm diễn giải việc giải thích quan hệ này thành phân tích trạng thái. |

Trong ba câu L1 đã phát, 2/3 đúng L và 0/3 đúng D. Cả 5 câu L2–L4 đã phát đều đúng cả hai. React là trường hợp cần người đánh giá độc lập phân xử vì đề dùng mẫu giải thích và cung cấp cả trình tự lẫn kết quả. Chỉ dựa vào nhãn chấm mù này chưa đủ để kết luận hành vi thực tế đã chuyển sang chẩn đoán.

## P8 · Lỗi đầu ra

Trong 46 lượt sinh, có 31 lượt đo được hai trục. Reviewer nội bộ duyệt 8 lượt, đánh giá 12 quá dễ, 9 quá khó và 2 sai L. 15 lượt còn lại gồm 6 lỗi trường đầu ra, 3 lượt lời giải JavaScript không qua kiểm thử, 2 lượt lặp đề, 2 lượt thiếu liên hệ JD, 1 lượt vượt giới hạn VOICE và 1 lượt lỗi đầu ra của reviewer.

- **Sáu lượt sinh bị chặn** sinh ra 9 sự kiện `extra_request`, gồm 6 ở `question.facts` và 3 ở `question.focus`. Python L1–D5 và HTTP L4–D5 mỗi ca mất hai lượt. Java L1–D1 và Python L3–D4 mỗi ca mất một lượt. Cả bốn ca đều không phát được đề.
- **Một lượt reviewer bị chặn** ở `observation` với mã `unexpected_output` trong ca HTTP L2–D1. Lượt sau thành công.
- Không thấy lỗi `plan.consistency_check` trong đợt này, so với 3 lượt trước. Không ghi nhận sự kiện phục hồi trường `recovered`. Không thể quy mức giảm cho cơ chế tự phục hồi. Nhật ký chỉ có mã lỗi nên chưa phân biệt được yêu cầu phụ thật với trường hợp bộ lọc nhận nhầm.

## P9 · Các lượt sửa D4–D5

Trong 8 ca D4–D5, chỉ Docker L4–D4 đúng cả hai khi chấm mù. Kết quả này giống ba mốc trước. Trong 4 cặp đo nội bộ có L đúng và D sai ở nhóm này, chỉ React L1–D4 được sửa về đích nội bộ, từ 2,95 lên 3,80. Chấm mù lại cho L3–D3. Vì vậy, **không có ca sửa D thành công trong nhóm này được chấm mù xác nhận**. Docker L4–D4 đạt ngay lượt đầu.

| Senior | Điểm D nội bộ, ngưỡng D5 là 4,50 | Diễn biến |
|---|---|---|
| Python L1 | 3,55 | Hai lượt sau vướng `extra_request`. |
| Docker L2 | 3,20 → 2,20 → 1,90 | Giữ L2 nhưng điểm D giảm. Mức ràng buộc giảm 4 → 3 → 2 và mức bất định giảm 3 → 2 → 1. |
| Java L3 | 4,35 | Hai lượt đầu thiếu liên hệ JD và lặp đề. Lượt cuối dưới ngưỡng. |
| HTTP L4 | 4,45 | Cách ngưỡng 0,05 ở lượt đầu. Hai lượt sửa đều vướng `extra_request`. |

Senior có 12 lượt sinh, 6 lượt đo được, cả 6 đều dưới D5. Không có câu được phát nên chưa tính được độ chính xác chấm mù cho Senior.

**Ưu tiên đề xuất** là kiểm tra các mẫu kích hoạt `extra_request` bằng dữ liệu đã loại thông tin riêng, phân xử ba câu L1 và rà lại các điều kiện Docker đã mất qua hai lần sửa. Nên giữ ngưỡng D5 khi chưa xác minh được nguyên nhân.

## Phương pháp và chi phí

Đã kiểm tra trùng khớp mã và nội dung cả 20 kịch bản với ba mốc trước. Ma trận v1 dùng `technical-v1`, 10 kỹ năng, 10 TEXT và 10 VOICE, một ca mỗi ô L×D. Chỉ chạy P8–P9, tối đa ba lượt sinh mỗi ca, không chạy bù ca thất bại. Giữ nguyên dữ liệu cũ. Tất cả request ghi nhận đúng `deepseek/deepseek-v4.1-flash-1017`.

- 87 request gồm 46 lượt sinh, 32 lượt quan sát, 8 lượt duyệt phù hợp và 1 lượt sửa lời giải tham chiếu. Chi phí 0,0153252516 USD.
- Tám câu có mã băm mới. Đã xáo trộn và chấm chung trong 1 request theo [AXES](../grade.py), chỉ gửi nội dung hiển thị, không gửi nhãn đích, seniority hay điểm nội bộ. Chi phí 0,00016844 USD.
- **Tổng 88 request, 0,0154936916 USD** theo usage. P6–P7 dùng 91 request với chi phí 0,01252612408 USD. Đợt này ít hơn 3 request nhưng chi phí cao hơn khoảng 23,7%.

Mỗi phiên bản chỉ chạy một lần. Cùng model sinh và chấm ở các ngữ cảnh riêng. Mỗi cấp tương ứng một D cố định. Mẫu nhỏ và chưa có chấm độc lập của chuyên gia nên chưa thể quy chênh lệch cho riêng P8 hay P9.

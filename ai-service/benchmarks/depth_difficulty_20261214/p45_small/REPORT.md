# So sánh P4–P5 với P3 trên 20 ca · 14/12/2026

**P4–P5 phát thêm một câu nhưng giảm một ca đúng cả hai trục.** Cả bốn ca Senior vẫn không phát được đề. Trong tám ca D4–D5, cả hai phiên bản chỉ có Docker L4–D4 đúng cả hai trục.

[Kết quả theo L, D, cấp và kỹ năng](strata.md) · [Chỉ số ghép cặp](metrics.json) · [Mốc P3](../p3_small/REPORT.md)

## Cùng 20 đầu vào

| Chỉ số | P3 | P4–P5 |
|---|---:|---:|
| Phát được câu | 8/20 (40%) | 9/20 (45%) |
| Đúng L trên số câu được phát | 8/8 (100%) | 9/9 (100%) |
| Đúng D trên số câu được phát | 6/8 (75%) | 5/9 (55,6%) |
| Đúng cả hai trên toàn bộ ca | 6/20 (30%) | 5/20 (25%) |
| Đúng D trên 7 ca cả hai phiên bản đều phát được | 5/7 (71,4%) | 4/7 (57,1%) |
| Phát được câu D4 | 1/4 | 2/4 |
| Phát được câu D5 | 0/4 | 0/4 |

Tất cả câu phát được đều đã chấm mù. Cột “đúng” dưới đây yêu cầu L và D cùng khớp tuyệt đối. Mỗi cấp có bốn đầu vào, một ca mỗi L.

| Cấp | P3 phát | P4–P5 phát | P3 đúng | P4–P5 đúng |
|---|---:|---:|---:|---:|
| Intern | 1 | 0 | 1 | 0 |
| Fresher | 2 | 3 | 1 | 2 |
| Junior | 4 | 4 | 3 | 2 |
| Middle | 1 | 2 | 1 | 1 |
| Senior | 0 | 0 | 0 | 0 |

- **Thêm hai ca** gồm Redis L3–D2 đúng cả hai trục và React L1–D4 chỉ đạt L1–D2 khi chấm mù.
- **Mất một ca** là HTTP L2–D1. P3 đã đúng cả hai. P4–P5 bị đánh giá quá khó, lặp đề rồi lệch hành vi.
- **Trong bảy ca cùng phát**, React L3–D3 từ đúng chuyển thành L3–D2. PostgreSQL, Git, JavaScript và Docker vẫn đúng cả hai. SQL L1–D2 và Redis L1–D3 vẫn quá dễ.
- Mười ca còn lại đều không phát được đề ở cả hai bản.

## Phân tích theo mục tiêu P4 và P5

### P4 · Nhóm Senior

| Ca | Các lần đo nội bộ P4–P5 theo thứ tự | Trở ngại khác trong ba lượt sinh |
|---|---|---|
| Python L1–D5 | L1–D3 (3,45) | Hai lượt đầu sai cấu trúc JSON |
| Docker L2–D5 | L2–D3 (3,05) → L2–D3 (2,95) → L1–D3 (2,70) | Lượt cuối chuyển từ áp dụng sang giải thích |
| Java L3–D5 | L3–D3 (3,45) | Lượt đầu thiếu liên hệ JD, lượt cuối lặp đề |
| HTTP L4–D5 | L4–D4 (4,10) → L4–D4 (3,65) | Lượt cuối sai cấu trúc JSON |

Bốn ca Senior có tổng cộng 12 lượt sinh. Bảy lượt đo được L và D, không lượt nào đạt D5. Năm lượt còn lại bị chặn trước khi đo. Vì chưa có đề phát ở nhóm này, độ chính xác chấm mù Senior chưa xác định.

### P5 · Hiệu quả sửa

Trong 10 cặp đo nội bộ liên tiếp, 2 cặp đưa D về đích và giữ đúng L, 8 cặp vẫn sai D. Ba cặp mất L đã đúng gồm HTTP L2–D1, SQL L3–D1 và Docker L2–D5. P3 có 3/13 cặp sửa đúng D và không cặp nào mất L. Số cặp phụ thuộc vào các lần sinh qua được kiểm tra cấu trúc. Đây là phép đo nội bộ và có thể gồm cả lần dựng lại tình huống.

Hai ca P4–P5 được nội bộ xác nhận sửa D thành công là Git L2–D3 và React L1–D4. Chấm mù chỉ xác nhận Git. React được nâng từ 3,45 lên 3,50 ở lần đo nội bộ, vừa chạm D4, nhưng chấm mù chỉ đạt D2.

### Điểm cần kiểm tra trước khi đổi thang

Cả 4 câu bị chấm lệch đều quá dễ. Cả 3 câu L1 phát được đều nằm trong nhóm này. Nên kiểm tra sự khác biệt giữa mức kiến thức do bộ duyệt nội bộ gán và yêu cầu tối thiểu để trả lời. Với D5, ưu tiên kiểm tra lý do đề mất điều kiện quyết định khi sửa, đồng thời kiểm soát việc chuyển hành vi ngoài ý muốn.

## Phương pháp và chi phí

Đã kiểm tra trùng khớp toàn bộ 20 mã và nội dung kịch bản với nhật ký của [đợt P3](../p3_small/REPORT.md). Cả hai dùng ma trận v1, `technical-v1`, 10 kỹ năng, 10 TEXT và 10 VOICE. Mỗi ô L×D có một ca. Giữ nguyên ba lượt sinh tối đa. Dùng lại phiếu chấm P3 cho mốc cũ. Chín đề mới có mã băm nội dung khác P3 nên được chấm chung trong một request, theo cùng hướng dẫn [AXES](../grade.py), không gửi cặp đích, cấp, nhận xét hay điểm nội bộ.

Đã dùng **86 request OpenRouter** trên `deepseek/deepseek-v4.1-flash-1017` gồm 85 request sinh và duyệt (0,0128220208 USD) và 1 request chấm mù (0,0001781 USD). Tổng chi phí ghi nhận **0,0130001208 USD**. Đợt này không gọi lại model cho P3.

Mẫu nhỏ và chỉ chạy một lần mỗi phiên bản. Cùng model sinh và chấm trong các ngữ cảnh riêng. Chưa có nhãn chuyên gia. Kết quả mô tả lần chạy này, chưa tách được ảnh hưởng của thay đổi mã khỏi biến thiên của model.

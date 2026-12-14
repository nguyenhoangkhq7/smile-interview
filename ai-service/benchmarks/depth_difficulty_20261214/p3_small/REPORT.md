# Kết quả 20 ca sau P0–P3 · 14/12/2026

**Có 6/20 ca phát được câu đúng cả hai trục.** Tỷ lệ này tăng từ 1/20 ở PR 12 và bằng PR 8–9. Trong 8 câu phát được, 8 câu đúng Depth và 6 câu đúng Difficulty. Còn 12 ca không phát được đề, gồm toàn bộ 4 ca Senior. Chưa đủ cơ sở để kết luận hệ thống đã đáp ứng mọi cấp.

[Bảng theo nhóm và 20 ô L×D](strata.md) · [Chỉ số ghép cặp](metrics.json)

## Phương pháp

Dùng bộ `small` cố định của P3 gồm 10 kỹ năng, 10 TEXT và 10 VOICE, 4 ca mỗi cấp và 1 ca mỗi cặp L×D. Chạy ma trận v1 với `--dimension-profile` trên cả 20 ca, giữ tối đa ba lần sinh như luồng hiện hành. Ca Java đầu tiên nằm trong 20 ca và chỉ chạy một lần theo mã ca. Dữ liệu cũ được ghép theo cùng mã, kỹ năng, JD, hành vi, kênh, dạng câu, cấp và cặp mục tiêu. Các ca không phát được câu vẫn nằm trong mẫu số 20.

DeepSeek `deepseek/deepseek-v4.1-flash-1017` sinh và duyệt nội bộ. Sau đó cùng model chấm mù trong một ngữ cảnh riêng, dùng tiêu chí [AXES](../grade.py) như dữ liệu cũ, chỉ nhận nội dung công khai và mã thứ tự. Nhãn được ghép lại bằng mã băm nội dung. Người chấm mù không nhận L, D mục tiêu, nhận xét nội bộ hay cấp ứng viên. Kết quả này đo mức khớp theo cùng một model. Chưa có đối chứng chuyên gia. Ma trận dùng blueprint cố định và chỉ đo câu mở đầu.

## So sánh cùng 20 đầu vào

| Phiên bản | Phát được | Đúng L | Đúng D | Đúng cả hai | Đúng cả hai / 20 | Request sinh và duyệt |
|---|---:|---:|---:|---:|---:|---:|
| [PR 8–9](../pr89/REPORT.md) | 15/20 | 13/15 | 7/15 | 6/15 | 30% | 72 |
| [PR 12](../pr12/REPORT.md) | 5/20 | 5/5 | 1/5 | 1/5 | 5% | 240 |
| P0–P3 | 8/20 | 8/8 | 6/8 | 6/8 | 30% | 86 |

- So với PR 12, đúng D trên các đề được phát tăng từ 20% lên 75%. Hai phiên bản chỉ có 3 ca cùng phát được đề. Trên đúng 3 ca này, cả hai đều đúng L cả 3 lần. PR 12 đúng D ở Docker, P3 đúng thêm PostgreSQL và React. P3 phát thêm 5 ca và mất 2 ca Python L3–D4, HTTP L4–D5.
- PR 8–9 phát được cả 8 ca mà P3 phát được. Trên 8 ca này, PR 8–9 đúng L 7 lần, đúng D 5 lần và đúng cả hai 4 lần. P3 đúng cả hai 6 lần nhưng mất 7 ca còn lại, nên tổng số ca đúng cả hai trên 20 giữ nguyên.
- Mốc [31,6%](../paired_fix/REPORT.md) là 6/19 đề trong một lượt chạy dở khác. Không mã nào trong 32 ca hoàn tất của lượt đó trùng với bộ 20 ca này. Không dùng tỷ lệ đó để tính mức tăng.

## Các điểm cần sửa

| Cấp | Số ca | Phát được | Đúng L | Đúng D | Đúng cả hai / số ca |
|---|---:|---:|---:|---:|---:|
| Intern | 4 | 1 | 1/1 | 1/1 | 1/4 |
| Fresher | 4 | 2 | 2/2 | 1/2 | 1/4 |
| Junior | 4 | 4 | 4/4 | 3/4 | 3/4 |
| Middle | 4 | 1 | 1/1 | 1/1 | 1/4 |
| Senior | 4 | 0 | — | — | 0/4 |

**Hai bất đồng đều ở L1.** SQL Fresher hỏi về đơn hàng không có thanh toán khi dùng LEFT JOIN. Nội bộ đo 1,70 và chọn D2, chấm mù chọn D1. Redis Junior hỏi tác dụng của KEEPTTL khi SET. Nội bộ đánh giá kiến thức ở mức 4/5 và tính 3,05 tương ứng D3, chấm mù chọn D1 vì chỉ cần nhớ một quy tắc. Cần kiểm tra mức kiến thức cần dùng trong câu trả lời tối thiểu trước khi thay đổi trọng số. Hai ví dụ này chưa đủ để hiệu chỉnh thang.

**12 ca không phát được đề.** Theo lượt đo L/D cuối cùng có sẵn, 5 ca quá dễ, 3 ca quá khó, 1 ca sai hành vi và 3 ca không có số đo. Cách phân nhóm này không khẳng định lỗi ở lần sinh cuối cùng. Có thể có lỗi định dạng, độ dài VOICE hoặc lặp đề sau lần đo cuối.

- Senior D5 có Python L1 dừng ở D4, Docker L2 từ D3 xuống D2, HTTP L4 giữ D4 qua ba lần và Java L3 thiếu liên hệ JD hoặc sai định dạng trước khi đo.
- Các lần sửa có 13 cặp đo liên tiếp. D trở về đích ở 3 cặp, gồm 2 cặp đồng thời sửa L và 1 cặp giữ nguyên L đúng. D vẫn sai ở 10 cặp. Chỉ số này dựa trên duyệt nội bộ, có thể bao gồm lần sinh lại hoàn toàn.
- Ưu tiên kiểm tra vì sao lượt sửa D5 không thêm được điều kiện quyết định đáp án, sau đó đối chiếu cách chấm L1 trên câu chuẩn. Giữ tiêu chí khớp chính xác cả hai trục. Không suy rộng từ một ca mỗi ô.

## Chi phí và tái lập

Đã dừng gọi API sau 86 request sinh và duyệt thành công, 2 lượt thử chấm không lưu được kết quả và 1 request chấm mù gộp 8 câu thành công. Tổng cộng 89 lượt thử trên trần 144. Hai lượt thử không có dữ liệu thanh toán. Chi phí ghi nhận là **0,01881626544 USD** gồm 0,01865606544 USD cho sinh và duyệt, 0,0001602 USD cho chấm mù thành công. Không chạy lại model trên các bản cũ.

Báo cáo ghi nhận kết quả của phiên bản P3 dùng thang D1–D5. Để tái lập phép so sánh cần mã P3 và nhật ký gốc của ba đợt chạy. Kho mã hiện tại lưu [số liệu tổng hợp](metrics.json) và [kết quả theo nhóm](strata.md).

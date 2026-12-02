# Sửa và kiểm chứng câu hỏi thích ứng của Module 3

## Các lỗi đã sửa

- Khi câu hỏi dùng một mốc đánh giá, Module 3 dựa vào một nhận định có dẫn chứng và dùng chính nhận định đó để ghi kết quả kiểm tra mốc. Luồng nhiều yêu cầu vẫn kiểm tra từng phần. Khi ứng viên đã chứng minh đủ mốc, chính sách có thể mở nhánh đào sâu. Khi ứng viên trả lời một phần, câu làm rõ nhận đúng chi tiết còn thiếu. [Luồng chấm](../../ai-service/adaptive_questioning/evidence/workflow.py) · [Xử lý bằng chứng](../../ai-service/adaptive_questioning/evidence/requirements.py)
- Câu tiếp nối dùng mốc của độ khó được giao. Mốc cao hơn chỉ xuất hiện khi sinh và duyệt câu đào sâu. Câu xác minh mâu thuẫn yêu cầu chọn và giải thích một quyết định trong tình huống phân biệt hai lời khai. Các lỗi nhiều nhiệm vụ, sai độ khó và thiếu bằng chứng ở câu tiếp nối phải qua sửa hoặc sinh lại. [Hướng dẫn sinh câu](../../ai-service/adaptive_questioning/evidence/mode_strategy.py) · [Kiểm tra đề](../../ai-service/adaptive_questioning/evidence/question_validation.py)
- Câu chẩn đoán kiểm tra một tiền đề bằng câu mở và chặn các thuật ngữ lời giải chưa xuất hiện trong đề hay câu trả lời. Câu hỏi hành vi mời ứng viên kể một tình huống tương đương khi họ chưa đưa ra ví dụ cá nhân. Dạng hỏi của blueprint cũ được chuyển sang giải thích kỹ thuật khi nhiệm vụ JD chỉ yêu cầu làm quen với công nghệ. Bài native UI bám nền tảng của tiêu chí đã khóa. [Chính sách điều phối](../../ai-service/adaptive_questioning/evidence/assessment.py) · [Blueprint đã lưu](../../ai-service/adaptive_questioning/evidence/planning.py)

## Cách đối chiếu

Hai tập dữ liệu có cùng SHA-256 giữa lượt đo và bản lưu. Bộ gốc chạy luồng xác minh CV/JD với năm worker. Bộ bổ sung chạy ba worker trên các snapshot câu hỏi và lịch sử cố định. Tôi chấm lại hai bộ đầu ra trước và sau sửa bằng cùng rubric với Gemini 3.1 Flash Lite và GPT-4.1 mini. Các ca có kỳ vọng cố định kiểm tra trực tiếp hành động, tiêu chí, độ sâu, quyết định dừng và kết quả test mã. Các điểm nội dung dùng kết quả đồng thuận và ghi lại những đánh giá đã đối chiếu thủ công.

Các lỗi thực thi tính là không đạt. Ca dừng đúng được tính vào hành động và điểm tổng. Ba tiêu chí nội dung bỏ qua ca dừng đúng, nên mẫu số có thể thay đổi giữa hai lượt. [Số liệu trước sửa của 100 ca](../../artifacts/module3-adaptive-fix-2026-12-02/baseline-review/original_combined_summary.json) · [Số liệu trước sửa của 23 ca](../../artifacts/module3-adaptive-fix-2026-12-02/baseline-review/supplement_combined_summary.json)

## Kết quả trước và sau theo tiêu chí

| Tiêu chí | 100 ca gốc trước | 100 ca gốc sau | 23 ca bổ sung trước | 23 ca bổ sung sau |
|---|---:|---:|---:|---:|
| Chọn đúng bước tiếp theo | 95/100 | 98/100 | 22/23 | 23/23 |
| Bám sát ngữ cảnh | 92/96 | 93/95 | 16/16 | 16/16 |
| Chất lượng câu hỏi | 91/96 | 92/95 | 13/16 | 15/16 |
| Giá trị của lượt hỏi | 92/96 | 91/95 | 14/16 | 16/16 |
| **Đạt đồng thời mọi tiêu chí áp dụng** | **95/100** | **96/100** | **19/23** | **22/23** |
| Hoàn tất luồng | 97/100 | 98/100 | 23/23 | 23/23 |

Giá trị lượt hỏi ở bộ gốc gần như ngang nhau, từ 95,83% xuống 95,79%. Lượt sau có thêm một ca dừng đúng, khiến mẫu số nội dung giảm từ 96 xuống 95. [Số liệu sau sửa của 100 ca](../../artifacts/module3-adaptive-final-2026-12-02/original_combined_summary.json) · [Số liệu sau sửa của 23 ca](../../artifacts/module3-adaptive-final-2026-12-02/supplement_combined_summary.json)

### Theo nhóm trong bộ gốc

| Nhãn kịch bản | Đạt tất cả trước | Đạt tất cả sau |
|---|---:|---:|
| Đủ bằng chứng | 25/25 | 24/25 |
| Mơ hồ | 24/25 | 23/25 |
| Chưa có kinh nghiệm | 24/25 | 25/25 |
| Mâu thuẫn với CV | 22/25 | 24/25 |

## Đối chiếu các ca đã phát hiện lỗi

| Ca | Trước | Sau |
|---|---|---|
| Đào sâu | Nhận định bằng văn bản nói đạt nhưng trạng thái báo thiếu bằng chứng, sinh `CLARIFY` L3 | Ghi `AT_TARGET`, sinh `PROBE_DEEPER` L4 về cách khôi phục lưu lượng và đánh đổi |
| SQL, trả lời đúng dù chưa làm thực tế | Thêm yêu cầu quyết định có sửa truy vấn | Chỉ hỏi kết quả tổng của các nhóm có NULL |
| Quay về mức mục tiêu sau chẩn đoán | Gắn L3 nhưng đòi phân tích đánh đổi của L4 | Hỏi một cơ chế ngắt và thăm dò phục hồi ở L3 |
| Xác minh mâu thuẫn | Gợi trước cách ngắt rồi yêu cầu chống dồn tải | Nhắc hai cách đã nêu và yêu cầu chọn cách áp dụng cho một tình huống, kèm lý do |
| Gốc 008 | Dùng câu chẩn đoán dưới nhãn `CLARIFY` L4 | Định tuyến `ASK_EASIER` L3 và đặt câu hỏi mở về cách cô lập ảnh hưởng |
| Gốc 023, 092, 094 | Lỗi nhận blueprint ở 023 và lỗi sinh câu tiếp theo ở 092, 094 | Cả ba hoàn tất. Ca 023 dùng dạng giải thích kỹ thuật. Ca 094 chỉ yêu cầu một user story |
| Gốc 082 | Hỏi chi tiết của một sự cố ứng viên chưa kể | Chuyển sang `FOLLOW_UP`, nhưng câu vẫn yêu cầu trải nghiệm cá nhân và hỏi thêm kết quả. Ca chưa đạt về nội dung |

Trong lượt sau, ca 033 và 036 hết lần sinh lại ở câu hỏi SwiftUI tiếp theo. Ca 034 giữ đúng nền tảng SwiftUI nhưng hỏi về tiêu đề màn hình thay cho phần hiển thị danh sách cần xác minh. Ở bộ bổ sung, ca diễn đạt lại đáp án SQL hỏi vì sao hai nhóm có kết quả khác nhau khi áp dụng `HAVING`, dù tổng nhóm thứ hai chưa được nêu. Đây là ca duy nhất trong bộ bổ sung sau sửa chưa đạt đồng thời mọi tiêu chí. [Đầu ra 100 ca sau sửa](../../artifacts/module3-adaptive-final-2026-12-02/original_runs.jsonl) · [Đầu ra 23 ca sau sửa](../../artifacts/module3-adaptive-final-2026-12-02/supplement_runs.jsonl) · [Các đánh giá đã đối chiếu](../../artifacts/module3-adaptive-final-2026-12-02/adjudications.json)

## Kiểm chứng và giới hạn

- 537 kiểm thử phỏng vấn thích ứng đạt và 3 ca được bỏ qua theo cấu hình. [Log kiểm thử](../../artifacts/module3-adaptive-final-2026-12-02/pytest.log)
- Bộ 100 ca sinh lại câu đầu nên tình huống cụ thể có thể đổi dù câu trả lời kịch bản giữ nguyên. Mỗi bộ chỉ có một lượt sinh được dùng để đối chiếu. Bộ 23 ca giữ cố định câu đã hỏi, câu trả lời và lịch sử để quan sát trực tiếp các nhánh được sửa.
- Cấu hình hai lượt có cùng tuyến chính và dự phòng, nhưng tỷ lệ dùng tuyến thực tế khác nhau. Bộ 100 ca có 466/659 lượt gọi qua tuyến dự phòng trước sửa và 6/732 sau sửa. Vì vậy chênh lệch trên bộ gốc phản ánh cả phiên bản mã và điều kiện mô hình trong hai lượt đo. [Mã cố định của lượt sau](../../artifacts/module3-adaptive-final-2026-12-02/source_hashes.json)

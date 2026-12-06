# Đánh giá câu hỏi thích ứng của Module 3

Ngày 02/12/2026, Module 3 đạt đồng thời các tiêu chí áp dụng ở **95/100 ca gốc** và **19/23 ca bổ sung**. Bộ bổ sung giữ câu hỏi trước cố định để đo phản ứng với những câu trả lời khác nhau và kiểm tra các nhánh cần lịch sử nhiều lượt.

## Rà độ bao phủ bộ 100 ca

| Phạm vi | Kết quả rà |
|---|---|
| CV và JD | 100 cặp mô phỏng, 10 JD, 31 kỹ năng. Có 50 ca CV chỉ nêu một phần chi tiết, 25 ca có bằng chứng mạnh và 25 ca thiếu bằng chứng CV. |
| Câu trả lời | Mỗi nhóm đủ bằng chứng, mơ hồ, chưa có kinh nghiệm và mâu thuẫn với CV có 25 ca theo nhãn ban đầu. Mỗi cặp CV–JD chỉ có một câu trả lời kịch bản. |
| Độ sâu và phạm vi | 49 ca L2, 29 ca L3 và 22 ca L4. Mỗi ca có một mục tiêu, trong đó 62 ca có hai tiêu chí và 38 ca có một tiêu chí. |
| Lượt được quan sát | Luồng Text với một câu đầu do Module 3 sinh và tối đa một chuyển tiếp sau khi nộp câu trả lời. Chế độ đào sâu được tắt theo cấu hình benchmark gốc. |

Bộ gốc phù hợp để rà một diện rộng kỹ năng và câu hỏi Text. Để đo khả năng thích ứng có kiểm soát, tôi thêm 23 ca bao phủ cặp trả lời cùng ý diễn đạt khác nhau, trả lời ngắn đúng, trả lời dài mơ hồ, sai kiến thức, thiếu kinh nghiệm, mức nền L1, chuyển kỹ năng, trở về độ sâu mục tiêu sau chẩn đoán, xác minh và giải quyết mâu thuẫn qua lịch sử, đào sâu, dừng theo ngân sách hoặc vì không tiến triển, sửa mã sau test lỗi và đầu vào Voice dạng bản chép lời. [Bộ gốc](../../ai-service/adaptive_questioning/optimization/results/module3_100_cases.json) · [23 ca bổ sung và kỳ vọng](../../ai-service/adaptive_questioning/optimization/module3_adaptive_supplement.json)

## Kết quả theo tiêu chí

| Tiêu chí | 100 ca gốc | 23 ca bổ sung |
|---|---:|---:|
| Chọn đúng bước tiếp theo | 95/100 | 22/23 |
| Bám sát ngữ cảnh | 92/96 | 16/16 |
| Chất lượng câu hỏi | 91/96 | 13/16 |
| Giá trị của lượt hỏi | 92/96 | 14/16 |
| **Đạt đồng thời mọi tiêu chí áp dụng** | **95/100** | **19/23** |

Các tỷ lệ tính lỗi thực thi là ca không đạt. Bốn ca dừng đúng ở bộ gốc và bảy ca ở bộ bổ sung được tính vào quyết định bước tiếp theo và điểm tổng. Ba tiêu chí về nội dung dùng mẫu số còn lại. Bộ gốc hoàn tất luồng ở 97/100 ca và bộ bổ sung hoàn tất ở 23/23 ca. [Tổng hợp 100 ca](../../artifacts/module3-adaptive-2026-12-02/original_combined_summary.json) · [Tổng hợp 23 ca](../../artifacts/module3-adaptive-2026-12-02/supplement_combined_summary.json)

### Theo nhóm trong bộ gốc

| Nhãn khi dựng ca | Đúng bước tiếp theo | Bám ngữ cảnh | Chất lượng | Giá trị | Đạt tất cả |
|---|---:|---:|---:|---:|---:|
| Đủ bằng chứng | 25/25 | 21/21 | 21/21 | 21/21 | 25/25 |
| Mơ hồ | 24/25 | 24/25 | 24/25 | 24/25 | 24/25 |
| Chưa có kinh nghiệm | 24/25 | 24/25 | 24/25 | 24/25 | 24/25 |
| Mâu thuẫn với CV | 22/25 | 23/25 | 22/25 | 23/25 | 22/25 |

Điểm dựa trên câu trả lời thực tế so với câu Module 3 sinh. Trong 25 ca gắn nhãn đủ bằng chứng, 12 ca vẫn được hỏi tiếp ở tiêu chí đầu. Các câu trả lời kịch bản đã được viết trước khi câu hỏi đầu xuất hiện. Trong 97 hội thoại hoàn tất, có 18 ca được ít nhất một bộ chấm đánh dấu có lệch giữa nội dung câu trả lời và câu hỏi thực tế. Đọc các nhãn nhóm như cách phân tầng dữ liệu. [Đầu ra 100 ca](../../artifacts/module3-adaptive-2026-12-02/original_runs.jsonl)

### Các hành vi đáng chú ý

- Với cùng đề SQL, câu truy vấn đúng và bản diễn đạt tương đương đều chuyển sang tiêu chí về NULL. Câu trả lời chỉ nêu cách tính tổng dẫn đến câu làm rõ bước lọc. Câu trả lời lọc từng dòng thay cho lọc nhóm dẫn đến câu chẩn đoán L1.
- Ca đào sâu đã nêu ngưỡng lỗi, cách ngắt lời gọi và giới hạn lượt thăm dò. Nhận xét nội bộ ghi phù hợp mốc mục tiêu, nhưng kết quả chấm vẫn để trạng thái thiếu bằng chứng. Câu tiếp theo là `CLARIFY` L3 trong khi kỳ vọng `PROBE_DEEPER` L4.
- Ba ca bổ sung khác chọn đúng bước nhưng câu tiếp theo vượt phạm vi. Một ca yêu cầu thêm quyết định sửa truy vấn SQL. Ca trở về L3 yêu cầu phân tích đánh đổi vốn thuộc L4. Ca xác minh mâu thuẫn gợi trước hướng xử lý và thêm yêu cầu chống dồn tải.
- Trong bộ gốc, ca 023 dừng ở khâu nhận Blueprint do dạng hỏi chưa bao phủ nhiệm vụ JD. Hai ca 092 và 094 hết lượt sinh lại khi tạo câu tiếp theo. Ca 008 dùng câu chẩn đoán kiến thức nền nhưng vẫn gắn `CLARIFY` L4. Ca 082 hỏi về dấu hiệu log của một tình huống ứng viên vừa nói do nhóm khác xử lý.

[Đầu ra 23 ca](../../artifacts/module3-adaptive-2026-12-02/supplement_runs.jsonl) · [Đối chiếu từng ca](../../artifacts/module3-adaptive-2026-12-02/adjudications.json)

## Cách đo và phạm vi kết luận

- Luồng đầy đủ có đối chiếu CV/JD chạy một lần trên 100 ca. Các ca bổ sung bắt đầu từ snapshot cố định có tiêu chí, câu hỏi và lịch sử đã định trước. Bản ghi của ca chuyển kỹ năng được chạy lại sau khi sửa fixture để có dạng hỏi của mục tiêu kế tiếp.
- Hai bộ chấm `google/gemini-3.1-flash-lite` và `openai/gpt-4.1-mini` đánh giá nội dung. Tôi đối chiếu tám ca gốc có điểm khác nhau và đọc lại câu hỏi của các ca bổ sung. Quyết định bước tiếp theo ở bộ bổ sung dựa trên hành động, tiêu chí, độ sâu, tình trạng dừng và kết quả chạy test mã theo kỳ vọng đã ghi. Các điểm nội dung chưa được đối chiếu thủ công chỉ đạt khi hai bộ chấm cùng đồng ý.
- Telemetry của lượt gốc ghi `openrouter/deepseek/deepseek-v4.1-flash-1017` ở tuyến chính và `deepseek/deepseek-flash` ở tuyến dự phòng. Kết quả mô tả workspace và các tuyến đã chạy tại thời điểm đo. Các sửa đổi đồng thời trong workflow và xác minh CV xuất hiện sau khi các lượt sinh câu kết thúc.
- Hai tập dùng dữ liệu tổng hợp. Hai ca Voice bắt đầu từ văn bản chép lời. Điểm coding ở bộ gốc dựa vào câu hỏi đã ghi, còn hai ca bổ sung chạy mã Python đã nộp. Giá trị lượt hỏi được chấm theo bằng chứng mà câu hỏi có thể thu thập. Kết quả chưa đo bằng câu trả lời của ứng viên thật ở lượt sau.

[Mã chạy và chấm bộ bổ sung](../../ai-service/adaptive_questioning/optimization/benchmark_module3_adaptivity.py) · [Điểm Gemini](../../artifacts/module3-adaptive-2026-12-02/original_audit.jsonl) · [Điểm GPT-4.1 mini](../../artifacts/module3-adaptive-2026-12-02/original_second_audit.jsonl)

# Đánh giá PR 8 và PR 9 · 14/12/2026

**PR 8 cải thiện khả năng tạo blueprint. PR 9 giữ hành vi L tốt hơn nhưng chưa giải quyết được độ khó, nhất là ở Senior. Khuyến nghị tiếp tục thử nghiệm có kiểm soát.**

[Chỉ số chi tiết](metrics.json) · [Báo cáo trước](../REPORT.md)

## Thay đổi và kiểm chứng

- [PR 8](../../../adaptive_questioning/evidence/rubric_calibration.py) tạo danh sách các tổ hợp vai trò, L và D được phép cho từng mục tiêu. Probe chẩn đoán mới chỉ giảm một trục. JD giới hạn cơ bản sẽ không có probe mở rộng. Probe tùy chọn sai cặp, sai trường, trùng ID hoặc không khớp anchor mở rộng bị loại và ghi sự kiện. Hệ thống vẫn tạo TARGET từ tiêu chí, kiểm tra ngưỡng JD, xác thực lại toàn bộ mục tiêu và gửi duyệt. Không tự đổi nhãn probe, không cho phép TARGET thứ hai. Blueprint đã công bố tiếp tục tuân thủ hợp đồng cũ.
- [PR 9](../../../adaptive_questioning/evidence/question_calibration.py) dùng hành vi riêng cho mỗi L và hướng dẫn về dữ kiện, giả định, tính tự chủ riêng cho mỗi D. Trong 20 ô, model nhận một ví dụ đúng đích và một ví dụ cùng L ở D liền kề để phân biệt. [Đầu vào DSPy](../../../adaptive_questioning/evidence/dspy_modules.py) theo biến thể đang hỏi, kể cả hỏi đơn giản hơn và sinh lại. Câu làm rõ, STAR và luồng cũ không nhận ví dụ kỹ thuật mới.
- Bộ test `tests_adaptive_questioning` hoàn tất với **1.029 test qua**, không bỏ qua, 3 cảnh báo. Đã bật cả ba ca hội thoại trực tiếp. [Test probe](../../../tests_adaptive_questioning/test_calibrated_probes.py) và [test prompt](../../../tests_adaptive_questioning/test_question_patterns.py) kiểm tra biên L/D, điều kiện duyệt, 20 ô, kênh, retry và routing. Test cũ về probe sai cặp chuyển sang kiểm tra TARGET giả mạo. Test mới xác nhận bản nháp được loại probe sai nhưng dữ liệu công bố sai vẫn bị từ chối.
- Biên dịch lại DSPy ngoại tuyến bằng `python -m adaptive_questioning.optimization.compiler --all --extended`. Bốn tệp module có cùng mã băm như trước khi sửa PR 9. Manifest nhận fingerprint mới. Không đổi cờ triển khai, backend hoặc dữ liệu ứng viên.

## Từ JD đến câu đầu

| Chỉ số | Cũ | PR 0–7 | PR 8–9 |
|---|---:|---:|---:|
| Tạo blueprint | 33/40 | 21/40 | **36/40** |
| Phát câu đầu | 32/40 | 12/40 | **26/40** |
| Đúng L trong số đã phát | 87,5% | 75,0% | 88,5% |
| Đúng D trong số đã phát | 37,5% | 25,0% | 42,3% |
| Đúng cả hai trên tổng lượt | 12/40 | 3/40 | **11/40** |
| p95 khi có câu | 17,87 s | 62,22 s | 31,82 s |

PR 8–9 tạo đúng D ở 36/36 blueprint đã tạo và đúng L ở 35/36. Bốn lỗi tạo blueprint đều thuộc SQL JOIN. Sau khi có blueprint, 10/36 lượt tiếp tục thất bại trong khâu sinh hoặc duyệt câu đầu. Chỉ 9/40 tình huống có đủ câu ở cả PR 0–7 lẫn PR 8–9 nên cần thận trọng khi so sánh tỷ lệ có điều kiện.

| Cấp | Phát PR 0–7 → PR 8–9 | Khớp cả hai PR 0–7 → PR 8–9 |
|---|---:|---:|
| Intern | 0 → 6/8 | 0 → 4/8 |
| Fresher | 5 → 5/8 | 2 → 3/8 |
| Junior | 2 → 5/8 | 0 → 1/8 |
| Middle | 3 → 5/8 | 1 → 2/8 |
| Senior | 2 → 5/8 | 0 → 1/8 |

**Docker cơ bản** tăng từ 0/5 lên 5/5 câu, đều L1-D1. Đây là JD có giới hạn rõ và là ca Senior duy nhất đạt cả hai trong bộ từ JD. Ngoài Docker, PR 8–9 khớp cả hai ở 6/35 lượt. Java Collections có 15/15 blueprint, 8 câu phát được và 2 câu đúng L/D. Redis phát 4/5, tất cả được chấm D4. Các tình huống lặp lại dùng chung JD nên 40 lượt không đại diện cho 40 JD độc lập.

## Ma trận kiểm soát

Dùng 10 kỹ năng × 4 mức L × 5 mức D × 3 lượt, gồm hai lượt văn bản và một lượt theo chế độ thoại, toàn bộ bằng tiếng Việt. Giữ nguyên JD, mức thành thạo, hành vi, kênh, mode, tiêu chí và thứ tự lấy mẫu trong mỗi nhóm. Ma trận này bắt đầu từ blueprint dựng sẵn, vì thế đo trực tiếp hơn hiệu quả của PR 9.

| Chỉ số | Cũ | PR 0–7 | PR 8–9 | Ngưỡng |
|---|---:|---:|---:|---:|
| Phát được | 572/600 | 523/600 | **483/600** | — |
| Đúng L trên câu phát | 89,0% | 81,8% | **92,8%** | ≥95% |
| Đúng D trên câu phát | 21,5% | 32,7% | **32,3%** | ≥90% |
| Đúng cả hai trên câu phát | 19,4% | 25,4% | **30,4%** | — |
| Đúng cả hai trên mọi lần thử | 111/600 | 133/600 | **147/600** | — |
| Cặp liền kề tăng D | 16,8% | 38,3% | **38,3%** | ≥90% |
| Bám JD theo DeepSeek | 99,1% | 99,8% | 99,8% | ≥95% |
| Khớp rubric theo DeepSeek | 99,7% | 99,8% | 100% | ≥95% |
| p95 khi có câu | 9,41 s | 21,15 s | 13,80 s | — |
| USD mỗi câu phát, gồm chi phí lượt lỗi | 0,000255 | 0,000586 | 0,000708 | — |

Trên 451 tình huống mà cả PR 0–7 và PR 8–9 đều phát được, tỷ lệ đúng L tăng 10,64 điểm phần trăm, D giảm 2,22 điểm và cả hai tăng 3,77 điểm. Khoảng bootstrap 95% theo cụm kỹ năng lần lượt là [+7,56, +13,26], [−6,10, +1,32] và [+0,45, +7,16]. Tính cả lượt lỗi, đúng cả hai tăng 2,33 điểm [−0,50, +5,17]. Chỉ có 10 cụm nên đây là ước lượng tham khảo. Trên 321 cặp liền kề có đủ dữ liệu ở hai phiên bản, số cặp xếp đúng chỉ tăng từ 123 lên 124. Hòa tính là chưa phân biệt được.

| Cấp | Phát PR 8–9 | Đúng L trước → sau | Đúng D trước → sau | Cả hai trên 120 lượt trước → sau |
|---|---:|---:|---:|---:|
| Intern · D1 | 99 | 94,1 → 96,0% | 33,3 → 42,4% | 32 → 39 |
| Fresher · D2 | 110 | 89,8 → 96,4% | 46,3 → 49,1% | 46 → 51 |
| Junior · D3 | 109 | 73,2 → 95,4% | 50,0 → 32,1% | 31 → 32 |
| Middle · D4 | 85 | 86,9 → 91,8% | 23,4 → 27,1% | 21 → 23 |
| Senior · D5 | 80 | 63,8 → 81,3% | 6,4 → 2,5% | 3 → 2 |

- **Hành vi L2** khớp tăng từ 50,0% lên 82,5%. Số câu L2 bị biến thành L4 giảm từ 45/108 xuống 4/103. L1, L3, L4 mới lần lượt đúng 86,8%, 100% và 98,6%.
- **Senior** có 78/80 câu dưới D5. Chỉ 2 câu đạt D5, cả hai đều L4. Trong cùng lượt văn bản Java Collections L3 `s00-l3-r1`, DeepSeek chấm lần lượt D1, D2, D3, D3, D2 từ Intern đến Senior. Dữ kiện trong đề vẫn chưa đủ để phân biệt Middle và Senior.
- **Khả năng phát câu giảm** ở cả văn bản (346 → 331/400) và thoại (177 → 152/200). Nhóm viết code giữ mức 4/40. Ngoài viết code, số câu phát giảm 519 → 479/560. Trong 117 lượt lỗi, cảnh báo cuối bắt đầu bằng lặp bản nháp ở 26 ca, quá giới hạn thoại ở 19 ca, sai L ở 17 ca và thiếu dẫn chiếu JD ở 15 ca. Một lần thử có thể mang nhiều cảnh báo.
- **Lỗi Java vẫn tồn tại.** Đã chạy ví dụ tối giản trên Java 25. Ít nhất 5 câu từ JD khẳng định sai rằng xóa phần tử áp chót trong các ví dụ cụ thể chắc chắn ném `ConcurrentModificationException`. Các ca `collections-1-3`, `1-4`, `2-1`, `2-2`, `2-4` được đánh dấu trong báo cáo. Trong đó `2-2` vẫn khớp L/D. Không tự sửa điểm model sau kiểm tra.

## Cách chạy và giới hạn

Dùng duy nhất điểm DeepSeek cho ba bản, chấm L và D trong lượt ẩn nhãn riêng, sau đó kiểm tra JD và tiêu chí đích. Cũ là `f0f9665fa4`, PR 0–7 lấy dữ liệu lưu trong [lần chạy trước](../REPORT.md). Không gọi lại hai bản này. Đã xác minh ghép đúng nội dung của từng ca và dùng cùng mã model `deepseek/deepseek-v4.1-flash-1017` trên phản hồi thành công được tính. Mẫu lặp và việc model tự chấm có thể gây thiên lệch. Chưa có đánh giá độc lập của chuyên gia, chưa đánh giá trọn phiên hay kết quả ứng viên.

Lượt đầu PR 8–9 chạy đủ 640 ca. Sau khi thấy đề khó vẫn quá dễ, đã thay hướng dẫn và ví dụ D4–D5, chạy lại toàn bộ 240 ô tương ứng và 40 lượt từ JD. D1–D3 chỉ tham chiếu ví dụ trong D1–D3, giữ lại 360 lượt đó. Luôn dùng toàn bộ lượt mới cho nhóm chạy lại, kể cả lỗi. Một ca SQL `s01-l4-r1-d1` ghi nhận tên rút gọn `deepseek-flash` ở một phản hồi dự phòng, được chạy riêng lại và tính là không phát được. Sau thay thế, lượt đầu có 486/600 câu, 145 câu khớp cả hai. Bộ từ JD lượt đầu có 35 blueprint, 27 câu và 10 câu đúng cả hai. Vì đã xem kết quả để sửa prompt nên cần kiểm chứng trên JD mới trước khi phát hành.

Chi phí API ghi nhận cho các lần chạy benchmark mới và chấm lại khoảng **0,69 USD**. Không gồm test hội thoại, phản hồi không báo chi phí và hạ tầng. Các đợt chạy có tải song song và một số cảnh báo cắt phản hồi, nên độ trễ chỉ mang tính tham khảo.

Khi có đủ nhật ký JSONL gốc, từ `ai-service` chạy `python benchmarks/depth_difficulty_20261214/compare_pr89.py` để kiểm tra nguồn, ghép dữ liệu và tái tạo HTML, CSV, JSON ngoại tuyến. Dùng [run_matrix.py](../run_matrix.py) với `--version v1 --output-dir` trỏ vào thư mục mới, `--suite matrix --workers 16` hoặc `--suite endtoend --workers 4` để đo phiên bản hiện tại. [grade.py](../grade.py) nhận `--run-dir` và `--models deepseek deepfit` để chấm. Chạy lại LLM có chi phí và kết quả có thể khác.

**Ưu tiên tiếp theo** là xử lý lỗi tạo blueprint SQL JOIN, giảm tỷ lệ loại câu thoại và kiểm chứng tính đúng đắn của đề bằng công cụ độc lập. Với D cao, nên đối chiếu các tình huống có ràng buộc cụ thể do chuyên gia xác nhận trước khi thay đổi thêm prompt hoặc ngưỡng duyệt.

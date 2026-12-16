# Câu hỏi có phù hợp với cấp ứng viên?

**14/12/2026 · Tiếng Việt · `deepseek/deepseek-v4.1-flash-1017` · So sánh `f0f9665fa4` với v1 trong workspace**

**Chưa nên bật v1 rộng rãi.** Khi đã có blueprint, v1 giúp phân biệt độ khó tốt hơn, nhưng làm sai hành vi cần hỏi thường xuyên hơn. Khi tự lập blueprint từ JD, v1 chỉ đưa ra được 12 câu đầu trong 40 lượt, trong đó 3 câu khớp cả hai trục. Bản cũ lần lượt đạt 32 và 12. Đây là kết quả của AI service trên dữ liệu tổng hợp, chưa phải kết quả phỏng vấn ứng viên.

[Chỉ số chi tiết](metrics.json)

## 1. Khi đã có blueprint

Cả hai bản được thử 600 lần. Tỷ lệ chất lượng dưới đây tính trên số câu thực sự phát. DeepSeek chấm ẩn nhãn theo **nội dung mà ứng viên thấy**. Đúng L và đúng D yêu cầu khớp chính xác từng trục. Nhãn L/D lưu trên cả 523 câu v1 khớp đích, nhưng nội dung chỉ khớp đồng thời ở 133 câu.

| Chỉ số | Bản cũ | v1 | Ngưỡng đề xuất |
|---|---:|---:|---:|
| Phát được | 572/600 (95,3%) | 523/600 (87,2%) | — |
| Đúng độ sâu L | 509/572 (89,0%) | 428/523 (81,8%) | ≥95% |
| Đúng độ khó D | 123/572 (21,5%) | 171/523 (32,7%) | ≥90% |
| Đúng cả hai trong số đã phát | 19,4% | 25,4% | — |
| Đúng cả hai trong mọi lần thử | 111/600 (18,5%) | 133/600 (22,2%) | — |
| Cấp kế tiếp thực sự khó hơn | 75/446 (16,8%) | 153/399 (38,3%) | ≥90% |
| Bám JD theo model | 99,1% | 99,8% | ≥95% |
| Khớp tiêu chí đích theo model | 99,7% | 99,8% | ≥95% |

So sánh chặt hơn trên **497 tình huống mà cả hai bản đều phát được** cho thấy D tăng 10,06 điểm phần trăm, L giảm 7,04 điểm và cả hai tăng 4,83 điểm. Khoảng bootstrap 95% tương ứng là [+7,63, +12,55], [−11,98, −1,64] và [+2,25, +7,38] điểm. Lấy mẫu lại 3.000 lần theo cụm kỹ năng, chỉ có 10 cụm nên khoảng này mang tính tham khảo. Có 75 ca chỉ bản cũ phát được, 26 ca chỉ v1 phát được, 2 ca cả hai đều lỗi.

### Từng cấp ứng viên

Mỗi cấp có 120 lần thử ở mỗi bản. D1–D5 là đích đặt cho ma trận kiểm soát. JD thực tế có thể hạ đích nếu chỉ yêu cầu kiến thức cơ bản.

| Cấp | Phát cũ → v1 | Đúng L cũ → v1 | Đúng D cũ → v1 | Đúng cả hai cũ → v1 | D trung bình v1 | Nhận xét về v1 |
|---|---:|---:|---:|---:|---:|---|
| Intern · D1 | 114 → 102 | 87,7 → 94,1% | 23,7 → 33,3% | 23,7 → 31,4% | 1,86 | 68 câu quá khó |
| Fresher · D2 | 115 → 108 | 88,7 → 89,8% | 33,0 → 46,3% | 30,4 → 42,6% | 2,30 | 15 quá dễ, 43 quá khó |
| Junior · D3 | 115 → 112 | 92,2 → 73,2% | 27,0 → 50,0% | 20,0 → 27,7% | 2,71 | 40 quá dễ, 16 quá khó |
| Middle · D4 | 116 → 107 | 87,9 → 86,9% | 23,3 → 23,4% | 22,4 → 19,6% | 2,73 | 82 câu quá dễ |
| Senior · D5 | 112 → 94 | 88,4 → 63,8% | 0 → 6,4% | 0 → 3,2% | 3,38 | 88 câu quá dễ |

Trên 399 cặp liền kề đủ dữ liệu của v1, 196 cặp hòa và 50 cặp đảo thứ tự. Chỉ tính 367 cặp mà cả hai bản đều có đủ hai câu, bản cũ xếp đúng 60 cặp và v1 đúng 145. **Junior → Middle** yếu nhất ở v1 trong tập chung, chỉ 27/98 cặp tăng độ khó. Mỗi cặp giữ nguyên kỹ năng, JD, L, mode, kênh và lần lặp. Hòa được tính là không phân biệt được.

### L và D vẫn ảnh hưởng lẫn nhau

Mỗi ô dưới đây là số câu đúng **cả hai** trên số câu phát được của v1. Mỗi ô thử 30 lần.

| Đích | Intern D1 | Fresher D2 | Junior D3 | Middle D4 | Senior D5 | Đúng L cũ → v1 |
|---|---:|---:|---:|---:|---:|---:|
| L1 giải thích | 25/30 | 16/30 | 0/30 | 0/25 | 0/21 | 96,7 → 71,3% |
| L2 áp dụng | 1/23 | 11/21 | 5/23 | 0/22 | 0/19 | 62,7 → 50,0% |
| L3 phân tích | 6/28 | 19/27 | 9/29 | 1/30 | 0/25 | 99,2 → 99,3% |
| L4 thiết kế và lý giải | 0/21 | 0/30 | 17/30 | 20/30 | 3/29 | 99,3 → 99,3% |

- **Cùng JD Java Collections, cùng L3**, lượt văn bản đầu `s00-l3-r1`. Từ Intern tới Senior, bản cũ được chấm D2, D2, D2, D2, D1. V1 đạt D1, D2, D2, D2, D3. Tất cả vẫn là L3. Intern và Middle cùng yêu cầu tìm lỗi xóa đơn bị hủy trong vòng lặp. Đề Senior nói tới một luồng khác nhưng mã lại thêm phần tử ngay trong vòng lặp. Yêu cầu làm rõ giả định chưa tạo ra bài toán D5 thuyết phục.
- **Redis Senior** `s02-l2-r1-d5` yêu cầu áp dụng cache. Câu sinh ra yêu cầu thiết kế cơ chế và biện minh cách cân bằng độ mới với tải truy vấn. DeepSeek chấm L4-D5, bộ đối chiếu chấm L4-D4. Có 45/108 câu đích L2 bị DeepSeek chấm thành L4.
- **Thiết kế cho Intern và Fresher** có 51 câu L4 đã phát nhưng không câu nào đạt cả hai trục. Cần ví dụ thiết kế nhỏ với dữ kiện đầy đủ, hai lựa chọn rõ và một đánh đổi đơn giản. Các ô cực trị là phép thử khả năng điều khiển, chưa đủ cơ sở áp đặt mọi tổ hợp cho mọi JD.

## 2. Từ JD đến câu đầu

Bộ này dùng 8 lượt mỗi cấp, gồm 3 lượt Java Collections và mỗi tình huống còn lại 1 lượt. Mỗi bản tự tạo blueprint bằng chức danh và cùng mô tả công việc, sau đó dùng blueprint ấy để mở phiên.

| Bước | Cũ | v1 |
|---|---:|---:|
| Tạo được blueprint | 33/40 | 21/40 |
| L của blueprint trùng kỳ vọng | 29/33 | 20/21 |
| D của blueprint trùng kỳ vọng | Chưa có trường riêng | 21/21 |
| Lỗi khâu sinh hoặc duyệt câu sau khi có blueprint | 1/33 | 9/21 |
| Phát được câu đầu | 32/40 | 12/40 |
| Đúng L trong các câu đã phát | 28/32 | 9/12 |
| Đúng D trong các câu đã phát | 12/32 | 3/12 |
| Đúng cả hai trên toàn bộ lượt | 12/40 | 3/40 |

| Cấp | Phát cũ → v1 | Lỗi blueprint v1 | Lỗi câu đầu v1 | Khớp L và D cũ → v1 trên 8 lượt |
|---|---:|---:|---:|---:|
| Intern | 7 → 0 | 6 | 2 | 3 → 0 |
| Fresher | 7 → 5 | 2 | 1 | 5 → 2 |
| Junior | 5 → 2 | 4 | 2 | 1 → 0 |
| Middle | 7 → 3 | 2 | 3 | 2 → 1 |
| Senior | 6 → 2 | 5 | 1 | 1 → 0 |

Chỉ có 8 ca cả hai bản cùng phát được, mỗi bản đúng cả hai trục 3/8. Mẫu quá nhỏ để kết luận chất lượng có điều kiện ở từng cấp. **Intern không có câu v1 nào để chấm**. Khoảng cách lớn nhất ở khả năng đưa câu đến ứng viên.

- Java Collections L3 v1 lập được 8/15 blueprint, phát 3 câu và đúng cả hai 2 câu. Redis L4 phát 4/5 câu từ Fresher đến Senior, cả bốn đều được chấm D4. Docker chỉ yêu cầu cơ bản, v1 trượt cả 5 blueprint ngay cả khi đích là L1-D1 cho mọi cấp.
- [Chạy chẩn đoán riêng](diagnosis.json) trên bốn ca lỗi cho thấy React Intern và Docker Intern, Senior vẫn thất bại sau ba vòng. Java Intern thành công ở vòng ba. Có trường hợp probe mâu thuẫn với L/D khóa hoặc yêu cầu mở rộng vượt giới hạn. [Bộ duyệt rubric](../../adaptive_questioning/evidence/rubric_calibration.py) có thể loại toàn bộ mục tiêu khi probe sai. Chưa thể quy toàn bộ 19 lỗi blueprint cho cùng nguyên nhân.

### Kiểm tra sự đúng đắn của ví dụ Java

Đã tái hiện **ít nhất 7 đề có tiền đề sai** trong bộ từ JD đến câu đầu, gồm 6 đề cũ và 1 đề v1. Cả bảy đều được DeepSeek đánh giá là có thể trả lời. Hai đề cũ còn được tính là khớp L và D. Số liệu gốc vẫn giữ nguyên để tách chất lượng kỹ thuật khỏi kết quả chấm L/D.

Ở `collections-2-5` của v1, đề Senior khẳng định duyệt `ArrayList` chứa `["a", "b"]` rồi xóa `"a"` sẽ ném `ConcurrentModificationException`. Ví dụ tối giản trên Java 25 kết thúc với `[b]`. Với đúng dữ liệu này, vòng lặp kết thúc trước lần lấy phần tử kế tiếp. Phép thử đối chứng xóa phần tử đầu trong danh sách ba phần tử có ném ngoại lệ. Không nên dựa vào việc ngoại lệ chắc chắn xuất hiện.

## 3. Theo dạng câu và kênh

Chỉ tính ma trận kiểm soát, tiếng Việt. Các tỷ lệ L/D tính trên câu thực sự được phát. Kênh và dạng câu là hai cách chia cùng tập dữ liệu.

| Nhóm | Phát cũ → v1 | Đúng L cũ → v1 | Đúng D cũ → v1 |
|---|---:|---:|---:|
| Giải thích kỹ thuật | 260 → 240 / 260 | 76,5 → 61,3% | 21,9 → 37,9% |
| Viết code | 40 → 4 / 40 | 100 → 100% | 22,5 → 75,0% |
| Gỡ lỗi | 122 → 139 / 150 | 99,2 → 99,3% | 19,7 → 25,9% |
| Thiết kế | 150 → 140 / 150 | 99,3 → 99,3% | 22,0 → 29,3% |
| Văn bản | 386 → 346 / 400 | 90,2 → 84,4% | 20,2 → 32,9% |
| Chế độ thoại | 186 → 177 / 200 | 86,6 → 76,8% | 24,2 → 32,2% |

**Nhóm CODING cần đọc riêng.** Trong ma trận, bản cũ phát 40 câu nhưng chỉ 9 câu kèm `coding_spec` công khai. Cả 4 câu v1 đều có dữ kiện này. So sánh đơn thuần tỷ lệ phát sẽ có lợi cho bản cũ. Loại hẳn 40 ca viết code ở mỗi bản, tỷ lệ phát còn 532/560 và 519/560. Đúng L giảm 88,2% → 81,7%, đúng D tăng 21,4% → 32,4%, cả hai tăng 19,2% → 25,0%.

Để phân biệt nguyên nhân, đã chạy lại 40 ca viết code mỗi bản với ghi log chi tiết, tách khỏi mọi tỷ lệ trên. Bản cũ phát đủ 40 câu ở lần đầu, 9 câu có `coding_spec`. V1 phát 5/40, cả 5 là Python. Trong 188 lần thử tạo hoặc sửa của v1, 183 lần bị từ chối, 35 ca dùng hết 5 lượt. Có 40 sự kiện loại dữ kiện code vì môi trường tắt hỗ trợ ngôn ngữ biên dịch và 80 vì lời giải tham chiếu không qua test. Đây là số sự kiện lặp lại, không phải 120 câu khác nhau. Cần kiểm tra môi trường thực thi, lời giải và bộ test trước khi quy lỗi cho riêng LLM.

### Hiệu năng và chi phí

| Chỉ số | Ma trận cũ | Ma trận v1 | Từ JD cũ | Từ JD v1 |
|---|---:|---:|---:|---:|
| Trung vị khi có câu, giây | 3,43 | 5,35 | 11,13 | 24,88 |
| p95 khi có câu, giây | 9,41 | 21,15 | 17,87 | 62,22 |
| Số lượt gọi có phản hồi được ghi | 1.598 | 1.876 | 299 | 389 |
| Số ca bắt đầu vòng biên tập | 33 | 100 | 1 | 9 |
| USD trên mỗi câu phát, tính cả chi phí ca lỗi | 0,000255 | 0,000586 | 0,000993 | 0,005095 |

Tổng chi phí API ghi nhận trong hai bộ chính khoảng **1,20 USD**, trong đó khoảng 0,545 USD cho luồng sản phẩm và 0,654 USD chấm lại, gồm khoảng 0,064 USD cho hai lượt chấm DeepSeek. Chưa tính chạy thử, chẩn đoán, lỗi mạng không có dữ liệu chi phí hay hạ tầng. Độ trễ phản ánh tải song song khi đo. Log chính chỉ giữ tổng sự kiện, chưa tách được số bản nháp bị loại và retry chính xác trên toàn bộ 1.280 lượt. Script đã được bổ sung trường ghi lại cảnh báo cho lần chạy tiếp theo.

## 4. Phương pháp và giới hạn

- Dùng mã AI service cũ từ Git `f0f9665fa4` và bản có PR 0–7 trong workspace. Cả hai gọi `EvidenceWorkflow` thật, giữ quy tắc sinh, duyệt, sửa và giới hạn của từng phiên bản. Kiểm tra log xác nhận **4.162 phản hồi** của luồng chính đều từ `deepseek/deepseek-v4.1-flash-1017`. Cấu hình cơ sở temperature 0, tắt cache, dùng chính sách thử lại của dự án. Có cảnh báo DSPy về khác phiên bản Python khi nạp artifact và một số phản hồi bị cắt do giới hạn token. Thời gian và chi phí có thể thay đổi giữa các lần chạy.
- [Ma trận](run_matrix.py) dùng 10 kỹ năng Java, SQL, Redis, React, Python, HTTP, PostgreSQL, Git, JavaScript và Docker. Mỗi tổ hợp L/D thử hai lần văn bản, một lần chế độ thoại, không kiểm tra xử lý âm thanh. Mỗi cấp giữ nguyên JD, mức thành thạo 3, tiêu chí và L. Blueprint dựng sẵn nên luồng cũ không nhận chức danh ở bước hỏi và chưa có D riêng. V1 nhận thêm D, cấp và mô tả độ phức tạp chung. Các mẫu lặp có tương quan. Không thể diễn giải kết quả này thành tác động riêng của chức danh hay hiệu quả tách biệt của từng PR.
- Bộ từ JD dùng chức danh theo từng cấp, không có CV. Đích đặt trước gồm Java Collections L3, SQL JOIN L2, React state L1, Redis L4, JD chỉ ghi Java có L lần lượt 1, 2, 2, 3, 3 và Docker cơ bản L1-D1 ở mọi cấp. Đây là bộ tình huống tổng hợp mới, chưa kiểm tra đầy đủ trùng lặp ngữ nghĩa với dữ liệu tối ưu DSPy. Các ngưỡng, cách ánh xạ D và tiêu chí chấm là giả thuyết thử nghiệm.
- [Chấm lại](grade.py) bằng DeepSeek trong các yêu cầu riêng, trộn tối đa 6 câu mỗi lô, ẩn phiên bản, cấp và nhãn đích. Lần đầu chỉ đưa nội dung và phần code công khai. Lần sau thêm JD và tiêu chí đích để kiểm tra mức bám sát. Tổng 1.139 câu phát, 1.128 nội dung khác nhau. Nội dung trùng hoàn toàn dùng lại điểm. Điểm tự chấm có thể thiên lệch.
- **Đối chiếu đã khởi chạy trước yêu cầu chọn model** dùng trung vị từng trục của GPT-4.1 mini, Qwen3.7 Plus và Gemini 3.1 Flash Lite, với GPT-4.1 mini kiểm tra JD/rubric riêng. Kết quả cũ → v1 trong ma trận là L 88,1% → 80,9%, D 19,9% → 30,2%, cả hai 18,0% → 23,7%, phân biệt cặp liền kề 14,8% → 35,3%. Bộ từ JD đúng cả hai trên 14/40 → 2/40 lượt. Ba model chỉ nhất trí tuyệt đối về D ở 43,6% câu v1 trong ma trận. Các model cùng chỉ ra xu hướng, vẫn cần người đánh giá.
- Đã chuẩn bị [100 câu ẩn nhãn](human_tasks.json), chọn ngẫu nhiên một cặp có đủ hai bản cho mỗi kỹ năng × cấp. Hai chuyên gia có thể chấm L/D độc lập trước khi xem [JD và tiêu chí](human_anchors.json) rồi mới đối chiếu với [khóa ghép](human_key.json). Chưa có điểm chuyên gia. Mẫu này chỉ dùng rà soát, không thay thế số đo trên toàn bộ tập.
- Giới hạn phạm vi chính ở câu mở đầu. Chạy thử riêng Java trên hai chế độ của workspace đi tới câu thứ hai ở 3/5 phiên cũ và 0/5 phiên v1, không gộp vào so sánh chính. Chưa đo hoàn tất phỏng vấn, thiếu bằng chứng, định tuyến nhiều lượt hay độ chính xác điểm ứng viên.

## 5. Thứ tự xử lý đề xuất

1. **Khôi phục khả năng mở phiên.** Tạo danh sách tổ hợp probe hợp lệ bằng code theo từng đích. Với L1-D1, bỏ yêu cầu probe thấp hơn. Nếu probe tùy chọn sai, thử loại riêng probe đó rồi duyệt lại toàn bộ rubric, giữ nguyên chuẩn TARGET. Thêm ca hồi quy Docker cơ bản và Intern.
2. **Kiểm tra được bài viết code trước khi chọn mode.** Xác nhận ngôn ngữ được hỗ trợ và kiểm thử lời giải tham chiếu. Ghi riêng lỗi môi trường, test và nội dung. Giữ điều kiện kiểm tra code khi JD bắt buộc viết code.
3. **Giữ hành vi L khi chỉnh độ khó.** Tạo ví dụ đối chiếu theo cùng kỹ năng và L, ưu tiên L2 bị đẩy sang thiết kế và L3 Senior quá dễ. Yêu cầu bộ duyệt chỉ ra dữ kiện nào buộc ứng viên thực sự xử lý độ phức tạp. Thêm ca phản ví dụ Java và kiểm chứng các đoạn mã có đầu ra khẳng định được trong môi trường cách ly.
4. **Đo lại trước khi bật cờ.** Dùng lại cùng ma trận, tăng số JD và số lượt cho từng cấp, chấm mù hai người, sau đó thử phiên nhiều lượt với câu trả lời mạnh và yếu có kiểm soát. Theo dõi cả tỷ lệ phát được, tỷ lệ khớp trên mọi lượt và thiếu bằng chứng ở cuối phiên.

## Tái lập

Để tái lập báo cáo, cần có nhật ký JSONL gốc của từng lần sinh và chấm. Git chỉ lưu các mẫu JSONL dùng trong kiểm thử. Chạy từ `ai-service` bằng môi trường Python của dự án. [summarize.py](summarize.py) và [audit.py](audit.py) chỉ đọc dữ liệu đã lưu và tái tạo báo cáo, không gọi LLM. Audit đối chiếu cả hai cách chấm với `benchmark_calibration.py` của dự án.

```powershell
$dir = "benchmarks/depth_difficulty_20261214"
python "$dir/summarize.py"
python "$dir/audit.py"
```

Để chạy LLM mới, dùng bản sao thư mục script không có JSONL cũ vì các lệnh sẽ tiếp tục từ dữ liệu sẵn có. Đặt `$old` tới thư mục `ai-service` đã giải nén từ commit gốc. Dùng cấu hình DeepSeek của dự án và khóa OpenRouter trong môi trường. Các bước sau có chi phí.

```powershell
python "$dir/run_matrix.py" --version legacy --source $old --workers 16
python "$dir/run_matrix.py" --version v1 --workers 16
python "$dir/run_matrix.py" --version legacy --source $old --suite endtoend --workers 4
python "$dir/run_matrix.py" --version v1 --suite endtoend --workers 4
python "$dir/grade.py" --models deepseek deepfit --workers 16
```

Bản tổng hợp so sánh đủ hai bộ chấm còn cần các tệp đối chiếu. Nếu muốn tái lập cả phần này, chạy thêm `grade.py --models a b c fit` trên tập mới trước khi tổng hợp. Tùy chọn `--trace-coding` của `run_matrix.py` chạy riêng 40 ca code, [diagnose.py](diagnose.py) chạy lại bốn ca blueprint. Các tệp chẩn đoán không tham gia tính điểm chính.

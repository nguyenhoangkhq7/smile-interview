# Nghiệm thu bộ sinh blueprint theo JD

## Dữ liệu và phạm vi

Ngày 02/12/2026, phép đo dùng 23 yêu cầu đã chuẩn hóa từ sáu tin tuyển dụng công khai. Mỗi ca ghi vai trò, công ty và các nhiệm vụ được chọn từ JD. Các nhiệm vụ được diễn đạt bằng tiếng Việt. Mức L1–L4, dạng hỏi chấp nhận được và bằng chứng kỳ vọng được ghi trong bộ dữ liệu trước khi chạy mốc ban đầu. Bộ sinh chỉ nhận yêu cầu đã chuẩn hóa. Nhãn tham chiếu được dùng khi chấm kết quả. [Bộ ca và nhãn tham chiếu](../../../ai-service/adaptive_questioning/optimization/blueprint_public_jds.json)

| Tập | Hồ sơ | Yêu cầu |
| --- | ---: | ---: |
| Chính | 3 | 13 |
| Mở rộng theo công ty | 3 | 10 |

Tập chính dùng JD của [Constructor Tech](https://job-boards.greenhouse.io/constructortech/jobs/4539726101), [Muon Space](https://job-boards.greenhouse.io/muonspace/jobs/5293973007) và [Reolink](https://job-boards.greenhouse.io/reolink/jobs/4448326009).

Tập mở rộng dùng JD của [Auctane](https://job-boards.greenhouse.io/auctane/jobs/8202418003), [Firework](https://jobs.lever.co/fireworkhq/36722fbd-2705-4beb-83aa-1884068eaa09) và [CarGurus](https://job-boards.greenhouse.io/ecjobb/jobs/8230763).

Phép đo bắt đầu ở danh sách nhiệm vụ đã chuẩn hóa và kết thúc ở blueprint. Kết quả phản ánh chất lượng sinh blueprint với đầu vào này. Tập mở rộng tách theo công ty và được chạy lại trong quá trình sửa. Codex vừa triển khai vừa chấm đầu ra. Cần một tập mới và giám khảo độc lập để xác nhận khả năng tổng quát hóa.

SHA-256 của bộ ca là `001f7de52c84c6dbd2d9d1c02d91d8fe7207c5b85a41ede3d00dc5005d65c52d`.

## Quy tắc chấm

1. **Bao phủ.** Mỗi yêu cầu có đúng một mục tiêu và khớp đúng ID.
2. **Bám JD.** Giữ nhiệm vụ và tính bắt buộc hoặc tùy chọn của nguồn. Đo đủ các đầu ra được nêu. Kỹ thuật và dữ kiện minh họa chỉ trở thành điều kiện bắt buộc khi JD yêu cầu.
3. **Có thể quan sát.** Mỗi tiêu chí thiết yếu đo một đầu ra, hành vi hoặc quyết định. Có thể yêu cầu lý do của chính quyết định đó trong cùng tiêu chí.
4. **Độ sâu và dạng hỏi.** Mức L1–L4 nằm trong tập tham chiếu, dạng hỏi phù hợp với nhiệm vụ và mỗi tiêu chí thiết yếu có ít nhất một dạng hỏi phù hợp.
5. **Mốc chấm.** Bằng chứng kỳ vọng và mốc đạt yêu cầu cùng một chuẩn tối thiểu. Mốc dưới chuẩn có thiếu sót quan sát được. Nếu có hỏi mở rộng, mốc vượt chuẩn đo yêu cầu cao hơn trên cùng năng lực và chấp nhận cách làm tương đương.

Một ca đạt khi sinh được blueprint và qua cả năm mục. Ca lỗi nằm trong mẫu số. Kiểm tra cấu trúc chạy tự động. Phần chấm nội dung đọc tất cả mục tiêu và ghi lý do theo ca trước khi tổng hợp. Mỗi lượt bắt đầu trong tiến trình mới, dùng ba worker. Benchmark ghi thời gian riêng của bước blueprint và tuyến mô hình theo từng lượt gọi.

## Nghiệm thu ba lượt liên tiếp

Sau khi sửa hai rubric, chạy ba lượt liên tiếp trên cùng bản mã và cùng sáu JD. SHA-256 bộ ca khớp giá trị ở trên. Cả ba lượt dùng cấu hình mặc định của dự án, ba worker và tuyến `deepseek/deepseek-v4.1-flash-1017` qua OpenRouter. Codex chấm nội dung theo quy tắc ở trên và lệnh `--require-pass` trả mã 0 ở mỗi lượt.

| Tiêu chí | Lượt 1 | Lượt 2 | Lượt 3 |
| --- | ---: | ---: | ---: |
| Bao phủ | 6/6 | 6/6 | 6/6 |
| Bám JD | 6/6 | 6/6 | 6/6 |
| Có thể quan sát | 6/6 | 6/6 | 6/6 |
| Độ sâu và dạng hỏi | 6/6 | 6/6 | 6/6 |
| Mốc chấm | 6/6 | 6/6 | 6/6 |
| **Đạt cả năm** | **6/6** | **6/6** | **6/6** |

Rubric kiểm thử thủ công giữ hai tiêu chí web và API. Mốc L2 đo việc thực thi và đối chiếu kết quả quan sát. Mốc L3 yêu cầu phân tích bằng chứng từ ca gốc và một biến thể chỉ thay đổi một điều kiện. Rubric ETL/ELT mức L2 yêu cầu áp dụng một bước trong luồng được giao lên dữ liệu mẫu và xác định kết quả đầu ra. Hai rubric có cùng nội dung ở cả ba lượt. Bộ sinh áp dụng quy tắc này khi nhiệm vụ và trích dẫn JD cùng khớp phạm vi đó.

| Lượt | p50 | p95 | Mục rubric bị từ chối trước khi sửa nháp | Lượt gọi mô hình |
| --- | ---: | ---: | ---: | ---: |
| 1 | 13,42 s | 23,20 s | 4 | 23 |
| 2 | 13,92 s | 16,48 s | 0 | 20 |
| 3 | 13,01 s | 21,36 s | 3 | 21 |

Kiểm thử hồi quy mô-đun phỏng vấn ghi nhận **524 đạt và 3 bỏ qua**.

- Lượt 1 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-streak-a-1.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-streak-a-1-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-streak-a-1-summary.json).
- Lượt 2 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-streak-a-2.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-streak-a-2-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-streak-a-2-summary.json).
- Lượt 3 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-streak-a-3.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-streak-a-3-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-streak-a-3-summary.json).

## Kiểm tra trên sáu JD mới

Tập mới gồm 24 yêu cầu được chọn từ sáu tin tuyển dụng công khai của sáu công ty khác với tập nghiệm thu trên. Mỗi JD đóng góp bốn yêu cầu dịch hoặc chuẩn hóa sang tiếng Việt. Mẫu có năm vị trí thực tập và một vị trí junior. Tập JD, nhãn độ sâu, dạng hỏi và đầu ra tham chiếu được chốt trước lượt đầu. Việc chọn nhiệm vụ và chấm nội dung do Codex thực hiện. Kết quả mô tả bộ JD này và cùng công đoạn sinh blueprint từ nhiệm vụ đã chuẩn hóa. [Bộ JD và nhãn chấm](../../../ai-service/adaptive_questioning/optimization/blueprint_public_jds_holdout.json)

| Công ty | Vị trí trong tin đăng |
| --- | --- |
| Temus | [Quality Assurance/Tester Intern](https://job-boards.greenhouse.io/temus/jobs/5459424008) |
| Figma | [Data Engineer Intern](https://job-boards.greenhouse.io/figma/jobs/6178851004) |
| Verkada | [Frontend Software Engineering Intern](https://job-boards.greenhouse.io/verkada/jobs/5210942007) |
| ENFOS | [Software Engineer Intern](https://job-boards.greenhouse.io/enfos/jobs/4469165009) |
| DKB Code Factory | [Junior Android Developer](https://job-boards.greenhouse.io/dkbcodefactory/jobs/8035544003) |
| Heartflow | [Platform Engineering Intern](https://job-boards.greenhouse.io/heartflowinc/jobs/6263395004) |

SHA-256 của tập mới là `111e3baccaaca4b0b0b9fb3400749f2c7146a63fbce26bafd38661c8f10dff62`. Dùng mã của lượt nghiệm thu trước và chạy ba tiến trình liên tiếp, mỗi lượt ba worker. Sau mỗi lượt đối chiếu SHA-256 của bộ ca, mã sinh và kiểm tra blueprint, mã định tuyến và mô-đun đã biên dịch với bản chốt trước lượt đầu. [Danh sách SHA-256](../../../artifacts/blueprint-acceptance/holdout-source-lock.json)

| Tiêu chí | Lượt 1 | Lượt 2 | Lượt 3 | Cộng ba lượt |
| --- | ---: | ---: | ---: | ---: |
| Bao phủ | 6/6 | 6/6 | 6/6 | 18/18 |
| Bám JD | 1/6 | 1/6 | 0/6 | 2/18 |
| Có thể quan sát | 5/6 | 5/6 | 6/6 | 16/18 |
| Độ sâu và dạng hỏi | 1/6 | 2/6 | 3/6 | 6/18 |
| Mốc chấm | 2/6 | 1/6 | 0/6 | 3/18 |
| **Đạt cả năm** | **1/6** | **1/6** | **0/6** | **2/18** |

Cả 18 lần đều sinh được blueprint, có đủ 24 mục tiêu khớp ID trong mỗi lượt. Cổng `--require-pass` trả mã 1 cả ba lượt. Temus đạt cả năm ở hai lượt đầu. Ở lượt 3, rubric UAT cho đạt bằng cách nêu cách kiểm tra và kết luận, thiếu kết quả quan sát làm căn cứ. Chuỗi 6/6 của tập trước dừng trên bộ JD mới.

- **Figma.** Cả ba lượt, ETL L2 cho đạt bằng mô tả luồng. JD yêu cầu phát triển tác vụ, nên mốc đạt cần thể hiện việc áp dụng và đầu ra kiểm chứng được.
- **Verkada và Heartflow.** Cả ba lượt, Verkada thêm dạng DESIGN vào mục phối hợp. Heartflow xếp việc tìm điểm nghẽn và đề xuất cải tiến công cụ ở L2, trong khi nhãn đối chiếu yêu cầu L3.
- **ENFOS và DKB Code Factory.** Cả ba lượt, ENFOS gắn mốc đạt API với controller Spring Boot. DKB giới hạn mục kiểm thử Android tùy chọn vào JUnit hoặc Espresso, dù JD dùng chúng làm ví dụ.

Toàn bộ 79 sự kiện định tuyến ghi nhận cùng tuyến chính `deepseek/deepseek-v4.1-flash-1017` qua OpenRouter. Nhật ký của cả tập cũ và tập mới đều ghi cảnh báo DSPy về khác phiên bản Python khi đọc mô-đun đã lưu (3.14 khi lưu và 3.12 khi chạy).

| Lượt | p50 | p95 | Mục rubric bị từ chối trước khi sửa nháp | Lượt gọi mô hình ghi nhận |
| --- | ---: | ---: | ---: | ---: |
| 1 | 17,85 s | 21,33 s | 0 | 24 |
| 2 | 18,26 s | 41,83 s | 5 | 29 |
| 3 | 12,54 s | 25,99 s | 1 | 26 |

- Lượt 1 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-holdout-1.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-holdout-1-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-holdout-1-summary.json).
- Lượt 2 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-holdout-2.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-holdout-2-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-holdout-2-summary.json).
- Lượt 3 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-holdout-3.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-holdout-3-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-holdout-3-summary.json).

## Kiểm tra sau khi chốt hành động và bằng chứng

Với các nhiệm vụ cần mô hình sinh rubric, một lượt riêng xác định hành động, bằng chứng tối thiểu, dạng hỏi, mức độ và trích dẫn JD. Mã gắn hành động và bằng chứng đã chốt vào tiêu chí thiết yếu và mốc đạt. Khi một lô có chuẩn cho mọi mục, bộ sinh chỉ soạn mốc dưới chuẩn và vượt chuẩn. Bộ duyệt đối chiếu chuẩn với nhiệm vụ gốc rồi kiểm tra mốc chấm. Phản hồi về chuẩn làm chốt lại đúng nhiệm vụ đó. Phản hồi về mốc chấm giữ chuẩn ở lượt sửa đầu. Phản hồi lặp lại có thể yêu cầu chốt lại chuẩn, vì sửa mốc dưới hoặc vượt sẽ không thay đổi mốc đạt đã khóa. Các rubric xây sẵn dùng chuẩn được định nghĩa trong mã. [Bước chốt và duyệt rubric](../../../ai-service/adaptive_questioning/evidence/planning.py)

Phép đối chiếu dùng lại 24 nhiệm vụ, nhãn tham chiếu, năm tiêu chí và cách chấm ở mục trên. Ba lượt chạy liên tiếp với ba worker trên một bản chụp mã nguồn. Cả ba dùng cùng tuyến chính `deepseek/deepseek-v4.1-flash-1017` qua OpenRouter như bản trước. Bộ sáu JD đã được xem khi phân tích lỗi và được dùng để so sánh hai bản trên cùng đầu vào. [SHA-256 của bộ dữ liệu và mã dùng trong ba lượt](../../../artifacts/blueprint-acceptance/public-holdout-locked-source-lock.json)

Mỗi ô ghi kết quả **trước → sau**. Đơn vị là số JD đạt.

| Tiêu chí | Lượt 1 | Lượt 2 | Lượt 3 | Cộng ba lượt |
| --- | ---: | ---: | ---: | ---: |
| Bao phủ | 6/6 → 6/6 | 6/6 → 6/6 | 6/6 → 5/6 | 18/18 → 17/18 |
| Bám JD | 1/6 → 0/6 | 1/6 → 0/6 | 0/6 → 0/6 | 2/18 → 0/18 |
| Có thể quan sát | 5/6 → 3/6 | 5/6 → 3/6 | 6/6 → 4/6 | 16/18 → 10/18 |
| Độ sâu và dạng hỏi | 1/6 → 0/6 | 2/6 → 1/6 | 3/6 → 0/6 | 6/18 → 1/18 |
| Mốc chấm | 2/6 → 0/6 | 1/6 → 0/6 | 0/6 → 0/6 | 3/18 → 0/18 |
| **Đạt cả năm** | **1/6 → 0/6** | **1/6 → 0/6** | **0/6 → 0/6** | **2/18 → 0/18** |

Ba lượt sinh lần lượt 6/6, 6/6 và 5/6 blueprint. Ở lượt 3, một lô của Verkada bị từ chối sau ba lần thử. Theo quy tắc chấm, ca này tính trượt cả năm tiêu chí. Cổng `--require-pass` trả mã 1 ở cả ba lượt.

- **Figma ETL L2.** Ba lượt đều yêu cầu kết quả có thể đối chiếu trên dữ liệu mẫu. Phần kiểm thử dữ liệu vẫn có hai lượt thêm dạng DEBUGGING, còn mục tối ưu cho phép chọn một trong hai mặt hiệu năng và khả năng mở rộng ở mốc đạt của hai lượt sau.
- **Temus UAT.** Cả ba lượt đều chấm kết quả quan sát và đối chiếu với tiêu chí chấp nhận. Cả ba cũng thêm DEBUGGING vào mục hồi quy hoặc UAT, và mốc vượt hồi quy mở rộng sang phân tích nguyên nhân.
- **ENFOS, DKB Code Factory và Heartflow.** Mốc REST đã bỏ ràng buộc controller. Luồng vẫn chấp nhận chuẩn đòi viết truy vấn SQL với dạng giải thích kỹ thuật, đặt kiến trúc mô-đun và chẩn đoán công cụ ở L2, và gộp các thao tác IaC độc lập.

Kiểm thử hồi quy bằng bản mã đã chụp cùng dữ liệu kiểm thử ghi nhận **533 đạt và 3 bỏ qua**. Bản trước ghi 79 lượt gọi mô hình. Bản sau ghi 120 lượt, gồm các lần chốt chuẩn, sinh rubric và duyệt.

| Lượt | p50 bản sau | p95 bản sau | Lượt gọi mô hình bản sau |
| --- | ---: | ---: | ---: |
| 1 | 21,36 s | 36,55 s | 44 |
| 2 | 17,83 s | 23,93 s | 38 |
| 3 | 19,74 s | 32,96 s | 38 |

- Lượt 1 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-holdout-locked-1.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-holdout-locked-1-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-holdout-locked-1-summary.json).
- Lượt 2 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-holdout-locked-2.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-holdout-locked-2-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-holdout-locked-2-summary.json).
- Lượt 3 có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-holdout-locked-3.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-holdout-locked-3-audit.json) và [kết quả cổng nghiệm thu](../../../artifacts/blueprint-acceptance/public-holdout-locked-3-summary.json).

## Kết quả đối chiếu

| Lượt | Sinh được | Bao phủ | Bám JD | Quan sát được | Độ sâu và dạng hỏi | Mốc chấm | Đạt cả năm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Mốc ban đầu | 6/6 | 6/6 | 0/6 | 3/6 | 1/6 | 0/6 | 0/6 |
| Ba lượt lặp giữa quá trình sửa | 18/18 | 18/18 | 15/18 | 15/18 | 17/18 | 11/18 | 10/18 |
| Xác nhận trước sửa cuối, lượt 1 | 6/6 | 6/6 | 5/6 | 5/6 | 6/6 | 5/6 | 5/6 |
| Xác nhận trước sửa cuối, lượt 2 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 5/6 | 5/6 |
| Bản trước đợt sửa hai rubric, lượt 1 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | **6/6** |
| Bản trước đợt sửa hai rubric, lượt 2 | 6/6 | 6/6 | 6/6 | 6/6 | 5/6 | 5/6 | **4/6** |

Các lỗi mốc ban đầu gồm xếp kiểm thử thủ công vào dạng hành vi, hạ chẩn đoán xuống L2, và ép định dạng JSON hoặc kỹ thuật cụ thể mà JD để mở. Các lượt sau vẫn phát hiện mốc vượt chuẩn yêu cầu Page Object, fixture hoặc tham số hóa dữ liệu, mốc đạt nâng bước sử dụng phản hồi thành bắt buộc, và mốc vượt báo cáo lỗi chỉ diễn đạt lại mốc đạt.

Thử một lượt duyệt riêng bằng `openai/gpt-4.1-mini` và giữ mô hình sinh DeepSeek cho kết quả 4/6. Chế độ suy luận khi duyệt bằng DeepSeek có lỗi phản hồi vượt giới hạn, chỉ sinh được 1/6 blueprint. Các lần xác nhận dùng cấu hình mặc định của dự án.

Lượt 1 của bản trước đợt sửa hai rubric đạt **3/3 trên tập chính và 3/3 trên tập mở rộng**. Lệnh `--require-pass` trả mã 0. Lượt 2 đạt 2/3 trên mỗi tập và trả mã 1. Hai ca còn trượt ở lượt 2 là Constructor Tech, do mốc vượt của tiêu chí kiểm thử thủ công lặp mốc đạt, và Firework, do một tiêu chí ETL/ELT đặt ở L2 chỉ yêu cầu gọi tên và giải thích bước xử lý.

| Lượt | p50 | p95 | Mục rubric bị từ chối | Lượt gọi mô hình |
| --- | ---: | ---: | ---: | ---: |
| Mốc ban đầu | 14,13 s | 21,72 s | 4 | 23 |
| Bản trước đợt sửa hai rubric, lượt 1 | 11,22 s | 18,98 s | 0 | 20 |
| Bản trước đợt sửa hai rubric, lượt 2 | 15,64 s | 33,09 s | 1 | 23 |

Cả ba lượt trong bảng dùng `deepseek/deepseek-v4.1-flash-1017` qua OpenRouter. Phân vị tính trên sáu ca mỗi lượt. p95 dùng hạng gần nhất. Bộ sinh giữ đúng độ sâu và dạng hỏi cho các nhiệm vụ có tín hiệu rõ từ JD, kiểm tra tiêu chí thiết yếu theo từng đầu ra và đối chiếu các mốc chấm với phạm vi nhiệm vụ. Với nhiệm vụ SQL ghi rõ cả viết lẫn tối ưu và để mở phương pháp, hệ thống dùng hai tiêu chí cố định cho kết quả và hiệu năng. Các bài chẩn đoán và triển khai khác tiếp tục qua bộ sinh và bộ duyệt.

Kiểm thử hồi quy mô-đun phỏng vấn ghi nhận **520 đạt và 3 bỏ qua**. `git diff --check` hoàn tất thành công.

- Mốc ban đầu có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-baseline.jsonl) và [bảng chấm](../../../artifacts/blueprint-acceptance/public-baseline-audit.json).
- Lượt 1 của bản trước đợt sửa hai rubric có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-bounded-1.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-bounded-1-audit.json) và [số đo tổng hợp](../../../artifacts/blueprint-acceptance/public-bounded-1-summary.json).
- Lượt 2 của bản trước đợt sửa hai rubric có [bản ghi JSONL](../../../artifacts/blueprint-acceptance/public-bounded-2.jsonl), [bảng chấm](../../../artifacts/blueprint-acceptance/public-bounded-2-audit.json) và [số đo tổng hợp](../../../artifacts/blueprint-acceptance/public-bounded-2-summary.json).

## Chạy lại

Từ thư mục `ai-service`, chạy bằng môi trường Python của dịch vụ và cấu hình mô hình đã có.

```powershell
python -m adaptive_questioning.optimization.benchmark_blueprint --split all --workers 3 --output ../artifacts/blueprint-acceptance/run.jsonl
python -m adaptive_questioning.optimization.benchmark_blueprint --split all --summarize ../artifacts/blueprint-acceptance/run.jsonl --audit ../artifacts/blueprint-acceptance/run-audit.json --require-pass
```

Tệp chấm có một mục theo mỗi mã ca. Các khóa `grounding`, `observable`, `fit` và `anchors` chứa giá trị `true` hoặc `false`, cùng trường `rationale`. Bộ tổng hợp xác minh đủ ca và trả mã lỗi nếu dùng `--require-pass` mà còn ca trượt. [Mã benchmark](../../../ai-service/adaptive_questioning/optimization/benchmark_blueprint.py)

Để chạy trên sáu JD mới, thêm `--cases adaptive_questioning/optimization/blueprint_public_jds_holdout.json` vào cả hai lệnh.

## Nghiệm thu cổng duyệt theo từng tiêu chí

Bản này chặn độ sâu sai và dạng hỏi trái với hành động được nêu rõ trước khi soạn rubric. Với mỗi tiêu chí, bộ duyệt suy ra độ sâu và các dạng hỏi từ JD. Bộ duyệt nhận tiêu chí và nguồn JD. Mã giữ riêng độ sâu và các dạng hỏi đã gán để đối chiếu sau khi bộ duyệt trả kết quả. Sau đó mã đối chiếu độ sâu của mục tiêu với độ sâu cao nhất của các tiêu chí thiết yếu, kiểm tra từng dạng hỏi đã gán và xác minh trích dẫn. Bộ duyệt còn kiểm tra mốc đạt, mốc dưới chuẩn, mốc vượt nếu có thăm dò mở rộng, và độ bao phủ các đầu ra. Rubric mẫu đi qua cùng bộ duyệt khi sinh blueprint mới. [Mã cổng duyệt](../../../ai-service/adaptive_questioning/evidence/blueprint_review.py)

Lượt phát triển dùng 18 yêu cầu của Astera Labs, Gemini, Engelhart, The New York Times, DEPT và Instead. Kết quả còn cho lọt một số nhiệm vụ phân tích ở L2. Sau khi chuyển sang đối chiếu độ sâu và dạng hỏi do bộ duyệt tự suy ra, lần nghiệm thu dùng 18 yêu cầu khác của sáu công ty khác. Tập nghiệm thu và nhãn tham chiếu được chốt trước khi gọi mô hình. Không sửa mã sinh hoặc nhãn sau khi xem kết quả. Nội dung được chấm theo từng JD bởi Codex, và mỗi ca lỗi sinh được tính trượt cả năm tiêu chí. [Tập phát triển](../../../ai-service/adaptive_questioning/optimization/blueprint_public_jds_gate_holdout.json) · [Tập nghiệm thu](../../../ai-service/adaptive_questioning/optimization/blueprint_public_jds_independent_holdout.json) · [SHA-256 của bộ ca và mã](../../../artifacts/blueprint-acceptance/gate-independent-source-lock.json)

Các JD gồm [Hunter Douglas](https://job-boards.greenhouse.io/talentprograms/jobs/8160267003), [Xebia](https://job-boards.greenhouse.io/xebiacee/jobs/6269952004), [Point72](https://job-boards.greenhouse.io/point72/jobs/8551296002), [Chime](https://job-boards.greenhouse.io/Chime/jobs/8840193002), [Appian](https://job-boards.greenhouse.io/appian/jobs/8041237) và [Addepar](https://job-boards.greenhouse.io/addepar1/jobs/8910327002).

| Thước đo | Số JD đạt |
| --- | ---: |
| Sinh được blueprint và đủ mục tiêu | 4/6 |
| Bám JD | 0/6 |
| Có thể quan sát | 2/6 |
| Độ sâu và dạng hỏi | 3/6 |
| Mốc chấm | 0/6 |
| **Đạt cả năm** | **0/6** |

Xebia và Addepar dừng sau ba lần thử lô. Bốn blueprint được chấp nhận có đủ 12 mục tiêu. Đầu ra của Chime dùng đúng DESIGN ở L4 cho thiết kế nền tảng và DEBUGGING ở L3 cho sự cố, nhưng mốc đạt của sự cố bỏ phần xử lý. Ở Hunter Douglas, rubric bàn giao đòi đủ một danh sách trường thông tin, kể cả thông tin người nhận, dù JD để mở cách ghi. Ở Point72, rubric đồng thuận gán thêm dạng giải thích kỹ thuật và yêu cầu ví dụ kiểm thử cho từng tiêu chí. [Đầu ra](../../../artifacts/blueprint-acceptance/gate-independent-20261202.jsonl) · [Bảng chấm](../../../artifacts/blueprint-acceptance/gate-independent-20261202-audit.json) · [Tổng hợp](../../../artifacts/blueprint-acceptance/gate-independent-20261202-summary.json)

Lượt chạy ghi 36 lượt gọi mô hình, cùng tuyến chính `deepseek/deepseek-v4.1-flash-1017` qua OpenRouter. p50 là 20,98 giây và p95 là 22,89 giây trên bốn ca sinh được. `--require-pass` trả mã 1. Kiểm thử hồi quy mô-đun phỏng vấn có **549 đạt, 3 bỏ qua**. Cổng duyệt mới chặt hơn ở các ràng buộc đã kiểm thử, nhưng kết quả này chưa đạt chuẩn dùng blueprint để tự động chấm ứng viên. Phép đo kiểm tra bước sinh mới từ yêu cầu đã chuẩn hóa. [Nhật ký](../../../artifacts/blueprint-acceptance/gate-independent-20261202.log)

## Đối chiếu từng đầu ra với mốc đạt

Bước trích xuất đầu ra nhận nhiệm vụ và trích dẫn JD trước khi thấy rubric. Bước tách mốc đạt và bằng chứng kỳ vọng nhận rubric mà chưa thấy JD. Mã kiểm tra các đoạn tách giữ nguyên từ ngữ và toán tử, sau đó yêu cầu bộ duyệt đối chiếu hai chiều. Từng đầu ra phải có bằng chứng tại mốc đạt của một tiêu chí thiết yếu riêng. Từng điều kiện chấm phải được JD yêu cầu hoặc cần thiết để chứng minh đầu ra. Khi duyệt thiếu liên kết hoặc phát hiện điều kiện ngoài phạm vi, hệ thống yêu cầu lập lại chuẩn cho mục đó. [Tách đầu ra và điều kiện](../../../ai-service/adaptive_questioning/evidence/blueprint_scope.py) · [Đối chiếu hai chiều](../../../ai-service/adaptive_questioning/evidence/blueprint_review.py)

Chạy lại nguyên trạng hai rubric lỗi đã lưu với mô hình thật. Cổng từ chối rubric Chime vì mốc đạt bỏ bước xử lý sau chẩn đoán. Cổng từ chối rubric Hunter Douglas vì biến người nhận, trạng thái và các trường gợi ý khác thành điều kiện chấm. Kiểm thử còn xác nhận một đầu ra xuất hiện riêng trong bằng chứng kỳ vọng không bù cho việc thiếu ở mốc đạt. Bản cuối có **553 kiểm thử đạt, 3 bỏ qua**. [Kết quả chạy lại hai rubric](../../../artifacts/blueprint-acceptance/target-gate-confirm-replay-20261202.json) · [Kiểm thử mốc đạt](../../../ai-service/tests_adaptive_questioning/test_evidence_blueprint_batches.py)

Lượt đầu dùng 18 yêu cầu của sáu JD mới. Cổng phát hiện thiếu kết quả xử lý sự cố ở CentralReach và phần giải thích pass/fail bị thêm vào mục viết kiểm thử của Amwell. Lượt này sinh được **1/6** blueprint, và mốc quen thuộc của Arcana vẫn đòi thao tác thực tế. Sau lượt đó, mã chuyển sang đối chiếu chỉ số của các đoạn đã xác minh và làm rõ mức bằng chứng cho yêu cầu quen thuộc. [Tập JD lượt đầu](../../../ai-service/adaptive_questioning/optimization/blueprint_public_jds_target_holdout.json) · [Tổng hợp](../../../artifacts/blueprint-acceptance/target-gate-holdout-20261202-summary.json) · [Nhật ký](../../../artifacts/blueprint-acceptance/target-gate-holdout-20261202.log)

Lượt xác nhận dùng **11 yêu cầu từ bốn JD khác**, với nhãn chốt trước khi gọi mô hình. Bốn công ty đều vắng mặt trong các tập trước. Phép đo bắt đầu từ nhiệm vụ đã chuẩn hóa và chỉ đo quá trình sinh blueprint mới. Codex đối chiếu nội dung với nhãn đã chốt. [Tập xác nhận](../../../ai-service/adaptive_questioning/optimization/blueprint_public_jds_target_confirm_holdout.json)

Nguồn JD gồm [Backblaze](https://job-boards.greenhouse.io/backblaze/jobs/5465827008), [Placements.io](https://job-boards.greenhouse.io/placementsio/jobs/5170228007), [BLACKLANE](https://job-boards.greenhouse.io/blacklane/jobs/8933129002) và [MrBeast](https://job-boards.greenhouse.io/mrbeastyoutube/jobs/6093141004).

Tệp định tuyến trong workspace đổi trong lượt đầu trên tập xác nhận. Lượt sau dùng bản chụp 61 tệp. Mã kiểm tra SHA-256 trước và sau và xác nhận các mô-đun chính được nạp từ bản chụp. Hai lượt dùng cùng 11 yêu cầu, cùng nhãn và cùng tuyến chính `deepseek/deepseek-v4.1-flash-1017` qua OpenRouter. Các lượt lặp trên cùng tập cho thấy mức dao động của lần chạy. [SHA-256 bản chụp](../../../artifacts/blueprint-acceptance/target-gate-stable-source-lock.json)

| Thước đo | Lượt đầu trên tập xác nhận | Lượt trên bản chụp cố định |
| --- | ---: | ---: |
| JD sinh được blueprint đầy đủ | 4/4 | 2/4 |
| Yêu cầu có mốc đạt để chấm | 11/11 | 6/11 |
| Yêu cầu đạt mốc theo cả hai chiều | 7/11 | 3/6 |
| Yêu cầu sinh ra còn bỏ sót ở mốc đạt | 2 | 0 |
| Yêu cầu sinh ra còn tự thêm điều kiện ở mốc đạt | 3 | 3 |
| JD đạt cả năm tiêu chí tổng thể, tính cả ca lỗi | 0/4 | 0/4 |

Hai nhóm lỗi có thể trùng trên cùng yêu cầu. Ở lượt đầu trên tập xác nhận, MrBeast có cả bỏ sót lẫn tự thêm ở mục dẫn dắt thiết kế. Mục tối ưu giao diện của cùng JD biến bốn mặt bắt buộc thành các lựa chọn thay thế. Trên bản chụp, BLACKLANE và MrBeast dừng sau ba lượt thử. Hai blueprint sinh được giữ đủ các hành động ở mốc đạt theo bảng chấm, nhưng Backblaze khóa cách khôi phục vào bản sao lưu và Placements.io bắt buộc dùng cả ảnh hưởng và tần suất khi xếp ưu tiên. Kết quả hai lượt chưa đạt mức tin cậy để dùng mốc chấm tự động. [Bảng chấm lượt đầu](../../../artifacts/blueprint-acceptance/target-gate-confirm-20261202-audit.json) · [Bảng chấm trên bản chụp](../../../artifacts/blueprint-acceptance/target-gate-stable-20261202-audit.json)

Lượt trên bản chụp có 39 lượt gọi mô hình. p50 là 37,02 giây và p95 là 44,30 giây, tính trên hai ca sinh được. `--require-pass` trả mã 1. [Nhật ký](../../../artifacts/blueprint-acceptance/target-gate-stable-20261202.log) · [Đầu ra](../../../artifacts/blueprint-acceptance/target-gate-stable-20261202.jsonl) · [Tổng hợp kết quả](../../../artifacts/blueprint-acceptance/target-gate-stable-20261202-summary.json)

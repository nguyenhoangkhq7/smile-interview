# Kiểm tra DSPy và chất lượng prompt · 14/12/2026

Phạm vi: mã đang có trong workspace `smile-interview`, HEAD `f0f9665f` cùng các thay đổi chưa commit; ba phần `adaptive_questioning`, `matching_cv`, `skill_gap`. Không sửa mã chạy, không biên dịch lại artifact và không gọi API model.

**Có lỗi tích hợp làm mất tác dụng tối ưu và có đường phát câu làm giảm chất lượng đầu ra. Chưa có phép đo A/B hiện tại để kết luận bản thân DSPy gây ra suy giảm.** Những chỗ dùng Signature có kiểu dữ liệu, phân nhánh theo action, kiểm chứng bằng chứng và tách train/dev là nền tảng hợp lý. Vấn đề tập trung ở chương trình thực thi, điều kiện nhận câu và phép đánh giá.

## 1. P1 · Câu dự phòng có thể lộ đáp án và thiếu dữ kiện; câu bị duyệt trượt vẫn được phát

**Bằng chứng:** [workflow.py](../ai-service/adaptive_questioning/evidence/workflow.py), dòng 2060–2098 lưu và trả `best_candidate` khi verdict không thuộc bốn lỗi `_HARD_ALIGNMENT_VERDICTS`. `WRONG_DEPTH`, `TOO_EASY`, `TOO_HARD`, `RUBRIC_MISMATCH` và `INSUFFICIENT_EVIDENCE` vẫn đủ điều kiện. Metadata depth/difficulty đích không được thay bằng biến thể đã phê duyệt tương ứng với nội dung thực tế.

Nếu không có câu thích hợp, dòng 2100–2104 trả `deterministic_fallback_question` trực tiếp. [question_reserve.py](../ai-service/adaptive_questioning/evidence/question_reserve.py), dòng 131–182 lấy `criterion.at_target`/`expected_evidence`, ghép vào đề rồi trả; nhánh văn bản không gọi `validate_question` hay reviewer. Những cụm như “hai điều kiện thực tế” hoặc “nhiều trạng thái tương tác” không cung cấp dữ kiện cụ thể cho một bài L2/L3. Nhánh coding dòng 107–129 chọn một trong ba bài cố định theo ngôn ngữ, chưa bảo đảm đo đúng tiêu chí của JD.

**Tái hiện:** chạy thân hàm dự phòng với stub schema/framing, anchor Redis `Dùng SET NX EX để khóa Redis, giải phóng bằng so sánh token.` xuất hiện nguyên văn trong câu hỏi. Số lần gọi validator của nhánh văn bản bằng 0. Đây là probe thân hàm, không phải kiểm thử toàn workflow.

**Hệ quả:** prompt tốt vẫn có thể bị thay bằng câu chung chung, câu sai chuẩn hoặc câu chứa lời giải. Tỷ lệ phát câu tăng không đồng nghĩa chất lượng tăng.

**Ưu tiên sửa:** dùng câu dự phòng đã duyệt cho đúng tiêu chí/biến thể; áp dụng kiểm tra trước khi phát. Nếu cho phép lệch L/D, phải có quy tắc nghiệp vụ và cách ghi nhận biến thể thực tế, không coi đó là thành công đúng đích. Không đưa nội dung anchor riêng tư trực tiếp vào đề.

## 2. P1 · Chương trình được tối ưu khác chương trình đang chạy ở nhánh calibrated

**Bằng chứng:** [provider.py](../ai-service/adaptive_questioning/evidence/provider.py), dòng 770–777 nạp bốn artifact. Nhưng `question()` dòng 968–992 chọn `_calibrated_question` và tạo `dspy.Predict(signature)` mới khi contract có `difficulty`; không gọi `self.question_module`. Review calibrated dòng 1083–1111 cũng tạo predictor mới thay cho `self.alignment_module`. Một số nhánh blueprint cũng dùng module riêng, xem dòng 779–785 và `calibrate_rubrics`.

[compiler.py](../ai-service/adaptive_questioning/optimization/compiler.py), dòng 539–652 tối ưu QuestionGeneratorModule, ReflectiveJudgeModule, QuestionAlignmentSignature và BlueprintSignature. `evaluate_all_modules`, dòng 850–884, gọi trực tiếp bốn module này, không chạy qua các nhánh provider trên. README đã nói rõ calibrated không dùng legacy demos; việc tách schema là chủ đích, nhưng compiler và đánh giá chưa tối ưu chính chương trình mới.

**Hệ quả:** compile lại bộ artifact cũ không cải thiện các predictor mới này; điểm của bộ module không chứng minh chất lượng nhánh calibrated. Chưa có cơ sở nói demos cũ trực tiếp làm câu calibrated kém đi vì chúng không được dùng ở bước đó.

**Ưu tiên sửa:** đóng gói generator/reviewer calibrated thành module riêng để compiler và production gọi cùng một chương trình. Đánh giá cả qua provider/workflow với cấu hình model, adapter, routing và retry thực tế. Không ép demos schema cũ vào schema mới.

## 3. P2 · Nhánh CV bỏ instruction tối ưu; compact mặc định không dùng artifact được compiler tạo

**Bằng chứng:** [dspy_explicit_skill_service.py](../ai-service/matching_cv/app/services/dspy_explicit_skill_service.py), dòng 459–466: sau `module.load(...)`, code thay instruction bằng `ExplicitSkillExtractionSignature.__doc__`. Nếu artifact chứa instruction tốt hơn do optimizer tìm được, instruction đó bị ghi đè. Probe dùng artifact giả có instruction riêng xác nhận hành vi này. Artifact hiện có là labeled demos nên chưa chứng minh một instruction đã học đang bị mất trong production hiện tại.

Ngoài ra cấu hình [config.py](../ai-service/matching_cv/app/core/config.py), dòng 56–59 bật compact mặc định. Compact được tạo lại từ `trainset[:6]` bằng LabeledFewShot ở dòng 421–456; [compiler.py](../ai-service/matching_cv/dspy_modules/compiler.py), dòng 25–46 chỉ compile module full. Tối ưu artifact full không tác động tới đường compact thành công.

**Ưu tiên sửa:** compile/load artifact riêng cho compact. Lưu version hợp đồng và kiểm tra tương thích; tránh nạp instruction đã tối ưu rồi âm thầm thay lại bằng prompt thủ công. Đo compact và full trên cùng bộ dữ liệu độc lập.

## 4. P2 · Random search chọn prompt trên chính tập train

**Bằng chứng:** [compiler.py](../ai-service/adaptive_questioning/optimization/compiler.py), dòng 477–499 gọi `optimizer.compile(module, trainset=trainset)` mà không truyền `valset`. Theo [mã DSPy 3.4.1](https://github.com/stanfordnlp/dspy/blob/3.4.1/dspy/teleprompt/random_search.py), mặc định dùng trainset làm valset. Probe ghi lại kwargs xác nhận chỉ có `trainset`.

**Hệ quả:** lựa chọn prompt ưu tiên kết quả trên ví dụ đã dùng để học/tạo demos; điểm lựa chọn dễ lạc quan và không đại diện dữ liệu mới. Lỗi này ảnh hưởng khi chạy strategy `random_search`, không phải mọi lần compile labeled.

**Ưu tiên sửa:** truyền dev riêng cho từng module; giữ test cuối cùng độc lập, không dùng test để chọn prompt.

## 5. P2 · Demos bị đổi sau khi optimizer đã chọn chương trình

**Bằng chứng:** [compiler.py](../ai-service/adaptive_questioning/optimization/compiler.py), dòng 239–263 lọc, bổ sung, cắt và sắp xếp demos; dòng 621 và 651 gọi hàm này sau random search/MIPRO. Generator bị cắt còn tối đa ba demos; judge bị chọn lại để đa dạng nhãn, có thể bổ sung từ gold train.

**Hệ quả:** tổ hợp instruction + demos xuất ra có thể khác tổ hợp được optimizer đánh giá là tốt nhất. Điểm tìm kiếm không còn bảo đảm ứng với artifact cuối. Đa dạng demos có thể hữu ích, nhưng phải được đo sau biến đổi.

**Ưu tiên sửa:** chuẩn hóa trước khi tìm kiếm, đưa ràng buộc demos vào không gian tìm kiếm, hoặc đánh giá lại chính artifact cuối trước khi chọn để sử dụng.

## 6. P2 · Benchmark hội thoại không kiểm tra đầy đủ ảnh hưởng Judge → câu tiếp theo

**Bằng chứng:** [compiler.py](../ai-service/adaptive_questioning/optimization/compiler.py), dòng 809 chèn kết quả chấm vào `history[-1]["judgment"]`. Nhưng [dspy_modules.py](../ai-service/adaptive_questioning/evidence/dspy_modules.py), dòng 427–458 chỉ giữ action, depth, question, scope, answer/code và coding checks; loại bỏ judgment. Action/routing cũng lấy từ question case đã chuẩn bị, không được tính lại từ kết quả chấm mới.

**Tái hiện:** hai lịch sử chỉ khác `SUPPORTS` và `CONTRADICTS` tạo cùng một lịch sử đầu vào cho generator sau `_compact_history`.

**Hệ quả:** điểm dialogue chủ yếu kiểm tra hai tác vụ thành phần trên ngữ cảnh có sẵn; không chứng minh đánh giá mới dẫn tới câu hỏi/routing thích hợp. Điều này không có nghĩa production mất mọi kết quả judge: production còn có `prior_observations` và tiến độ riêng.

**Ưu tiên sửa:** thêm benchmark workflow thực sự: answer → judge → cập nhật trạng thái → chọn action/variant → sinh và duyệt câu. So sánh các đầu vào mà generator thực sự nhận.

## 7. P2 · Prompt đánh giá chứa yêu cầu feedback trái nhau

**Bằng chứng:** [dspy_modules.py](../ai-service/adaptive_questioning/evidence/dspy_modules.py), dòng 329–336 yêu cầu ASSESSMENT tối đa một câu trung tính, 300 ký tự; PRACTICE 450 ký tự. Nhưng `build_judge_stage1_inputs`, dòng 659–668 gửi hướng dẫn ASSESSMENT “1–2 ... sentences”, kèm ví dụ khen phương án “hợp lý”. [conversation.py](../ai-service/adaptive_questioning/evidence/conversation.py), dòng 6–7 lại dùng trần 420/550 ký tự.

**Hệ quả:** trong cùng một lời gọi, model phải tự quyết định ưu tiên chỉ dẫn nào; lời khen có thể hàm ý phán xét đúng/sai trong khi yêu cầu nền đòi trung tính. Đây là mâu thuẫn xác nhận từ mã; mức ảnh hưởng cần đo trên model.

**Ưu tiên sửa:** có một policy feedback duy nhất cho mỗi session_purpose, sinh instruction và giới hạn validator từ cùng policy; dùng ví dụ nhất quán.

## 8. P2 · Metric judge chưa so sánh trực tiếp các đầu ra điều khiển phỏng vấn mới

**Bằng chứng:** [metrics.py](../ai-service/adaptive_questioning/optimization/metrics.py), dòng 157–186 so sánh observation/performance, tình trạng gap, inability và audit ngữ nghĩa. Không so sánh trực tiếp `requirement_checks`, `gap_cause`, `clarification_draft`, `missing_evidence_id` với gold. `validate_judgment` được gọi ở đây tập trung IDs, trích dẫn và tính nhất quán nhãn, không thay thế chấm đúng các đầu ra đó. `_project_judge_examples`, compiler dòng 156–175, cũng chỉ chiếu phần assessment truyền thống.

**Hệ quả:** metric có thể bỏ sót sai lệch ở các đầu ra mà workflow dùng để hỏi tiếp/chẩn đoán. Audit ngữ nghĩa có thể phát hiện một phần, nhưng không có đo lường chuyên biệt cho các trường này.

**Ưu tiên sửa:** bổ sung gold và metric cho từng check, nguyên nhân gap và câu làm rõ; kiểm tra kết quả routing bằng benchmark workflow. Báo riêng độ chính xác chấm, chất lượng câu hỏi và tỷ lệ phát được câu đúng chuẩn.

## Diễn giải kết quả đã có

[Báo cáo PR 10–12](../ai-service/benchmarks/depth_difficulty_20261214/pr12/REPORT.md) ghi nhận PR 8–9 phát 483/600 câu, 147/600 đúng cả L/D; PR 10–12 phát 174/600, 101/600 đúng cả hai. Báo cáo nói rõ dữ liệu thu trước sửa ngoại tuyến. Workspace hiện đã đổi sang ba mức D và có best-candidate/fallback mới; các số cũ không đo bản hiện tại và không phải A/B DSPy với prompt thủ công.

Các artifact hiện chứa few-shot demos. `LabeledFewShot` chỉ chọn ví dụ có nhãn, không tìm instruction bằng metric; xem [mã DSPy 3.4.1](https://github.com/stanfordnlp/dspy/blob/3.4.1/dspy/teleprompt/vanilla.py). Đây là baseline hợp lệ, chưa phải bằng chứng chất lượng đã được tối ưu. Prompt dài, JSON context hoặc việc dùng Predict thay cho ChainOfThought tự chúng không chứng minh lỗi.

## Thứ tự xử lý và phép đo cần có

1. Chặn rò anchor và sửa điều kiện phát câu/fallback ở mục 1; thống nhất feedback.
2. Cho compiler, artifact loader và production dùng cùng chương trình ở mục 2–3.
3. Sửa validation split, biến đổi sau optimizer, metric và benchmark hội thoại ở mục 4–6, 8.
4. Chạy cùng test set độc lập qua ba biến thể: prompt thủ công hiện tại, DSPy zero-shot, DSPy optimized. Giữ model, adapter, ngân sách token, routing và retry tương đương. Chấm ẩn nhãn; báo số câu đạt chuẩn trên tổng số lượt cùng tỷ lệ phát, rò đáp án, grading/routing, độ trễ và chi phí. Chọn trên dev; báo test một lần cho artifact cuối.

## Kiểm chứng ngoại tuyến

Bốn phép thử cục bộ dùng thư viện chuẩn Python, AST và hàm giả lập để kiểm tra cách rút gọn lịch sử, tham số random search, việc ghi đè instruction và nhánh dự phòng. Phạm vi kiểm tra còn bao gồm các trường mà metric đọc và nội dung các artifact JSON. Kết quả chỉ áp dụng cho phiên bản mã lúc kiểm tra.

Runtime Python có sẵn không cài `dspy` hoặc `pytest`, nên chưa chạy bộ pytest của dự án hay render prompt qua adapter thật. Những probe này xác nhận hành vi mã đã nêu, không thay thế phép đo chất lượng LLM hoặc kiểm thử tích hợp đầy đủ.

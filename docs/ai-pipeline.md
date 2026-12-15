# Pipeline AI

[Mục lục](README.md) · [API](api.md)

Pipeline sản phẩm gồm **matching CV–JD → phân tích khoảng trống kỹ năng → phỏng vấn theo bằng chứng**. Điểm matching mô tả sự phù hợp CV/JD; kết quả phỏng vấn được xác định từ câu trả lời và tiêu chí đánh giá của phiên.

## Module 1: Matching CV–JD

Entrypoint sản phẩm là [product_pipeline.py](../ai-service/matching_cv/app/services/product_pipeline.py), được gọi từ [unified.py](../ai-service/matching_cv/app/api/v1/endpoints/unified.py).

Các bước chính:

1. Đọc/làm sạch văn bản CV và JD, trích xuất kỹ năng cùng trích dẫn nguồn. Đường mặc định dùng DSPy explicit extraction ở chế độ compact.
2. Chuẩn hóa kỹ năng, tạo biểu diễn SBERT và phân tích quan hệ kỹ năng để xây đồ thị.
3. Xác định trọng số yêu cầu JD và các cặp JD–CV. Bằng chứng tương đương được kiểm tra riêng, không suy ra chỉ từ độ giống ngữ nghĩa cao.
4. Khi cần điểm GNN, suy luận với checkpoint tương thích và trả dữ liệu đã chuẩn hóa cho Module 2.

`Module1Output` chứa `cv_skills`, `jd_skills`, `match_results` và `matcher_source`. Kỹ năng JD không tìm được cặp dùng `matched_cv_skill_id="none"`, `soft_match=0`. `verified_equivalent` ghi nhận cặp tương đương đã xác minh. Trọng số JD là dữ liệu bắt buộc trong luồng phân tích; không có trọng số hợp lệ thì API có thể trả 503.

Đường sản phẩm giữ các cờ riêng để giảm dữ liệu trung gian không dùng đến. Giao diện orchestrator phục vụ nghiên cứu vẫn tồn tại; khi sửa matching, kiểm tra cả output native và standardized để tránh lệch hợp đồng.

### Điểm matching và model

`PRODUCT_MATCHING_SCORE_MODE` có hai giá trị:

| Giá trị | Cách tính |
| --- | --- |
| `gnn` (mặc định) | Điểm DepSim v5 từ SBERT và GNN có xét quan hệ phụ thuộc |
| `skill_gap_readiness` | Độ bao phủ có trọng số từ kết quả Module 1 và năng lực ước lượng Module 2 |

Hai chế độ có ý nghĩa khác nhau; ghi nhận chế độ khi đánh giá hoặc so sánh kết quả. `report.matching_score` nằm trong `[0, 1]`, có thể là `null` khi không có điểm. Không đổi `null` thành `0` ở tầng hiển thị.

SBERT mặc định là `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`, embedding 768 chiều, có revision cố định trong [cấu hình matching](../ai-service/matching_cv/app/core/config.py). Đổi model/revision cần kiểm tra [embedding contract](../ai-service/matching_cv/app/core/embedding_contract.py) và checkpoint.

Checkpoint mặc định là `paper_aligned_hybrid_gnn_v5_dep_metric.pt`. Loader kiểm tra tính tương thích và nguồn checkpoint; không dùng trọng số khởi tạo ngẫu nhiên để tạo điểm chính thức. `GNN_REQUIRE_CHECKPOINT=true` buộc tải/kiểm tra ngay lúc startup; production bật cờ này. Xem [cài đặt](setup.md) để chuẩn bị file và cache model.

## Module 2: Skill gap

Lõi điều phối là [SkillGapWorkflow](../ai-service/skill_gap/graph/workflow.py). File giữ tên `graph/workflow.py` nhưng pipeline hiện tại không phụ thuộc LangGraph:

```text
CV + output Module 1                 JD + output Module 1
          |                                  |
   Phân đoạn bằng chứng          Phân tích yêu cầu và nhiệm vụ
          +----------------+-----------------+
                           |
                  Ước lượng năng lực CV
                           |
                Tính gap và mức ưu tiên
                           |
          Kiểm tra bằng chứng CV cho nhiệm vụ JD
```

Hai nhánh đầu chạy đồng thời. LLM hỗ trợ đọc nguồn và nhận diện bằng chứng; `GapDetector` tính khoảng trống và mức ưu tiên bằng logic tất định. Chỉ cặp tương đương đã xác minh được cấp hệ số chuyển giao đầy đủ; các cặp một phần bị giới hạn theo chính sách.

Response sản phẩm có `analysis_id`, `skills[]`, `report`. Mỗi kỹ năng giữ thông tin phục vụ người dùng và phỏng vấn như `priority`, `semantic_alignment`, `required_proficiency`, `importance_weight`, `cv_evidence_spans`, `job_tasks`. `jd_evidence_spans` chỉ được phát ra khi có trích dẫn cấp kỹ năng mà chưa có nhiệm vụ tương ứng.

Các chẩn đoán như `candidate_proficiency`, `gap_magnitude`, `flags`, `is_substituted` thuộc kết quả nội bộ, được lược khỏi `skills[]` công khai. `report.degraded` báo phân tích suy giảm chất lượng; cần giữ cờ này khi lưu và hiển thị. Các schema nằm trong [domain/models.py](../ai-service/skill_gap/domain/models.py) và [api/schemas.py](../ai-service/skill_gap/api/schemas.py).

## Module 3: Phỏng vấn theo bằng chứng

Lõi nghiệp vụ nằm trong [evidence/workflow.py](../ai-service/adaptive_questioning/evidence/workflow.py); hợp đồng ở [models.py](../ai-service/adaptive_questioning/evidence/models.py).

- **Blueprint** chuyển nhiệm vụ JD và skill gap thành objective/criteria, gắn bằng chứng nguồn và mức mục tiêu. Độ sâu (`depth`) và độ khó (`difficulty`) là hai chiều riêng.
- **Câu hỏi** được chọn/sinh theo objective, trạng thái bằng chứng và ngân sách câu hỏi/thời gian. Phiên hỗ trợ đánh giá hoặc luyện tập, câu hỏi hỗn hợp hoặc tập trung, text hoặc voice.
- **Đánh giá** đối chiếu câu trả lời với criteria, kiểm tra trích dẫn và lưu bằng chứng. Hint, khả năng trả lời độc lập, mâu thuẫn và kiểm chứng chuyển giao ảnh hưởng cách kết luận.
- **Thích ứng** chọn hỏi tiếp, làm rõ, kiểm chứng, chuyển objective hoặc kết thúc từ trạng thái hiện tại.
- **Báo cáo** tổng hợp theo tiêu chí; phân biệt chưa được đánh giá, thiếu bằng chứng và đã chứng minh được mức mục tiêu. Chi tiết phản hồi được lọc trong khi phiên đang diễn ra.

Backend lưu snapshot và quản lý chuyển trạng thái. AI nhận snapshot rồi trả `snapshot` mới cùng `public`. Các field phỏng vấn đã loại bỏ như `belief`, `raw_belief` không thuộc mô hình hiện tại; schema V2 dùng `extra="forbid"` ở các hợp đồng liên quan. Khi đổi schema, kiểm tra cả dữ liệu backend đã lưu và output gửi frontend.

### Coding, voice và avatar

Bài coding đi qua code runner để chạy thử/kiểm chứng. Kết quả thực thi hỗ trợ đánh giá bài làm và không thay thế toàn bộ tiêu chí phỏng vấn. Preview có API job riêng. Sáu ngôn ngữ hỗ trợ: Python, JavaScript, SQL, Java, C++ và Go.

Voice dùng [voice/routes.py](../ai-service/voice/routes.py) cho STT/TTS, qua backend để xác thực và kiểm soát nội dung. Avatar Simli cần tài khoản/khóa riêng. Cấu hình voice/avatar không phải điều kiện để chạy phiên text.

## Artifact, cache và nhà cung cấp

Artifact compact explicit extraction gồm JSON và manifest trong [compiled_modules](../ai-service/matching_cv/dspy_modules/compiled_modules). Loader kiểm tra contract và SHA-256. Loader phục vụ inference nằm trong các module `artifacts.py`; compiler là công cụ tạo artifact ngoại tuyến.

Khi sửa signature, instructions, schema hoặc demo, cần kiểm tra lại artifact/manifest và đánh giá tương ứng. Hướng dẫn tối ưu phỏng vấn nằm trong [optimization/README.md](../ai-service/adaptive_questioning/optimization/README.md).

[StageCheckpointStore](../ai-service/app/stage_checkpoint.py) và các cache chuẩn bị giúp tái sử dụng công việc theo input/revision. Khi đổi pipeline, kiểm tra key, refresh và việc sao chép kết quả cache để tránh dùng kết quả cũ hoặc sửa trạng thái dùng chung.

Backend có thể cung cấp model, policy và credentials runtime qua trang quản trị AI. Cấu hình runtime đã kích hoạt có thể thay các giá trị mặc định từ env; khi điều tra lỗi, đối chiếu revision đang dùng. [provider_routing.py](../ai-service/app/provider_routing.py) quản lý giới hạn đồng thời và chuyển tuyến nhà cung cấp. Cấu hình fallback OpenRouter và fallback trực tiếp cho phỏng vấn là hai cơ chế riêng; biến đầy đủ ở [ai-service/.env.example](../ai-service/.env.example).

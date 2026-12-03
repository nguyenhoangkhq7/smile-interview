# Thiết kế & Chuẩn hóa Cơ sở Dữ liệu (ERD 3NF) — Hệ thống Smile Interview

Tài liệu mô tả lược đồ cơ sở dữ liệu PostgreSQL 17 của **Smile Interview** và quá trình chuẩn hóa dữ liệu cho chương Thiết kế Cơ sở Dữ liệu của khóa luận.

Flyway quản lý lược đồ gọn trong **5 phiên bản theo miền nghiệp vụ (`V1`–`V5`)**. Các sơ đồ và từ điển ở mục 2–3 mô tả cấu trúc nền theo các miền này. [Mô tả lược đồ hiện tại](#lược-đồ-hiện-tại-v1v5-sau-gộp-bảng-thuần-3nf)

## Lược đồ hiện tại (`V1`–`V5`, sau gộp bảng thuần 3NF)

Lược đồ hiện có **39 bảng nghiệp vụ** (giảm 11 bảng so với mốc 50 bảng trước khi gộp, chưa tính bảng lịch sử Flyway) và **0 cột lưu trữ `JSON` hoặc `JSONB`**. View `interview_configuration_payloads` vẫn dựng cột `JSONB` khi truy vấn để giữ nguyên hợp đồng API.

5 phiên bản Flyway theo thứ tự DAG phụ thuộc:

1. [V1__identity_and_documents.sql](../../backend/src/main/resources/db/migration/V1__identity_and_documents.sql) — **4 bảng**: `users`, `resumes`, `job_descriptions`, `managed_cv_objects`.
2. [V2__application_profiles_and_rubrics.sql](../../backend/src/main/resources/db/migration/V2__application_profiles_and_rubrics.sql) — **11 bảng**: `application_profiles`, `profile_cv_skills`, `profile_eligibility_conditions`, `profile_skills`, `profile_skill_tasks`, `profile_objectives`, `profile_criteria`, `profile_blueprint_modes`, `profile_blueprint_mode_criteria`, `profile_evidence_texts`, `hr_submission_rules`.
3. [V3__interview_sessions_and_evidence.sql](../../backend/src/main/resources/db/migration/V3__interview_sessions_and_evidence.sql) — **7 bảng**: `interview_sessions`, `interview_configurations`, `interview_configuration_focus_skills`, `interview_turns`, `interview_objective_assessments`, `interview_evidences`, `interview_commands`.
4. [V4__study_plans_and_drills.sql](../../backend/src/main/resources/db/migration/V4__study_plans_and_drills.sql) — **9 bảng**: `study_plans`, `study_tasks`, `study_task_checklist_items`, `study_task_resources`, `study_drill_templates`, `study_drill_attempts`, `study_drill_questions`, `study_drill_options`, `study_drill_checklist`.
5. [V5__jobs_notifications_admin_and_payloads.sql](../../backend/src/main/resources/db/migration/V5__jobs_notifications_admin_and_payloads.sql) — **8 bảng**: `skill_gap_jobs`, `analysis_push_subscriptions`, `analysis_push_deliveries`, `ai_runtime_configuration`, `admin_audit_log`, `admin_audit_changes`, `relational_payloads`, `relational_payload_nodes`.

Các nhóm bảng đã được gộp từ mốc 50 bảng xuống 39 bảng (giữ nguyên 100% nghiệp vụ và 0 cột `JSONB`):

| Dữ liệu gộp | Giảm | Khóa và ràng buộc sau khi gộp |
|---|---|---|
| Hợp nhất Rubric & Blueprint (`profile_blueprint_objectives`, `profile_blueprint_criteria` → `profile_objectives`, `profile_criteria`) | -2 | Một nguồn chân lý duy nhất cho mục tiêu & tiêu chí rubric. `store_profile_blueprint_if_absent` ghi thẳng vào `profile_objectives` / `profile_criteria`, bỏ đồng bộ kép. |
| Hợp nhất Preset & cấu hình phỏng vấn (`system_interview_presets`, `hr_interview_presets`, `interview_recheck_references` → `interview_configurations`) | -3 | Bỏ bảng legacy `hr_interview_presets` không còn tham chiếu; gộp `preset_revision` và cặp tham chiếu `recheck_task_id`/`recheck_checklist_item_id` vào `interview_configurations` với ràng buộc `CHECK` độc quyền chủ sở hữu. |
| Hợp nhất 5 bảng trích dẫn văn bản (`profile_skill_evidences`, `profile_cv_skill_evidences`, `profile_eligibility_cv_quotes`, `profile_skill_task_texts`, `profile_blueprint_evidence_spans` → `profile_evidence_texts`) | -4 | Dùng 5 khóa ngoại `ON DELETE CASCADE` độc quyền (`num_nonnulls(...) = 1`) kết hợp cột phân loại `kind` và partial B-Tree index theo từng bảng cha. |
| Hợp nhất dữ liệu HR 1:1 (`hr_submissions` → `application_profiles`, `hr_skill_reviews` → `profile_skills`) | -2 | Mỗi hồ sơ tự động nằm trong hàng đợi HR nên lưu trực tiếp các cột `hr_*` trên `application_profiles`; đánh giá HR từng kỹ năng lưu trực tiếp `hr_finding`/`hr_reviewed_by`/`hr_reviewed_at` trên `profile_skills`. |

[Kiểm tra lược đồ 39 bảng 3NF](../../backend/src/test/resources/consolidated-3nf-schema-assertions.sql) · [Script xác minh PostgreSQL 17](../../scripts/verify-evidence-migration.ps1)

---

### Lịch sử chuẩn hóa trước khi gộp thành `V1`–`V5` (mốc V29 cũ — 50 bảng)

Lược đồ ở mốc V29 cũ từng có **50 bảng nghiệp vụ** và **0 cột lưu trữ `JSON` hoặc `JSONB`**. Số bảng giảm từ 53 ở V27, chưa tính bảng lịch sử Flyway. View `interview_configuration_payloads` vẫn dựng một cột `JSONB` khi truy vấn để phục vụ API.

| Dữ liệu gộp | Khóa và ràng buộc sau khi gộp |
|---|---|
| Phần đầu báo cáo CV–JD vào `application_profiles` | Khóa hồ sơ xác định phần đầu báo cáo. `analysis_analyzed_at` đánh dấu hồ sơ đã có báo cáo. Các bảng chi tiết vẫn là quan hệ một-nhiều và chỉ nhận dữ liệu cho hồ sơ đã có báo cáo. Khóa ngoại ghép giới hạn kỹ năng CV được ghép trong chính hồ sơ đó. |
| Dẫn chứng và kết quả kỳ vọng vào `profile_skill_task_texts` | Khóa `(kind, id)` giữ được cả hai bản ghi nếu hai bảng nguồn từng cấp cùng UUID. `kind` phân biệt vai trò nghiệp vụ và `sort_order` giữ thứ tự trong mỗi loại. |
| Đáp án đã chọn vào `study_drill_questions` | Khóa `(attempt_id, question_index)` xác định tối đa một đáp án đã chọn. Khóa ngoại ghép bảo đảm đáp án thuộc đúng câu hỏi và ràng buộc trì hoãn chỉ cho phép lưu lựa chọn trên lượt đã nộp. |

Các trường hợp cần nêu khi đánh giá chuẩn hóa:

- `study_plans.application_profile_id`, `study_tasks.plan_id` và `interview_sessions.standalone_user_id` có thể suy ra trên tập con còn tham chiếu đến phiên nguồn, tác vụ cha hoặc tài liệu. Khi xóa tham chiếu tùy chọn, hồ sơ, kế hoạch và chủ phiên độc lập vẫn được giữ. Các khóa ngoại ghép kiểm tra phạm vi khi có tham chiếu.
- Trong `interview_commands`, `response_payload_id` xác định `session_id`. `session_id` thuộc khóa ứng viên `(session_id, request_id)`, nên riêng phụ thuộc này thỏa 3NF. Vì nhiều lệnh có thể chia sẻ một payload phản hồi, phụ thuộc này vẫn vi phạm BCNF.
- Trong `profile_skills`, kỹ năng CV được ghép xác định hồ sơ nếu có tham chiếu. `application_profile_id` thuộc khóa ứng viên `(application_profile_id, skill_code)`, nên phụ thuộc này tương thích với 3NF. Kỹ năng yêu cầu vẫn thuộc hồ sơ khi chưa ghép được CV.
- `interview_configurations` dùng chung cấu trúc cho phiên, preset hệ thống và preset HR. Ba cột chế độ trong `interview_sessions` lưu giá trị hiệu lực, kể cả khi cấu hình yêu cầu còn thiếu hoặc phiên chưa chạy. `interview_recheck_references` tách riêng phụ thuộc `checklist_item_id → task_id` để giữ tham chiếu lịch sử sau khi checklist bị xóa.
- Tên người thực hiện trong nhật ký audit và mã rubric trong kết quả phiên lưu giá trị tại thời điểm phát sinh. `hr_submissions` đại diện cho nghiệp vụ chia sẻ hồ sơ, có vòng đời phân công, rút hồ sơ và quyết định riêng. Quy tắc HR bản nháp và bản đang áp dụng có thể thay đổi độc lập. Hai bảng payload giữ quan hệ một-nhiều giữa tài liệu và các nút, phục vụ cả phiên và audit.

[Migration V28](../../backend/src/main/resources/db/migration/V28__consolidate_profile_analysis_records.sql) · [Migration V29](../../backend/src/main/resources/db/migration/V29__store_drill_selection_on_question.sql) · [Kiểm tra V28](../../backend/src/test/resources/profile-analysis-consolidation-assertions.sql) · [Kiểm tra V29](../../backend/src/test/resources/drill-question-selection-assertions.sql)

## Lược đồ sau V27

Lược đồ có **53 bảng nghiệp vụ**, giảm 5 bảng so với V23, và có **0 cột `JSON` hoặc `JSONB`**. Con số 53 không tính bảng lịch sử migration do Flyway quản lý.

| Bảng đã gộp | Nơi lưu sau khi gộp |
|---|---|
| `study_drill_exercises`, `study_drill_answers` | `study_drill_attempts` giữ loại đề, nội dung, model và phần tự luận. Câu hỏi, lựa chọn, checklist và đáp án đã chọn tiếp tục dùng bảng con. |
| `ai_runtime_overrides` | `ai_runtime_configuration` giữ các thông số ghi đè trong cùng bản ghi cấu hình. |
| `profile_blueprints` | `application_profiles` giữ trạng thái có blueprint. Mục tiêu và tiêu chí giữ các khóa riêng. |
| `user_password_setup_tokens` | `users` giữ digest và thời hạn của liên kết còn hiệu lực. API tiếp tục kiểm tra thời hạn và hủy digest khi dùng liên kết. |

V24 xử lý quyền sở hữu và trạng thái tính được. V26 bảo đảm mỗi payload có nút gốc, vị trí mảng liên tiếp và nút đã lưu chỉ được xóa qua việc xóa cả payload. V27 chuyển cơ chế thiết lập mật khẩu theo khóa người dùng và suy ra giai đoạn từ bước phân tích đã biết. [Kiểm tra V24–V26](../../backend/src/test/resources/normalized-schema-assertions.sql) · [Kiểm tra V27](../../backend/src/test/resources/setup-token-progress-assertions.sql)

## Lược đồ sau V22

V16 chuyển báo cáo CV–JD, dữ liệu chi tiết theo kỹ năng và kết quả tác vụ phân tích sang các bảng quan hệ. V17 loại bỏ các thuộc tính suy ra được từ quan hệ với kỹ năng trong CV. V18–V22 tiếp tục chuyển 10 cột `JSONB` sang các bảng có thuộc tính và ràng buộc riêng.

| Migration | Dữ liệu đã chuyển | Khóa và phụ thuộc hàm tiêu biểu |
|---|---|---|
| V18 | Quy tắc HR bản nháp và bản đang áp dụng, từng thay đổi trong nhật ký audit | `(profile_id, rule_set, skill_id)` xác định mức yêu cầu, trọng số và cách xử lý khi thiếu kỹ năng. `(audit_id, position)` xác định trường thay đổi và giá trị trước/sau. |
| V19 | Đề bài, câu hỏi, lựa chọn, checklist, bài nộp và đáp án được chọn | `(attempt_id, question_index, option_index)` xác định nội dung lựa chọn. Khóa ngoại bảo đảm đáp án được chọn thuộc đúng câu hỏi của lượt làm. |
| V20 | Cấu hình model và chính sách AI đang ghi đè | `configuration_id` xác định các thông số kiểu hóa. Có bản ghi ghi đè khi quản trị viên lưu cấu hình và xóa bản ghi đó khi khôi phục mặc định. |
| V21 | Cấu hình phiên, preset hệ thống và preset HR theo vị trí | Mỗi cấu hình có đúng một chủ sở hữu. `(configuration_id, position)` xác định kỹ năng ưu tiên. `checklist_item_id` xác định `task_id` của tham chiếu đánh giá lại. |
| V22 | Blueprint, mục tiêu, tiêu chí, dạng câu hỏi và trích dẫn | `(profile_id, objective_index, criterion_index)` xác định tiêu chí và các mốc chấm. Bảng liên kết dạng câu hỏi–tiêu chí giữ khóa ngoại đến hai bên. Rubric đầy đủ dùng để tái dựng blueprint, còn các bảng chiếu hiện có phục vụ liên kết kỹ năng và báo cáo. |

Ở mốc V22, lược đồ còn bốn cột `JSONB` cho trạng thái nội bộ, dữ liệu công khai, phản hồi đã trả và chi tiết audit. [Kiểm tra dữ liệu sau V22](../../backend/src/test/resources/relational-payload-backfill-assertions.sql)

## Lược đồ sau V23

V23 chuyển bốn cột còn lại sang `relational_payloads` và `relational_payload_nodes`. Mỗi payload thuộc một phiên phỏng vấn hoặc một sự kiện audit. Biên nhận trỏ tới phiên bản công khai đã trả. Khóa ngoại ghép `(session_id, response_payload_id)` ràng buộc biên nhận và phiên bản công khai vào cùng một phiên. Khi cập nhật phiên, bản công khai còn được biên nhận tham chiếu sẽ được giữ để phục vụ phát lại. [Migration V23](../../backend/src/main/resources/db/migration/V23__normalize_interview_and_audit_payloads.sql)

```mermaid
erDiagram
    INTERVIEW_SESSIONS ||--o| RELATIONAL_PAYLOADS : has_snapshot
    INTERVIEW_SESSIONS ||--o{ RELATIONAL_PAYLOADS : owns_public_versions
    INTERVIEW_SESSIONS o|--o| RELATIONAL_PAYLOADS : points_to_current_public
    RELATIONAL_PAYLOADS ||--o{ INTERVIEW_COMMANDS : supplies_saved_response
    ADMIN_AUDIT_LOG ||--o| RELATIONAL_PAYLOADS : owns_details
    RELATIONAL_PAYLOADS ||--|{ RELATIONAL_PAYLOAD_NODES : contains
    RELATIONAL_PAYLOAD_NODES o|--o{ RELATIONAL_PAYLOAD_NODES : contains_children
```

- Trong `relational_payloads`, khóa `id` xác định chủ sở hữu và định danh nội dung công khai. Ràng buộc duy nhất cho phép một snapshot hiện tại trên mỗi phiên và chia sẻ cùng một bản công khai giữa các biên nhận của phiên đó.
- Trong `relational_payload_nodes`, `(payload_id, node_no)` xác định nút cha, tên thuộc tính hoặc vị trí mảng, kiểu và giá trị nguyên tố. Đối tượng và mảng có hàng đại diện riêng. Chuỗi, số và boolean lưu bằng cột SQL tương ứng. Các chỉ mục duy nhất ràng buộc tên thuộc tính và vị trí trong từng nút cha.
- Các bảng `interview_turns`, `interview_objective_assessments` và `interview_evidences` tiếp tục cung cấp dữ liệu nghiệp vụ cho báo cáo. Hai bảng mới biểu diễn cấu trúc tài liệu trao đổi với AI, dữ liệu công khai theo phiên bản và ngữ cảnh audit.

Sau V23, các bảng lưu trữ có **0 cột `JSON` hoặc `JSONB`**. Backend tái dựng JSON theo hợp đồng API hiện tại. Migration đối chiếu từng payload cũ trước khi xóa cột, bao gồm thứ tự mảng, các giá trị `null`, cấu trúc rỗng và nội dung biên nhận cũ. [Kiểm tra V23](../../backend/src/test/resources/interview-audit-payload-assertions.sql) · [Ràng buộc PostgreSQL](https://www.postgresql.org/docs/17/ddl-constraints.html)

---

## 1. Phân tích các tồn tại của lược đồ cũ (`V1`–`V22`) và kết quả chuẩn hóa

Trước khi tái cấu trúc, lược đồ cũ tích lũy qua 22 bản migration có 8 nhóm vấn đề nghiêm trọng về mặt lý thuyết cơ sở dữ liệu quan hệ:

| STT | Tồn tại ở lược đồ cũ (`V1`–`V22`) | Hệ quả kỹ thuật & học thuật | Giải pháp ở lược đồ mới (`V1`–`V5`) |
| --- | --- | --- | --- |
| 1 | **Vòng lặp khóa ngoại (Circular FK)** giữa `users.default_resume_id` → `resumes.id` và `resumes.user_id` → `users.id` | Đồ thị phụ thuộc có chu trình, khó xóa dữ liệu sạch, không đảm bảo CV mặc định thuộc đúng chủ sở hữu ở tầng DB | Xóa cột `users.default_resume_id`; thay bằng `resumes.is_default BOOLEAN` + Partial Unique Index `uq_resumes_user_default ON resumes(user_id) WHERE is_default = TRUE` |
| 2 | **Vi phạm 1NF & 2NF/3NF bằng sao chép dữ liệu (Denormalized Snapshot Duplication)** trên `application_profiles` (`cv_filename`, `jd_title`, `cv_text`, `jd_text`, `skill_gap_json`) và `sessions` | Nhân bản toàn bộ văn bản CV/JD nhiều lần, gây bất thường cập nhật (update anomaly) và phình dung lượng | Coi `resumes` và `job_descriptions` là **immutable documents** (tải lên mới tạo bản ghi mới); `application_profiles` chỉ giữ FK `(user_id, resume_id)` và `(user_id, jd_id)`; tách phân tích tạm trước khi tạo hồ sơ sang `session_analyses` (1:0..1) |
| 3 | **Trùng lặp thực thể & kiểu khóa chính không nhất quán**: `sessions.id` là `VARCHAR(255)` (chứa prefix `session-...`), còn `interview_runs` tách bảng 1:1 kèm cột chết (`blueprint_json`, `dynamic_state_json`), `session_turns` legacy V1, `hr_evaluations` chết | Phân mảnh bảng 1:1 vô nghĩa, ép kiểu `pg_input_is_valid(..., 'uuid')` trong SQL báo cáo, lẫn lộn dữ liệu V1 và V2 | Hợp nhất `sessions` + `interview_runs` thành **1 bảng duy nhất `interview_sessions` (`id UUID PRIMARY KEY`)**; loại bỏ hoàn toàn bảng chết `hr_evaluations`, `session_turns` và tài khoản seed `HR` |
| 4 | **Dữ liệu cốt lõi chôn trong chuỗi `TEXT` chứa JSON** (`skill_gap_json`, `blueprint_json`, `snapshot_json`, `public_json`) | Không thể đặt khóa ngoại, không thể đánh index, phải parse `jsonb_array_elements` khi thống kê Admin | Chuẩn hóa thành **6 bảng quan hệ 3NF**: `profile_skills`, `profile_objectives`, `profile_criteria`, `interview_turns`, `interview_objective_assessments`, `interview_evidences`; đồng thời chuyển toàn bộ cột JSON còn lại sang `JSONB` kèm `CHECK (jsonb_typeof(...) = ...)` |
| 5 | **Phụ thuộc bắc cầu (Transitive Dependency — vi phạm 3NF)** và khóa ngoại lỏng kiểu chuỗi ở `study_tasks` (`skill_id VARCHAR`, `gap_source_objective_id VARCHAR`, `gap_source_attempt_number`) & `study_task_checklist_items` (`source_criterion_id VARCHAR`, `source_attempt_number`) | `attempt_number` phụ thuộc bắc cầu vào `source_session_id` (`task -> source_session_id -> attempt_number`); tham chiếu chuỗi không đảm bảo toàn vẹn tham chiếu | Thay thế bằng khóa ngoại `UUID` thực: `source_profile_skill_id`, `source_profile_objective_id`, `source_profile_criterion_id`, `source_session_id`; xóa hoàn toàn các cột `attempt_number` dư thừa (suy xuất qua `JOIN interview_sessions`) |
| 6 | **Vi phạm quy tắc độc quyền (Mutual Exclusivity)** trên `sessions` | Một phiên thuộc `application_profile` vẫn có thể mang đồng thời `resume_id`/`jd_id` riêng lẻ, gây mơ hồ nguồn dữ liệu | Bổ sung `CONSTRAINT ck_session_profile_exclusivity`: phiên độc lập có `application_profile_id IS NULL AND attempt_number IS NULL`, còn phiên thuộc hồ sơ bắt buộc `application_profile_id IS NOT NULL AND attempt_number IS NOT NULL AND resume_id IS NULL AND jd_id IS NULL` |
| 7 | **Thiếu toàn vẹn sở hữu chéo (Cross-User Ownership Integrity)** | Có thể chèn bản ghi trỏ `resume_id`, `jd_id`, `application_profile_id` hoặc `session_id` thuộc user khác nếu bỏ sót kiểm tra ứng dụng | Áp dụng **Composite Foreign Key** `(user_id, resume_id)`, `(user_id, jd_id)`, `(user_id, application_profile_id)`, `(owner_id, session_id)` tham chiếu tới các ràng buộc `UNIQUE(user_id, id)` tương ứng |
| 8 | **Lệch múi giờ thời gian (`TIMESTAMP` không timezone lẫn `TIMESTAMPTZ`)** và trạng thái viết dạng chuỗi tự do (`'In progress'`, `'Not started'`) | Báo cáo Admin phải truyền song song `LocalDateTime` và `OffsetDateTime`; dễ sai chính tả trạng thái | Chuẩn hóa **100% `TIMESTAMPTZ`** trên mọi bảng (`Instant`/`OffsetDateTime` trong Java); chuẩn hóa `interview_sessions.status` sang enum cố định `NOT_STARTED`, `IN_PROGRESS`, `COMPLETED`, `STOPPED_EARLY`, `CANCELLED` |

---

## 2. Sơ đồ ERD tổng thể

Để dễ trình bày và đọc rõ trên trang giấy A4 của báo cáo khóa luận, lược đồ 24 bảng được trình bày thành **2 sơ đồ ERD** tách biệt theo miền nghiệp vụ:

### 2.1. ERD #1 — Core Business Domain (16 bảng, 3NF, Acyclic DAG)

Bao gồm 4 Bounded Context cốt lõi: **Identity & Documents (`V1`)**, **Application Profiles & Rubrics (`V2`)**, **Interview Sessions & Evidence Ledger (`V3`)** và **Study Plans (`V4`)**.

```mermaid
erDiagram
    users {
        uuid id PK
        varchar username
        varchar email UK
        varchar password_hash
        varchar role
        varchar phone_number
        varchar avatar_url
        timestamptz locked_at
        varchar lock_reason
        bigint token_version
        bigint row_version
        timestamptz created_at
    }

    resumes {
        uuid id PK
        uuid user_id FK
        varchar file_name
        text raw_text
        varchar file_url
        boolean is_default
        timestamptz created_at
    }

    job_descriptions {
        uuid id PK
        uuid user_id FK
        varchar title
        text raw_text
        varchar file_url
        timestamptz created_at
    }

    application_profiles {
        uuid id PK
        uuid user_id FK
        uuid resume_id FK
        uuid jd_id FK
        varchar title
        varchar company
        varchar role_title
        numeric matching_score
        boolean analysis_degraded
        jsonb gap_report_json
        jsonb blueprint_json
        timestamptz created_at
        timestamptz deleted_at
    }

    profile_skills {
        uuid id PK
        uuid application_profile_id FK
        varchar skill_code
        varchar skill_name
        varchar matched_cv_skill_name
        varchar semantic_alignment
        numeric required_proficiency
        numeric importance_weight
        boolean is_core
        numeric priority
        text context_job
        jsonb details_json
        int sort_order
    }

    profile_objectives {
        uuid id PK
        uuid application_profile_id FK
        varchar skill_code FK
        varchar objective_code
        text claim
        smallint target_depth
        smallint extension_depth
        varchar rubric_fingerprint
        int sort_order
    }

    profile_criteria {
        uuid id PK
        uuid profile_objective_id FK
        varchar criterion_code
        text description
        boolean is_essential
        int sort_order
    }

    interview_sessions {
        uuid id PK
        uuid user_id FK
        uuid application_profile_id FK
        int attempt_number
        uuid resume_id FK
        uuid jd_id FK
        varchar role_title
        varchar status
        varchar interaction_mode
        varchar session_purpose
        varchar focused_question_mode
        varchar termination_reason
        smallint weighted_readiness_percent
        smallint user_rating
        text user_feedback_text
        bigint state_version
        jsonb config_json
        jsonb snapshot_json
        jsonb public_json
        timestamptz grading_due_at
        int grading_attempt
        timestamptz created_at
        timestamptz started_at
        timestamptz ended_at
    }

    session_analyses {
        uuid session_id PK,FK
        varchar input_key
        bigint runtime_revision
        jsonb skill_gap_json
        jsonb gap_report_json
        timestamptz analyzed_at
    }

    interview_turns {
        uuid id PK
        uuid session_id FK
        varchar external_turn_id
        int turn_index
        uuid profile_objective_id FK
        varchar objective_code
        varchar question_mode
        smallint question_depth
        varchar action
        text question_text
        text answer_text
        text submitted_code
        text feedback_text
        boolean is_pending
        timestamptz created_at
    }

    interview_objective_assessments {
        uuid id PK
        uuid session_id FK
        uuid profile_objective_id FK
        varchar skill_code
        varchar objective_code
        varchar assessment
        varchar lifecycle
        timestamptz updated_at
    }

    interview_evidences {
        uuid id PK
        uuid turn_id FK
        uuid profile_criterion_id FK
        varchar criterion_code
        varchar observation
        varchar performance
        text response_excerpt
        text rationale
        smallint question_depth
        boolean is_independent
        boolean is_extension
        boolean explicit_inability
        varchar evidence_scope
    }

    study_plans {
        bigint id PK
        uuid application_profile_id FK
        uuid source_session_id FK
        varchar title
        text description
        numeric target_completion_percent
        date target_date
        varchar status
        timestamptz created_at
        timestamptz updated_at
    }

    study_tasks {
        bigint id PK
        bigint plan_id FK
        bigint parent_task_id FK
        varchar skill_code
        uuid source_profile_skill_id FK
        uuid source_profile_objective_id FK
        uuid source_session_id FK
        varchar title
        text notes
        varchar status
        int sort_order
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    study_task_checklist_items {
        bigint id PK
        bigint task_id FK
        uuid source_profile_criterion_id FK
        uuid source_session_id FK
        varchar content
        boolean is_completed
        int sort_order
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    study_task_resources {
        bigint id PK
        bigint task_id FK
        varchar title
        varchar url
        varchar file_name
        bytea file_data
        timestamptz created_at
    }

    users ||--o{ resumes : "owns"
    users ||--o{ job_descriptions : "owns"
    users ||--o{ application_profiles : "owns"
    users ||--o{ interview_sessions : "owns"

    resumes ||--o{ application_profiles : "bound_to"
    job_descriptions ||--o{ application_profiles : "bound_to"
    resumes |o--o{ interview_sessions : "standalone_cv"
    job_descriptions |o--o{ interview_sessions : "standalone_jd"

    application_profiles ||--o{ profile_skills : "decomposes_into"
    profile_skills ||--o{ profile_objectives : "targets"
    profile_objectives ||--o{ profile_criteria : "evaluates_by"

    application_profiles |o--o{ interview_sessions : "tracks_attempts"
    interview_sessions ||--o| session_analyses : "caches_pre_profile_gap"
    interview_sessions ||--o{ interview_turns : "contains"
    interview_sessions ||--o{ interview_objective_assessments : "summarizes"
    interview_turns ||--o{ interview_evidences : "grounds"

    profile_objectives |o--o{ interview_turns : "maps_objective"
    profile_objectives |o--o{ interview_objective_assessments : "maps_objective"
    profile_criteria |o--o{ interview_evidences : "maps_criterion"

    application_profiles ||--o{ study_plans : "has_plans"
    interview_sessions |o--o{ study_plans : "source_session"
    study_plans ||--o{ study_tasks : "contains"
    study_tasks |o--o{ study_tasks : "parent_subtask"
    profile_skills |o--o{ study_tasks : "targets_skill"
    profile_objectives |o--o{ study_tasks : "gap_origin_objective"
    interview_sessions |o--o{ study_tasks : "gap_origin_session"

    study_tasks ||--o{ study_task_checklist_items : "breaks_down_to"
    profile_criteria |o--o{ study_task_checklist_items : "rechecks_criterion"
    interview_sessions |o--o{ study_task_checklist_items : "recheck_origin_session"
    study_tasks ||--o{ study_task_resources : "attaches"
```

---

### 2.2. ERD #2 — Operations, Queue, Notifications & Admin (8 bảng + liên kết Core)

Bao gồm các bảng hạ tầng vận hành, idempotency, hàng đợi bất đồng bộ, Web Push, quản lý vòng đời tệp S3 và quản trị hệ thống (`V1`, `V3`, `V5`).

```mermaid
erDiagram
    users {
        uuid id PK
        varchar email UK
        varchar role
    }

    interview_sessions {
        uuid id PK
        uuid user_id FK
        varchar status
    }

    user_password_setup_tokens {
        uuid user_id PK,FK
        varchar digest UK
        timestamptz expires_at
    }

    managed_cv_objects {
        uuid id PK
        text bucket
        text etag
        timestamptz created_at
        timestamptz retired_at
        timestamptz deleted_at
    }

    interview_commands {
        uuid id PK
        uuid session_id FK
        uuid request_id
        varchar request_hash
        jsonb response_json
        timestamptz created_at
    }

    skill_gap_jobs {
        uuid id PK
        uuid session_id FK
        uuid owner_id FK
        varchar input_key
        varchar status
        varchar phase
        varchar step
        int attempts
        uuid claim_token
        timestamptz priority_at
        timestamptz available_at
        timestamptz claimed_at
        timestamptz lease_until
        timestamptz finished_at
        varchar failure_code
        jsonb result_json
        timestamptz created_at
    }

    analysis_push_subscriptions {
        uuid id PK
        uuid owner_id FK
        varchar endpoint UK
        text p256dh
        text auth_key
        timestamptz created_at
    }

    analysis_push_deliveries {
        uuid job_id PK,FK
        uuid subscription_id PK,FK
        int attempts
        timestamptz available_at
    }

    ai_runtime_configuration {
        smallint id PK
        bigint revision
        jsonb settings
        text credentials
        timestamptz updated_at
        uuid updated_by FK
    }

    admin_audit_log {
        bigint id PK
        timestamptz occurred_at
        uuid actor_id FK
        text actor_name
        varchar peer_address
        varchar action
        varchar target_type
        varchar target_code
        text summary
        jsonb changes
        jsonb details
    }

    users ||--o| user_password_setup_tokens : "setup_token"
    users ||--o{ skill_gap_jobs : "submits"
    interview_sessions ||--o{ interview_commands : "idempotency_log"
    interview_sessions ||--o{ skill_gap_jobs : "analyzes"
    users ||--o{ analysis_push_subscriptions : "registers_device"
    skill_gap_jobs ||--o{ analysis_push_deliveries : "notifies"
    analysis_push_subscriptions ||--o{ analysis_push_deliveries : "receives"
    users |o--o{ ai_runtime_configuration : "updated_by"
    users |o--o{ admin_audit_log : "audited_actor"
```

> **Ghi chú về `managed_cv_objects`**: Bảng quản lý đối tượng S3 được bảo vệ bởi hàm `managed_cv_id(locator TEXT)` và 4 trigger `BEFORE INSERT OR UPDATE` trên `resumes(file_url)`, `job_descriptions(file_url)`, `users(avatar_url)` và `study_task_resources(url)`, ngăn chặn tuyệt đối việc tham chiếu lại tệp đã đánh dấu `retired_at` trong quá trình dọn dẹp rác S3.

---

## 3. Từ điển dữ liệu hoàn chỉnh (Data Dictionary — 24 bảng)

### Nhóm A — Identity, Documents & Managed Storage (`V1__identity_and_documents.sql` — 5 bảng)

| Bảng | Khóa chính (PK) | Khóa ngoại (FK) & Hành vi `ON DELETE` | Ràng buộc `UNIQUE` / `CHECK` & Chỉ mục tiêu biểu | Vai trò nghiệp vụ |
| --- | --- | --- | --- | --- |
| `users` | `id UUID` | Không có (gốc đồ thị DAG) | `UNIQUE(email)`, `role IN ('USER','CANDIDATE','ADMIN')`, `idx_avatar_managed_cv`, trigger `guard_avatar_managed_cv` | Tài khoản người dùng và quản trị viên; quản lý khóa tài khoản & thu hồi JWT qua `token_version` |
| `user_password_setup_tokens` | `user_id UUID` | `user_id -> users(id)` (`CASCADE`) | `UNIQUE(digest)` | Token thiết lập/đặt lại mật khẩu dùng một lần cho tài khoản quản trị mới |
| `resumes` | `id UUID` | `user_id -> users(id)` (`CASCADE`) | `UNIQUE(user_id, id)`, Partial Unique `uq_resumes_user_default ON (user_id) WHERE is_default = TRUE`, `idx_resumes_user_created`, trigger `guard_resume_managed_cv` | Lưu trữ CV bất biến (immutable); cờ `is_default` thay thế vòng lặp FK cũ |
| `job_descriptions` | `id UUID` | `user_id -> users(id)` (`CASCADE`) | `UNIQUE(user_id, id)`, `idx_jds_user_created`, trigger `guard_jd_managed_cv` | Lưu trữ JD bất biến (immutable) thuộc chủ sở hữu |
| `managed_cv_objects` | `id UUID` | Không có (đối chiếu qua trigger `managed_cv_id()`) | `idx_managed_cv_pending ON (bucket, created_at) WHERE etag IS NOT NULL AND deleted_at IS NULL` | Sổ đăng ký đối tượng S3 do hệ thống quản lý phục vụ dọn dẹp tệp mồ côi an toàn |

### Nhóm B — Application Profiles & Normalized Rubrics (`V2__application_profiles_and_rubrics.sql` — 4 bảng)

| Bảng | Khóa chính (PK) | Khóa ngoại (FK) & Hành vi `ON DELETE` | Ràng buộc `UNIQUE` / `CHECK` & Chỉ mục tiêu biểu | Vai trò nghiệp vụ |
| --- | --- | --- | --- | --- |
| `application_profiles` | `id UUID` | `user_id -> users(id)` (`CASCADE`); `(user_id, resume_id) -> resumes(user_id, id)` (`NO ACTION`); `(user_id, jd_id) -> job_descriptions(user_id, id)` (`NO ACTION`) | `UNIQUE(user_id, id)`, `status IN ('DRAFT','ACTIVE')`, `matching_score BETWEEN 0 AND 1`, `status = 'DRAFT' OR gap_report_json IS NOT NULL`, `jsonb_typeof(blueprint_json) = 'object'`, `idx_application_profiles_user_status`, `idx_application_profiles_deleted_at` | Hồ sơ ứng tuyển gắn cặp CV–JD cụ thể (tạo ở trạng thái `DRAFT` khi upload/analyze, chuyển `ACTIVE` khi kích hoạt); lưu tóm tắt điểm khớp và báo cáo phân tích |
| `profile_skills` | `id UUID` | `application_profile_id -> application_profiles(id)` (`CASCADE`) | `UNIQUE(application_profile_id, skill_code)`, `semantic_alignment IN ('MATCH','PARTIAL','MISSING')`, `importance_weight BETWEEN 0 AND 1`, cột sinh tự động `is_core BOOLEAN GENERATED ALWAYS AS (importance_weight >= 0.7) STORED` | Phân rã chuẩn 3NF danh sách kỹ năng yêu cầu của JD và kết quả đối chiếu từ CV |
| `profile_objectives` | `id UUID` | `application_profile_id -> application_profiles(id)` (`CASCADE`); `(application_profile_id, skill_code) -> profile_skills(application_profile_id, skill_code)` (`CASCADE`) | `UNIQUE(application_profile_id, objective_code)`, `target_depth BETWEEN 1 AND 4`, `extension_depth BETWEEN 1 AND 4`, `sort_order >= 0` | Các mục tiêu đánh giá cố định (rubric objectives) sinh từ blueprint của hồ sơ |
| `profile_criteria` | `id UUID` | `profile_objective_id -> profile_objectives(id)` (`CASCADE`) | `UNIQUE(profile_objective_id, criterion_code)`, `sort_order >= 0` | Các tiêu chí chấm điểm chi tiết của từng mục tiêu; đích tham chiếu 3NF của bằng chứng và checklist |

### Nhóm C — Unified Interview Sessions & Evidence Ledger (`V3__interview_sessions_and_evidence.sql` — 6 bảng)

| Bảng | Khóa chính (PK) | Khóa ngoại (FK) & Hành vi `ON DELETE` | Ràng buộc `UNIQUE` / `CHECK` & Chỉ mục tiêu biểu | Vai trò nghiệp vụ |
| --- | --- | --- | --- | --- |
| `interview_sessions` | `id UUID` | `user_id -> users(id)` (`CASCADE`); `(user_id, application_profile_id) -> application_profiles(user_id, id)` (`CASCADE DEFERRABLE`); `(user_id, resume_id) -> resumes(user_id, id)` (`SET NULL(resume_id) DEFERRABLE`); `(user_id, jd_id) -> job_descriptions(user_id, id)` (`SET NULL(jd_id) DEFERRABLE`) | `UNIQUE(user_id, id)`, `UNIQUE(application_profile_id, id)`, `UNIQUE(application_profile_id, attempt_number)`, `ck_session_profile_exclusivity`, `uq_profile_active_session` (1 phiên đang mở/hồ sơ), `status IN (...)`, `interaction_mode IN ('TEXT','VOICE')`, `session_purpose IN ('ASSESSMENT','PRACTICE','RECHECK')`, `weighted_readiness_percent BETWEEN 0 AND 100`, `user_rating BETWEEN 1 AND 5`, `state_version >= 0`, `idx_interview_sessions_grading_due` | Thực thể thống nhất cho phiên phỏng vấn (hợp nhất `sessions` + `interview_runs`), quản lý vòng đời, hàng đợi chấm điểm và state snapshot JSONB |
| `session_analyses` *(đã bỏ ở V6)* | — | — | — | Bảng cache tạm cũ trước V6; từ V6 kết quả phân tích CV–JD lưu trực tiếp trên `application_profiles` (`DRAFT`/`ACTIVE`) và `profile_skills` |
| `interview_turns` | `id UUID` | `session_id -> interview_sessions(id)` (`CASCADE DEFERRABLE`); `profile_objective_id -> profile_objectives(id)` (`SET NULL DEFERRABLE`) | `UNIQUE(session_id, external_turn_id)`, `turn_index >= 1`, `question_mode IN (...)`, `question_depth BETWEEN 1 AND 4` | Lưu chuẩn hóa từng lượt hỏi–đáp, mã nguồn ứng viên nộp và nhận xét |
| `interview_objective_assessments` | `id UUID` | `session_id -> interview_sessions(id)` (`CASCADE DEFERRABLE`); `profile_objective_id -> profile_objectives(id)` (`SET NULL DEFERRABLE`) | `UNIQUE(session_id, objective_code)`, `assessment IN ('NOT_ASSESSED','INSUFFICIENT_EVIDENCE','NOT_DEMONSTRATED','DEMONSTRATED_BELOW_TARGET','DEMONSTRATED_AT_TARGET','DEMONSTRATED_ABOVE_TARGET')`, `idx_interview_obj_assess_assessment` | Kết luận đánh giá từng mục tiêu trong phiên, hỗ trợ truy vấn thống kê Admin bằng SQL quan hệ thuần |
| `interview_evidences` | `id UUID` | `turn_id -> interview_turns(id)` (`CASCADE DEFERRABLE`); `profile_criterion_id -> profile_criteria(id)` (`SET NULL DEFERRABLE`) | `observation IN ('SUPPORTS','CONTRADICTS','NO_EVIDENCE')`, `performance IN ('ABOVE','AT_TARGET','BELOW','UNDETERMINED')`, `question_depth BETWEEN 1 AND 4` | Sổ cái bằng chứng (Evidence Ledger) gắn trực tiếp câu trích dẫn câu trả lời với tiêu chí rubric |
| `interview_commands` | `id UUID` | `session_id -> interview_sessions(id)` (`CASCADE`) | `UNIQUE(session_id, request_id)` | Nhật ký idempotency đảm bảo mọi lệnh gửi câu trả lời/chuyển câu hỏi chỉ áp dụng đúng một lần |

### Nhóm D — Study Plans (`V4__study_plans.sql` — 4 bảng)

| Bảng | Khóa chính (PK) | Khóa ngoại (FK) & Hành vi `ON DELETE` | Ràng buộc `UNIQUE` / `CHECK` & Chỉ mục tiêu biểu | Vai trò nghiệp vụ |
| --- | --- | --- | --- | --- |
| `study_plans` | `id BIGINT IDENTITY` | `application_profile_id -> application_profiles(id)` (`CASCADE DEFERRABLE`); `(application_profile_id, source_session_id) -> interview_sessions(application_profile_id, id)` (`SET NULL(source_session_id) DEFERRABLE`) | Partial Unique `uq_study_plans_active_profile ON (application_profile_id) WHERE status = 'ACTIVE'`, `target_completion_percent BETWEEN 0 AND 100`, `status IN ('ACTIVE','ARCHIVED')` | Kế hoạch ôn tập theo hồ sơ ứng tuyển (mỗi hồ sơ tối đa 1 kế hoạch đang `ACTIVE`) |
| `study_tasks` | `id BIGINT IDENTITY` | `plan_id -> study_plans(id)` (`CASCADE DEFERRABLE`); `(plan_id, parent_task_id) -> study_tasks(plan_id, id)` (`SET NULL(parent_task_id) DEFERRABLE`); `source_profile_skill_id -> profile_skills(id)` (`SET NULL DEFERRABLE`); `source_profile_objective_id -> profile_objectives(id)` (`SET NULL DEFERRABLE`); `source_session_id -> interview_sessions(id)` (`SET NULL DEFERRABLE`) | `UNIQUE(plan_id, id)`, `ck_study_tasks_parent_not_self`, `ck_study_tasks_done_timestamp ((status = 'DONE') = (completed_at IS NOT NULL))`, `status IN ('TODO','IN_PROGRESS','DONE')` | Đầu việc học tập (hỗ trợ cây cha–con trong cùng plan) liên kết trực tiếp kỹ năng/mục tiêu bị hổng bằng khóa ngoại 3NF |
| `study_task_checklist_items` | `id BIGINT IDENTITY` | `task_id -> study_tasks(id)` (`CASCADE DEFERRABLE`); `source_profile_criterion_id -> profile_criteria(id)` (`SET NULL DEFERRABLE`); `source_session_id -> interview_sessions(id)` (`SET NULL DEFERRABLE`) | `ck_study_checklist_completed_timestamp (is_completed = (completed_at IS NOT NULL))`, `sort_order >= 0` | Danh mục kiểm tra chi tiết gắn chặt với `profile_criteria` để hỗ trợ luồng kiểm chứng lại (recheck) |
| `study_task_resources` | `id BIGINT IDENTITY` | `task_id -> study_tasks(id)` (`CASCADE`) | `ck_study_task_resource_payload` (chỉ được chọn URL ngoài HOẶC tệp `BYTEA` 1B–10MB), `idx_study_resource_managed_cv`, trigger `guard_study_resource_managed_cv` | Tài liệu học tập đính kèm (liên kết hoặc tệp nhị phân) cho từng đầu việc |

### Nhóm E — Background Queue, Web Push & Administration (`V5__jobs_notifications_and_admin.sql` — 5 bảng)

| Bảng | Khóa chính (PK) | Khóa ngoại (FK) & Hành vi `ON DELETE` | Ràng buộc `UNIQUE` / `CHECK` & Chỉ mục tiêu biểu | Vai trò nghiệp vụ |
| --- | --- | --- | --- | --- |
| `skill_gap_jobs` | `id UUID` | `owner_id -> users(id)` (`CASCADE`); `(owner_id, application_profile_id) -> application_profiles(user_id, id)` (`CASCADE`) | Partial Unique `skill_gap_active_input ON (application_profile_id, owner_id, input_key) WHERE status IN ('PENDING','RUNNING')`, `status IN ('PENDING','RUNNING','SUCCEEDED','FAILED')`, `phase IN ('MATCHING','SKILL_GAPS')`, `attempts >= 0`, `idx_skill_gap_job_priority` | Hàng đợi xử lý bất đồng bộ phân tích CV–JD gắn theo hồ sơ ứng tuyển, hỗ trợ lease, fencing token, retry và ưu tiên từ Admin |
| `analysis_push_subscriptions` | `id UUID` | `owner_id -> users(id)` (`CASCADE`) | `UNIQUE(endpoint)` | Thiết bị trình duyệt đăng ký nhận thông báo Web Push (VAPID) khi hoàn tất phân tích |
| `analysis_push_deliveries` | `(job_id, subscription_id)` | `job_id -> skill_gap_jobs(id)` (`CASCADE`); `subscription_id -> analysis_push_subscriptions(id)` (`CASCADE`) | `attempts >= 0`, `idx_analysis_push_due` | Hàng đợi gửi thông báo đẩy idempotent theo cặp `(job, subscription)` có backoff |
| `ai_runtime_configuration` | `id SMALLINT` | `updated_by -> users(id)` (`SET NULL`) | `CHECK (id = 1)` (bảng singleton), `jsonb_typeof(settings) = 'object'` | Lưu cấu hình model/policy AI ghi đè động và khóa API mã hóa có phiên bản optimistic (`revision`) |
| `admin_audit_log` | `id BIGINT IDENTITY` | `actor_id -> users(id)` (`SET NULL`) | `jsonb_typeof(changes) = 'array'`, `jsonb_typeof(details) = 'object'`, `idx_admin_audit_recent`, `idx_admin_audit_actor`, `idx_admin_audit_action` | Nhật ký kiểm toán mọi thao tác quản trị (giữ nguyên lịch sử khi xóa tài khoản admin nhờ `SET NULL` + `actor_name`) |

---

## 4. Đánh giá dạng chuẩn

### 4.1. Thuộc tính nguyên tố

Các danh sách có cấu trúc, gồm mục tiêu, tiêu chí, lựa chọn và bằng chứng, dùng dòng riêng. Hai bảng payload lưu cấu trúc cây và giá trị SQL có kiểu. Dữ liệu chứng thực được mã hóa và tệp đính kèm được quản lý theo đơn vị hoàn chỉnh.

### 4.2. Phụ thuộc đầy đủ vào khóa

Cần xét tất cả khóa ứng viên, kể cả khóa ghép. Trong `analysis_push_deliveries`, `(job_id, subscription_id)` xác định số lần thử gửi và thời điểm gửi lại. Trong `study_drill_options`, `(attempt_id, question_index, option_index)` xác định nội dung lựa chọn và cờ đáp án đúng.

### 4.3. Phụ thuộc bắc cầu và dữ liệu lịch sử

V24 bỏ `application_profiles.user_id` và `skill_gap_jobs.owner_id`. Lược đồ tra chủ sở hữu theo CV khi đọc hồ sơ hoặc job. Hai tài liệu của cùng một hồ sơ phải thuộc cùng một người. Phiên gắn hồ sơ dùng chủ hồ sơ, còn phiên độc lập có chủ sở hữu riêng. Tình trạng hoàn tất checklist được xác định từ thời điểm hoàn tất.

V27 suy ra giai đoạn phân tích từ mã bước đã biết. Trường ghi đè giữ giai đoạn nếu sự kiện cũ hoặc nguồn khác gửi giá trị ngoài ánh xạ hiện hành. Nhật ký audit áp dụng nguyên tắc tương tự cho loại đối tượng gắn với hành động.

Tên người thực hiện trong audit, nội dung biên nhận, mã rubric tại thời điểm phỏng vấn và kết quả từng job là dữ liệu lịch sử. Ví dụ, đổi tên tài khoản có thể làm tên hiện tại khác tên được ghi tại thời điểm thực hiện. Báo cáo dùng các thuộc tính lịch sử theo phiên bản hoặc thời điểm của chúng. [Tiêu chí đánh giá 3NF](https://web.cs.ucla.edu/~zaniolo/papers/tods82b.pdf#page=6)

---

## 5. Thiết kế lưu trạng thái tại mốc V5

Tại mốc V5, hệ thống lưu các tài liệu trạng thái dưới dạng `JSONB` sau khi đã tách dữ liệu báo cáo sang các bảng quan hệ. Các đoạn dưới đây giải thích thiết kế tại mốc đó. [Lược đồ hiện tại sau V29](#lược-đồ-sau-v29)

Thiết kế **Hybrid Relational 3NF + Typed JSONB** trong Smile Interview dựa trên 4 cơ sở kỹ thuật rõ ràng:

1. **Tách biệt trách nhiệm giữa Stateless AI Engine (`ai-service`) và Transactional Core (`backend`)**:
   - Python FastAPI `ai-service` hoàn toàn không kết nối trực tiếp vào PostgreSQL (Zero-DB AI Engine). Mỗi lượt phỏng vấn, Backend gửi trọn gói state snapshot sang AI để chấm điểm/sinh câu hỏi theo mô hình máy trạng thái xác định (`state_version` tăng đơn điệu).
   - Lưu `snapshot_json` và `public_json` dạng `JSONB` (kèm ràng buộc `jsonb_typeof(...) = 'object'`) đảm bảo **round-trip 100% không mất mát thông tin** cho các cấu trúc lồng sâu mang tính động của AI (như lịch sử hội thoại intro/closing, biến thể đề bài coding, ngữ cảnh truy vấn gợi ý, cờ tạm thời của bộ điều phối).
2. **Đồng bộ giao dịch nguyên tử (Single-Transaction Relational Projection)**:
   - Ngay trong cùng một transaction PostgreSQL khi commit phiên (`EvidenceStore.commit`) hoặc tạo/cập nhật hồ sơ (`ApplicationProfileService`), hai dịch vụ `ProfileRubricSyncService` và `InterviewProjectionSyncService` tự động chiếu (project) dữ liệu cốt lõi vào 6 bảng 3NF (`profile_skills`, `profile_objectives`, `profile_criteria`, `interview_turns`, `interview_objective_assessments`, `interview_evidences`).
   - Nhờ vậy, nếu projection vi phạm bất kỳ ràng buộc khóa ngoại/CHECK nào, toàn bộ transaction (bao gồm cả `snapshot_json` và `interview_commands`) sẽ rollback đồng nhất — không bao giờ xảy ra lệch pha giữa JSONB và bảng quan hệ.
3. **Tối ưu truy vấn nghiệp vụ & phân tích quản trị (OLTP + Analytics)**:
   - Toàn bộ truy vấn báo cáo Admin (`overview/kpis.sql`, `interviews.sql`, `knowledge-gaps.sql`, `telemetry.sql`) và liên kết kế hoạch học tập (`StudyPlanRepository`) chạy trực tiếp trên các bảng 3NF có B-Tree index thay vì quét full-table và bung `jsonb_array_elements` trên chuỗi `TEXT` như trước.
4. **Hỗ trợ tiến hóa lược đồ AI (Schema Evolution)**:
   - Các siêu dữ liệu phụ trợ ít truy vấn (như `eligibility`, `cv_skills` trong `gap_report_json`, hay `job_tasks`/`cv_evidence_spans` trong `profile_skills.details_json`) có thể bổ sung trường mới ở phía AI mà không phá vỡ ràng buộc quan hệ hay yêu cầu migration phá hủy dữ liệu.

---

## 6. Các cơ chế bảo toàn toàn vẹn dữ liệu nâng cao trên PostgreSQL 17

1. **Chống chiếm đoạt sở hữu chéo bằng Composite Foreign Keys**:
   - Khóa ngoại ghép kiểm tra tài liệu thuộc chủ của phiên độc lập, kỹ năng CV thuộc đúng hồ sơ và tác vụ cha thuộc cùng kế hoạch. Hồ sơ ứng tuyển dùng trigger để kiểm tra CV và JD cùng chủ sở hữu. API kiểm tra quyền truy cập theo người dùng.
2. **Độc quyền dữ liệu (Mutual Exclusivity) bằng `CHECK`**:
   - `ck_session_profile_exclusivity` đảm bảo ranh giới rõ ràng giữa phiên thử nghiệm độc lập (`resume_id`/`jd_id` trực tiếp) và phiên thuộc hồ sơ ứng tuyển (`application_profile_id` + `attempt_number`).
   - `ck_study_task_resource_payload` đảm bảo mỗi tài liệu học chỉ là một trong hai dạng: liên kết URL hoặc tệp đính kèm `BYTEA`.
3. **Tính duy nhất có điều kiện (Partial Unique Indexes)**:
   - `uq_resumes_user_default`: mỗi user có tối đa **1 CV mặc định** mà không tạo vòng lặp FK.
   - `uq_profile_active_session`: mỗi hồ sơ ứng tuyển có tối đa **1 phiên phỏng vấn chưa kết thúc** (`NOT_STARTED`/`IN_PROGRESS`) tại một thời điểm, chống race condition khi nhấn nút tạo lượt mới đồng thời.
   - `uq_study_plans_active_profile`: mỗi hồ sơ có tối đa **1 kế hoạch học tập `ACTIVE`**.
   - `skill_gap_active_input`: chống nộp trùng job phân tích cho cùng đầu vào đang chờ/chạy.
4. **Xử lý Diamond Cascade an toàn bằng `DEFERRABLE INITIALLY DEFERRED`**:
   - Khi thực hiện `DELETE FROM users WHERE id = ...`, đồ thị khóa ngoại có nhiều nhánh hội tụ tại `study_tasks`, `study_task_checklist_items`, `interview_turns`, `interview_evidences` (một nhánh `ON DELETE CASCADE` và một nhánh `ON DELETE SET NULL`). Việc khai báo `DEFERRABLE INITIALLY DEFERRED` cho các khóa ngoại nội bộ cho phép PostgreSQL 17 hoàn tất toàn bộ chuỗi xóa sạch sẽ trong một lệnh duy nhất mà không gặp xung đột trigger RI giữa chừng.
5. **Đảm bảo tính nhất quán trạng thái – thời điểm**:
   - `ck_study_tasks_done_timestamp`: `status = 'DONE'` bắt buộc tương đương `completed_at IS NOT NULL`.
   - Trạng thái hoàn tất của mục checklist được suy ra từ `completed_at IS NOT NULL`.

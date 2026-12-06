# Thiết kế và chuẩn hóa cơ sở dữ liệu Smile Interview

## 1. Lược đồ hiện tại sau V17

Lược đồ PostgreSQL 17 ở mốc Flyway `B19` có **35 bảng ứng dụng, 60 khóa ngoại và 0 cột `JSON` hoặc `JSONB` trong các bảng ứng dụng**. Flyway quản lý bảng hệ thống `flyway_schema_history`. View `interview_configuration_payloads` dựng cấu hình `JSONB` khi truy vấn. [Baseline B19](../../backend/src/main/resources/db/migration/B19__consolidated_schema.sql) · [Kiểm tra lược đồ](../../backend/src/test/resources/consolidated-3nf-schema-assertions.sql) · [Script xác minh trên PostgreSQL 17](../../scripts/verify-evidence-migration.ps1)

| Miền dữ liệu | Số bảng |
| --- | ---: |
| Tài khoản, tài liệu và tệp lưu trữ | 4 |
| Hồ sơ, phân tích CV–JD và rubric | 12 |
| Phiên, cấu hình và bằng chứng phỏng vấn | 7 |
| Kế hoạch ôn tập và đánh giá lại | 4 |
| Tác vụ nền, thông báo, quản trị và payload | 8 |
| **Tổng** | **35** |

`application_profiles` kết nối JD và CV với kết quả phân tích, phiên phỏng vấn và kế hoạch ôn tập. Phiên phỏng vấn cũng có thể thuộc trực tiếp một người dùng. Cấu hình phỏng vấn lưu cả cấu hình theo phiên và preset do quản trị viên quản lý. Kế hoạch ôn tập có thể lấy kết quả phỏng vấn làm nguồn và xác minh lại từng tiêu chí qua phiên `RECHECK`.

## 2. Sơ đồ ERD

Năm sơ đồ bao quát toàn bộ lược đồ. Ô chỉ có tên là bảng được vẽ đầy đủ ở sơ đồ khác. Mỗi đường nối biểu diễn một khóa ngoại PostgreSQL, với nhãn là cột tham chiếu ở bảng con. Từ điển ở mục 3 ghi chính xác cột đích, đặc biệt với khóa ghép.

Trong ký pháp Crow’s Foot, `||` nghĩa là đúng một, `|o` hoặc `o|` là không hoặc một, `o{` là không hoặc nhiều và `|{` là một hoặc nhiều. Nét liền biểu diễn quan hệ định danh, trong đó các cột FK đều thuộc PK của bảng con. Nét đứt biểu diễn các FK còn lại. Các sơ đồ hiển thị PK, FK và một số thuộc tính nghiệp vụ chính. [Ký pháp ERD của Mermaid](https://mermaid.js.org/syntax/entityRelationshipDiagram.html#relationship-syntax)

### 2.1. Tài khoản, tài liệu và tệp lưu trữ

```mermaid
erDiagram
    users {
        uuid id PK
        varchar(32) role
        bigint token_version
    }
    resumes {
        uuid id PK
        uuid user_id FK
        varchar(500) file_url
        boolean is_default
    }
    job_descriptions {
        uuid id PK
        uuid user_id FK
        varchar(255) title
        varchar(500) file_url
    }
    managed_cv_objects {
        uuid id PK
        text bucket
        timestamptz retired_at
        timestamptz deleted_at
    }

    users ||..o{ resumes : "user_id"
    users ||..o{ job_descriptions : "user_id"
```

`managed_cv_objects` là bảng độc lập trên ERD. Các URL tệp được đối chiếu với định danh đối tượng bằng hàm SQL `managed_cv_id` và trigger `guard_managed_cv_reference`.

### 2.2. Hồ sơ, phân tích CV–JD và rubric

```mermaid
erDiagram
    application_profiles {
        uuid id PK
        uuid resume_id FK
        uuid jd_id FK
        varchar(16) status
        integer blueprint_revision
        numeric analysis_matching_score
    }
    profile_cv_skills {
        uuid id PK
        uuid application_profile_id FK
        varchar(128) skill_code
    }
    profile_eligibility_conditions {
        uuid id PK
        uuid application_profile_id FK
        varchar(32) status
    }
    profile_skills {
        uuid id PK
        uuid application_profile_id FK
        uuid matched_cv_skill_id FK
        varchar(128) skill_code
        varchar(32) semantic_alignment
    }
    profile_skill_tasks {
        uuid id PK
        uuid profile_skill_id FK
        varchar(128) task_code
        varchar(32) cv_review_status
    }
    profile_skill_task_cv_findings {
        uuid id PK
        uuid skill_task_id FK
        varchar(16) finding_kind
    }
    profile_source_checks {
        uuid application_profile_id PK, FK
        integer position PK
        text status
    }
    profile_objectives {
        uuid id PK
        uuid application_profile_id FK
        integer blueprint_revision
        text objective_code
    }
    profile_criteria {
        uuid id PK
        uuid profile_objective_id FK
        integer sort_order
        text criterion_code
    }
    profile_blueprint_modes {
        uuid profile_objective_id PK, FK
        integer mode_index PK
        text mode
    }
    profile_blueprint_mode_criteria {
        uuid profile_objective_id PK, FK
        integer mode_index PK, FK
        integer criterion_index PK, FK
        integer position
    }
    profile_evidence_texts {
        uuid id PK
        uuid profile_skill_id FK
        uuid cv_skill_id FK
        uuid eligibility_condition_id FK
        uuid skill_task_id FK
        uuid profile_objective_id FK
        varchar(16) kind
    }

    resumes |o..o{ application_profiles : "resume_id"
    job_descriptions ||..o{ application_profiles : "jd_id"
    application_profiles ||..o{ profile_cv_skills : "application_profile_id"
    application_profiles ||..o{ profile_eligibility_conditions : "application_profile_id"
    application_profiles ||..o{ profile_skills : "application_profile_id"
    profile_cv_skills |o..o{ profile_skills : "application_profile_id, matched_cv_skill_id"
    profile_skills ||..o{ profile_skill_tasks : "profile_skill_id"
    profile_skill_tasks ||..o{ profile_skill_task_cv_findings : "skill_task_id"
    application_profiles ||--o{ profile_source_checks : "application_profile_id"
    application_profiles ||..o{ profile_objectives : "application_profile_id"
    profile_objectives ||..o{ profile_criteria : "profile_objective_id"
    profile_objectives ||--o{ profile_blueprint_modes : "profile_objective_id"
    profile_blueprint_modes ||--o{ profile_blueprint_mode_criteria : "profile_objective_id, mode_index"
    profile_criteria ||--o{ profile_blueprint_mode_criteria : "profile_objective_id, criterion_index"
    profile_skills |o..o{ profile_evidence_texts : "profile_skill_id"
    profile_cv_skills |o..o{ profile_evidence_texts : "cv_skill_id"
    profile_eligibility_conditions |o..o{ profile_evidence_texts : "eligibility_condition_id"
    profile_skill_tasks |o..o{ profile_evidence_texts : "skill_task_id"
    profile_objectives |o..o{ profile_evidence_texts : "profile_objective_id"
```

### 2.3. Phiên, cấu hình và bằng chứng phỏng vấn

```mermaid
erDiagram
    interview_sessions {
        uuid id PK, FK
        uuid standalone_user_id FK
        uuid application_profile_id FK
        uuid resume_id FK
        uuid jd_id FK
        bigint public_payload_id FK
        varchar(32) status
        integer attempt_number
        varchar(16) session_purpose
        integer blueprint_revision
    }
    interview_configurations {
        bigint id PK
        uuid session_id FK
        varchar(40) system_preset_key
        integer preset_revision
        bigint recheck_task_id
        bigint recheck_checklist_item_id
    }
    interview_configuration_focus_skills {
        bigint configuration_id PK, FK
        integer position PK
        text skill_code
    }
    interview_turns {
        uuid id PK
        uuid session_id FK
        uuid profile_objective_id FK
        varchar(128) external_turn_id
    }
    interview_objective_assessments {
        uuid id PK
        uuid session_id FK
        uuid profile_objective_id FK
        varchar(128) objective_code
        varchar(32) assessment
    }
    interview_evidences {
        uuid id PK
        uuid turn_id FK
        uuid profile_criterion_id FK
        varchar(32) observation
    }
    interview_commands {
        uuid id PK
        uuid session_id FK
        bigint response_payload_id FK
        uuid request_id
    }

    users |o..o{ interview_sessions : "standalone_user_id"
    application_profiles |o..o{ interview_sessions : "application_profile_id"
    resumes |o..o{ interview_sessions : "standalone_user_id, resume_id"
    job_descriptions |o..o{ interview_sessions : "standalone_user_id, jd_id"
    interview_sessions |o..o| interview_configurations : "session_id"
    interview_configurations ||--o{ interview_configuration_focus_skills : "configuration_id"
    interview_sessions ||..o{ interview_turns : "session_id"
    profile_objectives |o..o{ interview_turns : "profile_objective_id"
    interview_sessions ||..o{ interview_objective_assessments : "session_id"
    profile_objectives |o..o{ interview_objective_assessments : "profile_objective_id"
    interview_turns ||..o{ interview_evidences : "turn_id"
    profile_criteria |o..o{ interview_evidences : "profile_criterion_id"
    interview_sessions ||..o{ interview_commands : "session_id"
```

Các cột `recheck_task_id` và `recheck_checklist_item_id` lưu tham chiếu nghiệp vụ theo cặp. Dịch vụ ôn tập đối chiếu cặp ID với đầu việc và checklist khi xử lý đánh giá lại. Các FK từ phiên và biên nhận tới bản payload công khai xuất hiện ở mục 2.5. [Luồng đánh giá lại](../../backend/src/main/java/fit/iuh/modules/study/service/StudyPlanService.java#L225)

### 2.4. Kế hoạch ôn tập và đánh giá lại

```mermaid
erDiagram
    study_plans {
        bigint id PK
        uuid application_profile_id FK
        uuid source_session_id FK
        varchar(16) status
    }
    study_tasks {
        bigint id PK
        bigint plan_id FK
        uuid source_profile_skill_id FK
        uuid source_profile_objective_id FK
        uuid source_session_id FK
        bigint parent_task_id FK
        varchar(16) status
    }
    study_task_checklist_items {
        bigint id PK
        bigint task_id FK
        uuid source_profile_criterion_id FK
        uuid source_session_id FK
        timestamptz completed_at
        varchar(16) recheck_state
    }
    study_task_resources {
        bigint id PK
        bigint task_id FK
        varchar(2048) url
        bytea file_data
    }

    application_profiles ||..o{ study_plans : "application_profile_id"
    interview_sessions |o..o{ study_plans : "application_profile_id, source_session_id"
    study_plans ||..o{ study_tasks : "plan_id"
    profile_skills |o..o{ study_tasks : "source_profile_skill_id"
    profile_objectives |o..o{ study_tasks : "source_profile_objective_id"
    interview_sessions |o..o{ study_tasks : "source_session_id"
    study_tasks |o..o{ study_tasks : "plan_id, parent_task_id"
    study_tasks ||..o{ study_task_checklist_items : "task_id"
    profile_criteria |o..o{ study_task_checklist_items : "source_profile_criterion_id"
    interview_sessions |o..o{ study_task_checklist_items : "source_session_id"
    study_tasks ||..o{ study_task_resources : "task_id"
```

### 2.5. Tác vụ nền, thông báo, quản trị và payload

```mermaid
erDiagram
    skill_gap_jobs {
        uuid id PK
        uuid application_profile_id FK
        varchar(16) status
        varchar(64) input_key
    }
    analysis_push_subscriptions {
        uuid id PK
        uuid owner_id FK
        varchar(2048) endpoint
    }
    analysis_push_deliveries {
        uuid job_id PK, FK
        uuid subscription_id PK, FK
        integer attempts
    }
    ai_runtime_configuration {
        smallint id PK
        uuid updated_by FK
        bigint revision
    }
    admin_audit_log {
        bigint id PK
        uuid actor_id FK
        varchar(48) action
        timestamptz occurred_at
    }
    admin_audit_changes {
        bigint audit_id PK, FK
        integer position PK
        text field_name
    }
    relational_payloads {
        bigint id PK
        uuid snapshot_session_id FK
        uuid public_session_id FK
        bigint audit_id FK
        uuid analysis_job_id FK
        text analysis_kind
    }
    relational_payload_nodes {
        bigint payload_id PK, FK
        integer node_no PK
        integer parent_no FK
        text value_kind
    }

    relational_payloads |o..o| interview_sessions : "id, public_payload_id"
    relational_payloads ||..o{ interview_commands : "session_id, response_payload_id"
    application_profiles ||..o{ skill_gap_jobs : "application_profile_id"
    users ||..o{ analysis_push_subscriptions : "owner_id"
    skill_gap_jobs ||--o{ analysis_push_deliveries : "job_id"
    analysis_push_subscriptions ||--o{ analysis_push_deliveries : "subscription_id"
    users |o..o{ ai_runtime_configuration : "updated_by"
    users |o..o{ admin_audit_log : "actor_id"
    admin_audit_log ||--o{ admin_audit_changes : "audit_id"
    interview_sessions |o..o| relational_payloads : "snapshot_session_id"
    interview_sessions |o..o{ relational_payloads : "public_session_id"
    admin_audit_log |o..o| relational_payloads : "audit_id"
    skill_gap_jobs |o..o{ relational_payloads : "analysis_job_id"
    relational_payloads ||--|{ relational_payload_nodes : "payload_id"
    relational_payload_nodes |o..o{ relational_payload_nodes : "payload_id, parent_no"
```

Hai đường nối từ `interview_sessions` tới `relational_payloads` biểu diễn quyền sở hữu snapshot và các bản công khai. Đường nối chiều ngược lại biểu diễn FK chọn bản công khai hiện hành. FK của `interview_commands` trỏ tới chính phiên bản đã trả cho yêu cầu. Trigger trì hoãn kiểm tra mỗi payload có nút gốc.

## 3. Từ điển dữ liệu

Cột FK liệt kê đủ 60 ràng buộc dưới dạng `cột nguồn → bảng đích(cột đích)`. `NO ACTION` là hành vi mặc định khi xóa. `SET NULL(cột)` chỉ đặt cột được ghi trong ngoặc thành `NULL`. Ký hiệu `†` chỉ `DEFERRABLE INITIALLY DEFERRED`, tức mặc định hoãn kiểm tra ràng buộc đến cuối giao dịch.

### 3.1. Tài khoản, tài liệu và tệp lưu trữ

| Bảng | Khóa chính (PK) | Khóa ngoại và hành vi khi xóa | Chức năng và ràng buộc chính |
| --- | --- | --- | --- |
| `users` | `id` | — | Tài khoản và quyền `USER`/`ADMIN`. Lưu phiên bản token, thời hạn và mã băm của liên kết thiết lập mật khẩu. |
| `resumes` | `id` | `user_id → users(id)` · `CASCADE` | CV thuộc một người dùng, gồm văn bản trích xuất và đường dẫn tệp. Mỗi người dùng có tối đa một CV mặc định. |
| `job_descriptions` | `id` | `user_id → users(id)` · `CASCADE` | Mô tả công việc thuộc một người dùng, gồm tiêu đề, văn bản trích xuất và đường dẫn tệp nếu có. |
| `managed_cv_objects` | `id` | — | Đăng ký đối tượng lưu trữ do hệ thống quản lý. Bucket, ETag và mốc thu hồi hoặc xóa phục vụ việc dọn tệp. |

[V1](../../backend/src/main/resources/db/migration/legacy/V1__identity_and_documents.sql)

### 3.2. Hồ sơ, phân tích CV–JD và rubric

| Bảng | Khóa chính (PK) | Khóa ngoại và hành vi khi xóa | Chức năng và ràng buộc chính |
| --- | --- | --- | --- |
| `application_profiles` | `id` | `resume_id → resumes(id)` · `NO ACTION`<br>`jd_id → job_descriptions(id)` · `NO ACTION` | Hồ sơ theo JD, chứa tóm tắt phân tích và phiên bản blueprint hiện hành. CV bắt buộc với `DRAFT`/`ACTIVE` và để trống với `PRACTICE`. |
| `profile_cv_skills` | `id` | `application_profile_id → application_profiles(id)` · `CASCADE` | Kỹ năng được trích hoặc suy ra từ CV của hồ sơ. Duy nhất theo `(application_profile_id, skill_code)`. |
| `profile_eligibility_conditions` | `id` | `application_profile_id → application_profiles(id)` · `CASCADE` | Điều kiện như bằng cấp, GPA hoặc kinh nghiệm, kèm đoạn trích JD, kết luận và lý do. |
| `profile_skills` | `id` | `application_profile_id → application_profiles(id)` · `CASCADE`<br>`(application_profile_id, matched_cv_skill_id) → profile_cv_skills(application_profile_id, id)` · `SET NULL(matched_cv_skill_id)` | Kỹ năng cần cho công việc, mức kỳ vọng, kết quả đối chiếu và khoảng cách kỹ năng. Có thể ghép với một kỹ năng CV trong đúng hồ sơ. |
| `profile_skill_tasks` | `id` | `profile_skill_id → profile_skills(id)` · `CASCADE` | Công việc cụ thể gắn với một kỹ năng, kèm yêu cầu về trình độ và trạng thái đánh giá bằng chứng CV. |
| `profile_skill_task_cv_findings` | `id` | `skill_task_id → profile_skill_tasks(id)` · `CASCADE` | Nhận định `DEMONSTRATED` hoặc `LIMITATION` theo từng công việc, kèm đoạn trích CV. |
| `profile_source_checks` | `(application_profile_id, position)` | `application_profile_id → application_profiles(id)` · `CASCADE` | Các điểm đối chiếu đoạn trích JD và CV, với trạng thái `CV_EVIDENCE`, `TRANSFERABLE` hoặc `NEEDS_VERIFICATION`. |
| `profile_objectives` | `id` | `application_profile_id → application_profiles(id)` · `CASCADE` | Mục tiêu đánh giá và độ sâu kỳ vọng. Mã mục tiêu và thứ tự được định danh trong từng phiên bản blueprint của hồ sơ. |
| `profile_criteria` | `id` | `profile_objective_id → profile_objectives(id)` · `CASCADE` | Tiêu chí chấm theo mục tiêu, gồm mô tả và các mốc dưới, đạt, trên kỳ vọng. `(profile_objective_id, sort_order)` là khóa đích của bảng liên kết dạng câu hỏi. |
| `profile_blueprint_modes` | `(profile_objective_id, mode_index)` | `profile_objective_id → profile_objectives(id)` · `CASCADE` | Dạng câu hỏi phù hợp cho mục tiêu, lưu theo thứ tự. |
| `profile_blueprint_mode_criteria` | `(profile_objective_id, mode_index, criterion_index)` | `(profile_objective_id, mode_index) → profile_blueprint_modes(profile_objective_id, mode_index)` · `CASCADE`<br>`(profile_objective_id, criterion_index) → profile_criteria(profile_objective_id, sort_order)` · `CASCADE` | Ánh xạ dạng câu hỏi với tiêu chí và thứ tự xuất hiện. Hai FK ghép buộc dạng câu hỏi và tiêu chí thuộc cùng mục tiêu. |
| `profile_evidence_texts` | `id` | `profile_skill_id → profile_skills(id)` · `CASCADE`<br>`cv_skill_id → profile_cv_skills(id)` · `CASCADE`<br>`eligibility_condition_id → profile_eligibility_conditions(id)` · `CASCADE`<br>`skill_task_id → profile_skill_tasks(id)` · `CASCADE`<br>`profile_objective_id → profile_objectives(id)` · `CASCADE` | Đoạn trích hoặc mô tả bằng chứng cho đúng một kỹ năng JD, kỹ năng CV, điều kiện, công việc hoặc mục tiêu. `kind` xác định loại nội dung và cột cha tương ứng. |

[V2](../../backend/src/main/resources/db/migration/legacy/V2__application_profiles_and_rubrics.sql) · [V7](../../backend/src/main/resources/db/migration/legacy/V7__profile_source_checks.sql) · [V8](../../backend/src/main/resources/db/migration/legacy/V8__version_profile_interview_blueprints.sql) · [V10](../../backend/src/main/resources/db/migration/legacy/V10__jd_only_practice_plans.sql) · [V15](../../backend/src/main/resources/db/migration/legacy/V15__normalize_task_cv_review.sql)

### 3.3. Phiên, cấu hình và bằng chứng phỏng vấn

| Bảng | Khóa chính (PK) | Khóa ngoại và hành vi khi xóa | Chức năng và ràng buộc chính |
| --- | --- | --- | --- |
| `interview_sessions` | `id` | `standalone_user_id → users(id)` · `CASCADE`<br>`application_profile_id → application_profiles(id)` · `CASCADE` †<br>`(standalone_user_id, resume_id) → resumes(user_id, id)` · `SET NULL(resume_id)` †<br>`(standalone_user_id, jd_id) → job_descriptions(user_id, id)` · `SET NULL(jd_id)` †<br>`(id, public_payload_id) → relational_payloads(public_session_id, id)` · `NO ACTION` | Vòng đời của phiên độc lập hoặc phiên thuộc hồ sơ. Lưu mục đích, chế độ hiệu lực, phiên bản blueprint nếu có, điểm sẵn sàng và bản payload công khai hiện tại. |
| `interview_configurations` | `id` | `session_id → interview_sessions(id)` · `CASCADE` | Cấu hình của đúng một phiên hoặc một preset. Lưu giới hạn câu hỏi, thời lượng, chế độ phỏng vấn, phiên bản preset và cặp ID đánh giá lại nếu có. |
| `interview_configuration_focus_skills` | `(configuration_id, position)` | `configuration_id → interview_configurations(id)` · `CASCADE` | Danh sách mã kỹ năng ưu tiên theo thứ tự trong cấu hình. |
| `interview_turns` | `id` | `session_id → interview_sessions(id)` · `CASCADE` †<br>`profile_objective_id → profile_objectives(id)` · `SET NULL` † | Lượt hỏi–đáp, mã nguồn nộp và phản hồi. `external_turn_id` duy nhất trong mỗi phiên. |
| `interview_objective_assessments` | `id` | `session_id → interview_sessions(id)` · `CASCADE` †<br>`profile_objective_id → profile_objectives(id)` · `SET NULL` † | Kết luận đánh giá theo mục tiêu. Duy nhất theo `(session_id, objective_code)`. |
| `interview_evidences` | `id` | `turn_id → interview_turns(id)` · `CASCADE` †<br>`profile_criterion_id → profile_criteria(id)` · `SET NULL` † | Bằng chứng chấm một tiêu chí từ một lượt trả lời. Lưu đoạn trích, quan sát, mức thể hiện và lý do. |
| `interview_commands` | `id` | `session_id → interview_sessions(id)` · `CASCADE`<br>`(session_id, response_payload_id) → relational_payloads(public_session_id, id)` · `NO ACTION` | Biên nhận theo `(session_id, request_id)` để phát lại đúng bản phản hồi đã trả khi client gửi lại cùng yêu cầu. |

[V3](../../backend/src/main/resources/db/migration/legacy/V3__interview_sessions_and_evidence.sql) · [V6](../../backend/src/main/resources/db/migration/legacy/V6__restore_interview_evidence_and_readiness.sql) · [V16](../../backend/src/main/resources/db/migration/legacy/V16__hr_stage_reviews_and_custom_presets.sql)

### 3.4. Kế hoạch ôn tập và đánh giá lại

| Bảng | Khóa chính (PK) | Khóa ngoại và hành vi khi xóa | Chức năng và ràng buộc chính |
| --- | --- | --- | --- |
| `study_plans` | `id` | `application_profile_id → application_profiles(id)` · `CASCADE` †<br>`(application_profile_id, source_session_id) → interview_sessions(application_profile_id, id)` · `SET NULL(source_session_id)` † | Kế hoạch theo hồ sơ, có thể lấy một phiên phỏng vấn cùng hồ sơ làm nguồn. Mỗi hồ sơ có tối đa một kế hoạch `ACTIVE`. |
| `study_tasks` | `id` | `plan_id → study_plans(id)` · `CASCADE` †<br>`source_profile_skill_id → profile_skills(id)` · `SET NULL` †<br>`source_profile_objective_id → profile_objectives(id)` · `SET NULL` †<br>`source_session_id → interview_sessions(id)` · `SET NULL` †<br>`(plan_id, parent_task_id) → study_tasks(plan_id, id)` · `SET NULL(parent_task_id)` † | Đầu việc thuộc kế hoạch, có thể nằm dưới một đầu việc cùng kế hoạch. Lưu trạng thái và nguồn kỹ năng, mục tiêu hoặc phiên nếu có. |
| `study_task_checklist_items` | `id` | `task_id → study_tasks(id)` · `CASCADE` †<br>`source_profile_criterion_id → profile_criteria(id)` · `SET NULL` †<br>`source_session_id → interview_sessions(id)` · `SET NULL` † | Mục kiểm tra thuộc đầu việc. Có thể dẫn về tiêu chí và phiên nguồn, đồng thời giữ thời điểm hoàn tất và trạng thái đánh giá lại. |
| `study_task_resources` | `id` | `task_id → study_tasks(id)` · `CASCADE` | Tài liệu học đính kèm đầu việc. Mỗi dòng giữ một URL hoặc một tệp `BYTEA` có tên. |

[V4](../../backend/src/main/resources/db/migration/legacy/V4__study_plans_and_drills.sql) · [V11](../../backend/src/main/resources/db/migration/legacy/V11__study_criterion_recheck_state.sql) · [V12](../../backend/src/main/resources/db/migration/legacy/V12__backfill_study_criterion_recheck_state.sql)

### 3.5. Tác vụ nền, thông báo, quản trị và payload

| Bảng | Khóa chính (PK) | Khóa ngoại và hành vi khi xóa | Chức năng và ràng buộc chính |
| --- | --- | --- | --- |
| `skill_gap_jobs` | `id` | `application_profile_id → application_profiles(id)` · `CASCADE` | Hàng đợi phân tích hồ sơ. Lưu trạng thái, bước, lượt thử, thời hạn worker giữ job, lỗi và kết quả tóm tắt. |
| `analysis_push_subscriptions` | `id` | `owner_id → users(id)` · `CASCADE` | Đăng ký Web Push của người dùng theo endpoint duy nhất. |
| `analysis_push_deliveries` | `(job_id, subscription_id)` | `job_id → skill_gap_jobs(id)` · `CASCADE`<br>`subscription_id → analysis_push_subscriptions(id)` · `CASCADE` | Lịch gửi và số lần thử cho từng cặp job và đăng ký. |
| `ai_runtime_configuration` | `id` | `updated_by → users(id)` · `SET NULL` | Một dòng cấu hình AI với `id = 1`, gồm phiên bản, thông tin xác thực và các thông số ghi đè. |
| `admin_audit_log` | `id` | `actor_id → users(id)` · `SET NULL` | Nhật ký thao tác quản trị, giữ tên người thực hiện tại thời điểm phát sinh và mã đối tượng tác động. |
| `admin_audit_changes` | `(audit_id, position)` | `audit_id → admin_audit_log(id)` · `CASCADE` | Từng trường thay đổi trong sự kiện audit, kèm giá trị trước/sau. |
| `relational_payloads` | `id` | `snapshot_session_id → interview_sessions(id)` · `CASCADE`<br>`public_session_id → interview_sessions(id)` · `CASCADE`<br>`audit_id → admin_audit_log(id)` · `CASCADE`<br>`analysis_job_id → skill_gap_jobs(id)` · `CASCADE` | Định danh snapshot nội bộ, phiên bản công khai của phiên, chi tiết audit hoặc dữ liệu trích xuất/kết quả của job. Mỗi payload có đúng một chủ sở hữu. |
| `relational_payload_nodes` | `(payload_id, node_no)` | `payload_id → relational_payloads(id)` · `CASCADE`<br>`(payload_id, parent_no) → relational_payload_nodes(payload_id, node_no)` · `NO ACTION` | Các nút có kiểu của payload. Khóa cha ghép giữ nút cha và nút con trong cùng cây. |

[V5](../../backend/src/main/resources/db/migration/legacy/V5__jobs_notifications_admin_and_payloads.sql)

## 4. Chuẩn hóa và toàn vẹn dữ liệu

### 4.1. Quyền sở hữu và dữ liệu nguồn

- Chủ hồ sơ được suy ra từ `job_descriptions.user_id`. Trigger kiểm tra CV và JD cùng chủ nếu hồ sơ có CV, chặn đổi chủ hồ sơ và xử lý xóa hồ sơ khi xóa tài khoản. FK `application_profiles.resume_id` và `jd_id` tham chiếu khóa đơn của tài liệu. [Quy tắc sở hữu trong V10](../../backend/src/main/resources/db/migration/legacy/V10__jd_only_practice_plans.sql)
- Phiên độc lập có `standalone_user_id`. FK ghép giữ CV và JD trực tiếp trong phạm vi người này. Phiên thuộc hồ sơ có `application_profile_id` và `attempt_number`, sử dụng tài liệu của hồ sơ. Kế hoạch ôn tập dùng FK ghép để giới hạn phiên nguồn trong cùng hồ sơ. Đầu việc con dùng FK ghép để giới hạn đầu việc cha trong cùng kế hoạch. [Ràng buộc phiên](../../backend/src/main/resources/db/migration/legacy/V3__interview_sessions_and_evidence.sql#L33) · [Ràng buộc kế hoạch](../../backend/src/main/resources/db/migration/legacy/V4__study_plans_and_drills.sql#L3)
- `profile_criteria` và `profile_blueprint_mode_criteria` dùng các khóa ghép theo mục tiêu để giữ đúng phạm vi rubric. `profile_objectives.skill_code` là mã nghiệp vụ. `blueprint_revision` là số phiên bản lưu trên hồ sơ, mục tiêu và phiên. Các bảng chấm phỏng vấn tham chiếu `profile_objectives.id` qua `profile_objective_id`. [Rubric trong V2](../../backend/src/main/resources/db/migration/legacy/V2__application_profiles_and_rubrics.sql#L235) · [Phiên bản blueprint trong V8](../../backend/src/main/resources/db/migration/legacy/V8__version_profile_interview_blueprints.sql)

### 4.2. Tách dữ liệu theo khóa và mục đích sử dụng

- Mục tiêu, tiêu chí, bằng chứng và tài liệu học có các dòng riêng. Trong `analysis_push_deliveries`, cả `job_id` và `subscription_id` xác định lượt thử và thời điểm gửi lại. Trong `relational_payload_nodes`, `(payload_id, node_no)` xác định vị trí, kiểu và giá trị của nút.
- `interview_commands.response_payload_id` xác định `session_id` qua FK ghép. `session_id` là một phần của khóa ứng viên `(session_id, request_id)`, nên phụ thuộc này phù hợp với 3NF. Nhiều lệnh có thể dùng cùng một payload phản hồi, nên phụ thuộc này vi phạm BCNF.
- Tên người thực hiện trong nhật ký audit, mã rubric đã dùng để chấm và bản phản hồi của một yêu cầu là dữ liệu lịch sử. Chúng mô tả thời điểm phát sinh và được giữ khi bản ghi hiện hành thay đổi.

### 4.3. Ràng buộc vòng đời và tính duy nhất

- Chỉ mục duy nhất có điều kiện giới hạn mỗi người dùng một CV mặc định, mỗi hồ sơ một phiên đang mở và một kế hoạch `ACTIVE`. Khóa `skill_gap_active_input` giới hạn một job đang chờ hoặc chạy theo cặp hồ sơ và đầu vào. [CV mặc định](../../backend/src/main/resources/db/migration/legacy/V1__identity_and_documents.sql#L86) · [Phiên đang mở](../../backend/src/main/resources/db/migration/legacy/V3__interview_sessions_and_evidence.sql#L55) · [Kế hoạch đang dùng](../../backend/src/main/resources/db/migration/legacy/V4__study_plans_and_drills.sql#L21) · [Job đang xử lý](../../backend/src/main/resources/db/migration/legacy/V5__jobs_notifications_admin_and_payloads.sql#L36)
- `ck_study_tasks_done_timestamp` buộc đầu việc `DONE` có thời điểm hoàn tất và ngược lại. Checklist giữ `completed_at`. Mỗi mục cần xác minh còn có `recheck_state` gồm `STUDYING`, `READY`, `FOLLOW_UP` và `VERIFIED`. [Ràng buộc đầu việc](../../backend/src/main/resources/db/migration/legacy/V4__study_plans_and_drills.sql#L42) · [Trạng thái đánh giá lại](../../backend/src/main/resources/db/migration/legacy/V11__study_criterion_recheck_state.sql)
- `interview_configurations` có đúng một trong `session_id` hoặc `system_preset_key`. `profile_evidence_texts` chọn đúng một khóa cha theo `kind`. `relational_payloads` chọn đúng một trong bốn cột chủ sở hữu. Các FK có vòng giữa phiên và payload, cùng các FK tự tham chiếu trên đầu việc và nút payload, được thể hiện trong ERD.
- Snapshot và dữ liệu công khai được lưu bằng hàng tiêu đề và cây nút có kiểu. Backend dựng JSON để trao đổi với AI và client. `EvidenceStore.commit` cập nhật phiên, dữ liệu hỏi–đáp dùng cho truy vấn, payload và biên nhận trong cùng giao dịch. [Lưu phiên phỏng vấn](../../backend/src/main/java/fit/iuh/modules/evidence/EvidenceStore.java#L196) · [Lưu cây payload](../../backend/src/main/resources/db/migration/legacy/V5__jobs_notifications_admin_and_payloads.sql#L206)

## 5. Lịch sử chuẩn hóa

Tài liệu thiết kế trước đợt gộp migration ghi nhận 53 bảng ở mốc V27 cũ và 50 bảng ở mốc V29 cũ. Đợt gộp đưa lược đồ nền về 39 bảng trong `V1`–`V5` của chuỗi migration tương thích. Các thay đổi chính gồm gộp phiên phỏng vấn với lần chạy, hợp nhất rubric và blueprint, chuẩn hóa các đoạn trích và đưa payload động vào cây quan hệ.

Sau khi gộp, `V7` thêm bảng đối chiếu nguồn, `V15` tách nhận định theo công việc khỏi cột `JSONB` và `V16` bổ sung một bảng trước khi `V17` xóa bảy bảng đã ngừng sử dụng. Chuỗi `V1`–`V19` đưa lược đồ từ 39 bảng tại V5 qua 42 bảng tại V16 đến 35 bảng tại V17. Baseline `B19` tạo trực tiếp 35 bảng cho database mới. Số phiên bản trong đoạn lịch sử cũ thuộc chuỗi migration trước đợt gộp. [Đối chiếu nguồn ở V7](../../backend/src/main/resources/db/migration/legacy/V7__profile_source_checks.sql) · [Chuẩn hóa nhận định ở V15](../../backend/src/main/resources/db/migration/legacy/V15__normalize_task_cv_review.sql) · [Thay đổi ở V17](../../backend/src/main/resources/db/migration/legacy/V17__remove_hr_and_study_drills.sql)

# Thiết kế & Chuẩn hóa Cơ sở Dữ liệu (ERD 3NF) — Hệ thống Smile Interview

Tài liệu này mô tả thiết kế lược đồ cơ sở dữ liệu chuẩn hóa **3NF (Third Normal Form)** kết hợp **PostgreSQL 17 JSONB** cho hệ thống **Smile Interview** (phục vụ Chương Thiết kế Cơ sở Dữ liệu — Khóa luận Tốt nghiệp Khoa Công nghệ Thông tin, Trường Đại học Công nghiệp TP.HCM — FIT-IUH).

Toàn bộ lược đồ được quản lý tập trung bằng **5 bản ghi Flyway theo 5 Bounded Context** (`V1`–`V5`) với tổng cộng **24 bảng** (**16 bảng Core Business Domain** và **8 bảng Operations, Queue & Administration**), được kiểm chứng tự động qua `spring.jpa.hibernate.ddl-auto=validate` và bộ kiểm thử tích hợp trên PostgreSQL 17.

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
        text at_target_anchor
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

## 4. Chứng minh chuẩn hóa học thuật (1NF → 2NF → 3NF)

### 4.1. Đạt chuẩn 1NF (First Normal Form — Nguyên tố hóa thuộc tính)
- Mọi bảng đều có khóa chính xác định duy nhất từng bộ giá trị (`UUID`, `BIGINT IDENTITY` hoặc khóa chính ghép `(job_id, subscription_id)`).
- Các mảng đối tượng nghiệp vụ đa trị trước đây nằm trong chuỗi JSON (`skills[]`, `objectives[]`, `criteria[]`, `turns[]`, `evidence_history[]`) đã được tách thành các bảng quan hệ có thuộc tính nguyên tố (`profile_skills`, `profile_objectives`, `profile_criteria`, `interview_turns`, `interview_objective_assessments`, `interview_evidences`).
- Không tồn tại cột đa trị lặp kiểu `skill_1, skill_2, ...` hay danh sách ngăn cách dấu phẩy.

### 4.2. Đạt chuẩn 2NF (Second Normal Form — Loại bỏ phụ thuộc hàm bộ phận)
- Với 23/24 bảng sử dụng khóa chính đơn (`id`, `user_id`, `session_id`), điều kiện 2NF được thỏa mãn tự động vì không có tập con thực sự khác rỗng của khóa chính.
- Với bảng duy nhất có khóa chính ghép là `analysis_push_deliveries(job_id, subscription_id)`: các thuộc tính không khóa `attempts` và `available_at` đều phụ thuộc đầy đủ vào **cả hai** thành phần `(job_id, subscription_id)` — số lần thử và thời điểm gửi lại của một job tới một thiết bị cụ thể không thể xác định chỉ từ `job_id` hoặc chỉ từ `subscription_id`.

### 4.3. Đạt chuẩn 3NF (Third Normal Form — Loại bỏ phụ thuộc bắc cầu)
Mọi thuộc tính không khóa trong 24 bảng đều phụ thuộc trực tiếp vào khóa chính, không phụ thuộc bắc cầu qua một thuộc tính không khóa khác:
- **Loại bỏ sao chép văn bản CV/JD**: `application_profiles` không lưu `cv_filename`, `cv_text`, `jd_title`, `jd_text` (trước đây phụ thuộc bắc cầu qua `resume_id` và `jd_id`). Thay vào đó, truy vấn đọc trực tiếp từ `resumes` và `job_descriptions` bất biến.
- **Loại bỏ `attempt_number` trên `study_tasks` và `study_task_checklist_items`**: trước đây `task_id -> source_session_id -> attempt_number` là phụ thuộc bắc cầu rõ rệt; hiện đã xóa cột này và truy xuất động qua `LEFT JOIN interview_sessions`.
- **Loại bỏ tên/mã kỹ năng rời rạc khi có FK**: `study_tasks` lưu `source_profile_skill_id`, `source_profile_objective_id`, `source_session_id` và `study_task_checklist_items` lưu `source_profile_criterion_id`, `source_session_id` — đảm bảo mọi thông tin mô tả gốc (`objective_code`, `criterion_code`, `attempt_number`) đều được suy xuất từ nguồn chân lý duy nhất.
- **Tách riêng `session_analyses` (1:0..1 với `interview_sessions`)**: phân tích CV–JD tạm chỉ phụ thuộc vào phiên độc lập trước khi gắn hồ sơ, tránh để hàng loạt cột NULL trên mọi phiên đã gắn `application_profile`.
- **Trường hợp ngoại lệ có chủ đích & minh bạch (`actor_name` trong `admin_audit_log`, `is_core` trong `profile_skills`)**:
  - `admin_audit_log.actor_name` là ảnh chụp pháp chứng (forensic snapshot) bắt buộc phải bảo toàn tên người thực hiện ngay cả khi bản ghi `users` bị xóa (`actor_id` chuyển về `NULL` qua `ON DELETE SET NULL`).
  - `profile_skills.is_core` là cột sinh vật lý do DBMS tự quản (`GENERATED ALWAYS AS (importance_weight >= 0.7) STORED`), nên không bao giờ phát sinh bất thường cập nhật (update anomaly).
  - `interview_turns.objective_code`, `interview_objective_assessments.objective_code` và `interview_evidences.criterion_code` đóng vai trò **natural code backup** cho các phiên phỏng vấn độc lập (không có `application_profile`, nên `profile_objective_id`/`profile_criterion_id` là `NULL`) và đảm bảo toàn vẹn lịch sử nếu rubric thay đổi.

---

## 5. Biện luận kiến trúc: Hybrid 3NF Relational Core + PostgreSQL JSONB State Snapshot

Khi bảo vệ trước hội đồng khóa luận, câu hỏi thường gặp nhất là: *"Tại sao vẫn giữ các cột `JSONB` như `snapshot_json`, `public_json`, `config_json`, `gap_report_json`, `blueprint_json` sau khi đã tách 6 bảng quan hệ 3NF?"*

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
   - Mọi bảng con có thể tham chiếu tài nguyên cùng cấp đều ràng buộc bằng cặp `(user_id, target_id)` tham chiếu tới `UNIQUE(user_id, id)` ở bảng cha (`application_profiles`, `interview_sessions`, `skill_gap_jobs`). Điều này chặn triệt để lỗi bảo mật IDOR ngay cả ở tầng cơ sở dữ liệu.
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
   - `ck_study_checklist_completed_timestamp`: `is_completed = TRUE` bắt buộc tương đương `completed_at IS NOT NULL`.

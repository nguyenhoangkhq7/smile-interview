-- V14: Simplify Study Drills into a Question Bank (QUIZ kind with 4 choices, correct answer, explanation; 0-JSONB)

ALTER TABLE study_drill_templates
    DROP CONSTRAINT IF EXISTS study_drill_templates_kind_check;

ALTER TABLE study_drill_templates
    ADD CONSTRAINT study_drill_templates_kind_check
        CHECK (kind IN ('LOG', 'METRIC', 'GUIDED', 'QUIZ'));

ALTER TABLE study_drill_templates
    ALTER COLUMN objective TYPE VARCHAR(1000);

ALTER TABLE study_drill_templates
    ADD COLUMN IF NOT EXISTS choice_a VARCHAR(300),
    ADD COLUMN IF NOT EXISTS choice_b VARCHAR(300),
    ADD COLUMN IF NOT EXISTS choice_c VARCHAR(300),
    ADD COLUMN IF NOT EXISTS choice_d VARCHAR(300),
    ADD COLUMN IF NOT EXISTS correct_index INTEGER CHECK (correct_index BETWEEN 0 AND 3),
    ADD COLUMN IF NOT EXISTS explanation TEXT;

ALTER TABLE study_drill_attempts
    DROP CONSTRAINT IF EXISTS study_drill_attempts_exercise_kind_check;

ALTER TABLE study_drill_attempts
    ADD CONSTRAINT study_drill_attempts_exercise_kind_check
        CHECK (exercise_kind IN ('LOG', 'METRIC', 'GUIDED', 'QUIZ'));

ALTER TABLE study_drill_attempts
    ALTER COLUMN objective TYPE VARCHAR(1000);

ALTER TABLE study_drill_attempts
    DROP CONSTRAINT IF EXISTS study_drill_attempts_template_id_fkey;

ALTER TABLE study_drill_attempts
    ADD CONSTRAINT study_drill_attempts_template_id_fkey
        FOREIGN KEY (template_id) REFERENCES study_drill_templates(id) ON DELETE SET NULL;

-- Upgrade the two initial seed templates into ready-to-use QUIZ questions
UPDATE study_drill_templates
SET kind = 'QUIZ',
    objective = 'Trong Apache Airflow, khi một task trong DAG bị lỗi khiến các task phụ thuộc phía sau bị đánh dấu UPSTREAM_FAILED, bạn nên kiểm tra yếu tố nào đầu tiên để tìm nguyên nhân gốc?',
    choice_a = 'Xem log chi tiết của task bị FAILED đầu tiên trong chuỗi phụ thuộc',
    choice_b = 'Khởi động lại toàn bộ Airflow Webserver ngay lập tức',
    choice_c = 'Xóa lịch sử chạy DAG cũ trong cơ sở dữ liệu metadata',
    choice_d = 'Chuyển tất cả task phía sau sang trigger_rule = all_done',
    correct_index = 0,
    explanation = 'Task bị FAILED trực tiếp mới là nguyên nhân gốc; các task UPSTREAM_FAILED chỉ bị bỏ qua do phụ thuộc vào task lỗi đó.'
WHERE lower(skill) = 'airflow' AND choice_a IS NULL;

UPDATE study_drill_templates
SET kind = 'QUIZ',
    objective = 'Khi dùng MLflow để chọn phiên bản mô hình đưa lên production với yêu cầu độ trễ tối đa 100ms, phương án nào là phù hợp nhất?',
    choice_a = 'Chọn run có độ chính xác cao nhất trong nhóm các run đạt độ trễ <= 100ms',
    choice_b = 'Chọn run có độ chính xác cao nhất bất kể độ trễ bao nhiêu',
    choice_c = 'Chọn run mới nhất vừa được log lên MLflow Tracking',
    choice_d = 'Chọn run có kích thước file artifact nhỏ nhất mà không cần xem chỉ số đánh giá',
    correct_index = 0,
    explanation = 'Mô hình đưa lên production phải thỏa mãn ràng buộc SLA độ trễ (<= 100ms) trước, sau đó mới chọn mô hình có chất lượng cao nhất trong nhóm hợp lệ.'
WHERE lower(skill) = 'mlflow' AND choice_a IS NULL;

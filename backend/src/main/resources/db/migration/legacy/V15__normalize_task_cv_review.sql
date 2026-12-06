-- V15: Normalize profile_skill_tasks.cv_review JSONB into 3NF relational storage
-- Removes the final JSONB column from all base tables in the database.

ALTER TABLE profile_skill_tasks
    ADD COLUMN cv_review_status VARCHAR(32)
        CHECK (cv_review_status IS NULL OR cv_review_status IN (
            'SUPPORTED', 'PARTIAL', 'NEEDS_VERIFICATION', 'UNAVAILABLE'
        ));

CREATE TABLE profile_skill_task_cv_findings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    skill_task_id UUID NOT NULL REFERENCES profile_skill_tasks(id) ON DELETE CASCADE,
    finding_kind VARCHAR(16) NOT NULL CHECK (finding_kind IN ('DEMONSTRATED', 'LIMITATION')),
    statement TEXT NOT NULL,
    cv_quote TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0)
);

CREATE INDEX idx_profile_skill_task_cv_findings_task
    ON profile_skill_task_cv_findings(skill_task_id, sort_order, id);

ALTER TABLE profile_evidence_texts
    DROP CONSTRAINT profile_evidence_texts_kind_check,
    DROP CONSTRAINT ck_profile_evidence_texts_kind_owner,
    ADD CONSTRAINT profile_evidence_texts_kind_check CHECK (kind IN (
        'SKILL_JD', 'CV_SKILL', 'ELIGIBILITY_CV',
        'TASK_EVIDENCE', 'TASK_OUTCOME', 'TASK_VERIFY',
        'OBJECTIVE_DEPTH', 'OBJECTIVE_JD'
    )),
    ADD CONSTRAINT ck_profile_evidence_texts_kind_owner CHECK (
        (kind = 'SKILL_JD' AND profile_skill_id IS NOT NULL)
        OR (kind = 'CV_SKILL' AND cv_skill_id IS NOT NULL)
        OR (kind = 'ELIGIBILITY_CV' AND eligibility_condition_id IS NOT NULL)
        OR (kind IN ('TASK_EVIDENCE', 'TASK_OUTCOME', 'TASK_VERIFY') AND skill_task_id IS NOT NULL)
        OR (kind IN ('OBJECTIVE_DEPTH', 'OBJECTIVE_JD') AND profile_objective_id IS NOT NULL)
    );

-- Backfill any existing cv_review JSONB payloads before dropping the column.
UPDATE profile_skill_tasks
SET cv_review_status = CASE
    WHEN UPPER(BTRIM(cv_review->>'status')) IN ('SUPPORTED', 'PARTIAL', 'NEEDS_VERIFICATION', 'UNAVAILABLE')
        THEN UPPER(BTRIM(cv_review->>'status'))
    ELSE 'UNAVAILABLE'
END
WHERE cv_review IS NOT NULL
  AND jsonb_typeof(cv_review) = 'object';

INSERT INTO profile_skill_task_cv_findings (skill_task_id, finding_kind, statement, cv_quote, sort_order)
SELECT
    t.id,
    CASE WHEN UPPER(BTRIM(f.val->>'kind')) = 'LIMITATION' THEN 'LIMITATION' ELSE 'DEMONSTRATED' END,
    BTRIM(f.val->>'statement'),
    BTRIM(f.val->>'cv_quote'),
    (f.ord - 1)::integer
FROM profile_skill_tasks t
CROSS JOIN LATERAL jsonb_array_elements(
    CASE WHEN jsonb_typeof(t.cv_review->'evidence') = 'array' THEN t.cv_review->'evidence' ELSE '[]'::jsonb END
) WITH ORDINALITY AS f(val, ord)
WHERE t.cv_review IS NOT NULL
  AND jsonb_typeof(f.val) = 'object'
  AND NULLIF(BTRIM(f.val->>'statement'), '') IS NOT NULL
  AND NULLIF(BTRIM(f.val->>'cv_quote'), '') IS NOT NULL;

INSERT INTO profile_evidence_texts (skill_task_id, kind, content, sort_order)
SELECT
    t.id,
    'TASK_VERIFY',
    BTRIM(v.val),
    (v.ord - 1)::integer
FROM profile_skill_tasks t
CROSS JOIN LATERAL jsonb_array_elements_text(
    CASE WHEN jsonb_typeof(t.cv_review->'needs_verification') = 'array' THEN t.cv_review->'needs_verification' ELSE '[]'::jsonb END
) WITH ORDINALITY AS v(val, ord)
WHERE t.cv_review IS NOT NULL
  AND NULLIF(BTRIM(v.val), '') IS NOT NULL;

ALTER TABLE profile_skill_tasks
    DROP COLUMN cv_review;

-- The workbook stays immutable. Store one source row per batch and one answer per criterion.
CREATE TABLE ai_audit_samples (
    batch_id uuid REFERENCES ai_audit_batches(id) ON DELETE CASCADE,
    section text NOT NULL,
    row_no integer NOT NULL CHECK (row_no >= 2),
    skill text NOT NULL,
    source_id text,
    item_id text,
    objective_id text,
    PRIMARY KEY (batch_id, section, row_no)
);
CREATE TABLE ai_audit_reviews (
    batch_id uuid NOT NULL,
    revision integer NOT NULL,
    section text NOT NULL,
    row_no integer NOT NULL,
    note varchar(2000) NOT NULL,
    PRIMARY KEY (batch_id, revision, section, row_no),
    FOREIGN KEY (batch_id, revision) REFERENCES ai_audit_submissions ON DELETE CASCADE,
    FOREIGN KEY (batch_id, section, row_no) REFERENCES ai_audit_samples ON DELETE CASCADE
);
CREATE TABLE ai_audit_answers (
    batch_id uuid NOT NULL,
    revision integer NOT NULL,
    section text NOT NULL,
    row_no integer NOT NULL,
    position smallint NOT NULL CHECK (position BETWEEN 1 AND 4),
    answer text NOT NULL,
    PRIMARY KEY (batch_id, revision, section, row_no, position),
    FOREIGN KEY (batch_id, revision, section, row_no) REFERENCES ai_audit_reviews ON DELETE CASCADE
);

CREATE FUNCTION store_hr_reviews(batch uuid, rev integer, payload jsonb)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE saved integer;
BEGIN
    INSERT INTO ai_audit_samples(batch_id,section,row_no,skill,source_id,item_id,objective_id)
    SELECT batch, r->>'section', (r->>'row')::int, r->>'skill', r->'ids'->>0, r->'ids'->>1, r->'ids'->>2
    FROM jsonb_array_elements(payload) AS r
    ON CONFLICT DO NOTHING;

    INSERT INTO ai_audit_reviews(batch_id,revision,section,row_no,note)
    SELECT batch, rev, r->>'section', (r->>'row')::int, r->>'note'
    FROM jsonb_array_elements(payload) AS r;
    GET DIAGNOSTICS saved = ROW_COUNT;

    INSERT INTO ai_audit_answers(batch_id,revision,section,row_no,position,answer)
    SELECT batch, rev, r->>'section', (r->>'row')::int, pos, val
    FROM jsonb_array_elements(payload) AS r
    CROSS JOIN LATERAL jsonb_array_elements_text(r->'answers') WITH ORDINALITY AS a(val,pos);
    RETURN saved;
END;
$$;

-- Preserve any drafts or final submissions created during the initial rollout.
SELECT store_hr_reviews(batch_id, revision, reviews) FROM ai_audit_submissions;
ALTER TABLE ai_audit_submissions DROP COLUMN reviews;

CREATE VIEW ai_audit_review_rows AS
SELECT s.batch_id, s.revision, s.is_final,
       jsonb_agg(jsonb_build_object('section', r.section, 'row', r.row_no, 'skill', m.skill,
                 'ids', jsonb_build_array(m.source_id,m.item_id,m.objective_id),
                 'answers', a.values_in_order, 'note', r.note)
                 ORDER BY CASE r.section WHEN 'Tổng quan' THEN 1 WHEN 'CV-JD' THEN 2
                            WHEN 'Điều kiện' THEN 3 ELSE 4 END, r.row_no) AS reviews
FROM ai_audit_submissions s
JOIN ai_audit_reviews r USING (batch_id,revision)
JOIN ai_audit_samples m USING (batch_id,section,row_no)
CROSS JOIN LATERAL (
    SELECT jsonb_agg(answer ORDER BY position) AS values_in_order
    FROM ai_audit_answers v
    WHERE (v.batch_id,v.revision,v.section,v.row_no)=(r.batch_id,r.revision,r.section,r.row_no)
) a
GROUP BY s.batch_id,s.revision,s.is_final;

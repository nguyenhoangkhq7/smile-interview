-- Revision zero retains the original, unversioned profile rubric and all historical foreign keys.
ALTER TABLE application_profiles ADD COLUMN blueprint_revision INTEGER NOT NULL DEFAULT 0 CHECK (blueprint_revision >= 0);
ALTER TABLE interview_sessions ADD COLUMN blueprint_revision INTEGER CHECK (blueprint_revision >= 0);
ALTER TABLE profile_objectives ADD COLUMN blueprint_revision INTEGER NOT NULL DEFAULT 0 CHECK (blueprint_revision >= 0);
ALTER TABLE profile_objectives
    DROP CONSTRAINT uq_profile_objectives_profile_order,
    DROP CONSTRAINT uq_profile_objectives_profile_code,
    ADD UNIQUE (application_profile_id, blueprint_revision, sort_order),
    ADD UNIQUE (application_profile_id, blueprint_revision, objective_code);

CREATE FUNCTION insert_profile_blueprint_revision(target UUID, revision INTEGER, payload JSONB)
RETURNS VOID LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO profile_objectives (
        id, application_profile_id, blueprint_revision, sort_order, objective_code, requirement_code, skill_code, claim,
        requirement_kind, target_depth, depth_basis, depth_rationale, extension_depth, estimated_seconds,
        rubric_fingerprint, criteria_present, modes_present, depth_spans_present, jd_spans_present
    )
    SELECT gen_random_uuid(), target, revision, (pos - 1)::integer, obj->>'objective_id', obj->>'requirement_id',
        obj->>'skill_id', obj->>'claim', obj->>'requirement_kind', (obj->>'target_depth')::smallint,
        obj->>'depth_basis', obj->>'depth_rationale', (obj->>'extension_depth')::smallint,
        (obj->>'estimated_seconds')::integer, obj->>'rubric_fingerprint',
        jsonb_typeof(obj->'criteria') IS NOT DISTINCT FROM 'array',
        jsonb_typeof(obj->'suitable_modes') IS NOT DISTINCT FROM 'array',
        jsonb_typeof(obj->'depth_evidence_spans') IS NOT DISTINCT FROM 'array',
        jsonb_typeof(obj->'jd_evidence_spans') IS NOT DISTINCT FROM 'array'
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos);

    INSERT INTO profile_criteria (
        id, profile_objective_id, sort_order, criterion_code, description, is_essential,
        below_target, at_target, above_target, expected_evidence_override
    )
    SELECT gen_random_uuid(), po.id, (c.pos - 1)::integer, crit->>'criterion_id', crit->>'description',
        (crit->>'essential')::boolean, crit->>'below_target', crit->>'at_target', crit->>'above_target',
        NULLIF(crit->>'expected_evidence', crit->>'at_target')
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'criteria', 'null'::jsonb)) WITH ORDINALITY AS c(crit, pos);

    INSERT INTO profile_blueprint_modes (profile_objective_id, mode_index, mode, criterion_indices_present)
    SELECT po.id, (m.pos - 1)::integer, mode_data->>'mode',
        jsonb_typeof(mode_data->'criterion_indices') IS NOT DISTINCT FROM 'array'
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'suitable_modes', 'null'::jsonb)) WITH ORDINALITY AS m(mode_data, pos);

    INSERT INTO profile_blueprint_mode_criteria (profile_objective_id, mode_index, criterion_index, position)
    SELECT po.id, (m.pos - 1)::integer, criterion_index::integer, c.pos::integer
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'suitable_modes', 'null'::jsonb)) WITH ORDINALITY AS m(mode_data, pos)
    CROSS JOIN LATERAL jsonb_array_elements_text(NULLIF(mode_data->'criterion_indices', 'null'::jsonb)) WITH ORDINALITY AS c(criterion_index, pos);

    INSERT INTO profile_evidence_texts (id, profile_objective_id, kind, content, sort_order)
    SELECT gen_random_uuid(), po.id, span.kind, s.content, (s.pos - 1)::integer
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL (VALUES ('OBJECTIVE_DEPTH', obj->'depth_evidence_spans'), ('OBJECTIVE_JD', obj->'jd_evidence_spans'))
        AS span(kind, values_json)
    CROSS JOIN LATERAL jsonb_array_elements_text(NULLIF(span.values_json, 'null'::jsonb)) WITH ORDINALITY AS s(content, pos);
END;
$$;

CREATE OR REPLACE FUNCTION store_profile_blueprint_if_absent(target UUID, payload JSONB)
RETURNS INTEGER LANGUAGE plpgsql AS $$
BEGIN
    UPDATE application_profiles
    SET blueprint_has_objectives = jsonb_typeof(payload->'objectives') IS NOT DISTINCT FROM 'array',
        blueprint_revision = 1
    WHERE id = target AND blueprint_has_objectives IS NULL;
    IF NOT FOUND THEN RETURN 0; END IF;
    PERFORM insert_profile_blueprint_revision(target, 1, payload);
    RETURN 1;
END;
$$;

CREATE FUNCTION read_profile_blueprint_revision(target UUID, revision INTEGER)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN b.blueprint_has_objectives THEN jsonb_build_object('objectives', COALESCE((
        SELECT jsonb_agg(jsonb_strip_nulls(jsonb_build_object(
            'objective_id', o.objective_code,
            'requirement_id', o.requirement_code,
            'skill_id', o.skill_code,
            'claim', o.claim,
            'requirement_kind', o.requirement_kind,
            'target_depth', o.target_depth,
            'depth_basis', o.depth_basis,
            'depth_rationale', o.depth_rationale,
            'extension_depth', o.extension_depth,
            'estimated_seconds', o.estimated_seconds,
            'rubric_fingerprint', o.rubric_fingerprint,
            'criteria', CASE WHEN o.criteria_present THEN COALESCE((
                SELECT jsonb_agg(jsonb_build_object(
                    'criterion_id', c.criterion_code,
                    'description', c.description,
                    'essential', c.is_essential,
                    'below_target', c.below_target,
                    'at_target', c.at_target,
                    'above_target', c.above_target,
                    'expected_evidence', COALESCE(c.expected_evidence_override, c.at_target)
                ) ORDER BY c.sort_order)
                FROM profile_criteria c
                WHERE c.profile_objective_id = o.id
            ), '[]'::jsonb) END,
            'suitable_modes', CASE WHEN o.modes_present THEN COALESCE((
                SELECT jsonb_agg(jsonb_build_object(
                    'mode', m.mode,
                    'criterion_indices', CASE WHEN m.criterion_indices_present THEN COALESCE((
                        SELECT jsonb_agg(mc.criterion_index ORDER BY mc.position)
                        FROM profile_blueprint_mode_criteria mc
                        WHERE mc.profile_objective_id = m.profile_objective_id
                          AND mc.mode_index = m.mode_index
                    ), '[]'::jsonb) END
                ) ORDER BY m.mode_index)
                FROM profile_blueprint_modes m
                WHERE m.profile_objective_id = o.id
            ), '[]'::jsonb) END,
            'depth_evidence_spans', CASE WHEN o.depth_spans_present THEN COALESCE((
                SELECT jsonb_agg(s.content ORDER BY s.sort_order, s.id)
                FROM profile_evidence_texts s
                WHERE s.profile_objective_id = o.id AND s.kind = 'OBJECTIVE_DEPTH'
            ), '[]'::jsonb) END,
            'jd_evidence_spans', CASE WHEN o.jd_spans_present THEN COALESCE((
                SELECT jsonb_agg(s.content ORDER BY s.sort_order, s.id)
                FROM profile_evidence_texts s
                WHERE s.profile_objective_id = o.id AND s.kind = 'OBJECTIVE_JD'
            ), '[]'::jsonb) END
        )) ORDER BY o.sort_order)
        FROM profile_objectives o WHERE o.application_profile_id = b.id AND o.blueprint_revision = revision
    ), '[]'::jsonb)) ELSE '{}'::jsonb END
    FROM application_profiles b WHERE b.id = target AND b.blueprint_has_objectives IS NOT NULL;
$$;

CREATE OR REPLACE FUNCTION read_profile_blueprint(target UUID)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT read_profile_blueprint_revision(id, blueprint_revision)
    FROM application_profiles WHERE id = target;
$$;

-- Compare grading definitions independently of session queue order and omitted redundant evidence text.
CREATE FUNCTION blueprint_scoring_definition(obj JSONB) RETURNS JSONB LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_array(obj->'objective_id', obj->'skill_id', obj->'requirement_id', obj->'target_depth',
        (SELECT jsonb_agg(c || jsonb_build_object('expected_evidence', coalesce(c->>'expected_evidence', c->>'at_target')) ORDER BY pos)
         FROM jsonb_array_elements(obj->'criteria') WITH ORDINALITY t(c,pos)));
$$;

CREATE FUNCTION bind_interview_blueprint(profile UUID, snapshot JSONB) RETURNS INTEGER LANGUAGE plpgsql AS $$
DECLARE
    current_revision INTEGER;
    stored JSONB;
    candidate JSONB;
    different BOOLEAN;
    partial_run BOOLEAN := jsonb_typeof(snapshot->'recheck_target') = 'object';
BEGIN
    SELECT blueprint_revision INTO STRICT current_revision FROM application_profiles WHERE id=profile FOR UPDATE;
    stored := read_profile_blueprint(profile);
    WITH objectives AS (
        SELECT s.value->'objective' obj, b.position
        FROM jsonb_each(snapshot->'objectives') s
        LEFT JOIN jsonb_array_elements(stored->'objectives') WITH ORDINALITY b(def,position)
            ON b.def->>'objective_id'=s.key
        WHERE s.value#>>'{objective,skill_id}' <> 'behavioral_competency'
    )
    SELECT jsonb_build_object('objectives',jsonb_agg(obj ORDER BY position, obj->>'objective_id'))
        INTO candidate FROM objectives;
    IF jsonb_typeof(candidate->'objectives') IS DISTINCT FROM 'array' THEN RETURN -1; END IF;
    IF stored IS NULL THEN
        IF partial_run IS TRUE THEN RETURN -1; END IF;
        PERFORM store_profile_blueprint_if_absent(profile,candidate);
        RETURN 1;
    END IF;
    -- Only a complete blueprint for the same profile requirements may become the active version.
    IF EXISTS (
        SELECT 1 FROM jsonb_array_elements(candidate->'objectives') a
        FULL JOIN jsonb_array_elements(stored->'objectives') b ON a->>'objective_id'=b->>'objective_id'
        WHERE (a IS NULL AND partial_run IS NOT TRUE) OR b IS NULL OR
              (a IS NOT NULL AND (a->'requirement_id' IS DISTINCT FROM b->'requirement_id'
                                OR a->'skill_id' IS DISTINCT FROM b->'skill_id'))
    ) THEN RETURN -1; END IF;
    SELECT EXISTS (
        SELECT 1 FROM jsonb_array_elements(candidate->'objectives') a
        JOIN jsonb_array_elements(stored->'objectives') b ON a->>'objective_id'=b->>'objective_id'
        WHERE blueprint_scoring_definition(a) IS DISTINCT FROM blueprint_scoring_definition(b)
    ) INTO different;
    IF current_revision > 0 OR partial_run IS TRUE OR snapshot#>>'{config,session_purpose}'='PRACTICE' THEN
        RETURN CASE WHEN different THEN -1 ELSE current_revision END;
    END IF;
    UPDATE application_profiles SET blueprint_revision=1 WHERE id=profile;
    PERFORM insert_profile_blueprint_revision(profile,1,candidate);
    RETURN 1;
END;
$$;

-- Adopt a complete assessment that already corrected the old skill-only defaults against the JD.
-- A different id, omitted objective or unrelated grading change is not a safe historical upgrade.
DO $$
DECLARE
    run RECORD;
    baseline JSONB;
    snap JSONB;
BEGIN
    FOR run IN SELECT id,application_profile_id AS profile FROM interview_sessions
               WHERE application_profile_id IS NOT NULL AND session_purpose='ASSESSMENT'
                 AND status IN ('COMPLETED','STOPPED_EARLY')
               ORDER BY application_profile_id,attempt_number DESC
    LOOP
        IF (SELECT blueprint_revision FROM application_profiles WHERE id=run.profile) <> 0 THEN CONTINUE; END IF;
        baseline := read_profile_blueprint(run.profile);
        IF baseline IS NULL THEN CONTINUE; END IF;
        snap := read_interview_snapshot(run.id)::jsonb;
        IF snap->>'is_finished' IS DISTINCT FROM 'true' OR jsonb_array_length(snap->'turns')=0 THEN CONTINUE; END IF;
        IF EXISTS (
            SELECT FROM jsonb_array_elements(baseline->'objectives') b
            WHERE b->>'depth_basis' = 'CONFIGURED_FALLBACK'
              AND snap#>>ARRAY['objectives',b->>'objective_id','objective','depth_basis'] = 'JD_SKILL_SCOPE'
        ) AND NOT EXISTS (
            SELECT FROM jsonb_array_elements(baseline->'objectives') b
            CROSS JOIN LATERAL (SELECT snap#>ARRAY['objectives',b->>'objective_id','objective'] a) actual
            WHERE blueprint_scoring_definition(b) IS DISTINCT FROM blueprint_scoring_definition(a)
              AND (b->>'requirement_id' NOT LIKE '%:inferred'
                   OR a->>'depth_basis' IS DISTINCT FROM 'JD_SKILL_SCOPE')
        ) THEN
            PERFORM bind_interview_blueprint(run.profile,snap);
        END IF;
    END LOOP;
END;
$$;

-- Recover the exact historical revision by matching every objective actually present in the snapshot.
WITH runs AS MATERIALIZED (
    SELECT id,application_profile_id AS profile,read_interview_snapshot(id)::jsonb AS snap
    FROM interview_sessions WHERE application_profile_id IS NOT NULL AND state_version > 0
), matches AS (
    SELECT r.id,min(o.blueprint_revision) AS revision
    FROM runs r JOIN application_profiles p ON p.id=r.profile
    CROSS JOIN LATERAL generate_series(0,p.blueprint_revision) o(blueprint_revision)
    WHERE EXISTS (SELECT FROM profile_objectives WHERE application_profile_id=r.profile AND blueprint_revision=o.blueprint_revision)
      AND EXISTS (SELECT FROM jsonb_each(r.snap->'objectives') s WHERE s.value#>>'{objective,skill_id}' <> 'behavioral_competency')
      AND NOT EXISTS (
          SELECT FROM jsonb_each(r.snap->'objectives') s
          LEFT JOIN jsonb_array_elements(read_profile_blueprint_revision(r.profile,o.blueprint_revision)->'objectives') b
              ON b->>'objective_id'=s.key
          WHERE s.value#>>'{objective,skill_id}' <> 'behavioral_competency'
            AND blueprint_scoring_definition(s.value->'objective') IS DISTINCT FROM blueprint_scoring_definition(b)
      )
    GROUP BY r.id
)
UPDATE interview_sessions s SET blueprint_revision=m.revision FROM matches m WHERE s.id=m.id;

UPDATE interview_turns t SET profile_objective_id=o.id
FROM interview_sessions s JOIN profile_objectives o ON o.application_profile_id=s.application_profile_id
    AND o.blueprint_revision=s.blueprint_revision
WHERE t.session_id=s.id AND s.blueprint_revision>0 AND o.objective_code=t.objective_code;

UPDATE interview_objective_assessments a SET profile_objective_id=o.id
FROM interview_sessions s JOIN profile_objectives o ON o.application_profile_id=s.application_profile_id
    AND o.blueprint_revision=s.blueprint_revision
WHERE a.session_id=s.id AND s.blueprint_revision>0 AND o.objective_code=a.objective_code;

UPDATE interview_evidences e SET profile_criterion_id=c.id
FROM interview_turns t JOIN interview_sessions s ON s.id=t.session_id
JOIN profile_criteria c ON c.profile_objective_id=t.profile_objective_id
WHERE e.turn_id=t.id AND s.blueprint_revision>0 AND e.criterion_code=c.criterion_code;

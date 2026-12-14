-- Historical profiles keep NULL calibration fields. A published revision owns its own standard.
ALTER TABLE application_profiles
    ADD COLUMN target_seniority varchar(16) CHECK (target_seniority IN ('INTERN','FRESHER','JUNIOR','MIDDLE','SENIOR','UNKNOWN')),
    ADD COLUMN seniority_source varchar(20),
    ADD COLUMN seniority_evidence text[],
    ADD CONSTRAINT profile_seniority_complete CHECK (num_nonnulls(target_seniority, seniority_source, seniority_evidence) IN (0,3));

CREATE TABLE blueprint_calibrations (
    profile_id uuid REFERENCES application_profiles(id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision >= 0),
    calibration_version text NOT NULL CHECK (calibration_version = 'v1'),
    target_seniority text NOT NULL CHECK (target_seniority IN ('INTERN','FRESHER','JUNIOR','MIDDLE','SENIOR','UNKNOWN')),
    source text NOT NULL CHECK (source IN ('USER_CONFIRMED','ROLE_TITLE','JD','UNKNOWN','UNSUPPORTED','CONFLICT')),
    evidence text[] NOT NULL,
    PRIMARY KEY (profile_id, revision)
);

ALTER TABLE profile_objectives
    ADD COLUMN target_difficulty smallint CHECK (target_difficulty BETWEEN 1 AND 5),
    ADD COLUMN difficulty_basis text,
    ADD COLUMN difficulty_rationale text,
    ADD COLUMN difficulty_evidence_spans text[],
    ADD COLUMN difficulty_scope text,
    ADD COLUMN difficulty_constraints text[],
    ADD COLUMN difficulty_ambiguity text,
    ADD COLUMN difficulty_autonomy text,
    ADD COLUMN technical_complexity text,
    ADD CONSTRAINT objective_difficulty_complete CHECK (
        num_nonnulls(target_difficulty, difficulty_basis, difficulty_rationale, difficulty_evidence_spans,
                     difficulty_scope, difficulty_constraints, difficulty_ambiguity, difficulty_autonomy,
                     technical_complexity) IN (0,9));

CREATE TABLE profile_criterion_variants (
    criterion_id uuid REFERENCES profile_criteria(id) ON DELETE CASCADE,
    variant_id text NOT NULL CHECK (btrim(variant_id) <> ''),
    sort_order integer NOT NULL,
    evidence_role text NOT NULL CHECK (evidence_role IN ('TARGET','DIAGNOSTIC','EXTENSION')),
    depth smallint NOT NULL CHECK (depth BETWEEN 1 AND 4),
    difficulty smallint NOT NULL CHECK (difficulty BETWEEN 1 AND 5),
    task_features text NOT NULL,
    expected_evidence text NOT NULL,
    PRIMARY KEY (criterion_id, variant_id),
    UNIQUE (criterion_id, sort_order)
);
CREATE UNIQUE INDEX one_target_variant ON profile_criterion_variants(criterion_id) WHERE evidence_role = 'TARGET';

ALTER TABLE interview_turns
    ADD COLUMN question_difficulty smallint CHECK (question_difficulty BETWEEN 1 AND 5),
    ADD COLUMN evidence_role varchar(16) CHECK (evidence_role IN ('TARGET','DIAGNOSTIC','EXTENSION')),
    ADD COLUMN variant_id text;
ALTER TABLE interview_evidences
    ADD COLUMN question_difficulty smallint CHECK (question_difficulty BETWEEN 1 AND 5),
    ADD COLUMN evidence_role varchar(16) CHECK (evidence_role IN ('TARGET','DIAGNOSTIC','EXTENSION')),
    ADD COLUMN variant_id text;

-- Keep the V9 writer for the relational JD, modes, anchors and evidence.
ALTER FUNCTION insert_profile_blueprint_revision(uuid,integer,jsonb) RENAME TO insert_blueprint_core;
CREATE FUNCTION insert_profile_blueprint_revision(target uuid, revision integer, payload jsonb)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM insert_blueprint_core(target, revision, payload);
    IF NOT (payload ? 'calibration_version') THEN
        IF payload ? 'seniority' OR EXISTS (
            SELECT 1 FROM jsonb_array_elements(payload->'objectives') o WHERE o ? 'target_difficulty'
        ) THEN RAISE EXCEPTION 'Missing blueprint calibration version'; END IF;
        RETURN;
    END IF;
    INSERT INTO blueprint_calibrations VALUES (target, revision, payload->>'calibration_version',
        payload#>>'{seniority,target_seniority}', payload#>>'{seniority,source}',
        ARRAY(SELECT jsonb_array_elements_text(payload#>'{seniority,evidence}')));
    UPDATE profile_objectives o SET
        target_difficulty=(obj->>'target_difficulty')::smallint,
        difficulty_basis=obj->>'difficulty_basis', difficulty_rationale=obj->>'difficulty_rationale',
        difficulty_evidence_spans=ARRAY(SELECT jsonb_array_elements_text(obj->'difficulty_evidence_spans')),
        difficulty_scope=obj#>>'{difficulty_profile,scope}',
        difficulty_constraints=ARRAY(SELECT jsonb_array_elements_text(obj#>'{difficulty_profile,constraints}')),
        difficulty_ambiguity=obj#>>'{difficulty_profile,ambiguity}',
        difficulty_autonomy=obj#>>'{difficulty_profile,autonomy}',
        technical_complexity=obj#>>'{difficulty_profile,technical_complexity}'
    FROM jsonb_array_elements(payload->'objectives') obj
    WHERE o.application_profile_id=target AND o.blueprint_revision=revision AND o.objective_code=obj->>'objective_id';

    INSERT INTO profile_criterion_variants
    SELECT c.id, v->>'variant_id', pos-1, v->>'evidence_role', (v->>'depth')::smallint,
           (v->>'difficulty')::smallint, v->>'task_features', v->>'expected_evidence'
    FROM jsonb_array_elements(payload->'objectives') obj
    JOIN profile_objectives o ON o.application_profile_id=target AND o.blueprint_revision=revision
         AND o.objective_code=obj->>'objective_id'
    CROSS JOIN LATERAL jsonb_array_elements(obj->'criteria') crit
    JOIN profile_criteria c ON c.profile_objective_id=o.id AND c.criterion_code=crit->>'criterion_id'
    CROSS JOIN LATERAL jsonb_array_elements(crit->'variants') WITH ORDINALITY t(v,pos);

    IF NOT EXISTS (SELECT 1 FROM profile_objectives WHERE application_profile_id=target AND blueprint_revision=revision)
       OR EXISTS (
        SELECT 1 FROM profile_objectives o
        LEFT JOIN profile_criteria c ON c.profile_objective_id=o.id
        LEFT JOIN profile_criterion_variants v ON v.criterion_id=c.id AND v.evidence_role='TARGET'
        WHERE o.application_profile_id=target AND o.blueprint_revision=revision AND
        (o.target_difficulty IS NULL OR o.target_depth IS NULL OR v.criterion_id IS NULL
         OR v.depth <> o.target_depth OR v.difficulty <> o.target_difficulty OR v.expected_evidence IS DISTINCT FROM c.at_target)
    ) THEN RAISE EXCEPTION 'Incomplete or inconsistent calibrated rubric'; END IF;
END;
$$;

CREATE OR REPLACE FUNCTION read_profile_blueprint_revision(target UUID, revision INTEGER)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN b.blueprint_has_objectives THEN jsonb_build_object('objectives', COALESCE((
        SELECT jsonb_agg(jsonb_strip_nulls(jsonb_build_object(
            'objective_id', o.objective_code,
            'requirement_id', o.requirement_code,
            'skill_id', o.skill_code,
            'claim', o.claim,
            'requirement_kind', o.requirement_kind,
            'target_depth', o.target_depth,
            'target_difficulty', o.target_difficulty,
            'difficulty_basis', o.difficulty_basis,
            'difficulty_rationale', o.difficulty_rationale,
            'difficulty_evidence_spans', o.difficulty_evidence_spans,
            'difficulty_profile', CASE WHEN o.target_difficulty IS NOT NULL THEN jsonb_build_object(
                'scope',o.difficulty_scope,'constraints',o.difficulty_constraints,'ambiguity',o.difficulty_ambiguity,
                'autonomy',o.difficulty_autonomy,'technical_complexity',o.technical_complexity) END,
            'depth_basis', o.depth_basis,
            'depth_rationale', o.depth_rationale,
            'extension_depth', o.extension_depth,
            'estimated_seconds', o.estimated_seconds,
            'rubric_fingerprint', o.rubric_fingerprint,
            'criteria', CASE WHEN o.criteria_present THEN COALESCE((
                SELECT jsonb_agg(jsonb_build_object(
                    'criterion_id', c.criterion_code,
                    'essential', c.is_essential,
                    'variants', (SELECT jsonb_agg(to_jsonb(v) - 'criterion_id' - 'sort_order' ORDER BY v.sort_order)
                                 FROM profile_criterion_variants v WHERE v.criterion_id=c.id),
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
    ), '[]'::jsonb)) || COALESCE((
        SELECT jsonb_build_object('calibration_version', h.calibration_version,
            'seniority',jsonb_build_object('target_seniority',h.target_seniority,'source',h.source,'evidence',h.evidence))
        FROM blueprint_calibrations h WHERE h.profile_id=target AND h.revision=$2
    ), '{}'::jsonb) ELSE '{}'::jsonb END
    FROM application_profiles b WHERE b.id = target AND b.blueprint_has_objectives IS NOT NULL;
$$;

-- Legacy session snapshots still contain descriptions. Compare the grading fields.
CREATE OR REPLACE FUNCTION blueprint_scoring_definition(obj JSONB) RETURNS JSONB LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_array(obj->'objective_id', obj->'skill_id', obj->'requirement_id', obj->'target_depth',
        obj->'target_difficulty', obj->'difficulty_profile', obj->'difficulty_basis',
        CASE WHEN obj ? 'target_difficulty' THEN jsonb_build_array(obj->'extension_depth',obj->'suitable_modes') END,
        (SELECT jsonb_agg((c - 'description') || jsonb_build_object(
            'at_target', scoring.at_target,
            'expected_evidence', COALESCE(NULLIF(c->>'expected_evidence', ''), scoring.at_target)
        ) ORDER BY pos)
         FROM jsonb_array_elements(obj->'criteria') WITH ORDINALITY t(c, pos)
         CROSS JOIN LATERAL (
             SELECT COALESCE(NULLIF(c->>'at_target', ''), NULLIF(c->>'expected_evidence', ''), c->>'description') AS at_target
         ) scoring));
$$;

-- The profile is locked before the compare-and-swap. A late prewarm cannot replace a newer selection.
CREATE OR REPLACE FUNCTION store_profile_blueprint_if_absent(target uuid, payload jsonb)
RETURNS integer LANGUAGE plpgsql AS $$
BEGIN
    UPDATE application_profiles SET blueprint_revision=1,
        blueprint_has_objectives=jsonb_typeof(payload->'objectives') IS NOT DISTINCT FROM 'array'
    WHERE id=target AND blueprint_has_objectives IS NULL AND deleted_at IS NULL
        AND target_seniority IS NOT DISTINCT FROM (payload#>>'{seniority,target_seniority}')
        AND seniority_source IS NOT DISTINCT FROM (payload#>>'{seniority,source}');
    IF NOT FOUND THEN RETURN 0; END IF;
    PERFORM insert_profile_blueprint_revision(target,1,payload);
    RETURN 1;
END;
$$;

CREATE FUNCTION publish_calibrated_blueprint(target uuid, expected_revision integer, expected_analysis uuid, payload jsonb)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    previous jsonb;
    next_revision integer := expected_revision+1;
BEGIN
    PERFORM 1 FROM application_profiles WHERE id=target AND deleted_at IS NULL AND status='ACTIVE'
        AND analysis_version=expected_analysis AND blueprint_revision=expected_revision FOR UPDATE;
    IF NOT FOUND OR payload->>'calibration_version' IS DISTINCT FROM 'v1' THEN RETURN -1; END IF;
    previous := read_profile_blueprint(target);
    IF previous IS NOT NULL AND EXISTS (
        SELECT 1 FROM jsonb_array_elements(previous->'objectives') a
        FULL JOIN jsonb_array_elements(payload->'objectives') b ON a->>'objective_id'=b->>'objective_id'
        WHERE a IS NULL OR b IS NULL OR a->>'requirement_id' IS DISTINCT FROM b->>'requirement_id'
            OR a->>'skill_id' IS DISTINCT FROM b->>'skill_id'
    ) THEN RETURN -1; END IF;
    UPDATE application_profiles SET blueprint_has_objectives=true, blueprint_revision=next_revision,
        target_seniority=payload#>>'{seniority,target_seniority}', seniority_source=payload#>>'{seniority,source}',
        seniority_evidence=ARRAY(SELECT jsonb_array_elements_text(payload#>'{seniority,evidence}'))
    WHERE id=target;
    PERFORM insert_profile_blueprint_revision(target,next_revision,payload);
    RETURN next_revision;
END;
$$;

CREATE OR REPLACE FUNCTION bind_interview_blueprint(profile UUID, snapshot JSONB) RETURNS INTEGER LANGUAGE plpgsql AS $$
DECLARE
    current_revision INTEGER;
    stored JSONB;
    candidate JSONB;
    different BOOLEAN;
    partial_run BOOLEAN := jsonb_typeof(snapshot->'recheck_target') = 'object';
BEGIN
    SELECT blueprint_revision INTO STRICT current_revision FROM application_profiles WHERE id=profile FOR UPDATE;
    IF partial_run IS TRUE AND snapshot#>>'{recheck_target,source_session_id}' IS NOT NULL THEN
        SELECT blueprint_revision INTO current_revision FROM interview_sessions
        WHERE application_profile_id=profile AND id=(snapshot#>>'{recheck_target,source_session_id}')::uuid;
        IF current_revision IS NULL THEN RETURN -1; END IF;
    END IF;
    stored := read_profile_blueprint_revision(profile,current_revision);
    IF stored IS NOT NULL AND stored->'seniority' IS DISTINCT FROM snapshot->'blueprint_seniority' THEN
        RETURN -1;
    END IF;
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
    IF snapshot ? 'blueprint_seniority' THEN
        candidate := candidate || jsonb_build_object('calibration_version','v1','seniority',snapshot->'blueprint_seniority');
    END IF;
    IF stored IS NULL THEN
        IF partial_run IS TRUE THEN RETURN -1; END IF;
        IF store_profile_blueprint_if_absent(profile,candidate) <> 1 THEN RETURN -1; END IF;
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

-- This catalog is versioned. Insert a new scale for future changes so old revisions stay stable.
CREATE TABLE technical_difficulty_dimensions (
    scale text NOT NULL,
    depth smallint NOT NULL CHECK (depth BETWEEN 1 AND 4),
    difficulty smallint NOT NULL CHECK (difficulty BETWEEN 1 AND 5),
    knowledge_complexity smallint NOT NULL CHECK (knowledge_complexity BETWEEN 1 AND 5),
    problem_scope smallint NOT NULL CHECK (problem_scope BETWEEN 1 AND 5),
    constraint_complexity smallint NOT NULL CHECK (constraint_complexity BETWEEN 1 AND 5),
    ambiguity smallint NOT NULL CHECK (ambiguity BETWEEN 1 AND 5),
    autonomy smallint NOT NULL CHECK (autonomy BETWEEN 1 AND 5),
    PRIMARY KEY (scale, depth, difficulty)
);

INSERT INTO technical_difficulty_dimensions VALUES
    ('technical-v1', 1, 1, 1, 1, 1, 1, 1),
    ('technical-v1', 1, 2, 2, 1, 2, 1, 2),
    ('technical-v1', 1, 3, 3, 2, 3, 2, 3),
    ('technical-v1', 1, 4, 4, 3, 4, 3, 4),
    ('technical-v1', 1, 5, 5, 4, 5, 4, 4),
    ('technical-v1', 2, 1, 1, 1, 1, 1, 1),
    ('technical-v1', 2, 2, 2, 2, 2, 1, 2),
    ('technical-v1', 2, 3, 3, 3, 3, 2, 3),
    ('technical-v1', 2, 4, 4, 4, 4, 3, 4),
    ('technical-v1', 2, 5, 5, 5, 5, 4, 4),
    ('technical-v1', 3, 1, 1, 1, 1, 1, 2),
    ('technical-v1', 3, 2, 2, 1, 2, 2, 2),
    ('technical-v1', 3, 3, 3, 2, 3, 3, 3),
    ('technical-v1', 3, 4, 4, 4, 4, 3, 4),
    ('technical-v1', 3, 5, 5, 4, 5, 5, 5),
    ('technical-v1', 4, 1, 1, 1, 1, 1, 2),
    ('technical-v1', 4, 2, 2, 1, 2, 1, 3),
    ('technical-v1', 4, 3, 3, 2, 3, 2, 4),
    ('technical-v1', 4, 4, 4, 4, 4, 3, 5),
    ('technical-v1', 4, 5, 5, 5, 5, 4, 5);

-- V10 variants and behavioral questions keep a NULL scale.
ALTER TABLE profile_criterion_variants ADD COLUMN dimension_scale text,
    ADD FOREIGN KEY (dimension_scale, depth, difficulty)
        REFERENCES technical_difficulty_dimensions(scale, depth, difficulty);

CREATE FUNCTION checked_dimension_scale(variant jsonb) RETURNS text LANGUAGE plpgsql STABLE AS $$
DECLARE
    profile jsonb := variant->'difficulty_dimensions';
BEGIN
    IF profile IS NULL THEN RETURN NULL; END IF;
    IF NOT EXISTS (
        SELECT 1 FROM technical_difficulty_dimensions d
        WHERE d.scale=profile->>'scale' AND d.depth=(variant->>'depth')::smallint
          AND d.difficulty=(variant->>'difficulty')::smallint
          AND (to_jsonb(d) - 'depth' - 'difficulty') = profile
    ) THEN RAISE EXCEPTION 'Invalid difficulty dimensions' USING ERRCODE = '23514'; END IF;
    RETURN profile->>'scale';
END;
$$;

CREATE OR REPLACE FUNCTION insert_profile_blueprint_revision(target uuid, revision integer, payload jsonb)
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

    INSERT INTO profile_criterion_variants (criterion_id, variant_id, sort_order, evidence_role,
                                            depth, difficulty, task_features, expected_evidence, dimension_scale)
    SELECT c.id, v->>'variant_id', pos-1, v->>'evidence_role', (v->>'depth')::smallint,
           (v->>'difficulty')::smallint, v->>'task_features', v->>'expected_evidence', checked_dimension_scale(v)
    FROM jsonb_array_elements(payload->'objectives') obj
    JOIN profile_objectives o ON o.application_profile_id=target AND o.blueprint_revision=revision
         AND o.objective_code=obj->>'objective_id'
    CROSS JOIN LATERAL jsonb_array_elements(obj->'criteria') crit
    JOIN profile_criteria c ON c.profile_objective_id=o.id AND c.criterion_code=crit->>'criterion_id'
    CROSS JOIN LATERAL jsonb_array_elements(crit->'variants') WITH ORDINALITY t(v,pos);

    IF EXISTS (
        SELECT 1 FROM profile_objectives o
        JOIN profile_criteria c ON c.profile_objective_id=o.id
        JOIN profile_criterion_variants v ON v.criterion_id=c.id
        WHERE o.application_profile_id=target AND o.blueprint_revision=revision
        GROUP BY o.id HAVING count(v.dimension_scale) NOT IN (0, count(*))
    ) THEN RAISE EXCEPTION 'Incomplete difficulty dimensions'; END IF;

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
                    'variants', (SELECT jsonb_agg((to_jsonb(v) - 'criterion_id' - 'sort_order' - 'dimension_scale')
                                     || jsonb_build_object('difficulty_dimensions', to_jsonb(d) - 'depth' - 'difficulty')
                                     ORDER BY v.sort_order)
                                 FROM profile_criterion_variants v
                                 LEFT JOIN technical_difficulty_dimensions d
                                   ON (d.scale,d.depth,d.difficulty) = (v.dimension_scale,v.depth,v.difficulty)
                                 WHERE v.criterion_id=c.id),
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

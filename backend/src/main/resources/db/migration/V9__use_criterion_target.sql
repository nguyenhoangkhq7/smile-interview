-- Preserve the only criterion text in older blueprints that lack a target.
WITH legacy_targets AS (
    SELECT c.id, COALESCE(NULLIF(c.expected_evidence_override, ''), c.description, s.content) AS at_target
    FROM profile_criteria c
    LEFT JOIN profile_evidence_texts s ON s.id = c.description_evidence_id
    WHERE NULLIF(c.at_target, '') IS NULL
)
UPDATE profile_criteria c
SET at_target = legacy_targets.at_target,
    expected_evidence_override = NULLIF(c.expected_evidence_override, legacy_targets.at_target)
FROM legacy_targets
WHERE c.id = legacy_targets.id AND legacy_targets.at_target IS NOT NULL;

CREATE OR REPLACE FUNCTION insert_profile_blueprint_revision(target UUID, revision INTEGER, payload JSONB)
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

    INSERT INTO profile_evidence_texts (id, profile_objective_id, kind, content, sort_order)
    SELECT gen_random_uuid(), po.id, span.kind, s.content, (s.pos - 1)::integer
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL (VALUES ('OBJECTIVE_DEPTH', obj->'depth_evidence_spans'), ('OBJECTIVE_JD', obj->'jd_evidence_spans'))
        AS span(kind, values_json)
    CROSS JOIN LATERAL jsonb_array_elements_text(NULLIF(span.values_json, 'null'::jsonb)) WITH ORDINALITY AS s(content, pos);

    INSERT INTO profile_criteria (
        id, profile_objective_id, sort_order, criterion_code, is_essential,
        below_target, at_target, above_target, expected_evidence_override
    )
    SELECT gen_random_uuid(), po.id, (c.pos - 1)::integer, crit->>'criterion_id',
        (crit->>'essential')::boolean, crit->>'below_target', scoring.at_target, crit->>'above_target',
        NULLIF(crit->>'expected_evidence', scoring.at_target)
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'criteria', 'null'::jsonb)) WITH ORDINALITY AS c(crit, pos)
    CROSS JOIN LATERAL (
        SELECT COALESCE(NULLIF(crit->>'at_target', ''), NULLIF(crit->>'expected_evidence', ''), crit->>'description') AS at_target
    ) scoring;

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
            'depth_basis', o.depth_basis,
            'depth_rationale', o.depth_rationale,
            'extension_depth', o.extension_depth,
            'estimated_seconds', o.estimated_seconds,
            'rubric_fingerprint', o.rubric_fingerprint,
            'criteria', CASE WHEN o.criteria_present THEN COALESCE((
                SELECT jsonb_agg(jsonb_build_object(
                    'criterion_id', c.criterion_code,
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

-- Legacy session snapshots still contain descriptions. Compare the grading fields.
CREATE OR REPLACE FUNCTION blueprint_scoring_definition(obj JSONB) RETURNS JSONB LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_array(obj->'objective_id', obj->'skill_id', obj->'requirement_id', obj->'target_depth',
        (SELECT jsonb_agg((c - 'description') || jsonb_build_object(
            'at_target', scoring.at_target,
            'expected_evidence', COALESCE(NULLIF(c->>'expected_evidence', ''), scoring.at_target)
        ) ORDER BY pos)
         FROM jsonb_array_elements(obj->'criteria') WITH ORDINALITY t(c, pos)
         CROSS JOIN LATERAL (
             SELECT COALESCE(NULLIF(c->>'at_target', ''), NULLIF(c->>'expected_evidence', ''), c->>'description') AS at_target
         ) scoring));
$$;

ALTER TABLE profile_criteria
    DROP COLUMN description_evidence_id,
    DROP COLUMN description;

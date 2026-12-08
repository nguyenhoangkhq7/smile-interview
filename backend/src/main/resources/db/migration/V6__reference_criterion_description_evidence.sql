ALTER TABLE profile_criteria
    ADD COLUMN description_evidence_id UUID,
    ADD CONSTRAINT fk_profile_criteria_description_evidence
        FOREIGN KEY (description_evidence_id) REFERENCES profile_evidence_texts(id)
        DEFERRABLE INITIALLY DEFERRED,
    ADD CONSTRAINT ck_profile_criteria_description_storage
        CHECK (description_evidence_id IS NULL OR description IS NULL);

CREATE INDEX idx_profile_criteria_description_evidence ON profile_criteria(description_evidence_id)
    WHERE description_evidence_id IS NOT NULL;

-- Reuse an exact depth span from the same objective, including in historical revisions.
WITH matches AS (
    SELECT DISTINCT ON (c.id) c.id AS criterion_id, s.id AS evidence_id
    FROM profile_criteria c
    JOIN profile_evidence_texts s ON s.profile_objective_id = c.profile_objective_id
        AND s.kind = 'OBJECTIVE_DEPTH' AND s.content COLLATE "C" = c.description
    ORDER BY c.id, s.sort_order, s.id
)
UPDATE profile_criteria c SET description = NULL, description_evidence_id = matches.evidence_id
FROM matches WHERE matches.criterion_id = c.id;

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
        id, profile_objective_id, sort_order, criterion_code, description, description_evidence_id, is_essential,
        below_target, at_target, above_target, expected_evidence_override
    )
    SELECT gen_random_uuid(), po.id, (c.pos - 1)::integer, crit->>'criterion_id',
        CASE WHEN evidence.id IS NULL THEN crit->>'description' END, evidence.id,
        (crit->>'essential')::boolean, crit->>'below_target', crit->>'at_target', crit->>'above_target',
        NULLIF(crit->>'expected_evidence', crit->>'at_target')
    FROM jsonb_array_elements(NULLIF(payload->'objectives', 'null'::jsonb)) WITH ORDINALITY AS o(obj, pos)
    JOIN profile_objectives po ON po.application_profile_id = target AND po.blueprint_revision = revision AND po.sort_order = (o.pos - 1)::integer
    CROSS JOIN LATERAL jsonb_array_elements(NULLIF(obj->'criteria', 'null'::jsonb)) WITH ORDINALITY AS c(crit, pos)
    LEFT JOIN LATERAL (
        SELECT s.id FROM profile_evidence_texts s
        WHERE s.profile_objective_id = po.id AND s.kind = 'OBJECTIVE_DEPTH'
            AND s.content COLLATE "C" = crit->>'description'
        ORDER BY s.sort_order, s.id LIMIT 1
    ) evidence ON TRUE;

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
                    'description', COALESCE(s.content, c.description),
                    'essential', c.is_essential,
                    'below_target', c.below_target,
                    'at_target', c.at_target,
                    'above_target', c.above_target,
                    'expected_evidence', COALESCE(c.expected_evidence_override, c.at_target)
                ) ORDER BY c.sort_order)
                FROM profile_criteria c
                LEFT JOIN profile_evidence_texts s ON s.id = c.description_evidence_id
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

-- In storage, an omitted expected_evidence means the exact same text as at_target.
CREATE FUNCTION rewrite_blueprint_evidence(blueprint jsonb, restore_expected_evidence boolean)
RETURNS jsonb
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$
    SELECT CASE
        WHEN jsonb_typeof(blueprint->'objectives') IS DISTINCT FROM 'array' THEN blueprint
        ELSE jsonb_set(blueprint, '{objectives}', COALESCE((
            SELECT jsonb_agg(
                CASE
                    WHEN jsonb_typeof(objective.value->'criteria') IS DISTINCT FROM 'array' THEN objective.value
                    ELSE jsonb_set(objective.value, '{criteria}', COALESCE((
                        SELECT jsonb_agg(
                            CASE
                                WHEN jsonb_typeof(criterion.value->'at_target') IS DISTINCT FROM 'string'
                                    THEN criterion.value
                                WHEN restore_expected_evidence AND NOT criterion.value ? 'expected_evidence'
                                    THEN jsonb_set(criterion.value, '{expected_evidence}', criterion.value->'at_target')
                                WHEN NOT restore_expected_evidence
                                    AND criterion.value->'expected_evidence' = criterion.value->'at_target'
                                    THEN criterion.value - 'expected_evidence'
                                ELSE criterion.value
                            END
                            ORDER BY criterion.position
                        )
                        FROM jsonb_array_elements(objective.value->'criteria')
                            WITH ORDINALITY AS criterion(value, position)
                    ), '[]'::jsonb))
                END
                ORDER BY objective.position
            )
            FROM jsonb_array_elements(blueprint->'objectives') WITH ORDINALITY AS objective(value, position)
        ), '[]'::jsonb))
    END;
$$;

UPDATE application_profiles
SET blueprint_json = rewrite_blueprint_evidence(blueprint_json, false)
WHERE blueprint_json @? '$.objectives[*].criteria[*] ? (
    @.at_target.type() == "string" && @.expected_evidence == @.at_target
)';

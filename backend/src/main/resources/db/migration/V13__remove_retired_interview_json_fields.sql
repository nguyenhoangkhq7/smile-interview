-- Remove only fields already skipped by the interview readers. Keep stored rubric fingerprints.
UPDATE profile_skills AS skill
SET details_json = jsonb_set(skill.details_json, '{job_tasks}', (
    SELECT jsonb_agg(
        CASE WHEN jsonb_typeof(task.value) = 'object' THEN task.value - 'description' ELSE task.value END
        ORDER BY task.position
    )
    FROM jsonb_array_elements(skill.details_json->'job_tasks') WITH ORDINALITY AS task(value, position)
))
WHERE jsonb_typeof(skill.details_json->'job_tasks') = 'array'
  AND skill.details_json @? '$.job_tasks[*] ? (@.type() == "object").description';

UPDATE application_profiles AS profile
SET blueprint_json = jsonb_set(profile.blueprint_json, '{objectives}', (
    SELECT jsonb_agg(
        CASE
            WHEN jsonb_typeof(objective.value) <> 'object' THEN objective.value
            WHEN jsonb_typeof(objective.value->'suitable_modes') = 'array' THEN
                jsonb_set(objective.value - retired.keys, '{suitable_modes}', COALESCE((
                    SELECT jsonb_agg(
                        CASE WHEN jsonb_typeof(mode.value) = 'object' THEN mode.value - 'rationale' ELSE mode.value END
                        ORDER BY mode.position
                    )
                    FROM jsonb_array_elements(objective.value->'suitable_modes')
                        WITH ORDINALITY AS mode(value, position)
                ), '[]'::jsonb))
            ELSE objective.value - retired.keys
        END
        ORDER BY objective.position
    )
    FROM jsonb_array_elements(profile.blueprint_json->'objectives') WITH ORDINALITY AS objective(value, position)
))
FROM (VALUES (ARRAY['required_proficiency', 'inferred', 'extension_criterion_ids', 'rubric_version'])) AS retired(keys)
WHERE jsonb_typeof(profile.blueprint_json->'objectives') = 'array'
  AND profile.blueprint_json @? '$.objectives[*] ? (@.type() == "object" && (
      exists(@.required_proficiency) || exists(@.inferred) || exists(@.extension_criterion_ids)
      || exists(@.rubric_version) || exists(@.suitable_modes[*] ? (@.type() == "object").rationale)
  ))';

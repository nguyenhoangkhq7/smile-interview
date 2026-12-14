-- Only update derived session scores. Historical interview evidence stays immutable.
WITH finished AS MATERIALIZED (
    SELECT id, read_relational_payload(public_payload_id) AS doc
    FROM interview_sessions
    WHERE public_payload_id IS NOT NULL AND weighted_readiness_percent IS NOT NULL
      AND session_purpose <> 'RECHECK'
), asked AS (
    SELECT id, o->>'assessment' AS assessment,
           CASE WHEN o->>'is_core' = 'true' OR
               (jsonb_typeof(o->'importance_weight') = 'number' AND (o->>'importance_weight')::numeric >= 0.7)
                THEN 2 ELSE 1 END AS weight,
           (jsonb_array_length(COALESCE(NULLIF(o->'weaknesses','null'), '[]')) > 0 OR
            EXISTS (SELECT FROM jsonb_array_elements(COALESCE(NULLIF(o->'evidence','null'),'[]')) ev
                    WHERE ev->>'performance' = 'BELOW' OR ev->>'observation' = 'CONTRADICTS')) AS risk
    FROM finished CROSS JOIN LATERAL jsonb_array_elements(
        CASE WHEN jsonb_typeof(doc#>'{report,objectives}')='array' THEN doc#>'{report,objectives}' ELSE '[]' END) o
    WHERE doc->>'is_finished'='true' AND doc#>>'{report,recheck_criterion}' IS NULL
      AND EXISTS (SELECT FROM jsonb_array_elements(doc->'turns') t
                  WHERE t->>'objective_id' = o->>'objective_id'
                     OR EXISTS (SELECT FROM jsonb_array_elements(COALESCE(NULLIF(o->'evidence','null'),'[]')) ev
                                WHERE ev->>'turn_id' = t->>'turn_id'))
), flags AS (
    SELECT *, assessment IN ('DEMONSTRATED_AT_TARGET','DEMONSTRATED_ABOVE_TARGET') AS met,
              assessment IN ('DEMONSTRATED_AT_TARGET','DEMONSTRATED_ABOVE_TARGET',
                             'DEMONSTRATED_BELOW_TARGET','NOT_DEMONSTRATED') AS concluded FROM asked
), scores AS (
    SELECT id, CASE WHEN round(100.0 * count(*) FILTER (WHERE concluded) / count(*)) >= 50
         THEN round(100.0 * coalesce(sum(weight) FILTER (WHERE met), 0) /
                     nullif(sum(weight) FILTER (WHERE concluded OR (assessment='INSUFFICIENT_EVIDENCE' AND risk)), 0))
         END AS score
    FROM flags GROUP BY id
)
UPDATE interview_sessions s SET weighted_readiness_percent = scores.score
FROM scores WHERE s.id = scores.id AND s.weighted_readiness_percent IS DISTINCT FROM scores.score;

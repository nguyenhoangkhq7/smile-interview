-- Restore derived columns from retained evidence. Candidate answers and AI snapshots stay unchanged.
ALTER TABLE interview_evidences DROP CONSTRAINT interview_evidences_observation_check;
ALTER TABLE interview_evidences ADD CHECK (observation IN ('SUPPORTS','CONTRADICTS','UNCLEAR','NO_EVIDENCE'));

WITH snapshots AS MATERIALIZED (
    SELECT s.id, read_interview_snapshot(s.id)::jsonb AS body FROM interview_sessions s
    WHERE EXISTS (SELECT 1 FROM interview_turns t WHERE t.session_id=s.id)
), feedback AS (
    SELECT s.id, t->>'turn_id' AS turn_id, coalesce(nullif(t#>>'{judgment,feedback}',''),nullif(t->>'feedback','')) AS value
    FROM snapshots s CROSS JOIN LATERAL jsonb_array_elements(s.body->'turns') t
), observations AS (
    SELECT s.id, e->>'turn_id' AS turn_id, e->>'criterion_id' AS criterion
    FROM snapshots s CROSS JOIN LATERAL jsonb_each(s.body->'objectives') o
    CROSS JOIN LATERAL jsonb_array_elements(o.value->'evidence_history') e
    WHERE e->>'observation'='UNCLEAR'
), restored AS (
    UPDATE interview_turns t SET feedback_text=f.value FROM feedback f
    WHERE t.session_id=f.id AND t.external_turn_id=f.turn_id AND t.feedback_text IS NULL AND f.value IS NOT NULL
)
UPDATE interview_evidences e SET observation='UNCLEAR'
FROM interview_turns t JOIN observations o ON o.id=t.session_id AND o.turn_id=t.external_turn_id
WHERE e.turn_id=t.id AND e.criterion_code=o.criterion AND e.observation='NO_EVIDENCE';

WITH reports AS MATERIALIZED (
    SELECT id,read_relational_payload(public_payload_id) AS body FROM interview_sessions
    WHERE weighted_readiness_percent IS NOT NULL AND public_payload_id IS NOT NULL
), scores AS (
    SELECT r.id,round(100.0 * sum(w) FILTER (WHERE passed) / nullif(sum(w),0)) AS percent, count(w) AS measured
    FROM reports r LEFT JOIN LATERAL (
        SELECT CASE WHEN (o->>'is_core')::boolean IS TRUE OR (o->>'importance_weight')::numeric>=0.7 THEN 2 ELSE 1 END AS w,
               o->>'assessment' IN ('DEMONSTRATED_AT_TARGET','DEMONSTRATED_ABOVE_TARGET') AS passed
        FROM jsonb_array_elements(r.body#>'{report,objectives}') o
        WHERE o->>'assessment' IN ('DEMONSTRATED_AT_TARGET','DEMONSTRATED_ABOVE_TARGET','DEMONSTRATED_BELOW_TARGET','NOT_DEMONSTRATED')
        AND EXISTS (SELECT 1 FROM jsonb_array_elements(r.body->'turns') t WHERE t->>'objective_id'=o->>'objective_id'
            OR EXISTS (SELECT 1 FROM jsonb_array_elements(o->'evidence') e WHERE e->>'turn_id'=t->>'turn_id'))
    ) m ON true
    WHERE r.body->>'is_finished'='true' AND jsonb_typeof(r.body#>'{report,objectives}')='array'
    GROUP BY r.id
)
UPDATE interview_sessions s SET weighted_readiness_percent=CASE WHEN scores.measured>0 THEN coalesce(scores.percent,0) END
FROM scores WHERE s.id=scores.id;

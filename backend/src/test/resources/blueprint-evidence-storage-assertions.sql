DO $$
DECLARE
    stored jsonb;
    restored jsonb;
BEGIN
    SELECT blueprint_json INTO STRICT stored
    FROM application_profiles WHERE id = 'a0000000-0000-0000-0000-000000000004';
    restored := rewrite_blueprint_evidence(stored, true);

    IF (stored #> '{objectives,0,criteria,0}') ? 'expected_evidence'
        OR (stored #>> '{objectives,0,criteria,0,at_target}') IS DISTINCT FROM 'Identify cause'
        OR (restored #>> '{objectives,0,criteria,0,expected_evidence}') IS DISTINCT FROM 'Identify cause'
        OR (stored #>> '{objectives,0,criteria,1,expected_evidence}') IS DISTINCT FROM 'Review retry logs'
        OR (restored #>> '{objectives,0,rubric_fingerprint}') IS DISTINCT FROM 'keep-me'
        OR rewrite_blueprint_evidence(restored, false) IS DISTINCT FROM stored THEN
        RAISE EXCEPTION 'Blueprint storage must round-trip the rubric and remove only equal evidence fields';
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'profile_criteria'::regclass AND attname = 'at_target_anchor' AND NOT attisdropped
    ) OR NOT EXISTS (
        SELECT 1 FROM profile_criteria
        WHERE id = 'a0000000-0000-0000-0000-000000000009' AND criterion_code = 'first:c1'
    ) THEN
        RAISE EXCEPTION 'Dropping the duplicate anchor must preserve the relational criterion';
    END IF;
END $$;

-- Analysis jobs, notifications, audit, and relational payloads

CREATE FUNCTION skill_gap_step_phase(current_step TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT CASE
        WHEN current_step IN ('VALIDATE_INPUT', 'EXTRACT_SKILLS', 'EXTRACTION_READY', 'RETRIEVE_SKILLS',
            'WEIGHT_REQUIREMENTS', 'BUILD_GRAPH', 'SCORE_MATCH', 'ASSEMBLE_MATCH') THEN 'MATCHING'
        WHEN current_step IN ('PREPARE_EVIDENCE', 'ESTIMATE_PROFICIENCY', 'DETECT_GAPS') THEN 'SKILL_GAPS'
    END;
$$;

CREATE TABLE skill_gap_jobs (
    id UUID PRIMARY KEY,
    application_profile_id UUID NOT NULL REFERENCES application_profiles(id) ON DELETE CASCADE,
    input_key VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED')),
    step VARCHAR(64),
    phase_override VARCHAR(32) CHECK (phase_override IN ('MATCHING', 'SKILL_GAPS', 'UNSPECIFIED')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claim_token UUID,
    priority_at TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    claimed_at TIMESTAMPTZ,
    lease_until TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    failure_code VARCHAR(32),
    skill_count INTEGER CHECK (skill_count IS NULL OR skill_count >= 0),
    matching_score NUMERIC(5,4) CHECK (matching_score IS NULL OR matching_score BETWEEN 0 AND 1),
    degraded BOOLEAN,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    force_refresh BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT ck_skill_gap_jobs_phase_override CHECK (
        phase_override IS NULL OR phase_override IS DISTINCT FROM skill_gap_step_phase(step)
    )
);

CREATE UNIQUE INDEX skill_gap_active_input
    ON skill_gap_jobs(application_profile_id, input_key) WHERE status IN ('PENDING', 'RUNNING');
CREATE INDEX skill_gap_jobs_ready ON skill_gap_jobs(available_at) WHERE status = 'PENDING';
CREATE INDEX skill_gap_jobs_expired ON skill_gap_jobs(lease_until) WHERE status = 'RUNNING';
CREATE INDEX idx_skill_gap_job_history
    ON skill_gap_jobs(application_profile_id, input_key, created_at DESC, id DESC);
CREATE INDEX idx_skill_gap_jobs_profile_latest
    ON skill_gap_jobs(application_profile_id, created_at DESC, id DESC);
CREATE INDEX idx_skill_gap_job_priority
    ON skill_gap_jobs(priority_at) WHERE status = 'PENDING' AND priority_at IS NOT NULL;
CREATE INDEX idx_skill_gap_jobs_created_at ON skill_gap_jobs(created_at);

CREATE TABLE analysis_push_subscriptions (
    id UUID PRIMARY KEY,
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    endpoint VARCHAR(2048) NOT NULL UNIQUE,
    p256dh TEXT NOT NULL,
    auth_key TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX analysis_push_owner ON analysis_push_subscriptions(owner_id);

CREATE TABLE analysis_push_deliveries (
    job_id UUID NOT NULL REFERENCES skill_gap_jobs(id) ON DELETE CASCADE,
    subscription_id UUID NOT NULL REFERENCES analysis_push_subscriptions(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    available_at TIMESTAMPTZ DEFAULT clock_timestamp(),
    PRIMARY KEY (job_id, subscription_id)
);

CREATE INDEX analysis_push_due ON analysis_push_deliveries(available_at) WHERE available_at IS NOT NULL;

CREATE TABLE ai_runtime_configuration (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    revision BIGINT NOT NULL DEFAULT 0,
    credentials TEXT,
    updated_at TIMESTAMPTZ,
    updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
    has_overrides BOOLEAN NOT NULL DEFAULT FALSE,
    interview_model TEXT,
    fast_model TEXT,
    matching_model TEXT,
    verifier_model TEXT,
    skill_gap_model TEXT,
    embedding_model TEXT,
    embedding_revision TEXT,
    stt_model TEXT,
    tts_model TEXT,
    tts_voice TEXT,
    tts_format TEXT,
    tts_sample_rate INTEGER,
    simli_face_id TEXT,
    core_importance NUMERIC CHECK (core_importance BETWEEN 0 AND 1),
    fallback_depth INTEGER CHECK (fallback_depth BETWEEN 1 AND 4),
    reserve_followup_fraction NUMERIC CHECK (reserve_followup_fraction BETWEEN 0 AND 0.8),
    min_failure_contexts INTEGER CHECK (min_failure_contexts BETWEEN 2 AND 5),
    allow_extension_probes BOOLEAN,
    max_questions INTEGER CHECK (max_questions BETWEEN 1 AND 40),
    duration_seconds INTEGER CHECK (duration_seconds BETWEEN 60 AND 7200),
    max_questions_per_objective INTEGER,
    voice_enabled BOOLEAN,
    simli_avatar_enabled BOOLEAN,
    daily_quota INTEGER CHECK (daily_quota BETWEEN 0 AND 1000),
    CONSTRAINT ck_ai_runtime_max_per_obj CHECK (max_questions_per_objective BETWEEN 1 AND max_questions),
    CONSTRAINT ck_ai_runtime_has_overrides CHECK (
        has_overrides OR num_nonnulls(
            interview_model, fast_model, matching_model, verifier_model,
            skill_gap_model, embedding_model, embedding_revision, stt_model,
            tts_model, tts_voice, tts_format, tts_sample_rate,
            simli_face_id, core_importance, fallback_depth, reserve_followup_fraction,
            min_failure_contexts, allow_extension_probes, max_questions, duration_seconds,
            max_questions_per_objective, voice_enabled, simli_avatar_enabled, daily_quota
        ) = 0
    )
);

CREATE FUNCTION read_ai_runtime_overrides(target SMALLINT)
RETURNS JSONB LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'models', jsonb_build_object(
            'interviewModel', interview_model,
            'fastModel', fast_model,
            'matchingModel', matching_model,
            'verifierModel', verifier_model,
            'skillGapModel', skill_gap_model,
            'embeddingModel', embedding_model,
            'embeddingRevision', embedding_revision,
            'sttModel', stt_model,
            'ttsModel', tts_model,
            'ttsVoice', tts_voice,
            'ttsFormat', tts_format,
            'ttsSampleRate', tts_sample_rate,
            'simliFaceId', simli_face_id
        ),
        'policy', jsonb_build_object(
            'coreImportance', core_importance,
            'fallbackDepth', fallback_depth,
            'reserveFollowupFraction', reserve_followup_fraction,
            'minFailureContexts', min_failure_contexts,
            'allowExtensionProbes', allow_extension_probes,
            'maxQuestions', max_questions,
            'durationSeconds', duration_seconds,
            'maxQuestionsPerObjective', max_questions_per_objective,
            'voiceEnabled', voice_enabled,
            'simliAvatarEnabled', simli_avatar_enabled,
            'dailyQuota', daily_quota
        )
    )
    FROM ai_runtime_configuration WHERE id = target AND has_overrides;
$$;

CREATE FUNCTION store_ai_runtime_overrides(target SMALLINT, payload JSONB)
RETURNS VOID LANGUAGE sql AS $$
    UPDATE ai_runtime_configuration
    SET has_overrides = payload IS NOT NULL,
        interview_model = (payload #>> '{models,interviewModel}'),
        fast_model = (payload #>> '{models,fastModel}'),
        matching_model = (payload #>> '{models,matchingModel}'),
        verifier_model = (payload #>> '{models,verifierModel}'),
        skill_gap_model = (payload #>> '{models,skillGapModel}'),
        embedding_model = (payload #>> '{models,embeddingModel}'),
        embedding_revision = (payload #>> '{models,embeddingRevision}'),
        stt_model = (payload #>> '{models,sttModel}'),
        tts_model = (payload #>> '{models,ttsModel}'),
        tts_voice = (payload #>> '{models,ttsVoice}'),
        tts_format = (payload #>> '{models,ttsFormat}'),
        tts_sample_rate = (payload #>> '{models,ttsSampleRate}')::integer,
        simli_face_id = (payload #>> '{models,simliFaceId}'),
        core_importance = (payload #>> '{policy,coreImportance}')::numeric,
        fallback_depth = (payload #>> '{policy,fallbackDepth}')::integer,
        reserve_followup_fraction = (payload #>> '{policy,reserveFollowupFraction}')::numeric,
        min_failure_contexts = (payload #>> '{policy,minFailureContexts}')::integer,
        allow_extension_probes = (payload #>> '{policy,allowExtensionProbes}')::boolean,
        max_questions = (payload #>> '{policy,maxQuestions}')::integer,
        duration_seconds = (payload #>> '{policy,durationSeconds}')::integer,
        max_questions_per_objective = (payload #>> '{policy,maxQuestionsPerObjective}')::integer,
        voice_enabled = (payload #>> '{policy,voiceEnabled}')::boolean,
        simli_avatar_enabled = (payload #>> '{policy,simliAvatarEnabled}')::boolean,
        daily_quota = (payload #>> '{policy,dailyQuota}')::integer
    WHERE id = target;
$$;

CREATE TABLE admin_audit_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    actor_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_name TEXT NOT NULL,
    peer_address VARCHAR(64),
    action VARCHAR(48) NOT NULL,
    legacy_target_type VARCHAR(32),
    target_code VARCHAR(140) NOT NULL,
    summary TEXT NOT NULL
);

CREATE INDEX idx_admin_audit_recent ON admin_audit_log(occurred_at DESC, id DESC);
CREATE INDEX idx_admin_audit_actor ON admin_audit_log(actor_id, occurred_at DESC, id DESC);
CREATE INDEX idx_admin_audit_action ON admin_audit_log(action, occurred_at DESC, id DESC);

CREATE TABLE admin_audit_changes (
    audit_id BIGINT NOT NULL REFERENCES admin_audit_log(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position > 0),
    field_name TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    PRIMARY KEY (audit_id, position)
);

-- Relational payload tree (0 JSON/JSONB columns in storage tables).
CREATE TABLE relational_payloads (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_session_id UUID UNIQUE REFERENCES interview_sessions(id) ON DELETE CASCADE,
    public_session_id UUID REFERENCES interview_sessions(id) ON DELETE CASCADE,
    audit_id BIGINT UNIQUE REFERENCES admin_audit_log(id) ON DELETE CASCADE,
    analysis_job_id UUID REFERENCES skill_gap_jobs(id) ON DELETE CASCADE,
    analysis_kind TEXT CHECK (analysis_kind IN ('EXTRACTION', 'RESULT')),
    public_fingerprint BYTEA,
    CONSTRAINT ck_relational_payloads_owner CHECK (
        num_nonnulls(snapshot_session_id, public_session_id, audit_id, analysis_job_id) = 1
    ),
    CONSTRAINT ck_relational_payloads_analysis_kind CHECK ((analysis_job_id IS NULL) = (analysis_kind IS NULL)),
    CONSTRAINT ck_relational_payloads_fingerprint CHECK (
        (public_session_id IS NULL AND public_fingerprint IS NULL)
        OR (public_session_id IS NOT NULL AND public_fingerprint IS NOT NULL AND octet_length(public_fingerprint) = 32)
    ),
    UNIQUE (public_session_id, id),
    UNIQUE (public_session_id, public_fingerprint),
    UNIQUE (analysis_job_id, analysis_kind)
);

CREATE TABLE relational_payload_nodes (
    payload_id BIGINT NOT NULL REFERENCES relational_payloads(id) ON DELETE CASCADE,
    node_no INTEGER NOT NULL CHECK (node_no > 0),
    parent_no INTEGER,
    member_name TEXT,
    item_index INTEGER CHECK (item_index >= 0),
    value_kind TEXT NOT NULL CHECK (value_kind IN ('object', 'array', 'null', 'string', 'number', 'boolean')),
    text_value TEXT,
    number_value NUMERIC,
    boolean_value BOOLEAN,
    PRIMARY KEY (payload_id, node_no),
    FOREIGN KEY (payload_id, parent_no) REFERENCES relational_payload_nodes(payload_id, node_no),
    CONSTRAINT ck_payload_node_position CHECK (
        (node_no = 1 AND parent_no IS NULL AND num_nonnulls(member_name, item_index) = 0)
        OR (node_no > 1 AND parent_no IS NOT NULL AND parent_no < node_no AND num_nonnulls(member_name, item_index) = 1)
    ),
    CONSTRAINT ck_payload_node_string CHECK ((value_kind = 'string') = (text_value IS NOT NULL)),
    CONSTRAINT ck_payload_node_number CHECK ((value_kind = 'number') = (number_value IS NOT NULL)),
    CONSTRAINT ck_payload_node_boolean CHECK ((value_kind = 'boolean') = (boolean_value IS NOT NULL))
);

CREATE FUNCTION relational_member_fingerprint(member_name TEXT)
RETURNS BYTEA LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT sha256(convert_to(member_name, 'UTF8'));
$$;

CREATE UNIQUE INDEX uq_payload_object_member
    ON relational_payload_nodes(payload_id, parent_no, relational_member_fingerprint(member_name))
    WHERE member_name IS NOT NULL;
CREATE UNIQUE INDEX uq_payload_array_item
    ON relational_payload_nodes(payload_id, parent_no, item_index)
    WHERE item_index IS NOT NULL;
CREATE INDEX idx_payload_children ON relational_payload_nodes(payload_id, parent_no, node_no);

ALTER TABLE interview_sessions
    ADD CONSTRAINT fk_session_public_payload
        FOREIGN KEY (id, public_payload_id) REFERENCES relational_payloads(public_session_id, id);
ALTER TABLE interview_commands
    ADD CONSTRAINT fk_command_public_payload
        FOREIGN KEY (session_id, response_payload_id) REFERENCES relational_payloads(public_session_id, id);

CREATE FUNCTION store_relational_payload_nodes(target BIGINT, payload JSONB)
RETURNS VOID LANGUAGE sql AS $$
    WITH RECURSIVE expanded(path, member_name, item_index, item) AS (
        SELECT ARRAY[]::integer[], NULL::text, NULL::integer, payload
        UNION ALL
        SELECT array_append(parent.path, child.position::integer), child.member_name, child.item_index, child.item
        FROM expanded parent
        CROSS JOIN LATERAL (
            SELECT k.key, NULL::integer, k.position, k.value
            FROM jsonb_each(CASE WHEN jsonb_typeof(parent.item) = 'object' THEN parent.item END)
                WITH ORDINALITY AS k(key, value, position)
            UNION ALL
            SELECT NULL::text, (a.position - 1)::integer, a.position, a.value
            FROM jsonb_array_elements(CASE WHEN jsonb_typeof(parent.item) = 'array' THEN parent.item END)
                WITH ORDINALITY AS a(value, position)
        ) AS child(member_name, item_index, position, item)
    ), numbered AS MATERIALIZED (
        SELECT *, row_number() OVER (ORDER BY path)::integer AS node_no FROM expanded
    )
    INSERT INTO relational_payload_nodes (
        payload_id, node_no, parent_no, member_name, item_index,
        value_kind, text_value, number_value, boolean_value
    )
    SELECT target, n.node_no, p.node_no, n.member_name, n.item_index, jsonb_typeof(n.item),
        CASE WHEN jsonb_typeof(n.item) = 'string' THEN n.item #>> '{}' END,
        CASE WHEN jsonb_typeof(n.item) = 'number' THEN n.item::numeric END,
        CASE WHEN jsonb_typeof(n.item) = 'boolean' THEN n.item::boolean END
    FROM numbered n
    LEFT JOIN numbered p ON n.node_no > 1 AND p.path = n.path[1:cardinality(n.path) - 1];
$$;

CREATE FUNCTION read_relational_payload(target BIGINT, root INTEGER DEFAULT 1)
RETURNS JSONB LANGUAGE sql STABLE STRICT AS $$
    WITH RECURSIVE tree AS (
        SELECT n.*, ARRAY[]::bigint[] AS path, false AS is_child
        FROM relational_payload_nodes n WHERE n.payload_id = target AND n.node_no = root
        UNION ALL
        SELECT n.*, array_append(p.path, COALESCE(n.item_index, n.node_no)::bigint), true
        FROM tree p
        JOIN relational_payload_nodes n ON n.payload_id = target AND n.parent_no = p.node_no
    ), ordered AS (
        SELECT *, row_number() OVER (PARTITION BY parent_no ORDER BY path) AS sibling_no FROM tree
    ), tokens AS (
        SELECT path,
            (CASE WHEN is_child AND sibling_no > 1 THEN ',' ELSE '' END)
            || (CASE WHEN is_child AND member_name IS NOT NULL THEN to_jsonb(member_name)::text || ':' ELSE '' END)
            || CASE value_kind
                WHEN 'object' THEN '{' WHEN 'array' THEN '[' WHEN 'null' THEN 'null'
                WHEN 'string' THEN to_jsonb(text_value)::text WHEN 'number' THEN number_value::text
                WHEN 'boolean' THEN boolean_value::text END AS token
        FROM ordered
        UNION ALL
        SELECT array_append(path, 2147483648::bigint), CASE value_kind WHEN 'object' THEN '}' ELSE ']' END
        FROM ordered WHERE value_kind IN ('object', 'array')
    )
    SELECT string_agg(token, '' ORDER BY path)::jsonb FROM tokens;
$$;

CREATE FUNCTION find_relational_payload_member(target BIGINT, member_path TEXT[])
RETURNS INTEGER LANGUAGE sql STABLE STRICT AS $$
    WITH RECURSIVE members(node_no, depth) AS (
        SELECT 1, 0
        UNION ALL
        SELECT n.node_no, m.depth + 1
        FROM members m JOIN relational_payload_nodes n
            ON n.payload_id = target AND n.parent_no = m.node_no
            AND relational_member_fingerprint(n.member_name) = relational_member_fingerprint(member_path[m.depth + 1])
            AND n.member_name = member_path[m.depth + 1]
        WHERE m.depth < cardinality(member_path)
    )
    SELECT node_no FROM members WHERE depth = cardinality(member_path);
$$;

CREATE FUNCTION read_relational_member_text(target BIGINT, member_path TEXT[])
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(target, find_relational_payload_member(target, member_path)) #>> '{}';
$$;

CREATE FUNCTION read_interview_snapshot(target UUID)
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(id)::text FROM relational_payloads WHERE snapshot_session_id = target;
$$;

CREATE FUNCTION read_interview_snapshot_member(target UUID, member_path TEXT[])
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(id, find_relational_payload_member(id, member_path))::text
    FROM relational_payloads WHERE snapshot_session_id = target;
$$;

CREATE FUNCTION store_interview_public_payload(target UUID, payload JSONB)
RETURNS BIGINT LANGUAGE plpgsql AS $$
DECLARE
    stored BIGINT;
    fingerprint BYTEA := sha256(convert_to(payload::text, 'UTF8'));
BEGIN
    INSERT INTO relational_payloads (public_session_id, public_fingerprint) VALUES (target, fingerprint)
    ON CONFLICT (public_session_id, public_fingerprint) DO NOTHING RETURNING id INTO stored;
    IF FOUND THEN
        PERFORM store_relational_payload_nodes(stored, payload);
    ELSE
        SELECT id INTO STRICT stored FROM relational_payloads
        WHERE public_session_id = target AND public_fingerprint = fingerprint;
        IF read_relational_payload(stored) IS DISTINCT FROM payload THEN
            RAISE EXCEPTION 'Public payload fingerprint collision for session %', target;
        END IF;
    END IF;
    RETURN stored;
END;
$$;

CREATE FUNCTION store_interview_payloads(target UUID, snapshot JSONB, visible JSONB)
RETURNS BIGINT LANGUAGE plpgsql AS $$
DECLARE
    private_id BIGINT;
    public_id BIGINT;
    previous_id BIGINT;
BEGIN
    IF jsonb_typeof(snapshot) <> 'object' OR jsonb_typeof(visible) <> 'object' THEN
        RAISE EXCEPTION 'Interview state must be a JSON object' USING ERRCODE = 'check_violation';
    END IF;
    SELECT public_payload_id INTO STRICT previous_id FROM interview_sessions WHERE id = target FOR UPDATE;
    IF snapshot IS NOT NULL THEN
        DELETE FROM relational_payloads WHERE snapshot_session_id = target;
        INSERT INTO relational_payloads (snapshot_session_id) VALUES (target) RETURNING id INTO private_id;
        PERFORM store_relational_payload_nodes(private_id, snapshot);
    END IF;
    IF visible IS NULL THEN
        RETURN previous_id;
    END IF;

    public_id := store_interview_public_payload(target, visible);
    UPDATE interview_sessions SET public_payload_id = public_id WHERE id = target;
    IF previous_id IS DISTINCT FROM public_id THEN
        DELETE FROM relational_payloads p WHERE p.id = previous_id AND NOT EXISTS (
            SELECT 1 FROM interview_commands c WHERE c.session_id = target AND c.response_payload_id = p.id
        );
    END IF;
    RETURN public_id;
END;
$$;

CREATE FUNCTION store_audit_detail_payload(target BIGINT, payload JSONB)
RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE
    stored BIGINT;
BEGIN
    IF jsonb_typeof(payload) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'Audit details must be a JSON object' USING ERRCODE = 'check_violation';
    END IF;
    IF payload = '{}'::jsonb THEN
        RETURN;
    END IF;
    INSERT INTO relational_payloads (audit_id) VALUES (target) RETURNING id INTO stored;
    PERFORM store_relational_payload_nodes(stored, payload);
END;
$$;

CREATE FUNCTION read_audit_detail_payload(target BIGINT)
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT COALESCE((SELECT read_relational_payload(id)::text FROM relational_payloads WHERE audit_id = target), '{}');
$$;

CREATE FUNCTION read_audit_detail_member_text(target BIGINT, member_path TEXT[])
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_member_text(id, member_path) FROM relational_payloads WHERE audit_id = target;
$$;

CREATE FUNCTION store_skill_gap_payload(target UUID, kind TEXT, payload JSONB)
RETURNS VOID LANGUAGE plpgsql STRICT AS $$
DECLARE
    stored BIGINT;
BEGIN
    IF jsonb_typeof(payload) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'Analysis payload must be a JSON object' USING ERRCODE = 'check_violation';
    END IF;
    DELETE FROM relational_payloads WHERE analysis_job_id = target AND analysis_kind = kind;
    INSERT INTO relational_payloads (analysis_job_id, analysis_kind) VALUES (target, kind) RETURNING id INTO stored;
    PERFORM store_relational_payload_nodes(stored, payload);
END;
$$;

CREATE FUNCTION read_skill_gap_payload(target UUID, kind TEXT)
RETURNS TEXT LANGUAGE sql STABLE STRICT AS $$
    SELECT read_relational_payload(id)::text
    FROM relational_payloads WHERE analysis_job_id = target AND analysis_kind = kind;
$$;

CREATE FUNCTION validate_relational_payload_edges()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM inserted_nodes GROUP BY payload_id HAVING min(node_no) <> 1
    ) THEN
        RAISE EXCEPTION 'Payload nodes must be inserted together with their root'
            USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (
        SELECT 1 FROM inserted_nodes child
        JOIN relational_payload_nodes parent
            ON (parent.payload_id, parent.node_no) = (child.payload_id, child.parent_no)
        WHERE parent.value_kind <> CASE WHEN child.member_name IS NOT NULL THEN 'object' ELSE 'array' END
    ) OR EXISTS (
        SELECT 1 FROM inserted_nodes WHERE item_index IS NOT NULL GROUP BY payload_id, parent_no
        HAVING min(item_index) <> 0 OR max(item_index)::bigint <> count(*) - 1
    ) THEN
        RAISE EXCEPTION 'Payload children must match their container and array positions must be contiguous'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION require_payload_root()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    stored_fingerprint BYTEA;
BEGIN
    SELECT public_fingerprint INTO stored_fingerprint FROM relational_payloads WHERE id = NEW.id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM relational_payload_nodes WHERE payload_id = NEW.id AND node_no = 1)
        OR (stored_fingerprint IS NOT NULL AND stored_fingerprint IS DISTINCT FROM
            sha256(convert_to(read_relational_payload(NEW.id)::text, 'UTF8'))) THEN
        RAISE EXCEPTION 'Payload root or fingerprint is invalid'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION reject_payload_header_update()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Stored payload ownership and fingerprint are immutable'
        USING ERRCODE = 'check_violation';
END;
$$;

CREATE FUNCTION reject_payload_node_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' OR EXISTS (SELECT 1 FROM relational_payloads WHERE id = OLD.payload_id) THEN
        RAISE EXCEPTION 'Stored payload nodes are immutable'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN OLD;
END;
$$;

CREATE TRIGGER validate_relational_payload_edges
    AFTER INSERT ON relational_payload_nodes REFERENCING NEW TABLE AS inserted_nodes
    FOR EACH STATEMENT EXECUTE FUNCTION validate_relational_payload_edges();
CREATE CONSTRAINT TRIGGER require_payload_root_on_create
    AFTER INSERT ON relational_payloads DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION require_payload_root();
CREATE TRIGGER reject_payload_header_update
    BEFORE UPDATE ON relational_payloads
    FOR EACH ROW EXECUTE FUNCTION reject_payload_header_update();
CREATE TRIGGER reject_payload_node_change
    BEFORE UPDATE OR DELETE ON relational_payload_nodes
    FOR EACH ROW EXECUTE FUNCTION reject_payload_node_change();

INSERT INTO ai_runtime_configuration (id) VALUES (1);

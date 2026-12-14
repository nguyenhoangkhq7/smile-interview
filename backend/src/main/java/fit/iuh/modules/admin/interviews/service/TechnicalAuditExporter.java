package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.common.CsvCell;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle.*;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;

import java.io.BufferedWriter;
import java.io.IOException;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.stream.Collectors;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/**
 * Exports machine-readable offline evaluation datasets in strict snake_case with zero HR formatting leakage:
 * - TECHNICAL_BUNDLE: ZIP containing manifest.json (with filters & schema_guide) + 8 normalized CSVs + full documents/
 * - TECHNICAL_JSONL: 1 clean nested snake_case JSON object per line (zero duplicate CV/JD or HR-only fields)
 * - TURNS / ANALYSIS: Clean standalone CSVs using JSON arrays instead of fragile pipe-delimited strings
 */
final class TechnicalAuditExporter {
    private static final String LINE_END = "\r\n";
    private static final int EXCEL_SAFE_DOC_LIMIT = 30_000;
    private static final DateTimeFormatter ISO_VN = DateTimeFormatter.ISO_OFFSET_DATE_TIME;

    private final ObjectMapper json;

    TechnicalAuditExporter(ObjectMapper json) {
        this.json = json;
    }

    void writeBundleZip(InterviewAuditBundle bundle, OutputStream out) throws IOException {
        boolean excelSafe = bundle.request().excelSafe();
        boolean audit = bundle.request().includeAuditColumns();
        try (var zip = new ZipOutputStream(out, StandardCharsets.UTF_8)) {
            writeZipText(zip, "manifest.json", buildManifestJson(bundle));
            writeZipText(zip, "01_profiles_documents.csv", renderProfilesCsv(bundle, excelSafe));
            writeZipText(zip, "02_analysis_skills.csv", renderSkillsNormalizedCsv(bundle, excelSafe, audit));
            writeZipText(zip, "03_analysis_tasks.csv", renderTasksCsv(bundle, excelSafe));
            writeZipText(zip, "04_analysis_eligibility.csv", renderEligibilityCsv(bundle, excelSafe));
            writeZipText(zip, "05_sessions_summary.csv", renderSessionsCsv(bundle, excelSafe));
            writeZipText(zip, "06_rubric_criteria.csv", renderRubricCsv(bundle, excelSafe));
            writeZipText(zip, "07_interview_turns.csv", renderTurnsNormalizedCsv(bundle, excelSafe, audit));
            writeZipText(zip, "08_turn_evidences.csv", renderEvidencesCsv(bundle, excelSafe));

            if (bundle.request().includeDocuments()) {
                for (var p : bundle.profiles()) {
                    if (p.cvText() != null && !p.cvText().isBlank()) writeZipText(zip, p.cvDocRef(), p.cvText());
                    if (p.jdText() != null && !p.jdText().isBlank()) writeZipText(zip, p.jdDocRef(), p.jdText());
                }
            }
            zip.finish();
        }
    }

    void writeJsonl(InterviewAuditBundle bundle, OutputStream out) throws IOException {
        boolean includeDocs = bundle.request().includeDocuments();
        var writer = new BufferedWriter(new OutputStreamWriter(out, StandardCharsets.UTF_8));
        var runtimeModels = runtimeModelsToMap(bundle.runtimeModels());

        var profilesById = new LinkedHashMap<UUID, ProfileItem>();
        for (var p : bundle.profiles()) profilesById.put(p.profileId(), p);
        var skillsByProfile = bundle.skills().stream()
                .collect(Collectors.groupingBy(SkillItem::profileId, LinkedHashMap::new, Collectors.toList()));
        var tasksByProfileAndSkill = groupTasksByProfileAndSkill(bundle.tasks());
        var eligByProfile = bundle.eligibilities().stream()
                .collect(Collectors.groupingBy(EligibilityItem::profileId, LinkedHashMap::new, Collectors.toList()));

        if (bundle.request().scope() == InterviewAuditRequest.Scope.PROFILES && bundle.sessions().isEmpty()) {
            for (var p : bundle.profiles()) {
                writeProfileJsonlRecord(writer, runtimeModels, p, skillsByProfile, tasksByProfileAndSkill, eligByProfile, includeDocs);
            }
        } else {
            var rubricBySession = bundle.rubricCriteria().stream()
                    .collect(Collectors.groupingBy(RubricCriterionItem::sessionId, LinkedHashMap::new, Collectors.toList()));
            var turnsBySession = bundle.turns().stream()
                    .collect(Collectors.groupingBy(TurnItem::sessionId, LinkedHashMap::new, Collectors.toList()));
            var coveredProfiles = new HashSet<UUID>();

            for (var s : bundle.sessions()) {
                var record = new LinkedHashMap<String, Object>();
                record.put("schema_version", "2.0");
                record.put("record_type", "INTERVIEW_SESSION");
                record.put("runtime_models", runtimeModels);
                record.put("session", sessionToMap(s));
                if (s.profileId() != null) {
                    coveredProfiles.add(s.profileId());
                    ProfileItem p = profilesById.get(s.profileId());
                    record.put("profile", p == null ? null : profileToMap(p, includeDocs));
                    record.put("skills", skillsToMaps(s.profileId(), skillsByProfile, tasksByProfileAndSkill));
                    record.put("eligibilities", eligToMaps(eligByProfile.getOrDefault(s.profileId(), List.of())));
                }
                record.put("rubric_criteria", rubricBySession.getOrDefault(s.sessionId(), List.of()).stream()
                        .map(TechnicalAuditExporter::rubricToMap).toList());
                record.put("turns", turnsBySession.getOrDefault(s.sessionId(), List.of()).stream()
                        .map(this::turnToMap).toList());
                writer.write(json.writeValueAsString(record));
                writer.write('\n');
            }

            if (bundle.request().scope() == InterviewAuditRequest.Scope.PROFILES) {
                for (var p : bundle.profiles()) {
                    if (coveredProfiles.contains(p.profileId())) continue;
                    writeProfileJsonlRecord(writer, runtimeModels, p, skillsByProfile, tasksByProfileAndSkill, eligByProfile, includeDocs);
                }
            }
        }
        writer.flush();
    }

    /** Standalone TURNS CSV: unified snake_case schema aligned with Bundle tables, JSON arrays for rubric & evidences. */
    void writeStandaloneTurnsCsv(InterviewAuditBundle bundle, OutputStream out) throws IOException {
        boolean excelSafe = bundle.request().excelSafe();
        boolean audit = bundle.request().includeAuditColumns();
        var rubricBySessionObj = groupRubricBySessionAndObjective(bundle.rubricCriteria());

        var writer = new BufferedWriter(new OutputStreamWriter(out, StandardCharsets.UTF_8));
        if (excelSafe) writer.write('\uFEFF');
        writer.write("session_code,profile_code,session_id,profile_id,attempt_number,candidate_ref,role_title,"
                + "session_purpose,raw_status,admin_status,termination_reason,interaction_mode,created_at,"
                + "analysis_runtime_revision,analysis_degraded,matching_score,weighted_readiness_percent,"
                + "config_max_questions,config_focused_mode,"
                + "turn_index,turn_id,is_pending,objective_id,skill_id,objective_claim,objective_target_depth,"
                + "action,practice_step,question_mode,question_depth," + CALIBRATION_COLUMNS + "target_criterion_ids_json,evidence_scope,"
                + "rubric_criteria_json,question_text,clarify_prompt_count,hint_count,clarifications_json,"
                + "answer_text,submitted_code,voice_transcript,coding_language,coding_passed,coding_total,"
                + "coding_compile_error,coding_hidden_failed_json,explicit_inability,turn_feedback,"
                + "evidences_json,objective_assessment,objective_strengths_json,objective_weaknesses_json");
        if (audit) {
            writer.write(",audit_next_action_ok,audit_context_grounding_ok,audit_question_quality_ok,"
                    + "audit_judge_accuracy_ok,audit_issue_tag,audit_note");
        }
        writer.write(LINE_END);

        for (var t : bundle.turns()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, t.sessionCode(), t.profileCode(), str(t.sessionId()), str(t.profileId()));
            addNum(cells, t.attemptNumber());
            addText(cells, excelSafe, t.candidateRef(), t.roleTitle(), t.sessionPurpose(), t.rawStatus(),
                    t.adminStatus(), t.terminationReason(), t.interactionMode(), iso(t.sessionCreatedAt()));
            addNum(cells, t.analysisRuntimeRevision());
            addText(cells, excelSafe, str(t.analysisDegraded()));
            addNum(cells, t.matchingScore(), t.weightedReadinessPercent(), t.configMaxQuestions());
            addText(cells, excelSafe, t.configFocusedMode());
            addNum(cells, t.turnIndex());
            addText(cells, excelSafe, t.turnId(), String.valueOf(t.isPending()), t.objectiveId(), t.skillId(),
                    t.objectiveClaim());
            addNum(cells, t.objectiveTargetDepth());
            addText(cells, excelSafe, t.action(), t.practiceStep(), t.questionMode());
            addNum(cells, t.questionDepth());
            addCalibration(cells, t, excelSafe);
            var targetRubric = selectTurnRubricCriteria(rubricBySessionObj, t);
            addText(cells, excelSafe, toJson(t.targetCriterionIds()), t.evidenceScope(),
                    toJson(targetRubric), t.questionText());
            addNum(cells, t.clarifyPromptCount(), t.hintCount());
            addText(cells, excelSafe, toJson(clarificationsToMaps(t.clarifications())), t.answerText(),
                    t.submittedCode(), t.voiceTranscript(), t.codingLanguage());
            addNum(cells, t.codingPassed(), t.codingTotal());
            addText(cells, excelSafe, t.codingCompileError(), toJson(t.codingHiddenFailed()),
                    String.valueOf(t.explicitInability()), t.turnFeedback(),
                    toJson(t.evidences().stream().map(TechnicalAuditExporter::evidenceToMap).toList()),
                    t.objectiveAssessment(), toJson(t.objectiveStrengths()), toJson(t.objectiveWeaknesses()));
            if (audit) addText(cells, excelSafe, null, null, null, null, null, null);
            writer.write(String.join(",", cells));
            writer.write(LINE_END);
        }
        writer.flush();
    }

    /** Standalone ANALYSIS CSV: profile-scoped, zero duplicates, clean structured tasks_json (no HR text). */
    void writeStandaloneAnalysisCsv(InterviewAuditBundle bundle, OutputStream out) throws IOException {
        boolean excelSafe = bundle.request().excelSafe();
        boolean includeDocs = bundle.request().includeDocuments();
        boolean audit = bundle.request().includeAuditColumns();
        var tasksByProfileAndSkill = groupTasksByProfileAndSkill(bundle.tasks());

        var writer = new BufferedWriter(new OutputStreamWriter(out, StandardCharsets.UTF_8));
        if (excelSafe) writer.write('\uFEFF');
        writer.write("profile_code,profile_id,candidate_ref,role_title,created_at,analysis_runtime_revision,"
                + "analysis_degraded,scoring_method,matching_score,eligibility_state,jd_skill_id,jd_skill_name,"
                + "semantic_alignment,matched_cv_skill_id,matched_cv_skill_name,required_proficiency,"
                + "estimated_proficiency,semantic_similarity,transfer_score,gap_magnitude,coverage_score,"
                + "priority,importance_weight,jd_task_coverage,context_job,cv_evidence_spans_json,"
                + "jd_evidence_spans_json,tasks_json");
        if (includeDocs) writer.write(",cv_text,jd_text");
        if (audit) writer.write(",audit_extraction_ok,audit_alignment_ok,audit_proficiency_ok,audit_hallucination,audit_note");
        writer.write(LINE_END);

        for (var s : bundle.skills()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, s.profileCode(), str(s.profileId()), s.candidateRef(), s.roleTitle(),
                    iso(s.createdAt()));
            addNum(cells, s.runtimeRevision());
            addText(cells, excelSafe, str(s.degraded()), s.scoringMethod());
            addNum(cells, s.matchingScore());
            addText(cells, excelSafe, s.eligibilityState(), s.jdSkillId(), s.jdSkillName(), s.semanticAlignment(),
                    s.matchedCvSkillId(), s.matchedCvSkillName());
            addNum(cells, s.requiredProficiency(), s.estimatedProficiency(), s.semanticSimilarity(),
                    s.transferScore(), s.gapMagnitude(), s.coverageScore(), s.priority(), s.importanceWeight());
            var skillTasks = tasksByProfileAndSkill
                    .getOrDefault(s.profileId() + "::" + s.jdSkillId(), List.of()).stream()
                    .map(TechnicalAuditExporter::taskToMap).toList();
            addText(cells, excelSafe, s.jdTaskCoverage(), s.contextJob(), toJson(s.cvEvidenceSpans()),
                    toJson(s.jdEvidenceSpans()), toJson(skillTasks));
            if (includeDocs) {
                addText(cells, excelSafe, clipForCsv(s.cvText(), excelSafe), clipForCsv(s.jdText(), excelSafe));
            }
            if (audit) addText(cells, excelSafe, null, null, null, null, null);
            writer.write(String.join(",", cells));
            writer.write(LINE_END);
        }
        writer.flush();
    }

    private void writeProfileJsonlRecord(
            BufferedWriter writer,
            Map<String, Object> runtimeModels,
            ProfileItem profile,
            Map<UUID, List<SkillItem>> skillsByProfile,
            Map<String, List<TaskItem>> tasksByProfileAndSkill,
            Map<UUID, List<EligibilityItem>> eligByProfile,
            boolean includeDocs) throws IOException {
        var record = new LinkedHashMap<String, Object>();
        record.put("schema_version", "2.0");
        record.put("record_type", "PROFILE_ANALYSIS");
        record.put("runtime_models", runtimeModels);
        record.put("profile", profileToMap(profile, includeDocs));
        record.put("skills", skillsToMaps(profile.profileId(), skillsByProfile, tasksByProfileAndSkill));
        record.put("eligibilities", eligToMaps(eligByProfile.getOrDefault(profile.profileId(), List.of())));
        writer.write(json.writeValueAsString(record));
        writer.write('\n');
    }

    private String buildManifestJson(InterviewAuditBundle bundle) throws JsonProcessingException {
        var req = bundle.request();
        var m = new LinkedHashMap<String, Object>();
        m.put("schema_version", "2.0");
        m.put("generated_at", iso(bundle.generatedAt()));
        m.put("dataset", req.dataset());
        m.put("scope", req.scope());
        m.put("anonymize", req.anonymize());
        m.put("include_documents", req.includeDocuments());
        m.put("excel_safe", req.excelSafe());
        m.put("exclude_pending_turns", req.excludePendingTurns());
        m.put("sampling", req.sampling());
        m.put("filters", buildFiltersMap(req));
        m.put("active_runtime_models", runtimeModelsToMap(bundle.runtimeModels()));

        var counts = new LinkedHashMap<String, Integer>();
        counts.put("profiles", bundle.profiles().size());
        counts.put("skills", bundle.skills().size());
        counts.put("tasks", bundle.tasks().size());
        counts.put("eligibilities", bundle.eligibilities().size());
        counts.put("sessions", bundle.sessions().size());
        counts.put("rubric_criteria", bundle.rubricCriteria().size());
        counts.put("turns", bundle.turns().size());
        counts.put("evidences", bundle.evidences().size());
        m.put("counts", counts);
        m.put("schema_guide", buildSchemaGuide());
        return json.writerWithDefaultPrettyPrinter().writeValueAsString(m);
    }

    private static Map<String, Object> buildFiltersMap(InterviewAuditRequest req) {
        var f = new LinkedHashMap<String, Object>();
        f.put("session_id", req.id());
        f.put("from", req.from() == null ? null : req.from().toString());
        f.put("to", req.to() == null ? null : req.to().toString());
        f.put("status", req.status());
        f.put("raw_status", req.rawStatus());
        f.put("profile_status", req.profileStatus());
        f.put("mode", req.mode());
        f.put("purpose", req.purpose());
        f.put("focused_mode", req.focusedMode());
        f.put("search", InterviewAuditPrivacy.redactContacts(req.search()));
        f.put("degraded_only", req.degradedOnly());
        f.put("non_complete_only", req.nonCompleteOnly());
        f.put("has_coding_only", req.hasCodingOnly());
        f.put("has_clarification_only", req.hasClarificationOnly());
        f.put("limit", req.limit());
        return f;
    }

    private static Map<String, Object> buildSchemaGuide() {
        var guide = new LinkedHashMap<String, Object>();
        guide.put("01_profiles_documents.csv", tableMeta("1 row per unique application profile", List.of("profile_id"), List.of(), "CV/JD metadata, overall matching score, extracted CV skills, and document file paths."));
        guide.put("02_analysis_skills.csv", tableMeta("1 row per JD skill per profile", List.of("profile_id", "jd_skill_id"), List.of("profile_id -> 01_profiles_documents.profile_id"), "Module 1 & 2 skill alignment, proficiency estimates, 5 gap factors, and CV/JD evidence spans."));
        guide.put("03_analysis_tasks.csv", tableMeta("1 row per JD task per skill", List.of("profile_id", "jd_skill_id", "task_id"), List.of("(profile_id, jd_skill_id) -> 02_analysis_skills"), "Task-level requirements, CV review status, demonstrated/limitation findings, and verification prompts."));
        guide.put("04_analysis_eligibility.csv", tableMeta("1 row per eligibility or source check", List.of("profile_id", "record_type", "condition_code"), List.of("profile_id -> 01_profiles_documents.profile_id"), "Education/GPA/experience eligibility checks and JD-vs-CV source verification rows."));
        guide.put("05_sessions_summary.csv", tableMeta("1 row per interview session", List.of("session_id"), List.of("profile_id -> 01_profiles_documents.profile_id"), "Session configuration, adaptive policy parameters, timestamps, termination reason, readiness, and coaching summary."));
        guide.put("06_rubric_criteria.csv", tableMeta("1 row per rubric criterion per session objective", List.of("session_id", "objective_id", "criterion_id"), List.of("session_id -> 05_sessions_summary.session_id"), "Full blueprint/runtime objectives (including behavioral_competency), depth anchors, lifecycle, and final assessments."));
        guide.put("07_interview_turns.csv", tableMeta("1 row per interview turn", List.of("session_id", "turn_id"), List.of("session_id -> 05_sessions_summary.session_id", "(session_id, objective_id) -> 06_rubric_criteria"), "Adaptive step (action, question_depth, practice_step), question, clarifications/hints, answer/code, coding checks, and feedback."));
        guide.put("08_turn_evidences.csv", tableMeta("1 row per criterion evidence emitted on a turn", List.of("session_id", "turn_id", "objective_id", "criterion_id"), List.of("(session_id, turn_id) -> 07_interview_turns", "(session_id, objective_id, criterion_id) -> 06_rubric_criteria"), "Granular per-criterion judge evidence including NO_EVIDENCE, secondary observations, independence, and depth role."));
        return guide;
    }

    private static Map<String, Object> tableMeta(String grain, List<String> pk, List<String> fk, String description) {
        var meta = new LinkedHashMap<String, Object>();
        meta.put("grain", grain);
        meta.put("primary_key", pk);
        meta.put("foreign_keys", fk);
        meta.put("description", description);
        return meta;
    }

    private String renderProfilesCsv(InterviewAuditBundle bundle, boolean excelSafe) {
        var sb = startCsv(excelSafe, "profile_code,profile_id,profile_status,candidate_ref,role_title,company,"
                + "created_at,analyzed_at,analysis_runtime_revision,analysis_degraded,scoring_method,"
                + "matching_score,scoring_weight_total,scoring_weighted_coverage,eligibility_state,"
                + "cv_skills_extracted_json,cv_filename,jd_title,cv_char_len,jd_char_len,cv_file_ref,jd_file_ref");
        for (var p : bundle.profiles()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, p.shortCode(), str(p.profileId()), p.status(), p.candidateRef(), p.roleTitle(),
                    p.company(), iso(p.createdAt()), iso(p.analyzedAt()));
            addNum(cells, p.runtimeRevision());
            addText(cells, excelSafe, str(p.degraded()), p.scoringMethod());
            addNum(cells, p.matchingScore(), p.scoringWeightTotal(), p.scoringWeightedCoverage());
            addText(cells, excelSafe, p.eligibilityState(), p.cvSkillsJson(), p.cvFilename(), p.jdTitle());
            addNum(cells, p.cvText() == null ? null : p.cvText().length(), p.jdText() == null ? null : p.jdText().length());
            addText(cells, excelSafe, p.cvDocRef(), p.jdDocRef());
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    private String renderSkillsNormalizedCsv(InterviewAuditBundle bundle, boolean excelSafe, boolean audit) {
        String header = "profile_code,profile_id,jd_skill_id,jd_skill_name,semantic_alignment,"
                + "matched_cv_skill_id,matched_cv_skill_name,semantic_similarity,transfer_score,"
                + "importance_weight,required_proficiency,estimated_proficiency,gap_magnitude,coverage_score,"
                + "priority,jd_task_coverage,context_job,cv_evidence_spans_json,jd_evidence_spans_json";
        if (audit) header += ",audit_extraction_ok,audit_alignment_ok,audit_proficiency_ok,audit_hallucination,audit_note";
        var sb = startCsv(excelSafe, header);
        for (var s : bundle.skills()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, s.profileCode(), str(s.profileId()), s.jdSkillId(), s.jdSkillName(),
                    s.semanticAlignment(), s.matchedCvSkillId(), s.matchedCvSkillName());
            addNum(cells, s.semanticSimilarity(), s.transferScore(), s.importanceWeight(), s.requiredProficiency(),
                    s.estimatedProficiency(), s.gapMagnitude(), s.coverageScore(), s.priority());
            addText(cells, excelSafe, s.jdTaskCoverage(), s.contextJob(),
                    toJson(s.cvEvidenceSpans()), toJson(s.jdEvidenceSpans()));
            if (audit) addText(cells, excelSafe, null, null, null, null, null);
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    private String renderTasksCsv(InterviewAuditBundle bundle, boolean excelSafe) {
        var sb = startCsv(excelSafe, "profile_code,profile_id,jd_skill_id,jd_skill_name,task_id,requirement_kind,"
                + "required_level,level_basis,source_start,evidence_spans_json,source_outcomes_json,"
                + "cv_review_status,cv_findings_demonstrated_json,cv_findings_limitation_json,needs_verification_json");
        for (var t : bundle.tasks()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, t.profileCode(), str(t.profileId()), t.jdSkillId(), t.jdSkillName(),
                    t.taskId(), t.requirementKind());
            addNum(cells, t.requiredLevel());
            addText(cells, excelSafe, t.levelBasis());
            addNum(cells, t.sourceStart());
            addText(cells, excelSafe, toJson(t.evidenceSpans()), toJson(t.sourceOutcomes()), t.cvReviewStatus(),
                    toJson(t.demonstratedFindings()), toJson(t.limitationFindings()), toJson(t.needsVerification()));
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    private String renderEligibilityCsv(InterviewAuditBundle bundle, boolean excelSafe) {
        var sb = startCsv(excelSafe, "profile_code,profile_id,record_type,condition_code,condition_type,"
                + "priority,status,jd_quote,cv_quotes_json,reason");
        for (var e : bundle.eligibilities()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, e.profileCode(), str(e.profileId()), e.recordType(), e.conditionCode(),
                    e.conditionType(), e.priority(), e.status(), e.jdQuote(), toJson(e.cvQuotes()), e.reason());
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    private String renderSessionsCsv(InterviewAuditBundle bundle, boolean excelSafe) {
        var sb = startCsv(excelSafe, "session_code,profile_code,session_id,profile_id,attempt_number,candidate_ref,"
                + "role_title,company,session_purpose,raw_status,admin_status,termination_reason,interaction_mode,"
                + "config_mode,config_focused_mode,config_max_questions,config_duration_seconds,config_max_per_objective,"
                + "policy_core_importance,policy_min_failure_contexts,policy_allow_extension_probes,policy_fallback_depth,"
                + "blueprint_revision,created_at,started_at,ended_at,actual_duration_seconds,answered_turns_count,"
                + "has_unassessed_submission,analysis_runtime_revision,analysis_degraded,matching_score,"
                + "weighted_readiness_percent,opening_text,candidate_introduction,coaching_overall_summary");
        for (var s : bundle.sessions()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, s.shortCode(), s.profileCode(), str(s.sessionId()), str(s.profileId()));
            addNum(cells, s.attemptNumber());
            addText(cells, excelSafe, s.candidateRef(), s.roleTitle(), s.company(), s.sessionPurpose(), s.rawStatus(),
                    s.adminStatus(), s.terminationReason(), s.interactionMode(), s.configMode(), s.configFocusedMode());
            addNum(cells, s.configMaxQuestions(), s.configDurationSeconds(), s.configMaxPerObjective(),
                    s.policyCoreImportance(), s.policyMinFailureContexts());
            addText(cells, excelSafe, str(s.policyAllowExtensionProbes()));
            addNum(cells, s.policyFallbackDepth(), s.blueprintRevision());
            addText(cells, excelSafe, iso(s.createdAt()), iso(s.startedAt()), iso(s.endedAt()));
            addNum(cells, s.actualDurationSeconds(), s.answeredTurnsCount());
            addText(cells, excelSafe, String.valueOf(s.hasUnassessedSubmission()));
            addNum(cells, s.analysisRuntimeRevision());
            addText(cells, excelSafe, str(s.analysisDegraded()));
            addNum(cells, s.matchingScore(), s.weightedReadinessPercent());
            addText(cells, excelSafe, s.openingText(), s.candidateIntroduction(), s.coachingSummary());
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    private String renderRubricCsv(InterviewAuditBundle bundle, boolean excelSafe) {
        var sb = startCsv(excelSafe, "session_code,session_id,objective_id,skill_id,claim,requirement_kind,"
                + "target_depth,target_difficulty,extension_depth,is_core,importance_weight,objective_lifecycle,objective_excluded_reason,"
                + "objective_stop_reason,objective_assessment,objective_strengths_json,objective_weaknesses_json,"
                + "criterion_id,criterion_essential,criterion_description,below_target,at_target,above_target,"
                + "criterion_assessment,criterion_hinted,criterion_transfer_verified,criterion_turns_spent,criterion_stop_reason");
        for (var r : bundle.rubricCriteria()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, r.sessionCode(), str(r.sessionId()), r.objectiveId(), r.skillId(), r.claim(),
                    r.requirementKind());
            addNum(cells, r.targetDepth(), r.targetDifficulty(), r.extensionDepth());
            addText(cells, excelSafe, str(r.isCore()));
            addNum(cells, r.importanceWeight());
            addText(cells, excelSafe, r.objectiveLifecycle(), r.objectiveExcludedReason(), r.objectiveStopReason(),
                    r.objectiveAssessment(), toJson(r.objectiveStrengths()), toJson(r.objectiveWeaknesses()),
                    r.criterionId(), str(r.essential()), r.description(), r.belowTarget(), r.atTarget(), r.aboveTarget(),
                    r.criterionAssessment(), str(r.criterionHinted()), str(r.criterionTransferVerified()));
            addNum(cells, r.criterionTurnsSpent());
            addText(cells, excelSafe, r.criterionStopReason());
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    private String renderTurnsNormalizedCsv(InterviewAuditBundle bundle, boolean excelSafe, boolean audit) {
        String header = "session_code,profile_code,session_id,profile_id,turn_index,turn_id,is_pending,"
                + "objective_id,skill_id,action,practice_step,question_mode,question_depth,objective_target_depth," + CALIBRATION_COLUMNS
                + "target_criterion_ids_json,evidence_scope,probe_reason,turn_introduction,question_text,"
                + "requires_code,clarify_prompt_count,hint_count,clarifications_json,answer_text,submitted_code,"
                + "voice_transcript,coding_language,coding_passed,coding_total,coding_compile_error,"
                + "coding_hidden_failed_json,explicit_inability,inability_excerpt,turn_feedback,"
                + "requirement_checks_json,turn_review_gaps_json,turn_review_reference_answer";
        if (audit) {
            header += ",audit_next_action_ok,audit_context_grounding_ok,audit_question_quality_ok,audit_judge_accuracy_ok,audit_issue_tag,audit_note";
        }
        var sb = startCsv(excelSafe, header);
        for (var t : bundle.turns()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, t.sessionCode(), t.profileCode(), str(t.sessionId()), str(t.profileId()));
            addNum(cells, t.turnIndex());
            addText(cells, excelSafe, t.turnId(), String.valueOf(t.isPending()), t.objectiveId(), t.skillId(),
                    t.action(), t.practiceStep(), t.questionMode());
            addNum(cells, t.questionDepth(), t.objectiveTargetDepth());
            addCalibration(cells, t, excelSafe);
            addText(cells, excelSafe, toJson(t.targetCriterionIds()), t.evidenceScope(), t.probeReason(),
                    t.turnIntroduction(), t.questionText(), String.valueOf(t.requiresCode()));
            addNum(cells, t.clarifyPromptCount(), t.hintCount());
            addText(cells, excelSafe, toJson(clarificationsToMaps(t.clarifications())), t.answerText(), t.submittedCode(),
                    t.voiceTranscript(), t.codingLanguage());
            addNum(cells, t.codingPassed(), t.codingTotal());
            addText(cells, excelSafe, t.codingCompileError(), toJson(t.codingHiddenFailed()),
                    String.valueOf(t.explicitInability()), t.inabilityExcerpt(), t.turnFeedback(),
                    t.requirementChecksJson(), toJson(t.reviewGaps()), t.reviewReferenceAnswer());
            if (audit) addText(cells, excelSafe, null, null, null, null, null, null);
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    private static final String CALIBRATION_COLUMNS = "objective_target_difficulty,question_difficulty,evidence_role,"
            + "variant_id,calibration_version,target_seniority,gap_cause,requires_review,";

    private void addCalibration(List<String> cells, TurnItem t, boolean excelSafe) {
        addNum(cells, t.objectiveTargetDifficulty(), t.questionDifficulty());
        addText(cells, excelSafe, t.evidenceRole(), t.variantId(), t.calibrationVersion(), t.targetSeniority(),
                t.gapCause(), String.valueOf(t.requiresReview()));
    }

    private String renderEvidencesCsv(InterviewAuditBundle bundle, boolean excelSafe) {
        var sb = startCsv(excelSafe, "session_code,session_id,turn_index,turn_id,objective_id,skill_id,"
                + "criterion_id,criterion_description,is_secondary,depth_role,question_depth,question_difficulty,variant_id,observation,"
                + "performance,is_independent,is_extension,explicit_inability,evidence_scope,response_excerpt,rationale");
        for (var e : bundle.evidences()) {
            var cells = new ArrayList<String>();
            addText(cells, excelSafe, e.sessionCode(), str(e.sessionId()));
            addNum(cells, e.turnIndex());
            addText(cells, excelSafe, e.turnId(), e.objectiveId(), e.skillId(), e.criterionId(),
                    e.criterionDescription(), String.valueOf(e.isSecondary()), e.depthRole());
            addNum(cells, e.questionDepth(), e.questionDifficulty());
            addText(cells, excelSafe, e.variantId());
            addText(cells, excelSafe, e.observation(), e.performance(), String.valueOf(e.isIndependent()),
                    String.valueOf(e.isExtension()), String.valueOf(e.explicitInability()),
                    e.evidenceScope(), e.responseExcerpt(), e.rationale());
            appendRow(sb, cells);
        }
        return sb.toString();
    }

    // ---- Strict snake_case mappers for JSONL, manifest.json, and structured JSON columns ----

    private static Map<String, Object> runtimeModelsToMap(RuntimeModels m) {
        var out = new LinkedHashMap<String, Object>();
        if (m == null) return out;
        out.put("active_revision", m.activeRevision());
        out.put("interview_model", m.interviewModel());
        out.put("fast_model", m.fastModel());
        out.put("matching_model", m.matchingModel());
        out.put("verifier_model", m.verifierModel());
        out.put("skill_gap_model", m.skillGapModel());
        out.put("embedding_model", m.embeddingModel());
        return out;
    }

    private Map<String, Object> profileToMap(ProfileItem p, boolean includeDocs) {
        var out = new LinkedHashMap<String, Object>();
        out.put("profile_code", p.shortCode());
        out.put("profile_id", p.profileId());
        out.put("profile_status", p.status());
        out.put("candidate_ref", p.candidateRef());
        out.put("role_title", p.roleTitle());
        out.put("company", p.company());
        out.put("created_at", iso(p.createdAt()));
        out.put("analyzed_at", iso(p.analyzedAt()));
        out.put("analysis_runtime_revision", p.runtimeRevision());
        out.put("analysis_degraded", p.degraded());
        out.put("scoring_method", p.scoringMethod());
        out.put("matching_score", p.matchingScore());
        out.put("scoring_weight_total", p.scoringWeightTotal());
        out.put("scoring_weighted_coverage", p.scoringWeightedCoverage());
        out.put("eligibility_state", p.eligibilityState());
        out.put("cv_skills_extracted", parseJsonOrEmptyList(p.cvSkillsJson()));
        out.put("cv_filename", p.cvFilename());
        out.put("jd_title", p.jdTitle());
        if (includeDocs) {
            out.put("cv_text", p.cvText());
            out.put("jd_text", p.jdText());
        }
        return out;
    }

    private static List<Map<String, Object>> skillsToMaps(
            UUID profileId, Map<UUID, List<SkillItem>> skillsByProfile, Map<String, List<TaskItem>> tasksByProfileAndSkill) {
        var list = new ArrayList<Map<String, Object>>();
        for (var s : skillsByProfile.getOrDefault(profileId, List.of())) {
            var out = new LinkedHashMap<String, Object>();
            out.put("jd_skill_id", s.jdSkillId());
            out.put("jd_skill_name", s.jdSkillName());
            out.put("semantic_alignment", s.semanticAlignment());
            out.put("matched_cv_skill_id", s.matchedCvSkillId());
            out.put("matched_cv_skill_name", s.matchedCvSkillName());
            out.put("required_proficiency", s.requiredProficiency());
            out.put("estimated_proficiency", s.estimatedProficiency());
            out.put("semantic_similarity", s.semanticSimilarity());
            out.put("transfer_score", s.transferScore());
            out.put("gap_magnitude", s.gapMagnitude());
            out.put("coverage_score", s.coverageScore());
            out.put("priority", s.priority());
            out.put("importance_weight", s.importanceWeight());
            out.put("jd_task_coverage", s.jdTaskCoverage());
            out.put("context_job", s.contextJob());
            out.put("cv_evidence_spans", s.cvEvidenceSpans());
            out.put("jd_evidence_spans", s.jdEvidenceSpans());
            var tasks = tasksByProfileAndSkill.getOrDefault(profileId + "::" + s.jdSkillId(), List.of());
            out.put("tasks", tasks.stream().map(TechnicalAuditExporter::taskToMap).toList());
            list.add(out);
        }
        return list;
    }

    private static Map<String, Object> taskToMap(TaskItem t) {
        var out = new LinkedHashMap<String, Object>();
        out.put("task_id", t.taskId());
        out.put("requirement_kind", t.requirementKind());
        out.put("required_level", t.requiredLevel());
        out.put("level_basis", t.levelBasis());
        out.put("source_start", t.sourceStart());
        out.put("evidence_spans", t.evidenceSpans());
        out.put("source_outcomes", t.sourceOutcomes());
        out.put("cv_review_status", t.cvReviewStatus());
        out.put("demonstrated", t.demonstratedFindings());
        out.put("limitations", t.limitationFindings());
        out.put("needs_verification", t.needsVerification());
        return out;
    }

    private static List<Map<String, Object>> eligToMaps(List<EligibilityItem> items) {
        var list = new ArrayList<Map<String, Object>>(items.size());
        for (var e : items) {
            var out = new LinkedHashMap<String, Object>();
            out.put("record_type", e.recordType());
            out.put("condition_code", e.conditionCode());
            out.put("condition_type", e.conditionType());
            out.put("priority", e.priority());
            out.put("status", e.status());
            out.put("jd_quote", e.jdQuote());
            out.put("cv_quotes", e.cvQuotes());
            out.put("reason", e.reason());
            list.add(out);
        }
        return list;
    }

    private static Map<String, Object> sessionToMap(SessionItem s) {
        var out = new LinkedHashMap<String, Object>();
        out.put("session_code", s.shortCode());
        out.put("profile_code", s.profileCode());
        out.put("session_id", s.sessionId());
        out.put("profile_id", s.profileId());
        out.put("attempt_number", s.attemptNumber());
        out.put("candidate_ref", s.candidateRef());
        out.put("role_title", s.roleTitle());
        out.put("company", s.company());
        out.put("session_purpose", s.sessionPurpose());
        out.put("raw_status", s.rawStatus());
        out.put("admin_status", s.adminStatus());
        out.put("termination_reason", s.terminationReason());
        out.put("interaction_mode", s.interactionMode());
        out.put("config_mode", s.configMode());
        out.put("config_focused_mode", s.configFocusedMode());
        out.put("config_max_questions", s.configMaxQuestions());
        out.put("config_duration_seconds", s.configDurationSeconds());
        out.put("config_max_per_objective", s.configMaxPerObjective());
        out.put("policy_core_importance", s.policyCoreImportance());
        out.put("policy_min_failure_contexts", s.policyMinFailureContexts());
        out.put("policy_allow_extension_probes", s.policyAllowExtensionProbes());
        out.put("policy_fallback_depth", s.policyFallbackDepth());
        out.put("blueprint_revision", s.blueprintRevision());
        out.put("created_at", iso(s.createdAt()));
        out.put("started_at", iso(s.startedAt()));
        out.put("ended_at", iso(s.endedAt()));
        out.put("actual_duration_seconds", s.actualDurationSeconds());
        out.put("answered_turns_count", s.answeredTurnsCount());
        out.put("has_unassessed_submission", s.hasUnassessedSubmission());
        out.put("analysis_runtime_revision", s.analysisRuntimeRevision());
        out.put("analysis_degraded", s.analysisDegraded());
        out.put("matching_score", s.matchingScore());
        out.put("weighted_readiness_percent", s.weightedReadinessPercent());
        out.put("opening_text", s.openingText());
        out.put("candidate_introduction", s.candidateIntroduction());
        out.put("coaching_overall_summary", s.coachingSummary());
        return out;
    }

    private static Map<String, Object> rubricToMap(RubricCriterionItem r) {
        var out = new LinkedHashMap<String, Object>();
        out.put("objective_id", r.objectiveId());
        out.put("skill_id", r.skillId());
        out.put("claim", r.claim());
        out.put("requirement_kind", r.requirementKind());
        out.put("target_depth", r.targetDepth());
        out.put("target_difficulty", r.targetDifficulty());
        out.put("extension_depth", r.extensionDepth());
        out.put("is_core", r.isCore());
        out.put("importance_weight", r.importanceWeight());
        out.put("objective_lifecycle", r.objectiveLifecycle());
        out.put("objective_excluded_reason", r.objectiveExcludedReason());
        out.put("objective_stop_reason", r.objectiveStopReason());
        out.put("objective_assessment", r.objectiveAssessment());
        out.put("objective_strengths", r.objectiveStrengths());
        out.put("objective_weaknesses", r.objectiveWeaknesses());
        out.put("criterion_id", r.criterionId());
        out.put("criterion_essential", r.essential());
        out.put("criterion_description", r.description());
        out.put("below_target", r.belowTarget());
        out.put("at_target", r.atTarget());
        out.put("above_target", r.aboveTarget());
        out.put("criterion_assessment", r.criterionAssessment());
        out.put("criterion_hinted", r.criterionHinted());
        out.put("criterion_transfer_verified", r.criterionTransferVerified());
        out.put("criterion_turns_spent", r.criterionTurnsSpent());
        out.put("criterion_stop_reason", r.criterionStopReason());
        return out;
    }

    private Map<String, Object> turnToMap(TurnItem t) {
        var out = new LinkedHashMap<String, Object>();
        out.put("turn_index", t.turnIndex());
        out.put("turn_id", t.turnId());
        out.put("is_pending", t.isPending());
        out.put("objective_id", t.objectiveId());
        out.put("skill_id", t.skillId());
        out.put("action", t.action());
        out.put("practice_step", t.practiceStep());
        out.put("question_mode", t.questionMode());
        out.put("question_depth", t.questionDepth());
        out.put("objective_target_depth", t.objectiveTargetDepth());
        out.put("objective_target_difficulty", t.objectiveTargetDifficulty());
        out.put("question_difficulty", t.questionDifficulty());
        out.put("evidence_role", t.evidenceRole());
        out.put("variant_id", t.variantId());
        out.put("calibration_version", t.calibrationVersion());
        out.put("target_seniority", t.targetSeniority());
        out.put("gap_cause", t.gapCause());
        out.put("requires_review", t.requiresReview());
        out.put("target_criterion_ids", t.targetCriterionIds());
        out.put("evidence_scope", t.evidenceScope());
        out.put("probe_reason", t.probeReason());
        out.put("turn_introduction", t.turnIntroduction());
        out.put("question_text", t.questionText());
        out.put("requires_code", t.requiresCode());
        out.put("clarifications", clarificationsToMaps(t.clarifications()));
        out.put("answer_text", t.answerText());
        out.put("submitted_code", t.submittedCode());
        out.put("voice_transcript", t.voiceTranscript());
        if (t.codingLanguage() != null || t.codingTotal() != null || t.codingCompileError() != null) {
            var checks = new LinkedHashMap<String, Object>();
            checks.put("language", t.codingLanguage());
            checks.put("passed", t.codingPassed());
            checks.put("total", t.codingTotal());
            checks.put("compile_error", t.codingCompileError());
            checks.put("hidden_failed", t.codingHiddenFailed());
            out.put("coding_checks", checks);
        } else {
            out.put("coding_checks", null);
        }
        out.put("explicit_inability", t.explicitInability());
        out.put("inability_excerpt", t.inabilityExcerpt());
        out.put("turn_feedback", t.turnFeedback());
        out.put("requirement_checks", t.requirementChecksJson() == null ? null : parseJsonOrEmptyList(t.requirementChecksJson()));
        out.put("review_gaps", t.reviewGaps());
        out.put("review_reference_answer", t.reviewReferenceAnswer());
        out.put("evidences", t.evidences().stream().map(TechnicalAuditExporter::evidenceToMap).toList());
        return out;
    }

    private static Map<String, Object> evidenceToMap(EvidenceItem e) {
        var out = new LinkedHashMap<String, Object>();
        out.put("criterion_id", e.criterionId());
        out.put("criterion_description", e.criterionDescription());
        out.put("is_secondary", e.isSecondary());
        out.put("depth_role", e.depthRole());
        out.put("question_depth", e.questionDepth());
        out.put("question_difficulty", e.questionDifficulty());
        out.put("variant_id", e.variantId());
        out.put("observation", e.observation());
        out.put("performance", e.performance());
        out.put("is_independent", e.isIndependent());
        out.put("is_extension", e.isExtension());
        out.put("explicit_inability", e.explicitInability());
        out.put("evidence_scope", e.evidenceScope());
        out.put("response_excerpt", e.responseExcerpt());
        out.put("rationale", e.rationale());
        return out;
    }

    private static List<Map<String, Object>> clarificationsToMaps(List<ClarificationItem> items) {
        var list = new ArrayList<Map<String, Object>>(items.size());
        for (var c : items) {
            var out = new LinkedHashMap<String, Object>();
            out.put("kind", c.kind());
            out.put("question", c.question());
            out.put("answer", c.answer());
            list.add(out);
        }
        return list;
    }

    private static Map<String, List<TaskItem>> groupTasksByProfileAndSkill(List<TaskItem> tasks) {
        var map = new LinkedHashMap<String, List<TaskItem>>();
        for (var t : tasks) {
            map.computeIfAbsent(t.profileId() + "::" + t.jdSkillId(), k -> new ArrayList<>()).add(t);
        }
        return map;
    }

    private static Map<String, List<RubricCriterionItem>> groupRubricBySessionAndObjective(List<RubricCriterionItem> items) {
        var map = new LinkedHashMap<String, List<RubricCriterionItem>>();
        for (var r : items) {
            if (r.objectiveId() == null || r.criterionId() == null) continue;
            map.computeIfAbsent(r.sessionId() + "::" + r.objectiveId(), k -> new ArrayList<>()).add(r);
        }
        return map;
    }

    private static List<Map<String, Object>> selectTurnRubricCriteria(
            Map<String, List<RubricCriterionItem>> rubricBySessionObj, TurnItem turn) {
        if (turn.objectiveId() == null) return List.of();
        var all = rubricBySessionObj.getOrDefault(turn.sessionId() + "::" + turn.objectiveId(), List.of());
        if (all.isEmpty()) return List.of();
        var targets = new HashSet<>(turn.targetCriterionIds());
        var selected = targets.isEmpty() ? all : all.stream().filter(c -> targets.contains(c.criterionId())).toList();
        if (selected.isEmpty()) selected = all;
        var out = new ArrayList<Map<String, Object>>(selected.size());
        for (var c : selected) {
            var item = new LinkedHashMap<String, Object>();
            item.put("criterion_id", c.criterionId());
            item.put("essential", c.essential());
            item.put("description", c.description());
            item.put("below_target", c.belowTarget());
            item.put("at_target", c.atTarget());
            item.put("above_target", c.aboveTarget());
            out.add(item);
        }
        return out;
    }

    private Object parseJsonOrEmptyList(String raw) {
        if (raw == null || raw.isBlank()) return List.of();
        try {
            return json.readTree(raw);
        } catch (JsonProcessingException ex) {
            return List.of();
        }
    }

    private static StringBuilder startCsv(boolean excelSafe, String header) {
        var sb = new StringBuilder(2048);
        if (excelSafe) sb.append('\uFEFF');
        sb.append(header).append(LINE_END);
        return sb;
    }

    private static void appendRow(StringBuilder sb, List<String> cells) {
        sb.append(String.join(",", cells)).append(LINE_END);
    }

    private static void addText(List<String> cells, boolean excelSafe, String... values) {
        for (String v : values) cells.add(CsvCell.text(v, excelSafe));
    }

    private static void addNum(List<String> cells, Number... values) {
        for (Number n : values) cells.add(Objects.toString(n, ""));
    }

    private static void writeZipText(ZipOutputStream zip, String name, String content) throws IOException {
        zip.putNextEntry(new ZipEntry(name));
        zip.write(content.getBytes(StandardCharsets.UTF_8));
        zip.closeEntry();
    }

    private String toJson(Object value) {
        if (value == null) return "[]";
        try {
            return json.writeValueAsString(value);
        } catch (JsonProcessingException ex) {
            return "[]";
        }
    }

    private static String clipForCsv(String value, boolean excelSafe) {
        if (value == null || !excelSafe || value.length() <= EXCEL_SAFE_DOC_LIMIT) return value;
        int end = Character.isHighSurrogate(value.charAt(EXCEL_SAFE_DOC_LIMIT - 1))
                ? EXCEL_SAFE_DOC_LIMIT - 1 : EXCEL_SAFE_DOC_LIMIT;
        return value.substring(0, end);
    }

    private static String iso(Instant instant) {
        return instant == null ? null : ISO_VN.format(instant.atZone(InterviewAuditRequest.TIME_ZONE));
    }

    private static String str(Object value) {
        return value == null ? null : value.toString();
    }
}

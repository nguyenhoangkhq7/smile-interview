package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.MissingNode;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle.*;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewAuditRepository;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewAuditRepository.ProfileRow;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewAuditRepository.SessionRow;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.application.CompetencyProjection;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;
import java.util.*;

@Component
class InterviewAuditAssembler {
    private final AdminInterviewAuditRepository repository;
    private final ProfileRubricSyncService rubricSync;
    private final ObjectMapper json;
    private final String privacySecret;

    InterviewAuditAssembler(
            AdminInterviewAuditRepository repository,
            ProfileRubricSyncService rubricSync,
            ObjectMapper json,
            @Value("${app.jwt.secret:smile-interview-offline-audit-v2}") String privacySecret) {
        this.repository = repository;
        this.rubricSync = rubricSync;
        this.json = json;
        this.privacySecret = privacySecret;
    }

    InterviewAuditBundle assemble(InterviewAuditRequest request, List<UUID> profileIds, List<UUID> sessionIds) {
        boolean includeDocs = request.includeDocuments();
        var profileRows = repository.loadProfiles(profileIds, includeDocs);
        var sessionRows = repository.loadSessions(sessionIds, includeDocs);

        var profileCodes = new LinkedHashMap<UUID, String>();
        var profiles = new ArrayList<ProfileItem>();
        var skills = new ArrayList<SkillItem>();
        var tasks = new ArrayList<TaskItem>();
        var eligibilities = new ArrayList<EligibilityItem>();

        var skillsByProfile = rubricSync.reconstructSkillsByProfile(profileIds);
        int profileSeq = 1;
        for (var row : profileRows) {
            String code = "HS-" + String.format("%02d", profileSeq++);
            profileCodes.put(row.id(), code);
            var privacy = new InterviewAuditPrivacy(request.anonymize(), row.candidateName(), privacySecret);
            String candidateRef = privacy.candidateRef(row.userId(), row.candidateName());
            JsonNode reportNode = rubricSync.reconstructReportNode(row.id());
            JsonNode skillArray = skillsByProfile.getOrDefault(row.id(), null);

            String cvSkillsJson = reportNode != null && reportNode.path("cv_skills").isArray()
                    ? redactJsonText(reportNode.path("cv_skills"), privacy, true) : "[]";
            String cvText = privacy.redactCandidate(row.cvText());
            String jdText = privacy.redactNeutral(row.jdText());

            profiles.add(new ProfileItem(
                    code, row.id(), row.status(), candidateRef,
                    privacy.redactNeutral(row.roleTitle()), privacy.redactNeutral(row.company()),
                    row.createdAt(), row.analyzedAt(), row.runtimeRevision(), row.degraded(),
                    row.scoringMethod(), row.matchingScore(), row.scoringWeightTotal(),
                    row.scoringWeightedCoverage(), row.eligibilityState(), cvSkillsJson,
                    privacy.redactNeutral(row.cvFilename()), privacy.redactNeutral(row.jdTitle()),
                    cvText, jdText));

            extractEligibilities(code, row, reportNode, privacy, eligibilities);
            extractSkillsAndTasks(code, row, candidateRef, reportNode, skillArray, cvText, jdText, privacy, skills, tasks);
        }

        var sessions = new ArrayList<SessionItem>();
        var rubricCriteria = new ArrayList<RubricCriterionItem>();
        var turns = new ArrayList<TurnItem>();
        var evidences = new ArrayList<EvidenceItem>();

        int sessionSeq = 1;
        for (var row : sessionRows) {
            String sessionCode = "PV-" + String.format("%02d", sessionSeq++);
            String profileCode = row.profileId() == null ? ""
                    : profileCodes.computeIfAbsent(row.profileId(), id -> "HS-" + String.format("%02d", profileCodes.size() + 1));
            var privacy = new InterviewAuditPrivacy(request.anonymize(), row.candidateName(), privacySecret);
            extractSessionData(request, sessionCode, profileCode, row, privacy,
                    sessions, rubricCriteria, turns, evidences);
        }

        return new InterviewAuditBundle(
                request, Instant.now(), repository.activeRuntimeModels(),
                profiles, skills, tasks, eligibilities, sessions, rubricCriteria, turns, evidences);
    }

    private void extractEligibilities(
            String profileCode, ProfileRow row, JsonNode reportNode,
            InterviewAuditPrivacy privacy, List<EligibilityItem> out) {
        if (reportNode == null) return;
        for (JsonNode cond : reportNode.path("eligibility").path("results")) {
            if (!cond.isObject()) continue;
            out.add(new EligibilityItem(
                    profileCode, row.id(), privacy.redactNeutral(row.roleTitle()), "ELIGIBILITY",
                    text(cond, "condition_id"), text(cond, "type"), text(cond, "priority"),
                    text(cond, "status"), privacy.redactNeutral(text(cond, "jd_quote")),
                    strings(cond.path("cv_quotes"), privacy, true),
                    privacy.redactNeutral(text(cond, "reason"))));
        }
        int checkIndex = 1;
        for (JsonNode check : reportNode.path("source_checks")) {
            if (!check.isObject()) continue;
            String cvQuote = privacy.redactCandidate(text(check, "cv_quote"));
            out.add(new EligibilityItem(
                    profileCode, row.id(), privacy.redactNeutral(row.roleTitle()), "SOURCE_CHECK",
                    "SC-" + checkIndex++, text(check, "topic"), "unspecified",
                    text(check, "status"), privacy.redactNeutral(text(check, "jd_quote")),
                    cvQuote == null ? List.of() : List.of(cvQuote),
                    privacy.redactNeutral(text(check, "topic"))));
        }
    }

    private void extractSkillsAndTasks(
            String profileCode, ProfileRow row, String candidateRef, JsonNode reportNode, JsonNode skillArray,
            String cvText, String jdText, InterviewAuditPrivacy privacy,
            List<SkillItem> skillsOut, List<TaskItem> tasksOut) {
        if (skillArray == null || !skillArray.isArray()) return;
        JsonNode scoringSkills = reportNode == null ? MissingNode.getInstance() : reportNode.path("scoring").path("skills");
        for (JsonNode skill : skillArray) {
            if (!skill.isObject()) continue;
            String skillId = text(skill, "jd_skill_id");
            String skillName = first(text(skill, "jd_skill_name"), skillId);
            JsonNode factors = skillId == null ? MissingNode.getInstance() : scoringSkills.path(skillId);

            var taskLinesForHr = new ArrayList<String>();
            var verifyLinesForHr = new ArrayList<String>();
            for (JsonNode task : skill.path("job_tasks")) {
                if (!task.isObject()) continue;
                var taskSpans = strings(task.path("evidence_spans"), privacy, false);
                var outcomes = strings(task.path("source_outcomes"), privacy, false);
                JsonNode review = task.path("cv_review");
                String reviewStatus = text(review, "status");
                var demonstrated = new ArrayList<String>();
                var limitations = new ArrayList<String>();
                for (JsonNode f : review.path("evidence")) {
                    if (!f.isObject()) continue;
                    String line = formatFinding(f, privacy);
                    if ("LIMITATION".equalsIgnoreCase(text(f, "kind"))) limitations.add(line);
                    else demonstrated.add(line);
                }
                var needsVerify = strings(review.path("needs_verification"), privacy, false);

                tasksOut.add(new TaskItem(
                        profileCode, row.id(), skillId, privacy.redactNeutral(skillName),
                        text(task, "task_id"), text(task, "requirement_kind"),
                        dbl(task, "required_level"), text(task, "level_basis"),
                        integer(task, "source_start"), taskSpans, outcomes,
                        reviewStatus, demonstrated, limitations, needsVerify));

                String kindVi = translateRequirementKind(text(task, "requirement_kind"));
                Double lvl = dbl(task, "required_level");
                String lvlText = lvl == null ? "" : " (Mức " + formatNum(lvl) + "/5)";
                if (!taskSpans.isEmpty()) {
                    taskLinesForHr.add("- [" + kindVi + lvlText + "] " + String.join("; ", taskSpans));
                }
                if (reviewStatus != null) {
                    var notes = new ArrayList<String>();
                    if (!demonstrated.isEmpty()) notes.add("✓ Đã thể hiện: " + String.join("; ", demonstrated));
                    if (!limitations.isEmpty()) notes.add("△ Hạn chế: " + String.join("; ", limitations));
                    if (!needsVerify.isEmpty()) notes.add("? Cần hỏi xác minh: " + String.join("; ", needsVerify));
                    if (!notes.isEmpty()) {
                        verifyLinesForHr.add("[" + translateCvReviewStatus(reviewStatus) + "]\n  " + String.join("\n  ", notes));
                    }
                }
            }

            skillsOut.add(new SkillItem(
                    profileCode, row.id(), candidateRef, privacy.redactNeutral(row.roleTitle()),
                    row.createdAt(), row.runtimeRevision(), row.degraded(), row.scoringMethod(),
                    row.matchingScore(), row.eligibilityState(),
                    skillId, privacy.redactNeutral(skillName),
                    text(skill, "semantic_alignment"),
                    text(skill, "matched_cv_skill_id"),
                    privacy.redactNeutral(text(skill, "matched_cv_skill_name")),
                    dbl(skill, "required_proficiency"),
                    dbl(factors, "estimated"),
                    dbl(factors, "similarity"),
                    dbl(factors, "transfer"),
                    dbl(factors, "gap"),
                    dbl(factors, "coverage"),
                    dbl(skill, "priority"),
                    dbl(skill, "importance_weight"),
                    text(skill, "jd_task_coverage"),
                    privacy.redactCandidate(text(skill, "context_job")),
                    strings(skill.path("cv_evidence_spans"), privacy, true),
                    strings(skill.path("jd_evidence_spans"), privacy, false),
                    String.join("\n", taskLinesForHr),
                    String.join("\n", verifyLinesForHr),
                    cvText, jdText));
        }
    }

    private void extractSessionData(
            InterviewAuditRequest request, String sessionCode, String profileCode, SessionRow row,
            InterviewAuditPrivacy privacy,
            List<SessionItem> sessionsOut, List<RubricCriterionItem> rubricOut,
            List<TurnItem> turnsOut, List<EvidenceItem> evidencesOut) {
        JsonNode config = readJson(row.configJson());
        JsonNode publicNode = readJson(row.publicJson());
        JsonNode snapshot = readJson(row.snapshotJson());
        JsonNode blueprint = readJson(row.blueprintJson());

        String candidateRef = privacy.candidateRef(row.userId(), row.candidateName());
        JsonNode policy = snapshot.path("policy");
        JsonNode report = publicNode.path("report");
        JsonNode conversation = snapshot.path("conversation").isObject()
                ? snapshot.path("conversation") : publicNode.path("conversation");
        JsonNode coaching = snapshot.path("coaching").isObject()
                ? snapshot.path("coaching") : report.path("coaching");

        String termination = first(row.terminationReason(),
                first(text(snapshot, "termination_reason"), text(report, "termination_reason")));
        String focusedMode = first(text(config, "focused_question_mode"), row.focusedMode());
        String configMode = first(text(config, "mode"), focusedMode == null ? "MIXED" : "FOCUSED");
        Long durationSecs = row.startedAt() != null && row.endedAt() != null
                ? Math.max(0L, Duration.between(row.startedAt(), row.endedAt()).getSeconds()) : null;
        boolean hasUnassessed = "UNASSESSED".equals(text(publicNode.path("submission"), "status"))
                || "FAILED".equals(text(publicNode.path("submission"), "status"));

        // Index objectives, skill display names, public reports, and turn reviews.
        var skillNames = indexSkillNames(snapshot);
        var publicObjectives = indexByKey(report.path("objectives"), "objective_id");
        var blueprintObjectives = indexByKey(blueprint.path("objectives"), "objective_id");
        var turnReviews = indexByKey(report.path("turn_reviews"), "turn_id");

        // Build rubric criteria from snapshot.objectives first (includes behavioral_competency & runtime state!),
        // falling back to blueprint + public report if snapshot is absent.
        var criterionDefsByObjAndId = new HashMap<String, JsonNode>();
        var objectiveNodesById = new LinkedHashMap<String, JsonNode>();
        var objectiveStatesById = new LinkedHashMap<String, JsonNode>();

        if (snapshot.path("objectives").isObject() && !snapshot.path("objectives").isEmpty()) {
            snapshot.path("objectives").fields().forEachRemaining(entry -> {
                String objId = entry.getKey();
                JsonNode state = entry.getValue();
                objectiveStatesById.put(objId, state);
                if (state.path("objective").isObject()) {
                    objectiveNodesById.put(objId, state.path("objective"));
                }
            });
        }
        blueprintObjectives.forEach(objectiveNodesById::putIfAbsent);

        // Emit rubric criteria rows
        var allObjIds = new LinkedHashSet<String>(objectiveNodesById.keySet());
        allObjIds.addAll(publicObjectives.keySet());
        for (String objId : allObjIds) {
            JsonNode objDef = objectiveNodesById.getOrDefault(objId, MissingNode.getInstance());
            JsonNode state = objectiveStatesById.getOrDefault(objId, MissingNode.getInstance());
            JsonNode pubObj = publicObjectives.getOrDefault(objId, MissingNode.getInstance());
            JsonNode pubCriteria = indexByKeyNode(pubObj.path("criteria"), "criterion_id");

            String skillId = first(text(objDef, "skill_id"), text(pubObj, "skill_id"));
            String claim = privacy.redactNeutral(first(text(objDef, "claim"), text(pubObj, "claim")));
            Integer targetDepth = firstInt(integer(objDef, "target_depth"), integer(pubObj, "target_depth"));
            Integer extDepth = integer(objDef, "extension_depth");
            Double weight = dbl(pubObj, "importance_weight");
            Boolean isCore = pubObj.path("is_core").isBoolean()
                    ? Boolean.valueOf(pubObj.path("is_core").booleanValue())
                    : (weight != null ? Boolean.valueOf(weight >= 0.7) : null);
            String objAssessment = first(text(state, "assessment"), text(pubObj, "assessment"));
            var strengths = strings(pubObj.path("strengths"), privacy, false);
            var weaknesses = strings(pubObj.path("weaknesses"), privacy, false);
            JsonNode critProgressMap = state.path("criterion_progress");
            var hintedSet = new HashSet<>(strings(state.path("hinted_criteria"), privacy, false));

            JsonNode criteriaArr = objDef.path("criteria");
            if (criteriaArr.isArray() && !criteriaArr.isEmpty()) {
                for (JsonNode crit : criteriaArr) {
                    if (!crit.isObject()) continue;
                    String cid = text(crit, "criterion_id");
                    if (cid != null) criterionDefsByObjAndId.put(objId + ":" + cid, crit);
                    JsonNode pubCrit = cid == null ? MissingNode.getInstance() : pubCriteria.path(cid);
                    JsonNode prog = cid == null ? MissingNode.getInstance() : critProgressMap.path(cid);
                    rubricOut.add(new RubricCriterionItem(
                            sessionCode, row.id(), objId, skillId, claim,
                            text(objDef, "requirement_kind"), targetDepth, difficulty(objDef, pubObj), extDepth, isCore, weight,
                            text(state, "lifecycle"), text(state, "excluded_reason"),
                            first(text(state, "stop_reason"), text(pubObj, "stop_reason")),
                            objAssessment, strengths, weaknesses,
                            cid, bool(crit, "essential"),
                            privacy.redactNeutral(CompetencyProjection.criterionTargetForDisplay(crit)),
                            privacy.redactNeutral(text(crit, "below_target")),
                            privacy.redactNeutral(text(crit, "at_target")),
                            privacy.redactNeutral(text(crit, "above_target")),
                            privacy.redactNeutral(first(text(crit, "expected_evidence"), text(crit, "at_target"))),
                            text(pubCrit, "assessment"),
                            cid != null && (hintedSet.contains(cid) || Boolean.TRUE.equals(bool(pubCrit, "hinted"))),
                            firstBool(bool(prog, "transfer_verified"), bool(pubCrit, "transfer_verified")),
                            integer(prog, "turns_spent"),
                            text(prog, "stop_reason")));
                }
            } else {
                rubricOut.add(new RubricCriterionItem(
                        sessionCode, row.id(), objId, skillId, claim,
                        text(objDef, "requirement_kind"), targetDepth, difficulty(objDef, pubObj), extDepth, isCore, weight,
                        text(state, "lifecycle"), text(state, "excluded_reason"),
                        first(text(state, "stop_reason"), text(pubObj, "stop_reason")),
                        objAssessment, strengths, weaknesses,
                        null, null, null, null, null, null, null, null, null, null, null, null));
            }
        }

        // Index evidences from snapshot.objectives[].evidence_history (complete!) falling back to public report.
        var evidencesByTurn = extractTurnEvidences(sessionCode, row.id(), snapshot, publicNode, privacy);
        var publicTurnsById = indexByKey(publicNode.path("turns"), "turn_id");

        // Build turns list from snapshot.turns (complete!) with fallback to publicNode.turns
        boolean hasSnapshotTurns = snapshot.path("turns").isArray() && !snapshot.path("turns").isEmpty();
        JsonNode sourceTurns = hasSnapshotTurns ? snapshot.path("turns") : publicNode.path("turns");

        var rawTurnEntries = new ArrayList<TurnSource>();
        if (sourceTurns.isArray()) {
            for (JsonNode t : sourceTurns) {
                String tid = text(t, "turn_id");
                if (tid != null) rawTurnEntries.add(new TurnSource(t, false));
            }
        }
        if (!request.excludePendingTurns()) {
            JsonNode pending = snapshot.path("pending_turn").isObject()
                    ? snapshot.path("pending_turn") : publicNode.path("pending_turn");
            String pendingId = text(pending, "turn_id");
            if (pendingId != null && rawTurnEntries.stream().noneMatch(ts -> pendingId.equals(text(ts.node(), "turn_id")))) {
                rawTurnEntries.add(new TurnSource(pending, true));
            }
        }

        int answeredCount = 0;
        for (int idx = 0; idx < rawTurnEntries.size(); idx++) {
            var entry = rawTurnEntries.get(idx);
            if (!entry.pending()) answeredCount++;
            int turnIndex = idx + 1;
            JsonNode t = entry.node();
            String turnId = text(t, "turn_id");
            JsonNode pubTurn = publicTurnsById.getOrDefault(turnId, MissingNode.getInstance());
            String objId = first(text(t, "objective_id"), text(pubTurn, "objective_id"));
            JsonNode objDef = objId == null ? MissingNode.getInstance() : objectiveNodesById.getOrDefault(objId, MissingNode.getInstance());
            JsonNode objState = objId == null ? MissingNode.getInstance() : objectiveStatesById.getOrDefault(objId, MissingNode.getInstance());
            JsonNode pubObj = objId == null ? MissingNode.getInstance() : publicObjectives.getOrDefault(objId, MissingNode.getInstance());
            JsonNode review = turnReviews.getOrDefault(turnId, MissingNode.getInstance());

            String skillId = first(text(t, "skill_id"), first(text(objDef, "skill_id"), text(pubObj, "skill_id")));
            String skillDisplay = formatSkillDisplay(skillId, skillNames);
            String claim = privacy.redactNeutral(first(text(objDef, "claim"), text(pubObj, "claim")));
            Integer targetDepth = firstInt(integer(objDef, "target_depth"), integer(pubObj, "target_depth"));

            JsonNode qNode = t.path("question");
            String questionText = privacy.redactNeutral(qNode.isObject() ? text(qNode, "text") : text(t, "question"));
            var targetCriterionIds = qNode.isObject() ? strings(qNode.path("criterion_ids"), privacy, false) : List.<String>of();
            String evidenceScope = privacy.redactNeutral(qNode.isObject() ? text(qNode, "evidence_scope") : null);
            boolean requiresCode = qNode.isObject() && qNode.path("requires_code").asBoolean(false);

            JsonNode judgment = t.path("judgment");
            String feedback = privacy.redactNeutral(first(text(judgment, "feedback"),
                    first(text(t, "feedback"), text(pubTurn, "feedback"))));
            boolean explicitInability = judgment.path("explicit_inability").asBoolean(false);
            String inabilityExcerpt = privacy.redactCandidate(text(judgment, "inability_excerpt"));

            JsonNode checks = t.path("coding_checks").isObject() ? t.path("coding_checks") : pubTurn.path("coding_checks");
            var clarifications = extractClarifications(t.path("clarifications").isArray() ? t.path("clarifications") : pubTurn.path("clarifications"), privacy);

            var rawEvidences = evidencesByTurn.getOrDefault(turnId, List.of());
            var numberedEvidences = new ArrayList<EvidenceItem>(rawEvidences.size());
            for (var ev : rawEvidences) {
                JsonNode critDef = (ev.objectiveId() != null && ev.criterionId() != null)
                        ? criterionDefsByObjAndId.get(ev.objectiveId() + ":" + ev.criterionId()) : null;
                String critDesc = critDef == null ? null : privacy.redactNeutral(CompetencyProjection.criterionTargetForDisplay(critDef));
                var updated = new EvidenceItem(
                        ev.sessionCode(), ev.sessionId(), turnIndex, ev.turnId(), ev.objectiveId(),
                        first(ev.skillId(), skillId), ev.criterionId(), critDesc, ev.isSecondary(), ev.depthRole(), ev.questionDepth(),
                        ev.questionDifficulty(), ev.variantId(),
                        ev.observation(), ev.performance(), ev.isIndependent(), ev.isExtension(),
                        ev.explicitInability(), ev.evidenceScope(), ev.responseExcerpt(), fit.iuh.modules.evidence.PublicFeedback.safe(ev.rationale()));
                numberedEvidences.add(updated);
                evidencesOut.add(updated);
            }

            String reqChecksJson = judgment.path("requirement_checks").isArray()
                    ? redactJsonText(judgment.path("requirement_checks"), privacy, true) : null;

            String criteriaSummary = buildCriteriaSummary(objDef.path("criteria"), privacy);
            String rubricAnchorsHr = buildRubricAnchorsForHr(objId, objDef.path("criteria"), targetCriterionIds, criterionDefsByObjAndId, privacy);

            turnsOut.add(new TurnItem(
                    sessionCode, profileCode, row.id(), row.profileId(), candidateRef,
                    privacy.redactNeutral(row.roleTitle()), row.rawStatus(), row.adminStatus(),
                    termination, row.sessionPurpose(), row.attemptNumber(), row.interactionMode(),
                    row.createdAt(), row.analysisRuntimeRevision(), row.analysisDegraded(),
                    row.matchingScore(), row.readinessPercent(),
                    integer(config, "max_questions"), focusedMode,
                    turnIndex, turnId, entry.pending(), objId, skillId, privacy.redactNeutral(skillDisplay),
                    claim, targetDepth, difficulty(objDef, pubObj), criteriaSummary, rubricAnchorsHr,
                    text(t, "action"), first(text(t, "practice_step"), text(pubTurn, "practice_step")),
                    first(text(t, "mode"), text(pubTurn, "mode")),
                    integer(t, "question_depth"), integer(t, "question_difficulty"),
                    text(t, "evidence_role"), text(t, "variant_id"),
                    first(text(snapshot, "calibration_version"), text(report, "calibration_version")),
                    first(text(snapshot.path("seniority"), "target_seniority"), text(report, "target_seniority")),
                    text(t.path("judgment"), "gap_cause"),
                    needsReview(t, pubTurn, numberedEvidences) || differs(objDef, pubObj, "target_depth", "target_difficulty"),
                    targetCriterionIds, evidenceScope, privacy.redactNeutral(text(objState, "probe_reason")),
                    privacy.redactNeutral(text(t, "introduction")), questionText, requiresCode, clarifications,
                    privacy.redactCandidate(first(text(t, "answer"), text(pubTurn, "answer"))),
                    privacy.redactNeutral(first(text(t, "submitted_code"), text(pubTurn, "submitted_code"))),
                    privacy.redactCandidate(first(text(t, "transcript"), text(pubTurn, "transcript"))),
                    text(checks, "language"), integer(checks, "passed"), integer(checks, "total"),
                    privacy.redactNeutral(text(checks, "compile_error")),
                    strings(checks.path("hidden_failed_summaries"), privacy, false),
                    explicitInability, inabilityExcerpt, feedback, reqChecksJson,
                    strings(review.path("gaps"), privacy, false),
                    privacy.redactNeutral(text(review, "reference_answer")),
                    first(text(objState, "assessment"), text(pubObj, "assessment")),
                    strings(pubObj.path("strengths"), privacy, false),
                    strings(pubObj.path("weaknesses"), privacy, false),
                    numberedEvidences));
        }

        sessionsOut.add(new SessionItem(
                sessionCode, profileCode, row.id(), row.profileId(), row.attemptNumber(), candidateRef,
                privacy.redactNeutral(row.roleTitle()), privacy.redactNeutral(row.company()),
                row.rawStatus(), row.adminStatus(), termination, row.sessionPurpose(), row.interactionMode(),
                configMode, focusedMode, integer(config, "max_questions"), integer(config, "duration_seconds"),
                integer(config, "max_questions_per_objective"),
                dbl(policy, "core_importance"), integer(policy, "min_failure_contexts"),
                bool(policy, "allow_extension_probes"), integer(policy, "fallback_depth"),
                row.blueprintRevision(), row.createdAt(), row.startedAt(), row.endedAt(), durationSecs,
                answeredCount, hasUnassessed, row.analysisRuntimeRevision(), row.analysisDegraded(),
                row.matchingScore(), row.readinessPercent(),
                privacy.redactNeutral(text(conversation, "opening_text")),
                privacy.redactCandidate(text(conversation, "introduction")),
                privacy.redactNeutral(text(coaching, "overall_summary"))));
    }

    private Map<String, List<EvidenceItem>> extractTurnEvidences(
            String sessionCode, UUID sessionId, JsonNode snapshot, JsonNode publicNode, InterviewAuditPrivacy privacy) {
        var byTurn = new LinkedHashMap<String, List<EvidenceItem>>();
        // Map turn -> secondary criterion IDs from snapshot.turns[].judgment.secondary_observations
        var secondaryByTurn = new HashMap<String, Set<String>>();
        for (JsonNode t : snapshot.path("turns")) {
            String tid = text(t, "turn_id");
            if (tid == null) continue;
            var sec = new HashSet<String>();
            for (JsonNode obs : t.path("judgment").path("secondary_observations")) {
                String cid = text(obs, "criterion_id");
                if (cid != null) sec.add(cid);
            }
            if (!sec.isEmpty()) secondaryByTurn.put(tid, sec);
        }

        boolean foundInSnapshot = false;
        if (snapshot.path("objectives").isObject()) {
            var fields = snapshot.path("objectives").fields();
            while (fields.hasNext()) {
                var entry = fields.next();
                String objId = entry.getKey();
                JsonNode state = entry.getValue();
                String objSkillId = text(state.path("objective"), "skill_id");
                int targetDepth = state.path("objective").path("target_depth").asInt(2);
                for (JsonNode ev : state.path("evidence_history")) {
                    if (!ev.isObject()) continue;
                    String tid = text(ev, "turn_id");
                    if (tid == null) continue;
                    foundInSnapshot = true;
                    String cid = text(ev, "criterion_id");
                    Integer qDepth = integer(ev, "question_depth");
                    boolean isExt = ev.path("is_extension").asBoolean(false);
                    String depthRole = first(text(ev, "evidence_role"), isExt || (qDepth != null && qDepth > targetDepth)
                            ? "EXTENSION" : (qDepth != null && qDepth < targetDepth) ? "DIAGNOSTIC" : "TARGET");
                    boolean isSecondary = cid != null && secondaryByTurn.getOrDefault(tid, Set.of()).contains(cid);
                    byTurn.computeIfAbsent(tid, k -> new ArrayList<>()).add(new EvidenceItem(
                            sessionCode, sessionId, 0, tid, objId, objSkillId, cid, null, isSecondary, depthRole, qDepth,
                            integer(ev, "question_difficulty"), text(ev, "variant_id"),
                            first(text(ev, "observation"), "NO_EVIDENCE"),
                            first(text(ev, "performance"), "UNDETERMINED"),
                            ev.path("independent").asBoolean(true),
                            isExt,
                            ev.path("explicit_inability").asBoolean(false),
                            privacy.redactNeutral(text(ev, "evidence_scope")),
                            privacy.redactCandidate(text(ev, "response_excerpt")),
                            privacy.redactNeutral(text(ev, "rationale"))));
                }
            }
        }
        if (foundInSnapshot) return byTurn;

        // Fallback to public report evidence when snapshot has no objectives (legacy fixture)
        for (JsonNode obj : publicNode.path("report").path("objectives")) {
            String objId = text(obj, "objective_id");
            String objSkillId = text(obj, "skill_id");
            for (JsonNode ev : obj.path("evidence")) {
                String tid = text(ev, "turn_id");
                if (tid == null) continue;
                byTurn.computeIfAbsent(tid, k -> new ArrayList<>()).add(new EvidenceItem(
                        sessionCode, sessionId, 0, tid, objId, objSkillId, text(ev, "criterion_id"), null, false,
                        first(text(ev, "evidence_role"), first(text(ev, "depth_role"), "TARGET")),
                        integer(ev, "question_depth"), integer(ev, "question_difficulty"), text(ev, "variant_id"),
                        first(text(ev, "observation"), "SUPPORTS"),
                        first(text(ev, "performance"), "UNDETERMINED"),
                        ev.path("independent").asBoolean(true), "EXTENSION".equals(text(ev, "evidence_role")), false, null,
                        privacy.redactCandidate(text(ev, "response_excerpt")),
                        privacy.redactNeutral(text(ev, "rationale"))));
            }
        }
        return byTurn;
    }

    private List<ClarificationItem> extractClarifications(JsonNode array, InterviewAuditPrivacy privacy) {
        if (!array.isArray() || array.isEmpty()) return List.of();
        var items = new ArrayList<ClarificationItem>();
        for (JsonNode c : array) {
            if (!c.isObject()) continue;
            items.add(new ClarificationItem(
                    first(text(c, "kind"), "CLARIFY_PROMPT"),
                    privacy.redactCandidate(text(c, "question")),
                    privacy.redactNeutral(text(c, "answer"))));
        }
        return items;
    }

    private static String buildCriteriaSummary(JsonNode criteria, InterviewAuditPrivacy privacy) {
        if (!criteria.isArray() || criteria.isEmpty()) return "";
        var parts = new ArrayList<String>();
        for (JsonNode c : criteria) {
            String cid = text(c, "criterion_id");
            String desc = privacy.redactNeutral(CompetencyProjection.criterionTargetForDisplay(c));
            if (desc == null && cid == null) continue;
            parts.add(cid == null ? desc : (desc == null ? cid : cid + ": " + desc));
        }
        return String.join(" | ", parts);
    }

    private static String buildRubricAnchorsForHr(
            String objId, JsonNode objCriteria, List<String> targetIds,
            Map<String, JsonNode> defsByObjAndId, InterviewAuditPrivacy privacy) {
        var selected = new ArrayList<JsonNode>();
        if (objId != null && !targetIds.isEmpty()) {
            for (String cid : targetIds) {
                JsonNode def = defsByObjAndId.get(objId + ":" + cid);
                if (def != null) selected.add(def);
            }
        }
        if (selected.isEmpty() && objCriteria.isArray()) {
            for (JsonNode c : objCriteria) {
                if (c.isObject()) selected.add(c);
            }
        }
        if (selected.isEmpty()) return "";
        var lines = new ArrayList<String>();
        for (JsonNode c : selected) {
            String at = privacy.redactNeutral(CompetencyProjection.criterionTargetForDisplay(c));
            String below = privacy.redactNeutral(text(c, "below_target"));
            String above = privacy.redactNeutral(text(c, "above_target"));
            var sb = new StringBuilder();
            if (at != null && !at.isBlank()) sb.append("• Đạt: ").append(at);
            if (below != null) sb.append("\n  - Chưa đạt: ").append(below);
            if (above != null) sb.append("\n  - Vượt chuẩn: ").append(above);
            if (!sb.isEmpty()) lines.add(sb.toString());
        }
        return String.join("\n", lines);
    }

    private String redactJsonText(JsonNode node, InterviewAuditPrivacy privacy, boolean candidateScoped) {
        try {
            String raw = json.writeValueAsString(node);
            return candidateScoped ? privacy.redactCandidate(raw) : privacy.redactNeutral(raw);
        } catch (JsonProcessingException ex) {
            return "[]";
        }
    }

    private JsonNode readJson(String value) {
        if (value == null || value.isBlank()) return MissingNode.getInstance();
        try {
            return fit.iuh.modules.evidence.PublicFeedback.clean(json.readTree(value));
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Cannot decode interview audit payload", ex);
        }
    }

    private static Map<String, String> indexSkillNames(JsonNode snapshot) {
        var map = new HashMap<String, String>();
        for (JsonNode s : snapshot.path("skills")) {
            String id = text(s, "jd_skill_id");
            String name = text(s, "jd_skill_name");
            if (id != null && name != null) map.put(id, name);
        }
        return map;
    }

    private static String formatSkillDisplay(String skillId, Map<String, String> skillNames) {
        if (skillId == null) return null;
        String mapped = skillNames.get(skillId);
        if (mapped != null) return mapped;
        if ("behavioral_competency".equalsIgnoreCase(skillId)) return "Kỹ năng hành vi (STAR)";
        return skillId;
    }

    private static Map<String, JsonNode> indexByKey(JsonNode array, String key) {
        var map = new LinkedHashMap<String, JsonNode>();
        if (array.isArray()) {
            for (JsonNode node : array) {
                String id = text(node, key);
                if (id != null) map.put(id, node);
            }
        }
        return map;
    }

    private JsonNode indexByKeyNode(JsonNode array, String key) {
        var obj = json.createObjectNode();
        if (array.isArray()) {
            for (JsonNode node : array) {
                String id = text(node, key);
                if (id != null) obj.set(id, node);
            }
        }
        return obj;
    }

    private static String formatFinding(JsonNode finding, InterviewAuditPrivacy privacy) {
        String stmt = privacy.redactNeutral(text(finding, "statement"));
        String quote = privacy.redactCandidate(text(finding, "cv_quote"));
        if (quote == null) return Objects.toString(stmt, "");
        return Objects.toString(stmt, "") + " [CV: \"" + quote + "\"]";
    }

    private static String translateRequirementKind(String kind) {
        if ("REQUIRED".equalsIgnoreCase(kind)) return "Bắt buộc";
        if ("OPTIONAL".equalsIgnoreCase(kind)) return "Ưu tiên";
        return "Yêu cầu";
    }

    private static String translateCvReviewStatus(String status) {
        if (status == null) return "";
        return switch (status.toUpperCase(Locale.ROOT)) {
            case "SUPPORTED" -> "CV có bằng chứng";
            case "PARTIAL" -> "CV mới nêu một phần";
            case "NEEDS_VERIFICATION" -> "Cần hỏi xác minh";
            case "UNAVAILABLE" -> "Chưa đánh giá được";
            default -> status;
        };
    }

    private static String formatNum(double value) {
        return value == Math.rint(value) ? String.valueOf((long) value) : String.format(Locale.US, "%.1f", value);
    }

    private static List<String> strings(JsonNode array, InterviewAuditPrivacy privacy, boolean candidateScoped) {
        if (!array.isArray() || array.isEmpty()) return List.of();
        var list = new ArrayList<String>();
        for (JsonNode item : array) {
            if (item.isTextual() && !item.asText().isBlank()) {
                String val = item.asText();
                list.add(candidateScoped ? privacy.redactCandidate(val) : privacy.redactNeutral(val));
            }
        }
        return list;
    }

    private static String text(JsonNode node, String field) {
        var value = node.path(field);
        return value.isTextual() && !value.asText().isBlank() ? value.asText() : null;
    }

    private static Double dbl(JsonNode node, String field) {
        var value = node.path(field);
        return value.isNumber() ? value.doubleValue() : null;
    }

    private static Integer integer(JsonNode node, String field) {
        var value = node.path(field);
        return value.isIntegralNumber() && value.canConvertToInt() ? value.intValue() : null;
    }

    private static Boolean bool(JsonNode node, String field) {
        var value = node.path(field);
        return value.isBoolean() ? value.booleanValue() : null;
    }

    private static String first(String primary, String fallback) {
        return primary != null && !primary.isBlank() ? primary : fallback;
    }

    private static Integer firstInt(Integer primary, Integer fallback) {
        return primary != null ? primary : fallback;
    }

    private static Boolean firstBool(Boolean primary, Boolean fallback) {
        return primary != null ? primary : fallback;
    }

    private static Integer difficulty(JsonNode definition, JsonNode report) {
        return firstInt(integer(definition, "target_difficulty"), integer(report, "target_difficulty"));
    }

    private static boolean differs(JsonNode source, JsonNode other, String... fields) {
        for (String key : fields)
            if (source.hasNonNull(key) && other.hasNonNull(key) && !source.path(key).equals(other.path(key))) return true;
        return false;
    }

    private static boolean needsReview(JsonNode turn, JsonNode visible, List<EvidenceItem> items) {
        if (!turn.hasNonNull("variant_id")) return false;
        return differs(turn, visible, "question_depth", "question_difficulty", "evidence_role", "variant_id")
                || items.stream().anyMatch(e -> !java.util.Objects.equals(e.questionDepth(), integer(turn, "question_depth"))
                || !java.util.Objects.equals(e.questionDifficulty(), integer(turn, "question_difficulty"))
                || !java.util.Objects.equals(e.depthRole(), text(turn, "evidence_role"))
                || !java.util.Objects.equals(e.variantId(), text(turn, "variant_id")));
    }

    private record TurnSource(JsonNode node, boolean pending) {}
}

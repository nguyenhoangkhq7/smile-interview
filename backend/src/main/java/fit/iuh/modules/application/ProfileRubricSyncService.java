package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import fit.iuh.modules.application.AnalysisEnums.*;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.*;
import java.util.function.BiConsumer;

/**
 * Synchronizes normalized 3NF analysis and unified rubric/blueprint tables from CV-JD skill-gap
 * analysis and Evidence V2 blueprint payloads within the same DB transaction.
 */
@Service
@RequiredArgsConstructor
public class ProfileRubricSyncService {

    private final ApplicationProfileRepository profiles;
    private final ProfileCvSkillRepository cvSkills;
    private final ProfileSourceChecks sourceChecks;
    private final ProfileEligibilityConditionRepository eligibilityConditions;
    private final ProfileSkillRepository skills;
    private final ProfileSkillTaskRepository skillTasks;
    private final ProfileSkillTaskCvFindingRepository taskCvFindings;
    private final ProfileEvidenceTextRepository evidenceTexts;

    @Transactional
    public void syncAnalysis(UUID profileId, String inputKey, long runtimeRevision,
                             JsonNode skillsArray, JsonNode reportNode) {
        syncAnalysis(profileId, inputKey, runtimeRevision, skillsArray, reportNode, UUID.randomUUID());
    }

    @Transactional
    public void syncAnalysis(UUID profileId, String inputKey, long runtimeRevision,
                             JsonNode skillsArray, JsonNode reportNode, UUID version) {
        if (profileId == null) return;

        // Write the report header before the guarded child rows.
        ApplicationProfile profile = profiles.lockById(profileId).orElseThrow();
        ProfileAnalysisReport report = profile.getAnalysisReport() == null
                ? new ProfileAnalysisReport()
                : profile.getAnalysisReport();
        applyReportHeader(report, inputKey, runtimeRevision, reportNode);
        report.setVersion(version);
        profile.setAnalysisReport(report);
        profiles.flush();

        // 2. Replace child analysis collections cleanly (delete skills first to release FK to cv_skills).
        skills.deleteByApplicationProfileId(profileId);
        cvSkills.deleteByApplicationProfileId(profileId);
        eligibilityConditions.deleteByApplicationProfileId(profileId);

        // 3. Persist CV skills and eligibility conditions from reportNode.
        Map<String, ProfileCvSkill> cvSkillsByCode = persistCvSkills(profileId, reportNode);
        persistEligibility(profileId, reportNode);
        sourceChecks.replace(profileId, reportNode);

        // 4. Persist JD profile skills, per-skill scoring factors, evidence spans, and tasks.
        JsonNode scoringSkills = reportNode == null ? null : reportNode.path("scoring").path("skills");
        persistSkills(profileId, skillsArray, scoringSkills, cvSkillsByCode);
    }

    @Transactional(readOnly = true)
    public boolean hasAnalysis(UUID profileId) {
        return profileId != null && profiles.existsByIdAndAnalysisReportAnalyzedAtIsNotNull(profileId);
    }

    @Transactional(readOnly = true)
    public Optional<ProfileAnalysisReport> findReport(UUID profileId) {
        return profileId == null ? Optional.empty() : profiles.findAnalysisReport(profileId);
    }

    @Transactional(readOnly = true)
    public ObjectNode reconstructReportNode(UUID profileId) {
        if (profileId == null) return null;
        Optional<ProfileAnalysisReport> found = profiles.findAnalysisReport(profileId);
        if (found.isEmpty()) return null;

        ProfileAnalysisReport report = found.get();
        ObjectNode node = JsonNodeFactory.instance.objectNode();
        if (report.getMatchingScore() != null) {
            node.put("matching_score", report.getMatchingScore().doubleValue());
        }
        node.put("degraded", report.isDegraded());

        // Reconstruct cv_skills[]
        List<ProfileCvSkill> cvRows = cvSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId);
        if (!cvRows.isEmpty()) {
            List<UUID> cvIds = cvRows.stream().map(ProfileCvSkill::getId).toList();
            Map<UUID, List<String>> cvSpansBySkill = new HashMap<>();
            for (ProfileEvidenceText ev : evidenceTexts.findByCvSkillIdInOrderByCvSkillIdAscSortOrderAscIdAsc(cvIds)) {
                cvSpansBySkill.computeIfAbsent(ev.getCvSkillId(), ignored -> new ArrayList<>()).add(ev.getContent());
            }
            ArrayNode cvArray = JsonNodeFactory.instance.arrayNode();
            for (ProfileCvSkill cv : cvRows) {
                ObjectNode item = JsonNodeFactory.instance.objectNode();
                item.put("skill_id", cv.getSkillCode());
                if (cv.getSkillName() != null) {
                    item.put("skill_name", cv.getSkillName());
                }
                item.put("type", cv.getSkillType() == null ? SkillExtractionType.EXPLICIT.dbValue() : cv.getSkillType().dbValue());
                ArrayNode spans = JsonNodeFactory.instance.arrayNode();
                for (String span : cvSpansBySkill.getOrDefault(cv.getId(), List.of())) {
                    spans.add(span);
                }
                item.set("evidence_spans", spans);
                cvArray.add(item);
            }
            node.set("cv_skills", cvArray);
        }

        // Reconstruct eligibility
        List<ProfileEligibilityCondition> conditions =
                eligibilityConditions.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId);
        if (report.getEligibilityState() != null || !conditions.isEmpty()) {
            ObjectNode eligibility = JsonNodeFactory.instance.objectNode();
            if (report.getEligibilityState() != null) {
                eligibility.put("state", report.getEligibilityState().dbValue());
            }
            List<UUID> condIds = conditions.stream().map(ProfileEligibilityCondition::getId).toList();
            Map<UUID, List<String>> quotesByCond = new HashMap<>();
            if (!condIds.isEmpty()) {
                for (ProfileEvidenceText quote :
                        evidenceTexts.findByEligibilityConditionIdInOrderByEligibilityConditionIdAscSortOrderAscIdAsc(condIds)) {
                    quotesByCond.computeIfAbsent(quote.getEligibilityConditionId(), ignored -> new ArrayList<>())
                            .add(quote.getContent());
                }
            }
            ArrayNode results = JsonNodeFactory.instance.arrayNode();
            for (ProfileEligibilityCondition cond : conditions) {
                ObjectNode item = JsonNodeFactory.instance.objectNode();
                item.put("condition_id", cond.getConditionCode());
                item.put("type", cond.getConditionType().dbValue());
                item.put("priority", cond.getPriority().dbValue());
                item.put("jd_quote", cond.getJdQuote());
                ArrayNode quotes = JsonNodeFactory.instance.arrayNode();
                for (String q : quotesByCond.getOrDefault(cond.getId(), List.of())) {
                    quotes.add(q);
                }
                item.set("cv_quotes", quotes);
                item.put("status", cond.getStatus().dbValue());
                item.put("reason", cond.getReason());
                results.add(item);
            }
            eligibility.set("results", results);
            node.set("eligibility", eligibility);
        }

        ArrayNode supplemental = sourceChecks.read(profileId);
        if (!supplemental.isEmpty()) node.set("source_checks", supplemental);

        // Reconstruct scoring
        List<ProfileSkill> skillRows = skills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId);
        ObjectNode skillScores = JsonNodeFactory.instance.objectNode();
        for (ProfileSkill row : skillRows) {
            if (hasScoreFactors(row)) {
                ObjectNode factors = JsonNodeFactory.instance.objectNode();
                putNullableDouble(factors, "estimated", row.getEstimatedProficiency());
                putNullableDouble(factors, "similarity", row.getSemanticSimilarity());
                putNullableDouble(factors, "transfer", row.getTransferScore());
                putNullableDouble(factors, "gap", row.getGapMagnitude());
                putNullableDouble(factors, "coverage", row.getCoverageScore());
                skillScores.set(row.getSkillCode(), factors);
            }
        }
        if (report.getScoringMethod() != null
                || report.getScoringWeightTotal() != null
                || report.getScoringWeightedCoverage() != null
                || !skillScores.isEmpty()) {
            ObjectNode scoring = JsonNodeFactory.instance.objectNode();
            if (report.getScoringMethod() != null) {
                scoring.put("method", report.getScoringMethod().name());
            }
            if (report.getScoringWeightTotal() != null) {
                scoring.put("weight_total", report.getScoringWeightTotal().doubleValue());
            }
            if (report.getScoringWeightedCoverage() != null) {
                scoring.put("weighted_coverage", report.getScoringWeightedCoverage().doubleValue());
            }
            scoring.set("skills", skillScores);
            node.set("scoring", scoring);
        }

        return node;
    }

    @Transactional(readOnly = true)
    public String reconstructReportJson(UUID profileId) {
        ObjectNode node = reconstructReportNode(profileId);
        return node == null ? null : node.toString();
    }

    @Transactional(readOnly = true)
    public ArrayNode reconstructSkillsNode(UUID profileId) {
        if (profileId == null) return JsonNodeFactory.instance.arrayNode();
        return reconstructSkillsNode(skills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId));
    }

    @Transactional(readOnly = true)
    public ArrayNode reconstructSkillsNode(List<ProfileSkill> rows) {
        ArrayNode array = JsonNodeFactory.instance.arrayNode();
        reconstructSkills(rows, (row, node) -> array.add(node));
        return array;
    }

    @Transactional(readOnly = true)
    public Map<UUID, ArrayNode> reconstructSkillsByProfile(Collection<UUID> profileIds) {
        if (profileIds.isEmpty()) return Map.of();
        var byProfile = new HashMap<UUID, ArrayNode>();
        var rows = skills.findByApplicationProfileIdInOrderBySortOrderAscIdAsc(profileIds);
        reconstructSkills(rows, (row, node) -> byProfile.computeIfAbsent(
                row.getApplicationProfileId(), id -> JsonNodeFactory.instance.arrayNode()).add(node));
        return byProfile;
    }

    private void reconstructSkills(List<ProfileSkill> rows, BiConsumer<ProfileSkill, ObjectNode> append) {
        if (rows == null || rows.isEmpty()) return;

        List<UUID> skillIds = rows.stream().map(ProfileSkill::getId).toList();
        List<UUID> matchedCvSkillIds = rows.stream()
                .map(ProfileSkill::getMatchedCvSkillId)
                .filter(Objects::nonNull)
                .distinct()
                .toList();
        Map<UUID, ProfileCvSkill> cvSkillById = new HashMap<>();
        Map<UUID, List<String>> cvSpansByCvSkill = new HashMap<>();
        if (!matchedCvSkillIds.isEmpty()) {
            for (ProfileCvSkill cv : cvSkills.findAllById(matchedCvSkillIds)) {
                cvSkillById.put(cv.getId(), cv);
            }
            for (ProfileEvidenceText ev :
                    evidenceTexts.findByCvSkillIdInOrderByCvSkillIdAscSortOrderAscIdAsc(matchedCvSkillIds)) {
                cvSpansByCvSkill.computeIfAbsent(ev.getCvSkillId(), ignored -> new ArrayList<>()).add(ev.getContent());
            }
        }
        Map<UUID, List<String>> jdSpansBySkill = new HashMap<>();
        for (ProfileEvidenceText ev :
                evidenceTexts.findByProfileSkillIdInOrderByProfileSkillIdAscSortOrderAscIdAsc(skillIds)) {
            jdSpansBySkill.computeIfAbsent(ev.getProfileSkillId(), ignored -> new ArrayList<>()).add(ev.getContent());
        }

        List<ProfileSkillTask> allTasks =
                skillTasks.findByProfileSkillIdInOrderByProfileSkillIdAscSortOrderAscIdAsc(skillIds);
        Map<UUID, List<ProfileSkillTask>> tasksBySkill = new HashMap<>();
        List<UUID> taskIds = new ArrayList<>(allTasks.size());
        for (ProfileSkillTask task : allTasks) {
            tasksBySkill.computeIfAbsent(task.getProfileSkillId(), ignored -> new ArrayList<>()).add(task);
            taskIds.add(task.getId());
        }

        Map<UUID, List<String>> taskSpansByTask = new HashMap<>();
        Map<UUID, List<String>> taskOutcomesByTask = new HashMap<>();
        Map<UUID, List<String>> taskVerificationsByTask = new HashMap<>();
        Map<UUID, List<ProfileSkillTaskCvFinding>> taskFindingsByTask = new HashMap<>();
        if (!taskIds.isEmpty()) {
            for (ProfileEvidenceText item :
                    evidenceTexts.findBySkillTaskIdInOrderBySkillTaskIdAscKindAscSortOrderAscIdAsc(taskIds)) {
                var byTask = switch (item.getKind()) {
                    case TASK_EVIDENCE -> taskSpansByTask;
                    case TASK_OUTCOME -> taskOutcomesByTask;
                    case TASK_VERIFY -> taskVerificationsByTask;
                    default -> null;
                };
                if (byTask != null) {
                    byTask.computeIfAbsent(item.getSkillTaskId(), ignored -> new ArrayList<>()).add(item.getContent());
                }
            }
            for (ProfileSkillTaskCvFinding finding :
                    taskCvFindings.findBySkillTaskIdInOrderBySkillTaskIdAscSortOrderAscIdAsc(taskIds)) {
                taskFindingsByTask.computeIfAbsent(finding.getSkillTaskId(), ignored -> new ArrayList<>()).add(finding);
            }
        }

        for (ProfileSkill row : rows) {
            ObjectNode node = JsonNodeFactory.instance.objectNode();
            node.put("jd_skill_id", row.getSkillCode());
            node.put("jd_skill_name", row.getSkillName());
            ProfileCvSkill matchedCv = row.getMatchedCvSkillId() == null ? null : cvSkillById.get(row.getMatchedCvSkillId());
            if (matchedCv != null && matchedCv.getSkillName() != null) {
                node.put("matched_cv_skill_name", matchedCv.getSkillName());
            }
            SemanticAlignment alignment = row.getSemanticAlignment() == null
                    ? SemanticAlignment.MISSING : row.getSemanticAlignment();
            node.put("semantic_alignment", alignment.name());
            if (matchedCv != null) {
                node.put("matched_cv_skill_id", matchedCv.getSkillCode());
            }
            if (row.getPriority() != null) {
                node.put("priority", row.getPriority().doubleValue());
            }
            if (row.getRequiredProficiency() != null) {
                node.put("required_proficiency", row.getRequiredProficiency().doubleValue());
            }
            ArrayNode cvSpans = JsonNodeFactory.instance.arrayNode();
            if (alignment != SemanticAlignment.MISSING && matchedCv != null) {
                for (String span : cvSpansByCvSkill.getOrDefault(matchedCv.getId(), List.of())) {
                    cvSpans.add(span);
                }
            }
            node.set("cv_evidence_spans", cvSpans);
            if (row.getContextJob() != null) {
                node.put("context_job", row.getContextJob());
            }
            if (row.getImportanceWeight() != null) {
                node.put("importance_weight", row.getImportanceWeight().doubleValue());
            }
            List<String> jdSpans = jdSpansBySkill.getOrDefault(row.getId(), List.of());
            if (!jdSpans.isEmpty()) {
                ArrayNode jdArray = JsonNodeFactory.instance.arrayNode();
                for (String span : jdSpans) {
                    jdArray.add(span);
                }
                node.set("jd_evidence_spans", jdArray);
            }
            if (row.getJdTaskCoverage() != null) {
                node.put("jd_task_coverage", row.getJdTaskCoverage().name());
            }
            ArrayNode tasksArray = JsonNodeFactory.instance.arrayNode();
            for (ProfileSkillTask task : tasksBySkill.getOrDefault(row.getId(), List.of())) {
                ObjectNode taskNode = JsonNodeFactory.instance.objectNode();
                taskNode.put("task_id", task.getTaskCode() == null ? "" : task.getTaskCode());
                ArrayNode spans = JsonNodeFactory.instance.arrayNode();
                for (String span : taskSpansByTask.getOrDefault(task.getId(), List.of())) {
                    spans.add(span);
                }
                taskNode.set("evidence_spans", spans);
                if (task.getRequiredLevel() != null) {
                    taskNode.put("required_level", task.getRequiredLevel().doubleValue());
                }
                taskNode.put("requirement_kind",
                        task.getRequirementKind() == null ? TaskRequirementKind.UNSPECIFIED.name() : task.getRequirementKind().name());
                taskNode.put("level_basis",
                        task.getLevelBasis() == null ? TaskLevelBasis.INFERRED.name() : task.getLevelBasis().name());
                List<String> outcomes = taskOutcomesByTask.getOrDefault(task.getId(), List.of());
                if (!outcomes.isEmpty()) {
                    ArrayNode outArray = JsonNodeFactory.instance.arrayNode();
                    for (String out : outcomes) {
                        outArray.add(out);
                    }
                    taskNode.set("source_outcomes", outArray);
                }
                if (task.getSourceStart() != null) {
                    taskNode.put("source_start", task.getSourceStart());
                }
                if (task.getCvReviewStatus() != null) {
                    ObjectNode reviewNode = JsonNodeFactory.instance.objectNode();
                    reviewNode.put("status", task.getCvReviewStatus().name());
                    if (task.getCvSuggestion() != null) {
                        reviewNode.put("cv_suggestion", task.getCvSuggestion());
                    }
                    ArrayNode findingsArray = JsonNodeFactory.instance.arrayNode();
                    for (ProfileSkillTaskCvFinding finding :
                            taskFindingsByTask.getOrDefault(task.getId(), List.of())) {
                        ObjectNode findingNode = JsonNodeFactory.instance.objectNode();
                        findingNode.put("kind", finding.getFindingKind().name());
                        findingNode.put("statement", finding.getStatement());
                        findingNode.put("cv_quote", finding.getCvQuote());
                        findingsArray.add(findingNode);
                    }
                    reviewNode.set("evidence", findingsArray);
                    ArrayNode verifyArray = JsonNodeFactory.instance.arrayNode();
                    for (String verifyItem : taskVerificationsByTask.getOrDefault(task.getId(), List.of())) {
                        verifyArray.add(verifyItem);
                    }
                    reviewNode.set("needs_verification", verifyArray);
                    taskNode.set("cv_review", reviewNode);
                }
                tasksArray.add(taskNode);
            }
            node.set("job_tasks", tasksArray);
            append.accept(row, node);
        }
    }

    @Transactional
    public boolean savePrewarmedBlueprintIfAbsent(UUID profileId, JsonNode blueprint) {
        return profiles.savePrewarmedBlueprintIfAbsent(profileId, blueprint.toString()) > 0;
    }

    @Transactional
    public int bindInterviewBlueprint(UUID profileId, JsonNode snapshot) {
        return profiles.bindInterviewBlueprint(profileId, snapshot.toString());
    }

    public String readRevision(UUID profileId, int revision) {
        return profiles.readRevision(profileId, revision);
    }

    @Transactional
    public int publishRevision(ApplicationProfile profile, JsonNode blueprint) {
        return profiles.publishRevision(profile.getId(), profile.getBlueprintRevision(),
                profile.getAnalysisReport().getVersion(), blueprint.toString());
    }

    public static BigDecimal extractMatchingScore(JsonNode gapReport) {
        if (gapReport == null || !gapReport.path("matching_score").isNumber()) return null;
        BigDecimal value = BigDecimal.valueOf(gapReport.path("matching_score").asDouble()).setScale(4, RoundingMode.HALF_UP);
        if (value.compareTo(BigDecimal.ZERO) < 0 || value.compareTo(BigDecimal.ONE) > 0) return null;
        return value;
    }

    public static boolean extractDegraded(JsonNode gapReport) {
        return gapReport != null && gapReport.path("degraded").asBoolean(false);
    }

    private void applyReportHeader(ProfileAnalysisReport report, String inputKey, long runtimeRevision, JsonNode reportNode) {
        report.setMatchingScore(extractMatchingScore(reportNode));
        report.setDegraded(extractDegraded(reportNode));
        JsonNode scoring = reportNode == null ? null : reportNode.path("scoring");
        report.setScoringMethod(scoring == null ? null : ScoringMethod.parseNullable(scoring.path("method").asText(null)));
        report.setScoringWeightTotal(scoring == null ? null : decimal(scoring.path("weight_total"), 4, BigDecimal.ZERO, null));
        report.setScoringWeightedCoverage(scoring == null ? null : decimal(scoring.path("weighted_coverage"), 4, BigDecimal.ZERO, null));
        JsonNode eligibility = reportNode == null ? null : reportNode.path("eligibility");
        report.setEligibilityState(eligibility == null ? null : EligibilityState.parseNullable(eligibility.path("state").asText(null)));
        if (inputKey != null) {
            report.setInputKey(clip(inputKey, 64));
        }
        report.setRuntimeRevision(runtimeRevision);
        report.setAnalyzedAt(Instant.now());
    }

    private Map<String, ProfileCvSkill> persistCvSkills(UUID profileId, JsonNode reportNode) {
        Map<String, ProfileCvSkill> savedByCode = new LinkedHashMap<>();
        if (reportNode == null || !reportNode.path("cv_skills").isArray()) return savedByCode;

        List<ProfileCvSkill> skillEntities = new ArrayList<>();
        List<ProfileEvidenceText> evidenceEntities = new ArrayList<>();
        int index = 0;
        for (JsonNode entry : reportNode.path("cv_skills")) {
            if (!entry.isObject()) continue;
            String code = clip(entry.path("skill_id").asText("").strip(), 128);
            if (code.isEmpty() || savedByCode.containsKey(code)) continue;
            String name = blankToNull(clip(entry.path("skill_name").asText(""), 255));
            SkillExtractionType type = SkillExtractionType.parseOrDefault(entry.path("type").asText("explicit"));

            UUID id = UUID.randomUUID();
            ProfileCvSkill entity = ProfileCvSkill.builder()
                    .id(id)
                    .applicationProfileId(profileId)
                    .skillCode(code)
                    .skillName(name)
                    .skillType(type)
                    .sortOrder(index++)
                    .build();
            savedByCode.put(code, entity);
            skillEntities.add(entity);

            int spanIdx = 0;
            for (JsonNode span : entry.path("evidence_spans")) {
                if (span.isTextual() && !span.asText().isBlank()) {
                    evidenceEntities.add(ProfileEvidenceText.builder()
                            .id(UUID.randomUUID())
                            .cvSkillId(id)
                            .kind(ProfileEvidenceText.Kind.CV_SKILL)
                            .content(span.asText())
                            .sortOrder(spanIdx++)
                            .build());
                }
            }
        }
        if (!skillEntities.isEmpty()) {
            cvSkills.saveAllAndFlush(skillEntities);
        }
        if (!evidenceEntities.isEmpty()) {
            evidenceTexts.saveAllAndFlush(evidenceEntities);
        }
        return savedByCode;
    }

    private void persistEligibility(UUID profileId, JsonNode reportNode) {
        if (reportNode == null || !reportNode.path("eligibility").path("results").isArray()) return;

        Set<String> seenCodes = new HashSet<>();
        List<ProfileEligibilityCondition> conditionEntities = new ArrayList<>();
        List<ProfileEvidenceText> quoteEntities = new ArrayList<>();
        int index = 0;
        for (JsonNode entry : reportNode.path("eligibility").path("results")) {
            if (!entry.isObject()) continue;
            String code = clip(entry.path("condition_id").asText("").strip(), 64);
            if (code.isEmpty() || !seenCodes.add(code)) continue;

            UUID id = UUID.randomUUID();
            conditionEntities.add(ProfileEligibilityCondition.builder()
                    .id(id)
                    .applicationProfileId(profileId)
                    .conditionCode(code)
                    .conditionType(EligibilityConditionType.parseOrDefault(entry.path("type").asText(null)))
                    .priority(EligibilityPriority.parseOrDefault(entry.path("priority").asText(null)))
                    .jdQuote(entry.path("jd_quote").asText(""))
                    .status(EligibilityDecision.parseOrDefault(entry.path("status").asText(null)))
                    .reason(entry.path("reason").asText(""))
                    .sortOrder(index++)
                    .build());

            int quoteIdx = 0;
            for (JsonNode quote : entry.path("cv_quotes")) {
                if (quote.isTextual() && !quote.asText().isBlank()) {
                    quoteEntities.add(ProfileEvidenceText.builder()
                            .id(UUID.randomUUID())
                            .eligibilityConditionId(id)
                            .kind(ProfileEvidenceText.Kind.ELIGIBILITY_CV)
                            .content(quote.asText())
                            .sortOrder(quoteIdx++)
                            .build());
                }
            }
        }
        if (!conditionEntities.isEmpty()) {
            eligibilityConditions.saveAllAndFlush(conditionEntities);
        }
        if (!quoteEntities.isEmpty()) {
            evidenceTexts.saveAllAndFlush(quoteEntities);
        }
    }

    private List<ProfileSkill> persistSkills(UUID profileId, JsonNode skillsArray,
                                             JsonNode scoringSkills,
                                             Map<String, ProfileCvSkill> cvSkillsByCode) {
        if (skillsArray == null || !skillsArray.isArray()) return List.of();

        Set<String> seen = new HashSet<>();
        List<ProfileSkill> saved = new ArrayList<>();
        List<ProfileCvSkill> stubCvSkills = new ArrayList<>();
        List<ProfileEvidenceText> stubCvSkillEvidences = new ArrayList<>();
        List<ProfileEvidenceText> evidenceEntities = new ArrayList<>();
        List<ProfileSkillTask> taskEntities = new ArrayList<>();
        List<ProfileSkillTaskCvFinding> taskFindingEntities = new ArrayList<>();
        List<ProfileEvidenceText> taskTextEntities = new ArrayList<>();
        int nextCvSortOrder = cvSkillsByCode.size();

        int index = 0;
        for (JsonNode entry : skillsArray) {
            if (!entry.isObject()) continue;
            String code = clip(entry.path("jd_skill_id").asText("").strip(), 128);
            if (code.isEmpty() || !seen.add(code)) continue;
            String name = clip(firstNonBlank(entry.path("jd_skill_name").asText(""), code.replace('_', ' ')), 255);
            String matchedCode = blankToNull(clip(entry.path("matched_cv_skill_id").asText(""), 128));
            String matchedName = blankToNull(clip(entry.path("matched_cv_skill_name").asText(""), 255));
            ProfileCvSkill matchedCv = matchedCode == null ? null : cvSkillsByCode.get(matchedCode);
            if (matchedCode != null && matchedCv == null) {
                UUID stubId = UUID.randomUUID();
                matchedCv = ProfileCvSkill.builder()
                        .id(stubId)
                        .applicationProfileId(profileId)
                        .skillCode(matchedCode)
                        .skillName(matchedName)
                        .skillType(SkillExtractionType.EXPLICIT)
                        .sortOrder(nextCvSortOrder++)
                        .build();
                cvSkillsByCode.put(matchedCode, matchedCv);
                stubCvSkills.add(matchedCv);
                int stubSpanIdx = 0;
                for (JsonNode span : entry.path("cv_evidence_spans")) {
                    if (span.isTextual() && !span.asText().isBlank()) {
                        stubCvSkillEvidences.add(ProfileEvidenceText.builder()
                                .id(UUID.randomUUID())
                                .cvSkillId(stubId)
                                .kind(ProfileEvidenceText.Kind.CV_SKILL)
                                .content(span.asText())
                                .sortOrder(stubSpanIdx++)
                                .build());
                    }
                }
            }
            SemanticAlignment alignment = SemanticAlignment.parseOrDefault(entry.path("semantic_alignment").asText("MISSING"));
            BigDecimal requiredProf = decimal(entry.path("required_proficiency"), 2, null, null);
            BigDecimal importance = decimal(entry.path("importance_weight"), 4, BigDecimal.ZERO, BigDecimal.ONE);
            if (importance == null) importance = new BigDecimal("0.5000");
            BigDecimal priority = decimal(entry.path("priority"), 4, null, null);
            String contextJob = blankToNull(entry.path("context_job").asText(null));
            JdTaskCoverage coverage = JdTaskCoverage.parseNullable(entry.path("jd_task_coverage").asText(null));

            ProfileSkill entity = ProfileSkill.builder()
                    .id(UUID.randomUUID())
                    .applicationProfileId(profileId)
                    .skillCode(code)
                    .build();
            entity.setSkillName(name);
            entity.setMatchedCvSkillId(matchedCv == null ? null : matchedCv.getId());
            entity.setSemanticAlignment(alignment);
            entity.setRequiredProficiency(requiredProf);
            entity.setImportanceWeight(importance);
            entity.setPriority(priority);
            entity.setContextJob(contextJob);
            entity.setJdTaskCoverage(coverage);
            if (scoringSkills != null && scoringSkills.isObject()) {
                applyScoreFactors(entity, scoringSkills.path(code));
            }
            entity.setSortOrder(index++);
            saved.add(entity);

            int jdIdx = 0;
            for (JsonNode span : entry.path("jd_evidence_spans")) {
                if (span.isTextual() && !span.asText().isBlank()) {
                    evidenceEntities.add(ProfileEvidenceText.builder()
                            .id(UUID.randomUUID())
                            .profileSkillId(entity.getId())
                            .kind(ProfileEvidenceText.Kind.SKILL_JD)
                            .content(span.asText())
                            .sortOrder(jdIdx++)
                            .build());
                }
            }

            int taskIdx = 0;
            for (JsonNode taskNode : entry.path("job_tasks")) {
                if (!taskNode.isObject()) continue;
                UUID taskId = UUID.randomUUID();
                String taskCode = clip(taskNode.path("task_id").asText(""), 128);
                BigDecimal reqLevel = decimal(taskNode.path("required_level"), 2, BigDecimal.ONE, BigDecimal.valueOf(5));
                TaskRequirementKind reqKind = TaskRequirementKind.parseOrDefault(taskNode.path("requirement_kind").asText(null));
                TaskLevelBasis levelBasis = TaskLevelBasis.parseOrDefault(taskNode.path("level_basis").asText(null));
                Integer sourceStart = taskNode.hasNonNull("source_start") && taskNode.path("source_start").isInt()
                        && taskNode.path("source_start").asInt() >= 0
                        ? taskNode.path("source_start").asInt()
                        : null;

                JsonNode reviewNode = taskNode.path("cv_review");
                TaskCvReviewStatus reviewStatus = reviewNode.isObject()
                        ? TaskCvReviewStatus.parseOrDefault(reviewNode.path("status").asText(null))
                        : null;

                taskEntities.add(ProfileSkillTask.builder()
                        .id(taskId)
                        .profileSkillId(entity.getId())
                        .taskCode(taskCode)
                        .requiredLevel(reqLevel)
                        .requirementKind(reqKind)
                        .levelBasis(levelBasis)
                        .sourceStart(sourceStart)
                        .cvReviewStatus(reviewStatus)
                        .cvSuggestion(blankToNull(reviewNode.path("cv_suggestion").asText(null)))
                        .sortOrder(taskIdx++)
                        .build());

                if (reviewNode.isObject()) {
                    int findingIdx = 0;
                    for (JsonNode finding : reviewNode.path("evidence")) {
                        if (!finding.isObject()) continue;
                        String statement = finding.path("statement").asText("").strip();
                        String cvQuote = finding.path("cv_quote").asText("").strip();
                        if (statement.isEmpty() || cvQuote.isEmpty()) continue;
                        taskFindingEntities.add(ProfileSkillTaskCvFinding.builder()
                                .id(UUID.randomUUID())
                                .skillTaskId(taskId)
                                .findingKind(TaskCvFindingKind.parseOrDefault(finding.path("kind").asText(null)))
                                .statement(statement)
                                .cvQuote(cvQuote)
                                .sortOrder(findingIdx++)
                                .build());
                    }
                    int verifyIdx = 0;
                    for (JsonNode verify : reviewNode.path("needs_verification")) {
                        if (verify.isTextual() && !verify.asText().isBlank()) {
                            taskTextEntities.add(ProfileEvidenceText.builder()
                                    .id(UUID.randomUUID())
                                    .skillTaskId(taskId)
                                    .kind(ProfileEvidenceText.Kind.TASK_VERIFY)
                                    .content(verify.asText().strip())
                                    .sortOrder(verifyIdx++)
                                    .build());
                        }
                    }
                }

                int spanIdx = 0;
                for (JsonNode span : taskNode.path("evidence_spans")) {
                    if (span.isTextual() && !span.asText().isBlank()) {
                        taskTextEntities.add(ProfileEvidenceText.builder()
                                .id(UUID.randomUUID())
                                .skillTaskId(taskId)
                                .kind(ProfileEvidenceText.Kind.TASK_EVIDENCE)
                                .content(span.asText())
                                .sortOrder(spanIdx++)
                                .build());
                    }
                }
                int outIdx = 0;
                for (JsonNode out : taskNode.path("source_outcomes")) {
                    if (out.isTextual() && !out.asText().isBlank()) {
                        taskTextEntities.add(ProfileEvidenceText.builder()
                                .id(UUID.randomUUID())
                                .skillTaskId(taskId)
                                .kind(ProfileEvidenceText.Kind.TASK_OUTCOME)
                                .content(out.asText())
                                .sortOrder(outIdx++)
                                .build());
                    }
                }
            }
        }

        if (!stubCvSkills.isEmpty()) {
            cvSkills.saveAllAndFlush(stubCvSkills);
        }
        if (!stubCvSkillEvidences.isEmpty()) {
            evidenceTexts.saveAllAndFlush(stubCvSkillEvidences);
        }
        if (!saved.isEmpty()) {
            saved = skills.saveAllAndFlush(saved);
        }
        if (!evidenceEntities.isEmpty()) {
            evidenceTexts.saveAllAndFlush(evidenceEntities);
        }
        if (!taskEntities.isEmpty()) {
            skillTasks.saveAllAndFlush(taskEntities);
        }
        if (!taskFindingEntities.isEmpty()) {
            taskCvFindings.saveAllAndFlush(taskFindingEntities);
        }
        if (!taskTextEntities.isEmpty()) {
            evidenceTexts.saveAllAndFlush(taskTextEntities);
        }
        return saved;
    }

    private static void applyScoreFactors(ProfileSkill skill, JsonNode factors) {
        if (factors == null || !factors.isObject()) {
            skill.setEstimatedProficiency(null);
            skill.setSemanticSimilarity(null);
            skill.setTransferScore(null);
            skill.setGapMagnitude(null);
            skill.setCoverageScore(null);
            return;
        }
        skill.setEstimatedProficiency(decimal(factors.path("estimated"), 4, null, null));
        skill.setSemanticSimilarity(decimal(factors.path("similarity"), 4, null, null));
        skill.setTransferScore(decimal(factors.path("transfer"), 4, null, null));
        skill.setGapMagnitude(decimal(factors.path("gap"), 4, null, null));
        skill.setCoverageScore(decimal(factors.path("coverage"), 4, null, null));
    }

    private static boolean hasScoreFactors(ProfileSkill row) {
        return row.getEstimatedProficiency() != null
                || row.getSemanticSimilarity() != null
                || row.getTransferScore() != null
                || row.getGapMagnitude() != null
                || row.getCoverageScore() != null;
    }

    private static void putNullableDouble(ObjectNode node, String key, BigDecimal value) {
        if (value == null) {
            node.putNull(key);
        } else {
            node.put(key, value.doubleValue());
        }
    }

    private static BigDecimal decimal(JsonNode node, int scale, BigDecimal min, BigDecimal max) {
        if (node == null || !node.isNumber()) return null;
        double raw = node.asDouble();
        if (!Double.isFinite(raw)) return null;
        BigDecimal value = BigDecimal.valueOf(raw).setScale(scale, RoundingMode.HALF_UP);
        if (min != null && value.compareTo(min) < 0) value = min.setScale(scale, RoundingMode.HALF_UP);
        if (max != null && value.compareTo(max) > 0) value = max.setScale(scale, RoundingMode.HALF_UP);
        return value;
    }

    private static String firstNonBlank(String... values) {
        for (String v : values) {
            if (v != null && !v.isBlank()) return v.strip();
        }
        return "";
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.strip();
    }

    private static String clip(String value, int max) {
        if (value == null) return "";
        return value.length() <= max ? value : value.substring(0, max);
    }
}

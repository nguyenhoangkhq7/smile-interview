package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.skillgap.dto.SkillGapDtos;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.*;

/**
 * Synchronizes normalized 3NF tables (profile_skills, profile_objectives, profile_criteria)
 * from CV-JD skill-gap analysis and Evidence V2 blueprint payloads within the same DB transaction.
 */
@Service
@RequiredArgsConstructor
public class ProfileRubricSyncService {
    private static final Set<String> PROMOTED_SKILL_FIELDS = Set.of(
            "jd_skill_id", "jd_skill_name", "matched_cv_skill_name", "semantic_alignment",
            "required_proficiency", "importance_weight", "priority", "context_job"
    );
    private static final Set<String> ALIGNMENTS = Set.of("MATCH", "PARTIAL", "MISSING");

    private final ApplicationProfileRepository profiles;
    private final ProfileSkillRepository skills;
    private final ProfileObjectiveRepository objectives;
    private final ProfileCriterionRepository criteria;
    private final EvidenceJson json;

    @Transactional
    public List<ProfileSkill> syncSkills(UUID profileId, JsonNode skillsArray) {
        if (profileId == null || skillsArray == null || !skillsArray.isArray()) {
            return List.of();
        }
        Map<String, ProfileSkill> existingByCode = new HashMap<>();
        for (ProfileSkill existing : skills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId)) {
            existingByCode.put(existing.getSkillCode(), existing);
        }
        Set<String> seen = new HashSet<>();
        List<ProfileSkill> saved = new ArrayList<>();
        int index = 0;
        for (JsonNode entry : skillsArray) {
            if (!entry.isObject()) continue;
            String code = clip(entry.path("jd_skill_id").asText("").strip(), 128);
            if (code.isEmpty() || !seen.add(code)) continue;
            String name = clip(firstNonBlank(entry.path("jd_skill_name").asText(""), code.replace('_', ' ')), 255);
            String matched = blankToNull(clip(entry.path("matched_cv_skill_name").asText(""), 255));
            String alignment = normalizeAlignment(entry.path("semantic_alignment").asText("MISSING"));
            BigDecimal requiredProf = decimal(entry.path("required_proficiency"), 2, null, null);
            BigDecimal importance = decimal(entry.path("importance_weight"), 4, BigDecimal.ZERO, BigDecimal.ONE);
            if (importance == null) importance = new BigDecimal("0.5000");
            BigDecimal priority = decimal(entry.path("priority"), 4, null, null);
            String contextJob = blankToNull(entry.path("context_job").asText(null));

            ObjectNode details = JsonNodeFactory.instance.objectNode();
            entry.fields().forEachRemaining(field -> {
                if (!PROMOTED_SKILL_FIELDS.contains(field.getKey())) {
                    details.set(field.getKey(), field.getValue());
                }
            });
            SkillGapDtos.removeLegacyTaskDescriptions(details);

            ProfileSkill entity = existingByCode.getOrDefault(code, ProfileSkill.builder()
                    .id(UUID.randomUUID())
                    .applicationProfileId(profileId)
                    .skillCode(code)
                    .build());
            entity.setSkillName(name);
            entity.setMatchedCvSkillName(matched);
            entity.setSemanticAlignment(alignment);
            entity.setRequiredProficiency(requiredProf);
            entity.setImportanceWeight(importance);
            entity.setPriority(priority);
            entity.setContextJob(contextJob);
            entity.setDetailsJson(details.toString());
            entity.setSortOrder(index++);
            saved.add(skills.save(entity));
        }
        return saved;
    }

    public ArrayNode reconstructSkillsNode(UUID profileId) {
        return reconstructSkillsNode(skills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId));
    }

    public ArrayNode reconstructSkillsNode(List<ProfileSkill> rows) {
        ArrayNode array = JsonNodeFactory.instance.arrayNode();
        if (rows == null) return array;
        for (ProfileSkill row : rows) {
            ObjectNode node = JsonNodeFactory.instance.objectNode();
            if (row.getDetailsJson() != null && !row.getDetailsJson().isBlank()) {
                JsonNode parsed = json.read(row.getDetailsJson());
                if (parsed.isObject()) {
                    parsed.fields().forEachRemaining(entry -> node.set(entry.getKey(), entry.getValue()));
                }
            }
            SkillGapDtos.removeLegacyTaskDescriptions(node);
            node.put("jd_skill_id", row.getSkillCode());
            node.put("jd_skill_name", row.getSkillName());
            if (row.getMatchedCvSkillName() != null) {
                node.put("matched_cv_skill_name", row.getMatchedCvSkillName());
            }
            node.put("semantic_alignment", row.getSemanticAlignment());
            if (row.getRequiredProficiency() != null) {
                node.put("required_proficiency", row.getRequiredProficiency().doubleValue());
            }
            if (row.getImportanceWeight() != null) {
                node.put("importance_weight", row.getImportanceWeight().doubleValue());
            }
            if (row.getPriority() != null) {
                node.put("priority", row.getPriority().doubleValue());
            }
            if (row.getContextJob() != null) {
                node.put("context_job", row.getContextJob());
            }
            array.add(node);
        }
        return array;
    }

    @Transactional
    public boolean savePrewarmedBlueprintIfAbsent(UUID profileId, JsonNode blueprint) {
        if (profiles.savePrewarmedBlueprintIfAbsent(profileId, blueprint.toString()) == 0) {
            return false;
        }
        syncBlueprint(profileId, blueprint);
        return true;
    }

    @Transactional
    public void syncBlueprint(UUID profileId, JsonNode blueprintNode) {
        if (profileId == null || blueprintNode == null || !blueprintNode.path("objectives").isArray()) {
            return;
        }
        Set<String> validSkillCodes = new HashSet<>();
        for (ProfileSkill s : skills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId)) {
            validSkillCodes.add(s.getSkillCode());
        }
        if (validSkillCodes.isEmpty()) return;

        Map<String, ProfileObjective> existingObjectives = new HashMap<>();
        for (ProfileObjective obj : objectives.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profileId)) {
            existingObjectives.put(obj.getObjectiveCode(), obj);
        }

        int objIndex = 0;
        Set<String> seenObj = new HashSet<>();
        for (JsonNode objNode : blueprintNode.path("objectives")) {
            if (!objNode.isObject()) continue;
            String skillCode = clip(objNode.path("skill_id").asText("").strip(), 128);
            String objCode = clip(objNode.path("objective_id").asText("").strip(), 128);
            if (skillCode.isEmpty() || objCode.isEmpty() || !validSkillCodes.contains(skillCode) || !seenObj.add(objCode)) {
                continue;
            }
            String claim = firstNonBlank(objNode.path("claim").asText(""), objCode);
            short targetDepth = clampDepth(objNode.path("target_depth").asInt(2));
            Short extensionDepth = objNode.hasNonNull("extension_depth") && objNode.path("extension_depth").isInt()
                    ? clampDepth(objNode.path("extension_depth").asInt())
                    : null;
            String fingerprint = blankToNull(clip(objNode.path("rubric_fingerprint").asText(""), 128));

            ProfileObjective objective = existingObjectives.getOrDefault(objCode, ProfileObjective.builder()
                    .id(UUID.randomUUID())
                    .applicationProfileId(profileId)
                    .skillCode(skillCode)
                    .objectiveCode(objCode)
                    .build());
            objective.setSkillCode(skillCode);
            objective.setClaim(claim);
            objective.setTargetDepth(targetDepth);
            objective.setExtensionDepth(extensionDepth);
            objective.setRubricFingerprint(fingerprint);
            objective.setSortOrder(objIndex++);
            objective = objectives.save(objective);

            Map<String, ProfileCriterion> existingCriteria = new HashMap<>();
            for (ProfileCriterion crit : criteria.findByProfileObjectiveIdOrderBySortOrderAscIdAsc(objective.getId())) {
                existingCriteria.put(crit.getCriterionCode(), crit);
            }
            int critIndex = 0;
            Set<String> seenCrit = new HashSet<>();
            for (JsonNode critNode : objNode.path("criteria")) {
                if (!critNode.isObject()) continue;
                String critCode = clip(critNode.path("criterion_id").asText("").strip(), 128);
                if (critCode.isEmpty() || !seenCrit.add(critCode)) continue;
                String description = firstNonBlank(critNode.path("description").asText(""), critCode);
                boolean essential = critNode.path("essential").asBoolean(true);

                ProfileCriterion criterion = existingCriteria.getOrDefault(critCode, ProfileCriterion.builder()
                        .id(UUID.randomUUID())
                        .profileObjectiveId(objective.getId())
                        .criterionCode(critCode)
                        .build());
                criterion.setDescription(description);
                criterion.setEssential(essential);
                criterion.setSortOrder(critIndex++);
                criteria.save(criterion);
            }
        }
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

    private static String normalizeAlignment(String raw) {
        if (raw == null) return "MISSING";
        String upper = raw.strip().toUpperCase(Locale.ROOT);
        return ALIGNMENTS.contains(upper) ? upper : "MISSING";
    }

    private static short clampDepth(int value) {
        return (short) Math.max(1, Math.min(4, value));
    }

    private static BigDecimal decimal(JsonNode node, int scale, BigDecimal min, BigDecimal max) {
        if (node == null || !node.isNumber()) return null;
        BigDecimal value = BigDecimal.valueOf(node.asDouble()).setScale(scale, RoundingMode.HALF_UP);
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

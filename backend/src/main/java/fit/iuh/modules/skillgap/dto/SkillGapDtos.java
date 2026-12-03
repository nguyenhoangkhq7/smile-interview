package fit.iuh.modules.skillgap.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import fit.iuh.modules.matching.dto.MatchingDtos.ExtractedSkillDto;
import fit.iuh.modules.matching.dto.EligibilityReportDto;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * DTOs for Contribution 2: Skill-Gap Detection Algorithm.
 */
public final class SkillGapDtos {

    private SkillGapDtos() {}

    public enum Phase { MATCHING, SKILL_GAPS }

    public record Progress(Phase phase, String step, JsonNode extraction) {
        public Progress(Phase phase, String step) { this(phase, step, null); }
    }

    public static void removeLegacyTaskDescriptions(JsonNode skill) {
        if (skill instanceof ObjectNode object && object.path("job_tasks") instanceof ArrayNode tasks) {
            ArrayNode copy = tasks.deepCopy();
            for (JsonNode task : copy) {
                if (task instanceof ObjectNode item) item.remove("description");
            }
            object.set("job_tasks", copy);
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record SkillGapResultDto(
            @JsonProperty("jd_skill_id") String jdSkillId,
            @JsonProperty("jd_skill_name") String jdSkillName,
            @JsonProperty("matched_cv_skill_name") String matchedCvSkillName,
            @JsonProperty("semantic_alignment") String semanticAlignment,
            @JsonProperty("matched_cv_skill_id") String matchedCvSkillId,
            @JsonProperty("priority") double priority,
            @JsonProperty("required_proficiency") double requiredProficiency,
            @JsonProperty("cv_evidence_spans") List<String> cvEvidenceSpans,
            @JsonProperty("context_job") String contextJob,
            @JsonProperty("importance_weight") double importanceWeight,
            @JsonInclude(JsonInclude.Include.NON_EMPTY)
            @JsonProperty("jd_evidence_spans") List<String> jdEvidenceSpans,
            @JsonInclude(JsonInclude.Include.NON_NULL)
            @JsonProperty("jd_task_coverage") String jdTaskCoverage,
            // Keep HTTP DTOs independent of Jackson 2/3 tree implementations.
            @JsonProperty("job_tasks") List<Map<String, Object>> jobTasks
    ) {
        public SkillGapResultDto {
            if (jobTasks != null) {
                jobTasks = jobTasks.stream().map(SkillGapDtos::withoutLegacyDescription).toList();
            }
        }
    }

    private static Map<String, Object> withoutLegacyDescription(Map<String, Object> task) {
        if (task == null || !task.containsKey("description")) return task;
        var copy = new LinkedHashMap<>(task);
        copy.remove("description");
        return copy;
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record SkillGapReportDto(
            @JsonProperty("matching_score") Double matchingScore,
            @JsonProperty("degraded") boolean degraded,
            @JsonInclude(JsonInclude.Include.NON_NULL)
            @JsonProperty("cv_skills") List<ExtractedSkillDto> cvSkills,
            @JsonInclude(JsonInclude.Include.NON_NULL)
            @JsonProperty("eligibility") EligibilityReportDto eligibility,
            @JsonInclude(JsonInclude.Include.NON_NULL)
            @JsonProperty("scoring") Map<String, Object> scoring
    ) {
        public SkillGapReportDto(Double matchingScore, boolean degraded, List<ExtractedSkillDto> cvSkills,
                                 EligibilityReportDto eligibility) {
            this(matchingScore, degraded, cvSkills, eligibility, null);
        }
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record AnalyzeWithReportResponseDto(
            @JsonProperty("analysis_id") String analysisId,
            @JsonProperty("skills") List<SkillGapResultDto> skills,
            @JsonProperty("report") SkillGapReportDto report
    ) {}
}

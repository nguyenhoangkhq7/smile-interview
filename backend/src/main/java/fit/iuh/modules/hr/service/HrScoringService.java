package fit.iuh.modules.hr.service;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.InterviewReadinessEvidence;
import fit.iuh.modules.hr.dto.HrDtos.*;
import fit.iuh.modules.hr.repository.HrCaseRepository;
import fit.iuh.modules.hr.repository.HrCaseRepository.CaseRow;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.LinkedHashSet;
import java.util.List;
import java.util.UUID;
import java.util.stream.StreamSupport;

@Service
@RequiredArgsConstructor
public class HrScoringService {
    private final HrCaseRepository cases;
    private final ProfileRubricSyncService rubric;
    private final EvidenceJson json;

    public List<Skill> skills(CaseRow source, JsonNode report) {
        UUID id = source.item().id();
        var findings = cases.findings(id);
        return StreamSupport.stream(rubric.reconstructSkillsNode(id).spliterator(), false).map(skill -> {
            String code = skill.path("jd_skill_id").asText();
            var method = report.path("scoring").path("skills").path(code);
            var excerpts = new LinkedHashSet<>(strings(skill.path("jd_evidence_spans")));
            for (var task : skill.path("job_tasks")) excerpts.addAll(strings(task.path("evidence_spans")));
            return new Skill(code, skill.path("jd_skill_name").asText(), skill.path("semantic_alignment").asText(),
                    skill.path("matched_cv_skill_name").asText(null), number(skill, "required_proficiency"),
                    number(skill, "importance_weight"), number(skill, "priority"), number(method, "estimated"),
                    number(method, "similarity"), number(method, "transfer"), number(method, "gap"),
                    number(method, "coverage"), strings(skill.path("cv_evidence_spans")), List.copyOf(excerpts),
                    findings.get(code));
        }).toList();
    }

    public Score score(JsonNode report) {
        var score = report.path("scoring");
        return new Score(score.path("method").asText("UNRECORDED"), report.path("degraded").asBoolean(),
                number(score, "weight_total"), number(score, "weighted_coverage"));
    }

    public Interview interview(UUID id) {
        var latest = cases.latestInterview(id);
        if (latest == null) return null;
        int met = 0;
        int total = 0;
        if (latest.state() != null) {
            for (var item : InterviewReadinessEvidence.from(json.read(latest.state()))) {
                if ("NOT_ASSESSED".equals(item.assessment())) continue;
                boolean core = Boolean.TRUE.equals(item.isCore())
                        || (item.importanceWeight() != null && item.importanceWeight() >= 0.7);
                int weight = core ? 2 : 1;
                total += weight;
                if ("DEMONSTRATED_AT_TARGET".equals(item.assessment())
                        || "DEMONSTRATED_ABOVE_TARGET".equals(item.assessment())) met += weight;
            }
        }
        return new Interview(latest.attempt(), latest.score(), met, total, cases.interviewEvidence(latest.id()));
    }

    public JsonNode report(CaseRow row) {
        var node = rubric.reconstructReportNode(row.item().id());
        return node == null ? json.read("{}") : node;
    }

    private static List<String> strings(JsonNode value) {
        return StreamSupport.stream(value.spliterator(), false)
                .filter(JsonNode::isTextual).map(JsonNode::asText).filter(text -> !text.isBlank()).toList();
    }

    private static Double number(JsonNode value, String key) {
        var node = value.path(key);
        return node.isNumber() && Double.isFinite(node.asDouble()) ? node.asDouble() : null;
    }
}

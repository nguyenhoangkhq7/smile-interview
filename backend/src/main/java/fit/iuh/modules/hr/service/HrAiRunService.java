package fit.iuh.modules.hr.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.hr.dto.HrAiRunDtos.*;
import fit.iuh.modules.hr.repository.HrAiRunRepository;
import fit.iuh.modules.hr.repository.HrCaseRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.StreamSupport;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
public class HrAiRunService {
    private static final int PAGE_SIZE = 10;
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};
    private final HrCaseRepository cases;
    private final HrAiRunRepository runs;
    private final EvidenceJson json;
    private final ObjectMapper mapper;

    public Page history(UUID profileId, Kind kind, int page) {
        cases.require(profileId, false);
        var rows = runs.page(profileId, kind, (long) page * PAGE_SIZE, PAGE_SIZE + 1);
        return new Page(rows.stream().limit(PAGE_SIZE).toList(), rows.size() > PAGE_SIZE);
    }

    public Result result(UUID profileId, UUID runId, Kind kind) {
        cases.require(profileId, false);
        return switch (kind) {
            case ANALYSIS -> new Result(analysis(runs.analysis(profileId, runId)), null);
            case INTERVIEW -> new Result(null, runs.questions(profileId, runId));
        };
    }

    private Analysis analysis(HrAiRunRepository.AnalysisData data) {
        var extraction = json.read(data.extraction() == null ? "{}" : data.extraction());
        var result = json.read(data.result() == null ? "{}" : data.result());
        var report = result.path("report");
        var cv = extraction.path("cv_skills");
        var score = report.path("matching_score");
        var degraded = report.path("degraded");
        return new Analysis(objectListOrNull(cv.isArray() ? cv : report.path("cv_skills")),
                objectListOrNull(extraction.path("jd_skills")), objectListOrNull(result.path("skills")),
                objectOrNull(report.path("scoring")),
                score.isNumber() ? score.asDouble() : null, degraded.isBoolean() ? degraded.asBoolean() : null);
    }

    private List<Map<String, Object>> objectListOrNull(JsonNode value) {
        if (!value.isArray()) return null;
        return StreamSupport.stream(value.spliterator(), false)
                .filter(JsonNode::isObject)
                .map(node -> mapper.convertValue(node, MAP_TYPE))
                .toList();
    }

    private Map<String, Object> objectOrNull(JsonNode value) {
        return value.isObject() ? mapper.convertValue(value, MAP_TYPE) : null;
    }
}

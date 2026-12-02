package fit.iuh.modules.hr.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.hr.dto.HrDtos.*;
import fit.iuh.modules.hr.repository.HrCaseRepository;
import fit.iuh.modules.hr.repository.HrCaseRepository.CaseRow;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class HrComparisonService {
    private final HrCaseRepository cases;
    private final HrScoringService scoring;
    private final ObjectMapper mapper;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Comparison view(UUID id, List<Rule> proposed) {
        var row = cases.require(id, false);
        if (proposed != null) HrCaseService.requireAnalysis(row);
        var skills = scoring.skills(row, scoring.report(row));
        if (proposed != null) index(proposed, skills);
        return compare(row, skills, proposed == null ? currentRules(row.draft(), skills) : proposed);
    }

    @Transactional
    public Comparison save(UUID id, SaveRules input) {
        var row = cases.require(id, true);
        HrCaseService.requireAnalysis(row);
        if (row.revision() != input.revision()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Bộ tiêu chí đã thay đổi. Tải lại để tiếp tục.");
        }
        var skills = scoring.skills(row, scoring.report(row));
        index(input.rules(), skills);
        cases.saveCriteria(id, mapper.valueToTree(input.rules()).toString(), input.apply());
        return compare(cases.require(id, false), skills, input.rules());
    }

    private Comparison compare(CaseRow row, List<Skill> skills, List<Rule> proposed) {
        var before = index(currentRules(row.applied(), skills), skills);
        var after = index(proposed, skills);
        var left = new ArrayList<Metric>();
        var right = new ArrayList<Metric>();
        var rows = new ArrayList<ComparedSkill>();
        for (var skill : skills) {
            Rule baseline = base(skill);
            Rule applied = before.getOrDefault(skill.id(), baseline);
            Rule draft = after.getOrDefault(skill.id(), baseline);
            Metric a = metric(skill, applied);
            Metric b = metric(skill, draft);
            left.add(a);
            right.add(b);
            rows.add(new ComparedSkill(skill.id(), skill.name(), applied, draft, a.gap(), b.gap(),
                    a.priority(), b.priority(), a.verify(), b.verify()));
        }
        return new Comparison(row.revision(), row.version(), proposed, aggregate(left), aggregate(right), rows);
    }

    private record Metric(double weight, Double gap, Double priority, Double coverage, boolean verify) {}

    private static Metric metric(Skill skill, Rule rule) {
        boolean missing = "MISSING".equals(skill.alignment());
        boolean unchangedLevel = skill.required() != null && Math.abs(rule.required() - skill.required()) < 1e-8;
        Double gap = skill.gap();
        Double coverage = unchangedLevel ? skill.coverage() : null;
        if (missing) {
            gap = 1.0;
            coverage = 0.0;
        } else if (skill.estimated() != null && skill.transfer() != null) {
            gap = Math.min(1.0, Math.max(0.0, rule.required() - skill.estimated() * skill.transfer()) / 4.0);
            coverage = skill.transfer() * Math.min(1.0, skill.estimated() / rule.required());
        } else if (!unchangedLevel) {
            gap = null;
        }
        Double priority = gap == null ? null : rule.weight() * (rule.required() / 5.0) * gap;
        if (priority == null && unchangedLevel && skill.priority() != null && skill.weight() != null && skill.weight() > 0) {
            priority = skill.priority() * rule.weight() / skill.weight();
        }
        boolean unresolved = gap == null ? !"MATCH".equals(skill.alignment()) : gap > 0;
        boolean verify = skill.finding() == Finding.VERIFY
                || (skill.finding() == null && rule.whenMissing() == WhenMissing.VERIFY && unresolved);
        return new Metric(rule.weight(), gap, priority, coverage, verify);
    }

    private static Double aggregate(List<Metric> metrics) {
        if (metrics.isEmpty()) return null;
        double sum = metrics.stream().mapToDouble(Metric::weight).sum();
        boolean uniform = sum <= 1e-12;
        double weighted = 0;
        for (var metric : metrics) {
            double weight = uniform ? 1 : metric.weight();
            if (weight == 0) continue;
            if (metric.coverage() == null) return null;
            weighted += weight * metric.coverage();
        }
        return weighted / (uniform ? metrics.size() : sum);
    }

    private static Rule base(Skill skill) {
        double required = skill.required() == null ? 1.0 : Math.max(1.0, Math.min(5.0, skill.required()));
        return new Rule(skill.id(), required, skill.weight() == null ? 0.0 : skill.weight(), WhenMissing.VERIFY);
    }

    private static Map<String, Rule> index(List<Rule> rules, List<Skill> skills) {
        var known = skills.stream().map(Skill::id).collect(java.util.stream.Collectors.toSet());
        Map<String, Rule> result = new HashMap<>();
        for (var rule : rules) {
            if (!known.contains(rule.skillId()) || result.putIfAbsent(rule.skillId(), rule) != null) {
                throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Kỹ năng ngoài hồ sơ hoặc bị trùng.");
            }
        }
        return result;
    }

    private List<Rule> deserialize(String value) {
        try {
            return mapper.readerForListOf(Rule.class).readValue(value);
        } catch (JsonProcessingException error) {
            throw new IllegalStateException("Invalid persisted HR rules", error);
        }
    }

    private List<Rule> currentRules(String value, List<Skill> skills) {
        var active = skills.stream().map(Skill::id).collect(java.util.stream.Collectors.toSet());
        return deserialize(value).stream().filter(rule -> active.contains(rule.skillId())).toList();
    }
}

package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.common.CsvCell;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository.AuditRow;

import java.io.BufferedWriter;
import java.io.IOException;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.StreamSupport;

import static fit.iuh.modules.admin.interviews.service.InterviewAuditTurns.field;

final class InterviewAuditCsv {
    private static final String LINE_END = "\r\n";
    private static final String SEPARATOR = " | ";
    private static final int DOCUMENT_LIMIT = 4_000;
    private static final String TURNS_HEADER = "session_id,profile_id,candidate_ref,role_title,session_status,"
            + "termination_reason,interaction_mode,created_at,analysis_runtime_revision,analysis_degraded,"
            + "matching_score,readiness_percent,user_rating,config_max_questions,config_focused_mode,turn_index,"
            + "turn_id,skill_id,objective_id,objective_claim,objective_target_depth,objective_criteria,question_mode,"
            + "question,answer,turn_feedback,evidence_performances,evidence_excerpts,evidence_rationales,"
            + "objective_assessment,objective_strengths,objective_weaknesses,"
            + "audit_question_score,audit_eval_score,audit_issue_tag,audit_note";
    private static final String ANALYSIS_HEADER = "session_id,profile_id,candidate_ref,role_title,created_at,"
            + "analysis_runtime_revision,analysis_degraded,matching_score,eligibility_state,jd_skill_id,jd_skill_name,"
            + "semantic_alignment,matched_cv_skill,required_proficiency,priority,importance_weight,context_job,"
            + "cv_evidence_spans,jd_evidence_spans,job_tasks_summary";
    private static final String ANALYSIS_AUDIT_HEADER = ",audit_extraction_ok,audit_alignment_ok,audit_hallucination,audit_note";

    private final BufferedWriter writer;
    private final InterviewAuditRequest request;

    InterviewAuditCsv(BufferedWriter writer, InterviewAuditRequest request) {
        this.writer = writer;
        this.request = request;
    }

    void writeHeader() throws IOException {
        writer.write('\uFEFF');
        if (request.dataset() == InterviewAuditRequest.Dataset.TURNS) {
            writer.write(TURNS_HEADER);
        } else {
            writer.write(ANALYSIS_HEADER);
            if (request.includeDocuments()) writer.write(",cv_text_excerpt,jd_text_excerpt");
            writer.write(ANALYSIS_AUDIT_HEADER);
        }
        writer.write(LINE_END);
    }

    void writeTurns(AuditRow row, JsonNode config, InterviewAuditTurns turns) throws IOException {
        var csv = base(row);
        var session = row.session();
        csv.text(session.status(), first(session.terminationReason(), turns.terminationReason()), session.mode());
        analysisMetadata(csv, row);
        csv.numbers(session.readinessPercent(), session.userRating(), number(config, "max_questions"));
        csv.text(first(field(config, "focused_question_mode"), session.focusedMode()));
        for (int index = 0; index < turns.turns().size(); index++) {
            writeTurn(csv.copy(), turns.turn(index));
        }
    }

    private void writeTurn(Row csv, InterviewAuditTurns.Turn turn) throws IOException {
        var source = turn.node();
        var objective = turn.objective();
        var assessment = turn.assessment();
        csv.numbers(turn.index());
        csv.text(field(source, "turn_id"), first(field(objective, "skill_id"), field(assessment, "skill_id")),
                field(source, "objective_id"), first(field(objective, "claim"), field(assessment, "claim")));
        csv.numbers(objective.hasNonNull("target_depth") ? number(objective, "target_depth") : number(assessment, "target_depth"));
        csv.text(summarize(objective.path("criteria"), InterviewAuditCsv::criterion),
                field(source, "mode"), turn.question(), field(source, "answer"), field(source, "feedback"),
                evidence(turn, "performance"), evidence(turn, "response_excerpt"), evidence(turn, "rationale"),
                field(assessment, "assessment"), textList(assessment.path("strengths")), textList(assessment.path("weaknesses")));
        writeRow(csv);
    }

    void writeAnalysis(AuditRow row, JsonNode skills) throws IOException {
        var base = base(row);
        analysisMetadata(base, row);
        base.text(row.analysis().eligibilityState());
        String cv = documentExcerpt(base.privacy, row.cvText());
        String jd = documentExcerpt(base.privacy, row.jdText());
        for (var skill : skills) {
            var csv = base.copy();
            writeSkill(csv, skill);
            if (request.includeDocuments()) csv.safeText(cv, jd);
            writeRow(csv);
        }
    }

    private static void writeSkill(Row csv, JsonNode skill) {
        csv.text(field(skill, "jd_skill_id"), field(skill, "jd_skill_name"), field(skill, "semantic_alignment"),
                first(field(skill, "matched_cv_skill_name"), field(skill, "matched_cv_skill_id")));
        csv.numbers(number(skill, "required_proficiency"), number(skill, "priority"), number(skill, "importance_weight"));
        csv.text(field(skill, "context_job"), textList(skill.path("cv_evidence_spans")),
                textList(skill.path("jd_evidence_spans")), summarize(skill.path("job_tasks"), InterviewAuditCsv::jobTask));
    }

    private Row base(AuditRow row) {
        var session = row.session();
        var privacy = new InterviewAuditPrivacy(request.anonymize(), session.candidateName());
        var csv = new Row(privacy, new ArrayList<>());
        csv.safeText(session.id().toString(), Objects.toString(session.profileId(), null), privacy.candidateRef(session));
        csv.text(session.roleTitle());
        return csv;
    }

    private static void analysisMetadata(Row csv, AuditRow row) {
        csv.safeText(DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(row.session().createdAt()
                .atZone(InterviewAuditRequest.TIME_ZONE)));
        csv.numbers(row.analysis().runtimeRevision());
        csv.safeText(Objects.toString(row.analysis().degraded(), null));
        csv.numbers(row.analysis().matchingScore());
    }

    private void writeRow(Row row) throws IOException {
        row.safeText(null, null, null, null);
        writer.write(String.join(",", row.cells));
        writer.write(LINE_END);
    }

    private static String documentExcerpt(InterviewAuditPrivacy privacy, String value) {
        String safe = privacy.redact(value);
        if (safe == null || safe.length() <= DOCUMENT_LIMIT) return safe;
        int end = Character.isHighSurrogate(safe.charAt(DOCUMENT_LIMIT - 1)) ? DOCUMENT_LIMIT - 1 : DOCUMENT_LIMIT;
        return safe.substring(0, end);
    }

    private static String evidence(InterviewAuditTurns.Turn turn, String name) {
        return turn.evidence().stream().map(item -> Objects.toString(field(item, name), ""))
                .collect(Collectors.joining(SEPARATOR));
    }

    private static String criterion(JsonNode node) {
        String description = field(node, "description");
        String id = field(node, "criterion_id");
        if (description == null) return id;
        return id == null ? description : id + ": " + description;
    }

    private static String jobTask(JsonNode node) {
        return Objects.toString(field(node, "requirement_kind"), "") + " ["
                + Objects.toString(number(node, "required_level"), "") + "] "
                + textList(node.path("evidence_spans"));
    }

    private static String textList(JsonNode array) {
        return summarize(array, JsonNode::textValue);
    }

    private static String summarize(JsonNode array, Function<JsonNode, String> render) {
        if (!array.isArray()) return "";
        return StreamSupport.stream(array.spliterator(), false).map(render)
                .filter(value -> value != null && !value.isBlank()).collect(Collectors.joining(SEPARATOR));
    }

    private static Number number(JsonNode node, String name) {
        return node.path(name).numberValue();
    }

    private static String first(String primary, String fallback) {
        return primary == null ? fallback : primary;
    }

    private record Row(InterviewAuditPrivacy privacy, List<String> cells) {
        Row copy() {
            return new Row(privacy, new ArrayList<>(cells));
        }

        void text(String... values) {
            for (String value : values) cells.add(CsvCell.text(privacy.redact(value)));
        }

        void safeText(String... values) {
            for (String value : values) cells.add(CsvCell.text(value));
        }

        void numbers(Number... values) {
            for (Number value : values) cells.add(Objects.toString(value, ""));
        }
    }
}

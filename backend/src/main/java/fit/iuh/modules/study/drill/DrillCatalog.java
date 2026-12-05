package fit.iuh.modules.study.drill;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.MissingNode;
import fit.iuh.modules.application.CompetencyProjection;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.EvidenceJson;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@Repository @RequiredArgsConstructor
class DrillCatalog {
    private final JdbcTemplate db;
    private final EvidenceJson json;

    List<Template> available(String skill) {
        return db.query("SELECT *,false AS editable FROM study_drill_templates WHERE published AND lower(skill)=lower(?) ORDER BY id DESC",
            (rs, n) -> {
                var t = template(rs, n);
                return new Template(t.id(), t.skill(), t.objective(), t.kind(), t.published(),
                    t.revision(), t.rejectedGenerations(), false, List.of(), null, null);
            }, skill);
    }
    java.util.Optional<Template> findPublished(String skill, long id) {
        return db.query("SELECT *,false AS editable FROM study_drill_templates WHERE id=? AND published AND lower(skill)=lower(?)",
            this::template, id, skill).stream().findFirst();
    }
    List<Template> manage(User user) {
        return db.query("""
            SELECT *, (? OR owner_id=?) AS editable FROM study_drill_templates
            WHERE ? OR owner_id=? OR published ORDER BY id DESC
            """,this::template,admin(user),user.getId(),admin(user),user.getId());
    }
    long create(User user, TemplateInput input) {
        var quiz = normalizeQuiz(input);
        return db.queryForObject("""
            INSERT INTO study_drill_templates(owner_id,skill,objective,kind,published,choice_a,choice_b,choice_c,choice_d,correct_index,explanation)
            VALUES (?,?,?,?,?,?,?,?,?,?,?) RETURNING id
            """,Long.class,user.getId(),input.skill().strip(),input.objective().strip(),input.kind().name(),
            input.published(),quiz.choiceA(),quiz.choiceB(),quiz.choiceC(),quiz.choiceD(),quiz.correctIndex(),quiz.explanation());
    }
    void update(long id, User user, TemplateInput input) {
        var quiz = normalizeQuiz(input);
        int n = db.update("""
            UPDATE study_drill_templates
            SET skill=?,objective=?,kind=?,published=?,choice_a=?,choice_b=?,choice_c=?,choice_d=?,correct_index=?,explanation=?,revision=revision+1
            WHERE id=? AND revision=? AND (? OR owner_id=?)
            """,input.skill().strip(),input.objective().strip(),input.kind().name(),input.published(),
            quiz.choiceA(),quiz.choiceB(),quiz.choiceC(),quiz.choiceD(),quiz.correctIndex(),quiz.explanation(),
            id,input.revision(),admin(user),user.getId());
        if(n==0) throw new ResponseStatusException(HttpStatus.CONFLICT,"Câu hỏi đã thay đổi hoặc bạn không có quyền sửa.");
    }
    void delete(long id, User user) {
        int n = db.update("DELETE FROM study_drill_templates WHERE id=? AND (? OR owner_id=?)",
            id, admin(user), user.getId());
        if(n==0) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Không tìm thấy câu hỏi hoặc bạn không có quyền xóa.");
    }
    private record NormalizedQuiz(String choiceA, String choiceB, String choiceC, String choiceD, Integer correctIndex, String explanation) {}
    private NormalizedQuiz normalizeQuiz(TemplateInput input) {
        if (input.kind() != Kind.QUIZ) {
            return new NormalizedQuiz(null, null, null, null, null, null);
        }
        var rawChoices = input.choices();
        if (rawChoices == null || rawChoices.size() < 2 || rawChoices.size() > 4) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Câu hỏi trắc nghiệm cần từ 2 đến 4 đáp án.");
        }
        var cleaned = new ArrayList<String>(rawChoices.size());
        var seen = new LinkedHashSet<String>();
        for (var c : rawChoices) {
            String trimmed = c == null ? "" : c.strip();
            if (trimmed.isEmpty() || !seen.add(trimmed.toLowerCase(Locale.ROOT))) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Các đáp án không được để trống hoặc trùng nhau.");
            }
            cleaned.add(trimmed);
        }
        Integer idx = input.correctIndex();
        if (idx == null || idx < 0 || idx >= cleaned.size()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Hãy chọn một đáp án đúng hợp lệ.");
        }
        String explanation = input.explanation() == null || input.explanation().isBlank()
            ? null : input.explanation().strip();
        return new NormalizedQuiz(
            cleaned.get(0),
            cleaned.get(1),
            cleaned.size() > 2 ? cleaned.get(2) : null,
            cleaned.size() > 3 ? cleaned.get(3) : null,
            idx,
            explanation
        );
    }
    Task task(UUID profile,long id,User user) {
        return db.query("""
            SELECT t.id,t.skill_code, left(coalesce(o.claim,t.title),500) AS objective,
              left(coalesce(
                nullif((SELECT e.content FROM profile_evidence_texts e
                        WHERE e.profile_skill_id = s.id AND e.kind = 'SKILL_JD'
                        ORDER BY e.sort_order, e.id LIMIT 1), ''),
                nullif((SELECT te.content FROM profile_skill_tasks tk
                        JOIN profile_evidence_texts te ON te.skill_task_id = tk.id AND te.kind = 'TASK_EVIDENCE'
                        WHERE tk.profile_skill_id = s.id
                        ORDER BY tk.sort_order, tk.id, te.sort_order, te.id LIMIT 1), ''),
                CASE WHEN strpos(lower(j.raw_text),lower(s.skill_name))>0 THEN
                substr(j.raw_text,greatest(1,strpos(lower(j.raw_text),lower(s.skill_name))-80),240) END),1600) AS source,
              o.objective_code, target.item_id, target.criterion_code, target.description,
              CASE WHEN target.item_id IS NOT NULL THEN read_profile_blueprint(a.id)::text END AS blueprint,
              CASE WHEN run.id IS NOT NULL THEN read_interview_snapshot(run.id) END AS snapshot
            FROM study_tasks t JOIN study_plans p ON p.id=t.plan_id JOIN application_profiles a ON a.id=p.application_profile_id
            JOIN job_descriptions j ON j.id=a.jd_id
            LEFT JOIN profile_skills s ON s.application_profile_id=a.id AND s.skill_code=t.skill_code
            LEFT JOIN profile_objectives o ON o.id=t.source_profile_objective_id AND o.skill_code=s.skill_code
            LEFT JOIN LATERAL (
                SELECT c.id AS item_id, pc.criterion_code,
                    coalesce(nullif(btrim(pc.description), ''), c.content) AS description, c.source_session_id
                FROM study_task_checklist_items c
                JOIN profile_criteria pc ON pc.id=c.source_profile_criterion_id AND pc.profile_objective_id=o.id
                WHERE c.task_id=t.id
                ORDER BY (c.completed_at IS NOT NULL), c.sort_order, c.id LIMIT 1
            ) target ON true
            LEFT JOIN interview_sessions run ON target.item_id IS NOT NULL AND run.application_profile_id=a.id
                AND run.id=coalesce(target.source_session_id,t.source_session_id)
            WHERE t.id=? AND a.id=? AND j.user_id=? AND a.deleted_at IS NULL AND p.status='ACTIVE'
            """,(rs,n)->new Task(id,profile,rs.getString("skill_code"),rs.getString("objective"),
                rs.getString("source"), criterion(rs)),
            id,profile,user.getId()).stream().findFirst().orElseThrow(DrillCatalog::missing);
    }

    private Criterion criterion(ResultSet row) throws SQLException {
        Long itemId = row.getObject("item_id", Long.class);
        if (itemId == null) return null;
        String objectiveId = row.getString("objective_code");
        String criterionId = row.getString("criterion_code");
        String storedBlueprint = row.getString("blueprint");
        var blueprint = storedBlueprint == null ? MissingNode.getInstance() : json.read(storedBlueprint);
        var objective = find(blueprint.path("objectives"), "objective_id", objectiveId);
        var definition = find(objective.path("criteria"), "criterion_id", criterionId);
        String description = row.getString("description");
        return new Criterion(itemId, limit(definition.path("description").asText(description), 500),
                limit(definition.path("at_target").asText(null), 1800), objective.path("target_depth").isInt()
                        ? objective.path("target_depth").intValue() : null,
                feedback(row.getString("snapshot"), objective, objectiveId, criterionId));
    }

    private List<String> feedback(String persisted, JsonNode objective, String objectiveId, String criterionId) {
        if (persisted == null) return List.of();
        var snapshot = json.read(persisted);
        var state = snapshot.path("objectives").path(objectiveId);
        if (!snapshot.path("is_finished").asBoolean() || !CompetencyProjection.compatible(objective, state.path("objective"))) {
            return List.of();
        }
        var notes = new LinkedHashSet<String>();
        for (var aspect : state.path("criterion_progress").path(criterionId).path("unresolved_aspects")) {
            addFeedback(notes, aspect.asText());
        }
        var turns = snapshot.path("turns");
        for (int i = turns.size() - 1; i >= 0 && notes.size() < 3; i--) {
            var turn = turns.get(i);
            if (!objectiveId.equals(turn.path("objective_id").asText()) || turn.path("answer").asText("").isBlank()) continue;
            for (var observation : turn.path("judgment").path("observations")) {
                if (!criterionId.equals(observation.path("criterion_id").asText())) continue;
                addFeedback(notes, observation.path("rationale").asText());
                for (var aspect : observation.path("unresolved_aspects")) addFeedback(notes, aspect.asText());
            }
        }
        var evidence = state.path("evidence_history");
        for (int i = evidence.size() - 1; i >= 0 && notes.size() < 3; i--) {
            if (criterionId.equals(evidence.get(i).path("criterion_id").asText())) {
                addFeedback(notes, evidence.get(i).path("rationale").asText());
            }
        }
        return List.copyOf(notes);
    }

    private static JsonNode find(JsonNode nodes, String key, String id) {
        for (var node : nodes) if (id.equals(node.path(key).asText())) return node;
        return MissingNode.getInstance();
    }

    private static void addFeedback(LinkedHashSet<String> notes, String value) {
        if (notes.size() < 3 && !value.isBlank()) notes.add(limit(value, 500));
    }

    private static String limit(String value, int length) {
        if (value == null || value.isBlank()) return null;
        String trimmed = value.strip();
        return trimmed.substring(0, Math.min(trimmed.length(), length));
    }
    void countRejected(Long id) {
        if(id!=null) db.update("UPDATE study_drill_templates SET rejected_generations=rejected_generations+1 WHERE id=?",id);
    }
    private Template template(ResultSet rs,int n) throws SQLException {
        var choices = new ArrayList<String>(4);
        for (String col : new String[]{"choice_a", "choice_b", "choice_c", "choice_d"}) {
            String val = rs.getString(col);
            if (val != null && !val.isBlank()) choices.add(val);
        }
        return new Template(rs.getLong("id"),rs.getString("skill"),rs.getString("objective"),Kind.valueOf(rs.getString("kind")),
            rs.getBoolean("published"),rs.getInt("revision"),rs.getInt("rejected_generations"),rs.getBoolean("editable"),
            List.copyOf(choices),rs.getObject("correct_index", Integer.class),rs.getString("explanation"));
    }
    static boolean admin(User user) { return user.getRole()==Role.ADMIN; }
    static ResponseStatusException missing() { return new ResponseStatusException(HttpStatus.NOT_FOUND,"Không tìm thấy bài luyện."); }
}

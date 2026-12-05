package fit.iuh.modules.study.drill;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.auth.entity.User;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;
import java.sql.*;
import java.util.*;
import java.util.stream.IntStream;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@Repository @RequiredArgsConstructor
class DrillHistory {
    private static final String ATTEMPT = """
            SELECT d.*, read_study_drill_exercise(d.id)::text AS exercise,
                read_study_drill_answer(d.id)::text AS answer FROM study_drill_attempts d
            """;
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private static final String HR_SCOPE = """
        EXISTS(SELECT 1 FROM study_tasks t JOIN study_plans p ON p.id=t.plan_id
        JOIN application_profiles a ON a.id=p.application_profile_id
        WHERE t.id=d.task_id AND a.status <> 'PRACTICE' AND a.hr_withdrawn_at IS NULL AND a.deleted_at IS NULL)
        """;
    record Entry(UUID id,String skill,String objective,String source,Exercise exercise,Answer answer,Integer score,
                 String created,String submitted,String review,String note,String reviewed,Long template,Integer revision) {
        Attempt view(boolean staff) {
            var qs = IntStream.range(0,exercise.questions().size()).mapToObj(i -> question(i,staff)).toList();
            return new Attempt(id,skill,objective,exercise.kind(),exercise.material(),source,qs,exercise.checklist(),
                answer==null || staff ? null : answer.reflection(),score,created,submitted,review);
        }
        private PublicQuestion question(int i,boolean staff) {
            var q=exercise.questions().get(i);
            boolean reveal=staff || answer!=null;
            return new PublicQuestion(q.prompt(),q.choices(),answer!=null && !staff ? answer.choices().get(i) : null,
                reveal ? q.correct() : null,reveal ? q.explanation() : null);
        }
    }
    List<Entry> recent(long task) {
        return db.query(ATTEMPT + " WHERE task_id=? ORDER BY created_at DESC LIMIT 50",this::read,task);
    }
    Optional<Entry> open(Task task) {
        return db.query(ATTEMPT + """
            WHERE task_id=? AND skill=? AND criterion_item_id IS NOT DISTINCT FROM CAST(? AS bigint)
              AND submitted_at IS NULL AND review<>'REJECTED'
            """, this::read, task.id(), task.skill(), criterionItemId(task)).stream().findFirst();
    }
    Optional<Entry> find(long task, UUID id) {
        return db.query(ATTEMPT + " WHERE task_id=? AND id=?",this::read,task,id).stream().findFirst();
    }
    void store(Task task,UUID id,Template template,Exercise exercise) {
        db.query("""
            WITH attempt AS (
                INSERT INTO study_drill_attempts(id,task_id,template_id,template_revision,skill,objective,source_excerpt,
                    exercise_kind,exercise_model,exercise_material,criterion_item_id)
                SELECT ?,?,?,?,?,?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM study_tasks WHERE id=? AND skill_code=?)
                  AND (CAST(? AS bigint) IS NULL OR EXISTS (
                    SELECT 1 FROM study_task_checklist_items WHERE id=? AND task_id=? AND source_profile_criterion_id IS NOT NULL
                  ))
                  AND (cast(? as bigint) IS NULL OR EXISTS (SELECT 1 FROM study_drill_templates WHERE id=? AND revision=? AND published))
                ON CONFLICT DO NOTHING RETURNING id
            )
            SELECT store_study_drill_exercise(id, CAST(? AS jsonb)) FROM attempt
            """,rs -> {},id,task.id(),template==null?null:template.id(),template==null?null:template.revision(),
            task.skill(),task.criterion()==null?task.objective():task.criterion().description(),
            Objects.requireNonNullElse(task.source(),""),exercise.kind().name(),exercise.model(),exercise.material(),criterionItemId(task),
            task.id(),task.skill(),criterionItemId(task),criterionItemId(task),task.id(),
            template==null?null:template.id(),template==null?null:template.id(),template==null?null:template.revision(),
            json.valueToTree(exercise).toString());
    }

    private static Long criterionItemId(Task task) {
        return task.criterion() == null ? null : task.criterion().itemId();
    }
    void submit(Entry entry,Answer answer,Integer score) {
        db.query("""
            WITH attempt AS (
                UPDATE study_drill_attempts SET score=?,submitted_at=now()
                WHERE id=? AND submitted_at IS NULL AND review<>'REJECTED' RETURNING id
            )
            SELECT store_study_drill_answer(id, CAST(? AS jsonb)) FROM attempt
            """,rs -> {},score,entry.id(),json.valueToTree(answer).toString());
    }
    Quality quality(User user) {
        String counts = """
            SELECT count(*) AS generated,
              count(*) FILTER (WHERE review='APPROVED') AS approved,
              count(*) FILTER (WHERE review='REJECTED') AS rejected,
              count(*) FILTER (WHERE review='PENDING') AS pending
            FROM study_drill_attempts d WHERE (? OR
            """;
        return db.queryForObject(counts + HR_SCOPE + ")", (rs,n) -> new Quality(rs.getLong("generated"),
            rs.getLong("approved"),rs.getLong("rejected"),rs.getLong("pending")), DrillCatalog.admin(user));
    }
    List<StaffAttempt> queue(User user,int page) {
        return db.query(ATTEMPT + " WHERE (? OR "+HR_SCOPE+") ORDER BY created_at DESC,id LIMIT 30 OFFSET ?",
            (rs,n)->{var e=read(rs,n); return new StaffAttempt(e.view(true),e.exercise.model(),e.note,e.reviewed,e.template,e.revision);},
            DrillCatalog.admin(user),page*30L);
    }
    void review(User user,UUID id,Review decision) {
        int n=db.update("UPDATE study_drill_attempts d SET review=?,review_note=?,reviewer_id=?,reviewed_at=now() "+
            "WHERE d.id=? AND review<>'REJECTED' AND (reviewed_at IS NOT DISTINCT FROM cast(? as timestamptz)) AND (? OR "+HR_SCOPE+")",
            decision.verdict().name(),decision.note().strip(),user.getId(),id,decision.previousReview(),DrillCatalog.admin(user));
        if(n==0) throw new ResponseStatusException(HttpStatus.CONFLICT,"Bài đã được đánh giá lại hoặc nằm ngoài phạm vi của bạn.");
    }
    private Entry read(ResultSet r,int ignored) throws SQLException {
        String answer=r.getString("answer");
        try {
            return new Entry(r.getObject("id",UUID.class),r.getString("skill"),r.getString("objective"),r.getString("source_excerpt"),
                json.readValue(r.getString("exercise"),Exercise.class),answer==null?null:json.readValue(answer,Answer.class),
                r.getObject("score",Integer.class),r.getString("created_at"),r.getString("submitted_at"),r.getString("review"),
                r.getString("review_note"),r.getString("reviewed_at"),r.getObject("template_id",Long.class),r.getObject("template_revision",Integer.class));
        } catch (com.fasterxml.jackson.core.JsonProcessingException e) { throw new SQLException("Invalid study exercise",e); }
    }
}

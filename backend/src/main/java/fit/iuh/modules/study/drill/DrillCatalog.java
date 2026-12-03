package fit.iuh.modules.study.drill;

import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.UUID;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@Repository @RequiredArgsConstructor
class DrillCatalog {
    private final JdbcTemplate db;

    List<Template> available(String skill) {
        return db.query("SELECT *,false AS editable FROM study_drill_templates WHERE published AND lower(skill)=lower(?) ORDER BY objective,id",
            this::template,skill);
    }
    List<Template> manage(User user) {
        return db.query("""
            SELECT *, (? OR owner_id=?) AS editable FROM study_drill_templates
            WHERE ? OR owner_id=? OR published ORDER BY id DESC
            """,this::template,admin(user),user.getId(),admin(user),user.getId());
    }
    long create(User user, TemplateInput input) {
        return db.queryForObject("""
            INSERT INTO study_drill_templates(owner_id,skill,objective,kind,published)
            VALUES (?,?,?,?,?) RETURNING id
            """,Long.class,user.getId(),input.skill().strip(),input.objective().strip(),input.kind().name(),input.published());
    }
    void update(long id, User user, TemplateInput input) {
        int n = db.update("""
            UPDATE study_drill_templates SET skill=?,objective=?,kind=?,published=?,revision=revision+1
            WHERE id=? AND revision=? AND (? OR owner_id=?)
            """,input.skill().strip(),input.objective().strip(),input.kind().name(),input.published(),id,input.revision(),admin(user),user.getId());
        if(n==0) throw new ResponseStatusException(HttpStatus.CONFLICT,"Mẫu đã thay đổi hoặc bạn không có quyền sửa.");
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
                nullif(s.context_job,''),CASE WHEN strpos(lower(j.raw_text),lower(s.skill_name))>0 THEN
                substr(j.raw_text,greatest(1,strpos(lower(j.raw_text),lower(s.skill_name))-80),240) END),1600) AS source
            FROM study_tasks t JOIN study_plans p ON p.id=t.plan_id JOIN application_profiles a ON a.id=p.application_profile_id
            JOIN job_descriptions j ON j.id=a.jd_id
            LEFT JOIN profile_skills s ON s.application_profile_id=a.id AND s.skill_code=t.skill_code
            LEFT JOIN profile_objectives o ON o.id=t.source_profile_objective_id AND o.skill_code=s.skill_code
            WHERE t.id=? AND a.id=? AND resume_owner(a.resume_id)=? AND a.deleted_at IS NULL AND p.status='ACTIVE'
            """,(rs,n)->new Task(id,profile,rs.getString("skill_code"),rs.getString("objective"),rs.getString("source")),
            id,profile,user.getId()).stream().findFirst().orElseThrow(DrillCatalog::missing);
    }
    void countRejected(Long id) {
        if(id!=null) db.update("UPDATE study_drill_templates SET rejected_generations=rejected_generations+1 WHERE id=?",id);
    }
    private Template template(ResultSet rs,int n) throws SQLException {
        return new Template(rs.getLong("id"),rs.getString("skill"),rs.getString("objective"),Kind.valueOf(rs.getString("kind")),
            rs.getBoolean("published"),rs.getInt("revision"),rs.getInt("rejected_generations"),rs.getBoolean("editable"));
    }
    static boolean admin(User user) { return user.getRole()==Role.ADMIN; }
    static ResponseStatusException missing() { return new ResponseStatusException(HttpStatus.NOT_FOUND,"Không tìm thấy bài luyện."); }
}

package fit.iuh.modules.admin.reports;

import fit.iuh.modules.admin.overview.model.OverviewRange;
import fit.iuh.modules.admin.reports.service.AdminReportsService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import java.time.OffsetDateTime;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest
@Transactional
class AdminReportsTest {
    @Autowired AdminReportsService reports;
    @Autowired JdbcTemplate db;

    @Test
    void onlyCountsCompletedRechecksLinkedToCompletedTasksAndExportsReadinessInPercentagePoints() {
        var at = OffsetDateTime.now().minusHours(4);
        long baseline = reinterviewed();
        UUID profile = createProfile(at);
        interview(profile, 1, "ASSESSMENT", at.plusMinutes(10), 60);
        Long plan = db.queryForObject("""
                INSERT INTO study_plans(application_profile_id,title,created_at) VALUES (?,'Plan',?) RETURNING id
                """, Long.class, profile, at.plusMinutes(20));
        db.update("""
                INSERT INTO study_tasks(plan_id,title,status,created_at,completed_at) VALUES (?,'Done','DONE',?,?)
                """, plan, at.plusMinutes(25), at.plusMinutes(40));
        interview(profile, 2, "ASSESSMENT", at.plusMinutes(30), 70);

        assertThat(reinterviewed()).isEqualTo(baseline);
        assertThat(reports.exportCsv(OverviewRange.WEEK, null)).contains("+10.0 điểm phần trăm");

        Long task = db.queryForObject("""
                INSERT INTO study_tasks(plan_id,title,created_at) VALUES (?,'Recheck target',?) RETURNING id
                """, Long.class, plan, at.plusMinutes(25));
        Long item = db.queryForObject("""
                INSERT INTO study_task_checklist_items(task_id,content) VALUES (?,'Verify') RETURNING id
                """, Long.class, task);
        UUID session = interview(profile, 3, "RECHECK", at.plusMinutes(50), null);
        db.update("""
                INSERT INTO interview_configurations(session_id,recheck_task_id,recheck_checklist_item_id) VALUES (?,?,?)
                """, session, task, item);
        assertThat(reinterviewed()).isEqualTo(baseline);

        db.update("UPDATE study_tasks SET status='DONE',completed_at=? WHERE id=?", at.plusMinutes(55), task);
        assertThat(reinterviewed()).isEqualTo(baseline + 1);
    }

    private long reinterviewed() {
        return reports.generate(OverviewRange.WEEK).funnel().stream()
                .filter(step -> step.key().equals("REINTERVIEWED")).findFirst().orElseThrow().users();
    }

    private UUID createProfile(OffsetDateTime at) {
        UUID user = UUID.randomUUID(), profile = UUID.randomUUID();
        UUID resume = UUID.randomUUID(), jd = UUID.randomUUID();
        db.update("INSERT INTO users(id,username,email,password_hash,role,created_at) VALUES (?,?,?,?,?,?)",
                user, "Report fixture", user + "@example.test", "unused", "USER", at);
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,'CV','CV')", resume, user);
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,'JD','JD')", jd, user);
        db.update("""
                INSERT INTO application_profiles(id,resume_id,jd_id,title,role_title,created_at) VALUES (?,?,?,'Profile','Backend',?)
                """, profile, resume, jd, at);
        return profile;
    }

    private UUID interview(UUID profile, int attempt, String purpose, OffsetDateTime start, Integer readiness) {
        UUID id = UUID.randomUUID();
        db.update("""
                INSERT INTO interview_sessions(id,application_profile_id,attempt_number,status,session_purpose,
                    created_at,started_at,ended_at,weighted_readiness_percent)
                VALUES (?,?,?,'COMPLETED',?,?,?,?,?)
                """, id, profile, attempt, purpose, start, start, start.plusMinutes(5), readiness);
        return id;
    }
}

package fit.iuh.modules.skillgap;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.admin.queue.service.AdminQueueService;
import fit.iuh.modules.hr.dto.HrAiRunDtos.Kind;
import fit.iuh.modules.hr.service.HrAiRunService;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.AnalyzeWithReportResponseDto;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.SkillGapReportDto;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Phase;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Progress;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.*;

@SpringBootTest
@Transactional
class SkillGapJobsTest {
    @Autowired SkillGapJobs jobs;
    @Autowired AdminQueueService adminQueue;
    @Autowired HrAiRunService hrRuns;
    @Autowired JdbcTemplate db;
    @Autowired ObjectMapper json;

    private final UUID owner = UUID.fromString("a1111111-1111-1111-1111-111111111111");
    private final UUID profile = UUID.randomUUID();

    private UUID draftProfile(UUID id) {
        UUID resume = UUID.randomUUID();
        UUID jd = UUID.randomUUID();
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,'cv','CV text')", resume, owner);
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,'Backend','JD text')", jd, owner);
        db.update("""
                INSERT INTO application_profiles(id,status,resume_id,jd_id,title,role_title)
                VALUES (?,'DRAFT',?,?,'Draft','Backend')
                """, id, resume, jd);
        return id;
    }

    private void prepare() {
        draftProfile(profile);
    }

    private AnalyzeWithReportResponseDto result() {
        return new AnalyzeWithReportResponseDto(profile.toString(), List.of(), new SkillGapReportDto(null, false, null, null));
    }

    @Test void ownerChecksPrecedeCacheAndPollingAndDuplicatesShareWork() throws Exception {
        prepare();
        db.update("""
            INSERT INTO analysis_push_subscriptions(id,owner_id,endpoint,p256dh,auth_key) VALUES (?,?,?,?,?)
            """, UUID.randomUUID(), owner, "https://fcm.googleapis.com/test/" + profile, "test", "test");
        var id = jobs.submit(profile, owner, false).job().job_id();
        assertThat(jobs.submit(profile, owner, true).job().job_id()).isEqualTo(id);
        var claim = jobs.claim(60);
        assertThat(jobs.currentInput(claim)).isNotNull();
        jobs.complete(claim, result());
        jobs.complete(claim, result());
        assertThat(db.queryForObject("SELECT count(*) FROM analysis_push_deliveries WHERE job_id=?",
                Integer.class, id)).isEqualTo(1);
        assertThat(jobs.status(profile, owner, id).result().path("analysis_id").asText()).isEqualTo(profile.toString());
        assertThat(db.queryForObject("SELECT analysis_analyzed_at IS NOT NULL FROM application_profiles WHERE id=?",
                Boolean.class, profile)).isTrue();
        var other = UUID.randomUUID();
        assertThatThrownBy(() -> jobs.submit(profile, other, false)).isInstanceOf(ResourceNotFoundException.class);
        assertThatThrownBy(() -> jobs.status(profile, other, id)).isInstanceOf(ResourceNotFoundException.class);
        assertThatThrownBy(() -> jobs.status(UUID.randomUUID(), owner, id)).isInstanceOf(ResourceNotFoundException.class);
        assertThat(jobs.submit(profile, owner, true).job().job_id()).isNotEqualTo(id);
    }

    @Test void reclaimedLeaseFencesOldWorkerAndChangedDocumentsInvalidateCompletion() throws Exception {
        prepare();
        var id = jobs.submit(profile, owner, false).job().job_id();
        var first = jobs.claim(60);
        jobs.updateProgress(first, new Progress(Phase.MATCHING, "RETRIEVE_SKILLS"));
        assertThat(jobs.status(profile, owner, id).phase()).isEqualTo(Phase.MATCHING);
        assertThat(jobs.status(profile, owner, id).step()).isEqualTo("RETRIEVE_SKILLS");
        db.update("UPDATE skill_gap_jobs SET lease_until=now() WHERE id=?", id);
        var replacement = jobs.claim(60);
        jobs.updateProgress(first, new Progress(Phase.SKILL_GAPS, "DETECT_GAPS"));
        assertThat(jobs.status(profile, owner, id).phase()).isNull();
        assertThat(jobs.status(profile, owner, id).step()).isNull();
        jobs.updateProgress(replacement, new Progress(Phase.SKILL_GAPS, "PREPARE_EVIDENCE"));
        assertThat(jobs.status(profile, owner, id).phase()).isEqualTo(Phase.SKILL_GAPS);
        assertThat(jobs.status(profile, owner, id).step()).isEqualTo("PREPARE_EVIDENCE");
        jobs.complete(first, result());
        assertThat(jobs.status(profile, owner, id).status()).isEqualTo("RUNNING");
        var resume = UUID.randomUUID();
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,'cv','changed')", resume, owner);
        db.update("UPDATE application_profiles SET resume_id=? WHERE id=?", resume, profile);
        jobs.complete(replacement, result());
        assertThat(jobs.status(profile, owner, id).status()).isEqualTo("FAILED");
        assertThat(db.queryForObject("SELECT analysis_analyzed_at IS NULL FROM application_profiles WHERE id=?",
                Boolean.class, profile)).isTrue();
    }

    @Test void hrHistoryKeepsSeparateRunsAndScopesResultsToTheirProfile() throws Exception {
        prepare();
        db.update("UPDATE application_profiles SET status = 'ACTIVE' WHERE id = ?", profile);
        var firstId = jobs.submit(profile, owner, false).job().job_id();
        var first = jobs.claim(60);
        var extraction = json.readTree("""
            {"cv_skills":[{"skill_id":"java"}],"jd_skills":[{"skill_id":"sql"}]}
            """);
        jobs.updateProgress(first, new Progress(Phase.MATCHING, "EXTRACTION_READY", extraction));
        var partial = hrRuns.result(profile, firstId, Kind.ANALYSIS).analysis();
        assertThat(partial.jdSkills().get(0).get("skill_id")).isEqualTo("sql");
        assertThat(partial.gaps()).isNull();
        jobs.complete(first, result());

        var secondId = jobs.submit(profile, owner, true).job().job_id();
        assertThat(hrRuns.history(profile, Kind.ANALYSIS, 0).items())
                .extracting(run -> run.id()).containsExactly(secondId, firstId);
        var savedResult = hrRuns.result(profile, firstId, Kind.ANALYSIS);
        var saved = savedResult.analysis();
        assertThat(saved.cvSkills().get(0).get("skill_id")).isEqualTo("java");
        assertThat(saved.gaps()).isNotNull().isEmpty();
        var serialized = tools.jackson.databind.json.JsonMapper.builder().build().readTree(
                tools.jackson.databind.json.JsonMapper.builder().build().writeValueAsString(savedResult));
        assertThat(serialized.path("analysis").path("cvSkills").isArray()).isTrue();
        assertThat(serialized.path("analysis").path("cvSkills").get(0).path("skill_id").asString()).isEqualTo("java");
        assertThat(serialized.path("analysis").path("gaps").isArray()).isTrue();
        assertThat(hrRuns.result(profile, secondId, Kind.ANALYSIS).analysis().cvSkills()).isNull();

        var otherProfile = draftProfile(UUID.randomUUID());
        assertThatThrownBy(() -> hrRuns.result(otherProfile, firstId, Kind.ANALYSIS))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("404");
    }

    @Test void hrQuestionHistoryKeepsEarlierSessionsAndReturnsOnlyTheirQuestions() {
        prepare();
        db.update("UPDATE application_profiles SET status = 'ACTIVE' WHERE id = ?", profile);
        UUID earlier = UUID.randomUUID();
        UUID later = UUID.randomUUID();
        db.update("""
            INSERT INTO interview_sessions(id,application_profile_id,attempt_number,status,started_at,ended_at)
            VALUES (?,?,1,'COMPLETED',now(),now()), (?,?,2,'IN_PROGRESS',now(),null)
            """, earlier, profile, later, profile);
        db.update("""
            INSERT INTO interview_turns(id,session_id,external_turn_id,turn_index,question_text,question_depth,answer_text)
            VALUES (?,?,'first',1,'Explain SQL joins',2,'Candidate answer'),
                   (?,?,'second',2,'Describe indexing',3,null)
            """, UUID.randomUUID(), earlier, UUID.randomUUID(), earlier);

        assertThat(hrRuns.history(profile, Kind.INTERVIEW, 0).items())
                .extracting(run -> run.id()).containsExactly(later, earlier);
        assertThat(hrRuns.result(profile, later, Kind.INTERVIEW).questions()).isEmpty();
        var questions = hrRuns.result(profile, earlier, Kind.INTERVIEW).questions();
        assertThat(questions).extracting(question -> question.text()).containsExactly("Explain SQL joins", "Describe indexing");
        assertThat(questions.get(0).depth()).isEqualTo(2);
        assertThatThrownBy(() -> hrRuns.result(draftProfile(UUID.randomUUID()), earlier, Kind.INTERVIEW))
                .isInstanceOf(ResponseStatusException.class).hasMessageContaining("404");
    }

    @Test void repeatedFailureBecomesTerminalAndCanBeResubmitted() throws Exception {
        prepare();
        var id = jobs.submit(profile, owner, false).job().job_id();
        for (int i = 1; i <= 3; i++) {
            var claim = jobs.claim(60);
            assertThat(claim.attempt()).isEqualTo(i);
            jobs.retry(claim);
            db.update("UPDATE skill_gap_jobs SET available_at=now() WHERE id=?", id);
        }
        assertThat(jobs.status(profile, owner, id).status()).isEqualTo("FAILED");
        assertThat(jobs.submit(profile, owner, false).job().job_id()).isNotEqualTo(id);
    }

    @Test void prioritizationAndReleaseFenceWorkersEvenWhenAttemptNumbersRepeat() throws Exception {
        prepare();
        UUID actor = UUID.randomUUID();
        db.update("INSERT INTO users(id,username,email,password_hash,role) VALUES (?, 'Queue admin', ?, 'unused', 'ADMIN')",
                actor, actor + "@example.test");
        UUID other = draftProfile(UUID.randomUUID());
        var normal = jobs.submit(other, owner, false).job().job_id();
        var priority = jobs.submit(profile, owner, false).job().job_id();
        db.update("UPDATE skill_gap_jobs SET available_at=now()-interval '1 minute' WHERE id=?", normal);

        adminQueue.prioritize(actor, priority);
        var original = jobs.claim(60);
        assertThat(original.id()).isEqualTo(priority);
        adminQueue.release(actor, priority, original.token());
        db.update("UPDATE skill_gap_jobs SET available_at=now() WHERE id=?", priority);
        adminQueue.prioritize(actor, priority);
        var replacement = jobs.claim(60);
        assertThat(replacement.attempt()).isEqualTo(original.attempt());
        assertThat(replacement.token()).isNotEqualTo(original.token());

        jobs.complete(original, result());
        jobs.retry(original);
        assertThat(jobs.status(profile, owner, priority).status()).isEqualTo("RUNNING");
        assertThatThrownBy(() -> adminQueue.release(actor, priority, original.token()))
                .isInstanceOf(org.springframework.web.server.ResponseStatusException.class);
        jobs.complete(replacement, result());
        assertThat(jobs.status(profile, owner, priority).status()).isEqualTo("SUCCEEDED");
    }
}

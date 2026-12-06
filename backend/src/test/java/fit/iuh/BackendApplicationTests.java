package fit.iuh;

import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.application.ProfileAnalysisReport;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.InterviewTurn;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.SessionRepository;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest
class BackendApplicationTests {

    @Autowired
    private EntityManager entityManager;

    @Autowired
    private SessionRepository sessions;

    @Test
    void contextLoads() {
    }

    @Test
    @Transactional
    void currentPipelinePersistsAndCleansUpReferences() {
        User user = User.builder().username("Schema test").email("schema-test@smile.test")
                .password("test-hash").role(Role.USER).build();
        entityManager.persist(user);

        Resume resume = Resume.builder().id(UUID.randomUUID()).userId(user.getId())
                .fileName("cv.txt").rawText("Java and PostgreSQL")
                .isDefault(true).createdAt(Instant.now()).build();
        JobDescription jd = JobDescription.builder().id(UUID.randomUUID()).userId(user.getId())
                .title("Backend developer").rawText("Java required")
                .createdAt(Instant.now()).build();
        entityManager.persist(resume);
        entityManager.persist(jd);
        entityManager.flush();

        ApplicationProfile profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID());
        profile.setUserId(user.getId());
        profile.setStatus(ApplicationProfile.STATUS_ACTIVE);
        profile.setTitle("Backend profile");
        profile.setRoleTitle("Backend developer");
        profile.setResume(resume);
        profile.setJobDescription(jd);
        profile.setCreatedAt(Instant.now());
        ProfileAnalysisReport report = ProfileAnalysisReport.builder()
                .degraded(false)
                .runtimeRevision(0L)
                .analyzedAt(Instant.now())
                .build();
        profile.setAnalysisReport(report);
        entityManager.persist(profile);

        Session session = Session.builder().id(UUID.randomUUID()).userId(user.getId())
                .applicationProfile(profile).attemptNumber(1).status(SessionStatus.IN_PROGRESS)
                .stateVersion(1L)
                .createdAt(Instant.now()).startedAt(Instant.now()).build();
        entityManager.persist(session);

        InterviewTurn turn = InterviewTurn.builder()
                .id(UUID.randomUUID())
                .sessionId(session.getId())
                .externalTurnId("turn-1")
                .turnIndex(1)
                .questionText("Explain a transaction")
                .answerText("An atomic unit of work")
                .createdAt(Instant.now())
                .build();
        entityManager.persist(turn);
        entityManager.flush();
        sessions.storeConfiguration(session.getId(), "{}");
        sessions.storePayloads(session.getId(), "{}", "{}");
        entityManager.clear();

        assertThat(entityManager.find(Resume.class, resume.getId()).isDefault()).isTrue();
        assertThat(entityManager.find(Resume.class, resume.getId()).getRawText()).isEqualTo("Java and PostgreSQL");
        assertThat(entityManager.find(JobDescription.class, jd.getId()).getRawText()).isEqualTo("Java required");
        var persistedReport = entityManager.find(ApplicationProfile.class, profile.getId()).getAnalysisReport();
        assertThat(persistedReport).isNotNull();
        assertThat(persistedReport.isDegraded()).isFalse();
        assertThat(entityManager.find(InterviewTurn.class, turn.getId()).getAnswerText()).isEqualTo("An atomic unit of work");
        assertThat(entityManager.find(Session.class, session.getId()).getPublicJson()).isEqualTo("{}");

        entityManager.createNativeQuery("DELETE FROM interview_sessions WHERE id = :id")
                .setParameter("id", session.getId()).executeUpdate();
        entityManager.clear();
        assertThat(entityManager.find(InterviewTurn.class, turn.getId())).isNull();
    }

}

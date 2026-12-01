package fit.iuh;

import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.InterviewTurn;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionAnalysis;
import fit.iuh.modules.session.entity.SessionStatus;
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

        Session session = Session.builder().id(UUID.randomUUID()).userId(user.getId())
                .resume(resume).jobDescription(jd).status(SessionStatus.IN_PROGRESS)
                .stateVersion(1L).configJson("{}").snapshotJson("{}").publicJson("{}")
                .createdAt(Instant.now()).startedAt(Instant.now()).build();
        entityManager.persist(session);

        SessionAnalysis analysis = SessionAnalysis.builder()
                .sessionId(session.getId())
                .inputKey("fixture")
                .skillGapJson("[]")
                .gapReportJson("{}")
                .analyzedAt(Instant.now())
                .build();
        entityManager.persist(analysis);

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
        entityManager.clear();

        assertThat(entityManager.find(Resume.class, resume.getId()).isDefault()).isTrue();
        assertThat(entityManager.find(Resume.class, resume.getId()).getRawText()).isEqualTo("Java and PostgreSQL");
        assertThat(entityManager.find(JobDescription.class, jd.getId()).getRawText()).isEqualTo("Java required");
        assertThat(entityManager.find(SessionAnalysis.class, session.getId()).getSkillGapJson()).isEqualTo("[]");
        assertThat(entityManager.find(InterviewTurn.class, turn.getId()).getAnswerText()).isEqualTo("An atomic unit of work");

        entityManager.createNativeQuery("DELETE FROM resumes WHERE id = :id")
                .setParameter("id", resume.getId()).executeUpdate();
        entityManager.clear();
        assertThat(entityManager.find(Resume.class, resume.getId())).isNull();
        assertThat(entityManager.find(Session.class, session.getId()).getResume()).isNull();

        entityManager.createNativeQuery("DELETE FROM interview_sessions WHERE id = :id")
                .setParameter("id", session.getId()).executeUpdate();
        entityManager.clear();
        assertThat(entityManager.find(InterviewTurn.class, turn.getId())).isNull();
        assertThat(entityManager.find(SessionAnalysis.class, session.getId())).isNull();
    }

}

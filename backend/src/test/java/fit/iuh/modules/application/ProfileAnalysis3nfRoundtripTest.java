package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.EvidenceInputs;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest
@Transactional
class ProfileAnalysis3nfRoundtripTest {

    @Autowired UserRepository users;
    @Autowired ResumeRepository resumes;
    @Autowired JobDescriptionRepository jds;
    @Autowired ApplicationProfileRepository profiles;
    @Autowired ProfileRubricSyncService rubricSync;
    @Autowired EvidenceJson json;
    @Autowired JdbcTemplate db;

    @Test
    void persistsAnalysisInRelationalTablesAndReconstructsApiContract() {
        // Verify legacy JSONB and redundant columns are completely removed from schema.
        Integer legacyColumns = db.queryForObject("""
                SELECT count(*) FROM information_schema.columns c
                JOIN information_schema.tables t
                  ON t.table_schema = c.table_schema AND t.table_name = c.table_name
                WHERE c.table_schema = current_schema()
                  AND (
                    (t.table_type = 'BASE TABLE' AND c.data_type IN ('json', 'jsonb'))
                    OR (c.table_name = 'application_profiles' AND c.column_name IN ('gap_report_json', 'matching_score', 'input_key', 'runtime_revision', 'analyzed_at'))
                    OR (c.table_name = 'profile_skills' AND c.column_name IN ('details_json', 'is_core', 'matched_cv_skill_code', 'matched_cv_skill_name'))
                    OR (c.table_name = 'profile_cv_skills' AND c.column_name = 'confidence')
                    OR (c.table_name = 'skill_gap_jobs' AND c.column_name = 'result_json')
                  )
                """, Integer.class);
        assertThat(legacyColumns).isZero();

        User user = users.save(User.builder()
                .username("3NF Tester")
                .email(UUID.randomUUID() + "@test.local")
                .password("test")
                .role(Role.USER)
                .build());
        Resume resume = resumes.save(Resume.builder()
                .id(UUID.randomUUID()).userId(user.getId())
                .fileName("cv.pdf").rawText("Java 21, PostgreSQL query tuning, Docker")
                .createdAt(Instant.now()).build());
        JobDescription jd = jds.save(JobDescription.builder()
                .id(UUID.randomUUID()).userId(user.getId())
                .title("Senior Backend").rawText("Optimize PostgreSQL queries and design REST APIs")
                .createdAt(Instant.now()).build());

        UUID profileId = UUID.randomUUID();
        ApplicationProfile profile = new ApplicationProfile();
        profile.setId(profileId);
        profile.setUserId(user.getId());
        profile.setStatus(ApplicationProfile.STATUS_DRAFT);
        profile.setTitle("Senior Backend");
        profile.setRoleTitle("Senior Backend");
        profile.setResume(resume);
        profile.setJobDescription(jd);
        profiles.saveAndFlush(profile);

        JsonNode skillsInput = json.read("""
                [
                  {
                    "jd_skill_id": "postgresql",
                    "jd_skill_name": "PostgreSQL",
                    "matched_cv_skill_id": "postgres_cv",
                    "matched_cv_skill_name": "PostgreSQL Admin",
                    "semantic_alignment": "PARTIAL",
                    "priority": 0.72,
                    "required_proficiency": 4.0,
                    "importance_weight": 0.85,
                    "context_job": "Backend Engineer at Acme (2023-2025)",
                    "jd_task_coverage": "VERIFIED",
                    "cv_evidence_spans": ["PostgreSQL query tuning", "Indexed 20M-row tables"],
                    "jd_evidence_spans": ["Optimize PostgreSQL queries"],
                    "job_tasks": [
                      {
                        "task_id": "pg-task-1",
                        "required_level": 4.0,
                        "requirement_kind": "REQUIRED",
                        "level_basis": "EXPLICIT",
                        "source_start": 9,
                        "evidence_spans": ["Optimize PostgreSQL queries"],
                        "source_outcomes": ["Reduce p95 latency", "Eliminate sequential scans"],
                        "cv_review": {
                          "status": "PARTIAL",
                          "evidence": [
                            {
                              "kind": "DEMONSTRATED",
                              "statement": "Indexed large tables in production",
                              "cv_quote": "Indexed 20M-row tables"
                            },
                            {
                              "kind": "LIMITATION",
                              "statement": "No latency metric cited",
                              "cv_quote": "PostgreSQL query tuning"
                            }
                          ],
                          "needs_verification": ["Verify p95 latency before and after indexing"],
                          "cv_suggestion": "If measured, compare p95 latency before and after indexing."
                        }
                      }
                    ]
                  }
                ]
                """);

        JsonNode reportInput = json.read("""
                {
                  "matching_score": 0.8125,
                  "degraded": false,
                  "cv_skills": [
                    {
                      "skill_id": "postgres_cv",
                      "skill_name": "PostgreSQL Admin",
                      "type": "explicit",
                      "evidence_spans": ["PostgreSQL query tuning", "Indexed 20M-row tables"]
                    }
                  ],
                  "eligibility": {
                    "state": "complete",
                    "results": [
                      {
                        "condition_id": "C1",
                        "type": "experience",
                        "priority": "required",
                        "jd_quote": "At least 2 years backend experience",
                        "cv_quotes": ["Backend Engineer (2023-2025)"],
                        "status": "met",
                        "reason": "Candidate has 2 years of relevant backend experience."
                      },
                      {
                        "condition_id": "C2", "type": "certification", "priority": "required",
                        "jd_quote": "CKA required", "cv_quotes": ["CKA"],
                        "status": "met", "reason": "CKA found."
                      },
                      {
                        "condition_id": "C3", "type": "language", "priority": "preferred",
                        "jd_quote": "IELTS 7.0", "cv_quotes": ["IELTS 6.5"],
                        "status": "not_met", "reason": "Below the requested score."
                      },
                      {
                        "condition_id": "C4", "type": "academic_status", "priority": "required",
                        "jd_quote": "Final year", "cv_quotes": [],
                        "status": "insufficient_evidence", "reason": "Academic year unknown."
                      },
                      {
                        "condition_id": "C5", "type": "group", "priority": "required",
                        "jd_quote": "CKA or JLPT N1", "cv_quotes": ["CKA", "JLPT N2"],
                        "status": "met", "reason": "One alternative satisfied."
                      }
                    ]
                  },
                  "scoring": {
                    "method": "GNN",
                    "weight_total": 0.85,
                    "weighted_coverage": 0.6906,
                    "skills": {
                      "postgresql": {
                        "estimated": 3.2,
                        "similarity": 0.88,
                        "transfer": 0.8,
                        "gap": 0.2,
                        "coverage": 0.8125
                      }
                    }
                  }
                }
                """);

        rubricSync.syncAnalysis(profileId, "sha256-test-key", 7L, skillsInput, reportInput);
        // A refresh must atomically replace evidence, including children removed by FK cascades.
        rubricSync.syncAnalysis(profileId, "sha256-test-key", 7L, skillsInput, reportInput);

        // Verify normalized row counts across all 3NF child tables.
        assertThat(db.queryForObject("SELECT analysis_analyzed_at IS NOT NULL FROM application_profiles WHERE id = ?",
                Boolean.class, profileId)).isTrue();
        assertThat(db.queryForObject("SELECT count(*) FROM profile_cv_skills WHERE application_profile_id = ?", Integer.class, profileId)).isEqualTo(1);
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_evidence_texts e
                JOIN profile_cv_skills s ON s.id = e.cv_skill_id
                WHERE s.application_profile_id = ? AND e.kind = 'CV_SKILL'
                """, Integer.class, profileId)).isEqualTo(2);
        assertThat(db.queryForObject("SELECT count(*) FROM profile_eligibility_conditions WHERE application_profile_id = ?", Integer.class, profileId)).isEqualTo(5);
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_evidence_texts q
                JOIN profile_eligibility_conditions c ON c.id = q.eligibility_condition_id
                WHERE c.application_profile_id = ? AND q.kind = 'ELIGIBILITY_CV'
                """, Integer.class, profileId)).isEqualTo(5);
        assertThat(db.queryForObject("SELECT count(*) FROM profile_skills WHERE application_profile_id = ? AND matched_cv_skill_id IS NOT NULL", Integer.class, profileId)).isEqualTo(1);
        // SKILL_JD entries store JD fallback spans only (CV spans live under CV_SKILL).
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_evidence_texts e
                JOIN profile_skills s ON s.id = e.profile_skill_id
                WHERE s.application_profile_id = ? AND e.kind = 'SKILL_JD'
                """, Integer.class, profileId)).isEqualTo(1);
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_skill_tasks t
                JOIN profile_skills s ON s.id = t.profile_skill_id
                WHERE s.application_profile_id = ?
                """, Integer.class, profileId)).isEqualTo(1);
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_evidence_texts te
                JOIN profile_skill_tasks t ON t.id = te.skill_task_id
                JOIN profile_skills s ON s.id = t.profile_skill_id
                WHERE s.application_profile_id = ? AND te.kind = 'TASK_EVIDENCE'
                """, Integer.class, profileId)).isEqualTo(1);
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_evidence_texts te
                JOIN profile_skill_tasks t ON t.id = te.skill_task_id
                JOIN profile_skills s ON s.id = t.profile_skill_id
                WHERE s.application_profile_id = ? AND te.kind = 'TASK_OUTCOME'
                """, Integer.class, profileId)).isEqualTo(2);
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_evidence_texts te
                JOIN profile_skill_tasks t ON t.id = te.skill_task_id
                JOIN profile_skills s ON s.id = t.profile_skill_id
                WHERE s.application_profile_id = ? AND te.kind = 'TASK_VERIFY'
                """, Integer.class, profileId)).isEqualTo(1);
        assertThat(db.queryForObject("""
                SELECT count(*) FROM profile_skill_task_cv_findings f
                JOIN profile_skill_tasks t ON t.id = f.skill_task_id
                JOIN profile_skills s ON s.id = t.profile_skill_id
                WHERE s.application_profile_id = ?
                """, Integer.class, profileId)).isEqualTo(2);

        // Verify reconstructed API payloads match original contract.
        JsonNode reconstructedSkills = rubricSync.reconstructSkillsNode(profileId);
        JsonNode reconstructedReport = rubricSync.reconstructReportNode(profileId);
        JsonNode interviewReview = EvidenceInputs.profileSkills(reconstructedSkills).at("/0/job_tasks/0/cv_review");
        assertThat(interviewReview.has("cv_suggestion")).isFalse();
        assertThat(interviewReview.path("needs_verification").size()).isEqualTo(1);
        assertThat(reconstructedSkills).isEqualTo(skillsInput);
        assertThat(reconstructedReport).isEqualTo(reportInput);
        assertThat(reconstructedReport.path("cv_skills").get(0).has("confidence")).isFalse();
    }

    @Test
    void derivesMatchedCvDetailsViaFkAndReturnsEmptyCvSpansForMissingSkills() {
        User user = users.save(User.builder()
                .username("3NF Missing Tester")
                .email(UUID.randomUUID() + "@test.local")
                .password("test")
                .role(Role.USER)
                .build());
        Resume resume = resumes.save(Resume.builder()
                .id(UUID.randomUUID()).userId(user.getId())
                .fileName("cv.pdf").rawText("Built Kotlin microservices")
                .createdAt(Instant.now()).build());
        JobDescription jd = jds.save(JobDescription.builder()
                .id(UUID.randomUUID()).userId(user.getId())
                .title("Backend").rawText("Java and Kafka")
                .createdAt(Instant.now()).build());

        UUID profileId = UUID.randomUUID();
        ApplicationProfile profile = new ApplicationProfile();
        profile.setId(profileId);
        profile.setUserId(user.getId());
        profile.setStatus(ApplicationProfile.STATUS_DRAFT);
        profile.setTitle("Backend");
        profile.setRoleTitle("Backend");
        profile.setResume(resume);
        profile.setJobDescription(jd);
        profiles.saveAndFlush(profile);

        // Input omits report.cv_skills to verify stub creation + FK-based reconstruction.
        JsonNode skillsInput = json.read("""
                [
                  {
                    "jd_skill_id": "java",
                    "jd_skill_name": "Java",
                    "matched_cv_skill_id": "kotlin",
                    "matched_cv_skill_name": "Kotlin",
                    "semantic_alignment": "PARTIAL",
                    "required_proficiency": 3.5,
                    "importance_weight": 0.8,
                    "cv_evidence_spans": ["Built Kotlin microservices"],
                    "job_tasks": []
                  },
                  {
                    "jd_skill_id": "kafka",
                    "jd_skill_name": "Kafka",
                    "semantic_alignment": "MISSING",
                    "required_proficiency": 3.0,
                    "importance_weight": 0.6,
                    "cv_evidence_spans": [],
                    "job_tasks": []
                  }
                ]
                """);

        rubricSync.syncAnalysis(profileId, "stub-test-key", 1L, skillsInput, json.read("{\"degraded\":false}"));

        JsonNode reconstructed = rubricSync.reconstructSkillsNode(profileId);
        assertThat(reconstructed).hasSize(2);
        assertThat(reconstructed.get(0).path("matched_cv_skill_id").asText()).isEqualTo("kotlin");
        assertThat(reconstructed.get(0).path("matched_cv_skill_name").asText()).isEqualTo("Kotlin");
        assertThat(reconstructed.get(0).path("cv_evidence_spans")).isEqualTo(json.read("[\"Built Kotlin microservices\"]"));
        assertThat(reconstructed.get(1).has("matched_cv_skill_id")).isFalse();
        assertThat(reconstructed.get(1).path("cv_evidence_spans")).isEmpty();
    }
}

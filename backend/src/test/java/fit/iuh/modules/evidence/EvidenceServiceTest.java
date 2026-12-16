package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.application.InterviewSeniority;
import fit.iuh.modules.study.service.StudyPlanService;
import fit.iuh.modules.application.ProfileSkill;
import fit.iuh.modules.application.ProfileSkillRepository;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.SessionRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.web.server.ResponseStatusException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class EvidenceServiceTest {
    private final SessionRepository sessions = mock(SessionRepository.class);
    private final ProfileSkillRepository profileSkills = mock(ProfileSkillRepository.class);
    private final EvidenceStore store = mock(EvidenceStore.class);
    private final EvidenceAiClient ai = mock(EvidenceAiClient.class);
    private final EvidenceInputs inputs = mock(EvidenceInputs.class);
    private final EvidenceJson json = new EvidenceJson(new ObjectMapper());
    private final StudyPlanService study = mock(StudyPlanService.class);
    private final EvidenceService service = new EvidenceService(sessions, profileSkills, store, ai, inputs, json,
            mock(EvidenceAdmission.class), study);
    private final User owner = User.builder().id(UUID.randomUUID()).build();
    private final UUID sid = UUID.randomUUID();

    private Session session() {
        var s = Session.builder().id(sid).userId(owner.getId()).status(SessionStatus.NOT_STARTED).stateVersion(0L).build();
        when(sessions.findById(sid)).thenReturn(Optional.of(s));
        return s;
    }

    @Test void voiceVocabularyUsesFrozenSkillNamesWithoutSendingCvOrExpectedAnswers() {
        var s = session();
        s.setStateVersion(1L);
        s.setSnapshotJson("""
            {"skills":[{"jd_skill_id":"spring_boot"},{"jd_skill_id":"PostgreSQL"},{"jd_skill_id":"spring_boot"}],
             "secret_expected_answer":"must never be a transcription hint"}
            """);
        s.setPublicJson("{\"state_version\":1}");
        assertThat(service.voiceTerms(sid, owner)).containsExactly("spring boot", "PostgreSQL");
        assertThatThrownBy(() -> service.voiceTerms(sid, User.builder().id(UUID.randomUUID()).build()))
                .isInstanceOf(ResponseStatusException.class);
        verifyNoInteractions(ai, inputs);
    }

    @Test void candidateIntentReadsOnlyTheCurrentVisibleQuestionAndDoesNotCommitATurn() {
        var s = session();
        s.setStateVersion(3L);
        s.setSnapshotJson("{\"private_rubric\":\"internal only\"}");
        s.setPublicJson("""
                {"state_version":3,"deadline_at":"2099-01-01T00:00:00Z",
                 "pending_turn":{"turn_id":"t","question":"Viết hàm xử lý mảng.","clarifications":[
                     {"kind":"CLARIFY_PROMPT","question":"Mảng có thể rỗng không?","answer":"Có."}]}}
                """);
        var result = json.read("{\"intent\":\"OFF_TOPIC\"}");
        when(ai.candidateIntent(any())).thenReturn(result);
        var command = new EvidenceDtos.CandidateIntent("t", 3, "Bạn nghe rõ không?", false);
        assertThat(service.candidateIntent(sid, owner, command)).isEqualTo(result);
        verify(ai).candidateIntent(argThat(payload -> {
            var context = json.tree(payload);
            return context.path("question").asText().equals("Viết hàm xử lý mảng.")
                    && context.path("candidate_response").asText().equals(command.response())
                    && context.path("clarifications").get(0).path("answer").asText().equals("Có.")
                    && !context.has("snapshot");
        }));
        assertThatThrownBy(() -> service.candidateIntent(sid, owner, new EvidenceDtos.CandidateIntent("old", 3, "Test", false)))
                .isInstanceOf(ResponseStatusException.class);
        assertThatThrownBy(() -> service.candidateIntent(sid, owner, new EvidenceDtos.CandidateIntent("t", 2, "Test", false)))
                .isInstanceOf(ResponseStatusException.class);
        verifyNoMoreInteractions(ai);
        verifyNoInteractions(store);
    }

    @Test void intentOutageStillAllowsAnswerButDoesNotBypassStaleTurnChecks() {
        var s = session();
        s.setStateVersion(1);
        s.setSnapshotJson("{}");
        s.setPublicJson("""
                {"deadline_at":"2099-01-01T00:00:00Z","pending_turn":{"turn_id":"current","question":"SQL?"}}
                """);
        when(ai.candidateIntent(any())).thenThrow(new ResponseStatusException(org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE));
        var command = new EvidenceDtos.CandidateIntent("current", 1, "EXPLAIN ANALYZE", false);
        assertThat(service.candidateIntent(sid, owner, command).path("intent").asText()).isEqualTo("ANSWER");
        assertThatThrownBy(() -> service.candidateIntent(sid, owner, new EvidenceDtos.CandidateIntent("old", 1, "SQL", false)))
                .isInstanceOf(ResponseStatusException.class);
        verify(ai).candidateIntent(any());
        verifyNoInteractions(store);
    }

    @Test void ownerIsCheckedBeforeReturningAReplay() {
        session();
        var answer = new EvidenceDtos.Answer(UUID.randomUUID(), "turn", 1, "answer");
        assertThatThrownBy(() -> service.respond(sid, User.builder().id(UUID.randomUUID()).build(), answer))
                .isInstanceOfSatisfying(ResponseStatusException.class, ex -> assertThat(ex.getStatusCode().value()).isEqualTo(403));
        verifyNoInteractions(store, ai);
    }

    @Test void repeatedAnswerReturnsReceiptWithoutCallingAi() {
        session();
        var answer = new EvidenceDtos.Answer(UUID.randomUUID(), "turn", 1, "answer");
        var saved = json.read("{\"state_version\":2}");
        when(store.acceptAnswer(eq(sid), eq(answer), any())).thenReturn(saved);
        assertThat(service.respond(sid, owner, answer)).isEqualTo(saved);
        verifyNoInteractions(ai);
    }

    @Test void staleAnswerIsRejectedBeforeModelCall() {
        var s = session();
        s.setStateVersion(2L);
        var answer = new EvidenceDtos.Answer(UUID.randomUUID(), "turn", 1, "answer");
        when(store.acceptAnswer(eq(sid), eq(answer), any())).thenThrow(EvidenceStore.conflict("stale"));
        assertThatThrownBy(() -> service.respond(sid, owner, answer)).isInstanceOf(ResponseStatusException.class);
        verifyNoInteractions(ai);
    }

    @Test void nextQuestionFailureKeepsGradedStateAndRetryReplaysOnlyItsOwnCommand() {
        var s = session();
        s.setStateVersion(2L);
        s.setConfigJson("{}");
        var graded = json.read("""
            {"snapshot":{"next_question_action":"INITIAL","turns":[{"answer":"answer"}]},
             "public":{"state_version":2,"awaiting_question":true,"coding_language_options":["go"],"turns":[{"answer":"answer"}]}}
            """);
        s.setSnapshotJson(graded.path("snapshot").toString());
        s.setPublicJson(graded.path("public").toString());
        when(store.commit(any())).thenAnswer(call -> call.<EvidenceStore.Commit>getArgument(0).result().path("public"));
        var command = new EvidenceDtos.NextQuestion(UUID.randomUUID(), 2, "go");
        var ready = json.read("""
            {"snapshot":{},"public":{"state_version":3,"pending_turn":{"turn_id":"turn-2"}}}
            """);
        when(ai.compute(eq("next-question"), any()))
                .thenThrow(new ResponseStatusException(org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE))
                .thenReturn(ready);
        assertThatThrownBy(() -> service.nextQuestion(sid, owner, command)).isInstanceOf(ResponseStatusException.class);
        assertThat(service.read(sid, owner)).isEqualTo(graded.path("public"));
        assertThat(service.nextQuestion(sid, owner, command)).isEqualTo(ready.path("public"));
        var hash = json.hash(java.util.Map.of("next-question", command));
        when(store.replay(sid, command.requestId(), hash)).thenReturn(ready.path("public"));
        assertThat(service.nextQuestion(sid, owner, command)).isEqualTo(ready.path("public"));
        verify(ai, times(2)).compute(eq("next-question"),
                argThat(payload -> "go".equals(json.tree(payload).path("coding_language").asText())));
        verifyNoMoreInteractions(ai);
    }

    @Test void repeatedStartReusesFrozenConfigurationAndPlan() {
        var s = session();
        s.setStateVersion(1L);
        s.setSnapshotJson("{}");
        s.setPublicJson("{\"state_version\":1}");
        var config = EvidenceDtos.Config.defaults();
        service.start(sid, owner, config);
        verify(store).sameStart(s, json.tree(config));
        verifyNoInteractions(ai, inputs);
    }

    @Test void startWithoutPrewarmUsesSavedLevelAndRecheckUsesOnlyItsOriginalRevision() throws Exception {
        var profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID());
        InterviewSeniority.selected(InterviewSeniority.Level.INTERN).saveOn(profile);
        var current = session();
        current.setApplicationProfile(profile);
        when(inputs.skills(current)).thenReturn(json.read("[{\"jd_skill_id\":\"java\"}]"));
        var result = json.read("{\"snapshot\":{\"state_version\":1},\"public\":{\"state_version\":1}}");
        when(ai.compute(eq("start"), any())).thenReturn(result);
        when(store.commit(any())).thenReturn(result.path("public"));
        service.start(sid, owner, EvidenceDtos.Config.defaults());
        var sourceId = UUID.randomUUID();
        var ref = new EvidenceDtos.ChecklistRef(1, 2);
        var recheck = new EvidenceDtos.Config("MIXED", null, 3, 300, 3, "TEXT", ref);
        profile.setBlueprintRevision(2);
        when(study.recheckTarget(profile.getId(), owner, ref)).thenReturn(json.tree(
                java.util.Map.of("source_session_id", sourceId)));
        var source = Session.builder().id(sourceId).applicationProfile(profile).blueprintRevision(1).build();
        when(sessions.findById(sourceId)).thenReturn(Optional.of(source));
        var original = json.read(java.nio.file.Files.readString(java.nio.file.Path.of(
                "..", "tests", "fixtures", "interview", "calibrated_v1.json")));
        assertThat(EvidenceInputs.leanBlueprint(original)).isEqualTo(original);
        when(inputs.revision(profile.getId(), 1)).thenReturn(original);
        service.start(sid, owner, recheck);
        var payload = org.mockito.ArgumentCaptor.forClass(com.fasterxml.jackson.databind.JsonNode.class);
        verify(ai, times(2)).compute(eq("start"), payload.capture());
        var direct = payload.getAllValues().get(0);
        assertThat(direct.has("blueprint")).isFalse();
        assertThat(direct.path("calibration_version").asText()).isEqualTo("v1");
        assertThat(direct.at("/seniority/target_seniority").asText()).isEqualTo("INTERN");
        assertThat(payload.getValue().path("blueprint_revision").asInt()).isEqualTo(1);
        assertThat(payload.getValue().path("blueprint")).isEqualTo(original);
        assertThat(payload.getValue().path("seniority")).isEqualTo(original.path("seniority"));

        source.setApplicationProfile(new ApplicationProfile());
        assertThatThrownBy(() -> service.start(sid, owner, recheck)).isInstanceOfSatisfying(
                ResponseStatusException.class, error -> assertThat(error.getStatusCode().value()).isEqualTo(409));
        verifyNoMoreInteractions(ai);
    }

    @Test void startReusingProfileBlueprintDoesNotSendPolicy() {
        var profile = new ApplicationProfile();
        profile.setBlueprintRevision(1);
        profile.setCompany("Acme");
        profile.setBlueprintJson("{\"objectives\":[]}");
        profile.setResume(Resume.builder().id(UUID.randomUUID()).userId(owner.getId()).fileName("cv.pdf")
                .rawText("CV. Đã xử lý lỗi tạo đơn\r\nhàng trùng. Kết thúc.").build());
        profile.setJobDescription(JobDescription.builder().id(UUID.randomUUID()).userId(owner.getId()).title("JD")
                .rawText("JD. Xử lý yêu cầu\t gửi lại sau timeout. Kết thúc.").build());
        var session = Session.builder().id(sid).userId(owner.getId()).roleTitle("Backend")
                .applicationProfile(profile).status(SessionStatus.NOT_STARTED).stateVersion(0L).build();
        when(sessions.findById(sid)).thenReturn(Optional.of(session));
        when(inputs.skills(session)).thenReturn(json.read("""
                [{"jd_skill_id":"sql",
                  "cv_evidence_spans":["Đã xử lý lỗi tạo đơn hàng trùng.","Cụm do mô hình thêm"],
                  "job_tasks":[{"evidence_spans":["Xử lý yêu cầu gửi lại sau timeout.","Xử lý sau khi thanh toán"]}]}]
                """));
        var aiResult = json.read("{\"snapshot\":{\"state_version\":1},\"public\":{\"state_version\":1}}");
        when(ai.compute(eq("start"), any())).thenReturn(aiResult);
        when(store.commit(any())).thenReturn(aiResult.path("public"));

        service.start(sid, owner, EvidenceDtos.Config.defaults());

        var payloadCaptor = org.mockito.ArgumentCaptor.forClass(com.fasterxml.jackson.databind.JsonNode.class);
        verify(ai).compute(eq("start"), payloadCaptor.capture());
        assertThat(payloadCaptor.getValue().has("blueprint")).isTrue();
        assertThat(payloadCaptor.getValue().path("blueprint_revision").asInt()).isEqualTo(1);
        assertThat(payloadCaptor.getValue().has("policy")).isFalse();
        assertThat(payloadCaptor.getValue().path("verification_sources")).isEqualTo(json.read("""
                {"cv_document":"CV. Đã xử lý lỗi tạo đơn\\r\\nhàng trùng. Kết thúc.",
                 "jd_document":"JD. Xử lý yêu cầu\\t gửi lại sau timeout. Kết thúc.",
                 "cv":{"Đã xử lý lỗi tạo đơn hàng trùng.":"Đã xử lý lỗi tạo đơn\\r\\nhàng trùng."},
                 "jd":{"Xử lý yêu cầu gửi lại sau timeout.":"Xử lý yêu cầu\\t gửi lại sau timeout."}}
                """));
    }

    @Test void startStripsRetiredFieldsFromLegacyProfileBlueprint() {
        var profile = new ApplicationProfile();
        profile.setBlueprintJson("""
                {"objectives":[{
                  "objective_id":"obj-1","requirement_id":"sql:inferred","skill_id":"sql",
                  "claim":"Optimize SQL","required_proficiency":3.0,"target_depth":2,
                  "extension_criterion_ids":[],"inferred":true,"rubric_version":"evidence-2.0",
                  "rubric_fingerprint":"legacy-fp",
                  "criteria":[{"criterion_id":"obj-1:c1","description":"Explain EXPLAIN","expected_evidence":"Plan",
                    "below_target":"Wrong","at_target":"Correct","above_target":"Deep","essential":true}],
                  "suitable_modes":[{"mode":"CODING","rationale":"Legacy rationale","criterion_indices":[0]}],
                  "estimated_seconds":120,"jd_evidence_spans":["SQL"]
                }]}
                """);
        var session = Session.builder().id(sid).userId(owner.getId()).applicationProfile(profile)
                .status(SessionStatus.NOT_STARTED).stateVersion(0L).build();
        when(sessions.findById(sid)).thenReturn(Optional.of(session));
        when(inputs.skills(session)).thenReturn(json.read("[{\"jd_skill_id\":\"sql\"}]"));
        var aiResult = json.read("{\"snapshot\":{\"state_version\":1},\"public\":{\"state_version\":1}}");
        when(ai.compute(eq("start"), any())).thenReturn(aiResult);
        when(store.commit(any())).thenReturn(aiResult.path("public"));

        service.start(sid, owner, EvidenceDtos.Config.defaults());

        var payloadCaptor = org.mockito.ArgumentCaptor.forClass(com.fasterxml.jackson.databind.JsonNode.class);
        verify(ai).compute(eq("start"), payloadCaptor.capture());
        var objective = payloadCaptor.getValue().path("blueprint").path("objectives").get(0);
        assertThat(objective.path("objective_id").asText()).isEqualTo("obj-1");
        assertThat(objective.has("required_proficiency")).isFalse();
        assertThat(objective.has("extension_criterion_ids")).isFalse();
        assertThat(objective.has("inferred")).isFalse();
        assertThat(objective.has("rubric_version")).isFalse();
        assertThat(objective.has("rubric_fingerprint")).isFalse();
        assertThat(objective.path("suitable_modes").get(0).has("rationale")).isFalse();
        assertThat(objective.path("suitable_modes").get(0).path("mode").asText()).isEqualTo("CODING");
        assertThat(objective.path("criteria").get(0).path("at_target").asText()).isEqualTo("Correct");
    }

    @Test void startIncludesUserAndJdContextInOpeningAndClipsLongText() {
        var namedOwner = User.builder().id(owner.getId()).username("Nguyễn Minh Tuấn").email("tuan@example.com").build();
        var profile = new ApplicationProfile();
        profile.setCompany("Smile Tech");
        profile.setRoleTitle("Senior Java Engineer");
        profile.setJobDescription(JobDescription.builder().id(UUID.randomUUID()).userId(owner.getId()).title("JD")
                .rawText("Xây dựng hệ thống microservice Java   " + "A".repeat(2000)).build());
        profile.setResume(Resume.builder().id(UUID.randomUUID()).userId(owner.getId()).fileName("cv.pdf")
                .rawText("5 năm kinh nghiệm Spring Boot   " + "B".repeat(2000)).build());
        var session = Session.builder().id(sid).userId(namedOwner.getId()).attemptNumber(2)
                .applicationProfile(profile).status(SessionStatus.NOT_STARTED).stateVersion(0L).build();
        when(sessions.findById(sid)).thenReturn(Optional.of(session));
        when(inputs.skills(session)).thenReturn(json.read("[{\"jd_skill_id\":\"java\"}]"));
        var aiResult = json.read("{\"snapshot\":{\"state_version\":1},\"public\":{\"state_version\":1}}");
        when(ai.compute(eq("start"), any())).thenReturn(aiResult);
        when(store.commit(any())).thenReturn(aiResult.path("public"));

        service.start(sid, namedOwner, EvidenceDtos.Config.defaults());

        var payloadCaptor = org.mockito.ArgumentCaptor.forClass(com.fasterxml.jackson.databind.JsonNode.class);
        verify(ai).compute(eq("start"), payloadCaptor.capture());
        var opening = payloadCaptor.getValue().path("opening");
        assertThat(opening.path("company").asText()).isEqualTo("Smile Tech");
        assertThat(opening.path("role_title").asText()).isEqualTo("Senior Java Engineer");
        assertThat(opening.path("candidate_name").asText()).isEqualTo("Nguyễn Minh Tuấn");
        assertThat(opening.path("attempt_number").asInt()).isEqualTo(2);
        assertThat(opening.path("jd_summary").asText()).startsWith("Xây dựng hệ thống microservice Java ");
        assertThat(opening.path("jd_summary").asText().length()).isEqualTo(1500);
        assertThat(opening.path("cv_summary").asText()).startsWith("5 năm kinh nghiệm Spring Boot ");
        assertThat(opening.path("cv_summary").asText().length()).isEqualTo(1200);
    }

    @Test void conversationChecksOwnerAndReplaysReceiptsBeforeAiCalls() {
        session();
        var command = new EvidenceDtos.Conversation(UUID.randomUUID(), "intro", 1, "NEXT", "");
        assertThatThrownBy(() -> service.converse(sid, User.builder().id(UUID.randomUUID()).build(), command))
                .isInstanceOf(ResponseStatusException.class);
        verifyNoInteractions(store, ai);
        var saved = json.read("{\"state_version\":2}");
        when(store.replay(sid, command.requestId(), json.hash(command))).thenReturn(saved);
        assertThat(service.converse(sid, owner, command)).isEqualTo(saved);
        verifyNoInteractions(ai);
    }

    @Test void staleConversationCannotCallAi() {
        var s = session();
        s.setStateVersion(3L);
        s.setSnapshotJson("{}");
        s.setPublicJson("{}");
        assertThatThrownBy(() -> service.converse(sid, owner,
                new EvidenceDtos.Conversation(UUID.randomUUID(), "intro", 2, "NEXT", "")))
                .isInstanceOf(ResponseStatusException.class);
        verifyNoInteractions(ai);
    }

    @Test void answerReturnsDurableAcknowledgementBeforeAnyModelCall() {
        session();
        var answer = new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 1, "answer");
        var ack = json.read("""
            {"state_version":2,"submission":{"status":"QUEUED","candidate_response":"answer"}}
            """);
        when(store.acceptAnswer(eq(sid), eq(answer), any())).thenReturn(ack);
        assertThat(service.respond(sid, owner, answer)).isEqualTo(ack);
        verifyNoInteractions(ai);
    }

    @ParameterizedTest
    @CsvSource({
            "DEMONSTRATED_BELOW_TARGET, CONTRADICTS, BELOW, 3, DEMONSTRATED_BELOW_TARGET, false",
            "DEMONSTRATED_AT_TARGET, SUPPORTS, AT_TARGET, 3, DEMONSTRATED_AT_TARGET, true",
            "DEMONSTRATED_AT_TARGET, SUPPORTS, AT_TARGET, 2, INSUFFICIENT_EVIDENCE, false",
    })
    void startUsesOnlyVerifiedMasteryFromPriorAttempts(
            String assessment, String observation, String performance, int depth,
            String expectedAssessment, boolean mastered
    ) {
        var profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID());
        profile.setBlueprintJson("""
            {"objectives":[{"objective_id":"obj-sql","skill_id":"sql","claim":"Tune queries","target_depth":3,
              "criteria":[{"criterion_id":"c1","description":"Explain plan","essential":true}]}]}
            """);
        UUID s1Id = UUID.randomUUID();
        UUID s2Id = UUID.randomUUID();
        var attempt1 = Session.builder().id(s1Id).userId(owner.getId()).attemptNumber(1)
                .status(SessionStatus.COMPLETED).stateVersion(1L).applicationProfile(profile)
                .publicJson("{\"is_finished\":true}")
                .snapshotJson("""
                    {"is_finished":true,
                     "turns":[{"turn_id":"t1","objective_id":"obj-sql","answer":"Use EXPLAIN ANALYZE",
                               "question":{"text":"How do you inspect a slow SQL query in PostgreSQL?"}}],
                     "objectives":{"obj-sql":{
                       "objective":{"objective_id":"obj-sql","skill_id":"sql","claim":"Tune queries","target_depth":3,
                         "criteria":[{"criterion_id":"c1","description":"Explain plan","essential":true}]},
                       "assessment":"%s","lifecycle":"CLOSED","turns_spent":1,
                       "evidence_history":[{"turn_id":"t1","criterion_id":"c1","independent":true,"question_depth":%d,
                         "evidence_scope":"s1","observation":"%s","performance":"%s",
                         "response_excerpt":"Use EXPLAIN ANALYZE","rationale":"Chưa nêu cách đọc nút thực thi."}]
                     }}}
                    """.formatted(assessment, depth, observation, performance))
                .build();
        var attempt2 = Session.builder().id(s2Id).userId(owner.getId()).attemptNumber(2)
                .status(SessionStatus.NOT_STARTED).stateVersion(0L).applicationProfile(profile).build();

        when(sessions.findById(s2Id)).thenReturn(Optional.of(attempt2));
        when(profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.getId()))
                .thenReturn(List.of(ProfileSkill.builder().id(UUID.randomUUID()).skillCode("sql").semanticAlignment(fit.iuh.modules.application.AnalysisEnums.SemanticAlignment.MATCH).build()));
        when(inputs.skills(attempt2)).thenReturn(json.read("[{\"jd_skill_id\":\"sql\"}]"));
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId()))
                .thenReturn(List.of(attempt2, attempt1));
        var aiResult = json.read("{\"snapshot\":{\"state_version\":1},\"public\":{\"state_version\":1}}");
        when(ai.compute(eq("start"), any())).thenReturn(aiResult);
        when(store.commit(any())).thenReturn(aiResult.path("public"));

        service.start(s2Id, owner, EvidenceDtos.Config.defaults());

        var payloadCaptor = org.mockito.ArgumentCaptor.forClass(com.fasterxml.jackson.databind.JsonNode.class);
        verify(ai).compute(eq("start"), payloadCaptor.capture());
        var priorAttempts = payloadCaptor.getValue().path("prior_attempts");
        assertThat(priorAttempts.path("objective_assessments").path("obj-sql").asText())
                .isEqualTo(expectedAssessment);
        assertThat(priorAttempts.path("criterion_assessments").path("c1").asText(""))
                .isEqualTo("INSUFFICIENT_EVIDENCE".equals(expectedAssessment) ? "" : expectedAssessment);
        assertThat(priorAttempts.path("mastered_skill_ids"))
                .isEqualTo(json.read(mastered ? "[\"sql\"]" : "[]"));
        assertThat(priorAttempts.path("prior_question_stems").get(0).asText())
                .isEqualTo("How do you inspect a slow SQL query in PostgreSQL?");
    }

    @Test void voiceContextLoadsPublicStateAndRichSkillTermsInOneRead() {
        var s = session();
        s.setStateVersion(2L);
        s.setPublicJson("{\"state_version\":2,\"config\":{\"interaction_mode\":\"VOICE\"}}");
        s.setSnapshotJson("""
            {"skills":[
               {"jd_skill_id":"sql_optimization","jd_skill_name":"SQL Optimization","matched_cv_skill_name":"PostgreSQL Indexing"},
               {"jd_skill_id":"spring_boot"}
             ]}
            """);

        var ctx = service.voiceContext(sid, owner);
        assertThat(ctx.state().path("state_version").asInt()).isEqualTo(2);
        assertThat(ctx.terms()).containsExactly("SQL Optimization", "PostgreSQL Indexing", "spring boot");
        verify(sessions, times(1)).findById(sid);
    }

    @Test void priorPracticeAttemptsShareQuestionStemsWithoutLeakingAssessments() {
        var profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID());
        profile.setBlueprintJson("""
            {"objectives":[{"objective_id":"obj-sql","skill_id":"sql","claim":"Tune queries","target_depth":3,
              "criteria":[{"criterion_id":"c1","description":"Explain plan","essential":true}]}]}
            """);
        UUID practiceId = UUID.randomUUID();
        UUID nextId = UUID.randomUUID();
        var practice = Session.builder().id(practiceId).userId(owner.getId()).attemptNumber(1)
                .status(SessionStatus.COMPLETED).stateVersion(1L).applicationProfile(profile)
                .publicJson("{\"is_finished\":true}")
                .snapshotJson("""
                    {"is_finished":true,
                     "config":{"session_purpose":"PRACTICE"},
                     "turns":[{"turn_id":"t1","objective_id":"obj-sql","answer":"Use EXPLAIN ANALYZE",
                               "question":{"text":"How do you inspect a slow SQL query?"}}],
                     "objectives":{"obj-sql":{
                       "objective":{"objective_id":"obj-sql","skill_id":"sql","claim":"Tune queries","target_depth":3,
                         "criteria":[{"criterion_id":"c1","description":"Explain plan","essential":true}]},
                       "assessment":"DEMONSTRATED_AT_TARGET","lifecycle":"CLOSED","turns_spent":1
                     }}}
                    """)
                .build();
        var nextAssess = Session.builder().id(nextId).userId(owner.getId()).attemptNumber(2)
                .status(SessionStatus.NOT_STARTED).stateVersion(0L).applicationProfile(profile).build();

        when(sessions.findById(nextId)).thenReturn(Optional.of(nextAssess));
        when(profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.getId()))
                .thenReturn(List.of(ProfileSkill.builder().id(UUID.randomUUID()).skillCode("sql").semanticAlignment(fit.iuh.modules.application.AnalysisEnums.SemanticAlignment.MATCH).build()));
        when(inputs.skills(nextAssess)).thenReturn(json.read("[{\"jd_skill_id\":\"sql\"}]"));
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId()))
                .thenReturn(List.of(nextAssess, practice));
        var aiResult = json.read("{\"snapshot\":{\"state_version\":1},\"public\":{\"state_version\":1}}");
        when(ai.compute(eq("start"), any())).thenReturn(aiResult);
        when(store.commit(any())).thenReturn(aiResult.path("public"));

        service.start(nextId, owner, EvidenceDtos.Config.defaults());

        var payloadCaptor = org.mockito.ArgumentCaptor.forClass(com.fasterxml.jackson.databind.JsonNode.class);
        verify(ai).compute(eq("start"), payloadCaptor.capture());
        var priorAttempts = payloadCaptor.getValue().path("prior_attempts");
        assertThat(priorAttempts.path("objective_assessments").isEmpty()).isTrue();
        assertThat(priorAttempts.path("mastered_skill_ids").isEmpty()).isTrue();
        assertThat(priorAttempts.path("prior_question_stems").get(0).asText())
                .isEqualTo("How do you inspect a slow SQL query?");
    }
}

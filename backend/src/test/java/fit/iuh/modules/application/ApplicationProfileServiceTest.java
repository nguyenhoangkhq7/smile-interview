package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.*;
import fit.iuh.modules.session.entity.*;
import fit.iuh.modules.session.repository.*;
import fit.iuh.modules.skillgap.client.SkillGapClient;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.SkillGapResultDto;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ApplicationProfileServiceTest {
    private final ApplicationProfileRepository profiles = mock(ApplicationProfileRepository.class);
    private final SessionRepository sessions = mock(SessionRepository.class);
    private final ProfileRubricSyncService rubricSync = mock(ProfileRubricSyncService.class);
    private final EvidenceJson json = new EvidenceJson(new ObjectMapper());
    private final ApplicationProfileService service = new ApplicationProfileService(profiles, sessions, rubricSync, json);
    private final User owner = User.builder().id(UUID.randomUUID()).build();
    private final String defaultSkillsJson = "[{\"jd_skill_id\":\"sql\",\"job_tasks\":[],\"jd_evidence_spans\":[],\"importance_weight\":1}]";

    private ApplicationProfile profile() {
        ApplicationProfile profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID()); profile.setUserId(owner.getId());
        profile.setStatus(ApplicationProfile.STATUS_ACTIVE);
        profile.setRoleTitle("Backend");
        profile.setAnalysisReport(ProfileAnalysisReport.builder().version(UUID.randomUUID()).build());
        profile.setResume(Resume.builder().id(UUID.randomUUID()).userId(owner.getId()).fileName("cv.pdf").rawText("CV").build());
        profile.setJobDescription(JobDescription.builder().id(UUID.randomUUID()).userId(owner.getId()).title("JD").rawText("JD text").build());
        when(rubricSync.hasAnalysis(profile.getId())).thenReturn(true);
        when(rubricSync.reconstructReportNode(profile.getId())).thenReturn(com.fasterxml.jackson.databind.node.JsonNodeFactory.instance.objectNode());
        return profile;
    }

    private final EvidenceAiClient ai = mock(EvidenceAiClient.class);

    private ApplicationProfileService calibratedService() {
        var enabled = new ApplicationProfileService(profiles, sessions, rubricSync, json, ai);
        org.springframework.test.util.ReflectionTestUtils.setField(enabled, "calibrationEnabled", true);
        return enabled;
    }

    @Test void calibrationEnabledDefaultsToTrueInConfigurationBinding() throws Exception {
        var field = ApplicationProfileService.class.getDeclaredField("calibrationEnabled");
        var annotation = field.getAnnotation(org.springframework.beans.factory.annotation.Value.class);
        assertThat(annotation).isNotNull();
        assertThat(annotation.value()).isEqualTo("${app.interview.calibration-enabled:true}");
    }

    @Test void resolvesFullJdBeforePrewarmAndKeepsTheInitialLevel() {
        var enabled = calibratedService();
        var profile = profile();
        profile.setStatus(ApplicationProfile.STATUS_DRAFT);
        String jd = "Java ".repeat(2000) + "3 năm kinh nghiệm";
        profile.getJobDescription().setRawText(jd);
        when(ai.resolveSeniority("Backend", jd)).thenReturn(json.read("""
                {"target_seniority":"MIDDLE","source":"JD","evidence":["3 năm kinh nghiệm"]}
                """));
        enabled.setInitialLevel(profile, null);
        enabled.setInitialLevel(profile, InterviewSeniority.Level.SENIOR);
        var payload = enabled.buildBlueprintPayload(profile, json.read(defaultSkillsJson));
        assertThat(payload).containsEntry("calibration_version", "v1")
                .containsEntry("seniority", Map.of("target_seniority", "MIDDLE", "source", "JD",
                        "evidence", List.of("3 năm kinh nghiệm")));
        verify(ai, only()).resolveSeniority("Backend", jd);
    }

    @Test void onlyTheOwnerOfADraftCanRequestASuggestion() {
        var enabled = calibratedService();
        var profile = profile();
        var other = User.builder().id(UUID.randomUUID()).build();
        when(profiles.findById(profile.getId())).thenReturn(Optional.of(profile));
        assertThat(enabled.suggest(profile.getId(), owner).enabled()).isFalse();
        profile.setStatus(ApplicationProfile.STATUS_DRAFT);
        assertThatThrownBy(() -> enabled.suggest(profile.getId(), other))
                .isInstanceOfSatisfying(ResponseStatusException.class, e -> assertThat(e.getStatusCode().value()).isEqualTo(403));
        assertThat(service.suggest(profile.getId(), owner).enabled()).isFalse();
        verifyNoInteractions(ai);
    }

    @Test void savingADraftLocksTheSelectedLevelEvenWhenActivationIsRetried() {
        var enabled = calibratedService();
        var draft = profile();
        draft.setStatus(ApplicationProfile.STATUS_DRAFT);
        when(profiles.findById(draft.getId())).thenReturn(Optional.of(draft));
        when(profiles.lockById(draft.getId())).thenReturn(Optional.of(draft));
        when(profiles.saveAndFlush(draft)).thenReturn(draft);
        when(rubricSync.reconstructSkillsNode(draft.getId())).thenReturn((ArrayNode) json.read(defaultSkillsJson));
        when(ai.resolveSeniority("Backend", draft.getJdText())).thenReturn(json.read("""
                {"target_seniority":"MIDDLE","source":"JD","evidence":["3 năm kinh nghiệm"]}
                """));
        var version = draft.getAnalysisReport().getVersion();
        assertThat(enabled.suggest(draft.getId(), owner).seniority().targetSeniority()).isEqualTo(InterviewSeniority.Level.MIDDLE);
        var first = enabled.activate(owner, draft.getId(), new ApplicationProfileService.Activate(
                "Backend", null, version, InterviewSeniority.Level.JUNIOR));
        var retry = enabled.activate(owner, draft.getId(), new ApplicationProfileService.Activate(
                "Backend", null, version, InterviewSeniority.Level.SENIOR));
        assertThat(first.seniority()).isEqualTo(InterviewSeniority.selected(InterviewSeniority.Level.JUNIOR));
        assertThat(retry.seniority()).isEqualTo(first.seniority());
        assertThat(enabled.suggest(draft.getId(), owner).enabled()).isFalse();
        verify(ai).resolveSeniority(anyString(), anyString());
        verify(profiles).saveAndFlush(draft);
        verify(sessions).save(any());
        verify(rubricSync, never()).publishRevision(any(), any());
    }

    @Test void seniorityEndpointDoesNotAcceptUpdates() throws Exception {
        var controller = new ApplicationProfileController(service, json, mock(ApplicationCompetencyService.class),
                mock(InterviewExpiry.class));
        var mvc = MockMvcBuilders.standaloneSetup(controller).build();
        mvc.perform(put("/api/v1/application-profiles/{id}/seniority", UUID.randomUUID())
                .contentType("application/json").content("{\"targetSeniority\":\"SENIOR\"}"))
                .andExpect(status().isMethodNotAllowed());
        verifyNoInteractions(profiles, ai);
    }

    @Test void activatesDraftProfileAndIsIdempotent() {
        when(profiles.saveAndFlush(any())).thenAnswer(invocation -> invocation.getArgument(0));
        var draft = profile();
        draft.setStatus(ApplicationProfile.STATUS_DRAFT);
        when(profiles.lockById(draft.getId())).thenReturn(Optional.of(draft));
        when(rubricSync.reconstructSkillsNode(draft.getId())).thenReturn((ArrayNode) json.read(defaultSkillsJson));
        var request = new ApplicationProfileService.Activate("Company A", "A", draft.getAnalysisReport().getVersion());
        var result = service.activate(owner, draft.getId(), request);
        assertThat(result.title()).isEqualTo("Company A");
        assertThat(draft.isDraft()).isFalse();
        verify(sessions, times(1)).save(argThat(s -> s.getApplicationProfile() == draft && s.getAttemptNumber() == 1));
        assertThat(service.activate(owner, draft.getId(), request).id()).isEqualTo(result.id());
        verify(profiles, times(1)).saveAndFlush(any());
        verify(sessions, times(1)).save(any());
    }

    @Test void newAttemptLinksProfileWithoutDuplicatingDocumentsAndReusesPendingAttempt() {
        var profile = profile();
        when(profiles.lockById(profile.getId())).thenReturn(Optional.of(profile));
        var old = Session.builder().id(UUID.randomUUID()).applicationProfile(profile).attemptNumber(1)
                .status(SessionStatus.COMPLETED).stateVersion(2L).build();
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId())).thenReturn(List.of(old));
        var created = service.newAttempt(profile.getId(), owner);
        var captor = org.mockito.ArgumentCaptor.forClass(Session.class);
        verify(sessions).save(captor.capture());
        var fresh = captor.getValue();
        assertThat(created.number()).isEqualTo(2);
        assertThat(fresh.getApplicationProfile()).isEqualTo(profile);
        assertThat(fresh.getResume()).isNull();
        assertThat(fresh.getJobDescription()).isNull();
        assertThat(fresh.getStateVersion()).isZero();
        assertThat(fresh.getPublicJson()).isNull();
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId())).thenReturn(List.of(fresh, old));
        assertThat(service.newAttempt(profile.getId(), owner).id()).isEqualTo(created.id());
        verify(sessions, times(1)).save(any());
    }

    @Test void activatingAnOlderAnalysisKeepsTheProfileAsADraft() {
        var draft = profile();
        draft.setStatus(ApplicationProfile.STATUS_DRAFT);
        when(profiles.lockById(draft.getId())).thenReturn(Optional.of(draft));
        when(rubricSync.reconstructSkillsNode(draft.getId())).thenReturn((ArrayNode) json.read(defaultSkillsJson));

        assertThatThrownBy(() -> service.activate(owner, draft.getId(),
                new ApplicationProfileService.Activate("Backend", null, UUID.randomUUID())))
                .isInstanceOfSatisfying(ResponseStatusException.class,
                        error -> assertThat(error.getStatusCode().value()).isEqualTo(409));
        assertThat(draft.isDraft()).isTrue();
        verifyNoInteractions(sessions);
    }

    @Test void runningAttemptBlocksAnotherAndOtherUsersCannotAccess() {
        var profile = profile();
        when(profiles.lockById(profile.getId())).thenReturn(Optional.of(profile));
        when(profiles.findById(profile.getId())).thenReturn(Optional.of(profile));
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId())).thenReturn(List.of(
                Session.builder().id(UUID.randomUUID()).status(SessionStatus.IN_PROGRESS).attemptNumber(1).stateVersion(1L).build()));
        assertThatThrownBy(() -> service.newAttempt(profile.getId(), owner)).isInstanceOfSatisfying(ResponseStatusException.class,
                ex -> assertThat(ex.getStatusCode().value()).isEqualTo(409));
        var stranger = User.builder().id(UUID.randomUUID()).build();
        assertThatThrownBy(() -> service.get(profile.getId(), stranger)).isInstanceOfSatisfying(ResponseStatusException.class,
                ex -> assertThat(ex.getStatusCode().value()).isEqualTo(403));
        assertThatThrownBy(() -> service.newAttempt(profile.getId(), stranger)).isInstanceOf(ResponseStatusException.class);
        verify(sessions, never()).save(any());
    }

    @Test void profileInputNeverCallsAnalysisPipelineAgain() {
        SkillGapClient gaps = mock(SkillGapClient.class);
        var profile = profile();
        var session = Session.builder().id(UUID.randomUUID()).applicationProfile(profile).build();
        when(rubricSync.reconstructSkillsNode(profile.getId())).thenReturn((ArrayNode) json.read("""
                [{"jd_skill_id":"sql","job_tasks":[],"jd_evidence_spans":["Tối ưu SQL"],
                  "importance_weight":1,"candidate_proficiency":3,"suggested_strategy":"PROBE_DEPTH"}]
                """));
        var skills = new EvidenceInputs(gaps, rubricSync, json).skills(session);
        assertThat(skills).isEqualTo(json.read("""
                [{"jd_skill_id":"sql","job_tasks":[],"jd_evidence_spans":["Tối ưu SQL"],"importance_weight":1}]
                """));
        verifyNoInteractions(gaps);
    }

    @Test void missingAnalysisAndForeignSourceAreRejected() {
        var unanalyzedDraft = profile();
        unanalyzedDraft.setStatus(ApplicationProfile.STATUS_DRAFT);
        when(rubricSync.hasAnalysis(unanalyzedDraft.getId())).thenReturn(false);
        when(rubricSync.reconstructReportNode(unanalyzedDraft.getId())).thenReturn(null);
        when(profiles.lockById(unanalyzedDraft.getId())).thenReturn(Optional.of(unanalyzedDraft));
        when(rubricSync.reconstructSkillsNode(unanalyzedDraft.getId())).thenReturn((ArrayNode) json.read("[]"));
        var request = new ApplicationProfileService.Activate("Profile", null, null);
        assertThatThrownBy(() -> service.activate(owner, unanalyzedDraft.getId(), request))
                .isInstanceOfSatisfying(ResponseStatusException.class, ex -> assertThat(ex.getStatusCode().value()).isEqualTo(422));
        assertThatThrownBy(() -> service.activate(User.builder().id(UUID.randomUUID()).build(), unanalyzedDraft.getId(), request))
                .isInstanceOfSatisfying(ResponseStatusException.class, ex -> assertThat(ex.getStatusCode().value()).isEqualTo(403));
        verify(profiles, never()).saveAndFlush(any());
    }

    @Test void incompleteJdCoverageKeepsTheProfileAsADraft() {
        var draft = profile();
        draft.setStatus(ApplicationProfile.STATUS_DRAFT);
        when(profiles.lockById(draft.getId())).thenReturn(Optional.of(draft));
        when(rubricSync.reconstructSkillsNode(draft.getId())).thenReturn((ArrayNode) json.read("""
                [{"jd_skill_id":"sql","job_tasks":[],"importance_weight":1,"jd_task_coverage":"INCOMPLETE"}]
                """));

        assertThatThrownBy(() -> service.activate(owner, draft.getId(), new ApplicationProfileService.Activate("Profile", null,
                draft.getAnalysisReport().getVersion())))
                .isInstanceOfSatisfying(ResponseStatusException.class, error -> {
                    assertThat(error.getStatusCode().value()).isEqualTo(422);
                    assertThat(error.getReason()).contains("Chưa xác minh đủ nhiệm vụ");
                });
        assertThat(draft.isDraft()).isTrue();
        verifyNoInteractions(sessions);
    }

    @Test void module2CoverageAndSourceOutcomesReachBlueprintPayload() throws Exception {
        var profile = profile();
        var original = "Diagnose the incident and confirm recovery";
        profile.getJobDescription().setRawText(original);
        var mapper = new ObjectMapper();
        var skill = mapper.readValue("""
                {"jd_skill_id":"incident","importance_weight":1,"jd_task_coverage":"VERIFIED",
                 "job_tasks":[{"evidence_spans":["Diagnose the incident and confirm recovery"],
                               "source_start":0,"source_outcomes":["Diagnose the incident","confirm recovery"]}]}
                """, SkillGapResultDto.class);
        JsonNode serialized = mapper.valueToTree(skill);
        var skills = mapper.createArrayNode().add(serialized);
        var payload = json.tree(service.buildBlueprintPayload(profile, skills));
        assertThat(payload.path("skills").get(0).path("jd_task_coverage").asText()).isEqualTo("VERIFIED");
        assertThat(payload.path("skills").get(0).path("job_tasks").get(0).path("source_outcomes"))
                .isEqualTo(json.read("[\"Diagnose the incident\",\"confirm recovery\"]"));
        assertThat(payload.path("verification_sources").path("jd").path(original).asText()).isEqualTo(original);
    }

    @Test void retryRequiresOwnerAndSkipsPublishedBlueprint() {
        var profile = profile();
        var enabled = calibratedService();
        when(profiles.findById(profile.getId())).thenReturn(Optional.of(profile));
        assertThatThrownBy(() -> enabled.retryBlueprint(profile.getId(), User.builder().id(UUID.randomUUID()).build()))
                .isInstanceOfSatisfying(ResponseStatusException.class, ex -> assertThat(ex.getStatusCode().value()).isEqualTo(403));
        profile.setBlueprintJson("{\"objectives\":[{}]}");
        enabled.retryBlueprint(profile.getId(), owner);
        verify(rubricSync, never()).reconstructSkillsNode(profile.getId());
        verifyNoInteractions(ai);
    }

    @Test void retrySharesRunningPreparationAndCanRecoverAfterFailure() {
        var profile = profile();
        var enabled = calibratedService();
        var id = profile.getId();
        when(profiles.findById(id)).thenReturn(Optional.of(profile));
        when(rubricSync.reconstructSkillsNode(id)).thenReturn((ArrayNode) json.read(defaultSkillsJson));
        var blueprint = json.read("{\"objectives\":[{\"skill_id\":\"sql\"}]}");
        when(ai.blueprint(any())).thenAnswer(invocation -> {
            enabled.retryBlueprint(id, owner);
            throw new IllegalStateException("temporary outage");
        }).thenReturn(blueprint);
        enabled.prewarmBlueprint(id, Map.of());
        verify(rubricSync, never()).reconstructSkillsNode(id);
        enabled.retryBlueprint(id, owner);
        verify(rubricSync, timeout(3000)).savePrewarmedBlueprintIfAbsent(id, blueprint);
        verify(ai, times(2)).blueprint(any());
    }

    @Test void preservesRichModule2ContextAndPrewarmsBlueprintConditionally() {
        SkillGapClient gaps = mock(SkillGapClient.class);
        var profile = profile();
        profile.setCompany("Smile Tech");
        profile.getJobDescription().setRawText("Thiết kế hệ thống phân tán Java Spring Boot");
        profile.getResume().setRawText("Xây dựng REST API\nbằng Java Spring.");
        var richSkills = (ArrayNode) json.read("""
                [{"jd_skill_id":"spring_boot","jd_skill_name":"Spring Boot",
                  "matched_cv_skill_name":"Java Spring","semantic_alignment":"PARTIAL",
                  "context_job":"Xây dựng REST API tại công ty cũ","job_tasks":[],
                  "cv_evidence_spans":["Xây dựng REST API bằng Java Spring.","Trích dẫn không có trong CV"],
                  "jd_evidence_spans":["Spring Boot"],"importance_weight":0.9}]
                """);
        when(rubricSync.reconstructSkillsNode(profile.getId())).thenReturn(richSkills);
        var session = Session.builder().id(UUID.randomUUID()).applicationProfile(profile).build();
        var evidenceInputs = new EvidenceInputs(gaps, rubricSync, json);
        var skills = evidenceInputs.skills(session);
        verify(rubricSync).reconstructSkillsNode(profile.getId());
        var first = skills.get(0);
        assertThat(first.path("jd_skill_name").asText()).isEqualTo("Spring Boot");
        assertThat(first.path("matched_cv_skill_name").asText()).isEqualTo("Java Spring");
        assertThat(first.path("semantic_alignment").asText()).isEqualTo("PARTIAL");
        assertThat(first.path("context_job").asText()).isEqualTo("Xây dựng REST API tại công ty cũ");

        EvidenceAiClient ai = mock(EvidenceAiClient.class);
        var blueprint = json.read("{\"objectives\":[{\"objective_id\":\"obj-1\",\"skill_id\":\"spring_boot\"}]}");
        when(ai.blueprint(any())).thenReturn(blueprint);

        var prewarmService = new ApplicationProfileService(profiles, sessions, rubricSync, json, ai);
        var payload = prewarmService.buildBlueprintPayload(profile, richSkills);
        assertThat(payload.get("skills")).isEqualTo(skills);
        assertThat(json.tree(payload).path("verification_sources")).isEqualTo(json.read("""
                {"cv_document":"Xây dựng REST API\\nbằng Java Spring.",
                 "jd_document":"Thiết kế hệ thống phân tán Java Spring Boot",
                 "cv":{"Xây dựng REST API bằng Java Spring.":"Xây dựng REST API\\nbằng Java Spring."},
                 "jd":{"Spring Boot":"Spring Boot"}}
                """));
        when(profiles.findById(profile.getId())).thenReturn(Optional.of(profile));
        prewarmService.prewarmBlueprint(profile.getId(), payload);

        verify(ai).blueprint(payload);
        verify(rubricSync).savePrewarmedBlueprintIfAbsent(profile.getId(), blueprint);
    }
}

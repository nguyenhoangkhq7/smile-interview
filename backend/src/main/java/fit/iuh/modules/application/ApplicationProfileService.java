package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.*;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.*;
import jakarta.validation.constraints.*;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.server.ResponseStatusException;

import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.*;
import java.util.concurrent.CompletableFuture;

@Service
@Slf4j
public class ApplicationProfileService {
    private static final int MAX_COMPANY_LENGTH = 200;
    private static final int MAX_ROLE_TITLE_LENGTH = 200;
    private static final int MAX_JD_SUMMARY_LENGTH = 1500;
    private static final String DEFAULT_ROLE_TITLE = "vị trí ứng tuyển";

    private final ApplicationProfileRepository profiles;
    private final SessionRepository sessions;
    private final ProfileRubricSyncService rubricSync;
    private final EvidenceJson json;
    private final EvidenceAiClient ai;
    @org.springframework.beans.factory.annotation.Value("${app.interview.calibration-enabled:false}")
    private boolean calibrationEnabled;

    @Autowired
    public ApplicationProfileService(
            ApplicationProfileRepository profiles,
            SessionRepository sessions,
            ProfileRubricSyncService rubricSync,
            EvidenceJson json,
            EvidenceAiClient ai) {
        this.profiles = profiles;
        this.sessions = sessions;
        this.rubricSync = rubricSync;
        this.json = json;
        this.ai = ai;
    }

    public ApplicationProfileService(
            ApplicationProfileRepository profiles,
            SessionRepository sessions,
            ProfileRubricSyncService rubricSync,
            EvidenceJson json) {
        this(profiles, sessions, rubricSync, json, null);
    }

    public record Activate(@NotBlank @Size(max = 200) String title, @Size(max = 200) String company,
                           UUID analysisVersion, InterviewSeniority.Level targetSeniority) {
        public Activate(String title, String company, UUID analysisVersion) {
            this(title, company, analysisVersion, null);
        }
    }
    public record ChangeLevel(@NotNull InterviewSeniority.Level targetSeniority, @NotNull UUID analysisVersion,
                              @NotNull @Min(0) Integer expectedRevision) {}
    public record Suggestion(boolean enabled, InterviewSeniority seniority) {}
    public record Draft(UUID id, String title, String roleTitle, String cvFilename, String jdTitle,
                        Instant createdAt, boolean analyzed, InterviewSeniority seniority) {}
    public record Attempt(UUID id, int number, String status, Instant startedAt,
                          Instant endedAt, int answeredCount, String terminationReason, EvidenceDtos.ChecklistRef recheck) {}
    public record View(UUID id, String title, String company, String roleTitle, String cvFilename,
                       String jdTitle, String jdFilename, Instant createdAt, JsonNode skills, JsonNode analysis,
                       List<Attempt> attempts, InterviewSeniority seniority, int blueprintRevision,
                       UUID analysisVersion, boolean calibrationEnabled) {}
    public record Documents(String cvFilename, String cvFileUrl, String cvText,
                            String jdTitle, String jdFilename, String jdFileUrl, String jdText) {}
    public record TrashView(View profile, Instant deletedAt, Instant expiresAt) {}

    /** Turns an analyzed DRAFT into an ACTIVE profile and opens its first (not yet started) attempt. */
    @Transactional
    public View activate(User user, UUID id, Activate request) {
        ApplicationProfile profile = profiles.lockById(id)
                .filter(p -> !p.isPractice())
                .orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        if (profile.getDeletedAt() != null) throw error(HttpStatus.GONE, "Application profile is in the trash");
        if (!profile.isDraft()) {
            return view(profile);
        }
        JsonNode skillsNode = rubricSync.reconstructSkillsNode(profile.getId());
        if (!rubricSync.hasAnalysis(profile.getId()) || !EvidenceInputs.hasTaskContract(skillsNode)) {
            throw error(HttpStatus.UNPROCESSABLE_ENTITY, "Complete CV/JD analysis before creating an application profile");
        }
        if (EvidenceInputs.hasIncompleteJdCoverage(skillsNode)) {
            throw error(HttpStatus.UNPROCESSABLE_ENTITY, "Chưa xác minh đủ nhiệm vụ trong JD. Hãy phân tích lại hồ sơ.");
        }
        if (request.analysisVersion() == null || profile.getAnalysisReport() == null
                || !request.analysisVersion().equals(profile.getAnalysisReport().getVersion())) {
            throw error(HttpStatus.CONFLICT, "Bản phân tích đã thay đổi. Hãy tải kết quả mới nhất rồi lưu hồ sơ.");
        }
        setInitialLevel(profile, request.targetSeniority());
        profile.setTitle(request.title().trim());
        profile.setCompany(request.company() == null ? null : request.company().trim());
        profile.setStatus(ApplicationProfile.STATUS_ACTIVE);
        profile = profiles.saveAndFlush(profile);

        sessions.save(Session.builder()
                .id(UUID.randomUUID())
                .userId(user.getId())
                .applicationProfile(profile)
                .attemptNumber(1)
                .roleTitle(profile.getRoleTitle())
                .status(SessionStatus.NOT_STARTED)
                .sessionPurpose("ASSESSMENT")
                .createdAt(Instant.now())
                .build());

        scheduleBlueprintPrewarm(profile, skillsNode);
        return view(profile);
    }

    @Transactional(readOnly = true)
    public List<Draft> listDrafts(User user) {
        return profiles.findByUserIdAndStatusAndDeletedAtIsNullOrderByCreatedAtDesc(user.getId(), ApplicationProfile.STATUS_DRAFT)
                .stream()
                .map(p -> new Draft(p.getId(), p.getTitle(), p.getRoleTitle(), p.getCvFilename(), p.getJdTitle(),
                        p.getCreatedAt(), rubricSync.hasAnalysis(p.getId()), InterviewSeniority.from(p)))
                .toList();
    }

    @Transactional
    public void deleteDraft(UUID id, User user) {
        ApplicationProfile profile = profiles.lockById(id)
                .orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        if (!profile.isDraft()) throw error(HttpStatus.CONFLICT, "Only drafts can be discarded");
        profiles.delete(profile);
    }

    private void scheduleBlueprintPrewarm(ApplicationProfile profile, JsonNode rawSkills) {
        if (ai == null || profile.getId() == null || profile.getBlueprintJson() != null) {
            return;
        }
        UUID profileId = profile.getId();
        Map<String, Object> payload = buildBlueprintPayload(profile, rawSkills);
        Runnable task = () -> CompletableFuture.runAsync(() -> prewarmBlueprint(profileId, payload));
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    task.run();
                }
            });
        } else {
            task.run();
        }
    }

    void prewarmBlueprint(UUID profileId, Map<String, Object> payload) {
        if (ai == null || profileId == null) {
            return;
        }
        try {
            JsonNode blueprint = ai.blueprint(payload);
            if (blueprint != null && blueprint.path("objectives").isArray() && !blueprint.path("objectives").isEmpty()) {
                boolean updated = rubricSync.savePrewarmedBlueprintIfAbsent(profileId, blueprint);
                log.info("Prewarmed blueprint for profile_id={} updated={}", profileId, updated);
            }
        } catch (Exception ex) {
            log.debug("Background blueprint prewarm skipped for profile_id={} ({})", profileId, ex.getClass().getSimpleName());
        }
    }

    Map<String, Object> buildBlueprintPayload(ApplicationProfile profile, JsonNode rawSkills) {
        var evidenceInputs = new EvidenceInputs(null, null, json);
        JsonNode interviewSkills = evidenceInputs.enrichPersonalization(evidenceInputs.interviewSkills(rawSkills), rawSkills);
        var opening = new HashMap<String, Object>();
        opening.put("company", clip(profile.getCompany(), MAX_COMPANY_LENGTH));
        opening.put("role_title", clip(firstNonBlank(profile.getRoleTitle(), profile.getJdTitle(), DEFAULT_ROLE_TITLE), MAX_ROLE_TITLE_LENGTH));
        opening.put("jd_summary", clip(profile.getJdText(), MAX_JD_SUMMARY_LENGTH));
        var payload = new HashMap<String, Object>();
        payload.put("skills", interviewSkills);
        payload.put("opening", opening);
        payload.put("verification_sources",
                EvidenceInputs.verificationSources(interviewSkills, profile.getCvText(), profile.getJdText()));
        var level = InterviewSeniority.from(profile);
        if (level != null) level.applyTo(payload);
        return payload;
    }

    Map<String, Object> buildBlueprintPayload(ApplicationProfile profile) {
        return buildBlueprintPayload(profile, rubricSync.reconstructSkillsNode(profile.getId()));
    }

    void setInitialLevel(ApplicationProfile profile, InterviewSeniority.Level choice) {
        if (choice != null && !calibrationEnabled)
            throw error(HttpStatus.CONFLICT, "Tính năng chọn cấp độ chưa được bật.");
        if (calibrationEnabled) resolveLevel(profile, choice).saveOn(profile);
    }

    private InterviewSeniority resolveLevel(ApplicationProfile profile, InterviewSeniority.Level choice) {
        if (choice != null) return InterviewSeniority.selected(choice);
        return InterviewSeniority.resolved(ai.resolveSeniority(
                firstNonBlank(profile.getRoleTitle(), profile.getJdTitle(), DEFAULT_ROLE_TITLE), profile.getJdText()));
    }

    public Suggestion suggest(UUID id, User user) {
        var profile = profiles.findById(id).filter(p -> p.getDeletedAt() == null)
                .orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        return new Suggestion(calibrationEnabled, calibrationEnabled ? resolveLevel(profile, null) : null);
    }

    /** Build outside the publication transaction. Only a matching revision can win the SQL update. */
    public int changeLevel(UUID id, User user, ChangeLevel request) {
        var profile = profiles.findById(id).orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        requireActive(profile);
        if (!calibrationEnabled || profile.getAnalysisReport() == null
                || !request.analysisVersion().equals(profile.getAnalysisReport().getVersion())
                || request.expectedRevision() != profile.getBlueprintRevision()) throw staleRevision();
        var choice = InterviewSeniority.selected(request.targetSeniority());
        if (choice.equals(InterviewSeniority.from(profile))) return profile.getBlueprintRevision();
        var payload = buildBlueprintPayload(profile);
        choice.applyTo(payload);
        var blueprint = ai.blueprint(payload);
        if (blueprint == null || !"v1".equals(blueprint.path("calibration_version").asText())
                || !json.tree(payload.get("seniority")).equals(blueprint.path("seniority")))
            throw error(HttpStatus.BAD_GATEWAY, "Bộ tiêu chí trả về không khớp với cấp độ.");
        int revision = rubricSync.publishRevision(profile, blueprint);
        if (revision < 0) throw staleRevision();
        return revision;
    }

    private ResponseStatusException staleRevision() {
        return error(HttpStatus.CONFLICT, "Không thể đổi cấp độ trên phiên bản này. Hãy tải lại hồ sơ.");
    }

    private static String firstNonBlank(String... values) {
        for (String value : values) {
            if (value != null && !value.isBlank()) return value;
        }
        return "";
    }

    private static String clip(String value, int maxLength) {
        if (value == null) return "";
        String normalized = value.trim().replaceAll("\\s+", " ");
        return normalized.length() <= maxLength ? normalized : normalized.substring(0, maxLength);
    }

    @Transactional(readOnly = true)
    public List<View> list(User user) {
        return profiles.findByUserIdAndStatusAndDeletedAtIsNullOrderByCreatedAtDesc(user.getId(), ApplicationProfile.STATUS_ACTIVE).stream().map(this::view).toList();
    }

    @Transactional(readOnly = true)
    public List<TrashView> trash(User user) {
        Instant now = Instant.now();
        return profiles.findByUserIdAndStatusAndDeletedAtIsNotNullOrderByDeletedAtDesc(user.getId(), ApplicationProfile.STATUS_ACTIVE).stream()
                .filter(profile -> profile.getDeletedAt().plus(30, ChronoUnit.DAYS).isAfter(now))
                .map(profile -> new TrashView(view(profile), profile.getDeletedAt(), profile.getDeletedAt().plus(30, ChronoUnit.DAYS)))
                .toList();
    }

    @Transactional(readOnly = true)
    public View get(UUID id, User user) {
        ApplicationProfile profile = profiles.findById(id).orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        requireActive(profile);
        return view(profile);
    }

    @Transactional
    public void moveToTrash(UUID id, User user) {
        ApplicationProfile profile = profiles.lockById(id).filter(p -> !p.isPractice())
                .orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        if (profile.getDeletedAt() == null) {
            profile.setDeletedAt(Instant.now());
            profiles.save(profile);
        }
    }

    @Transactional
    public void restore(UUID id, User user) {
        ApplicationProfile profile = profiles.lockById(id).filter(p -> !p.isPractice())
                .orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        if (profile.getDeletedAt() == null) return;
        if (!profile.getDeletedAt().plus(30, ChronoUnit.DAYS).isAfter(Instant.now())) {
            throw error(HttpStatus.GONE, "The retention period has expired");
        }
        profile.setDeletedAt(null);
        profiles.save(profile);
    }

    @Transactional(readOnly = true)
    public Documents documents(UUID id, User user) {
        ApplicationProfile profile = profiles.findById(id).orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        requireActive(profile);
        var resume = profile.getResume();
        var jd = profile.getJobDescription();
        return new Documents(profile.getCvFilename(), resume.getFileUrl(), profile.getCvText(),
                profile.getJdTitle(), uploadedFilename(jd.getFileUrl(), profile.getJdTitle()), jd.getFileUrl(),
                profile.getJdText());
    }

    @Transactional
    public Attempt newAttempt(UUID id, User user) {
        ApplicationProfile profile = profiles.lockById(id).orElseThrow(() -> error(HttpStatus.NOT_FOUND, "Application profile not found"));
        requireOwner(profile.getUserId(), user);
        requireActive(profile);
        List<Session> previous = sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(id);
        for (Session attempt : previous) {
            if (attempt.getStatus() == SessionStatus.NOT_STARTED) return attempt(attempt);
            if (attempt.getStatus() == SessionStatus.IN_PROGRESS) {
                throw error(HttpStatus.CONFLICT, "Continue or finish the current interview before creating another attempt");
            }
        }
        int number = previous.stream().mapToInt(Session::getAttemptNumber).max().orElse(0) + 1;
        Session session = Session.builder()
                .id(UUID.randomUUID())
                .userId(user.getId())
                .applicationProfile(profile)
                .attemptNumber(number)
                .roleTitle(profile.getRoleTitle())
                .status(SessionStatus.NOT_STARTED)
                .sessionPurpose("ASSESSMENT")
                .createdAt(Instant.now())
                .build();
        sessions.save(session);
        return attempt(session);
    }

    private View view(ApplicationProfile profile) {
        JsonNode skillsNode = rubricSync.reconstructSkillsNode(profile.getId());
        JsonNode reportNode = rubricSync.reconstructReportNode(profile.getId());
        return new View(profile.getId(), profile.getTitle(), profile.getCompany(), profile.getRoleTitle(),
                profile.getCvFilename(), profile.getJdTitle(),
                uploadedFilename(profile.getJobDescription().getFileUrl(), profile.getJdTitle()),
                profile.getCreatedAt(),
                skillsNode,
                reportNode,
                sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId()).stream().map(this::attempt).toList(),
                InterviewSeniority.from(profile), profile.getBlueprintRevision(),
                profile.getAnalysisReport() == null ? null : profile.getAnalysisReport().getVersion(), calibrationEnabled);
    }

    private String uploadedFilename(String fileUrl, String fallback) {
        if (fileUrl == null || fileUrl.isBlank()) return fallback;
        String segment = fileUrl.substring(fileUrl.lastIndexOf('/') + 1);
        try {
            segment = URLDecoder.decode(segment, StandardCharsets.UTF_8);
        } catch (IllegalArgumentException ignored) {
        }
        return segment.replaceFirst("^\\d+_", "");
    }

    Attempt attempt(Session session) {
        JsonNode visible = session.getPublicJson() == null ? null : json.read(session.getPublicJson());
        Instant started = session.getStartedAt() != null ? session.getStartedAt() : session.getCreatedAt();
        String termination = session.getTerminationReason() != null
                ? session.getTerminationReason()
                : visible == null ? null : visible.path("report").path("termination_reason").asText(null);
        EvidenceDtos.ChecklistRef recheck = null;
        if (session.hasStartedInterview() && session.getConfigJson() != null) {
            JsonNode target = json.read(session.getConfigJson()).path("recheck");
            long taskId = target.path("taskId").asLong();
            long itemId = target.path("checklistItemId").asLong();
            if (taskId > 0 && itemId > 0) recheck = new EvidenceDtos.ChecklistRef(taskId, itemId);
        }
        return new Attempt(session.getId(), session.getAttemptNumber(), session.getStatus().apiLabel(), started,
                session.getEndedAt(), visible == null ? 0 : visible.path("turns").size(), termination, recheck);
    }

    private void requireOwner(UUID owner, User user) {
        if (user == null || !Objects.equals(owner, user.getId())) throw error(HttpStatus.FORBIDDEN, "This resource belongs to another user");
    }

    private void requireActive(ApplicationProfile profile) {
        if (profile.isDraft() || profile.isPractice()) throw error(HttpStatus.NOT_FOUND, "Application profile not found");
        if (profile.getDeletedAt() != null) throw error(HttpStatus.GONE, "Application profile is in the trash");
    }

    private ResponseStatusException error(HttpStatus status, String message) {
        return new ResponseStatusException(status, message);
    }
}

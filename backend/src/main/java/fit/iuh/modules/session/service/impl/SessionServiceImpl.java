package fit.iuh.modules.session.service.impl;

import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.InterviewReadinessEvidence;
import fit.iuh.modules.evidence.InterviewTurn;
import fit.iuh.modules.evidence.InterviewTurnRepository;
import fit.iuh.modules.session.dto.CreateSessionRequest;
import fit.iuh.modules.session.dto.SessionResponse;
import fit.iuh.modules.session.dto.UpdateSessionRequest;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.repository.SessionRepository;
import fit.iuh.modules.session.service.SessionService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.*;

@Slf4j
@Service
@RequiredArgsConstructor
public class SessionServiceImpl implements SessionService {

    private final SessionRepository sessionRepository;
    private final ProfileRubricSyncService rubricSyncService;
    private final ResumeRepository resumeRepository;
    private final JobDescriptionRepository jobDescriptionRepository;
    private final InterviewTurnRepository interviewTurnRepository;
    private final EvidenceJson evidenceJson;

    @Override
    @Transactional
    public SessionResponse createSession(User currentUser, CreateSessionRequest request) {
        User user = requireUser(currentUser);
        UUID userId = user.getId();
        UUID sessionId = request.getId() != null ? request.getId() : UUID.randomUUID();

        log.info("[SessionService] Creating/Upserting session: id={}, userId={}, roleTitle={}", sessionId, userId, request.getRoleTitle());

        Session session = sessionRepository.lockById(sessionId).orElse(null);
        if (session != null && !Objects.equals(session.getUserId(), userId)) {
            throw forbidden("This session belongs to another user");
        }
        if (session != null) {
            requireDraftWrite(session);
        } else {
            session = Session.builder()
                    .id(sessionId)
                    .userId(userId)
                    .createdAt(Instant.now())
                    .status(parseStatus(request.getStatus()))
                    .sessionPurpose("ASSESSMENT")
                    .build();
        }

        if (request.getRoleTitle() != null) {
            session.setRoleTitle(request.getRoleTitle());
        }
        if (request.getInteractionMode() != null) {
            String mode = request.getInteractionMode().trim().toUpperCase(Locale.ROOT);
            if ("TEXT".equals(mode) || "VOICE".equals(mode)) {
                session.setInteractionMode(mode);
            }
        }
        if (request.getStatus() != null) {
            SessionStatus parsed = parseStatus(request.getStatus());
            session.setStatus(parsed);
            if (parsed == SessionStatus.COMPLETED && session.getEndedAt() == null) {
                session.setEndedAt(Instant.now());
            }
        }
        if (request.getUserRating() != null) {
            session.setUserRating(validateRating(request.getUserRating()));
        }
        if (request.getUserFeedbackText() != null) {
            session.setUserFeedbackText(request.getUserFeedbackText());
        }

        if (request.getResumeId() != null) {
            Resume resume = resumeRepository.findById(request.getResumeId())
                    .orElseThrow(() -> new ResourceNotFoundException("Resume not found"));
            if (!Objects.equals(resume.getUserId(), userId)) {
                throw forbidden("This resume belongs to another user");
            }
            session.setResume(resume);
        }

        if (request.getJdId() != null) {
            JobDescription jd = jobDescriptionRepository.findById(request.getJdId())
                    .orElseThrow(() -> new ResourceNotFoundException("Job description not found"));
            if (!Objects.equals(jd.getUserId(), userId)) {
                throw forbidden("This job description belongs to another user");
            }
            session.setJobDescription(jd);
        }

        session = sessionRepository.save(session);
        var turns = interviewTurnRepository.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(sessionId);
        return toReadResponse(session, turns);
    }

    @Override
    @Transactional(readOnly = true)
    public SessionResponse getSession(User currentUser, UUID sessionId) {
        User user = requireUser(currentUser);
        Session session = sessionRepository.findById(sessionId)
                .orElseThrow(() -> new ResourceNotFoundException("Session not found with id: " + sessionId));
        requireCanRead(session.getUserId(), user, "This session belongs to another user");
        var turns = interviewTurnRepository.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(sessionId);
        return toReadResponse(session, turns);
    }

    @Override
    @Transactional(readOnly = true)
    public List<SessionResponse> getSessionsByUser(UUID userId) {
        if (userId == null) {
            return List.of();
        }
        var sessions = sessionRepository.findActiveUserSessionsOrderByCreatedAtDesc(userId);
        if (sessions.isEmpty()) {
            return List.of();
        }
        var readinessById = interviewReadiness(sessions);
        return sessions.stream()
                .map(session -> {
                    var turns = interviewTurnRepository.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(session.getId());
                    var response = toReadResponse(session, turns);
                    var outcome = readinessById.get(session.getId());
                    if (outcome != null) {
                        response.setReadinessObjectives(outcome.objectives());
                        response.setRecheckAssessment(outcome.recheckAssessment());
                    }
                    return response;
                })
                .toList();
    }

    private SessionResponse toReadResponse(Session session, List<InterviewTurn> turns) {
        String skillGapJson = null;
        String gapReportJson = null;
        if (session.getApplicationProfile() != null) {
            UUID profileId = session.getApplicationProfile().getId();
            skillGapJson = rubricSyncService.reconstructSkillsNode(profileId).toString();
            gapReportJson = rubricSyncService.reconstructReportJson(profileId);
        }
        var response = SessionResponse.from(session, turns, skillGapJson, gapReportJson);
        boolean unstartedUploadDraft = session.getStatus() == SessionStatus.IN_PROGRESS
                && !session.hasStartedInterview()
                && (turns == null || turns.isEmpty());
        if (unstartedUploadDraft) {
            response.setStatus(SessionStatus.NOT_STARTED.apiLabel());
        }
        return response;
    }

    private record HistoryOutcome(List<InterviewReadinessEvidence> objectives, String recheckAssessment) {}

    private Map<UUID, HistoryOutcome> interviewReadiness(List<Session> sessions) {
        var ids = sessions.stream()
                .filter(s -> s.getStatus() == SessionStatus.COMPLETED || s.getStatus() == SessionStatus.STOPPED_EARLY)
                .map(Session::getId)
                .toList();
        if (ids.isEmpty()) return Map.of();
        Map<UUID, HistoryOutcome> reports = new HashMap<>();
        for (var report : sessionRepository.findPublicReports(ids)) {
            try {
                var json = evidenceJson.read(report.getPublicJson());
                if (json != null) reports.put(report.getSessionId(), new HistoryOutcome(
                        InterviewReadinessEvidence.from(json), json.at("/report/recheck_criterion/assessment").asText(null)));
            } catch (IllegalStateException cause) {
                log.warn("Could not read readiness for session {}", report.getSessionId(), cause);
            }
        }
        return reports;
    }

    @Override
    @Transactional
    public SessionResponse updateSession(User currentUser, UUID sessionId, UpdateSessionRequest request) {
        User user = requireUser(currentUser);
        Session session = sessionRepository.lockById(sessionId)
                .orElseThrow(() -> new ResourceNotFoundException("Session not found with id: " + sessionId));
        requireOwner(session.getUserId(), user, "This session belongs to another user");
        if (request.getRoleTitle() != null || request.getStatus() != null || request.getEndedAt() != null) {
            requireDraftWrite(session);
        }

        if (request.getRoleTitle() != null) session.setRoleTitle(request.getRoleTitle());
        if (request.getStatus() != null) session.setStatus(parseStatus(request.getStatus()));
        if (request.getUserRating() != null) session.setUserRating(validateRating(request.getUserRating()));
        if (request.getUserFeedbackText() != null) session.setUserFeedbackText(request.getUserFeedbackText());
        if (request.getEndedAt() != null) {
            session.setEndedAt(request.getEndedAt());
        } else if (session.getStatus() == SessionStatus.COMPLETED && session.getEndedAt() == null) {
            session.setEndedAt(Instant.now());
        }

        session = sessionRepository.save(session);
        var turns = interviewTurnRepository.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(sessionId);
        return toReadResponse(session, turns);
    }

    @Override
    @Transactional
    public void deleteSession(User currentUser, UUID sessionId) {
        User user = requireUser(currentUser);
        Session session = sessionRepository.lockById(sessionId)
                .orElseThrow(() -> new ResourceNotFoundException("Session not found with id: " + sessionId));
        requireOwner(session.getUserId(), user, "This session belongs to another user");
        if (session.getApplicationProfile() != null) {
            throw new ResponseStatusException(HttpStatus.CONFLICT,
                    "Application profile attempts are retained as interview history");
        }
        sessionRepository.delete(session);
    }

    private void requireDraftWrite(Session session) {
        if (session.hasStartedInterview() || session.getApplicationProfile() != null) {
            throw new ResponseStatusException(
                    HttpStatus.CONFLICT, "V2 interview state must be updated through its interview API");
        }
    }

    @Override
    @Transactional(readOnly = true)
    public List<InterviewTurn> getSessionTurns(User currentUser, UUID sessionId) {
        User user = requireUser(currentUser);
        Session session = sessionRepository.findById(sessionId)
                .orElseThrow(() -> new ResourceNotFoundException("Session not found with id: " + sessionId));
        requireCanRead(session.getUserId(), user, "This session belongs to another user");
        return interviewTurnRepository.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(sessionId);
    }

    @Override
    @Transactional
    public UUID cloneSession(User currentUser, UUID sessionId) {
        User user = requireUser(currentUser);
        Session original = sessionRepository.findById(sessionId)
                .orElseThrow(() -> new ResourceNotFoundException("Session not found: " + sessionId));
        requireOwner(original.getUserId(), user, "This session belongs to another user");
        if (original.getApplicationProfile() != null) {
            throw new ResponseStatusException(HttpStatus.CONFLICT,
                    "Create a new attempt from the application profile");
        }
        if (original.getResume() != null) {
            requireOwner(original.getResume().getUserId(), user, "This resume belongs to another user");
        }
        if (original.getJobDescription() != null) {
            requireOwner(original.getJobDescription().getUserId(), user, "This job description belongs to another user");
        }
        UUID newSessionId = UUID.randomUUID();
        Session cloned = Session.builder()
                .id(newSessionId)
                .userId(user.getId())
                .resume(original.getResume())
                .jobDescription(original.getJobDescription())
                .roleTitle(original.getRoleTitle())
                .status(SessionStatus.NOT_STARTED)
                .sessionPurpose("ASSESSMENT")
                .createdAt(Instant.now())
                .build();
        sessionRepository.save(cloned);
        return newSessionId;
    }

    @Override
    @Transactional(readOnly = true)
    public Map<String, Object> getRawTexts(User currentUser, UUID resumeId, UUID jdId) {
        User user = requireUser(currentUser);
        String rawCvText = null;
        String cvFilename = null;
        if (resumeId != null) {
            Resume r = resumeRepository.findById(resumeId)
                    .orElseThrow(() -> new ResourceNotFoundException("Resume not found with id: " + resumeId));
            requireCanRead(r.getUserId(), user, "This resume belongs to another user");
            rawCvText = r.getRawText();
            cvFilename = r.getFileName();
        }

        String rawJdText = null;
        String jdFilename = null;
        if (jdId != null) {
            JobDescription j = jobDescriptionRepository.findById(jdId)
                    .orElseThrow(() -> new ResourceNotFoundException("Job description not found with id: " + jdId));
            requireCanRead(j.getUserId(), user, "This job description belongs to another user");
            rawJdText = j.getRawText();
            jdFilename = j.getTitle();
        }

        return Map.of(
                "rawCvText", rawCvText != null ? rawCvText : "",
                "rawJdText", rawJdText != null ? rawJdText : "",
                "cvFilename", cvFilename != null ? cvFilename : "",
                "jdFilename", jdFilename != null ? jdFilename : ""
        );
    }

    private static SessionStatus parseStatus(String raw) {
        try {
            return SessionStatus.fromApiLabel(raw);
        } catch (IllegalArgumentException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, ex.getMessage());
        }
    }

    private static Short validateRating(Integer rating) {
        if (rating < 1 || rating > 5) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "User rating must be between 1 and 5");
        }
        return rating.shortValue();
    }

    private User requireUser(User currentUser) {
        if (currentUser == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Authentication required");
        }
        return currentUser;
    }

    private void requireOwner(UUID ownerId, User user, String message) {
        if (ownerId == null || !Objects.equals(ownerId, user.getId())) {
            throw forbidden(message);
        }
    }

    private void requireCanRead(UUID ownerId, User user, String message) {
        if (user.getRole() == Role.ADMIN) {
            return;
        }
        requireOwner(ownerId, user, message);
    }

    private ResponseStatusException forbidden(String message) {
        return new ResponseStatusException(HttpStatus.FORBIDDEN, message);
    }
}

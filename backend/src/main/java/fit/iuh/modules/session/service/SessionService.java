package fit.iuh.modules.session.service;

import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.InterviewTurn;
import fit.iuh.modules.session.dto.CreateSessionRequest;
import fit.iuh.modules.session.dto.SessionResponse;
import fit.iuh.modules.session.dto.UpdateSessionRequest;

import java.util.List;
import java.util.Map;
import java.util.UUID;

public interface SessionService {

    SessionResponse createSession(User currentUser, CreateSessionRequest request);

    SessionResponse getSession(User currentUser, UUID sessionId);

    List<SessionResponse> getSessionsByUser(UUID userId);

    SessionResponse updateSession(User currentUser, UUID sessionId, UpdateSessionRequest request);

    void deleteSession(User currentUser, UUID sessionId);

    List<InterviewTurn> getSessionTurns(User currentUser, UUID sessionId);

    UUID cloneSession(User currentUser, UUID sessionId);

    Map<String, Object> getRawTexts(User currentUser, UUID resumeId, UUID jdId);
}

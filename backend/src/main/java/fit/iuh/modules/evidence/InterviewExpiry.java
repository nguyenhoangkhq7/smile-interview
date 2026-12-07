package fit.iuh.modules.evidence;

import fit.iuh.modules.session.repository.SessionRepository;
import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

@Service
@RequiredArgsConstructor
@Slf4j
public class InterviewExpiry {
    private final SessionRepository sessions;
    private final EvidenceStore store;
    private final EvidenceAiClient ai;
    private final EvidenceJson json;
    private final ExecutorService executor = Executors.newSingleThreadExecutor(Thread.ofVirtual().name("interview-expiry").factory());
    private final AtomicBoolean sweepRunning = new AtomicBoolean();

    public void closeExpiredForProfile(UUID profileId, UUID owner) {
        sessions.findExpiredProfileInterview(profileId, owner, Instant.now()).ifPresent(this::tryClose);
    }

    @Scheduled(fixedDelayString = "${app.interview.expiry-poll-ms:30000}",
            initialDelayString = "${app.interview.expiry-poll-ms:30000}")
    public void closeExpiredInterviews() {
        if (!sweepRunning.compareAndSet(false, true)) return;
        executor.execute(() -> {
            try {
                sessions.findExpiredInterviews(Instant.now()).forEach(this::tryClose);
            } catch (RuntimeException ex) {
                log.warn("Could not list expired interviews", ex);
            } finally {
                sweepRunning.set(false);
            }
        });
    }

    @PreDestroy
    void shutdown() {
        executor.shutdownNow();
    }

    private void tryClose(UUID id) {
        try {
            close(id);
        } catch (RuntimeException ex) {
            log.warn("Could not close expired interview session_id={}", id, ex);
        }
    }

    private void close(UUID id) {
        var session = sessions.findById(id).orElse(null);
        if (session == null || !EvidenceStore.isExpired(session, Instant.now())) return;
        var result = ai.compute("expire", json.read(session.getSnapshotJson()));
        store.expire(new EvidenceStore.Commit(id, session.getStateVersion(), null, null,
                json.read(session.getConfigJson()), result));
    }
}

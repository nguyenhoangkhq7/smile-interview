package fit.iuh.modules.evidence;

import fit.iuh.config.AppProperties;
import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;
import java.time.Duration;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Semaphore;

@Component @RequiredArgsConstructor @Slf4j
@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name = "app.interview.grading-enabled", matchIfMissing = true)
public class InterviewGradingWorker {
    private final EvidenceStore store;
    private final EvidenceAiClient ai;
    private final AppProperties properties;
    private final Semaphore slots = new Semaphore(4);
    private final ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor();

    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT, fallbackExecution = true)
    public void onGradingQueued(GradingQueuedEvent event) {
        poll();
    }

    @Scheduled(fixedDelayString = "${app.interview.grading-poll-ms:500}")
    public void poll() {
        var timeouts = properties.getAi().getFastapi();
        var lease = Duration.ofSeconds(timeouts.getConnectTimeoutSeconds() + timeouts.getReadTimeoutSeconds() + 60L);
        while (slots.tryAcquire()) {
            boolean dispatched = false;
            try {
                var job = store.claimAnswer(lease);
                if (job == null) return;
                executor.execute(() -> grade(job));
                dispatched = true;
            } finally {
                if (!dispatched) slots.release();
            }
        }
    }

    private void grade(EvidenceStore.GradingJob job) {
        try {
            var result = ai.compute(job.recovery() ? "resume-evaluation" : "respond", job.payload());
            if (!job.recovery() && !containsSubmission(job, result))
                throw new IllegalStateException("Grading result omitted the accepted turn");
            store.completeGrading(job, result);
        } catch (RuntimeException ex) {
            log.warn("Interview grading failed session_id={} attempt={} error={}", job.sessionId(), job.attempt(), ex.getClass().getSimpleName());
            store.gradingFailed(job);
        } finally {
            slots.release();
        }
    }

    private static boolean containsSubmission(EvidenceStore.GradingJob job, com.fasterxml.jackson.databind.JsonNode result) {
        var request = job.payload();
        for (var turn : result.at("/snapshot/turns")) {
            if (!request.path("turn_id").equals(turn.path("turn_id"))) continue;
            if (turn.hasNonNull("judgment")) return true;
            if (!turn.path("evaluation_pending").asBoolean()) return false;
            String field = request.hasNonNull("submitted_code") ? "transcript" : "answer";
            return request.path("candidate_response").equals(turn.path(field))
                    && java.util.Objects.equals(request.path("submitted_code").asText(null), turn.path("submitted_code").asText(null));
        }
        return false;
    }

    @PreDestroy
    void shutdown() {
        executor.shutdownNow();
    }
}

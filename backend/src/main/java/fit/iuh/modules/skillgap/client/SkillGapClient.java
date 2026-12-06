package fit.iuh.modules.skillgap.client;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.config.AiClientConfig;
import fit.iuh.config.AppProperties;
import fit.iuh.exception.AiServiceException;
import fit.iuh.modules.admin.aipolicy.service.AiRuntimeKey;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.AnalyzeWithReportResponseDto;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Phase;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Progress;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.server.ResponseStatusException;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Consumer;

/**
 * REST Client for Contribution 2: Skill-Gap Detection Algorithm.
 */
@Slf4j
@Component
public class SkillGapClient {

    private static final MediaType PROGRESS_MEDIA_TYPE = MediaType.parseMediaType("application/x-ndjson");
    private static final String REFRESH_JOB_HEADER = "X-Analysis-Refresh-Job";
    private final RestClient restClient;
    private final ObjectMapper json = new ObjectMapper();

    public SkillGapClient(AppProperties appProperties) {
        this(appProperties, null);
    }

    @Autowired
    public SkillGapClient(AppProperties appProperties, AiRuntimeKey runtimeKey) {
        this.restClient = AiClientConfig.createAiRestClient(appProperties, runtimeKey);
    }

    private static final int MAX_PIPELINE_ATTEMPTS = 2;
    private static final long RETRY_DELAY_MS = 1500L;

    public record PracticeSkill(String code, String name, String evidence) {}
    public record PracticeJd(String text, List<PracticeSkill> skills) {}

    public PracticeJd extractPracticeJd(String jdText) {
        try {
            var result = restClient.post().uri("/api/v1/practice/jd-skills").contentType(MediaType.APPLICATION_JSON)
                    .body(Map.of("jd_text", jdText.strip())).retrieve().body(PracticeJd.class);
            if (result != null) return result;
        } catch (RestClientResponseException error) {
            int status = error.getStatusCode().value();
            if (status == 400 || status == 422) {
                throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Hãy nhập JD có mô tả các kỹ năng cần cho vị trí.");
            }
            log.warn("Practice JD extraction returned HTTP {}", status);
        } catch (RestClientException error) {
            log.warn("Practice JD extraction failed ({})", error.getClass().getSimpleName());
        }
        throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Không thể phân tích JD lúc này. Vui lòng thử lại.");
    }

    public AnalyzeWithReportResponseDto analyzeGap(String sessionId, String cvText, String jdText) {
        log.info("[SkillGapClient] Calling POST /api/v1/pipeline/analyze for sessionId={}", sessionId);
        Exception lastError = null;
        for (int attempt = 1; attempt <= MAX_PIPELINE_ATTEMPTS; attempt++) {
            try {
                return analysisRequest(sessionId, cvText, jdText).retrieve().body(AnalyzeWithReportResponseDto.class);
            } catch (RestClientResponseException e) {
                lastError = e;
                int status = e.getStatusCode().value();
                String errorCode = e.getResponseHeaders() != null
                        ? e.getResponseHeaders().getFirst("X-AI-Error-Code") : null;
                boolean retryable = status == 429 || status == 503 || status == 504;
                log.warn("[SkillGapClient] Pipeline analysis failed sessionId={} attempt={} status={} error_code={}",
                        sessionId, attempt, status, errorCode != null ? errorCode : "UNKNOWN");
                if (retryable && attempt < MAX_PIPELINE_ATTEMPTS) {
                    sleepBeforeRetry();
                    continue;
                }
                break;
            } catch (Exception e) {
                lastError = e;
                log.warn("[SkillGapClient] Pipeline analysis error sessionId={} attempt={}: {}",
                        sessionId, attempt, e.getMessage());
                if (attempt < MAX_PIPELINE_ATTEMPTS) {
                    sleepBeforeRetry();
                    continue;
                }
                break;
            }
        }
        log.error("[SkillGapClient] Pipeline analysis exhausted for sessionId={}: {}",
                sessionId, lastError != null ? lastError.getMessage() : "unknown");
        throw new AiServiceException("Failed to execute Skill-Gap Detection pipeline: "
                + (lastError != null ? lastError.getMessage() : "unknown"), lastError);
    }

    public AnalyzeWithReportResponseDto analyzeGap(String sessionId, String cvText, String jdText, Consumer<Progress> onProgress) {
        return analyzeGap(sessionId, cvText, jdText, null, onProgress);
    }

    public AnalyzeWithReportResponseDto analyzeGap(String sessionId, String cvText, String jdText, UUID refreshJobId,
                                                  Consumer<Progress> onProgress) {
        Exception lastError = null;
        for (int attempt = 1; attempt <= MAX_PIPELINE_ATTEMPTS; attempt++) {
            try {
                var pipeline = analysisRequest(sessionId, cvText, jdText).accept(PROGRESS_MEDIA_TYPE);
                if (refreshJobId != null) pipeline.header(REFRESH_JOB_HEADER, refreshJobId.toString());
                return pipeline.exchange((request, response) -> {
                    int status = response.getStatusCode().value();
                    if (!response.getStatusCode().is2xxSuccessful()) {
                        String errorCode = response.getHeaders().getFirst("X-AI-Error-Code");
                        throw new TransientPipelineException(
                                "Analysis service returned HTTP " + status + " error_code=" + (errorCode != null ? errorCode : "UNKNOWN"),
                                status == 429 || status == 503 || status == 504);
                    }
                    var contentType = response.getHeaders().getContentType();
                    return contentType != null && contentType.isCompatibleWith(PROGRESS_MEDIA_TYPE)
                            ? readProgress(response.getBody(), onProgress)
                            : response.bodyTo(AnalyzeWithReportResponseDto.class);
                });
            } catch (Exception e) {
                lastError = e;
                boolean retryable = isRetryableStreamError(e);
                log.warn("[SkillGapClient] Streamed pipeline failed sessionId={} attempt={} retryable={} reason={}",
                        sessionId, attempt, retryable, e.getMessage());
                if (retryable && attempt < MAX_PIPELINE_ATTEMPTS) {
                    sleepBeforeRetry();
                    continue;
                }
                break;
            }
        }
        throw new AiServiceException("Failed to execute Skill-Gap Detection pipeline", lastError);
    }

    private RestClient.RequestBodySpec analysisRequest(String sessionId, String cvText, String jdText) {
        return restClient.post().uri("/api/v1/pipeline/analyze").contentType(MediaType.APPLICATION_JSON)
                .body(Map.of("analysis_id", sessionId, "cv_text", cvText != null ? cvText : "",
                        "jd_text", jdText != null ? jdText : ""));
    }

    private AnalyzeWithReportResponseDto readProgress(InputStream body, Consumer<Progress> onProgress) throws IOException {
        var reader = new BufferedReader(new InputStreamReader(body, StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null;) {
            var event = json.readTree(line);
            if (event.has("phase")) {
                onProgress.accept(new Progress(Phase.valueOf(event.path("phase").asText()),
                        event.path("step").asText(null), event.get("extraction")));
            } else if (event.has("analysis_id")) {
                return json.treeToValue(event, AnalyzeWithReportResponseDto.class);
            } else if (event.has("error")) {
                String errorCode = event.path("error_code").asText("AI_PIPELINE_FAILED");
                boolean retryable = !"AI_PROVIDER_AUTH_OR_QUOTA".equals(errorCode);
                throw new TransientPipelineException(
                        "Analysis service reported a pipeline failure error_code=" + errorCode, retryable);
            }
        }
        throw new TransientPipelineException("Analysis stream ended without a result", true);
    }

    private static boolean isRetryableStreamError(Throwable error) {
        for (Throwable cause = error; cause != null; cause = cause.getCause()) {
            if (cause instanceof TransientPipelineException transientError) {
                return transientError.retryable;
            }
        }
        return true;
    }

    private static void sleepBeforeRetry() {
        try {
            Thread.sleep(RETRY_DELAY_MS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        }
    }

    private static final class TransientPipelineException extends IOException {
        private final boolean retryable;

        private TransientPipelineException(String message, boolean retryable) {
            super(message);
            this.retryable = retryable;
        }
    }
}

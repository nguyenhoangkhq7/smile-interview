package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.config.AiClientConfig;
import fit.iuh.config.AppProperties;
import fit.iuh.modules.admin.aipolicy.service.AiRuntimeKey;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.client.RestClientException;
import org.springframework.web.server.ResponseStatusException;
import lombok.extern.slf4j.Slf4j;
import java.util.concurrent.TimeUnit;
import java.util.Set;
import java.util.function.Predicate;

@Component @Slf4j
public class EvidenceAiClient {
    private static final Set<String> CANDIDATE_INTENTS = Set.of("ANSWER", "CLARIFICATION", "OFF_TOPIC", "UNCERTAIN");
    private final RestClient client;
    private final EvidenceJson json;

    public EvidenceAiClient(AppProperties properties, EvidenceJson json) {
        this(properties, json, null);
    }

    @Autowired
    public EvidenceAiClient(AppProperties properties, EvidenceJson json, AiRuntimeKey runtimeKey) {
        this.client = AiClientConfig.createAiRestClient(properties, runtimeKey);
        this.json = json;
    }

    public JsonNode compute(String operation, Object payload) {
        return compute(operation, payload, result -> result.has("snapshot") && result.has("public"));
    }

    public JsonNode candidateIntent(Object payload) {
        return compute("candidate-intent", payload, result -> CANDIDATE_INTENTS.contains(result.path("intent").asText()));
    }

    public JsonNode resolveSeniority(String title, String jd) {
        return compute("seniority", java.util.Map.of("role_title", title, "jd", jd),
                result -> result.hasNonNull("target_seniority") && result.hasNonNull("source")
                        && result.path("evidence").isArray());
    }

    private JsonNode compute(String operation, Object payload, Predicate<JsonNode> validResponse) {
        JsonNode request = json.tree(payload);
        String sessionId = request.path("session_id").asText(request.path("snapshot").path("session_id").asText("-"));
        long started = System.nanoTime();
        log.info("Interview AI request started session_id={} operation={}", sessionId, operation);
        try {
            String body = client.post().uri("/api/v2/interview/" + operation)
                    .contentType(MediaType.APPLICATION_JSON).body(request.toString())
                    .retrieve().body(String.class);
            JsonNode result = body == null ? null : json.read(body);
            if (result == null || !validResponse.test(result)) {
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Dịch vụ phỏng vấn trả về phản hồi không hợp lệ.");
            }
            log.info("Interview AI request completed session_id={} operation={} elapsed_ms={}",
                    sessionId, operation, TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started));
            return result;
        } catch (RestClientResponseException ex) {
            String errorCode = extractErrorCode(ex);
            log.warn("Interview AI request failed session_id={} operation={} upstream_status={} error_code={} elapsed_ms={}",
                    sessionId, operation, ex.getStatusCode().value(), errorCode,
                    TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started));
            HttpStatus status = switch (ex.getStatusCode().value()) {
                case 422 -> HttpStatus.UNPROCESSABLE_ENTITY;
                case 429 -> HttpStatus.SERVICE_UNAVAILABLE;
                case 503 -> HttpStatus.SERVICE_UNAVAILABLE;
                case 504 -> HttpStatus.GATEWAY_TIMEOUT;
                default -> HttpStatus.BAD_GATEWAY;
            };
            String detail = "Không thể xử lý yêu cầu phỏng vấn. Vui lòng thử lại.";
            try {
                JsonNode error = json.read(ex.getResponseBodyAsString());
                JsonNode errorDetail = error == null ? null : error.path("detail");
                if (errorDetail != null && errorDetail.isTextual()) {
                    detail = errorDetail.asText();
                } else if (errorDetail != null && errorDetail.isArray() && ex.getStatusCode().value() == 422) {
                    log.warn("Interview AI validation failed session_id={} operation={} errors={}",
                            sessionId, operation, summarizeValidationErrors(errorDetail));
                }
            } catch (IllegalStateException ignored) {
                // Non-JSON upstream errors must not leak transport details to the UI.
            }
            throw new ResponseStatusException(status, detail);
        } catch (RestClientException ex) {
            log.warn("Interview AI transport failed session_id={} operation={} error_type={} elapsed_ms={}",
                    sessionId, operation, ex.getClass().getSimpleName(), TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started));
            for (Throwable cause = ex; cause != null; cause = cause.getCause()) {
                if (cause instanceof java.net.SocketTimeoutException
                        || cause instanceof java.net.http.HttpTimeoutException) {
                    throw new ResponseStatusException(HttpStatus.GATEWAY_TIMEOUT,
                            "Chuẩn bị phỏng vấn mất quá nhiều thời gian. Vui lòng thử lại; dữ liệu hồ sơ của bạn vẫn được giữ nguyên.", ex);
                }
            }
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "Không thể kết nối dịch vụ phỏng vấn. Vui lòng thử lại.", ex);
        }
    }

    public JsonNode runCode(Object payload) {
        return codeExecution("run-code", payload, "language");
    }

    public JsonNode codePreview(String operation, Object payload) {
        return codeExecution(operation, payload, "job_id");
    }

    private JsonNode codeExecution(String operation, Object payload, String expectedField) {
        JsonNode request = json.tree(payload);
        String sessionId = request.path("session_id").asText(request.path("snapshot").path("session_id").asText("-"));
        long started = System.nanoTime();
        try {
            String body = client.post().uri("/api/v2/interview/" + operation)
                    .contentType(MediaType.APPLICATION_JSON).body(request.toString())
                    .retrieve().body(String.class);
            JsonNode result = body == null ? null : json.read(body);
            if (result == null || !result.has(expectedField)) {
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Invalid AI code execution response");
            }
            log.info("Interview AI run-code completed session_id={} elapsed_ms={}",
                    sessionId, TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started));
            return result;
        } catch (RestClientResponseException ex) {
            HttpStatus status = switch (ex.getStatusCode().value()) {
                case 404 -> HttpStatus.NOT_FOUND;
                case 422 -> HttpStatus.UNPROCESSABLE_ENTITY;
                case 429 -> HttpStatus.TOO_MANY_REQUESTS;
                case 503 -> HttpStatus.SERVICE_UNAVAILABLE;
                default -> HttpStatus.BAD_GATEWAY;
            };
            String detail = "Không thể chạy thử mã nguồn. Vui lòng thử lại.";
            try {
                JsonNode error = json.read(ex.getResponseBodyAsString());
                if (error != null && error.path("detail").isTextual()) detail = error.path("detail").asText();
            } catch (IllegalStateException ignored) {}
            throw new ResponseStatusException(status, detail);
        } catch (RestClientException ex) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "Không thể kết nối dịch vụ chạy thử mã nguồn.", ex);
        }
    }

    public JsonNode blueprint(Object payload) {
        JsonNode request = json.tree(payload);
        long started = System.nanoTime();
        log.info("Interview AI blueprint request started skills={}", request.path("skills").size());
        int maxAttempts = 2;
        for (int attempt = 1; attempt <= maxAttempts; attempt++) {
            try {
                String body = client.post().uri("/api/v2/interview/blueprint")
                        .contentType(MediaType.APPLICATION_JSON).body(request.toString())
                        .retrieve().body(String.class);
                JsonNode result = body == null ? null : json.read(body);
                if (result == null || !result.path("objectives").isArray() || result.path("objectives").isEmpty()) {
                    throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Invalid AI blueprint");
                }
                log.info("Interview AI blueprint request completed objectives={} attempt={} elapsed_ms={}",
                        result.path("objectives").size(), attempt,
                        TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started));
                return result;
            } catch (RestClientResponseException ex) {
                int upstreamStatus = ex.getStatusCode().value();
                String errorCode = extractErrorCode(ex);
                boolean retryable = upstreamStatus == 429 || upstreamStatus == 503 || upstreamStatus == 504;
                log.warn("Interview AI blueprint request failed attempt={} upstream_status={} error_code={} elapsed_ms={}",
                        attempt, upstreamStatus, errorCode, TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started));
                if (retryable && attempt < maxAttempts) {
                    sleepBeforeRetry(1000L);
                    continue;
                }
                HttpStatus status = upstreamStatus == 429 || upstreamStatus == 503
                        ? HttpStatus.SERVICE_UNAVAILABLE
                        : upstreamStatus == 504 ? HttpStatus.GATEWAY_TIMEOUT : HttpStatus.BAD_GATEWAY;
                throw new ResponseStatusException(status, "Không thể chuẩn bị sẵn blueprint phỏng vấn.", ex);
            } catch (RestClientException ex) {
                log.warn("Interview AI blueprint transport failed attempt={} error_type={} elapsed_ms={}",
                        attempt, ex.getClass().getSimpleName(),
                        TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started));
                if (attempt < maxAttempts) {
                    sleepBeforeRetry(1000L);
                    continue;
                }
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                        "Không thể chuẩn bị sẵn blueprint phỏng vấn.", ex);
            }
        }
        throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Không thể chuẩn bị sẵn blueprint phỏng vấn.");
    }

    private String extractErrorCode(RestClientResponseException ex) {
        var headers = ex.getResponseHeaders();
        String headerCode = headers == null ? null : headers.getFirst("X-AI-Error-Code");
        if (headerCode != null && !headerCode.isBlank()) {
            return headerCode;
        }
        try {
            JsonNode error = json.read(ex.getResponseBodyAsString());
            if (error != null && error.path("error_code").isTextual()) {
                return error.path("error_code").asText();
            }
        } catch (IllegalStateException ignored) {
        }
        return "UNKNOWN";
    }

    private static void sleepBeforeRetry(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        }
    }

    private static String summarizeValidationErrors(JsonNode details) {
        var summary = new java.util.ArrayList<String>();
        for (JsonNode item : details) {
            if (summary.size() >= 5) break;
            var loc = new java.util.ArrayList<String>();
            for (JsonNode part : item.path("loc")) loc.add(part.asText());
            String path = loc.isEmpty() ? "<root>" : String.join(".", loc);
            summary.add(path + ":" + item.path("type").asText("invalid"));
        }
        return String.join(", ", summary);
    }
}

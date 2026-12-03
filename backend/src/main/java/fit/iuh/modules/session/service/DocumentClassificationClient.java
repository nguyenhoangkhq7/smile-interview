package fit.iuh.modules.session.service;

import fit.iuh.config.AiClientConfig;
import fit.iuh.config.AppProperties;
import fit.iuh.modules.admin.aipolicy.service.AiRuntimeKey;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.time.Duration;
import java.util.Map;
import java.util.Optional;

@Slf4j
@Component
public class DocumentClassificationClient {
    public enum Classification { CV, JD, OTHER, UNCERTAIN }

    private static final int MAX_SAMPLE_CODE_POINTS = 8_000;

    private final RestClient client;
    private final AiRuntimeKey key;

    public DocumentClassificationClient(AppProperties properties, AiRuntimeKey key) {
        this.client = AiClientConfig.createAiRestClient(properties, Duration.ofSeconds(25));
        this.key = key;
    }

    public Optional<Classification> classify(String text) {
        try {
            int end = text.offsetByCodePoints(0, Math.min(text.codePointCount(0, text.length()), MAX_SAMPLE_CODE_POINTS));
            var response = client.post().uri("/api/v1/documents/classify")
                    .header("X-Smile-Runtime-Token", key.token())
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(Map.of("text", text.substring(0, end)))
                    .retrieve().body(ClassificationResponse.class);
            return Optional.ofNullable(response).map(ClassificationResponse::kind);
        } catch (RestClientException | IllegalStateException error) {
            log.warn("Document classification unavailable ({})", error.getClass().getSimpleName());
            return Optional.empty();
        }
    }

    private record ClassificationResponse(Classification kind) {}
}

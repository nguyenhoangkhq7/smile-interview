package fit.iuh.modules.skillgap.client;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.config.AiClientConfig;
import fit.iuh.config.AppProperties;
import fit.iuh.exception.AiServiceException;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.AnalyzeWithReportResponseDto;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Phase;
import fit.iuh.modules.skillgap.dto.SkillGapDtos.Progress;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.function.Consumer;

/**
 * REST Client for Contribution 2: Skill-Gap Detection Algorithm.
 */
@Slf4j
@Component
public class SkillGapClient {

    private static final MediaType PROGRESS_MEDIA_TYPE = MediaType.parseMediaType("application/x-ndjson");
    private final RestClient restClient;
    private final ObjectMapper json = new ObjectMapper();

    public SkillGapClient(AppProperties appProperties) {
        this.restClient = AiClientConfig.createAiRestClient(appProperties);
    }

    public AnalyzeWithReportResponseDto analyzeGap(String sessionId, String cvText, String jdText) {
        log.info("[SkillGapClient] Calling POST /api/v1/pipeline/analyze for sessionId={}", sessionId);
        try {
            return analysisRequest(sessionId, cvText, jdText).retrieve().body(AnalyzeWithReportResponseDto.class);
        } catch (Exception e) {
            log.error("[SkillGapClient] Pipeline analysis failed for sessionId={}: {}", sessionId, e.getMessage());
            throw new AiServiceException("Failed to execute Skill-Gap Detection pipeline: " + e.getMessage(), e);
        }
    }

    public AnalyzeWithReportResponseDto analyzeGap(String sessionId, String cvText, String jdText, Consumer<Progress> onProgress) {
        try {
            return analysisRequest(sessionId, cvText, jdText).accept(PROGRESS_MEDIA_TYPE).exchange((request, response) -> {
                if (!response.getStatusCode().is2xxSuccessful()) {
                    throw new IOException("Analysis service returned HTTP " + response.getStatusCode().value());
                }
                var contentType = response.getHeaders().getContentType();
                return contentType != null && contentType.isCompatibleWith(PROGRESS_MEDIA_TYPE)
                        ? readProgress(response.getBody(), onProgress)
                        : response.bodyTo(AnalyzeWithReportResponseDto.class);
            });
        } catch (Exception e) {
            throw new AiServiceException("Failed to execute Skill-Gap Detection pipeline", e);
        }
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
                onProgress.accept(new Progress(Phase.valueOf(event.path("phase").asText()), event.path("step").asText(null)));
            } else if (event.has("analysis_id")) {
                return json.treeToValue(event, AnalyzeWithReportResponseDto.class);
            } else if (event.has("error")) {
                throw new IOException("Analysis service reported a pipeline failure");
            }
        }
        throw new IOException("Analysis stream ended without a result");
    }
}

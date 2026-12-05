package fit.iuh.modules.study.drill;

import fit.iuh.config.AiClientConfig;
import fit.iuh.modules.admin.aipolicy.service.AiRuntimeKey;
import fit.iuh.config.AppProperties;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.client.*;
import org.springframework.web.server.ResponseStatusException;
import java.util.Map;
import java.util.LinkedHashMap;
import java.util.Objects;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@Component
class DrillGenerator {
    private final RestClient client;
    private final ObjectMapper json;
    private final AiRuntimeKey key;
    DrillGenerator(AppProperties props, ObjectMapper json, AiRuntimeKey key) {
        this.key = key;
        this.client = AiClientConfig.createAiRestClient(props);
        this.json = json;
    }
    Exercise generate(Task task, Kind kind, String focus) {
        var payload = new LinkedHashMap<String, Object>(Map.of("skill", task.skill(), "objective", task.objective(),
                "source", Objects.requireNonNullElse(task.source(), ""), "kind", kind.name(), "focus", focus));
        if (task.criterion() != null) {
            var criterion = task.criterion();
            payload.put("criterion", new CriterionContext(criterion.description(), criterion.goal(), criterion.depth(), criterion.feedback()));
        }
        try {
            String body = client.post().uri("/api/v1/study-drills/generate")
                .header("X-Smile-Runtime-Token",key.token()).body(payload).retrieve().body(String.class);
            Exercise exercise = json.readValue(body, Exercise.class);
            if (!valid(exercise, kind)) throw invalid();
            return exercise;
        } catch (HttpClientErrorException e) {
            if (e.getStatusCode().value() == 422) throw invalid();
            throw unavailable();
        } catch (RestClientException e) { throw unavailable(); }
        catch (com.fasterxml.jackson.core.JsonProcessingException | IllegalArgumentException e) { throw invalid(); }
    }
    private boolean valid(Exercise e, Kind kind) {
        if (e == null || e.kind()!=kind || e.material()==null || e.material().isBlank() || e.model()==null
                || e.questions()==null || e.checklist()==null) return false;
        if (kind==Kind.GUIDED) return e.questions().isEmpty() && !e.checklist().isEmpty();
        return !e.questions().isEmpty() && e.questions().size()<=10 && e.questions().stream().allMatch(q ->
            q!=null && q.prompt()!=null && q.explanation()!=null && q.choices()!=null && q.choices().size()>=2
            && q.choices().stream().distinct().count()==q.choices().size() && q.correct()>=0 && q.correct()<q.choices().size());
    }
    private ResponseStatusException invalid() {
        return new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,"Đề chưa vượt qua kiểm tra chất lượng. Hãy tạo lại.");
    }
    private ResponseStatusException unavailable() {
        return new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Dịch vụ tạo bài đang bận. Hãy thử lại.");
    }

    private record CriterionContext(String description, String goal, Integer depth, java.util.List<String> feedback) {}
}

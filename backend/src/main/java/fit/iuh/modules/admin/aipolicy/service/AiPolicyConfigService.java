package fit.iuh.modules.admin.aipolicy.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.admin.aipolicy.dto.AiPolicyDtos.*;
import fit.iuh.modules.admin.aipolicy.dto.AiPolicyDtos.Runtime;
import fit.iuh.modules.admin.aipolicy.repository.AiPolicyRepository;
import fit.iuh.modules.admin.aipolicy.repository.AiPolicyRepository.Stored;
import fit.iuh.modules.admin.audit.dto.AdminAuditDtos.Change;
import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;

@Service
@RequiredArgsConstructor
public class AiPolicyConfigService {
    private static final String SECRETS = "smile-ai-db-credentials-v1";
    private static final String TRANSPORT = "smile-ai-runtime-response-v1";
    private static final Set<String> HEYGEN_VOICES = Set.of(
            "nadine", "tabitha", "bram", "gareth", "noelle",
            "meredith", "sabrina", "lucian", "weston", "vincent"
    );
    private static final Set<String> GEMINI_VOICES = Set.of(
            "zephyr", "puck", "charon", "kore", "fenrir", "leda", "orus", "aoede",
            "callirrhoe", "autonoe", "enceladus", "iapetus", "umbriel", "algieba",
            "despina", "erinome", "algenib", "rasalgethi", "laomedeia", "achernar",
            "alnilam", "schedar", "gacrux", "pulcherrima", "achird", "zubenelgenubi",
            "vindemiatrix", "sadachbia", "sadaltager", "sulafat"
    );
    private static final Set<String> ALLOWED_EMBEDDING_MODELS = Set.of(
            "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
            "sentence-transformers/all-mpnet-base-v2",
            "sentence-transformers/multi-qa-mpnet-base-dot-v1",
            "intfloat/multilingual-e5-base",
            "BAAI/bge-base-en-v1.5",
            "bkai-foundation-models/vietnamese-bi-encoder"
    );
    private final AiPolicyRepository repository;
    private final ObjectMapper json;
    private final AiRuntimeKey key;
    private final AiPolicySources sources;
    private final AdminAuditService audit;

    public View view() {
        var stored = repository.active();
        var defaults = sources.defaults();
        var selected = stored.settings() != null ? settings(stored) : defaults == null ? null : defaults.settings();
        if (selected == null) throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "AI service chưa trả được cấu hình mặc định.");
        var credentials = credentials(stored);
        boolean router = credentials.containsKey("openRouterKey");
        boolean simli = credentials.containsKey("simliKey");
        return new View(stored.revision(), stored.updatedAt(), selected, stored.settings() != null,
                router, simli, router || defaults != null && defaults.openRouterConfigured(),
                simli || defaults != null && defaults.simliConfigured(),
                defaults == null ? List.of() : defaults.skillGapParameters(),
                defaults == null ? null : defaults.embeddingDimension());
    }

    public Policy policy() {
        var selected = settings(repository.active());
        return selected == null ? Policy.defaults() : selected.policy();
    }

    public long revision() { return repository.active().revision(); }

    @Transactional
    public void save(Save request, UUID actor) {
        var defaults = sources.defaults();
        String defaultEmbedding = defaults != null && defaults.settings() != null && defaults.settings().models() != null
                ? defaults.settings().models().embeddingModel()
                : null;
        validate(request.settings(), defaultEmbedding);
        var old = repository.active();
        if (old.revision() != request.revision()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Cấu hình đã được cập nhật. Hãy tải lại trước khi lưu.");
        }
        var originalSecrets = credentials(old);
        var secrets = new HashMap<>(originalSecrets);
        var changes = request.credentials();
        if (changes != null) {
            updateKey(secrets, "openRouterKey", changes.openRouterKey(), changes.resetOpenRouterKey());
            updateKey(secrets, "simliKey", changes.simliKey(), changes.resetSimliKey());
        }
        key.provision();
        update(request.revision(), stringify(request.settings()),
                secrets.isEmpty() ? null : key.seal(stringify(secrets), SECRETS), actor);
        var fields = settingChanges(settings(old), request.settings());
        var details = new LinkedHashMap<String, Object>();
        details.put("previousRevision", request.revision());
        details.put("revision", request.revision() + 1);
        for (String keyName : List.of("openRouterKey", "simliKey")) {
            if (!Objects.equals(originalSecrets.get(keyName), secrets.get(keyName))) {
                details.put(keyName + "Change", secrets.containsKey(keyName) ? "REPLACED" : "ENVIRONMENT");
            }
        }
        audit.record(actor, AuditAction.UPDATE_POLICY, request.revision() + 1,
                "Lưu cấu hình AI phiên bản " + (request.revision() + 1) + ".", fields, details);
    }

    @Transactional
    public void reset(Reset request, UUID actor) {
        var old = repository.active();
        if (old.revision() != request.revision()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Cấu hình đã được cập nhật. Hãy tải lại trước khi lưu.");
        }
        update(request.revision(), null, old.credentials(), actor);
        audit.record(actor, AuditAction.RESET_POLICY, request.revision() + 1, "Khôi phục cấu hình AI mặc định.",
                settingChanges(settings(old), null), Map.of("previousRevision", request.revision(),
                        "revision", request.revision() + 1));
    }

    private List<Change> settingChanges(Settings old, Settings updated) {
        JsonNode before = json.valueToTree(old);
        JsonNode after = json.valueToTree(updated);
        var changes = new ArrayList<Change>();
        for (String group : List.of("models", "policy")) {
            JsonNode previous = before.path(group);
            JsonNode current = after.path(group);
            var keys = current.isMissingNode() ? previous.fieldNames() : current.fieldNames();
            keys.forEachRemaining(field -> {
                var oldValue = previous.path(field);
                var newValue = current.path(field);
                if (!oldValue.equals(newValue)) {
                    changes.add(new Change(group + "." + field, oldValue.asText("Mặc định môi trường"),
                            newValue.asText("Mặc định môi trường")));
                }
            });
        }
        return changes;
    }

    public SealedRuntime runtime(String clientToken) {
        if (!key.authenticate(clientToken)) throw new ResponseStatusException(HttpStatus.UNAUTHORIZED);
        var stored = repository.active();
        return new SealedRuntime(key.seal(stringify(new Runtime(stored.revision(), settings(stored), credentials(stored))), TRANSPORT));
    }

    @Transactional
    public RevealKeyResponse revealCredential(String field, UUID actor) {
        var stored = repository.active();
        var secrets = credentials(stored);
        String value = secrets.get(field);
        String source;
        if (value != null && !value.isEmpty()) {
            source = "ADMIN";
        } else {
            var defaults = sources.defaults();
            boolean envConfigured = defaults != null && ("openRouterKey".equals(field)
                    ? defaults.openRouterConfigured()
                    : defaults.simliConfigured());
            source = envConfigured ? "ENVIRONMENT" : "NONE";
            value = null;
        }
        String label = "openRouterKey".equals(field) ? "OpenRouter" : "Simli";
        audit.record(actor, AuditAction.REVEAL_API_KEY, stored.revision(),
                "Xác thực passkey để xem API key " + label + ".", List.of(),
                Map.of("field", field, "source", source, "outcome", "VERIFIED"));
        return new RevealKeyResponse(field, source, value);
    }

    @Transactional
    public void recordPasskeyLockout(String field, UUID actor, int failedAttempts) {
        long revision = repository.active().revision();
        String label = "openRouterKey".equals(field) ? "OpenRouter" : "Simli";
        audit.record(actor, AuditAction.REVEAL_API_KEY, revision,
                "Khóa tạm thời tính năng xem API key " + label + " do nhập sai passkey " + failedAttempts + " lần.",
                List.of(), Map.of("field", field, "outcome", "LOCKED", "failedAttempts", failedAttempts));
    }

    private void update(long revision, String settings, String credentials, UUID actor) {
        if (repository.update(revision, settings, credentials, actor) == 0) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Cấu hình đã được cập nhật. Hãy tải lại trước khi lưu.");
        }
    }

    private static void validate(Settings settings, String defaultEmbeddingModel) {
        var policy = settings.policy();
        if (policy.maxQuestionsPerObjective() > policy.maxQuestions()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Số câu mỗi kỹ năng phải nằm trong tổng số câu.");
        }
        var models = settings.models();
        String embeddingModel = models.embeddingModel().strip();
        boolean allowedEmbedding = ALLOWED_EMBEDDING_MODELS.contains(embeddingModel)
                || (defaultEmbeddingModel != null && defaultEmbeddingModel.strip().equals(embeddingModel));
        if (!allowedEmbedding) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "Model embedding '" + embeddingModel + "' không nằm trong danh sách 768 chiều được hỗ trợ.");
        }
        if (!Set.of(16000, 22050, 24000, 44100, 48000).contains(models.ttsSampleRate())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Tần số lấy mẫu TTS không được hỗ trợ.");
        }
        String normalizedTtsModel = models.ttsModel().replaceFirst("^openrouter/", "");
        String voiceTrimmed = models.ttsVoice().trim();
        String voiceLower = voiceTrimmed.toLowerCase(Locale.ROOT);
        if (normalizedTtsModel.startsWith("heygen/")
                && (!"pcm".equals(models.ttsFormat()) || models.ttsSampleRate() != 44100)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "HeyGen cần PCM ở tần số 44100 Hz.");
        }
        if (normalizedTtsModel.startsWith("google/")) {
            if (HEYGEN_VOICES.contains(voiceLower)) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                        "Giọng đọc '" + voiceTrimmed + "' thuộc HeyGen, không dùng được cho Google Gemini TTS (gợi ý: Kore, Aoede, Zephyr).");
            }
            if (voiceLower.startsWith("qwen-") || voiceLower.startsWith("long") || voiceLower.startsWith("loong") || voiceLower.contains("_v3")) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                        "Giọng đọc '" + voiceTrimmed + "' thuộc Qwen TTS, không dùng được cho Google Gemini TTS (gợi ý: Kore, Aoede, Zephyr).");
            }
            if ("pcm".equals(models.ttsFormat()) && models.ttsSampleRate() != 24000) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Google Gemini TTS định dạng PCM cần tần số 24000 Hz.");
            }
        }
        if (normalizedTtsModel.startsWith("qwen/")) {
            if (GEMINI_VOICES.contains(voiceLower) || HEYGEN_VOICES.contains(voiceLower)) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                        "Giọng đọc '" + voiceTrimmed + "' không thuộc Qwen TTS (gợi ý: qwen-audio-3.1-tts-flash-may_vi hoặc longanhuan_v3.1).");
            }
        }
        if (policy.voiceEnabled() && policy.simliAvatarEnabled() && !"pcm".equals(models.ttsFormat())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Simli cần định dạng giọng đọc PCM.");
        }
    }

    private static void updateKey(Map<String, String> secrets, String name, String value, boolean reset) {
        if (value != null && (!value.matches("[!-~]{0,512}") || reset && !value.isEmpty())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "API key hoặc lựa chọn thay API key không hợp lệ.");
        }
        if (reset) secrets.remove(name);
        else if (value != null && !value.isEmpty()) secrets.put(name, value);
    }

    private Settings settings(Stored stored) {
        try { return stored.settings() == null ? null : json.readValue(stored.settings(), Settings.class); }
        catch (JsonProcessingException ex) { throw new IllegalStateException("Invalid stored AI configuration", ex); }
    }

    private Map<String, String> credentials(Stored stored) {
        try {
            return stored.credentials() == null ? Map.of() : json.readValue(key.open(stored.credentials(), SECRETS),
                    new TypeReference<Map<String, String>>() {});
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Invalid stored AI credentials");
        }
    }

    private String stringify(Object value) {
        try { return json.writeValueAsString(value); }
        catch (JsonProcessingException ex) { throw new IllegalStateException("Cannot serialize AI configuration"); }
    }
}

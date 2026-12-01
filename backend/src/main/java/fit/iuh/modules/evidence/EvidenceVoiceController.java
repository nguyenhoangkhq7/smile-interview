package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.auth.entity.User;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import jakarta.validation.constraints.Pattern;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.time.Duration;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/v2/sessions/{sessionId}/interview/voice")
@RequiredArgsConstructor
public class EvidenceVoiceController {
    private final EvidenceService interviews;
    private final VoiceAiClient voice;

    private static final Map<String, String> ACK_PHRASES = Map.of(
            "ANSWER_ACK_1", "Được rồi, để mình xem nhanh câu trả lời vừa rồi nhé.",
            "ANSWER_ACK_2", "Rõ rồi, cho mình vài giây để chuyển sang ý tiếp theo nhé.",
            "ANSWER_ACK_3", "Cảm ơn bạn, để mình ghi nhận nhanh phần chia sẻ vừa rồi nhé.",
            "INTRO_ACK", "Cảm ơn bạn đã giới thiệu, mình bắt đầu câu hỏi đầu tiên ngay nhé."
    );

    public record Turn(@NotBlank String turn_id, long expected_state_version) {}
    public record AckRequest(@NotBlank @Pattern(regexp = "ANSWER_ACK_1|ANSWER_ACK_2|ANSWER_ACK_3|INTRO_ACK") String kind) {}
    public record Recording(@NotBlank String turn_id, long expected_state_version,
                            @NotBlank @Size(max = 2_000_000) String audio,
                            @Pattern(regexp = "preview|final") String phase) {
        public Recording(String turnId, long version, String audio) { this(turnId, version, audio, "final"); }
    }

    @GetMapping(value = "/config", produces = "application/json")
    public String config(@PathVariable UUID sessionId, @AuthenticationPrincipal User user) {
        voiceSession(sessionId, user); // Checks ownership and selected channel before upstream requests.
        return voice.config();
    }

    @PostMapping(value = "/transcribe", produces = "application/json")
    public String transcribe(@PathVariable UUID sessionId, @AuthenticationPrincipal User user,
                             @Valid @RequestBody Recording recording) {
        var context = interviews.voiceContext(sessionId, user);
        var state = context != null
                ? activeState(ensureVoiceChannel(context.state()), recording.turn_id(), recording.expected_state_version())
                : active(sessionId, user, recording.turn_id(), recording.expected_state_version());
        var phase = state.path("conversation").path("phase").asText("INTERVIEW");
        if (!"INTERVIEW".equals(phase) && !"SELF_INTRODUCTION".equals(phase)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Chưa đến lượt trả lời.");
        }
        var terms = context != null ? context.terms() : interviews.voiceTerms(sessionId, user);
        // Vocabulary is resolved from persisted session data, never arbitrary client hints.
        return voice.transcribe(Map.of("audio", recording.audio(),
                "phase", recording.phase() == null ? "final" : recording.phase(),
                "terms", terms,
                "topic", "SELF_INTRODUCTION".equals(phase) ? "Giới thiệu bản thân và kinh nghiệm liên quan"
                        : state.path("pending_turn").path("question").asText("").substring(0,
                          Math.min(2000, state.path("pending_turn").path("question").asText("").length()))));
    }

    @PostMapping(value = "/avatar-session", produces = "application/json")
    public String avatarSession(@PathVariable UUID sessionId, @AuthenticationPrincipal User user,
                                @Valid @RequestBody Turn turn, HttpServletResponse response) {
        var state = active(sessionId, user, turn.turn_id(), turn.expected_state_version());
        var phase = state.path("conversation").path("phase").asText("INTERVIEW");
        long remaining = Duration.between(Instant.now(), Instant.parse(deadline(state))).getSeconds();
        // One connection covers the introduction, full technical budget, AI latency compensation and farewell.
        if ("OPENING".equals(phase) || "SELF_INTRODUCTION".equals(phase))
            remaining += state.path("config").path("duration_seconds").asLong(900);
        long remainingQuestions = Math.max(0L, state.path("config").path("max_questions").asLong(0L) - state.path("turns").size());
        if (remainingQuestions > 0) {
            remaining += Math.min(300L, remainingQuestions * 18L);
        }
        if (state.path("conversation").isObject()) remaining += 120;
        response.setHeader("Cache-Control", "no-store");
        return voice.avatarSession(Map.of("max_session_length", Math.max(1, Math.min(7200, remaining))));
    }

    @PostMapping("/speech")
    public void speech(@PathVariable UUID sessionId, @AuthenticationPrincipal User user,
                       @Valid @RequestBody Turn turn, HttpServletResponse response) {
        var state = active(sessionId, user, turn.turn_id(), turn.expected_state_version());
        // Speak the saved acknowledgment, bridge and question in one continuous request.
        var phase = state.path("conversation").path("phase").asText("INTERVIEW");
        var text = "INTERVIEW".equals(phase) ? spokenTurn(state.path("pending_turn"))
                : state.path("conversation").path("message").path("text").asText();
        voice.speech(Map.of("text", text), response);
    }

    @PostMapping("/ack")
    public void ack(@PathVariable UUID sessionId, @AuthenticationPrincipal User user,
                    @Valid @RequestBody AckRequest request, HttpServletResponse response) {
        var state = voiceSession(sessionId, user);
        var phase = state.path("conversation").path("phase").asText("INTERVIEW");
        if ("FINISHED".equals(phase) || (state.path("is_finished").asBoolean() && !"CLOSING".equals(phase))) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Phiên phỏng vấn đã kết thúc.");
        }
        String text = ACK_PHRASES.get(request.kind());
        if (text == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Loại phản hồi không hợp lệ.");
        }
        voice.speech(Map.of("text", text, "cache_ttl", "long"), response);
    }

    private String spokenTurn(JsonNode pending) {
        var introduction = pending.path("introduction").asText("").strip();
        var question = pending.path("question").asText();
        return introduction.isEmpty() ? question : introduction + "\n\n" + question;
    }

    private JsonNode active(UUID sessionId, User user, String turnId, long version) {
        return activeState(voiceSession(sessionId, user), turnId, version);
    }

    private JsonNode activeState(JsonNode state, String turnId, long version) {
        var phase = state.path("conversation").path("phase").asText("INTERVIEW");
        if (!"INTERVIEW".equals(phase)) {
            if ("FINISHED".equals(phase) || !Instant.parse(deadline(state)).isAfter(Instant.now()))
                throw new ResponseStatusException(HttpStatus.CONFLICT, "Lượt hội thoại đã kết thúc.");
            if (state.path("state_version").asLong() != version || !state.path("conversation")
                    .path("message").path("message_id").asText().equals(turnId))
                throw new ResponseStatusException(HttpStatus.CONFLICT, "Lượt hội thoại đã thay đổi. Hãy tải lại phiên.");
            return state;
        }
        if (state.path("is_finished").asBoolean() || state.path("pending_turn").isNull()
                || !Instant.parse(state.path("deadline_at").asText()).isAfter(Instant.now())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Phiên phỏng vấn đã kết thúc.");
        }
        if (state.path("state_version").asLong() != version
                || !state.path("pending_turn").path("turn_id").asText().equals(turnId)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Câu hỏi đã thay đổi. Hãy tải lại phiên.");
        }
        return state;
    }

    private String deadline(JsonNode state) {
        return "INTERVIEW".equals(state.path("conversation").path("phase").asText("INTERVIEW"))
                ? state.path("deadline_at").asText() : state.path("conversation").path("expires_at").asText();
    }

    private JsonNode voiceSession(UUID sessionId, User user) {
        return ensureVoiceChannel(interviews.read(sessionId, user));
    }

    private JsonNode ensureVoiceChannel(JsonNode state) {
        if (!"VOICE".equals(state.path("config").path("interaction_mode").asText("TEXT"))) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Phiên này sử dụng phỏng vấn bằng văn bản.");
        }
        return state;
    }
}

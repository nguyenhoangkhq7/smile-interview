package fit.iuh.modules.evidence;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Set;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v2/interview/presets")
public class HrInterviewPresets {
    private static final Set<String> PRESETS = Set.of("screening", "coding", "design", "behavioral", "full-mock");
    private static final Set<String> MODES = Set.of("CODING", "DEBUGGING", "DESIGN", "TECHNICAL_EXPLANATION", "BEHAVIORAL");
    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    private final EvidenceAdmission admission;

    public record Saved(String preset, int revision, EvidenceDtos.Config config) {}
    public record Change(@NotNull @Min(0) Integer revision, @NotNull @Valid EvidenceDtos.Config config) {}

    @GetMapping
    public List<Saved> list() {
        return jdbc.query("SELECT preset_key, revision, config FROM system_interview_presets ORDER BY preset_key", this::read);
    }

    @PutMapping("/{preset}")
    @PreAuthorize("hasRole('HR')")
    public Saved publish(@PathVariable String preset, @Valid @RequestBody Change change) {
        if (!PRESETS.contains(preset)) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy mẫu phỏng vấn.");
        }
        var config = change.config();
        if ((config.focusedMode() != null && !MODES.contains(config.focusedMode()))
                || config.recheck() != null || !config.focusSkillIds().isEmpty()
                || config.durationSeconds() % 60 != 0
                || config.maxPerObjective() > config.maxQuestions()
                || (config.includeBehavioralInMixed() && (config.focusedMode() != null || config.maxQuestions() < 4))) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Thông số mẫu phỏng vấn không hợp lệ.");
        }
        admission.check(config);
        String value = mapper.valueToTree(config).toString();
        List<Saved> result = change.revision() == 0
                ? jdbc.query("""
                    INSERT INTO system_interview_presets(preset_key, revision, config)
                    VALUES (?, 1, CAST(? AS jsonb)) ON CONFLICT DO NOTHING RETURNING *
                    """, this::read, preset, value)
                : jdbc.query("""
                    UPDATE system_interview_presets SET config = CAST(? AS jsonb), revision = revision + 1
                    WHERE preset_key = ? AND revision = ? RETURNING *
                    """, this::read, value, preset, change.revision());
        if (result.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Mẫu đã được người khác cập nhật. Hãy tải lại trước khi lưu.");
        }
        return result.getFirst();
    }

    private Saved read(ResultSet row, int index) throws SQLException {
        try {
            return new Saved(row.getString("preset_key"),
                    row.getInt("revision"), mapper.readValue(row.getString("config"), EvidenceDtos.Config.class));
        } catch (JsonProcessingException error) {
            throw new SQLException("Invalid interview preset config", error);
        }
    }
}

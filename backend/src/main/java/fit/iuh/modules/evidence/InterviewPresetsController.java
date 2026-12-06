package fit.iuh.modules.evidence;

import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.auth.entity.User;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.server.ResponseStatusException;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.text.Normalizer;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v2/interview/presets")
public class InterviewPresetsController {
    private static final Map<String, String> BUILTIN_LABELS = Map.of(
            "screening", "Sàng lọc nhanh",
            "coding", "Luyện Coding",
            "design", "Thiết kế hệ thống",
            "behavioral", "Hành vi STAR",
            "full-mock", "Phỏng vấn đầy đủ"
    );
    private static final Set<String> BUILTIN_PRESETS = BUILTIN_LABELS.keySet();
    private static final Set<String> MODES = Set.of("CODING", "DEBUGGING", "DESIGN", "TECHNICAL_EXPLANATION", "BEHAVIORAL");
    private static final Pattern SLUG_PATTERN = Pattern.compile("^[a-z0-9][a-z0-9-]{1,39}$");

    private final JdbcTemplate jdbc;
    private final EvidenceAdmission admission;
    private final AdminAuditService audit;

    public record Saved(String preset, String label, boolean custom, int revision, EvidenceDtos.Config config) {}

    public record Change(
            @NotNull @Min(0) Integer revision,
            @Size(max = 120) String label,
            @NotNull @Valid EvidenceDtos.Config config
    ) {}

    public record CreateCustom(
            @NotBlank(message = "Vui lòng nhập tên mẫu phỏng vấn.") @Size(min = 2, max = 120) String label,
            @Size(max = 40) String key,
            @NotNull @Valid EvidenceDtos.Config config
    ) {}

    @GetMapping
    public List<Saved> list() {
        return jdbc.query("""
                SELECT system_preset_key,
                       preset_label,
                       is_custom_preset,
                       preset_revision,
                       interaction_mode,
                       session_purpose,
                       focused_question_mode,
                       max_questions,
                       duration_seconds,
                       max_questions_per_objective,
                       include_mastered_skills,
                       include_behavioral_in_mixed
                FROM interview_configurations
                WHERE system_preset_key IS NOT NULL
                ORDER BY CASE system_preset_key
                    WHEN 'screening' THEN 1
                    WHEN 'coding' THEN 2
                    WHEN 'design' THEN 3
                    WHEN 'behavioral' THEN 4
                    WHEN 'full-mock' THEN 5
                    ELSE 100
                END, id ASC
                """, this::read);
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    @PreAuthorize("hasRole('ADMIN')")
    @Transactional
    public Saved createCustom(@Valid @RequestBody CreateCustom input, @AuthenticationPrincipal User actor) {
        String label = input.label().strip();
        if (label.length() < 2) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Tên mẫu phỏng vấn cần tối thiểu 2 ký tự.");
        }
        String key = resolveSlug(input.key(), label);
        if (BUILTIN_PRESETS.contains(key)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Mã mẫu trùng với mẫu mặc định hệ thống.");
        }
        validateConfig(input.config());
        var config = input.config();
        try {
            jdbc.update("""
                    INSERT INTO interview_configurations (
                        system_preset_key, preset_label, is_custom_preset, preset_revision,
                        interaction_mode, session_purpose, focused_question_mode,
                        max_questions, duration_seconds, max_questions_per_objective,
                        include_mastered_skills, include_behavioral_in_mixed
                    )
                    VALUES (?, ?, TRUE, 1, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    key, label,
                    config.interactionMode(),
                    config.sessionPurpose(),
                    config.focusedMode(),
                    config.maxQuestions(),
                    config.durationSeconds(),
                    config.maxPerObjective(),
                    config.includeMasteredSkills(),
                    config.includeBehavioralInMixed());
        } catch (DataIntegrityViolationException ex) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Mẫu phỏng vấn với tên/mã này đã tồn tại. Hãy đặt tên khác.");
        }
        if (actor != null) {
            audit.record(actor.getId(), AuditAction.MANAGE_INTERVIEW_PRESET, key,
                    "Tạo mẫu vòng phỏng vấn tùy chỉnh \"" + label + "\".",
                    List.of(), Map.of("operation", "CREATE", "preset", key, "label", label));
        }
        return new Saved(key, label, true, 1, config);
    }

    @PutMapping("/{preset}")
    @PreAuthorize("hasRole('ADMIN')")
    @Transactional
    public Saved publish(@PathVariable String preset, @Valid @RequestBody Change change,
                         @AuthenticationPrincipal User actor) {
        if (!SLUG_PATTERN.matcher(preset).matches()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy mẫu phỏng vấn.");
        }
        boolean isBuiltin = BUILTIN_PRESETS.contains(preset);
        validateConfig(change.config());
        var config = change.config();

        if (change.revision() == 0) {
            if (!isBuiltin) {
                throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy mẫu phỏng vấn tùy chỉnh.");
            }
            String builtinLabel = BUILTIN_LABELS.get(preset);
            Integer inserted = jdbc.query("""
                    INSERT INTO interview_configurations (
                        system_preset_key, preset_label, is_custom_preset, preset_revision,
                        interaction_mode, session_purpose, focused_question_mode,
                        max_questions, duration_seconds, max_questions_per_objective,
                        include_mastered_skills, include_behavioral_in_mixed
                    )
                    VALUES (?, ?, FALSE, 1, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (system_preset_key) DO NOTHING
                    RETURNING preset_revision
                    """,
                    (rs, rowNum) -> rs.getInt(1),
                    preset, builtinLabel,
                    config.interactionMode(),
                    config.sessionPurpose(),
                    config.focusedMode(),
                    config.maxQuestions(),
                    config.durationSeconds(),
                    config.maxPerObjective(),
                    config.includeMasteredSkills(),
                    config.includeBehavioralInMixed())
                    .stream().findFirst().orElse(null);
            if (inserted == null) {
                throw new ResponseStatusException(HttpStatus.CONFLICT, "Mẫu đã được người khác cập nhật. Hãy tải lại trước khi lưu.");
            }
            if (actor != null) {
                audit.record(actor.getId(), AuditAction.MANAGE_INTERVIEW_PRESET, preset,
                        "Xuất bản mẫu vòng phỏng vấn \"" + builtinLabel + "\" (v" + inserted + ").",
                        List.of(), Map.of("operation", "UPDATE", "preset", preset, "revision", inserted));
            }
            return new Saved(preset, builtinLabel, false, inserted, config);
        }

        record Existing(boolean custom, String label) {}
        Existing existing = jdbc.query(
                "SELECT is_custom_preset, preset_label FROM interview_configurations WHERE system_preset_key = ?",
                (rs, rowNum) -> new Existing(rs.getBoolean("is_custom_preset"), rs.getString("preset_label")),
                preset)
                .stream().findFirst()
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy mẫu phỏng vấn."));

        String nextLabel = existing.custom()
                ? (change.label() != null && !change.label().isBlank() ? change.label().strip() : existing.label())
                : presetLabel(preset, existing.label());
        if (existing.custom() && (nextLabel == null || nextLabel.length() < 2)) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Tên mẫu phỏng vấn cần tối thiểu 2 ký tự.");
        }

        Integer savedRevision = jdbc.query("""
                UPDATE interview_configurations
                SET preset_revision = preset_revision + 1,
                    preset_label = ?,
                    interaction_mode = ?,
                    session_purpose = ?,
                    focused_question_mode = ?,
                    max_questions = ?,
                    duration_seconds = ?,
                    max_questions_per_objective = ?,
                    include_mastered_skills = ?,
                    include_behavioral_in_mixed = ?
                WHERE system_preset_key = ? AND preset_revision = ?
                RETURNING preset_revision
                """,
                (rs, rowNum) -> rs.getInt(1),
                nextLabel,
                config.interactionMode(),
                config.sessionPurpose(),
                config.focusedMode(),
                config.maxQuestions(),
                config.durationSeconds(),
                config.maxPerObjective(),
                config.includeMasteredSkills(),
                config.includeBehavioralInMixed(),
                preset, change.revision())
                .stream().findFirst().orElse(null);
        if (savedRevision == null) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Mẫu đã được người khác cập nhật. Hãy tải lại trước khi lưu.");
        }
        if (actor != null) {
            audit.record(actor.getId(), AuditAction.MANAGE_INTERVIEW_PRESET, preset,
                    "Cập nhật mẫu vòng phỏng vấn \"" + nextLabel + "\" (v" + savedRevision + ").",
                    List.of(), Map.of("operation", "UPDATE", "preset", preset, "revision", savedRevision));
        }
        return new Saved(preset, nextLabel, existing.custom(), savedRevision, config);
    }

    @DeleteMapping("/{preset}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    @PreAuthorize("hasRole('ADMIN')")
    @Transactional
    public void deleteCustom(@PathVariable String preset, @AuthenticationPrincipal User actor) {
        if (BUILTIN_PRESETS.contains(preset)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Không thể xóa mẫu phỏng vấn mặc định của hệ thống.");
        }
        int deleted = jdbc.update(
                "DELETE FROM interview_configurations WHERE system_preset_key = ? AND is_custom_preset = TRUE",
                preset);
        if (deleted == 0) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy mẫu phỏng vấn tùy chỉnh.");
        }
        if (actor != null) {
            audit.record(actor.getId(), AuditAction.MANAGE_INTERVIEW_PRESET, preset,
                    "Xóa mẫu vòng phỏng vấn tùy chỉnh \"" + preset + "\".",
                    List.of(), Map.of("operation", "DELETE", "preset", preset));
        }
    }

    @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class,
            MethodArgumentTypeMismatchException.class})
    public ResponseEntity<Map<String, String>> invalidInput() {
        return ResponseEntity.badRequest().body(Map.of("message", "Dữ liệu mẫu phỏng vấn không hợp lệ."));
    }

    private void validateConfig(EvidenceDtos.Config config) {
        if ((config.focusedMode() != null && !MODES.contains(config.focusedMode()))
                || config.recheck() != null || !config.focusSkillIds().isEmpty()
                || config.durationSeconds() % 60 != 0
                || config.maxPerObjective() > config.maxQuestions()
                || (config.includeMasteredSkills() && !"PRACTICE".equals(config.sessionPurpose()))
                || (config.includeBehavioralInMixed() && (config.focusedMode() != null || config.maxQuestions() < 4))) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Thông số mẫu phỏng vấn không hợp lệ.");
        }
        admission.check(config);
    }

    private String resolveSlug(String requestedKey, String label) {
        String raw = (requestedKey != null && !requestedKey.isBlank()) ? requestedKey : label;
        String normalized = Normalizer.normalize(raw, Normalizer.Form.NFD)
                .replaceAll("\\p{M}+", "")
                .replace('đ', 'd')
                .replace('Đ', 'd')
                .toLowerCase(Locale.ROOT)
                .replaceAll("[^a-z0-9]+", "-")
                .replaceAll("^-+|-+$", "");
        if (normalized.length() < 2) {
            normalized = "mau-" + Long.toString(Math.abs(System.currentTimeMillis() % 1_000_000L));
        }
        if (normalized.length() > 40) {
            normalized = normalized.substring(0, 40).replaceAll("-+$", "");
        }
        if (!SLUG_PATTERN.matcher(normalized).matches()) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Mã mẫu phỏng vấn không hợp lệ.");
        }
        if ((requestedKey == null || requestedKey.isBlank()) && isPresetTaken(normalized)) {
            String base = normalized.length() > 34 ? normalized.substring(0, 34).replaceAll("-+$", "") : normalized;
            for (int i = 2; i <= 99; i++) {
                String candidate = base + "-" + i;
                if (!isPresetTaken(candidate)) {
                    return candidate;
                }
            }
        }
        return normalized;
    }

    private boolean isPresetTaken(String key) {
        if (BUILTIN_PRESETS.contains(key)) return true;
        Integer count = jdbc.queryForObject(
                "SELECT count(*) FROM interview_configurations WHERE system_preset_key = ?",
                Integer.class, key);
        return count != null && count > 0;
    }

    private Saved read(ResultSet row, int index) throws SQLException {
        String key = row.getString("system_preset_key");
        boolean custom = row.getBoolean("is_custom_preset");
        String label = presetLabel(key, row.getString("preset_label"));
        var config = new EvidenceDtos.Config(
                null,
                row.getString("focused_question_mode"),
                row.getInt("max_questions"),
                row.getInt("duration_seconds"),
                row.getInt("max_questions_per_objective"),
                row.getString("interaction_mode"),
                null,
                row.getString("session_purpose"),
                row.getBoolean("include_mastered_skills"),
                row.getBoolean("include_behavioral_in_mixed"),
                List.of()
        );
        return new Saved(key, label, custom, row.getInt("preset_revision"), config);
    }

    private static String presetLabel(String key, String storedLabel) {
        return storedLabel != null && !storedLabel.isBlank() ? storedLabel : BUILTIN_LABELS.getOrDefault(key, key);
    }
}

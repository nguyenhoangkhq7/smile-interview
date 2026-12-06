package fit.iuh.modules.admin.interviews.model;

import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import org.springframework.format.annotation.DateTimeFormat;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;

public record InterviewAuditRequest(
        UUID id,
        @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
        @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to,
        InterviewStatus status,
        String rawStatus,
        String profileStatus,
        Mode mode,
        Purpose purpose,
        String focusedMode,
        @Size(max = 200) String search,
        Boolean degradedOnly,
        Boolean nonCompleteOnly,
        Boolean hasCodingOnly,
        Boolean hasClarificationOnly,
        Boolean excludePendingTurns,
        Sampling sampling,
        @Min(1) @Max(200) Integer limit,
        Dataset dataset,
        Scope scope,
        Boolean anonymize,
        Boolean includeDocuments,
        Boolean excelSafe,
        Boolean includeAuditColumns) {

    public static final ZoneId TIME_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");
    private static final int DEFAULT_LIMIT = 50;
    private static final Set<String> RAW_STATUSES = Set.of(
            "COMPLETED", "STOPPED_EARLY", "CANCELLED", "IN_PROGRESS", "NOT_STARTED");
    private static final Set<String> PROFILE_STATUSES = Set.of("ACTIVE", "DRAFT", "PRACTICE");
    private static final Set<String> FOCUSED_MODES = Set.of(
            "CODING", "DEBUGGING", "DESIGN", "TECHNICAL_EXPLANATION", "BEHAVIORAL");

    public enum Dataset { HR_WORKBOOK, TECHNICAL_BUNDLE, TECHNICAL_JSONL, TURNS, ANALYSIS }
    public enum Scope { SESSIONS, PROFILES }
    public enum Mode { TEXT, VOICE }
    public enum Purpose { ASSESSMENT, PRACTICE, RECHECK }
    public enum Sampling { LATEST, RANDOM }

    public InterviewAuditRequest {
        limit = limit == null ? DEFAULT_LIMIT : limit;
        dataset = dataset == null ? Dataset.TURNS : dataset;
        scope = id != null ? Scope.SESSIONS
                : scope != null ? scope
                : dataset == Dataset.ANALYSIS ? Scope.PROFILES : Scope.SESSIONS;
        sampling = sampling == null ? Sampling.LATEST : sampling;
        anonymize = anonymize == null || anonymize;
        includeDocuments = dataset != Dataset.TURNS && Boolean.TRUE.equals(includeDocuments);
        excelSafe = excelSafe != null ? excelSafe : dataset != Dataset.TECHNICAL_JSONL;
        includeAuditColumns = includeAuditColumns == null || includeAuditColumns;
        excludePendingTurns = excludePendingTurns == null || excludePendingTurns;
        degradedOnly = Boolean.TRUE.equals(degradedOnly);
        nonCompleteOnly = Boolean.TRUE.equals(nonCompleteOnly);
        hasCodingOnly = Boolean.TRUE.equals(hasCodingOnly);
        hasClarificationOnly = Boolean.TRUE.equals(hasClarificationOnly);
        rawStatus = normalizeUpper(rawStatus);
        profileStatus = normalizeUpper(profileStatus);
        focusedMode = normalizeUpper(focusedMode);
        search = search == null ? "" : search.strip();
        if (search.startsWith("#")) search = search.substring(1).stripLeading();
    }

    private static String normalizeUpper(String value) {
        return value == null || value.isBlank() ? null : value.strip().toUpperCase(Locale.ROOT);
    }

    @AssertTrue
    public boolean isDateRangeValid() {
        return id != null || from == null || to == null || !from.isAfter(to);
    }

    @AssertTrue
    public boolean isRawStatusValid() {
        return rawStatus == null || RAW_STATUSES.contains(rawStatus);
    }

    @AssertTrue
    public boolean isProfileStatusValid() {
        return profileStatus == null || PROFILE_STATUSES.contains(profileStatus);
    }

    @AssertTrue
    public boolean isFocusedModeValid() {
        return focusedMode == null || FOCUSED_MODES.contains(focusedMode);
    }

    public OffsetDateTime fromInclusive() {
        return from == null ? null : from.atStartOfDay(TIME_ZONE).toOffsetDateTime();
    }

    public OffsetDateTime toExclusive() {
        return to == null ? null : to.plusDays(1).atStartOfDay(TIME_ZONE).toOffsetDateTime();
    }

    public String contentType() {
        return switch (dataset) {
            case HR_WORKBOOK -> includeDocuments
                    ? "application/zip"
                    : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
            case TECHNICAL_BUNDLE -> "application/zip";
            case TECHNICAL_JSONL -> "application/x-ndjson; charset=UTF-8";
            case TURNS, ANALYSIS -> "text/csv; charset=UTF-8";
        };
    }

    public String filename() {
        String date = LocalDate.now(TIME_ZONE).format(DateTimeFormatter.BASIC_ISO_DATE);
        return switch (dataset) {
            case HR_WORKBOOK -> includeDocuments
                    ? "hr-audit-package-" + date + ".zip"
                    : "hr-audit-" + date + ".xlsx";
            case TECHNICAL_BUNDLE -> "ai-audit-bundle-" + date + ".zip";
            case TECHNICAL_JSONL -> "ai-audit-" + date + ".jsonl";
            case TURNS -> "ai-audit-turns-" + date + ".csv";
            case ANALYSIS -> "ai-audit-analysis-" + date + ".csv";
        };
    }
}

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
import java.util.UUID;

public record InterviewAuditRequest(
        UUID id,
        @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
        @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to,
        InterviewStatus status, Mode mode, @Size(max = 200) String search,
        Boolean degradedOnly, Boolean nonCompleteOnly, @Min(1) @Max(3) Integer maxRating,
        @Min(1) @Max(200) Integer limit, Dataset dataset, Boolean anonymize, Boolean includeDocuments) {

    public static final ZoneId TIME_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");
    private static final int DEFAULT_LIMIT = 50;

    public enum Dataset { TURNS, ANALYSIS }
    public enum Mode { TEXT, VOICE }

    public InterviewAuditRequest {
        limit = limit == null ? DEFAULT_LIMIT : limit;
        dataset = dataset == null ? Dataset.TURNS : dataset;
        anonymize = anonymize == null || anonymize;
        includeDocuments = dataset == Dataset.ANALYSIS && Boolean.TRUE.equals(includeDocuments);
        degradedOnly = Boolean.TRUE.equals(degradedOnly);
        nonCompleteOnly = Boolean.TRUE.equals(nonCompleteOnly);
        search = search == null ? "" : search.strip();
        if (search.startsWith("#")) search = search.substring(1).stripLeading();
    }

    @AssertTrue
    public boolean isDateRangeValid() {
        return id != null || from == null || to == null || !from.isAfter(to);
    }

    public OffsetDateTime fromInclusive() {
        return from == null ? null : from.atStartOfDay(TIME_ZONE).toOffsetDateTime();
    }

    public OffsetDateTime toExclusive() {
        return to == null ? null : to.plusDays(1).atStartOfDay(TIME_ZONE).toOffsetDateTime();
    }

    public String filename() {
        return "ai-audit-" + dataset.name().toLowerCase(Locale.ROOT) + "-"
                + LocalDate.now(TIME_ZONE).format(DateTimeFormatter.BASIC_ISO_DATE) + ".csv";
    }
}

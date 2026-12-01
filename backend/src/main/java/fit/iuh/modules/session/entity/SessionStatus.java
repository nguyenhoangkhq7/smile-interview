package fit.iuh.modules.session.entity;

import java.util.Locale;

public enum SessionStatus {
    NOT_STARTED("Not started"),
    IN_PROGRESS("In progress"),
    COMPLETED("Completed"),
    STOPPED_EARLY("Stopped early"),
    CANCELLED("Cancelled");

    private final String apiLabel;

    SessionStatus(String apiLabel) {
        this.apiLabel = apiLabel;
    }

    public String apiLabel() {
        return apiLabel;
    }

    public static SessionStatus fromApiLabel(String value) {
        if (value == null || value.isBlank()) {
            return NOT_STARTED;
        }
        String normalized = value.trim().toUpperCase(Locale.ROOT).replace(' ', '_').replace('-', '_');
        return switch (normalized) {
            case "NOT_STARTED", "PENDING", "DRAFT" -> NOT_STARTED;
            case "IN_PROGRESS" -> IN_PROGRESS;
            case "COMPLETED" -> COMPLETED;
            case "STOPPED_EARLY" -> STOPPED_EARLY;
            case "CANCELLED", "CANCELED" -> CANCELLED;
            default -> throw new IllegalArgumentException("Unsupported session status: " + value);
        };
    }
}

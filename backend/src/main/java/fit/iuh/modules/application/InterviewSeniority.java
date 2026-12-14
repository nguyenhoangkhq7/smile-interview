package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;
import java.util.Map;
import java.util.stream.StreamSupport;

/** Stored hiring signal. A null selection keeps a legacy profile on its original rubric. */
public record InterviewSeniority(Level targetSeniority, String source, List<String> evidence) {
    public enum Level { INTERN, FRESHER, JUNIOR, MIDDLE, SENIOR, UNKNOWN }

    public static InterviewSeniority selected(Level level) {
        return new InterviewSeniority(level, level == Level.UNKNOWN ? "UNKNOWN" : "USER_CONFIRMED", List.of());
    }

    public static InterviewSeniority resolved(JsonNode result) {
        return new InterviewSeniority(Level.valueOf(result.get("target_seniority").asText()), result.get("source").asText(),
                StreamSupport.stream(result.path("evidence").spliterator(), false).map(JsonNode::asText).toList());
    }

    public static InterviewSeniority from(ApplicationProfile profile) {
        if (profile == null || profile.getTargetSeniority() == null) return null;
        return new InterviewSeniority(Level.valueOf(profile.getTargetSeniority()), profile.getSenioritySource(),
                List.of(profile.getSeniorityEvidence()));
    }

    public void saveOn(ApplicationProfile profile) {
        profile.setTargetSeniority(targetSeniority.name());
        profile.setSenioritySource(source);
        profile.setSeniorityEvidence(evidence.toArray(String[]::new));
    }

    public void applyTo(Map<String, Object> payload) {
        payload.put("calibration_version", "v1");
        payload.put("seniority", Map.of("target_seniority", targetSeniority.name(), "source", source, "evidence", evidence));
    }
}

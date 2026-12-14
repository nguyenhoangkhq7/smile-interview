package fit.iuh.modules.application;

import jakarta.persistence.AttributeConverter;
import jakarta.persistence.Converter;

import java.util.Locale;

/**
 * Strongly typed domain enums for 3NF CV-JD analysis entities.
 */
public final class AnalysisEnums {

    private AnalysisEnums() {}

    public enum ScoringMethod {
        GNN,
        WEIGHTED_COVERAGE;

        public static ScoringMethod parseNullable(String value) {
            if (value == null || value.isBlank()) return null;
            return switch (value.strip().toUpperCase(Locale.ROOT)) {
                case "GNN" -> GNN;
                case "WEIGHTED_COVERAGE" -> WEIGHTED_COVERAGE;
                default -> null;
            };
        }
    }

    public enum SkillExtractionType {
        EXPLICIT("explicit"),
        IMPLICIT("implicit");

        private final String dbValue;

        SkillExtractionType(String dbValue) {
            this.dbValue = dbValue;
        }

        public String dbValue() {
            return dbValue;
        }

        public static SkillExtractionType parseOrDefault(String value) {
            if (value != null && "implicit".equalsIgnoreCase(value.strip())) {
                return IMPLICIT;
            }
            return EXPLICIT;
        }
    }

    public enum EligibilityState {
        COMPLETE("complete"),
        PARTIAL("partial"),
        UNAVAILABLE("unavailable");

        private final String dbValue;

        EligibilityState(String dbValue) {
            this.dbValue = dbValue;
        }

        public String dbValue() {
            return dbValue;
        }

        public static EligibilityState parseNullable(String value) {
            if (value == null || value.isBlank()) return null;
            return switch (value.strip().toLowerCase(Locale.ROOT)) {
                case "complete" -> COMPLETE;
                case "partial" -> PARTIAL;
                case "unavailable" -> UNAVAILABLE;
                default -> null;
            };
        }
    }

    public enum EligibilityConditionType {
        EDUCATION("education"),
        GPA("gpa"),
        EXPERIENCE("experience"),
        CERTIFICATION("certification"),
        LANGUAGE("language"),
        ACADEMIC_STATUS("academic_status"),
        GROUP("group"),
        MANUAL("manual");

        private final String dbValue;

        EligibilityConditionType(String dbValue) {
            this.dbValue = dbValue;
        }

        public String dbValue() {
            return dbValue;
        }

        public static EligibilityConditionType parseOrDefault(String value) {
            if (value == null || value.isBlank()) return MANUAL;
            return switch (value.strip().toLowerCase(Locale.ROOT)) {
                case "education" -> EDUCATION;
                case "gpa" -> GPA;
                case "experience" -> EXPERIENCE;
                case "certification" -> CERTIFICATION;
                case "language" -> LANGUAGE;
                case "academic_status" -> ACADEMIC_STATUS;
                case "group" -> GROUP;
                default -> MANUAL;
            };
        }
    }

    public enum EligibilityPriority {
        REQUIRED("required"),
        PREFERRED("preferred"),
        UNSPECIFIED("unspecified");

        private final String dbValue;

        EligibilityPriority(String dbValue) {
            this.dbValue = dbValue;
        }

        public String dbValue() {
            return dbValue;
        }

        public static EligibilityPriority parseOrDefault(String value) {
            if (value == null || value.isBlank()) return UNSPECIFIED;
            return switch (value.strip().toLowerCase(Locale.ROOT)) {
                case "required" -> REQUIRED;
                case "preferred" -> PREFERRED;
                default -> UNSPECIFIED;
            };
        }
    }

    public enum EligibilityDecision {
        MET("met"),
        NOT_MET("not_met"),
        INSUFFICIENT_EVIDENCE("insufficient_evidence");

        private final String dbValue;

        EligibilityDecision(String dbValue) {
            this.dbValue = dbValue;
        }

        public String dbValue() {
            return dbValue;
        }

        public static EligibilityDecision parseOrDefault(String value) {
            if (value == null || value.isBlank()) return INSUFFICIENT_EVIDENCE;
            return switch (value.strip().toLowerCase(Locale.ROOT)) {
                case "met" -> MET;
                case "not_met" -> NOT_MET;
                default -> INSUFFICIENT_EVIDENCE;
            };
        }
    }

    public enum SemanticAlignment {
        MATCH,
        PARTIAL,
        MISSING;

        public static SemanticAlignment parseOrDefault(String value) {
            if (value == null || value.isBlank()) return MISSING;
            return switch (value.strip().toUpperCase(Locale.ROOT)) {
                case "MATCH" -> MATCH;
                case "PARTIAL" -> PARTIAL;
                default -> MISSING;
            };
        }
    }

    public enum JdTaskCoverage {
        VERIFIED,
        INCOMPLETE;

        public static JdTaskCoverage parseNullable(String value) {
            if (value == null || value.isBlank()) return null;
            return switch (value.strip().toUpperCase(Locale.ROOT)) {
                case "VERIFIED" -> VERIFIED;
                case "INCOMPLETE" -> INCOMPLETE;
                default -> null;
            };
        }
    }

    public enum TaskRequirementKind {
        REQUIRED,
        OPTIONAL,
        UNSPECIFIED;

        public static TaskRequirementKind parseOrDefault(String value) {
            if (value == null || value.isBlank()) return UNSPECIFIED;
            return switch (value.strip().toUpperCase(Locale.ROOT)) {
                case "REQUIRED" -> REQUIRED;
                case "OPTIONAL" -> OPTIONAL;
                default -> UNSPECIFIED;
            };
        }
    }

    public enum TaskLevelBasis {
        EXPLICIT,
        INFERRED,
        FALLBACK;

        public static TaskLevelBasis parseOrDefault(String value) {
            if (value == null || value.isBlank()) return INFERRED;
            return switch (value.strip().toUpperCase(Locale.ROOT)) {
                case "EXPLICIT" -> EXPLICIT;
                case "FALLBACK" -> FALLBACK;
                default -> INFERRED;
            };
        }
    }

    public enum TaskCvReviewStatus {
        SUPPORTED,
        PARTIAL,
        NEEDS_VERIFICATION,
        UNAVAILABLE;

        public static TaskCvReviewStatus parseOrDefault(String value) {
            if (value == null || value.isBlank()) return UNAVAILABLE;
            return switch (value.strip().toUpperCase(Locale.ROOT)) {
                case "SUPPORTED" -> SUPPORTED;
                case "PARTIAL" -> PARTIAL;
                case "NEEDS_VERIFICATION" -> NEEDS_VERIFICATION;
                default -> UNAVAILABLE;
            };
        }
    }

    public enum TaskCvFindingKind {
        DEMONSTRATED,
        LIMITATION;

        public static TaskCvFindingKind parseOrDefault(String value) {
            if (value != null && "LIMITATION".equalsIgnoreCase(value.strip())) {
                return LIMITATION;
            }
            return DEMONSTRATED;
        }
    }

    @Converter
    public static class SkillExtractionTypeConverter implements AttributeConverter<SkillExtractionType, String> {
        @Override
        public String convertToDatabaseColumn(SkillExtractionType attribute) {
            return attribute == null ? null : attribute.dbValue();
        }

        @Override
        public SkillExtractionType convertToEntityAttribute(String dbData) {
            return dbData == null ? null : SkillExtractionType.parseOrDefault(dbData);
        }
    }

    @Converter
    public static class EligibilityStateConverter implements AttributeConverter<EligibilityState, String> {
        @Override
        public String convertToDatabaseColumn(EligibilityState attribute) {
            return attribute == null ? null : attribute.dbValue();
        }

        @Override
        public EligibilityState convertToEntityAttribute(String dbData) {
            return EligibilityState.parseNullable(dbData);
        }
    }

    @Converter
    public static class EligibilityConditionTypeConverter implements AttributeConverter<EligibilityConditionType, String> {
        @Override
        public String convertToDatabaseColumn(EligibilityConditionType attribute) {
            return attribute == null ? null : attribute.dbValue();
        }

        @Override
        public EligibilityConditionType convertToEntityAttribute(String dbData) {
            return dbData == null ? null : EligibilityConditionType.parseOrDefault(dbData);
        }
    }

    @Converter
    public static class EligibilityPriorityConverter implements AttributeConverter<EligibilityPriority, String> {
        @Override
        public String convertToDatabaseColumn(EligibilityPriority attribute) {
            return attribute == null ? null : attribute.dbValue();
        }

        @Override
        public EligibilityPriority convertToEntityAttribute(String dbData) {
            return dbData == null ? null : EligibilityPriority.parseOrDefault(dbData);
        }
    }

    @Converter
    public static class EligibilityDecisionConverter implements AttributeConverter<EligibilityDecision, String> {
        @Override
        public String convertToDatabaseColumn(EligibilityDecision attribute) {
            return attribute == null ? null : attribute.dbValue();
        }

        @Override
        public EligibilityDecision convertToEntityAttribute(String dbData) {
            return dbData == null ? null : EligibilityDecision.parseOrDefault(dbData);
        }
    }
}

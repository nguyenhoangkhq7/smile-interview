package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.UUID;

@Repository
@RequiredArgsConstructor
class ProfileSourceChecks {
    private final JdbcTemplate jdbc;

    void replace(UUID profile, JsonNode report) {
        jdbc.update("DELETE FROM profile_source_checks WHERE application_profile_id = ?", profile);
        if (report == null) return;
        int position = 0;
        for (JsonNode check : report.path("source_checks")) {
            jdbc.update("""
                    INSERT INTO profile_source_checks(application_profile_id, position, topic, jd_quote, cv_quote, status)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """, profile, position++, check.path("topic").asText(), check.path("jd_quote").asText(),
                    check.path("cv_quote").asText(null), check.path("status").asText());
        }
    }

    ArrayNode read(UUID profile) {
        ArrayNode checks = JsonNodeFactory.instance.arrayNode();
        jdbc.query("SELECT topic,jd_quote,cv_quote,status FROM profile_source_checks WHERE application_profile_id=? ORDER BY position",
                rs -> { checks.addObject().put("topic", rs.getString(1)).put("jd_quote", rs.getString(2))
                        .put("cv_quote", rs.getString(3)).put("status", rs.getString(4)); }, profile);
        return checks;
    }
}

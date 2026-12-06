package fit.iuh.modules.evidence;

import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.context.WebApplicationContext;

import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@Transactional
class InterviewPresetsHttpTest {
    private static final String PATH = "/api/v2/interview/presets";

    @Autowired WebApplicationContext context;
    @Autowired JdbcTemplate db;
    @Autowired UserRepository users;
    @Autowired JwtService tokens;

    @Test
    void onlyAdminsManageInterviewPresetsWhileAuthenticatedUsersCanReadThem() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        String admin = authorization(account("ADMIN"));
        String user = authorization(account("USER"));

        String createBody = """
                {
                  "label": "Phỏng vấn kiến trúc Backend",
                  "key": "backend-arch",
                  "config": {
                    "focused_question_mode": "DESIGN",
                    "max_questions": 6,
                    "duration_seconds": 1200,
                    "max_questions_per_objective": 2,
                    "interaction_mode": "TEXT",
                    "session_purpose": "ASSESSMENT",
                    "include_mastered_skills": false,
                    "include_behavioral_in_mixed": false,
                    "focus_skill_ids": []
                  }
                }
                """;

        // Regular USER cannot create presets
        mvc.perform(post(PATH).header("Authorization", user)
                        .contentType(MediaType.APPLICATION_JSON).content(createBody))
                .andExpect(status().isForbidden());

        // ADMIN can create custom preset
        mvc.perform(post(PATH).header("Authorization", admin)
                        .contentType(MediaType.APPLICATION_JSON).content(createBody))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.preset").value("backend-arch"))
                .andExpect(jsonPath("$.label").value("Phỏng vấn kiến trúc Backend"))
                .andExpect(jsonPath("$.custom").value(true))
                .andExpect(jsonPath("$.revision").value(1));

        // Authenticated USER can list presets
        mvc.perform(get(PATH).header("Authorization", user))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.preset=='backend-arch')].label").value("Phỏng vấn kiến trúc Backend"));

        // Validation rejects include_mastered_skills on ASSESSMENT
        String invalidMastered = """
                {
                  "revision": 1,
                  "label": "Phỏng vấn kiến trúc Backend",
                  "config": {
                    "focused_question_mode": "DESIGN",
                    "max_questions": 6,
                    "duration_seconds": 1200,
                    "max_questions_per_objective": 2,
                    "interaction_mode": "TEXT",
                    "session_purpose": "ASSESSMENT",
                    "include_mastered_skills": true,
                    "include_behavioral_in_mixed": false,
                    "focus_skill_ids": []
                  }
                }
                """;
        mvc.perform(put(PATH + "/backend-arch").header("Authorization", admin)
                        .contentType(MediaType.APPLICATION_JSON).content(invalidMastered))
                .andExpect(status().isUnprocessableEntity());

        // ADMIN updates custom preset (optimistic locking revision 1 -> 2)
        String updateBody = """
                {
                  "revision": 1,
                  "label": "Kiến trúc hệ thống nâng cao",
                  "config": {
                    "focused_question_mode": "DESIGN",
                    "max_questions": 8,
                    "duration_seconds": 1500,
                    "max_questions_per_objective": 3,
                    "interaction_mode": "TEXT",
                    "session_purpose": "PRACTICE",
                    "include_mastered_skills": true,
                    "include_behavioral_in_mixed": false,
                    "focus_skill_ids": []
                  }
                }
                """;
        mvc.perform(put(PATH + "/backend-arch").header("Authorization", admin)
                        .contentType(MediaType.APPLICATION_JSON).content(updateBody))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.revision").value(2))
                .andExpect(jsonPath("$.label").value("Kiến trúc hệ thống nâng cao"));

        // Stale revision gets 409 Conflict
        mvc.perform(put(PATH + "/backend-arch").header("Authorization", admin)
                        .contentType(MediaType.APPLICATION_JSON).content(updateBody))
                .andExpect(status().isConflict());

        // Regular USER cannot delete custom preset
        mvc.perform(delete(PATH + "/backend-arch").header("Authorization", user))
                .andExpect(status().isForbidden());

        // ADMIN deletes custom preset; cannot delete built-in preset
        mvc.perform(delete(PATH + "/screening").header("Authorization", admin))
                .andExpect(status().isBadRequest());
        mvc.perform(delete(PATH + "/backend-arch").header("Authorization", admin))
                .andExpect(status().isNoContent());

        // Audit trail captured CREATE, UPDATE, DELETE
        mvc.perform(get("/api/v1/admin/audit-logs").param("action", "MANAGE_INTERVIEW_PRESET")
                        .header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.total").value(3));
    }

    @Test
    void preservesTheStoredSystemPresetLabelWhenUpdatingItsConfiguration() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        String admin = authorization(account("ADMIN"));
        db.update("""
                INSERT INTO interview_configurations(system_preset_key,preset_revision,preset_label)
                VALUES ('screening',1,'Sàng lọc kỹ thuật')
                ON CONFLICT (system_preset_key) DO UPDATE SET preset_revision=1, preset_label=EXCLUDED.preset_label
                """);
        mvc.perform(put(PATH + "/screening").header("Authorization", admin).contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"revision":1,"config":{"max_questions":6,"duration_seconds":900,
                                 "max_questions_per_objective":2,"interaction_mode":"TEXT","session_purpose":"ASSESSMENT"}}
                                """))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.label").value("Sàng lọc kỹ thuật"))
                .andExpect(jsonPath("$.revision").value(2));
    }

    private UUID account(String role) {
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO users(id,username,email,password_hash,role) VALUES (?,?,?,?,?)",
                id, "Preset fixture", id + "@example.test", "unused", role);
        return id;
    }

    private String authorization(UUID id) {
        return "Bearer " + tokens.generateToken(users.findById(id).orElseThrow());
    }
}

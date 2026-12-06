package fit.iuh.modules.admin.queue;

import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.context.WebApplicationContext;

import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@Transactional
class AdminQueueHttpTest {
    @Autowired WebApplicationContext context;
    @Autowired JdbcTemplate db;
    @Autowired UserRepository users;
    @Autowired JwtService tokens;

    @Test
    void exposesCatalogAndStorageOnlyToAdminAndReleasesAndPrioritizesJobs() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        UUID owner = account("USER");
        String admin = authorization(account("ADMIN"));
        UUID profile = UUID.randomUUID(), resume = UUID.randomUUID(), jd = UUID.randomUUID();
        UUID old = UUID.randomUUID();
        UUID latest = UUID.randomUUID();
        UUID claim = UUID.randomUUID();
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,'cv','CV')", resume, owner);
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,'JD','JD')", jd, owner);
        db.update("""
                INSERT INTO application_profiles(id,status,resume_id,jd_id,title,role_title)
                VALUES (?,'DRAFT',?,?,'Platform Profile','Platform Engineer')
                """, profile, resume, jd);
        db.update("""
                INSERT INTO skill_gap_jobs(id,application_profile_id,input_key,status,claim_token,created_at)
                VALUES (?,?,'same','FAILED',NULL,now()-interval '1 day'), (?,?,'same','RUNNING',?,now())
                """, old, profile, latest, profile, claim);

        String path = "/api/v1/admin/queue/jobs";
        mvc.perform(get(path)).andExpect(status().isUnauthorized());
        mvc.perform(get(path).header("Authorization", authorization(owner))).andExpect(status().isForbidden());
        mvc.perform(post("/api/v1/admin/storage/cleanup").header("Authorization", authorization(owner)))
                .andExpect(status().isForbidden());
        mvc.perform(get(path).param("search", "platform").param("size", "1")
                .header("Authorization", admin)).andExpect(status().isOk()).andExpect(jsonPath("$.total").value(2))
                .andExpect(jsonPath("$.jobs[0].id").value(latest.toString())).andExpect(jsonPath("$.maxAttempts").value(3));
        mvc.perform(get(path + "/" + old).header("Authorization", admin)).andExpect(status().isOk())
                .andExpect(jsonPath("$.job.prioritized").value(false));
        mvc.perform(post(path + "/" + old + "/prioritize").header("Authorization", admin)).andExpect(status().isConflict());
        mvc.perform(post(path + "/" + latest + "/release").header("Authorization", admin)
                .contentType("application/json").content("{\"claimToken\":\"" + UUID.randomUUID() + "\"}"))
                .andExpect(status().isConflict());
        mvc.perform(post(path + "/" + latest + "/release").header("Authorization", admin)
                .contentType("application/json").content("{\"claimToken\":\"" + claim + "\"}"))
                .andExpect(status().isNoContent());
        mvc.perform(post(path + "/" + latest + "/prioritize").header("Authorization", admin)).andExpect(status().isNoContent());
        mvc.perform(get(path + "/" + latest).header("Authorization", admin)).andExpect(status().isOk())
                .andExpect(jsonPath("$.job.prioritized").value(true)).andExpect(jsonPath("$.job.status").value("PENDING"));
        mvc.perform(get("/api/v1/admin/audit-logs").param("search", latest.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(2))
                .andExpect(jsonPath("$.rows[0].action").value("PRIORITIZE_JOB"))
                .andExpect(jsonPath("$.rows[1].action").value("RELEASE_JOB_LEASE"));

        // Zombie retry guard: FAILED jobs on ACTIVE profiles or profiles with an existing SUCCEEDED job must not be retried
        UUID activeProfile = UUID.randomUUID();
        UUID zombieJob = UUID.randomUUID();
        db.update("""
                INSERT INTO application_profiles(id,status,resume_id,jd_id,title,role_title)
                VALUES (?,'ACTIVE',?,?,'Active Profile','Backend Engineer')
                """, activeProfile, resume, jd);
        db.update("""
                INSERT INTO skill_gap_jobs(id,application_profile_id,input_key,status,created_at)
                VALUES (?,?,'k1','FAILED',now())
                """, zombieJob, activeProfile);
        mvc.perform(post(path + "/" + zombieJob + "/retry").header("Authorization", admin))
                .andExpect(status().isConflict());
    }

    private UUID account(String role) {
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO users(id,username,email,password_hash,role) VALUES (?,?,?,?,?)",
                id, "Queue fixture", id + "@example.test", "unused", role);
        return id;
    }

    private String authorization(UUID id) {
        return "Bearer " + tokens.generateToken(users.findById(id).orElseThrow());
    }
}

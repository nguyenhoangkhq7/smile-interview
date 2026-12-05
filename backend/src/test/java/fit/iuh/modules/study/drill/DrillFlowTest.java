package fit.iuh.modules.study.drill;

import com.fasterxml.jackson.databind.JsonNode;
import com.sun.net.httpserver.HttpServer;
import fit.iuh.modules.application.ApplicationProfileService;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.auth.entity.*;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.SessionRepository;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
class DrillFlowTest {
    @org.junit.jupiter.api.io.TempDir static java.nio.file.Path temporary;
    private static final AtomicReference<String> lastGeneration = new AtomicReference<>();
    private static final HttpServer ai = stub();
    private static final String GRADED = """
        {"kind":"LOG","model":"fixture","material":"L1 FAIL / L2 SKIP","checklist":[],
         "questions":[{"prompt":"Which line failed?","choices":["L1","L2"],"correct":0,"explanation":"L1 FAIL"}]}
        """;
    private static HttpServer stub() {
        try {
            var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
            server.createContext("/api/v1/study-drills/generate",x->{
                if(x.getRequestHeaders().getFirst("X-Smile-Runtime-Token")==null){x.sendResponseHeaders(401,-1);x.close();return;}
                String request=new String(x.getRequestBody().readAllBytes(),StandardCharsets.UTF_8);
                lastGeneration.set(request);
                if(request.contains("invalid-fixture")) { x.sendResponseHeaders(422,-1);x.close();return; }
                String reply=request.contains("GUIDED")?
                    "{\"kind\":\"GUIDED\",\"model\":\"fixture\",\"material\":\"Exercise\",\"questions\":[],\"checklist\":[\"Review the output\"]}" : GRADED;
                byte[] body=reply.getBytes(StandardCharsets.UTF_8);
                x.getResponseHeaders().add("Content-Type","application/json");
                x.sendResponseHeaders(200,body.length);x.getResponseBody().write(body);x.close();
            });
            server.createContext("/api/v1/study-drills/suggest-quiz", x -> {
                if (x.getRequestHeaders().getFirst("X-Smile-Runtime-Token") == null) { x.sendResponseHeaders(401, -1); x.close(); return; }
                byte[] body = """
                    {"question":"Câu hỏi gợi ý về ETL?","choices":["Đáp án A","Đáp án B","Đáp án C","Đáp án D"],"correctIndex":1,"explanation":"Giải thích ngắn."}
                    """.getBytes(StandardCharsets.UTF_8);
                x.getResponseHeaders().add("Content-Type", "application/json");
                x.sendResponseHeaders(200, body.length); x.getResponseBody().write(body); x.close();
            });
            server.start();return server;
        } catch(java.io.IOException ex){throw new IllegalStateException(ex);}
    }
    @DynamicPropertySource static void configure(DynamicPropertyRegistry r) {
        r.add("AI_RUNTIME_KEY_FILE",()->temporary.resolve("runtime.key").toString());
        r.add("APP_AI_RUNTIME_AUTO_PROVISION",()->"true");
        r.add("app.ai.fastapi.base-url",()->"http://127.0.0.1:"+ai.getAddress().getPort());
    }
    @AfterAll static void close(){ai.stop(0);}
    @Autowired JdbcTemplate db;
    @Autowired UserRepository users;
    @Autowired JwtService jwt;
    @Autowired EvidenceJson json;
    @Autowired ApplicationProfileService applicationProfiles;
    @Autowired ProfileRubricSyncService rubric;
    @Autowired SessionRepository sessions;
    @LocalServerPort int port;
    final HttpClient client=HttpClient.newHttpClient();
    final UUID profile=UUID.randomUUID();
    final List<User> created=new ArrayList<>();
    long template;
    User user(Role role){
        var u=users.save(User.builder().email(UUID.randomUUID()+"@test.local").username("Fixture").role(role).password("test").build());
        created.add(u);return u;
    }
    String task(User owner) {
        UUID cv=UUID.randomUUID(),jd=UUID.randomUUID();
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,'cv','test')",cv,owner.getId());
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,'JD','Design ETL pipelines')",jd,owner.getId());
        db.update("INSERT INTO application_profiles(id,resume_id,jd_id,title,role_title) VALUES (?,?,?,'test','data')",profile,cv,jd);
        db.update("""
                UPDATE application_profiles SET analysis_analyzed_at=now(), analysis_runtime_revision=0, analysis_degraded=false WHERE id=?
                """, profile);
        db.update("INSERT INTO profile_skills(id,application_profile_id,skill_code,skill_name) VALUES (?,?,'etl','ETL')",UUID.randomUUID(),profile);
        long plan=db.queryForObject("INSERT INTO study_plans(application_profile_id,title) VALUES (?,'Test') RETURNING id",Long.class,profile);
        long task=db.queryForObject("INSERT INTO study_tasks(plan_id,title,skill_code) VALUES (?,'Debug ETL','etl') RETURNING id",Long.class,plan);
        return "/api/v1/application-profiles/"+profile+"/study-plan/tasks/"+task+"/drills";
    }
    @AfterEach void clean(){
        db.update("DELETE FROM application_profiles WHERE id=?",profile);
        if(template!=0) db.update("DELETE FROM study_drill_templates WHERE id=?",template);
        users.deleteAll(created);
    }
    JsonNode call(int status,String method,String path,User u,Object body) throws Exception {
        var b=HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+path)).header("Content-Type","application/json");
        if(u!=null)b.header("Authorization","Bearer "+jwt.generateToken(u));
        var req=b.method(method,body==null?HttpRequest.BodyPublishers.noBody():HttpRequest.BodyPublishers.ofString(json.tree(body).toString()));
        var response=client.send(req.build(),HttpResponse.BodyHandlers.ofString());
        assertThat(response.statusCode()).as("%s %s: %s",method,path,response.body()).isEqualTo(status);
        return response.body().isBlank()?json.tree(null):json.read(response.body());
    }
    @Test void roleScopedSetupPracticeGradeAndWithdraw() throws Exception {
        var candidate=user(Role.CANDIDATE);var hr=user(Role.HR);var admin=user(Role.ADMIN);
        var path=task(candidate);
        var staff="/api/v1/hr/study-drills";
        long rejected=call(200,"GET",staff+"/quality",hr,null).path("rejected").asLong();
        call(403,"GET",staff+"/templates",candidate,null);
        call(404,"GET",path,hr,null);
        template=call(200,"POST",staff+"/templates",hr,Map.of("skill","etl","objective","Diagnose a pipeline","kind","LOG","published",true,"revision",0)).asLong();
        String config=staff+"/templates/"+template;
        var edited=Map.of("skill","etl","objective","Identify the failed step","kind","LOG","published",false,"revision",1);
        call(200,"PUT",config,hr,edited);
        call(409,"PUT",config,hr,edited);
        assertThat(call(200,"GET",path,candidate,null).path("templates")).isEmpty();
        call(422,"POST",config+"/preview",hr,Map.of("source","invalid-fixture"));
        assertThat(call(200,"GET",staff+"/templates",hr,null).findValues("rejectedGenerations"))
            .anyMatch(count->count.asInt()>0);
        var preview=call(200,"POST",config+"/preview",hr,Map.of("source","Operate ETL pipelines"));
        assertThat(preview.path("questions").get(0).path("correct").asInt()).isZero();
        call(404,"POST",config+"/preview",user(Role.HR),Map.of("source","ETL"));
        call(200,"PUT",config,hr,Map.of("skill","etl","objective","Identify the failed step","kind","LOG","published",true,"revision",2));
        assertThat(call(200,"GET",path,candidate,null).at("/templates/0/id").asLong()).isEqualTo(template);
        var input=Map.of("templateId",template,"requestId",UUID.randomUUID());
        var a=call(200,"POST",path,candidate,input);
        assertThat(a.at("/questions/0/correct").isNull()).isTrue();
        assertThat(a.path("source").asText()).contains("ETL");
        String id=a.path("id").asText();
        assertThat(call(200,"POST",path,candidate,input).path("id").asText()).isEqualTo(id);
        call(400,"PUT",path+"/"+id,candidate,Map.of("choices",List.of(7)));
        var answer=Map.of("choices",List.of(0));
        assertThat(call(200,"PUT",path+"/"+id,candidate,answer).path("score").asInt()).isOne();
        call(200,"PUT",path+"/"+id,candidate,answer);
        call(409,"PUT",path+"/"+id,candidate,Map.of("choices",List.of(1)));
        assertThat(call(200,"GET",staff+"/reviews",hr,null).at("/0/attempt/questions/0/correct").asInt()).isZero();
        call(200,"PUT","/api/v1/admin/study-drills/reviews/"+id,admin,Map.of("verdict","REJECTED","note","Ambiguous prompt"));
        assertThat(call(200,"GET",path,candidate,null).at("/attempts/0/review").asText()).isEqualTo("REJECTED");
        assertThat(call(200,"GET",staff+"/quality",hr,null).path("rejected").asLong()).isEqualTo(rejected+1);
        var guided=call(200,"POST",path,candidate,Map.of("requestId",UUID.randomUUID())).path("id").asText();
        var result=call(200,"PUT",path+"/"+guided,candidate,Map.of("choices",List.of(),"reflection","My learning notes"));
        assertThat(result.path("score").isNull()).isTrue();
        assertThat(result.path("reflection").asText()).isEqualTo("My learning notes");
        assertThat(call(200,"GET",staff+"/reviews",hr,null).toString()).doesNotContain("My learning notes");
        db.update("UPDATE application_profiles SET hr_withdrawn_at=now() WHERE id=?",profile);
        assertThat(call(200,"GET",staff+"/reviews",hr,null).toString()).doesNotContain(id);
        call(409,"PUT",staff+"/reviews/"+guided,hr,Map.of("verdict","REJECTED","note","Outside scope"));
    }

    @Test void criterionDrillUsesOnlyItsInterviewFeedbackAndKeepsTheOlderDraft() throws Exception {
        var owner = user(Role.CANDIDATE);
        var path = task(owner);
        var old = call(200, "POST", path, owner, Map.of("requestId", UUID.randomUUID()));
        var taskPath = path.substring(0, path.lastIndexOf("/drills"));
        var taskId = Long.parseLong(taskPath.substring(taskPath.lastIndexOf('/') + 1));
        var objective = """
                {"objective_id":"diagnose","skill_id":"etl","claim":"Debug ETL","target_depth":3,
                 "criteria":[{"criterion_id":"checks","description":"Validate IDs before loading",
                   "at_target":"Describe how to prevent duplicate IDs","essential":true},
                   {"criterion_id":"alerts","description":"Configure alerts","at_target":"Send a notification","essential":true}]}
                """;
        assertThat(rubric.savePrewarmedBlueprintIfAbsent(profile, json.read("{\"objectives\":[" + objective + "]}"))).isTrue();
        var runId = applicationProfiles.newAttempt(profile, owner).id();
        var snapshot = """
                {"is_finished":true,"turns":[{"turn_id":"t1","objective_id":"diagnose","answer":"private full answer",
                  "question":{"criterion_ids":["checks","alerts"]},
                  "judgment":{"observations":[{"criterion_id":"alerts","rationale":"Alert threshold missing"},
                    {"criterion_id":"checks","rationale":"Did not check for duplicate IDs"}]}}],
                 "objectives":{"diagnose":{"objective":%s}}}
                """.formatted(objective);
        var run = sessions.findById(runId).orElseThrow();
        sessions.storeConfiguration(runId, "{}");
        sessions.storePayloads(runId, snapshot, "{\"is_finished\":true}");
        run.setStatus(SessionStatus.COMPLETED);
        run.setStateVersion(2L);
        run.setEndedAt(Instant.now());
        sessions.save(run);
        db.update("""
                UPDATE study_tasks SET source_profile_objective_id =
                  (SELECT id FROM profile_objectives WHERE application_profile_id=? AND objective_code='diagnose')
                WHERE id=?
                """, profile, taskId);
        call(201, "POST", taskPath + "/checklist", owner,
                Map.of("content", "Read material", "sourceCriterionId", "checks", "sourceSessionId", runId));

        var workspace = call(200, "GET", path, owner, null);
        assertThat(workspace.path("criterion").asText()).isEqualTo("Validate IDs before loading");
        assertThat(workspace.path("currentAttempt").isNull()).isTrue();
        assertThat(workspace.at("/attempts/0/id")).isEqualTo(old.path("id"));
        var focused = call(200, "POST", path, owner, Map.of("requestId", UUID.randomUUID()));
        assertThat(focused.path("id")).isNotEqualTo(old.path("id"));
        assertThat(focused.path("objective").asText()).isEqualTo("Validate IDs before loading");
        var payload = json.read(lastGeneration.get());
        assertThat(payload.at("/criterion/goal").asText()).isEqualTo("Describe how to prevent duplicate IDs");
        assertThat(payload.at("/criterion/depth").asInt()).isEqualTo(3);
        assertThat(payload.at("/criterion/feedback/0").asText()).isEqualTo("Did not check for duplicate IDs");
        assertThat(payload.toString()).doesNotContain("Alert threshold missing", "private full answer");
        var refreshed = call(200, "GET", path, owner, null);
        assertThat(refreshed.at("/currentAttempt/id")).isEqualTo(focused.path("id"));
        assertThat(refreshed.path("attempts")).hasSize(2);
    }

    @Test void questionBankSuggestCreatePracticeAndDelete() throws Exception {
        var candidate = user(Role.CANDIDATE);
        var admin = user(Role.ADMIN);
        var path = task(candidate);
        var staff = "/api/v1/admin/study-drills";

        var suggestion = call(200, "POST", staff + "/suggest", admin, Map.of("skill", "etl", "topic", "pipeline"));
        assertThat(suggestion.path("choices")).hasSize(4);
        assertThat(suggestion.path("correctIndex").asInt()).isEqualTo(1);

        var quizInput = Map.of(
            "skill", "etl",
            "objective", suggestion.path("question").asText(),
            "kind", "QUIZ",
            "published", true,
            "revision", 0,
            "choices", List.of("Đáp án A", "Đáp án B", "Đáp án C", "Đáp án D"),
            "correctIndex", 1,
            "explanation", "Giải thích ngắn."
        );
        template = call(200, "POST", staff + "/templates", admin, quizInput).asLong();

        var workspace = call(200, "GET", path, candidate, null);
        assertThat(workspace.at("/templates/0/id").asLong()).isEqualTo(template);
        assertThat(workspace.at("/templates/0/correctIndex").isNull()).isTrue();

        var attempt = call(200, "POST", path, candidate, Map.of("templateId", template, "requestId", UUID.randomUUID()));
        assertThat(attempt.path("kind").asText()).isEqualTo("QUIZ");
        assertThat(attempt.at("/questions/0/choices")).hasSize(4);
        assertThat(attempt.at("/questions/0/correct").isNull()).isTrue();

        String attemptId = attempt.path("id").asText();
        var graded = call(200, "PUT", path + "/" + attemptId, candidate, Map.of("choices", List.of(1)));
        assertThat(graded.path("score").asInt()).isEqualTo(1);
        assertThat(graded.at("/questions/0/correct").asInt()).isEqualTo(1);
        assertThat(graded.at("/questions/0/explanation").asText()).isEqualTo("Giải thích ngắn.");

        call(200, "DELETE", staff + "/templates/" + template, admin, null);
        template = 0;
        assertThat(call(200, "GET", path, candidate, null).path("templates")).isEmpty();
    }
}

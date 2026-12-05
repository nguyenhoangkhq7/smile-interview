package fit.iuh.modules.study.drill;

import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.auth.entity.User;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@RestController @RequiredArgsConstructor
@RequestMapping({"/api/v1/hr/study-drills","/api/v1/admin/study-drills"})
class DrillManagementController {
    private final DrillCatalog catalog;
    private final DrillHistory history;
    private final DrillGenerator generator;
    private final AdminAuditService audit;

    @PostMapping("/templates/{id}/preview") Exercise preview(@PathVariable long id,@AuthenticationPrincipal User user,
                                                              @Valid @RequestBody Preview input) {
        var template=catalog.manage(user).stream().filter(t -> t.id()==id && t.editable()).findFirst().orElseThrow(DrillCatalog::missing);
        if (template.kind() == Kind.QUIZ && template.choices() != null && template.correctIndex() != null) {
            return new Exercise(Kind.QUIZ, "question-bank", template.objective(),
                    List.of(new Question(template.objective(), template.choices(), template.correctIndex(),
                            java.util.Objects.requireNonNullElse(template.explanation(), ""))),
                    List.of());
        }
        var sample=new Task(0,null,template.skill(),template.objective(),input.source().strip(),null);
        try { return generator.generate(sample,template.kind(),""); }
        catch(org.springframework.web.server.ResponseStatusException e) {
            if(e.getStatusCode().value()==422) catalog.countRejected(id);
            throw e;
        }
    }
    @GetMapping("/templates") List<Template> list(@AuthenticationPrincipal User user) { return catalog.manage(user); }
    @PostMapping("/templates") long create(@AuthenticationPrincipal User user,@Valid @RequestBody TemplateInput input) {
        long id = catalog.create(user, input);
        if (DrillCatalog.admin(user)) {
            audit.record(user.getId(), AuditAction.MANAGE_STUDY_DRILL, id,
                    "Thêm câu hỏi Luyện ngay cho kỹ năng " + input.skill().strip() + ".",
                    List.of(), Map.of("operation", "CREATE", "skill", input.skill().strip(), "published", input.published()));
        }
        return id;
    }
    @PutMapping("/templates/{id}") void update(@PathVariable long id,@AuthenticationPrincipal User user,@Valid @RequestBody TemplateInput input) {
        catalog.update(id, user, input);
        if (DrillCatalog.admin(user)) {
            audit.record(user.getId(), AuditAction.MANAGE_STUDY_DRILL, id,
                    "Cập nhật câu hỏi Luyện ngay #" + id + " (" + input.skill().strip() + ").",
                    List.of(), Map.of("operation", "UPDATE", "skill", input.skill().strip(), "published", input.published()));
        }
    }
    @DeleteMapping("/templates/{id}") void delete(@PathVariable long id,@AuthenticationPrincipal User user) {
        catalog.delete(id, user);
        if (DrillCatalog.admin(user)) {
            audit.record(user.getId(), AuditAction.MANAGE_STUDY_DRILL, id,
                    "Xóa câu hỏi Luyện ngay #" + id + ".",
                    List.of(), Map.of("operation", "DELETE"));
        }
    }
    @PostMapping("/suggest") QuizSuggestion suggest(@Valid @RequestBody SuggestRequest input) {
        return generator.suggestQuiz(input.skill(), input.topic());
    }
    @GetMapping("/quality") Quality quality(@AuthenticationPrincipal User user) { return history.quality(user); }
    @GetMapping("/reviews") List<StaffAttempt> reviews(@AuthenticationPrincipal User user,@RequestParam(defaultValue="0") @Min(0) int page) {
        return history.queue(user,page);
    }
    @PutMapping("/reviews/{id}") void review(@PathVariable UUID id,@AuthenticationPrincipal User user,@Valid @RequestBody Review input) {
        history.review(user,id,input);
    }
}

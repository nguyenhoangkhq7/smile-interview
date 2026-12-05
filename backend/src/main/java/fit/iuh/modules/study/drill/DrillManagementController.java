package fit.iuh.modules.study.drill;

import fit.iuh.modules.auth.entity.User;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import java.util.List;
import java.util.UUID;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@RestController @RequiredArgsConstructor
@RequestMapping({"/api/v1/hr/study-drills","/api/v1/admin/study-drills"})
class DrillManagementController {
    private final DrillCatalog catalog;
    private final DrillHistory history;
    private final DrillGenerator generator;

    @PostMapping("/templates/{id}/preview") Exercise preview(@PathVariable long id,@AuthenticationPrincipal User user,
                                                              @Valid @RequestBody Preview input) {
        var template=catalog.manage(user).stream().filter(t -> t.id()==id && t.editable()).findFirst().orElseThrow(DrillCatalog::missing);
        var sample=new Task(0,null,template.skill(),template.objective(),input.source().strip(),null);
        try { return generator.generate(sample,template.kind(),""); }
        catch(org.springframework.web.server.ResponseStatusException e) {
            if(e.getStatusCode().value()==422) catalog.countRejected(id);
            throw e;
        }
    }
    @GetMapping("/templates") List<Template> list(@AuthenticationPrincipal User user) { return catalog.manage(user); }
    @PostMapping("/templates") long create(@AuthenticationPrincipal User user,@Valid @RequestBody TemplateInput input) {
        return catalog.create(user,input);
    }
    @PutMapping("/templates/{id}") void update(@PathVariable long id,@AuthenticationPrincipal User user,@Valid @RequestBody TemplateInput input) {
        catalog.update(id,user,input);
    }
    @GetMapping("/quality") Quality quality(@AuthenticationPrincipal User user) { return history.quality(user); }
    @GetMapping("/reviews") List<StaffAttempt> reviews(@AuthenticationPrincipal User user,@RequestParam(defaultValue="0") @Min(0) int page) {
        return history.queue(user,page);
    }
    @PutMapping("/reviews/{id}") void review(@PathVariable UUID id,@AuthenticationPrincipal User user,@Valid @RequestBody Review input) {
        history.review(user,id,input);
    }
}

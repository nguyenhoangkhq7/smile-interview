package fit.iuh.modules.study.drill;

import fit.iuh.modules.auth.entity.User;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import java.util.UUID;
import static fit.iuh.modules.study.drill.DrillTypes.*;

@RestController @RequiredArgsConstructor
@RequestMapping("/api/v1/application-profiles/{profile}/study-plan/tasks/{task}/drills")
class DrillController {
    private final DrillCatalog catalog;
    private final DrillService service;
    @GetMapping Workspace get(@PathVariable UUID profile,@PathVariable long task,@AuthenticationPrincipal User user) {
        return service.workspace(catalog.task(profile,task,user));
    }
    @PostMapping Attempt start(@PathVariable UUID profile,@PathVariable long task,@AuthenticationPrincipal User user,
                               @Valid @RequestBody Start request) {
        return service.start(catalog.task(profile,task,user),request);
    }
    @PutMapping("/{attempt}") Attempt submit(@PathVariable UUID profile,@PathVariable long task,@PathVariable UUID attempt,
                                             @AuthenticationPrincipal User user,@Valid @RequestBody Answer answer) {
        return service.submit(catalog.task(profile,task,user),attempt,answer);
    }
}

package fit.iuh.modules.hr.controller;

import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.hr.dto.HrDtos.Sharing;
import fit.iuh.modules.hr.service.HrSubmissionService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

import java.util.UUID;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/application-profiles/{id}/hr-submission")
public class HrSubmissionController {
    private final HrSubmissionService submissions;

    public record Change(@NotNull Boolean shared) {}

    @GetMapping
    public Sharing get(@PathVariable UUID id, @AuthenticationPrincipal User owner) {
        return submissions.get(id, owner.getId());
    }

    @PutMapping
    public Sharing set(@PathVariable UUID id, @AuthenticationPrincipal User owner,
                       @Valid @RequestBody Change change) {
        return submissions.set(id, owner.getId(), change.shared());
    }
}

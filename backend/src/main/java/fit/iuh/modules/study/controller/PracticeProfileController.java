package fit.iuh.modules.study.controller;

import fit.iuh.modules.application.PracticeProfileService;
import fit.iuh.modules.application.InterviewSeniority;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.skillgap.client.SkillGapClient;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/practice/plans")
@RequiredArgsConstructor
public class PracticeProfileController {
    private final PracticeProfileService service;
    private final SkillGapClient skillGap;

    public record CreateInput(@Size(max = 200) String title,
                              @NotBlank @Size(min = 20, max = 30000) String jdText, InterviewSeniority.Level targetSeniority) {}
    public record Created(UUID id) {}

    @GetMapping
    public List<PracticeProfileService.View> list(@AuthenticationPrincipal User user) {
        return service.list(user);
    }

    @GetMapping("/{id}")
    public PracticeProfileService.View get(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        return service.get(id, user);
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public Created create(@AuthenticationPrincipal User user, @Valid @RequestBody CreateInput input) {
        var jd = skillGap.extractPracticeJd(input.jdText());
        return new Created(service.create(user, input.title(), jd, input.targetSeniority()));
    }
}

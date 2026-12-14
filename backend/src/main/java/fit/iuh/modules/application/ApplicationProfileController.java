package fit.iuh.modules.application;

import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.InterviewExpiry;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.util.*;

@RestController @RequestMapping(value = "/api/v1/application-profiles", produces = "application/json") @RequiredArgsConstructor
public class ApplicationProfileController {
    private final ApplicationProfileService service;
    private final EvidenceJson json;
    private final ApplicationCompetencyService competency;
    private final InterviewExpiry expiry;
    @GetMapping
    public String list(@AuthenticationPrincipal User user) { return json.tree(service.list(user)).toString(); }
    @GetMapping("/trash")
    public String trash(@AuthenticationPrincipal User user) { return json.tree(service.trash(user)).toString(); }
    @GetMapping("/drafts")
    public String drafts(@AuthenticationPrincipal User user) { return json.tree(service.listDrafts(user)).toString(); }
    @DeleteMapping("/drafts/{id}")
    public ResponseEntity<Void> discardDraft(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        service.deleteDraft(id, user);
        return ResponseEntity.noContent().build();
    }
    @PostMapping("/{id}/activate")
    public String activate(@PathVariable UUID id, @AuthenticationPrincipal User user,
            @Valid @RequestBody ApplicationProfileService.Activate request) { return json.tree(service.activate(user, id, request)).toString(); }
    @GetMapping("/{id}/seniority")
    public ApplicationProfileService.Suggestion seniority(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        return service.suggest(id, user);
    }
    @PutMapping("/{id}/seniority")
    public Map<String, Integer> changeLevel(@PathVariable UUID id, @AuthenticationPrincipal User user,
                                           @Valid @RequestBody ApplicationProfileService.ChangeLevel input) {
        return Map.of("blueprintRevision", service.changeLevel(id, user, input));
    }
    @GetMapping("/{id}")
    public String get(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        expiry.closeExpiredForProfile(id, user.getId());
        return json.tree(service.get(id, user)).toString();
    }
    @GetMapping("/{id}/documents")
    public String documents(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        return json.tree(service.documents(id, user)).toString();
    }
    @DeleteMapping("/{id}")
    public ResponseEntity<Void> moveToTrash(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        service.moveToTrash(id, user);
        return ResponseEntity.noContent().build();
    }
    @PostMapping("/{id}/restore")
    public ResponseEntity<Void> restore(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        service.restore(id, user);
        return ResponseEntity.noContent().build();
    }
    @GetMapping("/{id}/competency")
    public String competency(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        return json.tree(competency.get(id, user)).toString();
    }
    @PostMapping("/{id}/attempts")
    public String newAttempt(@PathVariable UUID id, @AuthenticationPrincipal User user) {
        expiry.closeExpiredForProfile(id, user.getId());
        return json.tree(service.newAttempt(id, user)).toString();
    }
}

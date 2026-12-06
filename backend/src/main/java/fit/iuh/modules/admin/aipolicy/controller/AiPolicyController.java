package fit.iuh.modules.admin.aipolicy.controller;

import fit.iuh.modules.admin.aipolicy.dto.AiPolicyDtos.*;
import fit.iuh.modules.admin.aipolicy.service.AiPolicyConfigService;
import fit.iuh.modules.admin.aipolicy.service.AiPolicyHealthService;
import fit.iuh.modules.admin.aipolicy.service.ApiKeyPasskeyService;
import fit.iuh.modules.auth.entity.User;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import java.util.List;

@RestController
@RequestMapping("/api/v1/admin/ai-policy")
@RequiredArgsConstructor
public class AiPolicyController {
    private final AiPolicyConfigService configuration;
    private final AiPolicyHealthService health;
    private final ApiKeyPasskeyService passkeyService;

    @GetMapping
    public ResponseEntity<View> configuration() {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(configuration.view());
    }

    @PutMapping
    public ResponseEntity<?> save(@Valid @RequestBody Save request, @AuthenticationPrincipal User actor) {
        Credentials creds = request.credentials();
        if (hasCredentialChanges(creds)) {
            var check = passkeyService.verify(actor.getId(), request.passkey());
            var status = check.status();
            switch (check.outcome()) {
                case NOT_CONFIGURED -> {
                    return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                            .cacheControl(CacheControl.noStore())
                            .body(new PasskeyError("PASSKEY_NOT_CONFIGURED",
                                    "Chưa cấu hình passkey đổi API key trên máy chủ (ADMIN_API_KEY_PASSKEY).",
                                    status.failedAttempts(), status.maxAttempts(), status.remainingAttempts(),
                                    status.lockedUntil(), status.retryAfterSeconds()));
                }
                case INVALID -> {
                    return ResponseEntity.status(HttpStatus.FORBIDDEN)
                            .cacheControl(CacheControl.noStore())
                            .body(new PasskeyError("INVALID_PASSKEY",
                                    "Passkey không chính xác. Bạn còn " + status.remainingAttempts() + "/" + status.maxAttempts() + " lần thử.",
                                    status.failedAttempts(), status.maxAttempts(), status.remainingAttempts(),
                                    status.lockedUntil(), status.retryAfterSeconds()));
                }
                case JUST_LOCKED -> {
                    configuration.recordPasskeyLockout(changedCredentialSummary(creds), actor.getId(), status.failedAttempts());
                    return ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS)
                            .cacheControl(CacheControl.noStore())
                            .body(new PasskeyError("PASSKEY_LOCKED",
                                    "Bạn đã nhập sai " + status.maxAttempts() + "/" + status.maxAttempts()
                                            + " lần. Tính năng cập nhật API key bị khóa tạm thời.",
                                    status.failedAttempts(), status.maxAttempts(), 0,
                                    status.lockedUntil(), status.retryAfterSeconds()));
                }
                case LOCKED -> {
                    return ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS)
                            .cacheControl(CacheControl.noStore())
                            .body(new PasskeyError("PASSKEY_LOCKED",
                                    "Tính năng cập nhật API key đang bị khóa tạm thời do nhập sai passkey quá " + status.maxAttempts() + " lần.",
                                    status.failedAttempts(), status.maxAttempts(), 0,
                                    status.lockedUntil(), status.retryAfterSeconds()));
                }
                case VERIFIED -> {
                    // Proceed to save below
                }
            }
        }
        configuration.save(request, actor.getId());
        return ResponseEntity.noContent().build();
    }

    @PostMapping("/reset")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void reset(@Valid @RequestBody Reset request, @AuthenticationPrincipal User actor) {
        configuration.reset(request, actor.getId());
    }

    @GetMapping("/health")
    public ResponseEntity<List<Check>> health() {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(health.check());
    }

    @PostMapping("/health")
    public ResponseEntity<List<Check>> measureHealth() {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(health.measure());
    }

    @GetMapping("/reveal-key/status")
    public ResponseEntity<PasskeyStatus> revealKeyStatus(@AuthenticationPrincipal User actor) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(passkeyService.status(actor.getId()));
    }

    @PostMapping("/reveal-key")
    public ResponseEntity<RevealKeyResponse> revealKey(@Valid @RequestBody RevealKeyRequest request, @AuthenticationPrincipal User actor) {
        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .body(configuration.revealCredential(request.field(), actor.getId()));
    }

    private static boolean hasCredentialChanges(Credentials creds) {
        if (creds == null) return false;
        return (creds.openRouterKey() != null && !creds.openRouterKey().isEmpty())
                || (creds.simliKey() != null && !creds.simliKey().isEmpty())
                || creds.resetOpenRouterKey()
                || creds.resetSimliKey();
    }

    private static String changedCredentialSummary(Credentials creds) {
        boolean router = (creds.openRouterKey() != null && !creds.openRouterKey().isEmpty()) || creds.resetOpenRouterKey();
        boolean simli = (creds.simliKey() != null && !creds.simliKey().isEmpty()) || creds.resetSimliKey();
        if (router && simli) return "OpenRouter, Simli";
        if (router) return "OpenRouter";
        if (simli) return "Simli";
        return "API key";
    }
}

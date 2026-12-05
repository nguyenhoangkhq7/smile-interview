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
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void save(@Valid @RequestBody Save request, @AuthenticationPrincipal User actor) {
        configuration.save(request, actor.getId());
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
    public ResponseEntity<?> revealKey(@Valid @RequestBody RevealKeyRequest request, @AuthenticationPrincipal User actor) {
        var check = passkeyService.verify(actor.getId(), request.passkey());
        var status = check.status();
        return switch (check.outcome()) {
            case NOT_CONFIGURED -> ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .cacheControl(CacheControl.noStore())
                    .body(new PasskeyError("PASSKEY_NOT_CONFIGURED",
                            "Chưa cấu hình passkey xem API key trên máy chủ (ADMIN_API_KEY_PASSKEY).",
                            status.failedAttempts(), status.maxAttempts(), status.remainingAttempts(),
                            status.lockedUntil(), status.retryAfterSeconds()));
            case INVALID -> ResponseEntity.status(HttpStatus.FORBIDDEN)
                    .cacheControl(CacheControl.noStore())
                    .body(new PasskeyError("INVALID_PASSKEY",
                            "Passkey không chính xác. Bạn còn " + status.remainingAttempts() + "/" + status.maxAttempts() + " lần thử.",
                            status.failedAttempts(), status.maxAttempts(), status.remainingAttempts(),
                            status.lockedUntil(), status.retryAfterSeconds()));
            case JUST_LOCKED -> {
                configuration.recordPasskeyLockout(request.field(), actor.getId(), status.failedAttempts());
                yield ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS)
                        .cacheControl(CacheControl.noStore())
                        .body(new PasskeyError("PASSKEY_LOCKED",
                                "Bạn đã nhập sai " + status.maxAttempts() + "/" + status.maxAttempts()
                                        + " lần. Tính năng xem API key bị khóa tạm thời.",
                                status.failedAttempts(), status.maxAttempts(), 0,
                                status.lockedUntil(), status.retryAfterSeconds()));
            }
            case LOCKED -> ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS)
                    .cacheControl(CacheControl.noStore())
                    .body(new PasskeyError("PASSKEY_LOCKED",
                            "Tính năng xem API key đang bị khóa tạm thời do nhập sai passkey quá " + status.maxAttempts() + " lần.",
                            status.failedAttempts(), status.maxAttempts(), 0,
                            status.lockedUntil(), status.retryAfterSeconds()));
            case VERIFIED -> ResponseEntity.ok()
                    .cacheControl(CacheControl.noStore())
                    .body(configuration.revealCredential(request.field(), actor.getId()));
        };
    }
}

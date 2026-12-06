package fit.iuh.modules.auth.controller;

import fit.iuh.modules.auth.dto.PasswordResetDtos.RequestOtpRequest;
import fit.iuh.modules.auth.dto.PasswordResetDtos.RequestOtpResponse;
import fit.iuh.modules.auth.dto.PasswordResetDtos.ResetPasswordRequest;
import fit.iuh.modules.auth.dto.PasswordResetDtos.ResetPasswordResponse;
import fit.iuh.modules.auth.dto.PasswordResetDtos.VerifyOtpRequest;
import fit.iuh.modules.auth.dto.PasswordResetDtos.VerifyOtpResponse;
import fit.iuh.modules.auth.service.PasswordResetService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * Public endpoints for the email OTP password reset flow.
 */
@RestController
@RequestMapping("/api/auth/forgot-password")
@RequiredArgsConstructor
public class PasswordResetController {

    private final PasswordResetService passwordResetService;

    @PostMapping("/request-otp")
    public ResponseEntity<RequestOtpResponse> requestOtp(@Valid @RequestBody RequestOtpRequest request) {
        return ResponseEntity.ok(passwordResetService.requestOtp(request));
    }

    @PostMapping("/verify-otp")
    public ResponseEntity<VerifyOtpResponse> verifyOtp(@Valid @RequestBody VerifyOtpRequest request) {
        return ResponseEntity.ok(passwordResetService.verifyOtp(request));
    }

    @PostMapping("/reset-password")
    public ResponseEntity<ResetPasswordResponse> resetPassword(@Valid @RequestBody ResetPasswordRequest request) {
        return ResponseEntity.ok(passwordResetService.resetPassword(request));
    }
}

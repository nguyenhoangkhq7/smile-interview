package fit.iuh.modules.auth.service;

import fit.iuh.common.service.S3StorageService;
import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.auth.dto.AuthResponse;
import fit.iuh.modules.auth.dto.ChangePasswordRequest;
import fit.iuh.modules.auth.dto.LoginRequest;
import fit.iuh.modules.auth.dto.RegisterRequest;
import fit.iuh.modules.auth.dto.UpdateProfileRequest;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.service.DocumentContentValidator;
import fit.iuh.modules.session.service.DocumentContentValidator.Kind;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.security.authentication.AccountStatusException;
import org.springframework.http.HttpStatus;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.time.Instant;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;

/**
 * Business logic for user registration, authentication, and profile management.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AuthService {

    private static final long MAX_AVATAR_BYTES = 2L * 1024 * 1024;
    private static final Map<String, String> AVATAR_EXTENSIONS = Map.of(
            "image/jpeg", ".jpg",
            "image/jpg", ".jpg",
            "image/png", ".png",
            "image/webp", ".webp",
            "image/gif", ".gif"
    );

    private final UserRepository userRepository;
    private final ResumeRepository resumeRepository;
    private final S3StorageService s3StorageService;
    private final PasswordEncoder passwordEncoder;
    private final JwtService jwtService;
    private final AuthenticationManager authenticationManager;
    private final DocumentContentValidator documentValidator;

    @Transactional
    public AuthResponse register(RegisterRequest request) {
        if (userRepository.existsByEmail(request.email())) {
            throw new IllegalArgumentException(
                    "Email address is already registered: " + request.email());
        }

        User user = User.builder()
                .username(request.username())
                .email(request.email())
                .password(passwordEncoder.encode(request.password()))
                .role(Role.USER)
                .build();

        User saved = userRepository.save(user);
        log.info("New user registered: {} ({})", saved.getDisplayUsername(), saved.getEmail());

        String token = jwtService.generateToken(saved);
        return toAuthResponse(token, saved);
    }

    public AuthResponse login(LoginRequest request) {
        Authentication auth;
        try {
            auth = authenticationManager.authenticate(
                    new UsernamePasswordAuthenticationToken(request.email(), request.password()));
        } catch (AccountStatusException ex) {
            throw new BadCredentialsException("Invalid credentials", ex);
        }

        User user = (User) auth.getPrincipal();
        log.info("User logged in: {} ({})", user.getDisplayUsername(), user.getEmail());

        String token = jwtService.generateToken(user);
        return toAuthResponse(token, user);
    }

    @Transactional
    public void changePassword(User user, ChangePasswordRequest request) {
        if (!passwordEncoder.matches(request.currentPassword(), user.getPassword())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mật khẩu hiện tại không chính xác.");
        }
        if (!Objects.equals(request.newPassword(), request.confirmPassword())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mật khẩu mới và xác nhận không khớp.");
        }
        if (request.newPassword().getBytes(StandardCharsets.UTF_8).length > 72) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mật khẩu vượt quá 72 byte.");
        }

        user.setPassword(passwordEncoder.encode(request.newPassword()));
        userRepository.save(user);
        log.info("Password changed successfully for user: {}", user.getEmail());
    }

    @Transactional
    public User updateProfile(User user, UpdateProfileRequest request) {
        if (request.username() != null && !request.username().isBlank()) {
            user.setUsername(request.username().trim());
        }
        if (request.phoneNumber() != null) {
            String phone = request.phoneNumber().trim();
            user.setPhoneNumber(phone.isEmpty() ? null : phone);
        }
        if (request.avatarUrl() != null) {
            String avatar = request.avatarUrl().trim();
            if (avatar.isEmpty()) {
                deleteLocalAvatarIfPresent(user.getAvatarUrl());
                user.setAvatarUrl(null);
            } else {
                user.setAvatarUrl(avatar);
            }
        }
        UUID desiredDefaultResumeId = null;
        boolean clearDefaultResume = false;
        if (request.defaultResumeId() != null) {
            if (request.defaultResumeId().isBlank()) {
                clearDefaultResume = true;
            } else {
                UUID resumeId = UUID.fromString(request.defaultResumeId());
                Resume resume = resumeRepository.findById(resumeId)
                        .orElseThrow(() -> new ResourceNotFoundException("Resume not found with id: " + resumeId));
                if (!Objects.equals(resume.getUserId(), user.getId())) {
                    throw new ResponseStatusException(HttpStatus.FORBIDDEN, "This resume belongs to another user");
                }
                desiredDefaultResumeId = resumeId;
            }
        }

        User updated = userRepository.saveAndFlush(user);
        if (clearDefaultResume) {
            resumeRepository.clearDefaultByUserId(updated.getId());
        } else if (desiredDefaultResumeId != null) {
            final UUID targetResumeId = desiredDefaultResumeId;
            resumeRepository.clearDefaultByUserId(updated.getId());
            Resume target = resumeRepository.findById(targetResumeId)
                    .orElseThrow(() -> new ResourceNotFoundException("Resume not found with id: " + targetResumeId));
            target.setDefault(true);
            resumeRepository.save(target);
        }
        log.info("Profile updated for user: {}", updated.getEmail());
        return updated;
    }

    @Transactional
    public User uploadAvatar(User user, MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Vui lòng chọn tệp ảnh đại diện.");
        }
        if (file.getSize() > MAX_AVATAR_BYTES) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Kích thước ảnh đại diện không được vượt quá 2MB.");
        }
        String contentType = file.getContentType() != null ? file.getContentType().toLowerCase() : "";
        String extension = AVATAR_EXTENSIONS.get(contentType);
        if (extension == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Chỉ chấp nhận ảnh định dạng JPG, PNG, WebP hoặc GIF.");
        }

        try {
            String filename = "avatar_" + user.getId() + "_" + System.currentTimeMillis() + extension;
            Path uploadDir = Paths.get("uploads/avatars");
            if (!Files.exists(uploadDir)) {
                Files.createDirectories(uploadDir);
            }
            Path filePath = uploadDir.resolve(filename);
            Files.copy(file.getInputStream(), filePath, StandardCopyOption.REPLACE_EXISTING);

            deleteLocalAvatarIfPresent(user.getAvatarUrl());
            user.setAvatarUrl("/uploads/avatars/" + filename);
            User updated = userRepository.save(user);
            log.info("Avatar uploaded for user: {}", user.getEmail());
            return updated;
        } catch (IOException e) {
            log.error("Failed to store avatar file", e);
            throw new RuntimeException("Failed to store avatar file", e);
        }
    }

    private void deleteLocalAvatarIfPresent(String existingUrl) {
        if (existingUrl == null || !existingUrl.startsWith("/uploads/avatars/")) {
            return;
        }
        try {
            String fileName = Paths.get(existingUrl).getFileName().toString();
            Path uploadDir = Paths.get("uploads/avatars").toAbsolutePath().normalize();
            Path target = uploadDir.resolve(fileName).normalize();
            if (target.startsWith(uploadDir)) {
                Files.deleteIfExists(target);
            }
        } catch (Exception ex) {
            log.debug("Skipped cleanup of old avatar {}: {}", existingUrl, ex.getMessage());
        }
    }

    @Transactional
    public Resume uploadAndSetDefaultResume(User user, MultipartFile file) {
        String parsedContent = documentValidator.extractAndValidate(file, Kind.CV);
        String fileName = file.getOriginalFilename() != null ? file.getOriginalFilename() : "cv.pdf";

        String fileUrl;
        try {
            String s3Key = "resumes/" + user.getId() + "/" + System.currentTimeMillis() + "_" + fileName;
            fileUrl = s3StorageService.uploadFile(s3Key, file.getBytes(), file.getContentType());
        } catch (Exception e) {
            log.warn("[AuthService] S3 upload skipped or failed: {}", e.getMessage());
            fileUrl = "/uploads/resumes/" + fileName;
        }

        resumeRepository.clearDefaultByUserId(user.getId());
        Resume resume = Resume.builder()
                .id(UUID.randomUUID())
                .userId(user.getId())
                .fileName(fileName)
                .fileUrl(fileUrl)
                .rawText(parsedContent)
                .isDefault(true)
                .createdAt(Instant.now())
                .build();

        Resume saved = resumeRepository.save(resume);

        log.info("Default resume uploaded and set for user {}: resumeId={}", user.getEmail(), saved.getId());
        return saved;
    }

    public AuthResponse toAuthResponse(String token, User user) {
        String defaultResumeId = user.getId() == null ? null : resumeRepository
                .findFirstByUserIdAndIsDefaultTrue(user.getId())
                .map(r -> r.getId().toString())
                .orElse(null);
        return new AuthResponse(
                token,
                user.getId(),
                user.getDisplayUsername(),
                user.getEmail(),
                user.getRole() != null ? user.getRole().name() : "USER",
                user.getPhoneNumber(),
                user.getAvatarUrl(),
                defaultResumeId
        );
    }
}

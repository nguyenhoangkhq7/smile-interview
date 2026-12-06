package fit.iuh.modules.admin.users.service;

import fit.iuh.modules.admin.audit.dto.AdminAuditDtos.Change;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.admin.users.dto.AdminUserDtos.*;
import fit.iuh.modules.admin.users.model.UserCatalogFilter;
import fit.iuh.modules.admin.users.repository.AdminUserReadRepository;
import fit.iuh.modules.auth.dto.PasswordSetupDtos.Link;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.service.PasswordSetupService;
import fit.iuh.modules.auth.service.RefreshTokenService;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.io.BufferedWriter;
import java.io.IOException;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;

import static fit.iuh.modules.admin.audit.model.AuditAction.*;

@Service
@RequiredArgsConstructor
public class AdminUsersService {
    private final AdminUserReadRepository read;
    private final UserRepository users;
    private final JdbcTemplate jdbc;
    private final PasswordEncoder encoder;
    private final PasswordSetupService passwordSetup;
    private final RefreshTokenService refreshTokenService;
    private final AdminAuditService audit;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Page list(UUID actor, UserCatalogFilter filter, int page, int size) {
        long total = read.count(filter);
        int lastPage = (int) Math.min(Integer.MAX_VALUE, Math.max(1, (total + size - 1) / size));
        int selected = Math.min(page, lastPage);
        return new Page(read.page(filter, actor, selected, size), total, selected, size, read.stats());
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Detail detail(UUID actor, UUID id) {
        var summary = read.summary(id, actor).orElseThrow(AdminUsersService::missing);
        return new Detail(summary, read.recentInterviews(id), read.recentProfiles(id), read.activePlans(id));
    }

    @Transactional
    public void recordExport(UUID actor, UserCatalogFilter filter) {
        var details = new LinkedHashMap<String, Object>();
        if (!filter.search().isBlank()) details.put("search", filter.search());
        if (filter.role() != null) details.put("role", filter.role().name());
        if (filter.status() != null) details.put("status", filter.status().name());
        audit.record(actor, EXPORT_USERS, actor, "Xuất danh sách người dùng CSV.", List.of(), details);
    }

    @Transactional(readOnly = true)
    public void export(UUID actor, UserCatalogFilter filter, OutputStream output) throws IOException {
        var writer = new BufferedWriter(new OutputStreamWriter(output, StandardCharsets.UTF_8));
        writer.write(UserCatalogCsv.HEADER);
        try {
            read.export(filter, actor, row -> {
                try {
                    writer.write(UserCatalogCsv.line(row));
                } catch (IOException ex) {
                    throw new UncheckedIOException(ex);
                }
            });
        } catch (UncheckedIOException ex) {
            throw ex.getCause();
        }
        writer.flush();
    }

    @Transactional
    public Link create(UUID actor, Create request) {
        authorizeMutation(actor);
        Role targetRole = request.role() == null ? Role.ADMIN : request.role();
        if (targetRole != Role.ADMIN) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Chỉ hỗ trợ tạo nhanh tài khoản quản trị viên (ADMIN).");
        }
        String email = request.email().strip().toLowerCase(Locale.ROOT);
        if (users.existsByEmailIgnoreCase(email)) throw duplicate();
        User created = User.builder().username(request.fullName().strip()).email(email)
                .password(encoder.encode(UUID.randomUUID().toString())).role(targetRole).build();
        try {
            users.saveAndFlush(created);
        } catch (DataIntegrityViolationException ex) {
            throw duplicate();
        }
        var link = passwordSetup.issue(created.getId());
        audit.record(actor, CREATE_ADMIN, created.getId(), "Tạo tài khoản quản trị viên.",
                List.of(new Change("role", "—", targetRole.name())), Map.of());
        return link;
    }

    @Transactional
    public void changeStatus(UUID actor, UUID id, ChangeStatus request) {
        User target = target(actor, id);
        boolean lock = request.status() == Status.LOCKED;
        if (lock == !target.isAccountNonLocked()) return;
        target.setLockedAt(lock ? Instant.now() : null);
        String trimmedReason = lock && request.reason() != null ? request.reason().strip() : null;
        target.setLockReason(trimmedReason != null && !trimmedReason.isEmpty() ? trimmedReason : null);
        revokeCredentials(target);
        users.saveAndFlush(target);
        String reason = target.getLockReason();
        audit.record(actor, lock ? LOCK_USER : UNLOCK_USER, id, lock ? "Khóa tài khoản." : "Mở khóa tài khoản.",
                List.of(new Change("status", lock ? "ACTIVE" : "LOCKED", lock ? "LOCKED" : "ACTIVE")),
                reason == null ? Map.of() : Map.of("reason", reason));
    }

    @Transactional
    public void changeRole(UUID actor, UUID id, ChangeRole request) {
        User target = target(actor, id);
        Role oldRole = target.getRole();
        if (oldRole == request.role()) return;
        target.setRole(request.role());
        revokeCredentials(target);
        users.saveAndFlush(target);
        audit.record(actor, CHANGE_USER_ROLE, id, "Thay đổi vai trò tài khoản.",
                List.of(new Change("role", oldRole.name(), request.role().name())), Map.of());
    }

    @Transactional
    public Link resetPassword(UUID actor, UUID id) {
        User target = target(actor, id);
        if (!target.isAccountNonLocked()) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Không thể đặt lại mật khẩu cho tài khoản đang bị khóa.");
        }
        var link = passwordSetup.issue(target.getId());
        audit.record(actor, RESET_PASSWORD, id, "Tạo liên kết đặt lại mật khẩu.");
        return link;
    }

    private User target(UUID actor, UUID id) {
        authorizeMutation(actor);
        if (actor.equals(id)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Không thể tự thay đổi quyền, khóa hoặc đặt lại mật khẩu tại đây.");
        }
        return users.findForUpdate(id).orElseThrow(AdminUsersService::missing);
    }

    private void authorizeMutation(UUID actor) {
        // Serialize admin mutations so two admins cannot concurrently disable each other's access.
        jdbc.execute("SELECT pg_advisory_xact_lock(68412704)");
        var current = users.findById(actor).orElseThrow(AdminUsersService::missing);
        if (current.getRole() != Role.ADMIN || !current.isAccountNonLocked()) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Quyền quản trị đã thay đổi.");
        }
    }

    private void revokeCredentials(User target) {
        target.setTokenVersion(target.getTokenVersion() + 1);
        refreshTokenService.revokeAllForUser(target.getId());
        jdbc.update("""
                UPDATE users SET password_setup_digest = NULL, password_setup_expires_at = NULL WHERE id = ?
                """, target.getId());
    }

    private static ResponseStatusException duplicate() {
        return new ResponseStatusException(HttpStatus.CONFLICT, "Email đã được sử dụng.");
    }

    private static ResponseStatusException missing() {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy tài khoản.");
    }
}

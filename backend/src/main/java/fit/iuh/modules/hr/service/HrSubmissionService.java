package fit.iuh.modules.hr.service;

import fit.iuh.modules.hr.dto.HrDtos.Sharing;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.UUID;

@Service
@RequiredArgsConstructor
public class HrSubmissionService {
    private final JdbcTemplate db;

    @Transactional(readOnly = true)
    public Sharing get(UUID profile, UUID owner) {
        requireOwner(profile, owner);
        return new Sharing(Boolean.TRUE.equals(db.queryForObject("""
            SELECT EXISTS (SELECT 1 FROM application_profiles WHERE id = ? AND hr_withdrawn_at IS NULL)
            """, Boolean.class, profile)));
    }

    @Transactional(readOnly = true)
    public Sharing set(UUID profile, UUID owner, boolean shared) {
        requireOwner(profile, owner);
        if (!shared) throw new ResponseStatusException(HttpStatus.CONFLICT, "Hồ sơ hiện được tự động nạp vào hàng đợi HR.");
        return new Sharing(true);
    }

    private void requireOwner(UUID profile, UUID owner) {
        String query = "SELECT id FROM application_profiles WHERE id = ? AND resume_owner(resume_id) = ? AND deleted_at IS NULL";
        if (db.query(query, (rs, n) -> rs.getObject(1, UUID.class), profile, owner).isEmpty()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy hồ sơ.");
        }
    }
}

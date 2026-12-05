package fit.iuh.modules.admin.queue.service;

import fit.iuh.modules.admin.audit.dto.AdminAuditDtos.Change;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.admin.queue.dto.AdminQueueDtos.*;
import fit.iuh.modules.admin.queue.model.AdminQueueFilter;
import fit.iuh.modules.admin.queue.repository.AdminQueueRepository;
import fit.iuh.modules.skillgap.SkillGapJobs;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import static fit.iuh.modules.admin.audit.model.AuditAction.*;

@Service
@RequiredArgsConstructor
public class AdminQueueService {
    private final AdminQueueRepository queue;
    private final AdminAuditService audit;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Page list(AdminQueueFilter filter, int page, int size) {
        long total = queue.count(filter);
        long last = Math.max(1, (total + size - 1) / size);
        int current = (int) Math.min(page, last);
        return new Page(queue.page(filter, (current - 1L) * size, size), queue.stats(), total,
                current, size, SkillGapJobs.MAX_ATTEMPTS);
    }

    public Detail detail(UUID id) {
        var entry = queue.detail(id).orElseThrow(AdminQueueService::missing);
        return new Detail(entry.job(), entry.skillCount(), entry.matchingScore(), entry.degraded());
    }

    @Transactional
    public void release(UUID actor, UUID id, UUID token) {
        requireChange(id, queue.release(id, token), "Lease đã đổi. Vui lòng làm mới danh sách.");
        audit.record(actor, RELEASE_JOB_LEASE, id, "Giải phóng lease và đưa job trở lại hàng đợi.",
                List.of(new Change("status", "RUNNING", "PENDING")), Map.of());
    }

    @Transactional
    public void prioritize(UUID actor, UUID id) {
        requireChange(id, queue.prioritize(id), "Chỉ có thể ưu tiên job đang chờ.");
        audit.record(actor, PRIORITIZE_JOB, id, "Yêu cầu ưu tiên job đang chờ.");
    }

    @Transactional
    public void retry(UUID actor, UUID id) {
        requireChange(id, queue.retry(id), "Chỉ có thể thử lại job thất bại chưa có lượt chạy đang hoạt động.");
        audit.record(actor, RETRY_JOB, id, "Thử lại job phân tích bị lỗi.",
                List.of(new Change("status", "FAILED", "PENDING")), Map.of());
    }

    @Transactional
    public RetryResult retryFailed(UUID actor) {
        int count = queue.retryFailed();
        if (count > 0) {
            audit.record(actor, RETRY_FAILED_JOBS, "BATCH",
                    "Thử lại hàng loạt " + count + " job phân tích bị lỗi.",
                    List.of(new Change("status", "FAILED", "PENDING")),
                    Map.of("retriedCount", count));
        }
        return new RetryResult(count);
    }

    private void requireChange(UUID id, int changed, String message) {
        if (changed != 0) return;
        if (!queue.exists(id)) throw missing();
        throw new ResponseStatusException(HttpStatus.CONFLICT, message);
    }

    private static ResponseStatusException missing() {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy job.");
    }
}

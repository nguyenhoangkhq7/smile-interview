package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle.PreviewSummary;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest.Dataset;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest.Scope;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewAuditRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class AdminInterviewAuditExportService {
    private static final long BYTES_PER_TURN = 1_800L;
    private static final long BYTES_PER_SKILL = 950L;
    private static final long BYTES_PER_DOC_PROFILE = 12_000L;

    private final AdminInterviewAuditRepository auditRepo;
    private final InterviewAuditAssembler assembler;
    private final InterviewAuditLog audit;
    private final ObjectMapper json;

    @FunctionalInterface
    public interface Download {
        OutputStream open() throws IOException;
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public PreviewSummary preview(InterviewAuditRequest request) {
        var selection = resolveSelection(request);
        if (request.id() != null && selection.sessionIds().isEmpty()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy phiên phỏng vấn.");
        }
        var counts = auditRepo.countPreview(selection.profileIds(), selection.sessionIds(), request.excludePendingTurns());
        var warnings = new ArrayList<String>();
        if (selection.profileIds().isEmpty() && selection.sessionIds().isEmpty()) {
            warnings.add("Không có dữ liệu nào khớp bộ lọc hiện tại.");
        }
        if (counts.inProgressCount() > 0) {
            warnings.add("Có " + counts.inProgressCount() + " phiên đang diễn ra (IN_PROGRESS); dữ liệu chấm có thể chưa hoàn tất.");
        }
        if (request.dataset() == Dataset.ANALYSIS && request.includeDocuments() && request.excelSafe()) {
            warnings.add("Chế độ CSV Excel-safe cắt văn bản CV/JD dài hơn 30.000 ký tự để tránh lỗi ô Excel. Dùng gói HR ZIP hoặc Technical ZIP để tải toàn văn.");
        }
        long estBytes = Math.max(512L,
                counts.turnCount() * BYTES_PER_TURN
                        + counts.skillCount() * BYTES_PER_SKILL
                        + (request.includeDocuments() ? selection.profileIds().size() * BYTES_PER_DOC_PROFILE : 0L));
        return new PreviewSummary(
                request.scope().name(),
                request.dataset().name(),
                request.filename(),
                request.contentType(),
                selection.profileIds().size(),
                selection.sessionIds().size(),
                counts.turnCount(),
                counts.skillCount(),
                counts.taskCount(),
                counts.eligibilityCount(),
                estBytes,
                warnings);
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public void export(InterviewAuditRequest request, UUID actor, Download download) throws IOException {
        var selection = resolveSelection(request);
        if (request.id() != null && selection.sessionIds().isEmpty()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy phiên phỏng vấn.");
        }
        InterviewAuditBundle bundle = assembler.assemble(request, selection.profileIds(), selection.sessionIds());
        var exporter = new TechnicalAuditExporter(json);
        OutputStream out = download.open();
        switch (request.dataset()) {
            case HR_WORKBOOK -> HrAuditWorkbookExporter.write(bundle, out);
            case TECHNICAL_BUNDLE -> exporter.writeBundleZip(bundle, out);
            case TECHNICAL_JSONL -> exporter.writeJsonl(bundle, out);
            case TURNS -> exporter.writeStandaloneTurnsCsv(bundle, out);
            case ANALYSIS -> exporter.writeStandaloneAnalysisCsv(bundle, out);
        }
        out.flush();
        // Record audit trail only after payload assembly and streaming succeed.
        audit.record(actor, request, bundle);
    }

    InterviewAuditBundle freeze(InterviewAuditRequest request, String scope) {
        var selected = resolveSelection(request);
        var data = assembler.assemble(request, selected.profileIds(),
                scope.equals("CV") ? List.of() : selected.sessionIds());
        if (!scope.equals("INTERVIEW")) return data;
        return new InterviewAuditBundle(request, data.generatedAt(), data.runtimeModels(), data.profiles(),
                List.of(), List.of(), List.of(), data.sessions(), data.rubricCriteria(), data.turns(), data.evidences());
    }

    private Selection resolveSelection(InterviewAuditRequest request) {
        if (request.id() != null) {
            var sessionIds = auditRepo.selectSessionIds(request);
            var profileIds = auditRepo.profileIdsForSessions(sessionIds);
            return new Selection(profileIds, sessionIds);
        }
        if (request.scope() == Scope.PROFILES) {
            var profileIds = auditRepo.selectProfileIds(request);
            boolean needSessions = request.dataset() == Dataset.HR_WORKBOOK
                    || request.dataset() == Dataset.TECHNICAL_BUNDLE
                    || request.dataset() == Dataset.TECHNICAL_JSONL;
            var sessionIds = needSessions ? auditRepo.findSessionIdsForProfiles(profileIds) : List.<UUID>of();
            return new Selection(profileIds, sessionIds);
        }
        var sessionIds = auditRepo.selectSessionIds(request);
        var profileIds = request.dataset() == Dataset.TURNS
                ? List.<UUID>of()
                : auditRepo.profileIdsForSessions(sessionIds);
        return new Selection(profileIds, sessionIds);
    }

    private record Selection(List<UUID> profileIds, List<UUID> sessionIds) {}
}

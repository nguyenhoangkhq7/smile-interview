package fit.iuh.modules.admin.interviews.service;

import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Service
@RequiredArgsConstructor
class InterviewAuditLog {
    private final AdminAuditService audit;

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void record(UUID actor, InterviewAuditRequest request, InterviewAuditBundle bundle) {
        var details = new LinkedHashMap<String, Object>();
        details.put("dataset", request.dataset());
        details.put("scope", request.scope());
        details.put("filename", request.filename());
        details.put("profileCount", bundle.profiles().size());
        details.put("sessionCount", bundle.sessions().size());
        details.put("turnCount", bundle.turns().size());
        details.put("skillCount", bundle.skills().size());
        details.put("rowCount", primaryRowCount(request, bundle));
        details.put("anonymize", request.anonymize());
        details.put("includeDocuments", request.includeDocuments());
        details.put("excelSafe", request.excelSafe());
        details.put("includeAuditColumns", request.includeAuditColumns());
        if (request.id() == null) details.put("filters", filters(request));
        else details.put("sessionId", request.id());
        audit.record(actor, AuditAction.EXPORT_AI_AUDIT_CSV, request.id() == null ? "BATCH" : request.id(),
                summaryFor(request), List.of(), details);
    }

    private static long primaryRowCount(InterviewAuditRequest request, InterviewAuditBundle bundle) {
        return switch (request.dataset()) {
            case TURNS -> bundle.turns().size();
            case ANALYSIS -> bundle.skills().size();
            case HR_WORKBOOK, TECHNICAL_BUNDLE -> bundle.turns().size() + bundle.skills().size();
            case TECHNICAL_JSONL -> bundle.sessions().isEmpty() ? bundle.profiles().size() : bundle.sessions().size();
        };
    }

    private static String summaryFor(InterviewAuditRequest request) {
        return switch (request.dataset()) {
            case HR_WORKBOOK -> "Xuất bộ kiểm định HR (Excel/ZIP) offline.";
            case TECHNICAL_BUNDLE -> "Xuất gói kiểm định kỹ thuật chuẩn hóa (ZIP) offline.";
            case TECHNICAL_JSONL -> "Xuất dữ liệu kiểm định kỹ thuật (JSONL) offline.";
            case TURNS, ANALYSIS -> "Xuất CSV kiểm định AI offline.";
        };
    }

    private static Map<String, Object> filters(InterviewAuditRequest request) {
        var filters = new LinkedHashMap<String, Object>();
        filters.put("from", request.from());
        filters.put("to", request.to());
        filters.put("status", request.status());
        filters.put("rawStatus", request.rawStatus());
        filters.put("profileStatus", request.profileStatus());
        filters.put("mode", request.mode());
        filters.put("purpose", request.purpose());
        filters.put("focusedMode", request.focusedMode());
        filters.put("search", InterviewAuditPrivacy.redactContacts(request.search()));
        filters.put("degradedOnly", request.degradedOnly());
        filters.put("nonCompleteOnly", request.nonCompleteOnly());
        filters.put("hasCodingOnly", request.hasCodingOnly());
        filters.put("hasClarificationOnly", request.hasClarificationOnly());
        filters.put("excludePendingTurns", request.excludePendingTurns());
        filters.put("sampling", request.sampling());
        filters.put("limit", request.limit());
        return filters;
    }
}

package fit.iuh.modules.admin.interviews.service;

import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository.AuditSelection;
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
    public void record(UUID actor, InterviewAuditRequest request, List<AuditSelection> sessions) {
        var details = new LinkedHashMap<String, Object>();
        details.put("dataset", request.dataset());
        details.put("sessionCount", sessions.size());
        details.put("rowCount", sessions.stream().mapToLong(AuditSelection::rowCount).sum());
        details.put("anonymize", request.anonymize());
        details.put("includeDocuments", request.includeDocuments());
        if (request.id() == null) details.put("filters", filters(request));
        else details.put("sessionId", request.id());
        audit.record(actor, AuditAction.EXPORT_AI_AUDIT_CSV, request.id() == null ? "BATCH" : request.id(),
                "Xuất CSV kiểm định AI offline.", List.of(), details);
    }

    private static Map<String, Object> filters(InterviewAuditRequest request) {
        var filters = new LinkedHashMap<String, Object>();
        filters.put("from", request.from());
        filters.put("to", request.to());
        filters.put("status", request.status());
        filters.put("mode", request.mode());
        filters.put("search", InterviewAuditPrivacy.redactContacts(request.search()));
        filters.put("degradedOnly", request.degradedOnly());
        filters.put("nonCompleteOnly", request.nonCompleteOnly());
        filters.put("maxRating", request.maxRating());
        filters.put("limit", request.limit());
        return filters;
    }
}

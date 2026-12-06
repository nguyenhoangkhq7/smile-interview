package fit.iuh.modules.admin.interviews.controller;

import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.Detail;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.DocumentKind;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.DocumentView;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.ForceStopRequest;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.MatchingDetail;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.Page;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.QualityReview;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle.PreviewSummary;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.model.InterviewStatus;
import fit.iuh.modules.admin.interviews.service.AdminAiQualityService;
import fit.iuh.modules.admin.interviews.service.AdminInterviewAuditExportService;
import fit.iuh.modules.admin.interviews.service.AdminInterviewDocuments;
import fit.iuh.modules.admin.interviews.service.AdminInterviewService;
import fit.iuh.modules.auth.entity.User;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/admin/interview-sessions")
@RequiredArgsConstructor
public class AdminInterviewController {
    private final AdminInterviewService interviews;
    private final AdminAiQualityService quality;
    private final AdminInterviewDocuments documents;
    private final AdminInterviewAuditExportService auditExport;

    @GetMapping
    public ResponseEntity<Page> list(@RequestParam(defaultValue = "") @Size(max = 200) String search,
                                     @RequestParam(required = false) InterviewStatus status,
                                     @RequestParam(defaultValue = "1") @Min(1) int page,
                                     @RequestParam(defaultValue = "10") @Min(1) @Max(100) int size) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(interviews.list(search, status, page, size));
    }

    @GetMapping("/detail")
    public ResponseEntity<Detail> detail(@RequestParam UUID id) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(interviews.detail(id));
    }

    @GetMapping("/export-audit/preview")
    public ResponseEntity<PreviewSummary> previewAudit(@Valid @ModelAttribute InterviewAuditRequest request) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(auditExport.preview(request));
    }

    @GetMapping("/export-audit")
    public void exportAudit(@Valid @ModelAttribute InterviewAuditRequest request,
                            @AuthenticationPrincipal User actor, HttpServletResponse response) throws IOException {
        auditExport.export(request, actor.getId(), () -> {
            response.setHeader(HttpHeaders.CACHE_CONTROL, CacheControl.noStore().getHeaderValue());
            response.setContentType(request.contentType());
            response.setHeader(HttpHeaders.CONTENT_DISPOSITION,
                    ContentDisposition.attachment().filename(request.filename()).build().toString());
            return response.getOutputStream();
        });
    }

    @GetMapping("/quality")
    public ResponseEntity<QualityReview> quality(@RequestParam UUID id) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(quality.review(id));
    }

    @GetMapping("/matching")
    public ResponseEntity<MatchingDetail> matching(@RequestParam UUID id) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(interviews.matching(id));
    }

    @GetMapping("/document")
    public ResponseEntity<DocumentView> document(@RequestParam UUID id,
                                                 @RequestParam DocumentKind kind,
                                                 @RequestParam(defaultValue = "true") boolean preview) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(documents.view(id, kind, preview));
    }

    @PostMapping("/force-stop")
    public ResponseEntity<Detail> forceStop(@RequestParam UUID id,
                                            @RequestBody(required = false) @Valid ForceStopRequest request,
                                            @AuthenticationPrincipal User actor) {
        String reason = request == null ? null : request.reason();
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(interviews.forceStop(id, actor == null ? null : actor.getId(), reason));
    }

    @GetMapping("/document-file")
    public ResponseEntity<Resource> original(@RequestParam UUID id,
                                             @RequestParam DocumentKind kind,
                                             @AuthenticationPrincipal User actor) {
        var file = documents.original(id, kind, actor == null ? null : actor.getId());
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_OCTET_STREAM)
                .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment()
                        .filename(file.name(), StandardCharsets.UTF_8).build().toString())
                .body(file.resource());
    }

    @ExceptionHandler({HandlerMethodValidationException.class, MethodArgumentTypeMismatchException.class,
            MissingServletRequestParameterException.class})
    public ResponseEntity<Map<String, String>> badParameters() {
        return ResponseEntity.badRequest().body(Map.of("message", "Tham số phiên phỏng vấn không hợp lệ."));
    }
}

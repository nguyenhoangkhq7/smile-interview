package fit.iuh.modules.session.controller;

import fit.iuh.common.service.S3StorageService;
import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.repository.SessionAnalysisRepository;
import fit.iuh.modules.session.repository.SessionRepository;
import fit.iuh.modules.session.service.DocumentContentValidator;
import fit.iuh.modules.session.service.DocumentContentValidator.Kind;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;

@Slf4j
@RestController
@RequestMapping("/api/v1/sessions/{sessionId}/documents")
@RequiredArgsConstructor
public class DocumentUploadController {

    private final SessionRepository sessionRepository;
    private final SessionAnalysisRepository sessionAnalysisRepository;
    private final ResumeRepository resumeRepository;
    private final JobDescriptionRepository jobDescriptionRepository;
    private final S3StorageService s3StorageService;
    private final DocumentContentValidator validator;

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE, produces = MediaType.APPLICATION_JSON_VALUE)
    @Transactional
    public ResponseEntity<Map<String, Object>> uploadDocuments(
            @PathVariable UUID sessionId,
            @RequestPart(value = "cvFile", required = false) MultipartFile cvFile,
            @RequestPart(value = "jdFile", required = false) MultipartFile jdFile,
            @RequestPart(value = "cvText", required = false) String cvText,
            @RequestPart(value = "jdText", required = false) String jdText,
            @RequestParam(value = "resumeId", required = false) UUID resumeId,
            @RequestParam(value = "jdId", required = false) UUID jdId,
            @RequestParam(value = "roleTitle", required = false) String roleTitle,
            @RequestParam(value = "interviewType", required = false) String interviewType,
            @AuthenticationPrincipal User currentUser) {

        log.info("[DocumentUpload] Uploading documents for sessionId={}", sessionId);
        if (currentUser == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Authentication required");
        }
        UUID userId = currentUser.getId();

        Session session = sessionRepository.lockById(sessionId)
                .orElseGet(() -> Session.builder()
                        .id(sessionId)
                        .userId(userId)
                        .status(SessionStatus.NOT_STARTED)
                        .sessionPurpose("ASSESSMENT")
                        .roleTitle(roleTitle != null ? roleTitle : "Software Engineer")
                        .createdAt(Instant.now())
                        .build());

        if (!Objects.equals(userId, session.getUserId())) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "This session belongs to another user");
        }
        if (session.getApplicationProfile() != null) {
            throw new ResponseStatusException(HttpStatus.CONFLICT,
                    "Application profile documents are fixed; prepare a new profile to change CV/JD");
        }
        if (roleTitle != null && !roleTitle.isBlank()) {
            session.setRoleTitle(roleTitle);
        }
        if (resumeId != null && session.getResume() == null) {
            Resume requestedResume = resumeRepository.findById(resumeId)
                    .orElseThrow(() -> new ResourceNotFoundException("Resume not found"));
            if (!Objects.equals(userId, requestedResume.getUserId())) {
                throw new ResponseStatusException(HttpStatus.FORBIDDEN, "This resume belongs to another user");
            }
            session.setResume(requestedResume);
        }
        if (jdId != null && session.getJobDescription() == null) {
            JobDescription requestedJd = jobDescriptionRepository.findById(jdId)
                    .orElseThrow(() -> new ResourceNotFoundException("Job description not found"));
            if (!Objects.equals(userId, requestedJd.getUserId())) {
                throw new ResponseStatusException(HttpStatus.FORBIDDEN, "This job description belongs to another user");
            }
            session.setJobDescription(requestedJd);
        }

        Resume resume = session.getResume();
        JobDescription jd = session.getJobDescription();
        boolean hasNewCv = cvFile != null || (cvText != null && !cvText.isBlank());
        boolean hasNewJd = jdFile != null || (jdText != null && !jdText.isBlank());
        String resolvedCvText = resolveText(cvFile,
                hasNewCv ? cvText : resume == null ? null : resume.getRawText(), Kind.CV);
        String resolvedJdText = resolveText(jdFile,
                hasNewJd ? jdText : jd == null ? null : jd.getRawText(), Kind.JD);

        String cvFileName = resume != null && !hasNewCv ? resume.getFileName() : "cv_text.txt";
        String cvFileUrl = null;
        if (cvFile != null) {
            cvFileName = cvFile.getOriginalFilename() != null ? cvFile.getOriginalFilename() : "uploaded_cv.pdf";
            try {
                String s3Key = "resumes/" + userId + "/" + System.currentTimeMillis() + "_" + cvFileName;
                cvFileUrl = s3StorageService.uploadFile(s3Key, cvFile.getBytes(), cvFile.getContentType());
            } catch (Exception e) {
                log.warn("[DocumentUpload] S3 upload for CV skipped or failed: {}", e.getMessage());
                cvFileUrl = "/uploads/resumes/" + cvFileName;
            }
        }

        // Resumes are immutable so ApplicationProfiles referencing an earlier resume are never mutated.
        if (resume == null || hasNewCv) {
            resume = resumeRepository.save(Resume.builder()
                    .id(UUID.randomUUID())
                    .userId(userId)
                    .fileName(cvFileName)
                    .fileUrl(cvFileUrl)
                    .rawText(resolvedCvText)
                    .createdAt(Instant.now())
                    .build());
            session.setResume(resume);
        }

        String jdFileName = jd != null && !hasNewJd ? jd.getTitle() : "jd_text.txt";
        String jdFileUrl = null;
        if (jdFile != null) {
            jdFileName = jdFile.getOriginalFilename() != null ? jdFile.getOriginalFilename() : "uploaded_jd.pdf";
            try {
                String s3Key = "jds/" + userId + "/" + System.currentTimeMillis() + "_" + jdFileName;
                jdFileUrl = s3StorageService.uploadFile(s3Key, jdFile.getBytes(), jdFile.getContentType());
            } catch (Exception e) {
                log.warn("[DocumentUpload] S3 upload for JD skipped or failed: {}", e.getMessage());
                jdFileUrl = "/uploads/jds/" + jdFileName;
            }
        }

        if (jd == null || hasNewJd) {
            jd = jobDescriptionRepository.save(JobDescription.builder()
                    .id(UUID.randomUUID())
                    .userId(userId)
                    .title(roleTitle != null && !roleTitle.isBlank() ? roleTitle : jdFileName)
                    .fileUrl(jdFileUrl)
                    .rawText(resolvedJdText)
                    .createdAt(Instant.now())
                    .build());
            session.setJobDescription(jd);
        }

        sessionRepository.save(session);
        if (hasNewCv || hasNewJd) {
            sessionAnalysisRepository.deleteById(sessionId);
        }

        log.info("[DocumentUpload] Success for sessionId={}: CV len={}, JD len={}",
                sessionId, resolvedCvText.length(), resolvedJdText.length());

        return ResponseEntity.ok(Map.of(
                "sessionId", sessionId.toString(),
                "success", true,
                "cvFilename", cvFileName,
                "jdFilename", jdFileName,
                "cvTextLength", resolvedCvText.length(),
                "jdTextLength", resolvedJdText.length()
        ));
    }

    private String resolveText(MultipartFile file, String text, Kind kind) {
        return file != null ? validator.extractAndValidate(file, kind) : validator.validateText(text, kind);
    }
}

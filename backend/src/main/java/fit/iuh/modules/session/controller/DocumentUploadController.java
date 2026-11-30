package fit.iuh.modules.session.controller;

import fit.iuh.common.service.S3StorageService;
import fit.iuh.exception.ResourceNotFoundException;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.repository.SessionRepository;
import fit.iuh.modules.session.service.DocumentContentValidator;
import fit.iuh.modules.session.service.DocumentContentValidator.Kind;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.time.LocalDateTime;
import java.util.Map;
import java.util.UUID;

/**
 * Lightweight document upload controller.
 * Ingests CV and JD documents (PDF or plain text), extracts text in-memory via PDFBox (~20ms),
 * and persists to PostgreSQL for the NCKH AI Service pipeline.
 */
@Slf4j
@RestController
@RequestMapping("/api/v1/sessions/{sessionId}/documents")
@RequiredArgsConstructor
public class DocumentUploadController {

    private final SessionRepository sessionRepository;
    private final ResumeRepository resumeRepository;
    private final JobDescriptionRepository jobDescriptionRepository;
    private final S3StorageService s3StorageService;
    private final DocumentContentValidator validator;

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE, produces = MediaType.APPLICATION_JSON_VALUE)
    @Transactional
    public ResponseEntity<Map<String, Object>> uploadDocuments(
            @PathVariable String sessionId,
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
            throw new org.springframework.web.server.ResponseStatusException(
                    org.springframework.http.HttpStatus.UNAUTHORIZED, "Authentication required");
        }
        UUID userId = currentUser.getId();

        Session session = sessionRepository.lockById(sessionId)
                .orElseGet(() -> Session.builder()
                            .id(sessionId)
                            .userId(userId)
                            .status("In progress")
                            .roleTitle(roleTitle != null ? roleTitle : "Software Engineer")
                            .interviewType(interviewType != null ? interviewType : "Technical")
                            .startedAt(LocalDateTime.now())
                            .build());

        if (!java.util.Objects.equals(userId, session.getUserId())) {
            throw new org.springframework.web.server.ResponseStatusException(
                    org.springframework.http.HttpStatus.FORBIDDEN, "This session belongs to another user");
        }
        if (session.getApplicationProfile() != null) {
            throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.CONFLICT,
                    "Application profile documents are fixed; prepare a new profile to change CV/JD");
        }
        if (roleTitle != null && !roleTitle.isBlank()) {
            session.setRoleTitle(roleTitle);
        }
        if (interviewType != null && !interviewType.isBlank()) {
            session.setInterviewType(interviewType);
        }
        if (resumeId != null && session.getResume() == null) {
            Resume requestedResume = resumeRepository.findById(resumeId)
                    .orElseThrow(() -> new ResourceNotFoundException("Resume not found"));
            if (!java.util.Objects.equals(userId, requestedResume.getUserId())) {
                throw new org.springframework.web.server.ResponseStatusException(
                        org.springframework.http.HttpStatus.FORBIDDEN, "This resume belongs to another user");
            }
            session.setResume(requestedResume);
        }
        if (jdId != null && session.getJobDescription() == null) {
            JobDescription requestedJd = jobDescriptionRepository.findById(jdId)
                    .orElseThrow(() -> new ResourceNotFoundException("Job description not found"));
            if (!java.util.Objects.equals(userId, requestedJd.getUserId())) {
                throw new org.springframework.web.server.ResponseStatusException(
                        org.springframework.http.HttpStatus.FORBIDDEN, "This job description belongs to another user");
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

        // Process CV once both documents have been validated.
        String cvFileName = session.getResume() != null ? session.getResume().getFileName() : "cv_text.txt";
        String cvFileUrl = null;
        if (cvFile != null) {
            cvFileName = cvFile.getOriginalFilename() != null ? cvFile.getOriginalFilename() : "uploaded_cv.pdf";
            try {
                String s3Key = "resumes/" + (userId != null ? userId : "guest") + "/" + System.currentTimeMillis() + "_" + cvFileName;
                cvFileUrl = s3StorageService.uploadFile(s3Key, cvFile.getBytes(), cvFile.getContentType());
            } catch (Exception e) {
                log.warn("[DocumentUpload] S3 upload for CV skipped or failed: {}", e.getMessage());
                cvFileUrl = "/uploads/resumes/" + cvFileName;
            }
        }

        if (resume == null) {
            resume = Resume.builder()
                    .id(UUID.randomUUID())
                    .userId(userId)
                    .fileName(cvFileName)
                    .fileUrl(cvFileUrl)
                    .rawText(resolvedCvText)
                    .createdAt(LocalDateTime.now())
                    .build();
        } else if (hasNewCv) {
            resume.setFileName(cvFileName);
            if (cvFileUrl != null) {
                resume.setFileUrl(cvFileUrl);
            }
            resume.setRawText(resolvedCvText);
        }
        resume = resumeRepository.save(resume);
        session.setResume(resume);

        // Process JD
        String jdFileName = session.getJobDescription() != null ? session.getJobDescription().getTitle() : "jd_text.txt";
        String jdFileUrl = null;
        if (jdFile != null) {
            jdFileName = jdFile.getOriginalFilename() != null ? jdFile.getOriginalFilename() : "uploaded_jd.pdf";
            try {
                String s3Key = "jds/" + (userId != null ? userId : "guest") + "/" + System.currentTimeMillis() + "_" + jdFileName;
                jdFileUrl = s3StorageService.uploadFile(s3Key, jdFile.getBytes(), jdFile.getContentType());
            } catch (Exception e) {
                log.warn("[DocumentUpload] S3 upload for JD skipped or failed: {}", e.getMessage());
                jdFileUrl = "/uploads/jds/" + jdFileName;
            }
        }

        if (jd == null) {
            jd = JobDescription.builder()
                    .id(UUID.randomUUID())
                    .userId(userId)
                    .title(roleTitle != null && !roleTitle.isBlank() ? roleTitle : jdFileName)
                    .fileUrl(jdFileUrl)
                    .rawText(resolvedJdText)
                    .createdAt(LocalDateTime.now())
                    .build();
        } else if (hasNewJd) {
            if (roleTitle != null && !roleTitle.isBlank()) {
                jd.setTitle(roleTitle);
            }
            if (jdFileUrl != null) {
                jd.setFileUrl(jdFileUrl);
            }
            jd.setRawText(resolvedJdText);
        }
        jd = jobDescriptionRepository.save(jd);
        session.setJobDescription(jd);
        if (hasNewCv || hasNewJd) {
            session.setSkillGapJson(null);
            session.setGapReportJson(null);
        }

        sessionRepository.save(session);

        log.info("[DocumentUpload] Success for sessionId={}: CV len={}, JD len={}",
                sessionId, resolvedCvText.length(), resolvedJdText.length());

        return ResponseEntity.ok(Map.of(
                "sessionId", sessionId,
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

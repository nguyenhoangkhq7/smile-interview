package fit.iuh.modules.session;

import fit.iuh.common.service.S3StorageService;
import fit.iuh.exception.DocumentValidationException;
import fit.iuh.exception.GlobalExceptionHandler;
import fit.iuh.modules.application.ApplicationProfileRepository;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.session.controller.DocumentUploadController;
import fit.iuh.modules.session.controller.DocumentValidationController;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.service.DocumentClassificationClient;
import fit.iuh.modules.session.service.DocumentClassificationClient.Classification;
import fit.iuh.modules.session.service.DocumentContentValidator;
import fit.iuh.modules.session.service.DocumentContentValidator.Kind;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.font.PDType1Font;
import org.apache.pdfbox.pdmodel.font.Standard14Fonts;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class DocumentValidationTest {
    private final DocumentClassificationClient classifier = mock(DocumentClassificationClient.class);
    private final DocumentContentValidator validator = new DocumentContentValidator(classifier);
    private static final String CV = "Jane Doe\nExperience\nBuilt payment APIs in Java\nSkills: Java and Postgres";
    private static final String JD = "Backend Engineer\nResponsibilities: Develop payment APIs\nRequirements: Java and Postgres";

    @Test
    void validatesPdfContentInsteadOfFileName() throws Exception {
        when(classifier.classify(contains("Jane Doe"))).thenReturn(Optional.of(Classification.CV));
        when(classifier.classify(contains("Backend Engineer"))).thenReturn(Optional.of(Classification.JD));
        assertTrue(validator.extractAndValidate(pdf("applicant.pdf", CV), Kind.CV).contains("Jane Doe"));
        assertTrue(validator.extractAndValidate(pdf("applicant.pdf", JD), Kind.JD).contains("Backend Engineer"));
        assertEquals("WRONG_DOCUMENT_TYPE", assertThrows(DocumentValidationException.class,
                () -> validator.extractAndValidate(pdf("cv.pdf", JD), Kind.CV)).getErrorCode());
        assertEquals("WRONG_DOCUMENT_TYPE", assertThrows(DocumentValidationException.class,
                () -> validator.extractAndValidate(pdf("jd.pdf", CV), Kind.JD)).getErrorCode());
    }

    @Test
    void rejectsUnrelatedAndUncertainDocuments() {
        String invoice = "Hóa đơn số 157\nDanh sách mặt hàng và tổng tiền";
        String ambiguous = "Java và cơ sở dữ liệu quan hệ";
        when(classifier.classify(invoice)).thenReturn(Optional.of(Classification.OTHER));
        when(classifier.classify(ambiguous)).thenReturn(Optional.of(Classification.UNCERTAIN));
        assertEquals("UNRECOGNIZED_DOCUMENT_TYPE", assertThrows(DocumentValidationException.class,
                () -> validator.validateText(invoice, Kind.CV)).getErrorCode());
        assertEquals("UNRECOGNIZED_DOCUMENT_TYPE", assertThrows(DocumentValidationException.class,
                () -> validator.validateText(ambiguous, Kind.JD)).getErrorCode());
    }

    @Test
    void usesModelClassificationForVietnameseFresherJobDescription() throws Exception {
        String jd = """
                Job description
                Vị trí: Java Backend Developer — Fresher
                Địa điểm: TP. Hồ Chí Minh
                Hình thức: Toàn thời gian
                Kinh nghiệm: Chấp nhận sinh viên năm cuối hoặc ứng viên mới tốt nghiệp; có thể chứng minh kỹ năng bằng đồ án, dự án cá nhân hoặc bài thực hành.

                Công việc tập trung vào phát triển backend cho nền tảng quản lý đơn hàng:
                - Xây dựng chức năng bằng Java/Spring Boot và cung cấp RESTful API.
                - Làm việc với cơ sở dữ liệu quan hệ, tích hợp bộ nhớ đệm và xử lý thông điệp bất đồng bộ.
                - Viết kiểm thử tự động, sửa lỗi và tham gia đánh giá mã nguồn.
                - Đóng gói ứng dụng bằng Docker, tham gia quy trình build, kiểm thử và triển khai lên cloud.
                """.strip();

        when(classifier.classify(jd)).thenReturn(Optional.of(Classification.JD));
        assertEquals(jd, validator.validateText(jd, Kind.JD));
        var file = new MockMultipartFile("file", "java-backend.txt", "text/plain", jd.getBytes(StandardCharsets.UTF_8));
        var mvc = MockMvcBuilders.standaloneSetup(new DocumentValidationController(validator))
                .setControllerAdvice(new GlobalExceptionHandler()).build();
        mvc.perform(multipart("/api/v1/documents/validate").file(file).param("kind", "JD"))
                .andExpect(status().isNoContent());
        mvc.perform(multipart("/api/v1/documents/validate").file(file).param("kind", "CV"))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.errorCode").value("WRONG_DOCUMENT_TYPE"));
    }

    @Test
    void preflightReturnsAFieldSpecificErrorForUnreadablePdf() throws Exception {
        var mvc = MockMvcBuilders.standaloneSetup(new DocumentValidationController(validator))
                .setControllerAdvice(new GlobalExceptionHandler()).build();
        mvc.perform(multipart("/api/v1/documents/validate").file(pdf("file.pdf", "")).param("kind", "JD"))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.field").value("jd"))
                .andExpect(jsonPath("$.errorCode").value("UNREADABLE_DOCUMENT"));
        verifyNoInteractions(classifier);
        when(classifier.classify(contains("Jane Doe"))).thenReturn(Optional.of(Classification.CV));
        mvc.perform(multipart("/api/v1/documents/validate").file(pdf("file.pdf", CV)).param("kind", "CV"))
                .andExpect(status().isNoContent());
        var broken = new MockMultipartFile("file", "file.pdf", "application/pdf", new byte[]{1, 2, 3});
        assertEquals("UNREADABLE_DOCUMENT", assertThrows(DocumentValidationException.class,
                () -> validator.extractAndValidate(broken, Kind.JD)).getErrorCode());
    }

    @Test
    void reportsClassifierOutageAsRetryable() throws Exception {
        when(classifier.classify(contains("Backend Engineer"))).thenReturn(Optional.empty());
        var mvc = MockMvcBuilders.standaloneSetup(new DocumentValidationController(validator))
                .setControllerAdvice(new GlobalExceptionHandler()).build();
        mvc.perform(multipart("/api/v1/documents/validate").file(pdf("jd.pdf", JD)).param("kind", "JD"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.field").value("jd"))
                .andExpect(jsonPath("$.errorCode").value("DOCUMENT_CLASSIFICATION_UNAVAILABLE"));
    }

    @Test
    void invalidSecondDocumentDoesNotStoreTheFirstOrCreateAProfile() throws Exception {
        var profiles = mock(ApplicationProfileRepository.class);
        var resumes = mock(ResumeRepository.class);
        var jobs = mock(JobDescriptionRepository.class);
        var storage = mock(S3StorageService.class);
        var controller = new DocumentUploadController(profiles, resumes, jobs, storage, validator);
        var user = User.builder().id(UUID.randomUUID()).build();
        when(classifier.classify(contains("Jane Doe"))).thenReturn(Optional.of(Classification.CV));
        var exception = assertThrows(DocumentValidationException.class, () -> controller.createDraft(
                pdf("cv.pdf", CV), pdf("jd.pdf", CV),
                null, JD, null, null, "Backend Engineer", user));

        assertEquals("jd", exception.getField());
        verifyNoInteractions(profiles, resumes, jobs, storage);
    }

    @Test
    void preservesDistinctPortfolioUriAnnotationsInReadableCv() throws Exception {
        when(classifier.classify(contains("Jane Doe"))).thenReturn(Optional.of(Classification.CV));
        var file = pdf("cv.pdf", CV, "https://github.com/example", "https://github.com/example", "mailto:someone@example.org");
        String text = validator.extractAndValidate(file, Kind.CV);
        assertTrue(text.endsWith("https://github.com/example"));
        assertEquals(text.indexOf("https://github.com/example"), text.lastIndexOf("https://github.com/example"));
        assertFalse(text.contains("mailto:"));
    }

    private MockMultipartFile pdf(String name, String text, String... urls) throws IOException {
        try (PDDocument document = new PDDocument(); ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
            PDPage page = new PDPage();
            document.addPage(page);
            for (String url : urls) {
                var link = new org.apache.pdfbox.pdmodel.interactive.annotation.PDAnnotationLink();
                var action = new org.apache.pdfbox.pdmodel.interactive.action.PDActionURI();
                action.setURI(url);
                link.setAction(action);
                page.getAnnotations().add(link);
            }
            if (!text.isBlank()) {
                try (PDPageContentStream content = new PDPageContentStream(document, page)) {
                    content.beginText();
                    content.setFont(new PDType1Font(Standard14Fonts.FontName.HELVETICA), 12);
                    content.setLeading(14);
                    content.newLineAtOffset(50, 700);
                    for (String line : text.split("\n")) {
                        content.showText(line);
                        content.newLine();
                    }
                    content.endText();
                }
            }
            document.save(bytes);
            return new MockMultipartFile("file", name, "application/pdf", bytes.toByteArray());
        }
    }
}

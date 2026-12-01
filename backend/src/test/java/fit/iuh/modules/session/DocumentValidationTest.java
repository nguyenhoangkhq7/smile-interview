package fit.iuh.modules.session;

import fit.iuh.common.service.S3StorageService;
import fit.iuh.exception.DocumentValidationException;
import fit.iuh.exception.GlobalExceptionHandler;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.session.controller.DocumentUploadController;
import fit.iuh.modules.session.controller.DocumentValidationController;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.repository.SessionAnalysisRepository;
import fit.iuh.modules.session.repository.SessionRepository;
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
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class DocumentValidationTest {
    private final DocumentContentValidator validator = new DocumentContentValidator();
    private static final String CV = "Jane Doe\nExperience\nBuilt payment APIs in Java\nSkills: Java and Postgres";
    private static final String JD = "Backend Engineer\nResponsibilities: Develop payment APIs\nRequirements: Java and Postgres";

    @Test
    void validatesPdfContentInsteadOfFileName() throws Exception {
        assertTrue(validator.extractAndValidate(pdf("applicant.pdf", CV), Kind.CV).contains("Jane Doe"));
        assertTrue(validator.extractAndValidate(pdf("applicant.pdf", JD), Kind.JD).contains("Backend Engineer"));
        assertEquals("WRONG_DOCUMENT_TYPE", assertThrows(DocumentValidationException.class,
                () -> validator.extractAndValidate(pdf("cv.pdf", JD), Kind.CV)).getErrorCode());
        assertEquals("WRONG_DOCUMENT_TYPE", assertThrows(DocumentValidationException.class,
                () -> validator.extractAndValidate(pdf("jd.pdf", CV), Kind.JD)).getErrorCode());
    }

    @Test
    void recognizesVietnameseAndRejectsUnrelatedDocuments() {
        String cv = "Nguyễn Văn An\nHọc vấn: Đại học\nDự án: Dịch vụ thanh toán\nKỹ năng: Java và Docker";
        String jd = "Kỹ sư Backend\nTrách nhiệm: Xây dựng dịch vụ thanh toán\nYêu cầu: Thành thạo Java";
        assertEquals(cv, validator.validateText(cv, Kind.CV));
        assertEquals(jd, validator.validateText(jd, Kind.JD));
        assertEquals("UNRECOGNIZED_DOCUMENT_TYPE", assertThrows(DocumentValidationException.class,
                () -> validator.validateText("Hóa đơn số 157\nDanh sách mặt hàng và tổng tiền", Kind.CV)).getErrorCode());
    }

    @Test
    void preflightReturnsAFieldSpecificErrorForUnreadablePdf() throws Exception {
        var mvc = MockMvcBuilders.standaloneSetup(new DocumentValidationController(validator))
                .setControllerAdvice(new GlobalExceptionHandler()).build();
        mvc.perform(multipart("/api/v1/documents/validate").file(pdf("file.pdf", "")).param("kind", "JD"))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.field").value("jd"))
                .andExpect(jsonPath("$.errorCode").value("UNREADABLE_DOCUMENT"));
        mvc.perform(multipart("/api/v1/documents/validate").file(pdf("file.pdf", CV)).param("kind", "CV"))
                .andExpect(status().isNoContent());
        var broken = new MockMultipartFile("file", "file.pdf", "application/pdf", new byte[]{1, 2, 3});
        assertEquals("UNREADABLE_DOCUMENT", assertThrows(DocumentValidationException.class,
                () -> validator.extractAndValidate(broken, Kind.JD)).getErrorCode());
    }

    @Test
    void invalidSecondDocumentDoesNotStoreTheFirstOrCreateASession() throws Exception {
        var sessions = mock(SessionRepository.class);
        var analyses = mock(SessionAnalysisRepository.class);
        var resumes = mock(ResumeRepository.class);
        var jobs = mock(JobDescriptionRepository.class);
        var storage = mock(S3StorageService.class);
        var controller = new DocumentUploadController(sessions, analyses, resumes, jobs, storage, validator);
        var user = User.builder().id(UUID.randomUUID()).build();
        UUID sessionId = UUID.randomUUID();
        var exception = assertThrows(DocumentValidationException.class, () -> controller.uploadDocuments(
                sessionId, pdf("cv.pdf", CV), pdf("jd.pdf", CV),
                null, JD, null, null, "Backend Engineer", null, user));

        assertEquals("jd", exception.getField());
        verify(sessions).lockById(sessionId);
        verifyNoMoreInteractions(sessions);
        verifyNoInteractions(analyses, resumes, jobs, storage);
    }

    private MockMultipartFile pdf(String name, String text) throws IOException {
        try (PDDocument document = new PDDocument(); ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
            PDPage page = new PDPage();
            document.addPage(page);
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

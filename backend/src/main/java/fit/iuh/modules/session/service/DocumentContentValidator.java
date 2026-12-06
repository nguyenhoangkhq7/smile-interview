package fit.iuh.modules.session.service;

import fit.iuh.exception.DocumentValidationException;
import fit.iuh.modules.session.service.DocumentClassificationClient.Classification;
import lombok.RequiredArgsConstructor;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.apache.pdfbox.pdmodel.interactive.annotation.PDAnnotationLink;
import org.apache.pdfbox.pdmodel.interactive.action.PDActionURI;
import java.net.URI;
import java.util.LinkedHashSet;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.Objects;

@Service
@RequiredArgsConstructor
public class DocumentContentValidator {
    public enum Kind { CV, JD }

    private final DocumentClassificationClient classifier;

    public String extractAndValidate(MultipartFile file, Kind kind) {
        if (file == null || file.isEmpty()) throw unreadable(kind, "Tệp %s đang rỗng. Vui lòng chọn tệp khác.");
        String name = Objects.toString(file.getOriginalFilename(), "").toLowerCase(Locale.ROOT);
        try {
            if (name.endsWith(".pdf") || "application/pdf".equals(file.getContentType())) {
                try (PDDocument pdf = Loader.loadPDF(file.getBytes())) {
                    String text = validateText(new PDFTextStripper().getText(pdf), kind);
                    return kind == Kind.CV ? withPortfolioLinks(pdf, text) : text;
                }
            }
            if (name.endsWith(".txt") || "text/plain".equals(file.getContentType())) {
                return validateText(StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(file.getBytes())).toString(), kind);
            }
        } catch (IOException cause) {
            throw unreadable(kind, "Tệp %s bị hỏng, bị khóa hoặc không thể đọc. Vui lòng chọn tệp khác.");
        }
        throw invalid(kind, "UNSUPPORTED_DOCUMENT_FORMAT", "Vui lòng chọn tệp %s định dạng PDF hoặc TXT.".formatted(kind));
    }

    private static String withPortfolioLinks(PDDocument pdf, String text) throws IOException {
        var links = new LinkedHashSet<String>();
        for (var page : pdf.getPages()) {
            for (var annotation : page.getAnnotations()) {
                if (!(annotation instanceof PDAnnotationLink link) || !(link.getAction() instanceof PDActionURI action)) continue;
                String value = action.getURI();
                if (value == null || value.length() > 2048 || text.contains(value)) continue;
                try {
                    URI uri = URI.create(value);
                    if (uri.getHost() != null && uri.getUserInfo() == null
                            && ("https".equalsIgnoreCase(uri.getScheme()) || "http".equalsIgnoreCase(uri.getScheme()))) {
                        links.add(value);
                    }
                } catch (IllegalArgumentException ignored) {
                    // A malformed annotation does not invalidate the resume's readable text.
                }
                if (links.size() == 32) break;
            }
            if (links.size() == 32) break;
        }
        return links.isEmpty() ? text : text + "\n" + String.join("\n", links);
    }

    public String validateText(String value, Kind kind) {
        if (value == null) {
            throw invalid(kind, "MISSING_DOCUMENT", "Vui lòng chọn tệp hoặc nhập nội dung %s.".formatted(kind));
        }
        String text = Objects.toString(value, "").strip();
        if (text.codePoints().filter(Character::isLetter).limit(12).count() < 12) {
            throw unreadable(kind, "Không đọc được nội dung %s. Vui lòng dùng tệp có văn bản chọn được và đủ nội dung.");
        }
        Classification detected = classifier.classify(text).orElseThrow(() -> new DocumentValidationException(
                kind.name().toLowerCase(Locale.ROOT), "DOCUMENT_CLASSIFICATION_UNAVAILABLE",
                "Dịch vụ nhận diện tài liệu đang tạm gián đoạn. Vui lòng thử lại.", HttpStatus.SERVICE_UNAVAILABLE));
        if (detected.name().equals(kind.name())) return text;
        if (detected == Classification.CV || detected == Classification.JD) {
            throw invalid(kind, "WRONG_DOCUMENT_TYPE",
                    "Nội dung này có vẻ là %s. Vui lòng cung cấp %s ở mục này.".formatted(detected, kind));
        }
        String guidance = kind == Kind.CV ? "kinh nghiệm, học vấn, kỹ năng hoặc dự án"
                : "vị trí tuyển dụng, nhiệm vụ và yêu cầu công việc";
        throw invalid(kind, "UNRECOGNIZED_DOCUMENT_TYPE",
                "Không nhận diện được nội dung %s. Vui lòng cung cấp tài liệu có %s.".formatted(kind, guidance));
    }

    private static DocumentValidationException invalid(Kind kind, String code, String message) {
        return new DocumentValidationException(kind.name().toLowerCase(Locale.ROOT), code, message);
    }

    private static DocumentValidationException unreadable(Kind kind, String template) {
        return invalid(kind, "UNREADABLE_DOCUMENT", template.formatted(kind));
    }
}

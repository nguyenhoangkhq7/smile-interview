package fit.iuh.modules.session.service;

import fit.iuh.exception.DocumentValidationException;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.Locale;
import java.util.Objects;
import java.util.regex.Pattern;

@Service
public class DocumentContentValidator {
    public enum Kind { CV, JD }

    private static final Pattern MARKS = Pattern.compile("\\p{M}+");
    private static final Pattern CV_TITLE = Pattern.compile("(?m)^(?:curriculum vitae|re\\s?sume|cv|ho so (ung vien|xin viec)|ly lich nghe nghiep)(?:$| *[:|–-])");
    private static final Pattern JD_TITLE = pattern("job description|job posting|vacancy announcement|mo ta cong viec|thong bao tuyen dung|thong tin tuyen dung|vi tri tuyen dung");
    private static final Pattern CV_EXPERIENCE = Pattern.compile("(?m)^(?:experience|kinh nghiem)(?:$| *[:|–-])|"
            + "\\b(?:work (experience|history)|professional experience|employment history|kinh nghiem (lam viec|nghe nghiep)|cong viec da lam)\\b");
    private static final Pattern CV_EDUCATION = pattern("education|academic background|hoc van|trinh do hoc van|qua trinh dao tao|chuyen nganh");
    private static final Pattern CV_PORTFOLIO = Pattern.compile("(?m)^(?:projects|du an)(?:$| *[:|–-])|"
            + "\\b(?:personal projects|selected projects|portfolio|github\\.com|du an ca nhan|du an da thuc hien|achievements|thanh tich|career objective|muc tieu nghe nghiep)\\b");
    private static final Pattern CV_DETAILS = pattern("technical skills|skills|ky nang|certifications?|chung chi|linkedin\\.com|[a-z0-9._%+-]+@[a-z0-9.-]+\\.[a-z]{2,}");
    private static final Pattern JD_DUTIES = pattern("responsibilit(ies|y)|you('ll| will) (do|work|design|build|develop|maintain|lead|manage)|duties|nhiem vu|trach nhiem|cong viec ban se lam");
    private static final Pattern JD_REQUIREMENTS = pattern("requirements?|qualifications?|what you('ll| will) need|must.have|at least \\d+ years?|you (have|bring)|yeu cau( ung vien| cong viec)?|tieu chi ung tuyen|toi thieu \\d+ nam");
    private static final Pattern JD_OFFER = pattern("benefits|what we offer|compensation|salary|quyen loi|phuc loi|muc luong|luong thuong");
    private static final Pattern JD_RECRUITING = pattern("we (are hiring|are looking for|seek)|join our team|apply (now|for this role)|tuyen dung|can tuyen|dang tuyen|tuyen gap|ung tuyen ngay|hinh thuc lam viec|dia diem lam viec");
    private static final Pattern OTHER_TITLE = Pattern.compile("(?m)^(?:invoice|receipt|tax invoice|hoa don|bien lai|hop dong|contract|thesis|luan van|bang diem|academic transcript|menu)(?:$| *[:#]| +(?:no|number|so)\\b)");

    public String extractAndValidate(MultipartFile file, Kind kind) {
        if (file == null || file.isEmpty()) throw unreadable(kind, "Tệp %s đang rỗng. Vui lòng chọn tệp khác.");
        String name = Objects.toString(file.getOriginalFilename(), "").toLowerCase(Locale.ROOT);
        try {
            if (name.endsWith(".pdf") || "application/pdf".equals(file.getContentType())) {
                try (PDDocument pdf = Loader.loadPDF(file.getBytes())) {
                    return validateText(new PDFTextStripper().getText(pdf), kind);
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

    public String validateText(String value, Kind kind) {
        String text = Objects.toString(value, "").strip();
        if (text.codePoints().filter(Character::isLetter).limit(12).count() < 12) {
            throw unreadable(kind, "Không đọc được nội dung %s. Vui lòng dùng tệp có văn bản chọn được và đủ nội dung.");
        }
        Kind detected = detect(normalize(text));
        if (detected == kind) return text;
        if (detected != null) {
            throw invalid(kind, "WRONG_DOCUMENT_TYPE",
                    "Nội dung này có vẻ là %s. Vui lòng cung cấp %s ở mục này.".formatted(detected, kind));
        }
        String guidance = kind == Kind.CV ? "kinh nghiệm, học vấn, kỹ năng hoặc dự án"
                : "vị trí tuyển dụng, nhiệm vụ và yêu cầu công việc";
        throw invalid(kind, "UNRECOGNIZED_DOCUMENT_TYPE",
                "Không nhận diện được nội dung %s. Vui lòng cung cấp tài liệu có %s.".formatted(kind, guidance));
    }

    private Kind detect(String text) {
        String firstLines = String.join("\n", text.lines().map(String::strip).filter(line -> !line.isEmpty()).limit(4).toList());
        if (OTHER_TITLE.matcher(firstLines).find() && !CV_TITLE.matcher(firstLines).find() && !JD_TITLE.matcher(firstLines).find()) return null;
        int cv = score(text, CV_EXPERIENCE, CV_EDUCATION, CV_PORTFOLIO, CV_DETAILS);
        int jd = score(text, JD_DUTIES, JD_REQUIREMENTS, JD_OFFER, JD_RECRUITING);
        if (cv > 0 && CV_TITLE.matcher(firstLines).find()) cv += 3;
        if (jd > 0 && JD_TITLE.matcher(firstLines).find()) jd += 3;
        if (jd >= 2 && jd > cv) return Kind.JD;
        if (cv >= 2 && cv > jd) return Kind.CV;
        return null;
    }

    private static int score(String text, Pattern... signals) {
        int matches = 0;
        for (Pattern signal : signals) {
            if (signal.matcher(text).find()) matches++;
        }
        return matches;
    }

    private static String normalize(String text) {
        return MARKS.matcher(Normalizer.normalize(text.toLowerCase(Locale.ROOT), Normalizer.Form.NFD))
                .replaceAll("").replace('đ', 'd').replaceAll("[\\t\\p{Zs}]+", " ");
    }

    private static Pattern pattern(String alternatives) {
        return Pattern.compile("\\b(?:" + alternatives + ")\\b");
    }

    private static DocumentValidationException invalid(Kind kind, String code, String message) {
        return new DocumentValidationException(kind.name().toLowerCase(Locale.ROOT), code, message);
    }

    private static DocumentValidationException unreadable(Kind kind, String template) {
        return invalid(kind, "UNREADABLE_DOCUMENT", template.formatted(kind));
    }
}

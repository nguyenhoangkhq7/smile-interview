package fit.iuh.modules.admin.interviews.service;

import fit.iuh.common.SimpleXlsxWriter;
import fit.iuh.common.SimpleXlsxWriter.CellSpec;
import fit.iuh.common.SimpleXlsxWriter.ColumnSpec;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle;
import fit.iuh.modules.admin.interviews.model.InterviewAuditBundle.*;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;

import java.io.IOException;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import static fit.iuh.common.SimpleXlsxWriter.*;

/**
 * Exports a human-friendly Vietnamese Excel workbook (.xlsx) or ZIP package (workbook + full CV/JD texts)
 * designed for HR and domain reviewers to audit CV-JD analysis and adaptive interviews smoothly.
 */
final class HrAuditWorkbookExporter {
    private static final String SHEET_GUIDE = "Hướng dẫn & Tiến độ";
    private static final String SHEET_OVERVIEW = "Tổng quan hồ sơ & phiên";
    private static final String SHEET_CV_JD = "Kiểm định CV-JD";
    private static final String SHEET_ELIGIBILITY = "Điều kiện ứng tuyển";
    private static final String SHEET_TURNS = "Kiểm định Phỏng vấn";

    private static final DateTimeFormatter VN_DATE_TIME = DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm")
            .withZone(InterviewAuditRequest.TIME_ZONE);

    static final List<String> OPT_OVERALL = List.of("Rất sát thực tế", "Khá sát", "Lệch nhẹ", "Đánh giá sai lệch rõ", "Chưa đủ dữ liệu");
    static final List<String> OPT_EXTRACTION = List.of("Đúng", "Thiếu ý", "Bịa trích dẫn");
    static final List<String> OPT_ALIGNMENT = List.of("Hợp lý", "Chấm quá cao", "Chấm quá thấp", "Ghép sai kỹ năng");
    static final List<String> OPT_ELIGIBILITY = List.of("Đồng ý", "Không đồng ý", "Cần xem lại");
    static final List<String> OPT_QUESTION_SCORE = List.of("5 - Rất tốt", "4 - Tốt", "3 - Trung bình", "2 - Kém", "1 - Rất kém");
    static final List<String> OPT_ADAPTIVE_STEP = List.of("Hợp lý", "Nên hỏi dễ hơn", "Nên hỏi sâu hơn", "Nên chuyển kỹ năng", "Không áp dụng");
    static final List<String> OPT_JUDGE_FAIRNESS = List.of("Đồng ý", "Chấm quá gắt", "Chấm quá dễ", "Bịa căn cứ");
    static final List<String> OPT_ISSUE_TAG = List.of("Không có lỗi", "Hỏi lệch JD/CV", "Lặp câu hỏi", "Lộ đáp án", "Chấm sai kỹ thuật", "Câu hỏi mơ hồ");

    private HrAuditWorkbookExporter() {}

    static void write(InterviewAuditBundle bundle, OutputStream out) throws IOException {
        var xlsx = buildWorkbook(bundle, null);
        if (bundle.request().includeDocuments()) {
            writeZipPackage(bundle, xlsx, out);
        } else {
            xlsx.writeTo(out);
        }
    }

    static byte[] documents(InterviewAuditBundle bundle) throws IOException {
        var buffer = new java.io.ByteArrayOutputStream();
        try (var zip = new ZipOutputStream(buffer, StandardCharsets.UTF_8)) {
            writeDocuments(bundle, zip);
        }
        return buffer.toByteArray();
    }

    private static void writeZipPackage(InterviewAuditBundle bundle, SimpleXlsxWriter xlsx, OutputStream out) throws IOException {
        String date = java.time.LocalDate.now(InterviewAuditRequest.TIME_ZONE)
                .format(DateTimeFormatter.BASIC_ISO_DATE);
        try (var zip = new ZipOutputStream(out, StandardCharsets.UTF_8)) {
            zip.putNextEntry(new ZipEntry("hr-audit-" + date + ".xlsx"));
            zip.write(xlsx.toBytes());
            zip.closeEntry();

            writeDocuments(bundle, zip);
        }
    }

    private static void writeDocuments(InterviewAuditBundle bundle, ZipOutputStream zip) throws IOException {
        for (var profile : bundle.profiles()) {
            if (profile.cvText() != null && !profile.cvText().isBlank()) {
                writeTextEntry(zip, profile.cvDocRef(), profile.cvText());
            }
            if (profile.jdText() != null && !profile.jdText().isBlank()) {
                writeTextEntry(zip, profile.jdDocRef(), profile.jdText());
            }
        }
    }

    private static void writeTextEntry(ZipOutputStream zip, String name, String content) throws IOException {
        zip.putNextEntry(new ZipEntry(name));
        zip.write(content.getBytes(StandardCharsets.UTF_8));
        zip.closeEntry();
    }

    static SimpleXlsxWriter buildWorkbook(InterviewAuditBundle bundle, UUID batchId) {
        var wb = new SimpleXlsxWriter();
        int overviewDataRows = countOverviewRows(bundle);
        if (batchId == null) writeGuideSheet(wb, bundle, overviewDataRows);
        else reviewGuide(wb, bundle, batchId, overviewDataRows);
        writeOverviewSheet(wb, bundle);
        writeCvJdSheet(wb, bundle);
        writeEligibilitySheet(wb, bundle);
        writeInterviewTurnsSheet(wb, bundle);
        if (batchId != null) {
            wb.sheet(1).layout("FF0D9488", List.of(0,1,3,13,16,17,11,12,6,9,5,7,8,10,4,2,14,15,18,19),
                    4, 1, List.of("Đánh giá chung *","Nhận xét (tùy chọn)"));
            wb.sheet(2).layout("FF2563EB", List.of(0,3,6,13,14,15,5,8,7,9,10,11,12,4,1,2,16,17),
                    3, 2, List.of("Trích xuất CV–JD *","Đối sánh kỹ năng *","Ghi chú (tùy chọn)"));
            wb.sheet(3).layout("FF2563EB", List.of(0,2,6,8,9,4,5,7,3,1,10,11),
                    3, 1, List.of("Đồng ý với AI? *","Ghi chú (tùy chọn)"));
            wb.sheet(4).layout("FF7C3AED", List.of(0,2,8,11,12,13,14,15,6,7,9,3,5,4,10,1,16,17,18),
                    3, 4, List.of("Chất lượng câu hỏi *","Bước tiếp theo *","AI chấm công bằng? *",
                    "Lỗi chính *","Ghi chú (tùy chọn)"));
        }
        return wb;
    }

    private static int countOverviewRows(InterviewAuditBundle bundle) {
        var covered = new HashSet<UUID>();
        for (var s : bundle.sessions()) {
            if (s.profileId() != null) covered.add(s.profileId());
        }
        int extraProfiles = 0;
        for (var p : bundle.profiles()) {
            if (!covered.contains(p.profileId())) extraProfiles++;
        }
        return bundle.sessions().size() + extraProfiles;
    }

    private static void reviewGuide(SimpleXlsxWriter wb, InterviewAuditBundle data, UUID batch, int overview) {
        var sheet = wb.addSheet(SHEET_GUIDE).autoFilter(false);
        sheet.columns(List.of(ColumnSpec.visible(30), ColumnSpec.visible(40), ColumnSpec.visible(18), ColumnSpec.visible(60)));
        sheet.addRow(List.of(CellSpec.str("SMILE INTERVIEW", STYLE_HEADER), CellSpec.str("Phiếu kiểm định AI", STYLE_HEADER),
                CellSpec.str("Biểu mẫu", STYLE_HEADER), CellSpec.str("Hướng dẫn dành cho chuyên gia", STYLE_HEADER)), 34.0);
        addGuideRow(sheet, "Mã đợt", batch.toString(), "HR-v1", "Giữ nguyên mã đợt, tên trang và thứ tự các dòng.");
        addGuideSection(sheet, "01   Cách chấm");
        addGuideRow(sheet, "Bước 1", "Đọc dữ liệu và căn cứ của AI", "Xanh đậm", "Đọc các cột bên phải. Kéo rộng cột hoặc xem nội dung dài trên thanh công thức.");
        addGuideRow(sheet, "Bước 2", "Chọn các ô có dấu *", "Vàng nhạt", "Ô đã chọn chuyển xanh lá. Dùng Tab để chuyển ô, lọc ô trống để tìm dòng thiếu. Ghi chú tùy chọn.");
        addGuideRow(sheet, "Bước 3", "Lưu và nộp tệp .xlsx", "Không nộp ZIP", "Nộp qua liên kết đã nhận. Bạn có thể lưu và tải lại bản nháp trên trang nộp.");
        addGuideSection(sheet, "02   Theo dõi tiến độ");
        sheet.addRow(List.of(CellSpec.str("Nhấn tên để mở trang", STYLE_HEADER), CellSpec.str("Dòng đã chấm đủ", STYLE_HEADER),
                CellSpec.str("Tổng số dòng", STYLE_HEADER), CellSpec.str("Cách đánh giá", STYLE_HEADER)), 26.0);
        progress(sheet, SHEET_CV_JD, data.skills().size(), "DE", "Đọc trích dẫn JD, CV và mức kỹ năng. Đánh giá việc trích xuất và đối sánh.");
        progress(sheet, SHEET_ELIGIBILITY, data.eligibilities().size(), "D", "Đối chiếu yêu cầu với bằng chứng trong CV trước khi chọn kết luận.");
        progress(sheet, SHEET_TURNS, data.turns().size(), "DEFG", "Đọc câu hỏi, câu trả lời và lý do chấm. Chọn đủ 4 mục, kể cả khi không có lỗi.");
        progress(sheet, SHEET_OVERVIEW, overview, "E", "Chốt đánh giá chung sau khi xem xong các phần chi tiết.");
        sheet.addRow(List.of(CellSpec.str("Tổng tiến độ", STYLE_GUIDE_SECTION),
                CellSpec.formula("SUM(B9:B12)", STYLE_NUMBER),
                CellSpec.num(overview + data.skills().size() + data.eligibilities().size() + data.turns().size(), STYLE_NUMBER),
                CellSpec.formula("IF(B13=C13,\"Đã chấm đủ. Hãy lưu và nộp lại tệp.\",\"Còn \"&(C13-B13)&\" dòng cần hoàn tất.\")", STYLE_GUIDE_SECTION)), 30.0);
        addGuideSection(sheet, "03   Quy ước đánh giá");
        addGuideRow(sheet, "Chất lượng câu hỏi", "1–2 · Kém     3 · Trung bình", "4–5 · Tốt", "Cân nhắc mức độ rõ ràng, đúng chuyên môn và phù hợp vị trí.");
        addGuideRow(sheet, "AI chấm công bằng?", "Chấm quá gắt / Chấm quá dễ", "Bịa căn cứ", "Chọn Bịa căn cứ khi AI viện dẫn nội dung ứng viên không hề trả lời.");
        addGuideRow(sheet, "Mức kỹ năng", "1 · Làm quen    2 · Cơ bản", "3 · Độc lập", "4 · Thành thạo và tối ưu     5 · Chuyên sâu và dẫn dắt");
        sheet.protectInputs();
    }

    private static void progress(SimpleXlsxWriter.Sheet sheet, String name, int total, String cols, String tip) {
        var args = new StringJoiner(",");
        for (char col : cols.toCharArray()) args.add("'" + name + "'!" + col + "2:" + col + (total+1) + ",\"<>\"");
        var count = total == 0 ? CellSpec.str("Bỏ qua", STYLE_NORMAL)
                : CellSpec.formula("COUNTIFS(" + args + ")", STYLE_NUMBER);
        if (total > 0) sheet.jumpToSheet("A" + (sheet.rowCount()+1), name);
        sheet.addRow(List.of(CellSpec.str(name, STYLE_GUIDE_SECTION), count, CellSpec.num(total, STYLE_NUMBER),
                CellSpec.str(tip, STYLE_NORMAL)), 36.0);
    }

    private static void writeGuideSheet(SimpleXlsxWriter wb, InterviewAuditBundle bundle, int overviewDataRows) {
        var sheet = wb.addSheet(SHEET_GUIDE).freezeHeader(true).autoFilter(false);
        sheet.columns(List.of(ColumnSpec.visible(30), ColumnSpec.visible(22), ColumnSpec.visible(24), ColumnSpec.visible(58)));
        sheet.addRow(List.of(
                CellSpec.str("Hạng mục", STYLE_HEADER),
                CellSpec.str("Giá trị / Đã chấm", STYLE_HEADER),
                CellSpec.str("Tổng / Quy ước", STYLE_HEADER),
                CellSpec.str("Giải thích cho người kiểm định (HR / Chuyên gia)", STYLE_HEADER)), 26.0);

        addGuideSection(sheet, "1. Thông tin gói dữ liệu & Quy trình đọc");
        addGuideRow(sheet, "Thời điểm xuất", VN_DATE_TIME.format(bundle.generatedAt()),
                bundle.request().anonymize() ? "Đã ẩn danh PII" : "Chưa ẩn danh",
                "Phạm vi: " + translateScope(bundle.request().scope()) + ".");
        addGuideRow(sheet, "Quy mô gói dữ liệu",
                bundle.profiles().size() + " hồ sơ · " + bundle.sessions().size() + " phiên",
                bundle.skills().size() + " kỹ năng · " + bundle.turns().size() + " lượt",
                "Luồng đọc đề xuất: xem Sheet 2 (Tổng quan) trước → Sheet 3 (CV-JD) → Sheet 4 (Điều kiện) → Sheet 5 (Phỏng vấn).");
        addGuideRow(sheet, "Cách điền phiếu kiểm định", "Chọn ở cột tô VÀNG", "Có sẵn menu Dropdown",
                "Các cột cố định bên trái được ghim sẵn để không nhầm dòng khi cuộn ngang. Không sửa các cột kỹ thuật ẩn ở cuối bảng.");

        if (bundle.request().includeAuditColumns()) {
            addGuideSection(sheet, "2. Tiến độ chấm tự động (cập nhật ngay khi HR điền cột vàng)");
            int skillRows = bundle.skills().size();
            int eligRows = bundle.eligibilities().size();
            int turnRows = bundle.turns().size();

            addProgressRow(sheet, "Sheet 2 – Tổng quan phiên",
                    countaFormula(SHEET_OVERVIEW, "Q", overviewDataRows), overviewDataRows,
                    "Số hồ sơ/phiên HR đã chốt kết luận tổng thể (cột Q màu vàng).");
            addProgressRow(sheet, "Sheet 3 – Kiểm định CV-JD",
                    countaFormula(SHEET_CV_JD, "N", skillRows), skillRows,
                    "Số kỹ năng JD đã chấm độ chính xác trích xuất (cột N màu vàng).");
            addProgressRow(sheet, "  ↳ Phát hiện bịa trích dẫn CV-JD",
                    countifFormula(SHEET_CV_JD, "N", skillRows, "Bịa trích dẫn"), skillRows,
                    "Tự động đếm số kỹ năng bị gắn nhãn 'Bịa trích dẫn' ở Sheet 3.");
            addProgressRow(sheet, "Sheet 4 – Điều kiện ứng tuyển",
                    countaFormula(SHEET_ELIGIBILITY, "I", eligRows), eligRows,
                    "Số điều kiện học vấn / kinh nghiệm đã chấm (cột I màu vàng).");
            addProgressRow(sheet, "Sheet 5 – Kiểm định Phỏng vấn",
                    countaFormula(SHEET_TURNS, "N", turnRows), turnRows,
                    "Số lượt hỏi đáp đã chấm độ công bằng của AI (cột N màu vàng).");
            addProgressRow(sheet, "  ↳ Lượt chấm sai / Bịa căn cứ",
                    turnIssueFormula(turnRows), turnRows,
                    "Tự động đếm lượt bị gắn 'Bịa căn cứ' (cột N) hoặc 'Chấm sai kỹ thuật' (cột O) ở Sheet 5.");
        }

        addGuideSection(sheet, "3. Thang mức độ kỹ năng (1 – 5) dùng cho Sheet Kiểm định CV-JD");
        addGuideRow(sheet, "Mức 1 – Mới làm quen", "Fresher / Lý thuyết", "1.0 / 5", "Biết khái niệm cơ bản, chưa có dự án thực tế hoặc mới học qua môn.");
        addGuideRow(sheet, "Mức 2 – Thực hành cơ bản", "Junior", "2.0 / 5", "Đã dùng trong dự án nhỏ/thực tập, làm được tác vụ cơ bản khi có hướng dẫn.");
        addGuideRow(sheet, "Mức 3 – Làm việc độc lập", "Mid-level", "3.0 / 5", "Áp dụng thành thạo vào dự án thực tế, tự xử lý tác vụ chuẩn của vị trí.");
        addGuideRow(sheet, "Mức 4 – Thành thạo & Tối ưu", "Senior", "4.0 / 5", "Chẩn đoán lỗi sâu, tối ưu hiệu năng và xử lý các ca biên phức tạp.");
        addGuideRow(sheet, "Mức 5 – Chuyên sâu & Dẫn dắt", "Lead / Expert", "5.0 / 5", "Thiết kế kiến trúc hệ thống, định chuẩn kỹ thuật và dẫn dắt đội ngũ.");

        addGuideSection(sheet, "4. Thang độ sâu câu hỏi phỏng vấn (L1 – L4) dùng cho Sheet Phỏng vấn");
        addGuideRow(sheet, "L1 – Nhận biết / Nền tảng", "Ghi nhớ & Phân biệt", "Cơ bản", "Dùng cho yêu cầu nền tảng hoặc khi AI hạ độ khó để kiểm tra gốc kiến thức.");
        addGuideRow(sheet, "L2 – Thực hành / Ứng dụng", "Viết mã & Xử lý chuẩn", "Ứng dụng", "Ứng viên trực tiếp giải quyết bài toán hoặc tình huống phổ biến của công việc.");
        addGuideRow(sheet, "L3 – Phân tích / Chẩn đoán", "Tìm nguyên nhân & Tối ưu", "Phân tích", "Phân tích lỗi thực tế, chẩn đoán nguyên nhân gốc rễ hoặc giải thích cơ chế sâu.");
        addGuideRow(sheet, "L4 – Thiết kế & Đánh đổi", "Kiến trúc & Ràng buộc", "Nâng cao", "Thiết kế giải pháp tổng thể, cân nhắc đánh đổi tải/chi phí/nhất quán hoặc câu hỏi mở rộng.");

        addGuideSection(sheet, "5. Chiến lược thích ứng của AI ở mỗi lượt hỏi");
        addGuideRow(sheet, "Hỏi mở đầu", "Câu đầu tiên của mục tiêu", "Đúng mức đích", "Kiểm tra ngay ở mức độ sâu mục tiêu mà JD yêu cầu cho kỹ năng đó.");
        addGuideRow(sheet, "Hỏi làm rõ", "Bổ sung ý thiếu / ca biên", "Giữ nguyên mức", "Dùng khi câu trả lời đúng một phần, còn mơ hồ hoặc bài lập trình trượt vài ca biên.");
        addGuideRow(sheet, "Hạ độ khó chẩn đoán", "Hạ xuống mức thấp hơn", "VD: L3 → L2/L1", "Dùng khi ứng viên sai hoặc chưa biết, để phân biệt hổng nền tảng hay chỉ vướng bài khó.");
        addGuideRow(sheet, "Hỏi tiếp nối", "Chuyển tiêu chí kế tiếp", "Về mức đích", "Dùng khi kiểm chứng tiêu chí tiếp theo hoặc sau khi ứng viên vượt qua câu hạ độ khó.");
        addGuideRow(sheet, "Hỏi đào sâu mở rộng", "Vượt chuẩn mục tiêu", "VD: L3 → L4", "Chỉ hỏi khi ứng viên đã đạt chuẩn mục tiêu để xem có vượt chuẩn hay không.");
        addGuideRow(sheet, "Xác minh mâu thuẫn", "Kiểm tra ý trái ngược", "Đối chiếu lại", "Dùng khi câu trả lời ở hai lượt cùng tiêu chí mâu thuẫn với nhau.");
    }

    private static void writeOverviewSheet(SimpleXlsxWriter wb, InterviewAuditBundle bundle) {
        var sheet = wb.addSheet(SHEET_OVERVIEW).freezePanes(1, 2);
        boolean audit = bundle.request().includeAuditColumns();
        var cols = new ArrayList<ColumnSpec>(List.of(
                ColumnSpec.visible(11), ColumnSpec.visible(11), ColumnSpec.visible(16), ColumnSpec.visible(24),
                ColumnSpec.visible(18), ColumnSpec.visible(15), ColumnSpec.visible(16), ColumnSpec.visible(22),
                ColumnSpec.visible(12), ColumnSpec.visible(14), ColumnSpec.visible(13), ColumnSpec.visible(14),
                ColumnSpec.visible(14), ColumnSpec.visible(44), ColumnSpec.visible(24), ColumnSpec.visible(24)));
        if (audit) {
            cols.addAll(List.of(ColumnSpec.visible(24), ColumnSpec.visible(34)));
        }
        cols.addAll(List.of(ColumnSpec.hidden(36), ColumnSpec.hidden(36)));
        sheet.columns(cols);

        var headers = new ArrayList<CellSpec>(List.of(
                CellSpec.str("Mã phiên", STYLE_HEADER),
                CellSpec.str("Mã hồ sơ", STYLE_HEADER),
                CellSpec.str("Mã ứng viên", STYLE_HEADER),
                CellSpec.str("Vị trí ứng tuyển", STYLE_HEADER),
                CellSpec.str("Công ty", STYLE_HEADER),
                CellSpec.str("Loại phiên", STYLE_HEADER),
                CellSpec.str("Trạng thái", STYLE_HEADER),
                CellSpec.str("Lý do kết thúc", STYLE_HEADER),
                CellSpec.str("Kênh", STYLE_HEADER),
                CellSpec.str("Số lượt đã trả lời", STYLE_HEADER),
                CellSpec.str("Thời lượng (phút)", STYLE_HEADER),
                CellSpec.str("Điểm khớp CV-JD (%)", STYLE_HEADER),
                CellSpec.str("Sẵn sàng có trọng số (%)", STYLE_HEADER),
                CellSpec.str("Nhận xét tổng kết AI", STYLE_HEADER),
                CellSpec.str("Tệp CV gốc (trong ZIP)", STYLE_HEADER),
                CellSpec.str("Tệp JD gốc (trong ZIP)", STYLE_HEADER)));
        if (audit) {
            headers.addAll(List.of(
                    CellSpec.str("HR: Đánh giá AI tổng thể sát thực tế?", STYLE_HR_HEADER),
                    CellSpec.str("HR: Nhận xét chung phiên", STYLE_HR_HEADER)));
        }
        headers.addAll(List.of(
                CellSpec.str("profile_id", STYLE_HEADER),
                CellSpec.str("session_id", STYLE_HEADER)));
        if (audit) sheet.protectInputs();
        sheet.addRow(headers, 28.0);

        var profilesById = new HashMap<UUID, ProfileItem>();
        for (var p : bundle.profiles()) profilesById.put(p.profileId(), p);
        var coveredProfiles = new HashSet<UUID>();

        boolean alt = false;
        for (var s : bundle.sessions()) {
            alt = !alt;
            int st = alt ? STYLE_NORMAL : STYLE_ZEBRA;
            ProfileItem p = s.profileId() == null ? null : profilesById.get(s.profileId());
            if (p != null) coveredProfiles.add(p.profileId());
            Double minutes = s.actualDurationSeconds() == null ? null : Math.round(s.actualDurationSeconds() / 6.0) / 10.0;
            Double matchPct = percent(s.matchingScore());

            var row = new ArrayList<CellSpec>(List.of(
                    CellSpec.str(s.shortCode(), st),
                    CellSpec.str(s.profileCode(), st),
                    CellSpec.str(s.candidateRef(), st),
                    CellSpec.str(s.roleTitle(), st),
                    CellSpec.str(Objects.toString(s.company(), "—"), st),
                    CellSpec.str(translatePurpose(s.sessionPurpose()), st),
                    CellSpec.str(translateSessionStatus(s.rawStatus()), st),
                    CellSpec.str(translateTermination(s.terminationReason()), st),
                    CellSpec.str(translateChannel(s.interactionMode()), st),
                    CellSpec.num(s.answeredTurnsCount(), STYLE_NUMBER),
                    minutes == null ? CellSpec.str("—", st) : CellSpec.num(minutes, STYLE_NUMBER),
                    matchPct == null ? CellSpec.str("—", st) : CellSpec.num(matchPct, STYLE_NUMBER),
                    s.weightedReadinessPercent() == null ? CellSpec.str("—", st) : CellSpec.num(s.weightedReadinessPercent(), STYLE_NUMBER),
                    CellSpec.str(Objects.toString(s.coachingSummary(), "—"), st),
                    CellSpec.str(p == null ? "—" : p.cvDocRef(), st),
                    CellSpec.str(p == null ? "—" : p.jdDocRef(), st)));
            if (audit) {
                row.addAll(List.of(CellSpec.str("", STYLE_HR_INPUT), CellSpec.str("", STYLE_HR_INPUT)));
            }
            row.addAll(List.of(
                    CellSpec.str(Objects.toString(s.profileId(), ""), st),
                    CellSpec.str(s.sessionId().toString(), st)));
            sheet.addRow(row, null);
        }

        for (var p : bundle.profiles()) {
            if (coveredProfiles.contains(p.profileId())) continue;
            alt = !alt;
            int st = alt ? STYLE_NORMAL : STYLE_ZEBRA;
            Double matchPct = percent(p.matchingScore());

            var row = new ArrayList<CellSpec>(List.of(
                    CellSpec.str("(Chưa PV)", st),
                    CellSpec.str(p.shortCode(), st),
                    CellSpec.str(p.candidateRef(), st),
                    CellSpec.str(p.roleTitle(), st),
                    CellSpec.str(Objects.toString(p.company(), "—"), st),
                    CellSpec.str(translateProfileStatus(p.status()), st),
                    CellSpec.str("Chỉ phân tích CV-JD", st),
                    CellSpec.str("—", st),
                    CellSpec.str("—", st),
                    CellSpec.num(0, STYLE_NUMBER),
                    CellSpec.str("—", st),
                    matchPct == null ? CellSpec.str("—", st) : CellSpec.num(matchPct, STYLE_NUMBER),
                    CellSpec.str("—", st),
                    CellSpec.str(Boolean.TRUE.equals(p.degraded())
                            ? "Cảnh báo: phân tích AI bị suy giảm độ tin cậy (thiếu dữ liệu đầu vào/dự phòng)"
                            : "Hoàn tất phân tích CV-JD", st),
                    CellSpec.str(p.cvDocRef(), st),
                    CellSpec.str(p.jdDocRef(), st)));
            if (audit) {
                row.addAll(List.of(CellSpec.str("", STYLE_HR_INPUT), CellSpec.str("", STYLE_HR_INPUT)));
            }
            row.addAll(List.of(
                    CellSpec.str(p.profileId().toString(), st),
                    CellSpec.str("", st)));
            sheet.addRow(row, null);
        }

        if (audit && sheet.rowCount() > 1) {
            sheet.addDropdown(16, 2, sheet.rowCount(), OPT_OVERALL);
        }
    }

    private static void writeCvJdSheet(SimpleXlsxWriter wb, InterviewAuditBundle bundle) {
        var sheet = wb.addSheet(SHEET_CV_JD).freezePanes(1, 2);
        boolean audit = bundle.request().includeAuditColumns();
        var cols = new ArrayList<ColumnSpec>(List.of(
                ColumnSpec.visible(11), ColumnSpec.visible(22), ColumnSpec.visible(13),
                ColumnSpec.visible(22), ColumnSpec.visible(15), ColumnSpec.visible(44),
                ColumnSpec.visible(24), ColumnSpec.visible(20), ColumnSpec.visible(42),
                ColumnSpec.visible(12), ColumnSpec.visible(13), ColumnSpec.visible(13),
                ColumnSpec.visible(42)));
        if (audit) {
            cols.addAll(List.of(ColumnSpec.visible(18), ColumnSpec.visible(22), ColumnSpec.visible(32)));
        }
        cols.addAll(List.of(ColumnSpec.hidden(36), ColumnSpec.hidden(20)));
        sheet.columns(cols);

        var headers = new ArrayList<CellSpec>(List.of(
                CellSpec.str("Mã hồ sơ", STYLE_HEADER),
                CellSpec.str("Vị trí ứng tuyển", STYLE_HEADER),
                CellSpec.str("Điểm khớp tổng (%)", STYLE_HEADER),
                CellSpec.str("Kỹ năng JD yêu cầu", STYLE_HEADER),
                CellSpec.str("Độ quan trọng", STYLE_HEADER),
                CellSpec.str("Trích dẫn & Nhiệm vụ từ JD", STYLE_HEADER),
                CellSpec.str("Kết luận đối sánh AI", STYLE_HEADER),
                CellSpec.str("Kỹ năng CV khớp", STYLE_HEADER),
                CellSpec.str("Bằng chứng trích từ CV", STYLE_HEADER),
                CellSpec.str("Mức JD (1-5)", STYLE_HEADER),
                CellSpec.str("Mức CV AI ước lượng (1-5)", STYLE_HEADER),
                CellSpec.str("Độ thiếu hụt (%)", STYLE_HEADER),
                CellSpec.str("AI nhận xét CV theo từng nhiệm vụ", STYLE_HEADER)));
        if (audit) {
            headers.addAll(List.of(
                    CellSpec.str("HR: Trích xuất CV/JD đúng?", STYLE_HR_HEADER),
                    CellSpec.str("HR: Đánh giá khớp & mức độ", STYLE_HR_HEADER),
                    CellSpec.str("HR: Ghi chú", STYLE_HR_HEADER)));
        }
        headers.addAll(List.of(
                CellSpec.str("profile_id", STYLE_HEADER),
                CellSpec.str("jd_skill_id", STYLE_HEADER)));
        if (audit) sheet.protectInputs();
        sheet.addRow(headers, 28.0);

        String lastProfile = null;
        boolean alt = false;
        for (var skill : bundle.skills()) {
            if (!Objects.equals(lastProfile, skill.profileCode())) {
                alt = !alt;
                lastProfile = skill.profileCode();
            }
            int st = alt ? STYLE_NORMAL : STYLE_ZEBRA;

            String jdText = buildJdCell(skill);
            String cvEvidence = skill.cvEvidenceSpans().isEmpty()
                    ? "(Không tìm thấy bằng chứng trong CV)"
                    : "• " + String.join("\n• ", skill.cvEvidenceSpans());
            if (skill.contextJob() != null && !skill.contextJob().isBlank()) {
                cvEvidence = "Ngữ cảnh CV: " + skill.contextJob() + "\n" + cvEvidence;
            }
            String importanceLabel = formatImportance(skill.importanceWeight());
            Double matchPct = percent(skill.matchingScore());
            Double gapPct = skill.gapMagnitude() == null ? null : Math.round(skill.gapMagnitude() * 1000.0) / 10.0;
            String matchedCv = skill.matchedCvSkillName() != null ? skill.matchedCvSkillName()
                    : Objects.toString(skill.matchedCvSkillId(), "—");

            var row = new ArrayList<CellSpec>(List.of(
                    CellSpec.str(skill.profileCode(), st),
                    CellSpec.str(skill.roleTitle(), st),
                    matchPct == null ? CellSpec.str("—", st) : CellSpec.num(matchPct, STYLE_NUMBER),
                    CellSpec.str(skill.jdSkillName(), st),
                    CellSpec.str(importanceLabel, st),
                    CellSpec.str(jdText, st),
                    CellSpec.str(translateAlignment(skill.semanticAlignment(), skill.semanticSimilarity()), st),
                    CellSpec.str(matchedCv, st),
                    CellSpec.str(cvEvidence, st),
                    skill.requiredProficiency() == null ? CellSpec.str("—", st) : CellSpec.num(skill.requiredProficiency(), STYLE_NUMBER),
                    skill.estimatedProficiency() == null ? CellSpec.str("—", st) : CellSpec.num(round2(skill.estimatedProficiency()), STYLE_NUMBER),
                    gapPct == null ? CellSpec.str("—", st) : CellSpec.num(gapPct, STYLE_NUMBER),
                    CellSpec.str(skill.cvReviewSummaryForHr().isBlank() ? "—" : skill.cvReviewSummaryForHr(), st)));
            if (audit) {
                row.addAll(List.of(
                        CellSpec.str("", STYLE_HR_INPUT),
                        CellSpec.str("", STYLE_HR_INPUT),
                        CellSpec.str("", STYLE_HR_INPUT)));
            }
            row.addAll(List.of(
                    CellSpec.str(skill.profileId().toString(), st),
                    CellSpec.str(skill.jdSkillId(), st)));
            sheet.addRow(row, null);
        }

        if (audit && sheet.rowCount() > 1) {
            sheet.addDropdown(13, 2, sheet.rowCount(), OPT_EXTRACTION);
            sheet.addDropdown(14, 2, sheet.rowCount(), OPT_ALIGNMENT);
        }
    }

    private static void writeEligibilitySheet(SimpleXlsxWriter wb, InterviewAuditBundle bundle) {
        var sheet = wb.addSheet(SHEET_ELIGIBILITY).freezePanes(1, 2);
        boolean audit = bundle.request().includeAuditColumns();
        var cols = new ArrayList<ColumnSpec>(List.of(
                ColumnSpec.visible(11), ColumnSpec.visible(22), ColumnSpec.visible(20),
                ColumnSpec.visible(14), ColumnSpec.visible(40), ColumnSpec.visible(40),
                ColumnSpec.visible(22), ColumnSpec.visible(36)));
        if (audit) {
            cols.addAll(List.of(ColumnSpec.visible(18), ColumnSpec.visible(30)));
        }
        cols.addAll(List.of(ColumnSpec.hidden(36), ColumnSpec.hidden(16)));
        sheet.columns(cols);

        var headers = new ArrayList<CellSpec>(List.of(
                CellSpec.str("Mã hồ sơ", STYLE_HEADER),
                CellSpec.str("Vị trí ứng tuyển", STYLE_HEADER),
                CellSpec.str("Loại điều kiện", STYLE_HEADER),
                CellSpec.str("Mức ưu tiên", STYLE_HEADER),
                CellSpec.str("Yêu cầu trong JD", STYLE_HEADER),
                CellSpec.str("Bằng chứng trong CV", STYLE_HEADER),
                CellSpec.str("AI kết luận", STYLE_HEADER),
                CellSpec.str("Lý do AI giải thích", STYLE_HEADER)));
        if (audit) {
            headers.addAll(List.of(
                    CellSpec.str("HR: Đồng ý kết luận?", STYLE_HR_HEADER),
                    CellSpec.str("HR: Ghi chú", STYLE_HR_HEADER)));
        }
        headers.addAll(List.of(
                CellSpec.str("profile_id", STYLE_HEADER),
                CellSpec.str("condition_code", STYLE_HEADER)));
        if (audit) sheet.protectInputs();
        sheet.addRow(headers, 28.0);

        String lastProfile = null;
        boolean alt = false;
        for (var item : bundle.eligibilities()) {
            if (!Objects.equals(lastProfile, item.profileCode())) {
                alt = !alt;
                lastProfile = item.profileCode();
            }
            int st = alt ? STYLE_NORMAL : STYLE_ZEBRA;
            String cvQuotes = item.cvQuotes().isEmpty() ? "(Không tìm thấy trong CV)" : "• " + String.join("\n• ", item.cvQuotes());
            var row = new ArrayList<CellSpec>(List.of(
                    CellSpec.str(item.profileCode(), st),
                    CellSpec.str(item.roleTitle(), st),
                    CellSpec.str(translateConditionType(item.recordType(), item.conditionType()), st),
                    CellSpec.str(translatePriority(item.priority()), st),
                    CellSpec.str(item.jdQuote(), st),
                    CellSpec.str(cvQuotes, st),
                    CellSpec.str(translateEligibilityStatus(item.status()), st),
                    CellSpec.str(item.reason(), st)));
            if (audit) {
                row.addAll(List.of(CellSpec.str("", STYLE_HR_INPUT), CellSpec.str("", STYLE_HR_INPUT)));
            }
            row.addAll(List.of(
                    CellSpec.str(item.profileId().toString(), st),
                    CellSpec.str(item.conditionCode(), st)));
            sheet.addRow(row, null);
        }

        if (audit && sheet.rowCount() > 1) {
            sheet.addDropdown(8, 2, sheet.rowCount(), OPT_ELIGIBILITY);
        }
    }

    private static void writeInterviewTurnsSheet(SimpleXlsxWriter wb, InterviewAuditBundle bundle) {
        var sheet = wb.addSheet(SHEET_TURNS).freezePanes(1, 3);
        boolean audit = bundle.request().includeAuditColumns();
        var cols = new ArrayList<ColumnSpec>(List.of(
                ColumnSpec.visible(10), ColumnSpec.visible(24), ColumnSpec.visible(7),
                ColumnSpec.visible(28), ColumnSpec.visible(26),
                ColumnSpec.visible(44), ColumnSpec.visible(46), ColumnSpec.visible(46),
                ColumnSpec.visible(22), ColumnSpec.visible(46), ColumnSpec.visible(22)));
        if (audit) {
            cols.addAll(List.of(
                    ColumnSpec.visible(18), ColumnSpec.visible(22), ColumnSpec.visible(20),
                    ColumnSpec.visible(20), ColumnSpec.visible(32)));
        }
        cols.addAll(List.of(ColumnSpec.hidden(36), ColumnSpec.hidden(36), ColumnSpec.hidden(28)));
        sheet.columns(cols);

        var headers = new ArrayList<CellSpec>(List.of(
                CellSpec.str("Mã phiên", STYLE_HEADER),
                CellSpec.str("Vị trí & Ngữ cảnh", STYLE_HEADER),
                CellSpec.str("Lượt", STYLE_HEADER),
                CellSpec.str("Kỹ năng & Mục tiêu", STYLE_HEADER),
                CellSpec.str("Bước thích ứng AI chọn", STYLE_HEADER),
                CellSpec.str("Tiêu chí & Chuẩn chấm (Rubric)", STYLE_HEADER),
                CellSpec.str("Câu hỏi AI đặt (+ Làm rõ/Gợi ý)", STYLE_HEADER),
                CellSpec.str("Câu trả lời ứng viên (+ Code/Test)", STYLE_HEADER),
                CellSpec.str("AI đánh giá lượt này", STYLE_HEADER),
                CellSpec.str("Trích dẫn căn cứ & Lý do AI chấm", STYLE_HEADER),
                CellSpec.str("Kết luận cuối mục tiêu", STYLE_HEADER)));
        if (audit) {
            headers.addAll(List.of(
                    CellSpec.str("HR: Câu hỏi rõ & sát CV/JD?", STYLE_HR_HEADER),
                    CellSpec.str("HR: Bước thích ứng hợp lý?", STYLE_HR_HEADER),
                    CellSpec.str("HR: AI chấm công bằng?", STYLE_HR_HEADER),
                    CellSpec.str("HR: Thẻ lỗi chính", STYLE_HR_HEADER),
                    CellSpec.str("HR: Ghi chú", STYLE_HR_HEADER)));
        }
        headers.addAll(List.of(
                CellSpec.str("session_id", STYLE_HEADER),
                CellSpec.str("turn_id", STYLE_HEADER),
                CellSpec.str("objective_id", STYLE_HEADER)));
        if (audit) sheet.protectInputs();
        sheet.addRow(headers, 28.0);

        String lastSession = null;
        boolean alt = false;
        for (var turn : bundle.turns()) {
            if (!Objects.equals(lastSession, turn.sessionCode())) {
                alt = !alt;
                lastSession = turn.sessionCode();
            }
            int st = alt ? STYLE_NORMAL : STYLE_ZEBRA;

            String contextBlock = formatTurnContext(turn);
            String skillObjective = formatSkillAndObjective(turn);
            String adaptiveStep = formatAdaptiveStep(turn);
            String questionBlock = formatQuestionBlock(turn);
            String answerBlock = formatAnswerBlock(turn);
            String verdictBlock = formatTurnVerdict(turn);
            String rationaleBlock = formatEvidenceAndRationale(turn);

            var row = new ArrayList<CellSpec>(List.of(
                    CellSpec.str(turn.sessionCode(), st),
                    CellSpec.str(contextBlock, st),
                    CellSpec.num(turn.turnIndex(), STYLE_NUMBER),
                    CellSpec.str(skillObjective, st),
                    CellSpec.str(adaptiveStep, st),
                    CellSpec.str(turn.rubricAnchorsForHr().isBlank() ? turn.objectiveCriteriaSummary() : turn.rubricAnchorsForHr(), st),
                    CellSpec.str(questionBlock, st),
                    CellSpec.str(answerBlock, st),
                    CellSpec.str(verdictBlock, st),
                    CellSpec.str(rationaleBlock, st),
                    CellSpec.str(translateAssessment(turn.objectiveAssessment()), st)));
            if (audit) {
                row.addAll(List.of(
                        CellSpec.str("", STYLE_HR_INPUT),
                        CellSpec.str("", STYLE_HR_INPUT),
                        CellSpec.str("", STYLE_HR_INPUT),
                        CellSpec.str("", STYLE_HR_INPUT),
                        CellSpec.str("", STYLE_HR_INPUT)));
            }
            row.addAll(List.of(
                    CellSpec.str(turn.sessionId().toString(), st),
                    CellSpec.str(turn.turnId(), st),
                    CellSpec.str(Objects.toString(turn.objectiveId(), ""), st)));
            sheet.addRow(row, null);
        }

        if (audit && sheet.rowCount() > 1) {
            sheet.addDropdown(11, 2, sheet.rowCount(), OPT_QUESTION_SCORE);
            sheet.addDropdown(12, 2, sheet.rowCount(), OPT_ADAPTIVE_STEP);
            sheet.addDropdown(13, 2, sheet.rowCount(), OPT_JUDGE_FAIRNESS);
            sheet.addDropdown(14, 2, sheet.rowCount(), OPT_ISSUE_TAG);
        }
    }

    private static void addGuideSection(SimpleXlsxWriter.Sheet sheet, String title) {
        sheet.addRow(List.of(
                CellSpec.str(title, STYLE_GUIDE_SECTION),
                CellSpec.str("", STYLE_GUIDE_SECTION),
                CellSpec.str("", STYLE_GUIDE_SECTION),
                CellSpec.str("", STYLE_GUIDE_SECTION)), 24.0);
    }

    private static void addGuideRow(SimpleXlsxWriter.Sheet sheet, String item, String col2, String col3, String detail) {
        sheet.addRow(List.of(
                CellSpec.str(item, STYLE_NORMAL),
                CellSpec.str(col2, STYLE_NORMAL),
                CellSpec.str(col3, STYLE_NORMAL),
                CellSpec.str(detail, STYLE_NORMAL)), null);
    }

    private static void addProgressRow(SimpleXlsxWriter.Sheet sheet, String label, CellSpec countCell, int total, String note) {
        sheet.addRow(List.of(
                CellSpec.str(label, STYLE_NORMAL),
                countCell,
                CellSpec.num(total, STYLE_NUMBER),
                CellSpec.str(note, STYLE_NORMAL)), 22.0);
    }

    private static CellSpec countaFormula(String sheetName, String col, int dataRows) {
        if (dataRows <= 0) return CellSpec.num(0, STYLE_NUMBER);
        return CellSpec.formula("COUNTA('" + sheetName + "'!" + col + "2:" + col + (dataRows + 1) + ")", STYLE_NUMBER);
    }

    private static CellSpec countifFormula(String sheetName, String col, int dataRows, String criterion) {
        if (dataRows <= 0) return CellSpec.num(0, STYLE_NUMBER);
        return CellSpec.formula("COUNTIF('" + sheetName + "'!" + col + "2:" + col + (dataRows + 1) + ",\"" + criterion + "\")", STYLE_NUMBER);
    }

    private static CellSpec turnIssueFormula(int turnRows) {
        if (turnRows <= 0) return CellSpec.num(0, STYLE_NUMBER);
        int end = turnRows + 1;
        return CellSpec.formula(
                "COUNTIF('" + SHEET_TURNS + "'!N2:N" + end + ",\"Bịa căn cứ\")"
                        + "+COUNTIF('" + SHEET_TURNS + "'!O2:O" + end + ",\"Chấm sai kỹ thuật\")"
                        + "-COUNTIFS('" + SHEET_TURNS + "'!N2:N" + end + ",\"Bịa căn cứ\",'"
                        + SHEET_TURNS + "'!O2:O" + end + ",\"Chấm sai kỹ thuật\")",
                STYLE_NUMBER);
    }

    private static String buildJdCell(SkillItem skill) {
        var parts = new ArrayList<String>();
        if (!skill.jobTasksSummaryForHr().isBlank()) parts.add(skill.jobTasksSummaryForHr());
        if (!skill.jdEvidenceSpans().isEmpty()) {
            parts.add("Trích dẫn JD: " + String.join(" | ", skill.jdEvidenceSpans()));
        }
        return parts.isEmpty() ? "—" : String.join("\n", parts);
    }

    private static String formatImportance(Double weight) {
        if (weight == null) return "—";
        String tier = weight >= 0.7 ? "Cốt lõi" : (weight >= 0.4 ? "Quan trọng" : "Bổ trợ");
        return tier + " (" + Math.round(weight * 100) + "%)";
    }

    private static String formatTurnContext(TurnItem turn) {
        String role = turn.roleTitle() != null && !turn.roleTitle().isBlank() ? turn.roleTitle() : "(Chưa rõ vị trí)";
        var meta = new ArrayList<String>();
        if (turn.profileCode() != null && !turn.profileCode().isBlank() && !"—".equals(turn.profileCode())) {
            meta.add(turn.profileCode());
        }
        meta.add(translatePurpose(turn.sessionPurpose()));
        meta.add(translateChannel(turn.interactionMode()));
        return role + "\n" + String.join(" · ", meta);
    }

    private static String formatSkillAndObjective(TurnItem turn) {
        String skill = turn.skillDisplayName() != null ? turn.skillDisplayName() : Objects.toString(turn.skillId(), "—");
        String claim = turn.objectiveClaim() != null ? "\nMục tiêu: " + turn.objectiveClaim() : "";
        String target = turn.objectiveTargetDepth() != null ? " (Đích L" + turn.objectiveTargetDepth()
                + difficulty(turn.objectiveTargetDifficulty()) + ")" : "";
        return skill + target + claim;
    }

    private static String difficulty(Integer value) {
        return value == null ? "" : " · D" + value;
    }

    private static String formatAdaptiveStep(TurnItem turn) {
        String actionVi = translateAction(turn.action());
        if ("ASK_EASIER".equals(turn.action()) && turn.questionDifficulty() != null) actionVi = "Giảm độ sâu";
        String depth = turn.questionDepth() != null ? "Mức L" + turn.questionDepth() + difficulty(turn.questionDifficulty()) : "";
        String mode = translateQuestionMode(turn.questionMode());
        var sb = new StringBuilder(actionVi);
        if (!depth.isEmpty()) sb.append(" (").append(depth).append(")");
        if (!mode.isEmpty()) sb.append("\nDạng: ").append(mode);
        if (turn.practiceStep() != null && !turn.practiceStep().isBlank()) {
            sb.append("\nLuyện tập: ").append(translatePracticeStep(turn.practiceStep()));
        }
        if (turn.isPending()) sb.append("\n[Chưa có câu trả lời]");
        if (turn.requiresReview()) sb.append("\n[Cần đối chiếu dữ liệu]");
        return sb.toString();
    }

    private static String formatQuestionBlock(TurnItem turn) {
        var sb = new StringBuilder(Objects.toString(turn.questionText(), ""));
        if (!turn.clarifications().isEmpty()) {
            sb.append("\n\n--- Hỏi làm rõ / Gợi ý trong lượt ---");
            for (var c : turn.clarifications()) {
                String tag = "HINT".equalsIgnoreCase(c.kind()) ? "[GỢI Ý]" : "[LÀM RÕ ĐỀ]";
                sb.append("\n").append(tag);
                if (c.question() != null && !c.question().isBlank()) sb.append(" Ứng viên: ").append(c.question());
                if (c.answer() != null && !c.answer().isBlank()) sb.append("\nAI đáp: ").append(c.answer());
            }
        }
        return sb.toString();
    }

    private static String formatAnswerBlock(TurnItem turn) {
        if (turn.isPending()) return "(Ứng viên chưa nộp câu trả lời)";
        var sb = new StringBuilder();
        if (turn.submittedCode() != null && !turn.submittedCode().isBlank()) {
            sb.append("[Mã nguồn");
            if (turn.codingLanguage() != null) sb.append(" - ").append(turn.codingLanguage());
            sb.append("]\n").append(turn.submittedCode());
            if (turn.voiceTranscript() != null && !turn.voiceTranscript().isBlank()) {
                sb.append("\n\n[Giải thích]\n").append(turn.voiceTranscript());
            }
        } else {
            sb.append(Objects.toString(turn.answerText(), "(Trống)"));
        }
        if (turn.codingTotal() != null && turn.codingTotal() > 0) {
            sb.append("\n\n--- Kết quả chạy test tự động ---\nĐạt ")
                    .append(Objects.toString(turn.codingPassed(), "0")).append("/")
                    .append(turn.codingTotal()).append(" test");
            if (turn.codingCompileError() != null && !turn.codingCompileError().isBlank()) {
                sb.append("\nLỗi biên dịch: ").append(turn.codingCompileError());
            }
            if (!turn.codingHiddenFailed().isEmpty()) {
                sb.append("\nCa ẩn lỗi: ").append(String.join("; ", turn.codingHiddenFailed()));
            }
        }
        return sb.toString();
    }

    private static String formatTurnVerdict(TurnItem turn) {
        if (turn.isPending()) return "Chưa chấm";
        if (turn.explicitInability()) return "Ứng viên báo chưa biết";
        if (turn.evidences().isEmpty()) return "Chưa ghi nhận bằng chứng";
        var lines = new ArrayList<String>();
        for (var ev : turn.evidences()) {
            String perf = translatePerformance(ev.performance());
            String obs = translateObservation(ev.observation());
            var tags = new ArrayList<String>();
            if (ev.isSecondary()) tags.add("tiêu chí liên quan phát hiện thêm");
            if (!ev.isIndependent()) tags.add("có hỗ trợ/gợi ý");
            if ("DIAGNOSTIC".equals(ev.depthRole())) tags.add("câu chẩn đoán");
            if ("EXTENSION".equals(ev.depthRole())) tags.add("câu mở rộng");
            String suffix = tags.isEmpty() ? "" : " [" + String.join(", ", tags) + "]";
            lines.add(perf + " (" + obs + ")" + suffix);
        }
        return String.join("\n", lines);
    }

    private static String formatEvidenceAndRationale(TurnItem turn) {
        var lines = new ArrayList<String>();
        for (var ev : turn.evidences()) {
            var sb = new StringBuilder();
            String label = ev.criterionDescription() != null && !ev.criterionDescription().isBlank()
                    ? ev.criterionDescription() : ev.criterionId();
            if (label != null && !label.isBlank()) sb.append("• ").append(label).append(": ");
            if (ev.rationale() != null && !ev.rationale().isBlank()) sb.append(ev.rationale());
            if (ev.responseExcerpt() != null && !ev.responseExcerpt().isBlank()) {
                sb.append("\n  ↳ Trích dẫn: \"").append(ev.responseExcerpt()).append("\"");
            }
            if (!sb.isEmpty()) lines.add(sb.toString());
        }
        if (turn.turnFeedback() != null && !turn.turnFeedback().isBlank()) {
            lines.add("Phản hồi gửi ứng viên: " + turn.turnFeedback());
        }
        return lines.isEmpty() ? "—" : String.join("\n", lines);
    }

    private static String translateScope(InterviewAuditRequest.Scope scope) {
        return scope == InterviewAuditRequest.Scope.PROFILES
                ? "Theo hồ sơ CV-JD (gồm cả bản nháp chưa phỏng vấn)"
                : "Theo phiên phỏng vấn (kèm hồ sơ CV-JD liên kết)";
    }

    private static String translateProfileStatus(String status) {
        if (status == null) return "Hồ sơ";
        return switch (status.toUpperCase(Locale.ROOT)) {
            case "ACTIVE" -> "Hồ sơ chính thức";
            case "DRAFT" -> "Hồ sơ nháp";
            case "PRACTICE" -> "Hồ sơ luyện tập";
            default -> status;
        };
    }

    private static String translatePracticeStep(String step) {
        return switch (step.toUpperCase(Locale.ROOT)) {
            case "RETRY" -> "Thử lại sau gợi ý";
            case "ADVANCE" -> "Chuyển ý tiếp theo";
            case "COACH" -> "Gợi ý & hướng dẫn";
            case "PRACTICE" -> "Luyện tập";
            default -> step;
        };
    }

    private static String translateAlignment(String alignment, Double sim) {
        if (alignment == null) return "—";
        String label = switch (alignment.toUpperCase(Locale.ROOT)) {
            case "MATCH" -> "Khớp trực tiếp";
            case "PARTIAL" -> "Liên quan một phần";
            case "MISSING" -> "Thiếu trong CV";
            default -> alignment;
        };
        return sim != null && !"MISSING".equalsIgnoreCase(alignment)
                ? label + " (tương đồng " + Math.round(sim * 100) + "%)" : label;
    }

    private static String translateConditionType(String recordType, String type) {
        if ("SOURCE_CHECK".equals(recordType)) return "Đối chiếu nguồn: " + Objects.toString(type, "");
        if (type == null) return "Điều kiện";
        return switch (type.toLowerCase(Locale.ROOT)) {
            case "education" -> "Học vấn / Bằng cấp";
            case "gpa" -> "Điểm GPA";
            case "experience" -> "Kinh nghiệm làm việc";
            case "manual" -> "Điều kiện bổ sung";
            default -> type;
        };
    }

    private static String translatePriority(String priority) {
        if (priority == null) return "—";
        return switch (priority.toLowerCase(Locale.ROOT)) {
            case "required" -> "Bắt buộc";
            case "preferred" -> "Ưu tiên";
            default -> "Không nêu rõ";
        };
    }

    private static String translateEligibilityStatus(String status) {
        if (status == null) return "—";
        return switch (status.toLowerCase(Locale.ROOT)) {
            case "met", "cv_evidence" -> "Đạt / Có bằng chứng CV";
            case "not_met" -> "Chưa đạt";
            case "insufficient_evidence", "needs_verification" -> "Chưa đủ bằng chứng / Cần xác minh";
            case "transferable" -> "Có thể chuyển giao";
            default -> status;
        };
    }

    private static String translatePurpose(String purpose) {
        if (purpose == null) return "Thi đánh giá";
        return switch (purpose.toUpperCase(Locale.ROOT)) {
            case "PRACTICE" -> "Luyện tập";
            case "RECHECK" -> "Kiểm chứng lại";
            default -> "Thi đánh giá";
        };
    }

    private static String translateChannel(String mode) {
        if ("VOICE".equalsIgnoreCase(mode)) return "Giọng nói";
        if ("TEXT".equalsIgnoreCase(mode)) return "Văn bản";
        return Objects.toString(mode, "—");
    }

    private static String translateAction(String action) {
        if (action == null) return "Hỏi chuyên môn";
        return switch (action.toUpperCase(Locale.ROOT)) {
            case "INITIAL" -> "Hỏi mở đầu";
            case "CLARIFY" -> "Hỏi làm rõ";
            case "FOLLOW_UP" -> "Hỏi tiếp nối";
            case "ASK_EASIER" -> "Hạ độ khó chẩn đoán";
            case "SIMPLIFY" -> "Giảm độ khó, giữ độ sâu";
            case "INCREASE_COMPLEXITY" -> "Tăng độ khó, giữ độ sâu";
            case "PROBE_DEEPER" -> "Hỏi đào sâu mở rộng";
            case "VERIFY_CONTRADICTION" -> "Xác minh mâu thuẫn";
            default -> action;
        };
    }

    private static String translateQuestionMode(String mode) {
        if (mode == null) return "";
        return switch (mode.toUpperCase(Locale.ROOT)) {
            case "CODING" -> "Lập trình (Coding)";
            case "DEBUGGING" -> "Chẩn đoán lỗi (Debugging)";
            case "DESIGN" -> "Thiết kế hệ thống (Design)";
            case "TECHNICAL_EXPLANATION" -> "Giải thích kỹ thuật";
            case "BEHAVIORAL" -> "Tình huống hành vi (STAR)";
            default -> mode;
        };
    }

    private static String translatePerformance(String perf) {
        if (perf == null) return "Chưa xác định";
        return switch (perf.toUpperCase(Locale.ROOT)) {
            case "ABOVE" -> "Vượt chuẩn";
            case "AT_TARGET" -> "Đạt chuẩn";
            case "BELOW" -> "Chưa đạt";
            default -> "Chưa xác định";
        };
    }

    private static String translateObservation(String obs) {
        if (obs == null) return "Không có bằng chứng";
        return switch (obs.toUpperCase(Locale.ROOT)) {
            case "SUPPORTS" -> "Ủng hộ tiêu chí";
            case "CONTRADICTS" -> "Trái với tiêu chí";
            case "UNCLEAR" -> "Còn mơ hồ";
            case "NO_EVIDENCE" -> "Thiếu bằng chứng";
            default -> obs;
        };
    }

    private static String translateAssessment(String assessment) {
        if (assessment == null) return "Chưa kết luận";
        return switch (assessment.toUpperCase(Locale.ROOT)) {
            case "DEMONSTRATED_ABOVE_TARGET" -> "Vượt chuẩn mục tiêu";
            case "DEMONSTRATED_AT_TARGET" -> "Đạt chuẩn mục tiêu";
            case "DEMONSTRATED_BELOW_TARGET" -> "Dưới chuẩn mục tiêu";
            case "NOT_DEMONSTRATED" -> "Chưa thể hiện được";
            case "INSUFFICIENT_EVIDENCE" -> "Chưa đủ bằng chứng";
            case "NOT_ASSESSED" -> "Chưa đánh giá";
            default -> assessment;
        };
    }

    private static String translateSessionStatus(String status) {
        if (status == null) return "—";
        return switch (status.toUpperCase(Locale.ROOT)) {
            case "COMPLETED" -> "Hoàn thành";
            case "STOPPED_EARLY" -> "Dừng sớm";
            case "CANCELLED" -> "Đã hủy";
            case "IN_PROGRESS" -> "Đang diễn ra";
            case "NOT_STARTED" -> "Chưa bắt đầu";
            default -> status;
        };
    }

    private static String translateTermination(String reason) {
        if (reason == null) return "—";
        return switch (reason.toUpperCase(Locale.ROOT)) {
            case "PLAN_COMPLETE" -> "Hoàn tất kế hoạch hỏi";
            case "SUFFICIENT_EVIDENCE" -> "Đủ bằng chứng kết luận";
            case "QUESTION_BUDGET" -> "Hết ngân sách câu hỏi";
            case "TIME_BUDGET" -> "Hết thời gian phiên";
            case "USER_STOP" -> "Ứng viên tự dừng";
            case "ADMIN_STOP" -> "Quản trị viên dừng";
            case "ALL_COMPATIBLE_SKILLS_MASTERED" -> "Đã đạt hết kỹ năng phù hợp";
            default -> reason;
        };
    }

    private static Double percent(BigDecimal score) {
        return score == null ? null : Math.round(score.doubleValue() * 1000.0) / 10.0;
    }

    private static double round2(double value) {
        return Math.round(value * 100.0) / 100.0;
    }
}

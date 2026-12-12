package fit.iuh.modules.admin.interviews.service;

import java.util.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.regex.*;
import java.util.zip.*;

import static fit.iuh.modules.admin.interviews.service.HrAuditWorkbookExporter.*;
import static fit.iuh.modules.admin.interviews.service.HrSheetReader.invalid;

public final class HrReviews {
    private HrReviews() {}

    private record Section(String name, int first, int skill, int ids, List<List<String>> options) {}
    private static final List<Section> SCHEMA = List.of(
            new Section("Tổng quan", 4, -1, 18, List.of(OPT_OVERALL)),
            new Section("CV-JD", 3, 1, 16, List.of(OPT_EXTRACTION, OPT_ALIGNMENT)),
            new Section("Điều kiện", 3, -1, 10, List.of(OPT_ELIGIBILITY)),
            new Section("Phỏng vấn", 3, 11, 16, List.of(OPT_QUESTION_SCORE, OPT_ADAPTIVE_STEP, OPT_JUDGE_FAIRNESS, OPT_ISSUE_TAG)));

    public record Review(String section, int row, String skill, List<String> ids, List<String> answers, String note) {}
    public record Result(int total, int reviewed, List<String> missing, List<Review> rows) {}

    // Populate only trusted, server-generated templates. Uploaded XML is never served back.
    private static final Pattern INPUT = Pattern.compile(
            "(<c r=\"([A-Z])([0-9]+)\" s=\"4\" t=\"inlineStr\"><is><t xml:space=\"preserve\">)(</t>)");

    static byte[] resume(byte[] template, List<Review> reviews) throws IOException {
        var out = new ByteArrayOutputStream();
        try (var zip = new ZipInputStream(new ByteArrayInputStream(template));
             var saved = new ZipOutputStream(out)) {
            for (ZipEntry entry; (entry = zip.getNextEntry()) != null;) {
                String path = entry.getName();
                saved.putNextEntry(new ZipEntry(path));
                if (path.matches("xl/worksheets/sheet[2-5]\\.xml")) {
                    var spec = SCHEMA.get(Character.digit(path.charAt(path.length()-5),10)-2);
                    var rows = new HashMap<Integer,Review>();
                    for (var review : reviews) if (review.section.equals(spec.name)) rows.put(review.row,review);
                    String xml = new String(zip.readAllBytes(),StandardCharsets.UTF_8);
                    String edited = INPUT.matcher(xml).replaceAll(match -> {
                        var row = rows.get(Integer.parseInt(match.group(3)));
                        int index = match.group(2).charAt(0) - 'A' - spec.first;
                        String text = index == row.answers.size() ? row.note : row.answers.get(index);
                        String escaped = text.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;");
                        return Matcher.quoteReplacement(match.group(1)+escaped+match.group(4));
                    });
                    saved.write(edited.getBytes(StandardCharsets.UTF_8));
                } else zip.transferTo(saved);
                saved.closeEntry();
            }
        }
        return out.toByteArray();
    }

    static Result validate(byte[] snapshot, byte[] submission) {
        var source = new HrSheetReader().read(snapshot);
        var input = new HrSheetReader().read(submission);
        if (!input.getFirst().equals(source.getFirst())) throw invalid("Sai mã đợt hoặc phiên bản phiếu chấm.");
        var reviews = new ArrayList<Review>();
        var missing = new ArrayList<String>();
        int complete = 0;
        for (int index = 1; index <= SCHEMA.size(); index++) {
            var spec = SCHEMA.get(index - 1);
            var original = source.get(index);
            var rows = input.get(index);
            if (rows.size() != original.size() || !rows.get(1).equals(original.get(1)))
                throw invalid(spec.name + " bị thay đổi tiêu đề hoặc số dòng.");
            for (int r = 2; r < rows.size(); r++) {
                Review review = checkRow(spec, r, original.get(r), rows.get(r));
                reviews.add(review);
                if (!review.answers.contains("")) complete++;
                else if (missing.size() < 5) missing.add(spec.name + " · dòng " + r);
            }
        }
        return new Result(reviews.size(), complete, missing, reviews);
    }

    private static Review checkRow(Section spec, int row, List<String> original, List<String> input) {
        String location = spec.name + " · dòng " + row;
        int note = spec.first + spec.options.size();
        if (original.size() != input.size() || !original.subList(0, spec.first).equals(input.subList(0, spec.first))
                || !original.subList(note + 1, original.size()).equals(input.subList(note + 1, input.size())))
            throw invalid(location + " đã thay đổi dữ liệu gốc hoặc mã nhận diện.");
        for (int i = spec.first; i < note; i++) {
            String value = input.get(i);
            if (!value.isEmpty() && !spec.options.get(i-spec.first).contains(value))
                throw invalid(location + " · ô " + (char)('A' + i) + row + " cần chọn từ danh sách.");
        }
        if (input.get(note).length() > 2000) throw invalid(location + " có ghi chú vượt 2.000 ký tự.");
        String skill = spec.skill < 0 ? "" : original.get(spec.skill).split("\\R", 2)[0];
        return new Review(spec.name, row, skill, original.subList(spec.ids, original.size()),
                input.subList(spec.first, note), input.get(note).strip());
    }
}

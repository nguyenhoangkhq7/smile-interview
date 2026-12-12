package fit.iuh.modules.admin.interviews.service;

import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;

import javax.xml.stream.*;
import java.io.*;
import java.math.BigDecimal;
import java.util.*;
import java.util.zip.*;

/** Reads only the values in the five generated sheets. No formula evaluation, macros or external references. */
final class HrSheetReader {
    private static final int MAX_XML = 48 * 1024 * 1024;
    private static final int MAX_CELLS = 350_000;
    private final XMLInputFactory factory = XMLInputFactory.newFactory();
    private final List<String> strings = new ArrayList<>();
    private int cells;

    HrSheetReader() {
        factory.setProperty(XMLInputFactory.SUPPORT_DTD, false);
        factory.setProperty(XMLInputFactory.IS_SUPPORTING_EXTERNAL_ENTITIES, false);
    }

    static ResponseStatusException invalid(String message) {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
    }

    List<List<List<String>>> read(byte[] bytes) {
        try {
            var parts = unpack(bytes);
            if (parts.containsKey("xl/sharedStrings.xml")) readStrings(open(parts.get("xl/sharedStrings.xml")));
            var sheets = new ArrayList<List<List<String>>>();
            for (int i = 1; i <= 5; i++) {
                sheets.add(rows(open(parts.get("xl/worksheets/sheet" + i + ".xml")), i));
            }
            return sheets;
        } catch (ResponseStatusException ex) {
            throw ex;
        } catch (IOException | XMLStreamException | RuntimeException ex) {
            throw invalid("Không đọc được Excel. Hãy nộp đúng tệp .xlsx của đợt này.");
        }
    }

    private Map<String,byte[]> unpack(byte[] bytes) throws IOException {
        Map<String,byte[]> parts = new HashMap<>();
        int remaining = MAX_XML;
        int entries = 0;
        try (var zip = new ZipInputStream(new ByteArrayInputStream(bytes))) {
            for (ZipEntry entry; (entry = zip.getNextEntry()) != null;) {
                String path = entry.getName();
                if (++entries > 180 || path.endsWith(".bin") || path.startsWith("xl/externalLinks/"))
                    throw invalid("Chỉ nhận mẫu .xlsx không có macro hoặc liên kết ngoài.");
                byte[] xml = zip.readNBytes(remaining + 1);
                remaining -= xml.length;
                if (remaining < 0) throw invalid("Bảng tính quá lớn. Vui lòng chia nhỏ đợt kiểm định.");
                if (path.matches("xl/(sharedStrings|worksheets/sheet[1-5])\\.xml") && parts.put(path, xml) != null)
                    throw invalid("Trang Excel bị trùng.");
            }
        }
        return parts;
    }

    private XMLStreamReader open(byte[] part) throws XMLStreamException {
        if (part == null) throw invalid("Thiếu trang trong biểu mẫu Excel.");
        return factory.createXMLStreamReader(new ByteArrayInputStream(part));
    }

    private void readStrings(XMLStreamReader xml) throws XMLStreamException {
        while (xml.hasNext()) {
            if (xml.next() == XMLStreamConstants.START_ELEMENT && "si".equals(xml.getLocalName())) {
                if (strings.size() >= MAX_CELLS) throw invalid("Quá nhiều chuỗi văn bản.");
                strings.add(value(xml, "si", false));
            }
        }
        xml.close();
    }

    private List<List<String>> rows(XMLStreamReader xml, int sheet) throws XMLStreamException {
        var rows = new ArrayList<List<String>>();
        rows.add(List.of());
        var seen = new HashSet<String>();
        while (xml.hasNext()) {
            if (xml.next() != XMLStreamConstants.START_ELEMENT || !"c".equals(xml.getLocalName())) continue;
            String ref = xml.getAttributeValue(null, "r");
            String type = xml.getAttributeValue(null, "t");
            if (++cells > MAX_CELLS || !ref.matches("[A-Z][1-9][0-9]{0,4}") || !seen.add(ref))
                throw invalid("Trang " + sheet + " có ô trùng hoặc vượt phạm vi biểu mẫu.");
            int row = Integer.parseInt(ref.substring(1));
            int col = ref.charAt(0) - 'A';
            String text = value(xml, "c", sheet == 1);
            if (sheet == 1 && row > 2) continue;
            if ("s".equals(type)) text = strings.get(Integer.parseInt(text));
            if (text.isEmpty()) continue;
            if (type == null || "n".equals(type)) text = new BigDecimal(text).stripTrailingZeros().toString();
            while (rows.size() <= row) rows.add(new ArrayList<>());
            var line = rows.get(row);
            while (line.size() <= col) line.add("");
            line.set(col, text.replace("\r\n", "\n").replace('\r','\n'));
        }
        xml.close();
        return rows;
    }

    private String value(XMLStreamReader xml, String end, boolean guide) throws XMLStreamException {
        var out = new StringBuilder();
        while (xml.hasNext()) {
            int event = xml.next();
            if (event == XMLStreamConstants.END_ELEMENT && end.equals(xml.getLocalName())) break;
            if (event != XMLStreamConstants.START_ELEMENT) continue;
            switch (xml.getLocalName()) {
                case "f" -> { if (!guide) throw invalid("Không được dùng công thức trong trang đánh giá."); }
                case "v", "t" -> out.append(xml.getElementText());
                default -> { }
            }
            if (out.length() > 32768) throw invalid("Nội dung ô quá dài.");
        }
        return out.toString();
    }
}

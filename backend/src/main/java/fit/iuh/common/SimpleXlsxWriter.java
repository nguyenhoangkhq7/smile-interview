package fit.iuh.common;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/**
 * Lightweight, zero-dependency OOXML (.xlsx) workbook writer compliant with ECMA-376.
 * Supports multiple sheets, frozen headers, column widths, hidden columns, zebra/HR highlight styles,
 * auto-filters, and native Excel dropdown data validations.
 */
public final class SimpleXlsxWriter {
    public static final int STYLE_NORMAL = 0;
    public static final int STYLE_HEADER = 1;
    public static final int STYLE_HR_HEADER = 2;
    public static final int STYLE_ZEBRA = 3;
    public static final int STYLE_HR_INPUT = 4;
    public static final int STYLE_NUMBER = 5;
    public static final int STYLE_GUIDE_SECTION = 6;

    private static final int MAX_CELL_CHARS = 32_000;
    private static final int MAX_SHEET_NAME = 31;

    private final List<Sheet> sheets = new ArrayList<>();

    public Sheet sheet(int index) { return sheets.get(index); }

    public Sheet addSheet(String name) {
        var sheet = new Sheet(sanitizeSheetName(name));
        sheets.add(sheet);
        return sheet;
    }

    public void writeTo(OutputStream out) throws IOException {
        try (var zip = new ZipOutputStream(out, StandardCharsets.UTF_8)) {
            writeEntry(zip, "[Content_Types].xml", contentTypesXml());
            writeEntry(zip, "_rels/.rels", rootRelsXml());
            writeEntry(zip, "xl/workbook.xml", workbookXml());
            writeEntry(zip, "xl/_rels/workbook.xml.rels", workbookRelsXml());
            writeEntry(zip, "xl/styles.xml", stylesXml());
            for (int i = 0; i < sheets.size(); i++) {
                writeEntry(zip, "xl/worksheets/sheet" + (i + 1) + ".xml", sheets.get(i).toXml());
            }
            zip.finish();
        }
    }

    /** Writes the workbook directly into an existing ZipOutputStream entry without closing the outer zip. */
    public byte[] toBytes() throws IOException {
        var baos = new java.io.ByteArrayOutputStream();
        writeTo(baos);
        return baos.toByteArray();
    }

    private static void writeEntry(ZipOutputStream zip, String path, String content) throws IOException {
        zip.putNextEntry(new ZipEntry(path));
        zip.write(content.getBytes(StandardCharsets.UTF_8));
        zip.closeEntry();
    }

    private String contentTypesXml() {
        var sb = new StringBuilder();
        sb.append("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>");
        sb.append("<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">");
        sb.append("<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>");
        sb.append("<Default Extension=\"xml\" ContentType=\"application/xml\"/>");
        sb.append("<Override PartName=\"/xl/workbook.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml\"/>");
        sb.append("<Override PartName=\"/xl/styles.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml\"/>");
        for (int i = 0; i < sheets.size(); i++) {
            sb.append("<Override PartName=\"/xl/worksheets/sheet").append(i + 1)
                    .append(".xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml\"/>");
        }
        sb.append("</Types>");
        return sb.toString();
    }

    private static String rootRelsXml() {
        return "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
                + "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">"
                + "<Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"xl/workbook.xml\"/>"
                + "</Relationships>";
    }

    private String workbookXml() {
        var sb = new StringBuilder();
        sb.append("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>");
        sb.append("<workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" ");
        sb.append("xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\">");
        sb.append("<sheets>");
        for (int i = 0; i < sheets.size(); i++) {
            sb.append("<sheet name=\"").append(xmlAttr(sheets.get(i).name))
                    .append("\" sheetId=\"").append(i + 1)
                    .append("\" r:id=\"rId").append(i + 1).append("\"/>");
        }
        sb.append("</sheets><calcPr fullCalcOnLoad=\"1\"/></workbook>");
        return sb.toString();
    }

    private String workbookRelsXml() {
        var sb = new StringBuilder();
        sb.append("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>");
        sb.append("<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">");
        for (int i = 0; i < sheets.size(); i++) {
            sb.append("<Relationship Id=\"rId").append(i + 1)
                    .append("\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet\" Target=\"worksheets/sheet")
                    .append(i + 1).append(".xml\"/>");
        }
        sb.append("<Relationship Id=\"rId").append(sheets.size() + 1)
                .append("\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles\" Target=\"styles.xml\"/>");
        sb.append("</Relationships>");
        return sb.toString();
    }

    private static String stylesXml() {
        return """
                <?xml version="1.0" encoding="UTF-8" standalone="yes"?>
                <styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
                  <fonts count="4">
                    <font><sz val="11"/><color rgb="FF0F172A"/><name val="Calibri"/></font>
                    <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
                    <font><b/><sz val="11"/><color rgb="FF78350F"/><name val="Calibri"/></font>
                    <font><b/><sz val="11"/><color rgb="FF1E3A5F"/><name val="Calibri"/></font>
                  </fonts>
                  <fills count="6">
                    <fill><patternFill patternType="none"/></fill>
                    <fill><patternFill patternType="gray125"/></fill>
                    <fill><patternFill patternType="solid"><fgColor rgb="FF1E3A5F"/><bgColor indexed="64"/></patternFill></fill>
                    <fill><patternFill patternType="solid"><fgColor rgb="FFFDE68A"/><bgColor indexed="64"/></patternFill></fill>
                    <fill><patternFill patternType="solid"><fgColor rgb="FFF8FAFC"/><bgColor indexed="64"/></patternFill></fill>
                    <fill><patternFill patternType="solid"><fgColor rgb="FFFFFBEB"/><bgColor indexed="64"/></patternFill></fill>
                  </fills>
                  <borders count="3">
                    <border><left/><right/><top/><bottom/><diagonal/></border>
                    <border>
                      <left style="thin"><color rgb="FFE2E8F0"/></left>
                      <right style="thin"><color rgb="FFE2E8F0"/></right>
                      <top style="thin"><color rgb="FFE2E8F0"/></top>
                      <bottom style="thin"><color rgb="FFE2E8F0"/></bottom>
                      <diagonal/>
                    </border>
                    <border>
                      <left style="thin"><color rgb="FFFCD34D"/></left>
                      <right style="thin"><color rgb="FFFCD34D"/></right>
                      <top style="thin"><color rgb="FFFCD34D"/></top>
                      <bottom style="thin"><color rgb="FFFCD34D"/></bottom>
                      <diagonal/>
                    </border>
                  </borders>
                  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
                  <cellXfs count="7">
                    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyAlignment="1" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
                    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
                    <xf numFmtId="0" fontId="2" fillId="3" borderId="2" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center" wrapText="1"/></xf>
                    <xf numFmtId="0" fontId="0" fillId="4" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
                    <xf numFmtId="0" fontId="0" fillId="5" borderId="2" xfId="0" applyProtection="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/><protection locked="0"/></xf>
                    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="top"/></xf>
                    <xf numFmtId="0" fontId="3" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
                  </cellXfs>
                  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
                  <dxfs count="1"><dxf><fill><patternFill><bgColor rgb="FFD1FAE5"/></patternFill></fill></dxf></dxfs>
                </styleSheet>
                """;
    }

    private static String sanitizeSheetName(String raw) {
        String cleaned = (raw == null ? "Sheet" : raw).replaceAll("[\\\\/?*\\[\\]:]", " ").strip();
        if (cleaned.isEmpty()) cleaned = "Sheet";
        return cleaned.length() <= MAX_SHEET_NAME ? cleaned : cleaned.substring(0, MAX_SHEET_NAME);
    }

    public static String columnLetter(int zeroBasedCol) {
        var sb = new StringBuilder();
        int n = zeroBasedCol + 1;
        while (n > 0) {
            int rem = (n - 1) % 26;
            sb.append((char) ('A' + rem));
            n = (n - 1) / 26;
        }
        return sb.reverse().toString();
    }

    private static String sanitizeCellText(String value) {
        if (value == null) return "";
        String trimmed = value;
        if (trimmed.length() > MAX_CELL_CHARS) {
            int cut = Character.isHighSurrogate(trimmed.charAt(MAX_CELL_CHARS - 1))
                    ? MAX_CELL_CHARS - 1 : MAX_CELL_CHARS;
            trimmed = trimmed.substring(0, cut) + "\n...[Đã rút gọn vì vượt giới hạn ô Excel; xem toàn văn trong documents/]";
        }
        String start = trimmed.stripLeading();
        if ((!start.isEmpty() && "=+-@＝＋－＠".indexOf(start.charAt(0)) >= 0)
                || trimmed.startsWith("\t") || trimmed.startsWith("\r") || trimmed.startsWith("\n")) {
            trimmed = "'" + trimmed;
        }
        return stripIllegalXmlChars(trimmed);
    }

    private static String stripIllegalXmlChars(String value) {
        var sb = new StringBuilder(value.length());
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c == '\t' || c == '\n' || c == '\r' || (c >= 0x20 && c <= 0xD7FF)
                    || (c >= 0xE000 && c <= 0xFFFD)) {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    private static String xmlText(String value) {
        var sb = new StringBuilder(value.length() + 16);
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            switch (c) {
                case '&' -> sb.append("&amp;");
                case '<' -> sb.append("&lt;");
                case '>' -> sb.append("&gt;");
                default -> sb.append(c);
            }
        }
        return sb.toString();
    }

    private static String xmlAttr(String value) {
        return xmlText(stripIllegalXmlChars(value)).replace("\"", "&quot;").replace("'", "&apos;");
    }

    public static final class Sheet {
        private final String name;
        private final List<ColumnSpec> columns = new ArrayList<>();
        private final List<RowSpec> rows = new ArrayList<>();
        private final List<DropdownSpec> dropdowns = new ArrayList<>();
        private int freezeRows = 1;
        private int freezeCols = 0;
        private final java.util.Map<String,String> links = new java.util.LinkedHashMap<>();
        public void jumpToSheet(String cell, String title) { links.put(cell,title); }

        private String tabColor;
        private int requiredStart;
        private int requiredCount;

        /** Reorder a finished sheet, keeping cell values, widths and validation ranges together. */
        public void layout(String color, List<Integer> order, int firstInput, int required, List<String> labels) {
            tabColor = color;
            requiredStart = firstInput;
            requiredCount = required;
            var reordered = order.stream().map(columns::get).toList();
            columns(reordered);
            rows.replaceAll(row -> new RowSpec(order.stream().map(row.cells()::get).toList(), row.height()));
            dropdowns.replaceAll(d -> new DropdownSpec(order.indexOf(d.colIndex()), d.firstRow(), d.lastRow(), d.options()));
            var header = new ArrayList<>(rows.getFirst().cells());
            for (int i = 0; i < labels.size(); i++) {
                header.set(firstInput + i, CellSpec.str(labels.get(i), STYLE_HR_HEADER));
                columns.set(firstInput + i, ColumnSpec.visible(i == required ? 32 : 21));
            }
            rows.set(0, new RowSpec(header, 46.0));
            freezeCols = 2;
        }

        private boolean protect;
        public void protectInputs() { protect = true; }

        private boolean autoFilter = true;

        Sheet(String name) {
            this.name = name;
        }

        public Sheet freezeHeader(boolean freeze) {
            this.freezeRows = freeze ? 1 : 0;
            return this;
        }

        public Sheet freezePanes(int rowsToFreeze, int colsToFreeze) {
            this.freezeRows = Math.max(0, rowsToFreeze);
            this.freezeCols = Math.max(0, colsToFreeze);
            return this;
        }

        public Sheet autoFilter(boolean filter) {
            this.autoFilter = filter;
            return this;
        }

        public Sheet columns(List<ColumnSpec> specs) {
            this.columns.clear();
            this.columns.addAll(specs);
            return this;
        }

        public Sheet addDropdown(int colIndex, int firstRowOneBased, int lastRowOneBased, List<String> options) {
            if (lastRowOneBased >= firstRowOneBased && options != null && !options.isEmpty()) {
                dropdowns.add(new DropdownSpec(colIndex, firstRowOneBased, lastRowOneBased, options));
            }
            return this;
        }

        public Sheet addRow(List<CellSpec> cells, Double height) {
            rows.add(new RowSpec(cells, height));
            return this;
        }

        public int rowCount() {
            return rows.size();
        }

        String toXml() {
            var sb = new StringBuilder(4096);
            sb.append("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>");
            sb.append("<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\">");

            if (tabColor != null) sb.append("<sheetPr><tabColor rgb=\"").append(tabColor).append("\"/></sheetPr>");
            // 1. sheetViews (frozen header row and optional leading context columns)
            if (freezeRows > 0 || freezeCols > 0) {
                String topLeft = columnLetter(freezeCols) + (freezeRows + 1);
                String activePane = (freezeRows > 0 && freezeCols > 0) ? "bottomRight"
                        : (freezeRows > 0 ? "bottomLeft" : "topRight");
                sb.append("<sheetViews><sheetView workbookViewId=\"0\"><pane");
                if (freezeCols > 0) sb.append(" xSplit=\"").append(freezeCols).append("\"");
                if (freezeRows > 0) sb.append(" ySplit=\"").append(freezeRows).append("\"");
                sb.append(" topLeftCell=\"").append(topLeft)
                        .append("\" activePane=\"").append(activePane)
                        .append("\" state=\"frozen\"/>")
                        .append("<selection pane=\"").append(activePane)
                        .append("\" activeCell=\"").append(topLeft)
                        .append("\" sqref=\"").append(topLeft).append("\"/>")
                        .append("</sheetView></sheetViews>");
            }

            // 2. cols (column widths & hidden technical IDs)
            if (!columns.isEmpty()) {
                sb.append("<cols>");
                for (int i = 0; i < columns.size(); i++) {
                    var col = columns.get(i);
                    int idx = i + 1;
                    sb.append("<col min=\"").append(idx).append("\" max=\"").append(idx)
                            .append("\" width=\"").append(col.width()).append("\" customWidth=\"1\"");
                    if (col.hidden()) sb.append(" hidden=\"1\"");
                    sb.append("/>");
                }
                sb.append("</cols>");
            }

            // 3. sheetData
            sb.append("<sheetData>");
            int maxCols = columns.size();
            for (int r = 0; r < rows.size(); r++) {
                var row = rows.get(r);
                int rowNum = r + 1;
                Double rowHeight = row.height() != null ? row.height() : estimateRowHeight(row.cells());
                sb.append("<row r=\"").append(rowNum).append("\"");
                if (rowHeight != null) {
                    sb.append(" ht=\"").append(rowHeight).append("\" customHeight=\"1\"");
                }
                sb.append(">");
                var cells = row.cells();
                maxCols = Math.max(maxCols, cells.size());
                for (int c = 0; c < cells.size(); c++) {
                    var cell = cells.get(c);
                    String ref = columnLetter(c) + rowNum;
                    if (cell.formula() != null && !cell.formula().isBlank()) {
                        sb.append("<c r=\"").append(ref).append("\" s=\"").append(cell.style())
                                .append("\"><f>").append(xmlText(cell.formula())).append("</f><v>0</v></c>");
                    } else if (cell.number() != null && Double.isFinite(cell.number().doubleValue())) {
                        sb.append("<c r=\"").append(ref).append("\" s=\"").append(cell.style())
                                .append("\"><v>").append(cell.number()).append("</v></c>");
                    } else {
                        String safe = sanitizeCellText(cell.text());
                        sb.append("<c r=\"").append(ref).append("\" s=\"").append(cell.style())
                                .append("\" t=\"inlineStr\"><is><t xml:space=\"preserve\">")
                                .append(xmlText(safe)).append("</t></is></c>");
                    }
                }
                sb.append("</row>");
            }
            sb.append("</sheetData>");
            if (protect) sb.append("<sheetProtection sheet=\"1\" formatRows=\"0\" formatColumns=\"0\" autoFilter=\"0\"/>");

            // 4. autoFilter (must precede dataValidations in ECMA-376)
            if (autoFilter && !rows.isEmpty() && maxCols > 0) {
                String lastCol = columnLetter(maxCols - 1);
                sb.append("<autoFilter ref=\"A1:").append(lastCol).append(rows.size()).append("\"/>");
            }

            if (requiredCount > 0 && rows.size() > 1) {
                String range = columnLetter(requiredStart) + "2:" + columnLetter(requiredStart + requiredCount - 1) + rows.size();
                sb.append("<conditionalFormatting sqref=\"").append(range)
                        .append("\"><cfRule type=\"expression\" dxfId=\"0\" priority=\"1\"><formula>")
                        .append(columnLetter(requiredStart)).append("2&lt;&gt;\"\"</formula></cfRule></conditionalFormatting>");
            }
            // 5. dataValidations (dropdown lists for HR columns)
            if (!dropdowns.isEmpty()) {
                sb.append("<dataValidations count=\"").append(dropdowns.size()).append("\">");
                for (var dd : dropdowns) {
                    String col = columnLetter(dd.colIndex());
                    String sqref = col + dd.firstRow() + ":" + col + dd.lastRow();
                    String formula = "\"" + String.join(",", dd.options()) + "\"";
                    sb.append("<dataValidation type=\"list\" allowBlank=\"1\" showInputMessage=\"1\" showErrorMessage=\"1\" errorTitle=\"Lựa chọn chưa hợp lệ\" error=\"Chọn một giá trị trong danh sách.\" sqref=\"")
                            .append(sqref).append("\"><formula1>").append(xmlText(formula)).append("</formula1></dataValidation>");
                }
                sb.append("</dataValidations>");
            }

            if (!links.isEmpty()) {
                sb.append("<hyperlinks>");
                links.forEach((cell,title) -> sb.append("<hyperlink ref=\"").append(xmlAttr(cell))
                        .append("\" location=\"'").append(xmlAttr(title.replace("'","''")))
                        .append("'!A1\" tooltip=\"Mở trang đánh giá\"/>"));
                sb.append("</hyperlinks>");
            }
            sb.append("</worksheet>");
            return sb.toString();
        }

        private Double estimateRowHeight(List<CellSpec> cells) {
            int maxLines = 1;
            for (int c = 0; c < cells.size(); c++) {
                boolean hidden = c < columns.size() && columns.get(c).hidden();
                if (hidden) continue;
                String text = cells.get(c).text();
                if (text == null || text.isEmpty()) continue;
                double width = c < columns.size() ? columns.get(c).width() : 24.0;
                double charsPerLine = Math.max(8.0, width - 2.0);
                int cellLines = 0;
                int start = 0;
                for (int i = 0; i <= text.length(); i++) {
                    if (i == text.length() || text.charAt(i) == '\n') {
                        int segLen = i - start;
                        cellLines += Math.max(1, (int) Math.ceil(segLen / charsPerLine));
                        start = i + 1;
                    }
                }
                if (cellLines > maxLines) maxLines = cellLines;
            }
            double estimated = Math.min(300.0, Math.max(24.0, maxLines * 16.0 + 10.0));
            return Math.round(estimated * 10.0) / 10.0;
        }
    }

    public record ColumnSpec(double width, boolean hidden) {
        public static ColumnSpec visible(double width) { return new ColumnSpec(width, false); }
        public static ColumnSpec hidden(double width) { return new ColumnSpec(width, true); }
    }

    public record CellSpec(String text, Number number, String formula, int style) {
        public static CellSpec str(String text, int style) { return new CellSpec(text, null, null, style); }
        public static CellSpec num(Number number, int style) { return new CellSpec(null, number, null, style); }
        public static CellSpec formula(String formula, int style) { return new CellSpec(null, null, formula, style); }
    }

    private record RowSpec(List<CellSpec> cells, Double height) {}
    private record DropdownSpec(int colIndex, int firstRow, int lastRow, List<String> options) {}
}

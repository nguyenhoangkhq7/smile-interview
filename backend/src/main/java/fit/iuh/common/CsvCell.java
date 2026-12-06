package fit.iuh.common;

public final class CsvCell {
    private CsvCell() {}

    public static String text(String value) {
        return text(value, true);
    }

    public static String rawText(String value) {
        return text(value, false);
    }

    public static String text(String value, boolean excelSafe) {
        if (value == null) return "\"\"";
        String output = value;
        if (excelSafe) {
            String start = output.stripLeading();
            if ((!start.isEmpty() && "=+-@＝＋－＠".indexOf(start.charAt(0)) >= 0)
                    || output.startsWith("\t") || output.startsWith("\r") || output.startsWith("\n")) {
                output = "'" + output;
            }
        }
        return "\"" + output.replace("\"", "\"\"") + "\"";
    }
}

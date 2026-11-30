package fit.iuh.exception;

public class DocumentValidationException extends RuntimeException {
    private final String field;
    private final String errorCode;

    public DocumentValidationException(String field, String errorCode, String message) {
        super(message);
        this.field = field;
        this.errorCode = errorCode;
    }

    public String getField() { return field; }
    public String getErrorCode() { return errorCode; }
}

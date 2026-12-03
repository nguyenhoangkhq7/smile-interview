package fit.iuh.exception;

import org.springframework.http.HttpStatus;

public class DocumentValidationException extends RuntimeException {
    private final String field;
    private final String errorCode;
    private final HttpStatus status;

    public DocumentValidationException(String field, String errorCode, String message) {
        this(field, errorCode, message, HttpStatus.UNPROCESSABLE_CONTENT);
    }

    public DocumentValidationException(String field, String errorCode, String message, HttpStatus status) {
        super(message);
        this.field = field;
        this.errorCode = errorCode;
        this.status = status;
    }

    public String getField() { return field; }
    public String getErrorCode() { return errorCode; }
    public HttpStatus getStatus() { return status; }
}

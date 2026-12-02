package fit.iuh.modules.study.drill;

import org.springframework.http.ProblemDetail;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.server.ResponseStatusException;

@RestControllerAdvice(assignableTypes = {DrillController.class, DrillManagementController.class})
class DrillErrors {
    @ExceptionHandler(ResponseStatusException.class)
    ProblemDetail response(ResponseStatusException exception) {
        return ProblemDetail.forStatusAndDetail(exception.getStatusCode(), exception.getReason());
    }
}

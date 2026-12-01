package fit.iuh.modules.session.dto;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class CreateSessionRequest {

    private UUID id;
    private String roleTitle;
    private String interactionMode;
    private String status;
    private UUID resumeId;
    private UUID jdId;
    private Integer userRating;
    private String userFeedbackText;
}

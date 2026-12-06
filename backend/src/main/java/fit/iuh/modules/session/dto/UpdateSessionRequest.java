package fit.iuh.modules.session.dto;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.Instant;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class UpdateSessionRequest {

    private String roleTitle;
    private String status;
    private Integer userRating;
    private String userFeedbackText;
    private Instant endedAt;
}

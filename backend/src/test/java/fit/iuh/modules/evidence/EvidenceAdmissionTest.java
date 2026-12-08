package fit.iuh.modules.evidence;

import fit.iuh.modules.admin.aipolicy.dto.AiPolicyDtos;
import fit.iuh.modules.admin.aipolicy.service.AiPolicyConfigService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class EvidenceAdmissionTest {
    private EvidenceAdmission admission;

    @BeforeEach
    void setUp() {
        AiPolicyConfigService configuration = mock(AiPolicyConfigService.class);
        when(configuration.policy()).thenReturn(
                new AiPolicyDtos.Policy(0.7, 2, 0.2, 2, true, 40, 7200, 8, true, false, 10));
        admission = new EvidenceAdmission(configuration, mock(JdbcTemplate.class));
    }

    @Test
    void rejectsRegularInterviewBelowMinimumDurationOrQuestions() {
        var shortDuration = new EvidenceDtos.Config("MIXED", null, 3, 540, 3);
        var tooFewQuestions = new EvidenceDtos.Config("MIXED", null, 2, 600, 2);

        assertThatThrownBy(() -> admission.check(shortDuration))
                .isInstanceOf(ResponseStatusException.class)
                .extracting(e -> ((ResponseStatusException) e).getStatusCode())
                .isEqualTo(HttpStatus.UNPROCESSABLE_ENTITY);

        assertThatThrownBy(() -> admission.check(tooFewQuestions))
                .isInstanceOf(ResponseStatusException.class)
                .extracting(e -> ((ResponseStatusException) e).getStatusCode())
                .isEqualTo(HttpStatus.UNPROCESSABLE_ENTITY);
    }

    @Test
    void allowsRegularInterviewAtMinimumAndRecheckBelowTenMinutes() {
        var minRegular = new EvidenceDtos.Config("MIXED", null, 3, 600, 3);
        var recheck = new EvidenceDtos.Config(null, null, 3, 300, 3, "TEXT", new EvidenceDtos.ChecklistRef(1L, 2L));

        assertThatCode(() -> admission.check(minRegular)).doesNotThrowAnyException();
        assertThatCode(() -> admission.check(recheck)).doesNotThrowAnyException();
    }
}

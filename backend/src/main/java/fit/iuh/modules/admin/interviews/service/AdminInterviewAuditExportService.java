package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.MissingNode;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository.AuditRow;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository.AuditSelection;
import fit.iuh.modules.application.ProfileRubricSyncService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.io.BufferedWriter;
import java.io.IOException;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Objects;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class AdminInterviewAuditExportService {
    private final AdminInterviewRepository interviews;
    private final ProfileRubricSyncService rubricSync;
    private final InterviewAuditLog audit;
    private final ObjectMapper json;

    @FunctionalInterface
    public interface Download {
        OutputStream open() throws IOException;
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public void export(InterviewAuditRequest request, UUID actor, Download download) throws IOException {
        var selection = interviews.selectAuditSessions(request);
        if (request.id() != null && selection.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy phiên phỏng vấn.");
        }
        // Keep the count and data on one snapshot while the audit commits on a separate connection.
        audit.record(actor, request, selection);
        var ids = selection.stream().filter(item -> item.rowCount() > 0).map(AuditSelection::id).toList();
        var rows = interviews.auditRows(ids, request);
        var writer = new BufferedWriter(new OutputStreamWriter(download.open(), StandardCharsets.UTF_8));
        var csv = new InterviewAuditCsv(writer, request);
        csv.writeHeader();
        if (request.dataset() == InterviewAuditRequest.Dataset.TURNS) writeTurns(csv, rows);
        else writeAnalysis(csv, rows);
        writer.flush();
    }

    private void writeTurns(InterviewAuditCsv csv, List<AuditRow> rows) throws IOException {
        for (var row : rows) {
            var turns = InterviewAuditTurns.from(readJson(row.publicJson()), readJson(row.blueprintJson()));
            csv.writeTurns(row, readJson(row.configJson()), turns);
        }
    }

    private void writeAnalysis(InterviewAuditCsv csv, List<AuditRow> rows) throws IOException {
        var ids = rows.stream().map(row -> row.session().profileId()).filter(Objects::nonNull).distinct().toList();
        var skillsByProfile = rubricSync.reconstructSkillsByProfile(ids);
        for (var row : rows) {
            var skills = skillsByProfile.get(row.session().profileId());
            if (skills != null) csv.writeAnalysis(row, skills);
        }
    }

    private JsonNode readJson(String value) {
        if (value == null) return MissingNode.getInstance();
        try {
            return json.readTree(value);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("Cannot decode interview audit data", ex);
        }
    }
}

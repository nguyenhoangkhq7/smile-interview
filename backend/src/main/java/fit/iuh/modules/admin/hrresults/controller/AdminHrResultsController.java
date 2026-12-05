package fit.iuh.modules.admin.hrresults.controller;

import fit.iuh.modules.admin.hrresults.dto.AdminHrResultsDtos.HrResultsResponse;
import fit.iuh.modules.admin.hrresults.service.AdminHrResultsService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.nio.charset.StandardCharsets;

@RestController
@RequestMapping("/api/v1/admin/hr-results")
@RequiredArgsConstructor
public class AdminHrResultsController {
    private final AdminHrResultsService service;

    @GetMapping
    public ResponseEntity<HrResultsResponse> overview() {
        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .body(service.overview());
    }

    @GetMapping(value = "/export", produces = "text/csv")
    public ResponseEntity<byte[]> exportCsv() {
        byte[] csv = service.exportEvaluationsCsv().getBytes(StandardCharsets.UTF_8);
        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .contentType(new MediaType("text", "csv", StandardCharsets.UTF_8))
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"hr-ai-evaluations.csv\"")
                .body(csv);
    }
}

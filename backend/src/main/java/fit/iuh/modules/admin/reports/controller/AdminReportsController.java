package fit.iuh.modules.admin.reports.controller;

import fit.iuh.modules.admin.overview.model.OverviewRange;
import fit.iuh.modules.admin.reports.dto.AdminReportsDtos.Report;
import fit.iuh.modules.admin.reports.service.AdminReportsService;
import fit.iuh.modules.auth.entity.User;
import lombok.RequiredArgsConstructor;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;

@RestController
@RequestMapping("/api/v1/admin/reports")
@RequiredArgsConstructor
public class AdminReportsController {
    private final AdminReportsService service;

    @GetMapping
    public ResponseEntity<Report> report(@RequestParam(defaultValue = "30d") String range) {
        OverviewRange selected = parseRange(range);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(service.generate(selected));
    }

    @GetMapping(value = "/export", produces = "text/csv")
    public ResponseEntity<byte[]> export(@RequestParam(defaultValue = "30d") String range,
                                         @AuthenticationPrincipal User actor) {
        OverviewRange selected = parseRange(range);
        byte[] csv = service.exportCsv(selected, actor == null ? null : actor.getId()).getBytes(StandardCharsets.UTF_8);
        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .contentType(new MediaType("text", "csv", StandardCharsets.UTF_8))
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"smile-interview-report-" + selected.key() + ".csv\"")
                .body(csv);
    }

    private static OverviewRange parseRange(String range) {
        return OverviewRange.fromKey(range).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.BAD_REQUEST, "range must be one of 7d, 30d, 90d, all"));
    }
}

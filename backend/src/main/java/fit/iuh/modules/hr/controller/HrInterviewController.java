package fit.iuh.modules.hr.controller;

import fit.iuh.modules.hr.dto.HrInterviewDtos.Snapshot;
import fit.iuh.modules.hr.service.HrInterviewService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.UUID;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/hr/cases/{profileId}/interview-monitor")
public class HrInterviewController {
    private final HrInterviewService interviews;

    @GetMapping
    public ResponseEntity<Snapshot> read(@PathVariable UUID profileId, @RequestParam(required = false) String revision) {
        var snapshot = interviews.read(profileId, revision);
        return snapshot == null
                ? ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build()
                : ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(snapshot);
    }
}

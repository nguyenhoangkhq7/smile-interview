package fit.iuh.modules.admin.interviews.controller;

import fit.iuh.modules.admin.interviews.service.HrBatchService;
import fit.iuh.modules.admin.interviews.service.HrBatchService.*;
import fit.iuh.modules.admin.interviews.service.HrReviewAccess;
import fit.iuh.modules.auth.entity.User;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.time.LocalDate;
import java.util.*;

@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1")
public class HrBatchController {
    private final HrBatchService batches;
    private final HrReviewAccess access;
    private static final String ADMIN = "/admin/hr-batches";
    private static final String PUBLIC = "/hr-review/{id}";

    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<?> error(ResponseStatusException e) {
        return ResponseEntity.status(e.getStatusCode()).body(Map.of("message",Objects.toString(e.getReason(),"Yêu cầu không hợp lệ.")));
    }

    @GetMapping(ADMIN)
    public List<Map<String,Object>> list() { return batches.list(); }

    @GetMapping(value=ADMIN+"/report",produces=MediaType.APPLICATION_JSON_VALUE)
    public String report(@RequestParam(required=false) UUID id) { return batches.report(id); }

    @PostMapping(ADMIN+"/preview")
    public Preview preview(@Valid @RequestBody Create body, @AuthenticationPrincipal User user) throws IOException {
        return batches.preview(body,user.getId());
    }

    public record Command(String action, LocalDate date) {}
    @PostMapping(ADMIN+"/{id}/manage")
    public Map<String,String> manage(@PathVariable UUID id, @RequestBody Command body, @AuthenticationPrincipal User user) {
        return Map.of("key",batches.manage(id,body.action(),body.date(),user.getId()));
    }

    public record Challenge(String link, String code) {}
    @PostMapping(PUBLIC+"/otp")
    public void otp(@PathVariable UUID id, @RequestBody Challenge body) {
        access.send(id,body.link());
    }

    @PostMapping(PUBLIC+"/verify")
    public Map<String,String> verify(@PathVariable UUID id, @RequestBody Challenge body) {
        return Map.of("key",access.verify(id,body.link(),body.code()));
    }

    @GetMapping(PUBLIC)
    public Map<String,Object> info(@PathVariable UUID id,@RequestHeader("X-HR-Key") String key) {
        return batches.info(id,key);
    }

    @GetMapping(ADMIN+"/{id}/download")
    public ResponseEntity<byte[]> adminDownload(@PathVariable UUID id,@AuthenticationPrincipal User user,
                                               @RequestParam(defaultValue="false") boolean documents,
                                            @RequestParam(defaultValue="false") boolean filled) throws IOException {
        return download(id,new Caller(user.getId(),null),documents,filled);
    }

    @GetMapping(PUBLIC+"/download")
    public ResponseEntity<byte[]> hrDownload(@PathVariable UUID id,@RequestHeader("X-HR-Key") String key,
                                            @RequestParam(defaultValue="false") boolean documents,
                                            @RequestParam(defaultValue="false") boolean filled) throws IOException {
        return download(id,new Caller(null,key),documents,filled);
    }

    private ResponseEntity<byte[]> download(UUID id, Caller caller, boolean docs, boolean filled) throws IOException {
        String mime = docs ? "application/zip" : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=HR-"+id+(docs?".zip":".xlsx"))
                .contentType(MediaType.parseMediaType(mime)).body(batches.download(id,caller,docs,filled));
    }

    @PostMapping(ADMIN+"/{id}/submit")
    public Validation adminSubmit(@PathVariable UUID id, @AuthenticationPrincipal User user, @RequestParam MultipartFile file,
                                  @RequestParam String mode, @RequestParam int revision) throws IOException {
        return batches.submit(id,new Caller(user.getId(),null),file,mode,revision);
    }

    @PostMapping(PUBLIC+"/submit")
    public Validation hrSubmit(@PathVariable UUID id,@RequestHeader("X-HR-Key") String key, @RequestParam MultipartFile file,
                               @RequestParam String mode,@RequestParam int revision) throws IOException {
        return batches.submit(id,new Caller(null,key),file,mode,revision);
    }
}

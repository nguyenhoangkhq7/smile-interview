package fit.iuh.modules.session.controller;

import fit.iuh.modules.session.service.DocumentContentValidator;
import fit.iuh.modules.session.service.DocumentContentValidator.Kind;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/v1/documents")
@RequiredArgsConstructor
public class DocumentValidationController {
    private final DocumentContentValidator validator;

    @PostMapping(value = "/validate", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<Void> validate(@RequestParam Kind kind, @RequestParam("file") MultipartFile file) {
        validator.extractAndValidate(file, kind);
        return ResponseEntity.noContent().build();
    }
}

package fit.iuh.common.service;

import fit.iuh.common.storage.ManagedCvRegistry;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.util.UriUtils;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;

import java.util.UUID;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

@Slf4j
@Service
@RequiredArgsConstructor
public class S3StorageService {

    private final S3Client s3Client;
    private final ManagedCvRegistry managedCvRegistry;

    @Value("${aws.s3.bucket:smile-interview}")
    private String bucketName;

    @Value("${aws.region:ap-southeast-1}")
    private String region;

    public String storeDocument(UUID userId, boolean resume, MultipartFile file) {
        String folder = resume ? "resumes" : "jds";
        String supplied = java.util.Objects.toString(file.getOriginalFilename(), "document");
        String name = supplied.replaceAll("^.*[/\\\\]", "").replaceAll("[^\\p{L}\\p{N}._ -]", "_");
        String stem = name.replaceFirst("\\.[^.]*$", "");
        stem = stem.isBlank() ? "document" : stem.substring(0, Math.min(100, stem.length()));
        String extension = name.toLowerCase(java.util.Locale.ROOT).endsWith(".pdf")
                || "application/pdf".equals(file.getContentType()) ? ".pdf" : ".txt";
        String filename = stem + extension;
        String location = folder + "/" + userId + "/" + UUID.randomUUID();
        try {
            byte[] bytes = file.getBytes();
            try {
                return uploadFile(location + "/" + filename, bytes, extension.equals(".pdf") ? "application/pdf" : "text/plain");
            } catch (software.amazon.awssdk.core.exception.SdkException e) {
                log.warn("Document storage unavailable, using local upload directory ({})", e.getClass().getSimpleName());
                Path directory = Files.createDirectories(Path.of("uploads", location));
                Files.write(directory.resolve(filename), bytes, java.nio.file.StandardOpenOption.CREATE_NEW);
                return "/uploads/" + location + "/" + UriUtils.encodePathSegment(filename, StandardCharsets.UTF_8);
            }
        } catch (IOException e) {
            throw new UncheckedIOException("Could not store uploaded document", e);
        }
    }

    /**
     * Uploads file content to the configured Amazon S3 bucket.
     *
     * @param key S3 object key (e.g. "cvs/session-123.pdf" or "audio/turn-1.webm")
     * @param content File bytes
     * @param contentType MIME type of the file
     * @return Public S3 HTTPS URL of the uploaded file
     */
    public String uploadFile(String key, byte[] content, String contentType) {
        UUID managedId = key.startsWith("resumes/") ? UUID.randomUUID() : null;
        if (managedId != null) key = ManagedCvRegistry.PREFIX + managedId;
        log.info("[S3StorageService] Uploading file to bucket={}, key={}, size={} bytes", bucketName, key, content.length);
        PutObjectRequest putRequest = PutObjectRequest.builder()
                .bucket(bucketName)
                .key(key)
                .contentType(contentType != null ? contentType : "application/octet-stream")
                .build();

        var uploaded = s3Client.putObject(putRequest, RequestBody.fromBytes(content));
        if (managedId != null) managedCvRegistry.recordUpload(managedId, bucketName, uploaded.eTag());
        String fileUrl = String.format("https://%s.s3.%s.amazonaws.com/%s", bucketName, region, key);
        log.info("[S3StorageService] Successfully uploaded to: {}", fileUrl);
        return fileUrl;
    }
}

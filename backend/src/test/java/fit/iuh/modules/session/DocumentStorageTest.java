package fit.iuh.modules.session;

import fit.iuh.common.service.S3StorageService;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockMultipartFile;
import software.amazon.awssdk.core.exception.SdkClientException;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;

import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class DocumentStorageTest {
    @Test
    void failedUploadReturnsAReadableCopyOfTheSubmittedBytes() throws Exception {
        var s3 = mock(S3Client.class);
        when(s3.putObject(any(PutObjectRequest.class), any(RequestBody.class)))
                .thenThrow(SdkClientException.create("offline"));
        var store = new S3StorageService(s3, null);
        var owner = UUID.randomUUID();
        var file = new MockMultipartFile("cv", "../résumé 1.pdf", "application/pdf", new byte[]{1, 2, 3});
        String url = store.storeDocument(owner, true, file);
        assertTrue(url.startsWith("/uploads/resumes/" + owner + "/"));
        Path stored = Path.of(URI.create(url).getPath().substring(1));
        try {
            assertEquals("résumé 1.pdf", stored.getFileName().toString());
            assertArrayEquals(file.getBytes(), Files.readAllBytes(stored));
        } finally {
            Files.deleteIfExists(stored);
            Files.deleteIfExists(stored.getParent());
            Files.deleteIfExists(stored.getParent().getParent());
        }
    }
}

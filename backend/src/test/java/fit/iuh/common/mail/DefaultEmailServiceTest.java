package fit.iuh.common.mail;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.test.util.ReflectionTestUtils;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;

class DefaultEmailServiceTest {

    private final ObjectMapper objectMapper = new ObjectMapper();

    @Test
    @SuppressWarnings("unchecked")
    void sendsRegistrationOtpWithRegistrationSubjectViaExistingProvider() throws Exception {
        AtomicReference<String> capturedBody = new AtomicReference<>();
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/emails", exchange -> {
            capturedBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            byte[] response = "{\"id\":\"registration-test\"}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, response.length);
            exchange.getResponseBody().write(response);
            exchange.close();
        });
        server.start();
        try {
            DefaultEmailService service = new DefaultEmailService(objectMapper, mock(ObjectProvider.class));
            ReflectionTestUtils.setField(service, "provider", "resend");
            ReflectionTestUtils.setField(service, "fromEmail", "no-reply@smile.test");
            ReflectionTestUtils.setField(service, "resendApiKey", "test-only-key");
            ReflectionTestUtils.setField(service, "resendApiUrl",
                    "http://127.0.0.1:" + server.getAddress().getPort() + "/emails");
            service.sendRegistrationOtp("new@smile.test", "012345", 5);
            JsonNode payload = objectMapper.readTree(capturedBody.get());
            assertThat(payload.path("subject").asText()).contains("đăng ký");
            assertThat(org.springframework.web.util.HtmlUtils.htmlUnescape(payload.path("html").asText()))
                    .contains("012345").contains("5 phút");
            assertThat(payload.path("text").asText()).contains("đăng ký").contains("012345");
        } finally {
            server.stop(0);
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void sendsPasswordResetOtpViaResendApi() throws Exception {
        AtomicReference<String> authHeader = new AtomicReference<>();
        AtomicReference<String> capturedBody = new AtomicReference<>();

        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/emails", exchange -> {
            authHeader.set(exchange.getRequestHeaders().getFirst("Authorization"));
            capturedBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            byte[] response = "{\"id\":\"re_msg_123\"}".getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(200, response.length);
            exchange.getResponseBody().write(response);
            exchange.close();
        });
        server.start();

        try {
            ObjectProvider<JavaMailSender> emptyProvider = mock(ObjectProvider.class);
            DefaultEmailService service = new DefaultEmailService(objectMapper, emptyProvider);
            ReflectionTestUtils.setField(service, "provider", "resend");
            ReflectionTestUtils.setField(service, "fromEmail", "no-reply@smile.test");
            ReflectionTestUtils.setField(service, "fromName", "Smile Interview");
            ReflectionTestUtils.setField(service, "resendApiKey", "re_test_key_123");
            ReflectionTestUtils.setField(service, "resendApiUrl",
                    "http://127.0.0.1:" + server.getAddress().getPort() + "/emails");

            service.sendPasswordResetOtp("user@smile.test", "Dong Cao", "654321", 5);

            assertThat(authHeader.get()).isEqualTo("Bearer re_test_key_123");
            JsonNode payload = objectMapper.readTree(capturedBody.get());
            assertThat(payload.path("from").asText()).isEqualTo("Smile Interview <no-reply@smile.test>");
            assertThat(payload.path("to").get(0).asText()).isEqualTo("user@smile.test");
            assertThat(payload.path("subject").asText()).contains("Smile Interview");
            assertThat(payload.path("html").asText()).contains("654321").contains("Dong Cao");
            assertThat(payload.path("text").asText()).contains("654321");
        } finally {
            server.stop(0);
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void throwsWhenResendReturnsNon2xx() throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/emails", exchange -> {
            byte[] response = "{\"statusCode\":403,\"message\":\"Domain not verified\"}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(403, response.length);
            exchange.getResponseBody().write(response);
            exchange.close();
        });
        server.start();

        try {
            ObjectProvider<JavaMailSender> emptyProvider = mock(ObjectProvider.class);
            DefaultEmailService service = new DefaultEmailService(objectMapper, emptyProvider);
            ReflectionTestUtils.setField(service, "provider", "resend");
            ReflectionTestUtils.setField(service, "fromEmail", "no-reply@smile.test");
            ReflectionTestUtils.setField(service, "fromName", "Smile Interview");
            ReflectionTestUtils.setField(service, "resendApiKey", "re_test_key_123");
            ReflectionTestUtils.setField(service, "resendApiUrl",
                    "http://127.0.0.1:" + server.getAddress().getPort() + "/emails");

            assertThatThrownBy(() -> service.sendPasswordResetOtp("user@smile.test", "Dong", "123456", 5))
                    .isInstanceOf(IllegalStateException.class)
                    .hasMessageContaining("403");
        } finally {
            server.stop(0);
        }
    }
}

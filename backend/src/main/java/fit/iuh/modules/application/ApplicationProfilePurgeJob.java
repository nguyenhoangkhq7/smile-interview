package fit.iuh.modules.application;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.temporal.ChronoUnit;

@Component
@RequiredArgsConstructor
@Slf4j
public class ApplicationProfilePurgeJob {
    private final ApplicationProfileRepository profiles;

    @Scheduled(fixedDelayString = "${app.application-profile.purge-ms:3600000}")
    @Transactional
    public void purgeExpiredProfiles() {
        var expired = profiles.findExpired(Instant.now().minus(30, ChronoUnit.DAYS));
        if (expired.isEmpty()) return;

        profiles.deleteByIds(expired.stream().map(ApplicationProfile::getId).toList());
        log.info("Permanently deleted {} expired application profiles", expired.size());
    }
}

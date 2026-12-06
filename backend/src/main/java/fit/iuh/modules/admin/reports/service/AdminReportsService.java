package fit.iuh.modules.admin.reports.service;

import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.admin.overview.model.OverviewRange;
import fit.iuh.modules.admin.reports.dto.AdminReportsDtos.*;
import fit.iuh.modules.admin.reports.repository.AdminReportsRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
public class AdminReportsService {
    private static final ZoneId REPORT_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");
    private final AdminReportsRepository repository;
    private final AdminAuditService audit;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Report generate(OverviewRange range) {
        var window = range.window(LocalDate.now(REPORT_ZONE));

        var funnelCounts = repository.funnel(window, REPORT_ZONE);
        long base = funnelCounts.registered();
        var funnel = List.of(
                new FunnelStep("REGISTERED", "Đăng ký tài khoản", funnelCounts.registered(),
                        base > 0 ? 100.0 : null),
                new FunnelStep("PROFILE_CREATED", "Tạo hồ sơ CV–JD", funnelCounts.profiled(),
                        ratio(funnelCounts.profiled(), base)),
                new FunnelStep("INTERVIEWED", "Tham gia phỏng vấn", funnelCounts.interviewed(),
                        ratio(funnelCounts.interviewed(), base)),
                new FunnelStep("STUDY_PLAN", "Tạo lộ trình ôn tập", funnelCounts.planned(),
                        ratio(funnelCounts.planned(), base)),
                new FunnelStep("PRACTICED", "Hoàn thành đầu việc ôn tập", funnelCounts.practiced(),
                        ratio(funnelCounts.practiced(), base)),
                new FunnelStep("REINTERVIEWED", "Hoàn thành phiên kiểm chứng", funnelCounts.reinterviewed(),
                        ratio(funnelCounts.reinterviewed(), base))
        );

        var r = repository.readiness(window, REPORT_ZONE);
        long scored = r.scoredSessions();
        var histogram = List.of(
                new ScoreBucket("Dưới 40%", r.low(), pct(r.low(), scored)),
                new ScoreBucket("40% – 59%", r.mid(), pct(r.mid(), scored)),
                new ScoreBucket("60% – 79%", r.good(), pct(r.good(), scored)),
                new ScoreBucket("80% – 100%", r.high(), pct(r.high(), scored))
        );
        var readiness = new ReadinessImpact(
                round1(r.avgReadiness()),
                scored,
                r.retakeProfiles(),
                round1(r.firstAvg()),
                round1(r.latestAvg()),
                round1(r.avgDelta()),
                r.improvedProfiles(),
                histogram
        );

        var sp = repository.studyPlanSummary(window, REPORT_ZONE);
        var studyPlans = new StudyPlanInsights(
                sp.totalPlans(),
                sp.totalTasks(),
                sp.doneTasks(),
                sp.totalTasks() > 0 ? round1(sp.doneTasks() * 100.0 / sp.totalTasks()) : null
        );

        Double avgDuration = repository.averageInterviewDuration(window, REPORT_ZONE);
        Map<String, AdminReportsRepository.ModeRow> modeMap = repository.modeComparison(window, REPORT_ZONE).stream()
                .collect(Collectors.toMap(AdminReportsRepository.ModeRow::mode, Function.identity()));
        var modeComparison = List.of("TEXT", "VOICE").stream().map(mode -> {
            var m = modeMap.get(mode);
            if (m == null) {
                return new ModeComparison(mode, 0, 0, null, null, null);
            }
            return new ModeComparison(
                    mode,
                    m.sessions(),
                    m.completed(),
                    m.sessions() > 0 ? round1(m.completed() * 100.0 / m.sessions()) : null,
                    round1(m.avgReadiness()),
                    round1(m.avgDuration())
            );
        }).toList();
        var quality = new QualityStats(round1(avgDuration), modeComparison);

        var sla = repository.aiSla(window, REPORT_ZONE);
        long failedTotal = sla.failedJobs();
        var failures = repository.failureCodes(window, REPORT_ZONE).stream()
                .map(f -> new FailureStat(f.code(), f.count(), pct(f.count(), failedTotal)))
                .toList();
        var aiSla = new AiSlaStats(
                sla.totalJobs(),
                sla.succeededJobs(),
                failedTotal,
                sla.degradedJobs(),
                sla.totalJobs() > 0 ? round1(sla.succeededJobs() * 100.0 / sla.totalJobs()) : null,
                sla.succeededJobs() > 0 ? round1(sla.degradedJobs() * 100.0 / sla.succeededJobs()) : null,
                round1(sla.avgSec()),
                round1(sla.p95Sec()),
                failures
        );

        return new Report(range.key(), Instant.now(), funnel, readiness, studyPlans, quality, aiSla);
    }

    @Transactional
    public String exportCsv(OverviewRange range, UUID actorId) {
        var report = generate(range);
        if (actorId != null) {
            audit.record(actorId, AuditAction.EXPORT_REPORTS, range.key(),
                    "Xuất báo cáo tổng hợp CSV kỳ " + range.key() + ".",
                    List.of(), Map.of("range", range.key()));
        }
        return AdminReportsCsv.format(report);
    }

    private static Double ratio(long count, long base) {
        if (base <= 0) return null;
        return round1(count * 100.0 / base);
    }

    private static double pct(long count, long total) {
        if (total <= 0) return 0.0;
        return Math.round(count * 1000.0 / total) / 10.0;
    }

    private static Double round1(Double value) {
        return value == null ? null : Math.round(value * 10.0) / 10.0;
    }
}

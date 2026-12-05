package fit.iuh.modules.admin.reports.service;

import fit.iuh.modules.admin.reports.dto.AdminReportsDtos.Report;

import static fit.iuh.common.CsvCell.text;

final class AdminReportsCsv {
    private AdminReportsCsv() {}

    static String format(Report report) {
        var sb = new StringBuilder("\uFEFF");
        row(sb, "Nhóm báo cáo", "Chỉ số / Hạng mục", "Giá trị", "Ghi chú / Tỷ lệ");
        row(sb, "Thông tin chung", "Kỳ thống kê", report.range(), "Thời điểm xuất (UTC): " + report.generatedAt());

        for (var step : report.funnel()) {
            row(sb, "Phễu hành trình ứng viên", step.label(), String.valueOf(step.users()),
                    step.conversionRate() == null ? "—" : step.conversionRate() + "%");
        }

        var r = report.readiness();
        row(sb, "Hiệu quả sẵn sàng", "Điểm sẵn sàng trung bình", fmt(r.avgReadiness(), "%"),
                r.scoredSessions() + " phiên có điểm");
        row(sb, "Hiệu quả sẵn sàng", "Điểm lần đầu vs lần gần nhất",
                fmt(r.firstAttemptAvg(), "%") + " -> " + fmt(r.latestAttemptAvg(), "%"),
                "Chênh lệch: " + fmtSigned(r.avgDelta(), "%") + " (" + r.improvedProfiles() + "/" + r.retakeProfiles() + " hồ sơ tiến bộ)");
        for (var b : r.histogram()) {
            row(sb, "Phân bố điểm sẵn sàng", b.label(), String.valueOf(b.count()), b.percentage() + "%");
        }

        var d = report.drills();
        row(sb, "Ôn tập & Luyện ngay", "Lượt luyện ngay (đã nộp / tổng)",
                d.submittedAttempts() + " / " + d.totalAttempts(),
                "Độ chính xác: " + fmt(d.accuracyRate(), "%"));
        row(sb, "Ôn tập & Luyện ngay", "Đầu việc ôn tập hoàn thành",
                d.studyTasksDone() + " / " + d.studyTasksTotal(),
                fmt(d.taskCompletionRate(), "%"));
        for (var s : d.topSkills()) {
            row(sb, "Top kỹ năng Luyện ngay", s.skill(), s.attempts() + " lượt",
                    "Độ chính xác: " + fmt(s.accuracyRate(), "%"));
        }

        var q = report.quality();
        row(sb, "Chất lượng AI (HR đánh giá)", "Điểm trung bình AI (1-5)", fmt(q.avgHrScore(), " / 5"),
                q.hrEvaluations() + " lượt HR đánh giá");
        row(sb, "Chất lượng phỏng vấn", "Thời lượng trung bình phiên", fmt(q.avgDurationSeconds(), " giây"), "");
        for (var hs : q.hrStageScores()) {
            row(sb, "Điểm HR theo giai đoạn AI", hs.label(), fmt(hs.avgScore(), " / 5"),
                    hs.count() + " lượt đánh giá");
        }
        for (var m : q.modeComparison()) {
            row(sb, "So sánh Text vs Voice", m.mode(), m.sessions() + " phiên",
                    "Hoàn thành: " + fmt(m.completionRate(), "%") + " | Sẵn sàng: " + fmt(m.avgReadiness(), "%")
                            + " | Thời lượng: " + fmt(m.avgDurationSeconds(), "s"));
        }

        var sla = report.aiSla();
        row(sb, "Vận hành & SLA AI", "Tổng Skill Gap Jobs", String.valueOf(sla.totalJobs()),
                "Thành công: " + fmt(sla.successRate(), "%") + " | Suy giảm: " + fmt(sla.degradedRate(), "%"));
        row(sb, "Vận hành & SLA AI", "Thời gian xử lý TB / P95",
                fmt(sla.avgProcessingSeconds(), "s") + " / " + fmt(sla.p95ProcessingSeconds(), "s"), "");
        for (var f : sla.failureCodes()) {
            row(sb, "Phân bố mã lỗi AI", f.code(), String.valueOf(f.count()), f.percentage() + "%");
        }

        return sb.toString();
    }

    private static void row(StringBuilder sb, String a, String b, String c, String d) {
        sb.append(text(a)).append(',').append(text(b)).append(',').append(text(c)).append(',').append(text(d)).append("\r\n");
    }

    private static String fmt(Double value, String suffix) {
        return value == null ? "—" : value + suffix;
    }

    private static String fmtSigned(Double value, String suffix) {
        if (value == null) return "—";
        return (value > 0 ? "+" : "") + value + suffix;
    }
}

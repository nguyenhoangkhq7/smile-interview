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
            row(sb, "Phễu hành trình ứng viên (Cohort)", step.label(), String.valueOf(step.users()),
                    step.conversionRate() == null ? "—" : step.conversionRate() + "%");
        }

        var r = report.readiness();
        row(sb, "Hiệu quả sẵn sàng", "Điểm sẵn sàng trung bình", fmt(r.avgReadiness(), "%"),
                r.scoredSessions() + " phiên có điểm");
        row(sb, "Hiệu quả sẵn sàng", "Điểm lần đầu vs lần gần nhất",
                fmt(r.firstAttemptAvg(), "%") + " -> " + fmt(r.latestAttemptAvg(), "%"),
                "Chênh lệch: " + fmtSigned(r.avgDelta(), " điểm phần trăm")
                        + " (" + r.improvedProfiles() + "/" + r.retakeProfiles() + " hồ sơ tiến bộ)");
        for (var b : r.histogram()) {
            row(sb, "Phân bố điểm sẵn sàng", b.label(), String.valueOf(b.count()), b.percentage() + "%");
        }

        var sp = report.studyPlans();
        row(sb, "Kế hoạch ôn tập", "Số lộ trình ôn tập tạo mới", String.valueOf(sp.totalPlans()), "");
        row(sb, "Kế hoạch ôn tập", "Đầu việc ôn tập hoàn thành",
                sp.studyTasksDone() + " / " + sp.studyTasksTotal(),
                fmt(sp.taskCompletionRate(), "%"));

        var q = report.quality();
        row(sb, "Chất lượng phỏng vấn", "Thời lượng trung bình phiên", fmt(q.avgDurationSeconds(), " giây"), "");
        for (var m : q.modeComparison()) {
            row(sb, "So sánh Text vs Voice", m.mode(), m.sessions() + " phiên",
                    "Hoàn thành: " + fmt(m.completionRate(), "%") + " | Sẵn sàng: " + fmt(m.avgReadiness(), "%")
                            + " | Thời lượng: " + fmt(m.avgDurationSeconds(), "s"));
        }

        var sla = report.aiSla();
        row(sb, "Vận hành & SLA AI", "Tổng Skill Gap Jobs", String.valueOf(sla.totalJobs()),
                "Thành công: " + fmt(sla.successRate(), "%") + " | Suy giảm: " + fmt(sla.degradedRate(), "%"));
        row(sb, "Vận hành & SLA AI", "Thời gian xử lý TB / P95 (Job thành công)",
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

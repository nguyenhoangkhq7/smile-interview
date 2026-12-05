package fit.iuh.modules.admin.hrresults.service;

import fit.iuh.modules.admin.hrresults.dto.AdminHrResultsDtos.*;
import fit.iuh.modules.admin.hrresults.repository.AdminHrResultsRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.List;

@Service
@RequiredArgsConstructor
public class AdminHrResultsService {
    private static final int EVALUATIONS_LIMIT = 300;
    private static final int DRILLS_LIMIT = 200;
    private static final DateTimeFormatter CSV_TIME = DateTimeFormatter
            .ofPattern("yyyy-MM-dd HH:mm:ss")
            .withZone(ZoneId.of("Asia/Ho_Chi_Minh"));

    private final AdminHrResultsRepository repository;

    @Transactional(readOnly = true)
    public HrResultsResponse overview() {
        return new HrResultsResponse(
                Instant.now(),
                repository.summarize(),
                repository.findStageEvaluations(EVALUATIONS_LIMIT),
                repository.findSystemPresets(),
                repository.findHrDrills(DRILLS_LIMIT)
        );
    }

    @Transactional(readOnly = true)
    public String exportEvaluationsCsv() {
        List<StageEvaluationItem> evaluations = repository.findStageEvaluations(1000);
        StringBuilder csv = new StringBuilder("\uFEFF");
        csv.append("Thời gian đánh giá,Chuyên gia HR,Email HR,Ứng viên,Vị trí,Công ty,Giai đoạn AI,Điểm (1-5),Nhận xét HR\r\n");
        for (StageEvaluationItem item : evaluations) {
            csv.append(cell(item.reviewedAt() == null ? "" : CSV_TIME.format(item.reviewedAt()))).append(',')
                    .append(cell(item.reviewerName())).append(',')
                    .append(cell(item.reviewerEmail())).append(',')
                    .append(cell(item.candidateName())).append(',')
                    .append(cell(item.roleTitle())).append(',')
                    .append(cell(item.company())).append(',')
                    .append(cell(stageLabel(item.stage()))).append(',')
                    .append(item.score()).append(',')
                    .append(cell(item.comment())).append("\r\n");
        }
        return csv.toString();
    }

    private static String stageLabel(String stage) {
        if (stage == null) return "";
        return switch (stage) {
            case "SKILL_EXTRACTION" -> "Trích xuất kỹ năng";
            case "SKILL_GAP" -> "Phân tích Skill Gap";
            case "QUESTION_GENERATION" -> "Tạo câu hỏi";
            case "INTERVIEW_PERFORMANCE" -> "Phỏng vấn AI";
            default -> stage;
        };
    }

    private static String cell(String value) {
        if (value == null) return "";
        String safe = value;
        if (!safe.isEmpty() && (safe.charAt(0) == '=' || safe.charAt(0) == '+' || safe.charAt(0) == '-' || safe.charAt(0) == '@')) {
            safe = "'" + safe;
        }
        if (safe.contains(",") || safe.contains("\"") || safe.contains("\n") || safe.contains("\r")) {
            return "\"" + safe.replace("\"", "\"\"") + "\"";
        }
        return safe;
    }
}

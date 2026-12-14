package fit.iuh.modules.application;

import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.SessionRepository;
import fit.iuh.modules.skillgap.client.SkillGapClient.PracticeJd;
import fit.iuh.modules.skillgap.client.SkillGapClient.PracticeSkill;
import fit.iuh.modules.study.dto.StudyPlanDtos.TaskInput;
import fit.iuh.modules.study.repository.StudyPlanRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;

@Service
@RequiredArgsConstructor
public class PracticeProfileService {
    private final ApplicationProfileRepository profiles;
    private final JobDescriptionRepository jobDescriptions;
    private final ProfileSkillRepository skills;
    private final ProfileEvidenceTextRepository evidenceTexts;
    private final StudyPlanRepository plans;
    private final SessionRepository sessions;
    private final ApplicationProfileService applicationProfiles;

    public record Skill(String id, String name) {}
    public record View(UUID id, String title, String roleTitle, String company, boolean jdOnly, Instant createdAt,
                       List<Skill> skills, List<ApplicationProfileService.Attempt> attempts, InterviewSeniority seniority) {}

    @Transactional(readOnly = true)
    public List<View> list(User user) {
        return profiles.findByUserIdAndStatusInAndDeletedAtIsNullOrderByCreatedAtDesc(user.getId(),
                List.of(ApplicationProfile.STATUS_ACTIVE, ApplicationProfile.STATUS_PRACTICE)).stream().map(this::view).toList();
    }

    @Transactional(readOnly = true)
    public View get(UUID id, User user) {
        var profile = profiles.findById(id).filter(p -> !p.isDraft() && p.getDeletedAt() == null)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy kế hoạch ôn tập."));
        if (!user.getId().equals(profile.getUserId())) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Bạn không có quyền truy cập kế hoạch ôn tập này.");
        }
        return view(profile);
    }

    @Transactional
    public UUID create(User user, String title, PracticeJd jd) {
        return create(user, title, jd, null);
    }

    @Transactional
    public UUID create(User user, String title, PracticeJd jd, InterviewSeniority.Level level) {
        var groundedSkills = groundedSkills(jd);
        if (groundedSkills.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "Chưa tìm thấy kỹ năng trong JD. Hãy nhập phần yêu cầu hoặc mô tả công việc có nêu kỹ năng cần thiết.");
        }
        var profile = saveProfile(user.getId(), title, jd.text(), level);
        var plan = plans.createPlan(profile.getId(), profile.getTitle());
        int order = 0;
        for (var skill : groundedSkills) {
            var row = skills.save(ProfileSkill.builder().id(UUID.randomUUID()).applicationProfileId(profile.getId())
                    .skillCode(skill.code()).skillName(skill.name()).importanceWeight(new BigDecimal("0.5"))
                    .sortOrder(order).build());
            evidenceTexts.save(ProfileEvidenceText.builder().id(UUID.randomUUID()).profileSkillId(row.getId())
                    .kind(ProfileEvidenceText.Kind.SKILL_JD).content(skill.evidence()).build());
            plans.createTask(plan.id(), new TaskInput(skill.name(), skill.code(), null, "TODO", order++), null, null, null, null);
        }
        return profile.getId();
    }

    private ApplicationProfile saveProfile(UUID owner, String enteredTitle, String jdText, InterviewSeniority.Level level) {
        String firstLine = jdText.lines().filter(line -> !line.isBlank()).findFirst().orElse("").strip();
        String title = enteredTitle != null && !enteredTitle.isBlank() ? enteredTitle.strip()
                : !firstLine.isEmpty() && firstLine.length() <= 100 ? firstLine : "Ôn tập theo JD";
        var jd = jobDescriptions.save(JobDescription.builder().id(UUID.randomUUID()).userId(owner).title(title)
                .rawText(jdText).build());
        var profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID());
        profile.setJobDescription(jd);
        profile.setTitle(title);
        profile.setRoleTitle(title);
        applicationProfiles.setInitialLevel(profile, level);
        profile.setStatus(ApplicationProfile.STATUS_PRACTICE);
        return profiles.saveAndFlush(profile);
    }

    private static Collection<PracticeSkill> groundedSkills(PracticeJd jd) {
        if (jd.text() == null || jd.text().isBlank() || jd.skills() == null) return List.of();
        var unique = new LinkedHashMap<String, PracticeSkill>();
        for (var skill : jd.skills()) {
            if (skill.code() == null || skill.code().isBlank() || skill.code().length() > 128
                    || skill.name() == null || skill.name().isBlank() || skill.name().length() > 255
                    || skill.evidence() == null || skill.evidence().isBlank() || !jd.text().contains(skill.evidence())) continue;
            unique.putIfAbsent(skill.code(), skill);
        }
        return unique.values();
    }

    private View view(ApplicationProfile profile) {
        var jdSkills = skills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.getId()).stream()
                .map(row -> new Skill(row.getSkillCode(), row.getSkillName())).toList();
        List<ApplicationProfileService.Attempt> attempts = profile.isPractice() ? List.of()
                : sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId()).stream()
                        .map(applicationProfiles::attempt).toList();
        return new View(profile.getId(), profile.getTitle(), profile.getRoleTitle(), profile.getCompany(),
                profile.isPractice(), profile.getCreatedAt(), jdSkills, attempts, InterviewSeniority.from(profile));
    }
}

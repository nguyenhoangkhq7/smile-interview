package fit.iuh.modules.admin.audit.model;

public enum AuditAction {
    CREATE_ADMIN(Target.USER),
    CHANGE_USER_ROLE(Target.USER),
    LOCK_USER(Target.USER),
    UNLOCK_USER(Target.USER),
    RESET_PASSWORD(Target.USER),
    EXPORT_USERS(Target.USER),
    FORCE_STOP_INTERVIEW(Target.INTERVIEW),
    DOWNLOAD_INTERVIEW_DOCUMENT(Target.INTERVIEW),
    HR_REVIEW(Target.INTERVIEW),
    EXPORT_AI_AUDIT_CSV(Target.INTERVIEW),
    RETRY_JOB(Target.SKILL_GAP),
    RETRY_FAILED_JOBS(Target.SKILL_GAP),
    RELEASE_JOB_LEASE(Target.SKILL_GAP),
    PRIORITIZE_JOB(Target.SKILL_GAP),
    UPDATE_POLICY(Target.POLICY),
    RESET_POLICY(Target.POLICY),
    REVEAL_API_KEY(Target.POLICY),
    MANAGE_INTERVIEW_PRESET(Target.POLICY),
    EXPORT_REPORTS(Target.POLICY),
    REQUEST_STORAGE_CLEANUP(Target.STORAGE),
    CLEANUP_STORAGE(Target.STORAGE);

    public enum Target {
        USER("USR"), INTERVIEW("INT"), SKILL_GAP("JOB"), POLICY("POL"), STORAGE("STO");

        private final String prefix;

        Target(String prefix) { this.prefix = prefix; }

        public String code(String id) { return "#" + prefix + "-" + id; }
    }

    private final Target target;

    AuditAction(Target target) { this.target = target; }

    public Target target() { return target; }
}

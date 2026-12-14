"""Independent depth and 3-tier difficulty decisions for versioned interview standards."""
import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.depth_policy import resolve_depth
from adaptive_questioning.evidence.difficulty import DifficultyLimit, feasible_difficulty, resolve_difficulty
from adaptive_questioning.evidence.planning import requirements_for
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.seniority import RoleSeniority as Level, resolve_seniority
from test_depth_difficulty_baseline import BASELINE
from test_evidence_workflow import skill, skill_with_task

THREE_TIER_LEVELS = [
    {"title": "Java Intern", "level": "INTERN", "fallback_depth": 1, "difficulty": 1},
    {"title": "Fresher Java Developer", "level": "FRESHER", "fallback_depth": 2, "difficulty": 1},
    {"title": "Junior Java Developer", "level": "JUNIOR", "fallback_depth": 2, "difficulty": 2},
    {"title": "Middle Java Developer", "level": "MIDDLE", "fallback_depth": 3, "difficulty": 2},
    {"title": "Senior Java Developer", "level": "SENIOR", "fallback_depth": 3, "difficulty": 3},
]


@pytest.mark.parametrize(("title", "jd", "expected", "source"), [
    ("Thực tập sinh Java", "", Level.INTERN, "ROLE_TITLE"),
    ("Java Internship", "", Level.INTERN, "ROLE_TITLE"),
    ("New Grad", "", Level.FRESHER, "ROLE_TITLE"),
    ("new-graduate", "", Level.FRESHER, "ROLE_TITLE"),
    ("Jr. Backend Developer", "", Level.JUNIOR, "ROLE_TITLE"),
    ("MID-Level Java Developer", "", Level.MIDDLE, "ROLE_TITLE"),
    ("Sr. Engineer", "", Level.SENIOR, "ROLE_TITLE"),
    ("Java Developer", "Cấp bậc: Fresher", Level.FRESHER, "JD"),
    ("", "Vị trí tuyển dụng: Senior Java Developer", Level.SENIOR, "JD"),
    ("", "Senior Java Developer\nMentor junior team members.", Level.SENIOR, "JD"),
    ("", "Tuyển lập trình viên Junior", Level.JUNIOR, "JD"),
    ("", "Cấp bậc Senior", Level.SENIOR, "JD"),
    ("Java", "We are hiring a Fresher to work with Senior developers.", Level.FRESHER, "JD"),
    ("Support Engineer (Senior)", "", Level.SENIOR, "ROLE_TITLE"),
    ("Java", "5+ years of experience", Level.UNKNOWN, "UNKNOWN"),
    ("Software Engineer", "Làm việc với Senior Developer", Level.UNKNOWN, "UNKNOWN"),
    ("", "Work with senior engineers", Level.UNKNOWN, "UNKNOWN"),
    ("", "Yêu cầu\n- Hướng dẫn thực tập sinh", Level.UNKNOWN, "UNKNOWN"),
    ("International Java Team", "", Level.UNKNOWN, "UNKNOWN"),
    ("Intern/Fresher", "", Level.UNKNOWN, "CONFLICT"),
    ("Senior", "Level: Junior", Level.UNKNOWN, "CONFLICT"),
    ("", "Hiring Junior and Senior Developers", Level.UNKNOWN, "CONFLICT"),
    ("Tech Lead", "", Level.UNKNOWN, "UNSUPPORTED"),
    ("Senior Java Developer", "Mentor junior developers", Level.SENIOR, "ROLE_TITLE"),
])
def test_hiring_signals(title, jd, expected, source):
    result = resolve_seniority(title, jd)
    assert (result.target_seniority, result.source) == (expected, source)
    assert all(quote in title or quote in jd for quote in result.evidence)


def test_confirmation_overrides_ambiguous_signals():
    result = resolve_seniority("Junior/Senior", "Level: Junior", Level.MIDDLE)
    assert result.target_seniority == Level.MIDDLE
    assert result.source == "USER_CONFIRMED"
    assert resolve_seniority("Junior", confirmed=Level.UNKNOWN).target_seniority == Level.JUNIOR


def skill_requirement(quote):
    row = skill("java", jd_skill_name="Java", jd_evidence_spans=[quote])
    return requirements_for([row])["java:inferred"]


@pytest.mark.parametrize("row", THREE_TIER_LEVELS)
def test_role_fallback_and_explicit_task_are_independent(row):
    level = resolve_seniority(row["title"]).target_seniority
    assert level == row["level"]
    jd = BASELINE["jd"]
    generic = resolve_depth(skill_requirement(jd["skill_only"]), level)
    assert (generic.target_depth, generic.depth_basis) == (row["fallback_depth"], "SENIORITY_FALLBACK")
    req, = requirements_for([skill_with_task("java", jd["task"])]).values()
    assert resolve_depth(req, level).target_depth == 3
    assert resolve_difficulty(level, jd["task"]).target_difficulty == row["difficulty"]
    assert resolve_depth(req, level, task_depth=2).target_depth == 2
    assert resolve_difficulty(level, "Sử dụng Java Collections.").target_difficulty == row["difficulty"]


def test_feasible_difficulty_caps_l1_at_d2_and_d_at_3():
    assert feasible_difficulty(1, 1) == 1
    assert feasible_difficulty(1, 2) == 2
    assert feasible_difficulty(1, 3) == 2
    assert feasible_difficulty(1, 5) == 2
    assert feasible_difficulty(2, 3) == 3
    assert feasible_difficulty(3, 5) == 3
    assert feasible_difficulty(4, 3) == 3


@pytest.mark.parametrize("level", list(Level))
def test_jd_scope_controls_its_own_threshold(level):
    clause = BASELINE["jd"]["limited"]
    depth = resolve_depth(skill_requirement(clause), level)
    assert depth.target_depth == 1 and depth.depth_basis == "JD_SKILL_SCOPE"
    assert depth.depth_evidence_spans == (clause,)
    decision = resolve_difficulty(level, clause)
    assert decision.target_difficulty == 1
    assert decision.difficulty_evidence_spans == (clause,)


def test_configuration_only_controls_unknown_depth():
    req = skill_requirement("Java")
    policy = InterviewPolicy(fallback_depth=4)
    assert resolve_depth(req, Level.UNKNOWN, policy=policy).target_depth == 4
    assert resolve_depth(req, Level.INTERN, policy=policy).target_depth == 1
    difficulty = resolve_difficulty(Level.UNKNOWN)
    assert (difficulty.target_difficulty, difficulty.difficulty_basis) == (2, "UNKNOWN_FALLBACK")


def test_no_proficiency_or_cv_conversion():
    requirement = skill_requirement("Java")
    decision = resolve_depth(requirement, Level.FRESHER)
    for proficiency in [1, 3, 5]:
        requirement.update(required_proficiency=proficiency, cv_evidence_spans=["Senior Engineer"])
        assert resolve_depth(requirement, Level.FRESHER) == decision


def test_difficulty_bounds_need_sources_and_a_nonempty_intersection():
    scope = "Tự xử lý nhiều thành phần tương tác trong hệ thống."
    floor = resolve_difficulty(Level.INTERN, scope)
    assert (floor.target_difficulty, floor.difficulty_basis) == (3, "JD_CONSTRAINT")
    assert resolve_difficulty(Level.SENIOR, scope).target_difficulty == 3
    limit = DifficultyLimit(maximum=2, quote="hệ thống")
    with pytest.raises(ValueError, match="Conflicting"):
        resolve_difficulty(Level.INTERN, scope, (limit,))
    with pytest.raises(ValueError, match="quote"):
        resolve_difficulty(Level.SENIOR, "other scope", (limit,))
    with pytest.raises(ValidationError):
        DifficultyLimit(minimum=3, maximum=2, quote="abc")
    with pytest.raises(ValidationError):
        DifficultyLimit(minimum=True, quote="abc")


def test_optional_and_basic_are_distinct_from_a_closed_basic_limit():
    assert resolve_difficulty(Level.SENIOR, "Docker là lợi thế").target_difficulty == 3
    assert resolve_difficulty(Level.SENIOR, "Only basic knowledge of Docker.").target_difficulty == 1
    assert resolve_difficulty(Level.SENIOR, "Có kiến thức về Java").target_difficulty == 3
    assert resolve_difficulty(Level.SENIOR, "Chỉ cần kiến thức cơ bản về Java hoặc SQL").target_difficulty == 3
    assert resolve_difficulty(Level.INTERN, "Không cần tự xử lý nhiều thành phần tương tác").target_difficulty == 1


@pytest.mark.parametrize(("task", "depth"), [
    ("Explain Java collections", 1),
    ("Implement a Java function", 2),
    ("Debug a Java function", 3),
    ("Design a Java service with trade-offs", 4),
])
def test_same_seniority_different_behaviors(task, depth):
    req, = requirements_for([skill_with_task("java", task)]).values()
    assert resolve_depth(req, Level.SENIOR).target_depth == depth
    assert resolve_difficulty(Level.SENIOR, task).target_difficulty == 3


def test_high_role_does_not_raise_explicit_application_requirement():
    row = skill_requirement("Có khả năng sử dụng Java.")
    assert resolve_depth(row, Level.SENIOR).target_depth == 2
    assert resolve_difficulty(Level.SENIOR, row["description"]).target_difficulty == 3


def test_verified_task_minimum_takes_priority_over_keywords():
    req, = requirements_for([skill_with_task("java", "Explain design decisions")]).values()
    result = resolve_depth(req, Level.SENIOR, task_depth=1)
    assert (result.target_depth, result.depth_basis) == (1, "TASK_INTERPRETATION")
    with pytest.raises(ValidationError):
        resolve_depth(req, Level.SENIOR, task_depth=5)

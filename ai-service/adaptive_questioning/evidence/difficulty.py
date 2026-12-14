"""Deterministic 3-tier complexity policy (D1–D3), difficulty profiles, and approved variant builders."""
import re

from pydantic import BaseModel, ConfigDict

from .depth import resolve_depth
from .models import Difficulty, DifficultyBasis, DifficultyProfile, GroundedRequirement, Objective, Variant
from .policy_config import InterviewPolicy
from .seniority import RoleSeniority, SeniorityDecision

MAX_CALIBRATED_DIFFICULTY = 3

TIER_LABELS = {
    1: "Cơ bản",
    2: "Chuẩn thực tế",
    3: "Nâng cao",
}

COMPLEXITY = {
    1: "Cơ bản (D1): 1 khái niệm hoặc thao tác tường minh, dữ kiện đầy đủ, tối đa 1 trường hợp biên rõ ràng.",
    2: "Chuẩn thực tế (D2): 1 chức năng/tình huống thực tế có ít nhất 2 quy tắc hoặc điều kiện cùng tác động, ứng viên tự chọn cách xử lý.",
    3: "Nâng cao (D3): Nhiều trạng thái/thành phần tương tác dưới ràng buộc vận hành thực tế hoặc ràng buộc xung đột cần lập luận giả định và đánh đổi.",
}

_TIER_PROFILES = {
    1: {
        "constraints": ("Một quy tắc tường minh, tối đa một trường hợp biên đơn giản.",),
        "ambiguity": "Cung cấp đầy đủ dữ kiện cần thiết.",
        "autonomy": "Tập trung vào một thao tác hoặc khái niệm rõ ràng.",
        "technical_complexity": "Cơ bản — một khái niệm hoặc quy tắc chuẩn.",
    },
    2: {
        "constraints": ("Ít nhất hai quy tắc hoặc điều kiện cùng ảnh hưởng đáp án.",),
        "ambiguity": "Bối cảnh thực tế rõ ràng, cần suy luận liên hệ giữa các điều kiện.",
        "autonomy": "Ứng viên tự chọn cách làm phù hợp trong phạm vi một chức năng.",
        "technical_complexity": "Chuẩn thực tế — kết hợp nhiều quy tắc trong một bài toán cụ thể.",
    },
    3: {
        "constraints": ("Nhiều trạng thái tương tác dưới giới hạn vận hành hoặc ràng buộc xung đột.",),
        "ambiguity": "Có điều kiện ẩn hoặc ràng buộc đánh đổi cần tự làm rõ giả định.",
        "autonomy": "Ứng viên tự thiết lập giả định, phân tích đánh đổi và bảo vệ quyết định.",
        "technical_complexity": "Nâng cao — cơ chế nội tại, tương tác trạng thái và đánh đổi thực tế.",
    },
}

_BASE = {
    RoleSeniority.INTERN: 1,
    RoleSeniority.FRESHER: 1,
    RoleSeniority.JUNIOR: 2,
    RoleSeniority.MIDDLE: 2,
    RoleSeniority.SENIOR: 3,
    RoleSeniority.UNKNOWN: 2,
}

_BASIC_ONLY = re.compile(
    r"^(?:chỉ (?:cần|yêu cầu) (?:có )?(?:kiến thức|hiểu biết|khái niệm) cơ bản (?:về )?"
    r"|only basic (?:knowledge|understanding) of )[\w.+# /-]+[.]?$", re.I,
)
_COMPOUND = re.compile(r"\b(?:và|hoặc|nhưng|and|or|but)\b", re.I)
_MULTIPLE_COMPONENTS = re.compile(
    r"\b(?:tự (?:xử lý|phân tích) (?:lỗi )?(?:giữa |trên )?nhiều thành phần tương tác"
    r"|independently (?:diagnose|handle) (?:issues across )?multiple interacting components)\b", re.I,
)


class DifficultyDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    target_difficulty: Difficulty
    difficulty_basis: DifficultyBasis
    difficulty_rationale: str
    difficulty_evidence_spans: tuple[str, ...] = ()


def feasible_difficulty(depth: int, difficulty: int) -> int:
    """Keep L1 conceptual depth within D1–D2 so L1 questions never drift into L3/L4."""
    clamped = min(MAX_CALIBRATED_DIFFICULTY, max(1, difficulty))
    return min(clamped, 2) if depth == 1 else clamped


def resolve_difficulty(level: RoleSeniority, scope: str = "") -> DifficultyDecision:
    cleaned = scope.strip()
    base = _BASE[level]
    basis: DifficultyBasis = "UNKNOWN_FALLBACK" if level == RoleSeniority.UNKNOWN else "ROLE_SENIORITY"
    if cleaned and _BASIC_ONLY.fullmatch(cleaned) and not _COMPOUND.search(cleaned):
        return DifficultyDecision(
            target_difficulty=1,
            difficulty_basis="JD_CONSTRAINT" if base != 1 else basis,
            difficulty_rationale=f"{level.value} mặc định D{base} ({TIER_LABELS[base]}). Phạm vi JD giới hạn ở D1.",
            difficulty_evidence_spans=(cleaned,),
        )
    if cleaned and _MULTIPLE_COMPONENTS.match(cleaned):
        return DifficultyDecision(
            target_difficulty=MAX_CALIBRATED_DIFFICULTY,
            difficulty_basis="JD_CONSTRAINT" if base != MAX_CALIBRATED_DIFFICULTY else basis,
            difficulty_rationale=f"{level.value} mặc định D{base} ({TIER_LABELS[base]}). Phạm vi JD yêu cầu D3.",
            difficulty_evidence_spans=(cleaned,),
        )
    return DifficultyDecision(
        target_difficulty=base,
        difficulty_basis=basis,
        difficulty_rationale=f"{level.value} mặc định D{base} ({TIER_LABELS[base]}).",
    )


def _requirement_scope(requirement: GroundedRequirement) -> str:
    if requirement.get("jd_skill_quotes"):
        return requirement["jd_skill_quotes"][0]
    if requirement["has_task"]:
        return requirement["description"]
    spans = requirement["jd_evidence_spans"]
    return spans[0] if len(spans) == 1 else ""


def resolve_calibration_target(
    requirement: GroundedRequirement,
    seniority: SeniorityDecision,
    policy: InterviewPolicy,
    *,
    task_depth: int | None = None,
    task_rationale: str = "",
) -> dict:
    """Compute locked (L, D) pair once from JD evidence + role seniority."""
    level = seniority.target_seniority
    depth = resolve_depth(requirement, level, task_depth=task_depth, task_rationale=task_rationale, policy=policy)
    diff = resolve_difficulty(level, _requirement_scope(requirement))
    clamped = feasible_difficulty(depth.target_depth, diff.target_difficulty)
    diff_data = diff.model_dump()
    if clamped != diff.target_difficulty:
        diff_data["target_difficulty"] = clamped
        diff_data["difficulty_rationale"] = (
            f"{diff.difficulty_rationale} Giới hạn miền khả thi cho L{depth.target_depth}: D{clamped}."
        )
    return {**depth.model_dump(), **diff_data}


def deterministic_profile(claim: str, difficulty: int) -> DifficultyProfile:
    tier = min(MAX_CALIBRATED_DIFFICULTY, max(1, difficulty))
    spec = _TIER_PROFILES[tier]
    return DifficultyProfile(
        scope=claim.strip() or "Phạm vi yêu cầu trong JD",
        constraints=spec["constraints"],
        ambiguity=spec["ambiguity"],
        autonomy=spec["autonomy"],
        technical_complexity=spec["technical_complexity"],
    )


def distinct_anchors(below: str, at: str, above: str) -> tuple[str, str, str]:
    at_clean = at.strip()
    below_clean = below.strip()
    above_clean = above.strip()
    if not below_clean or below_clean.casefold() == at_clean.casefold():
        below_clean = f"Chưa đáp ứng đầy đủ hoặc còn thiếu bước quan trọng của yêu cầu: {at_clean}"
    if not above_clean or above_clean.casefold() in {at_clean.casefold(), below_clean.casefold()}:
        above_clean = f"Đáp ứng trọn vẹn và phân tích rõ ràng biên lỗi, đánh đổi cho yêu cầu: {at_clean}"
    return below_clean, at_clean, above_clean


def deterministic_variants(
    *,
    depth: int,
    difficulty: int,
    extension_depth: int | None,
    at_target: str,
    above_target: str,
    task_features: str,
    allow_extension: bool,
) -> list[Variant]:
    """Construct all authorized TARGET, DIAGNOSTIC, and EXTENSION variants deterministically (0 LLM calls)."""
    features = task_features.strip() or COMPLEXITY[min(MAX_CALIBRATED_DIFFICULTY, max(1, difficulty))]
    variants = [
        Variant(
            variant_id="target",
            evidence_role="TARGET",
            depth=depth,
            difficulty=difficulty,
            task_features=features,
            expected_evidence=at_target,
        )
    ]
    if difficulty > 1:
        lower_d = difficulty - 1
        variants.append(Variant(
            variant_id=f"simplify_d{lower_d}",
            evidence_role="DIAGNOSTIC",
            depth=depth,
            difficulty=lower_d,
            task_features=COMPLEXITY[lower_d],
            expected_evidence=f"Thực hiện đúng yêu cầu cốt lõi ở bối cảnh đơn giản hơn ({TIER_LABELS[lower_d]}): {at_target}",
        ))
    if depth > 1:
        lower_l = depth - 1
        variants.append(Variant(
            variant_id=f"easier_l{lower_l}",
            evidence_role="DIAGNOSTIC",
            depth=lower_l,
            difficulty=difficulty,
            task_features=f"Kiểm tra hành vi tiên quyết L{lower_l} cùng bối cảnh D{difficulty}.",
            expected_evidence=f"Thể hiện nền tảng tiên quyết ở mức L{lower_l} cho tiêu chí: {at_target}",
        ))
    distinct_above = above_target.strip().casefold() != at_target.strip().casefold()
    if allow_extension and distinct_above:
        if extension_depth is not None and (extension_depth > depth or (depth == 4 and extension_depth == 4)):
            variants.append(Variant(
                variant_id=f"deeper_l{extension_depth}",
                evidence_role="EXTENSION",
                depth=extension_depth,
                difficulty=difficulty,
                task_features=f"Mở rộng chiều sâu tư duy lên L{extension_depth} trong cùng phạm vi JD.",
                expected_evidence=above_target,
            ))
        if difficulty < MAX_CALIBRATED_DIFFICULTY:
            higher_d = difficulty + 1
            variants.append(Variant(
                variant_id=f"increase_d{higher_d}",
                evidence_role="EXTENSION",
                depth=depth,
                difficulty=higher_d,
                task_features=COMPLEXITY[higher_d],
                expected_evidence=above_target,
            ))
    return variants


def calibrate_behavior(
    *,
    objective_id: str,
    requirement_id: str,
    claim: str,
    criterion_id: str,
    target_depth: int,
    extension_depth: int | None,
    below_target: str,
    at_target: str,
    above_target: str,
    suitable_modes: list,
    seniority: SeniorityDecision,
    estimated_seconds: int = 120,
) -> Objective:
    """Build a calibrated behavioral objective deterministically from role seniority."""
    decision = resolve_difficulty(seniority.target_seniority)
    difficulty = feasible_difficulty(target_depth, decision.target_difficulty)
    responsibility = {
        1: "một nhiệm vụ nhỏ có phạm vi rõ ràng",
        2: "một chức năng tự phụ trách với nhiều điều kiện phối hợp",
        3: "quyết định độc lập khi có ràng buộc xung đột và đánh đổi",
    }[difficulty]
    anchor = f"{at_target} Làm rõ vai trò của bạn trong {responsibility}."
    below, at_clean, above = distinct_anchors(
        below_target,
        anchor,
        above_target if above_target.strip().casefold() != anchor.strip().casefold()
        else f"{anchor} Nêu rõ bài học rút ra và cách phòng ngừa rủi ro lặp lại.",
    )
    variants = deterministic_variants(
        depth=target_depth,
        difficulty=difficulty,
        extension_depth=extension_depth,
        at_target=at_clean,
        above_target=above,
        task_features=responsibility,
        allow_extension=extension_depth is not None,
    )
    has_ext = extension_depth is not None and any(
        v.evidence_role == "EXTENSION" and v.depth == extension_depth for v in variants
    )
    return Objective(
        objective_id=objective_id,
        requirement_id=requirement_id,
        skill_id="behavioral_competency",
        claim=claim,
        requirement_kind="UNSPECIFIED",
        target_depth=target_depth,
        depth_basis="CONFIGURED_FALLBACK",
        depth_rationale="Năng lực hành vi chuẩn STAR theo cấp độ vị trí.",
        extension_depth=extension_depth if has_ext else None,
        target_difficulty=difficulty,
        difficulty_basis=decision.difficulty_basis,
        difficulty_rationale=decision.difficulty_rationale,
        difficulty_evidence_spans=list(decision.difficulty_evidence_spans),
        difficulty_profile=DifficultyProfile(
            scope=claim,
            constraints=(responsibility,),
            ambiguity="Theo tình huống thực tế",
            autonomy=responsibility,
            technical_complexity="Hành vi STAR",
        ),
        criteria=[{
            "criterion_id": criterion_id,
            "essential": True,
            "expected_evidence": at_clean,
            "below_target": below,
            "at_target": at_clean,
            "above_target": above,
            "variants": variants,
        }],
        suitable_modes=suitable_modes,
        jd_evidence_spans=[],
        estimated_seconds=estimated_seconds,
    )

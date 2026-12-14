"""Calibrated V1 (L1–L4 × D1–D3) prompt patterns, mode guidance, and blind task review helpers."""
from __future__ import annotations

import os

from .code_runner import CodingSpec
from .models import Action, Mode

_ACTION = {
    1: "L1 (Giải thích — EXPLAIN): Hỏi ý nghĩa, cơ chế hoặc điều kiện áp dụng của MỘT cơ chế có sẵn. Không yêu cầu tính kết quả, gỡ lỗi hay thiết kế.",
    2: "L2 (Vận dụng — APPLY): Yêu cầu đưa ra kết quả cụ thể hoặc triển khai khi áp dụng quy tắc lên dữ liệu đầu vào đã cho. Không hỏi thiết kế hay so sánh kiến trúc.",
    3: "L3 (Phân tích / Gỡ lỗi — DIAGNOSE): Cho hành vi kỳ vọng vs thực tế và dữ kiện phân biệt, hỏi MỘT nguyên nhân gốc. Không hỏi giải pháp thiết kế.",
    4: "L4 (Thiết kế / Đánh đổi — DESIGN): Yêu cầu chọn MỘT phương án thiết kế và giải thích rõ đánh đổi chấp nhận. Không thêm nhiệm vụ phụ.",
}

_COMPLEXITY = {
    1: "D1 (Cơ bản — Intern/Fresher): ĐÚNG 1 quy tắc/nguyên nhân tường minh, dữ kiện đầy đủ, không có ràng buộc vận hành hay điều kiện ẩn. Ở L3 chỉ một nguyên nhân trực tiếp rõ ràng; ở L4 chỉ so sánh 2 lựa chọn chuẩn có sẵn theo 1 tiêu chí đơn giản.",
    2: "D2 (Chuẩn thực tế — Junior/Middle): 1 chức năng thực tế có ĐÚNG 2 quy tắc hoặc điều kiện độc lập cùng ảnh hưởng đáp án; ứng viên tự chọn cách xử lý trong phạm vi rõ ràng (không đưa ràng buộc phân tán hay xung đột tải cao).",
    3: "D3 (Nâng cao — Senior): BẮT BUỘC có ít nhất 2 ràng buộc vận hành/hệ thống xung đột rõ ràng (độ trễ/bộ nhớ/thông lượng vs tính nhất quán/chịu lỗi/đồng thời) hoặc tương tác nhiều lớp/trạng thái kèm giả định ẩn cần tự làm rõ và đánh đổi — KHÔNG hỏi lỗi đơn lẻ hay so sánh cơ bản.",
}

_REALIZATION = {
    1: (
        "Hỏi ý nghĩa chuẩn hoặc hành vi tại một ngoại lệ tường minh của một cơ chế quen thuộc.",
        "Hỏi cách hai quy tắc cùng tác động hoặc cơ chế nội tại quyết định hành vi của một tính năng.",
        "Hỏi ranh giới hiệu lực của một cam kết kỹ thuật khi có điều kiện biên hoặc tương tác giữa hai lớp.",
    ),
    2: (
        "Cho đầu vào nhỏ, rõ ràng (có thể kèm 1 ngoại lệ tường minh) và yêu cầu 1 kết quả hoặc đoạn xử lý cụ thể.",
        "Cho dữ liệu thực tế cần thỏa đồng thời 2 quy tắc độc lập (ví dụ lọc + gom nhóm/ưu tiên) và yêu cầu 1 kết quả xác định.",
        "Cho chuỗi sự kiện giữa 2 trạng thái có giới hạn thời gian/tài nguyên hoặc quy tắc xung đột và yêu cầu kết quả đối soát cuối cùng.",
    ),
    3: (
        "Cho một dấu hiệu lỗi trực tiếp từ ĐÚNG 1 nguyên nhân đơn giản hoặc 1 biên tường minh, hỏi nguyên nhân gây lỗi.",
        "Cho triệu chứng lỗi trong một chức năng mà cần kết hợp ĐÚNG 2 điều kiện/dữ kiện độc lập mới khoanh vùng được nguyên nhân (không đưa xung đột phân tán).",
        "Cho chuỗi sự kiện đa lớp có thông số vận hành cụ thể (độ trễ đồng bộ, TTL, khóa hết hạn, tái thử/nhất quán đồng thời) với ít nhất 2 thành phần tương tác gây lệch trạng thái và yêu cầu phân tích nguyên nhân gốc.",
    ),
    4: (
        "Đưa sẵn 2 phương án chuẩn đơn giản cho 1 tiêu chí rõ ràng, yêu cầu chọn một phương án và nêu đánh đổi trực tiếp.",
        "Yêu cầu thiết kế quy tắc/chính sách cho một chức năng phải thỏa đồng thời 2 yêu cầu nghiệp vụ độc lập và giải thích đánh đổi.",
        "Đưa ra ràng buộc vận hành xung đột rõ ràng giữa nhiều thành phần (ví dụ độ trễ đồng bộ vs chịu lỗi/bộ nhớ/không trùng lặp kèm số liệu hoặc giới hạn cụ thể) và yêu cầu chọn phương án thiết kế kèm đánh đổi bắt buộc.",
    ),
}

_EXAMPLES = {
    1: (
        "Trong hàng chờ phát vé theo thứ tự FIFO, cơ chế lấy vé kiểu chặn hoạt động như thế nào khi hàng đang trống?",
        "Trong hàng chờ vừa có mức ưu tiên vừa có thời điểm đăng ký, cơ chế ưu tiên ổn định xác định thứ tự phát vé thế nào khi hai yêu cầu trùng mức ưu tiên?",
        "Trong hệ thống hàng chờ phân tán vừa đặt giới hạn bộ nhớ cục bộ vừa cam kết giao dịch không mất thông điệp khi node khởi động lại, điều kiện nào khiến cam kết nhất quán theo thứ tự bị phá vỡ?",
    ),
    2: (
        "Hàng chờ trả về 0 khi hết vé. Hiện hàng còn đúng 1 vé mã 8; sau hai lần gọi lấy vé liên tiếp, kết quả của từng lần là gì?",
        "Mỗi quầy phát 1 vé còn hạn có số nhỏ nhất. Quầy X có vé 1 đã hủy, vé 2 và 3 còn hạn; quầy Y có vé 4 còn hạn. Hãy cho biết danh sách vé được phát ở lượt này.",
        "Nhân viên A giữ vé đến giây 5, B được cấp lại vé đó ở giây 6, A báo hoàn tất ở giây 7. Theo quy tắc chỉ nhận kết quả từ người đang giữ quyền hợp lệ, hãy xác định trạng thái cuối của vé ở giây 8.",
    ),
    3: (
        "Bảng hiển thị số vé chỉ cập nhật khi nhận số dương; khi hết vé đầu đọc trả về 0 nên bảng vẫn giữ số cũ. Vì sao bảng chỉ sai ở đúng thời điểm hết vé?",
        "Hai vé cùng ưu tiên xét theo giờ đến: vé A đến sớm hơn nhưng vừa hết hạn, vé B đến sau còn hạn. Nhật ký ghi hệ thống chọn A rồi loại bỏ và để trống quầy. Vì sao vé B bị bỏ qua?",
        "A nhận vé lúc 10:00 và gia hạn ở giây 4, nhưng bản sao đọc chỉ đồng bộ sau 7 giây nên B nhận trùng vé đó ở giây 6 khi TTL là 5 giây. Từ chuỗi sự kiện này, nguyên nhân gốc dẫn đến xử lý trùng là gì?",
    ),
    4: (
        "Quầy xếp hàng chỉ chứa tối đa 5 người. Khi người thứ 6 đến, bạn chọn từ chối ngay hay đẩy người chờ lâu nhất ra và chấp nhận đánh đổi gì?",
        "Quầy cần ưu tiên vé khẩn nhưng không để vé thường chờ quá 3 lượt. Bạn thiết kế quy tắc phát vé thế nào và chấp nhận đánh đổi gì?",
        "Hai quầy đồng bộ trạng thái trễ 3 giây trong khi vé giữ chỗ hết hạn sau 5 giây. Bạn thiết kế cơ chế chuyển quyền giữ vé thế nào để không cấp trùng và chấp nhận đánh đổi gì về thời gian chờ?",
    ),
}

_DIFFICULTY_EDIT = {
    1: "Đơn giản hóa câu hỏi về D1 (Cơ bản): rút về ĐÚNG 1 quy tắc/nguyên nhân tường minh, bỏ hết ràng buộc vận hành, tải cao hoặc điều kiện phụ.",
    2: "Điều chỉnh câu hỏi về D2 (Chuẩn thực tế): giữ ĐÚNG 2 quy tắc/điều kiện thực tế độc lập cùng quyết định đáp án, bỏ ràng buộc phân tán hoặc xung đột tải thừa.",
    3: "Nâng câu hỏi lên D3 (Nâng cao — Senior): BẮT BUỘC bổ sung ít nhất 2 ràng buộc vận hành xung đột cụ thể (ví dụ tải cao/độ trễ đồng bộ/bộ nhớ giới hạn vs nhất quán/không mất dữ liệu) hoặc tương tác nhiều lớp kèm giả định cần tự làm rõ.",
}


def _tier(difficulty: int) -> int:
    if difficulty <= 1:
        return 1
    if difficulty == 2:
        return 2
    return 3


def supports_easier_drop(mode: Mode) -> bool:
    """Behavioral STAR stories probe missing STAR elements rather than dropping to L1 theory."""
    return mode != Mode.BEHAVIORAL


def axis_revision(question, review, contract: dict) -> dict:
    """Concise repair guidance for a retry when L or D missed."""
    depth, difficulty = contract["depth"], contract["difficulty"]
    tier = _tier(difficulty)
    observed = review.observed_difficulty
    return {
        "base_question": question.text,
        "depth": {
            "observed": review.observed_depth,
            "target": depth,
            "evidence": review.depth_evidence,
            "edit": "Giữ nguyên dạng hành vi yêu cầu." if review.observed_depth == depth else _ACTION[depth],
        },
        "difficulty": {
            "observed": observed,
            "target": difficulty,
            "evidence": review.difficulty_evidence,
            "edit": "Giữ nguyên độ phức tạp dữ kiện." if observed == difficulty else _DIFFICULTY_EDIT[tier],
        },
    }


def question_pattern(contract: dict, action: str) -> dict | None:
    """Compact authoring guide for the selected calibrated variant."""
    if "difficulty" not in contract or action == Action.CLARIFY or contract["mode"] == Mode.BEHAVIORAL:
        return None
    depth, difficulty = contract["depth"], contract["difficulty"]
    tier = _tier(difficulty)
    examples = _EXAMPLES[depth]
    neighbor = tier - 1 if tier > 1 else 2
    pattern = {
        "required_response": _ACTION[depth],
        "visible_complexity": _COMPLEXITY[tier],
        "realization": _REALIZATION[depth][tier - 1],
        "example_at_requested_difficulty": examples[tier - 1],
        "contrast_only": {"difficulty": neighbor, "example": examples[neighbor - 1]},
    }
    if contract.get("execution_contract"):
        pattern["deliverable"] = (
            "Viết một hàm hoặc truy vấn trên tập dữ liệu nhỏ xác định. Nêu rõ đầu vào, "
            "định dạng đầu ra và thứ tự sắp xếp. Không dùng đồng hồ thật hay trạng thái ngoài."
        )
    elif contract["mode"] == Mode.TECHNICAL_EXPLANATION and depth == 2:
        pattern["deliverable"] = (
            "Yêu cầu kết quả cụ thể hoặc bước xử lý bằng lời trên dữ liệu đã cho; không yêu cầu nộp mã nguồn."
        )
    return pattern


def question_guidance_for(
    *,
    mode: Mode,
    action: Action,
    interaction_mode: str,
    depth: int,
    has_history: bool,
    prior_coding_partial_failure: bool = False,
    prior_coding_zero_pass: bool = False,
) -> list[str]:
    """Focused, non-redundant mode guidance for calibrated question generation."""
    parts: list[str] = []
    if action == Action.VERIFY:
        parts.append(
            "Present both conflicting claims neutrally and ask which decision applies in one discriminating case and why."
        )
    elif action == Action.EASIER:
        parts.append(
            "Test one concrete prerequisite of the preceding task without revealing its solution or switching topic."
        )
    if mode == Mode.BEHAVIORAL:
        if not has_history and action == Action.INITIAL:
            parts.append(
                "Ask for one concrete past experience (work, internship, coursework, or personal project) "
                "eliciting Situation/Task, personal Action, and measurable Result."
            )
        elif action in {Action.CLARIFY, Action.FOLLOW_UP}:
            parts.append(
                "Stay grounded in the candidate's own story from history and probe ONE missing STAR element "
                "(personal Action, measurable Result, or concrete lesson). If no real story was given yet, "
                "invite one comparable example from work, coursework, or a personal project."
            )
        elif action == Action.DEEPER:
            parts.append(
                "Build on the candidate's story to probe root-cause reflection, systemic prevention, or team-level impact."
            )
    elif mode == Mode.CODING:
        if action == Action.CLARIFY and (prior_coding_partial_failure or prior_coding_zero_pass):
            parts.append(
                "The previous code failed automated checks. Keep the exact same problem and ask the candidate "
                "to trace and fix the failing edge/logic case without revealing hidden inputs or the fix."
            )
        elif interaction_mode == "TEXT" and action != Action.CLARIFY:
            parts.append(
                "Name the function signature or table columns and expected behavior in natural Vietnamese. "
                "Keep starter_code, sample_tests, hidden_tests, and verified reference_solution strictly in coding_spec."
            )
    elif mode == Mode.DEBUGGING:
        if action == Action.CLARIFY and (prior_coding_partial_failure or prior_coding_zero_pass):
            parts.append("Keep the exact same buggy scenario and ask the candidate to adjust their failing fix without hints.")
        elif not has_history:
            parts.append("Provide the concrete buggy snippet/query/log AND explicit intended behavior inline.")
    elif mode == Mode.DESIGN and not has_history:
        parts.append("Frame one bounded architectural decision with explicit constraints and ask for the decision plus its trade-off.")

    if interaction_mode == "VOICE":
        parts.append("Spoken facts only (<= 75 words). No code blocks, tables, or visual references.")

    if mode in {Mode.CODING, Mode.DEBUGGING} and os.getenv("CODE_RUNNER_COMPILED") == "true":
        parts.append(
            "Compiled sandbox also supports standalone Java (Main.java), C++20 (nlohmann/json), and Go (package main) "
            "using empty entry_point/setup_sql, plain stdin input_data, and exact stdout expected_output."
        )
    return parts


def judge_guidance_for(
    mode: Mode,
    *,
    coding_passed: int | None = None,
    coding_total: int | None = None,
) -> str:
    """Concise mode-specific evaluation axes for the Calibrated Judge."""
    if mode == Mode.CODING:
        if coding_total is not None and coding_total > 0 and coding_passed is not None:
            if coding_passed < coding_total:
                return (
                    "CODING with failed automated tests: acknowledge valid approach fairly and pinpoint "
                    "the exact failing logic/boundary defect without leaking hidden test inputs."
                )
            return (
                "CODING with all tests passing: verify the visible deliverable. Assess complexity or explanations only when explicitly requested; do not invent additional obligations."
            )
        return "CODING semantic evaluation: trace the submitted solution against the behavior and constraints explicitly stated in the question."
    if mode == Mode.BEHAVIORAL:
        return (
            "BEHAVIORAL STAR evaluation: verify Situation/Task, personal Action (not just team effort), "
            "and measurable Result/lesson; name any missing STAR element in unresolved_aspects."
        )
    if mode == Mode.DESIGN:
        return "DESIGN evaluation: check the requested decision against the stated constraints and the trade-off asked. Do not add unstated failure modes or deliverables."
    if mode == Mode.DEBUGGING:
        return "DEBUGGING evaluation: verify root-cause diagnosis accounts for the observed symptom (and fix/verification if asked)."
    return "TECHNICAL_EXPLANATION evaluation: verify accurate underlying mechanism and practical implications at question_depth."


def visible_criterion(criterion: dict) -> dict:
    return {k: v for k, v in criterion.items() if k in {"criterion_id", "at_target", "expected_evidence"}}


def visible_task(data: dict) -> dict:
    """Allowlist fields for blind axis + fit review. Never leak target L/D or seniority."""
    visible: dict = {
        "question": data["question"],
        "skill_id": data.get("skill_id", ""),
        "mode": data.get("mode", ""),
        "interaction_mode": data.get("interaction_mode", "TEXT"),
        "action": data.get("action", "INITIAL"),
    }
    criterion = data.get("criterion")
    if isinstance(criterion, dict):
        visible["criterion"] = visible_criterion(criterion)
    if data.get("coding_spec"):
        visible["material"] = CodingSpec.model_validate(data["coding_spec"]).to_public().model_dump()
    if data.get("action") == "CLARIFY" and data.get("history"):
        last = data["history"][-1]
        visible["original_question"] = last.get("question", "")
        if last.get("answer"):
            visible["candidate_prior_answer"] = str(last["answer"])[:600]
        if data.get("clarification_focus"):
            visible["clarification_focus"] = data["clarification_focus"]
    if data.get("action") == "INITIAL":
        if data.get("verification_context"):
            visible["verification_context"] = data["verification_context"]
        if data.get("cv_evidence"):
            visible["cv_evidence"] = data["cv_evidence"]
    if data.get("source_questions"):
        visible["source_questions"] = data["source_questions"]
    if data.get("other_questions"):
        visible["other_questions"] = data["other_questions"]
    return visible


def axis_verdict(observation, contract: dict) -> tuple[str, str]:
    if not observation.coherent:
        return "UNANSWERABLE", observation.premise_check
    if contract.get("mode") == Mode.BEHAVIORAL or contract.get("mode") == "BEHAVIORAL":
        return "ALIGNED", ""
    if observation.observed_depth != contract["depth"]:
        return "WRONG_DEPTH", observation.depth_evidence
    target_d = min(3, max(1, contract["difficulty"]))
    difference = observation.observed_difficulty - target_d
    if difference:
        return ("TOO_HARD" if difference > 0 else "TOO_EASY"), observation.difficulty_evidence
    return "ALIGNED", ""

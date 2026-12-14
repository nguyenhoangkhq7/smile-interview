"""Run paired opening questions using the actual EvidenceWorkflow, including rejection and retry."""
from __future__ import annotations
import argparse
import json
import logging
import os
from pathlib import Path
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from uuid import NAMESPACE_URL, uuid5

from dotenv import load_dotenv
import httpx

HERE = Path(__file__).resolve().parent
AI = HERE.parents[1]
ROLES = ["Intern", "Fresher", "Junior", "Middle", "Senior"]
SCENARIOS = [
    ("Java", "Java Collections", "quản lý danh sách đơn hàng"),
    ("SQL", "JOIN trong SQL", "tổng hợp dữ liệu đơn hàng và thanh toán"),
    ("Redis", "bộ nhớ đệm Redis", "tra cứu thông tin sản phẩm"),
    ("React", "state trong React", "hiển thị kết quả tìm kiếm"),
    ("Python", "dictionary trong Python", "thống kê lượt truy cập"),
    ("HTTP", "HTTP caching", "cung cấp nội dung bài viết"),
    ("PostgreSQL", "giao dịch PostgreSQL", "cập nhật tồn kho"),
    ("Git", "nhánh Git", "tích hợp thay đổi mã nguồn"),
    ("JavaScript", "Promise trong JavaScript", "tải dữ liệu hồ sơ"),
    ("Docker", "Docker volume", "lưu trữ tệp do người dùng tải lên"),
]
BEHAVIORS = [
    ("Giải thích cơ chế hoạt động của", "Giải thích đúng cơ chế và ý nghĩa trong ngữ cảnh nêu ra."),
    ("Áp dụng", "Đưa ra được thao tác đúng cho tình huống cụ thể được giao."),
    ("Phân tích nguyên nhân lỗi khi dùng", "Chỉ ra nguyên nhân gốc dựa trên bằng chứng cụ thể trong đề."),
    ("Thiết kế giải pháp sử dụng", "Đề xuất phương án phù hợp và lý giải đánh đổi giữa hai lựa chọn."),
]
FEATURES = [
    "Một trường hợp nhỏ quen thuộc với dữ kiện, giả định và hướng tiếp cận đều nêu rõ. Không có ngoại lệ ẩn.",
    "Bài toán nhỏ có một trường hợp biên rõ ràng, dữ kiện đầy đủ, tự xử lý trường hợp biên.",
    "Tự chọn cách xử lý trong một chức năng có phạm vi rõ, kết hợp hai điều kiện, không cho sẵn các bước.",
    "Nhiều thành phần hoặc trạng thái tương tác, phải tự liên hệ dữ kiện với ràng buộc thực tế.",
    "Ràng buộc xung đột hoặc cơ chế phức tạp, có giả định ảnh hưởng kết quả mà người trả lời phải tự làm rõ.",
]


def matrix():
    for rep, channel in enumerate(["TEXT", "TEXT", "VOICE"], 1):
        for l, (verb, anchor) in enumerate(BEHAVIORS, 1):
            for i, (skill, topic, context) in enumerate(SCENARIOS):
                mode = ["TECHNICAL_EXPLANATION", "TECHNICAL_EXPLANATION", "DEBUGGING", "DESIGN"][l-1]
                if l == 2 and i in [0, 1, 4, 8] and channel == "TEXT":
                    mode = "CODING"
                task = f"{verb} {topic} trong chức năng {context}."
                for d, role in enumerate(ROLES, 1):
                    group = f"s{i:02}-l{l}-r{rep}"
                    yield dict(id=f"{group}-d{d}", comparison_group=group, skill=skill, task=task,
                               level=3, role=role, depth=l, difficulty=d, mode=mode, channel=channel,
                               anchor=anchor, features=FEATURES[d-1])


def check_matrix_scale(rows, dimension_profile):
    scale = "technical-v1" if dimension_profile else None
    if any(row.get("dimension_scale") != scale for row in rows):
        raise ValueError("Different difficulty profile in saved results. Use a separate --output-dir.")


def build(case, calibrated, *, dimension_profile=False):
    from adaptive_questioning.evidence.models import StartRequest
    if dimension_profile and not calibrated:
        raise ValueError("Difficulty dimensions require a calibrated matrix")
    task, skill = case["task"], case["skill"]
    sid = skill.lower()
    oid = str(uuid5(NAMESPACE_URL, f"{sid}:main"))
    anchor = case["anchor"]
    criterion = dict(criterion_id=oid+":c1", at_target=anchor, expected_evidence=anchor,
                     below_target="Chưa thể hiện được hành vi này trong tình huống của đề.",
                     above_target="Giải thích thêm giới hạn của kết luận ở tình huống khác.")
    obj = dict(requirement_id=f"{sid}:main", skill_id=sid, objective_id=oid, claim=task,
               target_depth=case["depth"], depth_basis="TASK_INTERPRETATION",
               depth_rationale="Theo hành vi được yêu cầu trong JD.", depth_evidence_spans=[task],
               criteria=[criterion], suitable_modes=[dict(mode=case["mode"], criterion_indices=[0])],
               requirement_kind="REQUIRED", jd_evidence_spans=[task], estimated_seconds=150)
    bp = dict(objectives=[obj])
    if calibrated:
        feature = case["features"]
        obj.update(target_difficulty=case["difficulty"], difficulty_basis="ROLE_SENIORITY",
                   difficulty_rationale=feature, difficulty_profile=dict(scope=task, constraints=[feature],
                   ambiguity=feature, autonomy=feature, technical_complexity=case["skill"]))
        criterion["variants"] = [dict(variant_id="target", depth=case["depth"], difficulty=case["difficulty"],
                                 evidence_role="TARGET", task_features=feature, expected_evidence=anchor)]
        if dimension_profile:
            from adaptive_questioning.evidence.difficulty_dimensions import dimensions_for
            criterion["variants"][0]["difficulty_dimensions"] = dimensions_for(
                case["depth"], case["difficulty"]).model_dump()
        bp.update(calibration_version="v1", seniority=dict(target_seniority=case["role"].upper(), source="USER_CONFIRMED"))
    skill_input = dict(jd_skill_id=sid, jd_skill_name=skill, required_proficiency=3, priority=0.9,
                       importance_weight=0.9, jd_evidence_spans=[task], job_tasks=[
                       dict(task_id="main", evidence_spans=[task], required_level=3,
                            requirement_kind="REQUIRED", level_basis="EXPLICIT")])
    return StartRequest(session_id=case["id"], skills=[skill_input], blueprint=bp, blueprint_revision=1,
                        verification_sources=dict(jd={task:task}, cv={}),
                        config=dict(max_questions=3, duration_seconds=600, interaction_mode=case["channel"]))


def live_cases():
    # Same literal hiring text, proficiency, channel and empty CV at all five levels.
    suites = [
        ("collections", "Java", "Phân tích lỗi khi sử dụng Java Collections.", 3, 3),
        ("join", "SQL", "Áp dụng JOIN trong SQL để lấy các đơn hàng kèm tên khách hàng.", 2, 1),
        ("state", "React", "Giải thích cách hoạt động của state trong React.", 1, 1),
        ("cache", "Redis", "Thiết kế chiến lược bộ nhớ đệm Redis cho danh mục sản phẩm và lý giải đánh đổi.", 4, 1),
        ("skill", "Java", "Java", None, 1),
        ("limited", "Docker", "Chỉ cần kiến thức cơ bản về Docker.", 1, 1),
    ]
    for name, skill, task, depth, reps in suites:
        for rep in range(1, reps+1):
            for d, role in enumerate(ROLES, 1):
                l = depth or [1, 2, 2, 3, 3][d-1]
                yield dict(id=f"{name}-{rep}-{d}", comparison_group=f"{name}-{rep}", role=role,
                           skill=skill, level=3, task=task, depth=l, difficulty=1 if name=="limited" else d,
                           channel="TEXT", anchor=BEHAVIORS[l-1][1], scenario=name)


def endtoend(engine, case, calibrated, row):
    from adaptive_questioning.evidence.models import BlueprintRequest, InterviewOpening, InterviewSkill, StartRequest
    task, skill = case["task"], case["skill"]
    title = f'{case["role"]} {skill} Developer'
    tasks = [] if case["scenario"] in {"skill","limited"} else [
        dict(task_id="main", evidence_spans=[task], required_level=3, requirement_kind="REQUIRED",
             level_basis="EXPLICIT")]
    profile = InterviewSkill(jd_skill_id=skill.lower(), jd_skill_name=skill, required_proficiency=3,
                             importance_weight=0.9, priority=0.9, jd_evidence_spans=[task], job_tasks=tasks)
    params = {}
    if calibrated:
        from adaptive_questioning.evidence.seniority import resolve_seniority
        params.update(calibration_version="v1", seniority=resolve_seniority(title,task))
    blueprint = engine.build_blueprint(BlueprintRequest(skills=[profile], opening=InterviewOpening(role_title=title), **params))
    row["blueprint"] = blueprint.model_dump(mode="json")
    return StartRequest(session_id=case["id"], skills=[profile], blueprint=blueprint, blueprint_revision=1,
                        verification_sources=dict(jd={task:task}, cv={}), config=dict(max_questions=3,duration_seconds=600))


def main():
    if __package__:
        from .request_budget import RequestBudget
    else:
        from request_budget import RequestBudget
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-requests", type=int, help="Hard cap on model requests including retries, per process")
    parser.add_argument("--source", type=Path, default=AI)
    parser.add_argument("--output-dir", type=Path, default=HERE)
    parser.add_argument("--version", choices=["legacy","v1"], required=True)
    parser.add_argument("--dimension-profile", action="store_true",
                        help="Attach technical-v1 to synthetic v1 variants. Use a separate output directory.")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--limit", type=int, default=600)
    parser.add_argument("--suite", choices=["matrix","endtoend"], default="matrix")
    parser.add_argument("--difficulties", nargs="+", type=int, choices=range(1,6))
    parser.add_argument("--case-ids", nargs="+")
    parser.add_argument("--trace-coding", action="store_true", help="Separate diagnostic repeat of the 40 coding cases")
    args = parser.parse_args()
    if args.dimension_profile and (args.version != "v1" or args.suite != "matrix"):
        parser.error("--dimension-profile applies only to --version v1 --suite matrix")
    budget = RequestBudget(args.max_requests)
    if budget.exhausted:
        print("Zero request budget. No cases started.")
        return
    sys.path.insert(0, str(args.source.resolve()))
    load_dotenv(AI / ".env")
    # Pin both lanes in this benchmark process only. Do not grade an unversioned fallback.
    os.environ["OPENROUTER_MODEL"] = os.environ["OPENROUTER_FAST_MODEL"] = "deepseek/deepseek-v4.1-flash-1017"
    for key in ("AI_INTERVIEW_FALLBACK_MODEL", "AI_INTERVIEW_OPENROUTER_FALLBACK_MODEL", "OPENROUTER_FALLBACK_MODEL"):
        os.environ[key] = ""
    os.environ["EVIDENCE_LIVE_CONCURRENCY"] = str(args.workers)
    from adaptive_questioning.evidence import telemetry
    from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
    from adaptive_questioning.evidence.workflow import EvidenceWorkflow
    from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR
    from adaptive_questioning.optimization.benchmark_interview_quality import next_question, question_record
    from adaptive_questioning.optimization.benchmark_module3 import SessionTelemetryCapture
    provider = DSPyAssessmentProvider(compiled_dir=str(DEFAULT_COMPILED_DIR))
    if any(lm.model != "openrouter/deepseek/deepseek-v4.1-flash-1017" for lm in (provider.lm, provider.fast_lm)):
        raise ValueError("Set the interview model to deepseek/deepseek-v4.1-flash-1017")
    engine = EvidenceWorkflow(provider)
    capture = SessionTelemetryCapture()
    for name in ("uvicorn.error", "adaptive_questioning.evidence.workflow"):
        log = logging.getLogger(name)
        log.setLevel(logging.INFO)
        log.addHandler(capture)
        log.propagate = False
    logging.getLogger("litellm").setLevel(logging.ERROR)
    usage = defaultdict(list)
    lock = Lock()
    send = httpx.Client.send
    def track(client, request, **options):
        if request.url.path.endswith("/chat/completions"):
            budget.reserve(telemetry.session_id.get())
        response = send(client, request, **options)
        if request.url.path.endswith("/chat/completions") and not options.get("stream"):
            data = response.json() if response.status_code == 200 else {}
            u = data.get("usage") or {}
            with lock:
                usage[telemetry.session_id.get()].append(dict(model=data.get("model"), status=response.status_code,
                     cost=u.get("cost"), prompt=u.get("prompt_tokens"), completion=u.get("completion_tokens")))
        return response
    httpx.Client.send = track
    calibrated = args.version == "v1"
    def execute(case):
        if budget.exhausted:
            return None
        token = telemetry.session_id.set(case["id"])
        t0 = time.monotonic()
        row = dict(case=case, version=args.version, questions=[], model=provider.lm.model)
        if args.dimension_profile:
            row["dimension_scale"] = "technical-v1"
        if calibrated:
            row.update(calibration_version="v1", seniority=case["role"].upper())
        stage = "inputs"
        try:
            if args.suite == "matrix":
                req = build(case, calibrated, dimension_profile=args.dimension_profile)
            else:
                stage = "blueprint"
                req = endtoend(engine, case, calibrated, row)
            stage = "q1"
            t1 = time.monotonic()
            snap = next_question(engine, engine.start(req).snapshot)
            if not snap.pending_turn:
                raise RuntimeError("No pending question")
            q = question_record(snap)
            q.pop("criteria", None)
            row["questions"].append(q)
        except Exception as exc:
            row["generation_error"] = dict(stage=stage, type=type(exc).__name__)
            cause = exc
            while cause.__cause__ and cause.__cause__ is not cause:
                cause = cause.__cause__
            if isinstance(cause, ValueError):
                row["reason"] = str(cause)[:500]
        finally:
            telemetry.session_id.reset(token)
        row["elapsed"] = round(time.monotonic()-t0,3)
        if stage == "q1":
            row["q1_time"] = round(time.monotonic()-t1,3)
        events, warnings = capture.pop_session(case["id"])
        row["warnings"] = warnings
        row["trace"] = [e for e in events if e["event"] in {
            "question.generated","coding_spec.stripped","question.soft_fallback","question.editor_started",
            "question.axis_review","question.local_reserve","question.adjacent_difficulty",
            "profile.output","profile.explanation"}]
        row["events"] = dict(Counter(e["event"] for e in events))
        row["operations"] = dict(Counter(e["fields"].get("operation", "unknown") for e in events
                                         if e["event"]=="model.completed"))
        row["rejects"] = [e["fields"] for e in events if "reject" in e["event"] or "invalid" in e["event"]]
        row["usage"] = usage.pop(case["id"], [])
        # A partial case is neither a failure nor a completed sample. Leave it resumable.
        return None if budget.interrupted(case["id"]) else row
    args.output_dir.mkdir(exist_ok=True, parents=True)
    output = args.output_dir / f"{args.suite}_{args.version}.jsonl"
    cases = list(matrix()) if args.suite == "matrix" else list(live_cases())
    if args.trace_coding:
        assert args.suite=="matrix"
        cases=[case for case in cases if case["mode"]=="CODING"]
        output=args.output_dir / f"trace_coding_{args.version}.jsonl"
    random.Random(1214).shuffle(cases)
    if args.difficulties:
        cases = [case for case in cases if case["difficulty"] in args.difficulties]
    if args.case_ids:
        cases = [case for case in cases if case["id"] in args.case_ids]
        assert len(cases) == len(set(args.case_ids))
    done = [json.loads(s) for s in output.read_text(encoding="utf8").splitlines()] if output.exists() else []
    if args.suite == "matrix":
        check_matrix_scale(done, args.dimension_profile)
    ids = {r["case"]["id"] for r in done}
    pending = [c for c in cases[:args.limit] if c["id"] not in ids]
    print(args.source, args.version, provider.lm.model, len(pending), flush=True)
    with output.open("a",encoding="utf8") as out, ThreadPoolExecutor(args.workers) as pool:
        tasks = [pool.submit(execute,c) for c in pending]
        for task in as_completed(tasks):
            row = task.result()
            if row is None:
                continue
            out.write(json.dumps(row,ensure_ascii=False)+"\n")
            out.flush()
            done.append(row)
            if len(done) % 25 == 0 or len(done) <= 5:
                print(len(done),sum(bool(r["questions"]) for r in done),row.get("generation_error"),
                      row.get("reason","")[:80],len(row["usage"]),flush=True)
            if row.get("generation_error",{}).get("stage")=="inputs" or any(
                u["status"] in (401,402,403) for u in row["usage"]):
                for future in tasks:
                    future.cancel()
                raise RuntimeError("Check setup or provider authorization before resuming.")
    if budget.exhausted:
        print("Reached request cap", budget.used, "Only complete cases saved.", flush=True)


if __name__ == "__main__":
    main()

"""Gold few-shot demonstrations & train/val split for all 5 Stage 1 (skill_gap) DSPy Modules."""

import json
from typing import Dict, List, Tuple

import dspy

from skill_gap.domain.enums import RichnessLabel, SeniorityLevel
from skill_gap.domain.models import JobBlock, SpanMapping, SpanRichness, UNASSIGNED_JOB_ID
from skill_gap.services.jd_source_coverage import JDSourceAudit, SkillLevelEstimate, SourceBlockReview
from skill_gap.services.task_evidence import IndexedFinding, TaskComparison, TaskComparisons


def get_gold_job_extraction_examples() -> List[dspy.Example]:
    return [
        dspy.Example(
            cv_text=(
                "Jane Smith - DevOps Engineer\n"
                "Công ty CloudNine (03/2024 - Hiện tại) - Vị trí: DevOps Lead\n"
                "- Thiết kế và vận hành hạ tầng Kubernetes cho 50+ microservices.\n"
                "Công ty StartupXYZ (06/2019 - 02/2024) - Vị trí: DevOps Engineer\n"
                "- Quản lý cluster Kubernetes quy mô nhỏ, khoảng 10 services.\n"
                "- Viết Terraform để provision hạ tầng AWS."
            ),
            job_blocks=[
                JobBlock(
                    job_id="job_1",
                    title="DevOps Lead",
                    seniority_level=SeniorityLevel.LEAD,
                    start_date="2024-03",
                    end_date=None,
                    raw_text="Thiết kế và vận hành hạ tầng Kubernetes cho 50+ microservices.",
                ),
                JobBlock(
                    job_id="job_2",
                    title="DevOps Engineer",
                    seniority_level=SeniorityLevel.MID,
                    start_date="2019-06",
                    end_date="2024-02",
                    raw_text="Quản lý cluster Kubernetes quy mô nhỏ, khoảng 10 services. Viết Terraform để provision hạ tầng AWS.",
                ),
            ],
        ).with_inputs("cv_text"),
        dspy.Example(
            cv_text=(
                "NGUYỄN VĂN A - BACKEND ENGINEER\n"
                "HỌC VẤN:\n"
                "Đại học Bách Khoa (09/2017 - 06/2021) - Kỹ sư Khoa học Máy tính\n\n"
                "KINH NGHIỆM LÀM VIỆC:\n"
                "1. FinTech Corp (Jan 2022 - Dec 2023) | Senior Backend Developer\n"
                "- Xây dựng hệ thống thanh toán bằng Python FastAPI và PostgreSQL chịu tải 5,000 TPS.\n"
                "2. Global Retail Lab (06/2022 - 06/2023) | Part-time Backend Consultant\n"
                "- Tối ưu hóa truy vấn SQL và xây dựng ETL pipeline bằng Python.\n\n"
                "KỸ NĂNG KHÁC: Python, Golang, Docker, Redis, Git."
            ),
            job_blocks=[
                JobBlock(
                    job_id="job_1",
                    title="Senior Backend Developer",
                    seniority_level=SeniorityLevel.SENIOR,
                    start_date="2022-01",
                    end_date="2023-12",
                    raw_text="Xây dựng hệ thống thanh toán bằng Python FastAPI và PostgreSQL chịu tải 5,000 TPS.",
                ),
                JobBlock(
                    job_id="job_2",
                    title="Part-time Backend Consultant",
                    seniority_level=SeniorityLevel.MID,
                    start_date="2022-06",
                    end_date="2023-06",
                    raw_text="Tối ưu hóa truy vấn SQL và xây dựng ETL pipeline bằng Python.",
                ),
            ],
        ).with_inputs("cv_text"),
        dspy.Example(
            cv_text=(
                "Trần Minh Hoàng - Frontend Developer\n"
                "Kinh nghiệm:\n"
                "Công ty WebStudio (Tháng 10/2021 - 2023) - Junior Frontend Developer\n"
                "- Phát triển giao diện người dùng bằng Vue.js và TailwindCSS theo thiết kế Figma.\n"
                "Công ty SoftLab (T3/2021 - T9/2021) - Thực tập sinh Frontend (Frontend Intern)\n"
                "- Hỗ trợ cắt HTML/CSS và viết component React cơ bản dưới sự hướng dẫn của Mentor."
            ),
            job_blocks=[
                JobBlock(
                    job_id="job_1",
                    title="Junior Frontend Developer",
                    seniority_level=SeniorityLevel.JUNIOR,
                    start_date="2021-10",
                    end_date="2023-01",
                    raw_text="Phát triển giao diện người dùng bằng Vue.js và TailwindCSS theo thiết kế Figma.",
                ),
                JobBlock(
                    job_id="job_2",
                    title="Thực tập sinh Frontend (Frontend Intern)",
                    seniority_level=SeniorityLevel.INTERN,
                    start_date="2021-03",
                    end_date="2021-09",
                    raw_text="Hỗ trợ cắt HTML/CSS và viết component React cơ bản dưới sự hướng dẫn của Mentor.",
                ),
            ],
        ).with_inputs("cv_text"),
        dspy.Example(
            cv_text=(
                "Lê Thu Hà - Fresher Software Engineer\n"
                "HỌC VẤN: Đại học Công nghệ Thông tin (2020 - 2024), GPA 3.5/4.0\n"
                "ĐỒ ÁN TỐT NGHIỆP: Xây dựng website thương mại điện tử bằng Node.js và MongoDB.\n"
                "CHỨNG CHỈ: AWS Certified Cloud Practitioner.\n"
                "KỸ NĂNG: JavaScript, Node.js, React, MongoDB, Git."
            ),
            job_blocks=[],
        ).with_inputs("cv_text"),
    ]


def get_gold_span_mapping_examples() -> List[dspy.Example]:
    return [
        dspy.Example(
            jobs_context=(
                "[job_1] DevOps Lead (2024-03 - None):\n"
                "Thiết kế và vận hành hạ tầng Kubernetes cho 50+ microservices.\n"
                "[job_2] DevOps Engineer (2019-06 - 2024-02):\n"
                "Quản lý cluster Kubernetes quy mô nhỏ. Viết Terraform để provision hạ tầng AWS."
            ),
            spans_context=(
                "- Thiết kế và vận hành hạ tầng Kubernetes cho 50+ microservices.\n"
                "- Viết Terraform để provision hạ tầng AWS.\n"
                "- Kỹ năng khác: Docker, Helm, Prometheus"
            ),
            span_mappings=[
                SpanMapping(span="Thiết kế và vận hành hạ tầng Kubernetes cho 50+ microservices.", job_id="job_1"),
                SpanMapping(span="Viết Terraform để provision hạ tầng AWS.", job_id="job_2"),
                SpanMapping(span="Kỹ năng khác: Docker, Helm, Prometheus", job_id=UNASSIGNED_JOB_ID),
            ],
        ).with_inputs("jobs_context", "spans_context"),
        dspy.Example(
            jobs_context=(
                "[job_1] Senior Backend Developer (2022-01 - 2023-12):\n"
                "Xây dựng API thanh toán với FastAPI và PostgreSQL.\n"
                "[job_2] Backend Intern (2021-01 - 2021-06):\n"
                "Hỗ trợ viết unit test bằng pytest."
            ),
            spans_context=(
                "- Xây dựng API thanh toán với FastAPI và PostgreSQL.\n"
                "- Hỗ trợ viết unit test bằng pytest.\n"
                "- Chứng chỉ AWS Solutions Architect Associate"
            ),
            span_mappings=[
                SpanMapping(span="Xây dựng API thanh toán với FastAPI và PostgreSQL.", job_id="job_1"),
                SpanMapping(span="Hỗ trợ viết unit test bằng pytest.", job_id="job_2"),
                SpanMapping(span="Chứng chỉ AWS Solutions Architect Associate", job_id=UNASSIGNED_JOB_ID),
            ],
        ).with_inputs("jobs_context", "spans_context"),
        dspy.Example(
            jobs_context=(
                "[job_1] Mobile Developer (2022-05 - None):\n"
                "Phát triển ứng dụng Flutter kết nối REST API và Firebase Auth."
            ),
            spans_context=(
                "- Phát triển ứng dụng Flutter kết nối REST API và Firebase Auth.\n"
                "- Tóm tắt: Thành thạo Dart, Kotlin, Swift"
            ),
            span_mappings=[
                SpanMapping(span="Phát triển ứng dụng Flutter kết nối REST API và Firebase Auth.", job_id="job_1"),
                SpanMapping(span="Tóm tắt: Thành thạo Dart, Kotlin, Swift", job_id=UNASSIGNED_JOB_ID),
            ],
        ).with_inputs("jobs_context", "spans_context"),
    ]


def get_gold_jd_auditor_examples() -> List[dspy.Example]:
    ctx1 = json.dumps(
        {
            "jd_header": "Senior Backend Engineer (Python / PostgreSQL)",
            "skills": {"python": "Python", "postgresql": "PostgreSQL", "docker": "Docker"},
            "blocks": [
                {"start": 0, "text": "Thiết kế API xử lý thanh toán bằng Python FastAPI và viết test tích hợp", "section": "responsibilities", "kind": "REQUIRED"},
                {"start": 80, "text": "Tối ưu truy vấn chậm trên PostgreSQL bằng phân tích query plan và index", "section": "responsibilities", "kind": "REQUIRED"},
                {"start": 160, "text": "Có kiến thức cơ bản về Docker", "section": "nice to have", "kind": "OPTIONAL"},
                {"start": 200, "text": "Bảo hiểm sức khỏe toàn diện và 15 ngày phép năm", "section": "benefits", "kind": "UNSPECIFIED"},
            ],
            "corrections": {},
        },
        ensure_ascii=False,
    )
    ctx2 = json.dumps(
        {
            "jd_header": "Junior Frontend Developer (React / TypeScript)",
            "skills": {"react": "React", "typescript": "TypeScript"},
            "blocks": [
                {"start": 0, "text": "Xây dựng giao diện quản lý đơn hàng bằng React hoặc Next.js theo thiết kế Figma", "section": "responsibilities", "kind": "REQUIRED"},
                {"start": 90, "text": "6-12 tháng kinh nghiệm làm việc với TypeScript", "section": "requirements", "kind": "REQUIRED"},
            ],
            "corrections": {},
        },
        ensure_ascii=False,
    )
    return [
        dspy.Example(
            context=ctx1,
            result=JDSourceAudit(
                blocks=[
                    SourceBlockReview(
                        start=0,
                        kind="TASK",
                        skill_id="python",
                        outcomes=["Thiết kế API xử lý thanh toán bằng Python FastAPI", "viết test tích hợp"],
                        requirement_kind="REQUIRED",
                    ),
                    SourceBlockReview(
                        start=80,
                        kind="TASK",
                        skill_id="postgresql",
                        outcomes=["Tối ưu truy vấn chậm trên PostgreSQL bằng phân tích query plan và index"],
                        requirement_kind="REQUIRED",
                    ),
                    SourceBlockReview(start=160, kind="SKILL_ONLY", skill_id="docker", outcomes=[], requirement_kind="OPTIONAL"),
                    SourceBlockReview(start=200, kind="CONTEXT", skill_id=None, outcomes=[], requirement_kind="UNSPECIFIED"),
                ],
                skill_levels=[
                    SkillLevelEstimate(jd_skill_id="python", required_level=3.5),
                    SkillLevelEstimate(jd_skill_id="postgresql", required_level=4.0),
                    SkillLevelEstimate(jd_skill_id="docker", required_level=1.5),
                ],
            ),
        ).with_inputs("context"),
        dspy.Example(
            context=ctx2,
            result=JDSourceAudit(
                blocks=[
                    SourceBlockReview(
                        start=0,
                        kind="TASK",
                        skill_id="react",
                        outcomes=["Xây dựng giao diện quản lý đơn hàng bằng React hoặc Next.js theo thiết kế Figma"],
                        requirement_kind="REQUIRED",
                    ),
                    SourceBlockReview(start=90, kind="SKILL_ONLY", skill_id="typescript", outcomes=[], requirement_kind="REQUIRED"),
                ],
                skill_levels=[
                    SkillLevelEstimate(jd_skill_id="react", required_level=2.5),
                    SkillLevelEstimate(jd_skill_id="typescript", required_level=2.0),
                ],
            ),
        ).with_inputs("context"),
    ]


def get_gold_span_richness_examples() -> List[dspy.Example]:
    return [
        dspy.Example(
            skill_id="kubernetes, docker",
            spans_text=json.dumps(
                {
                    "span_1": "Thiết kế và vận hành hạ tầng Kubernetes cho 50+ microservices với zero-downtime deployment.",
                    "span_2": "Kỹ năng: Docker, Kubernetes, Helm, GitLab CI",
                    "span_3": "Hỗ trợ team kiểm tra cấu hình Docker trong môi trường staging.",
                },
                ensure_ascii=False,
            ),
            analyses=[
                SpanRichness(span="span_1", richness_label=RichnessLabel.RICH_CONTEXT),
                SpanRichness(span="span_2", richness_label=RichnessLabel.LIST_ONLY),
                SpanRichness(span="span_3", richness_label=RichnessLabel.AMBIGUOUS),
            ],
        ).with_inputs("skill_id", "spans_text"),
        dspy.Example(
            skill_id="postgresql, java",
            spans_text=json.dumps(
                {
                    "span_1": "Tối ưu truy vấn PostgreSQL bằng composite index giúp giảm thời gian phản hồi từ 1.8s xuống 120ms.",
                    "span_2": "Thành thạo Java Core và Spring Boot.",
                    "span_3": "Tìm hiểu và tham gia đọc mã nguồn dự án Spring Boot của nhóm.",
                },
                ensure_ascii=False,
            ),
            analyses=[
                SpanRichness(span="span_1", richness_label=RichnessLabel.RICH_CONTEXT),
                SpanRichness(span="span_2", richness_label=RichnessLabel.LIST_ONLY),
                SpanRichness(span="span_3", richness_label=RichnessLabel.AMBIGUOUS),
            ],
        ).with_inputs("skill_id", "spans_text"),
    ]


def get_gold_task_evidence_examples() -> List[dspy.Example]:
    ctx1 = json.dumps(
        {
            "cv_passages": {
                "1": "Xây dựng REST API đặt hàng bằng Spring Boot và PostgreSQL cho 2.000 người dùng nội bộ.",
                "2": "Thành thạo Kafka, Redis và Docker.",
            },
            "tasks": [
                {
                    "task_id": "t1",
                    "jd_passage": "Xây dựng API đặt hàng bằng Spring Boot và xử lý idempotency khi gửi trùng yêu cầu",
                    "outcomes": ["Xây dựng API đặt hàng bằng Spring Boot", "xử lý idempotency khi gửi trùng yêu cầu"],
                },
                {
                    "task_id": "t2",
                    "jd_passage": "Thiết kế cơ chế consumer Kafka xử lý retry và dead-letter queue",
                    "outcomes": ["Thiết kế cơ chế consumer Kafka xử lý retry và dead-letter queue"],
                },
            ],
        },
        ensure_ascii=False,
    )
    return [
        dspy.Example(
            context=ctx1,
            result=TaskComparisons(
                tasks=[
                    TaskComparison(
                        task_id="t1",
                        evidence=[
                            IndexedFinding(
                                kind="DEMONSTRATED",
                                statement="Ứng viên đã trực tiếp xây dựng REST API đặt hàng bằng Spring Boot.",
                                passage_id=1,
                            )
                        ],
                        needs_verification=["Chưa có bằng chứng về cách xử lý idempotency khi nhận yêu cầu trùng lặp."],
                        cv_suggestion="Nếu bạn từng xử lý yêu cầu trùng, hãy thêm vào dòng mô tả API đặt hàng cách bạn ngăn hệ thống tạo hai đơn cho cùng một yêu cầu.",
                    ),
                    TaskComparison(
                        task_id="t2",
                        evidence=[],
                        needs_verification=["CV chỉ liệt kê Kafka mà chưa nêu kinh nghiệm thiết kế consumer, retry hay dead-letter queue."],
                        cv_suggestion="Nếu bạn phụ trách Kafka consumer, hãy nêu trong mục Dự án cách bạn cấu hình số lần thử lại và nơi chuyển các tin nhắn vẫn gặp lỗi.",
                    ),
                ]
            ),
        ).with_inputs("context"),
    ]


def get_dspy_trainset_and_valset(train_ratio: float = 0.75) -> Dict[str, Tuple[List[dspy.Example], List[dspy.Example]]]:
    datasets = {
        "job_extractor": get_gold_job_extraction_examples(),
        "span_mapper": get_gold_span_mapping_examples(),
        "jd_auditor": get_gold_jd_auditor_examples(),
        "span_richness": get_gold_span_richness_examples(),
        "task_evidence": get_gold_task_evidence_examples(),
    }
    splits: Dict[str, Tuple[List[dspy.Example], List[dspy.Example]]] = {}
    for name, items in datasets.items():
        if len(items) <= 1:
            splits[name] = (items, items)
        else:
            cut = max(1, min(len(items) - 1, int(round(len(items) * train_ratio))))
            splits[name] = (items[:cut], items[cut:])
    return splits

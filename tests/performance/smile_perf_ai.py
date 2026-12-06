"""Test-only model adapters. The app's API, matching, gap and interview flows stay active."""

import asyncio
from collections import Counter
import json
import os
import re
from threading import Lock
from time import sleep
from types import SimpleNamespace

from adaptive_questioning.evidence import routes as interview
from adaptive_questioning.evidence.models import BlueprintDraft, Question
from app import document_classification
from app.main import app
from matching_cv.app import container as matching
from matching_cv.app.api.v1.endpoints import unified
from matching_cv.app.eligibility.models import EligibilityReport
from matching_cv.app.schemas.unified_skill_extraction import UnifiedExtractFileResponse
from skill_gap.adapters.config import load_config
from skill_gap.pipeline.orchestrator import SkillGapOrchestrator


DELAY = int(os.getenv("SMILE_PERF_LLM_DELAY_MS", "150")) / 1000
CALLS = Counter()
LOCK = Lock()
SQL_DUTY = "The developer must write SQL queries that use joins and aggregations for operational reporting."
TERMS = {
    "java": "Java", "spring-boot": "Spring Boot", "rest-api": "REST API",
    "junit": "JUnit", "sql": "SQL",
}


def count(name):
    with LOCK:
        CALLS[name] += 1


def quoted_line(text, term):
    pattern = r"\bREST APIs?\b" if term == "REST API" else rf"\b{re.escape(term)}\b"
    return next(
        (line.strip() for line in text.splitlines() if re.search(pattern, line, re.I)),
        "",
    )


async def classify_fixture(_client, _model, messages, **_kwargs):
    count("document_classification")
    await asyncio.sleep(DELAY)
    source = messages[-1]["content"]
    kind = "CV" if "CURRICULUM VITAE" in source else "JD" if "JOB DESCRIPTION" in source else "OTHER"
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"kind": kind})))])


def document(kind, text, filename):
    skills = []
    for key, term in TERMS.items():
        quote = quoted_line(text, term)
        if not quote:
            continue
        start = text.index(quote)
        mention = start + quote.lower().index(term.lower())
        skills.append({
            "skill_id": key, "surface_forms": [term], "confidence": 0.95,
            "evidences": [{"surface_form": term, "kind": "skill", "sentence": quote, "verbatim_ok": True,
                           "start": start, "end": start + len(quote), "offset_resolved": True,
                           "mention_start": mention, "mention_end": mention + len(term)}],
        })
    return {"document_type": kind, "raw_text": text, "filename": filename, "explicit": {
        "document_type": kind, "skills": skills,
        "stats": {"total_mentions": len(skills), "unique_skills": len(skills)},
    }}


async def extract_fixture(*, cv_text, jd_text, cv_filename=None, jd_filename=None):
    count("skill_extraction")
    await asyncio.sleep(DELAY)
    return UnifiedExtractFileResponse.model_validate({
        "run_id": "perf-fixture", "status": "completed", "cv_text": cv_text, "jd_text": jd_text,
        "cv": document("CV", cv_text, cv_filename), "jd": document("JD", jd_text, jd_filename),
    })


async def eligibility_fixture(_cv, _jd):
    count("eligibility")
    await asyncio.sleep(DELAY)
    return EligibilityReport(state="complete")


class SkillGapFixture:
    def complete(self, prompt, schema, **_kwargs):
        name = schema.__name__
        count("skill_gap_" + name)
        sleep(DELAY)
        if name == "JDParserOutput":
            skills = re.findall(r"(?m)^Skill ID: (.+)$", prompt)
            jd = prompt.split("JD Text:\n", 1)[1].split("\n\nSkills to analyze", 1)[0]
            requirements = []
            for skill in skills:
                quote = SQL_DUTY if skill == "sql" else quoted_line(jd, TERMS.get(skill, skill))
                tasks = [{"evidence_spans": [quote], "required_level": 3, "requirement_kind": "REQUIRED"}] if quote else []
                requirements.append({"jd_skill_id": skill, "required_level": 3, "reasoning": "JD fixture", "tasks": tasks})
            return schema.model_validate({"requirements": requirements})
        if name == "JobBlockExtraction":
            return schema.model_validate({"job_blocks": []})
        if name == "SpanMappingExtraction":
            return schema.model_validate({"span_mappings": []})
        if name == "SpanAnalysisList":
            spans = json.loads(prompt.split("Spans:\n", 1)[1])
            return schema.model_validate({"analyses": [
                {"span": key, "richness_label": "RICH_CONTEXT"} for key in spans
            ]})
        raise ValueError("Unmodelled skill-gap response: " + name)


class InterviewFixture:
    def blueprint(self, context):
        count("interview_blueprint")
        sleep(DELAY)
        payload = json.loads(context)
        requirements = payload["requirements"]
        objectives = []
        for key, item in requirements.items():
            skill = item["skill_id"]
            if skill == "sql":
                criterion = {
                    "description": "Viết truy vấn SQL dùng JOIN và GROUP BY để tính tổng báo cáo.",
                    "expected_evidence": "Dùng JOIN và GROUP BY để tính tổng.",
                    "below_target": "Gộp dữ liệu sai.", "at_target": "Tổng hợp đúng.",
                    "above_target": "Xử lý được các trường hợp biên.",
                }
            else:
                name = TERMS.get(skill, skill)
                criterion = {
                    "description": f"Giải thích cách vận dụng {name} cho hệ thống trong JD.",
                    "expected_evidence": f"Nêu cách sử dụng {name} trong hệ thống.",
                    "below_target": "Mô tả thiếu chính xác.", "at_target": "Mô tả chính xác.",
                    "above_target": "Liên hệ đúng với hệ thống cụ thể.",
                }
            modes = [mode for mode in payload["task_intent_modes"].get(key, []) if mode != "CODING"]
            if key in payload["coding_eligible_requirements"]:
                modes.append("CODING")
            objectives.append({
                "requirement_id": key, "skill_id": skill, "target_depth": 2,
                "criteria": [criterion],
                "suitable_modes": [{"mode": mode, "criterion_indices": [0]}
                                   for mode in (modes or ["TECHNICAL_EXPLANATION"])],
            })
        return BlueprintDraft.model_validate({"objectives": objectives})

    def question(self, context):
        count("interview_question")
        sleep(DELAY)
        contract = json.loads(context)["required_question_contract"]
        ddl = "CREATE TABLE customers(id INTEGER, name TEXT); CREATE TABLE orders(customer_id INTEGER, total INTEGER);"
        solution = "SELECT c.name, SUM(o.total) FROM customers c JOIN orders o ON o.customer_id=c.id GROUP BY c.id,c.name ORDER BY SUM(o.total) DESC;"
        return Question.model_validate({
            "text": "Với bảng customers(id, name) và orders(customer_id, total), hãy viết truy vấn SQL dùng JOIN để tính tổng đơn hàng theo khách hàng, rồi sắp xếp tổng giảm dần.",
            "criterion_ids": contract["criterion_ids"], "mode": contract["mode"], "depth": contract["depth"],
            "evidence_scope": contract.get("evidence_scope", "customer-order-totals"),
            "requires_code": True, "coding_spec": {
                "language": "sql", "starter_code": "-- Viết truy vấn ở đây",
                "setup_sql": ddl, "reference_solution": solution,
                "sample_tests": [{"name": "sum", "input_data": "INSERT INTO customers VALUES (1,'A'); INSERT INTO orders VALUES (1,2),(1,5);", "expected_output": '[["A",7]]'}],
                "hidden_tests": [{"name": "order", "input_data": "INSERT INTO customers VALUES (1,'A'),(2,'B'); INSERT INTO orders VALUES (1,2),(2,3);", "expected_output": '[["B",3],["A",2]]'}],
            },
        })

    def review_question(self, _context):
        count("interview_question_review")
        return "ALIGNED"


document_classification.matching_json_chat = classify_fixture
matching.unified_skill_service.extract_unified_from_texts = extract_fixture
matching.check_eligibility = eligibility_fixture
gap_workflow = SkillGapOrchestrator(llm_client=SkillGapFixture(), config=load_config(),
                                   checkpoint_store=unified.StageCheckpointStore())
unified._get_orchestrator = lambda _request: gap_workflow
interview.DSPyAssessmentProvider = lambda **_kwargs: InterviewFixture()


@app.get("/__perf/proof")
def proof():
    with LOCK:
        return {"fixtureMode": True, "delayMs": round(DELAY * 1000), "simulatedCalls": dict(CALLS)}

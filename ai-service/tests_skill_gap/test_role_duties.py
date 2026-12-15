import pytest

from skill_gap.services.jd_source_coverage import (
    JD_DUTIES_SKILL_ID, SourceBlockReview, _is_job_duty, _task_assignments, source_blocks,
)


@pytest.mark.parametrize("role", ["developer", "candidate", "engineer"])
def test_duty_after_qualification_keeps_its_own_evidence_offset(role):
    duty = f"The {role} must write SQL queries that use joins and aggregations for operational reporting."
    jd = f"Required qualifications: Experience developing REST APIs. Proficiency in SQL is required. {duty}"
    qualification, task = source_blocks(jd)
    assert task.text == duty == jd[task.start:]
    assert _is_job_duty(task)
    assert not _is_job_duty(qualification)


def test_excel_action_and_qualification_list_are_not_generic_duties():
    task = "Use Excel pivot tables to compare monthly sales across stores."
    skills = "Proficiency in Python, SQL, Power BI and Microsoft Excel is required."
    catalog = {"python": "Python", "sql": "SQL", "power-bi": "Power BI", "microsoft-excel": "Microsoft Excel"}
    duty, knowledge = source_blocks(f"Responsibilities\n- {task}\nRequired qualifications\n{skills}")
    assert duty.text == task and knowledge.text == skills
    review = SourceBlockReview(start=duty.start, kind="TASK", skill_id=JD_DUTIES_SKILL_ID, outcomes=[task])
    [(block, owner)] = _task_assignments(duty, review, catalog)
    assert owner.skill_id == "microsoft-excel" and block.text == task
    mistaken = review.model_copy(update={"start": knowledge.start, "outcomes": [skills]})
    assert not list(_task_assignments(knowledge, mistaken, catalog))

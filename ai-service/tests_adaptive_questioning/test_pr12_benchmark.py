"""Offline checks on the synthetic benchmark, without running an external model."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

import pytest

from benchmarks.depth_difficulty_20261214.review_pr12 import reconcile
from benchmarks.depth_difficulty_20261214 import compare_mini, grade, run_matrix
from benchmarks.depth_difficulty_20261214.request_budget import BudgetExhausted, RequestBudget

RUN = Path(__file__).resolve().parents[1] / "benchmarks" / "depth_difficulty_20261214" / "pr12"


def read(name):
    return json.loads((RUN / name).read_text(encoding="utf8"))


def test_parallel_benchmark_budget_marks_only_interrupted_cases():
    budget = RequestBudget(7)
    def send(case_id):
        try:
            budget.reserve(case_id)
            return True
        except BudgetExhausted:
            return False
    cases = [str(i) for i in range(30)]
    with ThreadPoolExecutor(8) as pool:
        completed = list(pool.map(send, cases))
    assert budget.exhausted and sum(completed) == budget.used == 7
    assert completed == [not budget.interrupted(key) for key in cases]
    with pytest.raises(ValueError):
        RequestBudget(-1)


@pytest.mark.parametrize("cli,args", [(run_matrix, ["--version", "v1"]), (grade, [])])
def test_zero_budget_exits_before_loading_keys_or_starting_workers(monkeypatch, cli, args):
    monkeypatch.setattr(sys, "argv", ["offline", "--max-requests", "0", *args])
    monkeypatch.setattr(cli, "load_dotenv", lambda *_: pytest.fail("No setup permitted"))
    cli.main()


def test_anonymized_sample_and_two_reviewer_scoring():
    key, tasks = read("human_key.json"), read("human_tasks.json")
    blank = read("rating_template.json")
    assert len(tasks) == len(key) == len(blank) == read("metrics.json")["expert_packet"]["sample"]
    assert all(set(t) == {"id", "question", "mode", "coding_spec", "history"} for t in tasks)
    assert all("hidden_tests" not in (t["coding_spec"] or {}) for t in tasks)
    with pytest.raises(ValueError):
        reconcile(key, blank, blank)
    # Synthetic ratings only. Never write them to the review files.
    ratings = [dict(id=k["id"], depth=k["depth"], difficulty=k["difficulty"], grounded=True, aligned=True)
               for k in key]
    changed = deepcopy(ratings)
    changed[0]["difficulty"] = 1 if ratings[0]["difficulty"] != 1 else 2
    changed[0]["aligned"] = False
    result = reconcile(key, ratings, list(reversed(changed)))
    assert result["agreement"]["depth"] == 1
    assert result["agreement"]["difficulty"] < 1
    assert set(result["disagreements"][ratings[0]["id"]]) == {"difficulty", "aligned"}
    for malformed in [ratings[:-1], ratings + [ratings[0]]]:
        with pytest.raises(ValueError):
            reconcile(key, ratings, malformed)


def test_mini_counts_only_graded_questions_and_retains_failures():
    case = dict(depth=3, difficulty=4)
    base = dict(case=case, issued=True, actual_L=3, actual_D=4, requests=3, cost=0)
    stats = compare_mini.summary([base, base | dict(actual_D=3), base | dict(actual_L=2),
                                  base | dict(issued=False, actual_L=None, actual_D=None),
                                  base | dict(actual_L=None, actual_D=None)])
    assert (stats["cases"], stats["issued"], stats["graded"]) == (5, 4, 3)
    assert (stats["correct_L"], stats["correct_D"], stats["correct_both"]) == (2, 2, 1)


def test_archived_mini_has_paired_inputs_and_no_ungraded_emissions():
    before, _, _ = compare_mini.join(compare_mini.BASE)
    after, _, _ = compare_mini.join(compare_mini.RUN)
    assert after.keys() <= before.keys()
    assert all(before[k]["case"] == r["case"] for k, r in after.items())
    assert all((r["actual_L"] is not None) == r["issued"] for r in after.values())
    metrics = json.loads((compare_mini.RUN / "metrics.json").read_text(encoding="utf8"))
    assert metrics["current"] == compare_mini.summary(list(after.values()))
    assert set(metrics["incomplete"]) == set(compare_mini.SELECTED) - after.keys()


def test_summary_counts_attempts_and_separates_issued_from_failed():
    metrics = read("metrics.json")
    for suite, total in [("matrix", 600), ("endtoend", 40)]:
        assert metrics[suite]["paired"]["all"] == total
        for version in ("legacy", "v1", "pr89", "pr12"):
            item = metrics[suite][version]
            assert item["total"] == total == item["issued"] + item["bp_failed"] + item["q_failed"]
            assert item["graded"] == item["issued"]
            assert item["matches"] == sum(row["matches"] for row in item["role"].values())
            assert item["yield"] == round(item["matches"] * 100 / total, 2)
            assert item["both"] == round(item["matches"] * 100 / item["issued"], 2)

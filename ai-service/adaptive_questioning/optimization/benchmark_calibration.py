"""Blind review packs and scoring for paired baseline/V1 runs. No network or model calls."""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel, Field, StrictBool


class Rating(BaseModel):
    id: int = Field(strict=True, gt=0)
    depth: int = Field(strict=True, ge=1, le=4)
    difficulty: int = Field(strict=True, ge=1, le=5)
    grounded: StrictBool
    aligned: StrictBool


def blind(rows: list[dict], seed: int) -> tuple[list[dict], list[dict]]:
    """Share only visible tasks with reviewers. Keep cases, axes and failures in the answer key."""
    tasks, key = [], []
    shuffled = list(rows)
    random.Random(seed).shuffle(shuffled)
    for row in shuffled:
        case = row["case"]
        version = row.get("calibration_version", "legacy")
        for index, question in enumerate(row["questions"]):
            number = len(tasks) + 1
            tasks.append(dict(id=number, question=question["text"], mode=question["mode"],
                              coding_spec=question.get("coding_spec"),
                              history=[q["text"] for q in row["questions"][:index]]))
            key.append(dict(id=number, version=version, case=case["id"], mode=question["mode"],
                            depth=case["depth"] if not index else question["depth"],
                            difficulty=case.get("difficulty", question.get("difficulty")) if not index
                            else question.get("difficulty"), opening=not index,
                            group=case.get("comparison_group"), level=row.get("seniority")))
        if row.get("generation_error"):
            key.append(dict(id=None, case=case["id"], version=version, failed=row["generation_error"]["stage"]))
    return tasks, key


def score(key: list[dict], reviews: list[dict]) -> dict:
    ratings = {r.id: r for r in map(Rating.model_validate, reviews)}
    if len(ratings) != len(reviews) or set(ratings) != {item["id"] for item in key if item["id"]}:
        raise ValueError("Review each issued question exactly once")
    groups = defaultdict(list)
    for item in key:
        groups[item["version"]].append(item)
    return {version: _summary(rows, ratings) for version, rows in groups.items()}


def _summary(rows: list[dict], ratings: dict[int, Rating]) -> dict:
    issued = [(item, ratings[item["id"]]) for item in rows if item["id"]]
    pairs = {}
    for item, rating in issued:
        if item["opening"] and item["group"] and item["difficulty"]:
            key = (item["group"], item["mode"], item["depth"], item["difficulty"])
            if key in pairs:
                raise ValueError("Each comparison group must identify one scenario and repetition")
            pairs[key] = rating.difficulty
    adjacent = [pairs[g, m, l, d] < pairs[g, m, l, d + 1] for g, m, l, d in pairs if (g, m, l, d + 1) in pairs]
    return dict(issued=len(issued), failed_stages=len(rows) - len(issued),
                depth_fit=_rate([item["depth"] == rating.depth for item, rating in issued]),
                difficulty_fit=_rate([item["difficulty"] == rating.difficulty for item, rating in issued
                                      if item["difficulty"] is not None]),
                grounded=_rate([rating.grounded for _, rating in issued]),
                aligned=_rate([rating.aligned for _, rating in issued]),
                adjacent_pairs=len(adjacent), correctly_ordered=_rate(adjacent))


def _rate(values: list[bool]) -> float | None:
    return sum(values) / len(values) if values else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", nargs="+", type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--tasks", type=Path)
    parser.add_argument("--ratings", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.ratings:
        result = score(json.loads(args.key.read_text(encoding="utf-8")),
                       json.loads(args.ratings.read_text(encoding="utf-8")))
        print(json.dumps(result, indent=2))
        return
    if not args.runs or not args.tasks:
        parser.error("Specify --runs and --tasks to create a blind pack")
    rows = [json.loads(line) for file in args.runs for line in file.read_text(encoding="utf-8").splitlines() if line]
    tasks, key = blind(rows, args.seed)
    for file, values in [(args.tasks, tasks), (args.key, key)]:
        with file.open("x", encoding="utf-8") as output:
            json.dump(values, output, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

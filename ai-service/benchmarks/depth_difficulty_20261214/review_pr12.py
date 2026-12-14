"""Reconcile two independently completed copies of the PR 12 blind rating form offline."""
import argparse
import json
from pathlib import Path
import sys

RUN = Path(__file__).resolve().parent / "pr12"
sys.path.insert(0, str(RUN.parents[2]))
from adaptive_questioning.optimization.benchmark_calibration import score


def reconcile(key, first, second):
    # The shared scorer checks ranges, booleans, completeness and unique identifiers.
    results = [score(key, ratings) for ratings in (first, second)]
    by_id = [{r["id"]: r for r in ratings} for ratings in (first, second)]
    disagreement = {}
    rates = {}
    for axis in ("depth", "difficulty", "grounded", "aligned"):
        differences = 0
        for number, a in by_id[0].items():
            b = by_id[1][number]
            if a[axis] != b[axis]:
                disagreement.setdefault(number, {})[axis] = [a[axis], b[axis]]
                differences += 1
        rates[axis] = round(1 - differences / len(first), 4) if first else None
    return {"n": len(first), "agreement": rates, "individual_scores": results, "disagreements": disagreement}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewer_one", type=Path)
    parser.add_argument("reviewer_two", type=Path)
    options = parser.parse_args()
    if options.reviewer_one.samefile(options.reviewer_two):
        parser.error("Expected two distinct review files")
    files = [RUN / "human_key.json", options.reviewer_one, options.reviewer_two]
    result = reconcile(*(json.loads(path.read_text(encoding="utf-8-sig")) for path in files))
    print(json.dumps(result, ensure_ascii=False, indent=2))

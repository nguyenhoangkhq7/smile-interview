"""Compare the small fixed-blueprint sample with the archived sample. No model calls."""
import csv
import json

if __package__:
    from .grade import HERE, MODELS, read, uid, validate, visible
else:
    from grade import HERE, MODELS, read, uid, validate, visible

BASE = HERE / "paired_fix"
RUN = HERE / "mini_accuracy"
SELECTED = ["s04-l3-r2-d1","s00-l1-r3-d2","s04-l4-r2-d2","s02-l2-r1-d3","s00-l3-r3-d3","s04-l2-r2-d4","s02-l3-r1-d4","s04-l4-r2-d5"]


def ratings(directory):
    index = {}
    batches = read(directory / "review_deepseek.jsonl")
    for batch in batches:
        assert batch["model"] == MODELS["deepseek"]
        for rating in validate(batch["ratings"], len(batch["ratings"]), False):
            assert rating["key"] not in index
            index[rating["key"]] = rating
    return index, len(batches), sum(c or 0 for b in batches for c in b["costs"])


def join(directory):
    scores, calls, cost = ratings(directory)
    rows = {}
    for record in read(directory / "matrix_v1.jsonl"):
        case = record["case"]
        assert case["id"] not in rows
        assert record["version"] == "v1"
        assert all(u["model"] == MODELS["deepseek"] for u in record["usage"] if u["status"] == 200)
        q = next(iter(record["questions"]), None)
        rating = scores.get(uid(visible(record))) if q else None
        if q:
            assert (q["depth"], q["difficulty"]) == (case["depth"], case["difficulty"])
        rows[case["id"]] = dict(case=case, issued=bool(q), question=q["text"] if q else "",
                                actual_L=rating["L"] if rating else None, actual_D=rating["D"] if rating else None,
                                why=rating["why"] if rating else "", requests=len(record["usage"]),
                                cost=sum(u["cost"] or 0 for u in record["usage"]), warnings=record["warnings"])
    return rows, calls, cost


def summary(rows):
    graded = [r for r in rows if r["actual_L"] is not None]
    matches = [(r["case"]["depth"] == r["actual_L"], r["case"]["difficulty"] == r["actual_D"])
               for r in graded]
    return dict(cases=len(rows), issued=sum(r["issued"] for r in rows), graded=len(graded),
                correct_L=sum(l for l, d in matches), correct_D=sum(d for l, d in matches),
                correct_both=sum(l and d for l, d in matches), requests=sum(r["requests"] for r in rows),
                cost=sum(r["cost"] for r in rows))


def main():
    before, old_calls, old_cost = join(BASE)
    after, calls, cost = join(RUN)
    assert set(after) <= set(SELECTED)
    paired = [key for key in SELECTED if key in after]
    assert all(before[k]["case"] == after[k]["case"] for k in paired)
    stats = dict(model=MODELS["deepseek"], incomplete=[k for k in SELECTED if k not in paired],
                 archive=summary(list(before.values())), previous=summary([before[k] for k in paired]),
                 current=summary(list(after.values())), rating_batches=old_calls + calls, rating_cost=old_cost + cost)
    stats["recorded_cost"] = stats["current"]["cost"] + stats["rating_cost"]
    text = json.dumps(stats, indent=2)
    print(text)
    (RUN / "metrics.json").write_text(text + "\n", encoding="utf8")
    with (RUN / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["id", "skill", "role", "channel", "target_L", "target_D", "version", "issued",
                         "actual_L", "actual_D", "requests", "question", "why", "warnings"])
        for k in paired:
            for version, r in (("previous", before[k]), ("current", after[k])):
                c = r["case"]
                writer.writerow([k, c["skill"], c["role"], c["channel"], c["depth"], c["difficulty"], version,
                                 r["issued"], r["actual_L"], r["actual_D"], r["requests"], r["question"],
                                 r["why"], " | ".join(r["warnings"])])


if __name__ == "__main__":
    main()

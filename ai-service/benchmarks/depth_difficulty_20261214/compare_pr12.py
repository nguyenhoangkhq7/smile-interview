"""Audit and compare all four runs using only target-blind DeepSeek ratings."""
from collections import Counter, defaultdict
import csv
import json
import random
import sys

from compare_pr89 import RUN as PREVIOUS, aggregate
from grade import HERE, MODELS, read, records, uid, visible, validate
from summarize import SUITES, adjacent, load, paired

DEST = HERE / "pr12"
JAVA = DEST / "java"
CODING = DEST / "coding"
VERSIONS = ("legacy", "v1", "pr89", "pr12")


def java_group(case):
    return case["skill"] == "Java" and case["depth"] == 3 and case.get("scenario") in (None, "collections")


def collect(directory):
    raw = list(records(directory))
    cases = {(s, r["case"]["id"]): r for s, r in raw}
    expected = {(s, r["case"]["id"]): r["case"] for s, r in records() if r["version"] == "v1"
                and (directory == DEST or (directory == JAVA and java_group(r["case"]))
                     or (directory == CODING and r["case"].get("mode") == "CODING"))}
    assert len(raw) == len(cases) == len(expected) == {DEST: 640, JAVA: 30, CODING: 40}[directory]
    assert {k: r["case"] for k, r in cases.items()} == expected
    successful = [u for _, r in raw for u in r["usage"] if u["status"] == 200]
    assert all(u["model"] == MODELS["deepseek"] for u in successful)
    cost = {"generation": sum(u["cost"] or 0 for u in successful)}
    for name in ("deepseek", "deepfit"):
        batches = read(directory / f"review_{name}.jsonl")
        fit = name == "deepfit"
        for b in batches:
            assert b["model"] == MODELS[name]
            validate(b["ratings"], len(b["ratings"]), fit)
        keys = [a["key"] for b in batches for a in b["ratings"]]
        assert len(keys) == len(set(keys))
        assert set(keys) == {uid(visible(r, fit)) for _, r in raw if r["questions"]}
        cost[name] = sum(c or 0 for b in batches for c in b["costs"])
    rows = load(directory=directory, deepseek_only=True)
    for row in rows:
        r = cases[row["suite"], row["id"]]
        assert row["complete"] and len(r["questions"]) <= 1
        assert row["emitted"] or row["stage"] in ("blueprint", "q1")
        if row["emitted"]:
            q = r["questions"][0]
            assert (q["depth"], q["difficulty"]) == (row["bpL"], row["bpD"])
            assert r["operations"].get("alignment.observe", 0) and r["operations"].get("alignment", 0)
        row.update(version="pr12", batch=directory.name, rejection_count=len(r["warnings"]),
                   unavailable=r["events"].get("coding_spec.unavailable", 0),
                   last_rejection=next(iter(r["warnings"][-1:]), ""),
                   attempts=r["operations"].get("question", 0), plans=r["operations"].get("question.material", 0),
                   observations=r["operations"].get("alignment.observe", 0))
    return rows, cost, cases


def historical():
    # JSON stored by the prior report contains typed rows, unlike a spreadsheet export.
    text = (PREVIOUS / "report.html").read_text(encoding="utf8")
    rows = json.loads(text.split('id="data">', 1)[1].split('</script>', 1)[0])
    baseline = json.loads((PREVIOUS / "metrics.json").read_text(encoding="utf8"))
    for suite in SUITES:
        for v in VERSIONS[:-1]:
            current = aggregate([r for r in rows if r["version"] == v and r["suite"] == suite])
            for key in ("okL", "okD", "both", "matches", "issued", "cost"):
                assert current[key] == baseline[suite][v][key]
    return rows


def summarize_run(rows):
    metrics = {}
    for suite in SUITES:
        section = [r for r in rows if r["suite"] == suite]
        versions = {v: [r for r in section if r["version"] == v] for v in VERSIONS}
        result = metrics[suite] = {v: aggregate(group) for v, group in versions.items()}
        result["paired"] = paired(section, "pr89", "pr12")
        if suite == "matrix":
            common = set.intersection(*[{r["id"] for r in versions[v] if r["emitted"]} for v in VERSIONS[-2:]])
            result["common_adjacent"] = {v: adjacent([r for r in versions[v] if r["id"] in common])
                                         for v in VERSIONS[-2:]}
        group = versions["pr12"]
        result["events"] = {k: sum(r[k] for r in group)
                            for k in ("attempts", "plans", "observations", "rejection_count", "unavailable")}
        print(suite, {k: result["pr12"][k] for k in ("issued", "okL", "okD", "both", "matches")})
    return metrics


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


def blind_packet(cases):
    """One opening per available role/skill stratum plus all live-JD openings, selected without scores."""
    sys.path.insert(0, str(HERE.parents[1]))
    from adaptive_questioning.optimization.benchmark_calibration import blind
    rng = random.Random(1214)
    strata, sample = defaultdict(list), []
    for (suite, _), r in sorted(cases.items()):
        if not r["questions"]:
            continue
        if suite == "endtoend":
            sample.append(r)
        else:
            c = r["case"]
            strata[c["role"], c["skill"]].append(r)
    sample.extend(rng.choice(group) for group in strata.values())
    tasks, key = blind(sample, 18)
    live_ids = {r["case"]["id"] for (s, _), r in cases.items() if s == "endtoend"}
    for k in key:
        if k["case"] in live_ids:
            k["group"] = None
    save(DEST / "rating_template.json", [
        dict(id=t["id"], depth=None, difficulty=None, grounded=None, aligned=None) for t in tasks])
    references = {r["case"]["id"]: visible(r, True) for r in sample}
    save(DEST / "human_tasks.json", tasks)
    save(DEST / "human_key.json", key)
    save(DEST / "human_anchors.json", [dict(id=k["id"], jd=references[k["case"]]["jd"],
                                           anchor=references[k["case"]]["anchor"]) for k in key])
    return {"sample": len(sample), "strata": len(strata)}


def dialogue_summary(path, expected):
    rows = read(DEST / path)
    assert len(rows) == len({r["case"]["id"] for r in rows}) == expected
    paths = [p for r in rows for p in r["paths"]]
    for r in rows:
        if r["paths"]:
            assert [p["condition"] for p in r["paths"]] == ["model", "unable"]
            first = [p["turns"][0]["question"] for p in r["paths"] if p["turns"]]
            if len(first) == 2:
                assert first[0] == first[1]
    turns = [step["question"] for p in paths for step in p["turns"]]
    for q in turns:
        if q["action"] in ("SIMPLIFY", "INCREASE_COMPLEXITY"):
            assert q["depth"] == q["target_depth"]
            assert q["difficulty"] == q["target_difficulty"] + (-1 if q["action"] == "SIMPLIFY" else 1)
    return dict(cases=len(rows), opened=sum(bool(r["paths"]) for r in rows), branches=len(paths),
                finished=sum(p["finished"] for p in paths), questions=len(turns),
                actions=Counter(q["action"] for q in turns),
                failures=Counter(p["error"] for p in paths if "error" in p),
                outcomes=Counter(p["condition"] + "/" + p["turns"][-1]["assessments"][0]
                                 for p in paths if p["finished"]))


def export(rows, metrics):
    save(DEST / "metrics.json", metrics)
    with (DEST / "questions.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        out = csv.DictWriter(fh, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        out.writeheader()
        for r in rows:
            out.writerow({k: "'" + x if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@")) else x
                          for k, x in r.items()})
    blob = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "compare_pr12.template.html").read_text(encoding="utf8")
    (DEST / "report.html").write_text(template.replace("__RECORDS__", blob), encoding="utf8")


if __name__ == "__main__":
    first, first_cost, cases = collect(DEST)
    rerun, rerun_cost, replacements = collect(JAVA)
    coding, coding_cost, coding_raw = collect(CODING)
    assert replacements.keys().isdisjoint(coding_raw.keys())
    replacements.update(coding_raw)
    rows = historical() + [r for r in first if (r["suite"], r["id"]) not in replacements] + rerun + coding
    assert len(rows) == len({(r["suite"], r["version"], r["id"]) for r in rows}) == 2560
    for suite in SUITES:
        for version in VERSIONS:
            subset = {(r["id"], r["jd"], r["role"], r["L"], r["D"], r["channel"]) for r in rows
                      if r["suite"] == suite and r["version"] == version}
            if version == "legacy":
                ids = subset
            assert ids == subset
    metrics = summarize_run(rows)
    metrics["first"] = {s: aggregate([r for r in first if r["suite"] == s]) for s in SUITES}
    metrics["api_costs"] = {"first": first_cost, "java": rerun_cost, "coding": coding_cost}
    metrics["coding_repair"] = {
        "calls": sum(r["operations"].get("question.reference", 0) for r in coding_raw.values()),
        "emitted_after_repair_call": sum(bool(r["questions"]) for r in coding_raw.values()
                                         if r["operations"].get("question.reference", 0)),
    }
    metrics["expert_packet"] = blind_packet(cases | replacements)
    metrics["dialogues"] = {filename: dialogue_summary(filename, n) for filename, n in [
        ("dialogues.jsonl", 15), ("dialogue_retry.jsonl", 3), ("dialogue_repeat.jsonl", 11)]}
    export(rows, metrics)

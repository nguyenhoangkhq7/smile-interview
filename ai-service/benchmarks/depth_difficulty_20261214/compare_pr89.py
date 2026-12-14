"""Compare PR 8/9 against the saved PR 0-7 and legacy runs, using only DeepSeek grades."""
import csv
import json
from collections import Counter
from grade import HERE, MODELS, read, records, uid, visible, validate
from summarize import SUITES, adjacent, load, paired, summarize

RUN = HERE / "pr89"
REFINED = RUN / "refinement"
RETRY = RUN / "model_retry"
JAVA_MISMATCH = {"collections-1-3", "collections-1-4", "collections-2-1", "collections-2-2", "collections-2-4"}
VERSIONS = ("legacy", "v1", "pr89")


def audit(source, saved, directory, retry_keys=frozenset()):
    refine = directory == REFINED
    baseline = {(s, r["case"]["id"]): r["case"] for s, r in saved if r["version"] == "v1"
                and (not refine or s == "endtoend" or r["case"]["difficulty"] >= 4)}
    if directory == RETRY:
        baseline = {k: v for k, v in baseline.items() if k in retry_keys}
    assert len(source) == len(baseline) == (len(retry_keys) if directory == RETRY else 280 if refine else 640)
    assert directory == RETRY or Counter(s for s, _ in source) == {"matrix": 240 if refine else 600, "endtoend": 40}
    assert {(s, r["case"]["id"]): r["case"] for s, r in source} == baseline
    assert all(r["version"] == "v1" and len(r["questions"]) <= 1 for _, r in source)
    for s, r in source + saved:
        if directory == RUN and (s, r["case"]["id"]) in retry_keys:
            continue
        assert all(u["model"] == MODELS["deepseek"] for u in r["usage"] if u["status"] == 200)
    for suite, r in source:
        if not r["questions"]:
            assert r["generation_error"]["stage"] in ("blueprint", "q1")
            continue
        question = r["questions"][0]
        bp = r["case"] if suite == "matrix" else r["blueprint"]["objectives"][0]
        for axis in ("depth", "difficulty"):
            assert question[axis] == bp[axis if suite == "matrix" else "target_" + axis]
    costs = {}
    for name in ("deepseek", "deepfit"):
        batches = read(directory / f"review_{name}.jsonl")
        fit = name == "deepfit"
        for batch in batches:
            assert batch["model"] == MODELS[name]
            validate(batch["ratings"], len(batch["ratings"]), fit)
        keys = [a["key"] for b in batches for a in b["ratings"]]
        assert set(keys) == {uid(visible(r, fit)) for _, r in source if r["questions"]}
        assert len(keys) == len(set(keys))
        costs[name] = sum(c or 0 for b in batches for c in b["costs"])
    costs["generation"] = sum(u["cost"] or 0 for _, r in source for u in r["usage"])
    return costs


def aggregate(rows):
    summary = summarize(rows)
    for key in ("role", "skill", "L", "mode", "channel"):
        summary[key] = {k: summarize([r for r in rows if r[key] == k]) for k in sorted({r[key] for r in rows})}
    if rows[0]["suite"] == "matrix":
        summary["adjacent"] = adjacent(rows)
        summary["noncoding"] = summarize([r for r in rows if r["mode"] != "CODING"])
        summary["cells"] = {f"L{l}D{d}": summarize([r for r in rows if (r["L"], r["D"]) == (l, d)])
                            for l in range(1, 5) for d in range(1, 6)}
    else:
        built = [r for r in rows if r["bpL"] is not None]
        summary["bp"] = len(built)
        summary["bpL"] = sum(r["bpL"] == r["L"] for r in built)
        summary["bpD"] = sum(r["bpD"] == r["D"] for r in built) if any(r["bpD"] for r in built) else None
    return summary


def report(rows, costs, initial):
    metrics = {"api_costs": costs}
    for suite in SUITES:
        section = [r for r in rows if r["suite"] == suite]
        summary = metrics[suite] = {}
        summary["first_pass"] = aggregate([r for r in initial if r["suite"] == suite])
        for version in VERSIONS:
            summary[version] = aggregate([r for r in section if r["version"] == version])
            print(suite, version, {k: summary[version][k] for k in ("issued", "okL", "okD", "both", "matches")})
        summary["paired"] = paired(section, "v1", "pr89")
        summary["paired_legacy"] = paired(section, "legacy", "pr89")
        if suite == "matrix":
            common = Counter(r["id"] for r in section if r["version"] != "legacy" and r["emitted"])
            summary["common_adjacent"] = {
                v: adjacent([r for r in section if r["version"] == v and common[r["id"]] == 2])
                for v in ("v1", "pr89")}
    (RUN / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf8")
    with (RUN / "questions.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
                             for k, v in row.items()})
    data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "compare_pr89.template.html").read_text(encoding="utf8")
    (RUN / "report.html").write_text(template.replace("__RECORDS__", data), encoding="utf8")


def reviewed(directory, source):
    raw = {(s, r["case"]["id"]): r for s, r in source}
    rows = load(directory=directory, deepseek_only=True)
    for row in rows:
        r = raw[row["suite"], row["id"]]
        if directory == REFINED and row["suite"] == "endtoend" and row["id"] in JAVA_MISMATCH:
            assert "ConcurrentModificationException" in row["question"]
            row["runtime_warning"] = 1
        row.update(version="pr89", batch=directory.name,
                   skipped_probes=r["events"].get("blueprint.probe_skipped", 0),
                   rejection_count=len(r["warnings"]), last_rejection=next(iter(r["warnings"][-1:]), ""))
    assert all(r["complete"] for r in rows)
    return rows


if __name__ == "__main__":
    saved, source, second = list(records()), list(records(RUN)), list(records(REFINED))
    retry_keys = {(s, r["case"]["id"]) for s, r in source
                  if any(u["model"] != MODELS["deepseek"] for u in r["usage"] if u["status"] == 200)}
    retries = list(records(RETRY))
    costs = {"first": audit(source, saved, RUN, retry_keys), "refinement": audit(second, saved, REFINED),
             "retry": audit(retries, saved, RETRY, retry_keys)}
    first = [r for r in reviewed(RUN, source) if (r["suite"], r["id"]) not in retry_keys]
    first.extend(reviewed(RETRY, retries))
    # D1-D3 never reference D4-D5 exemplars. Replace the entire changed stratum and every live JD.
    rows = load(deepseek_only=True)
    rows.extend(r for r in first if r["suite"] == "matrix" and r["D"] <= 3)
    rows.extend(reviewed(REFINED, second))
    assert len(rows) == len({(r["suite"], r["version"], r["id"]) for r in rows}) == 1920
    assert all(r["complete"] for r in rows)
    report(rows, costs, first)

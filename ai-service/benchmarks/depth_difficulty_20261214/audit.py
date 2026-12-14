"""Offline integrity checks, cross-check scores against the project's scorer and build a human review sample."""
import csv
import json
import random
import sys
from collections import Counter, defaultdict

from grade import HERE, MODELS, read, records
from summarize import load, pct
sys.path.insert(0,str(HERE.parents[1]))
from adaptive_questioning.optimization.benchmark_calibration import blind, score


def main():
    source=list(records())
    assert Counter((s,r["version"]) for s,r in source)=={
        (s,v):n for s,n in [("matrix",600),("endtoend",40)] for v in ["legacy","v1"]}
    usage=[u for _,r in source for u in r["usage"]]
    assert all(u["status"]==200 and u["model"]==MODELS["deepseek"] for u in usage)
    print("DeepSeek calls:",len(usage))
    for name,model in MODELS.items():
        batches=read(HERE/f"review_{name}.jsonl")
        assert all(b["model"]==model for b in batches if b["ratings"])
        keys=[a["key"] for b in batches for a in b["ratings"]]
        assert len(keys)==len(set(keys))==1128
    rows=load()
    assert sum(r["runtime_warning"] for r in rows)==7
    with (HERE/"questions.csv").open(encoding="utf-8-sig",newline="") as f:
        assert len(list(csv.DictReader(f)))==1280
    results=json.loads((HERE/"metrics.json").read_text(encoding="utf8"))
    raw=[r for suite,r in source if suite=="matrix"]
    _,key=blind(raw,42)
    for primary in ["deepseek","consensus"]:
        by={(r["id"],r["version"]):r for r in load(primary) if r["suite"]=="matrix"}
        ratings=[]
        for k in key:
            if k["id"]:
                r=by[k["case"],k["version"]]
                ratings.append(dict(id=k["id"],depth=r["actualL"],difficulty=r["actualD"],
                                    grounded=r["grounded"],aligned=r["aligned"]))
        summary=score(key,ratings)
        for v,data in summary.items():
            m=(results if primary=="deepseek" else results["independent"])["matrix"][v]
            assert data["issued"]==m["issued"] and data["adjacent_pairs"]==m["adjacent"]["n"]
            assert pct(data["correctly_ordered"],1)==m["adjacent"]["rate"]
            for key1,key2 in [("depth_fit","okL"),("difficulty_fit","okD"),("grounded","grounded"),("aligned","aligned")]:
                assert pct(data[key1],1)==m[key2]
    print("PASS all 1280 cases, 6 review files, both scoring methods")
    # One paired case per skill and role. Select without using the review scores.
    paired=defaultdict(list)
    for r in raw:
        if r["questions"]:
            paired[r["case"]["id"]].append(r)
    strata=defaultdict(list)
    for pair in paired.values():
        if len(pair)==2:
            case=pair[0]["case"]
            strata[case["role"],case["skill"]].append(pair)
    assert len(strata)==50
    rng=random.Random(1214)
    sample=[r for k in sorted(strata) for r in rng.choice(sorted(strata[k],key=lambda p:p[0]["case"]["id"]))]
    tasks,key=blind(sample,42)
    assert len(tasks)==100
    material=[dict(id=k["id"],jd=by[k["case"],k["version"]]["jd"],anchor=by[k["case"],k["version"]]["anchor"]) for k in key]
    for name,values in [("tasks",tasks),("key",key),("anchors",material)]:
        (HERE/f"human_{name}.json").write_text(json.dumps(values,ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    main()

"""Join blinded ratings only after grading. Generate traceable tables and paired estimates."""
from collections import Counter, defaultdict
import csv
import json
from math import ceil
import random
from statistics import mean,median
from grade import HERE, records, read, uid, visible, MODELS
from run_matrix import ROLES

VERSIONS=["legacy","v1"]
SUITES=["matrix","endtoend"]


def load(primary="deepseek", *, directory=HERE, deepseek_only=False):
    ratings={name:{a["key"]:a for batch in read(directory/f"review_{name}.jsonl") for a in batch["ratings"]}
             for name in MODELS}
    out=[]
    for suite,row in records(directory):
        c=row["case"]
        l,d=c["depth"],c["difficulty"]
        q=next(iter(row["questions"]),{})
        bp=row.get("blueprint",{}).get("objectives",[{}])[0]
        v=row["version"]
        failed=row.get("generation_error",{})
        record=dict(suite=suite, version=v, id=c["id"], group=c["comparison_group"], role=c["role"],
                    skill=c["skill"], channel=c["channel"], mode=q.get("mode",c.get("mode","")),
                    jd=c["task"], L=l,D=d, bpL=bp.get("target_depth",q.get("depth")),
                    bpD=bp.get("target_difficulty",q.get("difficulty")), emitted=int(bool(q)),
                    stage=failed.get("stage",""),error=failed.get("type",""),elapsed=row["elapsed"],
                    calls=len(row["usage"]), cost=sum(u["cost"] or 0 for u in row["usage"]),
                    editor=int(row["events"].get("question.editor_started",0)>0),
                    question=q.get("text",""), code=json.dumps(q.get("coding_spec"),ensure_ascii=False) if q.get("coding_spec") else "")
        record["complete"]=int(not q)
        record["usable"]=0
        record["runtime_warning"]=int(directory==HERE and suite=="endtoend" and c["id"] in (
            {"collections-2-5"} if v=="v1" else
            {"collections-"+i for i in ("1-2","1-4","2-1","2-4","1-3","3-2")}))
        if q:
            key=uid(visible(row))
            own=ratings["deepseek"].get(key)
            check=visible(row,True)
            record["anchor"]=check["anchor"]
            if own:
                record.update({"deepseek"+k:own.get(k,"") for k in ("L","D","why")})
            fit_names=("deepfit",) if deepseek_only else ("deepfit","fit")
            fits={name:ratings[name].get(uid(check)) for name in fit_names}
            for name,item in fits.items():
                if item:
                    record.update({name+"_"+k:item.get(k,"") for k in ("grounded","aligned","answerable","why")})
            fit=fits["deepfit" if primary=="deepseek" else "fit"]
            if fit:
                record.update({k:fit[k] for k in ("grounded","aligned","answerable")},fit_reason=fit.get("why",""))
            record["hash"]=key
            votes=[]
            for name in ("" if deepseek_only else "abc"):
                rating=ratings[name].get(key)
                if rating:
                    votes.append(rating)
                    record.update({name+k:rating.get(k,"") for k in ("L","D","why")})
            if (deepseek_only or len(votes)==3) and own:
                for axis,target in [("L",l),("D",d)]:
                    xs=[vote[axis] for vote in votes]
                    if xs:
                        record["consensus"+axis]=median(xs)
                        record["agree"+axis]=int(len(set(xs))==1)
                        record["range"+axis]=max(xs)-min(xs)
                    record["actual"+axis]=record[primary+axis]
                    record["ok"+axis]=int(record["actual"+axis]==target)
                record["both"]=record["okL"]*record["okD"]
                record["usable"]=record["both"]
                record["complete"]=int(all(fits.values()))
        out.append(record)
    return sorted(out,key=lambda r:(r["suite"],r["id"],r["version"]))


def pct(n,d):
    return round(100*n/d,2) if d else None


def summarize(rows):
    issued=[r for r in rows if r["emitted"]]
    reviewed=[r for r in issued if r["complete"]]
    n=len(reviewed)
    metrics=dict(total=len(rows),issued=len(issued),graded=n, emission=pct(len(issued),len(rows)),
                 unique=len({r["hash"] for r in issued}),bp_failed=sum(r["stage"]=="blueprint" for r in rows),
                 q_failed=sum(r["stage"]=="q1" for r in rows))
    for k in ("okL","okD","both","grounded","aligned","answerable","agreeL","agreeD"):
        if not reviewed or k in reviewed[0]:
            metrics[k]=pct(sum(r[k] for r in reviewed),n)
    metrics["matches"]=sum(r["both"] for r in reviewed)
    metrics["yield"]=pct(metrics["matches"],len(rows))
    metrics["easy"]=sum(r["actualD"]<r["D"] for r in reviewed)
    metrics["hard"]=sum(r["actualD"]>r["D"] for r in reviewed)
    metrics["medianD"]=median(r["actualD"] for r in reviewed) if n else None
    metrics["meanD"]=round(mean(r["actualD"] for r in reviewed),2) if n else None
    metrics["D_counts"]=[sum(r["actualD"]==i for r in reviewed) for i in range(1,6)]
    metrics["L_counts"]=[sum(r["actualL"]==i for r in reviewed) for i in range(1,5)]
    metrics["issued_s"]=round(median(r["elapsed"] for r in issued),2) if issued else None
    metrics["p95_s"]=round(sorted(r["elapsed"] for r in issued)[ceil(.95*len(issued))-1],2) if issued else None
    metrics["cost"]=round(sum(r["cost"] for r in rows),6)
    metrics["cost_per_issued"]=round(metrics["cost"]/len(issued),6) if issued else None
    metrics["calls"]=sum(r["calls"] for r in rows)
    metrics["editor"]=sum(r["editor"] for r in rows)
    metrics["over_two_calls"]=sum(r["calls"]>2 for r in rows)
    metrics["graders"]={name:{axis:pct(sum(r[name+axis]==r[axis] for r in reviewed),n)
                                for axis in ["L","D"]} for name in "abc" if reviewed and name+"L" in reviewed[0]}
    return metrics


def adjacent(rows):
    by={ (r["group"],r["mode"],r["L"],r["D"]):r for r in rows if r["emitted"] and r["complete"]}
    delta=[by[g,m,l,d+1]["actualD"]-r["actualD"] for (g,m,l,d),r in by.items() if (g,m,l,d+1) in by]
    return dict(n=len(delta),right=sum(x>0 for x in delta),tied=delta.count(0),reversed=sum(x<0 for x in delta),
                rate=pct(sum(x>0 for x in delta),len(delta)))


def paired(rows, before="legacy", after="v1"):
    by={(r["id"],r["version"]):r for r in rows if r["complete"]}
    pairs=[(r,by[i,after]) for (i,v),r in by.items() if v==before and (i,after) in by]
    common=[(a,b) for a,b in pairs if a["emitted"] and b["emitted"]]
    out=dict(all=len(pairs),common=len(common),old_only=sum(a["emitted"]>b["emitted"] for a,b in pairs),
             new_only=sum(a["emitted"]<b["emitted"] for a,b in pairs))
    for k in ["emitted","usable","okL","okD","both"]:
        data=pairs if k in ("emitted","usable") else common
        if not data:
            continue
        clusters=defaultdict(list)
        for a,b in data:
            clusters[a["skill"]].append(b[k]-a[k])
        points=list(clusters.values())
        rng=random.Random(42)
        replicates=[]
        for _ in range(3000):
            sample=rng.choices(points,k=len(points))
            replicates.append(100*sum(map(sum,sample))/sum(map(len,sample)))
        replicates.sort()
        out[k]=dict(old=pct(sum(a[k] for a,b in data),len(data)),new=pct(sum(b[k] for a,b in data),len(data)),
                    delta=pct(sum(b[k]-a[k] for a,b in data),len(data)),
                    ci=[round(replicates[i],2) for i in [75,2924]])
    return out


def results(rows):
    result={}
    for suite in SUITES:
        selected=[r for r in rows if r["suite"]==suite]
        result[suite]={"paired":paired(selected)}
        for v in VERSIONS:
            records_v=[r for r in selected if r["version"]==v]
            summary=summarize(records_v)
            if suite=="matrix":
                summary["adjacent"]=adjacent(records_v)
            for key in ["role","skill","channel","mode","L"]:
                summary[key]={item:summarize([r for r in records_v if r[key]==item])
                              for item in sorted({r[key] for r in records_v})}
            result[suite][v]=summary
    result["review_cost"]=round(sum(c or 0 for name in MODELS for b in read(HERE/f"review_{name}.jsonl") for c in b["costs"]),6)
    return result


def export(rows,summary):
    assert len(rows)==1280 and all(r["complete"] for r in rows)
    assert len({(r["suite"],r["version"],r["id"]) for r in rows})==len(rows)
    assert all(summary[s]["paired"]["all"]==n for s,n in zip(SUITES,[600,40]))
    (HERE/"metrics.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")
    template=(HERE/"report.template.html").read_text(encoding="utf8")
    data=json.dumps(rows,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    (HERE/"report.html").write_text(template.replace("__RECORDS__",data),encoding="utf8")
    with (HERE/"questions.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        for r in rows:
            writer.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v)
                             for k,v in r.items()})


if __name__=="__main__":
    rows=load()
    summary=results(rows)
    summary["independent"]=results(load("consensus"))
    for suite in SUITES:
        for v in VERSIONS:
            stats=summary[suite][v]
            print(suite,v,{k:stats[k] for k in ["total","issued","graded","okL","okD","both","cost"]})
    export(rows,summary)

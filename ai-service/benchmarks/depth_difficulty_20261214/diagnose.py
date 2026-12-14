"""Independent diagnostic repeats of selected failed blueprint cells. Never replace the measured runs."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from unittest.mock import patch

from run_matrix import AI, HERE, load_dotenv, endtoend, live_cases

sys.path.insert(0,str(AI))
load_dotenv(AI/".env")

from adaptive_questioning.evidence import rubric_calibration as rc
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR

attempts=ContextVar("attempts")
draft=rc._draft

def record(*args):
    try:
        result, corrections=draft(*args)
    except ValueError as e:
        attempts.get().append({"invalid":str(e)[:650]})
        raise
    attempts.get().append(corrections)
    return result,corrections


def diagnose(case):
    history=[]
    token=attempts.set(history)
    row={"id":case["id"],"attempts":history}
    try:
        endtoend(engine,case,True,{})
        row["result"]="OK"
    except Exception as e:
        row["result"]=type(e).__name__
    finally:
        attempts.reset(token)
    return row


if __name__=="__main__":
    engine=EvidenceWorkflow(DSPyAssessmentProvider(compiled_dir=str(DEFAULT_COMPILED_DIR)))
    cases=[c for c in live_cases() if c["id"] in {"limited-1-1","limited-1-5","collections-1-1","state-1-1"}]
    with patch.object(rc,"_draft",record), ThreadPoolExecutor(3) as pool:
        results=list(pool.map(diagnose,cases))
    (HERE/"diagnosis.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf8")

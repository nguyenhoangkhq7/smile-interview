# AI Inference Service

FastAPI service for analyzing a candidate CV against a job description. The supported product endpoint is `POST /api/v1/pipeline/analyze`.

## Request flow

The analyze pipeline parses both documents, extracts explicit and implicit skills, encodes skills with the configured Sentence Transformer, reasons over candidate skill pairs, builds a paper-aligned graph, and runs GNN inference when a verified checkpoint is available. The response follows the `standardized-output-v1` contract.

Known documents may reuse extraction records from `data/cache`. On a cache miss, skill extraction and reasoning require an OpenRouter API key. The embedding model is downloaded from Hugging Face when it is not cached locally.

## Project layout

```text
app/
├── api/v1/endpoints/pipeline.py   # Analyze and health endpoints
├── core/                          # Settings and model loading
├── schemas/                       # API and pipeline data contracts
└── services/                      # Parsing, extraction, embeddings, reasoning, graph, and inference
research/
├── data/canonical_skill_normalizer.py
├── paper_aligned_gnn/             # Graph builder and inference architecture used by analyze
└── skill_importance/              # JD skill importance used by analyze
data/
├── cache/                         # Reusable CV/JD extraction records
└── checkpoints/paper_aligned_gnn/ # Active PaperAligned GNN checkpoint
tests/                             # Analyze pipeline and direct component tests
docs/unified_pipeline_api.md       # Request and response contract
```

## Run locally

Use Python 3.10 or newer. In PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

To install the test tools as well, use `pip install -r requirements-dev.txt`.

Set `OPENROUTER_API_KEY` in `ai-service/.env` if requests may need live LLM extraction or reasoning. `DEVICE` accepts `auto`, `cpu`, or `cuda`. The pinned embedding model and revision are configured by `STAGE3_MODEL_NAME` and `STAGE3_MODEL_REVISION`.

From the parent `ai-service` directory, start the standalone research API:

```powershell
python -m uvicorn matching_cv.app.main:app --reload --host 127.0.0.1 --port 8000
```

OpenAPI docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs); liveness is available at `GET /health`.

The Smile Interview app calls `matching_cv.app.container.match_documents(cv_text, jd_text)` in process. That entry point builds the shared `Module1Output` for skill gap analysis. The standalone research API continues to expose `standardized-output-v1`.

## Analyze a CV and job description

Upload one PDF or TXT file for each side:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/pipeline/analyze" \
  -F "cv_file=@candidate.pdf" \
  -F "jd_file=@job-description.pdf" \
  -F "graph_mode=similarity_enriched" \
  -F "top_k=5"
```

`graph_mode` accepts `verified_equivalence`, `similarity_enriched`, `llm_enriched`, `evidence_only`, `paper_cosine_08`, or `canonical_only`. The API returns cleaned document text, skill-gap input, proficiency input, status, and `match_score`. The score is `null` when a verified trained GNN checkpoint cannot produce it; the service does not substitute a heuristic score.

See [the analyze API contract](docs/unified_pipeline_api.md) for the response fields and supported parameters.

## Reproducing the v3 research check

The asymmetry and proficiency regression uses its own v3 checkpoint. Production inference uses v5. If the v3 file is missing, run these PowerShell commands from `ai-service` with the matching dependencies and the pinned SBERT revision available. This trains a new research checkpoint from the 100 synthetic pairs. The original v3 weights and exact training configuration are unavailable. The dependency graph can differ from the archived manifest.

```powershell
$data = 'matching_cv/dataset/synthetic_cv_jd_dataset_v2/synthetic_cv_jd_dataset_v2'
$graphs = 'matching_cv/data/processed/paper_aligned_gnn_v3_rebuilt'
$checkpoint = 'matching_cv/data/checkpoints/paper_aligned_gnn/paper_aligned_hybrid_gnn_v3_asym_prof.pt'
if (Test-Path -LiteralPath $checkpoint) { throw 'Keep the existing v3 checkpoint.' }
python -m matching_cv.research.paper_aligned_gnn.prepare_dataset `
    --raw-dir "$data/raw" --processed-file "$data/processed/accepted_pairs.jsonl" `
    --output-dir $graphs --edge-weight-mode paper_proficiency --dependency-scope jd_bidirectional
if ($LASTEXITCODE -ne 0) { throw 'Graph preparation failed.' }
python -m matching_cv.research.paper_aligned_gnn.train_gnn `
    --processed-dir $graphs --checkpoint-out $checkpoint --report-out "$graphs/evaluation.json" `
    --seed 42 --epochs 65 --patience 35 --enable-skill-dependencies `
    --dep-mode asymmetric_sbert_diffusion --use-resume-edge-weights --use-value-weight-modulation `
    --asym-loss-weight 0.15 --depth-loss-weight 0.15
if ($LASTEXITCODE -ne 0) { throw 'Training failed.' }
python -m pytest -q matching_cv/tests/test_asymmetric_and_proficiency_v3.py
```

Inspect the held-out ranking metrics in `evaluation.json` separately from the two ordering checks. Checkpoints are local artifacts ignored by Git.

## Running the five opt-in integrations

These cases use synthetic inputs and can incur provider charges. Export `OPENROUTER_API_KEY` in the test process. Run the tests from `ai-service` with a configured model.

* `python -m pytest -q matching_cv/tests/test_pipeline_integration.py::test_integration_live_openrouter_mode_c` exercises the LLM-enriched graph.
* For task scoring, start `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` in a separate terminal. Both processes must use the same local `AI_RUNTIME_KEY_FILE` containing a 32-byte key. Set `RUN_MODULE1_LIVE=1` and run `python -m pytest -q matching_cv/tests/test_task_similarity.py::test_real_api_ranks_joint_evidence_only_when_required`.
* Set `RUN_INTERVIEW_DIALOGUE_EVAL=1` and run `python -m pytest -q tests_adaptive_questioning/test_interview_dialogue_quality.py` for three live conversations and three offline replays.

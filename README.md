# LSK Ops AI

A working sample for the **Engineer to Forward Deployed Engineer (FDE)** capstone. It shows
how an FDE turns the problems of a sugar producer and refiner, LSK Group, into governed,
deployed AI services, from a weighbridge rules engine to a RAG + agent assistant, running on
Google Cloud Run.

> All data is synthetic (`scripts/generate_demo_data.py`, seed 7). No real people, companies or
> records. Stakeholders are referred to by job title only.

## What is inside

| Service | Pattern | Job title it serves | Key endpoints |
| --- | --- | --- | --- |
| **1. Validator** | Rule engine -> SQL -> API | Chief Scales Clerk | `POST /tickets/validate`, `GET /tickets/exceptions/summary` |
| **2. Forecast** | ML -> SQL + documents -> API + monitoring | Freight Sourcing Analyst, Sales & Planning Coordinator | `POST /bids/score`, `GET /forecast/tonnage`, `GET /anomalies/tickets` |
| **3. Assistant** | RAG -> agents -> UI | Ops Coordinator, Supply Chain CoE, Financial Accounting Coordinator, Service Desk L1 | `POST /ask`, `POST /triage`, `POST /agent`, `POST /reconcile/draft` |
| **Capstone: Governance** | New problem, end to end | Director Infra & Collaboration, CoE PM, CTO | `GET /workloads/summary`, `GET /workloads/{id}/owner-email` |
| **UI** | Streamlit (+ Gradio playground) | All, plus IT Relations adoption view | 7 tabs |

```
lsk-ops-ai/
├── src/lsk_ops/
│   ├── config.py, security.py, db.py, common.py, logging_setup.py   # shared plumbing
│   ├── validator/   rules.py (R001-R007), repository.py (ELT), app.py
│   ├── forecast/    train.py (GridSearchCV, IsolationForest, MLflow), app.py
│   ├── assistant/   retriever.py (BM25 + vector + re-rank), rag.py, prompts.py, llm.py,
│   │                guardrails.py, triage.py, reconcile.py, agent.py, app.py
│   └── governance/  scoring.py (value/risk, MECE decision), app.py
├── ui/              streamlit_app.py, gradio_triage.py
├── data/demo/       synthetic CSV/JSON (tickets, freight, invoices, IT tickets, workloads)
├── data/docs/       6 demo SOPs and policies used by RAG
├── scripts/         generate_demo_data.py, eval_rag.py
├── tests/           pytest: rules + API contract tests for every service
├── deploy/gcp/      deploy.sh, cloudbuild.yaml, smoke_test.sh, teardown.sh, README.md
├── docs/            CAPSTONE.md (module + tool map), FRAMEWORKS.md, DEMO_SCRIPT.md
├── Dockerfile, docker-compose.yml, .github/workflows/ci.yml
```

## Run locally (5 minutes)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-ui.txt
export PYTHONPATH=src
python -m lsk_ops.forecast.train              # trains models into ./models
uvicorn lsk_ops.validator.app:app  --port 8001 &
uvicorn lsk_ops.forecast.app:app   --port 8002 &
uvicorn lsk_ops.assistant.app:app  --port 8003 &
uvicorn lsk_ops.governance.app:app --port 8004 &
streamlit run ui/streamlit_app.py             # http://localhost:8501
```

Or with Docker: `docker compose up --build`, then open http://localhost:8501.

Swagger docs: http://localhost:8001/docs (and 8002-8004). Default local API key: `dev-api-key`.

```bash
curl -H "X-API-Key: dev-api-key" -H 'Content-Type: application/json' \
  -d '{"question":"Which carrier bids should we negotiate?"}' localhost:8003/agent
```

## Quality gates

```bash
ruff check . && black --check .     # lint + format
python -m pytest                    # 18 tests: rules, auth, every API
PYTHONPATH=src python scripts/eval_rag.py   # retrieval hit rate, answer recall, refusals, triage accuracy
```

## Deploy to Google Cloud

```bash
export PROJECT_ID=your-project REGION=us-central1 ENV_NAME=dev
./deploy/gcp/deploy.sh all          # enable APIs, registry, secrets, build, deploy 5 services
./deploy/gcp/smoke_test.sh
```

Full step-by-step guide, Dev/Prod, Vertex AI, Cloud SQL, CI/CD and monitoring:
[deploy/gcp/README.md](deploy/gcp/README.md).

## Optional switches

| Variable | Values | Effect |
| --- | --- | --- |
| `LLM_PROVIDER` | `none` (default), `vertex` | Gemini on Vertex AI for answers, reflection and the ReAct planner |
| `VECTOR_BACKEND` | `numpy` (default), `faiss`, `chroma` | Vector index used by RAG |
| `TRIAGE_BACKEND` | (default TF-IDF), `hf` | HuggingFace zero-shot ticket classifier |
| `DATABASE_URL` | SQLite (default), Postgres URL | Cloud SQL in production |

Install extras with `pip install -r requirements-optional.txt`.

## Design choices worth defending in the demo

- **Service 1 is rules, not ML or an agent.** The limits are written policy, have to be
  explainable to a grower, and must be deterministic.
- **The assistant refuses** when retrieval is weak instead of guessing, and every answer cites
  its source document.
- **Agents never write on their own.** Reconciliation drafts need a `finance` role to approve,
  and governance emails are drafts for review.
- **It runs with no LLM at all**, so CI, demos and cost stay predictable. The LLM is an upgrade,
  not a dependency.

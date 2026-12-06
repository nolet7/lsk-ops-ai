# Capstone map: 13 modules -> code in this repo

| Module | Where it lives in the repo |
| --- | --- |
| 1. FDE Mindset & Problem Structuring | `governance/scoring.py` MECE decision rule; use-case -> job-title table in README; "rules not agents" rationale in `validator/rules.py` |
| 2. Production-Ready Python | `src/` package layout, type hints throughout, `logging_setup.py` JSON logs, `common.DomainError`, `pyproject.toml` (ruff, black, pytest), `tests/` |
| 3. Backend & API Design | FastAPI apps per service, Pydantic schemas (`validator/schemas.py`), `security.py` (API key + JWT + roles), Swagger at `/docs`, 4 microservices |
| 4. Data Engineering | `validator/repository.py` ELT (raw load -> rule transform -> results table), `db.py` SQLAlchemy (SQLite / Cloud SQL), JSON bid documents (MongoDB/Firestore in prod), vector index |
| 5. ML Foundations & Lifecycle | `forecast/train.py`: supervised GBR with GridSearchCV + KFold, time-ordered split vs naive baseline, unsupervised IsolationForest, data hashes for reproducibility, MLflow logging, `model_card.json` |
| 6. Deep Learning & NLP | `assistant/triage.py` HuggingFace zero-shot backend (`TRIAGE_BACKEND=hf`), TF-IDF/embedding retrieval, invoice field extraction in `reconcile.py` |
| 7. Prompt Engineering & LLM Workflows | `assistant/prompts.py` (versioned system prompts, few-shot, CoT, ReAct, reflection, JSON mode), `llm.py` token + p95 latency tracking |
| 8. RAG | `assistant/retriever.py` chunk-by-heading with metadata, BM25 + vector hybrid, RRF fusion, re-ranking, numpy/FAISS/Chroma backends; `rag.py` citations + refusal; `scripts/eval_rag.py` |
| 9. Agentic Systems | `assistant/agent.py` tool registry, plan-act-observe loop (max 3 steps), session memory, retries, write-blocking; `guardrails.py`; `docs/FRAMEWORKS.md` (LangChain/LlamaIndex) |
| 10. UI & Rapid Prototyping | `ui/streamlit_app.py` (7 tabs, retries, sources shown, confidence badges), `ui/gradio_triage.py` |
| 11. Deployment, MLOps & Cloud | `Dockerfile`, `docker-compose.yml`, `deploy/gcp/*` (Cloud Run, Artifact Registry, Cloud Build, Secret Manager, IAM, Vertex AI, Cloud SQL), rate limiting, TTL cache, `.github/workflows/ci.yml` |
| 12. Client Engagement & Consulting | Business case in the capstone document; KPIs exposed by summary endpoints (exception rate, auto-match rate, credits reclaimable) |
| 13. Demo, Storytelling & Delivery | `docs/DEMO_SCRIPT.md` |

## KPIs the demo can show live

| KPI | Endpoint |
| --- | --- |
| Scale ticket exception rate, exceptions by rule | `GET validator /tickets/exceptions/summary` |
| Bids needing negotiation, delta vs fair rate | `POST forecast /bids/score` |
| Forecast error, model vs naive baseline | `GET forecast /models/card` |
| Invoices auto-matched vs exceptions | `POST assistant /reconcile/draft` |
| Ticket category, confidence, routing | `POST assistant /triage` |
| Workloads by decision, orphaned workloads, credits reclaimable | `GET governance /workloads/summary` |
| LLM calls, tokens, p95 latency | `GET assistant /llm/usage` |

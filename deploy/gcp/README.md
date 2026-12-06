# Deploying LSK Ops AI to Google Cloud (gcloud)

This deploys five Cloud Run services from one container image:

| Cloud Run service | `APP` | What it is |
| --- | --- | --- |
| `lsk-validator-<env>` | `validator` | Service 1 - cane scale ticket rules engine |
| `lsk-forecast-<env>` | `forecast` | Service 2 - freight rate, bid scoring, tonnage forecast, anomalies |
| `lsk-assistant-<env>` | `assistant` | Service 3 - RAG answers, ticket triage, agent, reconciliation |
| `lsk-governance-<env>` | `governance` | Solo capstone - migrate/retire recommendations |
| `lsk-ui-<env>` | `ui` | Streamlit client demo |

GCP services used: **Cloud Run** (serverless containers), **Artifact Registry** (image store),
**Cloud Build** (builds and CI/CD), **Secret Manager** (API key and JWT secret), **IAM**
(least-privilege runtime service account), **Vertex AI** (optional Gemini LLM), **Cloud Logging and
Monitoring** (logs, metrics, alerts), and optionally **Cloud SQL for PostgreSQL**.

## 0. Prerequisites

- A GCP project with billing enabled and Owner (or Editor + Security Admin) rights.
- The [gcloud CLI](https://cloud.google.com/sdk/docs/install) installed, plus `git` and `openssl`.

```bash
gcloud auth login
gcloud auth application-default login      # only needed to run with Vertex AI locally
export PROJECT_ID=your-project-id
export REGION=us-central1
export ENV_NAME=dev                          # dev or prod
git clone https://github.com/nolet7/lsk-ops-ai.git && cd lsk-ops-ai
```

## 1. One-time project setup

```bash
./deploy/gcp/deploy.sh setup
```

This runs, idempotently:

1. `gcloud services enable run artifactregistry cloudbuild secretmanager aiplatform logging monitoring`
2. `gcloud artifacts repositories create lsk --repository-format=docker --location=$REGION`
3. `gcloud iam service-accounts create lsk-run-$ENV_NAME` with only `aiplatform.user`,
   `logging.logWriter` and `monitoring.metricWriter`.
4. Creates `lsk-api-key-$ENV_NAME` and `lsk-jwt-secret-$ENV_NAME` in Secret Manager from
   `openssl rand -hex 32`, and grants the service account `secretAccessor` on them only.

## 2. Build the image with Cloud Build

```bash
./deploy/gcp/deploy.sh build
# = gcloud builds submit --tag $REGION-docker.pkg.dev/$PROJECT_ID/lsk/lsk-ops-ai:<git-sha> .
```

The Dockerfile installs dependencies, copies the demo data and SOPs, **trains the ML models at
build time** (so every revision ships with versioned models), and runs as a non-root user.

## 3. Deploy the five services

```bash
./deploy/gcp/deploy.sh deploy
```

Back-end services deploy first. Their URLs are then injected into the assistant (which calls them
as agent tools) and into the UI. Each service gets:

- `--set-secrets LSK_API_KEY=lsk-api-key-$ENV_NAME:latest,...` (secrets never in env files or git)
- `--min-instances 0 --max-instances 3 --concurrency 40` (scale to zero; capped cost)
- labels `app=lsk-ops-ai, env, component` for cost reporting

Or do steps 1-3 in one go: `./deploy/gcp/deploy.sh all`.

## 4. Smoke test

```bash
./deploy/gcp/smoke_test.sh
```

Then open the UI URL printed by the deploy step. Every API exposes Swagger docs at `/docs`.
To call an API yourself:

```bash
KEY=$(gcloud secrets versions access latest --secret lsk-api-key-$ENV_NAME)
URL=$(gcloud run services describe lsk-assistant-$ENV_NAME --region $REGION --format 'value(status.url)')
curl -H "X-API-Key: $KEY" -H 'Content-Type: application/json' \
  -d '{"question":"How do I migrate my Copilot agent out of the Default environment?"}' $URL/ask
```

## 5. Switch on the LLM (Vertex AI Gemini)

The demo runs without an LLM (extractive answers and a keyword planner). To use Gemini:

```bash
LLM_PROVIDER=vertex ./deploy/gcp/deploy.sh deploy
# optional: choose a model available in your region
gcloud run services update lsk-assistant-$ENV_NAME --region $REGION \
  --update-env-vars LLM_MODEL=gemini-2.5-flash
```

Authentication uses the Cloud Run service account (`roles/aiplatform.user`), so there is no LLM
API key. Token counts and p95 latency are at `GET /llm/usage`. Check model availability and
pricing in the Vertex AI console before choosing a model.

## 6. Dev and Prod environments

Mirror the program's Dev/Prod governance:

```bash
ENV_NAME=dev  ./deploy/gcp/deploy.sh all
ENV_NAME=prod ./deploy/gcp/deploy.sh all      # better: a separate PROJECT_ID for prod
```

Production hardening checklist:

- Deploy back-end APIs with `--no-allow-unauthenticated` and `--ingress internal-and-cloud-load-balancing`.
  Give the assistant and UI service accounts `roles/run.invoker` on them, and send Google ID
  tokens between services.
- Put the UI behind **Identity-Aware Proxy** (IAP) so only employees can reach it.
- Use **Cloud SQL for PostgreSQL** instead of the in-container SQLite demo database (step 7).
- Add **Memorystore (Redis)** for the shared answer cache and rate limits across instances.
- Use **API Gateway** or **Cloud Armor** for per-client quotas and WAF rules.
- Set a **budget alert**: `gcloud billing budgets create --billing-account=<ID> --display-name=lsk --budget-amount=200USD`.

## 7. Optional: Cloud SQL for PostgreSQL

```bash
gcloud services enable sqladmin.googleapis.com
gcloud sql instances create lsk-pg --database-version=POSTGRES_16 --tier=db-f1-micro --region=$REGION
gcloud sql databases create lsk --instance=lsk-pg
gcloud sql users create lsk_app --instance=lsk-pg --password="$(openssl rand -hex 16)"
# store the full URL as a secret
printf 'postgresql+psycopg://lsk_app:<password>@/lsk?host=/cloudsql/%s:%s:lsk-pg' "$PROJECT_ID" "$REGION" |
  gcloud secrets create lsk-database-url-$ENV_NAME --data-file=-
gcloud secrets add-iam-policy-binding lsk-database-url-$ENV_NAME \
  --member serviceAccount:lsk-run-$ENV_NAME@$PROJECT_ID.iam.gserviceaccount.com \
  --role roles/secretmanager.secretAccessor
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member serviceAccount:lsk-run-$ENV_NAME@$PROJECT_ID.iam.gserviceaccount.com --role roles/cloudsql.client
gcloud run services update lsk-validator-$ENV_NAME --region $REGION \
  --add-cloudsql-instances $PROJECT_ID:$REGION:lsk-pg \
  --update-secrets DATABASE_URL=lsk-database-url-$ENV_NAME:latest
```

Add `psycopg[binary]` to `requirements.txt` before building when you use Postgres.

## 8. CI/CD

**Cloud Build** (`deploy/gcp/cloudbuild.yaml`) runs lint, tests and the RAG eval gate, then builds,
pushes and deploys:

```bash
# Give the Cloud Build service account permission to deploy
PN=$(gcloud projects describe $PROJECT_ID --format 'value(projectNumber)')
for role in roles/run.admin roles/iam.serviceAccountUser roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding $PROJECT_ID \
    --member serviceAccount:$PN@cloudbuild.gserviceaccount.com --role $role
done
gcloud builds submit --config deploy/gcp/cloudbuild.yaml \
  --substitutions=_REGION=$REGION,_ENV=dev,SHORT_SHA=$(git rev-parse --short HEAD) .
```

Newer projects may use the Compute Engine default service account for builds. Grant it the same
roles if the deploy step fails with a permission error.

To deploy on every push, connect the GitHub repository in **Cloud Build -> Triggers** and point a
trigger at `deploy/gcp/cloudbuild.yaml`.

**GitHub Actions** (`.github/workflows/ci.yml`) runs the same checks on every PR. The optional
`deploy-dev` job deploys from `main` using Workload Identity Federation, so no JSON keys are
stored. Set the repository variable `GCP_PROJECT_ID` and the secrets `GCP_WIF_PROVIDER` and
`GCP_DEPLOY_SA`.

## 9. Monitoring and observability

Every request logs one JSON line (`request_id`, `path`, `status`, `latency_ms`), which Cloud
Logging parses automatically.

```bash
# Latest assistant logs
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="lsk-assistant-dev"' --limit 20
# Log-based metric: blocked requests (guardrails)
gcloud logging metrics create lsk_guardrail_blocks \
  --description="Requests blocked by guardrails" \
  --log-filter='resource.type="cloud_run_revision" AND jsonPayload.status=400 AND jsonPayload.path="/ask"'
```

Built-in Cloud Run metrics (request count, latency, instance count, errors) appear in the
**Cloud Run -> Metrics** tab. Create alerting policies on 5xx rate and p95 latency in Cloud Monitoring.

## 10. Cost and teardown

All services scale to zero, so idle cost is close to nothing apart from Artifact Registry storage,
secrets and (if created) Cloud SQL.

```bash
./deploy/gcp/teardown.sh                              # delete the Cloud Run services
gcloud sql instances delete lsk-pg                   # if you created it
```

#!/usr/bin/env bash
# Deploy LSK Ops AI to Google Cloud Run with gcloud.
# Usage:  PROJECT_ID=my-project REGION=us-central1 ./deploy/gcp/deploy.sh [setup|build|deploy|all]
# Idempotent: safe to re-run. See deploy/gcp/README.md for what each step does and why.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?set PROJECT_ID}"
REGION="${REGION:-us-central1}"
ENV_NAME="${ENV_NAME:-dev}"              # dev | prod -> separate services per environment
REPO="${REPO:-lsk}"
TAG="${TAG:-$(git rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M)}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/lsk-ops-ai:${TAG}"
SA_NAME="lsk-run-${ENV_NAME}"
SA="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
LLM_PROVIDER="${LLM_PROVIDER:-none}"     # set to vertex to use Gemini on Vertex AI
STEP="${1:-all}"

if [ "$PROJECT_ID" = "your-project" ] || [ "$PROJECT_ID" = "your-project-id" ]; then
  echo "PROJECT_ID is still the placeholder. Run 'gcloud projects list' and export a real ID." >&2
  exit 1
fi
if ! gcloud projects describe "$PROJECT_ID" --format 'value(projectId)' >/dev/null 2>&1; then
  echo "Project '$PROJECT_ID' not found or no access for $(gcloud config get-value account 2>/dev/null)." >&2
  echo "Check 'gcloud projects list', or create one: gcloud projects create $PROJECT_ID" >&2
  exit 1
fi
if [ "$(gcloud billing projects describe "$PROJECT_ID" --format 'value(billingEnabled)' 2>/dev/null)" != "True" ]; then
  echo "Billing is not enabled on '$PROJECT_ID' (Cloud Run and Cloud Build need it)." >&2
  echo "Link it: gcloud billing accounts list; gcloud billing projects link $PROJECT_ID --billing-account=XXXXXX-XXXXXX-XXXXXX" >&2
  exit 1
fi
gcloud config set project "$PROJECT_ID" >/dev/null

setup() {
  echo "==> Enabling APIs"
  gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
    cloudbuild.googleapis.com secretmanager.googleapis.com aiplatform.googleapis.com \
    logging.googleapis.com monitoring.googleapis.com

  echo "==> Artifact Registry repository"
  gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1 ||
    gcloud artifacts repositories create "$REPO" --repository-format=docker \
      --location "$REGION" --description "LSK Ops AI images"

  echo "==> Runtime service account (least privilege)"
  gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 ||
    gcloud iam service-accounts create "$SA_NAME" --display-name "LSK Ops AI ${ENV_NAME}"
  for role in roles/aiplatform.user roles/logging.logWriter roles/monitoring.metricWriter; do
    gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:${SA}" \
      --role "$role" --condition=None >/dev/null
  done

  echo "==> Secrets (generated once, never stored in git)"
  for name in lsk-api-key lsk-jwt-secret; do
    secret="${name}-${ENV_NAME}"
    if ! gcloud secrets describe "$secret" >/dev/null 2>&1; then
      openssl rand -hex 32 | tr -d '\r\n' | gcloud secrets create "$secret" --data-file=- \
        --replication-policy=automatic
    fi
    gcloud secrets add-iam-policy-binding "$secret" --member "serviceAccount:${SA}" \
      --role roles/secretmanager.secretAccessor >/dev/null
  done
}

build() {
  echo "==> Building ${IMAGE} with Cloud Build"
  gcloud builds submit --tag "$IMAGE" .
}

url_of() {
  gcloud run services describe "$1" --region "$REGION" --format 'value(status.url)' | tr -d '\r'
}

deploy_one() {
  local app="$1" extra_env="${2:-}" memory="${3:-1Gi}"
  local name="lsk-${app}-${ENV_NAME}"
  echo "==> Deploying ${name}"
  gcloud run deploy "$name" \
    --image "$IMAGE" \
    --region "$REGION" \
    --service-account "$SA" \
    --memory "$memory" --cpu 1 \
    --min-instances 0 --max-instances 3 --concurrency 40 --timeout 120 \
    --set-env-vars "APP=${app},LSK_ENV=${ENV_NAME},LLM_PROVIDER=${LLM_PROVIDER},GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=${REGION}${extra_env:+,${extra_env}}" \
    --set-secrets "LSK_API_KEY=lsk-api-key-${ENV_NAME}:latest,LSK_JWT_SECRET=lsk-jwt-secret-${ENV_NAME}:latest" \
    --labels "app=lsk-ops-ai,env=${ENV_NAME},component=${app}" \
    --allow-unauthenticated \
    --quiet
}

deploy() {
  # Back-end services first, so their URLs can be injected into the services that call them.
  deploy_one validator
  deploy_one forecast "" 2Gi
  deploy_one governance
  local v f g
  v="$(url_of "lsk-validator-${ENV_NAME}")"
  f="$(url_of "lsk-forecast-${ENV_NAME}")"
  g="$(url_of "lsk-governance-${ENV_NAME}")"
  deploy_one assistant "VALIDATOR_URL=${v},FORECAST_URL=${f}" 2Gi
  local a
  a="$(url_of "lsk-assistant-${ENV_NAME}")"
  deploy_one ui "VALIDATOR_URL=${v},FORECAST_URL=${f},ASSISTANT_URL=${a},GOVERNANCE_URL=${g}"

  echo
  echo "Deployed (${ENV_NAME}):"
  for app in validator forecast assistant governance ui; do
    printf '  %-11s %s\n' "$app" "$(url_of "lsk-${app}-${ENV_NAME}")"
  done
  echo "API docs: append /docs to any API URL. Smoke test: ./deploy/gcp/smoke_test.sh"
}

case "$STEP" in
  setup) setup ;;
  build) build ;;
  deploy) deploy ;;
  all) setup; build; deploy ;;
  *) echo "usage: $0 [setup|build|deploy|all]"; exit 1 ;;
esac

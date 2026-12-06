#!/usr/bin/env bash
# Remove the Cloud Run services for one environment (keeps images, secrets and the repository).
# Usage: PROJECT_ID=my-project REGION=us-central1 ENV_NAME=dev ./deploy/gcp/teardown.sh
set -euo pipefail
PROJECT_ID="${PROJECT_ID:?set PROJECT_ID}"
REGION="${REGION:-us-central1}"
ENV_NAME="${ENV_NAME:-dev}"
for app in ui assistant governance forecast validator; do
  gcloud run services delete "lsk-${app}-${ENV_NAME}" --region "$REGION" \
    --project "$PROJECT_ID" --quiet || true
done
echo "Removed lsk-*-${ENV_NAME}. Delete secrets/images manually if you no longer need them."

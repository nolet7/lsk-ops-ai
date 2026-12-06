#!/usr/bin/env bash
# Post-deploy smoke test against the Cloud Run URLs.
# Usage: PROJECT_ID=my-project REGION=us-central1 ENV_NAME=dev ./deploy/gcp/smoke_test.sh
set -euo pipefail
PROJECT_ID="${PROJECT_ID:?set PROJECT_ID}"
REGION="${REGION:-us-central1}"
ENV_NAME="${ENV_NAME:-dev}"

url() {
  local u
  u="$(gcloud run services describe "lsk-$1-${ENV_NAME}" --region "$REGION" \
        --project "$PROJECT_ID" --format 'value(status.url)' 2>/dev/null | tr -d '\r' || true)"
  if [ -z "$u" ]; then
    echo "Service lsk-$1-${ENV_NAME} is not deployed. Run ./deploy/gcp/deploy.sh first." >&2
    exit 1
  fi
  echo "$u"
}
KEY="$(gcloud secrets versions access latest --secret "lsk-api-key-${ENV_NAME}" --project "$PROJECT_ID" | tr -d '\r\n')"
H=(-sS --fail -H "X-API-Key: ${KEY}" -H "Content-Type: application/json")

echo "--- health";      for s in validator forecast assistant governance; do curl -sS --fail "$(url "$s")/health"; echo; done
echo "--- validator";   curl "${H[@]}" "$(url validator)/tickets/exceptions/summary"; echo
echo "--- forecast";    curl "${H[@]}" "$(url forecast)/forecast/tonnage?weeks=2"; echo
echo "--- ask";         curl "${H[@]}" -d '{"question":"What is the cane receiving window?"}' "$(url assistant)/ask"; echo
echo "--- agent";       curl "${H[@]}" -d '{"question":"Which carrier bids should we negotiate?"}' "$(url assistant)/agent"; echo
echo "--- governance";  curl "${H[@]}" "$(url governance)/workloads/summary"; echo
echo "--- UI:           $(url ui)"
echo "Smoke test passed."

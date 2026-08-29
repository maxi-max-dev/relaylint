#!/usr/bin/env bash
set -euo pipefail

: "${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT to the authorized billed project.}"

GOOGLE_CLOUD_REGION="${GOOGLE_CLOUD_REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-relaylint}"
SERVICE_ACCOUNT_NAME="${SERVICE_ACCOUNT_NAME:-relaylint-runner}"
SERVICE_ACCOUNT="${SERVICE_ACCOUNT_NAME}@${GOOGLE_CLOUD_PROJECT}.iam.gserviceaccount.com"

gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  aiplatform.googleapis.com \
  --project "$GOOGLE_CLOUD_PROJECT"

if ! gcloud iam service-accounts describe "$SERVICE_ACCOUNT" \
  --project "$GOOGLE_CLOUD_PROJECT" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$SERVICE_ACCOUNT_NAME" \
    --project "$GOOGLE_CLOUD_PROJECT" \
    --display-name "RelayLint Cloud Run runtime"
fi

gcloud projects add-iam-policy-binding "$GOOGLE_CLOUD_PROJECT" \
  --member "serviceAccount:${SERVICE_ACCOUNT}" \
  --role roles/aiplatform.user \
  --condition=None

gcloud run deploy "$SERVICE_NAME" \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --region "$GOOGLE_CLOUD_REGION" \
  --source . \
  --service-account "$SERVICE_ACCOUNT" \
  --allow-unauthenticated \
  --cpu 1 \
  --memory 1Gi \
  --concurrency 4 \
  --max-instances 1 \
  --timeout 300 \
  --set-env-vars "RELAYLINT_MODE=live,RELAYLINT_MODEL=gemini-3.5-flash,GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=${GOOGLE_CLOUD_PROJECT},GOOGLE_CLOUD_LOCATION=global"

gcloud run services describe "$SERVICE_NAME" \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --region "$GOOGLE_CLOUD_REGION" \
  --format='value(status.url)'

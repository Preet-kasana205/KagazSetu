#!/usr/bin/env bash
# KagazSetu — Build, Seed Firestore, Deploy to Cloud Run (asia-south1), and Verify Live
# Run in Google Cloud Shell or any authenticated shell after ./infra/setup.sh.

set -euo pipefail

PROJECT_ID="${PROJECT_ID:-geminisprint26del-4686}"
REGION="${REGION:-asia-south1}"
SERVICE_NAME="kagazsetu-api"
AR_REPO="kagazsetu"
RUNTIME_SA_EMAIL="kagazsetu-runtime-sa@${PROJECT_ID}.iam.gserviceaccount.com"
IMAGE_TAG="${IMAGE_TAG:-$(date +%Y%m%d-%H%M%S)}"
IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/${SERVICE_NAME}:${IMAGE_TAG}"

echo "=== [1/5] Building & pushing container image via Cloud Build ==="
# Build the Dockerfile in Cloud Build and push the tagged image to Artifact Registry in asia-south1.
gcloud builds submit \
  --tag="${IMAGE_URI}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --quiet

echo "=== [2/5] Seeding Firestore DBT rules & regional land-unit tables ==="
if command -v python3 >/dev/null 2>&1 && python3 -c "import google.cloud.firestore" >/dev/null 2>&1; then
  KAGAZSETU_MODE=gcp GOOGLE_CLOUD_PROJECT="${PROJECT_ID}" python3 scripts/seed_firestore.py
else
  echo "NOTE: Skipping local Firestore seed (python3/google-cloud-firestore not in PATH). App retains built-in fallback rules and can be seeded anytime via scripts/seed_firestore.py."
fi

echo "=== [3/5] Deploying KagazSetu to Cloud Run (${REGION}, min=0, max=3) ==="
# Deploy Cloud Run service with scale-to-zero, cost cap (max=3), least-privilege runtime SA, Secret Manager mount, and startup probe.
gcloud run deploy "${SERVICE_NAME}" \
  --image="${IMAGE_URI}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --service-account="${RUNTIME_SA_EMAIL}" \
  --no-invoker-iam-check \
  --cpu=1 \
  --memory=1Gi \
  --concurrency=40 \
  --timeout=120s \
  --min-instances=0 \
  --max-instances=3 \
  --cpu-throttling \
  --cpu-boost \
  --startup-probe=httpGet.port=8080,httpGet.path=/health,periodSeconds=10,failureThreshold=3 \
  --set-env-vars="KAGAZSETU_MODE=gcp,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=${REGION},GEMINI_LOCATION=global,GOOGLE_GENAI_USE_ENTERPRISE=true,GCS_STAGING_BUCKET=kagazsetu-staging-${PROJECT_ID},GEMINI_MODEL_PRIMARY=gemini-4-hydrogen,GEMINI_MODEL_LITE=gemini-3.5-flash-lite,STT_ENABLE_CHIRP3=true,STT_LOCATION=${REGION}" \
  --set-secrets="OPERATOR_TOKEN=kagazsetu-operator-token:latest" \
  --quiet

echo "=== [4/5] Fetching live Cloud Run public URL ==="
# Retrieve the stable HTTPS URL assigned to the deployed Cloud Run service.
SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${REGION}" --project="${PROJECT_ID}" --format="value(status.url)")"
echo "KagazSetu Public URL: ${SERVICE_URL}"

echo "=== [5/5] Verifying live deployment ==="
curl -fsS "${SERVICE_URL}/health"
echo ""
curl -fsS "${SERVICE_URL}/api/v1/schemes" >/dev/null
echo "Schemes endpoint returned 200 OK."

if command -v python3 >/dev/null 2>&1 && python3 -c "import httpx" >/dev/null 2>&1; then
  python3 scripts/verify_live.py "${SERVICE_URL}"
else
  echo "Run 'python3 scripts/verify_live.py ${SERVICE_URL}' from an environment with httpx to run the full 7-point live check."
fi

echo "=== Deploy complete ==="
echo "Web UI & API: ${SERVICE_URL}"
echo "Healthcheck:  ${SERVICE_URL}/health"
echo "OpenAPI Docs: ${SERVICE_URL}/docs"

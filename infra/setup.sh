#!/usr/bin/env bash
# KagazSetu — Idempotent GCP Infrastructure Bootstrap Script
# Target Project: geminisprint26del-4686 | Default Region: asia-south1 (Mumbai)
# Run in Google Cloud Shell or any bash shell with gcloud authenticated.

set -euo pipefail

PROJECT_ID="${PROJECT_ID:-geminisprint26del-4686}"
REGION="${REGION:-asia-south1}"
BUCKET_NAME="kagazsetu-staging-${PROJECT_ID}"
AR_REPO="kagazsetu"
RUNTIME_SA_NAME="kagazsetu-runtime-sa"
BUILD_SA_NAME="kagazsetu-build-sa"
RUNTIME_SA_EMAIL="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
BUILD_SA_EMAIL="${BUILD_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
SECRET_NAME="kagazsetu-operator-token"
BUDGET_DISPLAY_NAME="KagazSetu Monthly 5 USD Cap"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== [1/8] Setting active project and default region ==="
# Set the default GCP project in gcloud config.
gcloud config set project "${PROJECT_ID}" --quiet
# Set the default Cloud Run region to Mumbai (asia-south1).
gcloud config set run/region "${REGION}" --quiet

echo "=== [2/8] Enabling required Google Cloud APIs ==="
# Enable Cloud Run, Vertex AI, Speech-to-Text, Firestore, GCS, Secret Manager, Artifact Registry, Cloud Build, Budgets, Logging, and Monitoring APIs.
gcloud services enable \
  run.googleapis.com \
  aiplatform.googleapis.com \
  speech.googleapis.com \
  firestore.googleapis.com \
  storage.googleapis.com \
  secretmanager.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  billingbudgets.googleapis.com \
  logging.googleapis.com \
  monitoring.googleapis.com \
  --project="${PROJECT_ID}" \
  --quiet

echo "=== [3/8] Creating least-privilege Service Accounts ==="
# Create the dedicated Cloud Run runtime service account if it does not already exist.
if ! gcloud iam service-accounts describe "${RUNTIME_SA_EMAIL}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${RUNTIME_SA_NAME}" \
    --display-name="KagazSetu Cloud Run Runtime SA" \
    --description="Least-privilege runtime identity for KagazSetu FastAPI + ADK service" \
    --project="${PROJECT_ID}" \
    --quiet
fi

# Create the dedicated Cloud Build deployment service account if it does not already exist.
if ! gcloud iam service-accounts describe "${BUILD_SA_EMAIL}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${BUILD_SA_NAME}" \
    --display-name="KagazSetu Cloud Build SA" \
    --description="Least-privilege CI/CD build and deploy identity for KagazSetu" \
    --project="${PROJECT_ID}" \
    --quiet
fi

echo "=== [4/8] Binding least-privilege IAM roles ==="
# Grant the runtime SA permission to invoke Vertex AI Gemini models.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/aiplatform.user" \
  --condition=None \
  --quiet

# Grant the runtime SA read/write access to Firestore Native databases.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/datastore.user" \
  --condition=None \
  --quiet

# Grant the runtime SA permission to write structured application logs.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/logging.logWriter" \
  --condition=None \
  --quiet

# Grant the runtime SA permission to emit custom Cloud Monitoring metrics.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/monitoring.metricWriter" \
  --condition=None \
  --quiet

# Grant the runtime SA permission to call Cloud Speech-to-Text v2 APIs.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/speech.client" \
  --condition=None \
  --quiet

# Grant the build SA permission to push container images to Artifact Registry.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${BUILD_SA_EMAIL}" \
  --role="roles/artifactregistry.writer" \
  --condition=None \
  --quiet

# Grant the build SA permission to stream build logs to Cloud Logging.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${BUILD_SA_EMAIL}" \
  --role="roles/logging.logWriter" \
  --condition=None \
  --quiet

# Grant the build SA Cloud Run Admin permission (required when deploying with --no-invoker-iam-check).
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${BUILD_SA_EMAIL}" \
  --role="roles/run.admin" \
  --condition=None \
  --quiet

# Grant the build SA Service Usage Consumer permission required for Cloud Build and Cloud Run API calls.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${BUILD_SA_EMAIL}" \
  --role="roles/serviceusage.serviceUsageConsumer" \
  --condition=None \
  --quiet

# Allow the build SA to attach ONLY the runtime SA (not project-wide actAs) when deploying Cloud Run.
gcloud iam service-accounts add-iam-policy-binding "${RUNTIME_SA_EMAIL}" \
  --member="serviceAccount:${BUILD_SA_EMAIL}" \
  --role="roles/iam.serviceAccountUser" \
  --project="${PROJECT_ID}" \
  --quiet

echo "=== [5/8] Creating GCS staging bucket with 24h TTL and strict privacy ==="
# Create the regional GCS staging bucket in asia-south1 if it does not already exist.
if ! gcloud storage buckets describe "gs://${BUCKET_NAME}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${BUCKET_NAME}" \
    --project="${PROJECT_ID}" \
    --location="${REGION}" \
    --default-storage-class=STANDARD \
    --uniform-bucket-level-access \
    --public-access-prevention \
    --quiet
fi

# Enforce Uniform Bucket-Level Access, Public Access Prevention, disable soft-delete (so deleted PII is purged immediately), and apply 24h auto-delete lifecycle.
gcloud storage buckets update "gs://${BUCKET_NAME}" \
  --uniform-bucket-level-access \
  --public-access-prevention \
  --soft-delete-duration=0 \
  --lifecycle-file="${SCRIPT_DIR}/lifecycle-24h.json" \
  --project="${PROJECT_ID}" \
  --quiet

# Grant the runtime SA bucket-scoped object read/write/delete access on the staging bucket only.
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET_NAME}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/storage.objectUser" \
  --project="${PROJECT_ID}" \
  --quiet

echo "=== [6/8] Provisioning Firestore Native database in ${REGION} ==="
# Create the default Firestore Native database in asia-south1 if it does not already exist.
if ! gcloud firestore databases describe --database="(default)" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud firestore databases create \
    --database="(default)" \
    --location="${REGION}" \
    --type=firestore-native \
    --project="${PROJECT_ID}" \
    --quiet
fi

echo "=== [7/8] Creating Secret Manager secret and Artifact Registry repository ==="
# Create the Secret Manager secret for optional CSC operator passcode if it does not exist.
if ! gcloud secrets describe "${SECRET_NAME}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud secrets create "${SECRET_NAME}" \
    --replication-policy="user-managed" \
    --locations="${REGION}" \
    --project="${PROJECT_ID}" \
    --quiet
  # Populate an initial random 32-char token so Cloud Run secret mounts succeed out of the box.
  head -c 24 /dev/urandom | base64 | tr -d '\n' | gcloud secrets versions add "${SECRET_NAME}" \
    --data-file=- \
    --project="${PROJECT_ID}" \
    --quiet
fi

# Grant the runtime SA secret-scoped accessor permission on kagazsetu-operator-token only.
gcloud secrets add-iam-policy-binding "${SECRET_NAME}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/secretmanager.secretAccessor" \
  --project="${PROJECT_ID}" \
  --quiet

# Create the Artifact Registry Docker repository in asia-south1 if it does not already exist.
if ! gcloud artifacts repositories describe "${AR_REPO}" --location="${REGION}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO}" \
    --repository-format=docker \
    --location="${REGION}" \
    --description="Container images for KagazSetu" \
    --project="${PROJECT_ID}" \
    --quiet
fi

echo "=== [8/8] Creating \$5.00/month Billing Budget with 50%, 90%, and 100% alerts ==="
# Look up the billing account ID linked to the project.
BILLING_ACCOUNT_ID="$(gcloud billing projects describe "${PROJECT_ID}" --format="value(billingAccountName)" | sed 's|billingAccounts/||')"
if [[ -z "${BILLING_ACCOUNT_ID}" ]]; then
  echo "WARNING: No linked billing account detected for ${PROJECT_ID}. Skipping budget creation."
else
  # Check if a budget with the same display name already exists before creating one.
  EXISTING_BUDGET="$(gcloud billing budgets list --billing-account="${BILLING_ACCOUNT_ID}" --filter="displayName=\"${BUDGET_DISPLAY_NAME}\"" --format="value(name)" --limit=1)"
  if [[ -z "${EXISTING_BUDGET}" ]]; then
    # Look up the numeric project number required for --filter-projects.
    PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format="value(projectNumber)")"
    # Create a \$5.00 USD monthly budget scoped to this project with alerts at 50%, 90%, and 100%.
    gcloud billing budgets create \
      --billing-account="${BILLING_ACCOUNT_ID}" \
      --display-name="${BUDGET_DISPLAY_NAME}" \
      --budget-amount=5USD \
      --filter-projects="projects/${PROJECT_NUMBER}" \
      --threshold-rule=percent=0.5 \
      --threshold-rule=percent=0.9 \
      --threshold-rule=percent=1.0 \
      --quiet
  else
    echo "Budget '${BUDGET_DISPLAY_NAME}' already exists (${EXISTING_BUDGET})."
  fi
fi

echo "=== Bootstrap complete for ${PROJECT_ID} in ${REGION} ==="
echo "Runtime SA:       ${RUNTIME_SA_EMAIL}"
echo "Build SA:         ${BUILD_SA_EMAIL}"
echo "Staging Bucket:   gs://${BUCKET_NAME}"
echo "Artifact Repo:    ${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}"
echo "Firestore DB:     (default) in ${REGION}"
echo "Secret:           ${SECRET_NAME}"

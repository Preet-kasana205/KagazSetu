#!/usr/bin/env bash
# KagazSetu — Guarded Infrastructure Teardown Script
# Requires explicit confirmation: CONFIRM_TEARDOWN=DELETE_KAGAZSETU ./infra/teardown.sh

set -euo pipefail

PROJECT_ID="${PROJECT_ID:-geminisprint26del-4686}"
REGION="${REGION:-asia-south1}"
SERVICE_NAME="kagazsetu-api"
BUCKET_NAME="kagazsetu-staging-${PROJECT_ID}"
AR_REPO="kagazsetu"
RUNTIME_SA_NAME="kagazsetu-runtime-sa"
BUILD_SA_NAME="kagazsetu-build-sa"
RUNTIME_SA_EMAIL="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
BUILD_SA_EMAIL="${BUILD_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
SECRET_NAME="kagazsetu-operator-token"
BUDGET_DISPLAY_NAME="KagazSetu Monthly 5 USD Cap"
DELETE_FIRESTORE="${DELETE_FIRESTORE:-false}"

if [[ "${CONFIRM_TEARDOWN:-}" != "DELETE_KAGAZSETU" ]]; then
  echo "SAFETY GUARD: This script permanently deletes KagazSetu GCP resources in ${PROJECT_ID}."
  echo "Re-run with: CONFIRM_TEARDOWN=DELETE_KAGAZSETU ./infra/teardown.sh"
  exit 1
fi

echo "=== [1/7] Deleting Cloud Run service ${SERVICE_NAME} ==="
# Delete the Cloud Run service in asia-south1 if it exists.
if gcloud run services describe "${SERVICE_NAME}" --region="${REGION}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud run services delete "${SERVICE_NAME}" --region="${REGION}" --project="${PROJECT_ID}" --quiet
fi

echo "=== [2/7] Deleting Artifact Registry repository ${AR_REPO} ==="
# Delete the Artifact Registry Docker repository and its images if it exists.
if gcloud artifacts repositories describe "${AR_REPO}" --location="${REGION}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud artifacts repositories delete "${AR_REPO}" --location="${REGION}" --project="${PROJECT_ID}" --quiet
fi

echo "=== [3/7] Deleting GCS staging bucket gs://${BUCKET_NAME} ==="
# Recursively delete all objects and the staging bucket itself if it exists.
if gcloud storage buckets describe "gs://${BUCKET_NAME}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud storage rm --recursive "gs://${BUCKET_NAME}" --project="${PROJECT_ID}" --quiet
fi

echo "=== [4/7] Deleting Secret Manager secret ${SECRET_NAME} ==="
# Delete the operator token secret if it exists.
if gcloud secrets describe "${SECRET_NAME}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud secrets delete "${SECRET_NAME}" --project="${PROJECT_ID}" --quiet
fi

echo "=== [5/7] Deleting Billing Budget '${BUDGET_DISPLAY_NAME}' ==="
# Look up linked billing account and delete the KagazSetu budget if present.
BILLING_ACCOUNT_ID="$(gcloud billing projects describe "${PROJECT_ID}" --format="value(billingAccountName)" | sed 's|billingAccounts/||')"
if [[ -n "${BILLING_ACCOUNT_ID}" ]]; then
  BUDGET_NAME="$(gcloud billing budgets list --billing-account="${BILLING_ACCOUNT_ID}" --filter="displayName=\"${BUDGET_DISPLAY_NAME}\"" --format="value(name)" --limit=1)"
  if [[ -n "${BUDGET_NAME}" ]]; then
    gcloud billing budgets delete "${BUDGET_NAME}" --billing-account="${BILLING_ACCOUNT_ID}" --quiet
  fi
fi

echo "=== [6/7] Removing project IAM bindings and deleting Service Accounts ==="
# Remove runtime SA project IAM bindings before deleting the service account.
for ROLE in roles/aiplatform.user roles/datastore.user roles/logging.logWriter roles/monitoring.metricWriter roles/speech.client; do
  gcloud projects remove-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
    --role="${ROLE}" \
    --condition=None \
    --quiet >/dev/null 2>&1 || true
done

# Remove build SA project IAM bindings before deleting the service account.
for ROLE in roles/artifactregistry.writer roles/logging.logWriter roles/run.admin roles/serviceusage.serviceUsageConsumer; do
  gcloud projects remove-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${BUILD_SA_EMAIL}" \
    --role="${ROLE}" \
    --condition=None \
    --quiet >/dev/null 2>&1 || true
done

# Delete the dedicated runtime service account if it exists.
if gcloud iam service-accounts describe "${RUNTIME_SA_EMAIL}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts delete "${RUNTIME_SA_EMAIL}" --project="${PROJECT_ID}" --quiet
fi

# Delete the dedicated build service account if it exists.
if gcloud iam service-accounts describe "${BUILD_SA_EMAIL}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts delete "${BUILD_SA_EMAIL}" --project="${PROJECT_ID}" --quiet
fi

echo "=== [7/7] Firestore database handling ==="
# Only delete the (default) Firestore database when DELETE_FIRESTORE=true is explicitly set.
if [[ "${DELETE_FIRESTORE}" == "true" ]]; then
  if gcloud firestore databases describe --database="(default)" --project="${PROJECT_ID}" >/dev/null 2>&1; then
    gcloud firestore databases delete --database="(default)" --project="${PROJECT_ID}" --quiet
  fi
else
  echo "Preserved Firestore '(default)' database (pass DELETE_FIRESTORE=true to delete it)."
fi

echo "=== Teardown complete for KagazSetu resources in ${PROJECT_ID} ==="

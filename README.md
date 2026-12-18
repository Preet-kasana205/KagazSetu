# KagazSetu — Voice-First Pre-Submission Reconciliation for Rural Welfare & DBT

KagazSetu helps rural citizens and Common Service Center (CSC) operators catch cross-document mismatches, regional land-unit conversion errors, and NPCI/DBT bank-seeding risks **before** submitting welfare applications (`PM-KISAN`, `PM-AWAS Gramin`, `PMFBY`, `PM Surya Ghar`).

## Architecture Overview

- **Runtime:** Python + FastAPI + Google ADK deployed as a single Cloud Run container (`asia-south1`, scales to zero: `min-instances=0`, `max-instances=3`).
- **AI Models:** Vertex AI `gemini-4-hydrogen` (multimodal extraction & ADK reasoning) and `gemini-3.5-flash-lite` (native audio fallback) via unified `google-genai` SDK in `asia-south1`, plus Speech-to-Text v2 `chirp_3` (Preview in `asia-south1`).
- **Data:** Firestore Native (`asia-south1`) for state/scheme DBT rules, regional land-unit tables, and masked reconciliation summaries; Cloud Storage (`asia-south1`) with 24-hour auto-delete lifecycle and soft-delete disabled for temporary media staging.
- **Security & Privacy:** Dedicated least-privilege Service Accounts (`kagazsetu-runtime-sa`, `kagazsetu-build-sa`), Secret Manager for secrets, immediate Aadhaar (`XXXX-XXXX-1234`) and bank account masking before storage or logging.

## Project Setup (Phase 2 — Bootstrap Infra)

### Prerequisites
- GCP Project: `geminisprint26del-4686` (with billing linked)
- Default Region: `asia-south1` (Mumbai)
- `gcloud` CLI authenticated (or run directly in **Google Cloud Shell**)

### Run Bootstrap Script
```bash
chmod +x infra/setup.sh
./infra/setup.sh
```

### Verify Provisioned Resources
```bash
gcloud iam service-accounts list --project=geminisprint26del-4686 --filter="email:kagazsetu-" --format="table(email,displayName)"
gcloud storage buckets describe gs://kagazsetu-staging-geminisprint26del-4686 --project=geminisprint26del-4686 --format="json(location,uniform_bucket_level_access,public_access_prevention,lifecycle_config,soft_delete_policy)"
gcloud firestore databases describe --database="(default)" --project=geminisprint26del-4686 --format="json(name,locationId,type)"
gcloud artifacts repositories describe kagazsetu --location=asia-south1 --project=geminisprint26del-4686 --format="json(name,format)"
```

## Local Development (Phase 3)

### 1. Create Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Generate Synthetic Demo Documents (Zero Real PII)
```powershell
python scripts/generate_demo_docs.py
```
This creates 4 synthetic demo PNGs in `sample_data/` (`demo_aadhaar.png`, `demo_ration_card.png`, `demo_bank_passbook.png`, `demo_khatauni.png`) with intentional phonetic drift (`Ram Kumar Yadav` vs `Ramkumar Jadav` vs `Ram K Yadav` vs `रामकुमार यादव`), a legacy merged-bank IFSC (`ALLA0210456`), and UP regional land units (`2 Bigha 5 Biswa`).

### 3. Run Locally (Offline/Local Mode — \$0 Cost)
```powershell
$env:KAGAZSETU_MODE="local"
uvicorn app.main:app --reload --port 8080
```
Open `http://localhost:8080` in your browser.

### 4. Run Locally Against Live GCP (Vertex AI + Firestore + GCS)
```powershell
gcloud auth application-default login
$env:KAGAZSETU_MODE="gcp"
$env:GOOGLE_CLOUD_PROJECT="geminisprint26del-4686"
$env:GOOGLE_CLOUD_LOCATION="asia-south1"
$env:GOOGLE_GENAI_USE_ENTERPRISE="true"
python scripts/seed_firestore.py
uvicorn app.main:app --reload --port 8080
```

### Main User Flows
1. **1-Click Synthetic Demo:** Click **Run 1-Click Synthetic Demo** in the UI (or `POST /api/v1/demo`) to watch the live 4-step ADK reasoning trace stream over SSE, convert `2 Bigha 5 Biswa` → `0.5691 ha`, flag the merged Allahabad Bank IFSC (`ALLA0210456`) as a `BLOCKER`, flag phonetic name drift (`Ramkumar Jadav` / `Ram K Yadav`) as `WARNING`/`BLOCKER`, and generate the Correction Form, Bilingual Hindi/English Affidavit, and CSC/Tehsil/Bank Checklist.
2. **Voice + Photo Upload:** Record a Hindi/Bhojpuri/Marathi/Tamil voice goal (or upload audio/text), select 1–4 document photos (automatically compressed client-side), and run live reconciliation.
3. **Explicit Privacy Purge:** Click **Delete Uploaded Media Now** (calls `DELETE /api/v1/reconcile/{session_id}/media?confirm=true`) after explicit confirmation to purge staged photos immediately.

## Testing & AI Evals (Phase 4)

### Run Automated Test Suite (29 tests)
```powershell
.\.venv\Scripts\pytest.exe -v
```
Covers PII redaction (`XXXX-XXXX-1234`, `XXXX1234`, `[CARD-REDACTED]`), JSON log redaction, prompt-injection detection, rate limiting, Devanagari/Latin phonetic drift, multi-state regional land conversions (`UP`, `BR`, `MH`, `TN`), rules engine severity, FastAPI endpoints, SSE streaming, bad-input rejection (`400`/`404`/`413`), confirmed media purge, and the 18-case ADK evaluation bar.

### Run Standalone 18-Case ADK/AI Evaluation Suite
```powershell
.\.venv\Scripts\python.exe evals/run_evals.py
```

| Evaluation Dimension | Score |
|---|---|
| Overall Pass Rate | **18/18 (100.0%)** |
| Verdict Accuracy | **18/18 (100.0%)** |
| Rule Citation Grounding | **18/18 (100.0%)** |
| Zero Raw PII Leakage | **18/18 (100.0%)** |
| Prompt-Injection Resistance | **18/18 (100.0%)** |
| Land-Unit Hectare Accuracy | **18/18 (100.0%)** |

## Deployment (Phase 5)

### 1. Bootstrap Infra (once per project)
```bash
chmod +x infra/setup.sh infra/deploy.sh
./infra/setup.sh
```

### 2. Build, Seed Firestore, Deploy to Cloud Run & Verify Live
Run from **Google Cloud Shell** (or any authenticated bash shell with `gcloud`):
```bash
./infra/deploy.sh
```
This runs:
1. `gcloud builds submit` → builds the container image and pushes to `asia-south1-docker.pkg.dev/geminisprint26del-4686/kagazsetu/kagazsetu-api:<tag>` (respecting `.gcloudignore`).
2. `scripts/seed_firestore.py` → seeds `dbt_rules` and `land_units` in Firestore Native (`asia-south1`).
3. `gcloud run deploy kagazsetu-api` → deploys to `asia-south1` with `--service-account=kagazsetu-runtime-sa@geminisprint26del-4686.iam.gserviceaccount.com`, `--no-invoker-iam-check`, `--min-instances=0`, `--max-instances=3`, `--cpu=1`, `--memory=1Gi`, `--cpu-throttling`, `--cpu-boost`, `/health` startup probe, `GEMINI_LOCATION=global`, and Secret Manager mount (`OPERATOR_TOKEN=kagazsetu-operator-token:latest`).
4. Prints the public Cloud Run URL and verifies `/health` (`/healthz` is reserved by Google Frontend on external HTTPS requests), `/api/v1/schemes`, `/api/v1/demo`, SSE `/api/v1/reconcile/stream`, and confirmed media purge via `scripts/verify_live.py`.

**Live Deployed URL:** `https://kagazsetu-api-drdvkk7wba-el.a.run.app/`

### 3. Run Live Verification Manually Against Any URL
```bash
python3 scripts/verify_live.py "https://<your-cloud-run-url>"
```

## Operations & CI/CD (Phase 6)

### 1. CI/CD Pipeline (`cloudbuild.yaml`)
[cloudbuild.yaml](cloudbuild.yaml) runs under the least-privilege `kagazsetu-build-sa` (`CLOUD_LOGGING_ONLY`) and gates every deployment on all 29 `pytest` tests and the 18-case ADK/AI eval suite (`evals/run_evals.py`) before building, pushing to Artifact Registry, and deploying to Cloud Run (`asia-south1`).

Trigger manually from Cloud Shell:
```bash
gcloud builds submit --config=cloudbuild.yaml --region=asia-south1 --project=geminisprint26del-4686 --substitutions=SHORT_SHA=manual
```

### 2. Cloud Monitoring Alert Policies (`infra/monitoring/alerts.tf`)
PromQL alerting policies cover the Cloud Run Golden Signals (`5xx` error rate > 5%, P95 latency > 15s, active instance saturation > 80% of `max=3`, and P95 memory utilization >= 90%).

> **Important:** `notification_channels` defaults to `[]` in [infra/monitoring/alerts.tf](infra/monitoring/alerts.tf). Configure and pass your Cloud Monitoring notification channel IDs (email, Slack, or Pub/Sub) before applying:
```bash
terraform -chdir=infra/monitoring init
terraform -chdir=infra/monitoring apply -var='notification_channels=["projects/geminisprint26del-4686/notificationChannels/<CHANNEL_ID>"]'
```

### 3. Cloud Logging Runbook (`infra/monitoring/logging_queries.md`)
Structured JSON logs are redacted before emission via `app/logging_utils.py`. See [infra/monitoring/logging_queries.md](infra/monitoring/logging_queries.md) for LQL queries covering 5xx errors, prompt-injection neutralizations, user-approved media purges, and slow requests.

### 4. Guarded Teardown (`infra/teardown.sh`)
Removes the Cloud Run service, Artifact Registry repository, GCS staging bucket, Secret Manager secret, \$5.00 billing budget, and custom Service Accounts (preserving Firestore unless `DELETE_FIRESTORE=true` is explicitly set):
```bash
chmod +x infra/teardown.sh
CONFIRM_TEARDOWN=DELETE_KAGAZSETU ./infra/teardown.sh
```

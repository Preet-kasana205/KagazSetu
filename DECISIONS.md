# KagazSetu — Architectural Decisions Log

## ADR-001: Agentic App with Google ADK + FastAPI on Cloud Run (vs. Managed Agent Engine)
- **Decision:** Run Google ADK multi-step agents inside a FastAPI container on Cloud Run (`min-instances=0`, `asia-south1`).
- **Rationale:** KagazSetu requires multi-step tool-calling (voice parsing, multimodal extraction + PII redaction, deterministic phonetic & land-unit tools, Firestore rule lookup, artifact generation) with a live SSE reasoning trace and an automated eval suite. Hosting ADK inside Cloud Run keeps idle compute cost at \$0/month to stay strictly within the \$5/month budget cap.
- **Trade-off:** We manage our own SSE streaming endpoint and session persistence in Firestore instead of using managed Agent Engine sessions, which is simpler and far cheaper for a \$5 cap.

## ADR-002: Voice Transcription & Current Gemini Models
- **Decision:**
  - Use unified `google-genai` SDK (`>=3.8.0,<4`) with `GOOGLE_GENAI_USE_ENTERPRISE=true`.
  - Default to **`gemini-4-hydrogen`** for multimodal document extraction and ADK reasoning, and **`gemini-3.5-flash-lite`** for low-cost/low-latency native audio fallback (replacing deprecated `gemini-2.5-*` models per Google's current `gemini-api` skill guidance).
  - Support Speech-to-Text v2 `chirp_3` on regional endpoints (Preview in `asia-south1`) as primary when enabled, with automatic fallback to Gemini native audio in `asia-south1`.
- **Rationale:** `chirp_3` is in Preview in `asia-south1` and regional dialects like Bhojpuri may vary in BCP-47 coverage. Gemini native audio handles Hindi/Bhojpuri/Marathi/Tamil directly in `asia-south1`, guarantees Indian data residency, and avoids per-minute STT charges past the 60-minute free tier.
- **Trade-off:** Two audio transcription code paths behind a single `AudioTranscriber` interface, cleanly tested via mocks in Phase 4.

## ADR-006: Deterministic Tools Behind ADK (Never Rely Solely on LLM Math or Regex)
- **Decision:** Implement Devanagari/Latin phonetic name comparison (`app/tools/phonetic.py`), state-specific land-unit conversion (`app/tools/land_units.py`), legacy merged-bank IFSC validation, and PII redaction (`app/security.py`) as pure deterministic Python functions registered as Google ADK tools and enforced in post-processing.
- **Rationale:** Rural land-unit conversions (e.g., UP Pucca Bigha = 0.252929 ha vs. Bihar Katha = 0.012646 ha) and Aadhaar digit masking (`XXXX-XXXX-1234`) must be 100% reproducible, auditable, and immune to LLM hallucination or prompt injection.
- **Trade-off:** Adding new states or districts requires adding entries to Firestore `land_units` (seeded via `scripts/seed_firestore.py`).

## ADR-003: Privacy & UIDAI/DPDP Compliance for Document Media
- **Decision:**
  1. Mask Aadhaar digits (`XXXX-XXXX-1234`) and bank account numbers (`XXXX1234`) immediately in the extraction layer before writing to Firestore or emitting logs.
  2. Configure the GCS staging bucket with Uniform Bucket-Level Access, Public Access Prevention, **24-hour lifecycle deletion** (`infra/lifecycle-24h.json`), and **soft-delete disabled** (`--soft-delete-duration=0`).
  3. Provide an explicit user-triggered `DELETE /api/v1/reconcile/{session_id}/media` endpoint.
- **Rationale:** Leaving soft delete at the default 7 days would retain deleted Aadhaar photos for a week and increase storage cost. Disabling soft delete ensures immediate permanent purge on user deletion or 24-hour expiry.
- **Trade-off:** Deleted staging photos cannot be recovered; acceptable because staging files are ephemeral and the citizen retains their originals.

## ADR-004: Least-Privilege Service Accounts (No Default Compute SA, No Owner)
- **Decision:** Provision separate `kagazsetu-runtime-sa` and `kagazsetu-build-sa` accounts with resource-scoped bindings where supported (bucket-scoped `roles/storage.objectUser`, secret-scoped `roles/secretmanager.secretAccessor`, SA-scoped `roles/iam.serviceAccountUser`).
- **Rationale:** Prevents lateral movement and follows Google Cloud IAM best practices.

## ADR-005: No Live NPCI Mapper Claim
- **Decision:** Flag NPCI/DBT Aadhaar-bank seeding risk based on extracted passbook/IFSC/document indicators and output an actionable verification checklist (`*99*99#`, UIDAI portal, bank NPCI mandate form) rather than claiming live NPCI verification.
- **Rationale:** There is no public unauthenticated NPCI mapper API; fabricating a live seeding status violates our core guardrail.

## ADR-007: Cloud Run Public Access, Scaling Bounds, and Resource Sizing
- **Decision:** Deploy `kagazsetu-api` to Cloud Run (`asia-south1`) with `--no-invoker-iam-check`, `--min-instances=0`, `--max-instances=3`, `--cpu=1`, `--memory=1Gi`, `--cpu-throttling`, and `--cpu-boost`.
- **Rationale:**
  - `--no-invoker-iam-check` enables public web access for rural citizens and CSC operators without requiring `allUsers` IAM bindings (compatible with Domain Restricted Sharing org policies) and requires `roles/run.admin` on `kagazsetu-build-sa`.
  - `--min-instances=0` + `--cpu-throttling` keep idle compute at \$0.00/month, while `--max-instances=3` caps burst cost well inside the \$5.00/month budget.
  - `--memory=1Gi` + `--cpu-boost` accommodate `google-adk`, `google-genai`, `Pillow`, and FastAPI cold starts smoothly inside the Cloud Run free tier.
- **Trade-off:** Cold starts take ~2–3 seconds after idle periods; mitigated by `--cpu-boost` and a `/healthz` startup probe.

## ADR-008: Test-Gated CI/CD, Free-Tier Observability, and Guarded Teardown
- **Decision:**
  1. Gate [cloudbuild.yaml](cloudbuild.yaml) on `pytest -v` and `evals/run_evals.py` before building or deploying, running under `kagazsetu-build-sa` with `options.logging: CLOUD_LOGGING_ONLY`.
  2. Define PromQL Golden-Signal alert policies in [infra/monitoring/alerts.tf](infra/monitoring/alerts.tf) targeting `monitored_resource="cloud_run_revision"` with explicit volume/duration guards (`duration="300s"`) to prevent scale-to-zero false alarms.
  3. Keep Cloud Logging on the `_Default` bucket (free tier 50 GiB/month) without paid custom sinks or paid logs-based metrics.
  4. Require `CONFIRM_TEARDOWN=DELETE_KAGAZSETU` in [infra/teardown.sh](infra/teardown.sh) and preserve Firestore unless `DELETE_FIRESTORE=true` is passed.
- **Rationale:** Ensures zero regressions reach Cloud Run, prevents PII-redaction or prompt-injection regressions from deploying, stays well within the \$5/month cap, and prevents accidental data destruction.

## ADR-009: Live Cloud Run Findings (`/health` vs `/healthz` and Gemini `global` Endpoint + Zero Silent Mock Fallback)
- **Decision:**
  1. Expose `/health` alongside `/healthz` and use `/health` for Cloud Run startup probes and external verification (`scripts/verify_live.py`).
  2. Route Vertex AI Gemini calls (`gemini-4-hydrogen`, `gemini-3.5-flash-lite`) via `GEMINI_LOCATION=global` with fallback to `asia-south1`, while keeping Cloud Run, Firestore, GCS, and Speech-to-Text v2 in `asia-south1`.
  3. In `KAGAZSETU_MODE=gcp`, **never** fall back to `DEMO_PROFILES` (`Ram Kumar Yadav`) if Gemini OCR fails on a real uploaded photo; return `extraction_engine="gemini_error"` with `needs_human_review=True`.
- **Rationale:** Live verification on `https://kagazsetu-api-drdvkk7wba-el.a.run.app/` showed that Google Frontend reserves `/healthz` on external Cloud Run HTTPS traffic (returning Google's 404 page) and that `gemini-4-hydrogen` requires the `global` endpoint rather than `asia-south1`. Failing honestly instead of returning mock data prevents silent false citizen data.

# KagazSetu — Cloud Logging Queries & Cost Hygiene Runbook

KagazSetu writes structured JSON logs to `stdout` via `app/logging_utils.py` (`RedactingJsonFormatter`), automatically masking 12-digit Aadhaar numbers (`XXXX-XXXX-1234`), payment card numbers (`[CARD-REDACTED]`), and 9–18 digit bank account numbers (`XXXX1234`) before logs leave the container.

## \$0 Cost Logging Hygiene
- Uses the default `_Default` log bucket (50 GiB/month free ingestion per project, 30-day retention) with **no paid custom log sinks or paid logs-based metrics** required under the \$5/month budget cap.
- **Important Warning:** After a log bucket has been upgraded to use Observability Analytics, it **cannot be downgraded** to remove the analytics capability. Keep `_Default` as-is unless you explicitly need Log Analytics.

## Useful Cloud Logging (LQL) Queries

### 1. Application Errors & 5xx Responses
```text
resource.type="cloud_run_revision"
resource.labels.service_name="kagazsetu-api"
(severity>=ERROR OR httpRequest.status>=500)
```
CLI command:
```bash
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="kagazsetu-api" AND (severity>=ERROR OR httpRequest.status>=500)' \
  --project=geminisprint26del-4686 \
  --limit=20 \
  --format="table(timestamp,severity,httpRequest.status,jsonPayload.message,textPayload)"
```

### 2. Prompt-Injection & Guardrail Audit Events
```text
resource.type="cloud_run_revision"
resource.labels.service_name="kagazsetu-api"
(jsonPayload.message:"injection" OR jsonPayload.message:"neutralized" OR jsonPayload.message:"Suspicious instruction")
```

### 3. User-Approved Media Purge Audit Trail
```text
resource.type="cloud_run_revision"
resource.labels.service_name="kagazsetu-api"
jsonPayload.message:"User-approved purge"
```

### 4. Slow Requests (> 10s latency) & Cold Starts
```text
resource.type="cloud_run_revision"
resource.labels.service_name="kagazsetu-api"
httpRequest.latency>"10s"
```

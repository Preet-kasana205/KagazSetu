"""Cross-platform live verification script for KagazSetu (local container or Cloud Run URL)."""

from __future__ import annotations

import json
import re
import sys

import httpx

_ISO_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")
_RAW_AADHAAR_LEAK_RE = re.compile(r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b")
_RAW_CARD_LEAK_RE = re.compile(r"\b(?:\d{4}[\s\-]?){3}\d{4}\b")


def verify(base_url: str) -> None:
    base = base_url.rstrip("/")
    with httpx.Client(base_url=base, timeout=30.0) as client:
        # 1. Health check (/health — /healthz is reserved by Google Frontend on external Cloud Run requests)
        r_hz = client.get("/health")
        assert r_hz.status_code == 200, f"/health returned {r_hz.status_code}: {r_hz.text}"
        hz_json = r_hz.json()
        assert hz_json.get("status") == "ok", f"Unexpected /health payload: {hz_json}"
        print(f"[PASS] GET /health -> {hz_json}")

        # 2. Mobile-first UI
        r_ui = client.get("/")
        assert r_ui.status_code == 200 and "KagazSetu" in r_ui.text, "UI root check failed"
        print("[PASS] GET / -> 200 (KagazSetu UI loaded)")

        # 3. Seeded schemes & states
        r_sc = client.get("/api/v1/schemes")
        assert r_sc.status_code == 200, f"/api/v1/schemes failed: {r_sc.status_code}"
        sc_json = r_sc.json()
        assert len(sc_json.get("schemes", [])) == 4 and len(sc_json.get("states", [])) == 4
        print("[PASS] GET /api/v1/schemes -> 4 schemes, 4 states")

        # 4. Synthetic 1-click demo reconciliation
        r_demo = client.post("/api/v1/demo")
        assert r_demo.status_code == 200, f"/api/v1/demo failed: {r_demo.status_code} {r_demo.text}"
        demo = r_demo.json()
        demo_sid = demo["session_id"]
        assert demo["overall_verdict"] == "FIX_REQUIRED", f"Unexpected verdict: {demo['overall_verdict']}"
        assert abs(demo["land_conversion"]["hectares"] - 0.5691) <= 0.001
        assert len(demo["verdict_citations"]) >= 1
        assert demo["human_approval_state"] == "PENDING_HUMAN_REVIEW"

        scrubbed = _ISO_TS_RE.sub("", json.dumps(demo).replace(demo_sid, ""))
        assert not _RAW_CARD_LEAK_RE.search(scrubbed), "Raw card number leaked in demo response!"
        assert not _RAW_AADHAAR_LEAK_RE.search(scrubbed), "Raw Aadhaar number leaked in demo response!"
        engines = [d.get("extraction_engine") for d in demo.get("extracted_documents", [])]
        print(
            f"[PASS] POST /api/v1/demo -> verdict={demo['overall_verdict']}, "
            f"hectares={demo['land_conversion']['hectares']}, engines={engines}, zero raw PII leaks"
        )

        # 5. Guardrail: media deletion without ?confirm=true must return 400
        r_no_confirm = client.delete(f"/api/v1/reconcile/{demo_sid}/media")
        assert r_no_confirm.status_code == 400, f"Expected 400 without confirm=true, got {r_no_confirm.status_code}"
        print("[PASS] DELETE media without confirm=true -> 400 (human-approval guardrail enforced)")

        # 6. Confirmed media purge for demo session
        r_purge_demo = client.delete(f"/api/v1/reconcile/{demo_sid}/media?confirm=true")
        assert r_purge_demo.status_code == 200 and r_purge_demo.json().get("status") == "purged"
        print(f"[PASS] DELETE media with confirm=true -> purged demo session {demo_sid}")

        # 7. SSE live reasoning trace stream
        with client.stream("POST", "/api/v1/reconcile/stream", data={"use_demo": "true"}) as stream_resp:
            assert stream_resp.status_code == 200, f"SSE stream failed: {stream_resp.status_code}"
            sse_body = "".join(stream_resp.iter_text())
        assert "event: trace" in sse_body and "event: report" in sse_body, "Missing SSE trace/report events"
        report_chunk = sse_body.split("event: report\ndata: ")[1].split("\n\n")[0]
        stream_report = json.loads(report_chunk)
        stream_sid = stream_report["session_id"]
        assert stream_report["overall_verdict"] == "FIX_REQUIRED"
        client.delete(f"/api/v1/reconcile/{stream_sid}/media?confirm=true")
        print(f"[PASS] POST /api/v1/reconcile/stream -> live trace + report verified (purged {stream_sid})")

    print(f"\nAll 7 live verification checks passed against {base}!")


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
    try:
        verify(target)
    except Exception as exc:
        print(f"[FAIL] Live verification failed against {target}: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

"""End-to-end FastAPI, SSE streaming, bad-input, guardrail, and ADK agent tests."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.ai.adk_agent import build_adk_agent
from app.main import app, rate_limiter

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"
client = TestClient(app)


def setup_function() -> None:
    # Reset sliding-window rate limiter between tests
    rate_limiter._hits.clear()


def test_healthz_and_ui_and_schemes() -> None:
    r_ui = client.get("/")
    assert r_ui.status_code == 200
    assert "KagazSetu" in r_ui.text

    r_h = client.get("/health")
    assert r_h.status_code == 200
    assert r_h.json()["status"] == "ok"
    assert "gemini_location" in r_h.json()

    r_hz = client.get("/healthz")
    assert r_hz.status_code == 200
    assert r_hz.json()["status"] == "ok"

    r_sc = client.get("/api/v1/schemes")
    assert r_sc.status_code == 200
    data = r_sc.json()
    assert len(data["schemes"]) == 4
    assert len(data["states"]) == 4


def test_adk_agent_definition_and_tools() -> None:
    agent = build_adk_agent()
    assert agent.name == "kagazsetu_reconciliation_agent"
    assert len(agent.tools) == 3
    tool_names = {t.__name__ for t in agent.tools}
    assert tool_names == {
        "tool_compare_indian_names",
        "tool_convert_land_unit",
        "tool_lookup_dbt_rule",
    }


def test_demo_happy_path_and_get_and_confirmed_purge() -> None:
    r = client.post("/api/v1/demo")
    assert r.status_code == 200
    report = r.json()
    sid = report["session_id"]

    assert report["overall_verdict"] == "FIX_REQUIRED"
    assert report["root_of_trust_doc"] == "aadhaar"
    assert report["land_conversion"]["hectares"] == 0.5691
    assert report["human_approval_state"] == "PENDING_HUMAN_REVIEW"
    assert len(report["verdict_citations"]) >= 1
    assert "DRAFT FOR HUMAN REVIEW ONLY" in report["artifacts"]["human_approval_notice"]

    # Fetch stored report
    r_get = client.get(f"/api/v1/reconcile/{sid}")
    assert r_get.status_code == 200
    assert r_get.json()["session_id"] == sid

    # Guardrail: deleting without confirm=true must be refused (400)
    r_del_no = client.delete(f"/api/v1/reconcile/{sid}/media")
    assert r_del_no.status_code == 400

    # Explicit confirmation deletes staged files cleanly
    r_del_yes = client.delete(f"/api/v1/reconcile/{sid}/media?confirm=true")
    assert r_del_yes.status_code == 200
    assert r_del_yes.json()["status"] == "purged"


def test_sse_stream_emits_trace_and_report() -> None:
    with client.stream("POST", "/api/v1/reconcile/stream", data={"use_demo": "true"}) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())

    assert "event: trace" in body
    assert "event: report" in body
    # Parse final report payload from SSE stream
    report_chunk = body.split("event: report\ndata: ")[1].split("\n\n")[0]
    parsed = json.loads(report_chunk)
    assert parsed["overall_verdict"] == "FIX_REQUIRED"
    assert len(parsed["trace"]) == 8
    # Clean up staged media
    client.delete(f"/api/v1/reconcile/{parsed['session_id']}/media?confirm=true")


def test_multipart_upload_happy_path() -> None:
    aadhaar_bytes = (SAMPLE_DIR / "demo_aadhaar.png").read_bytes()
    bank_bytes = (SAMPLE_DIR / "demo_bank_passbook.png").read_bytes()
    r = client.post(
        "/api/v1/reconcile",
        data={
            "goal_text": "हमरा PM-SURYA-GHAR खातिर कागज चेक करवावे के बा",
            "state": "UP",
            "district": "Varanasi",
        },
        files={
            "aadhaar": ("demo_aadhaar.png", aadhaar_bytes, "image/png"),
            "bank_passbook": ("demo_bank_passbook.png", bank_bytes, "image/png"),
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["scheme"] == "PM-SURYA-GHAR"
    client.delete(f"/api/v1/reconcile/{data['session_id']}/media?confirm=true")


def test_bad_inputs_rejected() -> None:
    # 1. No documents uploaded
    r_none = client.post("/api/v1/reconcile", data={"goal_text": "PM-KISAN"})
    assert r_none.status_code == 400

    # 2. Disallowed MIME type
    r_mime = client.post(
        "/api/v1/reconcile",
        files={"aadhaar": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert r_mime.status_code == 400

    # 3. Empty file
    r_empty = client.post(
        "/api/v1/reconcile",
        files={"aadhaar": ("empty.png", b"", "image/png")},
    )
    assert r_empty.status_code == 400

    # 4. Oversized file (>4 MB)
    r_big = client.post(
        "/api/v1/reconcile",
        files={"aadhaar": ("huge.png", b"x" * (4 * 1024 * 1024 + 10), "image/png")},
    )
    assert r_big.status_code == 413

    # 5. Disallowed audio MIME type
    r_aud = client.post(
        "/api/v1/reconcile",
        files={
            "audio": ("clip.txt", b"hello", "text/plain"),
            "aadhaar": ("a.png", b"1234", "image/png"),
        },
    )
    assert r_aud.status_code == 400

    # 6. Unknown session_id
    r_404 = client.get("/api/v1/reconcile/does-not-exist-123")
    assert r_404.status_code == 404

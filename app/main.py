"""FastAPI entrypoint for KagazSetu — Voice-First Pre-Submission Reconciliation."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from app.ai.adk_agent import KagazSetuPipeline
from app.config import get_settings
from app.logging_utils import configure_logging
from app.schemas import DocType, ReconciliationReport, SchemeCode, StateCode
from app.security import ALLOWED_AUDIO_MIMES, ALLOWED_IMAGE_MIMES, SlidingWindowRateLimiter
from app.storage.firestore_repo import FirestoreRepository
from app.storage.gcs_staging import MediaStagingStore

configure_logging()
logger = logging.getLogger("kagazsetu.api")

settings = get_settings()
repo = FirestoreRepository()
staging = MediaStagingStore()
pipeline = KagazSetuPipeline(repo=repo, staging=staging)
rate_limiter = SlidingWindowRateLimiter(max_requests=settings.rate_limit_per_minute, window_seconds=60)

STATIC_DIR = Path(__file__).parent / "static"
SAMPLE_DATA_DIR = Path(__file__).resolve().parent.parent / "sample_data"

app = FastAPI(
    title="KagazSetu API",
    version=settings.app_version,
    description=(
        "Voice-First Pre-Submission Document Reconciliation for Rural Welfare & DBT Schemes. "
        "Never auto-submits government filings, initiates payments, or stores unmasked Aadhaar/bank IDs."
    ),
)


def _enforce_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    if not rate_limiter.allow(client_ip):
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait a minute and retry.")


async def _read_validated_image(doc_type: DocType, upload: UploadFile | None) -> tuple[DocType, str, bytes, str] | None:
    if upload is None or not upload.filename:
        return None
    mime = (upload.content_type or "image/png").lower()
    if mime not in ALLOWED_IMAGE_MIMES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{mime}' for {doc_type}. Allowed: JPEG, PNG, WebP.",
        )
    data = await upload.read()
    if not data:
        raise HTTPException(status_code=400, detail=f"Uploaded file for {doc_type} is empty.")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File for {doc_type} exceeds {settings.max_upload_bytes // (1024 * 1024)} MB limit.",
        )
    return (doc_type, upload.filename, data, mime)


async def _read_validated_audio(upload: UploadFile | None) -> tuple[bytes | None, str]:
    if upload is None or not upload.filename:
        return None, "audio/wav"
    mime = (upload.content_type or "audio/wav").lower().split(";")[0].strip()
    if mime not in ALLOWED_AUDIO_MIMES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{mime}'. Allowed: WAV, WebM, MP3, OGG, MP4.",
        )
    data = await upload.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Audio file exceeds 4 MB limit.")
    return data, mime


def _load_sample_docs() -> list[tuple[DocType, str, bytes, str]]:
    mapping: list[tuple[DocType, str]] = [
        ("aadhaar", "demo_aadhaar.png"),
        ("ration_card", "demo_ration_card.png"),
        ("bank_passbook", "demo_bank_passbook.png"),
        ("khatauni", "demo_khatauni.png"),
    ]
    loaded: list[tuple[DocType, str, bytes, str]] = []
    for doc_type, fname in mapping:
        fpath = SAMPLE_DATA_DIR / fname
        if fpath.exists():
            loaded.append((doc_type, fname, fpath.read_bytes(), "image/png"))
        else:
            # Minimal valid 1x1 PNG fallback if sample_data hasn't been generated yet
            loaded.append((doc_type, fname, b"", "image/png"))
    return loaded


@app.get("/", include_in_schema=False)
async def serve_ui() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
@app.get("/healthz")
async def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "mode": settings.kagazsetu_mode,
        "region": settings.google_cloud_location,
        "gemini_location": settings.gemini_location,
        "model": settings.gemini_model_primary,
    }


@app.get("/api/v1/schemes")
async def list_schemes() -> dict:
    return repo.list_schemes_and_states()


@app.post("/api/v1/reconcile", response_model=ReconciliationReport)
async def reconcile_sync(
    request: Request,
    goal_text: str | None = Form(default=None),
    scheme: SchemeCode | None = Form(default=None),
    state: StateCode | None = Form(default=None),
    district: str | None = Form(default=None),
    language_hint: str = Form(default="hi-IN"),
    audio: UploadFile | None = File(default=None),
    aadhaar: UploadFile | None = File(default=None),
    ration_card: UploadFile | None = File(default=None),
    bank_passbook: UploadFile | None = File(default=None),
    khatauni: UploadFile | None = File(default=None),
) -> ReconciliationReport:
    """Run pre-submission reconciliation synchronously and return schema-validated JSON."""
    _enforce_rate_limit(request)

    audio_bytes, audio_mime = await _read_validated_audio(audio)
    docs_in: list[tuple[DocType, str, bytes, str]] = []
    for dt, up in (
        ("aadhaar", aadhaar),
        ("ration_card", ration_card),
        ("bank_passbook", bank_passbook),
        ("khatauni", khatauni),
    ):
        item = await _read_validated_image(dt, up)  # type: ignore[arg-type]
        if item is not None:
            docs_in.append(item)

    if not docs_in:
        raise HTTPException(
            status_code=400,
            detail="Please upload at least one document photo (Aadhaar, Ration Card, Bank Passbook, or Khatauni).",
        )

    final_report: ReconciliationReport | None = None
    async for event_type, payload in pipeline.run_stream(
        documents_input=docs_in,
        goal_text=goal_text,
        audio_bytes=audio_bytes,
        audio_mime=audio_mime,
        language_hint=language_hint,
        explicit_scheme=scheme,
        explicit_state=state,
        explicit_district=district,
    ):
        if event_type == "report" and isinstance(payload, ReconciliationReport):
            final_report = payload

    if final_report is None:
        raise HTTPException(status_code=500, detail="Reconciliation pipeline did not produce a report.")
    return final_report


@app.post("/api/v1/reconcile/stream")
async def reconcile_stream(
    request: Request,
    goal_text: str | None = Form(default=None),
    scheme: SchemeCode | None = Form(default=None),
    state: StateCode | None = Form(default=None),
    district: str | None = Form(default=None),
    language_hint: str = Form(default="hi-IN"),
    use_demo: bool = Form(default=False),
    audio: UploadFile | None = File(default=None),
    aadhaar: UploadFile | None = File(default=None),
    ration_card: UploadFile | None = File(default=None),
    bank_passbook: UploadFile | None = File(default=None),
    khatauni: UploadFile | None = File(default=None),
) -> StreamingResponse:
    """Stream live SSE reasoning trace events followed by the final ReconciliationReport."""
    _enforce_rate_limit(request)

    audio_bytes, audio_mime = await _read_validated_audio(audio)
    if use_demo:
        docs_in = _load_sample_docs()
        goal_text = goal_text or "हमरा PM-KISAN खातिर कागज चेक करवावे के बा, जिला वाराणसी उत्तर प्रदेश"
        scheme = scheme or "PM-KISAN"
        state = state or "UP"
        district = district or "Varanasi"
    else:
        docs_in = []
        for dt, up in (
            ("aadhaar", aadhaar),
            ("ration_card", ration_card),
            ("bank_passbook", bank_passbook),
            ("khatauni", khatauni),
        ):
            item = await _read_validated_image(dt, up)  # type: ignore[arg-type]
            if item is not None:
                docs_in.append(item)
        if not docs_in:
            raise HTTPException(
                status_code=400,
                detail="Please upload at least one document photo or click 'Run 1-Click Synthetic Demo'.",
            )

    async def event_generator() -> AsyncGenerator[str, None]:
        async for event_type, payload in pipeline.run_stream(
            documents_input=docs_in,
            goal_text=goal_text,
            audio_bytes=audio_bytes,
            audio_mime=audio_mime,
            language_hint=language_hint,
            explicit_scheme=scheme,
            explicit_state=state,
            explicit_district=district,
        ):
            data_json = payload.model_dump_json()  # type: ignore[attr-defined]
            yield f"event: {event_type}\ndata: {data_json}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/v1/demo", response_model=ReconciliationReport)
async def run_demo(request: Request) -> ReconciliationReport:
    """One-click synthetic demo reconciliation (zero real PII)."""
    _enforce_rate_limit(request)
    docs_in = _load_sample_docs()
    final_report: ReconciliationReport | None = None
    async for event_type, payload in pipeline.run_stream(
        documents_input=docs_in,
        goal_text="हमरा PM-KISAN खातिर कागज चेक करवावे के बा, जिला वाराणसी उत्तर प्रदेश",
        explicit_scheme="PM-KISAN",
        explicit_state="UP",
        explicit_district="Varanasi",
    ):
        if event_type == "report" and isinstance(payload, ReconciliationReport):
            final_report = payload
    assert final_report is not None
    return final_report


@app.get("/api/v1/reconcile/{session_id}")
async def get_reconciliation(session_id: str) -> JSONResponse:
    data = repo.get_report(session_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return JSONResponse(content=data)


@app.delete("/api/v1/reconcile/{session_id}/media")
async def delete_session_media(
    session_id: str,
    confirm: bool = Query(default=False, description="Must be true to confirm explicit human approval."),
) -> dict[str, object]:
    """Immediately purge staged document photos & audio for a session (requires explicit confirm=true)."""
    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Explicit human confirmation required: pass ?confirm=true to permanently delete staged media.",
        )
    deleted_count = staging.delete_session_media(session_id)
    logger.info("User-approved purge deleted %s staged objects for session %s", deleted_count, session_id)
    return {"session_id": session_id, "deleted_files": deleted_count, "status": "purged"}

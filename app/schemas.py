"""Strict Pydantic v2 schemas for KagazSetu reconciliation pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, field_validator


DocType = Literal["aadhaar", "ration_card", "bank_passbook", "khatauni"]
SchemeCode = Literal["PM-KISAN", "PM-AWAS-G", "PMFBY", "PM-SURYA-GHAR"]
StateCode = Literal["UP", "BR", "MH", "TN"]
SeverityLevel = Literal["BLOCKER", "WARNING", "INFO"]
MatchStatus = Literal["MATCH", "PHONETIC_DRIFT", "MISMATCH", "MISSING", "NEEDS_HUMAN_REVIEW"]
OverallVerdict = Literal["READY", "FIX_REQUIRED", "HUMAN_REVIEW"]


class VoiceGoal(BaseModel):
    """Structured intent extracted from citizen/CSC operator voice or text input."""

    raw_transcript_redacted: str = Field(..., description="PII-redacted transcript")
    detected_language: str = Field(default="hi-IN", description="BCP-47 or dialect label")
    transcription_engine: str = Field(default="text", description="chirp_3 | gemini_audio | text | local_mock")
    scheme: SchemeCode = Field(default="PM-KISAN")
    state: StateCode = Field(default="UP")
    district: str = Field(default="Varanasi")
    intent_summary: str = Field(default="Pre-submission welfare document verification")
    prompt_injection_detected: bool = Field(default=False)


class ExtractedDocument(BaseModel):
    """Structured fields extracted from a single uploaded document (PII strictly masked)."""

    doc_type: DocType
    filename: str
    holder_name: str | None = None
    holder_name_local: str | None = None
    father_or_spouse_name: str | None = None
    dob_or_yob: str | None = None
    gender: str | None = None
    address: str | None = None
    district: str | None = None
    state: str | None = None
    pincode: str | None = None

    # Strictly masked IDs — raw numbers are forbidden by validator & redactor
    aadhaar_masked: str | None = Field(default=None, description="Always XXXX-XXXX-1234")
    account_masked: str | None = Field(default=None, description="Always XXXX1234")
    ifsc_code: str | None = None
    bank_name: str | None = None
    dbt_seeding_hint: Literal["LIKELY_SEEDED", "UNCONFIRMED", "RISK_DETECTED"] = "UNCONFIRMED"

    # Land record fields (Khatauni / Bhulekh)
    khata_number: str | None = None
    khasra_number: str | None = None
    land_area_raw: str | None = None
    land_area_value: float | None = None
    land_area_unit: str | None = None
    land_area_hectares: float | None = None

    # Ration card fields
    ration_card_masked: str | None = None
    ration_category: str | None = None

    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    needs_human_review: bool = False
    injection_warning: bool = False
    extraction_engine: str = "local_mock"
    extraction_error: str | None = None

    @field_validator("aadhaar_masked")
    @classmethod
    def ensure_aadhaar_masked(cls, value: str | None) -> str | None:
        if value is None:
            return None
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) > 4:
            return f"XXXX-XXXX-{digits[-4:]}"
        return value

    @field_validator("account_masked")
    @classmethod
    def ensure_account_masked(cls, value: str | None) -> str | None:
        if value is None:
            return None
        digits = "".join(ch for ch in value if ch.isdigit())
        if len(digits) > 4:
            return f"XXXX{digits[-4:]}"
        return value


class ComparisonRow(BaseModel):
    """Single row of the schema-validated cross-document comparison matrix."""

    field_name: str
    root_of_trust_value: str | None = None
    values_by_doc: dict[str, str | None]
    status: MatchStatus
    severity: SeverityLevel
    phonetic_similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    rule_id: str = Field(..., min_length=3)
    rule_citation: str = Field(..., min_length=5)
    explanation_en: str
    explanation_hi: str
    recommended_office: str


class LandConversionSummary(BaseModel):
    """Deterministic land-unit conversion details."""

    source_doc: str = "khatauni"
    raw_expression: str
    state: StateCode
    district: str
    hectares: float
    conversion_formula: str
    rule_citation: str
    scheme_threshold_check: str


class CorrectionFormField(BaseModel):
    """Single pre-filled field for a correction request form."""

    target_document: str
    field_to_correct: str
    current_value: str
    corrected_value_from_rot: str
    supporting_proof: str
    office: str


class ChecklistItem(BaseModel):
    """Actionable step for the citizen or CSC operator."""

    priority: Literal["HIGH", "MEDIUM", "LOW"]
    office: Literal["CSC Center", "Tehsil / Lekhpal", "Bank Branch", "UIDAI / Aadhaar Seva Kendra", "Food & Civil Supplies"]
    action_en: str
    action_hi: str
    documents_to_carry: list[str]
    rule_id: str


class GeneratedArtifacts(BaseModel):
    """Human-reviewable forms, bilingual affidavit, and checklist (never auto-submitted)."""

    human_approval_notice: str = (
        "DRAFT FOR HUMAN REVIEW ONLY: KagazSetu never auto-submits government filings, "
        "initiates payments, or sends external messages. Verify all fields before signing or printing."
    )
    correction_form: list[CorrectionFormField]
    bilingual_affidavit_en: str
    bilingual_affidavit_hi: str
    action_checklist: list[ChecklistItem]
    npci_verification_steps: list[str]


class TraceEvent(BaseModel):
    """Single live reasoning trace event streamed over SSE."""

    step: int
    agent: str
    status: Literal["started", "completed", "warning"]
    message_en: str
    message_hi: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    details: dict[str, object] = Field(default_factory=dict)


class ReconciliationReport(BaseModel):
    """Top-level schema-validated output of KagazSetu."""

    session_id: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    scheme: SchemeCode
    state: StateCode
    district: str
    voice_goal: VoiceGoal
    root_of_trust_doc: DocType
    root_of_trust_rationale: str
    extracted_documents: list[ExtractedDocument]
    land_conversion: LandConversionSummary | None = None
    comparison_matrix: list[ComparisonRow]
    blocker_count: int
    warning_count: int
    info_count: int
    overall_verdict: OverallVerdict
    verdict_citations: list[str] = Field(..., min_length=1)
    artifacts: GeneratedArtifacts
    trace: list[TraceEvent]
    media_staged_in_gcs: bool = False
    human_approval_state: Literal["PENDING_HUMAN_REVIEW"] = "PENDING_HUMAN_REVIEW"

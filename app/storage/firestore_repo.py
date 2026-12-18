"""Firestore Native repository with seamless local in-memory fallback."""

from __future__ import annotations

import logging
from typing import Any

from app.config import get_settings
from app.data.seed_rules import DBT_RULES, LAND_UNIT_TABLES
from app.schemas import ReconciliationReport

logger = logging.getLogger("kagazsetu.firestore")


class FirestoreRepository:
    """Reads state/scheme DBT rules and stores masked reconciliation reports."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._client: Any | None = None
        self._local_reports: dict[str, dict] = {}
        self._local_rules: dict[str, dict] = dict(DBT_RULES)
        self._local_land_units: dict[str, dict] = dict(LAND_UNIT_TABLES)

        if self._settings.kagazsetu_mode == "gcp":
            try:
                from google.cloud import firestore

                self._client = firestore.Client(
                    project=self._settings.google_cloud_project,
                    database=self._settings.firestore_database,
                )
                logger.info("Connected to Firestore Native database")
            except Exception as exc:  # pragma: no cover - fallback when ADC unavailable
                logger.warning("Firestore unavailable (%s); falling back to local store", exc)
                self._client = None

    def get_scheme_rule(self, scheme: str) -> dict:
        """Fetch DBT rules for a scheme from Firestore, falling back to seeded defaults."""
        if self._client is not None:
            try:
                doc = self._client.collection("dbt_rules").document(scheme).get()
                if doc.exists:
                    return doc.to_dict()
            except Exception as exc:
                logger.warning("Firestore read failed for scheme %s (%s); using seeded fallback", scheme, exc)
        return self._local_rules.get(scheme, self._local_rules["PM-KISAN"])

    def get_land_unit_table(self, state: str) -> dict:
        """Fetch regional land-unit conversion factors for a state."""
        if self._client is not None:
            try:
                doc = self._client.collection("land_units").document(state).get()
                if doc.exists:
                    return doc.to_dict()
            except Exception as exc:
                logger.warning("Firestore read failed for state %s (%s); using seeded fallback", state, exc)
        return self._local_land_units.get(state, self._local_land_units["UP"])

    def list_schemes_and_states(self) -> dict:
        """Return supported schemes and state land tables for UI dropdowns."""
        return {
            "schemes": [
                {
                    "code": code,
                    "display_name_en": rule["display_name_en"],
                    "display_name_hi": rule["display_name_hi"],
                    "root_of_trust_priority": rule["root_of_trust_priority"],
                }
                for code, rule in self._local_rules.items()
            ],
            "states": [
                {
                    "code": code,
                    "state_name": tbl["state_name"],
                    "default_district": tbl["default_district"],
                    "supported_units": sorted(list(tbl["units_to_hectare"].keys())),
                }
                for code, tbl in self._local_land_units.items()
            ],
        }

    def save_report(self, report: ReconciliationReport) -> None:
        """Persist strictly masked reconciliation summary to Firestore (or local cache)."""
        payload = report.model_dump()
        self._local_reports[report.session_id] = payload
        if self._client is not None:
            try:
                self._client.collection("reconciliations").document(report.session_id).set(payload)
            except Exception as exc:
                logger.warning("Firestore write failed for session %s (%s)", report.session_id, exc)

    def get_report(self, session_id: str) -> dict | None:
        """Retrieve a reconciliation report by session_id."""
        if session_id in self._local_reports:
            return self._local_reports[session_id]
        if self._client is not None:
            try:
                doc = self._client.collection("reconciliations").document(session_id).get()
                if doc.exists:
                    data = doc.to_dict()
                    self._local_reports[session_id] = data
                    return data
            except Exception as exc:
                logger.warning("Firestore fetch failed for session %s (%s)", session_id, exc)
        return None

    def seed_all_to_firestore(self) -> dict[str, int]:
        """Idempotently seed DBT rules and land-unit tables into Firestore."""
        if self._client is None:
            return {"dbt_rules": len(self._local_rules), "land_units": len(self._local_land_units), "remote": 0}
        for scheme_code, rule in self._local_rules.items():
            self._client.collection("dbt_rules").document(scheme_code).set(rule)
        for state_code, tbl in self._local_land_units.items():
            self._client.collection("land_units").document(state_code).set(tbl)
        return {"dbt_rules": len(self._local_rules), "land_units": len(self._local_land_units), "remote": 1}

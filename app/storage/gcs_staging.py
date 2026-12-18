"""Cloud Storage ephemeral staging adapter (24h TTL + explicit immediate deletion)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from app.config import get_settings

logger = logging.getLogger("kagazsetu.gcs")


class MediaStagingStore:
    """Stages uploaded document photos & voice clips temporarily and supports immediate purge."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._bucket: Any | None = None
        self._local_dir = Path("tmp_staging")

        if self._settings.kagazsetu_mode == "gcp":
            try:
                from google.cloud import storage

                client = storage.Client(project=self._settings.google_cloud_project)
                self._bucket = client.bucket(self._settings.gcs_staging_bucket)
                logger.info("Connected to GCS staging bucket %s", self._settings.gcs_staging_bucket)
            except Exception as exc:  # pragma: no cover
                logger.warning("GCS unavailable (%s); using local ephemeral staging", exc)
                self._bucket = None

    @property
    def is_gcs_active(self) -> bool:
        return self._bucket is not None

    def stage_bytes(self, session_id: str, object_name: str, data: bytes, content_type: str) -> str:
        """Store ephemeral media bytes and return URI/path."""
        safe_name = Path(object_name).name
        blob_path = f"sessions/{session_id}/{safe_name}"
        if self._bucket is not None:
            blob = self._bucket.blob(blob_path)
            blob.upload_from_string(data, content_type=content_type)
            return f"gs://{self._settings.gcs_staging_bucket}/{blob_path}"

        target_dir = self._local_dir / session_id
        target_dir.mkdir(parents=True, exist_ok=True)
        target_file = target_dir / safe_name
        target_file.write_bytes(data)
        return str(target_file)

    def delete_session_media(self, session_id: str) -> int:
        """Explicitly purge all staged media files for a session (requires human confirmation upstream)."""
        deleted = 0
        if self._bucket is not None:
            prefix = f"sessions/{session_id}/"
            blobs = list(self._bucket.list_blobs(prefix=prefix))
            for blob in blobs:
                blob.delete()
                deleted += 1
            return deleted

        target_dir = self._local_dir / session_id
        if target_dir.exists():
            for child in target_dir.iterdir():
                if child.is_file():
                    child.unlink()
                    deleted += 1
            try:
                target_dir.rmdir()
            except OSError:
                pass
        return deleted

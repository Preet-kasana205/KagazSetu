"""Idempotent Firestore seeding script for KagazSetu DBT rules and land-unit tables."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure workspace root is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.storage.firestore_repo import FirestoreRepository  # noqa: E402


def main() -> None:
    os.environ.setdefault("KAGAZSETU_MODE", "gcp")
    repo = FirestoreRepository()
    result = repo.seed_all_to_firestore()
    print(f"Seeded Firestore rules & land units: {result}")


if __name__ == "__main__":
    main()

"""Idempotent importer for the evaluated MIT-licensed VidyaGude/DrugFormDB dataset.

Downloads are kept in datasets/raw/DrugFormDB/ (gitignored).
Writes ONLY to medicine_catalogue (public reference metadata) — NEVER creates pharmacy inventory!
"""
from __future__ import annotations

import csv
import os
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)

import app.main  # noqa: F401, E402
from app.database import SessionLocal  # noqa: E402
from app.models.imports import MedicineCatalogue  # noqa: E402
from app.models.medicine import MedicineBatch  # noqa: E402


def normalize(value: str | None) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def import_drugformdb(csv_path: str | None = None) -> dict:
    path = csv_path or os.path.join(REPO_ROOT, "datasets", "raw", "DrugFormDB", "validation_summary.csv")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Dataset file not found: {path}")

    downloaded = 0
    accepted = 0
    deduplicated = 0
    rejected = 0

    with SessionLocal() as db:
        batches_before = db.query(MedicineBatch).count()
        existing = {
            (row[0], row[1])
            for row in db.query(MedicineCatalogue.normalized_name, MedicineCatalogue.source_name).all()
        }
        seen = set()

        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                downloaded += 1
                drug = (row.get("drug") or "").strip()
                form = (row.get("best_match") or row.get("gpt4_form") or "").strip()
                if len(drug) < 2:
                    rejected += 1
                    continue

                norm_drug = normalize(drug)
                source_name = "VidyaGude/DrugFormDB"
                key = (norm_drug, source_name)
                if key in existing or key in seen:
                    deduplicated += 1
                    continue
                seen.add(key)

                score_raw = row.get("similarity_score") or row.get("best_match_score") or ""
                agrees = (row.get("agrees_with_gpt4") or "").strip().lower()
                notes_code = f"DFDB-{accepted + 1:05d}"
                if agrees:
                    notes_code = f"{notes_code} ({'agreed' if agrees == 'true' else 'review'})"

                db.add(
                    MedicineCatalogue(
                        medicine_name=drug[:180],
                        normalized_name=norm_drug[:180],
                        composition=None,  # Never invent missing composition!
                        strength=None,     # Never invent missing strength!
                        dosage_form=(form[:80] if form else None),
                        packaging=None,
                        manufacturer=None,
                        standardized_code=notes_code[:80],
                        source_name=source_name,
                        source_license=f"MIT (upstream: ahruf/DrugFormDB; score={score_raw[:6]})"[:120],
                    )
                )
                accepted += 1

        db.commit()
        batches_after = db.query(MedicineBatch).count()

    return {
        "source": "VidyaGude/DrugFormDB",
        "license": "MIT",
        "rows_read": downloaded,
        "accepted": accepted,
        "deduplicated": deduplicated,
        "rejected": rejected,
        "pharmacy_batches_before": batches_before,
        "pharmacy_batches_after": batches_after,
    }


if __name__ == "__main__":
    summary = import_drugformdb()
    print(summary)

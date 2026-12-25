"""CLI helper to import a local Kaggle/Hugging Face medicine catalogue CSV/XLSX file into MedConnect."""
from __future__ import annotations

import argparse
import os
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)

import app.main  # noqa: F401, E402
from app.database import SessionLocal  # noqa: E402
from app.models.organization import Organization  # noqa: E402
from app.services.import_service import run_import_job  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Import public catalogue CSV/XLSX into MedConnect.")
    parser.add_argument("--file", required=True, help="Path to CSV or XLSX file")
    parser.add_argument("--org-id", type=int, default=1, help="Organization ID for audit tracking")
    parser.add_argument("--type", default="catalogue", choices=["catalogue", "inventory", "blood_bank"])
    parser.add_argument("--source", default="external_dataset")
    parser.add_argument("--license", default="Verify source license before redistribution")
    args = parser.parse_args()

    file_path = os.path.abspath(os.path.join(REPO_ROOT, args.file)) if not os.path.isabs(args.file) else args.file
    with open(file_path, "rb") as fh:
        raw_bytes = fh.read()

    with SessionLocal() as db:
        org = db.query(Organization).filter(Organization.id == args.org_id).first()
        if org is None:
            org = db.query(Organization).order_by(Organization.id.asc()).first()
        if org is None:
            raise SystemExit("No organization exists in database.")

        job = run_import_job(
            db,
            organization=org,
            filename=os.path.basename(file_path),
            raw_bytes=raw_bytes,
            dataset_type=args.type,
            source_name=args.source,
            source_license=args.license,
        )
        print(
            f"Import job #{job.id} status={job.status} total={job.total_rows} "
            f"imported={job.imported_rows} duplicate={job.duplicate_rows} "
            f"rejected={job.rejected_rows} skipped={job.skipped_rows}"
        )


if __name__ == "__main__":
    main()

"""Seed clearly labelled SYNTHETIC demo reference records (NEVER presented as live data)."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)

import app.main  # noqa: F401, E402
from app.database import SessionLocal  # noqa: E402
from app.models.coordination import BloodAvailability  # noqa: E402
from app.models.imports import MedicineCatalogue  # noqa: E402
from app.models.organization import Organization  # noqa: E402


def main():
    with SessionLocal() as db:
        sample_catalogue = [
            ("Paracetamol", "Paracetamol IP", "500mg", "Tablet", "Strip of 10", "Generic Reference"),
            ("Amoxicillin", "Amoxicillin Trihydrate", "250mg", "Capsule", "Strip of 10", "Generic Reference"),
            ("Metformin", "Metformin Hydrochloride", "500mg", "Tablet", "Strip of 10", "Generic Reference"),
            ("Azithromycin", "Azithromycin Dihydrate", "500mg", "Tablet", "Strip of 3", "Generic Reference"),
            ("ORS", "Oral Rehydration Salts WHO", "21g", "Powder", "Sachet", "Generic Reference"),
        ]
        added_cat = 0
        for name, comp, strength, form, pkg, mfr in sample_catalogue:
            norm = " ".join(name.casefold().split())
            if not db.query(MedicineCatalogue).filter_by(normalized_name=norm, strength=strength).first():
                db.add(
                    MedicineCatalogue(
                        medicine_name=name,
                        normalized_name=norm,
                        composition=comp,
                        strength=strength,
                        dosage_form=form,
                        packaging=pkg,
                        manufacturer=mfr,
                        source_name="SYNTHETIC_DEMO_CATALOGUE",
                        source_license="Synthetic demo metadata",
                    )
                )
                added_cat += 1

        org = db.query(Organization).filter(Organization.is_active.is_(True)).order_by(Organization.id).first()
        added_blood = 0
        if org is not None:
            for bg, comp, units in [("O+", "WHOLE_BLOOD", 8), ("A+", "PACKED_RED_CELLS", 4)]:
                exists = db.query(BloodAvailability).filter_by(
                    organization_id=org.id, blood_group=bg, component_type=comp, is_synthetic=True
                ).first()
                if not exists:
                    db.add(
                        BloodAvailability(
                            organization_id=org.id,
                            blood_group=bg,
                            component_type=comp,
                            available_units=units,
                            location=org.location,
                            city=org.city or "Demo City",
                            is_synthetic=True,
                            source_label="SYNTHETIC_DEMO",
                            notes="Clearly labelled synthetic demonstration record. NOT live stock.",
                            last_updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
                        )
                    )
                    added_blood += 1

        db.commit()
        print(f"Seeded {added_cat} synthetic catalogue records and {added_blood} synthetic blood demo records.")


if __name__ == "__main__":
    main()

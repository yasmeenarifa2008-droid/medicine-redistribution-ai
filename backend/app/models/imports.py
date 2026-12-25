from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.sql import func

from app.database import Base


class MedicineCatalogue(Base):
    """Normalized public medicine catalogue metadata (NOT live pharmacy stock!)."""

    __tablename__ = "medicine_catalogue"

    id = Column(Integer, primary_key=True, index=True)
    medicine_name = Column(String(180), nullable=False, index=True)
    normalized_name = Column(String(180), nullable=False, index=True)
    composition = Column(String(300), nullable=True)
    strength = Column(String(80), nullable=True)
    dosage_form = Column(String(80), nullable=True)
    packaging = Column(String(140), nullable=True)
    manufacturer = Column(String(180), nullable=True)
    standardized_code = Column(String(80), nullable=True, index=True)
    source_name = Column(String(120), nullable=False, default="manual_catalogue")
    source_license = Column(String(120), nullable=True)
    imported_at = Column(DateTime, nullable=False, server_default=func.now())


class ImportJob(Base):
    """Tracks bulk CSV/XLSX import progress, counts, and history per organization."""

    __tablename__ = "import_jobs"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_type = Column(String(30), nullable=False, default="inventory")  # inventory | blood_bank | catalogue
    filename = Column(String(200), nullable=False)
    file_format = Column(String(10), nullable=False, default="csv")
    file_size_bytes = Column(Integer, nullable=False, default=0)
    column_mapping_json = Column(Text, nullable=True)
    status = Column(String(30), nullable=False, default="PENDING", index=True)  # PENDING|PROCESSING|COMPLETED|FAILED
    total_rows = Column(Integer, nullable=False, default=0)
    imported_rows = Column(Integer, nullable=False, default=0)
    rejected_rows = Column(Integer, nullable=False, default=0)
    duplicate_rows = Column(Integer, nullable=False, default=0)
    skipped_rows = Column(Integer, nullable=False, default=0)
    error_summary = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)


class ImportErrorRecord(Base):
    """Per-row validation/duplicate errors recorded during bulk imports."""

    __tablename__ = "import_error_records"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("import_jobs.id"), nullable=False, index=True)
    row_number = Column(Integer, nullable=False)
    error_type = Column(String(30), nullable=False, default="VALIDATION")  # VALIDATION | DUPLICATE
    error_message = Column(String(500), nullable=False)
    raw_row_json = Column(Text, nullable=True)

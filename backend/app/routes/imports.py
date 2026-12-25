import csv
import io
import json
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.constants import ROLE_BLOOD_BANK, ROLE_PHARMACY
from app.database import get_db
from app.models.imports import ImportErrorRecord, ImportJob, MedicineCatalogue
from app.models.organization import Organization
from app.security import get_current_organization
from app.services.import_service import preview_import_file, run_import_job

router = APIRouter(prefix="/api/imports", tags=["Bulk Imports & Catalogue"])
MAX_BULK_SIZE = int(os.getenv("MAX_IMPORT_SIZE_MB", "25")) * 1024 * 1024


def _serialize_job(job: ImportJob) -> dict:
    return {
        "id": job.id,
        "dataset_type": job.dataset_type,
        "filename": job.filename,
        "file_format": job.file_format,
        "file_size_bytes": job.file_size_bytes,
        "column_mapping": json.loads(job.column_mapping_json) if job.column_mapping_json else {},
        "status": job.status,
        "total_rows": job.total_rows,
        "imported_rows": job.imported_rows,
        "rejected_rows": job.rejected_rows,
        "duplicate_rows": job.duplicate_rows,
        "skipped_rows": job.skipped_rows,
        "error_summary": job.error_summary,
        "created_at": job.created_at,
        "finished_at": job.finished_at,
    }


@router.get("/template/{dataset_type}")
def download_template(
    dataset_type: str,
    _: Organization = Depends(get_current_organization),
):
    templates = {
        "inventory": (
            "medicine_name,composition,strength,dosage_form,packaging,manufacturer,"
            "batch_number,manufacturing_date,expiry_date,quantity,unit_of_measurement,"
            "storage_requirements,purchase_price,location\n"
            "Paracetamol,Paracetamol IP,500mg,Tablet,Strip of 10,Cipla,PCM-2026-01,2026-01-01,2027-12-31,100,units,Dry cool place,2.50,Main Pharmacy\n"
        ),
        "blood_bank": (
            "blood_group,component_type,available_units,location,notes\n"
            "O+,WHOLE_BLOOD,10,Central Blood Bank,Facility-verified count\n"
        ),
        "catalogue": (
            "medicine_name,composition,strength,dosage_form,packaging,manufacturer,standardized_code\n"
            "Paracetamol,Paracetamol IP,500mg,Tablet,Strip of 10,Generic Reference,REF-PCM-500\n"
        ),
    }
    if dataset_type not in templates:
        raise HTTPException(status_code=400, detail="Unknown dataset_type.")
    return Response(
        content=templates[dataset_type],
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="medconnect-{dataset_type}-template.csv"'},
    )


@router.post("/preview")
async def preview_bulk_import(
    request: Request,
    filename: str = Query(min_length=3, max_length=200),
    dataset_type: str = Query(default="inventory"),
    organization: Organization = Depends(get_current_organization),
):
    del organization
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_BULK_SIZE:
            raise HTTPException(status_code=413, detail="File exceeds configured import size limit.")
        content.extend(chunk)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        return preview_import_file(filename, bytes(content), dataset_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/upload", status_code=201)
async def upload_bulk_import(
    request: Request,
    filename: str = Query(min_length=3, max_length=200),
    dataset_type: str = Query(default="inventory"),
    mapping_json: Optional[str] = Query(default=None),
    source_name: str = Query(default="organization_upload", max_length=120),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if dataset_type not in {"inventory", "blood_bank", "catalogue"}:
        raise HTTPException(status_code=400, detail="dataset_type must be inventory, blood_bank, or catalogue.")
    if dataset_type == "inventory" and (organization.role or ROLE_PHARMACY) != ROLE_PHARMACY:
        raise HTTPException(status_code=403, detail="Only Pharmacy accounts can bulk import pharmacy inventory.")
    if dataset_type == "blood_bank" and (organization.role != ROLE_BLOOD_BANK or not organization.is_verified):
        raise HTTPException(status_code=403, detail="Only verified Blood Bank accounts can bulk import blood availability.")
    custom_mapping = None
    if mapping_json:
        try:
            custom_mapping = json.loads(mapping_json)
            if not isinstance(custom_mapping, dict):
                raise ValueError("Mapping must be a JSON object.")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid mapping_json: {exc}") from exc

    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_BULK_SIZE:
            raise HTTPException(status_code=413, detail="Bulk import file must be 25 MB or smaller.")
        content.extend(chunk)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        job = run_import_job(
            db,
            organization=organization,
            filename=filename,
            raw_bytes=bytes(content),
            dataset_type=dataset_type,
            custom_mapping=custom_mapping,
            source_name=source_name,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _serialize_job(job)


@router.get("/jobs")
def list_import_jobs(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    jobs = (
        db.query(ImportJob)
        .filter(ImportJob.organization_id == organization.id)
        .order_by(ImportJob.id.desc())
        .limit(50)
        .all()
    )
    return {"total": len(jobs), "jobs": [_serialize_job(j) for j in jobs]}


@router.get("/jobs/{job_id}")
def get_import_job_detail(
    job_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    job = db.query(ImportJob).filter(
        ImportJob.id == job_id,
        ImportJob.organization_id == organization.id,
    ).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found.")
    errors = (
        db.query(ImportErrorRecord)
        .filter(ImportErrorRecord.job_id == job.id)
        .order_by(ImportErrorRecord.row_number.asc())
        .limit(100)
        .all()
    )
    return {
        **_serialize_job(job),
        "errors": [
            {
                "row_number": e.row_number,
                "error_type": e.error_type,
                "error_message": e.error_message,
                "raw_row_json": e.raw_row_json,
            }
            for e in errors
        ],
    }


@router.get("/jobs/{job_id}/errors.csv")
def download_import_errors_csv(
    job_id: int,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    job = db.query(ImportJob).filter(
        ImportJob.id == job_id,
        ImportJob.organization_id == organization.id,
    ).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found.")

    errors = (
        db.query(ImportErrorRecord)
        .filter(ImportErrorRecord.job_id == job.id)
        .order_by(ImportErrorRecord.row_number.asc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["row_number", "error_type", "error_message", "raw_row_json"])
    for e in errors:
        writer.writerow([e.row_number, e.error_type, e.error_message, e.raw_row_json or ""])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="import-job-{job_id}-errors.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/catalogue")
def search_medicine_catalogue(
    q: str = Query(default="", max_length=120),
    composition: str = Query(default="", max_length=120),
    strength: str = Query(default="", max_length=60),
    dosage_form: str = Query(default="", max_length=60),
    manufacturer: str = Query(default="", max_length=120),
    limit: int = Query(default=30, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: Organization = Depends(get_current_organization),
):
    query = db.query(MedicineCatalogue)
    if q.strip():
        query = query.filter(MedicineCatalogue.normalized_name.like(f"%{q.strip().casefold()}%"))
    if composition.strip():
        query = query.filter(MedicineCatalogue.composition.ilike(f"%{composition.strip()}%"))
    if strength.strip():
        query = query.filter(MedicineCatalogue.strength.ilike(f"%{strength.strip()}%"))
    if dosage_form.strip():
        query = query.filter(MedicineCatalogue.dosage_form.ilike(f"%{dosage_form.strip()}%"))
    if manufacturer.strip():
        query = query.filter(MedicineCatalogue.manufacturer.ilike(f"%{manufacturer.strip()}%"))
    total = query.count()
    items = query.order_by(MedicineCatalogue.medicine_name.asc()).offset(offset).limit(limit).all()
    return {
        "note": "Public medicine catalogue metadata only. Does NOT indicate live pharmacy inventory.",
        "total": total,
        "returned": len(items),
        "items": [
            {
                "id": i.id,
                "medicine_name": i.medicine_name,
                "composition": i.composition,
                "strength": i.strength,
                "dosage_form": i.dosage_form,
                "packaging": i.packaging,
                "manufacturer": i.manufacturer,
                "standardized_code": i.standardized_code,
                "source_name": i.source_name,
                "source_license": i.source_license,
                "imported_at": i.imported_at,
            }
            for i in items
        ],
    }


@router.get("/catalogue/{item_id}")
def get_catalogue_item(
    item_id: int,
    db: Session = Depends(get_db),
    _: Organization = Depends(get_current_organization),
):
    item = db.query(MedicineCatalogue).filter(MedicineCatalogue.id == item_id).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Catalogue entry not found.")
    return {
        "id": item.id,
        "medicine_name": item.medicine_name,
        "composition": item.composition,
        "strength": item.strength,
        "dosage_form": item.dosage_form,
        "packaging": item.packaging,
        "manufacturer": item.manufacturer,
        "standardized_code": item.standardized_code,
        "source_name": item.source_name,
        "source_license": item.source_license,
        "imported_at": item.imported_at,
        "stock_disclaimer": "Reference metadata only. Enter actual batch number, quantity, and expiry date to record inventory.",
    }

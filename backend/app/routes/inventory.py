
import csv
import io
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi import Query, Request, Response
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.constants import ROLE_PHARMACY
from app.database import get_db
from app.models.medicine import MedicineBatch
from app.models.organization import Organization
from app.schemas.medicine import (
    MedicineCreate,
    MedicineResponse,
    MedicineUpdate,
)
from app.security import get_current_organization

router = APIRouter(prefix="/api/inventory", tags=["Inventory"])
MAX_IMPORT_SIZE_BYTES = 10 * 1024 * 1024
MAX_IMPORT_ROWS = 10_000
REQUIRED_IMPORT_COLUMNS = {
    "medicine_name",
    "manufacturer",
    "batch_number",
    "manufacturing_date",
    "expiry_date",
    "quantity",
}


def _require_pharmacy(organization: Organization) -> None:
    if (organization.role or ROLE_PHARMACY) != ROLE_PHARMACY:
        raise HTTPException(
            status_code=403,
            detail="Medicine inventory management is restricted to Pharmacy accounts.",
        )


async def _read_inventory_csv(request: Request) -> str:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if content_type not in {"text/csv", "text/plain", "application/vnd.ms-excel"}:
        raise HTTPException(
            status_code=415,
            detail="Upload a CSV file using the provided inventory template",
        )

    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_IMPORT_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail="CSV files must be 10 MB or smaller",
            )
        content.extend(chunk)
    if not content:
        raise HTTPException(status_code=400, detail="The CSV file is empty")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise HTTPException(
            status_code=400,
            detail="CSV files must use UTF-8 encoding",
        ) from error


def _normalized_header(value: str) -> str:
    return "_".join(value.strip().lower().replace("-", " ").split())


def _parse_inventory_csv(
    contents: str,
    db: Session,
    organization: Organization,
) -> dict:
    try:
        reader = csv.DictReader(io.StringIO(contents), strict=True)
        original_headers = reader.fieldnames
        if not original_headers:
            raise HTTPException(status_code=400, detail="CSV must include a header row")
        headers = [_normalized_header(header) for header in original_headers]
        if any(not header for header in headers):
            raise HTTPException(status_code=400, detail="CSV contains an empty column name")
        if len(headers) != len(set(headers)):
            raise HTTPException(
                status_code=400,
                detail="CSV contains duplicate column names",
            )
        missing_headers = REQUIRED_IMPORT_COLUMNS - set(headers)
        if missing_headers:
            raise HTTPException(
                status_code=400,
                detail=(
                    "CSV is missing required columns: "
                    + ", ".join(sorted(missing_headers))
                ),
            )

        existing_keys = {
            (
                medicine_name.strip().casefold(),
                manufacturer.strip().casefold(),
                batch_number.strip().casefold(),
            )
            for medicine_name, manufacturer, batch_number in db.query(
                MedicineBatch.medicine_name,
                MedicineBatch.manufacturer,
                MedicineBatch.batch_number,
            ).filter(
                MedicineBatch.organization_id == organization.id
            ).all()
        }

        batches = []
        samples = []
        row_errors = []
        seen_keys = set()
        total_rows = 0

        for row in reader:
            if row is None or all(
                not str(value or "").strip()
                for value in row.values()
                if value is not None
            ):
                continue
            total_rows += 1
            if total_rows > MAX_IMPORT_ROWS:
                raise HTTPException(
                    status_code=413,
                    detail=f"CSV files can contain at most {MAX_IMPORT_ROWS} data rows",
                )

            row_number = total_rows + 1
            if None in row:
                row_errors.append({
                    "row": row_number,
                    "errors": ["Row has more values than the header."],
                })
                continue

            values = {
                normalized_header: str(row.get(original_header) or "").strip()
                for original_header, normalized_header in zip(
                    original_headers,
                    headers,
                )
            }
            try:
                medicine = MedicineCreate.model_validate(values)
            except ValidationError as error:
                row_errors.append({
                    "row": row_number,
                    "errors": [
                        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                        for item in error.errors()
                    ],
                })
                continue

            key = (
                medicine.medicine_name.casefold(),
                medicine.manufacturer.casefold(),
                medicine.batch_number.casefold(),
            )
            if key in existing_keys or key in seen_keys:
                row_errors.append({
                    "row": row_number,
                    "errors": [
                        "This medicine, manufacturer, and batch number already exists in your inventory or this file."
                    ],
                })
                continue

            seen_keys.add(key)
            batch = MedicineBatch(
                **medicine.model_dump(
                    exclude={"organization_id", "batch_status"},
                ),
                organization_id=organization.id,
                batch_status="unlisted",
            )
            batches.append(batch)
            if len(samples) < 10:
                samples.append({
                    "medicine_name": medicine.medicine_name,
                    "manufacturer": medicine.manufacturer,
                    "batch_number": medicine.batch_number,
                    "manufacturing_date": medicine.manufacturing_date,
                    "expiry_date": medicine.expiry_date,
                    "quantity": medicine.quantity,
                    "storage_requirements": medicine.storage_requirements,
                })
    except csv.Error as error:
        raise HTTPException(
            status_code=400,
            detail="CSV could not be parsed; check quoting and column formatting",
        ) from error

    return {
        "total_rows": total_rows,
        "valid_rows": len(batches),
        "invalid_rows": len(row_errors),
        "error_count": len(row_errors),
        "importable": total_rows > 0 and not row_errors,
        "errors": row_errors[:100],
        "sample": samples,
        "batches": batches,
    }


def _import_preview(result: dict) -> dict:
    return {
        key: value
        for key, value in result.items()
        if key != "batches"
    }


@router.get("/import-template")
def download_inventory_import_template(
    organization: Organization = Depends(get_current_organization),
):
    del organization
    content = (
        "medicine_name,manufacturer,batch_number,manufacturing_date,"
        "expiry_date,quantity,storage_requirements\n"
    )
    return Response(
        content=content,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="medconnect-inventory-template.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/import/preview")
async def preview_inventory_import(
    request: Request,
    filename: str = Query(min_length=1, max_length=180),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Choose a .csv inventory file")
    _require_pharmacy(organization)
    content = await _read_inventory_csv(request)
    parsed = _parse_inventory_csv(content, db, organization)
    return _import_preview(parsed)


@router.post("/import")
async def import_inventory_csv(
    request: Request,
    filename: str = Query(min_length=1, max_length=180),
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization),
):
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Choose a .csv inventory file")
    _require_pharmacy(organization)
    content = await _read_inventory_csv(request)
    parsed = _parse_inventory_csv(content, db, organization)
    if not parsed["importable"]:
        raise HTTPException(
            status_code=409,
            detail=(
                "Inventory was not imported. Fix every invalid or duplicate row "
                "and preview the CSV again."
            ),
        )

    try:
        db.add_all(parsed["batches"])
        organization.last_inventory_update = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Inventory import could not be committed; no rows were imported.",
        ) from error

    return {
        "message": f"Imported {parsed['valid_rows']} inventory batches.",
        "imported_count": parsed["valid_rows"],
        "batch_status": "unlisted",
    }


@router.post("/", response_model=MedicineResponse)
def add_medicine(
    medicine: MedicineCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    _require_pharmacy(organization)
    if (
        medicine.organization_id is not None
        and medicine.organization_id != organization.id
    ):
        raise HTTPException(
            status_code=403,
            detail="You can only add inventory for your organization"
        )

    medicine_data = medicine.model_dump(exclude={"organization_id"})
    medicine_data["batch_status"] = "unlisted"
    new_medicine = MedicineBatch(
        **medicine_data,
        organization_id=organization.id
    )

    db.add(new_medicine)
    organization.last_inventory_update = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    db.refresh(new_medicine)

    return new_medicine


@router.get("/", response_model=list[MedicineResponse])
def get_medicines(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    _require_pharmacy(organization)
    return db.query(MedicineBatch).filter(
        MedicineBatch.organization_id == organization.id
    ).all()


@router.put("/{batch_id}", response_model=MedicineResponse)
def update_medicine(
    batch_id: int,
    medicine: MedicineUpdate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
    _require_pharmacy(organization)
    if (
        medicine.organization_id is not None
        and medicine.organization_id != organization.id
    ):
        raise HTTPException(
            status_code=403,
            detail="You can only update inventory for your organization"
        )

    batch = db.query(MedicineBatch).filter(
        MedicineBatch.id == batch_id,
        MedicineBatch.organization_id == organization.id
    ).first()
    if batch is None:
        raise HTTPException(
            status_code=404,
            detail="Medicine batch not found"
        )
    if (
        batch.offered_quantity is not None
        and medicine.quantity < batch.offered_quantity
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "Inventory quantity cannot be lower than the amount "
                "currently offered for redistribution"
            )
        )
    if medicine.quantity < batch.reserved_quantity:
        raise HTTPException(
            status_code=409,
            detail=(
                "Inventory quantity cannot be lower than stock reserved "
                "for pending redistribution requests"
            )
        )

    for field, value in medicine.model_dump(
        exclude={"organization_id"}
    ).items():
        setattr(batch, field, value)

    organization.last_inventory_update = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    db.refresh(batch)
    return batch

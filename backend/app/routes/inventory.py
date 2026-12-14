
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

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


@router.post("/", response_model=MedicineResponse)
def add_medicine(
    medicine: MedicineCreate,
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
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
    db.commit()
    db.refresh(new_medicine)

    return new_medicine


@router.get("/", response_model=list[MedicineResponse])
def get_medicines(
    db: Session = Depends(get_db),
    organization: Organization = Depends(get_current_organization)
):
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

    db.commit()
    db.refresh(batch)
    return batch

from __future__ import annotations

import csv
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timezone
from typing import Iterator

from sqlalchemy.orm import Session

from app.constants import BLOOD_COMPONENTS, BLOOD_GROUPS, ROLE_BLOOD_BANK, ROLE_HOSPITAL
from app.models.coordination import BloodAvailability
from app.models.imports import ImportErrorRecord, ImportJob, MedicineCatalogue
from app.models.medicine import MedicineBatch
from app.models.organization import Organization

COLUMN_ALIASES: dict[str, list[str]] = {
    "medicine_name": ["medicine_name", "medicine", "drug_name", "drug", "product_name", "product", "item_name", "name"],
    "manufacturer": ["manufacturer", "company", "mfr", "brand", "vendor", "maker"],
    "batch_number": ["batch_number", "batch", "batch_no", "lot_number", "lot_no", "lot"],
    "composition": ["composition", "salt", "generic_name", "active_ingredient", "formula"],
    "strength": ["strength", "dose", "potency"],
    "dosage_form": ["dosage_form", "form", "type"],
    "packaging": ["packaging", "pack_size", "pack"],
    "unit_of_measurement": ["unit_of_measurement", "unit", "uom"],
    "location": ["location", "city", "warehouse", "branch"],
    "manufacturing_date": ["manufacturing_date", "mfg_date", "mfd", "manufactured_date"],
    "expiry_date": ["expiry_date", "exp_date", "expiry", "exp", "best_before"],
    "quantity": ["quantity", "qty", "stock", "available_qty", "available_units", "units", "count"],
    "storage_requirements": ["storage_requirements", "storage", "temp", "temperature"],
    "standardized_code": ["standardized_code", "ndc", "sku", "code", "barcode", "gtin"],
    "purchase_price": ["purchase_price", "cost", "unit_price", "price"],
    "supplier_reference": ["supplier_reference", "supplier", "distributor", "invoice_no"],
    "blood_group": ["blood_group", "group", "abo_rh", "blood_type"],
    "component_type": ["component_type", "component", "blood_component"],
    "available_units": ["available_units", "units", "quantity", "qty", "stock"],
    "notes": ["notes", "remarks", "comment"],
}

MAX_ERROR_RECORDS_STORED = 500
BATCH_INSERT_SIZE = 500


def _norm_header(header: str) -> str:
    return "_".join(str(header or "").strip().lower().replace("-", " ").replace("/", " ").split())


def resolve_column_mapping(headers: list[str], custom_mapping: dict[str, str] | None = None) -> dict[str, str]:
    """Return mapping of canonical_field -> original_header_name."""
    normalized_lookup = {_norm_header(h): h for h in headers if h}
    mapping: dict[str, str] = {}

    if custom_mapping:
        for canonical, source_col in custom_mapping.items():
            if source_col in headers:
                mapping[canonical] = source_col
            elif _norm_header(source_col) in normalized_lookup:
                mapping[canonical] = normalized_lookup[_norm_header(source_col)]

    for canonical, aliases in COLUMN_ALIASES.items():
        if canonical in mapping:
            continue
        for alias in aliases:
            if alias in normalized_lookup:
                mapping[canonical] = normalized_lookup[alias]
                break

    return mapping


def iter_csv_rows(raw_bytes: bytes) -> tuple[list[str], Iterator[tuple[int, dict[str, str]]]]:
    text = raw_bytes.decode("utf-8-sig")
    stream = io.StringIO(text)
    reader = csv.DictReader(stream)
    headers = [str(h or "").strip() for h in (reader.fieldnames or [])]

    def _gen():
        for idx, row in enumerate(reader, start=2):
            yield idx, {str(k or "").strip(): str(v or "").strip() for k, v in row.items() if k is not None}

    return headers, _gen()


def iter_xlsx_rows(raw_bytes: bytes) -> tuple[list[str], Iterator[tuple[int, dict[str, str]]]]:
    """Zero-dependency streaming XLSX parser using stdlib zipfile + ElementTree."""
    zf = zipfile.ZipFile(io.BytesIO(raw_bytes), "r")
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

    shared_strings: list[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        with zf.open("xl/sharedStrings.xml") as ss_file:
            for _, elem in ET.iterparse(ss_file, events=("end",)):
                if elem.tag.endswith("}si"):
                    parts = [t.text or "" for t in elem.iter() if t.tag.endswith("}t")]
                    shared_strings.append("".join(parts))
                    elem.clear()

    sheet_name = next(
        (n for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")),
        None,
    )
    if sheet_name is None:
        zf.close()
        raise ValueError("XLSX archive does not contain a worksheet.")

    def _col_index(cell_ref: str) -> int:
        letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
        idx = 0
        for ch in letters:
            idx = idx * 26 + (ord(ch) - ord("A") + 1)
        return max(0, idx - 1)

    rows_data: list[list[str]] = []
    with zf.open(sheet_name) as sh_file:
        for _, elem in ET.iterparse(sh_file, events=("end",)):
            if elem.tag.endswith("}row"):
                row_vals: dict[int, str] = {}
                max_col = -1
                for c in elem:
                    if not c.tag.endswith("}c"):
                        continue
                    ref = c.attrib.get("r", "A1")
                    col_i = _col_index(ref)
                    max_col = max(max_col, col_i)
                    ctype = c.attrib.get("t", "")
                    val_node = c.find("m:v", ns)
                    inline_node = c.find("m:is", ns)
                    text_val = ""
                    if ctype == "s" and val_node is not None and val_node.text is not None:
                        s_idx = int(val_node.text)
                        text_val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                    elif ctype == "inlineStr" and inline_node is not None:
                        text_val = "".join(t.text or "" for t in inline_node.iter() if t.tag.endswith("}t"))
                    elif val_node is not None and val_node.text is not None:
                        text_val = val_node.text
                    row_vals[col_i] = text_val.strip()
                if max_col >= 0:
                    rows_data.append([row_vals.get(i, "") for i in range(max_col + 1)])
                elem.clear()
    zf.close()

    if not rows_data:
        return [], iter([])

    headers = [h.strip() for h in rows_data[0]]

    def _gen():
        for idx, vals in enumerate(rows_data[1:], start=2):
            yield idx, {headers[i]: (vals[i] if i < len(vals) else "") for i in range(len(headers)) if headers[i]}

    return headers, _gen()


def _parse_date(val: str) -> date:
    cleaned = str(val or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date '{cleaned}'. Use YYYY-MM-DD.")


def preview_import_file(filename: str, raw_bytes: bytes, dataset_type: str = "inventory") -> dict:
    """Parse headers, auto-detect column aliases, and preview up to 10 rows without writing to DB."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "csv"
    if ext not in {"csv", "xlsx"}:
        raise ValueError("Only .csv and .xlsx files are supported.")
    headers, row_iter = iter_xlsx_rows(raw_bytes) if ext == "xlsx" else iter_csv_rows(raw_bytes)
    mapping = resolve_column_mapping(headers)
    required_fields = {
        "inventory": ["medicine_name", "batch_number", "quantity", "expiry_date"],
        "blood_bank": ["blood_group", "component_type", "available_units"],
        "catalogue": ["medicine_name"],
    }.get(dataset_type, ["medicine_name"])
    missing = [f for f in required_fields if f not in mapping]
    sample = []
    for _, row in row_iter:
        if not any(row.values()):
            continue
        sample.append(row)
        if len(sample) >= 10:
            break
    return {
        "filename": filename,
        "file_format": ext,
        "headers": headers,
        "detected_mapping": mapping,
        "missing_required_fields": missing,
        "sample_rows": sample,
        "canonical_fields": list(COLUMN_ALIASES.keys()),
    }


def run_import_job(
    db: Session,
    *,
    organization: Organization,
    filename: str,
    raw_bytes: bytes,
    dataset_type: str = "inventory",
    custom_mapping: dict[str, str] | None = None,
    source_name: str = "organization_upload",
    source_license: str | None = None,
) -> ImportJob:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "csv"
    if ext not in {"csv", "xlsx"}:
        raise ValueError("Only .csv and .xlsx files are supported.")
    if dataset_type == "blood_bank" and organization.role not in {ROLE_BLOOD_BANK, ROLE_HOSPITAL}:
        raise PermissionError("Only blood banks and eligible hospitals can import blood-bank availability.")

    job = ImportJob(
        organization_id=organization.id,
        dataset_type=dataset_type,
        filename=filename[:200],
        file_format=ext,
        file_size_bytes=len(raw_bytes),
        status="PROCESSING",
    )
    db.add(job)
    db.flush()

    try:
        headers, row_iter = iter_xlsx_rows(raw_bytes) if ext == "xlsx" else iter_csv_rows(raw_bytes)
        mapping = resolve_column_mapping(headers, custom_mapping)
        job.column_mapping_json = json.dumps(mapping)

        def get_field(row: dict[str, str], field: str) -> str:
            src = mapping.get(field)
            return row.get(src, "").strip() if src else ""

        errors_stored = 0
        def record_err(row_num: int, err_type: str, msg: str, row_dict: dict[str, str]):
            nonlocal errors_stored
            if errors_stored < MAX_ERROR_RECORDS_STORED:
                db.add(
                    ImportErrorRecord(
                        job_id=job.id,
                        row_number=row_num,
                        error_type=err_type,
                        error_message=msg[:500],
                        raw_row_json=json.dumps(row_dict, default=str)[:1000],
                    )
                )
                errors_stored += 1

        pending_objects = []

        if dataset_type == "inventory":
            existing_keys = {
                (m.strip().casefold(), mf.strip().casefold(), b.strip().casefold())
                for m, mf, b in db.query(
                    MedicineBatch.medicine_name,
                    MedicineBatch.manufacturer,
                    MedicineBatch.batch_number,
                )
                .filter(MedicineBatch.organization_id == organization.id)
                .all()
            }
            seen_keys = set()

            for row_num, row in row_iter:
                if not any(row.values()):
                    job.skipped_rows += 1
                    continue
                job.total_rows += 1
                try:
                    med_name = get_field(row, "medicine_name")
                    mfr = get_field(row, "manufacturer") or "Unknown"
                    batch_no = get_field(row, "batch_number")
                    qty_raw = get_field(row, "quantity")
                    mfg_raw = get_field(row, "manufacturing_date")
                    exp_raw = get_field(row, "expiry_date")

                    if len(med_name) < 2:
                        raise ValueError("Missing or too-short medicine_name.")
                    if not batch_no:
                        raise ValueError("Missing batch_number.")
                    qty = int(float(qty_raw))
                    if qty < 0:
                        raise ValueError("Quantity cannot be negative.")
                    exp_date = _parse_date(exp_raw)
                    mfg_date = _parse_date(mfg_raw) if mfg_raw else date(exp_date.year - 1, exp_date.month, min(exp_date.day, 28))
                    if exp_date <= mfg_date:
                        raise ValueError("expiry_date must be after manufacturing_date.")

                    key = (med_name.casefold(), mfr.casefold(), batch_no.casefold())
                    if key in existing_keys or key in seen_keys:
                        job.duplicate_rows += 1
                        record_err(row_num, "DUPLICATE", "Duplicate medicine/manufacturer/batch.", row)
                        continue
                    seen_keys.add(key)

                    pending_objects.append(
                        MedicineBatch(
                            medicine_name=med_name[:150],
                            manufacturer=mfr[:150],
                            batch_number=batch_no[:100],
                            composition=(get_field(row, "composition") or None),
                            strength=(get_field(row, "strength") or None),
                            dosage_form=(get_field(row, "dosage_form") or None),
                            packaging=(get_field(row, "packaging") or None),
                            unit_of_measurement=(get_field(row, "unit_of_measurement") or "units")[:40],
                            location=(get_field(row, "location") or organization.location)[:150],
                            manufacturing_date=mfg_date,
                            expiry_date=exp_date,
                            quantity=qty,
                            storage_requirements=(get_field(row, "storage_requirements") or None),
                            organization_id=organization.id,
                            batch_status="unlisted",
                            reserved_quantity=0,
                        )
                    )
                    job.imported_rows += 1
                except Exception as exc:
                    job.rejected_rows += 1
                    record_err(row_num, "VALIDATION", str(exc), row)

                if len(pending_objects) >= BATCH_INSERT_SIZE:
                    db.bulk_save_objects(pending_objects)
                    pending_objects.clear()

            if job.imported_rows > 0:
                organization.last_inventory_update = datetime.now(timezone.utc).replace(tzinfo=None)

        elif dataset_type == "blood_bank":
            for row_num, row in row_iter:
                if not any(row.values()):
                    job.skipped_rows += 1
                    continue
                job.total_rows += 1
                try:
                    bg = get_field(row, "blood_group").upper()
                    comp = get_field(row, "component_type").upper().replace(" ", "_")
                    units_raw = get_field(row, "available_units") or get_field(row, "quantity")
                    if bg not in BLOOD_GROUPS:
                        raise ValueError(f"Invalid blood_group '{bg}'.")
                    if comp not in BLOOD_COMPONENTS:
                        raise ValueError(f"Invalid component_type '{comp}'.")
                    units = int(float(units_raw))
                    if units < 0:
                        raise ValueError("available_units cannot be negative.")
                    pending_objects.append(
                        BloodAvailability(
                            organization_id=organization.id,
                            blood_group=bg,
                            component_type=comp,
                            available_units=units,
                            location=get_field(row, "location") or organization.location,
                            city=organization.city,
                            state=organization.state,
                            is_synthetic=False,
                            source_label="BULK_UPLOAD",
                            notes=get_field(row, "notes") or None,
                            last_updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
                        )
                    )
                    job.imported_rows += 1
                except Exception as exc:
                    job.rejected_rows += 1
                    record_err(row_num, "VALIDATION", str(exc), row)

                if len(pending_objects) >= BATCH_INSERT_SIZE:
                    db.bulk_save_objects(pending_objects)
                    pending_objects.clear()

        elif dataset_type == "catalogue":
            existing_names = {
                n for (n,) in db.query(MedicineCatalogue.normalized_name).all()
            }
            seen = set()
            for row_num, row in row_iter:
                if not any(row.values()):
                    job.skipped_rows += 1
                    continue
                job.total_rows += 1
                try:
                    med_name = get_field(row, "medicine_name")
                    if len(med_name) < 2:
                        raise ValueError("Missing medicine_name.")
                    norm = " ".join(med_name.casefold().split())
                    if norm in existing_names or norm in seen:
                        job.duplicate_rows += 1
                        record_err(row_num, "DUPLICATE", "Medicine already exists in catalogue.", row)
                        continue
                    seen.add(norm)
                    pending_objects.append(
                        MedicineCatalogue(
                            medicine_name=med_name[:180],
                            normalized_name=norm[:180],
                            composition=(get_field(row, "composition") or None),
                            strength=(get_field(row, "strength") or None),
                            dosage_form=(get_field(row, "dosage_form") or None),
                            packaging=(get_field(row, "packaging") or None),
                            manufacturer=(get_field(row, "manufacturer") or None),
                            standardized_code=(get_field(row, "standardized_code") or None),
                            source_name=source_name[:120],
                            source_license=source_license[:120] if source_license else None,
                        )
                    )
                    job.imported_rows += 1
                except Exception as exc:
                    job.rejected_rows += 1
                    record_err(row_num, "VALIDATION", str(exc), row)

                if len(pending_objects) >= BATCH_INSERT_SIZE:
                    db.bulk_save_objects(pending_objects)
                    pending_objects.clear()
        else:
            raise ValueError(f"Unsupported dataset_type '{dataset_type}'.")

        if pending_objects:
            db.bulk_save_objects(pending_objects)

        job.status = "COMPLETED"
        job.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        db.rollback()
        job.status = "FAILED"
        job.error_summary = str(exc)[:500]
        job.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(job)
        db.commit()
        db.refresh(job)
        return job

from sqlalchemy.engine import Engine
from sqlalchemy import inspect


def migrate_legacy_organizations(engine: Engine) -> None:
    """Migrate the previous organization schema without discarding its data."""
    if engine.dialect.name != "sqlite":
        return

    connection = engine.raw_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("PRAGMA foreign_keys = OFF")
        cursor.execute("BEGIN IMMEDIATE")

        table_exists = cursor.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = 'organizations'"
        ).fetchone()
        if not table_exists:
            connection.rollback()
            return

        columns = {
            row[1]
            for row in cursor.execute(
                "PRAGMA table_info(organizations)"
            ).fetchall()
        }

        if {"location", "contact_email"}.issubset(columns) and not {
            "email",
            "address",
        }.intersection(columns) and (
            "city" not in columns or "role" in columns or "address_line" in columns
        ):
            connection.rollback()
            return

        supported_columns = {
            "id",
            "name",
            "organization_type",
            "email",
            "phone",
            "address",
            "city",
            "location",
            "contact_email",
            "password_hash",
            "is_verified",
            "is_active",
        }
        unexpected = columns - supported_columns
        if unexpected:
            raise RuntimeError(
                "Cannot migrate organizations table without risking data "
                f"loss; unhandled columns: {', '.join(sorted(unexpected))}"
            )

        required = {"id", "name", "organization_type", "is_verified"}
        missing = required - columns
        if missing:
            raise RuntimeError(
                "Cannot migrate organizations table; missing expected "
                f"columns: {', '.join(sorted(missing))}"
            )

        if "location" not in columns and not {
            "address",
            "city",
        }.issubset(columns):
            raise RuntimeError(
                "Cannot migrate organizations table: neither location nor "
                "the legacy address/city fields are available"
            )

        migration_table_exists = cursor.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = 'organizations__migration'"
        ).fetchone()
        if migration_table_exists:
            raise RuntimeError(
                "Cannot migrate organizations table: "
                "organizations__migration already exists"
            )

        location_parts = []
        if "address" in columns:
            location_parts.append("COALESCE(address, '')")
        if "city" in columns:
            if location_parts:
                location_parts.append(
                    "CASE WHEN trim(COALESCE(address, '')) = '' "
                    "OR trim(COALESCE(city, '')) = '' "
                    "THEN '' ELSE ', ' END"
                )
            location_parts.append("COALESCE(city, '')")
        legacy_location = "trim(" + " || ".join(location_parts) + ")"
        if "location" in columns:
            location_expression = (
                f"COALESCE(NULLIF(trim(location), ''), {legacy_location})"
                if location_parts
                else "location"
            )
        else:
            location_expression = legacy_location

        if {"contact_email", "email"}.issubset(columns):
            email_expression = "COALESCE(contact_email, email)"
        elif "contact_email" in columns:
            email_expression = "contact_email"
        elif "email" in columns:
            email_expression = "email"
        else:
            email_expression = "NULL"

        phone_expression = "phone" if "phone" in columns else "NULL"
        password_expression = (
            "password_hash" if "password_hash" in columns else "NULL"
        )
        active_expression = "is_active" if "is_active" in columns else "NULL"
        verified_expression = (
            "is_verified" if "is_verified" in columns else "0"
        )

        cursor.execute(
            """
            CREATE TABLE organizations__migration (
                id INTEGER NOT NULL PRIMARY KEY,
                name VARCHAR(150) NOT NULL,
                organization_type VARCHAR(50) NOT NULL,
                location VARCHAR(150) NOT NULL,
                contact_email VARCHAR(150) UNIQUE,
                is_verified BOOLEAN DEFAULT 0,
                phone VARCHAR(20),
                is_active BOOLEAN,
                password_hash VARCHAR(255)
            )
            """
        )
        cursor.execute(
            f"""
            INSERT INTO organizations__migration (
                id, name, organization_type, location, contact_email,
                is_verified, phone, is_active, password_hash
            )
            SELECT
                id, name, organization_type, {location_expression},
                {email_expression}, {verified_expression},
                {phone_expression}, {active_expression},
                {password_expression}
            FROM organizations
            """
        )
        cursor.execute("DROP TABLE organizations")
        cursor.execute(
            "ALTER TABLE organizations__migration RENAME TO organizations"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_organizations_id "
            "ON organizations (id)"
        )

        violations = cursor.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(
                "Organization migration would leave foreign-key violations: "
                f"{violations}"
            )

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()
        connection.close()


def migrate_organization_auth_columns(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if not inspector.has_table("organizations"):
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("organizations")
    }

    with engine.begin() as connection:
        if "phone" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE organizations ADD COLUMN phone VARCHAR(20)"
            )
        if "is_active" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE organizations "
                "ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"
            )
        if "password_hash" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE organizations ADD COLUMN password_hash VARCHAR(255)"
            )
        connection.exec_driver_sql(
            "UPDATE organizations SET is_active = 0 WHERE is_active IS NULL"
        )


def migrate_organization_coordinates(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if not inspector.has_table("organizations"):
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("organizations")
    }

    with engine.begin() as connection:
        if "latitude" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE organizations ADD COLUMN latitude FLOAT"
            )
        if "longitude" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE organizations ADD COLUMN longitude FLOAT"
            )


def migrate_medicine_offer_quantity(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if not inspector.has_table("medicine_batches"):
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("medicine_batches")
    }

    with engine.begin() as connection:
        if "offered_quantity" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE medicine_batches "
                "ADD COLUMN offered_quantity INTEGER"
            )
        connection.exec_driver_sql(
            "UPDATE medicine_batches "
            "SET batch_status = 'unlisted' "
            "WHERE batch_status = 'pending_review' "
            "AND offered_quantity IS NULL"
        )


def migrate_medicine_reserved_quantity(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if not inspector.has_table("medicine_batches"):
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("medicine_batches")
    }

    if "reserved_quantity" not in columns:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE medicine_batches "
                "ADD COLUMN reserved_quantity INTEGER NOT NULL DEFAULT 0"
            )
    else:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "UPDATE medicine_batches "
                "SET reserved_quantity = 0 "
                "WHERE reserved_quantity IS NULL"
            )


def migrate_open_redistribution_requests(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if not inspector.has_table("redistribution_requests"):
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("redistribution_requests")
    }
    request_columns = {
        column["name"]: column
        for column in inspector.get_columns("redistribution_requests")
    }
    batch_id = request_columns.get("batch_id")
    if batch_id is None or "requesting_organization_id" not in columns:
        raise RuntimeError(
            "Cannot migrate redistribution requests: expected request "
            "ownership columns are missing"
        )

    needs_rebuild = (
        bool(batch_id["nullable"] is False)
        or "medicine_name" not in columns
        or "stock_reserved" not in columns
    )
    if not needs_rebuild:
        return

    connection = engine.raw_connection()
    cursor = connection.cursor()
    foreign_keys_enabled = bool(
        cursor.execute("PRAGMA foreign_keys").fetchone()[0]
    )

    try:
        cursor.execute("PRAGMA foreign_keys = OFF")
        cursor.execute("BEGIN IMMEDIATE")

        migration_table_exists = cursor.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' "
            "AND name = 'redistribution_requests__migration'"
        ).fetchone()
        if migration_table_exists:
            raise RuntimeError(
                "Cannot migrate redistribution requests: "
                "redistribution_requests__migration already exists"
            )

        batch_table_exists = cursor.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = 'medicine_batches'"
        ).fetchone()

        if "medicine_name" in columns:
            medicine_name_expression = (
                "NULLIF(trim(medicine_name), '')"
            )
        else:
            medicine_name_expression = "NULL"
        if batch_table_exists:
            medicine_name_expression = (
                "COALESCE("
                f"{medicine_name_expression}, "
                "(SELECT medicine_name FROM medicine_batches "
                "WHERE medicine_batches.id = redistribution_requests.batch_id)"
                ")"
            )

        status_expression = (
            "COALESCE(status, 'pending')"
            if "status" in columns
            else "'pending'"
        )
        created_at_expression = (
            "created_at" if "created_at" in columns else "CURRENT_TIMESTAMP"
        )
        reserved_expression = (
            "COALESCE(stock_reserved, 0)"
            if "stock_reserved" in columns
            else "0"
        )

        cursor.execute(
            """
            CREATE TABLE redistribution_requests__migration (
                id INTEGER NOT NULL PRIMARY KEY,
                batch_id INTEGER,
                medicine_name VARCHAR(150),
                requesting_organization_id INTEGER NOT NULL,
                requested_quantity INTEGER NOT NULL,
                status VARCHAR(30) DEFAULT 'pending',
                stock_reserved BOOLEAN NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (batch_id) REFERENCES medicine_batches(id),
                FOREIGN KEY (requesting_organization_id)
                    REFERENCES organizations(id)
            )
            """
        )
        cursor.execute(
            f"""
            INSERT INTO redistribution_requests__migration (
                id, batch_id, medicine_name, requesting_organization_id,
                requested_quantity, status, stock_reserved, created_at
            )
            SELECT
                id, batch_id, {medicine_name_expression},
                requesting_organization_id, requested_quantity,
                {status_expression}, {reserved_expression},
                {created_at_expression}
            FROM redistribution_requests
            """
        )
        cursor.execute("DROP TABLE redistribution_requests")
        cursor.execute(
            "ALTER TABLE redistribution_requests__migration "
            "RENAME TO redistribution_requests"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_redistribution_requests_id "
            "ON redistribution_requests (id)"
        )

        violations = cursor.execute(
            "PRAGMA foreign_key_check(redistribution_requests)"
        ).fetchall()
        transfers_exist = cursor.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = 'transfers'"
        ).fetchone()
        if transfers_exist:
            violations.extend(
                cursor.execute("PRAGMA foreign_key_check(transfers)").fetchall()
            )
        if violations:
            raise RuntimeError(
                "Redistribution request migration would leave foreign-key "
                f"violations: {violations}"
            )

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.execute(
            f"PRAGMA foreign_keys = {1 if foreign_keys_enabled else 0}"
        )
        cursor.close()
        connection.close()


def _column_names(inspector, table_name: str) -> set[str]:
    if not inspector.has_table(table_name):
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def migrate_phase1_organization_profile(engine: Engine) -> None:
    """Safely add role, verification status, contact, address, and language columns (SQLite only)."""
    if engine.dialect.name != "sqlite":
        return
    from app.constants import normalize_role

    inspector = inspect(engine)
    if not inspector.has_table("organizations"):
        return

    columns = _column_names(inspector, "organizations")
    is_sqlite = engine.dialect.name == "sqlite"

    additions = [
        ("role", "VARCHAR(30) NOT NULL DEFAULT 'PHARMACY'"),
        ("address_line", "VARCHAR(250)"),
        ("city", "VARCHAR(100)"),
        ("state", "VARCHAR(100)"),
        ("country", "VARCHAR(100) DEFAULT 'India'"),
        ("postal_code", "VARCHAR(20)"),
        ("contact_person_name", "VARCHAR(120)"),
        ("contact_designation", "VARCHAR(120)"),
        ("operating_hours", "VARCHAR(120)"),
        ("preferred_language", "VARCHAR(10) NOT NULL DEFAULT 'en'"),
        ("verification_status", "VARCHAR(20) NOT NULL DEFAULT 'PENDING'"),
        ("last_inventory_update", "DATETIME"),
        ("created_at", "DATETIME"),
        ("updated_at", "DATETIME"),
        ("verified_at", "DATETIME"),
        ("verified_by_admin_id", "INTEGER"),
    ]

    with engine.begin() as connection:
        for col_name, col_type in additions:
            if col_name not in columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE organizations ADD COLUMN {col_name} {col_type}"
                )

        # Backfill canonical roles and verification_status for existing rows
        rows = connection.exec_driver_sql(
            "SELECT id, organization_type, role, is_verified, is_active, verification_status "
            "FROM organizations"
        ).fetchall()
        for row in rows:
            org_id, org_type, existing_role, is_verified, is_active, existing_vstatus = row
            canonical_role = normalize_role(existing_role if existing_role and existing_role != "PHARMACY" else None, org_type)
            if existing_role is None or existing_role.strip() == "":
                canonical_role = normalize_role(None, org_type)
            if is_verified:
                v_status = "VERIFIED"
            elif is_active is False or is_active == 0:
                v_status = "REJECTED"
            else:
                v_status = "PENDING"
            if existing_role != canonical_role or existing_vstatus not in {"PENDING", "VERIFIED", "REJECTED", "SUSPENDED"} or existing_vstatus != v_status:
                connection.exec_driver_sql(
                    "UPDATE organizations SET role = :role, verification_status = :vstatus WHERE id = :id"
                    if not is_sqlite
                    else "UPDATE organizations SET role = ?, verification_status = ? WHERE id = ?",
                    {"role": canonical_role, "vstatus": v_status, "id": org_id}
                    if not is_sqlite
                    else (canonical_role, v_status, org_id),
                )

        if is_sqlite:
            connection.exec_driver_sql(
                "UPDATE organizations SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"
            )
            connection.exec_driver_sql(
                "UPDATE organizations SET updated_at = CURRENT_TIMESTAMP WHERE updated_at IS NULL"
            )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_organizations_role ON organizations (role)"
            )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_organizations_verification_status ON organizations (verification_status)"
            )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_organizations_city ON organizations (city)"
            )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_organizations_state ON organizations (state)"
            )


def migrate_phase1_admin_users(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return
    inspector = inspect(engine)
    if not inspector.has_table("admin_users"):
        return

    columns = _column_names(inspector, "admin_users")
    with engine.begin() as connection:
        if "role" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE admin_users ADD COLUMN role VARCHAR(30) NOT NULL DEFAULT 'PLATFORM_ADMIN'"
            )
        if "preferred_language" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE admin_users ADD COLUMN preferred_language VARCHAR(10) NOT NULL DEFAULT 'en'"
            )


def migrate_phase1_medicine_batches(engine: Engine) -> None:
    """Add medicine spec columns and rebuild SQLite table if CHECK/FK constraints are missing."""
    if engine.dialect.name != "sqlite":
        return
    inspector = inspect(engine)
    if not inspector.has_table("medicine_batches"):
        return

    columns = _column_names(inspector, "medicine_batches")
    additions = [
        ("composition", "VARCHAR(250)"),
        ("strength", "VARCHAR(80)"),
        ("dosage_form", "VARCHAR(80)"),
        ("packaging", "VARCHAR(120)"),
        ("unit_of_measurement", "VARCHAR(40) DEFAULT 'units'"),
        ("location", "VARCHAR(150)"),
        ("updated_at", "DATETIME"),
    ]

    with engine.begin() as connection:
        for col_name, col_type in additions:
            if col_name not in columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE medicine_batches ADD COLUMN {col_name} {col_type}"
                )

    if engine.dialect.name != "sqlite":
        return

    # Check if live SQLite table already has the FK and reserved_quantity CHECK constraints
    connection = engine.raw_connection()
    cursor = connection.cursor()
    foreign_keys_enabled = bool(
        cursor.execute("PRAGMA foreign_keys").fetchone()[0]
    )
    try:
        table_sql_row = cursor.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'medicine_batches'"
        ).fetchone()
        table_sql = (table_sql_row[0] if table_sql_row else "") or ""
        has_reserved_checks = (
            "check_reserved_quantity_nonnegative" in table_sql
            and "check_reserved_quantity_within_stock" in table_sql
        )
        has_org_fk = "REFERENCES organizations" in table_sql
        if has_reserved_checks and has_org_fk:
            return

        # Verify data satisfies constraints before rebuilding
        bad_reserved = cursor.execute(
            "SELECT COUNT(*) FROM medicine_batches "
            "WHERE reserved_quantity < 0 OR reserved_quantity > quantity"
        ).fetchone()[0]
        if bad_reserved > 0:
            raise RuntimeError(
                f"Cannot rebuild medicine_batches constraints: {bad_reserved} rows violate reserved_quantity bounds"
            )

        cursor.execute("PRAGMA foreign_keys = OFF")
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute(
            """
            CREATE TABLE medicine_batches__migration (
                id INTEGER NOT NULL PRIMARY KEY,
                medicine_name VARCHAR(150) NOT NULL,
                manufacturer VARCHAR(150) NOT NULL,
                batch_number VARCHAR(100) NOT NULL,
                composition VARCHAR(250),
                strength VARCHAR(80),
                dosage_form VARCHAR(80),
                packaging VARCHAR(120),
                unit_of_measurement VARCHAR(40) DEFAULT 'units',
                location VARCHAR(150),
                manufacturing_date DATE NOT NULL,
                expiry_date DATE NOT NULL,
                quantity INTEGER NOT NULL,
                storage_requirements VARCHAR(250),
                organization_id INTEGER,
                batch_status VARCHAR(30) DEFAULT 'unlisted',
                offered_quantity INTEGER,
                reserved_quantity INTEGER NOT NULL DEFAULT 0,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (organization_id) REFERENCES organizations(id),
                CONSTRAINT check_quantity_nonnegative CHECK (quantity >= 0),
                CONSTRAINT check_reserved_quantity_nonnegative CHECK (reserved_quantity >= 0),
                CONSTRAINT check_reserved_quantity_within_stock CHECK (reserved_quantity <= quantity)
            )
            """
        )
        cursor.execute(
            """
            INSERT INTO medicine_batches__migration (
                id, medicine_name, manufacturer, batch_number,
                composition, strength, dosage_form, packaging,
                unit_of_measurement, location,
                manufacturing_date, expiry_date, quantity,
                storage_requirements, organization_id, batch_status,
                offered_quantity, reserved_quantity, updated_at
            )
            SELECT
                id, medicine_name, manufacturer, batch_number,
                composition, strength, dosage_form, packaging,
                COALESCE(unit_of_measurement, 'units'), location,
                manufacturing_date, expiry_date, quantity,
                storage_requirements, organization_id, batch_status,
                offered_quantity, COALESCE(reserved_quantity, 0),
                COALESCE(updated_at, CURRENT_TIMESTAMP)
            FROM medicine_batches
            """
        )
        cursor.execute("DROP TABLE medicine_batches")
        cursor.execute("ALTER TABLE medicine_batches__migration RENAME TO medicine_batches")
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_medicine_batches_id ON medicine_batches (id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_medicine_batches_medicine_name ON medicine_batches (medicine_name)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_medicine_batches_expiry_date ON medicine_batches (expiry_date)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_medicine_batches_organization_id ON medicine_batches (organization_id)"
        )
        violations = cursor.execute("PRAGMA foreign_key_check(medicine_batches)").fetchall()
        if violations:
            raise RuntimeError(
                f"medicine_batches migration left foreign-key violations: {violations}"
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.execute(
            f"PRAGMA foreign_keys = {1 if foreign_keys_enabled else 0}"
        )
        cursor.close()
        connection.close()


def migrate_phase2_redistribution_extensions(engine: Engine) -> None:
    """Safely extend redistribution_requests and transfers with partial-fulfilment & receipt columns (SQLite only)."""
    if engine.dialect.name != "sqlite":
        return
    inspector = inspect(engine)

    req_additions = [
        ("composition", "VARCHAR(250)"),
        ("strength", "VARCHAR(80)"),
        ("dosage_form", "VARCHAR(80)"),
        ("packaging", "VARCHAR(120)"),
        ("standardized_code", "VARCHAR(80)"),
        ("unit_of_measurement", "VARCHAR(40) DEFAULT 'units'"),
        ("location", "VARCHAR(150)"),
        ("city", "VARCHAR(100)"),
        ("required_by_date", "DATE"),
        ("urgency", "VARCHAR(20) DEFAULT 'NORMAL'"),
        ("notes", "TEXT"),
        ("allocated_quantity", "INTEGER NOT NULL DEFAULT 0"),
        ("updated_at", "DATETIME"),
    ]

    transfer_additions = [
        ("allocation_id", "INTEGER"),
        ("sender_organization_id", "INTEGER"),
        ("recipient_organization_id", "INTEGER"),
        ("batch_id", "INTEGER"),
        ("dispatched_quantity", "INTEGER NOT NULL DEFAULT 0"),
        ("received_quantity", "INTEGER NOT NULL DEFAULT 0"),
        ("damaged_quantity", "INTEGER NOT NULL DEFAULT 0"),
        ("missing_quantity", "INTEGER NOT NULL DEFAULT 0"),
        ("discrepancy_notes", "TEXT"),
        ("carrier_info", "VARCHAR(200)"),
        ("tracking_reference", "VARCHAR(120)"),
        ("dispatched_at", "DATETIME"),
        ("received_at", "DATETIME"),
        ("completed_at", "DATETIME"),
        ("updated_at", "DATETIME"),
    ]

    with engine.begin() as connection:
        if inspector.has_table("redistribution_requests"):
            req_cols = _column_names(inspector, "redistribution_requests")
            for col_name, col_type in req_additions:
                if col_name not in req_cols:
                    connection.exec_driver_sql(
                        f"ALTER TABLE redistribution_requests ADD COLUMN {col_name} {col_type}"
                    )

        if inspector.has_table("transfers"):
            t_cols = _column_names(inspector, "transfers")
            for col_name, col_type in transfer_additions:
                if col_name not in t_cols:
                    connection.exec_driver_sql(
                        f"ALTER TABLE transfers ADD COLUMN {col_name} {col_type}"
                    )


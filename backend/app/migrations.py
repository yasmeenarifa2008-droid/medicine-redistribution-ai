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
            "city",
        }.intersection(columns):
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

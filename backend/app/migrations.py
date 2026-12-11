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

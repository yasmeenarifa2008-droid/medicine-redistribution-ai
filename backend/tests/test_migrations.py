import sqlite3
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine

from app.migrations import (
    migrate_legacy_organizations,
    migrate_medicine_offer_quantity,
    migrate_medicine_reserved_quantity,
    migrate_open_redistribution_requests,
    migrate_organization_auth_columns,
    migrate_organization_coordinates,
)


class OrganizationMigrationTests(unittest.TestCase):
    def test_migrates_legacy_columns_and_preserves_references(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "legacy.db"
            connection = sqlite3.connect(database_path)
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(
                """
                CREATE TABLE organizations (
                    id INTEGER NOT NULL PRIMARY KEY,
                    name VARCHAR(150) NOT NULL,
                    organization_type VARCHAR(50) NOT NULL,
                    email VARCHAR(150) NOT NULL UNIQUE,
                    phone VARCHAR(20),
                    address VARCHAR(250) NOT NULL,
                    city VARCHAR(100) NOT NULL,
                    is_verified BOOLEAN NOT NULL,
                    is_active BOOLEAN NOT NULL
                );
                CREATE TABLE consumption_records (
                    id INTEGER NOT NULL PRIMARY KEY,
                    organization_id INTEGER NOT NULL,
                    FOREIGN KEY (organization_id) REFERENCES organizations(id)
                );
                INSERT INTO organizations VALUES (
                    7, 'Demo Hospital', 'hospital', 'demo@example.test',
                    '555-0100', '10 Main Street', 'Demo City', 1, 1
                );
                INSERT INTO consumption_records VALUES (3, 7);
                """
            )
            connection.commit()
            connection.close()

            engine = create_engine(f"sqlite:///{database_path}")
            migrate_legacy_organizations(engine)
            migrate_legacy_organizations(engine)

            connection = sqlite3.connect(database_path)
            organization = connection.execute(
                "SELECT id, name, organization_type, location, "
                "contact_email, is_verified, phone, is_active "
                "FROM organizations"
            ).fetchone()
            foreign_keys = connection.execute(
                "PRAGMA foreign_key_list(consumption_records)"
            ).fetchall()
            violations = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(organizations)"
                ).fetchall()
            }
            connection.close()
            engine.dispose()

            self.assertEqual(
                organization,
                (
                    7,
                    "Demo Hospital",
                    "hospital",
                    "10 Main Street, Demo City",
                    "demo@example.test",
                    1,
                    "555-0100",
                    1,
                ),
            )
            self.assertEqual(foreign_keys[0][2], "organizations")
            self.assertEqual(violations, [])
            self.assertIn("password_hash", columns)

    def test_adds_organization_coordinates_without_replacing_records(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "coordinates.db"
            connection = sqlite3.connect(database_path)
            connection.execute(
                """
                CREATE TABLE organizations (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(150) NOT NULL,
                    organization_type VARCHAR(50) NOT NULL,
                    location VARCHAR(150) NOT NULL,
                    contact_email VARCHAR(150),
                    is_verified BOOLEAN,
                    is_active BOOLEAN
                )
                """
            )
            connection.execute(
                "INSERT INTO organizations VALUES "
                "(9, 'Saved Hospital', 'hospital', 'Old Address', "
                "'saved@example.test', 1, 1)"
            )
            connection.commit()
            connection.close()

            engine = create_engine(f"sqlite:///{database_path}")
            migrate_organization_coordinates(engine)
            migrate_organization_coordinates(engine)

            connection = sqlite3.connect(database_path)
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(organizations)"
                ).fetchall()
            }
            organization = connection.execute(
                "SELECT id, name, location, is_verified "
                "FROM organizations WHERE id = 9"
            ).fetchone()
            connection.close()
            engine.dispose()

            self.assertEqual(
                organization,
                (9, "Saved Hospital", "Old Address", 1),
            )
            self.assertIn("latitude", columns)
            self.assertIn("longitude", columns)

    def test_adds_auth_columns_to_current_organization_table(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "current.db"
            connection = sqlite3.connect(database_path)
            connection.execute(
                """
                CREATE TABLE organizations (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(150) NOT NULL,
                    organization_type VARCHAR(50) NOT NULL,
                    location VARCHAR(150) NOT NULL,
                    contact_email VARCHAR(150),
                    is_verified BOOLEAN,
                    is_active BOOLEAN
                )
                """
            )
            connection.execute(
                "INSERT INTO organizations VALUES "
                "(1, 'Existing Clinic', 'clinic', 'Test City', "
                "'clinic@example.test', 1, NULL)"
            )
            connection.commit()
            connection.close()

            engine = create_engine(f"sqlite:///{database_path}")
            migrate_organization_auth_columns(engine)

            connection = sqlite3.connect(database_path)
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(organizations)"
                ).fetchall()
            }
            organization = connection.execute(
                "SELECT id, name, location, contact_email, is_verified, "
                "is_active, password_hash FROM organizations"
            ).fetchone()
            connection.close()
            engine.dispose()

            self.assertTrue(
                {"phone", "is_active", "password_hash"}.issubset(columns)
            )
            self.assertEqual(
                organization,
                (
                    1,
                    "Existing Clinic",
                    "Test City",
                    "clinic@example.test",
                    1,
                    0,
                    None,
                ),
            )

    def test_adds_offer_quantity_and_resets_legacy_pending_offers(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "offers.db"
            connection = sqlite3.connect(database_path)
            connection.executescript(
                """
                CREATE TABLE medicine_batches (
                    id INTEGER PRIMARY KEY,
                    batch_status VARCHAR(30),
                    quantity INTEGER NOT NULL
                );
                INSERT INTO medicine_batches VALUES
                    (1, 'available', 20),
                    (2, 'pending_review', 10);
                """
            )
            connection.commit()
            connection.close()

            engine = create_engine(f"sqlite:///{database_path}")
            migrate_medicine_offer_quantity(engine)
            migrate_medicine_offer_quantity(engine)

            connection = sqlite3.connect(database_path)
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(medicine_batches)"
                ).fetchall()
            }
            batches = connection.execute(
                "SELECT id, batch_status, offered_quantity "
                "FROM medicine_batches ORDER BY id"
            ).fetchall()
            connection.close()
            engine.dispose()

            self.assertIn("offered_quantity", columns)
            self.assertEqual(
                batches,
                [
                    (1, "available", None),
                    (2, "unlisted", None),
                ]
            )

    def test_open_request_migration_preserves_existing_request_transfer_links(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "redistribution.db"
            connection = sqlite3.connect(database_path)
            connection.executescript(
                """
                CREATE TABLE organizations (
                    id INTEGER PRIMARY KEY
                );
                CREATE TABLE medicine_batches (
                    id INTEGER PRIMARY KEY,
                    medicine_name VARCHAR(150) NOT NULL,
                    quantity INTEGER NOT NULL
                );
                CREATE TABLE redistribution_requests (
                    id INTEGER PRIMARY KEY,
                    batch_id INTEGER NOT NULL,
                    requesting_organization_id INTEGER NOT NULL,
                    requested_quantity INTEGER NOT NULL,
                    status VARCHAR(30),
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (batch_id) REFERENCES medicine_batches(id),
                    FOREIGN KEY (requesting_organization_id)
                        REFERENCES organizations(id)
                );
                CREATE TABLE transfers (
                    id INTEGER PRIMARY KEY,
                    request_id INTEGER NOT NULL,
                    FOREIGN KEY (request_id)
                        REFERENCES redistribution_requests(id)
                );
                INSERT INTO organizations VALUES (3);
                INSERT INTO medicine_batches VALUES (
                    9, 'Paracetamol 500mg', 20
                );
                INSERT INTO redistribution_requests (
                    id, batch_id, requesting_organization_id,
                    requested_quantity, status
                ) VALUES (12, 9, 3, 5, 'pending');
                INSERT INTO transfers VALUES (15, 12);
                """
            )
            connection.commit()
            connection.close()

            engine = create_engine(f"sqlite:///{database_path}")
            migrate_medicine_reserved_quantity(engine)
            migrate_open_redistribution_requests(engine)
            migrate_open_redistribution_requests(engine)

            connection = sqlite3.connect(database_path)
            request = connection.execute(
                "SELECT id, batch_id, medicine_name, "
                "requesting_organization_id, requested_quantity, status, "
                "stock_reserved FROM redistribution_requests"
            ).fetchone()
            batch_id_column = next(
                row
                for row in connection.execute(
                    "PRAGMA table_info(redistribution_requests)"
                ).fetchall()
                if row[1] == "batch_id"
            )
            reservation_column = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(medicine_batches)"
                ).fetchall()
            }
            transfer_request_fk = connection.execute(
                "PRAGMA foreign_key_list(transfers)"
            ).fetchall()
            violations = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
            transfer = connection.execute(
                "SELECT request_id FROM transfers WHERE id = 15"
            ).fetchone()
            connection.close()
            engine.dispose()

            self.assertEqual(
                request,
                (12, 9, "Paracetamol 500mg", 3, 5, "pending", 0)
            )
            self.assertEqual(batch_id_column[3], 0)
            self.assertIn("reserved_quantity", reservation_column)
            self.assertEqual(transfer_request_fk[0][2], "redistribution_requests")
            self.assertEqual(transfer, (12,))
            self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()

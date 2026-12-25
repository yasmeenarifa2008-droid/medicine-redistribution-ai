r"""Create a WAL-safe, verified timestamped SQLite backup without modifying the source DB.

Usage (from repo root):
  .\venv\Scripts\python.exe backend\scripts\backup_sqlite.py
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
from datetime import datetime, timezone

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
DEFAULT_SOURCE = os.path.join(BACKEND_DIR, "medicine.db")
DEFAULT_BACKUP_DIR = os.path.join(BACKEND_DIR, "backups")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def get_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]
    return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


def create_verified_backup(source_path: str = DEFAULT_SOURCE, backup_dir: str = DEFAULT_BACKUP_DIR) -> dict:
    if not os.path.isfile(source_path):
        raise FileNotFoundError(f"Source SQLite database not found: {source_path}")

    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest_path = os.path.join(backup_dir, f"medicine_backup_phase7_1_{ts}.db")

    # Open source in read-only URI mode so we NEVER modify the live database or WAL!
    src_uri = f"file:{os.path.abspath(source_path)}?mode=ro"
    src_conn = sqlite3.connect(src_uri, uri=True, timeout=30)
    try:
        journal_mode = src_conn.execute("PRAGMA journal_mode").fetchone()[0]
        pre_counts = get_row_counts(src_conn)

        dst_conn = sqlite3.connect(dest_path)
        try:
            # SQLite online backup API safely copies main DB + committed WAL frames atomically
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()

        post_src_counts = get_row_counts(src_conn)
    finally:
        src_conn.close()

    # Verify backup opens cleanly, passes integrity_check & foreign_key_check, and matches counts
    verify_conn = sqlite3.connect(f"file:{os.path.abspath(dest_path)}?mode=ro", uri=True)
    try:
        integrity = [r[0] for r in verify_conn.execute("PRAGMA integrity_check").fetchall()]
        fk_violations = verify_conn.execute("PRAGMA foreign_key_check").fetchall()
        bak_counts = get_row_counts(verify_conn)
    finally:
        verify_conn.close()

    checksum = sha256_file(dest_path)
    counts_match = pre_counts == bak_counts == post_src_counts
    ok = integrity == ["ok"] and fk_violations == [] and counts_match

    # Write checksum sidecar file (gitignored with backups/)
    checksum_path = dest_path + ".sha256"
    with open(checksum_path, "w", encoding="utf-8") as fh:
        fh.write(f"{checksum}  {os.path.basename(dest_path)}\n")

    return {
        "ok": ok,
        "source_path": os.path.abspath(source_path),
        "source_journal_mode": journal_mode,
        "backup_path": os.path.abspath(dest_path),
        "backup_size_bytes": os.path.getsize(dest_path),
        "checksum_file": os.path.abspath(checksum_path),
        "sha256": checksum,
        "integrity_check": integrity,
        "foreign_key_check": fk_violations,
        "table_count": len(bak_counts),
        "row_counts_match": counts_match,
        "total_rows": sum(bak_counts.values()),
        "row_counts": bak_counts,
    }


if __name__ == "__main__":
    import json
    result = create_verified_backup()
    print(json.dumps(result, indent=2))
    if not result["ok"]:
        raise SystemExit(1)

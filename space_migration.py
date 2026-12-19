"""Offline migration primitive; never invoked by an HTTP request."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile

from app import financial_database, init
from space_database import space_database_path


def migrate_space_database(source, cloud_path, space_id):
    """Copy a legacy database into a new space; preserve the source on failure.

    The caller must stop writers and independently verify the target space.
    """
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Invalid source database")
    target = space_database_path(cloud_path, space_id)
    if target.exists():
        raise FileExistsError("Target space already exists")
    fd, temporary = tempfile.mkstemp(prefix=".migration-", suffix=".sqlite", dir=target.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            if original.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Source integrity check failed")
            tables = {row[0] for row in original.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"tx", "budget", "balance", "rec"}.issubset(tables):
                raise ValueError("Source is not a recognized financial database")
            with closing(sqlite3.connect(temporary)) as copy:
                original.backup(copy)
        with financial_database(temporary):
            init()
        with closing(sqlite3.connect(temporary)) as copy:
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Migrated database integrity check failed")
        os.link(temporary, target)
    finally:
        os.unlink(temporary)
    return target

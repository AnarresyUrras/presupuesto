"""Provision financial databases in a dedicated server-controlled directory."""
import os
from pathlib import Path
import sqlite3
import tempfile

from app import financial_database, init


def space_database_path(cloud_path, space_id):
    if type(space_id) is not int or not 0 < space_id <= 9223372036854775807:
        raise ValueError("Invalid space ID")
    cloud_path = Path(cloud_path)
    root = cloud_path.with_name(cloud_path.name + ".spaces")
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid space directory")
    if os.name == "posix" and root.stat().st_mode & 0o077:
        raise ValueError("Space directory must be private")
    path = root / f"space-{space_id}.sqlite"
    if path.is_symlink():
        raise ValueError("Invalid space database")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Invalid space database")
    return path


def provision_space_database(cloud_path, space_id):
    """Publish a fully initialized database without replacing existing data."""
    path = space_database_path(cloud_path, space_id)
    if path.exists():
        return path
    fd, temporary = tempfile.mkstemp(prefix=".provision-", suffix=".sqlite", dir=path.parent)
    os.close(fd)
    try:
        with financial_database(temporary):
            init()
        with sqlite3.connect(temporary) as conn:
            if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Database initialization failed")
        conn.close()
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
    finally:
        os.unlink(temporary)
    return space_database_path(cloud_path, space_id)
